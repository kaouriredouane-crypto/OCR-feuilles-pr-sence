"""PDF de plusieurs pages (3.37, D-155) : aucune ligne de tableau perdue au changement de page. Données fictives."""
import random
import unicodedata


def test_aucune_ligne_perdue_au_changement_de_page():
    import fitz
    from server.services.pdf import html_to_pdf
    rnd = random.Random(5)
    for k in range(60):                                   # sans la correction : environ un document sur deux est tronqué
        n, g = rnd.randint(40, 200), rnd.randint(5, 60)
        rows = [f"<tr><td>{i}</td><td>NOM{i:04d}</td><td>" + "<br/>".join(["• pièce fictive"] * rnd.choice([1, 2, 3, 5, 7]))
                + "</td></tr>" for i in range(n)]
        html = "<h1>Titre</h1>" + "".join("<h2>Groupe</h2><table>" + "".join(rows[a:a + g]) + "</table>"
                                          for a in range(0, n, g))
        d = fitz.open(stream=html_to_pdf(html, landscape=k % 2 == 0), filetype="pdf")
        text = unicodedata.normalize("NFKC", " ".join(p.get_text() for p in d))
        assert [i for i in range(n) if text.count(f"NOM{i:04d}") != 1] == [], (k, n, g)
