# Urheber: Tristan Glas, © 2026
"""Lager und Lasten an Flächen des Bauraums, Kopplung kinematisch oder verteilt."""
import json

import numpy as np
import pytest
import trimesh

from myzel import anlage, direkt, flaeche, kern, nachweis
from myzel.aufgabe import Aufgabe
from myzel.kern import mises, nd

STAHL = dict(name="S235", E=210000, nu=0.3, rho=7.85e-6, Rp=235, sigma_zul=150)


def aufgabe(ordner, mass=(60, 20, 20), h=2.0, kopplung="verteilt", radius=None, kraft=(5000, 0, 0), moment=(0, 0, 0), punkt=None):
    """Balken, links an der ganzen Stirnfläche gehalten, rechts an der Stirnfläche belastet."""
    a, b, c = mass
    trimesh.creation.box(mass).export(ordner / "raum.stl")
    d = dict(bauraum="raum.stl", werkstoff=STAHL, anschluesse=[
        dict(name="Wand", typ="lager", form="flaeche", mitte=[-a / 2, 1, 2], achse=[-1, 0, 0], radius=None, wand=3),
        dict(name="Stirn", typ="last", form="flaeche", mitte=[a / 2, 0, 0], achse=[1, 0, 0], radius=radius, wand=3)],
        lasten=[dict(name="Fall", punkt=punkt or [a / 2, 0, 0], kraft=list(kraft), moment=list(moment), an=["Stirn"], kopplung=kopplung)])
    (ordner / "a.json").write_text(json.dumps(d))
    return Aufgabe(ordner / "a.json", h)


def netz(auf, h=5.0):
    X = nd.Gitter(auf.g0, 1.0, tuple(int(v * auf.h) + 1 for v in auf.n))
    f = kern.netzabstand(auf.tri, X.n, X.o, 1.0, 6.0)
    return nachweis.volumennetz((f, X.o, 1.0), h, auf, melde=lambda *_: None)


def test_flaechen_erkennen():
    m = trimesh.creation.cylinder(20, 60, sections=64)
    nr, L = anlage.liste(m.vertices, m.faces)
    assert len(L) == 3 and sorted(q["eben"] for q in L) == [False, True, True]
    assert len(np.unique(nr)) == 3
    k = trimesh.creation.icosphere(3, 30)
    assert len(anlage.liste(k.vertices, k.faces)[1]) == 1


def test_kreis_und_abstand():
    m = anlage.verschweisst(trimesh.creation.box((80, 40, 20)).triangles)
    a = anlage.Anlage(dict(name="F", typ="last", mitte=[10, 5, 10], achse=[0, 0, 1], radius=8), m, np.asarray, np.asarray)
    assert a.A == pytest.approx(np.pi * 64, rel=0.005) and np.allclose(a.p, [10, 5, 10], atol=1e-6)
    assert np.allclose(a.abstand(np.array([[10, 5, 14], [10, 15, 10.0], [10, 5, 7]])), [4, 2, 3], atol=0.03)
    G = nd.Gitter([-45.0, -25, -15], 1.0, (90, 50, 35))
    f = a.prisma(G, 4.0)
    X = np.stack(np.meshgrid(*[G.o[i] + np.arange(G.n[i]) for i in range(3)], indexing="ij"), -1)
    assert np.abs(f - (a.abstand(X) - 4))[f < 11].max() < 0.05
    with pytest.raises(ValueError, match="F: .*nicht auf dem Bauraum"):
        anlage.Anlage(dict(name="F", typ="last", mitte=[10, 5, 40], achse=[0, 0, 1]), m, np.asarray, np.asarray)


@pytest.mark.parametrize("rund", [False, True])
def test_auflage_mit_runder_kante(rund):
    """Die Auflage steht 1,5 mm über, ihre Kante ist gerundet, in der Mitte ist sie genau wand dick. Auf dem Gitter und an Punkten gleich."""
    if rund:
        m, p, n = trimesh.creation.cylinder(30, 80, sections=96), [30, 0, 5], [1, 0, 0]
    else:
        m, p, n = trimesh.creation.box((60, 60, 60)), [30, 0, 5], [1, 0, 0]
    a = anlage.Anlage(dict(name="F", typ="last", mitte=p, achse=n, radius=8, wand=4), anlage.verschweisst(m.triangles), np.asarray, np.asarray)
    assert a.eben != rund
    Q = np.array([[30, 0, 5], [26, 0, 5], [28, 0, 14.5], [29.99, 0, 13.0], [29.9, 0, 14.4], [24, 0, 5]], float)
    f = a.prisma(Q, 4.0, rund=a.kante)
    assert np.allclose(f[:3], 0, atol=0.12) and abs(f[3]) < 0.15 and f[4] > 0.3 and f[5] == pytest.approx(2, abs=0.1)
    G = nd.Gitter([18.0, -14, -10], 1.0, (16, 29, 31))
    X = np.stack(np.meshgrid(*[G.o[i] + np.arange(G.n[i]) for i in range(3)], indexing="ij"), -1)
    g = a.prisma(G, 4.0, rund=a.kante)
    assert np.abs(g - a.prisma(X, 4.0, rund=a.kante))[(g < 6) & (X[..., 0] < 29.5)].max() < 0.05


@pytest.mark.parametrize("rauschen", [0, 1e-7, 1e-4])
def test_startnetz_ohne_entartete_dreiecke(rauschen):
    """Flächen genau auf Gitterpunkten: Je nach Compiler stand dort 0 oder ein Hauch daneben, und das Rechennetz verknotete sich an den Kanten."""
    X = np.stack(np.meshgrid(*[np.arange(-14.0, 15)] * 3, indexing="ij"), -1)
    f = np.abs(X).max(-1) - 10 + rauschen * np.random.default_rng(1).standard_normal(X.shape[:3])
    V, F = flaeche.dreiecke(f.astype(np.float32), (-14.0,) * 3, 1.0)
    a, b, c = (V[F[:, i]] for i in range(3))
    assert np.linalg.norm(np.cross(b - a, c - a), axis=1).min() > 1e-4 and flaeche.euler(F) == 2
    flach = np.sort(np.abs(V), 1)[:, 1] < 8.5                   # an den Kanten schneidet das Gitter ohnehin eine Fase
    assert np.abs(np.abs(V[flach]).max(1) - 10).max() < 0.03


def test_auflage_gilt_als_angebunden(tmp_path):
    """Ein Teller am Strang hängt fest, auch bei dicker Auflage: Neben seiner runden Kante ist planmäßig kein Material. Sonst steht das Umlagern still."""
    from myzel import umlage
    trimesh.creation.box((60, 60, 60)).export(tmp_path / "raum.stl")
    flaeche = lambda n, t, z, w: dict(name=n, typ=t, form="flaeche", mitte=[0, 0, z], achse=[0, 0, z], radius=9, wand=w)  # noqa: E731
    (tmp_path / "a.json").write_text(json.dumps(dict(bauraum="raum.stl", werkstoff=STAHL, anschluesse=[flaeche("U", "lager", -30, 6), flaeche("O", "last", 30, 6)],
                                                     lasten=[dict(name="F", punkt=[0, 0, 30], kraft=[0, 0, -100], an=["O"])])))
    A = Aufgabe(tmp_path / "a.json", 3.0)
    G = nd.Gitter([-34.0, -34, -34], 1.0, (69, 69, 69))
    X = np.stack(np.meshgrid(*[G.o[i] + np.arange(G.n[i]) for i in range(3)], indexing="ij"), -1)
    bau = (np.abs(X).max(-1) - 30).astype(np.float32)
    teller = np.minimum(*[np.maximum(a.prisma(G, a.wand, rund=a.kante), bau) for a in A.anschluesse])
    strang = np.maximum(np.hypot(X[..., 0], X[..., 1]) - 6, bau)
    voxel = umlage.augen(A, G.n, G.o, 1.0, bau, np.full(G.n, 1e3))
    lose = lambda g: umlage.lose_augen(A, g.astype(np.float32), G.o, 1.0, bau, voxel)[0]  # noqa: E731
    assert set(voxel) == {"U", "O"} and not lose(np.minimum(teller, strang))
    assert len(lose(np.minimum(teller, np.where(X[..., 2] > 10, 5, strang)))) == 1      # abgerissen fällt es weiter auf


def test_plan_geschnitten():
    """Eine leicht wellige, zurückliegende Fläche bekommt Aufmaß und ist nach dem Schnitt am CAD exakt eben. Löcher in der Fläche bleiben."""
    from OCP.BRepPrimAPI import BRepPrimAPI_MakeBox
    from OCP.gp import gp_Pnt

    from myzel import flaeche
    m = anlage.verschweisst(trimesh.creation.annulus(4, 12, 20, sections=64).triangles)
    a = anlage.Anlage(dict(name="F", typ="last", mitte=[8, 0, 10], achse=[0, 0, 1]), m, np.asarray, np.asarray)
    assert a.eben and len(a.umriss) == 2
    assert np.allclose(a.innen(np.array([0, 8, 11.0]) * a.s[0], np.array([0, 8, 11.0]) * a.t[0]), [4, -4, -1], atol=0.1)
    G = nd.Gitter([-15.0, -15, 0], 0.5, (61, 61, 31))
    f = a.aufmass(G)
    X = np.stack(np.meshgrid(*[G.o[i] + 0.5 * np.arange(G.n[i]) for i in range(3)], indexing="ij"), -1)[f < 0]
    r = np.hypot(X[:, 0], X[:, 1])
    assert X[:, 2].max() == pytest.approx(11.5, abs=0.51) and r[X[:, 2] >= 10].max() < 10.6 and r[X[:, 2] >= 10].min() > 5.4
    V = np.array([[8, 0, 9.7], [8, 0, 9.0], [2, 0, 9.7]])
    a.einrasten(V)
    assert np.allclose(V, [[8, 0, 10], [8, 0, 9], [2, 0, 9.7]])

    class Auf:
        anschluesse = [a]
    K = flaeche.bohre(BRepPrimAPI_MakeBox(gp_Pnt(-20, -20, 0), gp_Pnt(20, 20, 12)).Shape(), Auf)
    weg = np.pi * (144 - 16) * 2                                # der Ring über der Ebene ist weg, innen und außen bleibt alles
    assert flaeche.pruefe_koerper(K)["volumen"] == pytest.approx(40 * 40 * 12 - weg, rel=2e-4)
    z = anlage.Anlage(dict(name="F", typ="last", mitte=[12, 0, 0], achse=[1, 0, 0]), m, np.asarray, np.asarray)
    assert not z.eben


def test_plan_trotz_gerundetem_bauraum(tmp_path):
    """Schwingt die Freiform über, werden die Kanten des Bauraums gerundet. Die Zugabe über der Anlage muss das überstehen."""
    from myzel import feinform, flaeche, kern as k
    auf = aufgabe(tmp_path, mass=(40, 24, 24), radius=8)
    G = nd.Gitter([-26.0, -18, -18], 1.0, (53, 37, 37))
    X = np.stack(np.meshgrid(*[G.o[i] + np.arange(G.n[i]) for i in range(3)], indexing="ij"), -1)
    q = np.abs(X) - [20, 12, 12]
    bau = (np.linalg.norm(np.maximum(q, 0), axis=-1) + np.minimum(q.max(-1), 0)).astype(np.float32)
    g = k.abstand(np.maximum(bau, X[..., 0] - 19.5).astype(np.float32), 1.0)       # rechts 0,5 mm zu kurz, scharfe Kanten schwingen über
    zu = np.min([a.aufmass(G) for a in auf.anschluesse], 0)
    meldungen = []
    B, Q, bericht, f = feinform.freiform_im_bauraum(g, bau, G.o, 1.0, 5.0, meldungen.append, zu)
    assert any("gerundet" in m for m in meldungen)
    m = nachweis.cad_netz(flaeche.bohre(flaeche.koerper(B, Q), auf))
    for a, soll in zip(auf.anschluesse, (21 * 21, np.pi * 7**2)):
        t = m.triangles[(m.face_normals @ a.a > 0.9999) & (np.abs((m.triangles_center - a.p) @ a.a) < 1e-3)]
        assert np.linalg.norm(np.cross(t[:, 1] - t[:, 0], t[:, 2] - t[:, 0]), axis=1).sum() / 2 > 0.9 * soll
        assert ((m.vertices - a.p) @ a.a).max() < 0.3


@pytest.mark.parametrize("kopplung", ["verteilt", "starr"])
def test_lastvektor_genau(tmp_path, kopplung):
    auf = aufgabe(tmp_path, kopplung=kopplung, radius=7, kraft=(100, -300, 50), moment=(1000, 0, 500), punkt=[45, 3, 0])
    f, X = auf.lastvektoren()[0], auf.punkte()
    assert np.allclose(f.sum((0, 1, 2)), [100, -300, 50])
    assert np.allclose(np.cross(X - [45, 3, 0], f).sum((0, 1, 2)), [1000, 0, 500], atol=1e-6)
    r = np.linalg.norm(X[np.abs(f).sum(-1) > 0] - [30, 0, 0], axis=1)
    assert r.max() < 7 + 2 * auf.h
    assert auf.dorn.any() and not (auf.dorn & auf.innen).any()
    assert len(auf.lagerung()[0]) > 50


def test_gedrehtes_kos_und_massstab(tmp_path):
    """Dieselbe Anlage im gedrehten, skalierten Rechengitter liegt an derselben Stelle des Bauteils."""
    a = aufgabe(tmp_path, radius=7)
    c, s = np.cos(0.4), np.sin(0.4)
    d = {**a.d, "kos": dict(ursprung=[3, 2, 1], x=[c, s, 0], z=[0, 0, 1]), "massstab": 0.5}
    (tmp_path / "b.json").write_text(json.dumps(d))
    b = Aufgabe(tmp_path / "b.json", 4.0)
    for p, q in zip(a.anschluesse, b.anschluesse):
        assert np.allclose(b.global_(q.p), a.global_(p.p), atol=1e-6) and q.A == pytest.approx(p.A / 0.25) and q.wand == 6 and q.eben
    f, X = b.lastvektoren()[0], b.punkte()
    assert np.allclose(np.cross(X - b.lasten[0]["p"], f).sum((0, 1, 2)), b.lasten[0]["M"], atol=1e-6)


def test_verteilt_zieht_gleichmaessig(tmp_path):
    """Zugstab: Verteilt angekoppelt ist die Zugspannung mitten in der Lastfläche F/A, kinematisch trägt der Rand mehr und die Mitte weniger.
    Der höchste Knoten taugt nicht als Maß, er sitzt an einer Ecke und hängt am Netz."""
    werte = {}
    for art in ("verteilt", "starr"):
        auf = aufgabe(tmp_path, kopplung=art)
        X, T, satz, vol, rk = netz(auf)
        A = direkt.knotenflaeche(X, T, satz["Stirn"]).sum()
        assert 320 < A < 401    # die Kanten sind im Gitter gerundet
        s, u, _ = direkt.loese(X, T, satz, auf, auf.lasten)[0]
        n = satz["Stirn"]
        q = np.abs(X[n] - X[n].mean(0))
        werte[art] = s[n][(q < 8).all(1), 0].mean() / (5000 / A), u
        assert u[0] == pytest.approx(5000 * 60 / 400 / 210000, rel=0.04)
    assert werte["verteilt"][0] == pytest.approx(1, abs=0.06) and werte["starr"][0] < 0.85, werte
    assert werte["verteilt"][1][0] > werte["starr"][1][0]


def test_verteilte_kraefte_genau(tmp_path):
    auf = aufgabe(tmp_path, kraft=(500, -800, 300), moment=(2000, 1000, -500), punkt=[50, 0, 10])
    X, T, satz, vol, rk = netz(auf)
    k, f = nachweis.knotenkraefte(X, T, satz, auf.lasten[0])
    assert np.allclose(f.sum(0), [500, -800, 300]) and np.allclose(np.cross(X[k] - [50, 0, 10], f).sum(0), [2000, 1000, -500], atol=1e-6)
    y = direkt.System(X, T, satz, auf, ["Stirn"], auf.lasten[0]["p"], True)     # die weiche Schicht trifft dieselben Kräfte
    try:
        u, uq = y.verschiebung(auf.lasten[0])
        g = np.zeros((len(X), 3))
        g[k] = f
        v = y.antwort(g)
        assert np.linalg.norm(u - v) < 2e-3 * np.linalg.norm(u)
    finally:
        y.zu()


@pytest.mark.skipif(not nachweis.finde_ccx(), reason="CalculiX fehlt")
@pytest.mark.parametrize("kopplung", ["verteilt", "starr"])
def test_calculix_bestaetigt(tmp_path, kopplung):
    auf = aufgabe(tmp_path, mass=(40, 20, 20), kopplung=kopplung, radius=8, kraft=(500, -800, 300), moment=(2000, 0, 0), punkt=[35, 0, 5])
    X, T, satz, vol, rk = netz(auf)
    a, ua, _ = direkt.loese(X, T, satz, auf, auf.lasten)[0]
    b, ub, RF, fehler = nachweis.calculix(tmp_path, "p", X, T, satz, auf, auf.lasten[0])
    assert fehler < 1e-4 and np.allclose(ua, ub, rtol=0.003, atol=1e-6)
    assert np.abs(mises(a) - mises(b)).max() < 0.02 * mises(a).max()


def test_knicken_mit_verteilter_last(tmp_path):
    """Druckstab, unten eingespannt, oben frei: Die verteilte Last behält ihre Richtung, das ist der Eulerfall 1."""
    from myzel import knicken
    auf = aufgabe(tmp_path, mass=(200, 10, 10), kraft=(-1000, 0, 0))
    X, T, satz, vol, rk = netz(auf, 4.0)
    q = knicken.faktoren(X, T, satz, auf, auf.lasten)[0].faktor * 1000
    assert q == pytest.approx(np.pi**2 * 210000 * 10**4 / 12 / (4 * 200**2), rel=0.06)


def gesperrt(ordner, abstand=6.0, radius=None):
    """Der Balken von oben mit einer Bohrung neben der Oberseite, die Oberseite ist gesperrt."""
    aufgabe(ordner, kraft=(0, -300, 0))
    d = json.loads((ordner / "a.json").read_text())
    d["anschluesse"] += [dict(name="Bolzen", typ="frei", mitte=[0, 0, 5], achse=[0, 1, 0], radius=2, laenge=20, wand=2),
                         dict(name="Sperre 1", typ="sperre", form="flaeche", mitte=[-5, 0, 10], achse=[0, 0, 1], radius=radius, wand=abstand)]
    (ordner / "a.json").write_text(json.dumps(d))
    return ordner / "a.json"


def test_gesperrte_flaeche(tmp_path):
    """Vor der gesperrten Fläche bleibt der Raum frei, aber Ringe und Auflagen der Anschlüsse schneidet sie nicht an."""
    for m in (1.0, 2.0):                                        # der Abstand gilt in echten Millimetern, auch wenn anders skaliert gerechnet wird
        A = Aufgabe(gesperrt(tmp_path), 1.0 / m, m)
        assert [a.name for a in A.anschluesse] == ["Wand", "Stirn", "Bolzen"] and len(A.sperren) == 1
        X = A.global_(A.punkte(True))
        tief, ring = 10 - X[..., 2], np.hypot(X[..., 0], X[..., 2] - 5)
        fern = (np.abs(X[..., 0]) < 26) & (ring > 5)            # weg von beiden Auflagen und vom Bolzen
        assert not A.innen[fern & (tief < 5.5)].any() and A.innen[fern & (tief > 6.5) & (tief < 19) & (np.abs(X[..., 1]) < 9)].all()
        assert A.fest[(ring > 2.6) & (ring < 3.4) & (np.abs(X[..., 1]) < 7)].all()
        assert A.fest[(X[..., 0] < -28) & (X[..., 0] > -29.5) & (np.abs(X[..., 1]) < 7) & (tief > 3) & (tief < 17)].all()
    X = (A := Aufgabe(gesperrt(tmp_path, 4, radius=6), 1.0)).punkte(True)      # Kreis: nur dort
    r = np.hypot(X[..., 0] + 5, X[..., 1])
    assert not A.innen[(r < 5) & (X[..., 2] > 6.6) & (np.hypot(X[..., 0], X[..., 2] - 5) > 5)].any() and A.innen[(r > 11) & (np.abs(X[..., 0]) < 29) & (np.abs(X[..., 1]) < 9) & (np.abs(X[..., 2]) < 9) & (np.hypot(X[..., 0], X[..., 2] - 5) > 3)].all()


def test_gesperrte_flaeche_bei_der_suche(tmp_path):
    from myzel import lastweg
    p = gesperrt(tmp_path)
    B, (g, _, _, o, h), _ = lastweg.suche(p, 0.05, 150.0, 20e3, schritte=10, runden=4, h_form=1.0, melde=lambda *_: None)
    X = B.global_(np.stack(np.meshgrid(*[o[i] + h * np.arange(g.shape[i]) for i in range(3)], indexing="ij"), -1))
    frei = (np.abs(X[..., 0]) < 25) & (np.hypot(X[..., 0], X[..., 2] - 5) > 7)      # weg von den Auflagen und vom Ring des Bolzens
    assert (g < 0).any() and (g[frei & (X[..., 2] > 4.5)] > 0).all()


def behalten(ordner):
    """Der Balken von oben, die halbe Unterseite trägt nichts, ein Kreis darauf soll trotzdem stehen bleiben."""
    aufgabe(ordner, kraft=(0, 0, -300))
    d = json.loads((ordner / "a.json").read_text())
    d["anschluesse"] += [dict(name="Fläche 1", typ="behalten", form="flaeche", mitte=[5, 0, -10], achse=[0, 0, -1], radius=6, wand=3)]
    (ordner / "a.json").write_text(json.dumps(d))
    return ordner / "a.json"


def test_behaltene_flaeche_ist_pflicht_aber_kein_lager(tmp_path):
    A = Aufgabe(behalten(tmp_path), 1.0)
    X = A.punkte(True)
    r = np.hypot(X[..., 0] - 5, X[..., 1])
    assert A.fest[(r < 4.5) & (X[..., 2] < -7.6) & (X[..., 2] > -10)].all() and not A.fest[(r > 9) & (np.abs(X[..., 0]) < 20) & (X[..., 2] < 0)].any()
    assert not A.dorn[(X[..., 2] < -10) & (r < 8)].any()       # keine starre Platte davor


def test_behaltene_flaeche_steht_am_fertigen_teil(tmp_path):
    """Von der Suche bis zum CAD-Körper: Die Fläche ist da, plan und mit dem Teil verbunden."""
    import trimesh
    from myzel import ablauf
    p = behalten(tmp_path)
    d = json.loads(p.read_text())
    d["werkstoff"]["sigma_zul"] = 150
    p.write_text(json.dumps(d))
    texte = []
    b, _ = ablauf.rechne(p, tmp_path / "e", "t", stufe="entwurf", melde=texte.append)
    m = trimesh.load(next((tmp_path / "e").glob("t*.stl")))
    assert m.is_watertight and len(m.split()) == 1 and m.volume < 0.6 * 60 * 20 * 20, "\n".join(texte[-15:])
    f = (np.abs(m.triangles[..., 2] + 10) < 0.02).all(1) & (np.hypot(m.triangles_center[:, 0] - 5, m.triangles_center[:, 1]) < 7)
    assert m.area_faces[f].sum() > 0.7 * np.pi * 6**2, m.area_faces[f].sum()
