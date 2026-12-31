# Urheber: Tristan Glas, © 2026
"""Knicken: Euler-Stab, Ableitung gegen Differenzenquotient, Gegenprobe mit CalculiX."""
import shutil
from types import SimpleNamespace

import numpy as np
import pytest

from myzel import direkt, knicken, nachweis
from myzel.aufgabe import Anschluss


def stab(b=10.0, d=8.0, l=200.0, n=(3, 3, 40)):
    """Quader aus C3D10, unten eingespannt, oben die Last."""
    g = [np.linspace(-b / 2, b / 2, n[0] + 1), np.linspace(-d / 2, d / 2, n[1] + 1), np.linspace(0, l, n[2] + 1)]
    P = np.stack(np.meshgrid(*g, indexing="ij"), -1).reshape(-1, 3)
    nr = np.arange(len(P)).reshape([v + 1 for v in n])
    T = []
    for w in ((0, 1, 2), (0, 2, 1), (1, 0, 2), (1, 2, 0), (2, 0, 1), (2, 1, 0)):      # sechs Tetraeder je Quader, längs der Raumdiagonale
        e = np.zeros((4, 3), int)
        for i, a in enumerate(w):
            e[i + 1:, a] = 1
        T.append(np.stack([nr[tuple(slice(e[k][a], e[k][a] + n[a]) for a in range(3))].ravel() for k in range(4)], 1))
    T = np.concatenate(T)
    v = np.einsum("ij,ij->i", P[T[:, 1]] - P[T[:, 0]], np.cross(P[T[:, 2]] - P[T[:, 0]], P[T[:, 3]] - P[T[:, 0]]))
    T[v < 0] = T[v < 0][:, [0, 2, 1, 3]]
    E = np.sort(np.concatenate([T[:, k] for k in ((0, 1), (1, 2), (0, 2), (0, 3), (1, 3), (2, 3))]), 1)
    s, inv = np.unique(E @ np.array([len(P), 1]), return_inverse=True)
    X = np.r_[P, (P[s // len(P)] + P[s % len(P)]) / 2]
    T = np.c_[T, len(P) + inv.reshape(6, -1).T]
    satz = {"L": np.nonzero(X[:, 2] < 1e-6)[0], "F": np.nonzero(X[:, 2] > l - 1e-6)[0]}
    auf = SimpleNamespace(anschluesse=[
        Anschluss(dict(name="L", typ="lager", mitte=[0, 0, 0], achse=[0, 1, 0], radius=5, laenge=8, dreht=False), np.asarray, np.asarray),
        Anschluss(dict(name="F", typ="last", mitte=[0, 0, l], achse=[0, 1, 0], radius=5, laenge=8), np.asarray, np.asarray)],
        werkstoff=dict(E=210000.0, nu=0.3, rho=7.85e-6))
    return X, T, satz, auf


def druck(F, p=(0, 0, 200.0), **k):
    return dict(name="Druck", p=np.array(p, float), F=np.array(F, float), M=np.zeros(3), an=["F"], **k)


def test_euler_stab():
    X, T, satz, auf = stab()
    lam = [knicken.faktoren(X, T, satz, auf, [druck([0, 0, -1000.0])])[0]]
    euler = np.pi**2 * 210000 * 10 * 8**3 / 12 / (2 * 200)**2 / 1000
    assert abs(lam[0].faktor / euler - 1) < 0.01
    zwei = lam[0].formen[1][0]                                  # zweite Form: Ausknicken über die breite Seite
    assert abs(zwei / (euler * (10 / 8)**2) - 1) < 0.015
    assert lam[0].ort[2] > 199
    zug, wechsel = knicken.faktoren(X, T, satz, auf, [druck([0, 0, 1000.0]), druck([0, 0, 1000.0], R=-0.5)])
    assert zug.faktor > 50 * euler                              # Zug knickt nicht
    assert abs(wechsel.faktor / (2 * euler) - 1) < 0.01         # die halbe Last in Gegenrichtung schon


def test_starrer_hebel():
    """Last a über dem Stabende auf einem starren Hebel: tan(k l) = 1 / (k a)."""
    from scipy.optimize import brentq
    X, T, satz, auf = stab()
    a, l, EI = 100.0, 200.0, 210000 * 10 * 8**3 / 12
    k = brentq(lambda k: np.cos(k * l) - k * a * np.sin(k * l), 1e-5, np.pi / 2 / l)
    lam = knicken.faktoren(X, T, satz, auf, [druck([0, 0, -1000.0], (0, 0, l + a))])[0].faktor
    assert abs(lam / (k * k * EI / 1000) - 1) < 0.01
    ohne = knicken.faktoren(X, T, satz, auf, [druck([0, 0, -1000.0], (0, 0, l + a))], bogen=False)[0].faktor
    assert ohne > 1.2 * lam                                     # so viel verspricht die Rechnung ohne diesen Anteil zu viel


def test_elastischer_fuss():
    """Drehfeder am Fuß: k l tan(k l) = c l / EI. (CalculiX zählt SPRING2 bei *BUCKLE doppelt und liegt hier 3 % zu hoch.)"""
    from scipy.optimize import brentq
    X, T, satz, auf = stab()
    starr = knicken.faktoren(X, T, satz, auf, [druck([0, 0, -1000.0])], bogen=False)[0].faktor
    auf.anschluesse[0].sitz = 3e4
    weich = knicken.faktoren(X, T, satz, auf, [druck([0, 0, -1000.0])], bogen=False)[0].faktor
    l = 200.0
    x = brentq(lambda x: x * np.sin(x) - 3e4 * l / 210000 * np.cos(x), 0.5, np.pi / 2)
    assert abs(weich / starr / (x / (np.pi / 2))**2 - 1) < 0.008


def test_knickgefaelle_wie_differenz():
    last = druck([30.0, 0, -1000.0])

    def knick(y):
        k = knicken.Knicken(y, last)
        lam, phi = k.rechne(2, genau=1e-9, schritte=20)[0]
        return lam, lam * k.gefaelle(lam, phi)
    _wie_differenz(last, knick)


@pytest.mark.parametrize("am_punkt", [True, False])
def test_weggefaelle_wie_differenz(am_punkt):
    last = druck([30.0, 200.0, -500.0])

    def weg(y):
        w, G = y.weggefaelle(last, *y.verschiebung(last), am_punkt)
        return w, -w * G                                        # das Gefälle nennt die relative Abnahme
    _wie_differenz(last, weg)


def _wie_differenz(last, wert):
    """wert(System) = (Größe, ihre Zunahme je mm³ an der Oberfläche): gegen den Differenzenquotienten, wenn der Stab unten in y dicker wird."""
    X, T, satz, auf = stab(n=(3, 4, 24))

    def rechne(X):
        y = direkt.System(X, T, satz, auf, last["an"], last["p"])
        aus = wert(y)
        y.zu()
        return aus
    _, G = rechne(X)
    # Stab in der unteren Hälfte in y dicker machen: Oberfläche wandert um delta * Verlauf nach außen
    verlauf = np.clip(1 - np.abs(X[:, 2] - 60) / 50, 0, 1)
    rand = np.abs(np.abs(X[:, 1]) - 4) < 1e-6
    e = 0.02
    neu = []
    for s in (-1, 1):
        Y = X.copy()
        Y[:, 1] += s * e * verlauf * X[:, 1] / 4
        neu.append(rechne(Y)[0])
    from myzel.umlage import _randflaeche
    seiten = [T[:, [0, 2, 1]], T[:, [0, 1, 3]], T[:, [1, 2, 3]], T[:, [0, 3, 2]]]
    mitten = [T[:, [6, 5, 4]], T[:, [4, 8, 7]], T[:, [5, 9, 8]], T[:, [7, 9, 6]]]
    A = np.zeros(len(X))
    for f, m in zip(seiten, mitten):                            # nur Dreiecke, die ganz auf der bewegten Seite liegen
        k = rand[f].all(1) & (np.abs(X[f[:, 0], 1] - X[f[:, 1], 1]) + np.abs(X[f[:, 0], 1] - X[f[:, 2], 1]) < 1e-6)
        q = np.linalg.norm(np.cross(X[f[k][:, 1]] - X[f[k][:, 0]], X[f[k][:, 2]] - X[f[k][:, 0]]), axis=1) / 2
        for j in range(3):
            np.add.at(A, m[k][:, j], q / 3)
    assert abs(A.sum() / (2 * 10 * 200) - 1) < 1e-6 and _randflaeche(X, T).sum() > A.sum()
    vorher = (A * G * verlauf).sum()
    assert abs(vorher / ((neu[1] - neu[0]) / (2 * e)) - 1) < 0.06


@pytest.mark.skipif(not shutil.which("ccx"), reason="CalculiX nicht installiert")
@pytest.mark.parametrize("fall", ["druck", "schraeg"])
def test_knicken_wie_calculix(tmp_path, fall):
    X, T, satz, auf = stab(n=(2, 2, 24))
    last = druck([0, 0, -1000.0] if fall == "druck" else [200.0, 100, -1000.0])
    lam = [q[0] for q in knicken.faktoren(X, T, satz, auf, [last], bogen=False)[0].formen]
    ccx = nachweis.calculix_knicken(tmp_path, "knick", X, T, satz, auf, last, 3)
    assert np.allclose(lam[:2], ccx[:2], rtol=1e-3)
