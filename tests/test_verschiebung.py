# Urheber: Tristan Glas, © 2026
"""Verschiebungsfeld: stimmt mit der Balkenformel und mit dem Lastpunkt überein, auch bei gedrehten Achsen."""
from types import SimpleNamespace

import numpy as np

from myzel import direkt, verschiebung


def test_feld_in_den_achsen_des_bauraums(monkeypatch):
    X = np.array([[0.0, 0, 0], [1, 0, 0], [0, 1, 0], [0, 0, 1]])
    T = np.array([[0, 1, 2, 3, 4, 5, 6, 7, 8, 9]])
    X = np.vstack([X, *[(X[a] + X[b])[None] / 2 for a, b in ((0, 1), (1, 2), (0, 2), (0, 3), (1, 3), (2, 3))]])
    Q = np.array([[0.0, 1, 0], [-1, 0, 0], [0, 0, 1]])
    auf = SimpleNamespace(Q=Q, global_=lambda x: np.asarray(x) @ Q + 5, nachweise=[dict(name="A", p=[1.0, 0, 0]), dict(name="B", p=[0.0, 0, 0])])
    felder = {"A": X * 0.1, "B": -X}

    def loese(X, T, satz, auf, lasten, dabei):
        for i in range(len(lasten)):
            dabei(i, SimpleNamespace(verschiebung=lambda l: (felder[l["name"]], felder[l["name"]][1])))
    monkeypatch.setattr(direkt, "loese", loese)
    V, F, f = verschiebung.rechne(X, T, {}, auf)
    assert [q["name"] for q in f] == ["A", "B"] and len(V) == 10 and F.max() == 9
    assert np.allclose(f[0]["u"], 0.1 * (V - 5)) and np.allclose(f[1]["u"], -(V - 5))      # u dreht mit den Punkten mit
    assert np.allclose(f[0]["am_punkt"], [0, 0.1, 0]) and np.allclose(f[0]["punkt"], [5, 6, 5])
