"""Tests de l'application (serveur). Données fictives uniquement."""
import os
import sys

import pytest

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.abspath(os.path.join(HERE, "..", ".."))
sys.path.insert(0, os.path.join(ROOT, "app"))
os.environ["CD_FAST_KDF"] = "1"
os.environ.setdefault("CD_TESSDATA", os.environ.get("TESSDATA_DIR", os.path.join(ROOT, "moteur", "tessdata")))
CONTRATS = os.path.join(ROOT, "tests", "fixtures", "contrats")

# titres réels de l'extrait SI actuel (Q8, 23/11/2026) — aucune donnée
SI_HEADERS = ["Nom", "Prenom", "Grade", "Etablissement/Organisme d origine du vacataire", "Diplomes universitaires",
              "Specialite", "Nom en arabe", "Prenom en arabe", "Sexe (M-F)", "Date de naissance", "Adresse mail", "GSM",
              "N Somme", "N CNSS", "RIB", "Adresse", "Status", " Departement d'attache",
              " Si vacataire preciser s il est originaire d un etablissement public d ens Sup (O-N)", "N CNIE",
              "N passeport", "Date de recrutement", "Matieres enseignees",
              "Handicape(n-a-m-v-am-av-mv-t-xx )"]


def si_row(nom, prenom, cin="", grade="Médecin", dep="Médecine", statut="Vacataire", **extra):
    r = {h: "" for h in SI_HEADERS}
    r.update({"Nom": nom, "Prenom": prenom, "Grade": grade, "N CNIE": cin, "Status": statut,
              " Departement d'attache": dep, "Adresse mail": f"{prenom.lower()}@exemple.invalid"})
    r.update(extra)
    return r


def make_si_xlsx(path, rows, headers=SI_HEADERS):
    from openpyxl import Workbook
    wb = Workbook()
    ws = wb.active
    ws.append(headers)
    for r in rows:
        ws.append([r.get(h, "") for h in headers])
    wb.save(path)
    return str(path)


def make_si_csv(path, rows, headers=SI_HEADERS, sep=";", enc="utf-8-sig"):
    import csv
    with open(path, "w", newline="", encoding=enc) as fh:
        w = csv.writer(fh, delimiter=sep)
        w.writerow(headers)
        for r in rows:
            w.writerow([r.get(h, "") for h in headers])
    return str(path)


def make_zip(path, entries):
    """entries : {chemin dans le ZIP: fichier source}"""
    import zipfile
    with zipfile.ZipFile(path, "w") as z:
        for arc, src in entries.items():
            z.write(src, arc)
    return str(path)


@pytest.fixture
def data_dir(tmp_path, monkeypatch):
    d = tmp_path / "data"
    monkeypatch.setenv("CD_DATA_DIR", str(d))
    from server import state
    state.reset_state()
    yield d
    st = state.STATE
    if st and st.ocr:
        st.ocr.stop()
    state.reset_state()


@pytest.fixture
def unlocked(data_dir):
    from server.state import get_state
    st = get_state()
    st.setup("mot de passe fictif 123")
    return st


@pytest.fixture
def client(data_dir):
    from fastapi.testclient import TestClient
    from server.app import create_app
    return TestClient(create_app(), base_url="http://127.0.0.1:8741")


def login_client(client, password="mot de passe fictif 123"):
    """Crée le compte (ou se connecte) et renvoie les en-têtes CSRF."""
    s = client.get("/api/session").json()
    url = "/api/auth/login" if s["initialized"] else "/api/auth/setup"
    body = {"password": password} if s["initialized"] else {"password": password, "confirm": password}
    r = client.post(url, json=body, headers={"X-Requested-With": "cd"})
    assert r.status_code == 200, r.text
    return {"X-CSRF-Token": r.json()["csrf"]}
