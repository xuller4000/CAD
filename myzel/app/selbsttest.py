# Urheber: Tristan Glas, © 2026
"""python -m myzel selbsttest [ordner]: prüft auf diesem Rechner Kern, Löser, Server und einen ganzen Rechenlauf wie aus der Oberfläche."""
import gzip
import json
import shutil
import sys
import tempfile
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path


def main(args=()):
    try:
        if args:
            Path(args[0]).mkdir(parents=True, exist_ok=True)
        return _pruefe(args)
    except BaseException:
        import traceback
        with open(Path(args[0]) / "selbsttest.log" if args else Path.home() / "myzel_selbsttest.log", "a", encoding="utf-8") as f:
            for ziel in (f, sys.stderr):
                if ziel:
                    traceback.print_exc(file=ziel)
        return 1                                                # nicht weiterreichen: das Windows-Programm zeigt sonst ein Meldungsfenster und wartet auf einen Klick


def _pruefe(args):
    t0 = time.time()
    log = open(Path(args[0]) / "selbsttest.log" if args else Path.home() / "myzel_selbsttest.log", "w", encoding="utf-8", buffering=1)

    def sag(s):
        for ziel in (sys.stdout, log):                          # im Windows-Programm gibt es keine Konsole
            if ziel:
                print(f"{time.time() - t0:6.1f} s  {s}", file=ziel, flush=True)
    from .. import direkt, kern
    from . import server
    sag(f"Rechenkern {Path(kern.lib._name).name}, Direktlöser {direkt.art() or 'SuperLU'}")
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
        ordner = Path(args[0]) if args else Path(tmp)
        s = server.mach_server(ordner / "Prüf Ördner")          # Umlaute und Leerzeichen im Pfad gehören dazu
        threading.Thread(target=s.serve_forever, daemon=True).start()
        basis = s.adresse.split("#")[0]

        def hol(weg, inhalt=None, roh=False, token=s.token):
            d = inhalt if inhalt is None or isinstance(inhalt, bytes) else json.dumps(inhalt).encode()
            r = urllib.request.Request(basis + "api/" + weg, d, {"X-Myzel": token})
            with urllib.request.build_opener(urllib.request.ProxyHandler({})).open(r, timeout=300) as a:
                b = a.read()
            return b if roh else json.loads(b)
        try:
            hol("start", token="falsch")
            raise SystemExit("FEHLER: Server lässt fremde Anfragen durch")
        except urllib.error.HTTPError as e:
            assert e.code == 403
        for f in ("", "app.js", "ansicht.js", "aufbau.js", "herstellen.js", "kos.js", "kosten.js", "mess.js", "stoffe.js", "teile.js", "app.css", "zeichen.svg"):
            with urllib.request.build_opener(urllib.request.ProxyHandler({})).open(basis + f, timeout=20) as a:
                assert len(a.read()) > 300, f
        d = hol("beispiel", {})
        p = d["projekt"]
        assert len(p["bohrungen"]) == 3 and not [m for m in d["meldungen"] if m["art"] == "fehler"], d["meldungen"]
        sag(f"Server und Beispiel in Ordnung, Projekt „{d['name']}“")
        w = hol("werkstoff", dict(werkstoff={**{k: v for k, v in hol("start")["werkstoffe"][0].items() if k != "herkunft"}, "name": "Prüfwerkstoff ß"}))
        assert w["name"] == "Prüfwerkstoff ß" and len(w["werkstoffe"]) > 200 and len(hol("werkstoff_weg", dict(name=w["name"]))["werkstoffe"]) == len(w["werkstoffe"]) - 1
        sag(f"Werkstoffdatenbank mit {len(w['werkstoffe']) - 1} Einträgen in Ordnung")
        # ein Lauf, der alle Nachweise mitnimmt: Sandguss, FKM, Wechsellast und Knicken
        p["stufe"] = "entwurf"
        p["aufgabe"].update(fertigung=dict(verfahren="sandguss"), knicken=3, fkm=dict(an=True), ermuedung=dict(folgen="mittel", inspektion=True, geprueft="ja"))
        for l in p["aufgabe"]["lasten"]:
            l.update(R=-1, kraft=[0.6 * k for k in l["kraft"]])
        fehler = [m["text"] for m in hol("projekt", p)["meldungen"] if m["art"] == "fehler"]
        assert not fehler, fehler
        hol("rechnen", {})
        ab, bilder, phase = 0, 0, None
        while True:
            r = hol(f"stand?ab={ab}")
            ab = r["n"]
            for z in r["zeilen"]:
                bilder += "vorschau" in z
                if z.get("phase", phase) != phase:
                    phase = z["phase"]
                    sag(f"{100 * z['anteil']:3.0f} %  {z['phase']}")
                if "fehler" in z:
                    sag((s.werkstatt.pfad() / "ergebnis" / "rechnung.log").read_text(encoding="utf-8", errors="replace")[-4000:])
                    raise SystemExit("FEHLER: " + z["fehler"])
            if r["zustand"] != "rechnet":
                break
            time.sleep(0.5)
        assert r["zustand"] == "fertig" and bilder > 3, (r["zustand"], bilder)
        e = hol("ergebnis")["ergebnis"]
        k = hol("kosten", {**p, "kosten": dict(menge=500, lose=1)})
        assert len(k["verfahren"]) > 2 and abs(k["masse"] / e["masse"] - 1) < 0.02 and all(r["von"] < r["stueck"] < r["bis"] for r in k["verfahren"]) and all(abs(sum(sum(p["teile"].values()) for p in r["posten"]) / r["hk"] - 1) < 1e-6 for r in k["verfahren"]), k["masse"]
        assert "Sandguss;Herstellkosten" in hol("datei?name=kostenblatt.csv", roh=True).decode("utf-8-sig")
        sag(f"Kosten für {len(k['verfahren'])} Verfahren gerechnet, {k['verfahren'][0]['titel']} {k['verfahren'][0]['stueck']:.2f} € je Stück")
        endungen = {Path(q["name"]).suffix for q in e["dateien"]}
        assert endungen == {".step", ".stl", ".inp", ".html"}, endungen
        assert 0.3 < e["masse"] < 1.5 and e["nachweis"][-1]["max"] < 2 * e["grenze"], (e["masse"], e["nachweis"][-1]["max"])
        assert e["fertigung"]["verfahren"] == "sandguss" and len(e["fertigung"]["punkte"]) > 4 and e["nachweis"][-1]["ermuedung"] and e["nachweis"][-1]["fkm"]["nutzung"] > 0 and e["knicken"], sorted(e)
        sag("Fertigung: " + ", ".join(f"{q['titel']} {q['wert']}" for q in e["fertigung"]["punkte"]))
        assert json.loads(hol("ergebnisnetz", roh=True))["s"]
        pdf = hol("datei?name=fkm.pdf", roh=True)
        assert pdf[:5] == b"%PDF-" and len(pdf) > 2e5, pdf[:200]
        sag(f"FKM-Bericht als PDF, {len(pdf) / 1e6:.1f} MB")
        w = hol("verlauf")["bilder"]
        assert len(w) == bilder and [b["nr"] for b in w] == list(range(1, bilder + 1)) and w[-1]["plus"] is not None, w[-3:]
        fertig = e["masse"] * 1e3
        # Der dritte Anfang startet absichtlich mit 1,6-facher Masse, am Kragarm ist das gut das Doppelte des fertigen Teils
        assert abs(w[-1]["masse"] / fertig - 1) < 0.03 and all(0.2 < b["masse"] / fertig < 3 for b in w), (fertig, [b["masse"] for b in w])
        assert json.loads(gzip.decompress(hol(f"bild?nr={bilder}", roh=True)))["neu"]["d"]
        for q in e["dateien"]:
            assert len(hol("datei?name=" + urllib.parse.quote(q["name"]), roh=True)) == q["groesse"] > 1000
        # die geschriebene STEP muss sich wieder öffnen lassen und dieselbe Masse haben
        from ..ablauf import volumen
        from ..aufgabe import lade_netz
        masse = volumen(lade_netz(Path(e["ordner"]) / "bauteil.step")) * p["aufgabe"]["werkstoff"]["rho"]
        assert abs(masse / e["masse"] - 1) < 0.01, (masse, e["masse"])
        # Form, Fräsprogramm und Druckdaten, jeweils im eigenen Prozess wie aus der Oberfläche
        for art, wahl, soll in (("form", {}, {"form_stl.zip", "unten.step", "oben.step"}), ("fraesen", dict(teil="modell_unten", guete="grob"), {f"fraesen_{k}.zip" for k in ("iso", "siemens", "heidenhain", "grbl")}), ("drucken", dict(teil="bauteil", weg="fdm"), {"druck.gcode", "druck.3mf"})):
            t = time.time()
            hol("herstellen", dict(art=art, wahl=wahl))
            while (h := hol("herstellung"))["auftrag"]["laeuft"]:
                assert time.time() - t < 1500, h["auftrag"]
                time.sleep(0.5)
            assert not h["auftrag"]["fehler"], h["auftrag"]
            f = h["fertig"][art]
            assert {q["name"] for q in f["dateien"]} == soll and not [q for q in f["punkte"] if q["gut"] is False and q["titel"] in ("Gegenprobe", "Material im Teil", "STEP")], (f["dateien"], f["punkte"])
            for q in f["dateien"]:
                assert len(hol(f"datei?name=herstellung/{art}/{q['name']}", roh=True)) == q["groesse"] > 1000
            assert len(hol(f"herstellungsbild?art={art}", roh=True)) > 1e4
            sag(f"Herstellung, {art} in {time.time() - t:.0f} s: " + ", ".join(f"{q['titel']} {q['wert']}" for q in f["punkte"]))
        # das ganze Projekt als eine Datei: weg damit, wieder öffnen, alles noch da
        roh = hol("projektdatei", roh=True)
        assert hol("projektdatei?name=nochmal.mycel", roh)["name"] == d["name"], "gleicher Inhalt soll kein zweites Projekt werden"
        vorher = hol("oeffnen", dict(name=d["name"]))
        shutil.rmtree(s.werkstatt.pfad())
        neu = hol("projektdatei?name=Wieder%20da.mycel", roh)
        assert neu["name"] == "Wieder da" and neu["projekt"] == vorher["projekt"] and neu["ergebnis"]["masse"] == e["masse"] and not neu["ergebnis"]["veraltet"] and neu["ergebnis"]["dateien"] == vorher["ergebnis"]["dateien"]
        assert json.loads(hol("ergebnisnetz", roh=True))["s"]
        sag(f"Projekt als Mycel-Datei gesichert und wieder geöffnet, {len(roh) / 1e6:.1f} MB")
        s.shutdown()
        sag(f"Entwurf {e['masse']:.3f} kg, Spitze {e['nachweis'][-1]['max']:.0f} von {e['grenze']:.0f} MPa, STEP wieder eingelesen: {masse:.3f} kg")
    sag("ALLES IN ORDNUNG")
    return 0
