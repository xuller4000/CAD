"""Ein Aufruf für alles: Einstellungen aus Bauteilgröße, Grenzspannung und Gründlichkeit ableiten, rechnen, nachweisen, ausgeben."""
import json
import shutil
import time
from pathlib import Path

import numpy as np

from . import ansicht, feinform, nachweis, umlage
from .aufgabe import Aufgabe, lade_netz
from .kerben import kerbwachstum
from .lauf import VOREINSTELLUNG, lauf

# raster: Faktor auf alle Gitterweiten, danach Rundenzahlen
STUFEN = dict(
    entwurf=dict(raster=1.5, grob=dict(optimum=18, anpassung=8, haut=5, runden=2, haut_fein=8), schritte=5, ziele=1, kerbrunden=2, umlage=14, netze=1),
    standard=dict(raster=1.15, grob=dict(optimum=26, anpassung=14, haut=7, runden=3, haut_fein=16), schritte=8, ziele=2, kerbrunden=4, umlage=14, netze=2),
    fein=dict(raster=1.0, grob={}, schritte=9, ziele=2, kerbrunden=6, umlage=30, netze=2),
)


def volumen(T):
    return abs(float(np.einsum("ij,ij->", T[:, 0], np.cross(T[:, 1], T[:, 2])))) / 6


def massstab(tri):
    """Längenfaktor der Voreinstellungen. Sie sind an Teilen mit 0,3 bis 4 Liter Bauraum erprobt; kleinere und größere werden skaliert.

    Dünne Platten bekommen mehr Rechengröße, bis die Dicke vom Gitter aufgelöst wird oder die 4 Liter erreicht sind."""
    V = volumen(tri)
    dicke = 4 * V / np.linalg.norm(np.cross(tri[:, 1] - tri[:, 0], tri[:, 2] - tri[:, 0]), axis=1).sum()    # 2 V / Oberfläche
    m, voll = np.clip((V / 0.3e6)**(1 / 3), 0.02, 1), (V / 4e6)**(1 / 3)
    return float(max(min(m, dicke / 14), min(m, voll)) * np.clip(voll, 1, 5))


def einstellungen(d, V, stufe="standard", anteil=0.2):
    """(grob, fein, umlage) für die Aufgabe d (JSON-Inhalt); V = Bauraumvolumen in Rechengröße, mm³."""
    S, w = STUFEN[stufe], d["werkstoff"]
    zul, q = float(w["sigma_zul"]), S["raster"]
    grob = {**S["grob"], "masse": anteil * V * w["rho"], "p99": 0.82 * zul, "h": 2.5 * q, "h_fein": 1.5 * q, "h_form": 0.8 * q}
    fein = dict(h=1.5 * q, ziele=(0.8 * zul, 0.67 * zul)[:S["ziele"]], schritte=S["schritte"], kerbziel=0.78 * zul, kerbrunden=S["kerbrunden"],
                grenze=zul, spitze=zul, kante=5.0 * q**0.5, netze=tuple(v * q**0.5 for v in ((4.0, 3.2) if S["netze"] == 2 else (4.0,))))
    return grob, fein, dict(runden=S["umlage"], netz=4.0 * q**0.5)


def bohrung_bei(auf, ort):
    """Name der Bohrung, auf deren Wand oder Kante der Punkt ort liegt, sonst None."""
    for a in auf.anschluesse:
        r, z = a.radial(np.asarray(ort, float)[None])
        if a.R - 0.5 < r[0] < a.R + max(1.0, 0.04 * a.R) and abs(z[0]) < a.L / 2 + 1:
            return a.name
    return None


def rechne(pfad, ordner, name="bauteil", stufe="standard", anteil=0.2, melde=print, phase=lambda *_: None, vorschau=lambda *_: None):
    """Von der Aufgabendatei bis zu STEP, STL, INP, HTML und Bericht. phase(Name, Anteil 0..1), vorschau(Feld, Ursprung, h, Aufgabe)."""
    t0, ordner = time.time(), Path(ordner)
    ordner.mkdir(parents=True, exist_ok=True)
    d = json.loads(Path(pfad).read_text(encoding="utf-8"))
    phase("Bauraum einlesen", 0.01)
    tri = lade_netz(Path(pfad).parent / d["bauraum"])
    m = massstab(tri)
    norm = ordner / "aufgabe_norm.json"
    norm.write_text(json.dumps({**d, "massstab": m, "bauraum": str((Path(pfad).parent / d["bauraum"]).resolve())}), encoding="utf-8")
    grob, fein, um = einstellungen({**d, "werkstoff": {**d["werkstoff"], "rho": d["werkstoff"]["rho"] * m**3}}, volumen(tri) / m**3, stufe, anteil)
    voll = {**VOREINSTELLUNG, **grob}
    zul = fein["grenze"]
    reihenfolge = dict(naehrboden=(0.03, "Nährboden"), keimung=(0.06, "Keimung"), anpassung=(0.08, "Stränge anpassen"), optimum=(0.10, "Lastwege suchen"),
                       haut=(0.22, "Form wachsen lassen"), fein=(0.38, "Feinschritt"), form=(0.46, "Glätten und dimensionieren"))
    zaehler = {}

    def merken(stufe_, A, f, *_):
        a, titel = reihenfolge.get(stufe_, (0.46, "Glätten und dimensionieren"))
        zaehler[stufe_] = zaehler.get(stufe_, 0) + 1
        ende = dict(naehrboden=0.05, keimung=0.08, anpassung=0.10, optimum=0.21, haut=0.37, fein=0.45).get(stufe_, 0.56)
        phase(titel, a + (ende - a) * (1 - 0.93**zaehler[stufe_]))
        if stufe_ == "naehrboden":
            f = (0.5 - np.asarray(f, np.float32) / float(np.max(f))) * 8 * A.h    # Dichte steil in Abstand übersetzt: Masse gleich der gezeigten Form
        if np.shape(f) == tuple(A.n):
            vorschau(np.maximum(np.asarray(f, np.float32), -A.f_loch), A.g0 + A.h / 2, A.h, A)
    r = lauf(norm, melde=melde, merken=merken, **grob)
    B, f, _ = feinform.feinform(norm, r, melde=melde, merken=merken, **{k: fein[k] for k in ("h", "ziele", "schritte")})
    phase("Oberfläche straken", 0.57)
    z = feinform.nachstraken(B, feinform.feine_endform(B, f, voll["h_form"], 5.0, 0, melde), melde=melde)
    zeige = lambda g: vorschau(np.maximum(np.asarray(g, np.float32), -umlage.bohrungen(B, g.shape, z[3], float(z[4]))), z[3], float(z[4]), B)  # noqa: E731
    z = umlage.anbinden(B, z, melde=melde)
    zeige(z[0])
    phase("Kerben ausheilen", 0.60)
    
    def kerbe(i, g):
        phase("Kerben ausheilen", 0.60 + 0.10 * i / max(1, fein["kerbrunden"]))
        zeige(g)
    g, kerben, _ = kerbwachstum(B, *z, fein["kerbziel"], fein["kerbrunden"], ordner=str(ordner / "ccx"), melde=melde, merken=kerbe)
    zeige(g)
    np.savez_compressed(ordner / f"{name}_feld.npz", g=np.clip(g, -20, 20).astype(np.float16), loch=z[1].astype(np.float16), bau=z[2].astype(np.float16), o=z[3], h=z[4])
    verlauf = []

    def runde(i, g, e):
        verlauf.append(dict(masse=e.masse, max=float(e.s.max())))
        phase("Umlagern bis jeder Knoten hält", 0.70 + 0.20 * min(1, (i + 1) / um["runden"]))
        zeige(g)
    weich = any(a.sitz for a in B.anschluesse)
    sitze = ((1.0, 1.0), (0.4, 1.0)) if weich else ((None, 1.0),)
    reserve = 0.975                                             # der CAD-Körper weicht in der dritten Stelle vom Gitter ab
    for versuch in range(4):
        g, v, haelt = umlage.umlagern(B, (g, *z[1:]), reserve * zul, melde=melde, merken=runde, sitze=sitze, **um)
        phase("CAD-Körper und Nachweis", 0.91 + 0.02 * versuch)
        zeige(g)
        b, _, bild = feinform.abliefern(B, (g, *z[1:]), ordner, name, melde, **fein)
        spitze = max(n["max"] for n in b["nachweis"])
        if spitze <= zul or versuch == 3 or spitze > (1.1 if not haelt else 1.15 if stufe == "entwurf" else 1e9) * zul:
            break
        reserve *= max(0.94, 0.99 * zul / spitze)
        um = {**um, "runden": 6, "rate": 0.0, "nur_halten": True}     # fehlt nur noch wenig: nichts mehr abnehmen, fertig sobald es hält
        melde(f"CAD-Nachweis: Spitze {spitze:.0f} über {zul:.0f} MPa, noch eine Runde mit mehr Reserve")
    b["bestanden"] = bool(spitze <= zul)
    phase("Dateien schreiben", 0.98)
    X, E, vm, rk = bild
    w = fein["netze"][-1]
    satz = nachweis.saetze(X, rk, w, B)
    C = Aufgabe(pfad, 20.0 * m)                                 # ab hier wieder echte Maße
    X, bild = X * m, (X * m, E, vm, rk)
    for n in b["nachweis"] + ([b["gegenprobe"]] if b["gegenprobe"] else []):
        for q in (n, *n["faelle"]):
            q["u"], q["ort"] = q["u"] * m, [c * m for c in q["ort"]]
        for q, l in zip(n["faelle"], C.nachweise):
            q["kraft"], q["u_vektor"] = l["F"].tolist(), [c * m for c in q["u_vektor"]]
            if q["reaktionen"]:
                q["reaktionen"] = {k: [c * m * m for c in v] for k, v in q["reaktionen"].items()}
    b["stelle"] = bohrung_bei(C, max(b["nachweis"], key=lambda n: n["max"])["ort"])
    for i, l in enumerate(C.nachweise):
        nachweis.schreibe_inp(ordner / (f"{name}.inp" if len(C.nachweise) == 1 else f"{name}_{i + 1}.inp"), X, E, satz, C, l)
    b.update(name=name, stufe=stufe, dauer=time.time() - t0, sitz="elastisch" if weich else "starr", werkstoff=d["werkstoff"], verlauf=verlauf)
    (ordner / f"{name}.json").write_text(json.dumps(b, indent=1, ensure_ascii=False, default=float), encoding="utf-8")
    ansicht.aus_nachweis(ordner / f"{name}.html", b, bild, d.get("name", name))
    shutil.rmtree(ordner / "ccx", ignore_errors=True)
    phase("Fertig", 1.0)
    return b, bild
