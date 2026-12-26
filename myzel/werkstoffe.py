# Urheber: Tristan Glas, © 2026
"""Werkstoffdatenbank: die mitgelieferten Einträge und darüber die eigenen aus dem Arbeitsordner.

Eigene Einträge liegen in werkstoffe.json neben den Projekten. Trägt einer den Namen eines mitgelieferten, ersetzt er ihn, zurücksetzen heißt ihn löschen.
Projekte behalten immer die Zahlen, mit denen sie angelegt wurden. Eine Änderung in der Datenbank ändert kein altes Projekt.

Ein Eintrag: name, nummer, art, gruppe, E, Rp, Rm in MPa, nu, rho in kg/mm³, A in %, haerte (HBW als Text), sigma_w (Wechselfestigkeit als Amplitude
in MPa, polierter Stab, R = -1), stufen (Liste aus bis, Rp, Rm, A: bis zu dieser Dicke in mm), verfahren (Schlüssel aus fertigung.VERFAHREN),
werte ("mindest" oder "typisch"), preis in €/kg, preisart (Lieferform und Beleg dazu), hinweis, quelle (Liste). Rp, Rm und A gehören bei Einträgen mit Stufen zur dünnsten."""
import copy
import functools
import json
import math
import os
import re
from pathlib import Path

from . import ermuedung, fertigung
from .werkstoffdaten import PREISBELEG, PREISE, SAETZE

DATEI = "werkstoffe.json"
GRENZEN = {                                                     # Feld: Name, Einheit, kleinster, größter Wert, Pflicht
    "E": ("E-Modul", "MPa", 1.0, 1.5e6, True), "nu": ("Querkontraktion", "", 0.0, 0.49, True), "rho": ("Dichte", "kg/mm³", 1e-8, 3e-5, True),
    "Rp": ("Streckgrenze", "MPa", 0.01, 1e4, True), "Rm": ("Zugfestigkeit", "MPa", 0.01, 1e4, True), "A": ("Bruchdehnung", "%", 0.0, 2000.0, False),
    "sigma_w": ("Wechselfestigkeit", "MPa", 0.01, 1e4, False), "preis": ("Preis", "€/kg", 0.001, 1e6, False)}
TEXTE = dict(name=60, nummer=30, art=60, haerte=30, hinweis=600, preisart=80)
RECHNET = ("name", "gruppe", "E", "nu", "rho", "Rp", "Rm", "A", "sigma_w", "verfahren")    # das übernimmt ein Projekt


def _festigkeit(t):
    """'16:900/1100/10; 40:750/1000/11' -> Stufen, '350/450/18' -> eine Stufe ohne Dicke."""
    aus = []
    for s in t.split(";"):
        bis, _, w = s.strip().rpartition(":")
        z = [float(x) for x in w.split("/")]
        aus.append(dict(bis=float(bis) if bis else None, Rp=z[0], Rm=z[1], A=z[2] if len(z) > 2 else None))
    return aus


@functools.lru_cache(1)
def _mitgeliefert():
    aus = []
    for fest, zeilen in SAETZE:
        for z in zeilen.strip().splitlines():
            name, nummer, stufen, haerte, *rest = [*(q.strip() for q in z.split("|")), "", ""][:5]
            w = dict(fest, name=name, nummer=nummer)
            for k, v in (q.split("=", 1) for q in rest[0].split("; ") if q):
                w[k] = float(v) if k in ("E", "nu", "rho", "sigma_w") else v
            blatt, dazu = w.pop("blatt", None), w.pop("dazu", ())
            w["quelle"] = [w["quelle"] if "quelle" in w else blatt.format(nr=nummer), *([dazu] if isinstance(dazu, str) else dazu)]
            w["rho"] = round(w["rho"] * 1e-6, 12)
            st = _festigkeit(stufen)
            w.update({k: v for k, v in st[0].items() if k != "bis" and v is not None})
            if st[0]["bis"]:
                w["stufen"] = [{k: v for k, v in s.items() if v is not None} for s in st]
            if haerte:
                w["haerte"] = haerte
            w["verfahren"] = list(w["verfahren"])
            w.setdefault("werte", "mindest")
            w["preis"], w["preisart"] = next(q[1:] for q in PREISE if re.search(q[0], f"{w['gruppe']} {name} ({w['art']})"))
            w["quelle"] += [u for k, u in PREISBELEG.items() if k in w["preisart"] and u not in w["quelle"]]
            aus.append({k: v for k, v in w.items() if v != ""})
    return aus


def mitgeliefert():
    return copy.deepcopy(_mitgeliefert())


def finde(name, liste=None):
    return next((w for w in (liste if liste is not None else _mitgeliefert()) if w["name"] == name), None)


def fuer_projekt(w, sicherheit=1.5):
    """Der Werkstoffblock eines Projekts aus einem Eintrag."""
    return {**{k: copy.deepcopy(w[k]) for k in RECHNET if w.get(k) is not None}, "sicherheit": sicherheit, "sigma_zul": round(w["Rp"] / sicherheit, 1)}


def _zahl(v, feld, name):
    titel, einheit, lo, hi, pflicht = GRENZEN[feld]
    if v is None or v == "":
        if pflicht:
            raise ValueError(f"{name}: {titel} fehlt.")
        return None
    try:
        v = float(v)
    except (TypeError, ValueError):
        raise ValueError(f"{name}: {titel} ist keine Zahl.") from None
    if not (math.isfinite(v) and lo <= v <= hi):
        raise ValueError(f"{name}: {titel} muss größer als 0 sein und zur Einheit passen." if feld != "nu" else f"{name}: Die Querkontraktion muss zwischen 0 und 0,49 liegen.")
    return v


def pruefe(d):
    """Bereinigter Eintrag oder ValueError mit einem Satz, der sagt, was fehlt. Unbekannte Felder fallen weg."""
    if not isinstance(d, dict):
        raise ValueError("Das ist kein Werkstoff.")
    aus = {}
    for k, n in TEXTE.items():
        t = re.sub(r"\s+", " ", str(d.get(k) or "")).strip()
        if len(t) > n:
            raise ValueError(f"„{t[:30]} …“ ist zu lang, höchstens {n} Zeichen.")
        if t:
            aus[k] = t
    name = aus.get("name")
    if not name:
        raise ValueError("Der Werkstoff braucht einen Namen.")
    if d.get("gruppe") not in ermuedung.GRUPPEN:
        raise ValueError(f"{name}: Bitte eine Werkstoffgruppe wählen.")
    aus["gruppe"] = d["gruppe"]
    stufen = d.get("stufen") or []
    if not isinstance(stufen, list) or len(stufen) > 20:
        raise ValueError(f"{name}: Höchstens 20 Dickenstufen.")
    st = []
    for s in stufen:
        try:
            bis = float(s.get("bis"))
        except (TypeError, ValueError, AttributeError):
            raise ValueError(f"{name}: Bei jeder Stufe muss stehen, bis zu welcher Dicke sie gilt.") from None
        if not 0 < bis <= 1e5:
            raise ValueError(f"{name}: Die Dicke einer Stufe muss größer als 0 sein.")
        q = dict(bis=bis, **{k: _zahl(s.get(k), k, f"{name}, bis {bis:g} mm") for k in ("Rp", "Rm", "A")})
        st.append({k: v for k, v in q.items() if v is not None})
    st.sort(key=lambda s: s["bis"])
    if len({s["bis"] for s in st}) < len(st):
        raise ValueError(f"{name}: Zwei Stufen gelten bis zur selben Dicke.")
    if st:
        d = {**d, **dict(Rp=st[0]["Rp"], Rm=st[0]["Rm"], A=st[0].get("A"))}
        aus["stufen"] = st
    for k in GRENZEN:
        v = _zahl(d.get(k), k, name)
        if v is not None:
            aus[k] = v
    for s in [aus, *st]:
        if s["Rm"] < s["Rp"]:
            raise ValueError(f"{name}: Die Zugfestigkeit liegt unter der Streckgrenze.")
    if aus.get("sigma_w", 0) > aus["Rm"]:
        raise ValueError(f"{name}: Die Wechselfestigkeit liegt über der Zugfestigkeit.")
    v = d.get("verfahren")
    if isinstance(v, list) and v:
        aus["verfahren"] = [k for k in fertigung.VERFAHREN if k in v and k != "frei"]
    aus["werte"] = "typisch" if d.get("werte") == "typisch" else "mindest"
    q = d.get("quelle") or []
    aus["quelle"] = [t[:400] for t in (re.sub(r"\s+", " ", str(t)).strip() for t in ([q] if isinstance(q, str) else q)[:6]) if t]
    return aus


class Datenbank:
    """Mitgelieferte und eigene Einträge eines Arbeitsordners."""

    def __init__(self, ordner):
        self.pfad, self.meldung = Path(ordner) / DATEI, None
        self.eigene = []
        try:
            roh = self.pfad.read_bytes()
        except OSError:
            return
        try:
            self.eigene, schlecht = _einlesen(roh)
        except ValueError:                                      # nie überschreiben, was sich nicht lesen ließ
            schlecht = True
        if schlecht:
            i = 1
            while (weg := self.pfad.with_name(f"werkstoffe_nicht_lesbar_{i}.json")).exists():
                i += 1
            weg.write_bytes(roh)
            self._schreibe(self.eigene)
            self.meldung = f"In {DATEI} ließ sich nicht alles lesen. Die alte Datei liegt als {weg.name} daneben."

    def _schreibe(self, eigene):
        neu = self.pfad.with_suffix(".neu")
        neu.write_bytes(_datei(eigene))
        os.replace(neu, self.pfad)
        self.eigene = eigene                                    # erst wenn es auf der Platte steht

    def liste(self):
        """Alle Einträge. herkunft: mitgeliefert, geaendert (dann mit dem Original dabei) oder eigen."""
        eigen = {w["name"]: w for w in self.eigene}
        aus = []
        for w in mitgeliefert():
            e = eigen.pop(w["name"], None)
            aus.append(dict(copy.deepcopy(e), herkunft="geaendert", original=w) if e else dict(w, herkunft="mitgeliefert"))
        return aus + [dict(copy.deepcopy(w), herkunft="eigen") for w in sorted(eigen.values(), key=lambda w: w["name"].lower())]

    def sichere(self, d, alt=None):
        """Neuer Eintrag oder Änderung von alt. Gibt den Namen zurück."""
        w = pruefe(d)
        gleich = w["name"].lower()
        if gleich != (alt or "").lower() and any(q["name"].lower() == gleich for q in self.liste()):
            raise ValueError(f"„{w['name']}“ gibt es schon. Bitte einen anderen Namen nehmen.")
        if alt and finde(alt) and gleich != alt.lower():        # umbenannt: das mitgelieferte Original bleibt, wie es ist
            alt = None
        elif alt and finde(alt):
            w["name"] = alt
        vor = finde(w["name"])
        neu = [] if vor and w == pruefe(vor) else [w]           # wieder auf den Stand des Originals gebracht: dann ist es das Original
        self._schreibe([q for q in self.eigene if q["name"] not in (alt, w["name"])] + neu)
        return w["name"]

    def loesche(self, name):
        """Eigenen Eintrag löschen oder einen geänderten auf die mitgelieferten Werte zurücksetzen."""
        if not finde(name, self.eigene):
            raise ValueError("Mitgelieferte Werkstoffe lassen sich ändern, aber nicht löschen." if finde(name) else f"„{name}“ gibt es nicht.")
        self._schreibe([q for q in self.eigene if q["name"] != name])

    def ausgabe(self):
        """Die eigenen und geänderten Einträge als Datei zum Weitergeben."""
        return _datei(self.eigene)

    def einlesen(self, roh):
        """Einträge aus einer Datei übernehmen. Gleichnamige eigene werden ersetzt."""
        neu, schlecht = _einlesen(roh)
        if not neu:
            raise ValueError(schlecht[0] if schlecht else "In der Datei steht kein Werkstoff.")
        namen = {w["name"].lower() for w in neu}
        self._schreibe([q for q in self.eigene if q["name"].lower() not in namen] + neu)
        return dict(neu=len(neu), schlecht=schlecht)


def _datei(eigene):
    return json.dumps(dict(myzel="werkstoffe", fassung=1, werkstoffe=eigene), indent=1, ensure_ascii=False).encode("utf-8")


def _einlesen(roh):
    """(gültige Einträge, Fehlertexte) aus dem Inhalt einer Datei."""
    try:
        d = json.loads(roh.decode("utf-8-sig"))
        L = d["werkstoffe"] if isinstance(d, dict) else d
        assert isinstance(L, list)
    except (ValueError, KeyError, AssertionError, RecursionError):
        raise ValueError("Das ist keine Werkstoffdatei von Myzel.") from None
    gut, schlecht = {}, []
    vor = {w["name"].lower(): w["name"] for w in _mitgeliefert()}
    for q in L[:5000]:
        try:
            w = pruefe(q)
            w["name"] = vor.get(w["name"].lower(), w["name"])
            gut[w["name"].lower()] = w
        except ValueError as e:
            schlecht.append(str(e))
    return list(gut.values()), schlecht
