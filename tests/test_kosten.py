# Urheber: Tristan Glas, © 2026
"""Kostenmodell: gegen veröffentlichte Beispielrechnungen und Preise geeicht, und in sich stimmig."""
import json
import math
from pathlib import Path

import numpy as np
import pytest
import trimesh

from myzel import fertigung, kosten, werkstoffe
from myzel.app import server

KRAGARM = json.loads((Path(__file__).parents[1] / "myzel/aufgaben/kragarm.json").read_text(encoding="utf-8"))
LB = 0.45359


def teil(kasten=(300, 160, 80), anteil=0.2, **mehr):
    """Merkmale eines ausgedachten Teils mit diesem Hüllquader."""
    k = np.array(kasten, float)
    V = anteil * float(np.prod(k))
    A = 9.5 * V**(2 / 3)                                        # so viel Oberfläche haben fertige Teile von Myzel im Mittel
    achsen = [dict(hinterschnitt=0.0, kerne=0, flaeche=0.45 * float(np.prod(k) / k[i]) / 100, tief=float(k[i])) for i in range(3)]
    return {**dict(V=V, A=A, kasten=k.tolist(), dick=6 * V / A, achsen=achsen, achse=int(k.argmin()), rest3=0.0, seiten=2, rest5=0.0, stellen=[], richtungen=0), **mehr}


def kugel(V, A, kasten, **mehr):
    return teil(kasten, 1.0, V=V, A=A, dick=6 * V / A, **mehr)


def w(name, **mehr):
    return {**werkstoffe.finde(name), **mehr}


def posten(r, *namen):
    return sum(p["betrag"] for p in r["posten"] if p["name"] in namen)


def roh(r):
    return sum(p["betrag"] for p in r["posten"] if p["art"] in ("Material", "Fertigung", "Nachbearbeitung", "Ausschuss") or p["name"] in ("Gemeinkosten", "Gewinn"))


@pytest.mark.parametrize("name, gruppe", [("EN-GJL-250", "gjl"), ("EN-GJS-450-18", "gjs"), ("G20Mn5", "stahlguss"), ("EN AC-42100 T6 (Sandguss)", "alguss")])
def test_sandguss_wie_giessereipreise(name, gruppe):
    """Rohguss in kleiner Serie liegt in den Spannen von intrapex.at (€/kg, Q2 2026). Schwere Stücke dürfen 20 % darunter liegen."""
    lo, hi = kosten.ROHGUSS[gruppe]
    s = w(name)
    for kg in (3, 8, 20):
        V = kg / s["rho"]
        a = (V / 0.25)**(1 / 3)                                 # Quader 2:1:0,5, ein Viertel davon gefüllt
        r = kosten.rechne("sandguss", teil((2 * a, a, a / 2), 0.25), s, 500)
        assert 0.8 * lo < roh(r) / kg < 1.1 * hi, (kg, roh(r) / kg)


@pytest.mark.parametrize("name,verfahren,art", [("EN-GJL-250", "sandguss", "gjl"), ("EN-GJS-450-18", "sandguss", "gjs"), ("GE240", "sandguss", "stahlguss"), ("EN AC-42100", "kokillenguss", "alguss"), ("42CrMo4 +QT", "schmieden", "schmieden")])
def test_serie_wie_im_aussenhandel(name, verfahren, art):
    """Fertige Guss- und Schmiedeteile werden 2025 zu diesen Preisen eingeführt (Eurostat, €/kg). In Serie mit 5 kg je Teil muss das Modell in derselben Größenordnung liegen."""
    s = next(q for q in werkstoffe._mitgeliefert() if q["name"].startswith(name))
    V = 5 / s["rho"]
    a = (V / 0.35)**(1 / 3)
    r = kosten.rechne(verfahren, teil((2 * a, a, a / 2), 0.35), s, 10000, 10)
    x = (r["stueck"] - sum(p["betrag"] for p in r["posten"] if p["art"] == "Zerspanung")) / 5
    assert 0.8 * kosten.EINFUHR[art] < x < 1.6 * kosten.EINFUHR[art], x


def test_belege():
    """Fast alles ist belegt: höchstens jeder zehnte Werkstoffpreis geschätzt, jeder Posten nennt seine Quellen, jede Quelle hat eine Adresse."""
    L = werkstoffe._mitgeliefert()
    assert sum("Schätzung" in q["preisart"] for q in L) <= 0.1 * len(L)
    assert all(u.startswith("https://") or k in "XVA" for k, (_, u, _) in kosten.QUELLEN.items()) and all(set(b) <= set(kosten.QUELLEN) for b in kosten.BELEGE.values())
    s = w("EN-GJS-450-18")
    v = kosten.vergleich(teil((200, 90, 60), 0.25), s, 100)
    namen = {p["name"] for r in v["verfahren"] for p in r["posten"]}
    assert namen <= set(kosten.BELEGE), namen - set(kosten.BELEGE)
    assert all(p["beleg"] and set(p["beleg"]) <= set(v["quellen"]) for r in v["verfahren"] for p in r["posten"]) and all(0.3 < r["belegt"] <= 1 for r in v["verfahren"]), [(r["verfahren"], r["belegt"]) for r in v["verfahren"]]
    e = kosten.vergleich(teil((200, 90, 60), 0.25), s, 100, eigen=dict(sandguss=dict(angebot=30)))
    assert next(r for r in e["verfahren"] if r["verfahren"] == "sandguss")["belegt"] == 1


def test_feinguss_wie_im_leitfaden():
    """Boothroyd Dewhurst: Laufrad aus 316L, 1,8 lb, 5000 Stück. Schale 3,50, Gießen 4,80, Verputzen 6,20, Wachs 0,94 $, zusammen mit Metall und Werkzeug 28,18 $."""
    s = w("GX5CrNiMo19-11-2 (1.4408)")
    V = 1.8 * LB / s["rho"]
    r = kosten.rechne("feinguss", kugel(V, 35000, (110, 110, 40)), s, 5000)
    for name, dollar, faktor in (("Keramikschale", 3.5, 1.15), ("Schmelzen, Gießen, Ausschlagen", 4.8, 1.15), ("Abtrennen und Verputzen", 6.2, 1.15), ("Wachsmodell spritzen und Traube bauen", 0.94, 2.6), ("Metall", 10.34, 1.5)):
        x = posten(r, name, *(["Rücklauf umschmelzen"] if name == "Metall" else [])) / kosten.USD
        assert dollar / faktor < x < dollar * faktor, (name, x)
    ohne = sum(p["betrag"] for p in r["posten"] if p["name"] not in ("Ausschuss", "Gemeinkosten", "Gewinn", "Wärmebehandlung", "Auftrag abwickeln")) / kosten.USD
    assert 0.75 * 28.18 < ohne < 1.25 * 28.18


def test_druckguss_wie_im_leitfaden():
    """Boothroyd Dewhurst: 85 g Aluminium, zwei Nester, Form 18.000 $, 42 s und 110 $/h geben 1,23 $ je Teil."""
    s = w("EN AC-46000 (Druckguss)")
    V = 0.085 / s["rho"]
    F = kugel(V, V / 1.25, (110, 70, 25))
    r = kosten.rechne("druckguss", F, s, 100000, eigen=dict(stunde=110 * kosten.USD, werkzeug=18000 * kosten.USD))
    x = (posten(r, "Metall", "Rücklauf umschmelzen", "Gießen", "Abgraten und Trowalisieren", "Druckgussform")) / kosten.USD
    assert 0.8 < x < 1.6, x


def test_lasersintern_wie_formlabs():
    """Formlabs: 37,5 g bei 5 % Packungsdichte und 30 % Auffrischrate kosten bei 100 $/kg 22,5 $ Pulver, bei 17 % nur das 1,8-fache der Masse."""
    s = w("PA12 (SLS)", preis=100.0, preis_fest=True)
    F = teil(V=0.0375 / s["rho"])
    pulver = lambda stufe: posten(dict(posten=kosten._eine("sls", F, s, 10, 1, {}, stufe, None).posten), "Pulver")  # noqa: E731
    assert pulver(2) == pytest.approx(22.5) and pulver(0) == pytest.approx(3.75 * 0.3 / 0.17)


def test_fraesen_wie_angebote():
    """RFQdecoder: Gehäuse 120 x 80 x 45 aus 6082, Block 1,43 kg zu 7,72 €. Der Rohblock muss stimmen, und die Serie kostet einen Bruchteil des Einzelstücks."""
    s = w("EN AW-6082 T6")
    F = teil((120, 80, 45), 0.3)
    e, r = (kosten.rechne("fraesen3", F, s, n) for n in (1, 200))
    assert posten(r, "Rohblock") == pytest.approx(126 * 86 * 51 * s["rho"] * 5.4) and 6 < posten(r, "Rohblock") < 9.5
    assert e["stueck"] > 5 * r["stueck"] and 20 < r["stueck"] < 70


def test_metalldruck_nach_simpson():
    """Belichtungszeit = Volumen / (0,8 x Baurate), Nacharbeit 35 % der Gesamtkosten."""
    s = w("Ti-6Al-4V (L-PBF, geglüht)")
    F = teil((100, 60, 40), 0.2)
    r = kosten.rechne("lpbf", F, s, 1)
    assert posten(r, "Belichten") == pytest.approx(1.15 * F["V"] / (0.8 * 9.0) / 3600 * kosten.stundensatz("lpbf")[0])
    druck = posten(r, "Pulver", "Belichten", "Beschichten")
    n = posten(r, "Vorbereiten, Abtrennen, Stützen entfernen")
    assert n / (n + druck) == pytest.approx(0.35)


@pytest.mark.parametrize("s", werkstoffe.mitgeliefert(), ids=lambda s: s["name"])
def test_jeder_werkstoff_hat_preis_und_kosten(s):
    """Preis mit Lieferform und Beleg, und für jedes übliche Verfahren kommt eine stimmige Rechnung heraus."""
    assert 0.5 < s["preis"] < 1000 and s["preisart"].split(",")[0] in ("Schmelze", "Stab und Platte", "Pulver", "Filament")
    F = teil()
    v = kosten.vergleich(F, s, 250, 2)
    assert {r["verfahren"] for r in v["verfahren"]} == set(s["verfahren"]) and v["preis"] == s["preis"]
    for r in v["verfahren"]:
        assert sum(p["betrag"] for p in r["posten"]) == pytest.approx(r["stueck"]) and 0 < r["von"] < r["stueck"] < r["bis"] < 6 * r["stueck"]
        assert all(p["betrag"] >= 0 and p["art"] in kosten.SCHRITTE + kosten.ZUSCHLAEGE for p in r["posten"]) and r["gesamt"] == pytest.approx(250 * r["stueck"])
        assert all(math.isfinite(x) and x > 0 for x in r["kurve"])


@pytest.mark.parametrize("k", [k for k in fertigung.VERFAHREN if k != "frei"])
def test_verlauf_ueber_der_stueckzahl(k):
    """Mehr Teile kosten im Ganzen mehr und je Stück weniger. Nur ein neuer Satz Werkzeuge darf den Stückpreis kurz heben."""
    s = next(q for q in werkstoffe.mitgeliefert() if k in q["verfahren"])
    F = teil()
    e = [kosten.rechne(k, F, s, n) for n in kosten.MENGEN]
    for a, b in zip(e, e[1:]):
        assert b["gesamt"] > 0.98 * a["gesamt"] and b["stueck"] <= a["stueck"] * 1.12, (k, a["stueck"], b["stueck"])
    assert e[-1]["stueck"] <= e[0]["stueck"]
    assert kosten.rechne(k, F, s, 1000, 20)["stueck"] >= kosten.rechne(k, F, s, 1000, 1)["stueck"]
    gross = kosten.rechne(k, teil((600, 320, 160)), s, 1000)
    assert gross["stueck"] > kosten.rechne(k, F, s, 1000)["stueck"]


def test_eigene_preise():
    F, s = teil(), w("EN-GJS-450-18")
    n = kosten.rechne("sandguss", F, s, 500)
    assert kosten.rechne("sandguss", F, dict(s, preis=3.6), 500)["stueck"] > n["stueck"]
    fest = kosten.rechne("sandguss", F, dict(s, preis_fest=True), 500)
    assert fest["stueck"] == n["stueck"] and fest["bis"] < n["bis"]        # ein bekannter Preis macht die Spanne enger
    r = kosten.rechne("sandguss", F, s, 500, eigen=dict(werkzeug=5000))
    assert r["einmalig"] == pytest.approx(5000)
    r = kosten.rechne("sandguss", F, s, 500, eigen=dict(angebot=12.5, werkzeug=1000))
    assert r["stueck"] == pytest.approx(14.5) and r["von"] == r["bis"] == r["stueck"]
    assert kosten.rechne("sandguss", F, s, 500, eigen=dict(stunde="x", werkzeug=-3, angebot=float("nan")))["stueck"] == n["stueck"]
    alt = {k: v for k, v in s.items() if k != "preis"}
    assert kosten.rechne("sandguss", F, alt, 500)["stueck"] == n["stueck"] and kosten.uebliches(dict(gruppe="al")) > 3 and kosten.uebliches({}) == 5



def test_merkmale_am_quader():
    m = trimesh.creation.box((120, 60, 20))
    m.apply_transform(trimesh.transformations.rotation_matrix(0.5, (0.3, 1, 0.2)))      # schräg im Raum: der Hüllquader dreht sich mit
    F = kosten.merkmale(m.triangles, dict(anschluesse=[]))
    assert F["V"] == pytest.approx(144000) and F["A"] == pytest.approx(2 * (7200 + 2400 + 1200)) and np.allclose(sorted(F["kasten"]), (20, 60, 120), atol=0.5)
    assert F["dick"] == pytest.approx(20, abs=3) and F["rest3"] == F["rest5"] == 0 and F["seiten"] == 2 and all(a["hinterschnitt"] < 0.01 for a in F["achsen"])
    assert F["achsen"][F["achse"]]["flaeche"] == pytest.approx(72, rel=0.08)


def test_hinterschnitt_kostet():
    """Ein Rahmen, der längs einer Achse frei ist, und ein Kasten mit innerem Hohlraum, den kein Werkzeug erreicht."""
    a = np.arange(3)

    def rahmen(loch):
        """Quader 100 x 60 x 40 mit einem quaderförmigen Loch, aus Platten zusammengesetzt (Netze dürfen sich berühren)."""
        aus, halb, l = [], np.array([50, 30, 20.0]), np.array(loch, float)
        rest = halb.copy()
        for i in a:
            if l[i] >= halb[i]:
                continue
            for vz in (-1, 1):
                lo, hi = -rest, rest.copy()
                lo[i], hi[i] = (l[i], halb[i]) if vz > 0 else (-halb[i], -l[i])
                m = trimesh.creation.box(hi - lo)
                m.apply_translation((lo + hi) / 2)
                aus.append(m)
            rest[i] = l[i]
        return trimesh.util.concatenate(aus)
    offen = kosten.merkmale(rahmen((35, 15, 99)).triangles, dict(anschluesse=[]))
    assert offen["achse"] == 2 and offen["achsen"][2]["hinterschnitt"] == 0 and offen["achsen"][0]["hinterschnitt"] > 0.3 and offen["rest3"] == 0
    zu = kosten.merkmale(rahmen((35, 15, 10)).triangles, dict(anschluesse=[]))
    assert min(q["hinterschnitt"] for q in zu["achsen"]) > 0.1 and zu["rest3"] > 0.1 and zu["rest5"] > 0.1
    al, guss = w("EN AW-6082 T6"), w("EN-GJS-450-18")
    v = kosten.vergleich(zu, al, 100)
    assert all(r["nein"] for r in v["verfahren"]) and v["bereiche"] == []
    assert not any(r["nein"] for r in kosten.vergleich(offen, al, 100)["verfahren"])
    r = kosten.rechne("sandguss", zu, guss, 1000)
    assert any(p["name"] == "Kerne" for p in r["posten"]) and not r["nein"] and not any(p["name"] == "Kerne" for p in kosten.rechne("sandguss", offen, guss, 1000)["posten"])


def test_entformungsrichtung_und_bohrungen():
    """Ist die Zugrichtung bekannt, zählt sie. Bohrungen der Anschlüsse werden gebohrt und gelten nicht als Hinterschnitt."""
    m = trimesh.creation.box((80, 60, 40))
    z = np.array([1, 1, 0]) / np.sqrt(2)
    F = kosten.merkmale(m.triangles, dict(anschluesse=[]), zug=z)
    assert F["kasten"][2] == pytest.approx(140 / np.sqrt(2), abs=0.1) and F["kasten"][0] * F["kasten"][1] > 80 * 60 * 0.8
    d = dict(anschluesse=[dict(name="A", typ="lager", mitte=[0, 0, 0], achse=[1, 0, 0], radius=8, laenge=80), dict(name="B", typ="last", mitte=[0, 0, 20], achse=[0, 0, 1], form="flaeche", radius=None),
                          dict(name="C", typ="last", mitte=[30, 0, 0], achse=[0, 0, -1], radius=5, laenge=40, halblaenge=6)])
    ring = trimesh.creation.annulus(8, 30, 80)
    ring.apply_transform(trimesh.transformations.rotation_matrix(np.pi / 2, (0, 1, 0)))
    F = kosten.merkmale(ring.triangles, dict(anschluesse=d["anschluesse"][:1]))
    assert F["achsen"][1]["hinterschnitt"] < 0.01 and F["achsen"][2]["hinterschnitt"] < 0.01
    F = kosten.merkmale(m.triangles, d)
    assert F["richtungen"] == 2 and [s["art"] for s in F["stellen"]] == ["Bohrung", "Fläche", "Bohrung"] and F["stellen"][1]["cm2"] == pytest.approx(48) and F["stellen"][0]["cm2"] == pytest.approx(2 * np.pi * 8 * 80 / 100)


def test_kostenblatt():
    s = w("EN-GJS-450-18")
    v = kosten.vergleich(teil(), s, 1234)
    t = kosten.tabelle(v, s, 'Hebel; "groß"')
    assert t.startswith("\ufeffKostenblatt;\"Hebel; \"\"groß\"\"\"\r\n") and "Stückzahl;1234" in t and "Materialpreis in €/kg;1,8" in t
    for r in v["verfahren"]:
        assert "Rechenweg" in t and "Abschreibung" in t and all(f"{r['titel']};{z};" in t.replace('"', "") for z in ("Herstellkosten", "Gemeinkosten", "Gewinn", "Preis"))


@pytest.mark.parametrize("k", [k for k in fertigung.VERFAHREN if k != "frei"])
def test_kalkulation_geht_auf(k):
    """Schritte geben die Herstellkosten, dieselbe Summe kommt nach Kostenart heraus, mit Gemeinkosten und Gewinn wird daraus der Preis."""
    s = next(q for q in werkstoffe.mitgeliefert() if k in q["verfahren"])
    F = teil(stellen=[dict(name="A", art="Bohrung", d=20, l=40, cm2=25)] * 3, richtungen=2)
    for n in (1, 80, 5000):
        r = kosten.rechne(k, F, s, n, 2)
        nach = {h: sum(p["teile"].get(h, 0) for p in r["posten"]) for h in kosten.HERKUNFT}
        art = {a: sum(p["betrag"] for p in r["posten"] if p["art"] == a) for a in kosten.SCHRITTE + kosten.ZUSCHLAEGE}
        assert sum(nach.values()) == pytest.approx(r["hk"]) == pytest.approx(sum(art[a] for a in kosten.SCHRITTE)) and r["hk"] + art["Gemeinkosten"] + art["Gewinn"] == pytest.approx(r["stueck"])
        assert nach["Material"] > 0 and nach["Maschine"] > 0 and nach["Lohn"] > 0 and nach["Werkzeug"] >= art["Werkzeug"] - 1e-9 and 0 < art["Gewinn"] < art["Gemeinkosten"]
        for p in r["posten"]:
            assert set(p["teile"]) <= set(kosten.HERKUNFT) and all(x >= 0 for x in p["teile"].values()) and (p["art"] in kosten.ZUSCHLAEGE or sum(p["teile"].values()) == pytest.approx(p["betrag"]))
    a = kosten.rechne(k, F, s, 80, eigen=dict(angebot=20))
    assert a["hk"] is None and a["stueck"] == 20


def test_fraessatz_zerlegt():
    """85 €/h am Markt sind 68 €/h Maschine und Bediener, dazu 25 % Gemeinkosten und Gewinn. Heraus kommt derselbe Preis."""
    r = kosten.rechne("fraesen3", teil(), w("EN AW-6082 T6"), 100)
    p = next(q for q in r["posten"] if q["name"] == "Schruppen")
    assert p["betrag"] == pytest.approx(p["minuten"] / 60 * 68, rel=0.003) and p["teile"]["Lohn"] == pytest.approx(p["minuten"] / 60 * 49.5)


def test_stundensaetze_aus_bestandteilen():
    """Abschreibung, Zinsen, Raum, Energie, Instandhaltung und Lohn geben zusammen den Satz, der auch am Markt gilt."""
    a, z = kosten.stundensatz(("Beispiel Symestic", 360e3, 10, 35, 12, 100 * 8500 / 360e3, 3240, 3500 / 3240 + 12 * (0.2 - kosten.STROM)))
    assert a == pytest.approx(21.84, abs=0.01) and [q[0] for q in z][:5] == ["Abschreibung", "Zinsen", "Raum", "Energie", "Instandhaltung"]
    for k in kosten.MASCHINEN:
        a, z = kosten.stundensatz(k)
        satz = (a + (0 if k in ("lpbf", "sls", "fdm") else kosten.H["hand"][1])) * (1.25 if "fraesen" in k else 1)
        assert satz == pytest.approx(kosten.H[k][1], rel=0.03) and a == pytest.approx(sum(q[2] for q in z)), k
    for art, paare in ((kosten.DRUCKGUSS, ((2000, 71), (20000, 134))), (kosten.PRESSE, ((3000, 214),))):
        for x, soll in paare:
            assert kosten.stundensatz(kosten._anlage(art, x))[0] + 49.5 == pytest.approx(soll, rel=0.02)


@pytest.mark.parametrize("k", [k for k in fertigung.VERFAHREN if k != "frei"])
def test_jeder_posten_mit_rechenweg(k):
    """Kein Betrag ohne Rechenweg. Wo Arbeitszeit und Stundensatz stehen, ergeben sie zusammen Maschine und Lohn."""
    s = next(q for q in werkstoffe.mitgeliefert() if k in q["verfahren"])
    achsen = [dict(q, kerne=2, kernvolumen=4e4, hinterschnitt=0.02) for q in teil()["achsen"]]
    F = teil(achsen=achsen, stellen=[dict(name="Lager A", art="Bohrung", d=20, l=40, cm2=25)] * 3, richtungen=2)
    zahl = lambda t: float(t.split(" ")[0].replace(".", "").replace(",", "."))  # noqa: E731
    for n in (1, 80, 5000):
        r = kosten.rechne(k, F, s, n, 2)
        for p in r["posten"]:
            assert p["weg"] and all(len(q) == 2 and q[0] and q[1] and "nan" not in q[1] for q in p["weg"]), p["name"]
            z = dict(map(tuple, p["weg"]))
            if p["minuten"] and "Stundensatz" in z and p["name"] not in ("Schmelzen, Gießen, Ausschlagen", "Gedruckte Sandform", "Erwärmen und Schmieden"):
                assert p["teile"].get("Lohn", 0) + p["teile"].get("Maschine", 0) == pytest.approx(p["minuten"] / 60 * zahl(z["Stundensatz"]), rel=0.02), p["name"]
        assert r["saetze"] and all(sum(q[2] for q in x["zeilen"]) == pytest.approx(x["summe"]) for x in r["saetze"])
    e = kosten.rechne(k, F, s, 80, eigen=dict(stunde=99))
    assert [x["eigen"] for x in e["saetze"]].count(99.0) == 1, [(x["titel"], x["eigen"]) for x in e["saetze"]]


def test_server_rechnet_kosten(tmp_path):
    """Kosten gibt es erst am fertigen Teil. Ein geänderter Datenbankpreis wirkt sofort, das Ergebnis veraltet nicht."""
    W = server.Werkstatt(tmp_path)
    p = W.beispiel()["projekt"]
    n = p["aufgabe"]["name"]
    with pytest.raises(ValueError, match="fertigen Teil"):
        W.kosten(p, n)
    o = tmp_path / n
    (o / "ergebnis").mkdir()
    trimesh.creation.box((100, 40, 30)).export(o / "ergebnis" / "bauteil.stl")
    (o / "ergebnis" / "bauteil.json").write_text(json.dumps(dict(masse=0.852, bestanden=True)), encoding="utf-8")
    (o / "ergebnis" / "ergebnisnetz.json").write_text("{}")
    (o / "aufgabe.json").write_text(json.dumps(p["aufgabe"]), encoding="utf-8")
    v, _ = W.kosten(p, n)
    assert v["menge"] == 100 and v["preis"] == 1.8 and "Boothroyd" in v["preisart"] and v["mass"]["stellen"] == 3
    p["kosten"] = dict(menge=5000, lose=5, eigen=dict(sandguss=dict(werkzeug=4000)), material=None)
    assert not W.speichere(p, n)["veraltet"]
    v, _ = W.kosten(p, n)
    assert v["masse"] == pytest.approx(0.852, rel=1e-3) and v["menge"] == 5000 and v["lose"] == 5
    assert next(r for r in v["verfahren"] if r["verfahren"] == "sandguss")["einmalig"] == pytest.approx(4000)
    W.db.sichere({**werkstoffe.finde("EN-GJS-450-18"), "preis": 2.5}, "EN-GJS-450-18")
    teurer, _ = W.kosten(p, n)
    assert teurer["preis"] == 2.5 and not W.ergebnis(n)["veraltet"] and teurer["verfahren"][0]["stueck"] > v["verfahren"][0]["stueck"]
    p["kosten"]["material"] = 9
    assert W.kosten(p, n)[0]["preis"] == 9
    W.speichere(p, n)
    f, name = W.datei("kostenblatt.csv", n)
    assert name.endswith("Kosten.csv") and "Materialpreis in €/kg;9" in f.read_text(encoding="utf-8-sig")
    p["kosten"] = dict(menge="viele", lose=float("inf"), eigen="nichts")
    p["aufgabe"]["werkstoff"].update(name="Unbekannt")
    v, _ = W.kosten(p, n)
    assert v["menge"] == 100 and v["lose"] == 1 and "Gruppe" in v["preisart"]


def test_auch_unuebliche_paarungen():
    """Wer Stahl druckgießen oder eine unbekannte Gruppe fräsen will, bekommt eine Zahl und keinen Absturz."""
    from myzel.ermuedung import GRUPPEN
    for g in (*GRUPPEN, None):
        s = dict(name="Mein Stoff", gruppe=g, rho=5e-6)
        for k in fertigung.VERFAHREN:
            if k == "frei":
                continue
            for n in (1, 5000):
                r = kosten.rechne(k, teil(), s, n)
                assert 0 < r["von"] < r["stueck"] < r["bis"] < 1e6, (g, k)
        assert kosten.vergleich(teil(), s, 10, gewaehlt="druckguss")["verfahren"]
    for schlecht in (None, 0, "x"):
        with pytest.raises(ValueError, match="Dichte"):
            kosten.vergleich(teil(), dict(name="x", gruppe="al", rho=schlecht), 10)
