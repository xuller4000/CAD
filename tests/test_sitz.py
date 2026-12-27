# Urheber: Tristan Glas, © 2026
"""Elastische Sitze, Netzbauer und Durchdringungsprüfung."""
import shutil
from types import SimpleNamespace

import numpy as np
import pytest

from myzel import direkt, flaeche, nachweis
from myzel.aufgabe import Anschluss
from myzel.kern import mises, netz


def lasche(h=2.5):
    """Lasche mit drei Bohrungen (außen Lager, Mitte Last), dazu Netz und Sätze."""
    o, s, n = np.array([-20., -20, -12]), 1.0, (101, 41, 25)
    x, y, z = np.meshgrid(*[o[i] + s * np.arange(n[i]) for i in range(3)], indexing="ij")
    f = np.hypot(np.maximum(np.maximum(-x, x - 60), 0), y) - 14
    f = np.maximum(f, np.abs(z) - 6)
    f = np.maximum(f, np.maximum(np.maximum(6 - np.hypot(x, y), 6 - np.hypot(x - 60, y)), 6 - np.hypot(x - 30, y))).astype(np.float32)
    mach = lambda name, typ, x: Anschluss(dict(name=name, typ=typ, mitte=[x, 0, 0], achse=[0, 0, 1], radius=6, laenge=12), np.asarray, np.asarray)  # noqa: E731
    auf = SimpleNamespace(anschluesse=[mach("L", "lager", 0), mach("R", "lager", 60), mach("F", "last", 30)],
                          werkstoff=dict(E=169000.0, nu=0.275, rho=7.1e-6))
    last = dict(name="Zug", p=np.array([30., 0, 0]), F=np.array([5000., 4000, 300]), M=np.zeros(3), an=["F"])
    return (f, o, s), nachweis.volumennetz((f, o, s), h, auf, melde=lambda *_: None), auf, last


def test_weicher_sitz_wird_starr():
    _, (X, T, satz, vol, rk), auf, last = lasche()
    assert abs(sum(direkt.knotenflaeche(X, T, satz["L"])) / (2 * np.pi * 6 * 12) - 1) < 0.15      # die Lochkante ist im Abstandsfeld leicht gerundet
    u = []
    for k in (None, 1e3, 1e5, 1e8):
        for a in auf.anschluesse:
            a.sitz = k
        s, v, rest = direkt.loese(X, T, satz, auf, [last])[0]
        assert rest < 1e-7
        u.append(np.linalg.norm(v))
    assert u[1] > u[2] > u[3] and abs(u[3] / u[0] - 1) < 0.02


@pytest.mark.skipif(not shutil.which("ccx"), reason="CalculiX nicht installiert")
@pytest.mark.parametrize("fall", ["beide", "nur_lager"])
def test_sitz_wie_calculix(tmp_path, fall):
    _, (X, T, satz, vol, rk), auf, last = lasche()
    auf.anschluesse[0].sitz = 2e4
    auf.anschluesse[2].sitz = 4e4 if fall == "beide" else None
    s, u, _ = direkt.loese(X, T, satz, auf, [last])[0]
    S, U, RF, fehler = nachweis.calculix(tmp_path, "sitz", X, T, satz, auf, last)
    a, b = mises(s), mises(S)
    netz = (tmp_path / "sitz.frd").read_text(encoding="ascii").split("    3C")[1].split("\n -3")[0]
    assert {z.split()[2] for z in netz.splitlines() if z.startswith(" -1")} == {"6"}      # nur Tetraeder: jede Feder wäre in PrePoMax ein Teil
    assert fehler < 1e-4
    assert abs(np.linalg.norm(U) / np.linalg.norm(u) - 1) < 2e-3
    assert abs(a.max() / b.max() - 1) < 0.01 and a.argmax() == b.argmax()      # der Rand der Bohrung zählt mit


@pytest.mark.parametrize("fall", ["starr", "weich", "gemischt", "verteilt"])
def test_inp_bleibt_in_prepomax_ganz(tmp_path, fall):
    """PrePoMax liest nur einen Teil der Karten. Was es nicht kennt, muss in einem Block stehen, sonst fehlt nachher ein Stück."""
    _, (X, T, satz, vol, rk), auf, last = lasche()
    for a, k in zip(auf.anschluesse, dict(starr=[None] * 3, weich=[2e4] * 3).get(fall, [2e4, None, 4e4])):
        a.sitz = k
    auf.werkstoff["name"] = "EN-GJS-450-18 für Öfen"
    last.update(M=np.array([0, 700., 0]), verteilt=fall == "verteilt")
    nachweis.schreibe_inp(tmp_path / "b.inp", X, T, satz, auf, last)
    karten = []
    for z in (tmp_path / "b.inp").read_text(encoding="utf-8").splitlines():
        if z.startswith("*"):                                   # so trennt PrePoMax: Der Stern muss ganz vorn stehen
            karten.append([z])
        else:
            karten[-1].append(z)
    namen = [k[0].split(",")[0] for k in karten]
    kennt = {"*HEADING", "*NODE", "*NSET", "*ELEMENT", "*MATERIAL", "*ELASTIC", "*SOLID SECTION", "*STEP", "*STATIC", "*BOUNDARY", "*CLOAD",
             "*NODE FILE", "*EL FILE", "*NODE PRINT", "*END STEP"}
    fremd = [n for n in namen if n not in kennt]
    assert len(fremd) == (2 if fall == "verteilt" else 1) and all(n.startswith("* ") for n in fremd)
    assert namen.index("*BOUNDARY") > namen.index("*STEP") > namen.index(fremd[0])      # Lager vor *STEP verwirft PrePoMax
    assert [k[0] for k in karten if k[0].startswith("*ELEMENT")] == ["*ELEMENT, TYPE=C3D10, ELSET=TEIL"]
    assert "*MATERIAL, NAME=EN_GJS_450_18_FUER_OEFEN" in [k[0] for k in karten]
    mengen = {k[0].split("NSET=")[1] for k in karten if "NSET=" in k[0] and k[0].startswith(("*NODE,", "*NSET"))}
    for k in karten:
        if k[0] in ("*BOUNDARY", "*CLOAD"):
            assert len(k) > 1 and {z.split(",")[0] for z in k[1:]} <= mengen
        assert "SPOOLES" not in k[0]                            # sonst rechnet nur ein CalculiX mit SPOOLES


def test_alte_inp_wird_erneuert(tmp_path):
    f = tmp_path / "bauteil.inp"
    f.write_text("""*HEADING
Myzel-Nachweis, mm N t MPa
*NODE, NSET=NALL
1,0,0,0
2,1,0,0
*ELEMENT, TYPE=C3D10, ELSET=TEIL
1,1,2,3,4,5,6,7,8,9,10
*NODE, NSET=LL1
11,1,2,3
*NODE, NSET=TL1
12,1,2,3
*EQUATION
2
12,1,1.,1,1,-1.
2
12,2,1.,1,2,-1.
2
12,3,1.,1,3,-1.
*ELEMENT, TYPE=SPRING2, ELSET=FL11_5
2,12,11
*SPRING, ELSET=FL11_5
1,1
2.000000e+04
*NODE, NSET=RL1
13,0,0,0
*NODE, NSET=DL1
14,0,0,0
*RIGID BODY, NSET=LL1, REF NODE=13, ROT NODE=14
*NODE, NSET=RLAST
15,0,0,0
*NODE, NSET=DLAST
16,0,0,0
*RIGID BODY, NSET=BLAST, REF NODE=15, ROT NODE=16
*MATERIAL, NAME=GJS
*ELASTIC
169000.0,0.275
*SOLID SECTION, ELSET=TEIL, MATERIAL=GJS
*BOUNDARY
13,1,3
14,2,3
*STEP
*STATIC, SOLVER=SPOOLES
*CLOAD
15,1,500
16,2,70
*NODE FILE
U
*NODE PRINT, NSET=RL1
RF
*END STEP
""", encoding="utf-8")
    assert nachweis.erneuere_inp(f)
    t = f.read_text(encoding="utf-8")
    assert not nachweis.erneuere_inp(f) and f.read_text(encoding="utf-8") == t and len(list(tmp_path.iterdir())) == 1
    assert "NSET=LL1" not in t and t.split("*SOLID SECTION, ELSET=TEIL, MATERIAL=GJS\n")[1] == """* ELEMENT, TYPE=SPRING1, ELSET=FL11_5
2,12
 *SPRING, ELSET=FL11_5
1
2.000000e+04
 *EQUATION
5
12,1,1.,1,1,-1.,13,1,1.,14,2,3
14,3,-2
5
12,2,1.,1,2,-1.,13,2,1.,14,1,-3
14,3,1
5
12,3,1.,1,3,-1.,13,3,1.,14,1,2
14,2,-1
 *RIGID BODY, NSET=BLAST, REF NODE=15, ROT NODE=16
*STEP
*STATIC
*BOUNDARY
RL1,1,3
DL1,2,3
*CLOAD
RLAST,1,500
DLAST,2,70
*NODE FILE
U
*NODE PRINT, NSET=TL1, TOTALS=ONLY
RF
*END STEP
"""


def test_vernetze_haelt_form_und_topologie():
    (f, o, s), *_ = lasche()
    V, F = flaeche.dreiecke(f, o, s)
    for kante in (1.5, 3.0):
        v, d = netz.vernetze(V, F, kante, 5, (f, o, s))
        a, b, c = (v[d[:, i]] for i in range(3))
        q = 3.4641 * np.linalg.norm(np.cross(b - a, c - a), axis=1) / (((a - b)**2).sum(1) + ((b - c)**2).sum(1) + ((c - a)**2).sum(1))
        assert flaeche.euler(d) == flaeche.euler(F) == -4 and flaeche.geschlossen(d)
        assert q.min() > 0.3 and not netz.selbstschnitte(v, d).any()
        assert np.abs(flaeche.Feld(f, o, s)(v)).max() < 0.5
        assert abs(flaeche._volumen(v, d) / flaeche._volumen(V, F) - 1) < 0.02


def test_vernetze_lehnt_offenes_netz_ab():
    V, F = np.eye(3), np.array([[0, 1, 2]])
    with pytest.raises(ValueError):
        netz.vernetze(V, F, 1.0)


def test_selbstschnitte_findet_durchdringung():
    V = np.array([[0, 0, 0], [1, 0, 0], [0, 1, 0], [.2, .2, -1], [.2, .2, 1], [.4, .2, 1], [5, 5, 5], [6, 5, 5], [5, 6, 5.]])
    assert netz.selbstschnitte(V, np.array([[0, 1, 2], [3, 4, 5], [6, 7, 8]])).tolist() == [True, True, False]


def test_spitzengefaelle_gegen_differenzen():
    """Adjungierte Ableitung gegen Rechnung mit leicht verändertem Netz: Oberfläche außen um ein Hundertstel verschoben."""
    _, (X, T, satz, vol, rk), auf, last = lasche(3.0)
    for a in auf.anschluesse:
        a.sitz = 3e4
    gew, p = np.ones(len(T)), 8.0

    def mass(X, g=False):
        y = direkt.System(X, T, satz, auf, last["an"], last["p"])
        u, _ = y.verschiebung(last)
        J, G = y.spitzengefaelle(u, 100.0, gew, p)
        y.zu()
        return (J, G) if g else J
    J, G = mass(X, True)
    f = np.concatenate([T[:, [0, 2, 1]], T[:, [0, 1, 3]], T[:, [1, 2, 3]], T[:, [0, 3, 2]]])
    m = np.concatenate([T[:, [6, 5, 4]], T[:, [4, 8, 7]], T[:, [5, 9, 8]], T[:, [7, 9, 6]]])
    _, i, z = np.unique(np.sort(f, 1), axis=0, return_index=True, return_counts=True)
    f, m = f[i[z == 1]], m[i[z == 1]]
    n = np.cross(X[f[:, 1]] - X[f[:, 0]], X[f[:, 2]] - X[f[:, 0]]) / 2
    n *= np.sign(np.einsum("ij,ij->", X[f[:, 0]], n))
    N, A = np.zeros_like(X), np.zeros(len(X))
    for k in range(3):
        np.add.at(N, m[:, k], n / 3)
        np.add.at(A, m[:, k], np.linalg.norm(n, axis=1) / 3)
        np.add.at(N, f[:, k], n)
    N /= np.maximum(np.linalg.norm(N, axis=1), 1e-12)[:, None]
    h, paare = 0.01, []
    for x in (30, 24):                                          # Buckel an beiden Flanken neben der Lastbohrung
        b = np.exp(-((X[:, 0] - x)**2 + (np.abs(X[:, 1]) - 14)**2) / 30) * (np.abs(X[:, 1]) > 9)
        paare.append((np.log(mass(X + h * b[:, None] * N) / mass(X - h * b[:, None] * N)) / (2 * h), -(G * A * b).sum()))
    assert all(ist < 0 and abs(soll / ist - 1) < 0.25 for ist, soll in paare)


def test_duenne_waende_nur_wo_es_duenn_ist():
    """Runde und kantige dicke Stäbe bleiben frei zum Abtragen, eine dünne Rippe nicht."""
    from myzel import umlage
    x, y, z = np.meshgrid(np.arange(60.), np.arange(40.), np.arange(40.), indexing="ij")
    stab = np.hypot(y - 20.3, z - 20.4) - 7.2
    rippe = np.maximum(np.abs(x - 30) - 1.2, np.maximum(np.abs(y - 20) - 16, np.abs(z - 20) - 3))
    haut_ = lambda g: np.abs(g) < 0.5  # noqa: E731
    g = stab.astype(np.float32)
    assert umlage.duenne_waende(g, 1.0, 1.6)[haut_(g)].mean() < 0.01
    g = np.minimum(stab, rippe).astype(np.float32)
    d = umlage.duenne_waende(g, 1.0, 1.6)
    aussen = haut_(g) & (np.abs(y - 20) > 10)
    assert d[aussen].mean() > 0.9 and d[haut_(g) & (np.abs(x - 30) > 8)].mean() < 0.01


def test_glaetten_haelt_das_volumen():
    """Glätten darf die Masse nicht wandern lassen, weder an dünnen Stäben noch an Platten."""
    from myzel.umlage import glaetten
    h = 1.0
    x, y, z = np.meshgrid(*[np.arange(-20, 21.0)] * 3, indexing="ij")
    g = np.minimum(np.hypot(x, y) - 3.0, np.abs(z) - 2.5).astype(np.float32)
    v = [float(np.clip(0.5 - f / h, 0, 1).sum()) for f in (g, glaetten(g, 1.0, h))]
    assert abs(v[1] / v[0] - 1) < 0.003


def test_umlagern_nimmt_ab_solange_luft_ist():
    """Weit unter der Grenze muss jede Runde Masse kosten, und alle Augen bleiben dran."""
    from pathlib import Path
    from myzel import umlage
    from myzel.aufgabe import Aufgabe, weich_max, weich_min
    from myzel.kern import abstand, nd, netzabstand
    A = Aufgabe(Path(__file__).parents[1] / "myzel/aufgaben/kragarm.json", 6.0)
    h, o = 1.8, A.tri.reshape(-1, 3).min(0) - 10
    n = tuple(int(v) for v in np.ceil((A.tri.reshape(-1, 3).max(0) + 10 - o) / h))
    bau = abstand(netzabstand(A.tri, n, o, h, 6 * h), h)
    loch = umlage.bohrungen(A, n, o, h)
    g = weich_min(bau + 6, weich_max(A.formfelder(nd.Gitter(o, h, n))[0], bau, 1.0), 2.0).astype(np.float32)
    _, v, haelt = umlage.umlagern(A, (g, loch, bau, o, h), 350.0, melde=print, runden=4, netz=5.0, sitze=((1.0, 1.0),), rate=0.02)
    m = [q["masse"] for q in v]
    assert haelt and m[-1] < 0.96 * m[0]
    assert all(b < a + 1e-6 for a, b in zip(m, m[1:]))


@pytest.mark.skipif(not shutil.which("ccx"), reason="CalculiX nicht installiert")
def test_lastfaelle_an_verschiedenen_bohrungen(tmp_path):
    """Jeder Lastfall darf an einer anderen Bohrung ziehen; die Reihenfolge der Ergebnisse bleibt, und CalculiX sagt dasselbe."""
    _, (X, T, satz, vol, rk), auf, last = lasche()
    for a in auf.anschluesse:
        a.sitz = 3e4
    auf.anschluesse[1].typ = "last"
    auf.anschluesse[0].dreht = False
    faelle = [last, dict(name="Ende", p=np.array([60., 0, 0]), F=np.array([0., 900, 0]), M=np.zeros(3), an=["R"]), {**last, "F": np.array([0., -2500, 0])}]
    for i, (s, u, rest) in enumerate(direkt.loese(X, T, satz, auf, faelle)):
        S, U, *_ = nachweis.calculix(tmp_path, f"fall{i}", X, T, satz, auf, faelle[i])
        assert rest < 1e-6 and abs(mises(s).max() / mises(S).max() - 1) < 0.01 and np.allclose(u, U, atol=3e-3 * np.linalg.norm(U))


def test_augen_saeubern_trennt_keinen_strang():
    """Ein dünner Strang vom Auge zum Rest ist kein Film: Er bleibt, ein aufliegender Film geht weiterhin weg."""
    from scipy.ndimage import label
    from myzel import haut, kern
    x, y, z = np.meshgrid(*[np.arange(n) - 20.0 for n in (90, 41, 41)], indexing="ij")
    fest = np.maximum(np.hypot(x, y) - 9, np.abs(z) - 9)
    rest = np.maximum(np.maximum(np.abs(x - 50) - 9, np.abs(y) - 12), np.abs(z) - 12)
    strang = np.maximum(np.hypot(y, z) - 1.6, np.abs(x - 25) - 22)
    film = np.maximum(np.maximum(np.hypot(x, y) - 10.4, np.abs(z) - 5), x)          # auf der abgewandten Seite
    f = kern.abstand(np.min([fest, rest, strang, film], 0).astype(np.float32), 1.0)
    g = haut.augen_saeubern(f, fest.astype(np.float32), 1.0)
    assert label(f < 0)[1] == label(g < 0)[1] == 1
    da = (film < 0) & (fest > 0.3)
    assert (g[da] < 0).mean() < 0.35 < 0.9 < (f[da] < 0).mean()


def test_umlagern_wird_nicht_leichter_solange_es_nicht_haelt(monkeypatch):
    """Dicht über der Grenze wurde früher weiter abgetragen, bis am Ende keine Runde hielt."""
    from pathlib import Path
    from types import SimpleNamespace as N
    from myzel import umlage
    from myzel.aufgabe import Aufgabe, weich_max, weich_min
    from myzel.kern import abstand, nd, netzabstand
    A = Aufgabe(Path(__file__).parents[1] / "myzel/aufgaben/kragarm.json", 6.0)
    h, o = 1.8, A.tri.reshape(-1, 3).min(0) - 10
    n = tuple(int(v) for v in np.ceil((A.tri.reshape(-1, 3).max(0) + 10 - o) / h))
    bau = abstand(netzabstand(A.tri, n, o, h, 6 * h), h)
    g = weich_min(bau + 6, weich_max(A.formfelder(nd.Gitter(o, h, n))[0], bau, 1.0), 2.0).astype(np.float32)
    echt, m = umlage.spannungen, []

    def knapp(*a, **k):                                         # die Spitze steht immer 3 % über der Grenze
        if len(m) == 6:
            raise StopIteration
        e = echt(*a, **k)
        m.append(e.masse)
        return N(**{**vars(e), "s": e.s * 1.03 * a[7] / e.s.max()})
    monkeypatch.setattr(umlage, "spannungen", knapp)
    with pytest.raises(StopIteration):
        umlage.umlagern(A, (g, umlage.bohrungen(A, n, o, h), bau, o, h), 300.0, runden=5, netz=5.0, sitze=((1.0, 1.0),), rate=0.02)
    assert m[1] < 0.995 * m[0]                                  # am Anfang darf es noch leichter werden
    assert min(m[4:]) > 0.997 * m[3]                            # gegen Ende nicht mehr


@pytest.mark.parametrize("radius, rauschen", [(0.0, 0.0), (0.5, 0.0), (0.0, 1e-5)])
def test_freiform_bleibt_auch_an_ecken_im_bauraum(radius, rauschen):
    """Jede Plattform rundet etwas anders. Das Rauschen steht dafür, es hat früher schon über den Ausgang entschieden."""
    from myzel import feinform
    h, o, halb = 1.2, np.array([-6.0] * 3), np.array([27, 14, 9.5])
    X = np.stack(np.meshgrid(*[o[i] + h * np.arange(n) for i, n in enumerate((58, 34, 26))], indexing="ij"), -1)
    q = np.abs(X - halb) - halb + radius
    bau = (np.linalg.norm(np.maximum(q, 0), axis=-1) + np.minimum(q.max(-1), 0) - radius).astype(np.float32)
    bau += np.random.default_rng(0).normal(0, rauschen, bau.shape).astype(np.float32)
    B, Q, bericht, _ = feinform.freiform_im_bauraum(bau.copy(), bau, o, h, 6.1, lambda *_: None)
    P = flaeche.auswerten(B, 4)[0]
    assert np.maximum(-P, P - 2 * halb).max() < 0.1 and bericht["selbstschnitte"] == 0
