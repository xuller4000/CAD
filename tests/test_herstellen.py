# Urheber: Tristan Glas, © 2026
"""Aufträge schreiben vollständige Dateien, räumen nach Fehlern auf und laufen über den Server im eigenen Prozess."""
import json
import zipfile

import numpy as np
import pytest
from test_gussform import STOFF, lasche

from myzel import gussform, herstellen


@pytest.fixture
def ordner(tmp_path, monkeypatch):
    o = tmp_path / "ergebnis"
    o.mkdir()
    (o / "bauteil.stl").write_bytes(b"x")
    P, b = lasche()
    art = dict(verfahren="sandguss", zug=[0, 0, 1.0])
    monkeypatch.setattr(gussform, "fertigung_von", lambda _: art)
    monkeypatch.setattr(gussform, "lade", lambda _: (P, b, dict(STOFF["gjs"])))
    return o, art


def lies(o, art):
    z = o.parent / "herstellung" / art
    return z, json.loads((z / "auftrag.json").read_text(encoding="utf-8")), json.loads((z / "bild.json").read_text(encoding="utf-8"))


def test_form(ordner):
    o, _ = ordner
    herstellen.auftrag(o, o.parent / "herstellung" / "form", "form", dict(step=False, schwindmass=1.0))
    z, d, b = lies(o, "form")
    assert d["marke"] == herstellen.marke(o) and [t["art"] for t in d["teile"]] == [t["art"] for t in b["teile"]] and {"unten", "oben"} <= {t["art"] for t in d["teile"]}
    with zipfile.ZipFile(z / "form_stl.zip") as f:
        assert len(f.namelist()) == len(d["teile"]) and all(n.endswith(".stl") for n in f.namelist())
    assert sorted(p.name for p in z.iterdir()) == ["auftrag.json", "bild.json", "form_stl.zip"]


@pytest.mark.parametrize("verfahren,teil", [("sandguss", "modell_oben"), ("kokillenguss", "unten")])
def test_fraesen(ordner, verfahren, teil):
    o, art = ordner
    art["verfahren"] = verfahren
    herstellen.auftrag(o, o.parent / "herstellung" / "fraesen", "fraesen", dict(teil=teil, guete="grob"), "Prüfstück")
    z, d, b = lies(o, "fraesen")
    p = {q["titel"]: q for q in d["punkte"]}
    assert p["Gegenprobe"]["gut"], p["Gegenprobe"]
    assert len(b["spannungen"]) == len(d["spannungen"]) == 1 and len(b["spannungen"][0]["bahn"]["von"]) == len(d["spannungen"][0]["gaenge"]) + 1
    for k in ("iso", "siemens", "heidenhain", "grbl"):
        with zipfile.ZipFile(z / f"fraesen_{k}.zip") as f:
            assert "Einrichteblatt.txt" in f.namelist() and len(f.namelist()) == 2 + (1 if k != "grbl" else len({g["werkzeug"] for g in d["spannungen"][0]["gaenge"]})) or k == "grbl" and len(f.namelist()) > 3


@pytest.mark.parametrize("wahl,datei", [(dict(teil="modell_unten", weg="fdm"), "druck.gcode"), (dict(teil="bauteil", weg="lpbf"), "druck.cli"), (dict(teil="bauteil", weg="sls"), "druck.cli"), (dict(teil="oben"), "druck.cli")])
def test_drucken(ordner, wahl, datei):
    o, _ = ordner
    herstellen.auftrag(o, o.parent / "herstellung" / "drucken", "drucken", wahl)
    z, d, b = lies(o, "drucken")
    assert {datei, "druck.3mf"} <= {f["name"] for f in d["dateien"]} and all(p["gut"] is not False or p["titel"] == "Bauraum" for p in d["punkte"])
    assert ("bahn" in b) == (datei == "druck.gcode")
    if "bahn" in b:
        assert len(b["bahn"]["von"]) == len(b["bahn"]["hoehe"]) + 1 and np.all(np.diff(b["bahn"]["hoehe"]) > 0)


def test_fehler_laesst_altes_stehen(ordner):
    o, art = ordner
    art["verfahren"] = "feinguss"
    z = o.parent / "herstellung" / "drucken"
    z.mkdir(parents=True)
    (z / "auftrag.json").write_text("{}")
    with pytest.raises(ValueError, match="gibt es"):
        herstellen.auftrag(o, z, "drucken", dict(teil="modell_unten"))
    assert [p.name for p in z.parent.iterdir()] == ["drucken"] and (z / "auftrag.json").read_text() == "{}"


def test_angebot():
    from myzel.fertigung import VERFAHREN
    for v in [*VERFAHREN, None]:
        a = herstellen.angebot(v)
        assert a[a["vor"]] and set(a) == {"vor", *herstellen.ARTEN} and all(t == "bauteil" or t in gussform.NAMEN for k in herstellen.ARTEN for t in a[k])
