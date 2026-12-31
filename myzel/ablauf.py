# Urheber: Tristan Glas, © 2026
"""Ein Aufruf für alles: Einstellungen aus Bauteilgröße, Grenzspannung und Gründlichkeit ableiten, rechnen, nachweisen, ausgeben."""
import json
import shutil
import time
from functools import partial
from pathlib import Path

import numpy as np

from . import ansicht, feinform, fertigung, haut, kern, lastweg, nachweis, stuetzlinie, umlage
from .aufgabe import Aufgabe, fensterplan, lade_netz
from .fkm import Statik
from .kerben import kerbwachstum
from .kern import nd
from .lauf import VOREINSTELLUNG, lauf
from .naehrboden import naehrboden

# raster: Faktor auf alle Gitterweiten, zellen: Gitter der Lastwegsuche, danach Rundenzahlen
STUFEN = dict(
    entwurf=dict(raster=1.5, zellen=120e3, grob=dict(optimum=18, anpassung=8, haut=5, runden=2, haut_fein=8), schritte=5, ziele=1, kerbrunden=2, umlage=16, strak=((0.4, 10.0),), netze=1),
    standard=dict(raster=1.15, zellen=300e3, grob=dict(optimum=26, anpassung=14, haut=7, runden=3, haut_fein=16), schritte=8, ziele=2, kerbrunden=4, umlage=33, strak=((0.37, 10.0), (0.67, 10.0, 2.0)), netze=2),
    fein=dict(raster=1.0, zellen=550e3, grob={}, schritte=9, ziele=2, kerbrunden=6, umlage=45, strak=((0.3, 10.0), (0.52, 10.0), (0.75, 10.0, 2.0)), netze=2),
)


def volumen(T):
    return abs(float(np.einsum("ij,ij->", T[:, 0], np.cross(T[:, 1], T[:, 2])))) / 6


def massstab(tri):
    """Längenfaktor der Voreinstellungen. Sie sind an Teilen mit 0,3 bis 4 Liter Bauraum erprobt; kleinere und größere werden skaliert.

    Dünne Platten bekommen mehr Rechengröße, bis die Dicke vom Gitter aufgelöst wird oder die 4 Liter erreicht sind."""
    V = volumen(tri)
    dicke = 4 * V / np.linalg.norm(np.cross(tri[:, 1] - tri[:, 0], tri[:, 2] - tri[:, 0]), axis=1).sum()    # 2 V / Oberfläche
    m, voll = np.clip((V / 0.3e6)**(1 / 3), 0.02, 1), (V / 4e6)**(1 / 3)
    return float(max(min(m, dicke / 14), min(m, voll)) * np.clip(voll, 1, 5))


def einstellungen(d, V, stufe="standard", anteil=0.2):
    """(grob, fein, umlage) für die Aufgabe d (JSON-Inhalt); V = Bauraumvolumen in Rechengröße, mm³."""
    S, w = STUFEN[stufe], d["werkstoff"]
    zul, q = float(w["sigma_zul"]), S["raster"]
    grob = {**S["grob"], "masse": anteil * V * w["rho"], "p99": 0.82 * zul, "h": 2.5 * q, "h_fein": 1.5 * q, "h_form": 0.8 * q}
    fein = dict(h=1.5 * q, ziele=(0.8 * zul, 0.67 * zul)[:S["ziele"]], schritte=S["schritte"], kerbziel=0.78 * zul, kerbrunden=S["kerbrunden"],
                grenze=zul, spitze=zul, kante=5.0 * q**0.5, kontrolle=2.2 * q**0.5 if S["netze"] == 2 else None, netze=tuple(v * q**0.5 for v in ((4.0, 3.2) if S["netze"] == 2 else (4.0,))))
    return grob, fein, dict(runden=S["umlage"], netz=4.0 * q**0.5)


def zugrichtung(norm, d, m, h, melde=print):
    """Legt fest, in welche Richtung entformt oder gefräst wird, und dreht dafür nötigenfalls das Rechengitter. Schreibt es in die Datei norm."""
    f = d.get("fertigung") or {}
    if fertigung.VERFAHREN[f.get("verfahren") or "frei"].get("zwang") != "zug":
        return
    v = fertigung.vektor(f.get("zug"))
    if v is None:
        A = Aufgabe(norm, h)
        q, kosten = fertigung.zugachse(A, naehrboden(A, 0.2, 14, melde=None)[0])
        v = A.Q[q]
        melde(f"Entformungsrichtung: {'xyz'[q]}-Achse des Gitters, Füllmaterial je Achse {', '.join(f'{100 * k:.0f} %' for k in kosten)}")
    else:
        k = d.get("kos") or dict(ursprung=[0, 0, 0], x=[1, 0, 0], z=[0, 0, 1])
        z, x = (np.asarray(k[q], float) / np.linalg.norm(k[q]) for q in "zx")
        if max(abs(v @ z), abs(v @ x), abs(v @ np.cross(z, x))) < 0.99999:      # schräg zum Gitter: eigenes KOS mit z in Zugrichtung
            x = np.eye(3)[np.argmin(np.abs(v))]
            d = {**d, "kos": dict(ursprung=k["ursprung"], z=v.tolist(), x=(x - v * (x @ v)).tolist())}
    d = {**d, "fertigung": {**f, "zug": np.asarray(v, float).tolist()}}
    norm.write_text(json.dumps(d), encoding="utf-8")


def bohrung_bei(auf, ort):
    """Name der Bohrung, auf deren Wand oder Kante der Punkt ort liegt, sonst None."""
    for a in auf.anschluesse:
        r, z = a.radial(np.asarray(ort, float)[None])
        if a.R - 0.5 < r[0] < a.R + max(1.0, 0.04 * a.R) and abs(z[0]) < a.L / 2 + 1:
            return a.name
    return None


def voller_bauraum(B, z, grenze, sitze, netz, melde=print):
    """Findet das Umlagern keine haltende Form: Hielte wenigstens der ganze Bauraum? Rückgabe: seine Spitze, wo sie sitzt, und ob er hält."""
    bau, o, h = z[2], np.asarray(z[3], float), float(z[4])
    stirn = umlage.sperrraum(B, nd.Gitter(o, h, bau.shape))
    g = bau if stirn is None else np.maximum(bau, stirn)
    try:
        e = umlage.spannungen(B, kern.abstand(g.astype(np.float32), h), umlage.bohrungen(B, g.shape, o, h), o, h, netz, sitze)
    except RuntimeError as x:                                   # nur eine Auskunft, kein Nachweis
        return melde(f"Voller Bauraum nicht prüfbar: {x}")
    i = int(e.s.argmax())
    melde(f"Zum Vergleich der volle Bauraum: {e.masse:.3f} kg, Spitze {e.s[i]:.0f} von {grenze:.0f} MPa bei {np.round(e.X[i]).astype(int).tolist()}")
    if B.weg:
        melde(f"Verschiebung dabei {e.weg:.3g} von {B.weg.max:.3g} mm")
    return dict(max=float(e.s[i]), ort=e.X[i].tolist(), masse=float(e.masse), haelt=bool(e.s[i] <= grenze and (not B.weg or e.weg <= B.weg.max)), **({"weg": e.weg} if B.weg else {}))


def steif_genug(norm, zellen=6e4):
    """Vor der langen Suche: Gibt schon der volle Bauraum mehr nach als erlaubt? Das grobe Gitter liegt ein paar Prozent daneben, darum nur, wenn es klar ist."""
    A = Aufgabe(norm, 4.0)
    if not A.weg:
        return
    A = Aufgabe(norm, lastweg.weite(A.innen.sum() * A.h**3, zellen))
    st = lastweg.Statik(A)
    st.nur_nachweis()
    st.rechne(A.innen.astype(np.float32), 1.0, tol=1e-3)
    weg = st.weg(A.innen.astype(np.float32))[0]
    if weg > 1.15 * A.weg.max:
        z = lambda v: f"{v * A.m:.3g}".replace(".", ",")  # noqa: E731
        raise ValueError(f"Selbst der volle Bauraum gibt rund {z(weg)} mm nach, erlaubt sind {z(A.weg.max)} mm. Es hilft mehr Bauraum, ein steiferer Werkstoff oder eine größere erlaubte Verschiebung.")


def groesster_weg(B, nachweise):
    """Größte Verschiebung aus den Nachweisen nach der Vorgabe B.weg in Rechengröße und der Lastfall dazu."""
    return max(((f["u"] if B.weg.last else f["weg"]["max"]), f["name"]) for n in nachweise for f in n.get("faelle", ()))


def straenge(norm, ordner, grob, fein, h_form, melde, merken, phase, vorschau):
    """Der Weg über gewachsene Stränge: gröberes Gitter, dicke Glieder. Springt ein, wenn das feine Gitter keine tragende Form liefert.
    Rückgabe: (Aufgabe, (g, loch, bau, o, h), g nach dem Ausheilen der Kerben)."""
    r = lauf(norm, melde=melde, merken=merken, **grob)
    B, f, _ = feinform.feinform(norm, r, melde=melde, merken=merken, **{k: fein[k] for k in ("h", "ziele", "schritte")})
    phase("Oberfläche straken", 0.8)
    z = feinform.nachstraken(B, feinform.feine_endform(B, f, h_form, 5.0, 0, melde), melde=melde)
    zeige = lambda g: vorschau(np.maximum(np.asarray(g, np.float32), -umlage.bohrungen(B, g.shape, z[3], float(z[4]))), z[3], float(z[4]), B)  # noqa: E731
    z = umlage.anbinden(B, z, melde=melde)
    zeige(z[0])
    phase("Kerben ausheilen", 0.85)

    def kerbe(i, g):
        phase("Kerben ausheilen", 0.85 + 0.12 * i / max(1, fein["kerbrunden"]))
        zeige(g)
    g, kerben, _ = kerbwachstum(B, *z, fein["kerbziel"], fein["kerbrunden"], ordner=str(ordner / "ccx"), melde=melde, merken=kerbe)
    phase("Wellen ausgleichen", 0.98)
    g = feinform.ausgleichen(B, (g, *z[1:]), melde=melde)
    zeige(g)
    return B, z, g


def augen_rund(A, f):
    """Fürs Bild: Im Dichtefeld sind Ringe und Auflagen ganze Zellen und sähen angenagt aus. Hier kommen sie aus ihrem genauen Abstand, das übrige
    Feld läuft von außen weich hinein."""
    f = np.asarray(f, np.float32)
    w = (~A.fest).astype(np.float32)
    g = np.maximum(nd.gaussian_filter(w, 1.0), 1e-6)
    f = np.where(A.fest, np.where(g > 1e-3, nd.gaussian_filter(f * w, 1.0) / g, 0.5 * A.h), f)
    return np.maximum(np.minimum(f, A.f_fest_glatt), np.where(A.f_fest_glatt < 0.5 * A.h, A.f_bau, -1e3)).astype(np.float32)


def ringe(auf, X, T, vm, zul, masse):
    """Welche Lagerringe leichter sein dürften: Sie sind Pflichtmaterial, die Auslegung kann daran nichts abnehmen, auch wenn sie kaum tragen.
    X, T, vm: Netz des fertigen Teils in echten Maßen und Spannung je Knoten.
    Rückgabe: Liste aus dict(name, masse, spannung, laenge, kurz, spart, fenster). kurz: mögliche Länge, spart und fenster: kg durch Kürzen und durch Aussparen, 0 = lohnt nicht."""
    V = X[T[:, :4]]
    kg = np.abs(np.einsum("ij,ij->i", np.cross(V[:, 1] - V[:, 0], V[:, 2] - V[:, 0]), V[:, 3] - V[:, 0])) / 6 * auf.werkstoff["rho"]
    aus = []
    for a in auf.anschluesse:
        if a.typ not in ("lager", "last") or a.flaeche or not a.rund or not a.wand:
            continue
        r, z = a.radial(V.mean(1))
        drin = (r < a.R + a.wand + 1) & (np.abs(z) < a.L / 2)
        if not drin.any():
            continue
        s, m = float(np.quantile(vm[np.unique(T[drin, :4])], 0.95)), float(kg[drin].sum())
        # Mit der Länge steigt die Spannung im gleichen Maß. Höchstens ein Drittel und 18 mm weniger, so weit bleibt die alte Bohrung frei
        kurz = float(np.ceil(max(a.L * max(0.65, s / (0.6 * zul)), a.L - 18)))
        spart = m * (1 - kurz / a.L)
        # Zwischen den Stegen bleibt gut ein Viertel des Rings, die Spannung darin steigt auf das Drei- bis Vierfache
        plan = fensterplan(a.R, a.L, a.wand, auf.verfahren.wand) if auf.verfahren.zwang != "zug" and not a.aussparen and s < 0.25 * zul else None
        fenster = plan.spart * auf.werkstoff["rho"] if plan else 0.0
        if max(spart, fenster) > 0.015 * masse:
            aus.append(dict(name=a.name, masse=m, spannung=s, laenge=a.L, kurz=kurz, spart=spart if spart > 0.015 * masse else 0.0, fenster=fenster if fenster > 0.015 * masse else 0.0))
    return aus


def glaettungen(strak):
    """Zweimal dieselben Runden: einmal wie vorgesehen über alles geglättet, einmal nur die kurzen Wellen. Das kräftige Glätten ebnet auch
    Dickenunterschiede ein, die der Kraftfluss braucht. Welches am Ende leichter ist, hängt vom Teil ab und zeigt erst die Rechnung."""
    fein = tuple((a, s, 2.0) for a, s, *_ in strak)
    return [strak] if fein == tuple(strak) else [strak, fein]


def leichterer(los, wege, um, z, rho, verlauf, stand, melde):
    """Jeden Weg umlagern und den leichtesten nehmen, der hält. verlauf behält nur die Runden des genommenen."""
    beste, stand[1] = None, len(wege)
    for k, strak in enumerate(wege):
        stand[0], n = k, len(verlauf)
        melde(f"Glätten {k + 1} von {len(wege)}: {'nur kurze Wellen' if k else 'über das ganze Teil'}")
        g, v, haelt = los(**{**um, "strak": strak, "schlagen": beste[0][1] if beste and not beste[0][0] else None})
        kg = float((np.maximum(g, -z[1]) < 0).sum()) * float(z[4])**3 * rho
        melde(f"Glätten {k + 1}: {kg:.3f} kg{'' if haelt else ', hält noch nicht'}")
        if beste is None or (not haelt, kg) < beste[0]:
            beste = (not haelt, kg), (g, v, haelt), verlauf[n:], k
    verlauf[:], stand[:] = beste[2], [0, 1]
    melde(f"Weiter mit Glätten {beste[3] + 1}, {beste[0][1]:.3f} kg")
    return beste[1]


def gerade_streben(B, z, rund, grenze, sitze, um, leicht, weiter, zeige, melde, zwischen=8):
    """Die Streben auf ihre Kraftlinie schieben. Danach sind sie zu dick, und sobald sie dünner werden, verteilt sich die Kraft neu. Für das
    leichteste Teil wird darum kurz umgelagert und ein zweites Mal ausgerichtet. weiter(Anteil 0..1) meldet den Fortschritt. Rückgabe: g."""
    dicke, hals, zahl = um.get("dicke") or 1.6, um.get("hals", 1.4), []
    ganz = 20 + 1.5 * zwischen if leicht else 9

    def merken(g, schritt=1.0):
        zahl.append(schritt)
        weiter(min(1.0, sum(zahl) / ganz))
        zeige(g)
    weiter(0.0)
    g, arbeit = stuetzlinie.ausrichten(B, z, um["netz"], melde=melde, merken=merken, dicke=dicke, hals=hals)
    if leicht and arbeit and min(arbeit) < 0.97 * arbeit[0]:
        kurz = {**um, "runden": zwischen, "strak": (), "auskosten": False, "gewicht": None, "laenger": False, "sitze": sitze, "rest": 1.06, "knicken": B.knicken}
        formen = [(float("inf"), g)]

        def leichter(_, q, e):                                  # gesucht ist hier eine schlanke Form, halten muss erst die fertige
            if e.s.max() < 1.25 * grenze:
                formen.append((e.masse, q))
            merken(q, 1.5)
        melde("Erst dünner werden, dann noch einmal ausrichten")
        umlage.umlagern(B, (g, z[1], rund, *z[3:]), grenze, melde=melde, merken=leichter, **kurz)
        g, _ = stuetzlinie.ausrichten(B, (min(formen, key=lambda q: q[0])[1], *z[1:]), um["netz"], melde=melde, merken=merken, dicke=dicke, hals=hals)
    return g


class Strecke:
    """Fortschritt, der gleichmäßig läuft. Jeder Abschnitt bekommt so viel von der Strecke, wie er Zeit braucht, und darin zählen die Runden.
    Der Aufwand ist in Sekunden angesetzt, gemessen an einem Teil mit 300.000 Zellen; auf die Verhältnisse kommt es an."""

    def __init__(self, runden, wege, anfaenge, schliff):
        teile = dict(lesen=20, suche=480 * anfaenge, duenner=330 if anfaenge > 1 else 0, stuetzlinie=1000 if anfaenge > 1 else 300, umlagern=74 * runden * wege, schlichten=450, schliff=100 * schliff, cad=350)
        self.von, summe, ganz = {}, 0, sum(teile.values())
        for k, q in teile.items():
            self.von[k] = 0.98 * summe / ganz, 0.98 * (summe + q) / ganz
            summe += q

    def __call__(self, teil, x):
        a, b = self.von[teil]
        return a + (b - a) * min(1.0, max(0.0, x))


def rechne(pfad, ordner, name="bauteil", stufe="standard", anteil=0.2, melde=print, phase=lambda *_: None, vorschau=lambda *_: None, leicht=False, ziel=None):
    """leicht: mehrere Anfänge durchsuchen und mit dem leichtesten weitermachen, statt nur mit der Startmasse anteil.
    ziel: Zielgewicht in kg. Das Teil wird so schwer und nutzt die Masse für die kleinste Spitze. Hält es damit nicht, wird es so leicht wie möglich.
    Von der Aufgabendatei bis zu STEP, STL, INP, HTML und Bericht. phase(Name, Anteil 0..1), vorschau(Feld, Ursprung, h, Aufgabe)."""
    t0, ordner = time.time(), Path(ordner)
    ordner.mkdir(parents=True, exist_ok=True)
    d = json.loads(Path(pfad).read_text(encoding="utf-8"))
    if d.get("fkm"):                                            # die zulässige Spannung folgt aus dem FKM-Nachweis, eine eingetragene zählt nicht
        d["werkstoff"]["sigma_zul"] = Statik(d["werkstoff"], d["fkm"], d.get("ermuedung")).zul
    phase("Bauraum einlesen", 0.0)
    tri = lade_netz(Path(pfad).parent / d["bauraum"])
    m = massstab(tri)
    norm = ordner / "aufgabe_norm.json"
    echt = {**d, "massstab": m, "bauraum": str((Path(pfad).parent / d["bauraum"]).resolve())}
    norm.write_text(json.dumps(echt), encoding="utf-8")
    grob, fein, um = einstellungen({**d, "werkstoff": {**d["werkstoff"], "rho": d["werkstoff"]["rho"] * m**3}}, (V := volumen(tri) / m**3), stufe, ziel / (V * d["werkstoff"]["rho"] * m**3) if ziel else anteil)
    voll = {**VOREINSTELLUNG, **grob}
    zugrichtung(norm, echt, m, 1.6 * voll["h"], melde)
    steif_genug(norm)
    zul = fein["grenze"]
    um["strak"] = STUFEN[stufe]["strak"]
    wege = glaettungen(um["strak"]) if leicht else [um["strak"]]
    strecke = Strecke(um["runden"], len(wege), 3 if leicht or ziel else 1, 5 if fein["kontrolle"] else 0)
    # Abschnitt der Suche: (Titel, von, bis, Anzahl Bilder). Die Stränge sind der Notweg, wenn das feine Gitter nichts Tragendes liefert
    suche = dict(naehrboden=("Nährboden", 0, 0.08, 1), lastweg=("Lastwege suchen", 0.08, 0.4, 51), wand=("Wandstärken anpassen", 0.42, 1, 37), keimung=("Keimung", 0.08, 0.1, 1),
                 anpassung=("Stränge anpassen", 0.1, 0.15, voll["anpassung"]), optimum=("Lastwege suchen", 0.15, 0.35, voll["optimum"]), haut=("Form wachsen lassen", 0.35, 0.6, voll["haut"] * voll["runden"]),
                 fein=("Feinschritt", 0.6, 0.8, voll["haut_fein"]), form=("Glätten und dimensionieren", 0.8, 1, 2 * fein["schritte"]))
    zaehler, anfang = {}, [0, 3 if ziel else 1]

    def merken(stufe_, A, f, *_):
        titel, a, e, n = suche.get(stufe_, suche["form"])
        k = zaehler[stufe_] = zaehler.get(stufe_, 0) + 1
        if stufe_ == "wand" and k > n and leicht and anfang[0] == anfang[1] - 1:      # nach dem letzten Anfang: Streben weglassen
            phase(titel, strecke("duenner", (k - n) / 48))
        else:
            phase(titel, strecke("suche", (anfang[0] + a + (e - a) * min(1, k / n)) / anfang[1]))
        if stufe_ == "naehrboden":
            f = (0.5 - np.asarray(f, np.float32) / float(np.max(f))) * 8 * A.h    # Dichte steil in Abstand übersetzt: Masse gleich der gezeigten Form
        if stufe_ in ("lastweg", "naehrboden"):
            f = augen_rund(A, f)
        if np.shape(f) == tuple(A.n):
            vorschau(np.maximum(np.asarray(f, np.float32), -A.f_loch), A.g0 + A.h / 2, A.h, A)
    zeige = lambda g: vorschau(np.maximum(np.asarray(g, np.float32), -umlage.bohrungen(B, g.shape, z[3], float(z[4]))), z[3], float(z[4]), B)  # noqa: E731
    try:
        # Formzwänge lassen bei wenig Material keinen durchgehenden Lastweg übrig, die Suche beginnt dort schwer und nimmt ab
        def runde(k, n):
            anfang[:] = k, n
            zaehler.clear()
        frei = Aufgabe(norm, 6.0).verfahren.zwang not in ("zug", "rundum")
        # Frei formbar gewinnt meist ein leichter Anfang: Von viel Material aus bleibt die Suche in dicken, kurzen Formen hängen
        weg = partial(lastweg.leichteste, runde=runde, anfaenge=(1.0, 0.6, 0.45) if frei else (1.0, 0.6, 1.6)) if leicht else lastweg.suche
        B, z, kg = weg(norm, (0.6 if frei else 1.8) * grob["masse"], 0.975 * zul, STUFEN[stufe]["zellen"], h_form=voll["h_form"], melde=melde, merken=merken)
        if ziel and kg > 0.97 * ziel:                           # knapp: vielleicht trägt ein anderer Anfang mit weniger
            melde(f"Zielgewicht {ziel:.3f} kg, der erste Weg braucht {kg:.3f} kg: weitere Anfänge")
            try:
                n = lastweg.leichteste(norm, 1.8 * grob["masse"], 0.975 * zul, STUFEN[stufe]["zellen"], anfaenge=(0.6, 1.6), h_form=voll["h_form"], melde=melde, merken=merken, runde=lambda k, _: runde(k + 1, 3))
                B, z, kg = min(((B, z, kg), n), key=lambda q: q[2])
            except MemoryError:
                raise
            except Exception as e:
                melde(f"Kein weiterer Anfang trägt ({type(e).__name__}, {e})")
        if leicht or ziel and kg > 0.97 * ziel:
            B, z, _ = lastweg.ausduennen(B, z, kg, 0.975 * zul, melde=melde, merken=merken)
        g = z[0]
        um.update(dicke=lastweg.WAND - 0.1, kehle=2.0, hals=0.8 * lastweg.WAND, auskosten=leicht, gewicht=ziel)
    except MemoryError:
        raise
    except Exception as e:
        melde(f"Feines Gitter ohne tragende Form ({type(e).__name__}, {e}), weiter mit gewachsenen Strängen")
        anfang[:] = 0, 1
        B, z, g = straenge(norm, ordner, grob, fein, voll["h_form"], melde, merken, lambda t, x: phase(t, strecke("suche", x)), vorschau)
    zeige(g)
    # Über scharfe Kanten des Bauraums schwingt die Freiformfläche, der CAD-Schritt müsste sie dort nachträglich dünner machen. Umgelagert
    # wird darum gleich in einem Bauraum mit runden Kanten, geprüft wird gegen den echten
    rund = np.maximum(z[2], haut.oeffnen(np.asarray(z[2], np.float32), float(z[4]), 3.0))
    rund = (rund + np.minimum(rund - z[2], 0.15)).astype(np.float32)
    weich = any(a.sitz for a in B.anschluesse)
    sitze = ((1.0, 1.0), (0.4, 1.0)) if weich else ((None, 1.0),)
    reserve = 0.975                                             # der CAD-Körper weicht in der dritten Stelle vom Gitter ab
    g = gerade_streben(B, (g, *z[1:]), rund, reserve * zul, sitze, um, leicht, lambda x: phase("Streben ausrichten", strecke("stuetzlinie", x)), zeige, melde)
    verlauf, stand = [], [0, 1]                                 # stand: der wievielte von wie vielen Wegen gerade umgelagert wird

    def runde(i, g, e):
        verlauf.append(dict(masse=e.masse, max=float(e.s.max()), **({"knick": e.knick} if np.isfinite(e.knick) else {})))
        phase("Umlagern bis jeder Knoten hält", strecke("umlagern", (stand[0] + e.anteil) / stand[1]))
        zeige(g)
    um.update(knicken=B.knicken, rest=1.06)
    pruefung = []

    def moeglich():
        """Einmal nachsehen, sobald das Umlagern nicht von selbst ans Ziel kommt."""
        if not pruefung:
            pruefung.append(voller_bauraum(B, z, zul, sitze, um["netz"], melde))
        return not pruefung[0] or pruefung[0]["haelt"]
    mehr, umgelagert, v, orte = None, False, [], []
    for versuch in range(8):
        if B.fkm:
            B.fkm.setze_wand(m * umlage.dickste(g, z[1], float(z[4])))
        if not umgelagert:
            wege = wege if not versuch else [um["strak"]]
            los = partial(umlage.umlagern, B, (g, z[1], rund, *z[3:]), reserve * zul, melde=melde, merken=runde, moeglich=moeglich)
            if len(wege) > 1:
                g, v, haelt = leichterer(los, wege, {"sitze": sitze, **um}, z, B.werkstoff["rho"], verlauf, stand, melde)
            else:
                g, v, haelt = los(**{"sitze": sitze, **um})
            if haelt:                                           # die Runden hinterlassen eine unruhige Haut
                runden = []

                def ruhiger(g):
                    runden.append(0)
                    phase("Oberfläche schlichten", strecke("schlichten", len(runden) / 6))
                    zeige(g)
                g, _ = umlage.schlichten(B, (g, z[1], rund, *z[3:]), reserve * zul, um["netz"], um.get("sitze", sitze), knick=B.knicken, dicke=um.get("dicke"), rest=um["rest"], melde=melde, merken=ruhiger)
            if haelt and fein["kontrolle"]:
                schliff = []

                def feiner(g):
                    schliff.append(0)
                    phase("Letzter Schliff", strecke("schliff", len(schliff) / 6))
                    zeige(g)
                g, _ = umlage.feinlegen(B, (g, z[1], rund, *z[3:]), 0.985 * zul, (*fein["netze"], fein["kontrolle"]), sitze[0][0], melde=melde, merken=feiner)
        if haelt:
            g = umlage.uebergaenge(B, (g, z[1], rund, *z[3:]))
        phase("CAD-Körper und Nachweis", strecke("cad", 1 - 0.7**versuch))
        zeige(g)
        heiss = []
        b, _, bild = feinform.abliefern(B, (g, *z[1:]), ordner, name, melde, heiss=heiss, **fein)
        nachweise = b["nachweis"] + ([b["feinnetz"]] if b["feinnetz"] else [])
        spitze = max(n["max"] for n in nachweise)
        if b["knicken"]:                                        # Auslastung auf Knicken als Spannung ausgedrückt, damit beides an einer Grenze hängt
            spitze = max(spitze, B.knicken / b["knicken"]["faktor"] * zul)
        if B.weg:
            weg, wegfall = groesster_weg(B, nachweise)
            spitze = max(spitze, weg / B.weg.max * zul)
            if weg > B.weg.max:                                 # der CAD-Körper ist etwas weicher als das Gitter: beim nächsten Mal so viel tiefer zielen
                B.weg.vorhalt *= 1.003 * weg / B.weg.max
        if spitze <= zul or versuch == 7 or not haelt and not moeglich() or spitze > (1.1 if not haelt else 1.15 if stufe == "entwurf" and versuch else 1e9) * zul:
            break
        n = max(nachweise, key=lambda n: n["max"])
        # Kommt dieselbe Stelle zum dritten Mal, ist dort kein Platz zum Auftragen. Dann muss die Kraft einen anderen Weg nehmen
        schon = sum(np.linalg.norm(np.subtract(n["ort"], q)) < 12 for q in orte) > 1
        orte = [] if schon else orte + [n["ort"]]
        einzeln = np.concatenate([q for _, q in heiss]) > zul if heiss else np.ones(99, bool)       # wenige Knoten: eine Spitze, kein schwacher Strang
        umgelagert = haelt and not schon and spitze <= (1.25 if einzeln.sum() < 40 else 1.12) * zul and spitze == n["max"]
        if umgelagert:                                          # nur einzelne Stellen, und Knicken passt: der Kraftfluss bleibt, wie er ist
            melde(f"CAD-Nachweis: Auslastung {100 * spitze / zul:.0f} %, an diesen Stellen kommen ein paar Zehntel dazu")
            g = umlage.nachlegen(g, rund, np.asarray(z[3], float), float(z[4]), np.vstack([X for X, _ in heiss]), np.concatenate([s for _, s in heiss]), zul, ziel=max(0.92 - 0.015 * versuch, 0.86))   # jede Runde etwas früher ansetzen
            continue
        reserve *= 0.99
        um = {**um, "rest": 1.03, "runden": 6, "schritt": 0.12, "tausch": 0.008, "rate": 0.004, "nur_halten": True, "auskosten": False, "gewicht": None, "strak": ()}     # fehlt nur noch wenig: nichts mehr abnehmen, fertig sobald es hält
        melde(f"CAD-Nachweis: Auslastung {100 * spitze / zul:.0f} %, noch eine Runde für diese Stellen")
        if n["max"] > zul:                                      # nur dort tiefer zielen, wo der CAD-Körper mehr misst als das Gitter
            o, h = np.asarray(z[3], float), float(z[4])
            e = umlage.spannungen(B, g, umlage.bohrungen(B, g.shape, o, h), o, h, um["netz"], sitze)
            mehr = umlage.abweichung(g, o, h, e, bild[0], bild[2], zul, mehr)
            um["sitze"] = tuple((f, lambda X, w=w, k=mehr: w * umlage.vom_gitter(k, o, h, X)) for f, w in sitze)
            g = umlage.zulegen(g, rund, z[3], float(z[4]), bild[0], bild[2], zul, n["ort"], dick=0.4)
    b["bestanden"] = bool(spitze <= zul)
    if B.weg:
        b["verschiebung"] = dict(ist=weg * m, max=B.weg.max * m, min=B.weg.min * m, ort="last" if B.weg.last else "ueberall", fall=wegfall)
    phase("Dateien schreiben", 0.985)
    np.savez_compressed(ordner / f"{name}_feld.npz", g=np.clip(g, -20, 20).astype(np.float16), loch=z[1].astype(np.float16), bau=z[2].astype(np.float16), o=z[3], h=z[4])
    X, E, vm, rk, form = bild
    w = fein["netze"][-1]
    satz = nachweis.saetze(X, rk, w, B)
    C = Aufgabe(norm, 20.0 * m, 1.0)                            # ab hier wieder echte Maße
    X, bild = X * m, (X * m, E, vm, rk, form)
    p = b["gegenprobe"]
    for n, liste in [(n, C.nachweise) for n in b["nachweis"]] + ([(p, [C.nachweise[p["fall"]]])] if p else []):
        for q in (n, *n["faelle"]):
            q["u"], q["ort"] = q["u"] * m, [c * m for c in q["ort"]]
            if "weg" in q:
                q["weg"] = dict(max=q["weg"]["max"] * m, ort=[c * m for c in q["weg"]["ort"]])
        for q, l in zip(n["faelle"], liste):
            q["kraft"], q["u_vektor"] = l["F"].tolist(), [c * m for c in q["u_vektor"]]
            if q["reaktionen"]:
                q["reaktionen"] = {k: [c * m * m for c in v] for k, v in q["reaktionen"].items()}
        if "mises_ort" in n:
            n["mises_ort"] = [c * m for c in n["mises_ort"]]
        for k in ("ermuedung", "fkm"):
            if k in n:
                n[k]["ort"] = [c * m for c in n[k]["ort"]]
    b["ringe"] = ringe(C, X, E, vm, zul, b["masse"]) if vm is not None else []
    if b["feinnetz"]:
        b["feinnetz"].update(u=b["feinnetz"]["u"] * m, ort=[c * m for c in b["feinnetz"]["ort"]])
        b["feinnetz"].pop("weg", None)
    b["flaeche"]["kehle"] *= m
    if b["knicken"] and b["knicken"]["ort"] is not None:
        b["knicken"]["ort"] = [c * m for c in b["knicken"]["ort"]]
    zuviel = None if b["bestanden"] else (moeglich(), pruefung[0])[1]
    if zuviel and B.weg and zuviel["weg"] > 0.8 * B.weg.max and zuviel["weg"] / B.weg.max > zuviel["max"] / zul:
        b["voll_weg"] = zuviel["weg"] * m
    elif zuviel and zuviel["max"] > 0.8 * zul:                    # auch wenn er gerade noch hält: dann ist dort fast kein Spielraum
        zuviel["ort"] = [c * m for c in zuviel["ort"]]
        b["voll"] = {**zuviel, "stelle": bohrung_bei(C, zuviel["ort"])}
    b["stelle"] = bohrung_bei(C, max(b["nachweis"], key=lambda n: n["max"])["ort"])
    for i, l in enumerate(C.nachweise):
        nachweis.schreibe_inp(ordner / (f"{name}.inp" if len(C.nachweise) == 1 else f"{name}_{i + 1}.inp"), X, E, satz, C, l)
    b.update(name=name, stufe=stufe, dauer=time.time() - t0, sitz="elastisch" if weich else "starr", **({"fkm": B.fkm.beschreibung()} if B.fkm else {}), werkstoff=d["werkstoff"], verlauf=verlauf, **({"ziel": ziel} if ziel else {}))
    (ordner / f"{name}.json").write_text(json.dumps(b, indent=1, ensure_ascii=False, default=float), encoding="utf-8")
    ansicht.aus_nachweis(ordner / f"{name}.html", b, bild, d.get("name", name))
    shutil.rmtree(ordner / "ccx", ignore_errors=True)
    phase("Fertig", 1.0)
    return b, bild
