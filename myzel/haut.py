# Urheber: Tristan Glas, © 2026
"""Dickenwachstum der Myzelhaut: die Oberfläche wandert mit der Beanspruchung (wie Holz oder Knochen).

Wo die Spannung an der Oberfläche über dem Zielwert liegt, lagert sich Material an, darunter wird abgetragen.
Dazu ein volumentreuer Krümmungsfluss, der Grate abträgt und Kehlen füllt. Ergebnis: Freiform ohne Kerben.
"""
import time

import numpy as np
from scipy import ndimage
from scipy.spatial import cKDTree

from . import kern
from .aufgabe import kehl_max, kehl_min, weich_max
from .wachstum import Statik
from .kern import nd


def _glatt(a, s):
    return nd.gaussian_filter(a, s, truncate=2.5)


def einspannen(auf, f, kern_f=None, kehle=9.0):
    """Lageraugen anbinden, Bauraum und Bohrungen einhalten."""
    if kern_f is not None:
        f = kehl_min(f, kern_f, 3.0, auf.h)
    f = kehl_min(f, auf.f_fest_glatt, kehle, auf.h)
    f = kehl_max(f, auf.f_bau, 3.0, auf.h)
    return auf.verfahren.formen(f, auf.h, auf.f_bau, auf.f_fest_glatt) if auf.verfahren.zwang else f


def schliessen(f, h, r):
    """Kein Kehlradius unter r: Fläche um r nach außen und wieder zurück. Löcher unter 2r verschwinden."""
    g = kern.abstand((f - r).astype(np.float32), h)
    return np.minimum(f, kern.abstand((g + r).astype(np.float32), h))


def oeffnen(f, h, r):
    """Kein Grat unter r."""
    return -schliessen(-f, h, r)


def _netz(f, o, h, kante):
    """Gleichmäßiges Dreiecksnetz der Nullfläche."""
    from . import flaeche
    from .kern import netz
    V, F = netz.vernetze(*flaeche.dreiecke(f, o, h), kante, 5, (f, o, h), fein=0.75)
    return flaeche.Feld(f, o, h).projiziere(V, 4), F


def _normalen(V, F):
    q = np.cross(V[F[:, 1]] - V[F[:, 0]], V[F[:, 2]] - V[F[:, 0]])
    N = np.stack([sum(np.bincount(F[:, i], q[:, d], len(V)) for i in range(3)) for d in range(3)], 1)
    return N / np.maximum(np.linalg.norm(N, axis=1), 1e-9)[:, None]


def _matrizen(V, F, kante):
    """Kotangens-Laplace (positiv) und Fläche je Punkt."""
    import scipy.sparse as sp
    n = len(V)
    W, fl = sp.csc_matrix((n, n)), np.zeros(n)
    for i, j, k in ((0, 1, 2), (1, 2, 0), (2, 0, 1)):
        a, b = V[F[:, i]] - V[F[:, k]], V[F[:, j]] - V[F[:, k]]
        kr = np.maximum(np.linalg.norm(np.cross(a, b), axis=1), 1e-6)
        w = np.clip((a * b).sum(1) / kr, 0.02, 5) / 2
        W = W + sp.csc_matrix((np.r_[w, w], (np.r_[F[:, i], F[:, j]], np.r_[F[:, j], F[:, i]])), (n, n))
        fl += np.bincount(F[:, k], kr / 6, n)
    return sp.diags(np.asarray(W.sum(1)).ravel()) - W, np.maximum(fl, 0.05 * kante**2)


def _loese(A):
    from . import direkt
    if direkt.vorhanden():
        return direkt.Zerlegung(A)
    from scipy.sparse.linalg import splu
    return splu(A.tocsc(), permc_spec="MMD_AT_PLUS_A", diag_pivot_thresh=0.0, options=dict(SymmetricMode=True))


def _radius(f, o, h, V, N):
    """Radius der größten Kugel, die unter jedem Punkt im Material liegt."""
    from . import flaeche
    F_ = flaeche.Feld(f, o, h)
    r, steigt = np.zeros(len(V)), np.ones(len(V), bool)
    for t in np.arange(1, 14, 0.75):
        tief = -F_(V - t * N)
        steigt &= tief > r
        r = np.where(steigt, tief, r)
    return np.clip(r, 1.5, 9.0)


def straken(f, o, h, staerke=3.0, breite=9.0, runden=2, kante=1.7, melde=None, bis=9.0):
    """Beulen aus der Fläche nehmen, ohne die Stränge dünner zu machen.

    Löst (M + L M^-1 q L) x = M x0 (dünne Platte, L = Kotangens-Laplace, q = staerke * Radius der Umgebung hoch 4).
    Kurze Wellen verschwinden mit der vierten Potenz der Wellenzahl. Der Dickenverlust wird entlang der Fläche über
    `breite` mm gemittelt und normal zur Fläche zurückgegeben: Die mittlere Dicke bleibt, die Beule nicht.
    bis: größter Radius in mm, nach dem sich die Stärke richtet. Klein gewählt gehen nur kurze Wellen weg, dicke Naben bleiben, wie sie sind."""
    import scipy.sparse as sp
    from . import flaeche
    V, F = _netz(f, o, h, kante)
    N = _normalen(V, F)
    r, V0, rn = _radius(f, o, h, V, N), V.copy(), None
    for _ in range(runden):
        L, fl = _matrizen(V, F, kante)
        M = sp.diags(fl)
        weich = _loese(M + breite**2 * L)
        # Radius der Umgebung, nicht des Punkts: Ein Pickel auf einem Strang soll verschwinden, nicht geschützt werden
        rn = weich.solve(fl * r) if rn is None else rn
        lam = staerke * (0.9 * rn).clip(1.5, bis)**4
        X = _loese(M + L @ sp.diags(lam / fl) @ L).solve(fl[:, None] * V)
        for _ in range(4):
            N = _normalen(X, F)
            X = X + weich.solve(fl * ((V0 - X) * N).sum(1))[:, None] * N
        V = X
    g = kern.netzabstand(V[F], f.shape, o, h, 8 * h)
    if melde:
        e = [flaeche.euler(flaeche.dreiecke(x, o, h)[1]) for x in (f, g)]
        melde(f"Straken: {len(V)} Punkte, mittlere Verschiebung {np.abs(((V - V0) * _normalen(V, F)).sum(1)).mean():.2f} mm, "
              f"Volumen {(g < 0).sum() / max((f < 0).sum(), 1) * 100 - 100:+.1f} %, Eulerzahl {e[0]} -> {e[1]}")
    return g


def dickentreu(neu, alt, h, weite=4.0):
    """Glätten macht dünne Streben dünner. Der Verlust kommt dort zurück, wo er entstand: Der örtliche Mittelwert der Verschiebung zwischen
    alter und neuer Fläche fällt heraus, übrig bleibt, dass kurze Wellen verschwinden. weite: so weit reicht die Mittelung in mm."""
    neu, rand = kern.abstand(np.asarray(neu, np.float32), h), (np.abs(alt) < h).astype(np.float32)
    flaeche = np.maximum(nd.gaussian_filter(rand, weite / h), 1e-3)
    for _ in range(2):
        d = nd.gaussian_filter((np.clip(neu - alt, -2, 2) * rand).astype(np.float32), weite / h) / flaeche
        neu = kern.abstand(np.where(np.abs(alt) < 8, neu - d, neu).astype(np.float32), h)
    return neu


def mittellinien(innen, h, laenge=15.0):
    """Die Achsen aller Stränge von Knoten zu Knoten, je ein Feld aus Gitterpunkten der Reihe nach. laenge: kürzere in mm fallen weg."""
    from skimage.morphology import skeletonize
    linie = skeletonize(innen) > 0
    kugel = np.ones((3, 3, 3), np.int32)
    knoten = linie & (ndimage.convolve(linie.astype(np.int32), kugel, mode="constant") > 3)
    lab, _ = ndimage.label(linie & ~knoten, kugel)
    wege = []
    for i, sl in enumerate(ndimage.find_objects(lab), 1):
        P = np.argwhere(lab[sl] == i)
        if len(P) * h < 0.6 * laenge:
            continue
        nah = np.abs(P[:, None] - P[None]).max(2) == 1 if len(P) < 3000 else None
        if nah is None:
            continue
        enden = np.nonzero(nah.sum(1) == 1)[0]
        if len(enden) != 2:                                     # ein geschlossener Ring hat keine Enden
            continue
        reihe, war = [int(enden[0])], np.zeros(len(P), bool)
        war[reihe[0]] = True
        while True:
            n = np.nonzero(nah[reihe[-1]] & ~war)[0]
            if not len(n):
                break
            reihe.append(int(n[0]))
            war[n] = True
        Q = P[reihe] + [q.start for q in sl]
        if np.linalg.norm(np.diff(Q, axis=0), axis=1).sum() * h > laenge:
            wege.append(Q)
    return wege


def begradigen(f, o, h, welle=60.0, duenn=6.0, hoechstens=3.0, fest=None):
    """Dünne Streben gerade ziehen. Eine wellige Strebe trägt ihre Kraft außermittig und biegt sich, straken() darf sie aber kaum anfassen, sonst
    wird sie dünner. Hier wandert deshalb die Achse, nicht die Oberfläche: Jeder Querschnitt fährt als Ganzes mit und behält seine Form.

    welle: kürzere Wellen verschwinden, längere Bögen bleiben. duenn: halbe Dicke, bis zu der eine Strebe als dünn gilt, dickere stehen fest.
    hoechstens: größter Weg in mm. fest: Pflichtmaterial wie die Lagerringe, das bleibt stehen. Rückgabe: (Feld, mittlerer Weg der dünnen Streben in mm)."""
    f = np.asarray(f, np.float32)
    innen = f < 0
    orte, wege = [], []
    for Q in mittellinien(innen, h):
        P, n = Q * float(h), len(Q)
        # Das Skelett springt von Zelle zu Zelle. Der Schwerpunkt der Umgebung liegt genauer, sonst glättet man nur das Gitter
        s = np.r_[0, np.cumsum(np.linalg.norm(np.diff(P, axis=0), axis=1))]
        G = np.exp(-0.5 * ((s[:, None] - s[None]) / 2.0)**2)
        P = (G / G.sum(1, keepdims=True)) @ P
        halb = np.quantile(-f[tuple(Q.T)], 0.7)
        if halb > duenn or n < 6:
            continue
        T = np.gradient(P, axis=0)
        T /= np.maximum(np.linalg.norm(T, axis=1, keepdims=True), 1e-9)
        schritt = s[-1] / (n - 1)
        D = np.diff(np.eye(n), 2, axis=0) / schritt**2
        # Die Enden sitzen im Knoten fest, und was dort schon dicker ist, bleibt ebenfalls stehen
        w = 1 + 300 * np.clip((-f[tuple(Q.T)] / max(halb, 1e-3) - 1.25) / 0.5, 0, 1)
        w[[0, -1]] = 1e4
        if fest is not None:
            w = np.where(fest[tuple(Q.T)] < 2, 1e4, w)
        u = np.linalg.solve(np.diag(w) + (welle / (2 * np.pi))**4 * D.T @ D, w[:, None] * P) - P
        u -= (u * T).sum(1, keepdims=True) * T
        u *= np.minimum(1, hoechstens / np.maximum(np.linalg.norm(u, axis=1, keepdims=True), 1e-9))
        orte.append(P)
        wege.append(u)
    if not orte:
        return f, 0.0
    orte, wege = np.concatenate(orte), np.concatenate(wege)
    mittel = float(np.linalg.norm(wege, axis=1).mean())
    band = np.argwhere(f < hoechstens + 4 * h)
    x = band * float(h)
    baum = cKDTree(orte)
    weg = np.zeros_like(x)
    k = min(8, len(orte))
    for _ in range(3):                                          # gesucht ist, woher der Punkt kommt, nicht wohin er geht
        d, i = baum.query(x - weg, k=k, workers=-1)
        g = np.exp(-0.5 * ((d - d[:, :1]) / 2.0)**2) * np.clip((3.0 * duenn - d) / duenn, 0, 1)
        weg = (g[..., None] * wege[i]).sum(1) / np.maximum(np.exp(-0.5 * ((d - d[:, :1]) / 2.0)**2).sum(1), 1e-9)[:, None]
    if fest is not None:
        weg *= np.clip((fest[tuple(band.T)] - 1) / 4, 0, 1)[:, None]
    neu = f.copy()
    neu[tuple(band.T)] = ndimage.map_coordinates(f, ((x - weg) / h).T, order=1, mode="nearest")
    return kern.abstand(neu, h), mittel


def faeden_raus(f, h, r=2.0):
    """Alles unter 2r Dicke fällt weg, dazu lose Teile: nicht gießbar und nicht vernetzbar. Was dicker ist, behält seine Oberfläche.
    Gesucht wird darum die Mitte der dicken Stellen. Öffnen auf dem Gitter nähme einem 6 mm breiten Steg bei jedem Aufruf 12 bis 25 %."""
    f = np.asarray(f, np.float32)
    mitte = f < -max(r - 0.5 * h, 0.1 * h)
    if not mitte.any():
        return f
    g = np.maximum(f, nd.abstand_zu(mitte) * h - (r + h)).astype(np.float32)
    lab, n = ndimage.label(g < 0)
    if n > 1:
        g = np.where((lab > 0) & (lab != 1 + np.argmax(np.bincount(lab.ravel())[1:])), h, g)
    return kern.abstand(g.astype(np.float32), h) if ((f < 0) & (g >= 0)).any() else f


def rillen_fuellen(f, h, r):
    """Wie schliessen(), aber nur, wo wirklich eine Rille ist. Das Schließen hebt auch glatte Flächen um ein paar Mikrometer an. Bei einer
    großen Haut sind das in jeder Runde einer Schleife zwei Dutzend Gramm."""
    d = f - schliessen(f, h, r)
    return (f - d * np.clip((d / h - 0.1) / 0.2, 0, 1)).astype(np.float32)


def mindestdicke(f, h, r=2.4):
    """Glieder unter 2r Dicke auf 2r bringen statt sie zu zerschneiden. Haarfeine Reste fallen weg."""
    offen = oeffnen(f, h, r)
    duenn = (f < 0) & (offen > 0.3 * h)
    mitte = duenn & (f < -0.35) & (f <= nd.minimum_filter(f, 3) + 0.25 * h)
    # Grate dicker Körper sind auch "dünn"; gemeint sind nur Glieder, die auf beiden Seiten frei stehen
    mitte &= offen > np.minimum(0.8, r / 2)
    if mitte.any():
        d = nd.abstand_zu(mitte) * h
        # Die Mittellinie liegt meist zwischen den Zellen. Aus den Nachbarn folgt, wo genau, sonst würde das Glied um bis zu 1,4 h zu dick
        k = np.argwhere(mitte)
        achse = k.astype(np.float32) * h
        for i in range(3):
            e = np.eye(3, dtype=int)[i]
            auf, ab = (f[tuple(np.clip(k + v * e, 0, np.array(f.shape) - 1).T)] for v in (1, -1))
            achse[:, i] -= np.clip(0.5 * (auf - ab), -0.5 * h, 0.5 * h)
        # Wer den Radius auf der Achse schon hat, bleibt: Sonst wüchse das Glied bei jedem Aufruf ein Stück weiter
        achse = achse[np.linalg.norm(achse - k * h, axis=1) - f[mitte] < r - 0.1 * h]
        band = np.argwhere(d < r + 3 + h)
        d = np.full(f.shape, np.inf, np.float32)
        if len(achse):
            d[tuple(band.T)] = cKDTree(achse).query(band * h, workers=-1)[0]
            a = np.clip(0.5 + 0.5 * (f - (d - r)) / 2.0, 0, 1)
            f = np.where(d < r + 3, np.minimum(f, d - r) - 2.0 * a * (1 - a) * 0.5, f)
            f = kern.abstand(np.asarray(f, np.float32), h)
    return faeden_raus(f, h, 0.55 * r)


def augen_saeubern(f, fest, h, film=2.0, tiefe=3.0):
    """Dünne Filme (bis ~film mm) auf den Lageraugen ablösen, damit deren Zylinder und Stirnflächen exakt bleiben."""
    rest = kern.abstand(np.maximum(f, -(fest + tiefe)).astype(np.float32), h)
    rest = oeffnen(rest, h, (film + tiefe) / 2)
    # weicher Übergang, sonst bleibt am Rand des gereinigten Bereichs eine Narbe stehen
    t = np.clip((3 * film + tiefe + 6 - fest) / 8, 0, 1)
    t = t * t * (3 - 2 * t)
    return _bruecken_lassen(f, np.minimum(f + t * (np.maximum(f, rest) - f), np.where(t > 0, fest, f)).astype(np.float32))


def _bruecken_lassen(alt, neu):
    """Was zwischen alt und neu verschwand und zwei nun getrennte Körper verband, war kein Film, sondern ein dünner Strang: der bleibt."""
    koerper, n = ndimage.label(neu < 0)
    if n < 2:
        return neu
    weg, k = ndimage.label((alt < 0) & (neu >= 0), np.ones((3, 3, 3)))
    halten = np.zeros(k + 1, bool)
    for i, sl in enumerate(ndimage.find_objects(weg), 1):
        sl = tuple(slice(max(q.start - 1, 0), q.stop + 1) for q in sl)
        nachbarn = koerper[sl][ndimage.binary_dilation(weg[sl] == i, np.ones((3, 3, 3)))]
        halten[i] = len(np.unique(nachbarn[nachbarn > 0])) > 1
    if not halten.any():
        return neu
    return np.where(ndimage.binary_dilation(halten[weg], np.ones((3, 3, 3))), np.minimum(alt, neu), neu)


def vorbereiten(auf):
    fest, _ = auf.formfelder(auf.zellen())
    auf.f_fest_glatt = weich_max(fest, auf.f_bau, 1.0).astype(np.float32)
    gross = np.full(auf.n, 1e3, np.float32)                     # nur die großen Lagerbuchsen
    for a in auf.anschluesse:
        if a.rund and a.R >= 15:
            gross = np.minimum(gross, a.prisma(auf.zellen(), a.wand, rund=a.kante))
    auf.f_gross = weich_max(gross, auf.f_bau, 1.0).astype(np.float32)


def wachsen(auf, f, sigma, schritte=40, kern_f=None, tempo=0.9, glatt=2.5, tol=5e-3, statik=None,
            kehle=3.5, weit=7.0, ruhe=0.0, druck=None, melde=print, merken=None):
    """f: Abstandsfeld auf Zellmitten (innen negativ, ohne Bohrungen). sigma: Zielspannung in MPa.
    druck: örtlicher Wachstumsdruck (Lagrange-Multiplikator der Spannungsgrenze), wird mitgeführt."""
    t0, h = time.time(), auf.h
    vorbereiten(auf)
    st = statik or Statik(auf)
    st.nur_nachweis()
    f = kern.abstand(einspannen(auf, f, kern_f), h)
    verl = []
    v = np.zeros(auf.n, np.float32)
    gut = None
    if druck is None or druck.shape != auf.n:
        druck = np.ones(auf.n, np.float32)
    for it in range(schritte + 1):
        voll = np.maximum(f, -auf.f_loch)
        rho = np.clip(0.5 - voll / h, 0, 1) * auf.innen
        st.rechne(rho, 1.0, tol=tol)
        vm = st.mises()
        ma = (rho > 0.5) & st.maske
        c = st.arbeit()
        if not c > 0 or (gut and c > 1.6 * gut[1]):        # Schritt war zu groß: zurück und halb so schnell
            if gut is None or tempo < 0.1:
                raise RuntimeError(f"Bauteil trägt nicht (Schritt {it}, Nachgiebigkeit {c:.3g})")
            f, tempo, v = gut[0], tempo / 2, v * 0
            st.vergiss()
            continue
        gut = f, c
        verl.append(dict(it=it, masse=float(rho.sum() * h**3 * auf.werkstoff["rho"]), p99=float(np.quantile(vm[ma], .99)),
                         sigma=float(sigma), max=float(vm[ma].max()), mitte=float(np.median(vm[ma])), c=c, t=time.time() - t0))
        if merken:
            merken(it, voll, vm)
        if melde and (it % 10 == 0 or it == schritte):
            q = verl[-1]
            melde(f"Haut {it}/{schritte}  {q['masse']:.3f} kg  Median {q['mitte']:.0f}  P99 {q['p99']:.0f}  max {q['max']:.0f} MPa  "
                  f"Nachgiebigkeit {c:.0f}  CG {st.its}  {q['t']:.0f} s")
        if it == schritte:
            break
        # Spannung von innen auf die Oberfläche fortsetzen, Spitzen betont (Potenzmittel). Der weite Anteil
        # lässt Glieder nach innen wachsen, deren heiße Seite am Bauraumrand liegt.
        w = np.where((rho > 0.25) & st.maske, rho**2, 0)
        q = np.minimum(vm / sigma, 4).astype(np.float32)
        def feldmittel(breite, p):
            b = _glatt(w.astype(np.float32), breite)
            return np.where(b > 1e-3, (_glatt(q**p * w, breite) / np.maximum(b, 1e-3))**(1 / p), 0.5)
        lokal, umgebung = feldmittel(1.2, 4), feldmittel(weit / h, 8)
        druck = np.clip(druck * (1 + 0.12 * np.clip(1.12 * umgebung - 1, -0.5, 1)), 0.75, 2.2)
        # Kalte Backen neben einem heißen Kern dürfen sich nicht hinter dessen Spannung verstecken.
        warm = np.clip((lokal - 0.15) / 0.25, 0, 1)
        s = np.maximum(lokal, 0.8 * umgebung * warm) * _glatt(1 + (druck - 1) * warm, 3 / h)
        ziel = np.clip(1.2 * (s - 1), -0.6, 1.0)
        v = 0.4 * v + 0.6 * _glatt(ziel.astype(np.float32), max(1.0, ruhe / h))
        nah = np.abs(f) < 4 * h
        f = np.where(nah, f - tempo * v, f)
        g = _glatt(f, glatt / h)                  # volumentreu: Welligkeit geht weg, Dicke bleibt
        g = g + 0.9 * (g - _glatt(g, glatt / h))
        g = 0.4 * f + 0.6 * g
        # Mit Formzwang hält kein Stützgerüst die Stege. Glätten darf sie dann nur langsam dünner machen, sonst schleift es sie
        # weg. Und was trägt und dünner ist als die Mindestwand oder zwei Gittermaschen, wächst.
        if auf.verfahren.zwang:
            f = np.minimum(g, f + 0.05 * h).astype(np.float32)
            duenn = (f < 0) & (oeffnen(f, h, max(auf.verfahren.dicke(2.4), 1.1 * h)) > 0.3 * h)
            f = f - 0.35 * h * np.clip(1.5 * _glatt(ndimage.binary_dilation(duenn).astype(np.float32), 1.0), 0, 1) * np.clip((lokal - 0.25) / 0.25, 0, 1)
        else:
            f = g
        if it % 3 == 2 or it >= schritte - 2:
            f = augen_saeubern(f, auf.f_fest_glatt, h)
        # abgerissene Inseln verschwinden
        f = np.where((f < 0) & ~ndimage.binary_dilation(st.maske, iterations=2), 0.5 * h, f)
        f = kern.abstand(einspannen(auf, f, kern_f).astype(np.float32), h)
        if kehle and (it % 4 == 3 or it >= schritte - 2):
            f = kern.abstand(kehl_max(schliessen(f, h, kehle), auf.f_bau, 3.0, h).astype(np.float32), h)
    return f, verl, st, vm, druck


def formen(auf, f, sigma, schritte=8, breite=8.0, rmin=2.8, kante=1.7, statik=None, tol=4e-3, melde=print, merken=None, filme=True):
    """Feinform auf der gestrakten Fläche: Die Fläche bleibt stehen, nur ein glattes Dickenfeld wächst darauf.

    Damit entstehen beim Dimensionieren weder Gitterstufen noch neue Beulen. filme=False: dünne Schichten an den
    Augen sind gewollte Wände und bleiben."""
    import scipy.sparse as sp
    st = statik or Statik(auf)
    st.nur_nachweis()
    h, o = auf.h, auf.g0 + auf.h / 2
    if not hasattr(auf, "f_gross"):
        vorbereiten(auf)
    V0, F = _netz(f, o, h, kante)
    N0 = _normalen(V0, F)
    r0 = _radius(f, o, h, V0, N0)
    L, fl = _matrizen(V0, F, kante)
    weich = _loese(sp.diags(fl) + breite**2 * L)
    rp = r0
    r0 = weich.solve(fl * r0)
    D = np.zeros(len(V0))
    verl, best, tempo, risse = [], None, 1.0, 0
    platz = lambda V: nd.lies(auf.f_bau, V, o, h) < -0.3  # noqa: E731

    def form(D):
        f = kern.netzabstand((V0 + D[:, None] * N0)[F], auf.n, o, h, 8 * h)
        f = kern.abstand(f, h)
        if filme:
            f = augen_saeubern(augen_saeubern(f, auf.f_fest_glatt, h), auf.f_gross, h, film=4.5)
        return kern.abstand(einspannen(auf, f).astype(np.float32), h)
    for it in range(schritte + 1):
        rho = np.clip(0.5 - np.maximum(f, -auf.f_loch) / h, 0, 1) * auf.innen
        st.rechne(rho, 1.0, tol=tol)
        vm = st.mises()
        ma = (rho > 0.5) & st.maske
        q = dict(it=it, masse=float(rho.sum() * h**3 * auf.werkstoff["rho"]), p99=float(np.quantile(vm[ma], .99)),
                 max=float(vm[ma].max()), mitte=float(np.median(vm[ma])), c=st.arbeit())
        verl.append(q)
        if merken:
            merken(it, f, vm)
        if melde:
            melde(f"Formen {it}/{schritte}  {q['masse']:.3f} kg  Median {q['mitte']:.0f}  P99 {q['p99']:.0f}  max {q['max']:.0f} MPa  "
                  f"Nachgiebigkeit {q['c']:.0f}")
        if best is not None and not 0 < q["c"] < 1.5 * best[2]:
            risse += 1
            if risse > 3 or it == schritte:
                if melde:
                    melde("Formen: Strang abgerissen, letzter guter Stand bleibt")
                f, vm = best[0], best[1]
                break
            if melde:
                melde(f"Formen: Strang abgerissen, vom letzten guten Stand aus {0.35 * risse:.2g} mm dicker weiter")
            D = best[3] + 0.35 * risse * weich.solve(fl * platz(V0 + best[3][:, None] * N0))
            f = form(D)
            st.vergiss()
            continue
        best = f, vm, q["c"], D
        if it == schritte:
            break
        w = np.where(ma, rho**2, 0).astype(np.float32)
        g = np.maximum(_glatt(w, 0.8), 1e-3)
        feld = (_glatt(np.minimum(vm / sigma, 4).astype(np.float32)**4 * w, 0.8) / g)**0.25
        V = V0 + D[:, None] * N0
        s = np.max([nd.lies(feld, V - t * N0, o, h) for t in (0.7, 2.0)], 0)
        s = np.maximum(weich.solve(fl * np.clip(s, 0.05, 4)**8), 1e-9)**(1 / 8)
        d = tempo * np.clip((r0 + D) * (s - 1) / 2.5, -0.08 * r0, 0.15 * r0)
        if risse:                                               # hier hängt ein Strang am seidenen Faden: nur noch zulegen
            d = np.maximum(d, 0)
        d = np.where(platz(V), d, np.minimum(d, 0))
        D = np.maximum(D + weich.solve(fl * d), np.maximum(-0.45 * r0, np.minimum(rmin - rp, 0.5)))
        f = form(D)
    return f, verl, st, vm
