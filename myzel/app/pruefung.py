# Urheber: Tristan Glas, © 2026
"""Eingaben prüfen, bevor gerechnet wird. Jede Meldung sagt, was fehlt und in welchem Schritt."""
import numpy as np

from .. import ermuedung, fertigung, fkm


def _achse(a):
    v = np.asarray(a["achse"], float)
    return v / np.linalg.norm(v)


def pruefe(d):
    """Liste aus dict(art='fehler'|'hinweis', schritt, text)."""
    aus = []

    def sag(art, schritt, text):
        aus.append(dict(art=art, schritt=schritt, text=text))

    def offen(schritt, text):
        """Noch nicht ausgefüllt: sperrt die Rechnung, ist aber kein Fehler."""
        aus.append(dict(art="fehler", schritt=schritt, text=text, offen=True))
    an = d.get("anschluesse", [])
    lager, last = [a for a in an if a["typ"] == "lager"], [a for a in an if a["typ"] == "last"]
    if not d.get("bauraum"):
        sag("fehler", "bauraum", "Es ist noch kein Bauraum geladen.")
        return aus
    if len({a["name"] for a in an}) < len(an) or any(not a["name"].strip() for a in an):
        sag("fehler", "anschluesse", "Jeder Anschluss braucht einen eigenen Namen.")
    sperren = [a for a in an if a["typ"] == "sperre"]
    for a in an:
        flaeche = a.get("form") == "flaeche"
        for k, t in (("radius", "Radius"), ("laenge", "Länge")):
            if flaeche and (k == "laenge" or a.get(k) is None):  # ohne Radius ist die ganze Fläche gemeint
                continue
            if not float(a.get(k) or 0) > 0:
                sag("fehler", "anschluesse", f"{a['name']}: {t} muss größer als 0 sein.")
        if not float(a.get("wand", 6) or 0) >= 0:
            sag("fehler", "anschluesse", f"{a['name']}: Die Wandstärke darf nicht negativ sein.")
        if a["typ"] == "sperre" and not float(a.get("wand") or 0) > 0:
            sag("fehler", "anschluesse", f"{a['name']}: Der Abstand muss größer als 0 sein.")
        if np.linalg.norm(a.get("achse", [0, 0, 0])) < 1e-6:
            sag("fehler", "anschluesse", f"{a['name']}: Die Achse hat keine Richtung.")
    if any(m["art"] == "fehler" for m in aus):
        return aus
    if not lager:
        sag("fehler", "anschluesse", "Es fehlt noch ein Lager: Wo wird das Teil festgehalten?")
    if not last:
        sag("fehler", "anschluesse", "Es fehlt noch eine Last: Wo greift die Kraft an?")
    if lager:
        # Drehlager halten alle Verschiebungen und die zwei Drehungen quer zur Achse
        p0 = np.asarray(lager[0]["mitte"], float)
        Z, L = [], 1.0
        for a in lager:
            p, v = np.asarray(a["mitte"], float) - p0, _achse(a)
            L = max(L, np.linalg.norm(p))
            H = np.array([[0, p[2], -p[1]], [-p[2], 0, p[0]], [p[1], -p[0], 0]])
            Z += list(np.c_[np.eye(3), H])
            quer = np.eye(3) - (np.outer(v, v) if a.get("dreht", True) and a.get("form") != "flaeche" else 0)
            Z += list(np.c_[np.zeros((3, 3)), quer * 100])
        if np.linalg.matrix_rank(np.array(Z), tol=1e-3 * L) < 6:
            sag("fehler", "anschluesse", "Das Bauteil kann sich noch drehen: Alle Lager liegen auf einer Achse. Ein zweites Lager auf einer anderen "
                "Achse hilft, oder eines auf „fest eingespannt“ stellen.")
    ganz = {}
    for a in lager + last:
        if a.get("form") == "flaeche" and not a.get("radius") and a.get("flaeche") is not None:
            if a["flaeche"] in ganz:
                sag("fehler", "anschluesse", f"{ganz[a['flaeche']]} und {a['name']} liegen auf derselben ganzen Fläche. Bitte eines davon entfernen oder auf einen Kreis begrenzen.")
            ganz[a["flaeche"]] = a["name"]
    for a in [a for a in an if a["typ"] == "behalten"]:
        if not a.get("radius") and a.get("flaeche") in ganz:
            sag("fehler", "anschluesse", f"{ganz[a['flaeche']]} und {a['name']} liegen auf derselben ganzen Fläche. Unter einem Lager oder einer Last bleibt sie ohnehin stehen, {a['name']} kann weg.")
    for a in sperren:
        if not a.get("radius") and a.get("flaeche") in ganz:
            sag("fehler", "anschluesse", f"{ganz[a['flaeche']]} und {a['name']} liegen auf derselben ganzen Fläche. Vor einer Auflage kann kein Raum frei bleiben.")
    faelle = d.get("lasten", [])
    if not faelle:
        sag("fehler", "lasten", "Es fehlt noch eine Kraft.")
    namen = {a["name"] for a in last}
    for l in faelle:
        if not np.linalg.norm(l.get("kraft", [0, 0, 0])) + np.linalg.norm(l.get("moment", [0, 0, 0])) > 0:
            sag("fehler", "lasten", f"{l['name']}: Kraft und Moment sind null.")
        if not l.get("an") or not set(l["an"]) <= namen:
            sag("fehler", "lasten", f"{l['name']}: Bitte mindestens eine Stelle auswählen, an der die Last angreift.")
    w = d.get("werkstoff", {})
    if not w.get("name") and not w.get("E"):
        offen("werkstoff", "Bitte einen Werkstoff wählen.")
    else:
        for k, t in (("E", "Der E-Modul"), ("rho", "Die Dichte")):
            if not float(w.get(k) or 0) > 0:
                sag("fehler", "werkstoff", f"{t} muss größer als 0 sein.")
        if not d.get("fkm") and not float(w.get("sigma_zul") or 0) > 0:
            if not w.get("sicherheit"):
                offen("werkstoff", "Bitte die Art des Nachweises wählen.")
            else:
                sag("fehler", "werkstoff", "Für die zulässige Spannung fehlt die Streckgrenze.")
    if w.get("E") and not 0 <= float(w.get("nu", -1) or 0) < 0.5:
        sag("fehler", "werkstoff", "Die Querkontraktionszahl muss zwischen 0 und 0,5 liegen.")
    nach_fkm = d.get("fkm")
    if nach_fkm:
        if w.get("gruppe") not in ermuedung.GRUPPEN:
            sag("fehler", "werkstoff", "Für den FKM-Nachweis fehlt die Werkstoffgruppe.")
        elif w["gruppe"] not in fkm.WERTE:
            sag("fehler", "werkstoff", f"Die FKM-Richtlinie gilt nicht für {w.get('name') or 'diesen Werkstoff'}. Bitte „Eigene Sicherheit“ wählen.")
        elif not (float(w.get("Rm") or 0) > 0 and float(w.get("Rp") or 0) > 0):
            sag("fehler", "werkstoff", "Für den FKM-Nachweis fehlt die " + ("Zugfestigkeit." if float(w.get("Rp") or 0) > 0 else "Streckgrenze."))
        elif not float(w.get("A") or 0) > 0:
            sag("hinweis", "werkstoff", "Die Bruchdehnung fehlt. FKM rechnet deshalb wie mit einem spröden Werkstoff, das Teil wird schwerer als nötig.")
        for k, t, a, b in (("js", "Der Lastfaktor", 1, 10), ("kp", "Die plastische Formzahl", 1, 3), ("jges", "Die Gesamtsicherheit", 1, 20)):
            if nach_fkm.get(k) is not None and not a <= float(nach_fkm[k]) <= b:
                sag("fehler", "werkstoff", f"{t} muss zwischen {a} und {b} liegen.")
        if float(nach_fkm.get("kp") or 1) > 1:
            sag("hinweis", "werkstoff", "Mit einer plastischen Formzahl über 1 darf die gerechnete Spannung über die Streckgrenze gehen. Der Wert muss aus einer Traglastrechnung kommen.")
    elif w.get("Rp") and w.get("sigma_zul") and w["sigma_zul"] > w["Rp"]:
        sag("hinweis", "werkstoff", "Die zulässige Spannung liegt über der Streckgrenze.")
    schwingt = False
    for l in faelle:
        R = l.get("R")
        if R is not None and not -1 <= float(R) <= 1:
            sag("fehler", "lasten", f"{l['name']}: Das Lastverhältnis muss zwischen -1 und 1 liegen. Eingetragen wird immer die größere der beiden Lasten.")
        schwingt |= R is not None and float(R) < 1
        if l.get("spiele") is not None and not float(l["spiele"]) >= 1000:
            sag("fehler", "lasten", f"{l['name']}: Unter 1000 Lastwechseln zählt nur die ruhende Festigkeit. Dann bitte „ruhend“ wählen.")
    g = w.get("gruppe")
    eigen = float((d.get("ermuedung") or {}).get("sigma_w") or w.get("sigma_w") or 0) > 0
    if eigen and w.get("Rm") and float(w.get("sigma_w") or 0) > w["Rm"]:
        sag("fehler", "werkstoff", "Die Wechselfestigkeit liegt über der Zugfestigkeit.")
    if schwingt:
        if g not in ermuedung.GRUPPEN:
            sag("fehler", "werkstoff", "Für die schwingende Last fehlt die Werkstoffgruppe.")
        elif g in ermuedung.OHNE and not eigen:
            sag("fehler", "werkstoff", f"Für {w.get('name') or 'diesen Werkstoff'} ist keine Wechselfestigkeit hinterlegt. Bitte beim Werkstoff eintragen oder die Last auf „ruhend“ stellen.")
        elif "sw" not in ermuedung.GRUPPEN[g] and not float(w.get("Rm") or 0) > 0:
            sag("fehler", "werkstoff", "Für die schwingende Last fehlt die Zugfestigkeit.")
        elif g in ermuedung.AUSSERHALB and eigen:
            sag("hinweis", "werkstoff", "Für diesen Werkstoff gibt es keine FKM-Kennwerte. Die Ermüdung rechnet mit der eingetragenen Wechselfestigkeit und vorsichtig angenommenen Beiwerten, das ersetzt keinen Nachweis.")
        elif g in ermuedung.AUSSERHALB:
            sag("hinweis", "werkstoff", "Für diesen Werkstoff gibt es keine FKM-Kennwerte. Die Ermüdung wird mit Versuchswerten aus der Literatur geschätzt, das ersetzt keinen Nachweis.")
    if w.get("Rp") and w.get("Rm") and w["Rm"] < w["Rp"]:
        sag("fehler", "werkstoff", "Die Zugfestigkeit liegt unter der Streckgrenze.")
    k = d.get("knicken")
    if k and float(k) < 1:
        sag("fehler", "werkstoff", "Die Knicksicherheit muss mindestens 1 sein.")
    v = d.get("verschiebung")
    if v is not None:
        if v.get("max") is None:
            offen("werkstoff", "Bitte die größte erlaubte Verschiebung eintragen.")
        elif not float(v["max"]) > 0:
            sag("fehler", "werkstoff", "Die größte erlaubte Verschiebung muss größer als 0 sein.")
        elif v.get("min") is not None and not 0 <= float(v["min"]) <= 0.9 * float(v["max"]):
            sag("fehler", "werkstoff", "Verschiebung: „Mindestens“ muss wenigstens ein Zehntel unter „Höchstens“ liegen.")
    f = d.get("fertigung") or {}
    if d.get("fertigung") == {}:
        offen("fertigung", "Bitte das Fertigungsverfahren wählen.")
    v = fertigung.VERFAHREN.get(f.get("verfahren") or "frei")
    if v is None:
        sag("fehler", "fertigung", "Dieses Fertigungsverfahren kennt Myzel nicht.")
    elif (f.get("verfahren") or "frei") != "frei":
        if not fertigung.passt(f["verfahren"], w):
            sag("hinweis", "fertigung", f"{v['titel']} ist für {w.get('name') or 'diesen Werkstoff'} nicht üblich. Gerechnet wird trotzdem.")
        z = f.get("zug")
        if v.get("zwang") == "zug" and isinstance(z, list) and not np.linalg.norm(z) > 0:
            sag("fehler", "fertigung", "Die Entformungsrichtung hat die Länge null.")
        for q, t, bis in (("wand", "Mindestwand", 200), ("oeffnung", "Kleinste Öffnung", 200), ("radius", "Mindestradius", 100), ("schraege", "Formschräge", 20)):
            if f.get(q) is not None and not (0 if q == "schraege" else 1e-9) <= float(f[q]) <= bis:
                sag("fehler", "fertigung", f"{t}: Bitte einen Wert bis {bis} eintragen.")
    if g == "gjl" and not nach_fkm and w.get("Rm") and w.get("sigma_zul") and w["sigma_zul"] > w["Rm"] / 2:
        sag("hinweis", "werkstoff", "Grauguss bricht spröde. Die zulässige Spannung sollte höchstens die halbe Zugfestigkeit sein.")
    verteilt = {n for n in namen if all(l.get("kopplung") == "verteilt" for l in faelle if n in l["an"])}
    starr = [a["name"] for a in lager + last if a["name"] not in verteilt and (not a.get("sitz") or any(a["name"] in l["an"] and l.get("kopplung") == "starr" for l in faelle))]
    if starr and not any(m["art"] == "fehler" for m in aus):
        sag("hinweis", "anschluesse", f"Starr angebunden: {', '.join(starr)}. Direkt am Rand ist die Spannung nicht auswertbar, "
            "der Nachweis zählt ab 3 mm Abstand.")
    return aus
