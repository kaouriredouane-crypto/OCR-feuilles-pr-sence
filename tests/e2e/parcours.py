"""Parcours de bout en bout dans un navigateur headless (données fictives).

  python parcours.py <url> <dossier_de_travail> [--chemin-zip-vu-par-le-serveur Z:\\...]

Crée le compte, importe un extrait SI fictif, importe le ZIP des contrats fictifs, lance l'OCR, consulte la grille et
le détail, télécharge l'export « Format modèle OCR ». Captures d'écran dans <dossier>/captures. Échoue au moindre
message d'erreur dans la console du navigateur ou réponse HTTP ≥ 500.
"""
import os
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, ".."))
from app.conftest import CONTRATS, make_si_xlsx, make_zip, si_row  # noqa: E402

PASSWORD = "phrase de passe fictive 2026"
TEACHERS = [("FICTIF", "Youssef", "ZZ100001", "Médecine", "Professeur de l'enseignement supérieur"),
            ("EXEMPLE", "Salma", "ZZ100002", "Médecine dentaire", "Médecin"),
            ("TESTEUR", "Karim", "ZZ100003", "Pharmacie", "Médecin"),
            ("MODELE", "Hind", "ZZ100004", "Médecine", "Médecin"),
            ("ESSAI", "Omar", "ZZ100005", "Médecine", "Médecin"),
            ("FICTIF", "Nadia", "ZZ100006", "Médecine", "Médecin spécialiste"),
            ("SANS", "Fichier", "ZZ100007", "Pharmacie", "Médecin"),
            ("PERMANENT", "Exemple", "ZZ100008", "Médecine", "Médecin")]
ZIP = {"FICTIF Youssef/Contrat_FICTIF_Youssef_both.pdf": "Contrat_FICTIF_Youssef_both.pdf",
       "Contrat_EXEMPLE_Salma_inst.pdf": "Contrat_EXEMPLE_Salma_inst.pdf",
       "Divers/Contrat_TESTEUR_Karim_none.pdf": "Contrat_TESTEUR_Karim_none.pdf",
       "Contrat_MODELE_Hind_vac_black.pdf": "Contrat_MODELE_Hind_vac_black.pdf",
       "Contrat_ESSAI_Omar_ar.pdf": "Contrat_ESSAI_Omar_ar.pdf",
       "Nadia/Convention_UPM_FICTIF_Nadia_complet.pdf": "Convention_UPM_FICTIF_Nadia_complet.pdf",
       "Contrat_numerique_vide.pdf": "Contrat_numerique_vide.pdf"}


def _pdf_texte(path, lignes):
    """PDF texte fictif (autorisation) : lu comme « texte du PDF » par le moteur."""
    from reportlab.lib.pagesizes import A4
    from reportlab.pdfgen import canvas
    c = canvas.Canvas(path, pagesize=A4)
    y = 780
    for ln in lignes:
        c.drawString(60, y, ln)
        y -= 22
    c.save()
    return path


def fixtures(work):
    rows = [si_row(n, p, c, grade=g, dep=d, statut="Permanent" if n == "PERMANENT" else "Vacataire")
            for n, p, c, d, g in TEACHERS]
    si = make_si_xlsx(os.path.join(work, "extrait_SI_fictif.xlsx"), rows)
    entries = {k: os.path.join(CONTRATS, v) for k, v in ZIP.items()}
    entries["FICTIF Youssef/Autorisation_FICTIF_Youssef.pdf"] = _pdf_texte(os.path.join(work, "_aut1.pdf"), [
        "UNIVERSITE FICTIVE - FACULTE DE MEDECINE", "AUTORISATION D'ENSEIGNER",
        "Le Doyen autorise le Pr FICTIF Youssef a assurer des vacations", "au titre de l'annee universitaire 2026-2027.",
        "Volume horaire : 40 heures", "Fait le 15/09/2026"])
    entries["Contrat_MODELE_Hind_autorisation.pdf"] = _pdf_texte(os.path.join(work, "_aut2.pdf"), [
        "UNIVERSITE FICTIVE - FACULTE DE MEDECINE", "AUTORISATION D'ENSEIGNER",
        "Le Doyen autorise Dr MODELE Hind a assurer des vacations", "au titre de l'annee universitaire 2025-2026.",
        "Fait le 20/09/2025"])
    z = make_zip(os.path.join(work, "pieces_fictives.zip"), entries)
    for f in ("_aut1.pdf", "_aut2.pdf"):
        os.remove(os.path.join(work, f))
    liste = make_si_xlsx(os.path.join(work, "liste_activite_fictive.xlsx"),
                         [{"N° CIN": c, "Semestre": "S1", "Pôle": "Santé"} for _n, _p, c, _d, _g in TEACHERS[:4]] +
                         [{"N° CIN": "ZZ100006", "Semestre": "S2", "Pôle": "Santé"}], ["N° CIN", "Semestre", "Pôle"])
    return si, z, liste


def main(url, work, zip_for_server=None, legacy=False):
    from playwright.sync_api import expect, sync_playwright
    os.makedirs(os.path.join(work, "captures"), exist_ok=True)
    si, z, liste = fixtures(work)
    problems = []
    shots = []

    def shot(page, name):
        p = os.path.join(work, "captures", name + ".png")
        page.screenshot(path=p)
        shots.append(p)

    with sync_playwright() as pw:
        exe = os.environ.get("CHROMIUM") or "/opt/pw-browsers/chromium-1243/chrome-linux64/chrome"
        browser = pw.chromium.launch(executable_path=exe if os.path.exists(exe) else None)
        ctx = browser.new_context(viewport={"width": 1366, "height": 768}, device_scale_factor=2, locale="fr-FR",
                                  accept_downloads=True)
        page = ctx.new_page()
        page.on("console", lambda m: problems.append(f"console {m.type}: {m.text}") if m.type == "error" else None)
        page.on("pageerror", lambda e: problems.append(f"erreur JS : {e}"))
        page.on("response", lambda r: problems.append(f"HTTP {r.status} {r.url}") if r.status >= 500 else None)
        page.on("requestfailed", lambda r: problems.append(f"requête échouée {r.url}")
                if "/api/events" not in r.url else None)

        # 1. première connexion
        page.goto(url)
        page.fill("#pw1", PASSWORD)
        page.fill("#pw2", PASSWORD)
        shot(page, "01_creation_compte")
        page.click("text=Créer mon compte")
        expect(page.locator(".code-box")).to_be_visible()
        shot(page, "02_code_de_secours")
        page.click("text=J'ai noté mon code")

        if legacy:                         # reprise de l'ancien cache v1.8 (D-018), avant tout traitement
            page.click("a[data-tab=traitement]")
            expect(page.locator("h2", has_text="Lectures de l'ancienne version")).to_be_visible()
            shot(page, "02b_ancien_cache_trouve")
            page.click("text=Reprendre les lectures")
            expect(page.locator(".notice", has_text="ont été reprises et chiffrées")).to_be_visible(timeout=60_000)
            page.click("text=Supprimer l'ancien dossier non chiffré")
            page.locator(".modal button", has_text="Supprimer").click()
            expect(page.locator("h2", has_text="Lectures de l'ancienne version")).to_be_hidden()
            page.click("a[data-tab=imports]")

        # 2. pièces AVANT l'extrait SI (cas réel signalé le 24/11/2026), avec le bouton « Choisir un fichier ZIP… »
        expect(page.locator("h1", has_text="Imports")).to_be_visible()
        expect(page.locator(".notice.warn", has_text="Importez d'abord l'extrait SI")).to_be_visible()
        with page.expect_file_chooser() as fc:
            page.click("text=Choisir un fichier ZIP…")
        fc.value.set_files(z)
        expect(page.locator("h2", has_text="Fichiers non attribués (9)")).to_be_visible(timeout=120_000)
        expect(page.locator(".notice.warn", has_text="seront rattachés automatiquement")).to_be_visible()
        shot(page, "03_zip_importe_avant_extrait")

        # 3. extrait SI : correspondance → récapitulatif → validation → rattachement automatique
        page.set_input_files("#si-file", si)
        page.click("text=Lire le fichier")
        expect(page.locator("h2", has_text="Correspondance des colonnes")).to_be_visible()
        shot(page, "04_correspondance_colonnes")
        page.click("text=Continuer : voir les écarts")
        expect(page.locator("h2", has_text="Récapitulatif du premier import")).to_be_visible()
        shot(page, "05_recapitulatif_import")
        page.click("text=Valider l'import")
        expect(page.locator(".modal h2", has_text="Lancer le traitement")).to_be_visible(timeout=60_000)
        expect(page.locator("h2", has_text="Fichiers non attribués (1)")).to_be_visible()
        shot(page, "06_fichiers_rattaches")
        page.locator(".modal button", has_text="Aller au traitement").click()

        # 4. traitement OCR
        expect(page.locator("h1", has_text="Traitement OCR")).to_be_visible()
        page.locator("button", has_text="Traiter les").click()
        time.sleep(2)
        shot(page, "07_traitement_en_cours")
        expect(page.locator("h2", has_text="terminé")).to_be_visible(timeout=600_000)
        if legacy:
            expect(page.locator("p", has_text="Fichiers à lire : 0 / 0")).to_be_visible()
        shot(page, "08_traitement_termine")

        # 5. enseignants
        page.click("a[data-tab=enseignants]")
        expect(page.locator(".tabulator-row").first).to_be_visible(timeout=30_000)
        n_rows = page.locator(".tabulator-row").count()
        assert n_rows == 7, f"{n_rows} lignes (7 vacataires attendus, permanent masqué)"
        shot(page, "09_grille_enseignants")
        page.locator(".tabulator-row", has_text="Nadia").first.click()
        expect(page.locator(".drawer")).to_be_visible()
        expect(page.locator(".drawer")).to_contain_text("Oui – signé et légalisé")
        shot(page, "10_detail_enseignant")
        page.click(".drawer header button")

        # 6. export « Format modèle OCR »
        page.click("a[data-tab=exports]")
        page.locator("label", has_text="Adresse mail").locator("input").check()
        with page.expect_download(timeout=120_000) as dl:
            page.click("text=Télécharger le fichier Excel")
        out = os.path.join(work, "export_format_modele_OCR.xlsx")
        dl.value.save_as(out)
        shot(page, "11_export")
        from openpyxl import load_workbook
        ws = load_workbook(out).worksheets[0]
        hdr = [c.value for c in ws[2]]
        assert hdr[2] == " Departement d'attache" and hdr[3] == "Grade" and hdr[-1] == "SI – Adresse mail", hdr
        assert ws.max_row == 2 + 7

        # 7. périodes et autorisations (v2.1) : liste d'activité, suivi, autorisations par année
        page.click("a[data-tab=periodes]")
        expect(page.locator("h2", has_text="Autorisations")).to_be_visible()
        expect(page.locator("#annee-cour")).to_have_value("2026-2027")
        page.set_input_files("#act-file", liste)
        page.click("text=Lire la liste")
        expect(page.locator("h2", has_text="Liste d'activité – réglages")).to_be_visible()
        shot(page, "12_liste_activite_reglages")
        page.click("text=Continuer : voir le récapitulatif")
        expect(page.locator("h2", has_text="Récapitulatif – mode « compléter »")).to_be_visible()
        page.click("text=Valider la liste")
        expect(page.locator(".kpi.clic").nth(0)).to_contain_text("5")      # année : 4 au S1 + 1 au S2
        expect(page.locator(".kpi.clic").nth(1)).to_contain_text("4")      # S1
        aut = page.locator("div.card", has=page.locator("h2", has_text="Autorisations"))
        expect(aut.locator("td", has_text="Autorisation 2026-2027 présente")).to_be_visible()
        expect(aut.locator("td", has_text="année antérieure seulement (2025-2026)")).to_be_visible()
        shot(page, "13_periodes_et_autorisations")
        page.locator(".kpi.clic").nth(1).click()                     # « actifs » du S1 → liste filtrée
        expect(page.locator(".tabulator-row").first).to_be_visible(timeout=30_000)
        assert page.locator(".tabulator-row").count() == 4, page.locator(".tabulator-row").count()
        page.locator(".tabulator-row", has_text="Youssef").first.click()
        expect(page.locator(".drawer")).to_contain_text("Autorisation 2026-2027 présente")
        expect(page.locator(".drawer")).to_contain_text("2026-2027 S1")
        shot(page, "14_detail_autorisation_periode")
        page.click(".drawer header button")

        # 8. journal d'audit
        page.click("a[data-tab=journal]")
        expect(page.locator("td", has_text="import SI validé")).to_be_visible()
        shot(page, "15_journal_audit")
        browser.close()
    real = [p for p in problems if "favicon" not in p]
    print("captures :", len(shots))
    if real:
        print("PROBLÈMES :\n" + "\n".join(real))
        sys.exit(1)
    print("PARCOURS OK")


if __name__ == "__main__":
    a = sys.argv[1:]
    zs = a[a.index("--chemin-zip-vu-par-le-serveur") + 1] if "--chemin-zip-vu-par-le-serveur" in a else None
    main(a[0], a[1], zs, legacy="--reprise-v1" in a)
