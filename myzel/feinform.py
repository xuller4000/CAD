# Urheber: Tristan Glas, © 2026
"""Vom Gitterergebnis zur glatten Endform: vereinfachen, straken, dimensionieren, Kerben ausheilen, CAD und Nachweis."""
import json
import time
from pathlib import Path

import numpy as np
import trimesh
from scipy import ndimage

from . import haut, kern, pruefen
from .aufgabe import Aufgabe, kehl_max, kehl_min, weich_max
from .lauf import endform, umfuellen
from .wachstum import Statik
from .kern import nd

FEIN = dict(
    h=1.5,              # Rechengitter in mm
    steg=2.4,           # Stege unter diesem Radius: verstärken, wenn sie tragen, sonst entfernen
    kehle=8.0,          # Löcher unter dem doppelten Radius wachsen zu
    straken=3.0,        # Stärke der Flächenglättung
    ziele=(215.0, 178.0),   # Zielspannungen der beiden Formrunden (schneller Löser) in MPa
    schritte=9,
    kerbziel=200.0,     # Zielspannung der CalculiX-Schleife in MPa
    kerbrunden=8,
    spitze=350.0,       # Obergrenze für örtliche Spitzen in MPa (Rp0,2), None schaltet die Spitzensenkung ab
    spitzenrunden=8,
    spitzen={},         # weitere Einstellungen für spitzen_senken: tempo, breit_q, mulden, sparen
    grenze=267.0,       # zulässige Vergleichsspannung (P99) in MPa
    kante=5.0,          # Kantenlänge der Freiformflächen in mm
    netze=(4.0, 3.0),   # Netzweiten des Nachweises in mm
)


def _ab(g, h):
    return kern.abstand(np.asarray(g, np.float32), h)


def vereinfachen(auf, f, vm, sigma, steg, kehle, melde=print, schwelle=0.45):
    """Dünne Stege: tragende (Spannung über schwelle * sigma) verstärken, unbelastete entfernen. Kleinlöcher schließen, lose Teile verwerfen."""
    h = auf.h
    g = np.minimum(haut.oeffnen(_ab(f, h), h, steg), auf.f_fest_glatt)
    lab, n = ndimage.label((f < 0) & (g > 0.3 * h), np.ones((3, 3, 3)))
    if n:
        mittel = np.r_[0, ndimage.mean(vm, lab, range(1, n + 1))]
        traegt = (mittel > schwelle * sigma) & (np.bincount(lab.ravel(), minlength=n + 1) > (4 if schwelle else 0))
        traegt[0] = False
        z = nd.gaussian_filter(ndimage.binary_dilation(traegt[lab], iterations=3).astype(np.float32), 1.5)
        g = np.where(z > 0.02, np.minimum(g, f - 1.2 * np.clip(1.5 * z, 0, 1) + 3 * (z < 0.3)), g)
        melde(f"Stege: {n} dünne Stellen, {traegt.sum()} tragen und werden verstärkt")
    g = kehl_max(haut.schliessen(haut.faeden_raus(_ab(g, h), h, 0.6 * steg), h, kehle), auf.f_bau, 3.0, h)
    return _anbinden(auf, g)


def _anbinden(auf, g):
    return _ab(haut.einspannen(auf, haut.augen_saeubern(_ab(g, auf.h), auf.f_fest_glatt, auf.h)), auf.h)


def feinform(pfad, r, melde=print, merken=None, **kw):
    """r: Ergebnis von lauf(). Rückgabe: (Aufgabe, Feld, Spannung) der gestrakten und dimensionierten Form."""
    P = {**FEIN, **kw}
    A = r["auf"]
    B = Aufgabe(pfad, P["h"])
    V = B.verfahren
    P["steg"], P["kehle"] = V.dicke(P["steg"]), V.kehle(P["kehle"])
    haut.vorbereiten(B)
    ziel = (B.g0 + B.h / 2, B.n, B.h)
    f = umfuellen(r["f"], (A.g0 + A.h / 2, A.h), ziel)
    vm = np.maximum(umfuellen(r["vm"], (A.g0 + A.h / 2, A.h), ziel), 0) if r["vm"].shape != B.n else r["vm"]
    n, st = r["netz"], Statik(B)
    st.nur_nachweis()
    o = B.g0 + B.h / 2
    gut = None
    for runde, sigma in enumerate(P["ziele"]):
        if runde:
            if not V.zwang:
                n, f, _, _ = pruefen.kalte_glieder(B, n, f, vm, st, sigma, zeit=20, melde=melde)
            f, _ = pruefen.schaelen(B, f, vm, st, sigma, melde=melde)
        vorher, alt, beste = f, nachgiebigkeit(B, f, st), []
        for schwelle in (0.45, 0.2, 0.0):                       # schwach belastete Teile: auch Stege mit wenig Spannung können der Lastpfad sein
            f = vereinfachen(B, vorher, vm, sigma, P["steg"], P["kehle"], melde, schwelle)
            f = haut.straken(f, o, B.h, P["straken"], melde=melde)
            f = _anbinden(B, haut.mindestdicke(_ab(f, B.h), B.h, V.dicke(2.6)))
            c = nachgiebigkeit(B, f, st)
            if 0 < c < 1.5 * alt:
                break
            beste += [(c, f)] * (c > 0)
            melde(f"Vereinfachen trennt einen Lastpfad, Nachgiebigkeit {c:.0f} statt {alt:.0f}" + ("" if not schwelle else ", dünne Stege bleiben stehen"))
        else:                                                   # dann eben ohne Vereinfachen: nur auf Mindestdicke bringen, und davon das Tragfähigste
            f = _anbinden(B, haut.mindestdicke(_ab(vorher, B.h), B.h, V.dicke(2.6)))
            c = nachgiebigkeit(B, f, st)
            f = min(beste + [(c if c > 0 else np.inf, f)], key=lambda x: x[0])[1]
        f, _, st, vm = haut.formen(B, f, sigma, P["schritte"], statik=st, melde=melde, merken=merken and (lambda it, g, vm: merken("form", B, g)))
        c = nachgiebigkeit(B, f, st)
        if gut and not 0 < c < 1.2 * gut[2]:                    # beim Vereinfachen ist ein tragender Strang verloren gegangen
            melde(f"Formrunde {runde + 1} verworfen, Nachgiebigkeit {c:.0f} statt {gut[2]:.0f}")
            f, vm = gut[:2]
            break
        gut = f, vm, c
    return B, f, vm


def nachgiebigkeit(auf, f, st=None):
    """Formänderungsarbeit der Form f auf dem Gitter von auf. Steigt sie sprunghaft, ist ein Lastpfad gerissen."""
    if st is None:
        st = Statik(auf)
        st.nur_nachweis()
    st.rechne(np.clip(0.5 - np.maximum(f, -auf.f_loch) / auf.h, 0, 1) * auf.innen, 1.0, tol=4e-3)
    return st.arbeit()


def feine_endform(auf, f, h, kehle, straken, melde=print):
    """endform(), aber kein Lastpfad darf dabei reißen: Sonst wird die Form vorher rundum etwas dicker gemacht."""
    st = Statik(auf)
    st.nur_nachweis()
    alt, ziel = nachgiebigkeit(auf, f, st), (auf.g0 + auf.h / 2, auf.n, auf.h)
    for dicker in (0.0, 0.4, 0.8, 1.2):
        z = endform(auf, np.maximum(f - dicker, auf.f_bau) if dicker else f, h, kehle, straken)
        c = nachgiebigkeit(auf, umfuellen(z[0], (z[3], float(z[4])), ziel), st)
        if 0 < c < 1.5 * alt:
            break
        melde(f"Endauflösung trennt einen Lastpfad, Nachgiebigkeit {c:.0f} statt {alt:.0f}, die Form wird dicker angesetzt")
    return z


def nachstraken(auf, z, staerke=2.0, melde=print):
    """Letzte Glättung in Endauflösung vor der Kerbschleife, so stark, wie es die Lastpfade vertragen. z: (g, loch, bau, o, h) aus endform()."""
    def c(g):
        return nachgiebigkeit(auf, umfuellen(g, (z[3], float(z[4])), (auf.g0 + auf.h / 2, auf.n, auf.h)), st)
    st = Statik(auf)
    st.nur_nachweis()
    vorher = c(z[0])
    for k, dicker in ((1.0, 0.0), (0.5, 0.0), (0.25, 0.0), (0.5, 0.4), (0.5, 0.8), (0.5, 1.2)):     # hilft weniger Glätten nicht, muss die Form dicker werden
        neu = _nachstraken(auf, (np.maximum(z[0] - np.float32(dicker), z[2]), *z[1:]) if dicker else z, k * staerke, melde)
        nachher = c(neu[0])
        if 0 < nachher < 1.1 * vorher:
            return neu
        melde(f"Glättung {k * staerke:g} kostet zu viel Steifigkeit, Nachgiebigkeit {nachher:.0f} statt {vorher:.0f}" + (f", obwohl {dicker:g} mm dicker" if dicker else ""))
    return (haut.mindestdicke(z[0], z[4], auf.verfahren.dicke(2.4)), *z[1:])


def _nachstraken(auf, z, staerke, melde):
    g, loch, bau, o, h = z
    X = nd.Gitter(o, h, g.shape)
    fest = weich_max(auf.formfelder(X)[0], bau, 1.0).astype(np.float32)
    v = haut.schliessen(haut.mindestdicke(g, h, auf.verfahren.dicke(2.6)), h, auf.verfahren.kehle(6.0))
    v = _ab(haut.straken(_ab(v, h), o, h, staerke, melde=melde), h)
    v = np.where(fest < 0, np.minimum(v, g), np.where(fest < 4, np.minimum(v, g + 0.5), v))
    v = _ab(kehl_max(kehl_min(v, fest, 5.0, h), bau, 3.0, h), h)
    return auf.verfahren.formen(haut.mindestdicke(v, h, auf.verfahren.dicke(2.4)), h, bau, fest), loch, bau, o, h


def ausgleichen(auf, z, melde=print, stufen=((12.0, 15.0), (4.0, 9.0))):
    """Lange Wellen und Knubbel aus den Strängen nehmen, bevor umgelagert wird. Die Kerbschleife trägt örtlich auf und hinterlässt sie, das
    Umlagern danach verschiebt nur noch Zehntel und behielte sie. Es stellt aber die Festigkeit wieder her, die das Ausgleichen kostet.
    stufen: (Stärke, Mittelungsweite) für straken(), die erste, bei der jeder Lastpfad bleibt, zählt."""
    from .umlage import augen, bohrungen, lose_augen
    g, loch, bau, o, h = z
    ziel = (auf.g0 + auf.h / 2, auf.n, auf.h)
    st = Statik(auf)
    st.nur_nachweis()

    def c(v):
        return nachgiebigkeit(auf, umfuellen(v, (o, float(h)), ziel), st)
    fest, vorher = weich_max(auf.formfelder(nd.Gitter(o, h, g.shape))[0], bau, 1.0).astype(np.float32), c(g)
    voxel = augen(auf, g.shape, o, float(h), bau, bohrungen(auf, g.shape, o, float(h)))
    lose = len(lose_augen(auf, g, o, float(h), bau, voxel)[0])
    for staerke, breite in stufen:
        v = _ab(haut.straken(_ab(g, h), o, h, staerke, breite, melde=melde), h)
        v = _ab(np.maximum(np.minimum(haut.mindestdicke(v, h, auf.verfahren.dicke(2.4)), fest), bau), h)
        v = auf.verfahren.formen(v, h, bau, fest)
        nachher = c(v)
        melde(f"Ausgleichen mit Stärke {staerke:g}: Nachgiebigkeit {nachher:.0f} nach {vorher:.0f}")
        if 0 < nachher < 1.25 * vorher and len(lose_augen(auf, v, o, float(h), bau, voxel)[0]) <= lose:
            return v
        melde(f"Ausgleichen mit Stärke {staerke:g} schwächt einen Lastpfad, Nachgiebigkeit {nachher:.0f} statt {vorher:.0f}")
    return g


def freiform_im_bauraum(g, bau, o, h, kante, melde=print, aufmass=None):
    """Freiformflächen über die Form legen. An scharfen Ecken des Bauraums schwingen sie über. Dann werden dessen Kanten gerundet, und wo
    danach noch etwas übersteht, rückt die Wand örtlich um genau dieses Maß nach innen.
    aufmass: Zugabe über ebenen Anlagen (Feld). Sie bleibt von alldem unberührt, der Schnitt danach nimmt sie wieder weg."""
    from . import flaeche
    beste, vor = None, np.zeros(g.shape, np.float32)
    for rund in (0, 2.0, 2.0, 3.0, 3.0):
        G = np.maximum(g, haut.oeffnen(bau, h, rund) + vor) if rund else g
        G = G if aufmass is None else np.minimum(G, aufmass)
        G = flaeche.bohrfeld(G if G is g else kern.abstand(G.astype(np.float32), h), h)
        V, F = flaeche.dreiecke(G, o, h)
        B, Q, bericht = flaeche.freiform(V, F, flaeche.Feld(G, o, h), kante, melde=melde)
        p = (flaeche.auswerten(B, 4)[0].reshape(-1, 3) - o) / h
        u = ndimage.map_coordinates(bau, p.T, order=1, mode="nearest")
        if aufmass is not None:
            u[ndimage.map_coordinates(aufmass, p.T, order=1, mode="nearest") < 0.7] = 0
        ueber = float(u.max())
        if beste is None or (bericht["selbstschnitte"], ueber) < beste[0]:
            beste = (bericht["selbstschnitte"], ueber), (B, Q, bericht, G)
        if ueber < 0.1:
            break
        melde(f"Fläche steht {ueber:.2f} mm aus dem Bauraum, dessen Kanten werden gerundet")
        if rund:
            k, d = tuple(np.clip(np.rint(p[u > 0.03]).astype(int), 0, np.array(g.shape) - 1).T), np.zeros(g.shape, np.float32)
            np.maximum.at(d, k, u[u > 0.03].astype(np.float32))
            vor += nd.gaussian_filter(nd.maximum_filter(d, 2 * int(np.ceil(0.6 * kante / h)) + 1), 1.5 / h).astype(np.float32)
    return beste[1]


def abliefern(auf, z, ordner, name="myzel", melde=print, **kw):
    """Freiformkörper mit exakten Bohrungen als STEP und STL, dazu der CalculiX-Nachweis am CAD-Körper."""
    from . import nachweis, umlage
    P = {**FEIN, **kw}
    ordner = Path(ordner)
    ordner.mkdir(parents=True, exist_ok=True)
    g, loch, bau, o, h = z
    g = auf.verfahren.boden(g, h)
    zu = [a.aufmass(nd.Gitter(o, h, g.shape)) for a in auf.anschluesse if a.flaeche and a.eben]
    zu = np.min(zu, 0) if zu else None                          # Zugabe über ebenen Anlagen, der Schnitt danach macht sie exakt plan
    B, Q, bericht, G = freiform_im_bauraum(g, bau, o, h, P["kante"], melde, zu)
    if zu is not None:
        bau = np.minimum(bau, zu)
    k, V, F = getrennt(cad_koerper, B, Q, auf, (G, o, h), str(ordner / name), melde=melde)
    m = trimesh.Trimesh(V, F, process=False)
    aus = m.copy()
    aus.vertices = auf.global_(m.vertices)
    aus.export(ordner / f"{name}.stl")
    masse = k["volumen"] * auf.werkstoff["rho"]
    melde(f"CAD: {k['flaechen']} Flächen, 1 Körper, gültig, {masse:.3f} kg")
    fertig = auf.verfahren.pruefe(auf, G, o, h, bau, m)
    for p in fertig["punkte"] if fertig else ():
        melde(f"{fertig['titel']}: {p['titel']} {p['wert']}{', Vorgabe ' + p['soll'] if p['soll'] else ''}{'' if p['gut'] is None else ' (gut)' if p['gut'] else ' (offen)'}")
    if auf.fkm:
        auf.fkm.setze_wand(auf.m * umlage.dickste(G, loch, h))
    stufen, bild, knick = [], None, None

    def merke(X, vm):                                           # Knoten nahe der Grenze aus allen Netzen, zum Nachlegen
        if P.get("heiss") is not None:
            heiss = vm > 0.85 * P["grenze"]
            P["heiss"].append((X[heiss], vm[heiss]))
    for w in P["netze"]:
        e, X, E, vm, rk = nachweis.rechne_sicher(ordner / "ccx", f"{name}_h{w:g}", m, w, auf, auf.nachweise, melde, knick=bool(auf.knicken) and w == P["netze"][-1])
        knick = e.pop("knicken", None)
        stufen.append(dict(netz=w, **e))
        bild = X, E, vm, rk
        merke(X, vm)
    probe = None
    if stufen[0]["loeser"] != "CalculiX" and not nachweis.finde_ccx():
        melde("Gegenprobe entfällt, CalculiX ist auf diesem Rechner nicht installiert")
    elif stufen[0]["loeser"] != "CalculiX":                    # unabhängige Gegenprobe: schärfster Lastfall, gröbstes Netz
        i = int(np.argmax([f["max"] for f in stufen[0]["faelle"]]))
        probe = nachweis.rechne_sicher(ordner / "ccx", f"{name}_probe", m, P["netze"][0], auf, [auf.nachweise[i]], melde, "calculix")[0]
        probe["fall"] = i
        d = abs(probe["max"] / stufen[0]["faelle"][i]["max"] - 1)
        melde(f"Gegenprobe CalculiX: Spitze {probe['max']:.1f} statt {stufen[0]['faelle'][i]['max']:.1f} MPa")
        if d > 0.05 or abs(probe["u"] / stufen[0]["faelle"][i]["u"] - 1) > 0.01:
            raise RuntimeError("CalculiX bestätigt den schnellen Löser nicht")
    fein = None
    if P.get("kontrolle") and max(e["max"] for e in stufen) <= P["grenze"]:     # Netzkontrolle: ändert ein viel feineres Netz noch etwas an der Spitze?
        w = max(P["kontrolle"], stufen[-1]["netz"] * (stufen[-1]["knoten"] / 3e5)**0.45)     # nicht mehr, als in den Speicher passt
        n = m.copy()                                            # ohne das gröbere Abstandsfeld, das schon am Netz hängt
        try:
            e, X, _, vm, _ = nachweis.rechne_sicher(ordner / "ccx", f"{name}_fein", n, w, auf, auf.nachweise, melde, feld=0.5)
            merke(X, vm)
            fein = dict(netz=w, **{q: e[q] for q in ("max", "p99", "u", "ort", "knoten")}, **({"weg": e["weg"]} if "weg" in e else {}), aenderung=e["max"] / stufen[-1]["max"] - 1)
            melde(f"Netzkontrolle: Spitze {100 * fein['aenderung']:+.1f} %, Verschiebung {100 * (e['u'] / stufen[-1]['u'] - 1):+.2f} % gegen das {stufen[-1]['netz']:.1f}-mm-Netz")
        except (RuntimeError, MemoryError) as x:
            melde(f"Netzkontrolle nicht möglich: {x}")
    form = knick.pop("form") if knick else None
    if knick:
        knick["soll"] = auf.knicken
    b = dict(masse=masse, flaeche=bericht, cad=k, nachweis=stufen, feinnetz=fein, gegenprobe=probe, grenze=P["grenze"], knicken=knick, fertigung=fertig,
             spitze=P["spitze"], bestanden=bool(stufen[-1]["p99"] <= P["grenze"] and stufen[-1]["max"] <= (P["spitze"] or np.inf) and (not knick or knick["faktor"] >= auf.knicken) and (not fein or fein["max"] <= P["grenze"])),
             stand=time.strftime("%Y-%m-%d %H:%M"))
    (ordner / f"{name}.json").write_text(json.dumps(b, indent=1, ensure_ascii=False, default=float), encoding="utf-8")
    return b, m, (*bild, form)


def cad_koerper(B, Q, auf, feld, pfad, melde=print):
    """Patches -> gebohrter CAD-Körper als STEP. Rückgabe: (Prüfung, Knoten, Dreiecke des Oberflächennetzes)."""
    from . import flaeche, nachweis
    roh = flaeche.koerper(B, Q)
    K = flaeche.bohre(roh, auf, flaeche.Feld(*feld), melde)
    k = flaeche.pruefe_koerper(K)
    if not k["gueltig"] or k["koerper"] != 1:
        raise RuntimeError(f"CAD-Körper ungültig: {k}")
    flaeche.schreibe_step(flaeche.in_ursprung(K, auf), pfad + ".step")
    if auf.verfahren.zwang == "zug":                            # Guss, Schmiedestück oder Rohling, die Bohrungen kommen danach
        flaeche.schreibe_step(flaeche.in_ursprung(roh, auf), pfad + "_rohteil.step")
    m = nachweis.cad_netz(K)
    return k, np.asarray(m.vertices), np.asarray(m.faces)


def _drueben(f, args, rohr):
    try:
        rohr.send(("fertig", f(*args, melde=lambda t: rohr.send(("text", t)))))
    except Exception as e:
        rohr.send(("fehler", f"{e}" or type(e).__name__))


def getrennt(f, *args, melde=print):
    """f in einem eigenen Prozess ausführen. Der CAD-Kern belegt für ein großes Teil 5 GB und gibt sie erst mit dem Prozess zurück."""
    import multiprocessing as mp
    c = mp.get_context("spawn")
    ein, aus = c.Pipe(False)
    p = c.Process(target=_drueben, args=(f, args, aus), daemon=True)
    p.start()
    aus.close()
    try:
        while True:
            was, wert = ein.recv()
            if was == "fertig":
                return wert
            if was == "fehler":
                raise RuntimeError(wert)
            melde(wert)
    except EOFError:
        raise RuntimeError("Der CAD-Kern ist abgestürzt, vermutlich reicht der Arbeitsspeicher nicht") from None
    finally:
        p.kill()
        p.join()
        ein.close()


def alles(pfad, ordner, name="myzel", melde=print, merken=None, grob=None, **kw):
    """Der ganze Weg von der Aufgabe bis zur geprüften STEP."""
    from .kerben import kerbwachstum
    from .lauf import lauf
    P = {**FEIN, **kw}
    r = lauf(pfad, melde=melde, merken=merken, **(grob or {}))
    B, f, _ = feinform(pfad, r, melde=melde, **kw)
    z = nachstraken(B, endform(B, f, 1.0, 5.0, 0), melde=melde)
    g, verlauf, _ = kerbwachstum(B, *z, P["kerbziel"], P["kerbrunden"], ordner=str(Path(ordner) / "ccx"), melde=melde)
    z = g, *z[1:]
    if P["spitze"]:
        from .spitzen import spitzen_senken
        C = Aufgabe(pfad, max(2.0, B.h))
        haut.vorbereiten(C)
        g, bau, mehr = spitzen_senken(C, *z, grenze=P["spitze"], p99=P["grenze"], runden=P["spitzenrunden"],
                                      ordner=str(Path(ordner) / "ccx"), melde=melde, **P["spitzen"])
        z, verlauf = (g, z[1], bau, *z[3:]), verlauf + mehr
    np.savez_compressed(Path(ordner) / f"{name}_feld.npz", g=z[0], loch=z[1], bau=z[2], o=z[3], h=z[4])
    b, m, bild = abliefern(B, z, ordner, name, melde, **kw)
    return dict(bericht=b, netz=m, bild=bild, kerben=verlauf)
