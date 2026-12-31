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
    assert len(f.teile["modell"].decompose()) == 1              # die Traube hängt zusammen
    assert f.pruefe()["durchdringung"] < 1 and f.klemmt() < 0.2 and f.loesliche == 0
    s = f.teile["schale"]                                       # überall gleich dick um die Traube, oben am Trichter offen
    assert (s ^ f.teile["modell"]).volume() < 1 and 6.5 < 2 * s.volume() / s.surface_area() < 9.5
    assert np.isclose(s.bounding_box()[5], f.teile["modell"].bounding_box()[5] - 0.5, atol=0.01)
    assert np.isclose(f.teile["schale_unten"].volume() + f.teile["schale_oben"].volume(), s.volume(), rtol=1e-3)
    g = baue("feinguss", "stahlguss", wachs=1.0)[1]             # die Wachsschwindung steckt nur im Werkzeug
    assert np.isclose(g.teile["wachs"].volume() / g.teile["roh"].volume(), 1.01**3, rtol=1e-6) and np.isclose(g.roh.volume(), f.roh.volume(), rtol=1e-6)
    assert g.pruefe()["durchdringung"] < 1


def test_wachswerkzeug_mit_hinterschnitt():
    """Ein Querholm unter dem Steg lässt sich nicht ausheben: Ein löslicher Kern füllt den Spalt, das Werkzeug öffnet trotzdem frei."""
    P, b = lasche()
    P = P + gussform.stab((40, 0, 24), (120, 0, 24), 4) + gussform.stab((40, 0, 5), (40, 0, 24), 4) + gussform.stab((120, 0, 5), (120, 0, 24), 4)
    f = gussform.Form(gussform.koerper(*gussform.netz(P)), b, dict(STOFF["gjs"]), "feinguss", [0, 0, 1.0], {}).baue()
    holm = min(f.knoten, key=lambda k: abs(k["r"] - 4))        # Modul eines runden Stabs ist d / 4, auch wenn seine Dreiecke lang sind
    assert 1.6 < holm["M"] < 2.6, holm
    assert f.loesliche >= 1 and f.teile["loeslich"].volume() > 72 * 8 * 8 * 0.8
    assert f.klemmt() < 0.2 and f.pruefe()["durchdringung"] < 1
    assert (f.teile["loeslich"] ^ f.teile["wachs"]).volume() < 1


def test_spritzkanal_geht_bis_nach_aussen():
    """Sonst kommt kein Wachs hinein, auch wenn lange Kerne den Block breiter machen."""
    for m in (lasche(), lasche(5.0)):
        f = gussform.Form(m[0], m[1], dict(STOFF["gjs"]), "feinguss", [0, 0, 1.0], {}).baue()
        k, (lo, hi) = f.teile["kanal"], f.block
        q = np.array(k.bounding_box())
        assert min(*np.abs(q[:2] - lo[:2]), *np.abs(q[3:5] - hi[:2])) < 1e-6
        assert len(k.decompose()) == 1 and (gussform.summe([k, f.teile["wachs"]])).decompose().__len__() == 1      # und er trifft das Teil
        assert (k ^ (f.teile["unten"] + f.teile["oben"])).volume() < 0.01


def test_naht_folgt_schraegen_streben():
    """Einzelne Streben in verschiedener Höhe brauchen keinen löslichen Kern, die Teilung läuft durch jede hindurch."""
    P, b = lasche()
    P = P + gussform.stab((20, 25, 8), (140, 40, 26), 3) + gussform.stab((20, -25, -8), (140, -40, -26), 3) + gussform.stab((140, 40, 26), (158, 25, 8), 3) + gussform.stab((140, -40, -26), (158, -25, -8), 3)
    f = gussform.Form(gussform.koerper(*gussform.netz(P)), b, dict(STOFF["gjs"]), "feinguss", [0, 0, 1.0], {}).baue()
    assert not f.naht.eben and f.loesliche == 0 and f.klemmt() < 0.2 and f.pruefe()["durchdringung"] < 1


@pytest.mark.parametrize("art", ["feinguss", "sandguss"])
def test_nut_am_rand_bekommt_keinen_ring(art):
    """Eine Bohrung, die am Rand offen ist, bekommt Zugabe nur auf ihrer Wand."""
    P, b = lasche()
    P = P - gussform.stab((80, 24, -50), (80, 24, 50), 16, n=128)      # Halbmond in der Flanke des Stegs
    nut = SimpleNamespace(name="Nut", p=np.array([80.0, 24, 0]), a=np.array([0, 0, 1.0]), s=np.array([1.0, 0, 0]), l=0.0, R=16.0, L=40.0, wand=8.0, kante=1.5, fase=0.0)
    P = gussform.koerper(*gussform.netz(P))
    anteil, _, z0, z1 = gussform.umfang(P, nut)
    assert 0.2 < anteil < 0.4 and -10 < z0 < -7 and 7 < z1 < 10
    assert gussform.umfang(P, b[0])[0] == 1.0
    f = gussform.Form(P, [*b, nut], dict(STOFF["gjs"]), art, [0, 0, 1.0], {}).baue()
    q = f.fertig.bounding_box()
    r = f.roh.bounding_box()
    # Am Ende der Wand steht die Zugabe bis 24 - 10 x 13,2 / 16 = 15,8 mm, dahinter ist nichts
    offen = gussform.quader((-1e3, 16.0, -1e3), (1e3, 1e3, 1e3)) ^ gussform.stab((80, 24, -60), (80, 24, 60), 19, n=128)
    innen = f.roh.transform(np.c_[np.linalg.inv(f.T[:, :3]), -np.linalg.inv(f.T[:, :3]) @ f.T[:, 3]])      # zurück in die Achsen des Teils
    assert (innen ^ offen).volume() < 5, "hier war kein Teil, also gehört auch keine Zugabe hin"
    assert (innen ^ gussform.stab((80, 24, -8), (80, 24, 8), 15.9, n=128)).volume() > 100      # auf der Wand steht sie
    assert abs(r[4] - q[4]) < 6 and "Nut" not in [a.name for a in f.offen + f.voll]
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
