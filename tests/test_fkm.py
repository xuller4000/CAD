# Urheber: Tristan Glas, © 2026
"""Statischer FKM-Nachweis und Stützwirkung gegen Zahlen, die von Hand oder in einem unabhängigen Nachweis gerechnet sind."""
from types import SimpleNamespace

import numpy as np
import pytest

from myzel import ermuedung, fkm, werkstoffe
from myzel.app.pruefung import pruefe

GJS = dict(name="EN-GJS-450-18", gruppe="gjs", E=169000.0, nu=0.275, rho=7.1e-6, Rm=450.0, Rp=350.0, A=18.0, sigma_zul=233.0)


def zug(s):
    return np.array([[s, 0, 0, 0, 0, 0.0]])


def test_gjs_450_18():
    s = fkm.Statik(GJS)
    assert s.fR == pytest.approx(1.1429, abs=1e-4) and s.eref == pytest.approx(0.07407, abs=1e-5) and s.q == pytest.approx(0.264, abs=1e-3)
    assert s.j == pytest.approx(2.178, abs=1e-3) and s.zul == pytest.approx(183.7, abs=0.1) and s.stuetzzahl() * s.Rp == pytest.approx(400, abs=0.1)
    assert fkm.Statik(GJS, dict(js=1.5), dict(folgen="mittel")).zul == pytest.approx(132.4, abs=0.1)
    assert fkm.Statik(GJS, dict(jges=1.5)).zul == pytest.approx(266.7, abs=0.1)
    # Mehrachsigkeit -> ertragbare Dehnung -> Dehnungsast der Stützzahl
    for h, e, n in ((0.38, 0.0651, 5.61), (0.45, 0.0559, 5.20), (0.52, 0.0501, 4.92), (1.0, 0.0404, 4.42)):
        assert s.dehnung(h) == pytest.approx(e, abs=1e-4) and np.sqrt(s.E * s.dehnung(h) / s.Rp) == pytest.approx(n, abs=0.01)


@pytest.mark.parametrize("haupt, soll", [((1831, 284, 38), 1722), ((-33, -269, -1730), 1252), ((698, 25, 2), 689)])
def test_gemischte_vergleichsspannung(haupt, soll):
    s = fkm.Statik(GJS)
    a = s.nutzung(np.array([[*haupt, 0, 0, 0.0]]))[0]
    assert a * s.zul == pytest.approx(soll, abs=1.5)


def test_duktil_ist_von_mises():
    s, S = fkm.Statik({**GJS, "gruppe": "stahl"}), np.random.default_rng(1).normal(0, 100, (200, 6))
    vm = ermuedung.mises(S)
    flach = np.abs(S[:, :3].mean(1)) < fkm.H_MAX * vm
    assert np.allclose(s.nutzung(S)[flach] * s.zul, vm[flach], rtol=1e-6) and s.q == 0
    assert np.allclose(s.nutzung(S.astype(np.float32)), s.nutzung(S), rtol=1e-4)


def test_allseitiger_zug_haelt_nicht_unendlich():
    s = fkm.Statik({**GJS, "gruppe": "stahl"})                  # von Mises sieht hier nichts
    p = np.array([[400, 400, 400, 0, 0, 0.0]])
    assert s.nutzung(p)[0] == pytest.approx(400 * 0.75 / s.grenze(fkm.H_MAX), rel=1e-6)


def test_druck_zaehlt_beim_guss_weniger():
    s = fkm.Statik(GJS)
    assert s.nutzung(zug(-130))[0] == pytest.approx(s.nutzung(zug(100))[0], rel=1e-7)


def test_wenig_dehnbar_und_grauguss():
    s = fkm.Statik({**GJS, "A": 2.0})
    assert s.stuetzzahl() == 1 and s.dj == pytest.approx(0.3) and s.j == pytest.approx(1.4 * 2 * 350 / 450 + 0.3)
    ohne = fkm.Statik({**GJS, "A": None})                       # fehlt die Bruchdehnung, gilt der Werkstoff als spröde
    assert ohne.stuetzzahl() == 1 and ohne.dj == 0.5
    assert fkm.Statik(dict(gruppe="gjl", E=1e5, Rm=250.0, Rp=165.0, A=0.3)).zul < 250 / 2.8


def test_bleibt_elastisch():
    w = dict(gruppe="rostfrei", E=2e5, Rm=540.0, Rp=190.0, A=45.0)
    assert fkm.Statik(w, dict(jges=1.0)).zul == pytest.approx(190 * 0.9)
    assert fkm.Statik(w, dict(jges=1.0, kp=1.5)).zul > 190       # ausdrücklich gewollt


def test_groesse():
    assert fkm.groesse("gjs", 30) == (1.0, 1.0)
    assert fkm.groesse("gjs", 60)[0] == pytest.approx((1 - 0.7686 * 0.15 * np.log10(16)) / (1 - 0.7686 * 0.15 * np.log10(8)))
    assert fkm.groesse("alguss", 12) == (1.0, 1.0) and fkm.groesse("alguss", 150)[0] == pytest.approx(0.604, abs=1e-3)
    s = fkm.Statik(GJS)
    vorher, a = s.zul, s.nutzung(zug(100))[0]
    s.setze_wand(80)
    assert s.zul == vorher and s.nutzung(zug(100))[0] > a        # Bezug bleibt, der Auslastungsgrad steigt
    t = fkm.Statik({**GJS, "dicke": 60})                        # Kennwert gilt schon für die Dicke
    t.setze_wand(80)
    assert t.K_dp == 1


def test_datenbank():
    for w in werkstoffe.mitgeliefert():
        if w["gruppe"] in fkm.WERTE:
            for folgen in fkm.SICHER:
                s = fkm.Statik(w, None, dict(folgen=folgen))
                assert 0.15 * w["Rp"] < s.zul <= w["Rp"] and s.zul < w["Rm"] / 1.5, w["name"]
                assert all(np.isfinite(v) for v in s.beschreibung().values() if v is not None), w["name"]


def quader(n=9, a=10.0):
    """Zehnknoten-Tetraeder in einem Würfel."""
    g = np.stack(np.meshgrid(*3 * [np.arange(n)], indexing="ij"), -1).reshape(-1, 3)
    nr = lambda p: p @ np.array([n * n, n, 1])                  # noqa: E731
    c = g[(g < n - 1).all(1)]
    E = []
    for w in ((0, 1, 2), (0, 2, 1), (1, 0, 2), (1, 2, 0), (2, 0, 1), (2, 1, 0)):
        p = [c]
        for k in w:
            p.append(p[-1] + np.eye(3, dtype=int)[k])
        E.append(np.stack([nr(q) for q in p], 1))
    E, X = np.concatenate(E), g * a / (n - 1)
    k = np.sort(E[:, [[0, 1], [1, 2], [0, 2], [0, 3], [1, 3], [2, 3]]], -1)
    u, i = np.unique(k.reshape(-1, 2), axis=0, return_inverse=True)
    return np.concatenate([X, X[u].mean(1)]), np.c_[E, len(X) + i.reshape(-1, 6)]


def test_spannungsgefaelle():
    """Biegung: sigma = 1 - 2 z / d, das bezogene Gefälle an der Oberfläche ist 2 / d."""
    X, T = quader()
    r = ermuedung.Rand(X, T)
    G = r.gefaelle(200 * np.abs(1 - 2 * X[:, 2] / 10))
    innen = (np.abs(X[:, :2] - 5) < 3.5).all(1)
    oben = (X[:, 2] == 0) & innen
    assert oben.sum() > 50 and np.allclose(G[oben], 0.2, atol=1e-9)
    assert np.allclose(G[innen & (np.abs(X[:, 2] - 5) < 3)], 0)  # im Inneren keine Stützwirkung
    assert np.allclose(r.gefaelle(np.full(len(X), 50.0)), 0, atol=1e-12)


def test_stuetzzahl():
    e = ermuedung.Ermuedung(GJS)
    # Handrechnung: 10^-(0,05 + 450/3200) = 0,6448
    assert e.stuetzzahl(np.array([0.0, 0.1, 0.25, 1.0, 9.0])) == pytest.approx([1, 1 + 0.1 * 10**0.5 * 0.6448, 1 + 0.5 * 0.6448, 1.6448, 1.6448], abs=1e-4)


def test_stuetzwirkung_im_nachweis():
    X, T = quader()
    s = np.zeros((len(X), 6))
    s[:, 0] = 100 * np.abs(1 - 2 * X[:, 2] / 10)
    last, auf = dict(R=-1.0, spiele=None), SimpleNamespace(ermuedung=ermuedung.Ermuedung(GJS), fkm=None)
    ohne, mit = ermuedung.Huelle(auf), ermuedung.Huelle(auf, (X, T))
    ohne.dazu(last, s), mit.dazu(last, s)
    i = int(np.argmin(np.linalg.norm(X - [5, 5, 0], axis=1)))
    assert ohne.nutzung()[i] / mit.nutzung()[i] == pytest.approx(1 + 0.2**0.5 * 0.6448, rel=1e-3)
    assert (mit.nutzung() <= ohne.nutzung() + 1e-12).all() and mit.nutzung()[i] >= 100 * auf.ermuedung.j / (0.75 * 350) - 1e-9


def test_huelle_mit_beiden_nachweisen():
    f = fkm.Statik(GJS, dict(js=1.2))
    w = {**GJS, "sigma_zul": f.zul}
    auf = SimpleNamespace(fkm=f, ermuedung=ermuedung.Ermuedung(w, None, None, f))
    h = ermuedung.Huelle(auf)
    h.dazu(dict(R=1.0), zug(100.0))
    h.dazu(dict(R=0.0, spiele=None), zug(60.0))
    assert h.statisch()[0] == pytest.approx(100 / f.zul) and h.wert()[0] == pytest.approx(max(100, h.nutzung()[0] * f.zul))
    einzeln = ermuedung.Ermuedung(w).nutzung(dict(R=0.0, spiele=None), zug(60.0))[0]
    assert h.nutzung()[0] == pytest.approx(1.2 * einzeln)       # der Lastfaktor zählt auch hier


def test_eingabe():
    def texte(w, f):
        d = dict(bauraum="x", anschluesse=[dict(name="A", typ="lager", mitte=[0, 0, 0], achse=[0, 0, 1], radius=5, laenge=5, dreht=False), dict(name="B", typ="last", mitte=[50, 0, 0], achse=[0, 0, 1], radius=5, laenge=5)],
                 lasten=[dict(name="F", an=["B"], kraft=[0, 0, 100], punkt=[50, 0, 0])], werkstoff=w, fkm=f)
        return [(m["art"], m["text"]) for m in pruefe(d) if m["schritt"] == "werkstoff"]
    assert texte(GJS, dict(an=True)) == []
    assert texte({**GJS, "gruppe": "titan"}, dict(an=True))[0][0] == "fehler"
    assert "Zugfestigkeit" in texte({**GJS, "Rm": None}, dict(an=True))[0][1]
    assert "Bruchdehnung" in texte({**GJS, "A": None}, dict(an=True))[0][1]
    assert texte(GJS, dict(an=True, js=0.5))[0][0] == "fehler"
