"""Prüft die Bausteine gegen bekannte Lösungen. Laufzeit unter einer Minute."""
from pathlib import Path

import numpy as np
import pytest

from myzel import haut, kern
from myzel.aufgabe import Aufgabe, kehl_min

DEMO = Path(__file__).parents[1] / "myzel" / "aufgaben" / "kragarm.json"


def gitter(n, h=1.0):
    return np.stack(np.meshgrid(*[h * np.arange(k) for k in n], indexing="ij"), -1).astype(np.float32)


def stab(X, m, r):
    """Strang entlang x."""
    return np.hypot(X[..., 1] - m[1], X[..., 2] - m[2]) - r


def test_abstandsfeld():
    X = gitter((40, 40, 40))
    d = np.linalg.norm(X - 19.5, axis=-1) - 12
    f = kern.abstand((d * (1.5 + np.sin(X[..., 0]))).astype(np.float32), 1.0)      # verzerrtes Feld, gleiche Nullfläche
    nah = np.abs(d) < 5
    assert np.abs(f - d)[nah].max() < 0.35


def test_zugstab():
    """Schneller Löser gegen u = F L / (E A)."""
    n, h, E = (40, 8, 8), 1.0, 1000.0
    L = kern.Loeser(n, h, 0.3)
    L.setze(np.full(n, E, np.float32))
    nk = tuple(k + 1 for k in n)
    nr = np.arange(np.prod(nk)).reshape(nk)
    a = nr[0].ravel()
    k = np.zeros((len(a), 3))
    k[:, 0] = 1e7
    k[nr[0, 4, 4] - a[0], 1:] = 1e7
    k[nr[0, 4, 8] - a[0], 1] = 1e7
    L.federn(a, k)
    w = np.ones((9, 9))
    w[[0, -1]] /= 2
    w[:, [0, -1]] /= 2
    f = np.zeros(nk + (3,), np.float32)
    f[-1, ..., 0] = w * 100 / w.sum()
    u = L.loese(f, tol=1e-6, maxit=2000)
    u = u[0] if isinstance(u, tuple) else u
    u = np.asarray(u).reshape(nk + (3,))
    assert u[-1, ..., 0].mean() - u[0, ..., 0].mean() == pytest.approx(100 * 40 / (E * 64), rel=0.02)


def test_kehle_laesst_flaeche_in_ruhe():
    """Wiederholtes Vereinigen darf ein Auge nicht aufblähen."""
    X = gitter((40, 40, 40))
    f = (np.linalg.norm(X - 19.5, axis=-1) - 12).astype(np.float32)
    g = f
    for _ in range(10):
        g = kern.abstand(kehl_min(g, f, 5.0, 1.0).astype(np.float32), 1.0)
    assert abs((g < 0).sum() / (f < 0).sum() - 1) < 0.03


def test_straken_nimmt_beule_und_laesst_dicke():
    X = gitter((90, 40, 40))
    glatt = np.maximum(stab(X, (0, 19.5, 19.5), 6.0), np.abs(X[..., 0] - 44.5) - 38).astype(np.float32)
    beule = np.linalg.norm(X - np.array([44.5, 26.5, 19.5]), axis=-1) - 3.0
    f = kern.abstand(np.minimum(glatt, beule).astype(np.float32), 1.0)
    g = haut.straken(f, np.zeros(3), 1.0)
    hoehe = lambda q: q[44, :, 19]  # noqa: E731
    vorher, nachher = (hoehe(f)[20:] < 0).sum(), (hoehe(g)[20:] < 0).sum()
    assert vorher >= 9 and nachher <= 8                                # Beule von 4 mm auf höchstens 1,5 mm
    quer = (g[20] < 0).sum() / (glatt[20] < 0).sum()                   # Querschnitt neben der Beule
    assert 0.93 < quer < 1.07


def test_mindestdicke_zerschneidet_nichts():
    from scipy import ndimage
    X = gitter((70, 30, 30))
    f = np.minimum(stab(X, (0, 14.5, 14.5), 1.3), np.linalg.norm(X - [8, 14.5, 14.5], axis=-1) - 7)
    f = np.minimum(f, np.linalg.norm(X - [61, 14.5, 14.5], axis=-1) - 7)
    f = np.maximum(f, np.abs(X[..., 0] - 34.5) - 32).astype(np.float32)
    g = haut.mindestdicke(kern.abstand(f, 1.0), 1.0, 2.4)
    assert ndimage.label(g < 0)[1] == 1
    assert 2.0 < np.sqrt((g[35] < 0).sum() / np.pi) < 3.0


def test_aufgabe_demo():
    A = Aufgabe(DEMO, 3.0)
    assert [a.rund for a in A.anschluesse] == [True] * 3
    assert A.innen.sum() * 27 == pytest.approx(200 * 90 * 30 - np.pi * 30 * (100 + 100 + 144), rel=0.06)


def test_vernetzung_ohne_gedaechtnis():
    """pymeshlab merkt sich selectedonly zwischen Aufrufen; jeder Lauf muss trotzdem gleich viele Patches liefern."""
    from myzel import flaeche
    X = gitter((50, 50, 50))
    f = kern.abstand((np.maximum(np.hypot(X[..., 0] - 24.5, X[..., 1] - 24.5) - 14, np.abs(X[..., 2] - 24.5) - 12)).astype(np.float32), 1.0)
    G = flaeche.bohrfeld(f, 1.0)
    V, F = flaeche.dreiecke(G, np.zeros(3), 1.0)
    a, b = (len(flaeche.dreiecksnetz(V, F, 6.0, flaeche.Feld(G, np.zeros(3), 1.0))[1]) for _ in range(2))
    assert a < len(F) / 4 and abs(a - b) < 0.1 * a
