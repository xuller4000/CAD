# Urheber: Tristan Glas, © 2026
"""Hauptstufe: leichteste Form unter Spannungsgrenze, mit exakten Gradienten (adjungiertes Verfahren) und MMA.

Phase 1 minimiert die Nachgiebigkeit bei fester Masse, Phase 2 die Masse bei begrenzter Spannung.
Das Startfeld ist das gekeimte Myzel; Stränge, die nichts beitragen, verschwinden durch den Gradienten.
"""
import time

import numpy as np

from . import kern
from .wachstum import Faltung, Statik

MI = np.array([[1, -.5, -.5, 0, 0, 0], [-.5, 1, -.5, 0, 0, 0], [-.5, -.5, 1, 0, 0, 0], [0, 0, 0, 3, 0, 0], [0, 0, 0, 0, 3, 0], [0, 0, 0, 0, 0, 3]], np.float32)


def spannungsmass(st, rho, grenze, p, zone, tol=1e-3, maxit=200):
    """(P-Norm von sqrt(rho)*vM/grenze, Ableitung nach rho, vM). Löst ein adjungiertes System."""
    if len(st.basis) > 1:
        raise NotImplementedError("Phase 2 (Masse bei begrenzter Spannung) kennt nur einen Nachweis-Lastfall")
    E = st.auf.werkstoff["E"]
    u = st.ub[0]
    S = st.L.spannung(u) * E
    vm = np.maximum(kern.mises(S), 1e-6)
    r = np.where(zone & st.maske, rho, 0)
    q = np.sqrt(r) * vm / grenze
    M = zone.sum()
    z = q**p
    pn = (z.sum(dtype=np.float64) / M)**(1 / p)
    dq = (pn**(1 - p) * q**(p - 1) / M).astype(np.float32)              # dP/dq
    g = (dq * np.sqrt(r) / grenze / vm)[..., None] * (S @ MI) * E       # dP/dS * E
    fa = st.L.spannung_t(g)
    if getattr(st, "adj", None) is None:
        st.adj = None
    st.adj = st.L.loese(fa, st.adj, tol, maxit)
    dK = 3 * np.maximum(rho, 1e-3)**2 * E * st.L.energie(u, st.adj) * st.maske
    d = dq * 0.5 * vm / grenze / np.sqrt(np.maximum(r, 1e-3)) * (r > 0) - dK
    return pn, d, vm


def optimiere(auf, start, masse, grenze, r_filter=5.0, schritte=(40, 30), p=10.0, melde=print, merken=None, statik=None, ganz=False):
    """start: Dichtefeld (0..1). masse: kg für Phase 1. grenze: Zielwert für das 99 %-Quantil in MPa (Phase 2)."""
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
    a, b = 0, 8
    for _ in range(30):
        c = (a + b) / 2
        a, b = (a, c) if np.clip(x * c, 0, 1).sum() + fest.sum() > v1 else (c, b)
    x = np.clip(x * a, 0, 1)
    x[fest] = 1
    zone = innen & ~fest
    n = int(entwurf.sum())
    mma = kern.MMA(np.zeros(n), np.ones(n))
    N1, N = schritte[0], sum(schritte)
    fak, verl, c0, gut, zug = 1.0, [], None, None, 0.05
    for it in range(N):
        zwei = it >= N1
        beta = [1, 1.5, 2, 3, 4.5, 6][min(5, int(6 * it / N1))] if not zwei else min(16, 6 * 1.12**(it - N1))
        if it == N1:
            mma = kern.MMA(np.zeros(n), np.ones(n))
        xf, auf_x = auf.verfahren.dichte(H(x), fest)            # beim Gießen, Schmieden und Fräsen ohne unerreichbare Stellen
        th = np.tanh(beta * 0.5)
        rho = np.where(fest, 1, (th + np.tanh(beta * (xf - 0.5))) / (2 * th) * innen)
        dr = np.where(fest, 0, beta * (1 - np.tanh(beta * (xf - 0.5))**2) / (2 * th))
        st.rechne(rho, 3.0, tol=1e-2 if it < N - 5 else 3e-3)
        c = st.arbeit()
        c0 = c0 or c
        if zwei and (not c > 0 or c > 1.5 * verl[-1]["c"]) and gut is not None:     # Schritt hat einen Lastpfad gekappt
            x = 0.7 * gut + 0.3 * x if c > 0 else gut.copy()
            zug *= 0.5
            st.vergiss()
            st.adj = None
            mma = kern.MMA(np.zeros(n), np.ones(n))
            continue
        gut = x.copy()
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
        if it < N - 1:
            x[entwurf], _ = mma.schritt(x[entwurf], df, g, np.array(dg), move=(0.2 if it < 0.6 * N1 else 0.1) if not zwei else zug)
    return dict(xf=xf, rho=rho, vm=vm, verlauf=verl, statik=st)
