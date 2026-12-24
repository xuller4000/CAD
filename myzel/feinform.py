"""Vom Gitterergebnis zur glatten Endform: vereinfachen, straken, dimensionieren, Kerben ausheilen, CAD und Nachweis."""
import json
import time
from pathlib import Path

import numpy as np
from scipy import ndimage

from . import haut, kern, pruefen
from .aufgabe import Aufgabe, kehl_max, kehl_min, weich_max
from .lauf import endform, umfuellen
from .wachstum import Statik
from .kern import nd

FEIN = dict(
    h=1.5,              # Rechengitter in mm
    steg=2.4,           # Stege unter diesem Radius: verstärken, wenn sie tragen, sonst entfernen
    kehle=8.0,          # Löcher unter dem doppelten Radius wachsen zu
    straken=3.0,        # Stärke der Flächenglättung
    ziele=(215.0, 178.0),   # Zielspannungen der beiden Formrunden (schneller Löser) in MPa
    schritte=9,
    kerbziel=200.0,     # Zielspannung der CalculiX-Schleife in MPa
    kerbrunden=8,
    spitze=350.0,       # Obergrenze für örtliche Spitzen in MPa (Rp0,2), None schaltet die Spitzensenkung ab
    spitzenrunden=8,
    spitzen={},         # weitere Einstellungen für spitzen_senken: tempo, breit_q, mulden, sparen
    grenze=267.0,       # zulässige Vergleichsspannung (P99) in MPa
    kante=5.0,          # Kantenlänge der Freiformflächen in mm
    netze=(4.0, 3.0),   # Netzweiten des Nachweises in mm
)


def _ab(g, h):
    return kern.abstand(np.asarray(g, np.float32), h)


def vereinfachen(auf, f, vm, sigma, steg, kehle, melde=print):
    """Dünne Stege: tragende verstärken, unbelastete entfernen. Kleinlöcher schließen, lose Teile verwerfen."""
    h = auf.h
    g = np.minimum(haut.oeffnen(_ab(f, h), h, steg), auf.f_fest_glatt)
    lab, n = ndimage.label((f < 0) & (g > 0.3 * h), np.ones((3, 3, 3)))
    if n:
        mittel = np.r_[0, ndimage.mean(vm, lab, range(1, n + 1))]
        traegt = (mittel > 0.45 * sigma) & (np.bincount(lab.ravel(), minlength=n + 1) > 4)
        traegt[0] = False
        z = nd.gaussian_filter(ndimage.binary_dilation(traegt[lab], iterations=3).astype(np.float32), 1.5)
        g = np.where(z > 0.02, np.minimum(g, f - 1.2 * np.clip(1.5 * z, 0, 1) + 3 * (z < 0.3)), g)
        melde(f"Stege: {n} dünne Stellen, {traegt.sum()} tragen und werden verstärkt")
    g = kehl_max(haut.schliessen(haut.faeden_raus(_ab(g, h), h, 0.6 * steg), h, kehle), auf.f_bau, 3.0, h)
    return _anbinden(auf, g)


def _anbinden(auf, g):
    return _ab(haut.einspannen(auf, haut.augen_saeubern(_ab(g, auf.h), auf.f_fest_glatt, auf.h)), auf.h)


def feinform(pfad, r, melde=print, merken=None, **kw):
    """r: Ergebnis von lauf(). Rückgabe: (Aufgabe, Feld, Spannung) der gestrakten und dimensionierten Form."""
    P = {**FEIN, **kw}
    A = r["auf"]
    B = Aufgabe(pfad, P["h"])
    haut.vorbereiten(B)
    ziel = (B.g0 + B.h / 2, B.n, B.h)
    f = umfuellen(r["f"], (A.g0 + A.h / 2, A.h), ziel)
    vm = np.maximum(umfuellen(r["vm"], (A.g0 + A.h / 2, A.h), ziel), 0) if r["vm"].shape != B.n else r["vm"]
    n, st = r["netz"], Statik(B)
    st.nur_nachweis()
    o = B.g0 + B.h / 2
    for runde, sigma in enumerate(P["ziele"]):
        if runde:
            n, f, _, _ = pruefen.kalte_glieder(B, n, f, vm, st, sigma, zeit=20, melde=melde)
            f, _ = pruefen.schaelen(B, f, vm, st, sigma, melde=melde)
        f = vereinfachen(B, f, vm, sigma, P["steg"], P["kehle"], melde)
        f = haut.straken(f, o, B.h, P["straken"], melde=melde)
        f = _anbinden(B, haut.mindestdicke(_ab(f, B.h), B.h, 2.6))
        f, _, st, vm = haut.formen(B, f, sigma, P["schritte"], statik=st, melde=melde, merken=merken)
    return B, f, vm


def nachstraken(auf, z, staerke=2.0, melde=print):
    """Letzte Glättung in Endauflösung vor der Kerbschleife. z: (g, loch, bau, o, h) aus endform()."""
    g, loch, bau, o, h = z
    X = nd.Gitter(o, h, g.shape)
    fest = weich_max(auf.formfelder(X)[0], bau, 1.0).astype(np.float32)
    v = haut.schliessen(haut.mindestdicke(g, h, 2.6), h, 6.0)
    v = _ab(haut.straken(_ab(v, h), o, h, staerke, melde=melde), h)
    v = np.where(fest < 0, np.minimum(v, g), np.where(fest < 4, np.minimum(v, g + 0.5), v))
    v = _ab(kehl_max(kehl_min(v, fest, 5.0, h), bau, 3.0, h), h)
    return haut.mindestdicke(v, h, 2.4), loch, bau, o, h


def abliefern(auf, z, ordner, name="myzel", melde=print, **kw):
    """Freiformkörper mit exakten Bohrungen als STEP und STL, dazu der CalculiX-Nachweis am CAD-Körper."""
    from . import flaeche, nachweis
    P = {**FEIN, **kw}
    ordner = Path(ordner)
    ordner.mkdir(parents=True, exist_ok=True)
    g, loch, _, o, h = z
    G = flaeche.bohrfeld(g, h)
    V, F = flaeche.dreiecke(G, o, h)
    B, Q, bericht = flaeche.freiform(V, F, flaeche.Feld(G, o, h), P["kante"], melde=melde)
    K = flaeche.bohre(flaeche.koerper(B, Q), auf, flaeche.Feld(G, o, h), melde)
    k = flaeche.pruefe_koerper(K)
    if not k["gueltig"] or k["koerper"] != 1:
        raise RuntimeError(f"CAD-Körper ungültig: {k}")
    flaeche.schreibe_step(flaeche.in_ursprung(K, auf), ordner / f"{name}.step")
    m = nachweis.cad_netz(K)
    aus = m.copy()
    aus.vertices = auf.global_(m.vertices)
    aus.export(ordner / f"{name}.stl")
    masse = k["volumen"] * auf.werkstoff["rho"]
    melde(f"CAD: {k['flaechen']} Flächen, 1 Körper, gültig, {masse:.3f} kg")
    stufen, bild = [], None
    for w in P["netze"]:
        e, X, E, vm, rk = nachweis.rechne_sicher(ordner / "ccx", f"{name}_h{w:g}", m, w, auf, auf.nachweise, melde)
        stufen.append(dict(netz=w, **e))
        bild = X, E, vm, rk
    probe = None
    if stufen[0]["loeser"] != "CalculiX" and not nachweis.finde_ccx():
        melde("Gegenprobe entfällt, CalculiX ist auf diesem Rechner nicht installiert")
    elif stufen[0]["loeser"] != "CalculiX":                    # unabhängige Gegenprobe: schärfster Lastfall, gröbstes Netz
        i = int(np.argmax([f["max"] for f in stufen[0]["faelle"]]))
        probe = nachweis.rechne_sicher(ordner / "ccx", f"{name}_probe", m, P["netze"][0], auf, [auf.nachweise[i]], melde, "calculix")[0]
        d = abs(probe["max"] / stufen[0]["faelle"][i]["max"] - 1)
        melde(f"Gegenprobe CalculiX: Spitze {probe['max']:.1f} statt {stufen[0]['faelle'][i]['max']:.1f} MPa")
        if d > 0.05 or abs(probe["u"] / stufen[0]["faelle"][i]["u"] - 1) > 0.01:
            raise RuntimeError("CalculiX bestätigt den schnellen Löser nicht")
    b = dict(masse=masse, flaeche=bericht, cad=k, nachweis=stufen, gegenprobe=probe, grenze=P["grenze"],
             spitze=P["spitze"], bestanden=bool(stufen[-1]["p99"] <= P["grenze"] and stufen[-1]["max"] <= (P["spitze"] or np.inf)),
             stand=time.strftime("%Y-%m-%d %H:%M"))
    (ordner / f"{name}.json").write_text(json.dumps(b, indent=1, ensure_ascii=False, default=float), encoding="utf-8")
    return b, m, bild


def alles(pfad, ordner, name="myzel", melde=print, merken=None, grob=None, **kw):
    """Der ganze Weg von der Aufgabe bis zur geprüften STEP."""
    from .kerben import kerbwachstum
    from .lauf import lauf
    P = {**FEIN, **kw}
    r = lauf(pfad, melde=melde, merken=merken, **(grob or {}))
    B, f, _ = feinform(pfad, r, melde=melde, **kw)
    z = nachstraken(B, endform(B, f, 1.0, 5.0, 0), melde=melde)
    g, verlauf, _ = kerbwachstum(B, *z, P["kerbziel"], P["kerbrunden"], ordner=str(Path(ordner) / "ccx"), melde=melde)
    z = g, *z[1:]
    if P["spitze"]:
        from .spitzen import spitzen_senken
        C = Aufgabe(pfad, max(2.0, B.h))
        haut.vorbereiten(C)
        g, bau, mehr = spitzen_senken(C, *z, grenze=P["spitze"], p99=P["grenze"], runden=P["spitzenrunden"],
                                      ordner=str(Path(ordner) / "ccx"), melde=melde, **P["spitzen"])
        z, verlauf = (g, z[1], bau, *z[3:]), verlauf + mehr
    np.savez_compressed(Path(ordner) / f"{name}_feld.npz", g=z[0], loch=z[1], bau=z[2], o=z[3], h=z[4])
    b, m, bild = abliefern(B, z, ordner, name, melde, **kw)
    return dict(bericht=b, netz=m, bild=bild, kerben=verlauf)
