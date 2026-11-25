"""Présentation de certaines valeurs du SI (sans modifier la donnée enregistrée).

- Téléphone (demande du 25/11/2026) : format international marocain « +212 6 63 04 95 96 ». Le 0 initial perdu
  par Excel (numéro de 9 chiffres) est rétabli sous la forme +212.
- RIB en notation scientifique (« 1,45E+23 ») : chiffres définitivement perdus dans le fichier ; signalé.
"""
import re

_SCI = re.compile(r"^\s*\d+(?:[.,]\d+)?\s*[eE]\s*\+?\s*\d+\s*$")


def phone_intl(v):
    raw = str(v or "").strip()
    if not raw:
        return raw
    d = re.sub(r"\D", "", raw)
    if raw.startswith("+") and d.startswith("212"):
        nat = d[3:]
    elif d.startswith("00212"):
        nat = d[5:]
    elif d.startswith("212") and len(d) == 12:
        nat = d[3:]
    elif len(d) == 10 and d.startswith("0"):
        nat = d[1:]
    elif len(d) == 9 and d[0] in "5678":
        nat = d                                  # 0 initial perdu par Excel
    else:
        return raw                               # numéro étranger ou incomplet : laissé tel quel
    if len(nat) != 9:
        return raw
    return f"+212 {nat[0]} {nat[1:3]} {nat[3:5]} {nat[5:7]} {nat[7:9]}"


def rib_is_scientific(v):
    return bool(_SCI.match(str(v or "")))


RIB_SCI_MSG = "⚠ illisible (Excel l'a converti en « {v} » : chiffres perdus ; exportez l'extrait SI en .xlsx)"


def display_si(raw: dict, mapping: dict) -> dict:
    """Valeurs SI pour l'affichage et les exports : téléphones au format +212, RIB scientifiques signalés."""
    out = dict(raw)
    for h, f in (mapping or {}).items():
        if h not in out:
            continue
        if f == "telephone":
            out[h] = phone_intl(out[h])
        elif f == "rib" and rib_is_scientific(out[h]):
            out[h] = RIB_SCI_MSG.format(v=out[h])
    return out
