# Urheber: Tristan Glas, © 2026
"""FKM-Bericht: Die einzeln ausgeschriebene Rechnung muss Zahl für Zahl das ergeben, womit Myzel auslegt, und das PDF muss in jeder Lage entstehen."""
import json
from types import SimpleNamespace

import numpy as np
import pytest

from myzel import bild, femdatei, fkmbericht
from myzel.ermuedung import Ermuedung
from myzel.fkm import Statik
from test_sitz import lasche

STOFFE = {"gjs": dict(name="EN-GJS-450-18", gruppe="gjs", E=169000.0, nu=0.275, rho=7.1e-6, Rp=350.0, Rm=450.0, A=18.0), "stahl": dict(name="S355", gruppe="stahl", E=210000.0, nu=0.3, rho=7.85e-6, Rp=355.0, Rm=510.0, A=22.0),
          "gjl": dict(name="EN-GJL-250", gruppe="gjl", E=110000.0, nu=0.26, rho=7.2e-6, Rp=165.0, Rm=250.0, A=0.5), "alguss": dict(name="AlSi7Mg", gruppe="alguss", E=72000.0, nu=0.33, rho=2.7e-6, Rp=210.0, Rm=290.0, A=4.0),
          "al": dict(name="EN AW-7075", gruppe="al", E=71000.0, nu=0.33, rho=2.8e-6, Rp=460.0, Rm=530.0, A=7.0)}
ERM = dict(folgen="mittel", inspektion=True, geprueft="ja")


@pytest.mark.parametrize("stoff", STOFFE)
@pytest.mark.parametrize("R, spiele", [(-1, None), (0, 2e5), (0.5, None), (-3, 5e4)])
def test_einzelrechnung_gleich_auslegung(stoff, R, spiele):
    f = Statik(STOFFE[stoff], dict(js=1.1), ERM)
    f.setze_wand(25)
    e = Ermuedung({**STOFFE[stoff], "sigma_zul": f.zul}, ERM, 60.0, f)
    s = np.random.default_rng(3).normal(0, 120, (40, 6))
    s[:3, :3] += 900                                            # fast allseitiger Zug
    s[3:6, :3] -= 900
    G, last = np.linspace(0, 1.4, 40), dict(R=R, spiele=spiele)
    rand = SimpleNamespace(gefaelle=lambda a: G)
    a, b = f.nutzung(s), e.nutzung(last, s, rand)
    for i in range(40):
        assert fkmbericht.statisch(f, s[i])["a"] == pytest.approx(a[i], rel=1e-6)
        assert fkmbericht.schwingend(e, last, s[i], G[i])["a"] == pytest.approx(b[i], rel=1e-6)
    assert fkmbericht.schwingend(e, dict(R=1), s[0], 0.0) is None


def test_stellen_sind_oertliche_hoechstwerte():
    X = np.stack(np.meshgrid(*[np.arange(0, 100, 2.0)] * 2, [0.0]), -1).reshape(-1, 3)
    huegel = lambda x, y, a: a * np.exp(-((X[:, 0] - x)**2 + (X[:, 1] - y)**2) / 150)  # noqa: E731
    a = np.maximum(np.maximum(huegel(20, 20, 1.0), huegel(80, 70, 0.8)), np.maximum(huegel(24, 26, 0.95), huegel(60, 10, 0.2)))
    k = fkmbericht.stellen(X, a, np.ones(len(X), bool), 140.0)
    assert [X[i][:2].tolist() for i in k] == [[20, 20], [80, 70]]      # der Nachbarhügel gehört zur ersten Stelle, der flache zählt nicht


def test_bild_verdeckt_und_misst():
    """Würfel von vorn: richtige Größe, die nähere Fläche gewinnt, ein Punkt dahinter ist nicht zu sehen."""
    import trimesh
    w = trimesh.creation.box((20, 20, 10))
    n = bild.Netzbild(w.vertices, w.faces, np.where(w.vertices[:, 1] < 0, 0.0, 1.0))
    m, (b, h) = n.rahmen(*bild.ANSICHTEN["Vorn"])
    assert (b, h) == pytest.approx((20, 10))
    im, ab, tiefe = n.zeichne(*bild.ANSICHTEN["Vorn"], m, 40.0, (200, 150))
    p = np.asarray(im).astype(int)
    voll = (p < 235).any(-1)          # der Rand ist weich gezeichnet
    assert voll.sum() == pytest.approx(100 * 50, rel=0.05)
    assert (np.abs(p[75, 100] / p[75, 100].max() - bild.farbe(0.0) / bild.farbe(0.0).max()) < 0.03).all()
    assert bild.sichtbar(ab, tiefe, (0, -10, 0), 0.5) and not bild.sichtbar(ab, tiefe, (0, 10, 0), 0.5)
    assert ab((10, -10, 5))[:2] == pytest.approx((150, 50))


@pytest.fixture
def ergebnis(tmp_path, monkeypatch):
    """Ordner wie nach einer Rechnung, nur mit einer kleinen Lasche statt eines echten Laufs."""
    def mach(stoff, fkm=True, faelle=((-1, None), (1, None))):
        _, (X, T, satz, *_), auf, last = lasche(5.0)
        w, d = {**STOFFE[stoff], "sigma_zul": 200.0}, dict(ermuedung=ERM, **(dict(fkm=dict(an=True)) if fkm else {}))
        auf.werkstoff, auf.d, auf.Q, auf.m = dict(w), {**d, "werkstoff": w}, np.eye(3), 1.0
        auf.global_, auf.verfahren = (lambda P: np.asarray(P, float)), SimpleNamespace(rz=200.0)
        auf.nachweise = [{**last, "name": f"Fall <{i}> & Co", "R": R, "spiele": n, "verteilt": False} for i, (R, n) in enumerate(faelle)]
        monkeypatch.setattr(femdatei, "aus_ergebnis", lambda o: (X, T, satz, auf))
        b = dict(masse=0.2, grenze=200.0, cad=dict(volumen=3e4), fkm=dict(wand=12.0), nachweis=[dict(netz=5.0, loeser="PARDISO", faelle=[dict(u=0.1, max=100.0)])], fertigung=dict(titel="Sandguss"))
        (tmp_path / "bauteil.json").write_text(json.dumps(b), encoding="utf-8")
        return tmp_path
    return mach


@pytest.mark.parametrize("stoff, fkm, faelle", [("gjs", True, ((-1, None), (1, None))), ("stahl", False, ((1, None),)), ("gjl", True, ((0, 1e5), (-1, None))), ("al", False, ((0.2, None),))])
def test_pdf(ergebnis, stoff, fkm, faelle):
    o = ergebnis(stoff, fkm, faelle)
    D = fkmbericht.daten(o)
    p = D["punkte"][0]
    assert D["a"] == pytest.approx(p["a"], rel=1e-4) and len(D["punkte"]) >= 1
    for q in D["punkte"]:                                       # Feld und ausgeschriebene Rechnung stimmen überein
        assert max(k["statisch"]["a"] for k in q["faelle"]) == pytest.approx(q["a_s"], rel=1e-4)
        einzeln = [k["ermuedung"]["a"] for k in q["faelle"] if k["ermuedung"]]
        assert (q["a_e"] is None) == (not einzeln)
        if einzeln:
            assert sum(x**D["ermuedung"].k for x in einzeln)**(1 / D["ermuedung"].k) == pytest.approx(q["a_e"], rel=1e-4)
    f = fkmbericht.schreibe(o, o / "fkm.pdf", "Prüf <Teil> & Söhne")
    roh = f.read_bytes()
    assert roh[:5] == b"%PDF-" and len(roh) > 1e5 and roh.count(b"/Type /Page\n") >= 7 + len(D["punkte"])
    assert not (o / "fkm.neu").exists()


def test_ohne_richtlinie(ergebnis):
    STOFFE["mg"] = dict(STOFFE["alguss"], gruppe="mg", name="AZ91")
    try:
        with pytest.raises(ValueError, match="gilt nicht für|fehlt"):
            fkmbericht.daten(ergebnis("mg"))
    finally:
        del STOFFE["mg"]
