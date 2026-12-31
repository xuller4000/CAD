# Urheber: Tristan Glas, © 2026
"""Lastwege auf feinem Gitter: Ableitung des Spitzenmaßes, Mindestdicken, ein kleiner Lauf bis zur dimensionierten Form."""
import json
from pathlib import Path

import numpy as np
import pytest

from myzel import kern, lastweg, optimum, umlage
from myzel.aufgabe import Aufgabe
from myzel.kern import nd
from myzel.naehrboden import naehrboden
from myzel.wachstum import Statik

AUFGABE = Path(lastweg.__file__).parent / "aufgaben" / "kragarm.json"


def lade(tmp_path, **neu):
    d = json.loads(AUFGABE.read_text(encoding="utf-8"))
    d["bauraum"] = str(AUFGABE.parent / d["bauraum"])
    d.update(neu)
    p = tmp_path / "norm.json"
    p.write_text(json.dumps(d), encoding="utf-8")
    return p


def test_ableitung_des_spitzenmasses_bei_mehreren_lastfaellen(tmp_path):
    eins = json.loads(AUFGABE.read_text(encoding="utf-8"))["lasten"][0]
    zwei = {**eins, "name": "quer", "kraft": [500, 3000, 9000]}
    A = Aufgabe(lade(tmp_path, lasten=[eins, zwei]), 6.0)
    st = Statik(A)
    st.nur_nachweis()
    assert len(st.haupt) == 2
    r = np.random.default_rng(1)
    rho = (A.innen * (0.4 + 0.5 * r.random(A.n))).astype(np.float32)
    zone = A.innen & ~A.fest

    def mass(x):
        st.vergiss()
        st.adj = None
        st.rechne(x.astype(np.float32), 3.0, tol=1e-6, maxit=500)
        return optimum.spannungsmass(st, x, 200.0, 8.0, zone, tol=1e-6, maxit=500)
    d = mass(rho)[1]
    v = (r.random(A.n) - 0.5) * zone
    e = 2e-3
    soll = (mass(rho + e * v)[0] - mass(rho - e * v)[0]) / 2 / e
    assert abs((d * v).sum() / soll - 1) < 0.02


def test_ableitung_der_verschiebung(tmp_path):
    A = Aufgabe(lade(tmp_path, verschiebung=dict(max=0.5, ort="last")), 6.0)
    st = Statik(A)
    st.nur_nachweis()
    r = np.random.default_rng(1)
    rho = (A.innen * (0.4 + 0.5 * r.random(A.n))).astype(np.float32)

    def weg(x, was=st.weg):
        st.vergiss()
        st.rechne(x.astype(np.float32), 3.0, tol=1e-6, maxit=500)
        return was(x)
    u, d = weg(rho, lambda x: st.weggefaelle(x, 3.0, tol=1e-6, maxit=500))
    v = (r.random(A.n) - 0.5) * (A.innen & ~A.fest)
    e = 2e-3
    soll = (weg(rho + e * v)[0] - weg(rho - e * v)[0]) / 2 / e / u
    assert abs((d * v).sum() / soll - 1) < 0.02
    A.weg.last = False                                          # am ganzen Teil ist sie nie kleiner als am Lastpunkt
    assert weg(rho)[0] >= u > 0


def test_waende_duerfen_duenner_sein_als_staebe():
    h = 0.5
    X = np.stack(np.meshgrid(*[h * np.arange(-45, 46)] * 3, indexing="ij"), -1)
    platte = np.maximum(np.abs(X[..., 2]) - 1.0, np.abs(X[..., :2]).max(-1) - 18).astype(np.float32)
    stab = np.maximum(np.hypot(X[..., 1], X[..., 2]) - 1.0, np.abs(X[..., 0]) - 18).astype(np.float32)

    def halb(f):
        g = kern.abstand(lastweg.wandstark(kern.abstand(f, h), h, 1.5), h)
        return -float(g[40:51, 45, 45].mean())
    assert 1.2 < halb(platte) < 1.8
    assert 2.0 < halb(stab) < 2.6


def test_auslauf_nur_wo_der_bauraum_ueber_das_lager_ragt(tmp_path):
    p = lade(tmp_path)
    lastweg.auslaeufe(p, 5.0, lambda *_: None)
    A = Aufgabe(p, 5.0)
    X = nd.Gitter(A.g0 + A.h / 2, A.h, A.n)
    s = umlage.stirnraum(A, X)
    if s is not None:                                           # der freie Raum gehört dann nicht mehr zum Bauraum
        assert not (A.innen & (s > 0.5)).any()


def test_kleiner_lauf_haengt_zusammen_und_bleibt_im_bauraum(tmp_path):
    p, texte = lade(tmp_path), []
    A0 = Aufgabe(p, 4.0)
    voll = A0.innen.sum() * A0.h**3 * A0.werkstoff["rho"]
    B, z, _ = lastweg.suche(p, 0.25 * voll, 200.0, 40e3, schritte=24, runden=10, h_form=1.4, melde=texte.append)
    g, loch, bau, o, h = z
    voxel = umlage.augen(B, g.shape, o, h, bau, umlage.bohrungen(B, g.shape, o, h))
    assert not umlage.lose_augen(B, g, o, h, bau, voxel, 1.0)[0]
    assert (g[bau > 0.5] > 0).all()                             # nichts außerhalb des Bauraums
    masse = np.clip(0.5 - np.maximum(g, -loch) / h, 0, 1).sum() * h**3 * B.werkstoff["rho"]
    assert 0.05 * voll < masse < 0.6 * voll, texte


def test_gefuelltes_loch_gehoert_zum_bauraum(tmp_path):
    import trimesh
    m = trimesh.creation.annulus(6, 20, 20, sections=64)
    m.apply_translation((10, 5, 0))
    m.export(tmp_path / "platte.stl")
    d = dict(name="Platte", bauraum="platte.stl", werkstoff=dict(name="S235", E=210000, nu=0.3, rho=7.85e-6, Rp=235, sigma_zul=150),
             kos=dict(ursprung=[5, 0, 0], x=[0, 1, 0], z=[0, 0, 1]), anschluesse=[], lasten=[])
    volumen = {}
    for name, extra in (("offen", {}), ("voll", dict(sperrzonen_loeschen=[dict(mitte=[10, 5, 0], achse=[0, 0, 1], radius=6, bohrung=0)]))):
        T = Aufgabe.__new__(Aufgabe)
        (tmp_path / f"{name}.json").write_text(json.dumps({**d, **extra}), encoding="utf-8")
        try:
            Aufgabe.__init__(T, tmp_path / f"{name}.json", 2.0)
        except (IndexError, ValueError):                        # ohne Lasten bricht der Aufbau nach dem Einlesen ab, das Netz steht dann schon
            pass
        volumen[name] = abs(np.einsum("ij,ij->", T.tri[:, 0], np.cross(T.tri[:, 1], T.tri[:, 2]))) / 6
    assert abs(volumen["offen"] / volumen["voll"] - (1 - 6**2 / 20**2)) < 2e-3


def test_leichtester_anfang_gewinnt(monkeypatch):
    """Von mehreren Anfängen geht der leichteste weiter, ein gescheiterter stört nicht, und ohne einen tragenden kommt der Fehler durch."""
    massen, runden, texte = {1.0: 2.0, 0.5: 1.6, 2.0: None}, [], []

    def suche(norm, masse, sigma, zellen, **kw):
        m = massen[kw["faktor"]]
        if m is None:
            raise IndexError("Die Form trägt die Last nicht")
        return "B", f"z{m}", m
    monkeypatch.setattr(lastweg, "suche", suche)
    assert lastweg.leichteste("n", 3.0, 200.0, 1e5, anfaenge=tuple(massen), melde=texte.append, runde=lambda k, n: runden.append((k, n))) == ("B", "z1.6", 1.6)
    assert runden == [(0, 3), (1, 3), (2, 3)] and "Anfang 2" in texte[-1]
    with pytest.raises(IndexError, match="trägt die Last nicht"):
        lastweg.leichteste("n", 3.0, 200.0, 1e5, anfaenge=(2.0,), melde=texte.append)


def test_zerrissener_anfang_bekommt_mehr_material(tmp_path):
    """Zu wenig Material zwischen den Ringen reißt sofort. Dann startet die Suche mit mehr, statt an einer losen Form weiterzurechnen."""
    A = Aufgabe(lade(tmp_path), 4.0)
    x, st = naehrboden(A, 0.2, 6, melde=None)
    c, ringe = st.arbeit(), float(A.fest.sum() * A.h**3 * A.werkstoff["rho"])
    r = optimum.optimiere(A, x, 1.0001 * ringe, 200.0, 9.0, (10, 0), melde=None, statik=st, ziel=200.0, schranke=c)
    assert r["verlauf"][0]["it"] > 0 and all(0 < v["c"] < 1e4 * c for v in r["verlauf"]) and r["verlauf"][0]["masse"] > 1.05 * ringe


def test_flacher_stab_bekommt_keine_knubbel():
    """Die Kante eines flachen Stabs hat wenig Material um sich. Sie darf deshalb nicht selbst als Stab gelten und bei jedem Aufruf wachsen."""
    from scipy import ndimage

    from myzel import haut
    h, rng = 1.0, np.random.default_rng(1)
    x, y, z = np.meshgrid(np.arange(90) * h, np.arange(50) * h, np.arange(36) * h, indexing="ij")
    n = ndimage.gaussian_filter(rng.normal(size=x.shape), 4)
    form = np.hypot(np.maximum(np.abs(y - 25) - 10.5, 0), z - 18) - 3.5         # 28 mm breit, 7 mm dick
    g = kern.abstand((form + 0.8 * n / n.std() * (np.abs(form) < 3)).astype(np.float32), h)
    flaeche = []
    for _ in range(5):
        g = kern.abstand(haut.rillen_fuellen(lastweg.wandstark(g, h, 3.2, 1.75), h, 5.0), h)
        flaeche.append(np.clip(0.5 - g / h, 0, 1)[20:70].sum((1, 2)))
    assert flaeche[-1].mean() < 1.01 * flaeche[0].mean()
    assert flaeche[-1].std() < 1.05 * flaeche[0].std()


def test_knoten_aus_staeben_gilt_nicht_als_wand():
    """Wo mehrere Stäbe zusammenlaufen, liegt viel Material beieinander. Die Arme müssen trotzdem bis in den Knoten die Stabdicke behalten,
    sonst steht kurz davor ein Absatz."""
    from scipy import ndimage

    from myzel.fertigung import stabanteil
    h = 1.0
    x, y, z = np.meshgrid(np.arange(-45, 45) * h, np.arange(-45, 45) * h, np.arange(-14, 14) * h, indexing="ij")
    arme = [np.hypot(x * np.sin(a) - y * np.cos(a), z) - 4 for a in np.radians((15, 75, 135))]
    rand = np.maximum(np.abs(x), np.abs(y)) - 38
    knoten = kern.abstand(np.maximum(np.min(arme, 0), rand).astype(np.float32), h)
    wand = kern.abstand(np.maximum(np.maximum(np.abs(z) - 3, np.abs(y) - 11), rand).astype(np.float32), h)
    assert stabanteil(knoten, h, 6.0)[knoten < 0].min() > 0.7 and stabanteil(wand, h, 6.0)[wand < 0].max() < 0.3
    v = lastweg.wandstark(knoten, h, 3.0, 1.75)
    a = np.radians(15)
    dicke = [-2 * ndimage.map_coordinates(v, np.array([[r * np.cos(a) + 45], [r * np.sin(a) + 45], [14.0]]), order=1)[0] for r in range(12, 32, 2)]
    assert min(dicke) > 9.0 and max(dicke) - min(dicke) < 1.5, dicke
