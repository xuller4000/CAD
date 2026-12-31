# Urheber: Tristan Glas, © 2026
"""Lastwege auf feinem Gitter: Schalen und schlanke Stäbe statt dicker Balken.

Ein Balken trägt Biegung und Torsion am leichtesten, wenn sein Material außen sitzt. Solche dünnen Wände kann die Suche nur finden, wenn
das Gitter sie auflöst. Darum wird hier mit einigen Hunderttausend Zellen gesucht und nicht mit einigen Zehntausend. Das Dichtefeld ist
durch den Filter schon glatt, die Oberfläche wird direkt daraus abgelesen.

Ablauf: Ausläufe an den Lagern festlegen, Dichte suchen (die Masse stellt sich dabei auf die Grenzspannung ein), Oberfläche ablesen,
Wanddicken nach der Spannung einstellen. Danach übernimmt das Umlagern auf dem Tetraedernetz."""
import json
import time
from pathlib import Path

import numpy as np
from scipy import ndimage

from . import haut, kern, optimum, umlage
from .aufgabe import Aufgabe, weich_max
from .feinform import nachgiebigkeit
from .fertigung import stabanteil
from .kern import nd
from .lauf import umfuellen
from .naehrboden import naehrboden
from .wachstum import Statik

WAND = 1.25                                                     # halbe Mindestwand in Rechengröße, mm
AUSLAUF = (0.1, 0.67, 0.32)                                     # Rand und Radius als Anteil des Bohrungsradius, Steigung


def weite(volumen, zellen):
    """Gitterweite in mm für einen Bauraum in mm³. Feiner als 0,8 mm lohnt nicht, gröber als 3 mm fehlen die Wände."""
    return float(np.clip((volumen / zellen)**(1 / 3), 0.8, 3.0))


def auslaeufe(norm, h, melde=print):
    """Ragt der Bauraum seitlich über die Stirnfläche eines großen Lagers, zieht hohes Material dort Biegung in die Lochkante, und keine
    Wandstärke hilft dagegen. Dort bleibt der Raum über der Stirnfläche frei und öffnet sich flach nach außen. Ob das Teil dabei steif
    bleiben kann, zeigt die beste Materialverteilung mit und ohne diesen Auslauf. Das Ergebnis steht danach in der Datei norm."""
    d = json.loads(Path(norm).read_text(encoding="utf-8"))

    def grenze():
        tmp = Path(norm).with_name("auslauf.json")
        tmp.write_text(json.dumps(d), encoding="utf-8")
        try:
            A = Aufgabe(tmp, h)
            return naehrboden(A, 0.2, 8, melde=None)[1].arbeit(), int(A.innen.sum())
        except ValueError:                                      # der Auslauf trennt Lager und Last
            return np.inf, 0
        finally:
            tmp.unlink()
    B, vorher = Aufgabe(norm, h), None
    for q, a in zip([q for q in d["anschluesse"] if q["typ"] != "sperre"], B.anschluesse):
        if a.typ != "lager" or a.flaeche or not a.rund or a.R < 15 or q.get("stirn"):
            continue
        vorher = vorher or grenze()
        q["stirn"] = [AUSLAUF[0] * a.R * B.m, AUSLAUF[1] * a.R * B.m, AUSLAUF[2]]
        neu = grenze()
        if neu[1] < 0.999 * vorher[1] and neu[0] < 1.1 * vorher[0]:
            melde(f"{a.name}: flacher Auslauf an der Stirnfläche, Steifigkeit dabei {100 * vorher[0] / neu[0]:.0f} %")
            vorher = neu
        else:
            del q["stirn"]
    Path(norm).write_text(json.dumps(d), encoding="utf-8")


def oberflaeche(auf, xf, h, wand, kehle, melde=print, fein=None):
    """Glatte Fläche aus dem Dichtefeld in Endauflösung. Rückgabe (g, loch, bau, o, h) wie endform().
    fein: (Aufgabe, Statik) auf einem feineren Gitter für die Frage, ob die Form noch zusammenhält. Auf dem groben Gitter der Suche berühren
    sich gerissene Enden noch, und die Form gilt als heil."""
    o = auf.g0 + auf.h / 2
    n = tuple(int(np.ceil((k - 1) * auf.h / h)) for k in auf.n)
    X = nd.Gitter(o, h, n)
    # Außerhalb des Bauraums laufen die Randwerte weiter, dort schneidet der Bauraum selbst
    w = nd.gaussian_filter(auf.innen.astype(np.float32), 1.0)
    x = np.where(auf.innen, xf, 0).astype(np.float32)
    x = np.where(auf.innen, x, nd.gaussian_filter(x, 1.0) / np.maximum(w, 1e-3) * (w > 1e-3)).astype(np.float32)
    g = nd.umgittern(nd.spline_filter(0.5 - x), o, auf.h, X, 3) * (4 * auf.h)
    bau, loch = bauraum(auf, X), umlage.bohrungen(auf, n, o, h)
    fest = weich_max(auf.formfelder(X)[0], bau, 1.0).astype(np.float32)
    stab = max(1.5, auf.verfahren.stab)
    st = Statik(auf)
    st.nur_nachweis()

    def rein(g):
        return kern.abstand(np.minimum(np.maximum(g, bau), fest).astype(np.float32), h)

    A, sf = fein or (auf, st)

    def c(g, A=A, st=sf):
        return nachgiebigkeit(A, umfuellen(g, (o, h), (A.g0 + A.h / 2, A.n, A.h)), st)
    fertig = lambda v: kern.abstand(umlage._groesstes(auf.verfahren.formen(v, h, bau, fest)), h)  # noqa: E731
    roh = rein(g)
    alt = c(roh, auf, st)
    # Bleibt das Feld grau, sind manche Wege nur ein Hauch, und die Mindestwand findet dort nichts zum Aufdicken. Hält die Form danach nicht so
    # gut zusammen wie das Feld, kommt vorher ringsum etwas dazu. Ein paar Gramm zu viel nimmt das Dimensionieren wieder ab, einen gerissenen
    # Weg kann es nur dick und krumm ersetzen
    beste = None
    for zugabe in (0.0, 0.3, 0.6, 0.9):
        g = fertig(rein(haut.schliessen(rein(wandstark(rein(roh - zugabe) if zugabe else roh, h, wand, stab)), h, kehle)))
        neu = c(g)
        if neu > 0 and (beste is None or neu < beste[0]):
            beste = neu, g
        if 0 < neu < 1.25 * alt:
            break
        melde(f"Dünne Wege reißen beim Aufdicken, Nachgiebigkeit {neu:.0f} statt {alt:.0f}" + (f", noch einmal mit {zugabe + 0.3:.1f} mm mehr" if zugabe < 0.9 else ""))
    if beste is None or beste[0] > 3 * alt:
        raise RuntimeError("Aus dem Dichtefeld entsteht kein tragendes Teil")
    heil, g = beste
    for staerke in (1.0, 0.3):
        v = fertig(rein(haut.schliessen(wandstark(rein(haut.straken(g, o, h, staerke, melde=melde)), h, wand, stab), h, kehle)))
        neu = c(v)
        if 0 < neu < 1.25 * heil:
            return v, loch, bau, o, h
        melde(f"Glätten mit Stärke {staerke:g} trennt einen Lastpfad, Nachgiebigkeit {neu:.0f} statt {heil:.0f}")
    return g, loch, bau, o, h


def wandstark(g, h, wand, stab=1.5):
    """Mindestdicke 2 x wand, für Stäbe das 1,5-Fache: Eine Wand stützt sich in der Breite selbst, ein Stab gleicher Dicke knickt.
    Der Übergang dazwischen läuft über rund eine Wanddicke, sonst steht dort ein Absatz."""
    g = kern.abstand(np.asarray(g, np.float32), h)
    v = haut.mindestdicke(g, h, wand)
    w, da = stabanteil(v, h, 2 * wand), (v < 0).astype(np.float32)
    w = nd.gaussian_filter(w * da, wand / h) / np.maximum(nd.gaussian_filter(da, wand / h), 1e-3)     # nur im Material gemittelt, die leere Umgebung zählt nicht
    dick = haut.mindestdicke(v, h, stab * wand)
    # Nach dem Überblenden stimmen die Abstände nicht mehr, und jedes Ausrunden danach würde kräftig auftragen
    return kern.abstand(np.where(np.abs(v) < 4 * wand, v + np.clip(w, 0, 1) * (np.minimum(dick, v) - v), v).astype(np.float32), h)


def bauraum(auf, X):
    """Abstandsfeld des Bauraums ohne Anschlussbohrungen, an den Lagern mit Auslauf."""
    bau = kern.netzabstand(auf.tri_zu, X.n, np.asarray(X.o), X.h, 8.0)
    s = umlage.sperrraum(auf, X)
    return bau if s is None else np.maximum(bau, s).astype(np.float32)


def stummel(auf, f, st, sigma, melde=print, anteil=0.08):
    """Glieder ohne nennenswerte Spannung abnehmen, solange das Teil dabei gleich steif bleibt. f: Feld auf dem Gitter von auf."""
    h, c0 = auf.h, nachgiebigkeit(auf, f, st)
    kg = h**3 * auf.werkstoff["rho"]
    for _ in range(4):
        vm = np.where((f < 0) & st.maske, st.mises(), 0).astype(np.float32)
        kalt = (f < 0) & auf.innen & (nd.maximum_filter(vm, 5) < anteil * sigma) & (auf.f_fest_glatt > 2 * h)
        if not kalt.any():
            break
        neu = np.where(ndimage.binary_dilation(kalt), np.maximum(f, 0.5 * h), f).astype(np.float32)
        neu = kern.abstand(umlage._groesstes(neu), h)
        dm = float(((f < 0) & (neu >= 0) & auf.innen).sum()) * kg
        if dm < 5e-4 or not 0 < nachgiebigkeit(auf, neu, st) < 1.02 * c0:
            break
        melde(f"Stummel: {1000 * dm:.0f} g ohne Spannung abgenommen")
        f = neu
    nachgiebigkeit(auf, f, st)
    return f


def dimensionieren(auf, f, st, sigma, wand, kehle, runden=40, schritt=0.6, p=16.0, rate=0.02, melde=print, merken=None, schlagen=None):
    """Material auf der Oberfläche dorthin verschieben, wo es die Spannungsspitzen wirklich senkt, und überall sonst abnehmen. Was ein
    Millimeter an jeder Stelle bringt, sagt die Ableitung des Spitzenmaßes, auch wenn die Spitze selbst am Rand des Bauraums liegt und
    nur die Gegenseite wachsen kann. f: Feld auf dem Gitter von auf. schlagen: Masse in kg, die ein anderer Anfang schon hat; wer nach der Hälfte der Runden noch weit
    darüber liegt, hört auf. Rückgabe: (Feld, Verlauf)."""
    h = auf.h
    zone = auf.innen & ~auf.fest
    kg = h**3 * auf.werkstoff["rho"]
    fest, bau = auf.f_fest_glatt, auf.f_bau
    f = kern.abstand(np.asarray(f, np.float32), h)
    verl, beste, gut, tempo, lage = [], None, None, 1.0, np.full(auf.n, 99, np.float32)
    st.adj = None
    i = 0
    while i <= runden:
        rho = np.clip(0.5 - np.maximum(f, -auf.f_loch) / h, 0, 1) * auf.innen
        st.rechne(rho, 1.0, tol=3e-3)
        c, vm, m = st.arbeit(), st.mises(), (rho > 0.5) & st.maske & zone
        spitze, masse = float(np.quantile(vm[m], 0.998)), float(rho.sum() * kg)
        if gut is None and not (np.isfinite(spitze) and np.isfinite(c) and c > 0):
            raise RuntimeError("Die Form trägt die Last nicht")
        if gut is not None and not (0 < c < 1.3 * gut[1] and spitze < max(1.6 * gut[2], 1.5 * sigma)):    # ein Strang ist gerissen: zurück, kleiner weiter
            tempo *= 0.5
            melde(f"  Schritt {i}: Spitze {spitze:.0f} MPa, Nachgiebigkeit {c:.0f}, zurück auf {gut[2]:.0f} MPa und kleiner weiter")
            st.vergiss()
            st.adj, i, f = None, i + 1, gut[0]
            # Gerissen ist immer eine dünne Stelle, die das Gitter kaum noch auflöst. Alle dünnen Stellen werden etwas dicker und bleiben es
            d = umlage.duenne_waende(f, h, wand)
            f = np.where(d, np.maximum(f - 0.4 * h, np.minimum(bau, f)), f).astype(np.float32)
            lage, gut = np.where(d, f, lage), (f, *gut[1:])
            if tempo < 0.05:
                break
            continue
        tempo = min(1.0, 1.15 * tempo)
        if gut is None or spitze < 1.03 * gut[2] or spitze < sigma:
            gut = f, c, spitze
        pn, d, vm = optimum.spannungsmass(st, rho, sigma, p, zone, tol=1e-2, penal=1.0)
        voll, text = spitze / sigma, ""                         # Auslastung: Spannung oder Verschiebung, was enger ist
        if auf.weg:
            weg, dw = st.weggefaelle(rho)
            q, text = weg / auf.weg.max, f"  Verschiebung {weg:.3g} von {auf.weg.max:.3g} mm"
            a, b = (v / max(voll, q) for v in (voll, q))
            d = pn * (a**20 * d / pn + b**20 * dw) / (a**20 + b**20)
            voll = max(voll, q)
        verl.append(dict(it=i, masse=masse, spitze=spitze, c=c, voll=voll))
        # Verglichen wird die Masse, die das Teil bei voller Ausnutzung hätte
        wert = masse * max(1.0, voll)**1.5
        if beste is None or wert < beste[0]:
            beste = wert, f, i
        if merken:
            merken(i, f, vm)
        if melde and (i % 10 == 0 or i == runden):
            melde(f"Dimensionieren {i}/{runden}  {masse:.3f} kg  Spitze {spitze:.0f} von {sigma:.0f} MPa  Nachgiebigkeit {c:.0f}{text}")
        if i == runden or schlagen and i == runden // 2 and beste[0] > 1.25 * schlagen:
            break
        rand = ((np.abs(f) < 0.8 * h) & auf.innen).astype(np.float32)
        G = nd.gaussian_filter(np.where(rand > 0, -d / pn, 0).astype(np.float32), 2.5 / h) / np.maximum(nd.gaussian_filter(rand, 2.5 / h), 1e-3)
        nah = np.abs(f) < 3 * h
        duenn = umlage.duenne_waende(f, h, wand)
        lage = np.where(duenn & (lage > 50), f, lage)           # feste Vergleichslage: dünne Wände wachsen, werden aber nie dünner als jetzt
        zu, weg = bau[nah] < f[nah] - 0.3, (fest[nah] > f[nah] + 0.3) & ~duenn[nah]
        Gn, fl = G[nah], rand[nah] / 1.6                        # Zellen in der Randschicht, je h² Fläche
        fehlt = float(np.log(voll))
        brauch = np.clip(0.35 * fehlt, -0.03, 0.15) / h         # Ableitung je Zelle: ein Millimeter trägt 1/h Zellen auf

        # Was nahe an der Grenze arbeitet, wird kaum abgetragen, sonst pendelt es
        schonen = np.clip((0.93 - nd.maximum_filter(np.where(m, vm, 0).astype(np.float32), 5)[nah] / sigma) / 0.4, 0, 1)

        def bewegung(tau):
            v = np.tanh(1.5 * np.log(np.maximum(Gn, 1e-3 * tau) / tau)) * schritt * tempo * (1 - 0.6 * i / runden)
            return np.where(v > 0, v * zu, v * weg * schonen)
        a, b = np.log(max(np.quantile(np.abs(Gn), 0.02), 1e-14)), np.log(max(float(Gn.max()), 1e-13))
        for _ in range(30):
            t = (a + b) / 2
            a, b = (t, b) if (bewegung(np.exp(t)) * Gn * fl).sum() / h > brauch * h else (a, t)
        w = bewegung(np.exp(a))
        # Weit über der Grenze wird nur umgeschichtet, sonst geht höchstens dieser Anteil der Masse je Schritt
        auf_, ab = (w * fl)[w > 0].sum() / h, -(w * fl)[w < 0].sum() / h
        erlaubt = auf_ + rate * rho.sum() * np.clip(1 - fehlt / 0.1, 0, 1)
        v = np.zeros(f.shape, np.float32)
        v[nah] = np.where(w < 0, w * min(1.0, erlaubt / max(ab, 1e-9)), w)
        neu = umlage.glaetten(np.where(nah, f - nd.gaussian_filter(v, 1.5 / h), f).astype(np.float32), 0.8, h)
        neu = np.minimum(np.where(lage < 50, np.minimum(neu, lage), neu), fest)
        neu = np.maximum(neu, np.minimum(bau, fest)).astype(np.float32)
        if i % 4 == 3 or i >= runden - 2:
            neu = np.maximum(haut.rillen_fuellen(kern.abstand(neu, h), h, kehle), bau)
        f, i = kern.abstand(umlage._groesstes(auf.verfahren.formen(neu, h, bau, fest)), h), i + 1
    melde(f"Dimensionieren: Schritt {beste[2]} gewählt")
    return beste[1], verl


def dichte(norm, masse, sigma, zellen, schritte=50, r_filter=None, melde=print, merken=None, faktor=1.0, breite=1.0, keim=0):
    """Beste Materialverteilung auf dem feinen Gitter. faktor: Startet mit so viel mal mehr freiem Material, die Ringe stehen fest. breite: Vielfaches
    der üblichen Filterweite, größer gibt weniger und dickere Stränge. keim: 0 oder die Nummer einer zufälligen Störung des Anfangs. Rückgabe: (Aufgabe, Dichtefeld)."""
    M = merken or (lambda *a: None)
    C = Aufgabe(norm, 4.0)
    h = weite(C.innen.sum() * C.h**3, zellen)
    auslaeufe(norm, max(4.0, h), melde)
    A = Aufgabe(norm, h)
    haut.vorbereiten(A)
    V = A.verfahren
    wand = V.dicke(max(WAND, 0.6 * h))
    voll = A.innen.sum() * h**3 * A.werkstoff["rho"]
    ringe = float(A.fest.sum() * h**3 * A.werkstoff["rho"])
    masse = float(np.clip(ringe + faktor * max(masse - ringe, 0.3 * ringe), 1.3 * ringe, 0.6 * voll))
    melde(f"Feines Gitter: {A.innen.sum() / 1000:.0f} Tausend Zellen, {h:.2f} mm, Wände ab {2 * wand:.1f} mm, Start mit {masse:.3f} kg, davon {ringe:.3f} kg Ringe")
    x, st = naehrboden(A, min(0.5, masse / voll), 14, melde=melde)
    if keim:                                                    # Wolken von rund 25 mm, die den Anfang um höchstens ein Drittel heben oder senken
        w = nd.gaussian_filter(np.random.default_rng(keim).standard_normal(A.n).astype(np.float32), 12.0 / h)
        x = np.where(A.innen & ~A.fest, np.clip(x * (1 + np.clip(0.17 * w / w.std(), -0.34, 0.34)), 0, 1), x)
    M("naehrboden", A, x)
    r = optimum.optimiere(A, x, masse, sigma, breite * (r_filter or max(2.25 * h, 1.5 * wand)), (schritte, 0), melde=melde, statik=st, ziel=sigma, schranke=st.arbeit(),
                          merken=lambda it, xf, rho, vm: M("lastweg", A, (0.5 - rho) * A.h))
    return A, r["xf"]


# Weitere Anfänge liegen um den bis dahin leichtesten: Vielfaches seiner Startmasse, Filterbreite, zufällige Störung ja oder nein
WEITERE = ((0.8, 1.0, 0), (1.0, 1.2, 0), (1.0, 1.0, 1), (1.25, 1.0, 1), (0.9, 0.87, 1), (0.8, 1.2, 1), (1.0, 1.0, 1), (0.7, 1.0, 1), (1.1, 1.2, 1))


def leichteste(norm, masse, sigma, zellen, anfaenge=(1.0, 0.6, 1.6), melde=print, merken=None, runde=None, weitere=0, **kw):
    """Die Suche findet immer nur das nächstgelegene Tal, und welches, entscheidet der Anfang. Darum mehrere Anfänge, der leichteste gewinnt.
    anfaenge: Vielfache der Startmasse zwischen den Ringen. weitere: so viele Anfänge zusätzlich, in der Nähe des leichtesten.
    runde(k, n) meldet den Beginn von Anfang k. Rückgabe wie suche()."""
    beste, fehler, n, mitte = None, None, len(anfaenge) + weitere, (1.0, 1.0)
    for k in range(n):
        q, breite, keim = (anfaenge[k] if k < len(anfaenge) else mitte[0]), 1.0, 0
        if k >= len(anfaenge):
            a, b, zufall = WEITERE[(k - len(anfaenge)) % len(WEITERE)]
            q, breite, keim = q * a, min(1.4, max(0.8, mitte[1] * b)), k if zufall else 0
        if runde:
            runde(k, n)
        melde(f"Anfang {k + 1} von {n}: {q:.2g}-fache Startmasse zwischen den Ringen".replace(".", ",") + (f", Stränge {breite:.2g}-mal so breit".replace(".", ",") if breite != 1 else "") + (", zufällig gestört" if keim else ""))
        try:
            z = suche(norm, masse, sigma, zellen, melde=melde, merken=merken, faktor=q, breite=breite, keim=keim, schlagen=beste and beste[0][2], **kw)
        except MemoryError:
            raise
        except Exception as e:                                  # einer darf scheitern, woran auch immer, solange ein anderer trägt
            fehler = e
            melde(f"Anfang {k + 1} trägt nicht: {type(e).__name__}, {e}")
            continue
        melde(f"Anfang {k + 1}: {z[2]:.3f} kg bei voller Ausnutzung")
        if beste is None or z[2] < beste[0][2]:
            beste, mitte = (z, k), (q, breite)
        del z
    if beste is None:
        raise fehler
    melde(f"Am leichtesten ist Anfang {beste[1] + 1} mit {beste[0][2]:.3f} kg, damit geht es weiter")
    return beste[0]


def schwache_streben(f, h, vm, zone, sigma, wand, voll=0.6):
    """Streben, die schon an der Mindestwand liegen und trotzdem kaum tragen, die schwächste zuerst. Dünner dürfen sie nicht werden, also hilft
    nur, sie ganz wegzulassen und ihre Kraft den anderen zu geben. Tote Enden zählen nicht, die nimmt umlage.nasen_weg ab.
    voll: bis zu dieser Auslastung gilt eine Strebe als schwach. Rückgabe: Liste aus (Auslastung, Maske, Volumen in mm³)."""
    innen, aus, teile = f < 0, [], []
    dick = kern.abstand(haut.oeffnen(f, h, 1.35 * wand), h) < 0.35 * wand
    lab, _ = ndimage.label(innen & zone & ~dick)
    kugel = np.ones((3, 3, 3), bool)
    for i, sl in enumerate(ndimage.find_objects(lab), 1):
        lo = [max(q.start - 4, 0) for q in sl]
        sl = tuple(slice(a, q.stop + 4) for a, q in zip(lo, sl))
        m = lab[sl] == i
        inhalt = m.sum() * h**3
        if inhalt < 4 * (2 * wand)**3:                          # ein Krümel am Rand einer dicken Stelle, keine Strebe
            continue
        ansatz, n = ndimage.label(ndimage.binary_dilation(m, kugel, iterations=2) & innen[sl] & ~ndimage.binary_dilation(m), kugel)
        for a in range(1, n + 1) if n > 2 else ():              # ein Zweig von jedem Ansatz bis zur ersten Gabelung
            zweig = _zweig(m, ansatz == a)
            if zweig is not None:
                teile.append((sl, zweig))
        if n > 1:
            teile.append((sl, m))
    for sl, m in teile:
        last = float(np.quantile(vm[sl][m], 0.9)) / sigma
        if last < voll and m.sum() * h**3 > 4 * (2 * wand)**3:
            maske = np.zeros(f.shape, bool)
            maske[sl] = m
            aus.append((last, maske, float(m.sum()) * h**3))
    return sorted(aus, key=lambda q: q[0])


def _zweig(m, start):
    """Die Zellen von m, die ein bei start gelegtes Feuer erreicht, bevor seine Front in zwei Teile zerfällt. None: Sie zerfällt nie."""
    kugel, da = np.ones((3, 3, 3), bool), start.copy()
    fronten = []
    while True:
        front = ndimage.binary_dilation(da, kugel) & m & ~da
        if not front.any():
            return None
        fronten.append(front)
        da |= front
        lab, n = ndimage.label(front | (fronten[-2] if len(fronten) > 1 else front), kugel)
        if n > 1 and np.sort(np.bincount(lab.ravel())[1:])[-2] > 5 and len(fronten) > 3:
            return np.any(fronten[:-3], 0)


def ausduennen(B, z, masse, sigma, versuche=4, runden=16, melde=print, merken=None):
    """Weniger, dafür kräftigere Streben: Die schwächste Strebe an der Mindestwand fällt probeweise weg, der Rest wird neu dimensioniert.
    Behalten wird das nur, wenn das Teil bei voller Ausnutzung leichter ist. Eingabe und Rückgabe wie suche()."""
    M, V, h = merken or (lambda *a: None), B.verfahren, B.h
    wand, kehle = V.dicke(WAND), V.kehle(3.0)
    o, zone, rho = B.g0 + h / 2, B.innen & ~B.fest, B.werkstoff["rho"]
    f = kern.abstand(np.maximum(umfuellen(z[0], (z[3], z[4]), (o, B.n, h)), B.f_bau).astype(np.float32), h)
    st = Statik(B)
    st.nur_nachweis()

    def spannung(g):
        st.rechne(np.clip(0.5 - np.maximum(g, -B.f_loch) / h, 0, 1) * B.innen, 1.0, tol=3e-3)
        return st.arbeit(), st.mises()
    c0, vm = spannung(f)
    geprueft, weg, gut = np.zeros(f.shape, bool), 0.0, f
    for _ in range(versuche):
        offen = [q for q in schwache_streben(gut, h, vm, zone, sigma, wand) if (geprueft & q[1]).sum() < 0.3 * q[1].sum()]
        if not offen:
            break
        last, maske, inhalt = offen[0]
        geprueft |= maske
        neu = haut.faeden_raus(kern.abstand(np.where(maske, np.maximum(gut, 0.5 * h), gut).astype(np.float32), h), h, 0.7 * wand)
        neu = kern.abstand(umlage._groesstes(np.minimum(neu, B.f_fest_glatt)), h)
        if B.fest.any() and (neu[B.fest] > 0.5 * h).mean() > 0.02:       # ein Ring hinge in der Luft
            continue
        c = spannung(neu)[0]
        if not 0 < c < 2.5 * c0:
            melde(f"  Strebe mit {inhalt * rho * 1000:.0f} g wird gebraucht, ohne sie gibt das Teil {c / c0:.1f}-mal so weit nach")
            st.vergiss()
            continue
        try:
            neu, verl = dimensionieren(B, neu, st, 0.95 * sigma, wand, kehle, runden, melde=lambda *_: None, merken=lambda it, g, vm: M("wand", B, g))
        except RuntimeError:
            st.vergiss()
            continue
        m = min(v["masse"] * max(1.0, v["voll"])**1.5 for v in verl)
        melde(f"  Ohne die Strebe mit {inhalt * rho * 1000:.0f} g ({100 * last:.0f} % ausgelastet): {m:.3f} statt {masse:.3f} kg, " + ("sie bleibt weg" if m < 0.995 * masse else "sie bleibt"))
        if m < 0.995 * masse:
            weg, masse, gut = weg + 1, m, neu
            c0, vm = spannung(gut)
    if not weg:
        return B, z, masse
    return B, aufs_feine(B, gut, z, wand, kehle), masse


def suche(norm, masse, sigma, zellen, schritte=50, runden=36, h_form=0.92, r_filter=None, melde=print, merken=None, faktor=1.0, breite=1.0, keim=0, schlagen=None):
    """masse: Startmasse in kg. sigma: Grenzspannung in MPa. Rückgabe: (Aufgabe, (g, loch, bau, o, h), Masse bei voller Ausnutzung)."""
    t0 = time.time()
    # Eine dicke Mindestwand muss die Suche von Anfang an kennen. Sonst findet sie dünne Rippen, die danach nur aufgedickt werden. Zu breit
    # gefiltert bleibt von schlanken Wegen aber nur Grau übrig, dann noch einmal feiner
    wand = Aufgabe(norm, 6.0).verfahren.dicke(WAND)
    for r in (r_filter,) if r_filter or wand < 1.6 * WAND else (3.1 * wand, 2.2 * wand):
        try:
            A, xf = dichte(norm, masse, sigma, zellen, schritte, r, melde, merken, faktor, breite, keim)
            z = forme(norm, A, xf, sigma, runden, h_form, melde, merken, schlagen=schlagen)
            break
        except RuntimeError as e:
            if not r or r <= 2.2 * wand:
                raise
            melde(f"{e}, noch einmal mit feineren Wegen")
    melde(f"Lastwege fertig nach {time.time() - t0:.0f} s")
    return z


def aufs_feine(B, f, z, wand, kehle):
    """Das Feld f vom Rechengitter der Aufgabe B auf das feine Gitter von z = (g, loch, bau, o, h)."""
    X = nd.Gitter(z[3], z[4], z[0].shape)
    fest = weich_max(B.formfelder(X)[0], z[2], 1.0).astype(np.float32)

    def rein(g):
        return kern.abstand(np.minimum(np.maximum(g, z[2]), fest).astype(np.float32), z[4])
    g = rein(umfuellen(f, (B.g0 + B.h / 2, B.h), (z[3], z[0].shape, z[4])))
    g = rein(haut.schliessen(wandstark(g, z[4], 0.9 * wand, 1.2), z[4], kehle))
    return (kern.abstand(umlage._groesstes(B.verfahren.formen(g, z[4], z[2], fest)), z[4]), *z[1:])


def forme(norm, A, xf, sigma, runden=30, h_form=0.92, melde=print, merken=None, wand=None, stab=1.5, **kw):
    """Vom Dichtefeld zur dimensionierten Form. Rückgabe: (Aufgabe, (g, loch, bau, o, h), Masse bei voller Ausnutzung)."""
    M, V, h = merken or (lambda *a: None), A.verfahren, A.h
    wand, kehle = V.dicke(wand or max(WAND, 0.6 * h)), V.kehle(3.0)
    B = Aufgabe(norm, max(0.75 * h, 1.2))
    haut.vorbereiten(B)
    o = B.g0 + B.h / 2
    st = Statik(B)
    st.nur_nachweis()
    z = oberflaeche(A, xf, h_form, wand, kehle, melde, (B, st))
    z = umlage.anbinden(B, z, melde=melde, hals=wand / 1.5)
    f = stummel(B, umfuellen(z[0], (z[3], z[4]), (o, B.n, B.h)), st, sigma, melde)
    f, verl = dimensionieren(B, f, st, 0.95 * sigma, wand, kehle, runden, melde=melde, merken=lambda it, g, vm: M("wand", B, g), **kw)
    return B, aufs_feine(B, f, z, wand, kehle), min(v["masse"] * max(1.0, v["voll"])**1.5 for v in verl)
