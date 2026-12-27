# Urheber: Tristan Glas, © 2026
"""Formzwang und Prüfungen der Fertigungsverfahren an Körpern, deren Antwort feststeht."""
import json

import numpy as np
import pytest
import trimesh
from scipy import ndimage

from myzel import fertigung as F
from myzel import kern

h = 1.0
Z = np.stack(np.meshgrid(*[np.arange(n) - (n - 1) / 2 for n in (61, 51, 41)], indexing="ij"), -1).astype(np.float32)


def quader(mitte, halb):
    d = np.abs(Z - np.asarray(mitte, np.float32)) - np.asarray(halb, np.float32)
    return np.linalg.norm(np.maximum(d, 0), axis=-1) + np.minimum(d.max(-1), 0)


def kugel(mitte, r):
    return np.linalg.norm(Z - np.asarray(mitte, np.float32), axis=-1) - r


def verfahren(name, gruppe="gjs", achse=2, **k):
    v = F.lies(dict(verfahren=name, zug="xyz"[achse], **k), dict(gruppe=gruppe), 1.0, trimesh.creation.box((60, 50, 40)).triangles)
    return v._richten(np.eye(3))


def luecken(g, achse):
    """Zellen, die zwischen Material und Material liegen."""
    a = np.moveaxis(g < 0, achse, 0)
    return int((~a & np.logical_or.accumulate(a) & np.logical_or.accumulate(a[::-1])[::-1]).sum())


C_PROFIL = np.minimum(quader((-20, 0, 0), (4, 15, 14)), np.minimum(quader((0, 0, 11), (20, 15, 3)), quader((0, 0, -11), (20, 15, 3))))


def test_hinterschnitt_wird_gefuellt():
    """Ein liegendes C hat längs z eine Lücke, längs y keine."""
    raum = quader((0, 0, 0), (28, 23, 18))
    v = verfahren("sandguss")
    assert luecken(C_PROFIL, 2) > 5000
    g = v.formen(C_PROFIL, h, raum)
    assert luecken(g, 2) == 0 and (g < 0).sum() > 1.5 * (C_PROFIL < 0).sum()
    y = verfahren("sandguss", achse=1, schraege=0.0, radius=3.0, oeffnung=2.0).formen(C_PROFIL, h, raum)
    assert abs((y < 0).sum() / (C_PROFIL < 0).sum() - 1) < 0.015                # nur die beiden Innenecken bekommen ihre Kehle


def test_gusskehlen():
    """Ein stehendes L: Die Innenecke bekommt den Radius, Außenecken und Wände bleiben, und es entsteht kein Hinterschnitt."""
    l = np.minimum(quader((-14, 0, 0), (5, 18, 12)), quader((0, -13, 0), (19, 5, 12)))
    r = 6.0
    g = F.kehlen(l, h, 2, r, 80)
    neu = (g < 0) & (l >= 0)
    soll, ist = (1 - np.pi / 4) * r * r * 24, neu.sum() * h**3
    assert 0.6 * soll < ist < 1.5 * soll, (soll, ist)
    x, y, z = np.moveaxis(Z, -1, 0)
    assert np.abs(x[neu] + 9).max() < 1.6 * r and np.abs(y[neu] + 8).max() < 1.6 * r and np.abs(z[neu]).max() <= 12 + h
    assert (g <= l).all() and luecken(g, 2) == 0


def test_formschraege_nach_aussen_und_innen():
    k = quader((0, 0, 0), (15, 12, 14))
    t = np.tan(np.radians(5))
    aussen = verfahren("sandguss", schraege=5.0).formen(k, h, quader((0, 0, 0), (28, 23, 18)))
    innen = verfahren("sandguss", schraege=5.0).formen(k, h, k)
    for g, soll in ((aussen, 15 + 14 * t), (innen, 15 - 14 * t)):
        breite = lambda i: float(np.interp(0, g[30:50, 25, i], np.arange(20)))  # noqa: E731
        mitte, rand = breite(20), breite(8)
        assert mitte - rand == pytest.approx(12 * t, abs=0.25) and abs((mitte if soll > 15 else breite(7)) - soll) < 0.4
    assert not ((innen < -0.3) & (k > 0.3)).any()               # nie über den Bauraum hinaus


def test_schraege_laesst_duenne_waende_stehen():
    """Eine 5 mm dicke Wand an der Bauraumgrenze darf durch die Schräge nach innen nicht verschwinden, nur dünner werden."""
    w = quader((0, 0, 0), (25, 2.5, 18))
    g = verfahren("sandguss", schraege=3.0).formen(w, h, w)
    assert ((g < 0).any((1, 2))).sum() > 45 and (g < 0).sum() > 0.5 * (w < 0).sum()


def test_rundum_erreichbar():
    """Ein Tunnel ist für fünf Achsen offen, eine Kammer mit engem, abgewinkeltem Zugang nicht."""
    block = quader((0, 0, 0), (22, 18, 15))
    tunnel = np.maximum(block, -(np.linalg.norm(Z[..., 1:], axis=-1) - 6))
    assert ((F.zugaenglich(tunnel) < 0) ^ (tunnel < 0)).sum() == 0
    kammer = np.maximum(block, -kugel((0, 0, 0), 9))
    assert (F.zugaenglich(kammer) < 0).sum() == (block < 0).sum() == (F.hohlraeume_zu(kern.abstand(kammer, h), h) < 0).sum()


def test_ableitung_des_dichtefilters():
    rng = np.random.default_rng(1)
    x, d = rng.random((9, 8, 7)).astype(np.float32), rng.random((9, 8, 7))
    fest = rng.random(x.shape) < 0.1
    for v in (verfahren("sandguss"), verfahren("fraesen5", "al")):
        y, zurueck = v.dichte(x, fest)
        assert (y >= x).all()
        s = rng.standard_normal(x.shape) * ~fest
        e = 1e-4
        gerade = ((v.dichte(x + e * s, fest)[0].astype(float) - v.dichte(x - e * s, fest)[0]) * d).sum() / 2 / e
        assert gerade == pytest.approx((zurueck(d) * s).sum(), rel=0.02)


def test_waermeknoten():
    """Zwei Kugeln an dünnem Steg brauchen zwei Speiser, an dickem Steg reicht einer."""
    a, b = kugel((-18, 0, 0), 9), kugel((18, 0, 0), 7)
    duenn = F.waermeknoten(kern.abstand(np.minimum(np.minimum(a, b), quader((0, 0, 0), (18, 3, 3))), h), h, 2.5)
    dick = F.waermeknoten(kern.abstand(np.minimum(np.minimum(a, b), quader((0, 0, 0), (18, 7, 7))), h), h, 2.5)
    assert [round(k["r"]) for k in duenn] == [9, 7] and 2 < duenn[1]["hals"] < 4 and len(dick) == 1
    assert np.allclose(duenn[0]["i"], (12, 25, 20), atol=1.5)


def test_kleinste_wand():
    k = np.minimum(quader((-15, 0, 0), (12, 20, 15)), quader((8, 0, 0), (14, 20, 2.0)))
    d, wo = F.kleinste_wand(kern.abstand(k, h), h, 8.0)
    assert 3.4 <= d <= 5.2 and Z[tuple(wo)][0] > -5
    assert F.kleinste_wand(kern.abstand(quader((0, 0, 0), (20, 15, 10)), h), h, 8.0)[0] == np.inf


def test_pulver_braucht_ein_loch():
    schale = np.maximum(quader((0, 0, 0), (20, 16, 14)), -quader((0, 0, 0), (15, 11, 9)))
    zu, _ = F.eingeschlossen(kern.abstand(schale, h), h, 1.75)
    offen, _ = F.eingeschlossen(kern.abstand(np.maximum(schale, -(np.linalg.norm(Z[..., :2], axis=-1) - 5)), h), h, 1.75)
    assert zu == pytest.approx(30 * 22 * 18, rel=0.25) and offen == 0


def test_taschentiefe():
    block = quader((0, 0, 0), (25, 20, 15))
    tasche = np.maximum(block, -quader((0, 0, 8), (10, 3, 18)))  # 25 tief, 6 breit
    t, wo = F.taschen(tasche, h, 2)
    assert t == pytest.approx(25 / 6, rel=0.25) and F.taschen(block, h, 2)[0] == 0


def test_baulage_legt_die_platte_hin():
    """Pilz: am wenigsten Überhang, wenn er auf dem Hut steht."""
    pilz = trimesh.util.concatenate([trimesh.creation.box((60, 60, 5), trimesh.transformations.translation_matrix((0, 0, 42.5))), trimesh.creation.box((12, 12, 40), trimesh.transformations.translation_matrix((0, 0, 20)))])
    l = F.baulage(pilz, 45.0)
    assert np.allclose(l["richtung"], (0, 0, -1)) and l["flaeche"] < 145       # 12 x 12 liegen am Hut an
    assert F.baulage(trimesh.creation.box((80, 40, 10)), 45.0)["hoehe"] == pytest.approx(10)


def test_teilung_eben_und_gekroepft():
    gerade, eben = F.teilung(quader((0, 0, 0), (20, 15, 10)), h, 2)
    assert eben and np.ptp(gerade) == 0
    stufe = np.minimum(quader((-14, 0, -11), (15, 15, 4)), quader((14, 0, 11), (15, 15, 4)))
    zp, eben = F.teilung(stufe, h, 2)
    assert not eben and zp[8, 25] < 15 and zp[52, 25] > 25


@pytest.mark.parametrize("name", list(F.VERFAHREN))
def test_kennwerte_je_verfahren(name):
    v = F.VERFAHREN[name]
    for g in v.get("gruppen", ("stahl", "al", "gjs", "pa12", None)):
        a = verfahren(name, g)
        assert name == "frei" or 0.4 <= a.wand <= 20 and 0.5 <= a.radius <= 30 and 0 <= a.schraege <= 10 and v["quelle"]
    eigen = verfahren(name, "al", wand=7.5, schraege=1.0, radius=4.0)
    assert (eigen.wand, eigen.schraege, eigen.radius) == (7.5, 1.0, 4.0)


def test_alte_aufgaben_bleiben_frei(tmp_path):
    from myzel.aufgabe import Aufgabe
    trimesh.creation.box((60, 40, 20)).export(tmp_path / "b.stl")
    d = dict(name="t", bauraum="b.stl", werkstoff=dict(E=70000, nu=0.33, rho=2.7e-6, sigma_zul=100), lasten=[dict(name="F", punkt=[25, 0, 0], kraft=[0, 0, 100], an=["B"])],
             anschluesse=[dict(name="A", typ="lager", mitte=[-20, 0, 0], achse=[0, 0, 1], radius=5, laenge=20, wand=3), dict(name="B", typ="last", mitte=[20, 0, 0], achse=[0, 0, 1], radius=5, laenge=20, wand=3)])
    (tmp_path / "a.json").write_text(json.dumps(d))
    A = Aufgabe(tmp_path / "a.json", 3.0)
    assert A.verfahren.frei and A.ermuedung is None and A.knicken == 0 and A.verfahren.dicke(2.4) == 2.4
    g = np.zeros(3)
    assert A.verfahren.formen(g, 1, None) is g and A.verfahren.dichte(g, None)[0] is g


def test_formschraege_wird_am_netz_erkannt():
    """Kegelstumpf mit 3 Grad hält 2 Grad ein, ein gerader Zylinder nicht. Die Naht in der Mitte zählt nicht mit."""
    import trimesh
    from types import SimpleNamespace as N
    def rad(unten, mitte, oben):  # noqa: E306
        return trimesh.creation.revolve(np.array([[0, -10], [unten, -10], [mitte, -1], [mitte, 1], [oben, 10], [0, 10]], float), sections=96)
    naht, o = np.zeros((60, 60)), np.array([-30.0, -30, -30])
    teil = N(anschluesse=[], m=1.0)
    d = 9 * np.tan(np.radians(3))
    for achse in range(3):
        dreh = np.roll(np.eye(3), achse - 2, 1).T
        schraeg, gerade = rad(15 - d, 15, 15 - d), rad(15, 15, 15)
        for k in (schraeg, gerade):
            k.vertices = k.vertices @ dreh.T
        assert F._steil(teil, schraeg, achse, 2.0, naht, o, 1.0) < 0.02 and F._steil(teil, gerade, achse, 2.0, naht, o, 1.0) > 0.4


@pytest.mark.parametrize("name", list(F.VERFAHREN))
def test_pruefbericht_je_verfahren(name, tmp_path):
    """Der Bericht über das fertige Teil muss für jedes Verfahren durchlaufen, mit üblichem und mit unüblichem Werkstoff."""
    from myzel.aufgabe import Aufgabe
    netz = trimesh.creation.box((60, 40, 20))
    netz.export(tmp_path / "b.stl")
    lager = dict(name="A", typ="lager", mitte=[-20, 0, 0], achse=[0, 0, 1], radius=5, laenge=20, wand=3)
    berichte = []
    for ueblich in (name, "anderes"):
        d = dict(name="t", bauraum="b.stl", werkstoff=dict(name="Probe", gruppe="al", verfahren=[ueblich], E=70000, nu=0.33, rho=2.7e-6, Rp=200, Rm=300, sigma_zul=100), fertigung=dict(verfahren=name, zug="z"),
                 lasten=[dict(name="F", punkt=[25, 0, 0], kraft=[0, 0, 100], an=["B"])], anschluesse=[lager, {**lager, "name": "B", "typ": "last", "mitte": [20, 0, 0]}, {**lager, "name": "Q", "typ": "frei", "mitte": [0, 0, 0], "achse": [0, 1, 0], "radius": 3, "laenge": 40}])
        (tmp_path / "a.json").write_text(json.dumps(d))
        A = Aufgabe(tmp_path / "a.json", 1.5)
        o = A.g0
        q = np.abs(A.punkte()) - np.array([28, 18, 8])
        feld = (np.linalg.norm(np.maximum(q, 0), axis=-1) + np.minimum(q.max(-1), 0)).astype(np.float32)
        berichte.append(A.verfahren.pruefe(A, feld, o, 1.5, feld, netz))
    if name == "frei":
        assert berichte == [None, None]
        return
    erster, zweiter = berichte
    for b in berichte:
        assert b["verfahren"] == name and len(b["punkte"]) >= 2 and all(p["titel"] and isinstance(p["wert"], str) for p in b["punkte"])
        json.dumps(b)
        assert all(p["gut"] is None or type(p["gut"]) is bool for p in b["punkte"])      # Bericht und Oberfläche fragen nach dem echten False
    assert not any(p["titel"] == "Werkstoff" for p in erster["punkte"])
    assert [p["gut"] for p in zweiter["punkte"] if p["titel"] == "Werkstoff"] == [False] and not zweiter["bestanden"]


def test_querschnittssprung_steht_als_offen_im_bericht(tmp_path):
    """Dicke Kugel an dünnem Hals: Die Prüfung muss mit dem echten False scheitern, sonst melden Bericht und App „erfüllt“."""
    from myzel.aufgabe import Aufgabe
    netz = trimesh.creation.box((60, 40, 30))
    netz.export(tmp_path / "b.stl")
    lager = dict(name="A", typ="lager", mitte=[-26, 0, 0], achse=[0, 0, 1], radius=1, laenge=30, wand=2)
    d = dict(name="t", bauraum="b.stl", werkstoff=dict(name="Probe", gruppe="gjs", E=169000, nu=0.275, rho=7.1e-6, Rp=310, Rm=450, sigma_zul=233), fertigung=dict(verfahren="feinguss"),
             lasten=[dict(name="F", punkt=[26, 0, 0], kraft=[0, 0, 100], an=["B"])], anschluesse=[lager, {**lager, "name": "B", "typ": "last", "mitte": [26, 0, 0]}])
    (tmp_path / "a.json").write_text(json.dumps(d))
    A = Aufgabe(tmp_path / "a.json", 1.0)
    P = A.punkte()
    kugeln = np.minimum(*[np.linalg.norm(P - np.array([x, 0, 0]), axis=-1) - 12 for x in (-15, 15)])
    feld = np.minimum(kugeln, np.maximum(np.hypot(P[..., 1], P[..., 2]) - 2.5, np.abs(P[..., 0]) - 15)).astype(np.float32)
    b = A.verfahren.pruefe(A, feld, A.g0, 1.0, feld, netz)
    sprung = next(p for p in b["punkte"] if p["titel"] == "Querschnittssprung")
    assert sprung["gut"] is False and b["bestanden"] is False


def test_fraesform_hat_senkrechte_waende_und_ebene_boeden():
    """Aus schrägen Wänden und einem buckligen Boden wird eine Tasche, wie sie ein Schaftfräser schneidet. Wiederholt ändert sich nichts mehr."""
    block, x, y, z = quader((0, 0, 0), (26, 22, 18)), *np.moveaxis(Z, -1, 0)
    v = verfahren("fraesen3", "al")
    assert v.wand == pytest.approx(4.0) and v.radius == pytest.approx(20 / 3)       # zehnmal so hoch wie dick, ein Drittel der Taschentiefe
    schraeg = np.maximum(block, -np.maximum(np.maximum(np.abs(x) - 10 - 0.3 * z, np.abs(y) - 10 - 0.3 * z), 2 + 0.05 * x - z) * 0.9)
    loch = np.maximum(schraeg, -(np.hypot(x + 21, y) - 3)).astype(np.float32)       # enger als der Fräser: bleibt voll
    g = v.formen(loch, h, block)
    m = g < 0
    assert m[int(30 - 21), 25, 20] and (block < 0)[m].all() and luecken(g, 2) == 0
    lage = v._stufen(41, h, block < 0, block)[0]
    for s in np.unique(lage):                                   # je Stufe derselbe Umriss
        t = np.nonzero((lage == s) & (block < 0).any((0, 1)))[0]
        assert (m[:, :, t] == m[:, :, t[:1]]).all()
    oben = m[:, :, 36]
    assert 300 < (~oben & (block < 0)[:, :, 36]).sum() < 1400
    frei = np.pad(~oben, 12, constant_values=True)
    kreis = np.hypot(*np.mgrid[-5:6, -5:6]) <= 5                # der Fräser kommt in jede Ecke
    assert (frei & ~ndimage.binary_opening(frei, kreis))[12:-12, 12:-12].sum() < 0.01 * (~oben).sum()
    zwei = v.formen(g, h, block) < 0
    assert (zwei ^ m).sum() < 0.01 * m.sum() and ((v.formen(v.formen(g, h, block), h, block) < 0) ^ zwei).sum() < 0.002 * m.sum()


def test_ableitung_mit_hoehenstufen():
    rng = np.random.default_rng(2)
    x, d = rng.random((9, 8, 12)).astype(np.float32), rng.random((9, 8, 12))
    fest, v = rng.random(x.shape) < 0.1, verfahren("fraesen3", "al")
    innen = np.ones(x.shape, bool)
    y, zurueck = v.dichte(x, fest, innen, 2.0)
    assert (y >= x).all()
    s, e = rng.standard_normal(x.shape) * ~fest, 1e-4
    gerade = ((v.dichte(x + e * s, fest, innen, 2.0)[0].astype(float) - v.dichte(x - e * s, fest, innen, 2.0)[0]) * d).sum() / 2 / e
    assert gerade == pytest.approx((zurueck(d) * s).sum(), rel=0.02)


def test_sandballen_brauchen_platz():
    """Enge Löcher und Schlitze gießt man nicht: Sie werden voll. Weite bleiben, auch mit ihren Ecken, tiefe Taschen müssen breiter sein als flache."""
    n = (100, 100, 40)
    X = [q * 2.0 for q in np.indices(n)]
    platte = np.maximum(np.maximum(abs(X[0] - 100) - 90, abs(X[1] - 100) - 90), abs(X[2] - 40) - 12)

    def rest(x, y, a, b, dick=12.0):
        g = np.maximum(np.maximum(platte + 12 - dick, np.maximum(abs(X[0] - 100) - 90, abs(X[1] - 100) - 90)), -np.maximum(abs(X[0] - x) - a, abs(X[1] - y) - b)).astype(np.float32)
        q = F.sandballen(g, 2.0, 2, np.full(n[:2], 20.0), 18.0, (1.0, 1.5))
        assert (q <= g + 1e-6).all() and ((F.sandballen(q, 2.0, 2, np.full(n[:2], 20.0), 18.0, (1.0, 1.5)) < 0) ^ (q < 0)).sum() < 30
        offen = (g[:, :, 20] >= 0) & (np.maximum(abs(X[0] - 100) - 90, abs(X[1] - 100) - 90)[:, :, 20] < 0)
        return float((q[:, :, 20] >= 0)[offen].mean())
    assert rest(100, 100, 7, 7) == 0 and rest(100, 100, 40, 7) == 0
    assert rest(100, 100, 12, 12) > 0.95 and rest(100, 100, 40, 30) > 0.98
    assert rest(100, 100, 12, 12, dick=36.0) < 0.05 and rest(100, 100, 40, 30, dick=36.0) > 0.95


def test_enge_luecken_im_dichtefeld():
    """Die Dichte schließt enge Lücken, und die Ableitung findet zurück zu der Zelle, von der der Wert stammt."""
    x = np.random.default_rng(1).random((14, 12, 6))
    y, k = F._enges_zu(x, np.arange(x.size).reshape(x.shape), 2, 2.5)
    assert (y >= x).all() and np.array_equal(x.ravel()[k], y)
    x = np.ones((30, 30, 4))
    x[10:13, 5:25] = 0
    x[17:27, 5:25] = 0
    y = F._enges_zu(x, np.arange(x.size).reshape(x.shape), 2, 2.5)[0]
    assert (y[10:13] == 1).all() and (y[19:25, 8:22] == 0).all()


def test_wand_neben_gebohrtem_loch_zaehlt_nicht_als_gusswand(tmp_path):
    """Kleine Löcher werden voll gegossen und danach gebohrt: Der dünne Ring darum ist in der Form noch massiv. Mitgegossene große Löcher zählen."""
    from myzel.aufgabe import Aufgabe
    netz = trimesh.creation.box((80, 60, 24))
    netz.export(tmp_path / "b.stl")
    def wand(radius):  # noqa: E306
        lager = dict(name="A", typ="lager", mitte=[-20, 0, 0], achse=[0, 0, 1], radius=radius, laenge=24, wand=3)
        d = dict(name="t", bauraum="b.stl", werkstoff=dict(name="Probe", gruppe="gjs", E=169000, nu=0.275, rho=7.1e-6, Rp=310, Rm=450, sigma_zul=233), fertigung=dict(verfahren="sandguss", zug="z", wand=6),
                 lasten=[dict(name="F", punkt=[25, 0, 0], kraft=[0, 0, 100], an=["B"])], anschluesse=[lager, dict(name="B", typ="last", mitte=[28, 0, 0], achse=[0, 0, 1], radius=3, laenge=24, wand=3)])
        (tmp_path / "a.json").write_text(json.dumps(d))
        A = Aufgabe(tmp_path / "a.json", 1.0)
        P = A.punkte()
        ring = np.maximum(np.hypot(P[..., 0] + 20, P[..., 1]) - radius - 4, np.abs(P[..., 2]) - 12)
        balken = np.maximum(np.abs(P - np.array([5, 0, 0])) - np.array([28 if radius < 9 else 20, 8, 12]), -99).max(-1)
        feld = kern.abstand(np.minimum(ring, balken).astype(np.float32), 1.0)
        return next(p for p in A.verfahren.pruefe(A, feld, A.g0, 1.0, feld, netz)["punkte"] if p["titel"] == "Kleinste Wand")
    assert wand(5)["gut"], "Bohrung ⌀ 10 wird gebohrt"
    assert not wand(11)["gut"], "Loch ⌀ 22 wird gegossen, der 4-mm-Ring ist zu dünn"


def test_geglaettetes_feld_misst_die_wand_nicht_zu_duenn(tmp_path):
    """Vor dem CAD läuft ein Rauschfilter über das Feld. In der Wandmitte stehen danach keine Abstände mehr, und eine gute Wand galt als zu dünn."""
    from myzel import flaeche
    from myzel.aufgabe import Aufgabe
    netz = trimesh.creation.box((80, 60, 24))
    netz.export(tmp_path / "b.stl")
    naben = [dict(name=n, typ=t, mitte=[x, 0, 0], achse=[0, 0, 1], radius=3, laenge=24, wand=6) for n, t, x in (("A", "lager", -28), ("B", "last", 28))]
    d = dict(name="t", bauraum="b.stl", werkstoff=dict(name="Probe", gruppe="gjs", E=169000, nu=0.275, rho=7.1e-6, Rp=310, Rm=450, sigma_zul=233),
             fertigung=dict(verfahren="sandguss", zug="z", wand=6), lasten=[dict(name="F", punkt=[25, 0, 0], kraft=[0, 0, 100], an=["B"])], anschluesse=naben)
    (tmp_path / "a.json").write_text(json.dumps(d))
    h = 0.8
    A = Aufgabe(tmp_path / "a.json", h)
    P = A.punkte()

    def wand(dick):
        feld = np.max([np.abs(P[..., 0]) - 28, np.abs(P[..., 1]) - dick / 2, np.abs(P[..., 2]) - 10], 0)
        for x in (-28, 28):
            feld = np.minimum(feld, np.maximum(np.hypot(P[..., 0] - x, P[..., 1]) - 9, np.abs(P[..., 2]) - 12))
        feld = flaeche.bohrfeld(kern.abstand(feld.astype(np.float32), h), h)
        return next(p for p in A.verfahren.pruefe(A, feld, A.g0, h, feld, netz)["punkte"] if p["titel"] == "Kleinste Wand")
    soll = A.verfahren.wand
    assert wand(1.06 * soll)["gut"]
    assert not wand(0.8 * soll)["gut"], "eine wirklich dünne Wand fällt weiter auf"
