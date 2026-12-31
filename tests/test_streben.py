# Urheber: Tristan Glas, © 2026
"""Weniger und gerade Streben, zusammengefasste Flächen in der STEP-Datei, Vorschlag für kürzere Lagerringe."""
import json
from types import SimpleNamespace

import numpy as np
import pytest
import trimesh

from myzel import ablauf, flaeche, haut, kern, lastweg
from myzel.aufgabe import Aufgabe
from myzel.kern import nd


def gitter(o, h, n):
    return np.stack(np.meshgrid(*[o[i] + h * np.arange(n[i]) for i in range(3)], indexing="ij"), -1)


def balken(X, a, b, r):
    a, b = np.asarray(a, float), np.asarray(b, float)
    t = np.clip(((X - a) @ (b - a)) / ((b - a) @ (b - a)), 0, 1)
    return np.linalg.norm(X - a - t[..., None] * (b - a), axis=-1) - r


@pytest.mark.parametrize("breit, tief", [(4.5, 4.5), (9.0, 4.0)])
def test_wellige_strebe_wird_gerade_und_bleibt_so_dick(breit, tief):
    h, o, n = 0.8, np.array([-60.0, -22, -16]), (150, 56, 40)
    X = gitter(o, h, n)
    y, z = X[..., 1] - 2 * np.sin(2 * np.pi * X[..., 0] / 40), X[..., 2]
    strebe = np.hypot(np.maximum(np.abs(z) - (breit - tief), 0), y) - tief
    kloetze = np.max([np.abs(np.abs(X[..., 0]) - 48) - 8, np.abs(X[..., 1]) - 12, np.abs(z) - 12], 0)
    f = kern.abstand(np.minimum(strebe, kloetze).astype(np.float32), h)

    def mass(g):
        s = (g < 0) & (np.abs(X[..., 0]) < 30)
        achse = [X[i, :, :, 1][s[i]].mean() for i in range(n[0]) if s[i].any()]
        return np.ptp(achse) / 2, s.sum()
    v, weg = haut.begradigen(f, o, h, duenn=5.8)
    (welle0, inhalt0), (welle, inhalt) = mass(f), mass(v)
    assert weg > 0.3 and welle < 0.6 * welle0 and inhalt > 0.95 * inhalt0
    assert flaeche.euler(flaeche.dreiecke(v, o, h)[1]) == flaeche.euler(flaeche.dreiecke(f, o, h)[1])
    fest = np.full(f.shape, -1.0, np.float32)                   # Pflichtmaterial rührt sich nicht
    assert np.abs(haut.begradigen(f, o, h, duenn=5.8, fest=fest)[0] - f)[np.abs(f) < 3].max() < 0.3


@pytest.fixture(scope="module")
def rahmen(tmp_path_factory):
    """Zwei kräftige Gurte tragen den Zug allein, dazwischen steht ein dünner Pfosten ohne Aufgabe."""
    t = tmp_path_factory.mktemp("rahmen")
    trimesh.creation.box((100, 60, 16)).export(t / "raum.stl")
    d = dict(bauraum="raum.stl", werkstoff=dict(name="Stahl", E=210000, nu=0.3, rho=7.85e-6, sigma_zul=200), anschluesse=[
        dict(name="Wand", typ="lager", form="flaeche", mitte=[-50, 0, 0], achse=[-1, 0, 0], radius=None, wand=6),
        dict(name="Stirn", typ="last", form="flaeche", mitte=[50, 0, 0], achse=[1, 0, 0], radius=None, wand=6)],
        lasten=[dict(name="Zug", punkt=[50, 0, 0], kraft=[20000, 0, 0], moment=[0, 0, 0], an=["Stirn"], kopplung="verteilt")])
    (t / "a.json").write_text(json.dumps(d))
    B = Aufgabe(t / "a.json", 1.2)
    haut.vorbereiten(B)
    h = 1.0
    o, n = B.g0 + B.h / 2, tuple(int(v * B.h) for v in B.n)
    X = gitter(o, h, n)
    G = nd.Gitter(o, h, n)
    bau, loch = lastweg.bauraum(B, G), np.full(n, 99, np.float32)
    voll = np.min([balken(X, (-50, s * 22, 0), (50, s * 22, 0), 6.0) for s in (-1, 1)] + [np.abs(np.abs(X[..., 0]) - 47) - 3.5], 0)
    pfosten = balken(X, (0, -22, 0), (0, 22, 0), 2.4)
    f = lambda g: kern.abstand(np.maximum(g, bau).astype(np.float32), h)  # noqa: E731
    return B, (f(np.minimum(voll, pfosten)), loch, bau, o, h), X


def test_ueberfluessige_strebe_faellt_weg(rahmen):
    B, z, X = rahmen
    kg = lambda g: np.clip(0.5 - g / z[4], 0, 1).sum() * z[4]**3 * B.werkstoff["rho"]  # noqa: E731
    texte = []
    _, neu, masse = lastweg.ausduennen(B, z, kg(z[0]), 195.0, runden=6, melde=texte.append)
    mitte = (np.abs(X[..., 0]) < 5) & (np.abs(X[..., 1]) < 12)
    assert (z[0] < 0)[mitte].any() and not (neu[0] < 0)[mitte].any(), texte
    assert masse < kg(z[0]) and (neu[0] < 0)[(np.abs(X[..., 1] - 22) < 2) & (np.abs(X[..., 2]) < 2) & (np.abs(X[..., 0]) < 40)].all()


def test_tragende_streben_bleiben(rahmen):
    """Auch wenn alles schwach ausgelastet wäre: Ohne einen Gurt hängt die Last schief, das wird nicht leichter."""
    B, z, X = rahmen
    dick = lastweg.schwache_streben(z[0], z[4], np.full(z[0].shape, 10.0), np.abs(X[..., 0]) < 40, 195.0, 1.25)
    assert len(dick) == 1                                       # nur der Pfosten liegt an der Mindestwand


def test_zusammengefasste_flaechen_sind_dieselbe_form(tmp_path):
    """Aus vier Patches wird eine Fläche: gültiger Körper, gleiches Volumen, viel kleinere Datei, und sie liest sich wieder ein."""
    from OCP.STEPControl import STEPControl_Reader
    h, o, n = 1.0, np.array([-30.0, -20, -16]), (60, 40, 32)
    X = gitter(o, h, n)
    g = kern.abstand(np.minimum(balken(X, (-18, 0, 0), (18, 0, 0), 5), np.minimum(np.linalg.norm(X - [-15, 0, 0], axis=-1) - 10, np.linalg.norm(X - [15, 3, 0], axis=-1) - 9)).astype(np.float32), h)
    B, Q, bericht = flaeche.freiform(*flaeche.dreiecke(g, o, h), flaeche.Feld(g, o, h), 5.0, melde=lambda *_: None)
    V, D = flaeche.gruppen(Q)
    assert 4 * len(V) + 3 * len(D) == len(Q) and len(D) < 0.1 * len(V) and bericht["knick_max"] < 6
    G = flaeche.zusammen(B, V)                                  # auf den Nähten stetig differenzierbar
    assert np.abs(G[:, 3] - (G[:, 2] + G[:, 4]) / 2).max() < 1e-9 and np.abs(G[:, :, 3] - (G[:, :, 2] + G[:, :, 4]) / 2).max() < 1e-9
    K = flaeche.koerper(B, Q)
    p = flaeche.pruefe_koerper(K)
    P, F, _ = flaeche.auswerten(B, 6)
    assert p["gueltig"] and p["flaechen"] == len(V) + 3 * len(D) and p["volumen"] == pytest.approx(flaeche._volumen(P, F), rel=2e-3)
    flaeche.schreibe_step(K, tmp_path / "k.step")
    r = STEPControl_Reader()
    assert int(r.ReadFile(str(tmp_path / "k.step"))) == 1
    r.TransferRoots()
    q = flaeche.pruefe_koerper(r.OneShape())
    assert q["gueltig"] and q["flaechen"] == p["flaechen"] and q["volumen"] == pytest.approx(p["volumen"], rel=1e-5)
    assert (tmp_path / "k.step").stat().st_size < 1000 * len(Q)


def test_verdichten_laesst_texte_stehen():
    t = "HEADER;\nX('a  b');\nENDSEC;\nDATA;\n#5 = CARTESIAN_POINT('',(1.23456789,\n  -0.,2.E+01));\n#7 = CARTESIAN_POINT('',(1.234567891,0.,20.));\n#9 = L('it''s #7; ok',#5,\n  #7,0.5);\nENDSEC;\nEND-ISO-10303-21;\n"
    q = flaeche.verdichten(t)
    assert "X('a  b')" in q and "#1=CARTESIAN_POINT('',(1.23457,0.,20.));" in q and "#2=L('it''s #7; ok',#1,#1,0.5);" in q and q.endswith("END-ISO-10303-21;\n")


def test_ring_kuerzen_wird_nur_kalt_vorgeschlagen():
    """Ein Ring aus Tetraedern: kaum belastet soll er kürzer werden, höchstens um ein Drittel und 18 mm, stark belastet nicht."""
    import tetgen
    m = trimesh.creation.annulus(20, 26, 46)
    X, T = tetgen.TetGen(m.vertices, m.faces).tetrahedralize(order=1, minratio=1.5)[:2]

    class Bohrung(SimpleNamespace):
        def radial(self, X):
            return np.hypot(X[:, 0], X[:, 1]), X[:, 2]
    auf = SimpleNamespace(werkstoff=dict(rho=7.1e-6), anschluesse=[Bohrung(name="VL", typ="lager", flaeche=False, rund=True, wand=6.0, R=20.0, L=46.0, aussparen=False)], verfahren=SimpleNamespace(wand=1.8, zwang=None))
    r, = ablauf.ringe(auf, X, T, np.full(len(X), 20.0), 233.0, 2.0)
    voll = np.pi * (26**2 - 20**2) * 46 * 7.1e-6
    assert r["kurz"] == 30 and r["masse"] == pytest.approx(voll, rel=0.03) and r["spart"] == pytest.approx(r["masse"] * 16 / 46)
    assert 0.2 * voll < r["fenster"] < 0.3 * voll     # bei 6 mm Wand sind Bunde und Stege 12 mm breit
    assert ablauf.ringe(auf, X, T, np.full(len(X), 200.0), 233.0, 2.0) == []
    auf.anschluesse[0].aussparen = True                         # schon ausgespart: nur noch kürzen
    assert ablauf.ringe(auf, X, T, np.full(len(X), 20.0), 233.0, 2.0)[0]["fenster"] == 0
    auf.anschluesse[0].aussparen, auf.verfahren.zwang = False, "zug"      # aus einer geteilten Form kämen die Fenster nur mit Kernen
    assert ablauf.ringe(auf, X, T, np.full(len(X), 20.0), 233.0, 2.0)[0]["fenster"] == 0


def test_leichterer_weg_gewinnt_nur_wenn_er_haelt():
    from myzel import ablauf
    z = (None, np.full((10, 10, 10), 9.0), None, np.zeros(3), 1.0)
    form = lambda n: np.where(np.arange(1000).reshape(10, 10, 10) < n, -1.0, 1.0)  # noqa: E731
    wege = ablauf.glaettungen(((0.4, 10.0),))
    assert wege == [((0.4, 10.0),), ((0.4, 10.0, 2.0),)] and len(ablauf.glaettungen(((0.4, 10.0, 2.0),))) == 1 and len(ablauf.glaettungen(())) == 1
    for erste, zweite, soll in (((500, True), (400, True), 400), ((500, True), (600, True), 500), ((500, True), (400, False), 500), ((500, False), (600, True), 600)):
        verlauf, stand, antworten = [], [0, 1], iter((erste, zweite))

        def los(strak, **_):
            n, haelt = next(antworten)
            verlauf.append(n)
            return form(n), [], haelt
        g, _, haelt = ablauf.leichterer(los, wege, {}, z, 1.0, verlauf, stand, lambda *_: None)
        assert (g < 0).sum() == soll and verlauf == [soll] and haelt and stand == [0, 1]
