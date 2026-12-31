# Urheber: Tristan Glas, © 2026
"""Fräsprogramme: Fräserlage gegen die Formel, Abtrag gegen das Teil, gleiche Bahn auf allen Steuerungen, Fehler werden gefunden."""
import re

import manifold3d as mf
import numpy as np
import pytest
from test_gussform import lasche

from myzel import fraesen, gussform

AL = dict(gruppe="al", rho=2.7e-6, Rm=310)


@pytest.fixture(scope="module")
def spannungen():
    P, b = lasche()
    T = fraesen.Teil(P, b, AL, [0, 0, 1.0], {})
    return T, T.aufspannungen()


@pytest.mark.parametrize("kugel", (True, False))
def test_fraeserlage(kugel):
    V, F = gussform.netz(mf.Manifold.sphere(20, 256))
    H = fraesen.Halde(V[F], -50)
    xy = np.random.default_rng(1).uniform(-15, 15, (5000, 2))
    r = np.hypot(*xy.T)
    soll = np.sqrt(23**2 - r**2) - 3 if kugel else np.sqrt(400 - np.maximum(r - 3, 0) ** 2)
    assert abs(H.fall(xy, 3.0, kugel) - soll).max() < 0.02       # Sehnenfehler der Kugel aus 256 Ecken


def test_groesste_im_kreis():
    a = np.random.default_rng(2).random((90, 70)).astype(np.float32)
    from scipy import ndimage
    y, x = np.mgrid[-4:5, -4:5]
    assert np.array_equal(fraesen.hoch(a, 0.5, 2.0), ndimage.maximum_filter(a, footprint=x * x + y * y <= 16, mode="constant", cval=-np.inf))


def test_programme(spannungen):
    """Alle Steuerungen ergeben dasselbe Teil. Kein Eilgang im Material, kein Schnitt ins Teil, kein nennenswerter Rest."""
    T, S = spannungen
    assert len(S) == 2 and T.fertig.mean() > 0.99 and not T.quer
    for s in S:
        erst = None
        for k in ("iso", "siemens", "heidenhain"):
            r = fraesen.pruefe(s, fraesen.programm(s, k, "Prüfstück"))
            assert r["eilgang"] < 0.01 and r["verletzt"] < 0.02 and r["rest"]["mittel"] < 0.02 and r["rest"]["flaeche"] < 0.02
            erst = r["S"] if erst is None else erst
            assert abs(r["S"] - erst).max() < 0.005


def test_beide_seiten_ergeben_das_teil(spannungen):
    """Alles zwischen Rohteil und Modell ist weg. Etwas mehr zählt mit, weil beide Seiten bis unter die Teilung fahren."""
    T, S = spannungen
    weg = sum(g["abtrag"] for s in S for g in s.gaenge)
    soll = np.prod(T.hi - T.lo) - T.modell.volume()
    assert 0.98 * soll < weg < 1.3 * soll


def test_fehler_fallen_auf(spannungen):
    """Die Gegenprobe muss ein verschobenes und ein zu tief fahrendes Programm erkennen."""
    s = spannungen[1][0]
    text = fraesen.programm(s, "iso", "x")
    tief = re.sub(r"Z(-\d+\.?\d*)", lambda m: f"Z{float(m[1]) - 0.2:.3f}", text)
    schief = re.sub(r"X(-?\d+\.?\d*)", lambda m: f"X{float(m[1]) + 0.3:.3f}", text)
    assert fraesen.pruefe(s, tief)["verletzt"] > 0.1 and fraesen.pruefe(s, schief)["verletzt"] > 0.1


def test_grbl(spannungen):
    """GRBL kennt weder Werkzeugwechsel noch Längenkorrektur, und eine Datei hat nur ein Werkzeug."""
    s = spannungen[1][0]
    for g in s.gaenge:
        t = fraesen.programm(s, "grbl", "x", [g])
        assert not re.search(r"\bG4[1-3]\b|\bM0?6\b|\bG8\d\b", t) and re.search(r"\bM0?3\b", t) and re.search(r"\bG21\b", t) and t.isascii()


def test_drehachse_fuer_querbohrung():
    """Eine Querbohrung liegt nach dem Ausrichten senkrecht zur Drehachse und wird erreicht."""
    from types import SimpleNamespace
    d = np.array([0.6, 0.8, 0])
    klotz = mf.Manifold.cube((60, 40, 30), True).rotate((0, 0, 25))
    P = klotz - gussform.stab(-60 * d, 60 * d, 6.0, n=64)
    b = SimpleNamespace(name="Q", p=np.zeros(3), a=d, s=np.array([0, 0, 1.0]), l=0.0, R=6.0, L=60.0, wand=5.0, kante=1.5, fase=0.0)
    T = fraesen.Teil(gussform.koerper(*gussform.netz(P)), [b], AL, [0, 0, 1.0], dict(rundum=True))
    assert abs((T.R @ d)[0]) < 1e-6
    T.aufspannungen()
    assert not T.quer and T.fertig.mean() > 0.97
