# Urheber: Tristan Glas, © 2026
"""Lokaler Server der Oberfläche. Nur 127.0.0.1, jede Anfrage braucht den Sitzungsschlüssel."""
import json
import math
import mimetypes
import os
import re
import secrets
import shutil
import socketserver
import subprocess
import sys
import threading
import time
import traceback
import unicodedata
import urllib.parse
import urllib.request
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import numpy as np

from .. import __version__, ermuedung, femdatei, fertigung, fkm, fkmbericht, kosten, werkstoffe
from ..aufgabe import fensterplan
from . import projektdatei
from .pruefung import pruefe

WEB = Path(__file__).parent / "web"
BEISPIEL = Path(__file__).parent.parent / "aufgaben"
WERKSTOFFDATEI = "Myzel Werkstoffe.json"
# Ein Bericht aus einer fremden Mycel-Datei darf sich zeigen, aber nichts nachladen und die Oberfläche nicht ansprechen
BERICHT = dict(Content_Security_Policy="default-src 'none'; script-src 'unsafe-inline'; style-src 'unsafe-inline'; img-src data: blob:; form-action 'none'; sandbox allow-scripts")
STANDARD = "EN-GJS-450-18"                                      # Werkstoff des Beispiels


NAMEN_HERSTELLUNG = {"form_stl.zip": "Form STL", "unten.step": "Unterteil", "oben.step": "Oberteil", "fraesen_iso.zip": "Fräsen ISO", "fraesen_siemens.zip": "Fräsen Siemens", "fraesen_heidenhain.zip": "Fräsen Heidenhain",
                     "fraesen_grbl.zip": "Fräsen GRBL", "druck.gcode": "Druck", "druck.3mf": "Druck", "druck.cli": "Schichten"}


def _gruppe(a):
    """Ältere Projekte kennen die Werkstoffgruppe noch nicht: aus dem Namen ergänzen."""
    w = a["werkstoff"]
    if not w.get("gruppe"):
        v = werkstoffe.finde(w.get("name"))
        if v:
            w["gruppe"] = v["gruppe"]
            w.setdefault("Rm", v["Rm"])


def sauberer_name(s):
    s = re.sub(r"[^\w\- ]+", "_", unicodedata.normalize("NFC", s)).strip(" ._")[:60].rstrip(" ._")    # der Mac liefert Umlaute zerlegt
    if s.upper().split(".")[0] in {"CON", "PRN", "AUX", "NUL"} | {f"{a}{i}" for a in ("COM", "LPT") for i in range(1, 10)}:
        s += "_"
    return s or "Projekt"


def _json(x):
    """Browser lesen kein NaN: solche Werte gehen als null hinaus."""
    try:
        return json.dumps(x, ensure_ascii=False, allow_nan=False).encode("utf-8")
    except ValueError:
        def rein(v):
            if isinstance(v, dict):
                return {k: rein(w) for k, w in v.items()}
            if isinstance(v, (list, tuple)):
                return [rein(w) for w in v]
            return None if isinstance(v, float) and not math.isfinite(v) else v
        return json.dumps(rein(x), ensure_ascii=False).encode("utf-8")


def _leicht(p):
    """So leicht wie möglich? Sonst gilt das Zielgewicht. Ältere Projekte hatten eine Startmasse, auch die sollten leicht werden."""
    p.pop("anteil", None)
    if not p.get("leicht", True) and "ziel" not in p:
        p["leicht"] = True
    return bool(p.setdefault("leicht", True))


def _ringe(p):
    """Bis 1.9 trug die App bei jeder Bohrung eine feste Wand ein, meist 6 mm. Wo die noch unverändert steht, gilt jetzt die Vorgabe nach Verfahren und Durchmesser."""
    for a in p["aufgabe"]["anschluesse"] if not p.get("ringe") else ():
        if a["typ"] in ("lager", "last") and a.get("form") != "flaeche" and a.get("radius"):
            if a.get("wand") == max(1, math.floor(min(6, 0.4 * a["radius"] + 1.5) * 2 + 0.5) / 2):
                a["wand"] = None
    p["ringe"] = True


def _behalten(p):
    """In 1.10.0 hielt „Sperren“ den Raum vor der Fläche frei. Gemeint war, dass die Fläche stehen bleibt: Die gesperrten Flächen von damals bleiben jetzt stehen."""
    for a in p["aufgabe"]["anschluesse"] if not p.get("behalten") else ():
        if a["typ"] == "sperre":
            a["typ"] = "behalten"
    p["behalten"] = True


def rechenbefehl(*args):
    """Derselbe Rechner, als Unterprozess: im fertigen Programm die Programmdatei selbst, sonst python -m myzel."""
    kopf = [sys.executable] if getattr(sys, "frozen", False) else [sys.executable, "-m", "myzel"]
    return kopf + ["rechner", *map(str, args)]


class Lauf:
    """Ein laufender Rechenprozess. danach(gelungen) räumt den Ergebnisordner auf, bevor das Ende gemeldet wird."""

    def __init__(self, befehl, ordner, danach=lambda gelungen: None):
        self.zeilen, self.ordner, self.ende, self.danach, self.abbruch = [], ordner, None, danach, False
        umgebung = {**os.environ, "PYTHONIOENCODING": "utf-8", "PYTHONUTF8": "1"}
        if not getattr(sys, "frozen", False):
            umgebung["PYTHONPATH"] = os.pathsep.join([str(Path(__file__).parents[2]), umgebung.get("PYTHONPATH", "")]).rstrip(os.pathsep)
        extra = dict(creationflags=subprocess.CREATE_NO_WINDOW | subprocess.CREATE_NEW_PROCESS_GROUP) if os.name == "nt" else dict(start_new_session=True)
        self.p = subprocess.Popen(befehl, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, stdin=subprocess.DEVNULL, env=umgebung, **extra)
        self.anteil = 0.0
        self.faden = threading.Thread(target=self._lies, daemon=True)
        self.faden.start()

    def _lies(self):
        pfad, stelle, rest = self.ordner / "fortschritt.jsonl", 0, b""
        while True:
            code = self.p.poll()                                # vor dem Lesen fragen, sonst fehlt das Ende
            if pfad.is_file():
                with open(pfad, "rb") as f:
                    f.seek(stelle)
                    neu = f.read()
                stelle += len(neu)
                *zeilen, rest = (rest + neu).split(b"\n")
                for z in zeilen:
                    try:
                        self.zeilen.append(json.loads(z))
                        self.anteil = max(self.anteil, self.zeilen[-1].get("anteil") or 0)
                    except ValueError:                          # eine kaputte Zeile darf die Anzeige nicht anhalten
                        pass
            if code is not None:
                break
            time.sleep(0.2)
        letzte = next((z for z in reversed(self.zeilen) if "fertig" in z or "fehler" in z), None)
        ende = "fertig" if letzte and "fertig" in letzte else "abgebrochen" if self.abbruch else "fehler"
        if ende == "fehler" and letzte is None:
            self.zeilen.append(dict(fehler=f"Der Rechenprozess ist unerwartet beendet worden (Code {code}). Oft fehlt Arbeitsspeicher: "
                                           "andere Programme schließen oder die Stufe „Entwurf“ nehmen."))
        try:
            self.danach(ende == "fertig")
        finally:
            self.ende = ende

    def stopp(self):
        if self.p.poll() is None:
            self.abbruch = True
            if os.name == "nt":
                subprocess.run(["taskkill", "/F", "/T", "/PID", str(self.p.pid)], capture_output=True, creationflags=subprocess.CREATE_NO_WINDOW)
            else:
                import signal
                try:
                    os.killpg(self.p.pid, signal.SIGTERM)
                    self.p.wait(3)
                except subprocess.TimeoutExpired:
                    os.killpg(self.p.pid, signal.SIGKILL)
                except ProcessLookupError:
                    pass
            self.faden.join(10)


class Auftrag:
    """Form, Fräsprogramm oder Druckdaten in einem eigenen Prozess. Der Rechner und ein Auftrag dürfen nebeneinander laufen."""

    def __init__(self, projekt, art, ordner, ziel, wahl):
        import multiprocessing as mp

        from .. import feinform, herstellen
        self.projekt, self.art, self.text, self.fehler, self.ende, self.t = projekt, art, "Startet", None, False, time.time()
        c = mp.get_context("spawn")
        self.rohr, aus = c.Pipe(False)
        self.p = c.Process(target=feinform._drueben, args=(herstellen.auftrag, (str(ordner), str(ziel), art, wahl, projekt), aus), daemon=True)
        self.p.start()
        aus.close()
        threading.Thread(target=self._lies, daemon=True).start()

    def _lies(self):
        try:
            while True:
                was, wert = self.rohr.recv()
                if was == "text":
                    self.text = wert
                else:
                    self.fehler = wert if was == "fehler" else None
                    break
        except (EOFError, OSError):
            if self.fehler is None and not self.ende:
                self.fehler = "Der Rechenprozess ist unerwartet beendet worden. Oft fehlt Arbeitsspeicher: andere Programme schließen."
        self.p.join(5)
        self.ende = True

    def stopp(self):
        if not self.ende:
            self.ende, self.fehler = True, ""
            self.p.kill()

    def stand(self):
        return dict(art=self.art, text=self.text, sekunden=round(time.time() - self.t), laeuft=not self.ende, fehler=self.fehler or None)


class Werkstatt:
    """Projekte liegen als Ordner unter ~/Myzel, ein laufender Rechenprozess zur Zeit."""

    def __init__(self, ordner=None):
        self.ordner = Path(ordner or os.environ.get("MYZEL_ORDNER") or Path.home() / "Myzel")
        self.ordner.mkdir(parents=True, exist_ok=True)
        self.db = werkstoffe.Datenbank(self.ordner)
        self.offen, self.lauf, self.schloss = None, None, threading.RLock()
        self.netz, self.masse, self.kostenschloss, self.berichtschloss = {}, {}, threading.Lock(), threading.Lock()
        self.auftrag, self.auftragschloss = None, threading.Lock()
        self.inp = set()                                        # schon geprüfte Rechendateien: (Pfad, Stand)

    def pfad(self, name=None):
        name = name or self.offen or ""
        if name in ("", ".", "..") or set(name) & set('/\\:\0') or not (self.ordner / name / "projekt.json").is_file():
            raise FileNotFoundError("Projekt nicht gefunden")
        return self.ordner / name

    def rechnet(self, name):
        return bool(self.lauf and not self.lauf.ende and self.lauf.projekt == name)

    def projekte(self):
        aus = []
        for p in self.ordner.glob("*/projekt.json"):
            e = p.parent / "ergebnis" / "bauteil.json"
            d = dict(name=p.parent.name, zeit=p.stat().st_mtime)
            if e.is_file():
                try:
                    b = json.loads(e.read_text(encoding="utf-8"))
                    d.update(masse=b["masse"], bestanden=b["bestanden"])
                except (ValueError, KeyError):
                    pass
            aus.append(d)
        return sorted(aus, key=lambda d: -d["zeit"])

    def _netz(self, p):
        from .. import anlage
        from . import erkennen
        from .rechner import b64, netz_json
        q = p.stat()
        marke = p, q.st_mtime_ns, q.st_size
        if self.netz.get("marke") != marke:
            V, F, b = erkennen.lies(p)
            nr, L = anlage.liste(V, F)
            self.netz = dict(marke=marke, b=b, json=dict(netz_json(V, F), f=b64(nr, "<u4"), flaechen=L), tri=np.asarray(V, float)[np.asarray(F)])
        return self.netz

    def _werte(self, o, a):
        """Vorgaben des gewählten Verfahrens für Größe und Werkstoff dieses Teils."""
        f, nach = a.get("fertigung") or {}, {}
        if a.get("fkm"):                                        # zulässige Spannung und Beiwerte, noch ohne Größeneinfluss des Teils
            try:
                nach = dict(fkm=fkm.Statik(a["werkstoff"], a["fkm"], a.get("ermuedung")).beschreibung())
            except (KeyError, ValueError, TypeError, ZeroDivisionError):
                pass
        try:
            v = fertigung.lies({k: q for k, q in f.items() if k == "verfahren"}, a["werkstoff"], 1.0, self._netz(o / a["bauraum"])["tri"])
        except (KeyError, ValueError, TypeError):
            return nach
        nach["ringe"] = {q["name"]: round(v.auge(float(q["radius"])), 1) for q in a["anschluesse"] if q["typ"] != "frei" and q.get("form") != "flaeche" and isinstance(q.get("radius"), (int, float))}
        if v.zwang != "zug":                                    # nur wo Fenster in die Ringe passen, zeigt die Oberfläche den Schalter
            q = [q["name"] for q in a["anschluesse"] if q["name"] in nach["ringe"] and not q.get("halblaenge") and fensterplan(float(q["radius"]), float(q.get("laenge") or 0), float(q.get("wand") or nach["ringe"][q["name"]]), v.wand)]
            nach.update(dict(fenster=q) if q else {})
        return nach if v.frei else dict(**nach, wand=round(v.wand, 1), schraege=round(v.schraege, 1) if v.zwang == "zug" else None, radius=round(v.radius, 1), oeffnung=round(v.oeffnung, 1) or None, rz=v.rz, quelle=v.v["quelle"])

    def _meldungen(self, a, werte):
        """Eingabeprüfung samt dem, was erst mit der Größe des Teils feststeht."""
        aus, f = pruefe(a), a.get("fertigung") or {}
        try:
            soll = float(f.get("wand") or werte.get("wand") or 0)
            zu = [q["name"] for q in a["anschluesse"] if q["typ"] in ("lager", "last") and q.get("form") != "flaeche" and q.get("wand") and float(q["wand"]) < soll - 0.05]
        except (KeyError, ValueError, TypeError):
            return aus
        if zu:
            aus.append(dict(art="hinweis", schritt="anschluesse", text=f"Ring dünner, als das Verfahren kann ({soll:.1f} mm): ".replace(".", ",") + ", ".join(zu) + ". Ohne Eintrag wählt Myzel die Wand selbst."))
        return aus

    def db_antwort(self, **dazu):
        return dict(werkstoffe=self.db.liste(), **dazu)

    def _ordner(self, datei):
        """Neuer leerer Projektordner mit dem Namen der Datei."""
        basis = name = sauberer_name(Path(datei).stem)
        i = 2
        while (self.ordner / name).exists():
            name, i = f"{basis} {i}", i + 1
        (self.ordner / name).mkdir(parents=True)
        return self.ordner / name

    def neu(self, datei, inhalt):
        endung = Path(datei).suffix.lower()
        if endung not in (".step", ".stp", ".stl"):
            raise ValueError("Bitte eine STEP- oder STL-Datei wählen.")
        o = self._ordner(datei)
        name = o.name
        try:
            (o / f"bauraum{endung}").write_bytes(inhalt)
            n = self._netz(o / f"bauraum{endung}")
        except Exception as e:
            shutil.rmtree(o, ignore_errors=True)
            if "geschlossen" in str(e):
                raise ValueError("Der Körper in der Datei ist nicht geschlossen. Bitte als Volumenkörper exportieren.") from None
            raise ValueError(f"Die Datei ließ sich nicht lesen: {e}") from None
        d = dict(name=name, bauraum=f"bauraum{endung}", werkstoff={}, fertigung={}, anschluesse=[], lasten=[], knicken=3)      # Werkstoff, Nachweis und Fertigung legt der Mensch fest
        self._schreibe(o, dict(aufgabe=d, bohrungen=n["b"], stufe="standard", leicht=True, ringe=True, behalten=True))
        self.offen = name
        return self.lade(name)

    def projektdatei(self, name=None):
        """(Inhalt, Name) der .mycel-Datei eines Projekts."""
        o = self.pfad(name)
        p = json.loads((o / "projekt.json").read_text(encoding="utf-8"))
        w = werkstoffe.finde((p["aufgabe"]["werkstoff"].get("name") or "").replace(" (angepasst)", ""), self.db.eigene)
        return projektdatei.packe(o, p, bool(self.ergebnis(o.name)), [w] if w else []), o.name + projektdatei.ENDUNG

    def auspacken(self, datei, inhalt, pfad=None):
        """Eine .mycel-Datei öffnen. Liegt ihr Inhalt schon als Projekt da, geht dieses auf, sonst entsteht ein neues."""
        d = projektdatei.lies(inhalt)
        name = next((q.parent.name for q in sorted(self.ordner.glob("*/projekt.json")) if not self.rechnet(q.parent.name) and projektdatei.gleich(q.parent, d)), None)
        if not name:
            o = self._ordner(datei)
            try:
                projektdatei.packe_aus(o, d)
                for w in d["werkstoffe"]:                       # was hier schon einen Eintrag hat, bleibt unberührt
                    if isinstance(w, dict) and not werkstoffe.finde(w.get("name"), self.db.liste()):
                        self.db.sichere(w)
                self.lade(o.name)
            except Exception:
                shutil.rmtree(o, ignore_errors=True)
                raise ValueError("Die Datei ist beschädigt oder kein Projekt von Myzel.") from None
            name = o.name
        if pfad:
            self.merke_ablage(name, pfad)
        return self.lade(name)

    def merke_ablage(self, name, pfad):
        """Wohin das Projekt zuletzt gesichert oder woher es geöffnet wurde. Liegt neben dem Projekt, nicht darin: gehört nur zu diesem Rechner."""
        (self.pfad(name) / "ablage.json").write_text(json.dumps(dict(pfad=str(pfad), marke=projektdatei.marke(pfad))), encoding="utf-8")

    def ablage(self, name=None):
        """(Pfad oder None, noch so, wie Myzel sie zuletzt gesehen hat)"""
        try:
            a = json.loads((self.pfad(name) / "ablage.json").read_text(encoding="utf-8"))
            return Path(a["pfad"]), projektdatei.marke(a["pfad"]) == a["marke"]
        except (OSError, ValueError, KeyError, TypeError):
            return None, False

    def beispiel(self):
        d = json.loads((BEISPIEL / "kragarm.json").read_text(encoding="utf-8"))
        a = self.neu("Beispiel Kragarm.stl", (BEISPIEL / d["bauraum"]).read_bytes())
        p = a["projekt"]
        for q in d["anschluesse"]:
            q["sitz"] = 50000
        p["aufgabe"].update(anschluesse=d["anschluesse"], lasten=d["lasten"], werkstoff=werkstoffe.fuer_projekt(werkstoffe.finde(STANDARD, self.db.liste())), fertigung=dict(verfahren="frei"))
        self._schreibe(self.pfad(a["name"]), p)
        return self.lade(a["name"])

    def _schreibe(self, o, p):
        tmp = o / "projekt.neu"
        tmp.write_text(json.dumps(p, indent=1, ensure_ascii=False), encoding="utf-8")
        os.replace(tmp, o / "projekt.json")

    def lade(self, name):
        o = self.pfad(name)
        if not self.rechnet(name):                              # Myzel wurde mitten in einer Rechnung hart beendet
            _aufraeumen(o, (o / "ergebnis" / "ergebnisnetz.json").is_file())
        p = json.loads((o / "projekt.json").read_text(encoding="utf-8"))
        _gruppe(p["aufgabe"])
        _leicht(p)
        _ringe(p)
        _behalten(p)
        n = self._netz(o / p["aufgabe"]["bauraum"])
        self.offen = name
        w = self._werte(o, p["aufgabe"])
        return dict(name=name, projekt=p, netz=n["json"], meldungen=self._meldungen(p["aufgabe"], w), werte=w, ergebnis=self.ergebnis(name), rechnet=self.rechnet(name))

    def speichere(self, p, name=None):
        o = self.pfad(name)
        alt = json.loads((o / "projekt.json").read_text(encoding="utf-8"))
        p["aufgabe"]["bauraum"], p["bohrungen"] = alt["aufgabe"]["bauraum"], alt["bohrungen"]
        self._schreibe(o, p)
        e = self.ergebnis(name)
        w = self._werte(o, p["aufgabe"])
        return dict(meldungen=self._meldungen(p["aufgabe"], w), werte=w, veraltet=bool(e and e["veraltet"]))

    def rechnen(self, name=None):
        with self.schloss:
            if self.lauf and not self.lauf.ende:
                raise ValueError(f"Es läuft schon eine Rechnung, und zwar für „{self.lauf.projekt}“. Zwei zugleich wären zusammen langsamer als nacheinander.")
            o = self.pfad(name)
            p = json.loads((o / "projekt.json").read_text(encoding="utf-8"))
            _gruppe(p["aufgabe"])
            f = [m["text"] for m in pruefe(p["aufgabe"]) if m["art"] == "fehler"]
            if f:
                raise ValueError(f[0])
            ziel = None if _leicht(p) else p.get("ziel")
            if not _leicht(p) and not (isinstance(ziel, (int, float)) and 0 < ziel < 1e7):
                raise ValueError("Zielgewicht: Bitte eine Masse eintragen.")
            e = _beiseite(o)
            (o / "aufgabe.json").write_text(json.dumps(p["aufgabe"], indent=1, ensure_ascii=False), encoding="utf-8")
            self.lauf = Lauf(rechenbefehl(o / "aufgabe.json", e, "bauteil", p.get("stufe", "standard"), ziel or "leicht"), e, lambda gut: _aufraeumen(o, gut))
            self.lauf.projekt = o.name
        return dict(ok=True)

    def stand(self, ab):
        l = self.lauf
        if not l:
            return dict(zustand="leer", zeilen=[], n=0)
        z = l.zeilen[ab:ab + 500]
        ende, da = l.ende, ab + len(z)                          # erst fertig melden, wenn alle Zeilen drüben sind
        return dict(zustand=ende if ende and da >= len(l.zeilen) else "rechnet", zeilen=z, n=da, projekt=l.projekt)

    def protokoll(self, name=None):
        """Was der Rechenkern beim letzten Lauf geschrieben hat, Zeile für Zeile."""
        f = self.pfad(name) / "ergebnis" / "fortschritt.jsonl"
        aus = []
        for z in f.read_text(encoding="utf-8", errors="replace").splitlines() if f.is_file() else []:
            try:
                d = json.loads(z)
            except ValueError:                                  # die letzte Zeile wird gerade erst geschrieben
                continue
            aus += [d["text"]] if d.get("text") else []
        return aus

    def datei(self, name, projekt=None):
        """(Pfad, Name zum Sichern) einer Ergebnisdatei des Projekts. Kostenblatt, Rechenmodelle (fem_<Programm>) und FKM-Bericht entstehen erst beim Holen."""
        if name == "kostenblatt.csv":
            o = self.pfad(projekt)
            p = json.loads((o / "projekt.json").read_text(encoding="utf-8"))
            v, w = self.kosten(p, projekt)
            (o / name).write_text(kosten.tabelle(v, w, o.name), encoding="utf-8", newline="")
            return o / name, f"{o.name} Kosten.csv"
        if name.startswith("fem_") and name[4:] in femdatei.ENDUNG:
            o, titel = self.pfad(projekt), next(t for k, t, *_ in femdatei.PROGRAMME if k == name[4:])
            with self.berichtschloss:
                shutil.rmtree(o / "fem", ignore_errors=True)
                f = femdatei.exportiere(o / "ergebnis", name[4:], o / "fem", o.name)
            return f, f"{o.name} {titel}{f.suffix}"
        if name.startswith("herstellung/"):
            art, datei = (name.split("/") + ["", ""])[1:3]
            f = self.pfad(projekt) / "herstellung" / Path(art).name / Path(datei).name
            titel = NAMEN_HERSTELLUNG.get(f.name)
            if not titel or not f.is_file():
                raise FileNotFoundError("Datei nicht gefunden")
            return f, f"{f.parents[2].name} {titel}{f.suffix}"
        if name == "fkm.pdf":
            o = self.pfad(projekt)
            with self.berichtschloss:
                return fkmbericht.schreibe(o / "ergebnis", o / name, o.name), f"{o.name} FKM-Nachweis.pdf"
        f = self.pfad(projekt) / "ergebnis" / Path(name).name
        if f.suffix not in (".step", ".stl", ".inp", ".html", ".json") or not f.is_file():
            raise FileNotFoundError("Datei nicht gefunden")
        return f, f"{f.parents[1].name}{f.name.removeprefix('bauteil')}"

    def kosten(self, p, name=None):
        """(Vergleich der Verfahren, Werkstoff mit Preis). Gemessen am fertigen Teil. Der Preis kommt immer frisch aus der Datenbank."""
        o, a, k = self.pfad(name), p["aufgabe"], p.get("kosten") or {}
        zahl = lambda q, sonst: q if isinstance(q, (int, float)) and math.isfinite(q) and q > 0 else sonst  # noqa: E731
        w = a["werkstoff"]
        e = werkstoffe.finde((w.get("name") or "").replace(" (angepasst)", ""), self.db.liste()) or {}
        eigen = zahl(k.get("material"), None)
        preis = eigen or e.get("preis") or kosten.uebliches(w)
        w = {**w, "preis": preis, "preisart": e.get("preisart"), "preis_fest": bool(eigen or (e and e["herkunft"] != "mitgeliefert" and e.get("preis") and e["preis"] != (e.get("original") or {}).get("preis")))}
        stl = o / "ergebnis" / "bauteil.stl"
        with self.kostenschloss:                                # zwei Anfragen kurz nacheinander sollen das Teil nicht zweimal vermessen
            if not stl.is_file() or not self.ergebnis(name):
                raise ValueError("Kosten gibt es erst mit dem fertigen Teil.")
            marke = str(stl), stl.stat().st_mtime_ns
            if self.masse.get("marke") != marke:
                from ..aufgabe import lade_netz
                b = json.loads((o / "ergebnis" / "bauteil.json").read_text(encoding="utf-8"))
                self.masse = dict(marke=marke, F=kosten.merkmale(lade_netz(stl), json.loads((o / "aufgabe.json").read_text(encoding="utf-8")), (b.get("fertigung") or {}).get("zug")))
            F = self.masse["F"]
        v = kosten.vergleich(F, w, min(1e7, max(1, zahl(k.get("menge"), 100))), min(1e6, max(1, zahl(k.get("lose"), 1))), k.get("eigen"), (a.get("fertigung") or {}).get("verfahren", "frei"))
        return dict(v, preisart="dein eigener Preis für dieses Projekt" if eigen else e.get("preisart") or ("" if e.get("preis") else "üblicher Preis der Gruppe, beim Werkstoff steht keiner")), w

    def verschiebung(self, name=None):
        """Datei mit den Verschiebungen des Ergebnisses. Projekte aus früheren Versionen haben noch keine, dann entsteht sie beim ersten Ansehen."""
        from .. import verschiebung
        o = self.pfad(name)
        with self.berichtschloss:
            f = o / "ergebnis" / verschiebung.DATEI
            if not self.ergebnis(o.name):
                raise ValueError("Verschiebungen gibt es erst mit dem fertigen Teil.")
            return f if f.is_file() else verschiebung.schreibe(o / "ergebnis")

    def herstellung(self, name=None):
        """Fertige Aufträge des Projekts, der laufende und was es zum Verfahren gibt."""
        from .. import herstellen
        o = self.pfad(name)
        if not self.ergebnis(o.name):
            raise ValueError("Herstellen geht erst mit dem fertigen Teil.")
        verfahren = json.loads((o / "ergebnis" / "bauteil.json").read_text(encoding="utf-8")).get("fertigung") or {}
        marke, fertig = herstellen.marke(o / "ergebnis"), {}
        for art in herstellen.ARTEN:
            f = o / "herstellung" / art / "auftrag.json"
            if f.is_file():
                d = json.loads(f.read_text(encoding="utf-8"))
                if d.get("marke") == marke:                      # sonst gehört es zu einem früheren Teil
                    fertig[art] = dict(d, stand=f.stat().st_mtime_ns)
        a = self.auftrag
        return dict(verfahren=verfahren.get("verfahren") or "frei", angebot=herstellen.angebot(verfahren.get("verfahren")), fertig=fertig, auftrag=a.stand() if a and a.projekt == o.name else None,
                    besetzt=a.projekt if a and not a.ende and a.projekt != o.name else None)

    def stelle_her(self, name, art, wahl):
        from .. import herstellen
        o = self.pfad(name)
        if art not in herstellen.ARTEN or not isinstance(wahl, dict):
            raise ValueError("Unbekannter Auftrag")
        if self.auftrag and not self.auftrag.ende:
            raise ValueError(f"Es läuft noch ein Auftrag in „{self.auftrag.projekt}“.")
        if not self.ergebnis(o.name):
            raise ValueError("Herstellen geht erst mit dem fertigen Teil.")
        self.auftrag = Auftrag(o.name, art, o / "ergebnis", o / "herstellung" / art, wahl)
        return self.auftrag.stand()

    def bilder(self, name=None):
        """Alle Bilder vom Wachsen: Nummer, Zeit, Schritt, Masse, dazu, weg."""
        f = self.pfad(name) / "ergebnis" / "fortschritt.jsonl"
        if not f.is_file():
            return []
        zeilen = (json.loads(z) for z in f.read_text(encoding="utf-8").splitlines() if '"vorschau": {' in z and z.endswith("}"))
        return [dict(z["vorschau"], t=z["t"]) for z in zeilen]

    def ergebnis(self, name=None):
        o = self.pfad(name) / "ergebnis"
        if self.rechnet(o.parent.name):
            return None
        if not (o / "bauteil.json").is_file() or not (o / "ergebnisnetz.json").is_file():
            return None
        b = json.loads((o / "bauteil.json").read_text(encoding="utf-8"))
        for q in o.glob("*.inp"):                               # Projekte aus früheren Versionen: rechnen sonst in PrePoMax nicht
            if (marke := (str(q), q.stat().st_mtime_ns)) not in self.inp:
                try:
                    from ..nachweis import erneuere_inp
                    if erneuere_inp(q):
                        marke = str(q), q.stat().st_mtime_ns
                except Exception:                               # ohne Umstellung bleibt die alte Datei, das Ergebnis muss trotzdem aufgehen
                    traceback.print_exc()
                self.inp.add(marke)
        b["dateien"] = [dict(name=q.name, groesse=q.stat().st_size) for q in sorted(o.iterdir()) if q.suffix in (".step", ".stl", ".inp", ".html") and q.is_file()]
        b["ordner"] = str(o)
        gerechnet, jetzt = (json.loads((o.parent / n).read_text(encoding="utf-8")) for n in ("aufgabe.json", "projekt.json"))
        b["veraltet"] = _inhalt(gerechnet) != _inhalt(jetzt["aufgabe"])
        return b


def _beiseite(o):
    """Leerer Ergebnisordner für eine neue Rechnung. Das vorige Ergebnis wartet nebenan, bis sie gelungen ist."""
    e, alt = o / "ergebnis", o / "ergebnis_vorher"
    if (e / "ergebnisnetz.json").is_file():
        shutil.rmtree(alt, ignore_errors=True)
        try:
            os.replace(e, alt)
        except OSError:
            raise ValueError("Eine Datei des vorigen Ergebnisses ist noch in einem anderen Programm offen. Bitte dort schließen und noch einmal starten.") from None
        shutil.copy2(o / "aufgabe.json", alt / "aufgabe_vorher.json")
    shutil.rmtree(e, ignore_errors=True)
    e.mkdir(exist_ok=True)
    return e


def _aufraeumen(o, gelungen):
    """Nach der Rechnung: gelungen fällt das vorige Ergebnis weg, sonst kommt es zurück."""
    e, alt = o / "ergebnis", o / "ergebnis_vorher"
    if not alt.is_dir():
        return
    if gelungen:
        return shutil.rmtree(alt, ignore_errors=True)
    if (e / "rechnung.log").is_file():
        shutil.copyfile(e / "rechnung.log", o / "letzte_rechnung.log")
    for _ in range(20):                                         # Windows gibt Dateien eines beendeten Prozesses erst kurz danach frei
        shutil.rmtree(e, ignore_errors=True)
        try:
            os.replace(alt / "aufgabe_vorher.json", o / "aufgabe.json") if (alt / "aufgabe_vorher.json").is_file() else None
            return os.replace(alt, e)
        except OSError:
            time.sleep(0.2)


def _inhalt(d):
    """Aufgabe ohne Angaben, die nichts bewirken: leere Werte und Null-Momente ergänzt die Oberfläche schon beim Ansehen."""
    if isinstance(d, dict):
        weg = {"bohrung", "eigenR", "system", "systeme"}
        if "werkstoff" in d and "lasten" in d:                  # die ganze Aufgabe: was ohne schwingende Last oder ohne Verfahren keine Rolle spielt
            schwingt, f = any(l.get("R") is not None and l["R"] < 1 for l in d["lasten"]), d.get("fertigung") or {}
            nach = bool(d.get("fkm"))
            weg |= set() if schwingt or nach else {"ermuedung"}
            egal = ({"sicherheit", "sigma_zul"} if nach else {"dicke", "A"}) | (set() if schwingt else {"sigma_w"})
            if f.get("verfahren", "frei") == "frei":
                weg.add("fertigung")
                egal |= {"verfahren"} if schwingt or nach else {"verfahren", "gruppe", "Rm"}
            d = {**d, "werkstoff": {k: v for k, v in d["werkstoff"].items() if k not in egal}}
        return {k: _inhalt(v) for k, v in d.items() if v is not None and k not in weg and not (k == "moment" and not any(v)) and not (k == "R" and v == 1) and not (k == "knicken" and not v)}
    return [_inhalt(v) for v in d] if isinstance(d, list) else d


class Dialog:
    """Ein Systemdialog kann minutenlang offen stehen, eine Anfrage nicht. Er läuft nebenher, die Seite fragt nach."""

    def __init__(self, tu):
        self.fertig, self.r = threading.Event(), {}

        def lauf():
            try:
                self.r = dict(wert=tu())
            except Exception as e:
                self.r = dict(fehler=str(e) or type(e).__name__)
            self.fertig.set()
        threading.Thread(target=lauf, daemon=True).start()

    def stand(self, zeit):
        return dict(self.r, fertig=True) if self.fertig.wait(zeit) else dict(fertig=False)


def _waehlen(f, W):
    p = f.waehle()
    return None if p is None else _lies_datei(p, W)


def _lies_datei(p, W):
    """Bauraum oder ganzes Projekt."""
    ganz = p.suffix.lower() == projektdatei.ENDUNG
    if not ganz and p.suffix.lower() not in projektdatei.BAURAUM:
        raise ValueError("Bitte eine STEP-, STL- oder Mycel-Datei wählen.")
    if p.stat().st_size > 300e6:
        raise ValueError("Die Datei ist größer als 300 MB.")
    with W.schloss:
        return W.auspacken(p.name, p.read_bytes(), p) if ganz else W.neu(p.name, p.read_bytes())


def _werkstoffe_holen(f, W):
    p = f.waehle("Werkstoffe (*.json)")
    if p is None:
        return None
    if p.stat().st_size > 20e6:
        raise ValueError("Die Datei ist größer als 20 MB.")
    with W.schloss:
        return W.db_antwort(**W.db.einlesen(p.read_bytes()))


def _werkstoffe_sichern(f, W):
    p = f.sichere(WERKSTOFFDATEI)
    if p is None:
        return None
    p = p if p.suffix.lower() == ".json" else p.with_name(p.name + ".json")
    try:
        p.write_bytes(W.db.ausgabe())
    except OSError as e:
        raise ValueError(f"„{p.name}“ ließ sich dort nicht sichern: {e.strerror or e}") from None
    return str(p)


def _sichern(f, W, name, projekt):
    q, vorschlag = W.datei(name, projekt)
    p = f.sichere(vorschlag)
    if p is None:
        return None
    if p.suffix.lower() != q.suffix:
        p = p.with_name(p.name + q.suffix)
    try:
        shutil.copyfile(q, p)
    except shutil.SameFileError:
        pass
    except OSError as e:
        raise ValueError(f"„{p.name}“ ließ sich dort nicht sichern: {e.strerror or e}") from None
    return str(p)


def _projekt_sichern(f, W, projekt, unter=False):
    """Beim ersten Mal fragt der Dialog nach dem Platz, danach geht es ohne Frage in dieselbe Datei. Hat sie inzwischen jemand anders geändert, fragt er wieder."""
    p, frisch = W.ablage(projekt)
    if unter or not frisch:
        p = f.sichere(p.name if p else W.pfad(projekt).name + projektdatei.ENDUNG, p.parent if p else Path.home() / "Documents")
        if p is None:
            return None
        if p.suffix.lower() != projektdatei.ENDUNG:
            p = p.with_name(p.name + projektdatei.ENDUNG)
    with W.schloss:
        inhalt = W.projektdatei(projekt)[0]
    neu = p.with_name(f".{p.name}.neu")
    try:                                                        # erst daneben schreiben: Bricht es ab, ist die alte Datei noch heil
        neu.write_bytes(inhalt)
        os.replace(neu, p)
    except OSError as e:
        neu.unlink(missing_ok=True)
        raise ValueError(f"„{p.name}“ ließ sich dort nicht sichern: {e.strerror or e}") from None
    W.merke_ablage(projekt, p)
    return str(p)


def oeffne(p):
    """Datei oder Ordner mit dem Programm öffnen, das im System dafür vorgesehen ist."""
    if sys.platform == "win32":
        os.startfile(p)  # noqa: S606
    else:
        subprocess.Popen(["open" if sys.platform == "darwin" else "xdg-open", str(p)], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


def mach_server(ordner=None, port=0):
    W, token = Werkstatt(ordner), secrets.token_urlsafe(18)
    zuletzt, dialoge = [time.time()], {}

    class H(BaseHTTPRequestHandler):
        protocol_version = "HTTP/1.1"

        def log_message(self, *_):
            pass

        def _sende(self, code, inhalt, typ="application/json; charset=utf-8", **kopf):
            if not isinstance(inhalt, bytes):
                inhalt = _json(inhalt)
            self.send_response(code)
            self.send_header("Content-Type", typ)
            self.send_header("Content-Length", str(len(inhalt)))
            self.send_header("Cache-Control", "no-store")
            self.send_header("X-Content-Type-Options", "nosniff")
            for k, v in kopf.items():
                self.send_header(k.replace("_", "-"), v)
            self.end_headers()
            if self.command != "HEAD":
                self.wfile.write(inhalt)

        def _erlaubt(self, u):
            wirt = self.headers.get("Host", "").rsplit(":", 1)[0]
            q = urllib.parse.parse_qs(u.query)
            return wirt in ("127.0.0.1", "localhost") and secrets.compare_digest(self.headers.get("X-Myzel") or q.get("t", [""])[0], token)

        def _projekt(self, q):
            """Jede Anfrage nennt ihr Projekt: zwei Reiter dürfen verschiedene offen haben."""
            return urllib.parse.unquote(self.headers.get("X-Projekt") or "") or q.get("p") or None

        def do_GET(self):
            u = urllib.parse.urlsplit(self.path)
            q = {k: v[0] for k, v in urllib.parse.parse_qs(u.query).items()}
            zuletzt[0] = time.time()
            try:
                if not u.path.startswith("/api/"):
                    f = (WEB / (u.path.lstrip("/") or "index.html")).resolve()
                    if WEB.resolve() not in f.parents or not f.is_file():
                        return self._sende(404, b"", "text/plain")
                    typ = {".js": "text/javascript", ".css": "text/css", ".html": "text/html", ".svg": "image/svg+xml"}.get(f.suffix) or mimetypes.guess_type(f.name)[0]
                    return self._sende(200, f.read_bytes(), f"{typ}; charset=utf-8", Content_Security_Policy="default-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' data: blob:")
                if not self._erlaubt(u):
                    return self._sende(403, dict(fehler="Sitzung abgelaufen. Bitte Myzel neu starten."))
                a, p = u.path[5:], self._projekt(q)
                if a == "start":
                    from .. import direkt, nachweis
                    l = W.lauf
                    return self._sende(200, dict(version=__version__, projekte=W.projekte(), werkstoffe=W.db.liste(), werkstoffmeldung=W.db.meldung, gruppen={k: g["titel"] for k, g in ermuedung.GRUPPEN.items()}, geschaetzt=sorted(ermuedung.AUSSERHALB),
                                                 wechsel={k: {q: g[q] for q in ("fw", "sw", "rm") if q in g} for k, g in ermuedung.GRUPPEN.items()}, guss=[k for k, g in ermuedung.GRUPPEN.items() if g["guss"]], fkm=list(fkm.WERTE),
                                                 verfahren=[dict(key=k, titel=v["titel"], kurz=v["kurz"], zug=v.get("zwang") == "zug", gruppen=v.get("gruppen")) for k, v in fertigung.VERFAHREN.items()], loeser=direkt.art() or "SuperLU",
                                                 fem=[dict(key=k, titel=t, text=x, endung=e) for k, t, x, e in femdatei.PROGRAMME], ccx=bool(nachweis.finde_ccx()),
                                                 kerne=os.cpu_count(), ordner=str(W.ordner), rechnet=l.projekt if l and not l.ende else None, eigen=self.server.fenster is not None, mac=bool(getattr(self.server.fenster, "kopf", False)), menue=bool(getattr(self.server.fenster, "menue", None))))
                if a == "dialog":
                    return self._sende(200, dialoge[q["nr"]].stand(20))
                if a == "stand":
                    return self._sende(200, W.stand(max(0, int(q.get("ab", 0)))))
                if a == "protokoll":
                    return self._sende(200, dict(zeilen=W.protokoll(p)))
                if a == "verlauf":
                    return self._sende(200, dict(bilder=W.bilder(p)))
                if a == "bild":
                    f = W.pfad(p) / "ergebnis" / "verlauf" / f"{int(q['nr'])}.json.gz"
                    return self._sende(200, f.read_bytes(), Content_Encoding="gzip") if f.is_file() else self._sende(404, dict(fehler="Das Bild gibt es nicht."))
                if a == "ergebnisnetz":
                    f = W.pfad(p) / "ergebnis" / f"{a}.json"
                    return self._sende(200, f.read_bytes()) if f.is_file() else self._sende(404, dict(fehler="noch nichts da"))
                if a == "ergebnis":
                    return self._sende(200, dict(ergebnis=W.ergebnis(p)))
                if a == "herstellung":
                    return self._sende(200, W.herstellung(p))
                if a == "herstellungsbild":
                    f = W.pfad(p) / "herstellung" / Path(q["art"]).name / "bild.json"
                    return self._sende(200, f.read_bytes()) if f.is_file() else self._sende(404, dict(fehler="noch nichts da"))
                if a == "verschiebung":
                    return self._sende(200, W.verschiebung(p).read_bytes())
                if a == "werkstoffe":
                    return self._sende(200, W.db.ausgabe(), "application/octet-stream", Content_Disposition=f"attachment; filename*=UTF-8''{urllib.parse.quote(WERKSTOFFDATEI)}")
                if a == "projektdatei":
                    inhalt, ziel = W.projektdatei(p)
                    return self._sende(200, inhalt, "application/octet-stream", Content_Disposition=f"attachment; filename*=UTF-8''{urllib.parse.quote(ziel)}")
                if a == "datei":
                    f, ziel = W.datei(q["name"], p)
                    ziel = urllib.parse.quote(ziel)
                    art = "inline" if q.get("zeigen") else "attachment"
                    return self._sende(200, f.read_bytes(), {".html": "text/html; charset=utf-8", ".pdf": "application/pdf"}.get(f.suffix, "application/octet-stream"),
                                       Content_Disposition=f"{art}; filename*=UTF-8''{ziel}", **BERICHT if f.suffix == ".html" else {})
                self._sende(404, dict(fehler="unbekannt"))
            except FileNotFoundError as e:
                self._sende(404, dict(fehler=str(e)))
            except (BrokenPipeError, ConnectionResetError, ConnectionAbortedError):
                pass
            except ValueError as e:                             # schon ein ganzer Satz für den Nutzer
                self._sende(400, dict(fehler=str(e)))
            except Exception as e:
                self._sende(500, dict(fehler=f"{type(e).__name__}: {e}"))

        do_HEAD = do_GET

        def do_POST(self):
            u = urllib.parse.urlsplit(self.path)
            q = {k: v[0] for k, v in urllib.parse.parse_qs(u.query).items()}
            zuletzt[0] = time.time()
            n = int(self.headers.get("Content-Length") or 0)
            if n > 300e6:
                self.close_connection = True
                return self._sende(413, dict(fehler="Die Datei ist größer als 300 MB."))
            daten = self.rfile.read(n)
            f = self.server.fenster
            if not self._erlaubt(u):
                return self._sende(403, dict(fehler="Sitzung abgelaufen. Bitte Myzel neu starten."))
            try:
                a, p = u.path[5:], self._projekt(q)
                if a == "vorn":                                 # ein zweiter Start holt das offene Fenster nach vorn
                    datei = json.loads(daten or b"{}").get("datei")
                    if f:
                        f.nach_vorn()
                        if datei:
                            f.bringe([datei])
                    elif datei:
                        _lies_datei(Path(datei), W)
                    return self._sende(200, dict(vorn=f is not None))
                if a in ("kopf", "haptik"):                     # Titelleiste und Trackpad am Mac
                    if f:
                        f.belegt(**json.loads(daten)) if a == "kopf" else f.tippe()
                    return self._sende(200, dict(ok=True))
                if a == "gebracht":                             # der Pfad kommt vom Finder oder aus der Befehlszeile, nie von der Seite
                    q = getattr(f, "gebracht", None)
                    if q:
                        f.gebracht = None
                    return self._sende(200, _lies_datei(Path(q), W) if q else {})
                if a == "dialog":
                    if not f:
                        raise ValueError("Hier gibt es keine Systemdialoge.")
                    d, nr = json.loads(daten), secrets.token_hex(4)
                    tu = dict(bauraum=lambda: _waehlen(f, W), werkstoffe_holen=lambda: _werkstoffe_holen(f, W), werkstoffe_sichern=lambda: _werkstoffe_sichern(f, W), sichern=lambda: _sichern(f, W, d["name"], p),
                              projekt_sichern=lambda: _projekt_sichern(f, W, p, bool(d.get("unter"))))
                    dialoge[nr] = Dialog(tu[d["art"]])
                    return self._sende(200, dict(nr=nr))
                if a == "stopp":                                # wartet auf das Aufräumen, darum ohne Schloss
                    if W.lauf:
                        W.lauf.stopp()
                    return self._sende(200, dict(ok=True))
                if a == "herstellstopp":
                    if W.auftrag:
                        W.auftrag.stopp()
                    return self._sende(200, dict(ok=True))
                if a == "herstellen":
                    d = json.loads(daten)
                    with W.auftragschloss:
                        return self._sende(200, W.stelle_her(p, d["art"], d.get("wahl") or {}))
                if a == "kosten":                               # vermisst das Teil, das dauert beim ersten Mal ein paar Sekunden
                    return self._sende(200, W.kosten(json.loads(daten), p)[0])
                with W.schloss:
                    if a == "bauraum":
                        r = W.neu(q["name"], daten)
                    elif a == "projektdatei":
                        r = W.auspacken(q["name"], daten)
                    elif a == "beispiel":
                        r = W.beispiel()
                    elif a == "oeffnen":
                        r = W.lade(json.loads(daten)["name"])
                    elif a == "projekt":
                        r = W.speichere(json.loads(daten), p)
                    elif a == "werkstoff":                      # anlegen (alt leer) oder ändern
                        d = json.loads(daten)
                        r = W.db_antwort(name=W.db.sichere(d["werkstoff"], d.get("alt")))
                    elif a == "werkstoff_weg":
                        W.db.loesche(json.loads(daten)["name"])
                        r = W.db_antwort()
                    elif a == "werkstoffe":
                        r = W.db_antwort(**W.db.einlesen(daten))
                    elif a == "rechnen":
                        r = W.rechnen(p)
                    elif a == "ordner":
                        o = W.pfad(p)
                        oeffne(o / "ergebnis" if (o / "ergebnis").is_dir() else o)
                        r = dict(ok=True)
                    elif a == "zeigen":
                        oeffne(W.datei(json.loads(daten)["name"], p)[0])
                        r = dict(ok=True)
                    elif a == "puls":
                        r = dict(ok=True)
                    else:
                        return self._sende(404, dict(fehler="unbekannt"))
                self._sende(200, r)
            except (ValueError, KeyError, FileNotFoundError) as e:
                self._sende(400, dict(fehler=str(e)))
            except (BrokenPipeError, ConnectionResetError, ConnectionAbortedError):
                pass
            except Exception as e:
                self._sende(500, dict(fehler=f"{type(e).__name__}: {e}"))

    class S(ThreadingHTTPServer):
        daemon_threads = True
        allow_reuse_address = os.name != "nt"

        def server_bind(self):
            """Ohne die Namensauflösung der Vorlage: die fragt das Netzwerk, dauert unter macOS mitunter eine halbe Minute und nützt hier nichts."""
            socketserver.TCPServer.server_bind(self)
            self.server_name, self.server_port = "127.0.0.1", self.server_address[1]
    s = S(("127.0.0.1", port), H)
    s.werkstatt, s.token, s.zuletzt, s.fenster = W, token, zuletzt, None
    s.adresse = f"http://127.0.0.1:{s.server_address[1]}/#{token}"
    return s


def im_browser(adresse):
    """Ersatz, wenn kein eigenes Fenster geht: Edge oder Chrome ohne Leisten, sonst ein Reiter im Standardbrowser."""
    wege = []
    if sys.platform == "win32":
        for v in ("ProgramFiles(x86)", "ProgramFiles", "LocalAppData"):
            b = os.environ.get(v)
            if b:
                wege += [Path(b) / "Microsoft/Edge/Application/msedge.exe", Path(b) / "Google/Chrome/Application/chrome.exe"]
    elif sys.platform == "darwin":
        wege = [Path("/Applications/Google Chrome.app/Contents/MacOS/Google Chrome"), Path("/Applications/Microsoft Edge.app/Contents/MacOS/Microsoft Edge")]
    for w in wege:
        if w.is_file():
            try:
                subprocess.Popen([str(w), f"--app={adresse}", "--window-size=1440,920"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
                return
            except OSError:
                pass
    webbrowser.open(adresse)


def _ruf(adresse, weg, was=None):
    basis, t = adresse.split("#")
    r = urllib.request.Request(basis + "api/" + weg, json.dumps(was or {}).encode(), {"X-Myzel": t})
    with urllib.request.build_opener(urllib.request.ProxyHandler({})).open(r, timeout=5) as q:
        return json.loads(q.read())


def laeuft_schon(merk):
    """Adresse eines schon laufenden Myzel mit demselben Projektordner."""
    try:
        a = json.loads(merk.read_text(encoding="utf-8"))["adresse"]
        return a if _ruf(a, "puls").get("ok") else None
    except Exception:                                           # dort kann inzwischen auch etwas ganz anderes antworten
        return None


def starte(port=0, zeigen=True, ordner=None, ruhe=200, datei=None):
    """Läuft, bis das Fenster zu ist. Im Browser merkt Myzel das nur indirekt: ohne Lebenszeichen und ohne laufende Rechnung ist nach `ruhe` Sekunden Schluss."""
    from . import fenster
    s = mach_server(ordner, port)
    merk = s.werkstatt.ordner / ".myzel.json"
    if zeigen:
        a = laeuft_schon(merk)
        if a:
            try:
                vorn = _ruf(a, "vorn", dict(datei=datei and str(Path(datei).resolve())))["vorn"]
            except Exception:
                vorn = False
            return None if vorn else im_browser(a)
    merk.write_text(json.dumps(dict(adresse=s.adresse)), encoding="utf-8")
    os.chmod(merk, 0o600)
    print(f"Myzel läuft: {s.adresse}\nProjekte: {s.werkstatt.ordner}\nBeenden mit Strg+C oder durch Schließen dieses Fensters.", flush=True)

    def aufraeumen():
        if s.werkstatt.lauf:
            s.werkstatt.lauf.stopp()
        if s.werkstatt.auftrag:
            s.werkstatt.auftrag.stopp()
        merk.unlink(missing_ok=True)
    wv = fenster.bibliothek() if zeigen else None
    if wv:
        threading.Thread(target=s.serve_forever, daemon=True).start()
        try:
            w = fenster.Fenster(wv, s, aufraeumen)
            w.gebracht = datei and str(Path(datei).resolve())
            w.laufe()
            return s.shutdown()
        except Exception as e:                                  # lieber im Browser als gar nicht
            print(f"Eigenes Fenster geht nicht auf: {type(e).__name__}: {e}", file=sys.stderr)
            s.fenster = None
            s.shutdown()
        finally:
            aufraeumen()
        merk.write_text(json.dumps(dict(adresse=s.adresse)), encoding="utf-8")
    if datei:
        _lies_datei(Path(datei), s.werkstatt)               # im Browser liegt es dann oben in der Liste
    if zeigen:
        threading.Timer(0.3, im_browser, [s.adresse]).start()

    def wache():
        while True:
            time.sleep(5)
            l = s.werkstatt.lauf
            if (l and not l.ende) or (s.werkstatt.auftrag and not s.werkstatt.auftrag.ende):
                s.zuletzt[0] = time.time()
            if ruhe and time.time() - s.zuletzt[0] > ruhe:
                s.shutdown()
                return
    threading.Thread(target=wache, daemon=True).start()
    try:
        s.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        aufraeumen()
