"""Der ganze Ablauf: Nährboden -> Keimung -> Anpassung -> Haut + Strangprüfung -> Feinschritt -> Feld in Endauflösung."""
import time

import numpy as np
from scipy import ndimage

from . import haut, kern, pruefen
from .aufgabe import FREI, Aufgabe, kehl_max, kehl_min, weich_max, weich_min
from .geflecht import anpassen, form, keimen, probe
from .naehrboden import naehrboden
from .optimum import optimiere

VOREINSTELLUNG = dict(
    anteil=0.20,        # Materialanteil des Nährbodens am Bauraum
    masse=2.6,          # Masse in kg, mit der die Topologie bestimmt wird (None = reines Strangnetz)
    r_filter=6.0,       # kleinste Wanddicke der Häute in mm (ungefähr)
    optimum=30,
    abstand=20.0,       # Maschenweite des Geflechts in mm
    p99=220.0,          # Zielwert der Vergleichsspannung (99 %-Quantil) in MPa
    rmin=3.0,           # kleinster Strangradius in mm
    rmax=9.0,
    kehle=7.0,          # kleinster Kehlradius in mm, Löcher unter dem Doppelten wachsen zu
    grenze=1.2,         # Stränge fallen weg, wenn sie weniger Steifigkeit als grenze x Masse bringen
    straken=3.0,
    h=2.5, h_fein=1.5,  # Rechengitter grob / fein in mm
    h_form=0.8,         # Gitter der Endform in mm
    anpassung=16, haut=8, runden=4, haut_fein=24,
    saat=0,
)


def umfuellen(f, alt, neu):
    """Abstandsfeld kubisch auf ein anderes Gitter (Ursprung = erste Zellmitte, n, h) bringen."""
    (o0, h0), (o1, n1, h1) = alt, neu
    koeff = ndimage.spline_filter(np.clip(f, -6 * h0, 6 * h0).astype(np.float32), 3, output=np.float32)
    from concurrent.futures import ThreadPoolExecutor
    ax = [(o1[q] + h1 * np.arange(n1[q]) - o0[q]) / h0 for q in range(3)]
    aus = np.empty(n1, np.float32)

    def scheibe(b):
        X = np.meshgrid(ax[0][b], ax[1], ax[2], indexing="ij")
        aus[b] = ndimage.map_coordinates(koeff, X, order=3, prefilter=False, mode="nearest", output=np.float32)
    with ThreadPoolExecutor() as p:
        list(p.map(scheibe, np.array_split(np.arange(n1[0]), 32)))
    return aus


def lagermantel(auf, bau, o, h):
    """Rohre der großen Lager mit runder Außenkante, begrenzt auf den Bauraum."""
    X = np.stack(np.meshgrid(*[o[q] + h * np.arange(bau.shape[q], dtype=np.float32) for q in range(3)], indexing="ij"), -1)
    gross = np.full(bau.shape, 1e3, np.float32)
    for a in auf.anschluesse:
        if a.rund and a.R >= 15:
            gross = np.minimum(gross, a.prisma(X, a.wand, rund=a.kante))
    return weich_max(gross, bau, 1.0)


def endform(auf, f, h, kehle, straken=3.0, melde=None):
    """Feld in Endauflösung, ohne Bohrungen. Rückgabe (f, Ursprung, h)."""
    o = auf.g0 + auf.h / 2
    n = tuple(int(np.ceil((k - 1) * auf.h / h)) for k in auf.n)
    g = umfuellen(f, (o, auf.h), (o, n, h))
    def XF():
        return np.stack(np.meshgrid(*[o[q] + h * np.arange(n[q], dtype=np.float32) for q in range(3)], indexing="ij"), -1)
    X = XF()
    fest = auf.formfelder(X)[0]
    loch = np.full(n, 1e3, np.float32)                          # nur Bohrungen, die später exakt geschnitten werden
    for a in auf.anschluesse:
        if a.rund:
            loch = np.minimum(loch, a.prisma(X, 0, L=a.L + 2 * FREI))
    zapfen = np.full(n, 1e3, np.float32)                        # Füllung endet in der Stirnfläche, sonst entsteht dort eine Schneide
    for a in auf.anschluesse:
        if a.rund:
            zapfen = np.minimum(zapfen, a.prisma(X, 2.0, L=a.L - 1.0))
    del X
    bau = kern.netzabstand(auf.tri_zu, n, o, h, 8.0)
    fest = weich_max(fest, bau, 1.0)
    gross = lagermantel(auf, bau, o, h)                         # Mantel der großen Lager frei von Beulen

    def sauber(g):
        return haut.augen_saeubern(haut.augen_saeubern(g, fest, h), gross, h, film=4.5)
    g = sauber(haut.mindestdicke(kern.abstand(g, h), h))
    if straken:
        g = sauber(kern.abstand(haut.straken(g, o, h, straken, melde=melde), h))
    g = kehl_min(g, fest, 5.0, h)
    g = np.minimum(g, weich_max(zapfen, bau, 1.0))              # Bohrung vorerst gefüllt
    g = kern.abstand(np.asarray(g, np.float32), h)
    s = 2.4 / h
    a = ndimage.gaussian_filter(g, s, truncate=3)
    g = a + 0.9 * (a - ndimage.gaussian_filter(a, s, truncate=3))
    g = haut.schliessen(np.asarray(g, np.float32), h, kehle)
    g = kehl_max(g, bau, 3.0, h)
    g = kern.abstand(np.asarray(ndimage.gaussian_filter(g, 0.8 / h), np.float32), h)
    g = haut.mindestdicke(g, h)                             # das Ausrunden kann Reste wieder verbinden
    return g, loch, bau, o, h


def lauf(pfad, melde=print, merken=None, **kw):
    P = {**VOREINSTELLUNG, **kw}
    t0 = time.time()
    M = merken or (lambda *a: None)
    A = Aufgabe(pfad, P["h"])
    x, S = naehrboden(A, P["anteil"], melde=melde)
    M("naehrboden", A, x)
    n = keimen(A, S, dichte=x, abstand=P["abstand"], r0=P["rmin"], saat=P["saat"])
    M("keimung", A, n.kopie())
    melde(f"Keimung: {len(n.seg)} Segmente, {n.straenge().max() + 1} Stränge")
    v1 = []
    if P["masse"]:
        n.glaetten(A)
    else:
        n, v1, _, _ = anpassen(A, n, 0.85 * P["p99"], P["anpassung"], rmin=P["rmin"], rmax=P["rmax"], melde=melde,
                               merken=lambda it, net, sp, f: M("anpassung", A, f))
    haut.vorbereiten(A)
    f, _ = form(A, n, mit_loch=False)
    if P["masse"]:
        netzfeld = np.clip(0.5 - f / A.h, 0, 1)
        r = optimiere(A, 0.15 + 0.45 * x + 0.55 * netzfeld, P["masse"], P["p99"], P["r_filter"], (P["optimum"], 0), melde=melde,
                      statik=S, merken=lambda it, xf, rho, vm: M("optimum", A, (0.5 - rho) * A.h))
        haut_f = kern.abstand(np.where(A.innen, 0.5 - r["xf"], 0.5).astype(np.float32), A.h)
        f = weich_min(f, haut_f, 6.0)
        v1 = r["verlauf"]

    def kernnetz(B, netz):
        k = netz.kopie()
        k.R[:] = 0.8 * P["rmin"]
        return form(B, k, mit_loch=False)[0]
    druck = [None]
    opt = dict(kehle=P["kehle"], melde=melde)

    def w(B, f, N, st, stufe, **mehr):
        *aus, druck[0] = haut.wachsen(B, f, P["p99"], N, kernnetz(B, n), statik=st, druck=druck[0],
                                      merken=lambda it, g, vm: M(stufe, B, g), **opt, **mehr)
        return aus
    f, v2, _, vm = w(A, f, P["haut"], S, "haut")
    protokoll = []
    for r in range(P["runden"]):
        liste, weg, nr, zelle, c0 = pruefen.pruefe(A, n, f, S, grenze=P["grenze"], zeit=15, melde=melde)
        raus, kn = [], 0
        if weg:
            anteil = 0.6 if r < P["runden"] - 1 else 1.0
            while True:                                          # alle zusammen dürfen nicht mehr kosten als einzeln erlaubt
                n2, f2, raus = pruefen.entferne(A, n, f, weg, nr, zelle, anteil)
                c = pruefen.nachgiebigkeit(A, f2, S)
                if 0 < c < 1.25 * c0:
                    n, f = n2, f2
                    break
                anteil /= 2
                if anteil < 0.05:
                    raus = []
                    break
        if r:
            n, f, kn, _ = pruefen.kalte_glieder(A, n, f, vm, S, P["p99"], melde=melde)
            f, dm = pruefen.schaelen(A, f, vm, S, P["p99"], melde=melde)
            kn += dm > 0.003
        protokoll.append(dict(runde=r + 1, straenge=len(liste), entbehrlich=len(weg), entfernt=len(raus), kalt=kn, liste=liste))
        if not raus and not kn:
            break
        f, v, _, vm = w(A, f, P["haut"], S, "haut")
        v2 += v
    B = Aufgabe(pfad, P["h_fein"])
    haut.vorbereiten(B)
    druck[0] = np.clip(umfuellen(druck[0], (A.g0 + A.h / 2, A.h), (B.g0 + B.h / 2, B.n, B.h)), 0.75, 2.2)
    f = umfuellen(f, (A.g0 + A.h / 2, A.h), (B.g0 + B.h / 2, B.n, B.h))

    def straken(f):
        g = haut.straken(kern.abstand(f, B.h), B.g0 + B.h / 2, B.h, P["straken"], melde=melde)
        return kern.abstand(haut.einspannen(B, haut.augen_saeubern(g, B.f_fest_glatt, B.h)).astype(np.float32), B.h)
    k = P["haut_fein"] // 4
    f, v, st, vm = w(B, straken(f), k, None, "fein")
    v2 += v
    n, f, kn, _ = pruefen.kalte_glieder(B, n, f, vm, st, P["p99"], zeit=30, melde=melde)
    f, _ = pruefen.schaelen(B, f, vm, st, P["p99"], melde=melde)
    for ruhe in (2.0, 3.0, 4.5):                                # immer ruhiger wachsen, dazwischen straken
        f, v, st, vm = w(B, straken(f), k, st, "fein", glatt=3.0, ruhe=ruhe)
        v2 += v
    melde(f"Rechnung fertig nach {time.time() - t0:.0f} s")
    return dict(auf=B, netz=n, f=f, vm=vm, statik=st, anpassung=v1, haut=v2, pruefung=protokoll, par=P)
