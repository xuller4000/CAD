# Urheber: Tristan Glas, © 2026
"""Umlagern: aus einer viel zu dünnen Form muss in wenigen Runden eine werden, die hält."""
import json
from types import SimpleNamespace

import numpy as np
import trimesh

from myzel import haut, umlage
from myzel.aufgabe import Aufgabe
from myzel.kern import nd


def kragarm(tmp_path, r):
    """Stab vom Halbmesser r zwischen zwei Augen, einseitig gehalten. Rückgabe: (Aufgabe, (g, loch, bau, o, h))."""
    trimesh.creation.box((90, 40, 24)).export(tmp_path / "b.stl")
    auge = dict(achse=[0, 0, 1], radius=5, laenge=24, wand=4)
    d = dict(name="t", bauraum="b.stl", werkstoff=dict(E=210000, nu=0.3, rho=7.85e-6, sigma_zul=200), lasten=[dict(name="F", punkt=[33, 0, 0], kraft=[0, 2500, 0], an=["B"])],
             anschluesse=[dict(name="A", typ="lager", mitte=[-33, 0, 0], **auge), dict(name="B", typ="last", mitte=[33, 0, 0], **auge)])
    d["anschluesse"][0]["dreht"] = False                        # sonst schwenkt der Stab frei um das Lager
    (tmp_path / "a.json").write_text(json.dumps(d))
    B = Aufgabe(tmp_path / "a.json", 2.0)
    haut.vorbereiten(B)
    h, o = 1.0, B.g0
    raum = nd.Gitter(o, h, tuple(2 * n + 1 for n in B.n))
    P = raum.punkte(np.ones(raum.n, bool)).reshape(*raum.n, 3)
    q = np.abs(P) - np.array([45, 20, 12])
    bau = (np.linalg.norm(np.maximum(q, 0), axis=-1) + np.minimum(q.max(-1), 0)).astype(np.float32)
    x = np.clip(P[..., 0], -33, 33)
    stab = np.sqrt((P[..., 0] - x)**2 + P[..., 1]**2 + P[..., 2]**2).astype(np.float32) - r
    g = np.minimum(stab, np.minimum(*[np.maximum(np.hypot(P[..., 0] - m, P[..., 1]) - 9, np.abs(P[..., 2]) - 12) for m in (-33, 33)])).astype(np.float32)
    return B, (g, umlage.bohrungen(B, g.shape, o, h), bau, o, h)


def test_viel_zu_duenne_form_wird_erst_dicker(tmp_path):
    B, z = kragarm(tmp_path, 3.0)                               # trägt nur einen Bruchteil der Last
    texte = []
    neu, verlauf, haelt = umlage.umlagern(B, z, 200.0, melde=texte.append, sitze=((None, 1.0),), runden=8, netz=4.0)
    print("\n".join(texte))
    assert verlauf[0]["max"] > 3 * 200 and any("rundum" in t for t in texte)
    erste = next(i for i, v in enumerate(verlauf) if v["max"] <= 200)
    assert haelt and erste < 22                                 # danach darf es weitergehen, solange die Form noch leichter wird
    assert verlauf[-1]["masse"] < 0.97 * verlauf[erste]["masse"]


def test_zulegen_nur_an_der_spitze_und_im_bauraum():
    h, o = 1.0, np.zeros(3)
    z = np.indices((60, 40, 30))[2].astype(np.float32)
    g, bau = z - 15, z - 15.4                                   # Platte, darüber noch 0,4 mm Platz
    X = np.array([[10.0, 20, 15], [50, 20, 15]])
    neu = umlage.zulegen(g, bau, o, h, X, np.array([300.0, 300]), 200.0, X[0])
    zu = (g - neu)[:, 20, 15]
    assert 0.3 < zu[10] < 0.45                                  # bis an den Bauraum, nicht darüber
    assert abs(zu[50]) < 0.05                                   # die ferne Stelle bleibt, die Spitze ist woanders


def test_cad_abweichung_wirkt_nur_dort_wo_sie_gemessen_ist():
    h, o, g = 1.0, np.zeros(3), np.zeros((60, 40, 30), np.float32)
    X = np.array([[10.0, 20, 15], [50, 20, 15]])
    k = umlage.abweichung(g, o, h, SimpleNamespace(X=X, s=np.array([200.0, 200])), X, np.array([240.0, 100]), 220.0)
    assert abs(k[10, 20, 15] - 1.2) < 0.02 and abs(k[50, 20, 15] - 1) < 1e-3
    assert umlage.abweichung(g, o, h, SimpleNamespace(X=X, s=np.array([240.0, 200])), X, np.array([240.0, 100]), 220.0, k)[10, 20, 15] > 1.19


def test_duenne_stege_werden_auch_unter_einer_halben_zelle_erkannt():
    h = 1.5
    z = (np.indices((30, 30, 24))[2] - 11.5) * h                # Wand zwischen zwei Zellschichten, 1,6 mm dick
    wand = (np.abs(z) - 0.8).astype(np.float32)
    assert umlage.duenne_waende(wand, h, 1.25)[15, 15, 11:13].all()
    assert not umlage.duenne_waende((np.abs(z) - 6).astype(np.float32), h, 1.25)[10:20, 10:20].any()


def test_straken_glaettet_und_haelt(tmp_path):
    """Ein Stab mit Beulen: nach dem Umlagern mit Straken hält er, und die Beulen sind weg."""
    trimesh.creation.box((90, 40, 24)).export(tmp_path / "b.stl")
    auge = dict(achse=[0, 0, 1], radius=5, laenge=24, wand=4)
    d = dict(name="t", bauraum="b.stl", werkstoff=dict(E=210000, nu=0.3, rho=7.85e-6, sigma_zul=200), lasten=[dict(name="F", punkt=[33, 0, 0], kraft=[0, 1500, 0], an=["B"])],
             anschluesse=[dict(name="A", typ="lager", mitte=[-33, 0, 0], **auge), dict(name="B", typ="last", mitte=[33, 0, 0], **auge)])
    d["anschluesse"][0]["dreht"] = False
    (tmp_path / "a.json").write_text(json.dumps(d))
    B = Aufgabe(tmp_path / "a.json", 2.0)
    haut.vorbereiten(B)
    h, o = 1.0, B.g0
    raum = nd.Gitter(o, h, tuple(2 * n + 1 for n in B.n))
    P = raum.punkte(np.ones(raum.n, bool)).reshape(*raum.n, 3)
    q = np.abs(P) - np.array([45, 20, 12])
    bau = (np.linalg.norm(np.maximum(q, 0), axis=-1) + np.minimum(q.max(-1), 0)).astype(np.float32)
    x = np.clip(P[..., 0], -33, 33)
    r = 8.0 + 1.2 * np.sin(2 * np.pi * P[..., 0] / 11)
    stab = (np.sqrt((P[..., 0] - x)**2 + P[..., 1]**2 + P[..., 2]**2) - r).astype(np.float32)
    g = np.minimum(stab, np.minimum(*[np.maximum(np.hypot(P[..., 0] - m, P[..., 1]) - 9, np.abs(P[..., 2]) - 12) for m in (-33, 33)])).astype(np.float32)

    def welle(g):                                               # Streuung der Querschnitte gegen ihren gleitenden Verlauf, im freien Mittelteil
        a = (g < 0).sum((1, 2)).astype(float)[(np.abs(P[:, 0, 0, 0]) < 20)]
        s = np.arange(len(a))
        return float(np.std(a - np.polyval(np.polyfit(s, a, 3), s)) / a.mean())
    neu, verlauf, haelt = umlage.umlagern(B, (g, umlage.bohrungen(B, g.shape, o, h), bau, o, h), 200.0, melde=print, sitze=((None, 1.0),), runden=8, netz=4.0, strak=((0.4, 10.0),))
    print(welle(g), welle(neu))
    assert haelt and welle(neu) < 0.35 * welle(g)


def test_einzelner_knoten_ist_keine_spitze():
    T = np.array([[0, 1, 2, 3], [1, 2, 3, 4]])
    assert umlage.gestuetzt(np.array([300.0, 200, 190, 180, 100]), T).tolist() == [200, 200, 190, 180, 100]
    assert umlage.gestuetzt(np.array([300.0, 295, 190, 180, 100]), T).max() == 295


def test_nachlegen_dosiert_nach_der_ueberschreitung():
    h, o = 1.0, np.zeros(3)
    z = np.indices((90, 40, 30))[2].astype(np.float32)
    X = np.array([[10.0, 20, 15], [36, 20, 15], [45, 20, 15], [80, 20, 15]])
    s = np.array([192.0, 192, 205, 150])
    zu = (z - 15 - umlage.nachlegen(z - 15, z - 25, o, h, X, s, 200.0))[:, 20, 15]
    assert 0.1 < zu[34] < zu[45] < 0.5 and abs(zu[80]) < 0.02
    assert abs(zu[10]) < 0.02                                   # 96 % weit weg von der Spitze: ausgelastet, aber in Ordnung
    zu = (z - 15 - umlage.nachlegen(z - 15, z - 25, o, h, X, s, 200.0, fern=0.92))[:, 20, 15]
    assert 0.1 < zu[10] < zu[45]
    glatt = z - 15
    assert umlage.nachlegen(glatt, z - 25, o, h, X, 0.9 * s, 200.0) is glatt


def test_nachlegen_greift_am_lochrand_hinter_den_ring():
    h, o = 1.0, np.zeros(3)
    x, y, z = np.indices((60, 60, 20)).astype(np.float32)
    r = np.hypot(x - 30, y - 30)
    g = np.maximum(r - 18, np.abs(z - 10) - 6)                  # Nabe mit Bohrung Radius 11, nur außen ist Platz
    bau = np.maximum(r - 25, np.abs(z - 10) - 6)
    neu = umlage.nachlegen(g, bau, o, h, np.array([[41.0, 30, 15]]), np.array([215.0]), 200.0)
    assert (g - neu)[48, 30, 10] > 0.1 and abs((g - neu)[12, 30, 10]) < 0.05


def test_feinlegen_bringt_alle_netze_unter_die_grenze(tmp_path):
    A, z = kragarm(tmp_path, 8.0)
    e = [umlage.spannungen(A, z[0], z[1], z[3], z[4], w, ((None, 1.0),), roh=True) for w in (5.0, 4.0)]
    hoch = max(q.s.max() for q in e)
    texte = []
    g, spitze = umlage.feinlegen(A, z, 0.97 * hoch, (5.0, 4.0), melde=texte.append)
    assert spitze <= 0.97 * hoch < hoch and (g < 0).sum() < 1.1 * (z[0] < 0).sum()
    assert texte and "2 Netzen" in texte[0]


def test_gitter_kennt_die_einfuehrfase(tmp_path):
    A, (g, loch, _, o, h) = kragarm(tmp_path, 8.0)
    for a in A.anschluesse:
        a.rund = True                                           # sonst nur, wenn die Bohrung schon im Bauraum steckt
    A.anschluesse[0].fase = 2.0
    A.anschluesse[1].fase = 0.0
    mit = umlage.fasen(A, g, loch, o, h)
    a = A.anschluesse[0]

    def bei(r, z):
        return umlage.vom_gitter(mit, o, h, np.array([a.p + r * a.s + z * a.a]))[0]
    assert bei(a.R + 1.0, a.L / 2 - 0.3) < 0 < bei(a.R + 1.0, a.L / 2 - 2.5)    # oben weggeschnitten, darunter steht die Wand
    assert bei(a.R + 1.0, -a.L / 2 + 0.3) < 0 < bei(a.R + 3.0, a.L / 2 - 0.3)
    b = A.anschluesse[1]
    k = np.linalg.norm(np.stack(np.meshgrid(*[o[i] + h * np.arange(n) - b.p[i] for i, n in enumerate(g.shape)], indexing="ij"), -1), axis=-1) < 20
    assert (mit[k] == loch[k]).all()


def test_nasen_gehen_weg_stege_und_waende_bleiben():
    """Ein toter Ast und ein breiter Klotz am Rand fallen weg. Ein kalter Steg zwischen zwei Gurten und ein kalter Fleck mitten in einer Wand bleiben stehen."""
    h, o = 1.0, np.array([-50.0, -30.0, -20.0])
    P = nd.Gitter(o, h, (101, 61, 41)).punkte(np.ones((101, 61, 41), bool)).reshape(101, 61, 41, 3)
    x, y, z = np.moveaxis(P, -1, 0)
    quader = lambda m, b: np.max(np.abs(P - np.array(m)) - np.array(b) / 2, -1)  # noqa: E731
    stab = lambda a, b, r: np.linalg.norm(P - (np.array(a) + np.clip(((P - a) @ (np.subtract(b, a, dtype=float))) / np.sum(np.subtract(b, a, dtype=float)**2), 0, 1)[..., None] * np.subtract(b, a, dtype=float)), axis=-1) - r  # noqa: E731
    gurte = np.minimum(quader((0, -12, 0), (90, 6, 24)), quader((0, 12, 0), (90, 6, 24)))
    steg = quader((-25, 0, 0), (6, 24, 6))
    enden = np.minimum(quader((-42, 0, 0), (6, 24, 24)), quader((42, 0, 0), (6, 24, 24)))
    nase = stab((20, 12, 0), (24, 27, 6), 3.0)
    ohne = np.minimum(np.minimum(gurte, enden), steg).astype(np.float32)
    g = np.minimum(ohne, nase).astype(np.float32)
    X = P[g < 1.5] + 0.2
    kalt = ((X[:, 1] > 16) & (X[:, 0] > 10)) | ((np.abs(X[:, 0] + 25) < 5) & (np.abs(X[:, 1]) < 8)) | ((np.hypot(X[:, 0] - 5, X[:, 2]) < 8) & (X[:, 1] < -7))
    s = np.where(kalt, 5.0, 150.0)
    neu, weg = umlage.nasen_weg(g, np.full(g.shape, 99, np.float32), o, h, X, s, 200.0)
    raus = (g < 0) & (neu >= 0)
    assert 150 < weg < 600 and raus[(y > 20) & (x > 10)].sum() == (g < 0)[(y > 20) & (x > 10)].sum()
    assert not raus[(np.abs(x + 25) < 3) & (np.abs(y) < 8)].any() and not raus[y < -10].any() and ((ohne < 0) & (neu >= 0)).sum() < 0.01 * (ohne < 0).sum()
    assert umlage.nasen_weg(neu, np.full(g.shape, 99, np.float32), o, h, X, s, 200.0)[1] == 0
    assert umlage.nasen_weg(g, np.full(g.shape, 99, np.float32), o, h, X, s, 200.0, halb=2.0)[1] == 0       # zu dick für eine Nase
    assert umlage.nasen_weg(g, np.where(y > 15, -1, 99).astype(np.float32), o, h, X, s, 200.0)[1] == 0      # was fest vorgegeben ist, bleibt


def test_umlagern_nimmt_tote_enden_ab(tmp_path):
    """Auch bis auf die Mindestwand geschrumpft bleibt am Ende keine Nase stehen."""
    B, (g, loch, bau, o, h) = kragarm(tmp_path, 7.0)
    P = nd.Gitter(o, h, g.shape).punkte(np.ones(g.shape, bool)).reshape(*g.shape, 3)
    nase = np.hypot(P[..., 0], P[..., 2]) - 2.5
    g = np.minimum(g, np.maximum(nase, np.maximum(-P[..., 1], P[..., 1] - 17))).astype(np.float32)
    texte = []
    neu, _, _ = umlage.umlagern(B, (g, loch, bau, o, h), 200.0, melde=texte.append, sitze=((None, 1.0),), runden=4, netz=4.0, dicke=2.4)
    assert any("tote Enden" in t for t in texte) and not (neu[(P[..., 1] > 13) & (np.abs(P[..., 0]) < 8)] < 0).any(), texte


def test_auskosten_nimmt_weiter_ab_wenn_es_haelt(tmp_path):
    """So leicht wie möglich: Die geplanten Runden sind um, es hält, also wird weiter abgenommen statt aufgehört."""
    B, z = kragarm(tmp_path, 9.0)
    m = {}
    for an in (False, True):
        _, v, haelt = umlage.umlagern(B, z, 260.0, melde=lambda *_: None, sitze=((None, 1.0),), runden=3, netz=5.0, rest=1.06, auskosten=an)
        assert haelt and v[-1]["max"] < 1.1 * 260
        m[an] = min(q["masse"] for q in v if q["max"] <= 1.06 * 260)
    assert m[True] < 0.985 * m[False]


def test_aussichtsloser_zweiter_weg_wird_nicht_verlaengert(tmp_path):
    """Ist ein anderer Weg schon viel leichter, hört das Abnehmen früher auf. Liegt er schwerer, läuft es weiter wie ohne ihn."""
    B, z = kragarm(tmp_path, 9.0)
    n = {}
    for schon in (None, 1e-3, 1e3):
        _, v, haelt = umlage.umlagern(B, z, 260.0, melde=lambda *_: None, sitze=((None, 1.0),), runden=3, netz=5.0, rest=1.06, auskosten=True, schlagen=schon)
        assert haelt
        n[schon] = len(v)
    assert n[1e-3] < n[None] == n[1e3], n


def test_rippe_darf_niedriger_werden_aber_nicht_duenner():
    h = 1.0
    x, y, z = np.meshgrid(*[np.arange(50) * h] * 3, indexing="ij")
    boden = np.abs(z - 8) - 5
    rippe = np.maximum(np.abs(y - 25) - 3, z - 40)                  # 6 mm dick, 32 mm hoch
    stab = np.hypot(x - 8, y - 25) - 3
    g = np.minimum(boden, rippe).astype(np.float32)
    duenn, kante = umlage.duenne_waende(g, h, 3.4), umlage.wandkanten(g, h, 3.2)
    haut_ = np.abs(g) < 0.6
    oben, seite = haut_ & (z > 39), haut_ & (np.abs(y - 25) > 2.4) & (z > 20) & (z < 34)
    mitte = np.abs(y - 25) < 1.5
    assert duenn[oben & mitte].all() and duenn[seite].all()
    assert kante[oben & mitte].mean() > 0.9, "die Oberkante darf zurückweichen"
    assert not kante[seite].any(), "die Flanken nicht"
    s = np.asarray(stab, np.float32)
    assert not umlage.wandkanten(s, h, 3.2)[(np.abs(s) < 0.6) & (z > 12) & (z < 38)].any(), "ein Stab hat keine Kante"


def test_nase_an_einem_fast_kalten_stab_geht_weg_der_stab_bleibt():
    """Der Stab ist bis auf einen Streifen kalt. Früher galt entweder die Nase als tragend oder der ganze Stab als Nase."""
    h = 1.0
    x, y, z = np.meshgrid(np.arange(100) * h, np.arange(60) * h, np.arange(30) * h, indexing="ij")
    stab = np.hypot(y - 20, z - 15) - 6
    nase = np.maximum(np.hypot(x - 50, z - 15) - 5, np.maximum(20 - y, y - 44))
    g = np.minimum(stab, nase).astype(np.float32)
    fest = np.where((x < 6) | (x > 93), 0, 9).astype(np.float32)
    X = np.argwhere(g < 0) * h
    s = np.where((X[:, 1] < 16), 60.0, 12.0)                        # nur eine Faser trägt
    s[X[:, 1] > 30] = 1.0
    neu, weg = umlage.nasen_weg(g, fest, np.zeros(3), h, X, s, 200.0, halb=8)
    assert weg > 500
    assert not (neu[:, 36:] < 0).any(), "die Nase ist weg"
    a, b = ((q[:, :26] < 0).sum((1, 2)) for q in (g, neu))
    assert (b[8:92] > 0.9 * a[[20]]).all(), "der Stab hat überall noch seinen Querschnitt"


def test_loses_auge_wird_angeschlossen_statt_alles_anzuhalten(tmp_path, monkeypatch):
    """Meldet auch der kleinste Schritt ein loses Auge, bekommt es wieder einen Steg, und das Umlagern geht weiter. Früher blieb die Form
    ab da bis zum Schluss stehen."""
    B, z = kragarm(tmp_path, 9.0)
    echt, an, gemeldet, gerufen = umlage.lose_augen, umlage.anbinden, [0], []

    def lose(auf, g, o, h, bau, voxel, hals=1.4):
        l, haupt = echt(auf, g, o, h, bau, voxel, hals)
        if hals < 1.4 and gemeldet[0] < 3:
            gemeldet[0] += 1
            l = l | {"B"}
        return l, haupt
    monkeypatch.setattr(umlage, "lose_augen", lose)
    monkeypatch.setattr(umlage, "anbinden", lambda *a, **k: gerufen.append(1) or an(*a, **k))
    _, v, _ = umlage.umlagern(B, z, 260.0, melde=lambda *_: None, sitze=((None, 1.0),), runden=4, netz=5.0, hals=1.4)
    assert gemeldet[0] == 3 and gerufen
    m = [q["masse"] for q in v]
    assert len(set(np.round(m, 5))) == len(m), m


def test_zielgewicht_wird_getroffen_und_senkt_die_spitze(tmp_path):
    """Mit Zielgewicht wird das Teil so schwer wie verlangt, und die Spitze liegt klar unter der Grenze. Ein unerreichbares Ziel endet beim Teil, das noch hält."""
    B, z = kragarm(tmp_path, 9.0)
    lauf = lambda kg: umlage.umlagern(B, z, 260.0, melde=lambda *_: None, sitze=((None, 1.0),), runden=6, netz=5.0, rest=1.06, gewicht=kg)  # noqa: E731
    _, v, _ = umlage.umlagern(B, z, 260.0, melde=lambda *_: None, sitze=((None, 1.0),), runden=6, netz=5.0, rest=1.06)
    leicht = min(q["masse"] for q in v if q["max"] <= 1.06 * 260)
    _, v, haelt = lauf(1.4 * leicht)
    nah = [q for q in v if abs(q["masse"] / (1.4 * leicht) - 1) < 0.03]
    assert haelt and nah and min(q["max"] for q in nah) < 0.85 * 260, [(q["masse"], q["max"]) for q in v]
    _, v, haelt = lauf(0.3 * leicht)
    assert haelt and all(q["masse"] > 0.45 * leicht for q in v if q["max"] <= 1.06 * 260)


def test_auf_gewicht_fuellt_genau():
    """Rundum dicker bis zur verlangten Zellenzahl, nie über den erlaubten Raum hinaus, Bohrungen zählen nicht mit."""
    X = np.stack(np.meshgrid(*[np.arange(40.0)] * 3, indexing="ij"), -1) - 19.5
    g, frei, loch = np.linalg.norm(X, axis=-1) - 6, np.abs(X).max(-1) - 14, np.linalg.norm(X[..., :2], axis=-1) - 3
    neu = umlage.auf_gewicht(g, frei, loch, 9000)
    assert abs(((neu < 0) & (loch > 0)).sum() - 9000) < 250 and (neu >= frei - 1e-6).all() and (neu <= g + 1e-6).all()
    assert umlage.auf_gewicht(g, frei, loch, 10) is g


def test_schlichten_nimmt_huggel_und_haelt(tmp_path):
    """Stab mit Huggeln von einem Millimeter: Danach ist er glatt, kaum schwerer, die Augen stehen noch und die Grenze hält."""
    B, (g, loch, bau, o, h) = kragarm(tmp_path, 8.5)
    P = np.moveaxis(np.indices(g.shape), 0, -1) * h + o
    welle = 1.0 * np.sin(2 * np.pi * P[..., 0] / 11) * np.cos(2 * np.arctan2(P[..., 2], P[..., 1])) * (np.abs(P[..., 0]) < 21)
    rau = np.maximum((g + welle).astype(np.float32), bau)

    def huggel(g):                                              # Schwankung des Halbmessers längs des Stabs, in vier Richtungen
        mitte, aus = [int(round(-c / h)) for c in o], []
        x = slice(mitte[0] - 14, mitte[0] + 15)
        for y, z in ((1, 0), (-1, 0), (0, 1), (0, -1)):
            r = np.stack([g[x, mitte[1] + y * k, mitte[2] + z * k] for k in range(5, 12)], 1)
            aus.append(np.std([np.interp(0, q, np.arange(5, 12)) for q in r]))
        return max(aus)
    texte, e = [], umlage.spannungen(B, rau, loch, o, h, 4.0, ((None, 1.0),))
    neu, ging = umlage.schlichten(B, (rau, loch, bau, o, h), float(e.s.max()), 4.0, ((None, 1.0),), melde=texte.append)
    print("\n".join(texte), huggel(rau), huggel(neu))
    n = umlage.spannungen(B, neu, loch, o, h, 4.0, ((None, 1.0),))
    assert ging and n.s.max() <= e.s.max() and n.masse < 1.03 * e.masse
    assert huggel(rau) > 0.5 and huggel(neu) < 0.15 * huggel(rau)
    assert (neu[(rau < -h) & (np.abs(P[..., 0]) > 36)] < 0).all()
    # Lässt sich die Grenze so nicht halten, bleibt die alte Form
    alt, ging = umlage.schlichten(B, (rau, loch, bau, o, h), 0.5 * float(e.s.max()), 4.0, ((None, 1.0),), runden=2, melde=texte.append)
    assert not ging and alt is rau


def test_umlagern_haelt_die_verschiebung_ein(tmp_path):
    B, z = kragarm(tmp_path, 5.0)
    B.weg = SimpleNamespace(max=1.0, min=0.0, last=False, vorhalt=1.01)
    e = umlage.spannungen(B, *z[:2], *z[3:], 4.0, ((None, 1.0),))
    assert 0 < e.weg < 3
    B.weg = SimpleNamespace(max=0.6 * e.weg, min=0.0, last=False, vorhalt=1.01)      # hielte die Spannung schon aus, soll aber deutlich steifer werden
    texte = []
    neu, verlauf, haelt = umlage.umlagern(B, z, 2000.0, melde=texte.append, sitze=((None, 1.0),), runden=8, netz=4.0)
    print("\n".join(texte))
    q = umlage.spannungen(B, neu, *z[1:2], *z[3:], 4.0, ((None, 1.0),))
    assert haelt and 0.8 * B.weg.max < q.weg < 1.01 * B.weg.max and q.masse > e.masse


def test_umlagern_bleibt_im_verschiebungsbereich(tmp_path):
    B, z = kragarm(tmp_path, 6.0)
    B.weg = SimpleNamespace(max=1.0, min=0.0, last=False, vorhalt=1.01)
    e = umlage.spannungen(B, *z[:2], *z[3:], 4.0, ((None, 1.0),))
    B.weg = SimpleNamespace(max=1.6 * e.weg, min=1.25 * e.weg, last=True, vorhalt=1.01)      # darf nicht so steif bleiben
    texte = []
    neu, verlauf, haelt = umlage.umlagern(B, z, 2000.0, melde=texte.append, sitze=((None, 1.0),), runden=8, netz=4.0)
    print("\n".join(texte))
    q = umlage.spannungen(B, neu, *z[1:2], *z[3:], 4.0, ((None, 1.0),))
    assert haelt and B.weg.min < q.weg < 1.01 * B.weg.max and q.masse < e.masse
