"""Strangprüfung: jeder Strang wird einzeln gekappt und das Bauteil neu gerechnet.

Maßstab: In einem gleichmäßig beanspruchten Bauteil kostet 1 % weniger Masse 1 % mehr Nachgiebigkeit.
Wer beim Kappen weniger Steifigkeit kostet als seinen Masseanteil, trägt unterdurchschnittlich bei und fliegt raus.
"""
import time

import numpy as np
from scipy import ndimage

from . import kern
from .geflecht import probe, verbunden
from .haut import oeffnen


def straenge_im_bauteil(auf, netz, f, rand=0.8):
    """(Strang je Segment, Strangnummer je Zelle oder -1). Verzweigungen und Augen gehören zu keinem Strang."""
    nr = netz.straenge()
    g = netz.grad()
    _, lab = kern.straenge(netz.seg, netz.P, netz.R, auf.n, auf.g0 + auf.h / 2, auf.h, 14.0)
    s_knoten = np.full(len(netz.P), -1)
    s_knoten[netz.seg.ravel()] = np.repeat(nr, 2)
    knoten = np.nonzero(g > 2)[0]
    from scipy.spatial import cKDTree
    d, i = cKDTree(netz.P[knoten]).query(netz.P)
    innen = (g <= 2) & (d > rand * netz.R[knoten][i]) & (probe(auf.f_fest, netz.P, auf) > 0)
    s_knoten[~innen] = -1
    m = (f < 0) & (lab >= 0) & ~auf.fest
    return nr, np.where(m, s_knoten[np.maximum(lab, 0)], -1)


def pruefe(auf, netz, f, st, grenze=1.0, tol=3e-3, zeit=60, melde=print):
    """Rückgabe: Liste je Strang (nr, masse, dm, dc, nutzen) und Menge der entbehrlichen Stränge."""
    t0, h = time.time(), auf.h
    i0 = st.haupt[0]
    voll = np.maximum(f, -auf.f_loch)
    rho = np.clip(0.5 - voll / h, 0, 1) * auf.innen
    st.rechne(rho, 1.0, tol=tol / 3)
    u0 = st.ub[0].copy()
    c0 = float((st.f[i0] * u0).sum())
    e = st.L.energie(u0).astype(np.float64) * st.rel * auf.werkstoff["E"]
    nr, zelle = straenge_im_bauteil(auf, netz, voll)
    n = nr.max() + 1
    ok = zelle >= 0
    m = np.bincount(zelle[ok], rho[ok], n) / rho.sum()
    en = np.bincount(zelle[ok], e[ok], n) / e.sum()
    liste, weg = [], []
    # Die eigene Energie ist eine untere Schranke für den Steifigkeitsverlust. Liegt sie schon über dem
    # Masseanteil, ist der Strang sicher nützlich; alle anderen werden wirklich gekappt und gerechnet.
    kand = [k for k in np.argsort(en / np.maximum(m, 1e-12)) if m[k] > 0]
    gerechnet = 0
    for k in kand:
        dc = en[k]
        if en[k] < grenze * m[k] and time.time() - t0 < zeit:
            r = rho.copy()
            r[zelle == k] = 0
            st.ub[0] = u0.copy()
            st.rechne(r, 1.0, tol=tol)
            dc = float((st.f[i0] * st.ub[0]).sum()) / c0 - 1
            dc = 9.0 if not np.isfinite(dc) or dc < -0.02 else dc
            gerechnet += 1
            if dc < grenze * m[k]:
                weg.append(k)
        liste.append(dict(nr=int(k), masse=float(m[k] * rho.sum() * h**3 * auf.werkstoff["rho"]), dm=float(m[k]), dc=float(dc)))
    st.ub[0] = u0
    if melde:
        melde(f"Strangprüfung: {len(kand)} Stränge, {gerechnet} einzeln gekappt und gerechnet, {len(weg)} entbehrlich "
              f"({sum(m[k] for k in weg) * 100:.1f} % der Masse)  {time.time() - t0:.0f} s")
    return liste, weg, nr, zelle, c0


def entferne(auf, netz, f, weg, nr, zelle, anteil=1.0):
    """Kappt Stränge im Abstandsfeld und im Netz; Lager dürfen nie abgetrennt werden."""
    raus = []
    # Hängt das Netz selbst schon nicht zusammen, stellt die Haut die Verbindung her; dann entscheidet nur die Rechnung.
    sichern = verbunden(auf, netz)
    for k in weg[:max(1, int(len(weg) * anteil))]:
        t = netz.kopie()
        t.aufraeumen(~np.isin(nr, raus + [k]))
        if not sichern or verbunden(auf, t):
            raus.append(k)
    seg_alt = netz.seg
    netz = netz.kopie()
    bleibt = ~np.isin(nr, raus)
    # freie Enden tragen nie: rekursiv zurückschneiden, bis nur noch Verbindungen übrig sind
    fst = probe(auf.f_fest, netz.P, auf) < 0
    while True:
        g = np.bincount(seg_alt[bleibt].ravel(), minlength=len(netz.P))
        lose = bleibt & ((g[seg_alt] == 1) & ~fst[seg_alt]).any(1)
        if not lose.any():
            break
        bleibt &= ~lose
    # Zellen, die nur zu entfernten Strängen gehören
    P, R = netz.P.copy(), netz.R.copy()
    _, lab = kern.straenge(seg_alt, P, R, auf.n, auf.g0 + auf.h / 2, auf.h, 14.0)
    weg_k = np.ones(len(P), bool)
    weg_k[seg_alt[bleibt].ravel()] = False
    stummel = (lab >= 0) & weg_k[np.maximum(lab, 0)] & (f > -1.5 * R.max()) & (zelle < 0)
    # nur dünne Stummel wegnehmen, keine Löcher in tragende Häute schneiden
    dick = oeffnen(f, auf.h, 1.35 * float(np.median(R))) < 0
    stummel &= ~ndimage.binary_dilation(dick)
    netz.aufraeumen(bleibt)
    m = np.isin(zelle, raus) | stummel
    m = ndimage.binary_dilation(m) & ~auf.fest & ((zelle < 0) | m)
    f = np.where(m, np.maximum(f, 0.7 * auf.h), f).astype(np.float32)
    return netz, kern.abstand(f, auf.h), raus


def kalte_glieder(auf, netz, f, vm, st, sigma, anteil=0.35, tol=3e-3, zeit=15, melde=print, einzeln=None):
    """Zweite Prüfung direkt an der Geometrie: zusammenhängende kalte Bereiche außerhalb der Pflichtaugen werden
    einzeln weggenommen und nachgerechnet. Findet Stummel, tote Schlaufen und Klumpen, die im Netz nicht mehr stehen."""
    t0, i0 = time.time(), st.haupt[0]
    voll = np.maximum(f, -auf.f_loch)
    rho = np.clip(0.5 - voll / auf.h, 0, 1) * auf.innen
    m = rho > 0.3
    heiss = ndimage.maximum_filter(np.where(m, vm, 0), size=max(3, int(round(5 / auf.h)) | 1))
    schutz = kern.abstand(auf.f_fest, auf.h) < 4
    kalt = m & (heiss < anteil * sigma) & ~schutz
    l, n = ndimage.label(kalt)
    if n == 0:
        return netz, f, 0, 0.0
    gr = np.bincount(l.ravel(), rho.ravel(), n + 1)
    st.rechne(rho, 1.0, tol=tol / 3)
    u0 = st.ub[0].copy()
    c0 = float((st.f[i0] * u0).sum())
    weg, dm = [], 0.0
    for k in np.argsort(-gr[1:]) + 1:
        if gr[k] * auf.h**3 < 60 or time.time() - t0 > zeit:
            break
        r = rho.copy()
        r[l == k] = 0
        st.ub[0] = u0.copy()
        st.rechne(r, 1.0, tol=tol)
        c = float((st.f[i0] * st.ub[0]).sum()) / c0 - 1
        if einzeln is not None:
            ort = auf.g0 + (np.array(ndimage.center_of_mass(l == k)) + 0.5) * auf.h
            einzeln.append(dict(ort=ort.round().tolist(), gramm=gr[k] * auf.h**3 * auf.werkstoff["rho"] * 1000,
                                masse_prozent=100 * gr[k] / rho.sum(), steifigkeit_prozent=100 * c))
        if -0.02 < c < gr[k] / rho.sum():
            weg.append(k)
            dm += gr[k] * auf.h**3 * auf.werkstoff["rho"]
    st.ub[0] = u0
    if weg:
        b = ndimage.binary_dilation(np.isin(l, weg)) & (kalt | ~m)
        f = kern.abstand(np.where(b, np.maximum(f, 0.7 * auf.h), f).astype(np.float32), auf.h)
        netz = netz.kopie()
        tot = probe(np.isin(l, weg).astype(np.float32), netz.P, auf) > 0.3
        bleibt = ~tot[netz.seg].any(1)
        test = netz.kopie()
        test.aufraeumen(bleibt)
        if verbunden(auf, test) or not verbunden(auf, netz):
            netz = test
    if melde:
        melde(f"Kalte Glieder: {n} gefunden, {len(weg)} entbehrlich, {dm * 1000:.0f} g  {time.time() - t0:.0f} s")
    return netz, f, len(weg), dm


def schaelen(auf, f, vm, st, sigma, stufen=(0.35, 0.25, 0.15), tol=2e-3, p99=1.08, melde=print):
    """Kaltes Fleisch neben tragendem Kern abschälen: je zusammenhängendem Bereich die größte Schale, die weniger
    Steifigkeit als Masse kostet und die Spannung nicht über p99-fach des alten Werts hebt."""
    t0, i0 = time.time(), st.haupt[0]

    def rechne(g, u=None):
        rho = np.clip(0.5 - np.maximum(g, -auf.f_loch) / auf.h, 0, 1) * auf.innen
        st.ub[0] = u
        st.rechne(rho, 1.0, tol=tol)
        return rho, float((st.f[i0] * st.ub[0]).sum())
    rho, c0 = rechne(f)
    u0, anfang = st.ub[0].copy(), rho.sum()
    vm = st.mises()
    m = rho > 0.3
    heiss = ndimage.maximum_filter(np.where(m, vm, 0), size=3)
    frei = m & (kern.abstand(auf.f_fest, auf.h) > 0)
    erledigt = np.zeros(auf.n, bool)
    for a in stufen:
        l, n = ndimage.label(ndimage.binary_opening(frei & (heiss < a * sigma) & ~erledigt))
        gr = np.bincount(l.ravel(), rho.ravel(), n + 1)
        for k in np.argsort(-gr[1:]) + 1:
            if gr[k] * auf.h**3 < 250 or time.time() - t0 > 40:
                break
            g = kern.abstand(np.where(l == k, np.maximum(f, 0.7 * auf.h), f).astype(np.float32), auf.h)
            r, c = rechne(g, u0.copy())
            dm = 1 - r.sum() / rho.sum()
            nah = ndimage.binary_dilation(l == k, iterations=int(12 / auf.h))
            v = st.mises()
            alt, neu = np.quantile(vm[nah & (rho > .5)], .99), np.quantile(v[nah & (r > .5)], .99)
            if -0.02 < c / c0 - 1 < dm and neu < max(p99 * alt, sigma):
                f, rho, c0, u0 = g, r, c, st.ub[0].copy()
                erledigt |= l == k
    st.ub[0] = u0
    dm = (anfang - rho.sum()) * auf.h**3 * auf.werkstoff["rho"]
    if melde:
        melde(f"Schälen: {dm * 1000:.0f} g kaltes Material abgetragen  {time.time() - t0:.0f} s")
    return f, dm


def nachgiebigkeit(auf, f, st, tol=3e-3):
    rho = np.clip(0.5 - np.maximum(f, -auf.f_loch) / auf.h, 0, 1) * auf.innen
    st.ub[0] = None
    st.rechne(rho, 1.0, tol=tol)
    return float((st.f[st.haupt[0]] * st.ub[0]).sum())
