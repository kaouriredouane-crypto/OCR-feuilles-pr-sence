"""3.40.1 (D-159, accord de l'utilisateur du 29/12/2026) : pièces en double dans un dossier. Même contenu rattaché deux
fois → un seul exemplaire compte ; même nom, contenus différents → les deux gardés et signalés. Données FICTIVES."""
from .conftest import make_si_xlsx, si_row


def _import(st, tmp_path, files):
    from server.services import bundles as B
    from server.services import si_import as S
    with open(make_si_xlsx(tmp_path / "si.xlsx", [si_row("FICTIF", "Youssef", "ZZ100001")]), "rb") as fh:
        S.commit(st.db, S.create_draft(st.db, "si.xlsx", fh.read()))
    for rel, data in files.items():
        p = tmp_path / "src" / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_bytes(data)
    _bid, th = B.start_import(st, str(tmp_path / "src"))
    th.join(60)
    return st.db.val("SELECT id FROM teacher WHERE nom='FICTIF'")


def test_meme_contenu_rattache_deux_fois_compte_une_fois(unlocked, tmp_path):
    from server.services import bundles as B
    tid = _import(unlocked, tmp_path, {"2025/FICTIF Youssef.pdf": b"%PDF-1.4 a", "2026/FICTIF Youssef.pdf": b"%PDF-1.4 a",
                                       "2026/FICTIF Youssef CIN.jpg": b"jpeg"})
    toutes = B.teacher_documents(unlocked.db, tid, copies=True)
    gardees = B.teacher_documents(unlocked.db, tid)
    assert len(toutes) == 3 and len(gardees) == 2                      # rien n'est effacé : l'exemplaire est écarté
    assert min(d["id"] for d in toutes if d["rel_path"].endswith("Youssef.pdf")) in {d["id"] for d in gardees}
    assert B.same_name_versions(gardees) == {}
    # rattaché à la main : c'est cet exemplaire qui est gardé
    second = max(d["id"] for d in toutes if d["rel_path"].endswith("Youssef.pdf"))
    B.assign(unlocked.db, second, tid)
    assert second in {d["id"] for d in B.teacher_documents(unlocked.db, tid)}
    # retiré du dossier : l'autre exemplaire, rattaché automatiquement, ne revient pas à sa place
    B.unassign(unlocked.db, second, tid)
    assert [d["rel_path"] for d in B.teacher_documents(unlocked.db, tid)] == ["2026/FICTIF Youssef CIN.jpg"]


def test_meme_nom_contenu_different_garde_et_signale(unlocked, tmp_path):
    from server.services import bundles as B
    tid = _import(unlocked, tmp_path, {"2025/FICTIF Youssef.pdf": b"%PDF-1.4 a", "2026/FICTIF Youssef.pdf": b"%PDF-1.4 b"})
    docs = B.teacher_documents(unlocked.db, tid)
    assert len(docs) == 2 and B.same_name_versions(docs) == {"FICTIF Youssef.pdf": 2}


def test_cest_bien_lui_et_changer_sur_un_exemplaire_ecarte(unlocked, tmp_path):
    """3.41.1 (D-165, anomalie signalée le 30/12/2026) : « C'est bien lui » et « Changer d'enseignant… » sur une pièce dont
    l'exemplaire a été écarté comme doublon affichaient « Cette pièce n'est plus rattachée à ce dossier »."""
    from server.services import bundles as B
    from server.services import profiles as P
    tid = _import(unlocked, tmp_path, {"2025/FICTIF Youssef.pdf": b"%PDF-1.4 a", "2026/FICTIF Youssef.pdf": b"%PDF-1.4 a"})
    db = unlocked.db
    ecarte = max(d["id"] for d in B.teacher_documents(db, tid, copies=True))
    assert ecarte not in {d["id"] for d in B.teacher_documents(db, tid)}
    B.confirm_link(db, ecarte, tid)                                   # plus d'erreur
    assert ecarte in {d["id"] for d in B.teacher_documents(db, tid)}
    P.move_document(unlocked, ecarte, tid, None)                      # remis dans les non attribués
    assert ecarte not in {d["id"] for d in B.teacher_documents(db, tid, copies=True)}
