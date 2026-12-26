# Urheber: Tristan Glas, © 2026
"""Prüft die Bausteine gegen bekannte Lösungen. Laufzeit unter einer Minute."""
from pathlib import Path

import numpy as np
import pytest

from myzel import haut, kern
from myzel.aufgabe import Aufgabe, kehl_min

DEMO = Path(__file__).parents[1] / "myzel" / "aufgaben" / "kragarm.json"


def gitter(n, h=1.0):
    return np.stack(np.meshgrid(*[h * np.arange(k) for k in n], indexing="ij"), -1).astype(np.float32)


def stab(X, m, r):
    """Strang entlang x."""
    return np.hypot(X[..., 1] - m[1], X[..., 2] - m[2]) - r


def test_abstandsfeld():
    X = gitter((40, 40, 40))
    d = np.linalg.norm(X - 19.5, axis=-1) - 12
    f = kern.abstand((d * (1.5 + np.sin(X[..., 0]))).astype(np.float32), 1.0)      # verzerrtes Feld, gleiche Nullfläche
    nah = np.abs(d) < 5
    assert np.abs(f - d)[nah].max() < 0.35


def test_zugstab():
    """Schneller Löser gegen u = F L / (E A)."""
    n, h, E = (40, 8, 8), 1.0, 1000.0
    L = kern.Loeser(n, h, 0.3)
    L.setze(np.full(n, E, np.float32))
    nk = tuple(k + 1 for k in n)
    nr = np.arange(np.prod(nk)).reshape(nk)
    a = nr[0].ravel()
    k = np.zeros((len(a), 3))
    k[:, 0] = 1e7
    k[nr[0, 4, 4] - a[0], 1:] = 1e7
    k[nr[0, 4, 8] - a[0], 1] = 1e7
    L.federn(a, k)
    w = np.ones((9, 9))
    w[[0, -1]] /= 2
    w[:, [0, -1]] /= 2
    f = np.zeros(nk + (3,), np.float32)
    f[-1, ..., 0] = w * 100 / w.sum()
    u = L.loese(f, tol=1e-6, maxit=2000)
    u = u[0] if isinstance(u, tuple) else u
    u = np.asarray(u).reshape(nk + (3,))
    assert u[-1, ..., 0].mean() - u[0, ..., 0].mean() == pytest.approx(100 * 40 / (E * 64), rel=0.02)


def test_kehle_laesst_flaeche_in_ruhe():
    """Wiederholtes Vereinigen darf ein Auge nicht aufblähen."""
    X = gitter((40, 40, 40))
    f = (np.linalg.norm(X - 19.5, axis=-1) - 12).astype(np.float32)
    g = f
    for _ in range(10):
        g = kern.abstand(kehl_min(g, f, 5.0, 1.0).astype(np.float32), 1.0)
    assert abs((g < 0).sum() / (f < 0).sum() - 1) < 0.03


def test_straken_nimmt_beule_und_laesst_dicke():
    X = gitter((90, 40, 40))
    glatt = np.maximum(stab(X, (0, 19.5, 19.5), 6.0), np.abs(X[..., 0] - 44.5) - 38).astype(np.float32)
    beule = np.linalg.norm(X - np.array([44.5, 26.5, 19.5]), axis=-1) - 3.0
    f = kern.abstand(np.minimum(glatt, beule).astype(np.float32), 1.0)
    g = haut.straken(f, np.zeros(3), 1.0)
    hoehe = lambda q: q[44, :, 19]  # noqa: E731
    vorher, nachher = (hoehe(f)[20:] < 0).sum(), (hoehe(g)[20:] < 0).sum()
    assert vorher >= 9 and nachher <= 8                                # Beule von 4 mm auf höchstens 1,5 mm
    quer = (g[20] < 0).sum() / (glatt[20] < 0).sum()                   # Querschnitt neben der Beule
    assert 0.93 < quer < 1.07


def test_mindestdicke_zerschneidet_nichts():
    from scipy import ndimage
    X = gitter((70, 30, 30))
    f = np.minimum(stab(X, (0, 14.5, 14.5), 1.3), np.linalg.norm(X - [8, 14.5, 14.5], axis=-1) - 7)
    f = np.minimum(f, np.linalg.norm(X - [61, 14.5, 14.5], axis=-1) - 7)
    f = np.maximum(f, np.abs(X[..., 0] - 34.5) - 32).astype(np.float32)
    g = haut.mindestdicke(kern.abstand(f, 1.0), 1.0, 2.4)
    assert ndimage.label(g < 0)[1] == 1
    assert 2.0 < np.sqrt((g[35] < 0).sum() / np.pi) < 3.0


@pytest.mark.parametrize("h", [1.0, 2.25])
def test_mindestdicke_trifft_und_frisst_nicht(h):
    """Dünne Stäbe landen auf dem verlangten Radius, dickere behalten ihren, auch nach fünf Aufrufen und auf grobem Gitter."""
    X = h * gitter((int(70 / h), int(40 / h), int(40 / h)))
    for versatz in (0.0, 0.25):
        r = np.hypot(X[..., 1] - (20 // h + versatz) * h, X[..., 2] - (20 // h + versatz) * h)
        for R, von, bis in ((1.6, 2.3, 3.1), (2.0, 2.3, 3.1), (3.2, 2.9, 3.5), (4.0, 3.8, 4.2)):
            g = kern.abstand(np.maximum(r - R, np.abs(X[..., 0] - 35) - 32).astype(np.float32), h)
            for _ in range(5):
                g = haut.mindestdicke(g, h, 2.4)
            m = np.abs(X[:, 0, 0, 0] - 35) < 15
            assert von < np.sqrt(np.clip(0.5 - g[m] / h, 0, 1).sum() * h * h / m.sum() / np.pi) < bis


def test_aufgabe_demo():
    A = Aufgabe(DEMO, 3.0)
    assert [a.rund for a in A.anschluesse] == [True] * 3
    assert A.innen.sum() * 27 == pytest.approx(200 * 90 * 30 - np.pi * 30 * (100 + 100 + 144), rel=0.06)


def test_vernetzung_ohne_gedaechtnis():
    """pymeshlab merkt sich selectedonly zwischen Aufrufen; jeder Lauf muss trotzdem gleich viele Patches liefern."""
    from myzel import flaeche
    X = gitter((50, 50, 50))
    f = kern.abstand((np.maximum(np.hypot(X[..., 0] - 24.5, X[..., 1] - 24.5) - 14, np.abs(X[..., 2] - 24.5) - 12)).astype(np.float32), 1.0)
    G = flaeche.bohrfeld(f, 1.0)
    V, F = flaeche.dreiecke(G, np.zeros(3), 1.0)
    a, b = (len(flaeche.dreiecksnetz(V, F, 6.0, flaeche.Feld(G, np.zeros(3), 1.0))[1]) for _ in range(2))
    assert a < len(F) / 4 and abs(a - b) < 0.1 * a


def test_direktloeser_kragarm():
    """C3D10-Löser gegen Timoshenko-Balken und Überlagerung: doppelte Last, doppelte Spannung."""
    pytest.importorskip("pypardiso")
    import types
    from myzel import direkt
    n, h = (24, 4, 4), 2.5
    nk = tuple(2 * v + 1 for v in n)                                       # halbe Schrittweite: Mittelknoten liegen auf dem Gitter
    nr = lambda *i: np.ravel_multi_index(i, nk)  # noqa: E731
    X = np.stack(np.unravel_index(np.arange(np.prod(nk)), nk), 1) * h / 2
    T = []
    for c in np.ndindex(*n):
        for p in ((0, 1, 2), (1, 2, 0), (2, 0, 1), (0, 2, 1), (2, 1, 0), (1, 0, 2)):      # Würfel in 6 Tetraeder
            e = [2 * np.array(c)]
            for a in p:
                e.append(e[-1] + 2 * np.eye(3, dtype=int)[a])
            if np.linalg.det(np.array(e[1:]) - e[0]) < 0:
                e[1], e[2] = e[2], e[1]
            T.append([nr(*v) for v in e] + [nr(*((e[i] + e[j]) // 2)) for i, j in ((0, 1), (1, 2), (0, 2), (0, 3), (1, 3), (2, 3))])
    T = np.array(T)
    weg = np.unique(T)
    neu = np.zeros(len(X), int)
    neu[weg] = np.arange(len(weg))
    X, T = X[weg], neu[T]
    L, b, E = 60.0, 10.0, 169000.0
    m = np.array([0, b / 2, b / 2])
    lager = types.SimpleNamespace(name="A", typ="lager", p=m, a=np.array([1.0, 0, 0]))    # dreht nur um die Balkenachse
    auf = types.SimpleNamespace(anschluesse=[lager], werkstoff=dict(E=E, nu=0.275))
    satz = dict(A=np.nonzero(X[:, 0] == 0)[0], B=np.nonzero(X[:, 0] == L)[0])
    fall = lambda F: dict(an=["B"], p=np.array([L, b / 2, b / 2]), F=np.array(F, float), M=np.zeros(3))  # noqa: E731
    (s1, u1, r), (s2, u2, _) = direkt.loese(X, T, satz, auf, [fall([0, 0, 100]), fall([0, 0, 200])])
    I, G = b**4 / 12, E / 2 / 1.275
    # Das starre Ende trägt kein Moment, der Lastpunkt darf sich drehen: Kragarm mit freiem Ende
    assert u1[2] == pytest.approx(100 * L**3 / 3 / E / I + 100 * L / (5 / 6 * G * b * b), rel=0.02)
    assert np.allclose(s2, 2 * s1, atol=1e-6 * abs(s2).max()) and r < 1e-8
    k = (np.abs(X - [L / 2, b / 2, b]) < 1e-6).all(1)
    assert s1[k][0, 0] == pytest.approx(-100 * L / 2 * b / 2 / I, rel=0.03)


def test_zwei_lastfaelle_werden_getrennt_bewertet():
    from myzel.wachstum import Statik
    A = Aufgabe(DEMO, 3.0)
    l = A.lasten[0]
    A.lasten = [{**l, "nachweis": True}, {**l, "F": -2 * np.asarray(l["F"]), "M": -2 * np.asarray(l["M"]), "nachweis": True}]
    st = Statik(A)
    st.nur_nachweis()
    st.rechne(A.innen * 1.0, 1.0, tol=1e-6, maxit=300)
    einzeln = [float((st.f[i] * st.u(i)).sum()) for i in range(2)]
    assert einzeln[1] == pytest.approx(4 * einzeln[0], rel=1e-3) and st.arbeit() == pytest.approx(sum(einzeln))
    assert np.allclose(st.mises(), kern.mises(st.L.spannung(st.u(1))) * A.werkstoff["E"])


def test_kern_rechnet_wie_scipy():
    from scipy import ndimage
    from myzel.kern import nd
    z = np.random.default_rng(1)
    f = ndimage.gaussian_filter(z.normal(size=(40, 33, 21)), 1.5).astype(np.float32) * 20
    g = ndimage.gaussian_filter(z.normal(size=f.shape), 1.5).astype(np.float32) * 20
    X = z.uniform(4, np.array(f.shape) - 6, (500, 3))
    nah = lambda a, b, tol=2e-5: np.abs(np.asarray(a, float) - b).max() < tol  # noqa: E731
    assert nah(nd.gaussian_filter(f, 2.4, truncate=3), ndimage.gaussian_filter(f, 2.4, truncate=3))
    assert nah(nd.gaussian_filter(f.astype(float), 9.0), ndimage.gaussian_filter(f.astype(float), 9.0))
    assert nah(nd.maximum_filter(f, 5), ndimage.maximum_filter(f, 5)) and nah(nd.minimum_filter(f, 3), ndimage.minimum_filter(f, 3))
    k = ndimage.spline_filter(f, 3, output=np.float32)
    assert nah(nd.spline_filter(f), k, 1e-4)
    assert nah(nd.lies(f, X), ndimage.map_coordinates(f, X.T, order=1))
    assert nah(nd.lies(k, X, ordnung=3), ndimage.map_coordinates(k, X.T, order=3, prefilter=False), 1e-4)
    assert nah(nd.abstand_zu(f > 3), ndimage.distance_transform_edt(~(f > 3)), 1e-4)
    k = np.maximum(3 - np.abs(f - g), 0) / 3
    assert nah(nd.kehle(f, g, 3.0), np.minimum(f, g) - k**3 / 2)


def test_abstand_parallel_gleich_seriell():
    X = gitter((60, 50, 40))
    f = (np.linalg.norm((X - [30, 24, 19]) / [1.6, 1.2, 1], axis=-1) - 12).astype(np.float32)
    a = kern.abstand(f, 1.0)
    assert all(np.array_equal(a, kern.abstand(f, 1.0)) for _ in range(5))


def test_lagerachse_dreht_frei(tmp_path):
    """Ein drehbares Lager hält genau auf seiner Achse, auch wenn sie neben dem Gitter liegt oder schräg dazu steht."""
    for h in (4.0, 3.0, 2.0):
        A = Aufgabe(DEMO, h)
        L = [a for a in A.anschluesse if a.typ == "lager"]
        for a in L:
            a.p, a.a = a.p + 0.3 * h * a.s, (a.a + 0.4 * a.s + 0.1 * a.t) / np.linalg.norm([1, 0.4, 0.1])
        x, k = A.lagerung()
        P = A.g0 + h * x
        d = np.min([np.linalg.norm(np.cross(P - a.p, a.a), axis=1) for a in L], 0)
        assert d.max() < 1e-9 and len(x) >= 3 * len(L) and (k > 0).all()


def test_federn_zwischen_den_knoten():
    """Drehung um eine schräge Achse kostet keine Kraft, wenn die Federn genau auf ihr sitzen. An den nächsten Knoten sperren sie."""
    n = (12, 12, 6)
    X = np.stack(np.meshgrid(*[np.arange(v + 1.0) for v in n], indexing="ij"), -1)
    p, a = np.array([6.2, 5.9, 3.0]), np.array([1, 1, 0.2]) / np.linalg.norm([1, 1, 0.2])
    P = p + np.linspace(-6, 6, 9)[:, None] * a
    u = 1e-3 * np.cross(a, X - p)
    for orte, frei in ((P, True), (np.rint(P), False)):
        L = kern.Loeser(n, 1.0, 0.3)
        L.federn(orte, np.full((9, 3), 1e5))
        L.setze(np.full(n, 1e3, np.float32))
        v = L.loese(np.zeros_like(X), u, 1e-3, 50)
        assert (L.its == 0 and np.allclose(u, v)) == frei


def test_lastplatte_ohne_beruehrung():
    """Die starre Lastplatte darf das Bauteil nur an den Bohrungen berühren."""
    from scipy import ndimage
    for h in (4.0, 3.0):
        A = Aufgabe(DEMO, h)
        k = ndimage.binary_dilation(A.dorn, np.ones((3, 3, 3))) & A.innen
        P = A.punkte(True)[k]
        d = np.min([np.maximum(np.abs(a.radial(P)[0] - a.R) - 2 * h, np.abs(a.radial(P)[1]) - a.L / 2 - h) for a in A.anschluesse], 0)
        assert (d <= 0).all()


def test_loeser_steife_lager_an_schlanken_streben():
    """Sehr steife Lager neben dünnen Streben: Mit einfacher Genauigkeit auf den groben Stufen kippte das Mehrgitter, an echten Teilen bis zu nan."""
    n = (300, 100, 20)
    a, b, c = n
    E = np.zeros(n, np.float32)
    for y in (4, b // 2):
        E[4:-4, y:y + 2, c // 2:c // 2 + 2] = 1.7e5
    E[4:8, 4:b // 2 + 2, c // 2:c // 2 + 2] = 1.7e5
    for x in (0, a - 16):
        E[x:x + 16, b // 2 - 7:b // 2 + 9] = 30 * 1.7e5
    L, nk = kern.Loeser(n, 1.5, 0.3), np.array(n) + 1
    kn = [np.ravel_multi_index((x, b // 2 + 1 + y, z), nk) for x in (8, a - 8) for y in (-3, 3) for z in range(2, c - 1, 2)]
    L.federn(kn, np.full((len(kn), 3), 2.5e8))
    L.setze(E)
    f = np.zeros((*nk, 3))
    f[4:8, 5, c // 2, 1] = 100
    u = L.loese(f, None, 1e-4, 400)
    assert L.res < 1e-4 and L.its < 35 and (f * u).sum() == pytest.approx(11.440, rel=1e-3)     # vorher 47 Schritte
