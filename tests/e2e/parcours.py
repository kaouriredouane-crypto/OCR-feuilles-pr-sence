"""Parcours de bout en bout dans un navigateur headless (données fictives).

  python parcours.py <url> <dossier_de_travail> [--chemin-zip-vu-par-le-serveur Z:\\...]

Crée le compte, importe un extrait SI fictif, importe le ZIP des contrats fictifs, lance l'OCR, consulte la grille et
le détail, télécharge l'export « Format modèle OCR ». Captures d'écran dans <dossier>/captures. Échoue au moindre
message d'erreur dans la console du navigateur ou réponse HTTP ≥ 500.
"""
import os
import re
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
    rows.append(si_row(".", ".", "", grade="", dep="Pôle Santé"))          # ligne vide du SI (cas réel du 26/11/2026)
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


def fixtures_reserve(work):
    """3.4 : fichiers d'enseignants absents de l'extrait SI (réserve) et extrait SI suivant. Données fictives."""
    a = _pdf_texte(os.path.join(work, "_r1.pdf"), ["UNIVERSITE FICTIVE", "ATTESTATION DE TRAVAIL",
                                                   "Le Dr ABSENT Futur exerce dans notre etablissement.", "Fait le 02/10/2026"])
    b = _pdf_texte(os.path.join(work, "_r2.pdf"), ["ROYAUME DU MAROC", "CARTE NATIONALE D'IDENTITE ELECTRONIQUE",
                                                   "N ZZ100006", "Valable jusqu'au 01/01/2034"])
    c = _pdf_texte(os.path.join(work, "_r3.pdf"), ["UNIVERSITE FICTIVE", "ATTESTATION",
                                                   "Nous attestons que Monsieur ESSAI Omar a assure des vacations.",
                                                   "Fait le 05/10/2026"])
    entries = {"Scans enseignants/ABSENT Futur.pdf": a, "Scans enseignants/scan_0042.pdf": b,
               "Scans enseignants/attestation_2026_10.pdf": c}
    fillers = []
    for i in range(1, 21):                       # liste assez longue pour vérifier que la position est conservée
        f = _pdf_texte(os.path.join(work, f"_f{i}.pdf"), ["DOCUMENT FICTIF", f"Piece de remplissage numero {i}"])
        entries[f"Lot divers/INCONNU Personne {i:02d}.pdf"] = f
        fillers.append(f)
    z2 = make_zip(os.path.join(work, "pieces_reserve_fictives.zip"), entries)
    for f in [a, b, c] + fillers:
        os.remove(f)
    rows = [si_row(n, p, cin, grade=g, dep=d, statut="Permanent" if n == "PERMANENT" else "Vacataire")
            for n, p, cin, d, g in TEACHERS] + [si_row("ABSENT", "Futur", "ZZ100009", grade="Médecin", dep="Médecine")]
    si2 = make_si_xlsx(os.path.join(work, "extrait_SI_fictif_suivant.xlsx"), rows)
    return z2, si2


def place_gardee(page, url):
    """3.34.4 (D-152) : la liste ne remonte pas après une action, ni au retour d'une fiche."""
    from playwright.sync_api import expect
    top = """() => { const b = document.querySelector('.ops-scroll'), t = b.getBoundingClientRect().top + b.querySelector('thead').offsetHeight;
        const r = [...b.querySelectorAll('tbody tr')].find((x) => x.getBoundingClientRect().bottom > t + 4);
        return [r.dataset.op, Math.round(r.getBoundingClientRect().top - t), Math.round(b.scrollTop)]; }"""
    page.goto(url + "/#/operations")
    expect(page.locator(".ops-scroll tbody tr").nth(30)).to_be_attached()
    page.evaluate("() => { document.querySelector('.ops-scroll').scrollTop = 700; }")
    page.wait_for_timeout(300)
    before = page.evaluate(top)
    assert before[2] >= 600, before
    first = page.locator(".ops-scroll tbody tr button[data-act=undo]").first
    for label in ("annulée(s)", "rétablie(s)"):              # la plus récente, puis son annulation : toutes deux hors de vue
        first.evaluate("e => e.click()")
        page.locator(".modal .actions button.primary").click()
        expect(page.locator(".toast.ok", has_text=label).last).to_be_visible(timeout=60_000)
        page.wait_for_timeout(500)
        after = page.evaluate(top)
        assert after[0] == before[0] and abs(after[1] - before[1]) <= 3, (label, before, after)
    page.goto(url + "/#/enseignants")                         # tri inversé et recherche retrouvés au retour d'une fiche
    page.locator("#grid .tabulator-row").first.wait_for()
    page.locator("#grid .tabulator-col[tabulator-field=nom] .tabulator-col-title").click()
    page.locator("input[aria-label='Recherche plein texte']").fill("e")
    page.wait_for_timeout(500)
    names = "() => [...document.querySelectorAll('#grid .tabulator-row [tabulator-field=nom]')].map((x) => x.textContent)"
    seen = page.evaluate(names)
    page.locator("#grid .tabulator-row").nth(2).locator("[tabulator-field=nom]").click()
    page.locator(".fiche-left h1").wait_for()
    page.go_back()
    page.locator("#grid .tabulator-row").first.wait_for()
    page.wait_for_timeout(500)
    assert page.evaluate(names) == seen and page.input_value("input[aria-label='Recherche plein texte']") == "e", seen


def extrait_telecharge(page, work, si2, shot, seen):
    """3.34 (D-148) : dernier extrait SI de « Téléchargements » repéré, nom proche d'un profil créé à la main tranché,
    pièces déjà reçues rattachées et lues, compte rendu. Dossier : celui du serveur (E2E_DOWNLOADS, ou Windows)."""
    dl = os.environ.get("E2E_DOWNLOADS") or (os.path.join(os.path.expanduser("~"), "Downloads") if os.name == "nt" else "")
    if not dl:
        print("extrait téléchargé : non essayé (E2E_DOWNLOADS absent)")
        return
    from openpyxl import load_workbook
    from playwright.sync_api import expect
    os.makedirs(dl, exist_ok=True)
    page.click("a[data-tab=imports]")
    wc = page.locator("#watch-card")
    page.fill("#wt-folder", seen)
    wc.locator("button", has_text="Enregistrer").click()
    expect(wc.locator(".wt-result")).to_contain_text("À jour")
    time.sleep(1.1)
    drive = os.path.join(work, "Drive synchronisé (fictif)")
    with open(os.path.join(drive, "FICTIF Youssef", "Contrat_FICTIF_Youssef_both.pdf"), "rb") as a, \
            open(os.path.join(drive, "TOUTNEUF Aya contrat.pdf"), "wb") as b:
        b.write(a.read() + b"\n% encore une autre personne (fictif)\n")
    wc.locator("button", has_text="Vérifier maintenant").click()
    page.click("#wt-import")
    expect(page.locator("#new-profiles tbody tr", has_text="TOUTNEUF Aya")).to_be_visible(timeout=120_000)
    wb = load_workbook(si2)
    ws = wb.active
    heads = [c.value for c in ws[1]]
    for nom, prenom in (("NOUVELE", "Samira"), ("TOUTNEUF", "Aya")):
        ws.append([{"Nom": nom, "Prenom": prenom, "Status": "Vacataire", "Grade": "Médecin"}.get(h, "") for h in heads])
    gone = f"{ws.cell(3, heads.index('Nom') + 1).value} {ws.cell(3, heads.index('Prenom') + 1).value}"
    corr = [c.value for c in ws[4]]                              # 3.34.2 (D-150) : même nom, CIN corrigée dans le SI
    ws.cell(4, heads.index("N CNIE") + 1).value = "ZZ777777"
    twin = f"{corr[heads.index('Nom')]} {corr[heads.index('Prenom')]}"
    ws.delete_rows(3)                                            # 3.34.1 (D-149) : absent de l'extrait → reste actif
    for nom, prenom in (("PARTAGE", "Lina"), ("COMMUN", "Hamid")):   # 3.34.3 (D-151) : même numéro, deux personnes
        ws.append([{"Nom": nom, "Prenom": prenom, "Status": "Vacataire", "N CNIE": "XXXX"}.get(h, "") for h in heads])
    path = os.path.join(dl, "BDD professeurs (fictif).xlsx")
    wb.save(path)
    os.utime(path, (time.time() - 30, time.time() - 30))
    expect(wc.locator("#wt-busy")).to_have_count(0, timeout=60_000)
    page.fill("#wt-folder", "")
    page.check("#wt-dl")
    wc.locator("button", has_text="Enregistrer").click()
    expect(wc).to_contain_text("Nouvel extrait des professeurs")
    page.click("a[data-tab=accueil]")
    page.click("a[data-tab=imports]")
    found = page.locator("#sx-found")
    expect(found).to_contain_text("BDD professeurs (fictif).xlsx")
    page.evaluate("() => window.scrollTo(0, 0)")
    shot(page, "67_extrait_repere")
    page.click("#sx-open")
    q = page.locator("#sx-questions")
    expect(q).to_contain_text("NOUVELLE Samira", timeout=60_000)
    expect(q.locator("tr", has_text=twin)).to_contain_text("CIN différente (•••")
    q.locator("tr", has_text="NOUVELLE Samira").locator("label", has_text="Même personne").click()
    expect(page.locator(".sx-shared").first).to_contain_text("PARTAGE Lina")
    q.scroll_into_view_if_needed()
    shot(page, "68_meme_personne")
    page.click("#si-commit")
    page.locator(".modal .actions button", has_text="Importer quand même").click()
    rep = page.locator("#si-report")
    expect(rep.locator("tr", has_text="NOUVELE Samira")).to_contain_text("profil « NOUVELLE Samira »", timeout=120_000)
    expect(rep.locator("tr", has_text="TOUTNEUF Aya")).to_contain_text("+ 1 fichier(s) rattaché(s)")
    for nom in ("PARTAGE Lina", "COMMUN Hamid"):
        expect(rep.locator("tr", has_text=nom)).to_contain_text("Nouveau")
    expect(rep.locator("tr", has_text=gone)).to_contain_text("Absent de l'extrait (reste actif)")
    etats = page.evaluate("async () => (await (await fetch('/api/teachers/lookup?q=')).json()).map((t) => t.status)")
    assert "sorti" not in etats, etats
    expect(rep).to_contain_text("la lecture de leurs dossiers a été lancée")
    expect(page.locator("#new-profiles tbody tr", has_text="TOUTNEUF Aya")).to_have_count(0)
    expect(page.locator("#sx-found")).to_have_count(0)
    expect(page.locator(".nav a[data-tab=imports] .nav-count")).to_have_count(0)
    expect(page.locator("#import-report .ir-new")).to_have_count(0)
    rep.evaluate("e => e.scrollIntoView({ block: 'start' })")
    shot(page, "69_compte_rendu_extrait")
    with page.expect_download() as d:
        rep.locator("a", has_text="Exporter (Excel)").click()
    assert d.value.suggested_filename.startswith("Compte_rendu_SI_"), d.value.suggested_filename
    page.goto(page.url.split("#")[0] + "#/enseignants")          # 3.35 (D-153) : badge, bandeau de la fiche, carte
    expect(page.locator("#grid .badge.doublon").first).to_be_attached(timeout=60_000)
    page.goto(page.url.split("#")[0] + "#/imports?doublons=1")
    tw = page.locator("#dup-card")
    line = tw.locator("tbody tr", has_text=twin)
    expect(line).to_have_count(1, timeout=60_000)
    expect(line).to_contain_text("CIN différente (•••")
    shot(page, "70_fiches_en_double")
    line.locator("a").first.click()
    expect(page.locator("#twin-banner")).to_contain_text(twin)
    shot(page, "71_fiche_en_double")
    page.go_back()
    line.locator("input").check()
    page.click("#dup-same")
    page.locator(".modal .actions button", has_text="Réunir").click()
    expect(page.locator(".toast.ok", has_text="1 personne(s) réunie(s)")).to_be_visible(timeout=60_000)
    expect(line).to_have_count(0)
    expect(rep.locator("tr", has_text=twin)).to_have_count(1, timeout=60_000)      # deux lignes tant que la réponse n'est pas là
    expect(rep.locator("tr", has_text=twin)).to_contain_text("Profil relié au SI")
    os.remove(path)
    for _ in range(300):                                        # lecture terminée avant la suite
        j = page.evaluate("async () => (await (await fetch('/api/jobs/current')).json())")
        if j.get("state") not in ("en attente", "en cours", "en pause"):
            return
        page.wait_for_timeout(1000)


def main(url, work, zip_for_server=None, legacy=False):
    from playwright.sync_api import expect, sync_playwright
    os.makedirs(os.path.join(work, "captures"), exist_ok=True)
    si, z, liste = fixtures(work)
    z2, si2 = fixtures_reserve(work)
    import zipfile
    cv = _pdf_texte(os.path.join(work, "_cv35.pdf"), ["CURRICULUM VITAE", "Nom : NOUVEAU", "Prenom : Profil",
                                                    "Experience professionnelle", "Formation", "Langues"])
    vrac1 = _pdf_texte(os.path.join(work, "Attestation_vrac_fictive.pdf"), ["ATTESTATION DE TRAVAIL", "Le Dr NOUVEAU Profil (fictif)"])
    vrac2 = _pdf_texte(os.path.join(work, "Diplome_vrac_fictif.pdf"), ["DIPLOME DE DOCTORAT EN MEDECINE", "NOUVEAU Profil (fictif)"])
    z3 = os.path.join(work, "piece_non_lue_fictive.zip")
    rib = _pdf_texte(os.path.join(work, "_rib35.pdf"), ["RELEVE D'IDENTITE BANCAIRE (FICTIF)", "Titulaire : PROFIL-MODIFIE NOUVEAU"])
    with zipfile.ZipFile(z3, "w") as zf:
        zf.write(cv, "Divers/E100099.pdf")
        zf.write(rib, "RIB/Profil-Modifie NOUVEAU.pdf")         # prénom avant nom : rattachement signalé (3.5.1)
    os.remove(cv)
    os.remove(rib)
    problems = []
    shots = []

    def shot(page, name):
        p = os.path.join(work, "captures", name + ".png")
        # notifications masquées sur les captures (sauf quand elles sont le sujet), pour le guide d'utilisation
        keep = name in ("11_fiche_correction_validation",)
        page.evaluate("k => { const t = document.getElementById('toasts'); if (t && !k) t.style.visibility = 'hidden'; }",
                      keep)
        page.screenshot(path=p)
        page.evaluate("() => { const t = document.getElementById('toasts'); if (t) t.style.visibility = ''; }")
        shots.append(p)

    with sync_playwright() as pw:
        exe = os.environ.get("CHROMIUM") or "/opt/pw-browsers/chromium-1243/chrome-linux64/chrome"
        browser = pw.chromium.launch(executable_path=exe if os.path.exists(exe) else None)
        ctx = browser.new_context(viewport={"width": 1366, "height": 768}, device_scale_factor=2, locale="fr-FR",
                                  accept_downloads=True, reduced_motion="reduce")
        page = ctx.new_page()
        # requêtes encore en cours (diagnostic d'une attente « networkidle » dépassée)
        pending = {}
        page.on("request", lambda r: pending.__setitem__(id(r), (time.time(), r.method, r.url, r.resource_type)))
        page.on("requestfinished", lambda r: pending.pop(id(r), None))
        page.on("requestfailed", lambda r: pending.pop(id(r), None))

        def idle():
            try:
                page.wait_for_load_state("networkidle")
            except Exception:
                now = time.time()
                print("requêtes en cours :", [(round(now - t), m, u, k) for t, m, u, k in pending.values()], flush=True)
                raise
        # pendant le déplacement des données, l'application répond « patientez » (503) : voulu. Les réponses et le
        # message de la console arrivent parfois juste après la fin du déplacement : 5 s de marge, pour le 503 seul.
        moving = [False, 0.0]

        def in_move():
            return moving[0] or time.time() - moving[1] < 5
        page.on("console", lambda m: problems.append(f"console {m.type}: {m.text}")
                if m.type == "error" and not (in_move() and "status of 503" in m.text) else None)
        page.on("pageerror", lambda e: problems.append(f"erreur JS : {e}"))
        page.on("response", lambda r: problems.append(f"HTTP {r.status} {r.url}")
                if r.status >= 500 and not (in_move() and r.status == 503) else None)
        # une image remplacée avant la fin de son chargement est abandonnée par le navigateur (ERR_ABORTED) : normal
        page.on("requestfailed", lambda r: problems.append(f"requête échouée {r.url} ({r.failure})")
                if "/api/events" not in r.url and "ERR_ABORTED" not in (r.failure or "") else None)

        # 1. première connexion
        page.goto(url)
        page.fill("#pw1", PASSWORD)
        page.fill("#pw2", PASSWORD)
        shot(page, "01_creation_compte")
        page.click("text=Créer mon compte")
        expect(page.locator(".code-box")).to_be_visible()
        shot(page, "02_code_de_secours")
        page.click("text=J'ai noté mon code")
        # 3.5 : la rubrique Accueil est le premier écran (invite à importer l'extrait SI tant que rien n'est importé)
        expect(page.locator("h1.home-title", has_text="Commençons par l'extrait SI")).to_be_visible()
        page.click("a[data-tab=tableau-de-bord]")
        expect(page.locator("h1", has_text="Tableau de bord")).to_be_visible()
        expect(page.locator(".notice", has_text="Aucun enseignant pour ce filtre")).to_be_visible()
        page.click("a[data-tab=imports]")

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
        for titre in ("Qualité de l'extrait SI", "Reprise de votre fichier de l'ancienne version (v1.8)"):
            expect(page.locator("h2", has_text=titre)).to_be_visible()      # toutes les cartes de l'onglet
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
        page.locator(".modal button", has_text="Annuler").click()
        expect(page.locator("h2", has_text="Fichiers non attribués (1)")).to_be_visible()
        shot(page, "06_fichiers_rattaches")
        # qualité de l'extrait SI : la ligne « . . » est proposée (cochée) et exclue définitivement
        q = page.locator("div.card", has=page.locator("h2", has_text="Qualité de l'extrait SI"))
        expect(q.locator("td", has_text="identité invalide")).to_be_visible()
        q.locator("button", has_text="Exclure définitivement la sélection").click()
        page.locator(".modal button", has_text="Exclure définitivement").click()
        expect(page.locator(".toast.ok", has_text="fiche(s) exclue(s)")).to_be_visible()
        expect(q.locator("summary", has_text="Exclusions mémorisées (1)")).to_be_visible()
        shot(page, "06b_qualite_extrait_si")
        page.click("a[data-tab=traitement]")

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
        # clic sur la cellule du nom : le centre de la ligne peut tomber sur une poignée de redimensionnement de colonne
        page.locator(".tabulator-row", has_text="Nadia").first.locator(".tabulator-cell").first.click()
        # fiche enseignant (phase 2) : valeurs, visionneuse, source surlignée du contrat
        expect(page.locator("h1", has_text="FICTIF Nadia")).to_be_visible()
        row = page.locator("table.valeurs tr", has_text="Contrat")
        expect(row).to_contain_text("Oui – signé et légalisé")
        row.locator("button[title='Voir la pièce source']").click()
        expect(page.locator(".hl-sig")).to_be_visible(timeout=120_000)
        expect(page.locator(".hl-legal")).to_be_visible()
        page.wait_for_function("() => { const i = document.querySelector('.viewer img'); "
                               "return i && i.complete && i.naturalWidth > 0; }")
        page.wait_for_timeout(800)                                  # défilement vers la zone surlignée
        shot(page, "10_fiche_visionneuse_signature")
        # correction refusée (clé RIB fausse) puis correction acceptée, puis validation
        rib = page.locator("table.valeurs tr", has_text="RIB").first
        rib.locator("button[title='Corriger']").click()
        rib.locator("input").first.fill("011780000012345678901299")
        rib.locator("button", has_text="Enregistrer").click()
        expect(page.locator(".toast.error", has_text="Clé RIB invalide")).to_be_visible()
        rib.locator("button", has_text="Annuler").click()
        sect = page.locator("table.valeurs tr", has_text="Privé/public")
        sect.locator("button[title='Corriger']").click()
        sect.locator("select").select_option("Privé")
        sect.locator("button", has_text="Enregistrer").click()
        expect(page.locator("table.valeurs tr", has_text="Privé/public")).to_contain_text("corrigé le")
        page.click("text=✓ Valider le dossier")
        page.locator(".modal textarea").fill("Dossier fictif contrôlé")
        page.locator(".modal button", has_text="Valider").click()
        # 3.7 (A3) : le tampon « Validé » se pose, puis le dossier suivant de la liste s'ouvre ; retour avec K
        expect(page.locator(".stamp")).to_be_attached()
        shot(page, "11a_fiche_tampon_valide")
        expect(page.locator(".toast", has_text="Dossier suivant").last).to_be_visible()
        expect(page.locator(".fiche-left h1")).not_to_contain_text("Nadia")
        page.wait_for_timeout(500)
        page.keyboard.press("k")
        expect(page.locator(".fiche-left h1")).to_contain_text("Nadia")
        expect(page.locator(".notice", has_text="Validé le")).to_be_visible()
        shot(page, "11_fiche_correction_validation")
        # 3.14 : relance de l'OCR de ce seul dossier depuis la fiche ; la validation et la correction restent
        page.click("#reprocess-one")
        expect(page.locator(".toast.ok", has_text="Dossier relu et recalculé")).to_be_visible(timeout=180_000)
        expect(page.locator(".notice", has_text="Validé le")).to_be_visible()
        # 3.16 (D-124) : statut Militaire proposé ; le secteur corrigé en « Privé » rend l'autorisation non requise
        sect = page.locator("table.valeurs tr", has_text="Privé/public")
        sect.locator("button[title='Corriger']").click()
        expect(sect.locator("select option", has_text="Militaire")).to_have_count(1)
        sect.locator("button", has_text="Annuler").click()
        aut = page.locator("table.valeurs tr", has_text="Autorisation 20").first
        expect(aut).to_contain_text(re.compile(r"non requise \(secteur privé\)", re.I))
        shot(page, "11b_autorisation_non_requise")
        page.click("a[data-tab=enseignants]")
        expect(page.locator(".tabulator-row", has_text="Nadia").first).to_contain_text("Validé")

        # 6. export « Format modèle OCR »
        page.click("a[data-tab=exports]")
        ocr_card = page.locator("div.card", has=page.locator("h2", has_text="Format modèle OCR"))
        ocr_card.locator("label", has_text="Adresse mail").locator("input").check()
        with page.expect_download(timeout=120_000) as dl:
            page.click("text=Télécharger le fichier Excel")
        out = os.path.join(work, "export_format_modele_OCR.xlsx")
        dl.value.save_as(out)
        shot(page, "12_export")
        from openpyxl import load_workbook
        ws = load_workbook(out).worksheets[0]
        hdr = [c.value for c in ws[2]]
        assert hdr[2] == " Departement d'attache" and hdr[3] == "Grade" and hdr[-1] == "SI – Adresse mail", hdr
        assert ws.max_row == 2 + 7
        # reprise d'un fichier au format v1.8 (ici l'export qu'on vient de produire) : écran de confirmation
        page.click("a[data-tab=imports]")
        page.set_input_files("#mig-file", out)
        page.click("text=Analyser le fichier")
        expect(page.locator("h2", has_text="Reprise du fichier v1.8 – à confirmer")).to_be_visible()
        expect(page.locator(".kpi", has_text="lignes")).to_contain_text("7")
        shot(page, "12b_reprise_v18")
        page.locator("button", has_text="Abandonner").last.click()
        expect(page.locator("h2", has_text="Reprise de votre fichier de l'ancienne version (v1.8)")).to_be_visible()

        # 7. périodes et autorisations (v2.1) : liste d'activité, suivi, autorisations par année
        page.click("a[data-tab=periodes]")
        expect(page.locator("h2", has_text="Autorisations")).to_be_visible()
        expect(page.locator("#annee-cour")).to_have_value("2026-2027")
        page.set_input_files("#act-file", liste)
        page.click("text=Lire la liste")
        expect(page.locator("h2", has_text="Liste d'activité – réglages")).to_be_visible()
        shot(page, "13_liste_activite_reglages")
        page.click("text=Continuer : voir le récapitulatif")
        expect(page.locator("h2", has_text="Récapitulatif – mode « compléter »")).to_be_visible()
        page.click("text=Valider la liste")
        expect(page.locator(".kpi.clic").nth(0)).to_contain_text("5")      # année : 4 au S1 + 1 au S2
        expect(page.locator(".kpi.clic").nth(1)).to_contain_text("4")      # S1
        aut = page.locator("div.card", has=page.locator("h2", has_text="Autorisations"))
        expect(aut.locator("td", has_text="Autorisation 2026-2027 présente")).to_be_visible()
        expect(aut.locator("td", has_text="année antérieure seulement (2025-2026)")).to_be_visible()
        shot(page, "14_periodes_et_autorisations")
        page.locator(".kpi.clic").nth(1).click()                     # « actifs » du S1 → liste filtrée
        expect(page.locator(".tabulator-row").first).to_be_visible(timeout=30_000)
        assert page.locator(".tabulator-row").count() == 4, page.locator(".tabulator-row").count()
        # clic sur la cellule du nom : le centre de la ligne peut tomber sur une poignée de redimensionnement de colonne
        page.locator(".tabulator-row", has_text="Youssef").first.locator(".tabulator-cell").first.click()
        expect(page.locator("h1", has_text="FICTIF Youssef")).to_be_visible()
        expect(page.locator(".fiche-left")).to_contain_text("Autorisation 2026-2027 présente")
        expect(page.locator(".fiche-left")).to_contain_text("2026-2027 S1")
        shot(page, "15_fiche_autorisation_periode")

        # tableau de bord (phase 3) : indicateurs, graphiques, indicateur cliqué → grille filtrée, PDF
        page.click("a[data-tab=tableau-de-bord]")
        expect(page.locator("h2", has_text="Priorités")).to_be_visible()
        page.wait_for_function("() => document.querySelectorAll('.chart-box canvas').length >= 5")
        page.wait_for_timeout(500)
        expect(page.locator("button.kpi[data-kpi=actifs] b")).to_have_text("4")          # période en cours (S1)
        shot(page, "19_tableau_de_bord")
        page.screenshot(path=os.path.join(work, "captures", "19b_tableau_de_bord_complet.png"), full_page=True)
        # 3.3 : analyses (entonnoir, conformité, Pareto…) et matrice des départements, pour le guide
        page.locator("h2", has_text="Entonnoir de traitement").scroll_into_view_if_needed()
        page.evaluate("() => { document.querySelector('.dash-grid').scrollIntoView({block: 'start'}); window.scrollBy(0, -96); }")
        page.wait_for_timeout(300)
        shot(page, "19c_tableau_de_bord_analyses")
        # 3.9 (D-115) : lecture correcte par champ ; peu de dossiers validés ici → note explicative, pas de faux taux
        fb = page.locator(".chart-card", has=page.locator("h2", has_text="Lecture correcte par champ"))
        expect(fb).to_be_visible()
        expect(fb.locator(".chart-note")).to_contain_text("au moins 10 dossiers validés")
        page.evaluate("() => { document.querySelector('table.heatmap').closest('.card').scrollIntoView({block: 'start'}); window.scrollBy(0, -96); }")
        page.wait_for_timeout(300)
        shot(page, "19d_matrice_departements")
        page.evaluate("() => window.scrollTo(0, 0)")
        with page.expect_download(timeout=120_000) as dl:
            page.click("text=Exporter en PDF")
        pdf = os.path.join(work, "tableau_de_bord.pdf")
        dl.value.save_as(pdf)
        import fitz
        doc = fitz.open(pdf)
        assert "Tableau de bord" in doc[0].get_text() and sum(len(p.get_images()) for p in doc) >= 5
        page.locator("button.kpi[data-kpi=actifs]").click()
        expect(page.locator(".kpi-banner", has_text="Enseignants")).to_be_visible()
        expect(page.locator(".tabulator-row").first).to_be_visible(timeout=30_000)
        assert page.locator(".tabulator-row").count() == 4, page.locator(".tabulator-row").count()
        shot(page, "20_indicateur_vers_grille")
        page.click("text=Retirer ce filtre")

        # export personnalisé (phase 3) : modèle « Paie » → CSV, masquage, enregistrement d'un modèle
        page.click("a[data-tab=exports]")
        expect(page.locator("h2", has_text="Export personnalisé")).to_be_visible()
        page.select_option("#exp-tpl", label="Dossiers incomplets")
        expect(page.locator("#exp-name")).to_have_value("Dossiers incomplets")
        page.select_option("#exp-format", "csv")
        page.select_option("#exp-kpi", "")
        page.locator(".exp-avail label", has_text="Banque").first.locator("input").check()
        shot(page, "21_export_personnalise")
        with page.expect_download(timeout=120_000) as dl:
            page.click("#exp-go")
        csvp = os.path.join(work, "export_personnalise.csv")
        dl.value.save_as(csvp)
        import csv as _csv
        with open(csvp, encoding="utf-8-sig") as fh:
            lines = list(_csv.reader(fh, delimiter=";"))
        assert lines[0][0] == "Nom" and lines[0][-1] == "Banque" and len(lines) == 1 + 4, lines[:2]
        page.fill("#exp-name", "Mon modèle fictif")
        page.click("text=Enregistrer comme nouveau modèle")
        expect(page.locator(".toast.ok", has_text="Modèle « Mon modèle fictif » enregistré")).to_be_visible()
        expect(page.locator("#exp-tpl option:checked")).to_have_text("Mon modèle fictif")

        # partages (phase 3) : activer, créer un lien, l'ouvrir comme un collègue, révoquer
        page.click("a[data-tab=partages]")
        expect(page.locator("h2", has_text="Partage sur le réseau local")).to_be_visible()
        page.click("#share-on")
        expect(page.locator(".badge", has_text="Partage actif")).to_be_visible(timeout=20_000)
        page.fill("#sh-recipient", "Collègue fictif")
        page.locator("label", has_text="Fiches enseignants").locator("input").check()
        page.click("#sh-create")
        link = page.locator("#sh-link").input_value()
        shot(page, "22_lien_de_partage")
        page.locator(".modal button", has_text="J'ai copié le lien").click()
        import re as _re
        local = _re.sub(r"^http://[^/:]+", "http://127.0.0.1", link)
        guest = ctx.browser.new_context(viewport={"width": 1366, "height": 768}, device_scale_factor=2, locale="fr-FR",
                                        reduced_motion="reduce")
        gp = guest.new_page()
        gp.on("pageerror", lambda e: problems.append(f"erreur JS (partage) : {e}"))
        gp.goto(local)
        expect(gp.locator("h1", has_text="Partage en lecture seule")).to_be_visible()
        expect(gp.locator(".kpi").first).to_be_visible()
        gp.wait_for_timeout(500)
        shot(gp, "23_partage_vu_par_un_collegue")
        gp.locator(".share-tabs button", has_text="Liste des enseignants").click()
        expect(gp.locator("table.simple tbody tr")).to_have_count(4)
        assert "ZZ10000" not in gp.content()                                     # CIN masquées
        gp.locator("table.simple tbody tr", has_text="Youssef").click()
        expect(gp.locator("h1", has_text="FICTIF Youssef")).to_be_visible()
        shot(gp, "24_partage_fiche")
        page.reload()
        expect(page.locator("h2", has_text="Liens créés (1)")).to_be_visible()
        page.locator("button", has_text="Journal").click()
        expect(page.locator(".modal td", has_text="Fiches enseignants").first).to_be_visible()
        page.locator(".modal button", has_text="Fermer").click()
        page.locator("button.danger", has_text="Révoquer").click()
        page.locator(".modal button", has_text="Révoquer").click()
        expect(page.locator(".badge", has_text="révoqué")).to_be_visible()
        gp.goto(local)
        expect(gp.locator("h1", has_text="Lien indisponible")).to_be_visible()
        guest.close()
        page.click("text=Désactiver le partage")
        expect(page.locator(".badge", has_text="Partage désactivé")).to_be_visible(timeout=20_000)
        # instantané protégé : fichier HTML chiffré, ouvert hors application (file://)
        page.fill("#sn-title", "Instantané fictif")
        page.fill("#sn-pw", "mot de passe fictif 2026")
        page.fill("#sn-pw2", "mot de passe fictif 2026")
        with page.expect_download(timeout=120_000) as dl:
            page.click("#sn-go")
        snap = os.path.join(work, "instantane_protege.html")
        dl.value.save_as(snap)
        shot(page, "25_partages")
        sp = ctx.browser.new_context(viewport={"width": 1366, "height": 768}, device_scale_factor=2,
                                     locale="fr-FR", reduced_motion="reduce").new_page()
        sp.on("pageerror", lambda e: problems.append(f"erreur JS (instantané) : {e}"))
        sp.goto("file://" + snap)
        sp.fill("#pw", "mauvais mot de passe")
        sp.click("#go")
        expect(sp.locator("#msg")).to_contain_text("Mot de passe incorrect", timeout=30_000)
        sp.fill("#pw", "mot de passe fictif 2026")
        sp.click("#go")
        expect(sp.locator("h1", has_text="Instantané fictif")).to_be_visible(timeout=30_000)
        expect(sp.locator("#tb tr")).to_have_count(4)
        shot(sp, "26_instantane_dechiffre")
        sp.context.close()

        # À traiter : files d'anomalies, ignorer avec motif obligatoire
        page.click("a[data-tab=a-traiter]")
        expect(page.locator("h2", has_text="Files d'anomalies")).to_be_visible()
        page.locator(".kpi.clic", has_text="Pièces manquantes").click()
        first = page.locator("table.simple tbody tr").first
        expect(first).to_be_visible()
        first.locator("button", has_text="Ignorer…").click()
        page.locator(".modal button", has_text="Enregistrer").click()
        expect(page.locator(".toast.error", has_text="motif est obligatoire")).to_be_visible()
        first.locator("button", has_text="Ignorer…").click()
        page.locator(".modal textarea").fill("Pièces demandées au vacataire (fictif)")
        page.locator(".modal button", has_text="Enregistrer").click()
        expect(page.locator(".kpi.clic", has_text="Pièces manquantes")).to_contain_text("ignorée")
        shot(page, "16_a_traiter")

        # sauvegardes
        page.click("a[data-tab=parametres]")
        page.click("button[data-sub=sauvegardes]")
        expect(page.locator("p", has_text="Automatiques toutes les 3 minutes")).to_be_visible()      # v3.4.1
        page.click("text=Sauvegarder maintenant")
        expect(page.locator(".toast.ok", has_text="Sauvegarde faite")).to_be_visible()
        # 3.5.2 : sauvegarde complète avec les pièces, préparée en arrière-plan, puis téléchargée en flux
        page.check("#bk-pieces")
        page.click("#bk-export")
        expect(page.locator("#bk-download")).to_be_visible(timeout=120_000)
        expect(page.locator(".export-box code")).to_contain_text("_avec_pieces.cdsave")
        with page.expect_download(timeout=120_000) as dl:
            page.click("#bk-download")
        assert dl.value.suggested_filename.endswith("_avec_pieces.cdsave"), dl.value.suggested_filename
        expect(page.locator(".export-box .bk-full-result")).to_contain_text("Sauvegarde vérifiée, restaurable")   # 3.32
        shot(page, "17_sauvegardes")
        # 3.32 (D-145) : vérification automatique lancée à la main, puis contrôle d'un ancien fichier .cdsave
        page.click("#bk-verify")
        expect(page.locator("#bk-check .ok-notice")).to_contain_text("Sauvegarde vérifiée, restaurable", timeout=120_000)
        expect(page.locator("#bk-check")).to_contain_text("Pièces enregistrées sur ce PC")
        assert page.locator("#bk-pieces-bad").count() == 0
        shot(page, "62_verification_sauvegardes")
        old = os.path.join(work, "ancienne.cdsave")
        dl.value.save_as(old)
        page.set_input_files("#bk-check-file", old)
        page.fill("#bk-check-secret", "mauvais mot de passe")
        page.click("#bk-check-run")
        expect(page.locator(".notice.error", has_text="incorrect")).to_be_visible(timeout=60_000)
        page.fill("#bk-check-secret", PASSWORD)
        page.click("#bk-check-run")
        res = page.locator("div.bk-full-result")
        expect(res).to_contain_text("contrôlée(s) une par une", timeout=120_000)
        res.scroll_into_view_if_needed()
        shot(page, "63_verifier_un_fichier")
        os.remove(old)

        # paramètres (phase 4) : référentiel des grades (ajout, version, retour à l'origine), apparence
        page.click("a[data-tab=parametres]")
        page.click("button[data-sub=general]")
        expect(page.locator("h2", has_text="Port local")).to_be_visible()
        shot(page, "27_parametres_general")
        page.click("button[data-sub=referentiels]")
        expect(page.locator("h2", has_text="Table des grades")).to_be_visible()
        page.click("#grade-add")
        page.locator(".ref-table tbody tr").last.locator("input").first.fill("Grade fictif de démonstration")
        page.fill("#ref-comment", "Essai du guide (fictif)")
        page.click("#ref-save")
        expect(page.locator(".toast.ok", has_text="Nouvelle version enregistrée")).to_be_visible()
        page.locator(".ref-tools input[type=search]").fill("fictif de dém")
        expect(page.locator("td.rule.none")).to_be_visible()
        shot(page, "28_referentiel_grades")
        page.locator("tr", has_text="Valeurs d'origine").locator("button", has_text="Revenir à cette version").click()
        page.locator(".modal button", has_text="Revenir").click()
        expect(page.locator(".toast.ok", has_text="Version rétablie")).to_be_visible()
        idle()                                                    # page redessinée après le retour à la version d'origine
        page.select_option("#ref-kind", "keywords")
        expect(page.locator("h2", has_text="Tester le classement")).to_be_visible()
        page.locator("textarea").fill("RELEVE D'IDENTITE BANCAIRE - code banque - cle RIB")
        page.locator("button", has_text="Tester").click()
        expect(page.locator("p", has_text="Type retenu")).to_contain_text("RIB")
        shot(page, "29_referentiel_mots_cles")
        page.click("button[data-sub=apparence]")
        page.locator("input[value=sombre]").check()
        page.click("#ap-save")
        expect(page.locator("html[data-theme=sombre]")).to_have_count(1)
        shot(page, "30_apparence_theme_sombre")
        page.locator("input[value=clair]").check()
        page.click("#ap-save")
        expect(page.locator("html[data-theme=sombre]")).to_have_count(0)
        # thèmes au choix (D-109) : aperçu dès le clic, gardé après « Enregistrer », retour à Majorelle
        for skin in ("merzouga", "tadelakt"):
            page.locator(f"input[name=ap-skin][value={skin}]").check()
            expect(page.locator(f"html[data-skin={skin}]")).to_have_count(1)
            page.click("#ap-save")
            expect(page.locator(".toast.ok", has_text="Apparence enregistrée").last).to_be_visible()
            shot(page, f"30b_theme_{skin}")
        page.locator("input[name=ap-skin][value=majorelle]").check()
        page.click("#ap-save")
        expect(page.locator("html[data-skin=majorelle]")).to_have_count(1)

        # journal des opérations (3.1) : annuler une correction → la validation qui en dépend est proposée avec elle,
        # puis rétablir ; historique sur la fiche
        page.click("a[data-tab=operations]")
        expect(page.locator("h1", has_text="Journal des opérations")).to_be_visible()
        corr = page.locator("table.ops tbody tr", has_text="Privé/public » – FICTIF Nadia").first
        expect(corr).to_be_visible()
        shot(page, "31_journal_operations")
        corr.locator("button[data-act=undo]").click()
        expect(page.locator(".modal .notice.warn", has_text="1 opération(s) plus récente(s)")).to_be_visible()
        expect(page.locator(".modal li", has_text="Validation du dossier – FICTIF Nadia")).to_be_visible()
        shot(page, "32_annulation_dependances")
        page.locator(".modal button", has_text="Annuler les 2 opérations").click()
        expect(page.locator(".toast.ok", has_text="2 opération(s) annulée(s)")).to_be_visible()
        top = page.locator("table.ops tbody tr").first
        expect(top).to_contain_text("Annulation : Correction « Privé/public » – FICTIF Nadia")
        nadia = page.evaluate("async () => (await (await fetch('/api/teachers/lookup?q=Nadia')).json())[0].id")
        f = page.evaluate(f"async () => (await (await fetch('/api/teachers/{nadia}')).json()).values.secteur")
        assert f != "Privé", f
        top.locator("button[data-act=undo]", has_text="Rétablir").click()
        page.locator(".modal button", has_text="Rétablir").click()
        expect(page.locator(".toast.ok", has_text="rétablie")).to_be_visible()
        f = page.evaluate(f"async () => (await (await fetch('/api/teachers/{nadia}')).json()).values.secteur")
        assert f == "Privé", f
        page.evaluate(f"() => {{ location.hash = '#/fiche?id={nadia}'; }}")
        expect(page.locator(".notice", has_text="Validé le")).to_be_visible()
        page.locator("#fiche-ops summary").click()
        expect(page.locator("#fiche-ops table.ops tbody tr").first).to_be_visible()
        page.locator("#fiche-ops").scroll_into_view_if_needed()
        shot(page, "33_fiche_operations")

        # 3.17 (D-126) : revue rapide par lot — un champ, l'extrait de la pièce, Entrée enregistre ; annulable au journal
        page.click("a[data-tab=revue]")
        expect(page.locator("h1", has_text="Revue rapide")).to_be_visible()
        summ = page.evaluate("async () => (await (await fetch('/api/review/summary')).json())")
        assert summ, "aucune valeur à vérifier dans les dossiers fictifs"
        k = page.locator(".kpi[data-field]").first                 # compteurs de l'écran (filtre global appliqué)
        expect(k).to_be_visible()
        count = int(k.locator("b").inner_text())
        k.click()
        expect(page.locator(".revue h2")).to_contain_text(f"1 / {count}")
        page.wait_for_function("() => { const i = document.querySelector('.rv-zone img'); "
                               "return (i && i.complete && i.naturalWidth > 0) || document.querySelector('.rv-zone .notice'); }",
                               timeout=120_000)
        shot(page, "33b_revue_rapide")
        page.locator(".revue h2").click()                         # aucun champ actif : raccourcis de la revue
        if page.locator("select#rv-value").count():               # verdict : rien n'est présélectionné
            page.keyboard.press("Enter")
            expect(page.locator(".toast.error", has_text="Choisissez le verdict")).to_be_visible()
            page.locator(".revue h2").click()
            page.keyboard.press("1")
        page.keyboard.press("Enter")
        expect(page.locator(".toast.ok", has_text="Valeur")).to_be_visible()
        n = page.evaluate("async () => (await (await fetch('/api/review/summary')).json())")
        assert sum(x["count"] for x in n) == sum(x["count"] for x in summ) - 1, (summ, n)
        page.click("a[data-tab=operations]")
        last = page.locator("table.ops tbody tr").first
        expect(last).to_contain_text("Correction")
        last.locator("button[data-act=undo]").click()
        page.locator(".modal button", has_text="Annuler l'opération").click()
        expect(page.locator(".toast.ok", has_text="annulée")).to_be_visible()
        n = page.evaluate("async () => (await (await fetch('/api/review/summary')).json())")
        assert n == summ, (summ, n)

        # 3.18 (D-127) : relances — pièces à fournir, lettres FR + AR, suivi « en attente », annulable au journal
        page.click("a[data-tab=relances]")
        expect(page.locator("h1", has_text="Relances")).to_be_visible()
        rl = page.evaluate("async () => (await (await fetch('/api/relances')).json()).items")
        assert rl, "aucun dossier fictif à relancer"
        expect(page.locator("table.rl-table tbody tr").first).to_be_visible()     # filtre global appliqué à l'écran
        # 3.37 (D-155) : la scolarité d'abord — état numéroté (aperçu, enregistrement, Excel et PDF), suivi, annulation
        expect(page.locator("input[name=rl-dest][value=scolarite]")).to_be_checked()
        page.click("#rl-prepare")
        dlg = page.locator(".modal")
        expect(dlg).to_contain_text("pièce(s) à fournir")
        with page.expect_download(timeout=120_000) as dl:
            dlg.locator("button", has_text="Aperçu PDF").click()
        assert "PROJET" in dl.value.suggested_filename, dl.value.suggested_filename
        shot(page, "73_etat_scolarite")
        dlg.locator("button", has_text="Enregistrer l'état").click()
        es = page.locator("#rl-etats tbody tr").first
        expect(es).to_contain_text("ES-", timeout=30_000)
        expect(es).to_contain_text("En attente")
        for fmt, sig in (("Excel", b"PK"), ("PDF", b"%PDF")):
            with page.expect_download(timeout=120_000) as dl:
                es.locator("button", has_text=fmt).click()
            out = os.path.join(work, "etat_scolarite." + fmt.lower())
            dl.value.save_as(out)
            with open(out, "rb") as fh:
                assert fh.read(len(sig)) == sig
        expect(page.locator("table.rl-table tbody tr").first).to_contain_text("Signalé à la scolarité")
        shot(page, "74_etats_transmis")
        page.evaluate("""async () => {
            const tok = (await (await fetch('/api/session')).json()).csrf;
            const hd = {'Content-Type': 'application/json', 'X-CSRF-Token': tok, 'X-Requested-With': 'cd'};
            const op = (await (await fetch('/api/operations?kind=relance')).json()).rows[0];
            await fetch(`/api/operations/${op.id}/undo`, {method: 'POST', headers: hd, body: JSON.stringify({ids: [op.id]})}); }""")
        page.locator("input[name=rl-dest][value=enseignants]").check()
        expect(page.locator("#rl-etats")).to_have_count(0)
        expect(page.locator("button", has_text="Lettres PDF")).to_be_visible()
        expect(page.locator("table.rl-table tbody tr").first).to_contain_text("Jamais relancé")
        shown = page.locator("table.rl-table tbody tr").count()
        assert page.locator(".kpi[data-show=tous] b").inner_text() == str(shown) and 0 < shown <= len(rl), (shown, len(rl))
        page.locator(".rl-lang", has_text="العربية").locator("input").check()
        row = page.locator("table.rl-table tbody tr").first
        tid = int(row.get_attribute("data-id"))
        row.locator("input[type=checkbox]").check()
        with page.expect_download(timeout=120_000) as dl:
            page.locator("button", has_text="Lettres PDF").click()
        out = os.path.join(work, "relance.pdf")
        dl.value.save_as(out)
        with open(out, "rb") as fh:
            assert fh.read(5) == b"%PDF-"
        expect(page.locator(".toast.ok", has_text="relance enregistrée")).to_be_visible()
        expect(page.locator(f"table.rl-table tr[data-id='{tid}'] .rl-state")).to_have_text("En attente")
        shot(page, "33c_relances")
        page.evaluate(f"() => {{ location.hash = '#/fiche?id={tid}'; }}")
        card = page.locator("#relances-card")
        expect(card.locator("tbody tr").first).to_contain_text("en attente")
        expect(card.locator("tbody tr").first).to_contain_text("FR, AR")
        card.scroll_into_view_if_needed()
        shot(page, "33d_fiche_relance")
        page.click("a[data-tab=operations]")
        last = page.locator("table.ops tbody tr").first
        expect(last).to_contain_text("Relance par lettre")
        last.locator("button[data-act=undo]").click()
        page.locator(".modal button", has_text="Annuler l'opération").click()
        expect(page.locator(".toast.ok", has_text="annulée").last).to_be_visible(timeout=15_000)
        for _ in range(30):              # un toast « annulée » plus ancien peut être encore affiché (lent sous Wine)
            rl2 = page.evaluate("async () => (await (await fetch('/api/relances')).json()).items")
            if rl2 == rl:
                break
            page.wait_for_timeout(500)
        assert rl2 == rl, (rl, rl2)

        # 3.25 (D-134) : boucle relance → réception — relance tracée (courriel), puis une des pièces demandées arrive
        # (correction fictive « CV : Oui ») : réponse partielle, relance n° 2 proposée avec les seules pièces manquantes
        page.goto(url + "/#/relances?vue=tous")                 # dossiers visibles avec le filtre global en cours
        expect(page.locator("table.rl-table tbody tr").first).to_be_visible(timeout=30_000)
        shown = [int(x) for x in page.locator("table.rl-table tbody tr").evaluate_all(
            "rs => rs.map((r) => r.dataset.id)")]
        loop = page.evaluate("""async (shown) => {
            const tok = (await (await fetch('/api/session')).json()).csrf;
            const hd = {'Content-Type': 'application/json', 'X-CSRF-Token': tok, 'X-Requested-With': 'cd'};
            const items = (await (await fetch('/api/relances')).json()).items;
            const x = items.find((i) => shown.includes(i.teacher_id) && i.items.length >= 2
                && (i.items.includes('cv') || i.items.includes('diplome')));
            if (!x) return {x: null, items: items.map((i) => i.items)};
            const fld = x.items.includes('cv') ? 'cv' : 'diplome_ok';
            const m = await fetch(`/api/relances/mail/${x.teacher_id}`, {method: 'POST', headers: hd,
                body: JSON.stringify({langs: ['fr']})});
            const c = await fetch(`/api/teachers/${x.teacher_id}/overrides`, {method: 'POST', headers: hd,
                body: JSON.stringify({field: fld, value: 'Oui', comment: 'e2e : pièce reçue (fictif)'})});
            return {x, fld, tok, mail: m.status, corr: c.status}; }""", shown)
        print("boucle de relance :", {k: loop.get(k) for k in ("fld", "mail", "corr")}, loop.get("items"))
        assert loop["x"] and loop["mail"] == 200 and loop["corr"] == 200, loop
        lt = loop["x"]["teacher_id"]
        st = page.evaluate(f"async () => (await (await fetch('/api/relances')).json()).items.find((i) => i.teacher_id === {lt})")
        print("suivi après réception :", {k: st.get(k) for k in ("stage", "rang", "items")})
        page.goto(url + "/#/relances?vue=suivante&dest=enseignants")
        r2 = page.locator(f"table.rl-table tr[data-id='{lt}']")
        expect(r2.locator(".rl-state")).to_have_text("Réponse partielle", timeout=30_000)
        expect(r2.locator("button", has_text="Lettre (relance n° 2)")).to_be_visible()
        expect(page.locator(".kpi.clic.actif", has_text="À relancer de nouveau")).to_be_visible()
        shot(page, "53_relance_reponse_partielle")
        home = page.evaluate("async () => (await (await fetch('/api/home')).json()).todo")
        assert any(t["key"] == "relance_suivante" and t["n"] >= 1 for t in home), home
        undo_rl = page.evaluate("""async (m) => {
            const hd = {'Content-Type': 'application/json', 'X-CSRF-Token': m.tok, 'X-Requested-With': 'cd'};
            const op = (await (await fetch('/api/operations?kind=relance')).json()).rows[0];
            const u = await fetch(`/api/operations/${op.id}/undo`, {method: 'POST', headers: hd,
                body: JSON.stringify({ids: [op.id]})});
            await fetch(`/api/teachers/${m.x.teacher_id}/overrides/${m.fld}`, {method: 'DELETE', headers: hd});
            return u.status; }""", loop)
        assert undo_rl == 200, undo_rl
        rl3 = page.evaluate("async () => (await (await fetch('/api/relances')).json()).items")
        assert rl3 == rl, (rl, rl3)

        # 3.3 : rattachement manuel d'un fichier non attribué (le choix d'une suggestion ne doit plus vider la liste)
        page.click("a[data-tab=imports]")
        un = page.locator("div.card", has=page.locator("h2", has_text="Fichiers non attribués"))
        expect(un.locator("h2")).to_contain_text("(1)")
        pick = un.locator("tbody tr").first.locator(".tpicker input")
        pick.fill("SANS")
        page.wait_for_function("() => [...document.querySelectorAll('.tpicker datalist option')].some(o => o.value.startsWith('SANS Fichier'))")
        pick.fill("SANS Fichier – Pharmacie")                      # = choisir la suggestion (événement « input »)
        page.wait_for_timeout(400)
        un.locator("tbody tr").first.locator("button", has_text="Rattacher").click()
        expect(page.locator(".toast.ok", has_text="Fichier rattaché")).to_be_visible()
        expect(un.locator("h2")).to_contain_text("(0)")

        # 3.3 : reclasser une page depuis la fiche, puis ajouter une pièce directement sur le champ « CV »
        youssef = page.evaluate("async () => (await (await fetch('/api/teachers/lookup?q=Youssef')).json())[0].id")
        page.evaluate(f"() => {{ location.hash = '#/fiche?id={youssef}'; }}")
        expect(page.locator("h1", has_text="FICTIF Youssef")).to_be_visible()
        cv = page.locator("table.valeurs tr", has=page.locator("td", has_text="CV")).first
        expect(cv).to_contain_text("Non")
        page.locator("table.valeurs tr", has_text="Contrat").first.locator("button[title='Voir la pièce source']").click()
        expect(page.locator("#reclass-type")).to_be_visible(timeout=60_000)
        page.wait_for_function("() => { const i = document.querySelector('.viewer img'); return i && i.complete && i.naturalWidth > 0; }")
        page.wait_for_timeout(800)
        page.select_option("#reclass-type", "CV")
        page.click("#reclass-go")
        expect(page.locator(".toast.ok", has_text="Pièce reclassée")).to_be_visible(timeout=60_000)
        expect(page.locator("table.valeurs tr", has=page.locator("td", has_text="CV")).first).to_contain_text("Oui")
        expect(page.locator(".page-btn.forced").first).to_be_visible()
        shot(page, "34_reclassement_page")
        page.select_option("#reclass-type", "auto")
        page.click("#reclass-go")
        expect(page.locator("table.valeurs tr", has=page.locator("td", has_text="CV")).first).to_contain_text("Non", timeout=30_000)
        page.locator("table.valeurs tr", has=page.locator("td", has_text="CV")).first.locator("button[title='Ajouter la pièce manquante pour ce champ']").click()
        page.set_input_files("#add-piece-file", os.path.join(CONTRATS, "Contrat_ESSAI_Omar_ar.pdf"))
        shot(page, "35_ajout_piece_champ")
        page.locator(".modal button", has_text="Ajouter et lire").click()
        expect(page.locator(".toast.ok", has_text="Pièce lue")).to_be_visible(timeout=180_000)
        expect(page.locator("table.valeurs tr", has=page.locator("td", has_text="CV")).first).to_contain_text("Oui", timeout=30_000)

        # 3.4 : aperçu d'un fichier non attribué, liste qui ne remonte plus après une action, mise en réserve (seul et par
        # sélection), lecture de fond du contenu (CIN reconnu → rattaché ; nom et prénom → proposé puis confirmé), import SI
        # suivant → rattachement automatique depuis la réserve
        page.click("a[data-tab=imports]")
        un = page.locator("div.card", has=page.locator("h2", has_text="Fichiers non attribués"))
        expect(un.locator("h2")).to_contain_text("(0)")
        with page.expect_file_chooser() as fc:
            page.click("text=Choisir un fichier ZIP…")
        fc.value.set_files(z2)
        expect(un.locator("h2")).to_contain_text("(23)", timeout=120_000)
        try:                                                       # proposition de traitement (dossiers incomplets)
            page.locator(".modal h2", has_text="Lancer le traitement").wait_for(timeout=10_000)
            page.locator(".modal button", has_text="Annuler").click()
        except Exception:
            pass
        sc = un.locator(".un-scroll")
        sc.evaluate("e => { e.scrollTop = e.scrollHeight; }")
        page.wait_for_timeout(300)
        top = sc.evaluate("e => e.scrollTop")
        assert top > 100, top
        un.locator("tbody tr", has_text="INCONNU Personne 18").locator("button", has_text="Réserve").click()
        expect(page.locator(".toast.ok", has_text="Fichier mis en réserve")).to_be_visible()
        expect(un.locator("h2")).to_contain_text("(22)")
        after = sc.evaluate("e => e.scrollTop")
        assert after > top - 90, (top, after)                     # la liste ne remonte plus en haut
        un.locator("tbody tr", has_text="ABSENT Futur").locator("button", has_text="Aperçu").click()
        expect(page.locator(".preview-panel .pv-title")).to_contain_text("ABSENT Futur")
        page.wait_for_function("() => { const i = document.querySelector('.preview-panel img'); return i && i.complete && i.naturalWidth > 0; }",
                               timeout=60_000)
        page.wait_for_timeout(300)
        shot(page, "36_apercu_fichier_non_attribue")
        page.click("#pv-reserve")
        expect(page.locator(".toast.ok", has_text="Fichier mis en réserve").last).to_be_visible()   # le précédent peut rester affiché
        expect(page.locator(".preview-panel .pv-title")).to_contain_text("attestation_2026_10")   # passe au suivant
        expect(un.locator("h2")).to_contain_text("(21)")
        page.keyboard.press("Escape")
        expect(page.locator(".preview-panel")).to_have_count(0)
        un.locator("thead input[type=checkbox]").check()
        un.locator("button", has_text="Mettre en réserve la sélection").click()
        page.fill("#reserve-motif", "absents de l'extrait SI (fictif)")
        page.locator(".modal button", has_text="Mettre en réserve").click()
        expect(un.locator("h2")).to_contain_text("(0)")
        res = page.locator("div.card", has=page.locator("h2", has_text="Réserve ("))
        expect(res.locator("h2")).to_contain_text("(23)")
        for _ in range(80):                                       # lecture de fond (aucun traitement en cours)
            st_txt = res.locator(".res-status").inner_text()
            if "arrière-plan" not in st_txt and "(22)" in res.locator("h2").inner_text():
                break
            page.wait_for_timeout(3000)
            res.locator("button", has_text="Actualiser").click()
            page.wait_for_timeout(500)
        expect(res.locator(".res-status")).to_contain_text("22 / 22")                    # tout est lu
        expect(res.locator("h2")).to_contain_text("(22)")                                # CIN reconnu : rattaché
        prop = res.locator(".proposal", has_text="ESSAI Omar")
        expect(prop).to_contain_text("nom et prénom trouvés dans le contenu lu")
        res.locator(".res-recent summary").click()
        expect(res.locator(".res-recent")).to_contain_text("FICTIF Nadia")
        expect(res.locator(".res-recent")).to_contain_text("n° de CIN trouvé dans le contenu lu")
        res.locator("h2").scroll_into_view_if_needed()
        shot(page, "37_reserve_correspondances")
        prop.locator("button", has_text="Confirmer").click()
        expect(page.locator(".toast.ok", has_text="Fichier rattaché à ESSAI Omar")).to_be_visible()
        expect(res.locator("h2")).to_contain_text("(21)")
        page.set_input_files("#si-file", si2)
        page.click("text=Lire le fichier")
        page.click("text=Continuer : voir les écarts")
        expect(page.locator("h2", has_text="Écarts avec l'import précédent")).to_be_visible()
        page.click("text=Valider l'import")
        expect(page.locator(".toast.ok", has_text="Réserve : 1 fichier(s) rattaché(s) automatiquement")).to_be_visible(timeout=60_000)
        expect(page.locator(".modal h2", has_text="Lancer le traitement")).to_be_visible(timeout=60_000)
        page.locator(".modal button", has_text="Annuler").click()
        expect(res.locator("h2")).to_contain_text("(20)")
        res.locator(".res-recent summary").click()
        expect(res.locator(".res-recent")).to_contain_text("ABSENT Futur")
        expect(res.locator(".res-recent")).to_contain_text("nom ET prénom dans le nom du fichier")

        # 3.5 : accueil, profil ajouté à la main, nom modifié, statut par période, pièce changée d'enseignant,
        # extraction, pièce jamais lue (pages, type imposé → lecture puis recalcul), rotation centrée
        page.click("a[data-tab=accueil]")
        expect(page.locator(".home-ring")).to_have_count(4)
        expect(page.locator(".home-section h2", has_text="À faire maintenant")).to_be_visible()
        expect(page.locator(".camp-step")).to_have_count(6)          # 3.37 (D-155) : parcours de campagne
        nv = page.locator(".camp-step[data-step='4'] .camp-left").inner_text()
        print("parcours de campagne :", page.locator(".camp-step .camp-left").all_inner_texts())
        shot(page, "39_accueil")
        page.locator(".camp-head").scroll_into_view_if_needed()
        shot(page, "72_parcours_campagne")
        page.locator(".camp-step[data-step='4'] a.btn").click()
        expect(page.locator(".kpi-banner")).to_contain_text("À vérifier puis valider")
        nk = page.evaluate("""async () => { const f = JSON.parse(sessionStorage.getItem('cd-filtres') || '{}');
            return (await (await fetch('/api/teachers?kpi=a_verifier&periode=' + (f.periode || ''))).json()).length; }""")
        assert nv.startswith(f"{nk} ") or (nk == 0 and nv == "Rien à vérifier"), (nv, nk)
        page.click("a[data-tab=enseignants]")
        page.click("#add-teacher")
        page.fill("#nt-nom", "NOUVEAU")
        page.fill("#nt-prenom", "Profil")
        page.fill("#nt-cin", "ZZ100099")
        page.fill("#nt-departement", "Médecine")
        shot(page, "40_ajout_enseignant")
        page.locator(".modal button", has_text="Créer le profil").click()
        expect(page.locator("h1", has_text="NOUVEAU Profil")).to_be_visible()
        page.click("#rename-teacher")
        page.fill("#rn-prenom", "Profil-Modifié")
        page.locator(".modal button", has_text="Enregistrer").click()
        expect(page.locator("h1", has_text="NOUVEAU Profil-Modifié")).to_be_visible()
        page.click("#period-status")
        row = page.locator(".period-table tbody tr.en-cours").first
        row.get_by_role("button", name="Actif", exact=True).click()
        expect(row).to_contain_text("imposé")
        shot(page, "41_statut_par_periode")
        page.locator(".modal button", has_text="Fermer").click()
        youssef = page.evaluate("async () => (await (await fetch('/api/teachers/lookup?q=Youssef')).json())[0].id")
        page.evaluate(f"() => {{ location.hash = '#/fiche?id={youssef}'; }}")
        expect(page.locator("#piece-move")).to_be_visible()
        page.wait_for_timeout(600)
        page.click("#extract-pieces")
        with page.expect_download() as dl:
            page.locator(".modal button", has_text="Extraire").click()
        assert dl.value.suggested_filename == "Pieces - FICTIF Youssef.zip", dl.value.suggested_filename
        n0 = page.locator(".viewer select option").count()
        page.click("#piece-move")
        page.fill("#move-to", "NOUVEAU")
        page.wait_for_function("() => [...document.querySelectorAll('.modal datalist option')].some(o => o.value.startsWith('NOUVEAU'))")
        page.fill("#move-to", page.evaluate("() => [...document.querySelectorAll('.modal datalist option')].map(o => o.value).find(x => x.startsWith('NOUVEAU'))"))
        page.wait_for_timeout(300)
        page.locator(".modal button", has_text="Changer d'enseignant").click()
        expect(page.locator(".toast.ok", has_text="Pièce rattachée à l'autre enseignant")).to_be_visible()
        expect(page.locator(".viewer select option")).to_have_count(n0 - 1)
        # pièce jamais lue rattachée au nouveau profil : pages visibles, type imposé → lecture lancée puis recalcul
        nid = page.evaluate("async () => (await (await fetch('/api/teachers/lookup?q=NOUVEAU')).json())[0].id")
        page.click("a[data-tab=imports]")
        un = page.locator("div.card", has=page.locator("h2", has_text="Fichiers non attribués"))
        with page.expect_file_chooser() as fc:
            page.click("text=Choisir un fichier ZIP…")
        fc.value.set_files(z3)
        expect(un.locator("tbody tr", has_text="E100099")).to_be_visible(timeout=60_000)
        try:
            page.locator(".modal h2", has_text="Lancer le traitement").wait_for(timeout=8_000)
            page.locator(".modal button", has_text="Annuler").click()
        except Exception:
            pass
        r = un.locator("tbody tr", has_text="E100099")
        r.locator(".tpicker input").fill("NOUVEAU")
        page.wait_for_function("() => [...document.querySelectorAll('.tpicker datalist option')].some(o => o.value.startsWith('NOUVEAU'))")
        r.locator(".tpicker input").fill(page.evaluate("() => [...document.querySelectorAll('.tpicker datalist option')].map(o => o.value).find(x => x.startsWith('NOUVEAU'))"))
        page.wait_for_timeout(300)
        r.locator("button", has_text="Rattacher").click()
        expect(page.locator(".toast.ok", has_text="Fichier rattaché")).to_be_visible()
        page.evaluate(f"() => {{ location.hash = '#/fiche?id={nid}'; }}")
        expect(page.locator(".unread-banner")).to_be_visible()
        # 3.5.1 : rattachement automatique douteux (prénom avant nom) signalé sur la fiche, à l'accueil, puis confirmé
        db_ = page.locator(".doubt-banner")
        expect(db_).to_contain_text("Profil-Modifie NOUVEAU.pdf")
        expect(db_).to_contain_text("prénom avant nom")
        shot(page, "43_rattachement_a_verifier")
        db_.locator("button", has_text="C'est bien lui").click()
        expect(page.locator(".toast.ok", has_text="Rattachement confirmé")).to_be_visible()
        expect(page.locator(".doubt-banner")).to_have_count(0)
        page.select_option(".viewer select", label="Divers/E100099.pdf (pas encore lue)")
        expect(page.locator(".page-btn", has_text="non lue").first).to_be_visible()
        page.wait_for_function("() => { const i = document.querySelector('.viewer .zv-rot img'); return i && i.complete && i.naturalWidth > 0; }")
        page.locator(".viewer .zv-tools button[title^='Tourner à droite']").click()
        page.wait_for_timeout(400)
        fit = page.evaluate("""() => { const sc = document.querySelector('.viewer .zv-scroll'); const s = sc.getBoundingClientRect();
            const i = document.querySelector('.viewer .zv-rot img').getBoundingClientRect();
            return i.left >= s.left - 1 && i.right <= s.right + 1 && sc.scrollWidth <= sc.clientWidth + 1; }""")
        assert fit, "page tournée hors du cadre"
        shot(page, "42_piece_non_lue_rotation")
        page.select_option("#reclass-type", "CV")
        page.click("#reclass-go")
        expect(page.locator(".toast.ok", has_text="lecture en cours")).to_be_visible(timeout=20_000)
        expect(page.locator(".toast.ok", has_text="Pièces lues")).to_be_visible(timeout=300_000)
        expect(page.locator(".unread-banner")).to_have_count(0)
        expect(page.locator("table.valeurs tr", has=page.locator("td", has_text="CV")).first).to_contain_text("Oui")
        # 3.5.5 : import de pièces en vrac sur le profil, puis lecture OCR proposée et lancée
        nb = page.locator(".viewer select option").count()
        page.click("#bulk-import")
        page.set_input_files("#bulk-files", [vrac1, vrac2])
        shot(page, "44_import_pieces_vrac")
        page.locator(".modal button", has_text="Importer").click()
        expect(page.locator(".modal h2", has_text="Lancer la lecture OCR")).to_be_visible(timeout=60_000)
        page.locator(".modal button", has_text="Lire maintenant").click()
        expect(page.locator(".toast.ok", has_text="Pièces lues")).to_be_visible(timeout=300_000)
        expect(page.locator(".viewer select option")).to_have_count(nb + 2)
        expect(page.locator(".unread-banner")).to_have_count(0)

        # 3.5.3 : supprimer une pièce puis le profil (pièces remises dans les non attribués)
        n1 = page.locator(".viewer select option").count()
        page.click("#piece-delete")
        page.locator(".modal button", has_text="Supprimer").click()
        expect(page.locator(".toast.ok", has_text="Pièce supprimée")).to_be_visible()
        expect(page.locator(".viewer select option")).to_have_count(n1 - 1)
        page.click("#delete-teacher")
        page.fill("#del-motif", "profil d'essai (fictif)")
        page.locator(".modal button", has_text="Supprimer le profil").click()
        expect(page.locator(".toast.ok", has_text="Profil supprimé")).to_be_visible()
        expect(page.locator("h1", has_text="Enseignants")).to_be_visible()

        # 3.19 (D-128) : dossier Drive surveillé — à jour, puis un fichier ajouté signalé, importé et lu en un clic
        drive = os.path.join(work, "Drive synchronisé (fictif)")
        with zipfile.ZipFile(os.path.join(work, "pieces_fictives.zip")) as zf:
            zf.extractall(drive)
        loc = page.evaluate("async () => (await fetch('/api/data-location')).json()")
        seen = ("Z:" + os.path.abspath(drive).replace("/", "\\")) if "\\" in loc["default"] and os.name != "nt" else drive
        page.click("a[data-tab=imports]")
        wc = page.locator("#watch-card")
        page.fill("#wt-folder", seen)
        page.uncheck("#wt-dl")
        wc.locator("button", has_text="Enregistrer").click()
        expect(page.locator(".toast.ok", has_text="Surveillance enregistrée")).to_be_visible()
        expect(wc.locator(".wt-result")).to_contain_text("À jour")
        with open(os.path.join(drive, "FICTIF Youssef", "Contrat_FICTIF_Youssef_both.pdf"), "rb") as a, \
                open(os.path.join(drive, "FICTIF Youssef", "Contrat_FICTIF_Youssef_signe.pdf"), "wb") as b:
            b.write(a.read())
        wc.locator("button", has_text="Vérifier maintenant").click()
        expect(wc.locator(".wt-result")).to_contain_text("1 changement(s)")
        expect(page.locator(".nav a[data-tab=imports] .nav-count")).to_have_text("1")
        line = wc.locator(".wt-list tr", has_text="Contrat_FICTIF_Youssef_signe.pdf")      # 3.28.2 : les deux dates
        expect(line).to_contain_text(re.compile(r"(\d\d/\d\d/\d{4} \d\d:\d\d.*){2}", re.S))
        wc.scroll_into_view_if_needed()
        shot(page, "46_dossier_surveille")
        page.click("#wt-import")
        expect(page.locator(".toast.ok", has_text="Import lancé")).to_be_visible()
        expect(wc.locator(".notice", has_text="lecture de 1 dossier(s) lancée")).to_be_visible(timeout=120_000)
        expect(wc.locator(".wt-result")).to_contain_text("À jour")
        expect(page.locator(".nav a[data-tab=imports] .nav-count")).to_have_count(0)
        for _ in range(300):                                        # lecture du dossier touché terminée
            j = page.evaluate("async () => (await (await fetch('/api/jobs/current')).json())")
            if j.get("state") not in ("en attente", "en cours", "en pause"):
                break
            page.wait_for_timeout(1000)
        assert j.get("scope") == "sélection" and j.get("state") == "terminé", j
        # 3.28.1 (D-138) : compte rendu de l'import — enseignant concerné, pièce reçue, effet de la lecture
        wc.locator("a", has_text="voir le compte rendu").click()
        ir = page.locator("#import-report")
        row = ir.locator("tr", has_text="FICTIF Youssef")
        expect(row).to_be_visible(timeout=30_000)
        expect(row).to_contain_text("nouvelle")
        expect(row).to_contain_text("Contrat_FICTIF_Youssef_signe.pdf")
        expect(row).to_contain_text(re.compile(r"fichier du \d\d/\d\d/\d{4} \d\d:\d\d · arrivé sur ce PC le \d\d/"))
        expect(row).not_to_contain_text("lecture de ces pièces n'est pas encore faite")
        expect(ir.locator("button.chip", has_text="Tous (1)")).to_be_visible()
        ir.evaluate("e => e.scrollIntoView({ block: 'start' })")
        shot(page, "57_compte_rendu_import")
        with page.expect_download() as dl:
            ir.locator("a", has_text="Exporter (Excel)").click()
        assert dl.value.suggested_filename.startswith("Compte_rendu_import_"), dl.value.suggested_filename
        # 3.31 (D-144) : fichier d'une personne sans profil → profil proposé, export Excel, création (nom et prénom)
        with open(os.path.join(drive, "FICTIF Youssef", "Contrat_FICTIF_Youssef_both.pdf"), "rb") as a, \
                open(os.path.join(drive, "NOUVELLE Samira DSH.pdf"), "wb") as b:
            b.write(a.read() + b"\n% autre personne (fictif)\n")
        import fitz  # 3 pages, nom proche d'un enseignant existant
        pdf = fitz.open()
        for t in ("ATTESTATION FICTIVE", "PAGE EN TROP", "SUITE FICTIVE"):
            pdf.new_page().insert_text((80, 120), t, fontsize=26)
        pdf.save(os.path.join(drive, "FICTOF Youssef dossier.pdf"))
        wc = page.locator("#watch-card")
        wc.locator("button", has_text="Vérifier maintenant").click()
        expect(wc.locator(".wt-result")).to_contain_text("2 changement(s)")
        page.click("#wt-import")
        expect(wc.locator(".wt-result")).to_contain_text("À jour", timeout=120_000)
        np = page.locator("#new-profiles")
        row = np.locator("tbody tr", has_text="NOUVELLE Samira DSH.pdf")
        expect(row).to_be_visible(timeout=30_000)
        expect(ir.locator(".ir-new")).to_contain_text("2 enseignant(s) sans profil")
        ir.locator(".ir-new a").click()
        assert "AJOUTS" not in [x.input_value() for x in np.locator(".np-name input").all()]
        shot(page, "60_profils_a_creer")
        row.locator("input[type=checkbox]").check()
        with page.expect_download() as dl:
            page.click("#np-excel")
        assert dl.value.suggested_filename.startswith("Profils_a_creer_"), dl.value.suggested_filename
        # 3.33 (D-147) : une page en trop supprimée depuis l'aperçu, puis fichiers rattachés au profil reconnu (D-146)
        row2 = np.locator("tbody tr", has_text="FICTOF Youssef dossier.pdf")
        row2.locator("button", has_text="Aperçu").click()
        pv = page.locator(".preview-panel")
        pv.locator(".pages-edit").click()
        dg = page.locator(".modal")
        expect(dg.locator(".pg-card")).to_have_count(3)
        for b in dg.locator(".pg-card input:checked").all():
            b.uncheck()
        dg.locator(".pg-card", has_text="Page 2").locator("input").check()
        page.wait_for_function("() => [...document.querySelectorAll('.pg-card img')].every(i => i.naturalWidth > 0)")
        shot(page, "65_pages_d_un_fichier")
        dg.locator("#pg-remove").click()
        expect(dg.locator(".pg-card.off")).to_have_count(1)
        expect(dg.locator(".pg-card input")).to_have_count(2)
        dg.locator(".actions button").click()
        expect(pv.locator(".page-btn", has_text="p.2")).to_have_count(0)
        expect(pv.locator(".page-btn", has_text="p.3")).to_have_count(1)
        pv.locator("button[aria-label=\"Fermer l'aperçu\"]").click()
        page.locator("#new-profiles").evaluate("e => e.scrollIntoView({ block: 'start' })")
        shot(page, "66_rattacher_au_profil_existant")
        row2.locator(".np-to", has_text="FICTIF Youssef").click()
        page.locator(".modal .actions button", has_text="Rattacher").click()
        page.locator(".modal h2", has_text="Lire les pièces maintenant").wait_for()
        page.locator(".modal button", has_text="Annuler").click()
        expect(row2).to_have_count(0)
        out = page.evaluate("""async () => {
          const t = (await (await fetch('/api/teachers/lookup?q=FICTIF Youssef')).json())[0];
          const f = await (await fetch('/api/teachers/' + t.id + '/fiche')).json();
          return f.documents.filter(d => d.rel_path.includes('FICTOF')).map(d => d.removed); }""")
        assert out == [[2]], out
        # 3.33 (D-146) : décision depuis l'aperçu ; ordre corrigé dans l'aperçu, formulaire par-dessus, aperçu toujours là
        row.locator("button", has_text="Aperçu").click()
        pv = page.locator(".preview-panel")
        expect(pv.locator("[aria-label='Nom']")).to_have_value("NOUVELLE")
        expect(pv.locator(".np-read")).to_contain_text(re.compile("ses pièces|pas encore lues"))
        page.wait_for_function("() => { const i = document.querySelector('.preview-panel img'); return i && i.naturalWidth > 0; }",
                               timeout=60_000)
        shot(page, "64_apercu_pour_decider")
        pv.locator("#np-pv-create").click()
        page.locator("#nt-nom").wait_for()
        page.keyboard.press("ArrowRight")                                  # la touche ne change pas de fichier derrière
        expect(pv.locator("[aria-label='Nom']")).to_have_value("NOUVELLE")
        expect(page.locator("#nt-nom")).to_have_value("NOUVELLE")
        expect(page.locator("#nt-prenom")).to_have_value("Samira")
        assert page.locator("#nt-l-departement option").count() > 0
        shot(page, "61_creer_profil")
        page.locator(".modal button", has_text="Créer le profil").click()
        expect(page.locator(".toast.ok", has_text="Profil créé")).to_be_visible()
        if pv.count():                                                     # personne suivante affichée ; fermeture → lecture proposée
            expect(pv.locator("[aria-label='Nom']")).not_to_have_value("NOUVELLE")
            pv.locator("button[aria-label=\"Fermer l'aperçu\"]").click()
        page.locator(".modal h2", has_text="Lire les pièces maintenant").wait_for()
        page.locator(".modal button", has_text="Annuler").click()
        expect(np.locator("tbody tr", has_text="NOUVELLE Samira")).to_have_count(0)
        made_id = page.evaluate("async () => (await (await fetch('/api/teachers/lookup?q=Samira')).json())[0].id")
        docs_ = page.evaluate(f"async () => (await (await fetch('/api/teachers/{made_id}')).json()).documents.map(d => d.rel_path)")
        assert any("NOUVELLE Samira DSH.pdf" in d for d in docs_), docs_
        page.goto(url + f"/#/fiche?id={made_id}")                   # profil complété ensuite sur la fiche
        page.click("#edit-profile")
        page.fill("#nt-departement", "Médecine")
        page.select_option("#nt-grade_si", index=1)
        page.locator(".modal button", has_text="Enregistrer").click()
        expect(page.locator(".toast.ok", has_text="Profil enregistré")).to_be_visible()
        page.click("a[data-tab=imports]")
        wc = page.locator("#watch-card")
        page.fill("#wt-folder", "")                                 # surveillance arrêtée pour la suite
        wc.locator("button", has_text="Enregistrer").click()
        expect(page.locator(".toast.ok", has_text="Surveillance enregistrée").last).to_be_visible()

        # 3.20 (D-129) : propositions tirées des corrections (rien n'est appliqué sans accord) + erreurs fréquentes
        # corrections fictives (valeur lue → corrigée) : la liste des erreurs fréquentes se remplit
        made = page.evaluate("""async () => {
            const tok = (await (await fetch('/api/session')).json()).csrf;
            const hd = {'Content-Type': 'application/json', 'X-CSRF-Token': tok, 'X-Requested-With': 'cd'};
            const rows = await (await fetch('/api/teachers')).json(); const done = [], diag = [];
            for (const r of rows) {
                if (done.length >= 3) break;
                const f = await (await fetch(`/api/teachers/${r.id}/fiche`)).json();
                const fld = ['specialite', 'diplomes', 'etab', 'cv'].find((k) => f.ocr[k] && !(f.corrected || []).includes(k));
                if (!fld) { diag.push(Object.keys(f.ocr).filter((k) => f.ocr[k]).join(',')); continue; }
                const v = fld === 'cv' ? (f.ocr.cv === 'Oui' ? 'Non' : 'Oui') : f.ocr[fld] + ' (corrigé)';
                const rep = await fetch(`/api/teachers/${r.id}/overrides`, {method: 'POST',
                    headers: hd, body: JSON.stringify({field: fld, value: v, comment: 'e2e'})});
                if (rep.ok) done.push([r.id, fld]); else diag.push(fld + ' ' + rep.status + ' ' + (await rep.text()));
            }
            return {ids: done, tok, diag}; }""")
        print("corrections fictives :", made["ids"], made["diag"][:3])
        assert len(made["ids"]) >= 2, made
        page.goto(url + "/#/parametres?onglet=propositions")
        expect(page.locator("h2", has_text="Propositions tirées de vos corrections")).to_be_visible(timeout=120_000)
        expect(page.locator("text=page(s) lue(s)")).to_be_visible()
        lp = page.evaluate("async () => (await (await fetch('/api/learning')).json())")
        print("propositions :", [p["title"] for p in lp["proposals"]], "erreurs :", [e["label"] for e in lp["errors"]])
        expect(page.locator("h2", has_text="Erreurs de lecture fréquentes")).to_be_visible()
        assert lp["errors"], lp["errors"]
        expect(page.locator("td", has_text=lp["errors"][0]["label"]).first).to_be_visible()
        shot(page, "47_propositions")
        page.evaluate("async (m) => { for (const [i, k] of m.ids) await fetch(`/api/teachers/${i}/overrides/${k}`,"
                      " {method: 'DELETE', headers: {'X-CSRF-Token': m.tok, 'X-Requested-With': 'cd'}}); }", made)

        # 3.21 (D-130) : mise à jour en un clic (Paramètres › Mise à jour) ; l'installation elle-même est vérifiée
        # par un essai séparé (mise à jour réussie puis retour automatique à l'ancienne version)
        page.goto(url + "/#/parametres?onglet=mise-a-jour")
        expect(page.locator("h2", has_text="Mise à jour du programme")).to_be_visible(timeout=60_000)
        expect(page.locator("button", has_text="Choisir le fichier")).to_be_visible()
        mj = page.evaluate("async () => (await (await fetch('/api/update')).json())")
        print("mise à jour :", mj["version"], "installable :", mj["can_install"], "trouvées :",
              [c["version"] for c in mj["candidates"]])
        shot(page, "48_mise_a_jour")

        # 3.22 (D-131) : taux horaires par grade (Paramètres › Paiement), puis carte « Prêt pour paiement » (Exports)
        page.goto(url + "/#/parametres?onglet=paiement")
        expect(page.locator("h2", has_text="Taux horaires par grade")).to_be_visible(timeout=60_000)
        rates = page.locator("input.rate")
        for i in range(rates.count()):
            rates.nth(i).fill("250,00")
        page.click("#pay-save")
        expect(page.locator(".toast", has_text="Réglages du paiement enregistrés").last).to_be_visible(timeout=15_000)
        page.goto(url + "/#/exports")
        expect(page.locator("#pay-card h2", has_text="Prêt pour paiement")).to_be_visible(timeout=60_000)
        pv = page.evaluate("async () => (await (await fetch('/api/payment/preview')).json())")
        print("paiement :", pv["totals"], [r["raison"] for r in pv["raisons"]])
        assert not pv["grades_sans_taux"], pv["grades_sans_taux"]
        page.locator("#pay-card").scroll_into_view_if_needed()
        shot(page, "49_pret_pour_paiement")
        if pv["totals"]["n"]:
            for btn, ext in (("#pay-xlsx", ".xlsx"), ("#pay-pdf", ".pdf")):
                with page.expect_download(timeout=120_000) as dl:
                    page.click(btn)
                assert dl.value.suggested_filename.startswith("Etat_paiement_EP-") and dl.value.suggested_filename.endswith(ext)
        else:
            expect(page.locator("#pay-xlsx")).to_be_disabled()

        # 3.23 (D-132) : clôture de l'année (Périodes), archive consultable, puis annulation au journal
        page.goto(url + "/#/periodes")
        an0 = page.evaluate("async () => (await (await fetch('/api/cloture')).json())")
        expect(page.locator("#clo-go")).to_be_visible(timeout=60_000)
        page.click("#clo-go")
        page.fill("#clo-annee", an0["annee"])
        page.locator(".modal button.danger", has_text="Clôturer").click()
        expect(page.locator(".toast", has_text="clôturée").last).to_be_visible(timeout=300_000)
        expect(page.locator("h2", has_text=f"Clôture de l'année {an0['nouvelle']}")).to_be_visible(timeout=60_000)
        page.locator("button", has_text="Consulter").first.click()
        expect(page.locator(".modal h2", has_text=f"Année {an0['annee']}")).to_be_visible()
        expect(page.locator(".modal tbody tr").first).to_be_visible()
        shot(page, "50_archive_annee_cloturee")
        page.locator(".modal button", has_text="Fermer").click()
        with page.expect_download(timeout=120_000) as dl:
            page.locator("button", has_text="Excel").first.click()
        assert dl.value.suggested_filename == f"Archive_annee_{an0['annee']}.xlsx"
        page.locator("#clo-go").scroll_into_view_if_needed()
        shot(page, "51_cloture_annee")
        # 3.29 (D-140) : dans la nouvelle année, les pièces de l'année clôturée sont « reprises »
        page.goto(url + f"/#/fiche?id={youssef}")               # même enseignant qu'à la 3.29 (premier import surveillé)
        cc = page.locator("#carryover-card")
        expect(cc.locator("tr.reprise", has_text="Contrat").first).to_contain_text("reprise")
        cc.evaluate("e => e.scrollIntoView({ block: 'center' })")
        shot(page, "58_pieces_reprises")
        # 3.30 (D-141) : recherche dans le texte des pièces, par l'écran puis par Ctrl K
        page.goto(url + "/#/recherche")
        expect(page.locator("#srch-state")).to_contain_text("consultables", timeout=120_000)
        page.fill("#srch-q", "autorisation vacations")
        page.keyboard.press("Enter")
        hit = page.locator(".srch-hit").first
        expect(hit.locator("mark").first).to_be_visible(timeout=30_000)
        hit.locator(".srch-open").click()
        expect(page.locator(".preview-panel .hl-texte").first).to_be_visible(timeout=60_000)
        page.wait_for_timeout(800)
        shot(page, "59_recherche_pieces")
        page.locator(".preview-panel button[aria-label=\"Fermer l'aperçu\"]").click()
        page.keyboard.press("Control+k")
        page.fill("#cmdk-input", "autorisatiom")                   # faute volontaire : résultat « approchant »
        page.locator("#cmdk-list li", has_text="dans le texte des pièces").click()
        expect(page.locator(".srch-hit .badge", has_text="Approchant").first).to_be_visible(timeout=30_000)
        print("recherche :", page.locator("#srch-out h2").inner_text(), "/", page.locator(".srch-hit").count(), "approchante(s)")
        page.goto(url + "/#/periodes")
        expect(page.locator("#clo-go")).to_be_visible(timeout=60_000)
        undo = page.evaluate("""async () => {
            const tok = (await (await fetch('/api/session')).json()).csrf;
            const ops = await (await fetch('/api/operations?kind=cloture')).json();
            const op = ops.rows[0];
            const r = await fetch(`/api/operations/${op.id}/undo`, {method: 'POST', headers: {'Content-Type': 'application/json',
                'X-CSRF-Token': tok, 'X-Requested-With': 'cd'}, body: JSON.stringify({ids: [op.id]})});
            return {status: r.status, annee: (await (await fetch('/api/cloture')).json()).annee}; }""")
        print("clôture :", an0["annee"], "→", an0["nouvelle"], "; annulée :", undo)
        assert undo["status"] == 200 and undo["annee"] == an0["annee"], undo

        # 3.24 (D-133) : contrôles de cohérence — même RIB (corrections fictives) dans deux dossiers → « À traiter »
        same = page.evaluate("""async () => {
            const tok = (await (await fetch('/api/session')).json()).csrf;
            const hd = {'Content-Type': 'application/json', 'X-CSRF-Token': tok, 'X-Requested-With': 'cd'};
            // dossiers lus (résultat OCR) et dans le périmètre des anomalies (vacataires actifs)
            const an = await (await fetch('/api/anomalies?state=toutes')).json(); const out = [];
            for (const id of [...new Set(an.map((a) => a.teacher_id))]) {
                if (out.length >= 2) break;
                const f = await (await fetch(`/api/teachers/${id}/fiche`)).json();
                if (!f.computed_at) continue;
                const r = {id};
                const rep = await fetch(`/api/teachers/${r.id}/overrides`, {method: 'POST', headers: hd,
                    body: JSON.stringify({field: 'rib', value: '007450000012345678909918', comment: 'e2e cohérence'})});
                out.push([r.id, rep.status]);
            }
            return {ids: out, tok}; }""")
        print("même RIB (fictif) :", same["ids"])
        assert all(s == 200 for _i, s in same["ids"]), same
        aq = page.evaluate("async () => (await (await fetch('/api/anomalies?type=rib_partage&state=ouverte')).json())")
        print("file « même RIB » :", [(x["teacher_id"], x["state"]) for x in aq])
        assert len(aq) == 2, (aq, page.evaluate("async () => (await (await fetch('/api/anomalies/summary')).json()).rib_partage"))
        page.goto(url + "/#/a-traiter")
        expect(page.locator("h2", has_text="Files d'anomalies")).to_be_visible(timeout=60_000)
        k = page.locator(".kpi.clic", has_text="Même RIB qu'un autre enseignant")
        k.click()                                           # l'écran suit le filtre (période…) : au moins un des deux
        expect(page.locator("h2", has_text="Même RIB qu'un autre enseignant (")).to_be_visible(timeout=30_000)
        expect(page.locator("table.simple tbody tr", has_text="figure aussi dans le dossier").first).to_be_visible()
        shot(page, "52_meme_rib_deux_dossiers")
        page.evaluate("async (m) => { for (const [i] of m.ids) await fetch(`/api/teachers/${i}/overrides/rib`,"
                      " {method: 'DELETE', headers: {'X-CSRF-Token': m.tok, 'X-Requested-With': 'cd'}}); }", same)

        # 3.26 (D-135) : échéances et rappels — calendrier de campagne (dates fictives), carte de l'Accueil, pastille,
        # échéance dépassée en rouge puis reportée (journal), sauvegarde externe confirmée
        import datetime as _dt
        d0 = _dt.date.today()
        page.goto(url + "/#/parametres?onglet=echeances")
        expect(page.locator("h2", has_text="Calendrier de campagne")).to_be_visible()
        for t, dd in (("Dépôt des dossiers (fictif)", d0 - _dt.timedelta(days=2)),
                      ("Commission pédagogique (fictive)", d0 + _dt.timedelta(days=3)),
                      ("État de paiement S2 (fictif)", d0 + _dt.timedelta(days=60))):
            page.fill("#ech-title", t)
            page.fill("#ech-date", dd.isoformat())
            page.click("button:has-text(\"Ajouter l'échéance\")")
            expect(page.locator(".ech-table tbody tr", has_text=t)).to_be_visible()
        expect(page.locator(".ech-table tr.ech-late", has_text="Dépôt des dossiers")).to_be_visible()
        shot(page, "55_calendrier_de_campagne")
        page.click("a[data-tab=accueil]")
        card = page.locator(".home-deadlines")
        expect(card.locator(".ech-item.ko", has_text="Dépôt des dossiers (fictif)")).to_contain_text("dépassée depuis 2 jours")
        expect(card.locator(".ech-item.av", has_text="Commission pédagogique (fictive)")).to_contain_text("dans 3 jours")
        expect(card.locator(".ech-item", has_text="État de paiement S2")).to_have_count(0)        # trop loin
        expect(page.locator(".nav a[data-tab=accueil] .nav-count.ech.late")).to_be_visible(timeout=30_000)
        card.scroll_into_view_if_needed()
        page.wait_for_timeout(400)
        shot(page, "54_accueil_echeances")
        card.locator(".ech-item", has_text="Dépôt des dossiers").locator("button", has_text="Reporter").click()
        page.fill("#ech-new-date", (d0 + _dt.timedelta(days=1)).isoformat())
        page.locator(".modal button", has_text="Reporter").click()
        expect(page.locator(".toast.ok", has_text="Échéance reportée")).to_be_visible()
        expect(card.locator(".ech-item.av", has_text="Dépôt des dossiers (fictif)")).to_contain_text("demain")
        bk = card.locator(".ech-item[data-kind=sauvegarde]")
        if bk.count():
            bk.locator("button", has_text="Copiée hors du PC").click()
            expect(page.locator(".toast.ok", has_text="sauvegarde copiée hors du PC")).to_be_visible()
            expect(card.locator(".ech-item[data-kind=sauvegarde]")).to_have_count(0)
        ops = page.evaluate("async () => (await (await fetch('/api/operations')).json()).rows.slice(0, 3).map((o) => o.label)")
        print("échéances :", ops)
        assert any("Échéance reportée : Dépôt des dossiers (fictif)" in o for o in ops), ops
        # une échéance dépassée reste affichée : les contrôles d'accessibilité (fin du parcours) vérifient aussi le rouge
        late = page.evaluate("""async (d) => { const tok = (await (await fetch('/api/session')).json()).csrf;
            return (await fetch('/api/echeances', {method: 'POST', headers: {'Content-Type': 'application/json',
                'X-CSRF-Token': tok, 'X-Requested-With': 'cd'}, body: JSON.stringify({title: 'Relevé des heures (fictif)',
                date: d})})).status; }""", (d0 - _dt.timedelta(days=1)).isoformat())
        assert late == 200, late

        # 3.27 (D-136) : durées de conservation — rien n'est encore arrivé à échéance (dossiers fictifs de l'année),
        # réglages enregistrés au journal ; l'effacement lui-même est vérifié par tests/app/test_conservation.py
        page.goto(url + "/#/parametres?onglet=conservation")
        expect(page.locator("h2", has_text="À effacer (durée de conservation atteinte)")).to_be_visible()
        expect(page.locator("text=Aucun dossier n'est arrivé au terme de sa durée de conservation.")).to_be_visible()
        expect(page.locator("#cv-pieces")).to_have_value("10")
        page.fill("#cv-archives", "12")
        page.locator("form.card", has=page.locator("h2", has_text="Durées de conservation")).locator(
            "button", has_text="Enregistrer").click()
        expect(page.locator(".toast.ok", has_text="Durées de conservation enregistrées")).to_be_visible()
        expect(page.locator("#cv-archives")).to_have_value("12")
        cv = page.evaluate("async () => (await (await fetch('/api/conservation')).json())")
        assert cv["settings"] == {"pieces_years": 10, "archive_years": 12} and cv["total"] == 0, cv
        ops = page.evaluate("async () => (await (await fetch('/api/operations')).json()).rows.slice(0, 2).map((o) => o.label)")
        assert ops[0] == "Durées de conservation", ops
        page.fill("#cv-archives", "10")
        page.locator("form.card", has=page.locator("h2", has_text="Durées de conservation")).locator(
            "button", has_text="Enregistrer").click()
        expect(page.locator(".toast.ok", has_text="Durées de conservation enregistrées").last).to_be_visible()
        shot(page, "56_conservation")
        page.goto(url + "/#/parametres?onglet=referentiels")
        extrait_telecharge(page, work, si2, shot, seen)
        place_gardee(page, url)

        # 3.15 (D-123) : place occupée + déplacement du dossier des données (dossier à accents), puis diagnostic au
        # nouvel endroit (vrai processus de lecture), puis retour au dossier par défaut
        page.goto(url + "/#/parametres?onglet=emplacement")
        expect(page.locator("#loc-usage tr", has_text="Pièces")).to_be_visible()
        loc = page.evaluate("async () => (await fetch('/api/data-location')).json()")
        sep = "\\" if "\\" in loc["default"] else "/"
        dest = loc["default"].rsplit(sep, 1)[0] + sep + "Données déplacées (essai fictif)"
        page.fill("#loc-target", dest)
        page.click("#loc-verify")
        expect(page.locator("#loc-check .ok-notice")).to_be_visible()
        shot(page, "45_emplacement_des_donnees")
        moving[0] = True
        page.click("#loc-move")
        page.locator(".modal button", has_text="Déplacer").click()
        expect(page.locator(".toast.ok", has_text="Les données sont maintenant")).to_be_visible(timeout=300_000)
        moving[0], moving[1] = False, time.time()
        expect(page.locator("code.bk-path")).to_have_text(dest, timeout=120_000)   # un ancien toast peut rester visible
        expect(page.locator("#loc-back")).to_be_visible()

        # phase 2 (D-113) : diagnostic de l'installation (vrai processus de lecture + Tesseract) et rapport d'incident
        page.goto(url + "/#/parametres?onglet=diagnostic")
        expect(page.locator("#diag-list .diag-item").first).to_be_visible()
        page.click("#diag-run")
        expect(page.locator("#diag-run")).to_have_text("Relancer le diagnostic", timeout=200_000)
        expect(page.locator(".diag-item[data-id=lecture]")).to_have_class(re.compile(r"diag-ok"))
        expect(page.locator(".diag-item.diag-erreur")).to_have_count(0)
        shot(page, "22_diagnostic")
        with page.expect_download(timeout=120_000) as dl:
            page.click("#diag-report")
        rp = os.path.join(work, "rapport_incident.zip")
        dl.value.save_as(rp)
        with zipfile.ZipFile(rp) as zr:
            assert "journal.txt" in zr.namelist()
            blob = "".join(zr.read(n).decode("utf-8") for n in zr.namelist()).lower()
        for s in ("youssef", "salma", "karim", "nadia", "zz100001", "zz100002"):     # noms et CIN fictifs
            assert s not in blob, f"rapport d'incident : « {s} » non masqué"
        page.goto(url + "/#/parametres?onglet=emplacement")
        moving[0] = True
        page.click("#loc-back")
        page.locator(".modal button", has_text="Déplacer").click()
        expect(page.locator(".toast.ok", has_text="Les données sont maintenant")).to_be_visible(timeout=300_000)
        moving[0], moving[1] = False, time.time()
        expect(page.locator("code.bk-path")).to_have_text(loc["default"], timeout=120_000)
        page.click("a[data-tab=enseignants]")
        expect(page.locator(".tabulator-row").first).to_be_visible()

        # 8. journal d'audit
        page.click("a[data-tab=journal]")
        expect(page.locator("td", has_text="import SI validé").first).to_be_visible()      # deux imports (3.4)
        expect(page.locator("td", has_text="correction manuelle").first).to_be_visible()
        expect(page.locator("td", has_text="référentiel modifié").first).to_be_visible()
        expect(page.locator("td", has_text="opération annulée").first).to_be_visible()
        expect(page.locator("td", has_text="déplacement du dossier des données").first).to_be_visible()
        shot(page, "18_journal_audit")
        audit_accessibilite(browser, url, problems)
        browser.close()
    # les refus volontaires (400 : RIB à clé fausse, motif manquant) sont affichés à l'utilisateur : attendus
    real = [p for p in problems if "favicon" not in p and "status of 400" not in p]
    print("captures :", len(shots))
    if real:
        print("PROBLÈMES :\n" + "\n".join(real))
        sys.exit(1)
    print("PARCOURS OK")


# ---------------------------------------------------------------- accessibilité (phase 5, D-116)
SKINS = ["majorelle", "merzouga", "tadelakt"]
VUES_A11Y = ["accueil", "tableau-de-bord", "imports", "traitement", "periodes", "enseignants", "a-traiter", "recherche",
             "exports", "partages", "parametres", "parametres?onglet=emplacement", "operations", "journal"]
# règles graves seulement ; « aria-required-children » sur la grille vient de la bibliothèque Tabulator (balisage interne)
A11Y_TOLERES = {("aria-required-children", "#grid")}


def audit_accessibilite(browser, url, problems):
    """axe-core (outil de test, non livré) sur chaque écran × 3 thèmes × clair / sombre : contrastes, libellés,
    noms des boutons, zones atteignables au clavier. Échec si une alerte « grave » ou « critique » apparaît."""
    axe = open(os.path.join(HERE, "vendor", "axe.min.js"), encoding="utf-8").read()
    ctx = browser.new_context(viewport={"width": 1366, "height": 768}, locale="fr-FR", reduced_motion="reduce",
                              bypass_csp=True)
    page = ctx.new_page()
    page.goto(url)
    page.fill("#pw", PASSWORD)
    page.click("text=Se connecter")
    page.wait_for_selector("nav a[data-tab=accueil]")
    page.evaluate("() => { location.hash = '#/enseignants'; }")
    page.wait_for_selector(".tabulator-row", timeout=60_000)
    page.wait_for_timeout(1500)                      # grille prête au clavier (Wine : premier affichage lent)
    page.locator(".tabulator-row").first.focus()
    page.keyboard.press("Enter")                     # clavier : Entrée sur une ligne ouvre la fiche
    page.wait_for_function("() => location.hash.startsWith('#/fiche?id=')")
    vues = VUES_A11Y + [page.evaluate("() => location.hash.slice(2)")]
    n = 0
    for skin in SKINS:
        for mode in ("clair", "sombre"):
            for v in vues:
                page.evaluate("h => { location.hash = '#/' + h; }", v)
                page.wait_for_timeout(900)
                page.evaluate("([s, m]) => { const r = document.documentElement; r.dataset.skin = s;"
                              " if (m === 'sombre') r.dataset.theme = 'sombre'; else delete r.dataset.theme; }", [skin, mode])
                page.wait_for_timeout(200)
                if not page.evaluate("() => typeof axe !== 'undefined'"):
                    page.add_script_tag(content=axe)
                found = page.evaluate("""async () => (await axe.run(document, { runOnly: { type: 'tag',
                    values: ['wcag2a', 'wcag2aa', 'wcag21aa'] }, resultTypes: ['violations'] })).violations
                    .filter(x => x.impact === 'serious' || x.impact === 'critical')
                    .flatMap(x => x.nodes.map(nd => [x.id, nd.target.join(' '), x.help]))""")
                n += 1
                for rule, target, aide in found:
                    if (rule, target) not in A11Y_TOLERES:
                        problems.append(f"accessibilité {skin}/{mode} #{v.split('?')[0]} : {rule} sur {target} ({aide})")
    ctx.close()
    print(f"accessibilité : {n} écrans contrôlés (3 thèmes × clair / sombre)")


if __name__ == "__main__":
    a = sys.argv[1:]
    zs = a[a.index("--chemin-zip-vu-par-le-serveur") + 1] if "--chemin-zip-vu-par-le-serveur" in a else None
    main(a[0], a[1], zs, legacy="--reprise-v1" in a)
