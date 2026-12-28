# Urheber: Tristan Glas, © 2026
"""Gussform an einem Lasche-mit-Augen-Teil: Volumenbilanz, Schwindmaß, Zugabe, keine Durchdringung, STEP gleich STL."""
from types import SimpleNamespace

import manifold3d as mf
import numpy as np
import pytest

from myzel import formstep, gussform

STOFF = dict(gjs=dict(gruppe="gjs", rho=7.1e-6), alguss=dict(gruppe="alguss", rho=2.65e-6), stahl=dict(gruppe="stahl", rho=7.85e-6), stahlguss=dict(gruppe="stahlguss", rho=7.8e-6))


def lasche(bohrung=12.0):
    """Zwei Augen im Abstand 160 mm, Steg dazwischen, alles mit Schräge zur Mittelebene."""
    kegel = lambda x, r, h: gussform.stab((x, 0, 0), (x, 0, h), r, r - 0.05 * h, 96) + gussform.stab((x, 0, 0), (x, 0, -h), r, r - 0.05 * h, 96)      # noqa: E731
    halb = [gussform.huelle(np.array([(x, y * (1 if z == 0 else 0.8), z) for x in (0, 160) for y in (-14, 14) for z in (0, s * 9.0)])) for s in (1, -1)]
    k = gussform.summe([kegel(0, 30, 20), kegel(160, 30, 20), *halb])
    b = [SimpleNamespace(name=n, p=np.array([x, 0.0, 0]), a=np.array([0, 0, 1.0]), s=np.array([1.0, 0, 0]), l=0.0, R=bohrung, L=40.0, wand=8.0, kante=1.5, fase=0.0) for n, x in (("A", 0.0), ("B", 160.0))]
    return gussform.koerper(*gussform.netz(k - gussform.summe([gussform.stab((q.p[0], 0, -50), (q.p[0], 0, 50), bohrung, n=128) for q in b]))), b


def baue(art, stoff, **wahl):
    P, b = lasche()
    return P, gussform.Form(P, b, dict(STOFF[stoff]), art, [0, 0, 1.0], wahl).baue()


@pytest.mark.parametrize("art,stoff", [("sandguss", "gjs"), ("sandguss", "stahlguss"), ("kokillenguss", "alguss"), ("druckguss", "alguss"), ("schmieden", "stahl")])
def test_bilanz(art, stoff):
    P, f = baue(art, stoff)
    p = f.pruefe()
    assert p["durchdringung"] < 1 and p["teil_in_form"] < 1 and p["fehlt"] < 1e-4
    lo, hi = f.block
    innen = gussform.summe([f.teile[k] for k in ("unten", "oben", "roh", "speiser", "anguss", "kern", "ueberlauf", "grat") if k in f.teile])
    assert innen.volume() > 0.96 * np.prod(hi - lo)             # was fehlt, sind Luft- und Kernspiel und die Entlüftung
    assert all(len(f.teile[k].decompose()) == 1 for k in ("unten", "oben"))
    assert f.hinterschnitt < 0.004


def test_schwindmass_und_zugabe():
    P, f = baue("sandguss", "gjs", schwindmass=1.0, zugabe=3.0)
    assert np.isclose(f.fertig.volume() / P.volume(), 1.01**3, rtol=1e-4)
    lo, hi = np.split(np.array(f.roh.bounding_box()), 2)
    assert np.isclose((hi - lo).min(), 1.01 * (40 + 2 * 3.0), rtol=0.01)      # je Stirnfläche eine Zugabe
    assert f.eigen["schwindmass"] == 1.0
    g = baue("sandguss", "gjs", wenden=True)[1]
    assert np.dot(g.R[2], f.R[2]) < -0.99


def test_speiser_erstarren_nach_dem_teil():
    f = baue("sandguss", "stahlguss")[1]
    assert f.speiser
    for s in f.speiser:
        D, H = s["D"], s["H"]
        m = (np.pi * D**2 / 4 * H) / (np.pi * D * H + np.pi * D**2 / 4)      # Modul, unten schließt der Hals an
        assert m > 1.1 * min(k["M"] for k in f.knoten)
    assert f.eigen["giessmasse"] > f.eigen["rohmasse"] > f.eigen["masse"]


def test_feinguss_und_falsches_verfahren():
    f = baue("feinguss", "stahlguss")[1]
    assert "unten" not in f.teile and len(f.teile["modell"].decompose()) == 1      # die Traube hängt zusammen
    with pytest.raises(ValueError, match="Gießverfahren"):
        P, b = lasche()
        import json
        import tempfile
        from pathlib import Path
        with tempfile.TemporaryDirectory() as t:
            (Path(t) / "aufgabe_norm.json").write_text(json.dumps({}), encoding="utf-8")
            (Path(t) / "bauteil.json").write_text(json.dumps(dict(fertigung=dict(verfahren="fdm"))), encoding="utf-8")
            gussform.aus_ergebnis(t)


def test_step_gleich_dreiecksform(tmp_path):
    """Unterteil und Oberteil aus dem CAD-Kern haben dasselbe Volumen, gelesen aus der fertigen STEP-Datei."""
    from myzel import flaeche
    P, b = lasche()
    f = gussform.Form(P, b, dict(STOFF["gjs"]), "sandguss", [0, 0, 1.0], {}).baue()
    teile = [("kegel", np.array((x, 0, 0.0)), np.array((x, 0, s * 20.0)), 30.0, 29.0) for x in (0.0, 160.0) for s in (1, -1)]
    teile += [("huelle", np.array([(x, y * (1 if z == 0 else 0.8), z) for x in (0, 160) for y in (-14, 14) for z in (0, s * 9.0)])) for s in (1, -1)]
    k = [formstep.bauteil(q) for q in teile]
    k = formstep._verknuepfe("Fuse", k[:1], k[1:])
    k = formstep._verknuepfe("Cut", [k], [formstep.bauteil(("kegel", np.array((x, 0, -50.0)), np.array((x, 0, 50.0)), 12.0, 12.0)) for x in (0.0, 160.0)])
    flaeche.schreibe_step(k, tmp_path / "teil.step")
    for name, h in zip(("unten", "oben"), formstep.haelften(f, tmp_path / "teil.step")):
        flaeche.schreibe_step(h, tmp_path / f"{name}.step")
        d = flaeche.pruefe_koerper(formstep.lies(tmp_path / f"{name}.step"))
        assert d["gueltig"] and d["koerper"] == 1
        assert np.isclose(d["volumen"], f.teile[name].volume(), rtol=0.003)
