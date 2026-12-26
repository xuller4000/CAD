# Urheber: Tristan Glas, © 2026
"""Der ganze Ablauf: Nährboden -> Keimung -> Anpassung -> Haut + Strangprüfung -> Feinschritt -> Feld in Endauflösung."""
import time

import numpy as np

from . import haut, kern, pruefen
from .aufgabe import FREI, Aufgabe, kehl_max, kehl_min, weich_max, weich_min
from .geflecht import anpassen, form, keimen, probe
from .naehrboden import naehrboden
from .optimum import optimiere
from .umlage import sperrraum
from .wachstum import Statik
from .kern import nd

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
    return nd.umgittern(nd.spline_filter(np.clip(f, -6 * h0, 6 * h0)), o0, h0, nd.Gitter(o1, h1, n1), 3)


def lagermantel(auf, bau, o, h):
    """Rohre der großen Lager mit runder Außenkante, begrenzt auf den Bauraum."""
    X = nd.Gitter(o, h, bau.shape)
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
    X = nd.Gitter(o, h, n)
    fest = auf.formfelder(X)[0]
    loch = np.full(n, 1e3, np.float32)                          # nur Bohrungen, die später exakt geschnitten werden
    for a in auf.anschluesse:
        if a.rund:
            loch = np.minimum(loch, a.prisma(X, 0, L=a.L + 2 * FREI))
    zapfen = np.full(n, 1e3, np.float32)                        # Füllung endet in der Stirnfläche, sonst entsteht dort eine Schneide
    for a in auf.anschluesse:
        if a.rund:
            zapfen = np.minimum(zapfen, a.prisma(X, 2.0, L=a.L - 1.0))
    bau = kern.netzabstand(auf.tri_zu, n, o, h, 8.0)
    zu = sperrraum(auf, nd.Gitter(np.asarray(o, float), h, tuple(n)))
    bau = bau if zu is None else np.maximum(bau, zu)
    fest = weich_max(fest, bau, 1.0)
    gross = lagermantel(auf, bau, o, h)                         # Mantel der großen Lager frei von Beulen

    def sauber(g):
        return haut.augen_saeubern(haut.augen_saeubern(g, fest, h), gross, h, film=4.5)
    g = sauber(haut.mindestdicke(kern.abstand(g, h), h, auf.verfahren.dicke(2.4)))
    if straken:
        g = sauber(kern.abstand(haut.straken(g, o, h, straken, melde=melde), h))
    g = kehl_min(g, fest, 5.0, h)
    g = np.minimum(g, weich_max(zapfen, bau, 1.0))              # Bohrung vorerst gefüllt
    g = kern.abstand(np.asarray(g, np.float32), h)
    s = 2.4 / h
    a = nd.gaussian_filter(g, s, truncate=3)
    g = a + 0.9 * (a - nd.gaussian_filter(a, s, truncate=3))
    g = haut.schliessen(np.asarray(g, np.float32), h, kehle)
    g = kehl_max(g, bau, 3.0, h)
    g = kern.abstand(np.asarray(nd.gaussian_filter(g, 0.8 / h), np.float32), h)
    g = haut.mindestdicke(g, h, auf.verfahren.dicke(2.4))   # das Ausrunden kann Reste wieder verbinden
    return auf.verfahren.formen(g, h, bau, fest), loch, bau, o, h


def lauf(pfad, melde=print, merken=None, **kw):
    P = {**VOREINSTELLUNG, **kw}
    t0 = time.time()
    M = merken or (lambda *a: None)
    A = Aufgabe(pfad, P["h"])
    V = A.verfahren
    P["r_filter"], P["kehle"] = max(P["r_filter"], 2 * V.dicke(0)), V.kehle(P["kehle"])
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
    M("keimung", A, f)
    if P["masse"]:
        netzfeld = np.clip(0.5 - f / A.h, 0, 1)
        r = optimiere(A, 0.15 + 0.45 * x + 0.55 * netzfeld, P["masse"], P["p99"], P["r_filter"], (P["optimum"], 0), melde=melde,
                      statik=S, merken=lambda it, xf, rho, vm: M("optimum", A, (0.5 - rho) * A.h))
        haut_f = kern.abstand(np.where(A.innen, 0.5 - r["xf"], 0.5).astype(np.float32), A.h)
        c = pruefen.nachgiebigkeit(A, haut.einspannen(A, haut_f), S) if V.zwang else 0
        # Mit Formzwang wüchse zwischen übereinanderliegenden Strängen eine Wand, dort zählt nur die Haut, solange sie allein trägt
        f = haut_f if 0 < c < 1.5 * r["verlauf"][-1]["c"] else weich_min(f, haut_f, 6.0)
        v1 = r["verlauf"]

    def kernnetz(B, netz):
        if V.zwang:
            return None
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
    for r in range(0 if V.zwang else P["runden"]):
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

    pruefer = Statik(B)
    pruefer.nur_nachweis()
    bezug = v2[-1]["c"]                                          # fester Vergleich: sonst wird die Form mit jedem Schritt ein Stück weicher

    def fein(f, st, **mehr):
        """Feinschritt. Wird die Form dabei viel weicher als nach dem Grobschritt, zählt der Stand davor. Rückgabe zuletzt: verworfen."""
        g = straken(f)
        f, v, st, vm = w(B, g, k, st, "fein", **mehr)
        if v[-1]["c"] <= max(1.6 * bezug, 1.1 * v[0]["c"]):
            return f, v, st, vm, False
        melde(f"Feinschritt verworfen, Nachgiebigkeit {v[-1]['c']:.0f} statt {bezug:.0f}")
        return (*w(B, g, 0, st, "fein", **mehr), True)

    def straken(f):
        """Glätten, aber kein Lastpfad darf dabei reißen: sonst schwächer glätten, zuletzt die Form rundum dicker ansetzen."""
        alt, beste = bezug, (np.inf, f)
        for staerke, dicker in ((1, 0), (0.3, 0), (0, 0), (0.3, 0.6), (0, 1.0), (0, 1.8)):
            g = kern.abstand(np.maximum(f - dicker, B.f_bau) if dicker else f, B.h)
            if staerke:
                g = haut.straken(g, B.g0 + B.h / 2, B.h, staerke * P["straken"], melde=melde)
            g = kern.abstand(haut.einspannen(B, haut.augen_saeubern(g, B.f_fest_glatt, B.h)).astype(np.float32), B.h)
            c = pruefen.nachgiebigkeit(B, g, pruefer)
            if 0 < c < 1.6 * alt:
                return g
            beste = min(beste, (c, g), key=lambda x: x[0] if x[0] > 0 else np.inf)
            melde(f"Glätten trennt einen Lastpfad, Nachgiebigkeit {c:.0f} statt {alt:.0f}, neuer Versuch")
        return beste[1]                                          # keine hält ganz: die tragfähigste, nicht die letzte
    k = P["haut_fein"] // 4
    f, v, st, vm, _ = fein(f, None)
    v2 += v
    if not V.zwang:
        n, f, kn, _ = pruefen.kalte_glieder(B, n, f, vm, st, P["p99"], zeit=30, melde=melde)
    f, _ = pruefen.schaelen(B, f, vm, st, P["p99"], melde=melde)
    for ruhe in (2.0, 3.0, 4.5):                                # immer ruhiger wachsen, dazwischen straken
        f, v, st, vm, schluss = fein(f, st, glatt=3.0, ruhe=ruhe)
        v2 += v
        if schluss:
            break
    melde(f"Rechnung fertig nach {time.time() - t0:.0f} s")
    return dict(auf=B, netz=n, f=f, vm=vm, statik=st, anpassung=v1, haut=v2, pruefung=protokoll, par=P)
