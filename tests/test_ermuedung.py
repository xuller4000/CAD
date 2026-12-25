# Urheber: Tristan Glas, © 2026
"""Ermüdungsnachweis gegen Handrechnung und gedruckte Beispielwerte."""
import numpy as np
import pytest

from myzel.ermuedung import GRUPPEN, OHNE, Ermuedung, Huelle
from myzel.kern import mises

GJS = dict(gruppe="gjs", Rm=450.0, Rp=350.0, sigma_zul=233.0)
STAHL = dict(gruppe="stahl", Rm=500.0, Rp=355.0, sigma_zul=236.0)


def zug(s):
    return np.array([[s, 0, 0, 0, 0, 0.0]])


def test_mittelspannung_wie_im_gedruckten_beispiel():
    """Kaur, TH Ingolstadt 2021, Anhang: Stahl Rm 324 -> M 0,0134, K_AK 0,987; Sphäroguss Rm 400 -> M 0,22, K_AK 0,820, beide bei R = 0."""
    a = Ermuedung(dict(gruppe="stahl", Rm=324.0, Rp=235.0, sigma_zul=150.0))
    b = Ermuedung(dict(gruppe="gjs", Rm=400.0, Rp=250.0, sigma_zul=150.0))
    assert round(a.M, 4) == 0.0134 and round(a.mittel(0, True), 3) == 0.987
    assert round(b.M, 2) == 0.22 and round(b.mittel(0, True), 3) == 0.820


def test_mittelspannungsfaktor_ist_stetig():
    e = Ermuedung(GJS)
    for r in (0.0, 0.5):
        assert np.isclose(e.mittel(r - 1e-9, True), e.mittel(r + 1e-9, True), rtol=1e-6)
    assert e.mittel(-1, True) == e.mittel(-1, False) == 1
    assert e.mittel(0, False) > 1 > e.mittel(0, True) > e.mittel(0.8, True)


def test_wechselnder_zug_von_hand():
    """GJS-450, R = -1, dauerfest, Gusshaut, Schadensfolge hoch, ungeprüft: alles einmal ausgeschrieben."""
    e = Ermuedung(GJS)
    kr = 1 - 0.16 * np.log10(200) * np.log10(2 * 450 / 400)
    fest = 0.34 * 450 * kr / (1.5 * 1.4)
    assert np.isclose(e.kr, kr) and np.isclose(e.j, 2.1)
    for s in (60.0, -60.0):                                     # einachsig sind Normalspannung und Gestaltänderung gleich groß
        assert np.isclose(e.nutzung(dict(R=-1.0), zug(s))[0], 60 / fest, rtol=1e-9)
    assert np.isclose(e.beschreibung(dict(R=-1.0))["oberspannung"], fest)


def test_schwellend_und_zeitfest_von_hand():
    e = Ermuedung(STAHL, dict(folgen="gering", inspektion=True, rz=6.3))
    M, kr = 0.35 * 0.5 - 0.1, 1 - 0.22 * np.log10(6.3) * np.log10(1000 / 400)
    fest = 0.45 * 500 * kr / (1 + M) * 10**0.2 / 1.2            # N = 1e5: (1e6 / 1e5)^(1/5)
    assert np.isclose(e.nutzung(dict(R=0.0, spiele=1e5), zug(200.0))[0], 100 / min(fest, 0.75 * 355 / 1.2), rtol=1e-9)
    assert e.lebensdauer(1e9) == e.lebensdauer(None) == 1.0
    alu = Ermuedung(dict(gruppe="al", Rm=300.0, Rp=250.0, sigma_zul=160.0))
    assert np.isclose(alu.lebensdauer(None), 0.7356, atol=1e-4) and alu.lebensdauer(1e6) == 1.0      # f_II = 0,74


def test_hauptspannungen_in_beliebiger_lage():
    """Gedrehter Spannungszustand: dieselbe Auslastung, und gleich der Rechnung über numpy."""
    e, l = Ermuedung(GJS), dict(R=0.0)
    kz, kd = e.beiwerte(l)
    rng = np.random.default_rng(3)
    for _ in range(50):
        h = rng.uniform(-200, 200, 3)
        Q = np.linalg.qr(rng.standard_normal((3, 3)))[0]
        S = Q @ np.diag(h) @ Q.T
        s = np.array([[S[0, 0], S[1, 1], S[2, 2], S[0, 1], S[1, 2], S[0, 2]]])
        v = np.where(h > 0, kz, kd) * h
        gh = np.sqrt(((v[0] - v[1])**2 + (v[1] - v[2])**2 + (v[2] - v[0])**2) / 2)
        soll = 0.264 * np.abs(v).max() + (1 - 0.264) * gh
        assert np.isclose(e.nutzung(l, s)[0], soll, rtol=1e-9)
        assert np.isclose(e.nutzung(l, s.astype(np.float32))[0], soll, rtol=1e-4)
    assert e.nutzung(l, np.zeros((3, 4, 6), np.float32)).shape == (3, 4) and not e.nutzung(l, np.zeros((2, 6))).any()
    assert np.isclose(e.nutzung(l, np.array([[50.0, 50, 50, 0, 0, 0]]))[0], 0.264 * 50 * kz)          # allseitiger Zug


def test_huelle_summiert_schaedigung():
    from types import SimpleNamespace
    e = Ermuedung(GJS)
    h = Huelle(SimpleNamespace(ermuedung=e))
    s = zug(50.0)
    a = e.nutzung(dict(R=-1.0), s)[0]
    assert np.isclose(h.dazu(dict(R=-1.0), s)[0], max(50, a * 233))
    h.dazu(dict(R=-1.0), s)
    h.dazu(dict(R=1.0), zug(80.0))
    assert np.isclose(h.nutzung()[0], a * 2**0.2) and np.isclose(h.wert()[0], max(80, 233 * a * 2**0.2))
    ruhig = Huelle(SimpleNamespace(ermuedung=None))
    assert ruhig.dazu(dict(R=1.0), s)[0] == ruhig.wert()[0] == mises(s)[0] and ruhig.nutzung() is None


@pytest.mark.parametrize("g", list(GRUPPEN))
def test_jede_gruppe_rechnet_sinnvoll(g):
    w = dict(gruppe=g, Rm=400.0, Rp=300.0, sigma_zul=200.0)
    if g in OHNE:                                               # ohne eigene Wechselfestigkeit gibt es hier keine Zahl
        with pytest.raises(ValueError, match="Wechselfestigkeit"):
            Ermuedung(w)
        w["sigma_w"] = 100.0
    e = Ermuedung(w)
    ruhig, schwell, wechsel = (0 if (k := e.beiwerte(dict(R=r))) is None else k[0] for r in (1.0, 0.0, -1.0))
    assert ruhig == 0 and 0 < schwell < wechsel < 1             # wechselnde Last ist bei gleicher Oberlast immer die schärfere
    kurz, lang = (e.beiwerte(dict(R=0.0, spiele=n))[0] for n in (1e4, 1e9))
    assert kurz < lang and 0 < e.kr <= 1 and e.j >= 1.2


def test_eigene_wechselfestigkeit():
    """Der Wert am Werkstoff zählt, der im Ermüdungsblock geht ihm noch vor. Weiches Titan bekommt weniger als Ti-6Al-4V."""
    w = dict(gruppe="gjl", Rm=250.0, Rp=165.0, sigma_zul=110.0)
    assert Ermuedung(w).sw == 0.34 * 250 and Ermuedung({**w, "sigma_w": 60}).sw == 60 and Ermuedung({**w, "sigma_w": 60}, dict(sigma_w=50)).sw == 50
    assert Ermuedung({**w, "sigma_w": 60}).beschreibung(dict(R=0.0))["eigen"] and not Ermuedung(w).beschreibung(dict(R=0.0))["eigen"]
    t = lambda rm: Ermuedung(dict(gruppe="titan", Rm=rm, Rp=200.0, sigma_zul=130.0)).sw  # noqa: E731
    assert t(1100.0) == t(895.0) == 200 and 60 < t(290.0) < 70
