# Urheber: Tristan Glas, © 2026
"""Letzte Runde: Material umlagern, bis jeder Knoten unter der Grenze liegt, auch am Bohrungsrand.

Gerechnet wird auf dem Tetraedernetz der Form (nicht auf Voxeln), mit mehreren Lagersteifigkeiten zugleich. Eine adjungierte Rechnung
sagt für jede Stelle der Oberfläche, wie stark ein Kubikmillimeter dort die Spannungsspitze senkt. Material wandert von Stellen mit
kleiner Wirkung zu Stellen mit großer; wo Material Biegung anzieht und die Spitze hebt, verschwindet es. Die leichteste Form, die
hält, gewinnt."""
import time
from types import SimpleNamespace

import numpy as np

from . import direkt, fertigung, flaeche, haut, kern, knicken, nachweis
from .aufgabe import kehl_min, weich_max
from .ermuedung import Huelle
from .kern import mises, nd

UMLAGE = dict(
    ziel=0.985,         # angestrebte Spitze als Anteil der Grenze
    runden=16,
    netz=4.0,           # Netzweite der Tetraeder in mm
    sitze=((1.0, 1.0), (0.4, 1.0)),   # (Faktor auf Anschluss.sitz oder je Name, Gewicht der Spannung); None = starr, zählt ab 3 mm
    schritt=0.35,       # größte Dickenänderung je Runde in mm
    weite=3.5,          # Einflussweite eines Knotens in mm
    p=24.0,             # Schärfe des Spitzenmaßes
    dicke=1.6,          # Wände unter 2 x dicke werden nicht weiter abgetragen, None = nicht prüfen
    kehle=2.5,          # kein Kehlradius darunter
    rate=0.007,         # höchstens dieser Massenanteil geht je Runde netto weg
    senken=0.015,       # höchstens so viel Spannungsabnahme (relativ) je Runde ansetzen
    glatt=1.0,          # Glättung je Runde in mm
    nur_halten=False,   # mit der ersten haltenden Runde aufhören statt weiter abzunehmen
    knicken=0.0,        # geforderter Abstand zur Knicklast, 0 = nicht rechnen
)


def stirnraum(auf, X):
    """Raum über den Ringflächen, der frei bleibt, für Anschlüsse mit "stirn": [Rand, Radius, Steigung]. Eben bis R + Rand, danach mit
    dem Radius in die Steigung. Ein flacher Auslauf nimmt dem Lager Biegung ab, statt sie mit mehr Material anzuziehen."""
    aus = None
    for a in auf.anschluesse:
        if not a.stirn:
            continue
        rand, radius, steigung = a.stirn
        q = [v for v in np.meshgrid(*[X.o[i] + X.h * np.arange(X.n[i]) for i in range(3)], indexing="ij", sparse=True)]
        s, t, z = (sum((q[i] - a.p[i]) * e[i] for i in range(3)) for e in (a.s, a.t, a.a))
        r = np.hypot(s, t)
        d = np.maximum(r - a.R - rand, 0)
        bis = steigung * radius
        hoch = a.L / 2 + np.where(d < bis, d * d / (2 * radius), steigung * (d - bis / 2))
        g = (np.abs(z) - hoch) / np.hypot(1, np.where(d < bis, d / radius, steigung))
        g = np.where(r < a.R + 60, g, -99).astype(np.float32)
        aus = g if aus is None else np.maximum(aus, g)
    return aus


def _aufs_gitter(form, o, h, X, w, groesster=False):
    H = np.zeros(form, np.float32)
    k = np.round((X - o) / h).astype(int)
    ok = ((k >= 0) & (k < np.array(form))).all(1)
    (np.maximum if groesster else np.add).at(H, tuple(k[ok].T), w[ok].astype(np.float32))
    return H


def _randflaeche(X, T):
    """Oberfläche je Knoten in mm² (Mittelknoten tragen je ein Drittel ihres Dreiecks)."""
    f = np.concatenate([T[:, [0, 2, 1]], T[:, [0, 1, 3]], T[:, [1, 2, 3]], T[:, [0, 3, 2]]])
    m = np.concatenate([T[:, [6, 5, 4]], T[:, [4, 8, 7]], T[:, [5, 9, 8]], T[:, [7, 9, 6]]])
    _, i, z = np.unique(np.sort(f, 1) @ np.array([len(X)**2, len(X), 1]), return_index=True, return_counts=True)
    f, m = f[i[z == 1]], m[i[z == 1]]
    q = np.linalg.norm(np.cross(X[f[:, 1]] - X[f[:, 0]], X[f[:, 2]] - X[f[:, 0]]), axis=1) / 2
    A = np.zeros(len(X))
    for k in range(3):
        np.add.at(A, m[:, k], q / 3)
    return A


def bohrungen(auf, form, o, h):
    """Abstandsfeld aller Bohrungen und Langlöcher, über die Stirnflächen hinaus verlängert."""
    X, f = nd.Gitter(o, h, form), np.full(form, 1e3, np.float32)
    for a in auf.anschluesse:
        f = np.minimum(f, a.prisma(X, 0, L=a.L + 20))
    return f


def dickste(g, loch, h):
    """Durchmesser der größten Kugel, die ins fertige Teil passt."""
    return float(2 * fertigung.tiefe(np.maximum(g, -loch), h).max())


def spannungen(auf, g, loch, o, h, netz, sitze, grenze=None, p=24.0, melde=lambda *_: None, knick=0.0):
    """Netz, Masse, gewichtete Hüllspannung s je Knoten, je Sitz (größte Spannung, Verschiebung). Mit grenze dazu das Gefälle G.
    knick: geforderter Knickfaktor. Er wird am ersten Sitz gerechnet und geht als Auslastung knick / Faktor in das Gefälle ein."""
    f = np.maximum(flaeche.bohrfeld(g, h), -loch)
    X, T, satz, vol, _ = nachweis.volumennetz((f, o, h), netz, auf, melde=melde)
    fehlt = [a.name for a in auf.anschluesse if a.typ != "frei" and not len(satz[a.name])]
    if fehlt:
        raise RuntimeError(f"Ohne Verbindung zum Bauteil: {', '.join(fehlt)}")
    alt, s, liste, faelle, y, zuletzt = [a.sitz for a in auf.anschluesse], np.zeros(len(X)), [], [], None, None
    lam = np.inf
    try:
        for faktor, gewicht in sitze:
            zaehlt = np.ones(len(X), bool)
            for a, q in zip(auf.anschluesse, alt):
                if a.verteilt:                                  # nichts versteift den Rand, dort zählt jeder Knoten
                    continue
                k = faktor.get(a.name, 1.0) if isinstance(faktor, dict) else faktor
                a.sitz = q * k if q and k else None
                r, zz = a.radial(X)                             # die Lochkante selbst löst erst der CAD-Nachweis auf, die Wand zählt beim weichen Sitz mit
                rand = np.abs(np.abs(zz) - a.L / 2) if a.sitz else np.maximum(np.abs(zz) - a.L / 2, 0)
                zaehlt &= np.hypot(np.abs(r - a.R), rand) >= (h if a.sitz else 3)
            gew, w0 = zaehlt[T].all(1).astype(float), gewicht
            if callable(gewicht):                               # örtliches Gewicht: Funktion der Knotenlage
                w0, gewicht = 1.0, np.asarray(gewicht(X), float)
                gew *= gewicht[T].mean(1)**p
            huelle, umax = Huelle(auf, (X, T)), 0.0
            for last in auf.nachweise:
                if y is None or last["an"] != zuletzt["an"] or not np.allclose(last["p"], zuletzt["p"]) or last["verteilt"] != zuletzt["verteilt"]:
                    if y:
                        y.zu()
                    y, zuletzt = direkt.System(X, T, satz, auf, last["an"], last["p"], last["verteilt"]), last
                u, uq = y.verschiebung(last)
                sp = y.spannung(u)
                vm = mises(sp)
                w = huelle.dazu(last, sp, vm) * zaehlt
                umax = max(umax, float(np.linalg.norm(uq)))
                if grenze:
                    # Ermüdung und FKM sind örtlich ein fester Faktor auf die Vergleichsspannung, er wandert als Gewicht in das Spitzenmaß
                    q = gew if not huelle.rechnet or not huelle.f and last["R"] >= 1 else gew * np.clip(w / np.maximum(vm, 1e-6 * vm.max()), 0, 50)[T].mean(1)**p
                    J, G = y.spitzengefaelle(u, grenze / w0, q, p)
                    # Fälle nach ihrer Spitze gewichten: was weit unter der Grenze bleibt, redet kaum mit
                    faelle.append((float((w * gewicht).max()), G))
                if knick and not liste:
                    k = knicken.Knicken(y, last)
                    e = knicken.kleinster(k, last, 3)
                    lam = min(lam, e.faktor)
                    if grenze:
                        faelle += [(knick / q[0] * grenze, k.gefaelle(q[1], q[2])) for q in e.formen if q[0] < 1.3 * e.faktor]
            y.zu()
            y = None
            v = huelle.wert() * zaehlt
            liste.append((float(v.max()), umax))
            s = np.maximum(s, v * gewicht)
    finally:
        for a, q in zip(auf.anschluesse, alt):
            a.sitz = q
    G = None
    if faelle:
        w = np.array([(q[0] / max(f[0] for f in faelle))**20 for q in faelle])
        G = sum(a * q[1] for a, q in zip(w / w.sum(), faelle))
    return SimpleNamespace(X=X, T=T, satz=satz, masse=float(vol.sum() * auf.werkstoff["rho"]), s=s, sitze=liste, G=G, knick=lam)


def duenne_waende(g, h, r):
    """Umgebung aller Stellen, in die keine Kugel mit Radius r passt. Gezählt wird erst ab 0,6 h Tiefe: gekrümmte Oberflächen
    verlieren beim Öffnen auf dem Gitter immer ein paar Zehntel, ohne dünn zu sein."""
    kern_weg = (g < -0.6 * h) & (haut.oeffnen(g, h, r) > 0)
    return kern.abstand(np.where(kern_weg, -0.5 * h, 0.5 * h).astype(np.float32), h) < r + h if kern_weg.any() else kern_weg


def glaetten(g, weite, h):
    """Feld glätten. Ein zweiter Durchgang gibt die Schrumpfung dünner Wände zurück, genau so viel, dass das Volumen bleibt."""
    def volumen(f):
        return float(np.clip(0.5 - f / h, 0, 1).sum())
    a = nd.gaussian_filter(np.clip(g, -12, 12).astype(np.float32), weite / h)
    b = 2 * a - nd.gaussian_filter(a, weite / h)
    soll, va, vb = volumen(g), volumen(a), volumen(b)
    c = float(np.clip((soll - va) / (vb - va), 0, 1.5)) if abs(vb - va) > 1e-6 * soll else 1.0
    return np.where(np.abs(g) < 8, a + c * (b - a), g).astype(np.float32)


def augen(auf, form, o, h, bau, loch):
    """Je Lager- und Lastbohrung die Voxel ihres Auges, bei Flächen die der Auflage in ihrer gerundeten Form."""
    raum, aus = nd.Gitter(o, h, form), {}
    for a in auf.anschluesse:
        m = (a.prisma(raum, max(a.wand, 1.5 * h), rund=a.kante if a.flaeche else 0.0) < -0.4 * h) & (loch > 0.4 * h) & (bau < -0.4 * h)
        if a.typ != "frei" and m.any():
            aus[a.name] = tuple(np.argwhere(m).T)
    return aus


def lose_augen(auf, g, o, h, bau, voxel, hals=1.4):
    """Namen der Lager- und Lastbohrungen, die nicht am größten Körper hängen oder nur über einen Hals dünner als 2 x hals."""
    from scipy.ndimage import label
    l = label(g < 0)[0]
    haupt = np.bincount(l[l > 0]).argmax()
    lose = {n for n, k in voxel.items() if (l[k] == haupt).mean() <= 0.7}
    raum = nd.Gitter(o, h, g.shape)
    bolzen = {a.name: a.prisma(raum, 1.0, L=a.L - 1.0) for a in auf.anschluesse if a.rund and a.name in voxel}
    voll = g.copy()
    for z in bolzen.values():                                   # gefüllte Bohrungen, sonst zählt die Wand des Auges selbst als Hals
        voll = np.minimum(voll, z)
    t = label(voll < -hals)[0]
    haupt = np.bincount(t[t > 0]).argmax()
    for name, z in bolzen.items():
        k = z < -hals - 0.5 * h
        if k.any() and (t[k] == haupt).mean() < 0.5:
            lose.add(name)
    for name in set(voxel) - set(bolzen):                       # Nuten und Taschen: ihr eigener Rest nach dem Abschälen
        k = t[voxel[name]]
        if (k > 0).sum() > 20 and (k[k > 0] == haupt).mean() < 0.5:
            lose.add(name)
    return lose, t == haupt


def anbinden(auf, z, r=3.0, melde=print):
    """Augen, die nicht mehr am Bauteil hängen, mit einem Steg auf dem kürzesten Weg durch den Bauraum anschließen. Das kommt vor, wenn
    mehrere Bohrungen dieselbe Last tragen und eine davon rechnerisch genügt."""
    from scipy.ndimage import distance_transform_edt
    from skimage.graph import MCP_Geometric
    g, loch0, bau, o, h = z
    o, h = np.asarray(o, float), float(h)
    loch = bohrungen(auf, g.shape, o, h)
    voxel, raum = augen(auf, g.shape, o, h, bau, loch), nd.Gitter(o, h, g.shape)
    fertig = set()
    while True:
        lose, haupt = lose_augen(auf, g, o, h, bau, voxel)
        lose = sorted(lose - fertig)
        if not lose:
            return g, loch0, bau, o, h
        name = lose[0]
        fertig.add(name)
        a = next(a for a in auf.anschluesse if a.name == name)
        auge = weich_max(a.prisma(raum, max(a.wand, 1.5 * h), rund=min(a.kante, a.wand)), bau, 1.0)
        kosten = np.where((bau > -h) | (loch < h), 1e4, 1 + 8 * np.clip((bau + r + 1) / r, 0, 1) + 8 * np.clip((r + 1 - loch) / r, 0, 1))
        ziel = np.argwhere(haupt & (loch > h) & (a.prisma(raum, max(a.wand, 1.5 * h) + 2) > 0))
        weg = MCP_Geometric(kosten, fully_connected=True)
        summe = weg.find_costs(np.c_[voxel[name]])[0]
        q = ziel[np.argmin(summe[tuple(ziel.T)])]
        if summe[tuple(q)] > 1e4:
            raise RuntimeError(f"{name} lässt sich im Bauraum nicht mit dem Bauteil verbinden")
        P = np.array(weg.traceback(q))
        frei = np.ones(g.shape, bool)
        frei[tuple(P.T)] = False
        steg = nd.gaussian_filter((distance_transform_edt(frei) * h - r).astype(np.float32), 1.5)
        g = np.minimum(kehl_min(kehl_min(g, auge, 4.0, h), np.maximum(steg, bau), 4.0, h), auge)
        g = kern.abstand(np.maximum(g, bau).astype(np.float32), h)
        melde(f"{name} hing nicht fest genug am Bauteil und bekommt einen Steg, Länge {len(P) * h:.0f} mm")


def umlagern(auf, z, grenze, melde=print, merken=None, moeglich=lambda: True, **kw):
    """z: (g, loch, bau, o, h) wie aus endform(). Rückgabe: (g der leichtesten haltenden Form, Verlauf, gehalten).
    moeglich: wird vor jeder Verlängerung gefragt, ob die Grenze überhaupt erreichbar ist."""
    P = {**UMLAGE, **kw}
    g, _, bau, o, h = z
    h, o = float(h), np.asarray(o, float)
    loch = bohrungen(auf, g.shape, o, h)
    raum = nd.Gitter(o, h, g.shape)
    fest = weich_max(auf.formfelder(raum)[0], bau, 1.0).astype(np.float32)
    zapfen = np.full(g.shape, 1e3, np.float32)
    for a in auf.anschluesse:
        if a.rund:
            zapfen = np.minimum(zapfen, a.prisma(raum, 2.0, L=a.L - 1.0))
    fest = np.minimum(fest, weich_max(zapfen, bau, 1.0))        # Bohrungen bleiben gefüllt, geschnitten wird am Schluss exakt
    frei = np.maximum(bau + 0.2, -1e3)
    stirn = stirnraum(auf, raum)
    if stirn is not None:
        frei = np.maximum(frei, stirn)
        fest = np.maximum(fest, stirn)

    voxel = augen(auf, g.shape, o, h, bau, loch)

    def ganz(g):
        """Hängen alle Augen fest genug am größten Körper?"""
        return not lose_augen(auf, g, o, h, bau, voxel)[0]

    V, zp = auf.verfahren, None
    if P["dicke"]:
        P["dicke"] = V.dicke(P["dicke"])
    P["kehle"] = V.kehle(P["kehle"])

    def sauber(g, dick=False):
        g = np.minimum(np.maximum(g, frei), fest).astype(np.float32)
        if dick:                                                # nur einmal am Anfang: in jeder Runde kerbt es die Stellen wieder ein, die gerade ausheilen
            g = haut.mindestdicke(kern.abstand(g, h), h, V.dicke(1.6))
        g = np.maximum(haut.schliessen(g, h, P["kehle"]), frei)  # wo zwei Stränge zusammenwachsen, bleibt sonst eine scharfe Rille stehen
        if not V.frei:
            g = V.formen(g, h, frei, fest, zp)
        return kern.abstand(_groesstes(g), h)
    zp = V.teilung(g, h)                                        # die Teilung der Form bleibt ab hier, wo sie ist
    i, letzte, lam, luft, polster = 0, P["runden"] - 1, 0.0, 0.0, 0
    t0, verlauf, beste, grund = time.time(), [], None, np.full(g.shape, 99, np.float32)
    g = sauber(g, dick=not V.frei)
    if not ganz(g):
        g = sauber(anbinden(auf, (g, z[1], bau, o, h), melde=melde)[0])
        if not ganz(g):
            melde("Umlagern: ein Auge hängt nur über einen dünnen Hals am Bauteil")
            voxel = {}
    while True:
        # Weit weg von der Knickgrenze genügt es, jede vierte Runde nachzusehen: so schnell ändert sich die Form nicht
        knick = 1.02 * P["knicken"] if P["knicken"] and (lam < 2 * P["knicken"] or i % 4 == 0 or i == letzte) else 0.0
        e = spannungen(auf, g, loch, o, h, P["netz"], P["sitze"], grenze, P["p"], knick=knick)
        smax, ort = float(e.s.max()), e.X[e.s.argmax()]
        lam = e.knick if knick else lam
        text = f"Spitze {smax:.0f} von {grenze:.0f} MPa bei {np.round(ort).astype(int).tolist()}, {int((e.s > grenze).sum())} Knoten darüber"
        if P["knicken"]:                                        # ab hier zählt die schärfere der beiden Auslastungen
            smax = max(smax, 1.02 * P["knicken"] / lam * grenze)
            text += f", Knickfaktor {lam:.2f}" + ("" if knick else " (zuletzt)")
        haelt = smax <= grenze
        verlauf.append(dict(runde=i, masse=e.masse, max=smax, u=e.sitze[0][1], ueber=int((e.s > grenze).sum()), sitze=e.sitze, knick=lam if P["knicken"] else None))
        melde(f"Umlagern {i + 1}/{letzte + 1}: {e.masse:.3f} kg, {text} ({time.time() - t0:.0f} s)")
        if merken:
            merken(i, g, e)
        wert = (haelt, -e.masse if haelt else -smax)
        if beste is None or wert > beste[0]:
            beste = wert, g.copy(), i
        if i == letzte and not beste[0][0] and letzte < 3 * P["runden"] - 1:
            q = [e_["max"] for e_ in verlauf]                   # noch nicht am Ziel, aber es geht voran: weitermachen
            if len(q) > 4 and (min(q[-3:]) < 0.985 * min(q[:-3]) or min(q[-3:]) < 1.1 * grenze) and moeglich():
                letzte += 3
        if i == letzte or haelt and P["nur_halten"]:
            break
        # Liegt ein großer Teil der Form weit über der Grenze, ist ein Strang gerissen oder alles viel zu dünn. Umschichten hilft da nicht,
        # also rundum dicker werden, bis es wieder etwas zu verteilen gibt
        if polster < 6 and smax > 3 * grenze and (e.s > grenze).mean() > 0.06:
            neu = sauber(g - np.float32(0.5))
            if (neu < 0).sum() > 1.01 * (g < 0).sum() and ganz(neu):
                melde("  Weit über der Grenze: die Form wird rundum 0,5 mm dicker")
                g, polster, i, letzte = neu, polster + 1, i + 1, letzte + 1
                continue
        ruhe = max(0.35, 1 - i / P["runden"]) * P["schritt"]    # gegen Ende kleinere Schritte
        A = _randflaeche(e.X, e.T)
        fl = nd.gaussian_filter(_aufs_gitter(g.shape, o, h, e.X, A), P["weite"] / h)
        G = nd.gaussian_filter(_aufs_gitter(g.shape, o, h, e.X, A * e.G), P["weite"] / h) / np.maximum(fl, 1e-6)
        nah = (np.abs(g) < 8) & (fl > 1e-5)
        Gn = G[nah]
        haut_ = np.abs(g[nah]) < 0.5 * h                        # Voxel auf der Oberfläche, je h² Fläche
        kann_zu, kann_weg = frei[nah] < g[nah] - 0.3, fest[nah] > g[nah] + 0.3
        if P["dicke"]:
            duenn = duenne_waende(g, h, P["dicke"])
            kann_weg &= ~duenn[nah]
            grund = np.where(duenn & (grund > 50), g, grund)    # feste Vergleichslage, sonst wächst ein Steg mit jedem Glättungsrauschen
        # Dicht über der Grenze streut die Spitze von Netz zu Netz um ein paar Prozent. Wer da hängen bleibt, muss etwas tiefer zielen
        luft = 0.5 * luft if haelt else min(luft + 0.012, 0.07) if i > 4 and smax < 1.1 * grenze else luft
        fehlt = float(np.log(smax / ((P["ziel"] - luft) * grenze)))
        # Wo es örtlich schon heiß ist, bleibt das Material, auch wenn es der Spitze anderswo nichts nützt
        heiss = nd.maximum_filter(_aufs_gitter(g.shape, o, h, e.X, e.s, True), 2 * int(np.ceil(P["netz"] / h)) + 1)[nah] / grenze
        schonen = np.clip((0.95 - heiss) / 0.15, 0, 1)
        brauch = np.clip(fehlt, -0.02, max(P["senken"], 0.3 * fehlt))   # weit weg vom Ziel größere Schritte
        ruhe *= np.clip(1 + 2 * (fehlt - 0.1), 1, 2)

        def bewegung(tau):                                      # mm je Voxel, plus = auftragen
            d = np.tanh(1.5 * np.log(np.maximum(Gn, 1e-3 * tau) / tau)) * ruhe
            return np.where(d > 0, d * kann_zu, d * kann_weg * np.where(Gn < -tau, 1, schonen))
        a, b = np.log(max(np.quantile(np.abs(Gn), 0.02), 1e-12)), np.log(max(np.abs(Gn).max(), 1e-11))
        for _ in range(30):                                     # Schwelle so, dass die Spitze um den gewünschten Betrag sinkt
            m = (a + b) / 2
            a, b = (m, b) if (bewegung(np.exp(m)) * Gn * haut_).sum() * h * h > brauch else (a, m)
        d = np.zeros(g.shape, np.float32)
        v = bewegung(np.exp(a))
        # Liegt noch viel Oberfläche über der Grenze, zusätzlich überall dort auftragen, nicht nur für die Spitze
        breit = float(np.clip((A * (e.s > grenze)).sum() / A.sum() / 0.01, 0, 1))
        v = np.where(heiss > 1, np.maximum(v, breit * 1.2 * np.clip(np.log(np.maximum(heiss, 1)), 0, 0.7) * kann_zu), v)
        plus, minus = (v * haut_)[v > 0].sum() * h * h, -(v * haut_)[v < 0].sum() * h * h
        # Über der Grenze wird nur umgeschichtet, die Masse sinkt erst wieder, wenn die Spitze passt. Weit darüber fehlt schlicht Material.
        grenzrate = P["rate"] * np.clip((1.06 - smax / grenze) / 0.05, 0, 1) * (g < 0).sum() * h**3
        grenzrate -= plus * breit * np.clip((smax / grenze - 1.2) / 0.2, 0, 0.8)
        if not haelt and not beste[0][0] and i >= 0.6 * P["runden"]:
            grenzrate = min(grenzrate, -0.5 * P["rate"] * (g < 0).sum() * h**3)     # gegen Ende zählt nur noch, dass es hält: die Form darf nicht mehr leichter werden
        if minus - plus > grenzrate:                            # sonst springen die Lastwege, und die Ableitung stimmt nicht mehr
            v = np.where(v < 0, v * max(0.0, grenzrate + plus) / max(minus, 1e-12), v)
        verlauf[-1].update(zu=plus * auf.werkstoff["rho"], weg=float(-(v * haut_)[v < 0].sum() * h * h * auf.werkstoff["rho"]), schwelle=float(np.exp(a)),
                           kalt=float((haut_ & (Gn < np.exp(a))).sum() / haut_.sum()), gesperrt=float((haut_ & (Gn < np.exp(a)) & ~kann_weg).sum() / haut_.sum()))
        d[nah] = v
        d = nd.gaussian_filter(d, 1.5 / h)
        for teil in (1.0, 0.5, 0.25, 0.0):                      # reißt ein Auge ab, die Runde mit kleinerem Schritt wiederholen
            neu = np.where(nah, g - teil * d, g).astype(np.float32)
            if P["glatt"] and teil:
                neu = glaetten(neu, P["glatt"], h)
            neu = np.where(grund < 50, np.minimum(neu, grund), neu)     # dünne Stege dürfen wachsen, aber nie unter ihre erste Lage
            neu = sauber(neu)
            if ganz(neu):
                break
        if teil < 1:
            melde(f"  Schritt auf {100 * teil:.0f} % verkleinert, sonst verliert ein Auge seinen Halt")
        verlauf[-1].update(halten=float((grund[nah] < 50)[haut_].mean()))
        g, i = neu, i + 1
    melde(f"Umlagern: Runde {beste[2] + 1} gewählt, {'hält überall' if beste[0][0] else 'Grenze nicht überall erreicht'}")
    return beste[1], verlauf, beste[0][0]


def zulegen(g, bau, o, h, X, vm, grenze, ort, dick=0.8, weite=6.0, umkreis=25.0):
    """Um die Spitze eines Nachweises herum weich Material auftragen, im Bauraum. X, vm: Knoten und ihre Vergleichsspannung."""
    P = X[(vm > grenze) & (np.linalg.norm(X - ort, axis=1) < umkreis)]
    P = np.vstack([P, np.reshape(ort, (1, 3))])
    beule = np.zeros(g.shape, np.float32)
    k = np.clip(np.rint((P - o) / h).astype(int), 0, np.array(g.shape) - 1)
    beule[tuple(k.T)] = 1
    beule = nd.gaussian_filter(nd.maximum_filter(beule, 2 * int(np.ceil(weite / h)) + 1), 0.5 * weite / h)
    return kern.abstand(np.minimum(g, np.maximum(g - dick * beule, bau)).astype(np.float32), h)


def _groesstes(f):
    from scipy.ndimage import label
    l, n = label(f < 0)
    if n < 2:
        return f
    c = np.bincount(l.ravel())
    c[0] = 0
    return np.where((l > 0) & (l != c.argmax()), 0.5, f).astype(np.float32)
