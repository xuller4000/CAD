"""Letzte Runde: Material umlagern, bis jeder Knoten unter der Grenze liegt, auch am Bohrungsrand.

Gerechnet wird auf dem Tetraedernetz der Form (nicht auf Voxeln), mit mehreren Lagersteifigkeiten zugleich. Wo die Hüllspannung über
dem Ziel liegt, wächst die Oberfläche, wo sie weit darunter bleibt, geht sie zurück. Die leichteste Form, die hält, gewinnt."""
import time
from types import SimpleNamespace

import numpy as np

from . import direkt, flaeche, haut, kern, nachweis
from .aufgabe import weich_max
from .kern import mises, nd

UMLAGE = dict(
    ziel=0.93,          # ab diesem Anteil der Grenze wird aufgetragen
    leer=0.78,          # unter diesem Anteil wird abgenommen
    runden=16,
    netz=4.0,           # Netzweite der Tetraeder in mm
    sitze=((1.0, 1.0), (0.4, 1.0)),   # (Faktor auf Anschluss.sitz, Gewicht der Spannung); Faktor None = starr, dort zählt erst ab 3 mm
    schritt=0.9,        # größte Dickenänderung je Runde in mm
    weite=5.0,          # Einflussweite eines Knotens in mm
    dicke=2.4,          # kleinste halbe Wanddicke in mm, None = nicht prüfen
    rate=0.012,         # höchstens dieser Massenanteil geht je Runde weg, zusätzlich zu dem, was aufgetragen wurde
    glatt=1.3,          # Glättung je Runde in mm
)


def stirnraum(auf, X):
    """Raum über den Ringflächen, der frei bleibt, für Anschlüsse mit "stirn": [Rand, Radius, Steigung]. Eben bis R + Rand, danach mit
    dem Radius in die Steigung. Ein flacher Auslauf nimmt dem Lager Biegung ab, statt sie mit mehr Material anzuziehen."""
    aus = None
    for a in auf.anschluesse:
        if not a.stirn:
            continue
        rand, radius, steigung = a.stirn
        q = [v for v in np.meshgrid(*[X.o[i] + X.h * np.arange(X.n[i]) for i in range(3)], indexing="ij", sparse=True)]
        s, t, z = (sum((q[i] - a.p[i]) * e[i] for i in range(3)) for e in (a.s, a.t, a.a))
        r = np.hypot(s, t)
        d = np.maximum(r - a.R - rand, 0)
        bis = steigung * radius
        hoch = a.L / 2 + np.where(d < bis, d * d / (2 * radius), steigung * (d - bis / 2))
        g = (np.abs(z) - hoch) / np.hypot(1, np.where(d < bis, d / radius, steigung))
        g = np.where(r < a.R + 60, g, -99).astype(np.float32)
        aus = g if aus is None else np.maximum(aus, g)
    return aus


def _verteilt(form, o, h, X, w, weite):
    """Knotenwerte aufs Gitter: örtliches Maximum, weich auslaufend."""
    H = np.zeros(form, np.float32)
    k = np.round((X - o) / h).astype(int)
    ok = ((k >= 0) & (k < np.array(form))).all(1) & (w > 0)
    np.maximum.at(H, tuple(k[ok].T), w[ok].astype(np.float32))
    from scipy.ndimage import maximum_filter
    return nd.gaussian_filter(maximum_filter(H, 2 * int(round(weite / h)) + 1), 0.65 * weite / h)


def bohrungen(auf, form, o, h):
    """Abstandsfeld aller Bohrungen und Langlöcher, über die Stirnflächen hinaus verlängert."""
    X, f = nd.Gitter(o, h, form), np.full(form, 1e3, np.float32)
    for a in auf.anschluesse:
        f = np.minimum(f, a.prisma(X, 0, L=a.L + 20))
    return f


def spannungen(auf, g, loch, o, h, netz, sitze, melde=lambda *_: None):
    """(X, T, Sätze, Masse, gewichtete Hüllspannung, Liste je Sitz (größte Spannung, Verschiebung), Abstand zur nächsten Bohrung)."""
    f = np.maximum(flaeche.bohrfeld(g, h), -loch)
    X, T, satz, vol, _ = nachweis.volumennetz((f, o, h), netz, auf, melde=melde)
    d = np.full(len(X), 1e3)
    for a in auf.anschluesse:
        r, z = a.radial(X)
        d = np.minimum(d, np.hypot(np.abs(r - a.R), np.maximum(np.abs(z) - a.L / 2, 0)))
    alt, s, liste = [a.sitz for a in auf.anschluesse], np.zeros(len(X)), []
    try:
        for faktor, gewicht in sitze:
            for a, q in zip(auf.anschluesse, alt):
                a.sitz = q * faktor if q and faktor else None
            zaehlt = d >= 3 if faktor is None or not any(alt) else True
            e = direkt.loese(X, T, satz, auf, auf.nachweise)
            v = np.max([mises(q[0]) for q in e], 0) * zaehlt
            liste.append((float(v.max()), max(float(np.linalg.norm(q[1])) for q in e)))
            s = np.maximum(s, v * gewicht)
    finally:
        for a, q in zip(auf.anschluesse, alt):
            a.sitz = q
    return SimpleNamespace(X=X, T=T, satz=satz, masse=float(vol.sum() * auf.werkstoff["rho"]), s=s, sitze=liste, rand=d)


def umlagern(auf, z, grenze, melde=print, merken=None, **kw):
    """z: (g, loch, bau, o, h) wie aus endform(). Rückgabe: (g der leichtesten haltenden Form, Verlauf, gehalten)."""
    P = {**UMLAGE, **kw}
    g, _, bau, o, h = z
    h, o = float(h), np.asarray(o, float)
    loch = bohrungen(auf, g.shape, o, h)
    raum = nd.Gitter(o, h, g.shape)
    fest = weich_max(auf.formfelder(raum)[0], bau, 1.0).astype(np.float32)
    zapfen = np.full(g.shape, 1e3, np.float32)
    for a in auf.anschluesse:
        if a.rund:
            zapfen = np.minimum(zapfen, a.prisma(raum, 2.0, L=a.L - 1.0))
    fest = np.minimum(fest, weich_max(zapfen, bau, 1.0))        # Bohrungen bleiben gefüllt, geschnitten wird am Schluss exakt
    frei = np.maximum(bau + 0.2, -1e3)
    stirn = stirnraum(auf, raum)
    if stirn is not None:
        frei = np.maximum(frei, stirn)
        fest = np.maximum(fest, stirn)

    def sauber(g):
        g = kern.abstand(np.minimum(np.maximum(g, frei), fest).astype(np.float32), h)
        if P["dicke"]:
            g = haut.mindestdicke(g, h, P["dicke"])
        return kern.abstand(np.maximum(_groesstes(g), frei).astype(np.float32), h)
    t0, verlauf, beste, versuch = time.time(), [], None, 1.0
    g = sauber(g)
    for i in range(P["runden"]):
        e = spannungen(auf, g, loch, o, h, P["netz"], P["sitze"])
        smax, ort = float(e.s.max()), e.X[e.s.argmax()]
        haelt = smax <= grenze
        verlauf.append(dict(runde=i, masse=e.masse, max=smax, u=e.sitze[0][1], ueber=int((e.s > grenze).sum()), sitze=e.sitze))
        melde(f"Umlagern {i + 1}/{P['runden']}: {e.masse:.3f} kg, Spitze {smax:.0f} von {grenze:.0f} MPa bei {np.round(ort).astype(int).tolist()}, "
              f"{verlauf[-1]['ueber']} Knoten darüber ({time.time() - t0:.0f} s)")
        if merken:
            merken(i, g, e)
        wert = (haelt, -e.masse if haelt else -smax)
        if beste is None or wert > beste[0]:
            beste = wert, g.copy(), i
        if i == P["runden"] - 1:
            break
        ruhe = max(0.3, 1 - i / P["runden"])                    # gegen Ende kleinere Schritte
        hin = np.clip((e.s / grenze - P["ziel"]) / 0.12, 0, 1) * P["schritt"]
        auftrag = _verteilt(g.shape, o, h, e.X, hin, P["weite"])
        huelle = _verteilt(g.shape, o, h, e.X, e.s / grenze, P["weite"])
        ab = np.clip((P["leer"] - huelle) / P["leer"] * 2.2, 0, 1) * P["schritt"] * ruhe * (huelle > 1e-3) * (auftrag < 0.05)
        nah = np.abs(g) < 8
        voll = lambda q: float(np.clip(0.5 - q / h, 0, 1).sum())  # noqa: E731
        soll = voll(g[nah]) - (voll(g) * P["rate"] * ruhe * np.clip((1.12 - smax / grenze) / 0.12, 0.15, 1))
        a, b = 0.0, 1.0                                          # Abnahme so dosieren, dass die Lastwege nicht springen
        for _ in range(12):
            m = (a + b) / 2
            a, b = (m, b) if voll(g[nah] - auftrag[nah] + m * ab[nah]) > soll else (a, m)
        g = np.where(nah, g - auftrag + a * ab, g).astype(np.float32)
        if P["glatt"]:
            g = np.where(np.abs(g) < 8, nd.gaussian_filter(np.clip(g, -12, 12), P["glatt"] / h), g)
        g = sauber(g)
    melde(f"Umlagern: Runde {beste[2] + 1} gewählt, {'hält überall' if beste[0][0] else 'Grenze nicht überall erreicht'}")
    return beste[1], verlauf, beste[0][0]


def _groesstes(f):
    from scipy.ndimage import label
    l, n = label(f < 0)
    if n < 2:
        return f
    c = np.bincount(l.ravel())
    c[0] = 0
    return np.where((l > 0) & (l != c.argmax()), 0.5, f).astype(np.float32)
