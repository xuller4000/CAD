# Urheber: Tristan Glas, © 2026
"""Oberfläche: Bohrungserkennung, Eingabeprüfung, Server, Maßstab."""
import base64
import copy
import gzip
import json
import os
import shutil
import signal
import subprocess
import sys
import threading
import time
import types
import unicodedata
import urllib.error
import urllib.parse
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


def test_flaechen_in_der_pruefung():
    d = copy.deepcopy(KRAGARM)
    wand = dict(name="Wand", typ="lager", form="flaeche", flaeche=3, mitte=[-20, 0, 0], achse=[-1, 0, 0], radius=None, wand=4)
    d["anschluesse"] = [wand, dict(wand, name="Deckel", typ="last", flaeche=1, mitte=[150, 0, 15], achse=[0, 0, 1], radius=8)]
    d["lasten"][0].update(an=["Deckel"], kopplung="verteilt")
    assert not fehler(d)                                        # ein einziges Flächenlager hält schon alles
    hinweise = lambda: " ".join(m["text"] for m in pruefung.pruefe(d))  # noqa: E731
    assert "Starr angebunden: Wand." in hinweise()
    d["lasten"][0]["kopplung"] = "starr"
    assert "Starr angebunden: Wand, Deckel." in hinweise()
    d["anschluesse"].append(dict(wand, name="Doppelt"))
    assert "derselben ganzen Fläche" in fehler(d)[0]["text"]
    d["anschluesse"].pop()
    d["anschluesse"][1]["radius"] = -1
    assert fehler(d)


@pytest.fixture
def dienst(tmp_path):
    s = server.mach_server(tmp_path / "Prüf Ördner")
    threading.Thread(target=s.serve_forever, daemon=True).start()

    def hol(weg, inhalt=None, token=None, wirt=None, projekt=""):
        d = inhalt if inhalt is None or isinstance(inhalt, bytes) else json.dumps(inhalt).encode()
        r = urllib.request.Request(s.adresse.split("#")[0] + weg, d, {"X-Myzel": s.token if token is None else token, "X-Projekt": urllib.parse.quote(projekt), **({"Host": wirt} if wirt else {})})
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
    assert json.loads(dienst("api/projekt", p)[1]) == dict(meldungen=[], veraltet=False, werte=dict(ringe=dict(L1=2.5, L2=2.5, Kraft=2.5), fenster=["L1", "L2", "Kraft"]))
    n = [q["name"] for q in json.loads(dienst("api/start")[1])["projekte"]]
    assert len(n) == 2 and "Beispiel Kragarm" in n
    assert json.loads(dienst("api/oeffnen", dict(name="Beispiel Kragarm"))[1])["projekt"]["aufgabe"]["werkstoff"]["sigma_zul"] == 100
    assert dienst("api/datei?name=../projekt.json")[0] == 404


def test_projektnamen(tmp_path):
    """Überlange Namen, zerlegte Umlaute vom Mac, gleicher Name mit anderem Inhalt."""
    W, roh = server.Werkstatt(tmp_path), (ORDNER / KRAGARM["bauraum"]).read_bytes()
    assert [len(W.neu("a" * 70 + ".stl", roh)["name"]) for _ in range(2)] == [60, 62]
    assert W.neu(unicodedata.normalize("NFD", "Träger.stl"), roh)["name"] == "Träger"
    assert W.neu("x" * 59 + " y.stl", roh)["name"] == "x" * 59
    a = W.neu("K.stl", roh)
    shutil.rmtree(tmp_path / "K")
    import trimesh
    m = trimesh.load(ORDNER / KRAGARM["bauraum"])
    m.apply_scale(2)
    assert W.neu("K.stl", m.export(file_type="stl"))["netz"]["p"] != a["netz"]["p"]
    for n in ("..", "", "a/../K", "/etc", "C:x"):
        W.offen = None
        with pytest.raises(FileNotFoundError):
            W.pfad(n)


def test_zwei_reiter(dienst):
    """Zwei offene Reiter mit verschiedenen Projekten schreiben sich nicht gegenseitig hinein."""
    roh = (ORDNER / KRAGARM["bauraum"]).read_bytes()
    a, b = (json.loads(dienst(f"api/bauraum?name={n}.stl", roh)[1])["projekt"] for n in ("Eins", "Zwei"))
    a["aufgabe"]["werkstoff"]["E"] = 1.0
    assert dienst("api/projekt", a, projekt="Eins")[0] == 200
    E = [json.loads(dienst("api/oeffnen", dict(name=n))[1])["projekt"]["aufgabe"]["werkstoff"].get("E") for n in ("Eins", "Zwei")]
    assert E == [1.0, None]


def test_neues_projekt_ist_offen(dienst):
    """Werkstoff, Nachweis und Fertigung gibt Myzel nicht vor. Bis sie gewählt sind, wird nicht gerechnet."""
    p = json.loads(dienst("api/bauraum?name=Offen.stl", (ORDNER / KRAGARM["bauraum"]).read_bytes())[1])["projekt"]
    a = p["aufgabe"]
    offen = lambda: [(m["schritt"], m["text"]) for m in json.loads(dienst("api/projekt", p, projekt="Offen")[1])["meldungen"] if m.get("offen")]  # noqa: E731
    assert a["werkstoff"] == {} == a["fertigung"] and [s for s, _ in offen()] == ["werkstoff", "fertigung"]
    a["werkstoff"].update({k: v for k, v in KRAGARM["werkstoff"].items() if k not in ("sicherheit", "sigma_zul")})
    assert [t for s, t in offen() if s == "werkstoff"] == ["Bitte die Art des Nachweises wählen."]
    a["werkstoff"].update(sicherheit=1.5, sigma_zul=233.3)
    a["fertigung"]["verfahren"] = "sandguss"
    assert not offen()
    a["anschluesse"] = [dict(KRAGARM["anschluesse"][0], wand=1.0)]
    texte = lambda: [m["text"] for m in json.loads(dienst("api/projekt", p, projekt="Offen")[1])["meldungen"]]  # noqa: E731
    assert any("Ring dünner" in t for t in texte())
    del a["anschluesse"][0]["wand"]
    assert not any("Ring dünner" in t for t in texte())
    assert json.loads(dienst("api/protokoll", projekt="Offen")[1]) == {"zeilen": []}


SCHEINRECHNER = """
import json, sys, time
from pathlib import Path
o, wie = Path(sys.argv[1]), sys.argv[2]
f = open(o / "fortschritt.jsonl", "w", buffering=1)
f.write('{"text": "los"}\\nkaputte Zeile\\n')
(o / "rechnung.log").write_text(wie)
if wie == "haengt":
    time.sleep(60)
if wie == "stirbt":
    sys.exit(9)
(o / "bauteil.json").write_text(json.dumps(dict(masse=float(wie), bestanden=True, u=float("nan"))))
(o / "ergebnisnetz.json").write_text("{}")
f.write('{"fertig": true}\\n')
"""


def test_altes_ergebnis_ueberlebt(tmp_path, monkeypatch):
    """Erst eine gelungene Rechnung ersetzt das vorige Ergebnis. Abbruch, Absturz und ein hart beendetes Myzel lassen es stehen."""
    W = server.Werkstatt(tmp_path)
    n = W.beispiel()["name"]
    wie = ["1.5"]
    monkeypatch.setattr(server, "rechenbefehl", lambda pfad, ordner, *_: [sys.executable, "-c", SCHEINRECHNER, str(ordner), wie[0]])

    def rechne(w):
        wie[0] = w
        W.rechnen()
        if w == "haengt":
            while not W.lauf.zeilen:
                time.sleep(0.02)
            assert W.ergebnis() is None and W.stand(0)["zustand"] == "rechnet"
            W.lauf.stopp()
        W.lauf.faden.join(20)
        return W.lauf.ende
    assert rechne("haengt") == "abgebrochen" and W.ergebnis() is None
    assert rechne("1.5") == "fertig" and W.ergebnis()["masse"] == 1.5
    p = W.lade(n)["projekt"]
    p["aufgabe"]["werkstoff"]["sigma_zul"] = 77
    assert W.speichere(p)["veraltet"]
    for w, ende in (("haengt", "abgebrochen"), ("stirbt", "fehler")):
        assert rechne(w) == ende and W.ergebnis()["masse"] == 1.5 and W.ergebnis()["veraltet"]
        assert (tmp_path / n / "letzte_rechnung.log").read_text() == w and not (tmp_path / n / "ergebnis_vorher").exists()
    assert rechne("2.5") == "fertig" and W.ergebnis()["masse"] == 2.5 and not W.ergebnis()["veraltet"] and not (tmp_path / n / "ergebnis_vorher").exists()
    server._beiseite(tmp_path / n)                              # Stromausfall mitten in der nächsten Rechnung
    assert server.Werkstatt(tmp_path).lade(n)["ergebnis"]["masse"] == 2.5
    assert json.loads(server._json(W.ergebnis()))["u"] is None  # NaN würde die Seite nicht lesen können


@pytest.mark.skipif(os.name == "nt", reason="prüft Prozessgruppen unter POSIX, Windows läuft im Fenstertest")
def test_rechner_stirbt_mit_myzel(tmp_path):
    """Wird Myzel hart beendet, rechnet nichts herrenlos weiter."""
    code = ("import sys, time\nfrom myzel.app import server\nW = server.Werkstatt(sys.argv[1])\nW.beispiel()\nW.rechnen()\n"
            "while not W.lauf.zeilen: time.sleep(0.05)\nprint(W.lauf.p.pid, flush=True)\ntime.sleep(60)")
    p = subprocess.Popen([sys.executable, "-W", "ignore", "-c", code, str(tmp_path)], stdout=subprocess.PIPE, cwd=ORDNER.parents[1])
    kind = int(p.stdout.readline())
    os.kill(kind, 0)
    p.send_signal(signal.SIGKILL)
    p.wait()
    for _ in range(80):
        try:
            os.kill(kind, 0)
        except ProcessLookupError:
            return
        if sys.platform == "linux" and Path(f"/proc/{kind}/stat").read_text().rsplit(")", 1)[1].split()[0] == "Z":
            return                                              # tot, nur im Container holt ihn niemand ab
        time.sleep(0.1)
    os.killpg(kind, signal.SIGKILL)
    raise AssertionError("rechnet herrenlos weiter")


class _Scheinfenster:
    """Steht für das Programmfenster: liefert, was jemand im Dateidialog gewählt hätte."""
    offen = sicher = None
    vorn = 0

    def waehle(self):
        return self.offen

    def sichere(self, name, ordner=None):
        self.vorschlag, self.gefragt = name, getattr(self, "gefragt", 0) + 1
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


def test_zeichner_masse_bei_grossem_raster(tmp_path):
    """Große Raster werden fürs Bild ausgedünnt. Leere Zellen eines Dichtefelds dürfen dabei nicht als Material zählen."""
    zeilen, A = [], _Lage()
    f, o, h = _kugeln(1.0, ((0, 0, 0), 10), ((25, 0, 0), 6))
    dichte = (0.5 - np.clip(0.5 - f / h, 0, 1)) * h             # so kommt die Suche nach den Lastwegen: 0 leer, 1 voll
    wahr = 4 / 3 * np.pi * (10**3 + 6**3) * 7.85e-3
    for i, zellen in enumerate((1e9, f.size / 8, f.size / 27)):
        z = zeichner.Zeichner(tmp_path / str(i), lambda **k: zeilen.append(k["vorschau"]), zellen=zellen, pause=0)
        z.zeige(dichte, o, h, A, "dichte")
        while len(zeilen) == 2 * i and z.faden.is_alive():
            z.faden.join(0.02)
        z.zeige(*_kugeln(1.0, ((0, 0, 0), 10)), A, "weniger")
        z.fertig()
    assert len(zeilen) == 6
    for a, b in zip(zeilen[::2], zeilen[1::2]):
        assert abs(a["masse"] / wahr - 1) < 0.02 and abs(b["masse"] / (wahr * 1000 / 1216) - 1) < 0.02
        assert abs(b["minus"] / (wahr * 216 / 1216) - 1) < 0.2 and b["plus"] < 0.02 * wahr


def test_zeichner_haelt_nie_auf(tmp_path):
    """Schnelle Folge: zeige kehrt sofort zurück, der letzte Stand kommt immer, ein kaputtes Bild schadet nicht."""
    zeilen, A = [], _Lage()
    z = zeichner.Zeichner(tmp_path, lambda **k: zeilen.append(k["vorschau"]), pause=0.05)
    z.zeige(np.zeros((4, 4, 4)), (0, 0), 1.0, A, "kaputt")
    for r in np.linspace(8, 12, 30):
        z.zeige(*_kugeln(2.0, ((0, 0, 0), r)), A, f"{r:.2f}")
    z.fertig()
    assert zeilen[-1]["was"] == "12.00" and [q["nr"] for q in zeilen] == list(range(1, len(zeilen) + 1))


def _platte(ordner, x, y, z, r=3.0):
    """Aufgabe mit einer gelochten Platte: links zwei Lager, rechts die Last."""
    from OCP.BRepAlgoAPI import BRepAlgoAPI_Cut
    from OCP.BRepPrimAPI import BRepPrimAPI_MakeBox, BRepPrimAPI_MakeCylinder
    from OCP.gp import gp_Ax2, gp_Dir, gp_Pnt
    from myzel.flaeche import schreibe_step
    k, orte = BRepPrimAPI_MakeBox(x, y, z).Shape(), [(x / 10, y / 5), (x / 10, 4 * y / 5), (0.9 * x, y / 2)]
    for u, v in orte:
        k = BRepAlgoAPI_Cut(k, BRepPrimAPI_MakeCylinder(gp_Ax2(gp_Pnt(u, v, -z), gp_Dir(0, 0, 1)), r, 3 * z).Shape()).Shape()
    schreibe_step(k, ordner / "platte.step")
    d = copy.deepcopy(KRAGARM)
    d.update(bauraum="platte.step", anschluesse=[dict(name=n, typ=t, mitte=[u, v, z / 2], achse=[0, 0, 1], radius=r, laenge=z, wand=2.5, sitz=50000)
                                                 for (u, v), n, t in zip(orte, "ABK", ("lager", "lager", "last"))],
             lasten=[dict(name="a", punkt=[*orte[2], z / 2], kraft=[300, -900, 20], an=["K"], nachweis=True)])
    d.pop("kos", None)
    d.pop("sperrzonen_loeschen", None)
    return d


def test_duenne_platte(tmp_path):
    """Dünn heißt: mehr Rechengröße, und jedes Lager hält auch bei zwei Gitterlagen gegen Kippen."""
    from myzel.aufgabe import lade_netz
    from myzel.naehrboden import naehrboden
    d = _platte(tmp_path, 120, 60, 4)
    tri = lade_netz(tmp_path / "platte.step")
    m = ablauf.massstab(tri)
    assert 4 / m > 14 and ablauf.volumen(tri) / m**3 <= 4.001e6
    for q in (m, 0.455):                                        # einmal richtig, einmal so grob, dass nur zwei Lagen übrig bleiben
        p = tmp_path / "x.json"
        p.write_text(json.dumps({**d, "massstab": q}), encoding="utf-8")
        A = Aufgabe(p, 3.75)
        assert len(A.lagerung()[0]) >= 4
        x, st = naehrboden(A, 0.2, schritte=3, melde=None)
        assert np.isfinite(x).all() and 0 < st.arbeit() < np.inf


def test_step_mit_ausgelassener_flaeche(tmp_path, monkeypatch):
    """OCC lässt beim Vernetzen manchmal eine hauchdünne Fläche aus. Dann wird mit anderer Feinheit gelesen, offene Schalen bleiben ein Fehler."""
    import trimesh
    from OCP.BRepPrimAPI import BRepPrimAPI_MakeBox
    from OCP.STEPControl import STEPControl_AsIs, STEPControl_Writer
    from OCP.TopAbs import TopAbs_FACE
    from OCP.TopExp import TopExp_Explorer
    from myzel.aufgabe import lade_netz
    _platte(tmp_path, 60, 40, 8)
    echt, mal = trimesh.load, []

    def laden(*a, **k):
        m = echt(*a, **k)
        mal.append(1)
        if len(mal) == 1:                                       # eine ganze Lochwand fehlt
            m.update_faces(np.abs(m.face_normals[:, 2]) > 0.5)
        return m
    soll = ablauf.volumen(lade_netz(tmp_path / "platte.step"))
    monkeypatch.setattr(trimesh, "load", laden)
    assert abs(ablauf.volumen(lade_netz(tmp_path / "platte.step")) / soll - 1) < 1e-3 and len(mal) > 1
    w = STEPControl_Writer()
    w.Transfer(TopExp_Explorer(BRepPrimAPI_MakeBox(10.0, 20.0, 30.0).Shape(), TopAbs_FACE).Current(), STEPControl_AsIs)
    w.Write(str(tmp_path / "offen.step"))
    with pytest.raises(ValueError, match="geschlossen"):
        lade_netz(tmp_path / "offen.step")


def test_massstab_an_bewaehrten_teilen_unveraendert():
    import trimesh
    k = lambda *e: ablauf.massstab(trimesh.creation.box(e).triangles)  # noqa: E731
    assert k(200, 90, 30) == 1 and np.isclose(k(20, 9, 3), 0.1 * (0.54 / 0.3)**(1 / 3)) and np.isclose(k(1200, 540, 180), (116.64 / 4)**(1 / 3))


def test_fehlermeldung_ist_verstaendlich(tmp_path, monkeypatch):
    """Eigene Meldungen kommen unverändert an, fremde mit Schritt und Rat."""
    skript = """import sys, numpy as np
from myzel import ablauf
from myzel.app import rechner
def rechne(*a, phase, **k):
    phase("Keimung", 0.06)
    if sys.argv[2] == "fremd": np.linalg.inv(np.zeros((2, 2)))
    if sys.argv[2] == "voll": raise OSError(28, "No space left on device")
    from myzel.aufgabe import loch_schliessen
    import trimesh
    loch_schliessen(trimesh.creation.box((1, 1, 1)).triangles, np.zeros(3), np.array([0, 0, 1.0]), 0.1)
ablauf.rechne = rechne
sys.exit(rechner.main("x.json", sys.argv[1], "bauteil", "entwurf", "leicht"))"""
    for art, erwartet in (("fremd", "Im Schritt „Keimung“"), ("eigen", "Kein Loch mit Radius 0.1"), ("voll", "Die Festplatte ist voll")):
        assert subprocess.run([sys.executable, "-c", skript, str(tmp_path / art), art], cwd=Path(__file__).parents[1]).returncode == 2
        fehler = json.loads((tmp_path / art / "fortschritt.jsonl").read_text(encoding="utf-8").splitlines()[-1])["fehler"]
        assert fehler.startswith(erwartet), fehler


def test_gewicht_im_bericht():
    from myzel.ansicht import gewicht
    assert [gewicht(x) for x in (0.787, 3.6041, 123.4, 0.0123, 0.000812)] == ["0,787 kg", "3,604 kg", "123,4 kg", "12,3 g", "0,812 g"]


def test_eingaben_fuer_schwingende_last_und_verfahren():
    def aufgabe(**k):
        d = copy.deepcopy(KRAGARM)
        d["werkstoff"].update(gruppe="gjs", Rp=350, Rm=450)
        for w, v in k.items():
            if w in ("R", "spiele"):
                d["lasten"][0][w] = v
            elif w in ("gruppe", "Rp", "Rm", "sigma_zul"):
                d["werkstoff"][w] = v
            else:
                d[w] = v
        return d
    for gut in ({}, dict(R=-1), dict(R=0, spiele=5e4), dict(knicken=3), dict(fertigung=dict(verfahren="sandguss", zug=[0, 0, 1], schraege=0)),
                dict(R=0, gruppe="alguss"), dict(gruppe=None), dict(fertigung=dict(verfahren="lpbf"))):
        assert not fehler(aufgabe(**gut)), gut
    for schlecht, schritt in ((dict(R=1.5), "lasten"), (dict(R=-1, spiele=10), "lasten"), (dict(R=0, gruppe=None), "werkstoff"), (dict(R=0, Rm=None), "werkstoff"),
                              (dict(Rm=300), "werkstoff"), (dict(knicken=0.5), "werkstoff"), (dict(fertigung=dict(verfahren="kneten")), "fertigung"),
                              (dict(fertigung=dict(verfahren="sandguss", zug=[0, 0, 0])), "fertigung"), (dict(fertigung=dict(verfahren="sandguss", wand=-1)), "fertigung")):
        m = fehler(aufgabe(**schlecht))
        assert [q["schritt"] for q in m] == [schritt], (schlecht, m)
    def hinweise(**k):
        return " ".join(q["text"] for q in pruefung.pruefe(aufgabe(**k)) if q["art"] == "hinweis")
    assert "nicht üblich" in hinweise(fertigung=dict(verfahren="druckguss")) and "spröde" in hinweise(gruppe="gjl", Rm=360, Rp=350, sigma_zul=230)


def test_was_nichts_bewirkt_macht_kein_ergebnis_alt():
    a = copy.deepcopy(KRAGARM)
    b = copy.deepcopy(a)
    b["lasten"][0].update(R=1, spiele=None, eigenR=True)
    b.update(ermuedung=dict(folgen="hoch"), fertigung=dict(verfahren="frei", wand=3), knicken=None)
    b["werkstoff"]["gruppe"] = "gjs"
    assert server._inhalt(a) == server._inhalt(b)
    for aendern in (lambda d: d["lasten"][0].update(R=0), lambda d: d.update(knicken=3), lambda d: d["fertigung"].update(verfahren="sandguss")):
        c = copy.deepcopy(b)
        aendern(c)
        assert server._inhalt(a) != server._inhalt(c)


def test_werte_des_verfahrens_und_titelleiste(dienst):
    p = json.loads(dienst("api/beispiel", {})[1])["projekt"]
    assert not json.loads(dienst("api/projekt", p)[1])["werte"].keys() - {"ringe", "fenster"}
    p["aufgabe"]["fertigung"] = dict(verfahren="sandguss", wand=30)
    w = json.loads(dienst("api/projekt", p)[1])["werte"]
    assert 3 <= w["wand"] < 30 and w["schraege"] > 0 and w["radius"] > 0 and w["quelle"]        # Richtwert, nicht die eigene Eingabe
    assert dienst("api/kopf", dict(belegt=[]))[0] == 200 and dienst("api/haptik", {})[0] == 200  # im Browser ohne Wirkung
    assert json.loads(dienst("api/start")[1])["mac"] is False
    f = dienst.server.fenster = _Scheinfenster()
    f.kopf, f.tipps, f.stellen = True, 0, None
    f.belegt, f.tippe = lambda belegt, menue=None: setattr(f, "stellen", belegt), lambda: setattr(f, "tipps", f.tipps + 1)
    assert json.loads(dienst("api/start")[1])["mac"] is True
    dienst("api/kopf", dict(belegt=[[10, 200], [300, 420.5]]))
    dienst("api/haptik", {})
    assert f.stellen == [[10, 200], [300, 420.5]] and f.tipps == 1


def test_datei_aus_dem_finder(dienst, tmp_path):
    """Was der Finder bringt, wird genau einmal ein Projekt. Fremde Dateien nicht."""
    assert json.loads(dienst("api/gebracht", {})[1]) == {}
    f = dienst.server.fenster = _Scheinfenster()
    f.gebracht = str(ORDNER / "kragarm_bauraum.stl")
    d = json.loads(dienst("api/gebracht", {})[1])
    assert d["name"].startswith("kragarm_bauraum") and f.gebracht is None and json.loads(dienst("api/gebracht", {})[1]) == {}
    f.gebracht = str(tmp_path / "geheim.txt")
    assert dienst("api/gebracht", {})[0] == 400


def test_menueleiste():
    """Jeder Punkt hat eine eigene Taste und eine Aktion, die die Seite kennt, und ist nur wählbar, wenn er etwas bewirkt."""
    from myzel.app import menue
    P = [q for _, punkte in menue.MENUE for q in punkte if q[0]]
    tasten = [t for _, t, _ in P if t]
    assert len(tasten) == len(set(tasten))
    js = (Path(server.__file__).parent / "web" / "app.js").read_text(encoding="utf-8")
    tun = js.split("const tun = {")[1].split("\n")[0]
    for _, _, a in P:
        if a.startswith("seite:"):
            assert f"['{a[6:]}', " in js.split("const SCHRITTE = ")[1].split("\n")[0]
        elif not menue.systemsache(a) and a not in ("dienste", "finder"):
            assert f"{a}:" in tun or f"{a}," in tun, a
    leer, offen = dict(projekt=False), dict(projekt=True, seite="lasten")
    assert menue.geht("oeffnen", leer) and not menue.geht("rechnen", leer) and not menue.geht("oeffnen", None) and not menue.geht("oeffnen", dict(leer, dialog=True))
    assert menue.geht("rechnen", offen) and menue.geht("seite:kosten", offen) and not menue.geht("seite:ergebnis", offen) and not menue.geht("sichern", offen) and menue.geht("sichern", dict(offen, ergebnis=True))
    assert menue.geht("stopp", dict(offen, rechnet=True)) and not menue.geht("rechnen", dict(offen, rechnet=True)) and not menue.geht("stopp", offen)


def test_menueleiste_nicht_zu_frueh(monkeypatch):
    """pywebview leert beim Start die geltende Menüleiste. Myzel darf seine darum beim Bauen noch nicht einsetzen."""
    from unittest.mock import MagicMock
    from myzel.app import menue

    class Objekt:
        alloc = classmethod(lambda c: c())
        init = lambda s: s  # noqa: E731
    k = MagicMock(NSObject=Objekt, **{f"NSEventModifierFlag{n}": 1 << i for i, n in enumerate(("Command", "Control", "Option", "Shift"))})
    monkeypatch.setitem(sys.modules, "AppKit", k)
    gewaehlt = []
    ziel, _ = menue.baue(gewaehlt.append, lambda: dict(projekt=True, seite="lasten"))
    assert not k.NSApp().setMainMenu_.called and k.NSApp().setHelpMenu_.called
    punkt = MagicMock()
    punkt.representedObject.return_value = "seite:lasten"
    ziel.waehle_(punkt)
    assert gewaehlt == ["seite:lasten"] and ziel.validateMenuItem_(punkt)
    punkt.setState_.assert_called_with(1)


def test_voller_bauraum_zeigt_unmoegliche_lasten(tmp_path):
    """Reicht der ganze Bauraum nicht, sagt Myzel das und nennt die Stelle."""
    from myzel import haut, kern
    d = copy.deepcopy(KRAGARM)
    d["bauraum"] = str(ORDNER / d["bauraum"])
    q = tmp_path / "a.json"
    q.write_text(json.dumps(d), encoding="utf-8")
    B = Aufgabe(q, 3.0)
    haut.vorbereiten(B)
    o, h = B.g0 + B.h / 2, B.h
    bau = kern.abstand(np.asarray(B.f_bau, np.float32), h)
    z = (None, None, bau, o, h)
    a = ablauf.voller_bauraum(B, z, 1.0, ((1.0, 1.0),), 8.0, melde=lambda s: None)
    assert a["max"] > 1 and not a["haelt"] and abs(a["masse"] / (ablauf.volumen(B.tri) * B.werkstoff["rho"]) - 1) < 0.1
    assert ablauf.voller_bauraum(B, z, 1.01 * a["max"], ((1.0, 1.0),), 8.0, melde=lambda s: None)["haelt"]


KOS = """
const K = await import(process.argv[1]), k = (a, b) => a.reduce((s, x, i) => s + x * b[i], 0), nah = (a, b, e = 1e-5) => a.every((x, i) => Math.abs(x - b[i]) < e), falsch = [], ok = (n, x) => x || falsch.push(n);
let q = 7; const r = () => (q = q * 16807 % 2147483647) / 1073741823.5 - 1;
for (let i = 0; i < 500; i++) {
  const z = [r(), r(), r()], B = K.gedreht(i % 2 ? K.ausZ(z, i % 4 == 1 ? [r(), r(), r()] : null) : K.ausX(z), [180 * r(), 180 * r(), 180 * r()]), v = [1e3 * r(), 1e3 * r(), 1e3 * r()], w = K.zuWinkel(v), [a, b, c] = B;
  ok('rechtwinklig', B.every((a, j) => B.every((b, m) => Math.abs(k(a, b) - (j == m)) < 1e-9)));
  ok('rechtshändig', nah([a[1] * b[2] - a[2] * b[1], a[2] * b[0] - a[0] * b[2], a[0] * b[1] - a[1] * b[0]], c));
  ok('hin und her', nah(K.heraus(B, K.hinein(B, v)), v)); ok('Winkel', nah(K.ausWinkel(Math.hypot(...v), w.ebene, w.heraus), v));
}
const gleich = B => JSON.stringify(K.gedreht(B, [0, 0, 0])) == JSON.stringify(K.BAURAUM);
ok('Fläche nach oben', gleich(K.ausZ([0, 0, 1]))); ok('Linie längs X', gleich(K.ausX([1, 0, 0]))); ok('Kante quer', gleich(K.ausZ([0, 0, 2], [0, -3, 0])));
ok('30 Grad um Y', nah(K.heraus(K.gedreht(K.BAURAUM, [0, 30, 0]), [0, 0, -1]), [-.5, 0, -Math.sqrt(.75)]));
ok('mitgedrehte Achsen', nah(K.heraus(K.gedreht(K.BAURAUM, [90, 90, 0]), [0, 0, 1]), [1, 0, 0]));
ok('schiefe Kante', nah(K.ausZ([0, 0, 1], [-3, -4, 0])[0], [.8, -.6, 0]));
console.log(falsch.length ? 'falsch: ' + [...new Set(falsch)] : 'gut');
"""


def test_koordinatensysteme_rechnen_richtig():
    import shutil
    import subprocess
    node = shutil.which("node")
    assert node, "Node.js fehlt, damit prüft dieser Test die Rechnung der Oberfläche"
    r = subprocess.run([node, "--input-type=module", "-e", KOS, (server.WEB / "kos.js").resolve().as_uri()], capture_output=True, text=True, encoding="utf-8", timeout=60)
    assert r.stdout.strip() == "gut", r.stdout + r.stderr


def test_system_macht_das_ergebnis_nicht_alt():
    """Ein Koordinatensystem hilft nur beim Eintragen. Gerechnet wird mit der Kraft im Bauraum, das Ergebnis bleibt gültig."""
    a = dict(werkstoff={}, lasten=[dict(name="F", kraft=[0, 0, -5.0], an=["A"])])
    b = dict(werkstoff={}, lasten=[dict(name="F", kraft=[0, 0, -5.0], an=["A"], system="System 1")], systeme=[dict(name="System 1", achsen=[[1, 0, 0], [0, 1, 0], [0, 0, 1]])])
    assert server._inhalt(a) == server._inhalt(b)


def test_ringe_nach_verfahren_und_durchmesser(tmp_path):
    """Ohne eigene Angabe richtet sich die Wand um eine Bohrung nach Verfahren und Durchmesser. Die feste Vorgabe älterer Projekte geht darin auf, eigene Werte bleiben."""
    from myzel.aufgabe import Aufgabe
    W = server.Werkstatt(tmp_path)
    d = W.beispiel()
    p, n = d["projekt"], d["name"]
    a, b, c = p["aufgabe"]["anschluesse"]
    p["aufgabe"]["fertigung"] = dict(verfahren="sandguss")
    a["wand"], b["wand"] = 5.5, 4.0                             # 5,5 mm hätte Version 1.9 bei Radius 10 eingetragen, 4 mm stammt vom Nutzer
    del p["ringe"]
    W.speichere(p, n)
    q = W.lade(n)
    assert [x["wand"] for x in q["projekt"]["aufgabe"]["anschluesse"]] == [None, 4.0, 5] and q["projekt"]["ringe"]
    W.speichere(q["projekt"], n)
    assert set(q["werte"]["ringe"]) == {a["name"], b["name"], c["name"]} and not [m for m in q["meldungen"] if m["art"] == "fehler"]
    (tmp_path / n / "aufgabe.json").write_text(json.dumps(q["projekt"]["aufgabe"]), encoding="utf-8")
    auf = Aufgabe(tmp_path / n / "aufgabe.json", 4.0)
    ring = {x.name: x.wand * auf.m for x in auf.anschluesse}
    assert "fenster" not in q["werte"]                          # Sandguss: Fenster im Ring kämen nicht aus der Form
    assert ring[a["name"]] == pytest.approx(max(2.5, auf.verfahren.wand)) and abs(q["werte"]["ringe"][a["name"]] - ring[a["name"]]) < 0.06 and ring[b["name"]] == 4


def test_gesperrte_flaechen_von_1_10_0_bleiben_stehen():
    """Dort hieß „Sperren“ noch Raum freihalten. Umgestellt wird einmal, ein neu gewähltes Freihalten bleibt."""
    from myzel.app import server
    p = dict(aufgabe=dict(anschluesse=[dict(typ="sperre"), dict(typ="lager")]))
    server._behalten(p)
    assert [a["typ"] for a in p["aufgabe"]["anschluesse"]] == ["behalten", "lager"] and p["behalten"]
    p["aufgabe"]["anschluesse"][1]["typ"] = "sperre"
    server._behalten(p)
    assert p["aufgabe"]["anschluesse"][1]["typ"] == "sperre"


def _mit_ergebnis(W):
    """Beispielprojekt mit allem, was sich einstellen lässt, und einem Ergebnis aus kleinen Dateien."""
    d = W.beispiel()
    p = d["projekt"]
    p.update(stufe="fein", leicht=False, ziel=0.31, nacheinander=True, kosten=dict(menge=250, lose=2, material=1.9))
    p["aufgabe"].update(fertigung=dict(verfahren="sandguss"), knicken=4, systeme=[dict(name="System 1", winkel=[10, 0, 0], aus=dict(art="flaeche", achse=[0, 0, 1]))])
    p["aufgabe"]["werkstoff"]["sigma_zul"] = 201.5
    W.speichere(p, d["name"])
    o = W.pfad(d["name"])
    e = o / "ergebnis"
    (e / "verlauf").mkdir(parents=True)
    (e / "verlauf" / "1.json.gz").write_bytes(b"x" * 1000)
    shutil.copy(o / "projekt.json", o / "aufgabe.json")
    (o / "aufgabe.json").write_text(json.dumps(p["aufgabe"]), encoding="utf-8")
    for n, t in {"bauteil.json": json.dumps(dict(masse=1.25, bestanden=True, nachweis=[])), "ergebnisnetz.json": "{}", "bauteil.step": "STEP", "bauteil.stl": "STL", "bauteil.html": "<p>Bericht</p>", "rechnung.log": "geheim /Users/wer"}.items():
        (e / n).write_text(t, encoding="utf-8")
    return d["name"], p


def test_herstellung(dienst):
    """Aufträge laufen im eigenen Prozess, Fehler kommen als Satz an, Fremdes und Veraltetes geht nicht hinaus."""
    W = dienst.server.werkstatt
    leer = W.beispiel()["name"]
    assert dienst("api/herstellung", projekt=leer)[0] == 400 and dienst("api/herstellen", dict(art="form"), projekt=leer)[0] == 400
    name, _ = _mit_ergebnis(W)
    (W.pfad(name) / "ergebnis" / "bauteil.json").write_text(json.dumps(dict(masse=1.25, bestanden=True, nachweis=[], fertigung=dict(verfahren="sandguss"))), encoding="utf-8")
    d = json.loads(dienst("api/herstellung", projekt=name)[1])
    assert d["verfahren"] == "sandguss" and d["angebot"]["vor"] == "form" and not d["fertig"] and d["auftrag"] is None
    assert dienst("api/herstellen", dict(art="../x"), projekt=name)[0] == 400
    assert dienst("api/herstellen", dict(art="form", wahl={}), projekt=name)[0] == 200
    assert dienst("api/herstellen", dict(art="form", wahl={}), projekt=name)[0] == 400      # eins nach dem anderen
    for _ in range(300):
        a = json.loads(dienst("api/herstellung", projekt=name)[1])["auftrag"]
        if not a["laeuft"]:
            break
        time.sleep(0.1)
    assert a["fehler"] and not a["laeuft"] and not (W.pfad(name) / "herstellung" / "form").exists()      # die STL ist nur ein Wort
    dienst("api/herstellen", dict(art="form", wahl={}), projekt=name)
    assert dienst("api/herstellstopp", {})[0] == 200
    a = json.loads(dienst("api/herstellung", projekt=name)[1])["auftrag"]
    assert not a["laeuft"] and a["fehler"] is None
    z = W.pfad(name) / "herstellung" / "drucken"
    z.mkdir(parents=True)
    for n in ("druck.gcode", "auftrag.json", "geheim.txt"):
        (z / n).write_text("{}")
    assert dienst("api/datei?name=herstellung/drucken/druck.gcode", projekt=name)[0] == 200
    assert [dienst(f"api/datei?name=herstellung/{w}", projekt=name)[0] for w in ("drucken/geheim.txt", "drucken/auftrag.json", "../../projekt.json", "drucken/../druck.gcode")] == [404] * 4
    m = str((W.pfad(name) / "ergebnis" / "bauteil.stl").stat().st_mtime_ns)
    for marke, da in ((m, True), ("1", False)):
        (z / "auftrag.json").write_text(json.dumps(dict(marke=marke, punkte=[], dateien=[])))
        assert ("drucken" in json.loads(dienst("api/herstellung", projekt=name)[1])["fertig"]) == da


def test_mycel_datei_traegt_alles(dienst, tmp_path):
    """Gesichert, auf einem anderen Rechner geöffnet: Eingaben, Bauraum, eigener Werkstoff und Ergebnis sind da."""
    W = dienst.server.werkstatt
    w = {**{k: v for k, v in W.db.liste()[0].items() if k != "herkunft"}, "name": "Mein Guss", "preis": 7.5}
    W.db.sichere(w)
    name, p = _mit_ergebnis(W)
    p["aufgabe"]["werkstoff"]["name"] = "Mein Guss"
    W.speichere(p, name)
    c, roh = dienst("api/projektdatei", projekt=name)
    assert c == 200 and b"geheim" not in roh
    hier = json.loads(dienst("api/projektdatei?name=egal.mycel", roh)[1])
    assert hier["name"] == name and len(W.projekte()) == 1      # derselbe Inhalt wird kein zweites Projekt
    dort = server.Werkstatt(tmp_path / "anderer Rechner")
    d = dort.auspacken("Halter für Ötzi.mycel", roh)
    assert d["name"] == "Halter für Ötzi" and d["projekt"] == W.lade(name)["projekt"] and d["projekt"]["kosten"] == p["kosten"]
    assert d["ergebnis"]["masse"] == 1.25 and [q["name"] for q in d["ergebnis"]["dateien"]] == ["bauteil.html", "bauteil.step", "bauteil.stl"] and d["ergebnis"]["veraltet"] == W.ergebnis(name)["veraltet"]
    assert next(q for q in dort.db.liste() if q["name"] == "Mein Guss")["preis"] == 7.5 and dort.bilder(d["name"]) == []
    # seit dem Sichern geändert: Beides bleibt, die Datei geht als eigenes Projekt auf
    p["ziel"] = 0.5
    W.speichere(p, name)
    neu = W.auspacken(name + ".mycel", roh)
    assert neu["name"] == name + " 2" and neu["projekt"]["ziel"] == 0.31 and W.lade(name)["projekt"]["ziel"] == 0.5
    # ohne Ergebnis geht es genauso
    shutil.rmtree(W.pfad(name) / "ergebnis")
    ohne = dort.auspacken("ohne.mycel", W.projektdatei(name)[0])
    assert ohne["ergebnis"] is None and ohne["projekt"]["ziel"] == 0.5


def test_mycel_datei_sichern_fragt_nur_einmal(dienst, tmp_path):
    def sichere(**was):
        r = json.loads(dienst("api/dialog?nr=" + json.loads(dienst("api/dialog", dict(art="projekt_sichern", **was))[1])["nr"])[1])
        return r.get("fehler") or r["wert"]
    W = dienst.server.werkstatt
    f = dienst.server.fenster = _Scheinfenster()
    name, p = _mit_ergebnis(W)
    assert sichere() is None and f.vorschlag == name + ".mycel" and f.gefragt == 1
    ziel = tmp_path / "Ablage" / "Halter.mycel"
    ziel.parent.mkdir()
    f.sicher = ziel.with_suffix("")                             # Endung vergessen
    assert sichere() == str(ziel) and f.gefragt == 2
    p["ziel"] = 0.44
    W.speichere(p, name)
    assert sichere() == str(ziel) and f.gefragt == 2            # wieder in dieselbe Datei
    assert server.projektdatei.lies(ziel.read_bytes())["projekt"]["ziel"] == 0.44 and [q.name for q in ziel.parent.iterdir()] == ["Halter.mycel"]
    ziel.write_bytes(ziel.read_bytes() + b"\0")                 # jemand anders war an der Datei
    f.sicher = tmp_path / "Ablage" / "Zweite.mycel"
    assert sichere() == str(f.sicher) and f.gefragt == 3 and f.vorschlag == "Halter.mycel"
    f.sicher = tmp_path / "Dritte.mycel"
    assert sichere(unter=True) == str(f.sicher) and f.gefragt == 4
    # aus dem Finder geöffnet: Sichern geht in diese Datei zurück
    p["ziel"] = 0.2
    W.speichere(p, name)
    f.gebracht = str(tmp_path / "Ablage" / "Zweite.mycel")
    assert json.loads(dienst("api/gebracht", {})[1])["name"] == "Zweite"
    assert sichere() == str(tmp_path / "Ablage" / "Zweite.mycel") and f.gefragt == 4


def test_mycel_datei_von_fremden(tmp_path):
    """Nichts landet außerhalb des Projektordners, und was nicht passt, hinterlässt keinen halben Ordner."""
    import io
    import zipfile
    W = server.Werkstatt(tmp_path / "w")
    name, _ = _mit_ergebnis(W)
    gut = W.projektdatei(name)[0]

    def bau(aendern=lambda d: d, dazu=()):
        aus, z = io.BytesIO(), zipfile.ZipFile(io.BytesIO(gut))
        with zipfile.ZipFile(aus, "w") as neu:
            for n in z.namelist():
                r = aendern({n: z.read(n)})
                for k, v in r.items():
                    neu.writestr(k, v)
            for k, v in dazu:
                neu.writestr(k, v)
        return aus.getvalue()

    def anders(datei, tu):
        def f(d):
            if datei in d:
                j = json.loads(d[datei])
                tu(j)
                d[datei] = json.dumps(j)
            return d
        return f
    # Pfade nach draußen: der Bauraum heißt immer bauraum.*, fremde Dateien fallen weg
    d = W.auspacken("a.mycel", bau(anders("projekt.json", lambda j: (j.update(ziel=0.11), j["aufgabe"].update(bauraum="../../raus.stl"))), [("../raus.txt", "x"), ("ergebnis/../../raus.txt", "x"), ("ergebnis/lauf.sh", "x"), ("/tmp/raus_mycel", "x")]))
    assert d["projekt"]["aufgabe"]["bauraum"] == "bauraum.stl" and not list(tmp_path.rglob("raus*")) and not list(tmp_path.rglob("*.sh"))
    vorher = sorted(q.name for q in W.ordner.iterdir())
    for schlecht, text in ((b"kein zip", "beschädigt"), (gut[:-400], "beschädigt"), (bau(lambda d: {k: v for k, v in d.items() if not k.startswith("bauraum")}), "beschädigt"),
                           (bau(anders("myzel.json", lambda j: j.update(fassung=99))), "aktualisieren"), (bau(anders("projekt.json", lambda j: j["aufgabe"].update(lasten=["x"]))), "beschädigt"),
                           (bau(lambda d: {k: b"kaputt" if k == "bauraum.stl" else v for k, v in d.items()}), "beschädigt"), (bau(anders("projekt.json", lambda j: j["aufgabe"].pop("anschluesse"))), "beschädigt")):
        with pytest.raises(ValueError, match=text):
            W.auspacken("b.mycel", schlecht)
    assert sorted(q.name for q in W.ordner.iterdir()) == vorher


def test_zielgewicht_im_projekt(tmp_path, monkeypatch):
    """Alte Projekte mit Startmasse rechnen so leicht wie möglich. Ein Zielgewicht geht als Masse an den Rechner, ohne Zahl startet nichts."""
    befehle = []
    monkeypatch.setattr(server, "rechenbefehl", lambda *a: befehle.append(a) or ["true"])
    monkeypatch.setattr(server, "Lauf", lambda *a, **k: types.SimpleNamespace(ende=True, projekt=None))
    W = server.Werkstatt(tmp_path)
    p = W.beispiel()["projekt"]
    n = p["aufgabe"]["name"]
    assert "anteil" not in p and p["leicht"]
    alt = {**p, "anteil": 0.35, "leicht": False}
    W.speichere(alt, n)
    W.rechnen()
    p.update(leicht=False, ziel=1.25)
    W.speichere(p, n)
    W.rechnen()
    assert [b[-1] for b in befehle] == ["leicht", 1.25]
    for falsch in (None, 0, "schwer"):
        p["ziel"] = falsch
        W.speichere(p, n)
        with pytest.raises(ValueError, match="Zielgewicht"):
            W.rechnen()


def test_fkm_bericht_holen(dienst, monkeypatch):
    """Der Bericht entsteht beim Holen als PDF mit dem Namen des Projekts; was nicht geht, kommt als ganzer Satz zurück."""
    W = dienst.server.werkstatt
    name, _ = _mit_ergebnis(W)

    def schreibe(ordner, ziel, titel):
        assert ordner == W.pfad(name) / "ergebnis" and titel == name
        ziel.write_bytes(b"%PDF-1.4 probe")
        return ziel
    monkeypatch.setattr(server.fkmbericht, "schreibe", schreibe)
    assert dienst("api/datei?name=fkm.pdf", projekt=name) == (200, b"%PDF-1.4 probe")
    assert W.datei("fkm.pdf", name)[1] == name + " FKM-Nachweis.pdf"

    def geht_nicht(*_):
        raise ValueError("Für Titan gibt es keinen FKM-Bericht.")
    monkeypatch.setattr(server.fkmbericht, "schreibe", geht_nicht)
    c, a = dienst("api/datei?name=fkm.pdf", projekt=name)
    assert c == 400 and json.loads(a)["fehler"] == "Für Titan gibt es keinen FKM-Bericht."


def test_bauraum_nach_dem_umbenennen(tmp_path):
    """Die Aufgabe im Ergebnis nennt den Bauraum mit vollem Pfad. Zieht das Projekt um, liegt er im Projektordner."""
    alt, neu = tmp_path / "alt", tmp_path / "neu"
    (alt / "ergebnis").mkdir(parents=True)
    shutil.copy(ORDNER / KRAGARM["bauraum"], alt / "raum.stl")
    (alt / "ergebnis" / "aufgabe_norm.json").write_text(json.dumps({**KRAGARM, "bauraum": str(alt / "raum.stl")}))
    vorher = Aufgabe(alt / "ergebnis" / "aufgabe_norm.json", 6.0).tri
    alt.rename(neu)
    assert np.array_equal(Aufgabe(neu / "ergebnis" / "aufgabe_norm.json", 6.0).tri, vorher)
