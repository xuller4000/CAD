# Urheber: Tristan Glas, © 2026
"""Hauptstufe: leichteste Form unter Spannungsgrenze, mit exakten Gradienten (adjungiertes Verfahren) und MMA.

Phase 1 minimiert die Nachgiebigkeit bei fester Masse, Phase 2 die Masse bei begrenzter Spannung.
Das Startfeld ist das gekeimte Myzel; Stränge, die nichts beitragen, verschwinden durch den Gradienten.
"""
import time

import numpy as np

from . import kern
from .wachstum import Faltung, Huelle, Statik

MI = np.array([[1, -.5, -.5, 0, 0, 0], [-.5, 1, -.5, 0, 0, 0], [-.5, -.5, 1, 0, 0, 0], [0, 0, 0, 3, 0, 0], [0, 0, 0, 0, 3, 0], [0, 0, 0, 0, 0, 3]], np.float32)


def spannungsmass(st, rho, grenze, p, zone, tol=1e-3, maxit=200, penal=3.0):
    """(P-Norm von sqrt(rho)*vM/grenze über alle Nachweis-Lastfälle, Ableitung nach rho, größte vM). Löst je Lastfall ein adjungiertes System.
    Ermüdung und FKM sind örtlich ein fester Faktor auf die Vergleichsspannung und wandern als Gewicht mit."""
    auf, E = st.auf, np.float32(st.auf.werkstoff["E"])
    huelle = Huelle(auf) if getattr(auf, "ermuedung", None) or getattr(auf, "fkm", None) else None
    r, M, faelle, gross = np.where(zone & st.maske, rho, 0), zone.sum(), [], None
    for i in st.haupt:
        S = st.L.spannung(st.u(i)) * E
        vm = np.maximum(kern.mises(S), 1e-6)
        w = np.maximum(huelle.dazu(auf.lasten[i], S), 1e-6) if huelle else vm
        gross = w if gross is None else np.maximum(gross, w)
        q = np.sqrt(r) * w / grenze
        faelle.append((i, S, vm, np.clip(w / vm, 0, 50), q, (q**p).sum(dtype=np.float64)))
    pn = (sum(f[-1] for f in faelle) / M)**(1 / p)
    adj, d = getattr(st, "adj", None) or {}, 0
    for i, S, vm, fak, q, z in faelle:
        if z < 1e-6 * M * pn**p:                                # redet nicht mit
            continue
        dq = (pn**(1 - p) * q**(p - 1) / M).astype(np.float32)          # dP/dq
        g = (dq * fak * np.sqrt(r) / grenze / vm)[..., None] * (S @ MI) * E     # dP/dS * E
        adj[i] = st.L.loese(st.L.spannung_t(g), adj.get(i), tol, maxit)
        dK = penal * np.maximum(rho, 1e-3)**(penal - 1) * E * st.L.energie(st.u(i), adj[i]) * st.maske
        d = d + dq * 0.5 * fak * vm / grenze / np.sqrt(np.maximum(r, 1e-3)) * (r > 0) - dK
    st.adj = adj
    return pn, d, gross


def optimiere(auf, start, masse, grenze, r_filter=5.0, schritte=(40, 30), p=10.0, melde=print, merken=None, statik=None, ziel=None, schranke=None):
    """start: Dichtefeld (0..1). masse: kg für Phase 1. grenze: Zielwert für das 99 %-Quantil in MPa (Phase 2).
    ziel: Damit stellt sich die Masse schon in Phase 1 so ein, dass das 99 %-Quantil hier landet. masse ist dann nur der Startwert.
    schranke: Nachgiebigkeit des Startfelds. Liegt der Anfang hundertfach darüber, hängen Last und Lager nicht zusammen, dann startet er mit mehr Material."""
    t0, h = time.time(), auf.h
    st = statik or Statik(auf)
    st.nur_nachweis()
    st.adj = None
    innen, fest = auf.innen, auf.fest
    entwurf = innen & ~fest
    H = Faltung(r_filter / h, innen)
    kg = h**3 * auf.werkstoff["rho"]
    v1 = masse / kg
    x = np.where(entwurf, np.clip(start, 0, 1), 0).astype(np.float32)
    roh = x

    def einstellen(v):
        """Startfeld so skaliert, dass es v Zellen Material hat."""
        a, b = 0, 8
        for _ in range(30):
            c = (a + b) / 2
            a, b = (a, c) if np.clip(roh * c, 0, 1).sum() + fest.sum() > v else (c, b)
        x = np.clip(roh * a, 0, 1)
        x[fest] = 1
        return x
    x = einstellen(v1)
    zone = innen & ~fest
    n = int(entwurf.sum())
    mma = kern.MMA(np.zeros(n), np.ones(n))
    N1, N = schritte[0], sum(schritte)
    fak, verl, c0, gut, zug, riss, weit = 1.0, [], None, None, 0.05, 0, 1.0
    for it in range(N):
        zwei = it >= N1
        beta = [1, 1.5, 2, 3, 4.5, 6][min(5, int(6 * it / N1))] if not zwei else min(16, 6 * 1.12**(it - N1))
        if it == N1:
            mma = kern.MMA(np.zeros(n), np.ones(n))
        xf, auf_x = auf.verfahren.dichte(H(x), fest, innen, auf.h)            # beim Gießen, Schmieden und Fräsen ohne unerreichbare Stellen
        th = np.tanh(beta * 0.5)
        rho = np.where(fest, 1, (th + np.tanh(beta * (xf - 0.5))) / (2 * th) * innen)
        dr = np.where(fest, 0, beta * (1 - np.tanh(beta * (xf - 0.5))**2) / (2 * th))
        st.rechne(rho, 3.0, tol=1e-2 if it < N - 5 else 3e-3)
        c = st.arbeit()
        if schranke and gut is None and not 0 < c < 100 * schranke and v1 < 0.6 * innen.sum() and it < 0.4 * N1:
            v1 *= 1.2
            x = einstellen(v1)
            st.vergiss()
            continue
        c0 = c0 or c
        if zwei and (not c > 0 or c > 1.5 * verl[-1]["c"]) and gut is not None:     # Schritt hat einen Lastpfad gekappt
            x = 0.7 * gut + 0.3 * x if c > 0 else gut.copy()
            zug *= 0.5
            st.vergiss()
            st.adj = None
            mma = kern.MMA(np.zeros(n), np.ones(n))
            continue
        if not zwei and gut is not None and it < N1 - 1 and not 0 < c < 4 * verl[-1]["c"] and v1 < 0.6 * innen.sum():     # gerissen: zurück und mit mehr Material weiter
            # Zurück zum letzten guten Stand und von dort mit kleinerem Schritt. Als Ziel zählt höchstens, was zuletzt noch trug. Reißt schon der
            # gute Stand selbst, weil die Dichte inzwischen schärfer trennt, kommt nach und nach etwas dazu
            riss, weit = riss + 1, max(0.5 * weit, 0.1)
            v1 = max(v1, min(1.15 * v1, verl[-1]["masse"] / kg))
            x[entwurf] = np.clip((1 + 0.1 * (riss - 1)) * gut[entwurf], 0, 1)
            st.vergiss()
            mma = kern.MMA(np.zeros(n), np.ones(n))
            continue
        gut, riss, weit = x.copy(), 0, min(1.0, 1.25 * weit)
        V = float(rho[innen].sum())
        dV = H.T(auf_x(dr * innen))[entwurf]
        if not zwei:
            vm = st.mises()
            dc = np.where(st.maske, -3 * np.maximum(rho, 1e-3)**2 * st.energie_nachweis() * auf.werkstoff["E"], 0)
            df, g, dg = 10 / c * H.T(auf_x(dc * dr))[entwurf], [V / v1 - 1], [dV / v1]
        else:
            pn, dp, vm = spannungsmass(st, rho, grenze, p, zone)
        m = (rho > 0.5) & st.maske & innen
        p99 = float(np.quantile(vm[m], .99))
        if zwei:
            ist = p99 / grenze / pn                      # P-Norm auf das 99 %-Quantil eichen
            fak = ist if it == N1 else 0.5 * fak + 0.5 * ist
            df, g, dg = 10 * dV / v1, [3 * (fak * pn - 1)], [3 * fak * H.T(auf_x(dp.astype(np.float32) * dr))[entwurf]]
        verl.append(dict(it=it, c=c, masse=V * kg, p99=p99, max=float(vm[m].max()), t=time.time() - t0))
        if merken:
            merken(it, xf, rho, vm)
        if melde and (it % 10 == 0 or it in (N1 - 1, N - 1)):
            melde(f"Optimum {it + 1}/{N}  {V * kg:.3f} kg  P99 {p99:.0f}  max {verl[-1]['max']:.0f} MPa  Nachgiebigkeit {c:.0f}  CG {st.its}  {time.time() - t0:.0f} s")
        if ziel and not zwei and N1 / 3 < it < N1 - 6:                # die letzten Schritte bei fester Masse, damit die Form zur Ruhe kommt
            voll = max(p99 / ziel, st.weg(rho)[0] / auf.weg.max if auf.weg else 0)
            v1 = float(np.clip(v1 * np.clip(voll**0.25, 0.96, 1.04), 1.2 * fest.sum(), 0.9 * innen.sum()))
        if it < N - 1:
            x[entwurf], _ = mma.schritt(x[entwurf], df, g, np.array(dg), move=weit * (0.2 if it < 0.6 * N1 else 0.1) if not zwei else zug)
    return dict(xf=xf, rho=rho, vm=vm, verlauf=verl, statik=st)
