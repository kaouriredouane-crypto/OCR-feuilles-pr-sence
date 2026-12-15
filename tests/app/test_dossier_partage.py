"""3.12 : dossier de pièces partagé (Drive) modifié par des collègues entre deux imports.
Fichier déplacé ou renommé → reconnu (pas de doublon, rattachements manuels gardés) ; fichier disparu → signalé."""
import os

from .conftest import CONTRATS, make_zip
from .test_bundles_ocr_export import ZIP_ENTRIES, _setup, _tid


def _import(st, tmp_path, name, entries):
    from server.services import bundles as B
    z = make_zip(tmp_path / name, {k: os.path.join(CONTRATS, v) for k, v in entries.items()})
    bid, th = B.start_import(st, z)
    th.join(120)
    b = st.db.one("SELECT * FROM source_bundle WHERE id=?", (bid,))
    assert b["state"] == "terminé", b["error"]
    return b


def _actifs(db):
    return sorted(r["rel_path"] for r in db.q("SELECT rel_path FROM document WHERE replaced_by IS NULL"))


def test_fichier_deplace_ou_renomme_reconnu_sans_doublon(unlocked, tmp_path):
    from server.services import bundles as B
    st = unlocked
    _setup(st, tmp_path)
    db = st.db
    sans = _tid(db, "SANS", "Fichier")
    vide = next(d for d in B.unassigned(db) if d["rel_path"] == "Contrat_numerique_vide.pdf")
    B.assign(db, vide["id"], sans)                                     # rattachement fait à la main
    avant = len(_actifs(db))
    e = dict(ZIP_ENTRIES)
    e["Archives/vide_renomme.pdf"] = e.pop("Contrat_numerique_vide.pdf")          # déplacé et renommé
    e["Salma/Contrat_EXEMPLE_Salma_inst.pdf"] = e.pop("Contrat_EXEMPLE_Salma_inst.pdf")   # déplacé
    b = _import(st, tmp_path, "pieces2.zip", e)
    assert b["n_moved"] == 2 and b["n_new_files"] == 0 and b["n_absent"] == 0
    actifs = _actifs(db)
    assert len(actifs) == avant                                        # pas de doublon
    assert "Contrat_numerique_vide.pdf" not in actifs and "Archives/vide_renomme.pdf" in actifs
    assert [d["rel_path"] for d in B.teacher_documents(db, sans)] == ["Archives/vide_renomme.pdf"]
    salma = _tid(db, "EXEMPLE", "Salma")
    assert [d["rel_path"] for d in B.teacher_documents(db, salma)] == ["Salma/Contrat_EXEMPLE_Salma_inst.pdf"]
    assert not db.q("SELECT id FROM anomaly WHERE type='piece_absente'")


def test_fichier_disparu_signale_puis_retour(unlocked, tmp_path):
    st = unlocked
    _setup(st, tmp_path)
    db = st.db
    e = dict(ZIP_ENTRIES)
    del e["Contrat_ESSAI_Omar_ar.pdf"]                                 # supprimé par un collègue
    b = _import(st, tmp_path, "pieces2.zip", e)
    assert b["n_absent"] == 1 and b["n_moved"] == 0
    d = db.one("SELECT * FROM document WHERE rel_path='Contrat_ESSAI_Omar_ar.pdf'")
    assert d["absent_since"] and d["replaced_by"] is None              # signalée, jamais retirée
    omar = _tid(db, "ESSAI", "Omar")
    a = db.one("SELECT * FROM anomaly WHERE type='piece_absente'")
    assert a["teacher_id"] == omar and a["state"] == "ouverte" and "Contrat_ESSAI_Omar_ar.pdf" in a["message"]
    b = _import(st, tmp_path, "pieces3.zip", ZIP_ENTRIES)              # le fichier est remis
    assert b["n_absent"] == 0
    assert db.val("SELECT absent_since FROM document WHERE id=?", (d["id"],)) is None
    assert db.val("SELECT state FROM anomaly WHERE id=?", (a["id"],)) == "résolue automatiquement"


def test_petit_zip_de_nouveaux_fichiers_ne_signale_rien(unlocked, tmp_path):
    st = unlocked
    _setup(st, tmp_path)
    b = _import(st, tmp_path, "ajout.zip", {"Nouveau/Contrat_EXEMPLE_Salma_inst.pdf": "Contrat_EXEMPLE_Salma_inst.pdf"})
    assert b["n_absent"] == 0 and b["n_moved"] == 0                    # l'ancien est toujours là : vraie copie
    assert not st.db.q("SELECT id FROM document WHERE absent_since IS NOT NULL")


def test_copie_a_un_autre_endroit_garde_les_deux(unlocked, tmp_path):
    st = unlocked
    _setup(st, tmp_path)
    avant = len(_actifs(st.db))
    e = dict(ZIP_ENTRIES)
    e["Copies/Contrat_MODELE_Hind_vac_black.pdf"] = e["Contrat_MODELE_Hind_vac_black.pdf"]
    b = _import(st, tmp_path, "pieces2.zip", e)
    assert b["n_moved"] == 0 and b["n_new_files"] == 1 and b["n_absent"] == 0
    assert len(_actifs(st.db)) == avant + 1
