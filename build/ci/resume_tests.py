"""Résume un rapport JUnit de pytest en annotations GitHub (::error::), lisibles sans ouvrir les journaux."""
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
tot = sum(int(s.get("tests", 0)) for s in racine.iter("testsuite"))
print(f"{tot} tests, {echecs} en échec")
