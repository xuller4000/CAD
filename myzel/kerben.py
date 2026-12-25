# Urheber: Tristan Glas, © 2026
"""Kerbwachstum nach dem Vorbild der Bäume (CAO nach Mattheck), mit CalculiX als Messgerät.

Ein C3D10-Netz misst die Spannung an der Oberfläche. Wo sie über dem Ziel liegt, wächst Material nach, an kalten
Stellen geht es zurück. Gewachsen wird als glattes Dickenfeld auf der stehenden Fläche, neue Beulen entstehen so nicht.
"""
import time

import numpy as np
from scipy import ndimage
from scipy.spatial import cKDTree

from . import haut, kern, nachweis
from .kern import nd
from .aufgabe import kehl_max, kehl_min, weich_max
from .lauf import lagermantel


def _still(*_):
    pass


def riefen_weg(g, fest, mantel, bau, o, h, staerke=0.12):
    """Wellen unter etwa 10 mm Länge aus der Fläche nehmen, danach die großen Lager wieder exakt rund setzen."""
    g = kern.abstand(haut.straken(g, o, h, staerke, breite=5.0, runden=1), h)
    g = haut.augen_saeubern(np.minimum(g, mantel), mantel, h, film=1.0)
    g = kehl_max(kehl_min(g, fest, 5.0, h), bau, 3.0, h)
    return kern.abstand(np.asarray(g, np.float32), h)


def nasen_weg(auf, g, o, h, K, vm, sigma, bau, anteil=0.22, melde=print):
    """Endkontrolle: Vorsprünge ohne Spannung (Stummel, Nasen) abnehmen, wenn dabei kein Strang verloren geht."""
    n = g.shape
    X = nd.Gitter(o, h, n)
    fest = weich_max(auf.formfelder(X)[0], bau, 1.0)
    innen = g < 0
    s = np.zeros(n, np.float32)
    s[innen] = vm[cKDTree(K).query(X.punkte(innen), workers=-1)[1]]
    kalt = innen & (nd.maximum_filter(s, int(round(3 / h)) | 1) < anteil * sigma) & (fest > 3)
    lab, k = ndimage.label(ndimage.binary_opening(kalt))
    weg, ganz = 0, ndimage.generate_binary_structure(3, 3)
    aus = np.zeros(n, bool)
    for i, sl in enumerate(ndimage.find_objects(lab), 1):
        sl = tuple(slice(max(q.start - 6, 0), q.stop + 6) for q in sl)
        m = lab[sl] == i
        if m.sum() * h**3 < 15:
            continue
        rest = innen[sl] & ~ndimage.binary_dilation(m, iterations=1)
        # Eine Nase hängt nur an einer Stelle; was zwei Seiten verbindet, bleibt für die Strangprüfung
        ring = ndimage.binary_dilation(m, ganz, iterations=3) & rest
        if ndimage.label(ring, ganz)[1] == 1:
            aus[sl] |= m
            weg += m.sum()
    if weg:
        neu = kern.abstand(np.where(aus, np.maximum(g, 0.5 * h), g).astype(np.float32), h)
        a = nd.gaussian_filter(neu, 1.8 / h, truncate=3)
        a = a + 0.9 * (a - nd.gaussian_filter(a, 1.8 / h, truncate=3))
        w = np.clip(1.6 * nd.gaussian_filter(ndimage.binary_dilation(aus, iterations=4).astype(np.float32), 2 / h), 0, 1)
        g = haut.faeden_raus(kern.abstand((neu + w * (a - neu)).astype(np.float32), h), h, 1.4)
    melde(f"Endkontrolle: {weg * h**3 * auf.werkstoff['rho'] * 1000:.1f} g Nasen abgenommen")
    return g


def kerbwachstum(auf, g, loch, bau, o, h, sigma, runden=6, h_netz=4.0, breite=4.5, kante=1.8, rmin=2.7, ordner="ccx",
                 melde=print, merken=None):
    """g: Feld ohne Bohrungen (Endform), sigma: Zielwert der Oberflächenspannung in MPa. Rückgabe: bestes Feld, Verlauf."""
    import scipy.sparse as sp
    n = g.shape
    X = nd.Gitter(o, h, n)
    fest = weich_max(auf.formfelder(X)[0], bau, 1.0).astype(np.float32)
    mantel = lagermantel(auf, bau, o, h)
    voll_loch = np.full(n, 1e3, np.float32)
    for a in auf.anschluesse:
        voll_loch = np.minimum(voll_loch, a.prisma(X, 0, L=a.L + 20))

    def lies(feld, P):
        return nd.lies(feld, P, o, h)
    V0, F = haut._netz(g, o, h, kante)
    N0 = haut._normalen(V0, F)
    L, fl = haut._matrizen(V0, F, kante)
    weich, weit = (haut._loese(sp.diags(fl) + b**2 * L) for b in (breite, 2 * breite))
    rp = haut._radius(g, o, h, V0, N0)
    r0 = weich.solve(fl * rp)
    unten = np.maximum(-0.3 * r0, np.minimum(rmin - rp, 0.4))   # kein Strang wird dünner als rmin
    frei = np.clip((lies(fest, V0) - 0.5) / 2, 0, 1)            # Lageraugen und Bohrungsfüllung bleiben stehen
    D, g0 = np.zeros(len(V0)), g

    def form(D):
        """Feld zur Ausgangsfläche, je Punkt um D nach außen versetzt."""
        neu = kern.abstand(kern.netzabstand((V0 + D[:, None] * N0)[F], n, o, h, 8 * h), h)
        neu = haut.mindestdicke(neu, h, auf.verfahren.dicke(2.4))
        neu = np.where((fest < 0) & (g0 < 0), np.minimum(neu, g0), neu)
        neu = kehl_max(kehl_min(neu, fest, 5.0, h), bau, 3.0, h)
        neu = haut.mindestdicke(kern.abstand(np.asarray(neu, np.float32), h), h, auf.verfahren.dicke(2.2))
        return auf.verfahren.formen(riefen_weg(neu, fest, mantel, bau, o, h), h, bau, fest)
    verl, best, stand = [], None, None
    for r in range(runden + 1):
        t0 = time.time()
        if merken:
            merken(r, g)
        erg, K, E, vm, rk = nachweis.rechne_sicher(ordner, f"kerbe{r}", (np.maximum(g, -voll_loch), o, h), h_netz, auf, auf.nachweise, _still)
        erg["zeit"] = time.time() - t0
        verl.append(erg)
        melde(f"Kerbwachstum {r}/{runden}  {erg['masse']:.3f} kg  u {erg['u']:.2f} mm  P99 {erg['p99']:.0f}  P99,9 {erg['p999']:.0f}  "
              f"max {erg['max']:.0f} MPa bei {np.round(erg['ort']).astype(int).tolist()}  {erg['zeit']:.0f} s")
        # Bewertung: Masse, die auf die Zielspannung hochgerechnet wäre
        guete = erg["masse"] * max(1, erg["p99"] / sigma) * max(1, erg["p999"] / (1.3 * sigma))**0.5
        if best is None or guete < best[0]:
            best = guete, g.copy(), r, K, vm
        if r == runden:
            break
        if stand is not None and erg["u"] > 1.5 * stand[0]:     # beim Wachsen ist ein Strang gerissen: zurück und rundum etwas dicker
            melde("  Dabei ist ein Strang gerissen, zurück zum letzten Stand und rundum dicker")
            D = stand[1] + 0.4 * frei
            g, stand = form(D), (stand[0], D)
            continue
        stand = erg["u"], D
        gut = np.ones(len(rk), bool)
        for a in auf.anschluesse:                              # Einspannränder sind Artefakte der starren Kopplung
            q, z = a.radial(K[rk])
            gut &= ~((q < a.R + 2) & (np.abs(z) < a.L / 2 + 2))
        V = V0 + D[:, None] * N0
        d, i = cKDTree(K[rk][gut]).query(V, k=4, distance_upper_bound=1.5 * h_netz)
        werte = np.r_[np.minimum(vm[rk][gut] / sigma, 3), 0]
        w = np.where(np.isfinite(d), 1 / (d + 0.5), 0)
        s = np.where(w.sum(1) > 0, (w * werte[np.minimum(i, gut.sum())]).sum(1) / np.maximum(w.sum(1), 1e-9), 0.9)
        s = np.maximum(s, 0.05)**8
        s = np.maximum(np.maximum(weich.solve(fl * s), 1e-9)**0.125, 0.9 * np.maximum(weit.solve(fl * s), 1e-9)**0.125)
        schritt = np.clip((r0 + D) * (s - 1) / 2.5, -0.04 * r0, 0.2 * r0) * frei
        schritt = np.where(lies(bau, V) > -0.3, np.minimum(schritt, 0), schritt)
        D = np.maximum(D + weich.solve(fl * schritt), np.where(frei > 0.5, unten, 0))
        g = form(D)
    melde(f"Bester Stand: Runde {best[2]}")
    g = nasen_weg(auf, best[1], o, h, best[3], best[4], sigma, bau, melde=melde)
    return auf.verfahren.formen(g, h, bau, fest), verl, best[2]
