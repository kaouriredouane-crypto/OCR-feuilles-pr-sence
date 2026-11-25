"""Données de charge FICTIVES : 4 000 enseignants, 60 000 pages (MASTER_PROMPT § 10). Aucune donnée réelle.

Utilisé par tests/app/test_charge.py et par `python -m load.mesurer` (mesures détaillées).
"""
import datetime as dt
import random

SYL = ["ba", "ka", "lo", "mi", "nu", "ra", "sa", "ti", "zo", "fe", "da", "ho", "ja", "ou", "ri", "ya", "el", "am"]
DEPTS = ["Médecine", "Pharmacie", "Médecine dentaire", "Sciences infirmières", "Ingénierie", "Gestion", "Langues",
         "Architecture", "Kinésithérapie", "Psychologie"]
GRADES = ["Médecin", "Médecin spécialiste", "Professeur de l'enseignement supérieur", "Professeur assistant",
          "Chirurgien-dentiste", "Pharmacien", "Ingénieur d'état", "Infirmier diplômé d'état", "Architecte", "Docteur"]
CONTRATS = [("Oui – signé et légalisé", "OK"), ("Signé – NON légalisé", "KO"), ("Non signé par le vacataire", "KO"),
            ("Signé – légalisation à vérifier", "AV"), ("Non", None)]
BANKS = [("007", "Attijariwafa bank"), ("011", "Bank of Africa (BMCE)"), ("230", "CIH Bank"),
         ("190", "Banque Centrale Populaire")]


def nom(rnd, n=3):
    return "".join(rnd.choice(SYL) for _ in range(n)).upper()


def si_rows(n=4000, seed=7):
    from app.conftest import si_row
    rnd = random.Random(seed)
    rows = []
    for i in range(n):
        rows.append(si_row(f"{nom(rnd)}{i:04d}", nom(rnd, 2).capitalize(), f"ZZ{300000 + i}", grade=rnd.choice(GRADES),
                           dep=rnd.choice(DEPTS), **{"Adresse mail": f"fictif{i}@exemple.invalid",
                                                    "GSM": f"06{rnd.randint(10000000, 99999999)}"}))
    return rows


def rib_fictif(rnd, code):
    """RIB de 24 chiffres à clé modulo 97 valide (fictif)."""
    body = code + "".join(str(rnd.randint(0, 9)) for _ in range(19))
    key = 97 - (int(body) * 100) % 97
    return body + f"{key:02d}"


def peupler(db, seed=11, pages_par_teacher=15, docs_par_teacher=5):
    """Pièces, pages, résultats OCR, corrections, validations : rapide (insertions directes)."""
    from server.db import dumps, now_iso
    rnd = random.Random(seed)
    teachers = [r["id"] for r in db.q("SELECT id FROM teacher")]
    ts = now_iso()
    with db.tx() as c:
        bid = c.execute("INSERT INTO source_bundle(imported_at, filename, state) "
                        "VALUES (?, 'charge_fictive.zip', 'terminé')", (ts,)).lastrowid
        for k, tid in enumerate(teachers):
            for d in range(docs_par_teacher):
                did = c.execute("INSERT INTO document(bundle_id, rel_path, cache_key, sha256, size, ext, created_at) "
                                "VALUES (?,?,?,?,?,?,?)", (bid, f"T{tid}/piece_{d}.pdf", f"ck{tid}_{d}", f"sha{tid}_{d}",
                                                         200_000, ".pdf", ts)).lastrowid
                c.execute("INSERT INTO document_link(document_id, teacher_id, kind, created_at) VALUES (?,?, 'auto', ?)",
                          (did, tid, ts))
                for p in range(pages_par_teacher // docs_par_teacher):
                    c.execute("INSERT INTO page(document_id, page_no, typ, method, conf) VALUES (?,?,?,?,?)",
                              (did, p + 1, rnd.choice(["CIN", "RIB", "CV", "DIPLOME", "CONTRAT"]), "ocr", 80.0))
            if k % 10 == 9:
                continue                                  # 10 % pas encore traités
            contrat, cetat = rnd.choice(CONTRATS)
            code, bank = rnd.choice(BANKS)
            rs = rnd.choice([100, 100, 100, 70, 0])
            vals = {"grade_check": rnd.choice(["Conforme", "Non conforme → proposé : Médecin", "Non justifié"]),
                    "cin": f"ZZ{300000 + k}", "contrat": contrat, "_contrat_etat": cetat,
                    "rib": rib_fictif(rnd, code) if rs else None, "rib_score": rs, "banque": bank if rs else None,
                    "_banque_etat": "OK" if rs else None, "secteur": rnd.choice(["Public", "Privé", "Non déterminé"]),
                    "score": rnd.randint(40, 100), "total_h": rnd.randint(10, 80), "annee": "2026-2027"}
            vals["_grade_etat"] = {"C": "OK", "N": "KO"}.get(vals["grade_check"][0], "NJ")
            miss = rnd.sample(["CIN", "CV", "Diplôme", "RIB", "Attestation Ordre/travail"], rnd.randint(0, 3))
            notes = ["Pièces manquantes : " + ", ".join(miss)] if miss else []
            c.execute("INSERT INTO result(teacher_id, computed_at, values_json, doubtful_json, notes_json, detail_json, "
                      "score, n_files, is_current, aut_scanned, extra_json) VALUES (?,?,?,?,?, '[]', ?, ?, 1, 1, '{}')",
                      (tid, ts, dumps(vals), dumps(["date"] if rnd.random() < .2 else []), dumps(notes), vals["score"],
                       docs_par_teacher))
            if k % 25 == 0:
                c.execute("INSERT INTO override(teacher_id, field, old_value, new_value, created_at) VALUES (?,?,?,?,?)",
                          (tid, "secteur", dumps(vals["secteur"]), dumps("Public"), ts))
            if k % 7 == 0:
                c.execute("INSERT INTO validation(teacher_id, validated_at, snapshot_json) VALUES (?,?,?)",
                          (tid, ts, dumps({"contrat": contrat})))
    return len(teachers)


def today():
    return dt.date.today()
