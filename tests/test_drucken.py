# Urheber: Tristan Glas, © 2026
"""Druckdaten: Fördermenge gleich Teilvolumen, Stützen nur wo nötig, Schichtdatei und 3MF ergeben wieder das Teil."""
import re
import xml.etree.ElementTree as ET
import zipfile

import manifold3d as mf
import numpy as np
import pytest

from myzel import drucken

HOCH = [0, 0, 1.0]


def tisch():
    """Platte auf einem Fuß: Die Unterseite der Platte hängt frei."""
    return mf.Manifold.cube((10, 10, 20)).translate((10, 10, 0)) + mf.Manifold.cube((30, 30, 5)).translate((0, 0, 20))


def fertig(P, **wahl):
    s = drucken.Slicer(P, wahl, HOCH).schneide().stuetzen()
    s.bahnen()
    return s, s.gcode("Prüfstück")


@pytest.mark.parametrize("P,wahl", [(mf.Manifold.cube((30, 20, 10)), {}), (mf.Manifold.cylinder(12, 15, 15, 128) - mf.Manifold.cylinder(12, 8, 8, 128), {}), (mf.Manifold.cube((30, 20, 10)), dict(schicht=0.3, duese=0.6))])
def test_foerdermenge(P, wahl):
    s, text = fertig(P, **wahl)
    r = s.pruefe(text)
    assert r["teil"] == pytest.approx(P.volume(), rel=0.03)
    assert (r["lo"][:2] >= 0).all() and text.isascii()
    warm = text.index("M109")
    assert warm < text.index("G1 X") and "M104 S0" in text       # erst heizen, am Ende aus


def test_fuellung():
    P = mf.Manifold.cube((40, 40, 20))
    voll, leicht = (s.pruefe(t)["teil"] for s, t in (fertig(P), fertig(P, fuellung=20)))
    assert 0.25 * voll < leicht < 0.6 * voll


def test_stuetzen():
    s, text = fertig(tisch())
    a = [q.area() for q in s.st]
    assert max(a) > 300 and not any(a[-20:])                     # unter der Platte, nicht in ihr
    assert not any(q.area() for q in fertig(tisch(), stuetzen=False)[0].st)
    assert not any(q.area() for q in fertig(mf.Manifold.cube((30, 20, 10)))[0].st)


def test_zu_gross_faellt_auf():
    s, text = fertig(mf.Manifold.cube((120, 20, 5)), bett=[100, 100, 100])
    assert next(p for p in s.bewerte(text) if p["titel"] == "Bauraum")["gut"] is False


def test_schichtdatei(tmp_path):
    P = mf.Manifold.cylinder(12, 15, 15, 128) - mf.Manifold.cylinder(12, 8, 8, 128)
    s = drucken.Slicer(P, dict(schicht=0.06, stuetzen=False), HOCH).schneide().stuetzen()
    drucken.cli(s, tmp_path / "a.cli", "Prüfstück")
    L = drucken.lies_cli(tmp_path / "a.cli")
    z = np.array([q[0] for q in L])
    v = 0.0
    for h, (_, zuege) in zip(np.diff(z), L[1:]):
        for nr, richtung, p in zuege:
            f = 0.5 * float(np.sum(p[:-1, 0] * p[1:, 1] - p[1:, 0] * p[:-1, 1]))
            assert (f > 0) == bool(richtung) and np.allclose(p[0], p[-1]) and nr == 1
            v += f * h
    assert v == pytest.approx(P.volume(), rel=0.005) and len(L) == 201


def test_dreimf(tmp_path):
    P = tisch()
    drucken.dreimf({'Teil "A" & B': P}, tmp_path / "a.3mf")
    with zipfile.ZipFile(tmp_path / "a.3mf") as d:
        assert {"[Content_Types].xml", "_rels/.rels", "3D/3dmodel.model"} <= set(d.namelist())
        w = ET.fromstring(d.read("3D/3dmodel.model"))
    n = re.match(r"\{.*\}", w.tag)[0]
    V = np.array([[float(v.get(k)) for k in "xyz"] for v in w.iter(n + "vertex")])
    F = np.array([[int(t.get(k)) for k in ("v1", "v2", "v3")] for t in w.iter(n + "triangle")])
    assert w.get("unit") == "millimeter" and np.einsum("ij,ij", V[F[:, 0]], np.cross(V[F[:, 1]], V[F[:, 2]])) / 6 == pytest.approx(P.volume(), rel=1e-5)
