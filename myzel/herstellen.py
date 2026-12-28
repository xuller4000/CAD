# Urheber: Tristan Glas, © 2026
"""Vom fertigen Teil zur Werkstatt: Form, Fräsprogramme und Druckdaten in den Projektordner schreiben.

Jeder Auftrag läuft in einem eigenen Prozess und legt unter herstellung/<art>/ die Dateien und eine Beschreibung für die Oberfläche ab."""
import base64
import json
import shutil
import time
import zipfile
from pathlib import Path

import numpy as np

from . import drucken, fertigung, fraesen, gussform

ARTEN = dict(form="Gussform", fraesen="Fräsen", drucken="Drucken")
FORMSTOFF = {                                                    # Werkstoff der Formteile beim Fräsen: Titel, Gruppe, Rm in MPa
    "stahl": ("Warmarbeitsstahl, vergütet", "stahl", 1300), "alu": ("Aluminium", "al", 310), "kunststoff": ("Modellkunststoff", "kunststoff", 60)}
SANDKISTE = (1800, 1000, 700)                                   # Baukiste großer Sanddrucker (Binder Jetting) in mm
_b64 = lambda a, t: base64.b64encode(np.ascontiguousarray(a, t).tobytes()).decode()  # noqa: E731
_z = lambda v, n=0: f"{v:.{n}f}".replace(".", ",")               # noqa: E731


def angebot(verfahren):
    """Was sich bei diesem Verfahren herstellen lässt, das Naheliegende zuerst: {art: [Teile]}."""
    teil = ["bauteil"]
    if verfahren == "sandguss":
        return dict(vor="form", form=teil, fraesen=["modell_unten", "modell_oben", "bauteil"], drucken=["unten", "oben", "kern", "modell_unten", "modell_oben", "bauteil"])
    if verfahren in ("kokillenguss", "druckguss", "schmieden"):
        return dict(vor="form", form=teil, fraesen=["unten", "oben", "bauteil"], drucken=teil)
    if verfahren == "feinguss":
        return dict(vor="form", form=teil, fraesen=["unten", "oben", "bauteil"], drucken=["modell", "bauteil"])
    return dict(vor="fraesen" if (verfahren or "").startswith("fraesen") else "drucken" if verfahren in ("lpbf", "sls", "fdm") else "fraesen", form=[], fraesen=teil, drucken=teil)


def auftrag(ordner, ziel, art, wahl=None, name="Bauteil", melde=lambda *_: None):
    """Einen Auftrag ausführen. ordner: Ergebnis des Projekts, ziel: herstellung/<art>. Rückgabe: Beschreibung ohne die Netze."""
    ordner, ziel, wahl = Path(ordner), Path(ziel), dict(wahl or {})
    neu = ziel.with_name(ziel.name + ".neu")
    shutil.rmtree(neu, ignore_errors=True)
    neu.mkdir(parents=True)
    t = time.time()
    try:
        d = dict(form=_form, fraesen=_fraesen, drucken=_drucken)[art](ordner, neu, wahl, name, melde)
        d.update(art=art, wahl=wahl, dauer=time.time() - t, marke=marke(ordner), dateien=[dict(name=q.name, groesse=q.stat().st_size) for q in sorted(neu.iterdir())])
        (neu / "bild.json").write_text(json.dumps(d.pop("bild"), ensure_ascii=False), encoding="utf-8")
        (neu / "auftrag.json").write_text(json.dumps(d, ensure_ascii=False), encoding="utf-8")
        shutil.rmtree(ziel, ignore_errors=True)
        neu.replace(ziel)
        return d
    finally:
        shutil.rmtree(neu, ignore_errors=True)


def marke(ordner):
    """Woran ein Auftrag erkennt, dass er noch zum Teil gehört."""
    return str((Path(ordner) / "bauteil.stl").stat().st_mtime_ns)


def _netz(k, zurueck=lambda V: V, **mehr):
    V, F = gussform.netz(k)
    return dict(p=_b64(zurueck(V), "<f4"), i=_b64(F, "<u4"), **mehr)


def _pack(pfad, dateien):
    with zipfile.ZipFile(pfad, "w", zipfile.ZIP_DEFLATED, compresslevel=6) as z:
        for name, inhalt in dateien.items():
            z.write(inhalt, name) if isinstance(inhalt, Path) else z.writestr(name, inhalt)


# --- Form -----------------------------------------------------------------------------------------------------------------------------

def _form(ordner, ziel, wahl, name, melde):
    roh = ziel / "teile"
    f = gussform.aus_ergebnis(ordner, wahl, melde)
    d = gussform.schreibe(ordner, roh, wahl, melde, f)
    dateien = {f"{t['name']}.stl": roh / f"{t['art']}.stl" for t in d["teile"]}
    if d["verfahren"] != "feinguss" and wahl.get("step", True):
        from . import formstep
        melde("Formhälften als STEP")
        try:
            formstep.schreibe(ordner, roh, wahl, melde, f)
            for k in ("unten", "oben"):
                shutil.move(roh / f"{k}.step", ziel / f"{k}.step")
        except (RuntimeError, ValueError) as e:
            d["punkte"].append(dict(titel="STEP", wert="nicht möglich", gut=False, text=f"Der CAD-Kern hat aufgegeben ({e}). Die STL-Dateien sind vollständig."))
    _pack(ziel / "form_stl.zip", dateien)
    shutil.rmtree(roh)
    teile = d.pop("teile")
    d["teile"] = [{k: t[k] for k in ("art", "name", "farbe", "volumen", "ansicht") if k in t} for t in teile]
    return dict(d, bild=dict(teile=[t for t in teile if "p" in t], oben=d["oben"], quer=d["quer"], ansichten=d["ansichten"]))


def _formteil(ordner, wahl, teil, melde):
    """Formteil aus der Gussform holen, Modellhälften auf eine Platte gesetzt."""
    f = gussform.aus_ergebnis(ordner, wahl.get("form"), melde)
    if teil not in f.teile or f.teile[teil].is_empty():
        raise ValueError(f"{gussform.NAMEN.get(teil, teil)} gibt es bei dieser Form nicht.")
    return f, f.teile[teil]


def modellplatte(f, teil, dick=20.0):
    """Modellhälfte auf ihrer Platte: Die Platte folgt der Trennfläche."""
    lo, hi = (np.array(q, float) for q in f.block)
    unter = f.naht.darunter(lo - (9, 9, 9), hi + (9, 9, 0))
    zu, zo = float(f.naht.z.min()), float(f.naht.z.max())
    if teil == "modell_unten":
        return gussform.summe([f.teile[teil], gussform.quader((*lo[:2], zu - 1), (*hi[:2], zo + dick)) - unter])
    return gussform.summe([f.teile[teil], gussform.quader((*lo[:2], zu - dick), (*hi[:2], zo + 1)) ^ unter])


# --- Fräsen ---------------------------------------------------------------------------------------------------------------------------

def _fraesen(ordner, ziel, wahl, name, melde):
    teil = wahl.get("teil") or "bauteil"
    if teil == "bauteil":
        T = fraesen.aus_ergebnis(ordner, wahl, melde)
        S, modell, zurueck = T.spannungen, T.modell, lambda V: (V + T.verschub + T.mitte) @ T.R
        maschine = [lambda V, s=s, z=zurueck: z((V - s.T3) @ s.M) for s in S]
    else:
        f, k = _formteil(ordner, wahl, teil, melde)
        k = modellplatte(f, teil) if teil.startswith("modell") else k
        titel, gruppe, Rm = FORMSTOFF.get(wahl.get("stoff"), FORMSTOFF["kunststoff" if teil.startswith("modell") else "alu" if f.art == "feinguss" else "stahl"])
        T = fraesen.Haelfte(k, 1 if teil in ("unten", "modell_oben") else -1, dict(gruppe=gruppe, Rm=Rm), wahl, melde)
        S, modell = T.aufspannungen(), T.k
        maschine = [lambda V: V - (0, 0, T.lo[2])]
        for s in S:
            s.M, s.T3 = np.eye(3), np.zeros(3)
    melde("Programme prüfen")
    schlimm, bild = dict(eilgang=0.0, verletzt=0.0), []
    rest, plan = [], []
    texte = {k: {} for k, *_ in fraesen.STEUERUNGEN}
    for nr, s in enumerate(S, 1):
        for k, _, endung in fraesen.STEUERUNGEN:
            if k == "grbl":
                gruppen = []
                for g in s.gaenge:                               # eine Datei je Werkzeugeinsatz, gewechselt wird von Hand
                    if gruppen and gruppen[-1][0]["w"] is g["w"]:
                        gruppen[-1].append(g)
                    else:
                        gruppen.append([g])
                for i, L in enumerate(gruppen, 1):
                    w = L[0]["w"]
                    texte[k][f"{nr}_{i:02d}_{fraesen.ARTNAME[w['art']]}_{w['D']:g}.nc"] = fraesen.programm(s, k, f"{name} {s.name}", L)
            else:
                texte[k][f"{nr}_{fraesen.sauber(s.name)}.{endung}"] = fraesen.programm(s, k, f"{name} {s.name}")
        r = fraesen.pruefe(s, next(t for n, t in texte["iso"].items() if n.startswith(f"{nr}_")))
        schlimm = {k: max(v, r[k]) for k, v in schlimm.items()}
        rest.append((r["rest"]["mittel"], float(s.ziel.sum())))
        bild.append(dict(name=s.name, feld=_feld(s, r["S"], maschine[nr - 1]), bahn=_bahn(s, maschine[nr - 1])))
        plan.append(dict(name=s.name, zeit=s.zeit, gaenge=[dict(name=g["name"], werkzeug=g["w"]["nr"], D=g["w"]["D"], art=g["w"]["art"], n=g["n"], F=float(g["F"].max()), zeit=g["zeit"]) for g in s.gaenge],
                         werkzeuge=[dict(nr=w["nr"], art=w["art"], name=dict(schaft="Schaftfräser", kugel="Kugelfräser", bohrer="Bohrer")[w["art"]], D=w["D"], zaehne=w["zaehne"], frei=float(np.ceil(w["frei"]))) for w in s.werkzeuge]))
    p = _fraespunkte(T, S, schlimm, rest, teil)
    blatt = _blatt(T, plan, p, name)
    gussform._stl(ziel / "spannung.stl", *gussform.netz(modell))
    for k in texte:
        _pack(ziel / f"fraesen_{k}.zip", {**texte[k], "Einrichteblatt.txt": blatt, "Werkstueck_mit_Rahmen.stl": ziel / "spannung.stl"})
    (ziel / "spannung.stl").unlink()
    return dict(punkte=p, spannungen=plan, teil=teil, rohteil=(T.hi - T.lo).tolist(), bild=dict(spannungen=bild))


def _feld(s, S, zurueck):
    """Oberfläche nach dem Fräsen, auf höchstens 420 Zeilen verdichtet."""
    k = max(1, int(np.ceil(max(S.shape) / 420)))
    z = S[::k, ::k]
    x, y = np.meshgrid(s.x[::k], s.y[::k], indexing="ij")
    n, m = z.shape
    i = np.arange(n * m).reshape(n, m)
    a, b, c, d = i[:-1, :-1].ravel(), i[1:, :-1].ravel(), i[1:, 1:].ravel(), i[:-1, 1:].ravel()
    return dict(p=_b64(zurueck(np.c_[x.ravel(), y.ravel(), z.ravel()]), "<f4"), i=_b64(np.r_[np.c_[a, b, c], np.c_[a, c, d]], "<u4"))


def _bahn(s, zurueck):
    """Vorschubwege als Strecken, je Arbeitsgang ein Abschnitt."""
    P, von = [], [0]
    for g in s.gaenge:
        q, F = g["P"], g["F"]
        i = fraesen.duenn(q, 0.08, 200)
        a, b = i[:-1], i[1:]
        gut = np.minimum.reduceat(F[1:], a) > 0 if len(a) else np.zeros(0, bool)
        L = np.stack([q[a[gut]], q[b[gut]]], 1).reshape(-1, 3)
        P.append(L)
        von.append(von[-1] + len(L))
    return dict(p=_b64(zurueck(np.vstack(P)) if P else np.zeros((0, 3)), "<f4"), von=von)


def _dauer(m):
    return drucken._dauer(m)


def _fraespunkte(T, S, schlimm, rest, teil):
    p = []
    g = T.hi - T.lo
    p.append(dict(titel="Maschinenzeit", wert=_dauer(sum(s.zeit for s in S)), gut=None, text="Aus den Wegen und Vorschüben, dazu 15 Sekunden je Werkzeugwechsel. Rüsten und Beschleunigen fehlen."))
    p.append(dict(titel="Rohteil", wert=" x ".join(_z(v) for v in g) + " mm", gut=None, text="Block mit 1 mm Aufmaß oben und unten." + (" Das Teil hängt an Stegen im Rahmen, die Stege am Ende durchsägen und verschleifen." if teil == "bauteil" else " Spannen im Schraubstock, die Kontur zeigt nach oben.")))
    ok = schlimm["eilgang"] < 0.05 and schlimm["verletzt"] < 0.05
    p.append(dict(titel="Gegenprobe", wert="in Ordnung" if ok else "auffällig", gut=ok, text=f"Das fertige Programm wurde am Rohteil nachgefahren. Tiefster Schnitt in die Kontur {_z(schlimm['verletzt'], 3)} mm, im Eilgang " + ("nichts berührt." if schlimm["eilgang"] < 0.05 else f"{_z(schlimm['eilgang'], 2)} mm tief im Material.")))
    p.append(dict(titel="Rest auf der Fläche", wert=f"{_z(1000 * sum(a * b for a, b in rest) / max(sum(b for _, b in rest), 1), 0)} µm", gut=None, text="Im Mittel über alle Flächen, die der Fräser von oben erreicht."))
    if teil == "bauteil":
        a = float(T.fertig.mean())
        p.append(dict(titel="Erreichte Fläche", wert=f"{_z(100 * a, 1)} %", gut=a > 0.97, text="Rest höchstens 0,1 mm. " + ("Was fehlt, sind Innenecken und Hinterschnitte." if T.rundum else "Was fehlt, liegt unter Hinterschnitten oder in Ecken, in die der kleinste Fräser nicht passt. Mit Drehachse kommt er auch von der Seite heran.")))
        if len(T.stege) < 3 and not T.rundum or not T.stege:
            p.append(dict(titel="Stege", wert=str(len(T.stege)), gut=False, text="Zu wenige Haltestege. Das Teil vor dem letzten Gang zusätzlich spannen."))
        if T.quer:
            p.append(dict(titel="Bohrungen", wert=", ".join(T.quer), gut=False, text="Liegen quer zur Fräsrichtung und sind hier nicht enthalten. In eigener Aufspannung bohren und ausdrehen."))
    lang = max((w["frei"] / w["D"], w) for s in S for w in s.werkzeuge if w["art"] != "bohrer") if any(s.werkzeuge for s in S) else None
    if lang:
        p.append(dict(titel="Längster Fräser", wert=f"⌀ {_z(lang[1]['D'])}, {_z(lang[1]['frei'])} mm frei", gut=lang[0] <= 10, text=f"Freie Länge {_z(lang[0], 1)} mal Durchmesser. Ab 3 sind die Schnittwerte zurückgenommen, über 10 schwingt er."))
    return p


def _blatt(T, plan, punkte, name):
    z = [f"Einrichteblatt {name}", "", "Rohteil: " + " x ".join(_z(v, 1) for v in T.hi - T.lo) + " mm", ""]
    rund = getattr(T, "rundum", False)
    z.append("Nullpunkt: Mitte des Rohteils auf der Drehachse (X), Drehsinn der A-Achse an der Maschine prüfen." if rund else "Nullpunkt: in jeder Aufspannung Mitte der Rohteiloberseite.")
    if not rund and len(plan) > 1:
        z.append("Nach der ersten Aufspannung um die X-Achse wenden (vorn wird hinten), Anschlag links bleibt links.")
    for s in plan:
        z += ["", f"Aufspannung {s['name']}: {_dauer(s['zeit'])}", "  Werkzeuge"]
        z += [f"    T{w['nr']:<2} {w['name']} D{w['D']:g}, {w['zaehne']} Schneiden, frei mindestens {w['frei']:.0f} mm" for w in s["werkzeuge"]]
        z.append("  Arbeitsgänge")
        z += [f"    T{g['werkzeug']:<2} {g['name']:<28} S{g['n']:<6} F{g['F']:<6.0f} {_dauer(g['zeit'])}" for g in s["gaenge"]]
    z += ["", "Prüfung"] + [f"  {p['titel']}: {p['wert']}. {p['text']}" for p in punkte]
    z += ["", "Schnittwerte für Vollhartmetall nach Hartner, Katalog Fräser 2022. Das Programm ist nur am Rechner nachgefahren.", "Vor dem ersten Schnitt im Einzelsatz mit Abstand über dem Rohteil einfahren."]
    return "\r\n".join(z) + "\r\n"


# --- Drucken --------------------------------------------------------------------------------------------------------------------------

def _drucken(ordner, ziel, wahl, name, melde):
    teil, e = wahl.get("teil") or "bauteil", gussform.fertigung_von(ordner)
    weg = wahl.get("weg") or dict(lpbf="lpbf", sls="sls").get(e.get("verfahren") if teil == "bauteil" else None, "sand" if teil in ("kern", "unten", "oben") else "fdm")
    fest = None
    if teil == "bauteil":
        P, _, _ = gussform.lade(ordner)
        zurueck = lambda V, R, o: (V + o) @ R                    # noqa: E731
    else:
        f, P = _formteil(ordner, wahl, teil, melde)
        fest = [0, 0, 1.0] if teil == "modell_oben" else [0, 0, -1.0] if teil == "modell_unten" else [0, 0, 1.0] if weg == "sand" else None      # Trennfläche auf die Platte
        zurueck = lambda V, R, o: (V + o) @ R                    # noqa: E731
    if weg != "fdm":
        wahl = {**wahl, "schicht": wahl.get("schicht") or dict(sls=0.1, sand=0.28).get(weg, 0.06), "stuetzen": weg == "lpbf"}
    elif teil != "bauteil" and not wahl.get("fuellung"):
        wahl = {**wahl, "fuellung": 20}                          # ein Gießmodell trägt nichts
    s = drucken.Slicer(P, wahl, fest, melde).schneide().stuetzen()
    titel = f"{name} {gussform.NAMEN.get(teil, '')}".strip()
    if weg == "fdm":
        s.bahnen()
        text = s.gcode(titel)
        p = s.bewerte(text)
        (ziel / "druck.gcode").write_text(text, encoding="ascii", newline="\n")
    else:
        melde("Schichtdaten")
        drucken.cli(s, ziel / "druck.cli", titel)
        kammer = SANDKISTE if weg == "sand" else fertigung.VERFAHREN[weg]["kammer_gross"]
        passt = all(a <= b for a, b in zip(sorted(s.groesse), sorted(kammer)))
        st = sum(q.area() for q in s.st) * s.h
        p = [dict(titel="Größe in Drucklage", wert=" x ".join(_z(v) for v in s.groesse) + " mm", gut=passt, text="Passt in den Bauraum großer Maschinen." if passt else "Größer als der Bauraum üblicher Maschinen."),
             dict(titel="Schichten", wert=f"{len(s.q)} zu {_z(s.h, 2)} mm", gut=None, text="Die CLI-Datei enthält die Konturen je Schicht. " + ("Binder und Sand bestimmt die Druckerei." if weg == "sand" else "Belichtungsmuster und Laserwerte setzt die Software der Maschine."))]
        if weg == "lpbf":
            p.append(dict(titel="Stützen", wert=f"{_z(st / 1000, 1)} cm³ Raum", gut=None, text=f"Unter Flächen flacher als {s.ueberhang:.0f} Grad, in der CLI als eigenes Teil 2. Spannungsarmglühen vor dem Abtrennen von der Platte."))
    b = np.array(P.bounding_box())
    if teil == "bauteil":
        p.append(dict(titel="Festigkeit", wert="quer zur Schicht geringer", gut=None, text="Die Auslegung rechnet mit gleicher Festigkeit in allen Richtungen. Gedruckte Teile halten quer zu den Schichten weniger, das Maß dafür kommt vom Werkstoffhersteller."))
    drucken.dreimf({gussform.NAMEN.get(teil, name): s.P}, ziel / "druck.3mf")
    q = (b[:3] + b[3:]) / 2
    V, _ = gussform.netz(P)
    dreh = V @ s.R.T
    o = np.array([(dreh[:, 0].min() + dreh[:, 0].max()) / 2, (dreh[:, 1].min() + dreh[:, 1].max()) / 2, dreh[:, 2].min()])
    bild = dict(teil=_netz(s.P, lambda V: zurueck(V, s.R, o)), oben=s.R[2].tolist(), mitte=q.tolist(), hoehe=float(s.groesse[2]), schicht=s.h)
    if weg == "fdm":
        bild["bahn"] = _schichtbahnen(s, lambda V: zurueck(V, s.R, o))
    return dict(punkte=p, teil=teil, weg=weg, schichten=len(s.q), bild=bild)


def _schichtbahnen(s, zurueck):
    """Bahnen je Schicht als Strecken, vergröbert auf 0,05 mm. art: 0 Wand, 1 Füllung, 2 Stütze."""
    from collections import defaultdict
    nr = dict(aussen=0, innen=0, voll=1, raster=1, stuetze=2, dach=2, rand=2)
    schritt = max(1, len(s.schicht) // 100)
    P, art, von, hoehe = [], [], [0], []
    for i in range(0, len(s.schicht), schritt):
        n = 0
        L = defaultdict(list)
        for a, p in s.schicht[i]:
            q = np.c_[p, np.full(len(p), s.z[i])]
            q = q[fraesen.duenn(q, 0.05, 200)]
            L[nr[a]].append(np.stack([q[:-1], q[1:]], 1).reshape(-1, 3))
        for a, l in sorted(L.items()):
            l = np.vstack(l)
            P.append(l)
            art.append(np.full(len(l) // 2, a, np.uint8))
            n += len(l)
        von.append(von[-1] + n)
        hoehe.append(float(s.z[i]))
    return dict(p=_b64(zurueck(np.vstack(P)), "<f4"), art=_b64(np.concatenate(art), "u1"), von=von, hoehe=hoehe)
