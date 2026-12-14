"""Résume un rapport JUnit de pytest en annotations GitHub (::error::), lisibles sans ouvrir les journaux.

  python resume_tests.py rapport.xml [--aucun-saut]   # --aucun-saut : un test sauté (ex. tessdata absent) = échec
"""
import sys
import xml.etree.ElementTree as ET

racine = ET.parse(sys.argv[1]).getroot()
echecs = 0
for cas in racine.iter("testcase"):
    for k in ("failure", "error"):
        e = cas.find(k)
        if e is not None:
            echecs += 1
            msg = (e.get("message") or "").replace("\n", " ")[:300]
            print(f"::error::{cas.get('classname')}.{cas.get('name')} : {msg}")
sautes = 0
for cas in racine.iter("testcase"):
    e = cas.find("skipped")
    if e is not None:
        sautes += 1
        niveau = "error" if "--aucun-saut" in sys.argv else "warning"
        print(f"::{niveau}::Test sauté {cas.get('classname')}.{cas.get('name')} : {(e.get('message') or '')[:200]}")
tot = sum(int(s.get("tests", 0)) for s in racine.iter("testsuite"))
print(f"::notice::{tot} tests, {echecs} en échec, {sautes} sautés")
sys.exit(1 if echecs or (sautes and "--aucun-saut" in sys.argv) else 0)
