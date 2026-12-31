# Urheber: Tristan Glas, © 2026
"""Glätte: runde Ecken der Auflagen, Kehlradius aus den Patches, Wellen aus den Strängen."""
import numpy as np

from myzel import flaeche, haut
from myzel.anlage import ecken_rund


def _kasten(x, y, a, b):
    qx, qy = np.abs(x) - a, np.abs(y) - b
    return np.hypot(np.maximum(qx, 0), np.maximum(qy, 0)) + np.minimum(np.maximum(qx, qy), 0)


def test_ecken_der_auflage():
    w = 0.25
    x, y = np.meshgrid(np.arange(-26, 26, w), np.arange(-16, 16, w), indexing="ij")
    soll = _kasten(x, y, 16, 6) - 4
    nah = np.abs(soll) < 1
    assert np.abs(ecken_rund(_kasten(x, y, 20, 10), w) - soll)[nah].max() < 0.15
    kreuz = np.minimum(_kasten(x, y, 8, 8), _kasten(x, y, 24, 1.5))
    neu = ecken_rund(kreuz, w)
    assert (neu[np.abs(x) < 20] < 0).sum() > 0.97 * (kreuz[np.abs(x) < 20] < 0).sum()      # schmale Stege bleiben stehen


def test_kruemmung_am_zylinder():
    R, q = 10.0, 4 / 3 * np.tan(np.pi / 16)                     # Achtelkreis als kubische Bézierkurve, in z gerade
    c = np.sqrt(0.5)
    P = np.array([[1, 0], [1, q], [c + q * c, c - q * c], [c, c]]) * R
    B = np.array([[[[*p, z] for z in (0, 2, 4, 6)] for p in P]])

    class Voll:
        grad = staticmethod(lambda X: X * [1, 1, 0])

    class Bohrung:
        grad = staticmethod(lambda X: -X * [1, 1, 0])
    k, X, A = flaeche.kruemmung(B, Voll)
    assert np.allclose(np.hypot(X[:, 0], X[:, 1]), R, atol=1e-3) and abs(A.sum() - 1) < 1e-9
    assert np.allclose(k[:, 0], 0, atol=1e-9) and np.allclose(k[:, 1], -1 / R, rtol=0.01)
    k = flaeche.kruemmung(B, Bohrung)[0]
    assert np.allclose(k[:, 0], 1 / R, rtol=0.01) and np.allclose(k[:, 1], 0, atol=1e-9)


def test_wellen_verschwinden_und_das_volumen_bleibt():
    h, o = 1.0, np.array([-34.0, -12.0, -12.0])
    X = np.stack(np.meshgrid(*[o[i] + h * np.arange(n) for i, n in enumerate((69, 25, 25))], indexing="ij"), -1)
    r = np.hypot(X[..., 1], X[..., 2])
    f = np.maximum(r - 6 - 0.6 * np.cos(2 * np.pi * X[..., 0] / 16), np.abs(X[..., 0]) - 28).astype(np.float32)
    g = haut.straken(f, o, h, 12.0, 15.0)

    def radius(v):                                              # aus dem Querschnitt je Scheibe, abseits der Enden
        return np.sqrt(np.clip(0.5 - v[20:49] / h, 0, 1).sum((1, 2)) * h * h / np.pi)
    assert np.ptp(radius(f)) > 1.0
    assert np.ptp(radius(g)) < 0.25
    assert abs(radius(g).mean() / radius(f).mean() - 1) < 0.05
