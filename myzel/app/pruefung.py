"""Eingaben prüfen, bevor gerechnet wird. Jede Meldung sagt, was fehlt und in welchem Schritt."""
import numpy as np


def _achse(a):
    v = np.asarray(a["achse"], float)
    return v / np.linalg.norm(v)


def pruefe(d):
    """Liste aus dict(art='fehler'|'hinweis', schritt, text)."""
    aus = []

    def sag(art, schritt, text):
        aus.append(dict(art=art, schritt=schritt, text=text))
    an = d.get("anschluesse", [])
    lager, last = [a for a in an if a["typ"] == "lager"], [a for a in an if a["typ"] == "last"]
    if not d.get("bauraum"):
        sag("fehler", "bauraum", "Es ist noch kein Bauraum geladen.")
        return aus
    if len({a["name"] for a in an}) < len(an) or any(not a["name"].strip() for a in an):
        sag("fehler", "anschluesse", "Jede Bohrung braucht einen eigenen Namen.")
    for a in an:
        for k, t in (("radius", "Radius"), ("laenge", "Länge")):
            if not float(a.get(k) or 0) > 0:
                sag("fehler", "anschluesse", f"{a['name']}: {t} muss größer als 0 sein.")
        if not float(a.get("wand", 6) or 0) >= 0:
            sag("fehler", "anschluesse", f"{a['name']}: Die Wandstärke darf nicht negativ sein.")
        if np.linalg.norm(a.get("achse", [0, 0, 0])) < 1e-6:
            sag("fehler", "anschluesse", f"{a['name']}: Die Achse hat keine Richtung.")
    if any(m["art"] == "fehler" for m in aus):
        return aus
    if not lager:
        sag("fehler", "anschluesse", "Mindestens eine Bohrung muss ein Lager sein.")
    if not last:
        sag("fehler", "anschluesse", "Mindestens eine Bohrung muss die Last aufnehmen.")
    if lager:
        # Drehlager halten alle Verschiebungen und die zwei Drehungen quer zur Achse
        p0 = np.asarray(lager[0]["mitte"], float)
        Z, L = [], 1.0
        for a in lager:
            p, v = np.asarray(a["mitte"], float) - p0, _achse(a)
            L = max(L, np.linalg.norm(p))
            H = np.array([[0, p[2], -p[1]], [-p[2], 0, p[0]], [p[1], -p[0], 0]])
            Z += list(np.c_[np.eye(3), H])
            quer = np.eye(3) - (np.outer(v, v) if a.get("dreht", True) else 0)
            Z += list(np.c_[np.zeros((3, 3)), quer * 100])
        if np.linalg.matrix_rank(np.array(Z), tol=1e-3 * L) < 6:
            sag("fehler", "anschluesse", "Das Bauteil kann sich noch drehen: Alle Lager liegen auf einer Achse. Ein zweites Lager auf einer anderen "
                "Achse hilft, oder eines auf „fest eingespannt“ stellen.")
    faelle = d.get("lasten", [])
    if not faelle:
        sag("fehler", "lasten", "Es fehlt ein Lastfall.")
    namen = {a["name"] for a in last}
    for l in faelle:
        if not np.linalg.norm(l.get("kraft", [0, 0, 0])) + np.linalg.norm(l.get("moment", [0, 0, 0])) > 0:
            sag("fehler", "lasten", f"{l['name']}: Kraft und Moment sind null.")
        if not l.get("an") or not set(l["an"]) <= namen:
            sag("fehler", "lasten", f"{l['name']}: Bitte mindestens eine Lastbohrung auswählen.")
    w = d.get("werkstoff", {})
    for k, t in (("E", "E-Modul"), ("rho", "Dichte"), ("sigma_zul", "zulässige Spannung")):
        if not float(w.get(k) or 0) > 0:
            sag("fehler", "werkstoff", f"{t} muss größer als 0 sein.")
    if not 0 <= float(w.get("nu", -1) or 0) < 0.5:
        sag("fehler", "werkstoff", "Die Querkontraktionszahl muss zwischen 0 und 0,5 liegen.")
    if w.get("Rp") and w.get("sigma_zul") and w["sigma_zul"] > w["Rp"]:
        sag("hinweis", "werkstoff", "Die zulässige Spannung liegt über der Streckgrenze.")
    starr = [a["name"] for a in lager + last if not a.get("sitz")]
    if starr and not aus:
        sag("hinweis", "anschluesse", f"Starrer Sitz bei {', '.join(starr)}: Direkt am Bohrungsrand ist die Spannung dort nicht auswertbar, "
            "der Nachweis zählt ab 3 mm Abstand.")
    return aus
