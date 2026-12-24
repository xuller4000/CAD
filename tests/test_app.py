"""Oberfläche: Bohrungserkennung, Eingabeprüfung, Server, Maßstab."""
import base64
import copy
import gzip
import json
import threading
import urllib.error
import urllib.request
from pathlib import Path

import numpy as np
import pytest

from myzel import ablauf
from myzel.app import erkennen, pruefung, server, zeichner
from myzel.aufgabe import Aufgabe

ORDNER = Path(__file__).parents[1] / "myzel" / "aufgaben"
KRAGARM = json.loads((ORDNER / "kragarm.json").read_text(encoding="utf-8"))


def fehler(d):
    return [m for m in pruefung.pruefe(d) if m["art"] == "fehler"]


def test_bohrungen_erkennen():
    _, _, b = erkennen.lies(ORDNER / "kragarm_bauraum.stl")
    assert [q["form"] for q in b] == ["bohrung"] * 3
    for a in KRAGARM["anschluesse"]:
        q = min(b, key=lambda q: np.linalg.norm(np.subtract(q["mitte"], a["mitte"])))
        assert np.allclose(q["mitte"], a["mitte"], atol=0.02) and abs(q["radius"] - a["radius"]) < 0.02 and abs(q["laenge"] - a["laenge"]) < 0.02


def test_langloch_und_schraege(tmp_path):
    """Langloch und Bohrung in einem gedrehten STEP-Körper."""
    from OCP.BRepAlgoAPI import BRepAlgoAPI_Cut, BRepAlgoAPI_Fuse
    from OCP.BRepBuilderAPI import BRepBuilderAPI_Transform
    from OCP.BRepPrimAPI import BRepPrimAPI_MakeBox, BRepPrimAPI_MakeCylinder
    from OCP.gp import gp_Ax1, gp_Ax2, gp_Dir, gp_Pnt, gp_Trsf
    from myzel.flaeche import schreibe_step
    zyl = lambda x, y, r: BRepPrimAPI_MakeCylinder(gp_Ax2(gp_Pnt(x, y, -5), gp_Dir(0, 0, 1)), r, 40).Shape()  # noqa: E731
    k = BRepPrimAPI_MakeBox(gp_Pnt(0, 0, 0), 100, 40, 20).Shape()
    loch = BRepAlgoAPI_Fuse(BRepAlgoAPI_Fuse(zyl(20, 20, 5), zyl(32, 20, 5)).Shape(), BRepPrimAPI_MakeBox(gp_Pnt(20, 15, -5), 12, 10, 40).Shape()).Shape()
    k = BRepAlgoAPI_Cut(BRepAlgoAPI_Cut(k, loch).Shape(), zyl(75, 20, 8)).Shape()
    t = gp_Trsf()
    t.SetRotation(gp_Ax1(gp_Pnt(0, 0, 0), gp_Dir(1, 2, 3)), 0.7)
    schreibe_step(BRepBuilderAPI_Transform(k, t, True).Shape(), tmp_path / "x.step")
    _, _, b = erkennen.lies(tmp_path / "x.step")
    assert sorted(q["form"] for q in b) == ["bohrung", "langloch"]
    l = next(q for q in b if q["form"] == "langloch")
    o = next(q for q in b if q["form"] == "bohrung")
    assert abs(l["halblaenge"] - 6) < 0.05 and abs(l["radius"] - 5) < 0.05 and abs(l["laenge"] - 20) < 0.1 and abs(o["radius"] - 8) < 0.05
    assert abs(np.linalg.norm(np.subtract(l["mitte"], o["mitte"])) - 49) < 0.1


def test_eingabepruefung():
    assert not fehler(KRAGARM)
    d = copy.deepcopy(KRAGARM)
    d["anschluesse"] = [a for a in d["anschluesse"] if a["name"] != "L2"]
    assert "drehen" in fehler(d)[0]["text"]                     # ein Drehlager allein hält nicht
    d["anschluesse"][0]["dreht"] = False
    assert not fehler(d)
    for wo, was in ((["werkstoff", "sigma_zul"], None), (["lasten", 0, "kraft"], [0, 0, 0]), (["lasten", 0, "an"], ["weg"]), (["lasten"], []),
                    (["anschluesse", 0, "radius"], 0), (["anschluesse", 1, "name"], "L1"), (["anschluesse"], [])):
        d = copy.deepcopy(KRAGARM)
        q = d
        for k in wo[:-1]:
            q = q[k]
        q[wo[-1]] = was
        assert fehler(d), wo


@pytest.fixture
def dienst(tmp_path):
    s = server.mach_server(tmp_path / "Prüf Ördner")
    threading.Thread(target=s.serve_forever, daemon=True).start()

    def hol(weg, inhalt=None, token=None, wirt=None):
        d = inhalt if inhalt is None or isinstance(inhalt, bytes) else json.dumps(inhalt).encode()
        r = urllib.request.Request(s.adresse.split("#")[0] + weg, d, {"X-Myzel": s.token if token is None else token, **({"Host": wirt} if wirt else {})})
        try:
            with urllib.request.build_opener(urllib.request.ProxyHandler({})).open(r, timeout=60) as a:
                return a.status, a.read()
        except urllib.error.HTTPError as e:
            return e.code, e.read()
    hol.server = s
    yield hol
    s.shutdown()
    s.server_close()


def test_server(dienst):
    assert dienst("")[0] == 200 and dienst("app.js")[0] == 200
    assert dienst("../server.py")[0] == 404 and dienst("%2e%2e/server.py")[0] == 404
    assert dienst("api/start", token="x")[0] == 403 and dienst("api/start", wirt="boese.example")[0] == 403
    c, a = dienst("api/bauraum?name=../../b%C3%B6se.stl", (ORDNER / KRAGARM["bauraum"]).read_bytes())
    d = json.loads(a)
    assert c == 200 and "/" not in d["name"] and len(d["projekt"]["bohrungen"]) == 3
    assert dienst("api/bauraum?name=x.txt", b"abc")[0] == 400
    assert dienst("api/bauraum?name=x.stl", b"kein stl")[0] == 400
    assert dienst("api/rechnen", {})[0] == 400                  # noch ohne Lager und Last
    assert dienst("api/oeffnen", dict(name="../.."))[0] == 400
    p = json.loads(dienst("api/beispiel", {})[1])["projekt"]
    p["aufgabe"]["werkstoff"]["sigma_zul"] = 100
    assert json.loads(dienst("api/projekt", p)[1]) == dict(meldungen=[], veraltet=False)
    n = [q["name"] for q in json.loads(dienst("api/start")[1])["projekte"]]
    assert len(n) == 2 and "Beispiel Kragarm" in n
    assert json.loads(dienst("api/oeffnen", dict(name="Beispiel Kragarm"))[1])["projekt"]["aufgabe"]["werkstoff"]["sigma_zul"] == 100
    assert dienst("api/datei?name=../projekt.json")[0] == 404


class _Scheinfenster:
    """Steht für das Programmfenster: liefert, was jemand im Dateidialog gewählt hätte."""
    offen = sicher = None
    vorn = 0

    def waehle(self):
        return self.offen

    def sichere(self, name):
        self.vorschlag = name
        return self.sicher

    def nach_vorn(self):
        self.vorn += 1


def test_systemdialoge(dienst, tmp_path):
    def dialog(**was):
        c, a = dienst("api/dialog", was)
        if c != 200:
            return c
        r = json.loads(dienst("api/dialog?nr=" + json.loads(a)["nr"])[1])
        assert r["fertig"]
        return r.get("fehler") or r["wert"]
    assert json.loads(dienst("api/start")[1])["eigen"] is False and dialog(art="bauraum") == 400
    assert json.loads(dienst("api/vorn", {})[1]) == dict(vorn=False)
    f = dienst.server.fenster = _Scheinfenster()
    assert json.loads(dienst("api/start")[1])["eigen"] and json.loads(dienst("api/vorn", {})[1]) == dict(vorn=True) and f.vorn == 1
    assert dialog(art="bauraum") is None                        # Abbrechen
    f.offen = ORDNER / KRAGARM["bauraum"]
    assert len(dialog(art="bauraum")["projekt"]["bohrungen"]) == 3
    f.offen = tmp_path / "x.stl"
    f.offen.write_bytes(b"kein stl")
    assert isinstance(dialog(art="bauraum"), str)
    o = dienst.server.werkstatt.pfad() / "ergebnis"
    o.mkdir()
    (o / "bauteil.step").write_text("STEP", encoding="utf-8")
    assert dialog(art="sichern", name="bauteil.step") is None and f.vorschlag == dienst.server.werkstatt.offen + ".step"
    f.sicher = tmp_path / "Mein Teil"                           # Endung vergessen
    assert dialog(art="sichern", name="bauteil.step") == str(tmp_path / "Mein Teil.step") and (tmp_path / "Mein Teil.step").read_text() == "STEP"
    assert "nicht gefunden" in dialog(art="sichern", name="../projekt.json")


def test_massstab(tmp_path):
    """Ein zehnmal kleineres Teil rechnet sich wie das große: gleiche Spannung, passende Masse, Rückweg in echte Maße."""
    d = copy.deepcopy(KRAGARM)
    d["bauraum"] = str(ORDNER / d["bauraum"])
    gross = tmp_path / "a.json"
    gross.write_text(json.dumps(d), encoding="utf-8")
    d["massstab"] = 0.1
    klein = tmp_path / "b.json"
    klein.write_text(json.dumps(d), encoding="utf-8")
    A, B = Aufgabe(gross, 5.0), Aufgabe(klein, 50.0)
    assert np.isclose(B.anschluesse[0].R, 10 * A.anschluesse[0].R)
    assert np.allclose(np.linalg.norm(B.lasten[0]["F"]) / 100, np.linalg.norm(A.lasten[0]["F"]))
    assert np.isclose(ablauf.volumen(B.tri) * B.werkstoff["rho"], ablauf.volumen(A.tri) * A.werkstoff["rho"])
    X = np.random.default_rng(0).normal(size=(5, 3)) * 50
    assert np.allclose(B.global_([B.lokal(x) for x in X]), X)


def test_veraltet_nur_bei_echter_aenderung():
    d = copy.deepcopy(KRAGARM)
    d["lasten"][0]["moment"] = [0, 0, 0]
    d["werkstoff"]["sicherheit"] = None
    e = copy.deepcopy(KRAGARM)
    e["lasten"][0].pop("moment", None)
    e["werkstoff"].pop("sicherheit", None)
    assert server._inhalt(d) == server._inhalt(e)
    d["lasten"][0]["moment"][1] = 5
    assert server._inhalt(d) != server._inhalt(e)


class _Lage:
    """Verschoben und auf das Doppelte vergrößert, wie eine Aufgabe mit Maßstab 2."""
    m, werkstoff = 2.0, dict(rho=7.85e-6)

    def global_(self, X):
        return np.asarray(X) * self.m + 100


def _kugeln(h, *kugeln, o=(-20, -20, -20), L=60):
    X = np.stack(np.meshgrid(*[o[k] + h * np.arange(int(L / h)) for k in range(3)], indexing="ij"), -1)
    return np.min([np.linalg.norm(X - m, axis=-1) - r for m, r in kugeln], 0).astype(np.float32), np.array(o, float), h


def _bild(ordner, nr):
    return json.loads(gzip.decompress((ordner / f"{nr}.json.gz").read_bytes()))


def _punkte(t):
    return np.frombuffer(base64.b64decode(t["p"]), "<u2").reshape(-1, 3) * t["s"] + t["o"]


def test_zeichner(tmp_path):
    """Kugel wächst von 10 auf 11 mm, eine zweite verschwindet ganz, und das auch noch auf anderem Raster."""
    zeilen, A = [], _Lage()
    z = zeichner.Zeichner(tmp_path, lambda **k: zeilen.append(k["vorschau"]), pause=0)

    def zeige(f, was):
        n = len(zeilen)
        z.zeige(*f, A, was)
        for _ in range(500):
            if len(zeilen) > n:
                break
            z.faden.join(0.02)
    V = lambda r: 4 / 3 * np.pi * r**3 * 7.85e-3  # noqa: E731
    zeige(_kugeln(1.0, ((0, 0, 0), 10), ((25, 0, 0), 6)), "eins")
    zeige(_kugeln(0.8, ((0, 0, 0), 11), o=(-20.3, -20.1, -19.7)), "zwei")
    zeige(_kugeln(0.8, ((0, 0, 0), 11), o=(-20.3, -20.1, -19.7)), "nichts geschehen")
    zeige(_kugeln(0.8, ((0, 0, 0), 10.5), o=(-20.3, -20.1, -19.7)), "drei")
    z.fertig()
    assert not z.faden.is_alive() and [q["nr"] for q in zeilen] == [1, 2, 3] and [q["was"] for q in zeilen] == ["eins", "zwei", "drei"]
    a, b, c = zeilen
    assert a["plus"] is None and abs(a["masse"] / (V(10) + V(6)) - 1) < 0.02
    assert abs(b["plus"] / (V(11) - V(10)) - 1) < 0.08 and abs(b["minus"] / V(6) - 1) < 0.08
    assert abs(b["masse"] - (a["masse"] + b["plus"] - b["minus"])) < 0.02 * a["masse"]
    assert c["plus"] < 0.02 * c["minus"] and abs(c["minus"] / (V(11) - V(10.5)) - 1) < 0.08
    # Punkte sitzen in Bauteillage, die Wanderung ist in echten Millimetern vermerkt: 1 mm mal Maßstab 2
    b = _bild(tmp_path, 2)
    d = np.frombuffer(base64.b64decode(b["neu"]["d"]), "i1") / 127 * b["dm"]
    assert np.allclose(np.linalg.norm(_punkte(b["neu"]) - 100, axis=1), 22, atol=0.1) and np.allclose(d, 2, atol=0.25)
    assert np.allclose(np.linalg.norm(_punkte(b["weg"]) - 100 - [50, 0, 0], axis=1), 12, atol=0.15)
    c = _bild(tmp_path, 3)
    d = np.frombuffer(base64.b64decode(c["neu"]["d"]), "i1") / 127 * c["dm"]
    assert np.allclose(d, -1, atol=0.2) and "weg" not in c


def test_zeichner_haelt_nie_auf(tmp_path):
    """Schnelle Folge: zeige kehrt sofort zurück, der letzte Stand kommt immer, ein kaputtes Bild schadet nicht."""
    zeilen, A = [], _Lage()
    z = zeichner.Zeichner(tmp_path, lambda **k: zeilen.append(k["vorschau"]), pause=0.05)
    z.zeige(np.zeros((4, 4, 4)), (0, 0), 1.0, A, "kaputt")
    for r in np.linspace(8, 12, 30):
        z.zeige(*_kugeln(2.0, ((0, 0, 0), r)), A, f"{r:.2f}")
    z.fertig()
    assert zeilen[-1]["was"] == "12.00" and [q["nr"] for q in zeilen] == list(range(1, len(zeilen) + 1))
