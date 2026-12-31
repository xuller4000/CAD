# Urheber: Tristan Glas, © 2026
"""Lagerringe aussparen und Dickenübergänge im Guss."""
import json

import numpy as np
import pytest
import trimesh

from myzel import fertigung as F, flaeche, gussform, kern, umlage
from myzel.aufgabe import Aufgabe, fensterplan
from myzel.kern import nd


def aufgabe(tmp_path, verfahren="feinguss", **mehr):
    """Zwei Lagerstellen in einem vollen Klotz, die linke mit Fenstern im Ring."""
    trimesh.creation.box((160, 70, 40)).export(tmp_path / "b.stl")
    d = dict(name="t", bauraum="b.stl", werkstoff=dict(name="GJS", gruppe="gjs", E=169000, nu=0.275, rho=7.1e-6, sigma_zul=233), fertigung=dict(verfahren=verfahren),
             lasten=[dict(name="F", punkt=[50, 0, 0], kraft=[0, 1000, 0], an=["B"])],
             anschluesse=[dict(name="A", typ="lager", mitte=[-45, 0, 0], achse=[0, 0, 1], radius=20, laenge=40, aussparen=True, **mehr),
                          dict(name="B", typ="last", mitte=[50, 0, 0], achse=[0, 0, 1], radius=5, laenge=20)])
    (tmp_path / "a.json").write_text(json.dumps(d))
    return Aufgabe(tmp_path / "a.json", 4.0)


def test_ring_mit_fenstern(tmp_path):
    A = aufgabe(tmp_path)
    a, b = A.anschluesse
    assert a.fenster and not b.fenster
    h, n = 0.5, (110, 110, 100)
    X = nd.Gitter(a.p - np.array(n) * h / 2, h, n)
    voll, g, loch = a.prisma(X, a.wand, rund=a.kante), a.material(X), a.prisma(X, 0, L=a.L + 20)
    cm3 = lambda f: float(np.clip(0.5 - np.maximum(f, -loch) / h, 0, 1).sum()) * h**3  # noqa: E731
    assert cm3(voll) - cm3(g) == pytest.approx(a.fenster.spart * A.m**0, rel=0.12)      # die Schätzung im Ergebnis stimmt mit dem Körper überein
    assert (g >= voll - 1e-3).all()                             # nirgends mehr als der volle Ring
    r, z = a.radial(X.punkte(np.ones(n, bool)))
    r, z = r.reshape(n), z.reshape(n)
    bund = (r > a.R + 0.6) & (r < a.R + a.wand - 0.8) & (np.abs(z) > a.L / 2 - a.fenster.steg + 1) & (np.abs(z) < a.L / 2 - 1)
    assert (g[bund] < 0).all()                                  # beide Bunde laufen ganz um
    m = trimesh.Trimesh(*flaeche.dreiecke(np.maximum(g, -loch).astype(np.float32), X.o, h)[:2], process=True)
    assert m.is_watertight and m.body_count == 1 and m.euler_number == -2 * a.fenster.n      # ein Ring mit n Fenstern
    P = X.punkte(np.abs(g) < 1.5)[::301]
    assert np.abs(a.material(P) - np.float32(g[np.abs(g) < 1.5][::301])).max() < 1e-3      # auf Punkten dasselbe wie auf dem Gitter
    fest = A.formfelder(X)[0]
    assert np.abs(fest - g)[np.abs(g) < 2].max() < 1e-3


def test_fenster_nur_wo_sie_passen(tmp_path):
    assert fensterplan(20, 12, 2.5, 1.8) is None                # zu kurz
    assert fensterplan(4, 40, 2.5, 1.8) is None                 # zu eng
    assert fensterplan(20, 40, 0, 1.8) is None                  # gar kein Ring
    assert aufgabe(tmp_path, "sandguss").anschluesse[0].fenster is None      # aus der geteilten Form kämen sie nur mit Kernen
    assert aufgabe(tmp_path, "lpbf").anschluesse[0].fenster


def test_bohrung_bleibt_im_cad_ganz(tmp_path):
    """Umlagern beginnt mit der Pflichtform. Die Bohrung muss dabei gefüllt bleiben, sonst fehlte am Schluss der Schnitt."""
    A = aufgabe(tmp_path)
    a = A.anschluesse[0]
    h, n = 1.0, (60, 60, 56)
    X = nd.Gitter(a.p - np.array(n) * h / 2, h, n)
    r, z = a.radial(X.punkte(np.ones(n, bool)))
    kern_ = (r < 0.6 * a.R) & (np.abs(z) < a.L / 2 - 1.5)
    assert (a.material(X).ravel()[kern_] < 0).all()
    assert "A" in umlage.augen(A, n, X.o, h, np.full(n, -9, np.float32), a.prisma(X, 0, L=a.L + 20))


def knochen(h=0.5, duenn=1.5, dick=7.0):
    """Runder Stab zwischen zwei Kugeln."""
    n = (222, 50, 50)
    P = np.stack(np.meshgrid(*[h * (np.arange(k) - (k - 1) / 2) for k in n], indexing="ij"), -1)
    x = np.clip(P[..., 0], -43, 43)
    stab = np.sqrt((P[..., 0] - x)**2 + P[..., 1]**2 + P[..., 2]**2) - duenn
    return kern.abstand(np.minimum(stab, np.minimum(*[np.linalg.norm(P - [m, 0, 0], axis=-1) - dick for m in (-43, 43)])).astype(np.float32), h), h


def test_dickensprung_wird_abgeflacht():
    g, h = knochen()
    sprung = lambda g: float((2 * F.dickensprung(g, h, 1.5)[2] / np.maximum(F.dickensprung(g, h, 1.5)[1], 0.5 * h)).max())  # noqa: E731
    assert sprung(g) > 3.5                                      # 3 mm neben 14 mm
    neu = g
    for _ in range(4):
        neu = kern.abstand(F.abflachen(neu, neu, h, 1.5), h)
    assert sprung(neu) < 2.05
    dicke = [-neu[i].min() for i in np.linspace(44, 110, 7).astype(int)]
    assert np.diff(dicke).max() < 0.1 and dicke[0] > dicke[-1] + 0.3      # läuft gleichmäßig aus
    glatt, h = knochen(duenn=4.0)
    assert np.array_equal(F.abflachen(glatt, glatt, h, 1.5), glatt)      # 1 : 1,75 darf bleiben, da wird nichts angefasst


def test_bohrungen_im_feinguss(tmp_path):
    """Weit genug und nicht zu tief: gegossen. Prüfung und Gussform müssen dasselbe annehmen."""
    A = aufgabe(tmp_path)
    V, zugabe = A.verfahren, gussform.zugabe("feinguss", "gjs", 160)[0]
    assert V.bohrung(5, 20) == pytest.approx(5 - zugabe) and V.bohrung(5, 32) is None      # 7,8 mm weit: bis 31,2 mm tief
    assert V.bohrung(3, 5) is None and V.bohrung(20, 40) == pytest.approx(20 - zugabe)
    S = aufgabe(tmp_path, "sandguss").verfahren
    assert S.bohrung(5, 20) is None and S.bohrung(20, 40)


def test_flanken_stehen_senkrecht_auf_der_bohrung(tmp_path):
    """Glätten lässt den Werkstoff neben den Fenstern flach auslaufen. Nach dem Ausdrehen bliebe eine Schneide."""
    A = aufgabe(tmp_path)
    a = A.anschluesse[0]
    h, n = 0.5, (120, 120, 100)
    X = nd.Gitter(a.p - np.array(n) * h / 2, h, n)
    g = np.array(a.material(X), np.float32)
    P = X.punkte(np.ones(n, bool))
    s, t, z = a.koord(P)
    r, w = np.hypot(s, t).reshape(n), np.arctan2(t, s).reshape(n)
    keil = np.maximum(np.maximum(r - a.R - 0.8, np.abs(z.reshape(n)) - a.L / 2 + 1), a.R - 2 - r).astype(np.float32)      # eine Haut über allen Fenstern
    neu = umlage.flanken(A, kern.abstand(np.minimum(g, keil), h), X.o, h)
    schale = lambda f, lo, hi: float(((f < 0) & (r > lo) & (r < hi)).sum())  # noqa: E731
    assert schale(np.minimum(g, keil), a.R, a.R + 0.7) > 1.3 * schale(g, a.R, a.R + 0.7)
    assert schale(neu, a.R, a.R + 0.7) < 1.03 * schale(g, a.R, a.R + 0.7)      # die Haut ist weg
    dicht = (g < -0.7) & (r > a.R)
    assert (neu[dicht] < 0).all() and np.isfinite(w).all()      # der Ring selbst bleibt
    andere = aufgabe(tmp_path, "sandguss")
    assert umlage.flanken(andere, g, X.o, h) is g               # ohne Fenster passiert nichts


def test_schneide_laesst_sich_trotzdem_vernetzen(monkeypatch):
    """Scheitert das Netz an einer Kante, wird sie im Rechennetz gebrochen, statt dass der Nachweis nach einer Stunde Rechnung ausfällt."""
    from types import SimpleNamespace

    from myzel import nachweis
    h, n = 0.5, (60, 60, 60)
    P = (np.stack(np.meshgrid(*[np.arange(k) for k in n], indexing="ij"), -1) - 29.5) * h
    keil = kern.abstand(np.maximum.reduce([np.abs(P[..., 0]) - 10, np.abs(P[..., 1]) - 10, 0.98 * np.abs(P[..., 2]) - 0.2 * (P[..., 0] + 10)]).astype(np.float32), h)
    versucht, echt = [], nachweis._volumennetz

    def zaehle(m, h, auf, **kw):
        versucht.append(kw["stumpf"])
        if not kw["stumpf"]:
            raise RuntimeError("Oberflächennetz durchdringt sich")
        return echt(m, h, auf, **kw)
    monkeypatch.setattr(nachweis, "_volumennetz", zaehle)
    X, E, _, vol, _ = nachweis.volumennetz((keil, np.full(3, -29.5 * h), h), 3.0, SimpleNamespace(anschluesse=[]), melde=lambda s: None)
    assert versucht[-1] == 0.4 and len(versucht) == 5
    assert vol.sum() == pytest.approx(float(np.clip(0.5 - keil / h, 0, 1).sum()) * h**3, rel=0.05)


@pytest.mark.parametrize("verfahren", ["feinguss", "lpbf"])
def test_uebergaenge_nur_im_guss(tmp_path, verfahren):
    A = aufgabe(tmp_path, verfahren)
    h, n = 0.8, (90, 60, 50)
    P = (np.stack(np.meshgrid(*[np.arange(k) for k in n], indexing="ij"), -1) - (np.array(n) - 1) / 2) * h + [10, 0, 0]
    stab = np.maximum(np.hypot(P[..., 1], P[..., 2]) - 2, np.abs(P[..., 0] - 10) - 25)
    g = kern.abstand(np.minimum(stab, np.linalg.norm(P - [22, 0, 0], axis=-1) - 9).astype(np.float32), h)
    weit = np.full(n, -50, np.float32)
    o = np.array([10, 0, 0]) - (np.array(n) - 1) / 2 * h
    neu = umlage.uebergaenge(A, (g, weit, weit, o, h))
    if verfahren == "lpbf":
        assert np.abs(neu - g)[np.abs(g) < 1].max() < 0.1
        return
    sprung = lambda f: (lambda _, r, soll: float((2 * soll / r).max()))(*F.dickensprung(f, h, 5.0))  # noqa: E731
    assert sprung(g) > 2.5 and sprung(neu) < 2.1
    assert (neu[(g < -0.3)] < 0).all()                          # es kommt nur etwas dazu
