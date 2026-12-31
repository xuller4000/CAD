# Urheber: Tristan Glas, © 2026
"""Den besten Werkstoff finden: Die Lastwege werden einmal grob gesucht, dieselbe Form wird dann für jeden aussichtsreichen Werkstoff dimensioniert.
So unterscheiden sich die Massen nur durch den Werkstoff und nicht dadurch, in welchem Tal die Suche gelandet ist."""
import json
from pathlib import Path

import numpy as np

from . import ablauf, fertigung, flaeche, haut, kosten, lastweg, umlage, werkstoffe
from .aufgabe import Aufgabe, lade_netz
from .fkm import Statik as FKM

ARTEN = ("leicht", "preis")
SCHLANK = 0.08      # So stark wächst die Masse mit dem fehlenden Abstand zum Knicken: am Querlenker 0,545 auf 0,66 kg für Faktor 0,45 auf 3


def festigkeit(d, w):
    """Zulässige Spannung des Werkstoffs w nach der Nachweisart der Aufgabe d."""
    if d.get("fkm"):
        return FKM(w, d["fkm"], d.get("ermuedung")).zul
    return w["Rp"] / float(d["werkstoff"].get("sicherheit") or 1.5)


def moegliche(d, liste, geht=lambda d: True):
    """Werkstoffe aus der Datenbank, die zum Verfahren und zum Nachweis passen: Liste aus dict(w = Block für die Aufgabe, zul, preis je kg)."""
    v, aus = (d.get("fertigung") or {}).get("verfahren") or "frei", []
    for e in liste:
        if not fertigung.passt(v, e):
            continue
        q = {**e, **e["stufen"][0]} if e.get("stufen") else e
        w = werkstoffe.fuer_projekt(q, float(d["werkstoff"].get("sicherheit") or 1.5))
        if e.get("stufen"):
            w["dicke"] = q["bis"]
        try:
            zul = float(festigkeit(d, w))
        except (KeyError, ValueError, TypeError, ZeroDivisionError):
            continue
        if zul > 0 and geht({**d, "werkstoff": w}):
            aus.append(dict(w=w, zul=zul, preis=e.get("preis") or kosten.uebliches(w)))
    return aus


def _stueck(d, F, k, kg, menge, lose, eigen):
    """Kosten eines Stücks mit kg Masse. F: Merkmale der groben Form, k: Kandidat."""
    q = kg / k["w"]["rho"] / F["V"]                             # dieselbe Form, nur dicker oder dünner
    F = {**F, "V": F["V"] * q, "A": F["A"] * q**0.5, "dick": F["dick"] * q**0.5}
    v = (d.get("fertigung") or {}).get("verfahren") or "frei"
    namen = [v] if v != "frei" else [n for n in fertigung.VERFAHREN if n != "frei" and fertigung.passt(n, k["w"])]
    preise = []
    for n in namen:
        r = kosten.rechne(n, F, {**k["w"], "preis": k["preis"]}, menge, lose, (eigen or {}).get(n), False)
        if v != "frei" or not r["nein"]:
            preise.append(r["stueck"])
    return min(preise, default=float("inf"))


def auswahl(K, wert, zahl=5, je_gruppe=2):
    """Die zahl besten nach wert(k), höchstens je_gruppe aus einer Werkstoffgruppe. Gleich fest, schwer und teuer heißt gleich gut: Der zweite fällt weg."""
    aus, gruppen, da = [], {}, set()
    for k in sorted(K, key=wert):
        g = k["w"].get("gruppe")
        marke = round(k["zul"], 1), k["w"]["rho"], k["w"]["E"], k["preis"]
        if len(aus) == zahl or gruppen.get(g, 0) == je_gruppe or marke in da:
            continue
        da.add(marke)
        gruppen[g] = gruppen.get(g, 0) + 1
        aus.append(k)
    return aus


def waehle(pfad, ordner, art, liste, menge=100, lose=1, eigen=None, melde=print, merken=None, weiter=lambda x: None, geht=lambda d: True, zellen=110e3, runden=16):
    """art: "leicht" oder "preis". liste: Einträge der Werkstoffdatenbank. weiter(Anteil 0..1) meldet den Fortschritt.
    Rückgabe: (Werkstoffblock des besten, Tabelle aus dict(name, gruppe, zul, masse, kosten, gewaehlt), nach art sortiert)."""
    d = json.loads(Path(pfad).read_text(encoding="utf-8"))
    K = moegliche(d, liste, geht)
    if not K:
        raise ValueError("Kein Werkstoff der Datenbank passt zu diesem Verfahren und Nachweis. Bitte das Verfahren ändern oder den Werkstoff selbst wählen.")
    ordner = Path(ordner)
    ordner.mkdir(parents=True, exist_ok=True)
    tri = lade_netz(Path(pfad).parent / d["bauraum"])
    m = ablauf.massstab(tri)
    V = ablauf.volumen(tri) / m**3
    norm = ordner / "aufgabe_wahl.json"
    vorn = min(K, key=lambda k: k["w"]["rho"] / k["zul"])       # aus dessen Festigkeit entsteht die Form, an der alle gemessen werden
    melde(f"Werkstoffvergleich: {len(K)} Werkstoffe passen, Lastwege mit {vorn['w']['name']}")

    basis = {**d, "massstab": m, "bauraum": str((Path(pfad).parent / d["bauraum"]).resolve())}

    def aufgabe(k):
        e = {**basis, "werkstoff": {**k["w"], "sigma_zul": k["zul"]}}
        norm.write_text(json.dumps(e), encoding="utf-8")
        return e
    e = aufgabe(vorn)
    ablauf.zugrichtung(norm, e, m, 4.6, melde)
    zahl = [0]

    def bild(*a):
        zahl[0] += 1
        weiter(0.6 * min(1.0, zahl[0] / 88))
        if merken:
            merken(*a)
    B, z, _ = lastweg.suche(norm, 0.12 * V * vorn["w"]["rho"] * m**3, 0.975 * vorn["zul"], zellen, h_form=1.2, melde=melde, merken=bild)
    basis = json.loads(norm.read_text(encoding="utf-8"))        # Entformungsrichtung, Gitterlage und Ausläufe gelten für alle
    h = float(z[4])
    g = np.maximum(z[0], -umlage.bohrungen(B, z[0].shape, z[3], h))
    grund = float((g < 0).sum()) * h**3 * m**3                  # mm³ in echter Größe
    P, F_ = flaeche.dreiecke(g, z[3], h)
    F = kosten.merkmale(np.asarray(B.global_(P))[F_], d, (basis.get("fertigung") or {}).get("zug"))
    schaetze = lambda k: grund * (vorn["zul"] / k["zul"])**0.7 * k["w"]["rho"]  # noqa: E731
    wert = (lambda k: schaetze(k)) if art == "leicht" else (lambda k: _stueck(d, F, k, schaetze(k), menge, lose, eigen))
    enge = auswahl(K, wert)
    o = B.g0 + B.h / 2
    f = lastweg.umfuellen(z[0], (z[3], z[4]), (o, B.n, B.h))
    tabelle = []
    for i, k in enumerate(enge):
        weiter(0.6 + 0.4 * i / len(enge))
        aufgabe(k)
        C = Aufgabe(norm, B.h)
        haut.vorbereiten(C)
        st = lastweg.Statik(C)
        st.nur_nachweis()
        try:
            wand, kehle = C.verfahren.dicke(max(lastweg.WAND, 0.6 * C.h)), C.verfahren.kehle(3.0)
            q, verl = lastweg.dimensionieren(C, f, st, 0.93 * k["zul"], wand, kehle, runden, melde=melde)
            kg = min(v["masse"] * max(1.0, v["voll"])**1.5 for v in verl)
            if d.get("knicken"):
                y = lastweg.aufs_feine(C, q, (*z[:4], h), wand, kehle)
                n = umlage.spannungen(C, y[0], y[1], y[3], h, 6.0, ((1.0 if any(a.sitz for a in C.anschluesse) else None, 1.0),), knick=1.0).knick
                if 0 < n < d["knicken"]:
                    kg *= min(1.4, (d["knicken"] / n)**SCHLANK)
        except (RuntimeError, ValueError) as fehler:
            melde(f"{k['w']['name']}: {fehler}")
            continue
        preis = _stueck(d, F, k, kg, menge, lose, eigen)
        tabelle.append(dict(name=k["w"]["name"], gruppe=k["w"].get("gruppe"), zul=k["zul"], masse=kg, kosten=preis if np.isfinite(preis) else None, w=k["w"]))
        melde(f"{k['w']['name']}: rund {kg:.3f} kg" + (f", {preis:.2f} € je Stück" if np.isfinite(preis) else ""))
    if not tabelle:
        raise ValueError("Mit keinem Werkstoff der Datenbank trägt das Teil die Last. Es hilft mehr Bauraum oder weniger Last.")
    tabelle.sort(key=lambda t: t["masse"] if art == "leicht" else t["kosten"] if t["kosten"] is not None else float("inf"))
    w = tabelle[0]["w"]
    tabelle = [{**{a: b for a, b in t.items() if a != "w"}, "gewaehlt": i == 0} for i, t in enumerate(tabelle)]
    melde(f"Am {'leichtesten' if art == 'leicht' else 'günstigsten'} wird es mit {w['name']}")
    norm.unlink(missing_ok=True)
    weiter(1.0)
    return {**w, "auto": art}, tabelle
