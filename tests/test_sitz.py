"""Elastische Sitze, Netzbauer und Durchdringungsprüfung."""
import shutil
from types import SimpleNamespace

import numpy as np
import pytest

from myzel import direkt, flaeche, nachweis
from myzel.aufgabe import Anschluss
from myzel.kern import mises, netz


def lasche(h=2.5):
    """Lasche mit drei Bohrungen (außen Lager, Mitte Last), dazu Netz und Sätze."""
    o, s, n = np.array([-20., -20, -12]), 1.0, (101, 41, 25)
    x, y, z = np.meshgrid(*[o[i] + s * np.arange(n[i]) for i in range(3)], indexing="ij")
    f = np.hypot(np.maximum(np.maximum(-x, x - 60), 0), y) - 14
    f = np.maximum(f, np.abs(z) - 6)
    f = np.maximum(f, np.maximum(np.maximum(6 - np.hypot(x, y), 6 - np.hypot(x - 60, y)), 6 - np.hypot(x - 30, y))).astype(np.float32)
    mach = lambda name, typ, x: Anschluss(dict(name=name, typ=typ, mitte=[x, 0, 0], achse=[0, 0, 1], radius=6, laenge=12), np.asarray, np.asarray)  # noqa: E731
    auf = SimpleNamespace(anschluesse=[mach("L", "lager", 0), mach("R", "lager", 60), mach("F", "last", 30)],
                          werkstoff=dict(E=169000.0, nu=0.275, rho=7.1e-6))
    last = dict(name="Zug", p=np.array([30., 0, 0]), F=np.array([5000., 4000, 300]), M=np.zeros(3), an=["F"])
    return (f, o, s), nachweis.volumennetz((f, o, s), h, auf, melde=lambda *_: None), auf, last


def test_weicher_sitz_wird_starr():
    _, (X, T, satz, vol, rk), auf, last = lasche()
    assert abs(sum(direkt.knotenflaeche(X, T, satz["L"])) / (2 * np.pi * 6 * 12) - 1) < 0.15      # die Lochkante ist im Abstandsfeld leicht gerundet
    u = []
    for k in (None, 1e3, 1e5, 1e8):
        for a in auf.anschluesse:
            a.sitz = k
        s, v, rest = direkt.loese(X, T, satz, auf, [last])[0]
        assert rest < 1e-7
        u.append(np.linalg.norm(v))
    assert u[1] > u[2] > u[3] and abs(u[3] / u[0] - 1) < 0.02


@pytest.mark.skipif(not shutil.which("ccx"), reason="CalculiX nicht installiert")
@pytest.mark.parametrize("fall", ["beide", "nur_lager"])
def test_sitz_wie_calculix(tmp_path, fall):
    _, (X, T, satz, vol, rk), auf, last = lasche()
    auf.anschluesse[0].sitz = 2e4
    auf.anschluesse[2].sitz = 4e4 if fall == "beide" else None
    s, u, _ = direkt.loese(X, T, satz, auf, [last])[0]
    S, U, RF, fehler = nachweis.calculix(tmp_path, "sitz", X, T, satz, auf, last)
    a, b = mises(s), mises(S)
    assert fehler < 1e-4
    assert abs(np.linalg.norm(U) / np.linalg.norm(u) - 1) < 2e-3
    assert abs(a.max() / b.max() - 1) < 0.01 and a.argmax() == b.argmax()      # der Rand der Bohrung zählt mit


def test_vernetze_haelt_form_und_topologie():
    (f, o, s), *_ = lasche()
    V, F = flaeche.dreiecke(f, o, s)
    for kante in (1.5, 3.0):
        v, d = netz.vernetze(V, F, kante, 5, (f, o, s))
        a, b, c = (v[d[:, i]] for i in range(3))
        q = 3.4641 * np.linalg.norm(np.cross(b - a, c - a), axis=1) / (((a - b)**2).sum(1) + ((b - c)**2).sum(1) + ((c - a)**2).sum(1))
        assert flaeche.euler(d) == flaeche.euler(F) == -4 and flaeche.geschlossen(d)
        assert q.min() > 0.3 and not netz.selbstschnitte(v, d).any()
        assert np.abs(flaeche.Feld(f, o, s)(v)).max() < 0.5
        assert abs(flaeche._volumen(v, d) / flaeche._volumen(V, F) - 1) < 0.02


def test_vernetze_lehnt_offenes_netz_ab():
    V, F = np.eye(3), np.array([[0, 1, 2]])
    with pytest.raises(ValueError):
        netz.vernetze(V, F, 1.0)


def test_selbstschnitte_findet_durchdringung():
    V = np.array([[0, 0, 0], [1, 0, 0], [0, 1, 0], [.2, .2, -1], [.2, .2, 1], [.4, .2, 1], [5, 5, 5], [6, 5, 5], [5, 6, 5.]])
    assert netz.selbstschnitte(V, np.array([[0, 1, 2], [3, 4, 5], [6, 7, 8]])).tolist() == [True, True, False]
