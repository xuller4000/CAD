"""Oberfläche: Bohrungserkennung, Eingabeprüfung, Server, Maßstab."""
import copy
import json
import threading
import urllib.error
import urllib.request
from pathlib import Path

import numpy as np
import pytest

from myzel import ablauf
from myzel.app import erkennen, pruefung, server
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
