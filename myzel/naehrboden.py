# Urheber: Tristan Glas, © 2026
"""Nährboden: die global optimale Materialverteilung (Steifigkeit proportional zur Dichte, konvexes Problem).

Es gibt nur ein Optimum, also kein Hängenbleiben. Die Dichte sagt dem Myzel, wo sich Material lohnt.
"""
import numpy as np

from .wachstum import Statik
from .kern import nd


def naehrboden(auf, anteil=0.2, schritte=30, rmin=0.03, r_filter=3.0, tol=1e-2, melde=print, statik=None):
    """anteil: Materialanteil des Bauraums. Rückgabe (Dichte je Zelle, Statik)."""
    st = statik or Statik(auf)
    st.nur_nachweis()
    frei = auf.innen & ~auf.fest
    ziel = anteil * auf.innen.sum() - auf.fest.sum()
    x = np.where(auf.fest, 1.0, np.where(frei, max(ziel / frei.sum(), rmin), 0))
    s = r_filter / auf.h / 2
    nenner = np.maximum(nd.gaussian_filter(auf.innen * 1.0, s), 1e-3)
    glatt = lambda a: np.where(auf.innen, nd.gaussian_filter(np.where(auf.innen, a, 0), s) / nenner, 0)
    c0 = None
    for it in range(schritte):
        st.rechne(np.maximum(x, 0.021 * auf.innen), 1.0, tol=tol)
        e = glatt(np.maximum(st.energie_nachweis(), 0).astype(np.float64))[frei]
        c = st.arbeit()
        if not 0 < c < np.inf:
            raise ValueError("Das Teil ist so nicht gehalten: Entweder kann es sich noch bewegen, oder Lager und Last hängen über den Bauraum nicht zusammen.")
        a, b = 1e-12 * e.max(), 1e3 * e.max()
        xf = x[frei]
        while b / a > 1.0001:
            m = np.sqrt(a * b)
            y = np.clip(xf * np.clip((e / m)**0.7, 0.4, 2.5), rmin, 1)
            a, b = (m, b) if y.sum() > ziel else (a, m)
        x[frei] = y
        if c0 and abs(c0 - c) < 1e-3 * c:
            break
        c0 = c
    if melde:
        melde(f"Nährboden: {x.sum() * auf.h**3 * auf.werkstoff['rho']:.2f} kg, untere Schranke der Nachgiebigkeit {c:.0f}, {it + 1} Schritte")
    return x, st
