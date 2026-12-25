# Urheber: Tristan Glas, © 2026
"""Werkstoffdatenbank: mitgelieferte Werte, Speichern, Prüfen, Austauschen."""
import copy
import json
import re
from pathlib import Path

import pytest

from myzel import fertigung, werkstoffe
from myzel.app import pruefung, server
from myzel.ermuedung import GRUPPEN, OHNE, Ermuedung
from test_app import KRAGARM, _Scheinfenster, dienst  # noqa: F401

ALLE = werkstoffe.mitgeliefert()
EIGEN = dict(name="Mein Stahl", gruppe="stahl", E=205000, nu=0.29, rho=7.8e-6, Rp=500, Rm=650)
# E in GPa und Dichte in g/cm³, dazwischen muss jeder Werkstoff der Gruppe liegen
BEREICH = dict(stahl=(200, 215, 7.6, 7.9), rostfrei=(190, 220, 7.6, 8.1), stahlguss=(195, 215, 7.6, 8.1), gjs=(155, 180, 6.9, 7.3), gjm=(160, 200, 7.1, 7.5), gjl=(75, 145, 7.0, 7.4),
               al=(68, 75, 2.6, 2.9), alguss=(65, 83, 2.6, 2.9), alsi_druck=(60, 80, 2.6, 2.7), titan=(100, 120, 4.4, 4.6), metalldruck=(180, 215, 7.8, 8.4), mg=(43, 46, 1.7, 1.9),
               cu=(90, 130, 7.4, 9.0), pa12=(1.2, 2.0, 0.9, 1.05), kunststoff=(0.5, 13, 0.85, 2.3))


def test_mitgelieferte_werte():
    namen = [w["name"].lower() for w in ALLE]
    assert len(ALLE) >= 200 and len(set(namen)) == len(namen) and {w["gruppe"] for w in ALLE} == set(GRUPPEN) - {"sonst"}
    for w in ALLE:
        n = w["name"]
        assert werkstoffe.pruefe(w) == w, n                     # nichts fehlt, nichts Unbekanntes, nichts verändert sich beim Prüfen
        e0, e1, r0, r1 = BEREICH[w["gruppe"]]
        assert e0 <= w["E"] / 1e3 <= e1 and r0 <= w["rho"] * 1e6 <= r1 and w["nu"] > 0.2, n
        assert w["quelle"] and all(q.startswith("https://") and " " not in q for q in w["quelle"]) and w["art"] and w["hinweis"], n
        assert w["verfahren"] and set(w["verfahren"]) <= set(fertigung.VERFAHREN), n
        for v in w["verfahren"]:                                # die Gruppe lässt jedes Verfahren zu, das am Werkstoff steht
            assert fertigung.passt(v, dict(gruppe=w["gruppe"])), (n, v)


def test_alte_namen_bleiben():
    """Projekte aus früheren Fassungen finden ihren Werkstoff noch."""
    for n in ("EN-GJS-450-18", "EN-GJS-500-14", "EN-GJL-250", "G20Mn5", "S355J2", "42CrMo4 +QT", "1.4404 (316L)", "EN AC-42100 T6", "EN AC-46000 (Druckguss)", "EN AW-6082 T6",
              "EN AW-7075 T6", "AlSi10Mg (L-PBF)", "Ti-6Al-4V", "PA12 (SLS)"):
        assert werkstoffe.finde(n), n
    w = werkstoffe.finde("EN-GJS-450-18")
    assert (w["E"], w["nu"], w["rho"], w["Rp"], w["Rm"], w["A"]) == (169000, 0.275, 7.1e-6, 350, 450, 18)


@pytest.mark.parametrize("w", ALLE, ids=lambda w: w["name"])
def test_jeder_werkstoff_ist_rechenbar(w):
    d = copy.deepcopy(KRAGARM)
    d["werkstoff"] = werkstoffe.fuer_projekt(w)
    assert not [m for m in pruefung.pruefe(d) if m["art"] == "fehler"]
    d["lasten"][0]["R"] = 0
    f = [m["text"] for m in pruefung.pruefe(d) if m["art"] == "fehler"]
    if w["gruppe"] in OHNE:
        assert len(f) == 1 and "Wechselfestigkeit" in f[0] and w["name"] in f[0]
        d["werkstoff"]["sigma_w"] = 0.2 * w["Rm"]
        assert not [m for m in pruefung.pruefe(d) if m["art"] == "fehler"]
    else:
        assert not f
    e = Ermuedung(d["werkstoff"])
    assert 0.05 * w["Rm"] < e.sw < 0.55 * w["Rm"]
    for v in ("frei", *w["verfahren"]):
        d["fertigung"] = dict(verfahren=v, zug="auto")
        assert not any("nicht üblich" in m["text"] for m in pruefung.pruefe(d)), v


def test_pruefen():
    p = werkstoffe.pruefe
    w = p({**EIGEN, "name": "  Mein \n Stahl ", "boese": 1, "herkunft": "eigen", "quelle": " Prüfzeugnis 12 ", "verfahren": ["frei", "fraesen3", "zaubern"], "A": ""})
    assert w["name"] == "Mein Stahl" and w["quelle"] == ["Prüfzeugnis 12"] and w["verfahren"] == ["fraesen3"] and not {"boese", "herkunft", "A"} & set(w)
    w = p({**EIGEN, "stufen": [dict(bis=100, Rp=400, Rm=600), dict(bis="16", Rp=520, Rm=700, A=12)]})
    assert [s["bis"] for s in w["stufen"]] == [16, 100] and (w["Rp"], w["Rm"], w["A"]) == (520, 700, 12)
    for falsch, wort in ((dict(name=" "), "Namen"), (dict(name="x" * 61), "lang"), (dict(gruppe="holz"), "Werkstoffgruppe"), (dict(gruppe=None), "Werkstoffgruppe"), (dict(E=0), "E-Modul"), (dict(E="viel"), "E-Modul"),
                         (dict(E=float("nan")), "E-Modul"), (dict(E=None), "E-Modul"), (dict(rho=7.8), "Dichte"), (dict(nu=0.5), "Querkontraktion"), (dict(nu=None), "Querkontraktion"),
                         (dict(Rp=700), "unter der Streckgrenze"), (dict(sigma_w=651), "Wechselfestigkeit"), (dict(stufen=[dict(Rp=1, Rm=2)]), "Dicke"), (dict(stufen=[dict(bis=5, Rp=1)]), "Zugfestigkeit fehlt"),
                         (dict(stufen=[dict(bis=5, Rp=1, Rm=2)] * 2), "selben Dicke"), (dict(stufen=[dict(bis=5, Rp=3, Rm=2)]), "unter der Streckgrenze"), (dict(stufen="x"), "Dickenstufen")):
        with pytest.raises(ValueError, match=wort):
            p({**EIGEN, **falsch})
    with pytest.raises(ValueError):
        p("kein Eintrag")


def test_speichern(tmp_path):
    D = lambda: werkstoffe.Datenbank(tmp_path)  # noqa: E731
    da = lambda n: werkstoffe.finde(n, D().liste())  # noqa: E731
    d, n0 = D(), len(ALLE)
    assert len(d.liste()) == n0 and not (tmp_path / werkstoffe.DATEI).exists()
    assert d.sichere(EIGEN) == "Mein Stahl" and da("Mein Stahl")["herkunft"] == "eigen" and len(D().liste()) == n0 + 1
    with pytest.raises(ValueError, match="gibt es schon"):
        d.sichere({**EIGEN, "name": "mein stahl"})
    with pytest.raises(ValueError, match="gibt es schon"):
        d.sichere({**EIGEN, "name": "s355j2"}, "Mein Stahl")
    d.sichere({**EIGEN, "name": "Unser Stahl", "Rp": 480}, "Mein Stahl")
    assert da("Mein Stahl") is None and da("Unser Stahl")["Rp"] == 480
    # Mitgeliefertes ändern, unter neuem Namen sichern, zurücksetzen
    s = werkstoffe.finde("S355J2")
    d.sichere({**s, "E": 206000}, "S355J2")
    assert da("S355J2")["original"]["E"] == 210000 and "original" not in da("S235JR")
    assert da("S355J2")["herkunft"] == "geaendert" and da("S355J2")["E"] == 206000 and len(D().liste()) == n0 + 1
    d.sichere({**s, "name": "S355J2 Lager 7"}, "S355J2")
    assert da("S355J2")["E"] == 206000 and da("S355J2 Lager 7")["herkunft"] == "eigen"
    d.loesche("S355J2")
    assert da("S355J2") == dict(s, herkunft="mitgeliefert")
    d.sichere({**s, "E": 206000}, "S355J2")
    d.sichere(s, "S355J2")                                      # von Hand auf die alten Werte zurück
    assert da("S355J2")["herkunft"] == "mitgeliefert"
    for n, wort in (("S355J2", "nicht löschen"), ("Gibt es nicht", "gibt es nicht")):
        with pytest.raises(ValueError, match=wort):
            d.loesche(n)
    # Weitergeben
    datei, e = d.ausgabe(), werkstoffe.Datenbank(tmp_path / "..")
    e = werkstoffe.Datenbank(_ordner(tmp_path / "zwei"))
    e.sichere({**EIGEN, "name": "unser stahl", "Rp": 1})
    assert e.einlesen(datei) == dict(neu=2, schlecht=[]) and werkstoffe.finde("Unser Stahl", e.liste())["Rp"] == 480 and len(e.eigene) == 2
    r = e.einlesen(json.dumps([EIGEN, {**EIGEN, "name": "Halb", "Rm": None}]).encode("utf-8-sig"))
    assert r["neu"] == 1 and "Zugfestigkeit" in r["schlecht"][0]
    for roh in (b"", b"{}", b"[]", b"\xff\xfe", b'{"werkstoffe": 3}', b"[" * 100000):
        with pytest.raises(ValueError):
            e.einlesen(roh)
    assert len(e.eigene) == 3


def _ordner(p):
    p.mkdir()
    return p


def test_kaputte_datei_haelt_nichts_auf(tmp_path):
    f = tmp_path / werkstoffe.DATEI
    f.write_text("{halb geschrieben", encoding="utf-8")
    d = werkstoffe.Datenbank(tmp_path)
    assert d.meldung and len(d.liste()) == len(ALLE) and (tmp_path / "werkstoffe_nicht_lesbar_1.json").read_text() == "{halb geschrieben"
    assert werkstoffe.Datenbank(tmp_path).meldung is None       # nur einmal melden
    f.write_text(json.dumps([EIGEN, dict(name="Rest")]), encoding="utf-8")
    d = werkstoffe.Datenbank(tmp_path)
    assert "_2.json" in d.meldung and [w["name"] for w in d.eigene] == ["Mein Stahl"]


def test_schreiben_misslingt(tmp_path, monkeypatch):
    """Volle Platte: der Speicher zeigt weiter das, was in der Datei steht."""
    d = werkstoffe.Datenbank(tmp_path)
    d.sichere(EIGEN)
    monkeypatch.setattr(werkstoffe.os, "replace", lambda *a: (_ for _ in ()).throw(OSError("voll")))
    with pytest.raises(OSError):
        d.loesche("Mein Stahl")
    assert werkstoffe.finde("Mein Stahl", d.liste())


def test_ueber_den_server(dienst, tmp_path):  # noqa: F811
    ruf = lambda weg, d: (lambda c, a: (c, json.loads(a)))(*dienst(weg, d))  # noqa: E731
    name = lambda r, n: werkstoffe.finde(n, r["werkstoffe"])  # noqa: E731
    s = json.loads(dienst("api/start")[1])
    assert len(s["werkstoffe"]) == len(ALLE) and s["werkstoffmeldung"] is None and s["wechsel"]["stahl"] == dict(fw=0.45) and set(s["gruppen"]) == set(GRUPPEN)
    c, r = ruf("api/werkstoff", dict(werkstoff=EIGEN))
    assert c == 200 and r["name"] == "Mein Stahl" and name(r, "Mein Stahl")["herkunft"] == "eigen"
    c, r = ruf("api/werkstoff", dict(werkstoff={**EIGEN, "Rm": 1}, alt="Mein Stahl"))
    assert c == 400 and "Streckgrenze" in r["fehler"]
    c, r = ruf("api/werkstoff", dict(werkstoff={**werkstoffe.finde("EN-GJS-450-18"), "Rp": 300}, alt="EN-GJS-450-18"))
    assert c == 200 and name(r, "EN-GJS-450-18")["herkunft"] == "geaendert"
    p = json.loads(dienst("api/beispiel", {})[1])["projekt"]["aufgabe"]["werkstoff"]
    assert p["Rp"] == 300 and p["sigma_zul"] == 200 and p["verfahren"] and not {"quelle", "hinweis", "stufen", "herkunft"} & set(p)
    datei = dienst("api/werkstoffe")[1]
    assert len(json.loads(datei)["werkstoffe"]) == 2
    c, r = ruf("api/werkstoff_weg", dict(name="EN-GJS-450-18"))
    assert c == 200 and name(r, "EN-GJS-450-18")["Rp"] == 350
    assert ruf("api/werkstoff_weg", dict(name="EN-GJS-450-18"))[0] == 400
    c, r = ruf("api/werkstoffe", json.loads(datei))
    assert c == 200 and r["neu"] == 2 and name(r, "EN-GJS-450-18")["Rp"] == 300
    # mit den Dateifenstern des Systems
    f = dienst.server.fenster = _Scheinfenster()
    f.waehle = lambda art=None: f.offen
    dialog = lambda art: json.loads(dienst("api/dialog?nr=" + json.loads(dienst("api/dialog", dict(art=art))[1])["nr"])[1])  # noqa: E731
    assert dialog("werkstoffe_sichern")["wert"] is None and dialog("werkstoffe_holen")["wert"] is None and f.vorschlag == server.WERKSTOFFDATEI
    f.sicher = tmp_path / "Meine Werkstoffe"
    assert dialog("werkstoffe_sichern")["wert"].endswith("Meine Werkstoffe.json")
    f.offen = tmp_path / "Meine Werkstoffe.json"
    assert dialog("werkstoffe_holen")["wert"]["neu"] == 2
    f.offen.write_text("nein")
    assert "keine Werkstoffdatei" in dialog("werkstoffe_holen")["fehler"]


def test_projekt_merkt_sich_nur_was_rechnet():
    """Angaben, die gerade nichts bewirken, machen ein Ergebnis nicht alt."""
    a = copy.deepcopy(KRAGARM)
    b = copy.deepcopy(a)
    b["werkstoff"].update(verfahren=["sandguss"], sigma_w=100, dicke=40)
    assert server._inhalt(a) == server._inhalt(b)
    for d in (a, b):
        d["lasten"][0]["R"] = 0
    assert server._inhalt(a) != server._inhalt(b)
    a["werkstoff"]["sigma_w"] = 100
    assert server._inhalt(a) == server._inhalt(b)


def test_passt():
    p = fertigung.passt
    assert p("sandguss", dict(gruppe="gjs")) and not p("druckguss", dict(gruppe="gjs")) and p("druckguss", dict(gruppe="gjs", verfahren=["druckguss"]))
    assert not p("sandguss", dict(gruppe="gjs", verfahren=["fraesen3"])) and p("frei", dict(gruppe="gjs", verfahren=["fraesen3"])) and p("sls", dict(gruppe="sonst")) and p("sls", {})


def test_oberflaeche_nimmt_dieselben_felder():
    """stoffe.js schreibt einen Eintrag ins Projekt, werkstoffe.fuer_projekt tut dasselbe für das Beispiel."""
    js = (Path(server.__file__).parent / "web" / "stoffe.js").read_text(encoding="utf-8")
    feld = re.search(r"const RECHNET = \[(.*?)\]", js).group(1)
    assert tuple(re.findall(r"'(\w+)'", feld)) == tuple(werkstoffe.RECHNET)
