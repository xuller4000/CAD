# Urheber: Tristan Glas, © 2026
"""Letzte Runde: Material umlagern, bis jeder Knoten unter der Grenze liegt, auch am Bohrungsrand.

Gerechnet wird auf dem Tetraedernetz der Form (nicht auf Voxeln), mit mehreren Lagersteifigkeiten zugleich. Eine adjungierte Rechnung
sagt für jede Stelle der Oberfläche, wie stark ein Kubikmillimeter dort die Spannungsspitze senkt. Material wandert von Stellen mit
kleiner Wirkung zu Stellen mit großer; wo Material Biegung anzieht und die Spitze hebt, verschwindet es. Die leichteste Form, die
hält, gewinnt."""
import time
from types import SimpleNamespace

import numpy as np
from scipy import ndimage
from scipy.spatial import cKDTree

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
    p=16.0,             # Schärfe des Spitzenmaßes
    druck=0.5,          # wie schnell eine Stelle an Gewicht gewinnt, die Runde für Runde über der Grenze bleibt, 0 = alle gleich
    dicke=1.6,          # Wände unter 2 x dicke werden nicht weiter abgetragen, None = nicht prüfen
    kehle=2.5,          # kein Kehlradius darunter
    wandtakt=1,         # alle wieviel Runden dünner gewordene Glieder zurück auf die Mindestwand des Verfahrens kommen, 0 = nie
    rate=0.012,         # höchstens dieser Massenanteil geht je Runde netto weg
    senken=0.015,       # höchstens so viel Spannungsabnahme (relativ) je Runde ansetzen
    tausch=0.03,        # größter Anteil der Masse, der je Runde den Platz wechselt, sobald nur noch einzelne Spitzen übrig sind
    zuwachs=0.03,       # so viel von rate darf die Form je Runde wachsen, wenn nur noch einzelne Spitzen übrig sind
    schonung=0.4,       # ab dieser Entfernung zur Grenze (Anteil) wird mit voller Geschwindigkeit abgenommen
    glatt=1.0,          # Glättung je Runde in mm
    strak=(),           # ((Anteil der Runden, Stärke[, größter Radius in mm]), ...): dort wird die ganze Fläche gestrakt, danach beginnt das Umlagern von vorn
    hals=1.4,           # ein Auge gilt als angebunden, wenn sein Hals dicker als 2 x hals ist
    rest=1.0,           # so weit dürfen einzelne Knoten am Ende noch über der Grenze liegen (Vielfaches davon)
    auskosten=False,    # hält die Form, weiter abnehmen, bis vier Runden zusammen kein halbes Prozent mehr bringen
    schlagen=None,      # so leicht (kg) ist ein anderer Weg schon: Kommt dieser nicht mehr heran, wird er nicht weiter verlängert
    nur_halten=False,   # mit der ersten haltenden Runde aufhören statt weiter abzunehmen
    laenger=True,       # über runden hinaus weitermachen, solange es vorangeht
    knicken=0.0,        # geforderter Abstand zur Knicklast, 0 = nicht rechnen
    gewicht=None,       # Zielgewicht in kg: so schwer soll die Form werden und dabei die kleinste Spitze haben. None = so leicht, wie die Grenze es zulässt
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


def sperrraum(auf, X):
    """Alles, was im Bauraum frei bleiben muss, auf dem Gitter X: positiv = gesperrt. None, wenn nichts gesperrt ist.

    Eine gesperrte Fläche hält Material auf Abstand (wand der Sperre). Die Ringe um Bohrungen und die Auflagen an Flächen gehen vor:
    Eine Sperre darf keinen Anschluss anschneiden."""
    aus = stirnraum(auf, X)
    if auf.sperren:
        g = np.max([-a.prisma(X, a.wand) for a in auf.sperren], 0)
        for a in auf.anschluesse:
            if a.wand > 0:
                g = np.minimum(g, a.prisma(X, a.wand + 0.3))
        aus = g if aus is None else np.maximum(aus, g)
    return aus if aus is None else np.clip(aus, -99, 99).astype(np.float32)


def _aufs_gitter(form, o, h, X, w, groesster=False):
    H = np.zeros(form, np.float32)
    k = np.round((X - o) / h).astype(int)
    ok = ((k >= 0) & (k < np.array(form))).all(1)
    (np.maximum if groesster else np.add).at(H, tuple(k[ok].T), w[ok].astype(np.float32))
    return H


def vom_gitter(F, o, h, X):
    k = np.clip(np.round((X - o) / h).astype(int), 0, np.array(F.shape) - 1)
    return F[tuple(k.T)]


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


def fasen(auf, g, loch, o, h):
    """loch mit den Einführfasen, die der CAD-Schritt schneidet. Ohne sie sieht die Rechnung auf dem Gitter die Spitze an der Fasenkante nicht."""
    aus, o, g = None, np.asarray(o, float), np.asarray(g)
    for a in auf.anschluesse:
        if not a.rund or a.fase <= 0:
            continue
        w = np.linspace(0, 2 * np.pi, 72, endpoint=False)
        kreis = np.outer(np.cos(w), a.s) + np.outer(np.sin(w), a.t)
        for v in (-1, 1):
            ring = np.concatenate([a.p + v * a.a * (a.L / 2 + z) + (a.R + r) * kreis for r in (0.5, a.fase, 2 * a.fase, 3 * a.fase) for z in (0.7, 2.0, 4.0)])
            if vom_gitter(g, o, h, ring).min() < 0:             # daneben steht Material höher, dort schneidet auch der CAD-Schritt keine Fase
                continue
            mitte, weit = a.p + v * a.a * a.L / 2, a.R + 5 * a.fase + 3 * h
            lo = np.clip(np.floor((mitte - weit - o) / h).astype(int), 0, g.shape)
            hi = np.clip(np.ceil((mitte + weit - o) / h).astype(int) + 1, 0, g.shape)
            if (hi <= lo).any():
                continue
            q = np.meshgrid(*[o[i] + h * np.arange(lo[i], hi[i]) - a.p[i] for i in range(3)], indexing="ij", sparse=True)
            s, t, z = (sum(q[i] * e[i] for i in range(3)) for e in (a.s, a.t, v * a.a))
            hoch = z - (a.L / 2 - a.fase)                       # Kegel unter 45 Grad ab der Fasenkante
            kegel = np.where((hoch > -h) & (hoch < 4 * a.fase), (np.hypot(s, t) - a.R - hoch) / np.sqrt(2), 1e3).astype(np.float32)
            aus = loch.copy() if aus is None else aus
            teil = tuple(slice(*r) for r in zip(lo, hi))
            aus[teil] = np.minimum(aus[teil], kegel)
    return loch if aus is None else aus


def dickste(g, loch, h):
    """Durchmesser der größten Kugel, die ins fertige Teil passt."""
    return float(2 * fertigung.tiefe(np.maximum(g, -loch), h).max())


def gestuetzt(s, T):
    """Spannung je Knoten, höchstens so groß wie am heißesten Nachbarn im selben Element. Ein einzelner Knoten, der auf dem groben Netz
    herausragt, ist Rauschen: Er wandert mit jeder Vernetzung und schwankt um 4 %. Eine echte Spitze tragen mehrere Knoten. Der Nachweis
    am CAD-Körper rechnet feiner und zählt jeden Knoten voll."""
    w = np.sort(s[T], 1)
    andere = np.where(s[T] >= w[:, -1:], w[:, -2:-1], w[:, -1:])
    t = np.zeros(len(s))
    np.maximum.at(t, T.ravel(), andere.ravel())
    return np.minimum(s, t)


def spannungen(auf, g, loch, o, h, netz, sitze, grenze=None, p=24.0, melde=lambda *_: None, knick=0.0, betonung=None, roh=False):
    """Netz, Masse, gewichtete Hüllspannung s je Knoten, je Sitz (größte Spannung, Verschiebung). Mit grenze dazu das Gefälle G.
    betonung: Funktion der Knotenlage, mit der die Spannung nur für das Gefälle gewichtet wird, nicht im Ergebnis s.
    roh: jeder Knoten zählt voll, auch einzelne und die an der Lochkante, wie beim Nachweis am CAD-Körper.
    knick: geforderter Knickfaktor. Er wird am ersten Sitz gerechnet und geht als Auslastung knick / Faktor in das Gefälle ein.
    Genauso eine Vorgabe für die Verschiebung (auf.weg). Bleibt das Teil unter deren unterer Grenze, zeigt das Gefälle dorthin, wo es weicher wird."""
    f = flaeche.bohrfeld(auf.verfahren.boden(g, h), h)
    f = np.maximum(f, -fasen(auf, f, loch, o, h))
    X, T, satz, vol, _ = nachweis.volumennetz((f, o, h), netz, auf, melde=melde)
    fehlt = [a.name for a in auf.anschluesse if a.typ != "frei" and not len(satz[a.name])]
    if fehlt:
        raise RuntimeError(f"Ohne Verbindung zum Bauteil: {', '.join(fehlt)}")
    alt, s, liste, faelle, y, zuletzt = [a.sitz for a in auf.anschluesse], np.zeros(len(X)), [], [], None, None
    lam, wege, steif = np.inf, [], []
    try:
        for faktor, gewicht in sitze:
            zaehlt = np.ones(len(X), bool)
            for a, q in zip(auf.anschluesse, alt):
                if a.verteilt or roh and a.sitz:                                  # nichts versteift den Rand, dort zählt jeder Knoten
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
            if betonung is not None:
                gew *= np.asarray(betonung(X), float)[T].mean(1)**p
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
                if auf.weg and not liste:
                    if grenze:
                        weg, G = y.weggefaelle(last, u, uq, auf.weg.last)
                        faelle.append((weg * auf.weg.vorhalt / auf.weg.max * grenze, G))
                        steif.append((weg, G))
                    else:
                        weg = float(np.linalg.norm(uq) if auf.weg.last else np.linalg.norm(u, axis=1).max())
                    wege.append(weg)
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
    if steif and max(wege) < auf.weg.min:                       # zu steif: so laut wie die höchste Spannung, aber mit umgekehrtem Vorzeichen
        weg, G = max(steif, key=lambda q: q[0])
        faelle.append((max(q[0] for q in faelle), -G))
    if faelle:
        w = np.array([(q[0] / max(f[0] for f in faelle))**20 for q in faelle])
        G = sum(a * q[1] for a, q in zip(w / w.sum(), faelle))
    return SimpleNamespace(X=X, T=T, satz=satz, masse=float(vol.sum() * auf.werkstoff["rho"]), s=s if roh else gestuetzt(s, T), sitze=liste, G=G, knick=lam, weg=max(wege, default=0.0))


def duenne_waende(g, h, r):
    """Umgebung aller Stellen, in die keine Kugel mit Radius r passt. Gezählt wird erst ab 0,6 h Tiefe: gekrümmte Oberflächen
    verlieren beim Öffnen auf dem Gitter immer ein paar Zehntel, ohne dünn zu sein."""
    offen = haut.oeffnen(g, h, r) > 0
    grat = (g < 0) & (g < nd.minimum_filter(np.asarray(g, np.float32), 3) + 0.25 * h)     # Mitte eines Stegs, auch wenn sie keine 0,6 h tief liegt
    kern_weg = ((g < -0.6 * h) | grat) & offen
    return kern.abstand(np.where(kern_weg, -0.5 * h, 0.5 * h).astype(np.float32), h) < r + h if kern_weg.any() else kern_weg


def wandkanten(g, h, r):
    """Oberfläche am freien Rand dünner Wände: Geradeaus nach innen läuft man dort die Wand entlang statt quer hindurch. Diese Kante darf
    zurückweichen, ohne dass die Wand dünner wird. Ein Stab hat keine, er ist in jede Richtung dünn. r: halbe Mindestwand."""
    aus = np.zeros(g.shape, bool)
    k = np.argwhere(np.abs(g) < h)
    if len(k):
        glatt = nd.gaussian_filter(np.asarray(g, np.float32), 1.0)
        n = np.stack([q[tuple(k.T)] for q in np.gradient(glatt)], 1)
        n /= np.maximum(np.linalg.norm(n, axis=1, keepdims=True), 1e-6)
        tief = [ndimage.map_coordinates(g, (k - n * (s * 2 * r + g[tuple(k.T)][:, None]) / h).T, order=1, mode="nearest") for s in (1.3, 2.0)]
        aus[tuple(k[np.maximum(*tief) < -0.4 * r].T)] = True
        aus = nd.maximum_filter(aus.astype(np.float32), 3) > 0
    return aus


def glaetten(g, weite, h, umkreis=4.0):
    """Feld glätten und das Volumen dabei örtlich erhalten: Buckel und Kerben gehen weg, aber ein schlanker Stab wird nicht dünner."""
    a = nd.gaussian_filter(np.clip(g, -12, 12).astype(np.float32), weite / h)
    for _ in range(2):
        fehlt = nd.gaussian_filter((np.clip(0.5 - g / h, 0, 1) - np.clip(0.5 - a / h, 0, 1)).astype(np.float32), umkreis / h)
        flaeche_ = nd.gaussian_filter((np.abs(a) < 0.5 * h).astype(np.float32), umkreis / h)
        a = a - np.clip(h * fehlt / np.maximum(flaeche_, 1e-3), -0.3, 0.3)
    return np.where(np.abs(g) < 8, a, g).astype(np.float32)


def augen(auf, form, o, h, bau, loch):
    """Je Lager- und Lastbohrung die Voxel ihres Auges, bei Flächen die der Auflage in ihrer gerundeten Form."""
    raum, aus = nd.Gitter(o, h, form), {}
    for a in auf.anschluesse:
        m = ((a.material(raum) if getattr(a, "fenster", None) else a.prisma(raum, max(a.wand, 1.5 * h), rund=a.kante if a.flaeche else 0.0)) < -0.4 * h) & (loch > 0.4 * h) & (bau < -0.4 * h)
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
    # Auch über Ecken verbunden: Zwei Zellen so tief im Material trennt nichts, und schräge dünne Streben zerfielen sonst auf dem Gitter
    t = label(voll < -hals, np.ones((3, 3, 3)))[0]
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


def anbinden(auf, z, r=3.0, melde=print, hals=1.4):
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
        lose, haupt = lose_augen(auf, g, o, h, bau, voxel, hals)
        lose = sorted(lose - fertig)
        if not lose:
            return g, loch0, bau, o, h
        name = lose[0]
        fertig.add(name)
        a = next(a for a in auf.anschluesse if a.name == name)
        auge = weich_max(a.material(raum) if getattr(a, "fenster", None) else a.prisma(raum, max(a.wand, 1.5 * h), rund=min(a.kante, a.wand)), bau, 1.0)
        kosten = np.where((bau > -h) | (loch < h), 1e4, 1 + 8 * np.clip((bau + r + 1) / r, 0, 1) + 8 * np.clip((r + 1 - loch) / r, 0, 1))
        ziel = haupt & (loch > h) & (a.prisma(raum, max(a.wand, 1.5 * h) + 2) > 0)
        # Den Weg sucht jeder zweite Gitterpunkt, das ist zehnmal so schnell. Der Steg entsteht danach in voller Auflösung
        grob = (slice(None, None, 2),) * 3
        start = np.zeros(g.shape, bool)
        start[voxel[name]] = True
        start, orte = np.argwhere(start[grob]), np.argwhere(ziel[grob])
        if not len(start) or not len(orte):
            continue
        weg = MCP_Geometric(kosten[grob], fully_connected=True)
        summe = weg.find_costs(start)[0]
        q = orte[np.argmin(summe[tuple(orte.T)])]
        if summe[tuple(q)] > 1e4:
            raise RuntimeError(f"{name} lässt sich im Bauraum nicht mit dem Bauteil verbinden")
        P = 2 * np.array(weg.traceback(q))
        s = np.unique(np.rint(np.concatenate([np.linspace(a_, b_, 5) for a_, b_ in zip(P[:-1], P[1:])] or [P])).astype(int), axis=0)
        frei = np.ones(g.shape, bool)
        frei[tuple(np.minimum(s, np.array(g.shape) - 1).T)] = False
        steg = nd.gaussian_filter((distance_transform_edt(frei) * h - r).astype(np.float32), 1.5)
        g = np.minimum(kehl_min(kehl_min(g, auge, 4.0, h), np.maximum(steg, bau), 4.0, h), auge)
        g = kern.abstand(np.maximum(g, bau).astype(np.float32), h)
        melde(f"{name} hing nicht fest genug am Bauteil und bekommt einen Steg, Länge {np.linalg.norm(np.diff(P, axis=0), axis=1).sum() * h:.0f} mm")


def nasen_weg(g, fest, o, h, X, s, grenze, anteil=0.15, halb=np.inf):
    """Tote Enden abnehmen: kalte Vorsprünge, die nur an einer Stelle hängen. Über so ein Ende kann keine Kraft fließen, egal bei welcher Last.
    Das Abtragen allein schafft das nicht, denn bis auf die Mindestwand geschrumpft gelten sie als dünne Wand und sind geschützt.
    halb: größte halbe Dicke, die noch als Nase gilt. Kalte Ecken eines dicken Klotzes trägt das Umlagern Schritt für Schritt ab.
    X, s: Knoten und ihre Spannung. Rückgabe: (Feld, abgenommenes Volumen in mm³)."""
    innen, warm = g < 0, np.zeros(g.shape, np.float32)
    k = np.argwhere(innen)
    warm[innen] = s[cKDTree(X).query(np.asarray(o, float) + h * k, workers=-1)[1]]
    umkreis = nd.maximum_filter(warm, int(round(3 / h)) | 1)
    aus, voll = np.zeros(g.shape, bool), np.ones((3, 3, 3), bool)
    # Sitzt die Nase auf einer kalten Wand, bilden beide zusammen einen Fleck, der wie eine Wand aussieht. Die Nase selbst ist noch viel
    # kälter, darum in Stufen: Bei der strengen Schwelle bleibt nur sie übrig
    for stufe in (1.0, 0.5, 0.25):
        lab, _ = ndimage.label(ndimage.binary_opening(innen & ~aus & (umkreis < stufe * anteil * grenze) & (fest > 1.5)))
        for i, sl in enumerate(ndimage.find_objects(lab), 1):
            lo = np.array([max(q.start - 6, 0) for q in sl])
            sl = tuple(slice(a, q.stop + 6) for a, q in zip(lo, sl))
            m = lab[sl] == i
            if m.sum() * h**3 < 25 or -g[sl][m].min() > halb:
                continue
            ansatz = ndimage.binary_dilation(m, voll, iterations=3) & innen[sl] & ~aus[sl] & ~ndimage.binary_dilation(m)
            teile, _ = ndimage.label(ansatz, voll)
            n = np.bincount(teile[teile > 0], minlength=2)[1:]          # Krümel aus ein paar Zellen am Rand sind keine zweite Verbindung
            if (n > max(8, 0.05 * n.max())).sum() != 1:         # hängt frei oder verbindet zwei Seiten
                continue
            # Ein kalter Fleck mitten in einer Wand hat seinen Rand rundherum, ein Vorsprung hat ihn auf einer Seite
            ansatz = teile == n.argmax() + 1
            laenge = m.sum() / max(ansatz.sum() / 2, 1)         # Volumen durch Querschnitt am Ansatz, in Zellen
            q, unten = np.argwhere(m), np.argwhere(ansatz)
            if np.linalg.norm(q.mean(0) - unten.mean(0)) <= max(0.3 * laenge, 1.5):
                continue
            # Ein schwach belasteter Stab ist oft bis auf einen Streifen kalt, und dieser Streifen läuft als ein einziger Ansatz an ihm entlang.
            # Eine Nase ragt dagegen heraus: Ihre Spitze ist weit vom Ansatz weg, gemessen an dessen Breite
            if cKDTree(unten).query(q)[0].max() > 0.4 * np.linalg.norm(np.ptp(unten, 0)):
                aus[sl] |= m
    weg = float(aus.sum()) * h**3
    if weg:
        neu = kern.abstand(np.where(aus, np.maximum(g, 0.5 * h), g).astype(np.float32), h)
        a = nd.gaussian_filter(neu, 1.8 / h)                    # den Ansatz verrunden, der Rest der Fläche bleibt, wie er ist
        a = a + 0.9 * (a - nd.gaussian_filter(a, 1.8 / h))
        w = np.clip(1.6 * nd.gaussian_filter(ndimage.binary_dilation(aus, iterations=4).astype(np.float32), 2 / h), 0, 1)
        g = haut.faeden_raus(kern.abstand((neu + w * (a - neu)).astype(np.float32), h), h, 1.4)
    return g, weg


def auf_gewicht(g, frei, loch, zellen):
    """Die Form rundum gleichmäßig dicker, bis sie ohne die Bohrungen so viele Zellen füllt. Schwerere bleiben, wie sie sind."""
    a, b, voll = 0.0, float(np.max(g)), loch > 0
    if ((g < 0) & voll).sum() >= zellen:
        return g
    for _ in range(30):
        m = (a + b) / 2
        a, b = (m, b) if ((np.maximum(g - m, frei) < 0) & voll).sum() < zellen else (a, m)
    return np.maximum(g - np.float32(a), frei).astype(np.float32)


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
            zapfen = np.minimum(zapfen, a.zapfen(raum))
    fest = np.minimum(fest, weich_max(zapfen, bau, 1.0))        # Bohrungen bleiben gefüllt, geschnitten wird am Schluss exakt
    frei = np.maximum(bau + 0.2, -1e3)
    stirn = sperrraum(auf, raum)
    if stirn is not None:
        frei = np.maximum(frei, stirn)
        fest = np.maximum(fest, stirn)

    voxel = augen(auf, g.shape, o, h, bau, loch)

    def ganz(g, spiel=0.85):
        """Hängen alle Augen fest genug am größten Körper? Etwas Spiel gehört dazu: Ein Hals genau an der Grenze rutscht durch bloßes Runden
        darunter, und dann ginge kein Schritt mehr."""
        return not lose_augen(auf, g, o, h, bau, voxel, spiel * P["hals"])[0]

    V, zp = auf.verfahren, None
    if P["dicke"]:
        P["dicke"] = V.dicke(P["dicke"])
    P["kehle"] = V.kehle(P["kehle"])

    def sauber(g, dick=False):
        g = np.minimum(np.maximum(g, frei), fest).astype(np.float32)
        if dick:                                                # nur einmal am Anfang: in jeder Runde kerbt es die Stellen wieder ein, die gerade ausheilen
            g = haut.mindestdicke(kern.abstand(g, h), h, P["dicke"] or V.dicke(1.6))
        if not V.v.get("taschen"):                              # bei gefrästen Taschen rundet die Taschenform selbst aus, hier wüchsen nur die Wände
            g = np.maximum(haut.rillen_fuellen(g, h, P["kehle"]), frei)     # wo zwei Stränge zusammenwachsen, bleibt sonst eine scharfe Rille stehen
        if not V.frei:
            g = V.formen(g, h, frei, fest, zp)
        return kern.abstand(_groesstes(flanken(auf, g, o, h)), h)

    def wandhaltig(g):
        """Jedes Glied hat die Mindestwand des Verfahrens. Schützen allein genügt nicht: Glätten, Straken und Umschichten nehmen sie nebenbei weg.
        Beim Guss gehen außerdem dicke und dünne Stellen ineinander über."""
        if V.frei or not P["dicke"] or not P["wandtakt"]:
            return g
        g = np.maximum(V.abgeflacht(auf, g, o, h), np.minimum(g, frei))
        if V.stab > 1:
            from .lastweg import wandstark
            return sauber(np.minimum(g, wandstark(g, h, P["dicke"], V.stab / 1.04)))      # der Vorhalt der Wand ist für Stäbe unnötig viel
        return sauber(np.minimum(g, haut.mindestdicke(kern.abstand(g, h), h, P["dicke"])))

    def gestrakt(g, staerke, bis=9.0):
        """Wellen und ausgefranste Ränder aus der ganzen Fläche nehmen, die mittlere Dicke bleibt."""
        g = kern.abstand(g, h)
        if V.v.get("taschen") and V.achse is not None:          # nur die Umrisse in der Ebene: Räumlich geglättet reißen Böden und Stufen auf
            weite = np.full(3, 2.5 / h)
            weite[V.achse] = 0
            v = ndimage.gaussian_filter(g, weite)
            return sauber(v + 0.95 * (v - ndimage.gaussian_filter(v, weite)))
        v, weg = haut.begradigen(g, o, h, duenn=1.6 * (P["dicke"] or V.dicke(1.6)), fest=fest)
        v = kern.abstand(np.minimum(np.maximum(v, frei), fest).astype(np.float32), h)
        if weg > 0.05 and ganz(v) and flaeche.euler(flaeche.dreiecke(v, o, h)[1]) == flaeche.euler(flaeche.dreiecke(g, o, h)[1]):     # nichts gerissen, nichts zusammengewachsen
            melde(f"  Dünne Streben im Mittel um {weg:.1f} mm gerade gezogen")
            g = v
        v = haut.straken(g, o, h, staerke, 15.0 if bis > 4 else 9.0, melde=melde, bis=bis)
        return sauber(np.minimum(v, haut.mindestdicke(v, h, P["dicke"] or V.dicke(1.6))))
    V.boeden_lesen(g, h, frei < 0, frei)
    zp = V.teilung(g, h)                                        # die Teilung der Form bleibt ab hier, wo sie ist
    i, letzte, lam, luft, polster, breit, beifang, soll = 0, P["runden"] - 1, 0.0, 0.0, 0, 1.0, 0.0, None
    druck, strak = None, {max(1, int(a * P["runden"])): s for a, *s in P["strak"]}
    ab, bis = 0, min([*strak, P["runden"]])
    t0, bestwert, verlauf, beste, grund = time.time(), [], [], None, np.full(g.shape, 99, np.float32)
    g, ziel, echt = sauber(g, dick=not V.frei), P["gewicht"], grenze
    if ziel:
        g = sauber(auf_gewicht(g, frei, loch, ziel / auf.werkstoff["rho"] / h**3))
    if not ganz(g):
        g = sauber(anbinden(auf, (g, z[1], bau, o, h), melde=melde, hals=P["hals"])[0])
        if not ganz(g):
            melde("Umlagern: ein Auge hängt nur über einen dünnen Hals am Bauteil")
            voxel = {}
    while True:
        # Weit weg von der Knickgrenze genügt es, jede vierte Runde nachzusehen: so schnell ändert sich die Form nicht
        knick = 1.02 * P["knicken"] if P["knicken"] and (lam < 2 * P["knicken"] or i % 4 == 0 or i == letzte) else 0.0
        e = spannungen(auf, g, loch, o, h, P["netz"], P["sitze"], grenze, P["p"], knick=knick, betonung=None if druck is None else lambda X: vom_gitter(druck, o, h, X))
        smax, ort = float(e.s.max()), e.X[e.s.argmax()]
        lam = e.knick if knick else lam
        text = f"Spitze {smax:.0f} von {echt:.0f} MPa bei {np.round(ort).astype(int).tolist()}, {int((e.s > echt).sum())} Knoten darüber"
        if P["knicken"]:                                        # ab hier zählt die schärfere der beiden Auslastungen
            smax = max(smax, 1.02 * P["knicken"] / lam * echt)
            text += f", Knickfaktor {lam:.2f}" + ("" if knick else " (zuletzt)")
        if auf.weg:
            smax = max(smax, auf.weg.vorhalt * e.weg / auf.weg.max * echt)
            text += f", Verschiebung {e.weg:.3g} von {auf.weg.max:.3g} mm"
        if ziel:
            # Die Runde rechnet mit der Spitze, die bei genau dem Zielgewicht zu erwarten ist (Biegung: Spannung etwa wie Masse hoch -1,5).
            # Ist die Form schwerer, liegt sie darüber und es wird abgenommen, ist sie am Ziel, sinkt nur noch die Spitze
            grenze = min(echt, smax * float(np.clip((e.masse / ziel)**1.5, 0.9, 1.5)))
        haelt = smax <= echt
        verlauf.append(dict(runde=i, masse=e.masse, max=smax, u=e.sitze[0][1], ueber=int((e.s > echt).sum()), sitze=e.sitze, knick=lam if P["knicken"] else None))
        melde(f"Umlagern {i + 1}/{letzte + 1}: {e.masse:.3f} kg, {text} ({time.time() - t0:.0f} s)")
        if merken:
            e.anteil = (i + 1) / (letzte + 1)
            merken(i, g, e)
        # Ein paar Knoten knapp darüber genügen, wenn danach am CAD-Körper nachgelegt wird: Sie wandern mit jedem Netz woandershin
        gut = haelt or bool(e.s.max() <= P["rest"] * echt and (e.s > echt).sum() < 30 and (not P["knicken"] or lam >= 1.02 * P["knicken"]) and (not auf.weg or auf.weg.vorhalt * e.weg <= auf.weg.max))
        # Am Zielgewicht (auf 1 %) zählt die Spitze, daneben vor allem der Abstand zum Ziel
        kosten = ziel * (1 + 5 * max(0.0, abs(e.masse / ziel - 1) - 0.01) + 0.2 * smax / echt) if ziel else e.masse * max(1.0, smax / echt)**0.5
        if auf.weg and 0 < e.weg < auf.weg.min:                 # steifer als gewünscht ist kein Fehler, aber wer im Bereich liegt, geht vor
            kosten *= 1 + 2 * min(auf.weg.min / e.weg - 1, 1)
        wert = (gut, -kosten if gut else -smax)
        if beste is None or wert > beste[0]:
            beste = wert, g.copy(), i
        bestwert.append(-beste[0][1] if beste[0][0] else np.inf)
        if i == letzte and not beste[0][0] and letzte < 3 * P["runden"] - 1:
            q = [e_["max"] for e_ in verlauf[ab:]]              # noch nicht am Ziel, aber es geht voran: weitermachen. Vor dem Straken zählt nicht, das hob die Spitze
            n = [e_["ueber"] for e_ in verlauf[ab:]]            # eine einzelne Spitze springt, die Zahl der Stellen darüber zeigt, ob es vorangeht
            if len(q) > 4 and (min(q[-3:]) < 0.985 * min(q[:-3]) or min(q[-3:]) < 1.1 * echt or min(n[-3:]) < 0.9 * min(n[:-3])) and (min(q[-3:]) < 1.06 * echt or moeglich()):
                letzte += 3
        vorher = min(bestwert[ab:-4], default=np.inf)
        # Der Gewinn je Runde lässt nach, mehr als das Dreifache der letzten vier Runden kommt nicht mehr. Reicht das nicht gegen einen fertigen Weg, ist Schluss
        lohnt = P["schlagen"] is None or not np.isfinite(vorher) or bestwert[-1] - 3 * (vorher - bestwert[-1]) < P["schlagen"]
        if i == letzte and lohnt and beste[0][0] and letzte < 3 * P["runden"] - 1 and i > 5 and not P["nur_halten"] and (not ziel or e.masse > 1.01 * ziel) and (verlauf[-5]["masse"] > 1.012 * verlauf[-1]["masse"] or sum(q["max"] <= echt for q in verlauf[-4:]) in (1, 2)):
            letzte += 3                                         # hält und wird noch deutlich leichter, oder hält gerade erst: jetzt kann noch etwas weg
        if i == letzte and (P["auskosten"] or ziel) and lohnt and beste[0][0] and letzte < 3 * P["runden"] - 1 and bestwert[-1] < 0.995 * vorher:
            letzte += 4
        if not P["laenger"]:
            letzte = min(letzte, P["runden"] - 1)
        if i == letzte or gut and P["nur_halten"]:
            break
        # Liegt ein großer Teil der Form weit über der Grenze, ist ein Strang gerissen oder alles viel zu dünn. Umschichten hilft da nicht,
        # also rundum dicker werden, bis es wieder etwas zu verteilen gibt
        if polster < 6 and smax > 3 * grenze and (e.s > grenze).mean() > 0.06:
            neu = sauber(g - np.float32(0.5))
            if (neu < 0).sum() > 1.01 * (g < 0).sum() and ganz(neu):
                melde("  Weit über der Grenze: die Form wird rundum 0,5 mm dicker")
                g, polster, i, letzte, soll = neu, polster + 1, i + 1, letzte + 1, None
                continue
        inhalt = e.masse / auf.werkstoff["rho"]
        if soll is not None:                                    # Glätten und Ausrunden bringen selbst Material mit: gemessen und beim Abtragen verrechnet
            beifang = 0.5 * beifang + 0.5 * float(np.clip(inhalt - soll, -0.01 * inhalt, 0.01 * inhalt))
        teilweg = (i - ab) / max(bis - ab, 1)                   # Fortschritt seit dem letzten Straken
        ruhe = takt = max(0.35, 1 - teilweg) * P["schritt"]     # gegen Ende kleinere Schritte
        A = _randflaeche(e.X, e.T)
        fl = nd.gaussian_filter(_aufs_gitter(g.shape, o, h, e.X, A), P["weite"] / h)
        G = nd.gaussian_filter(_aufs_gitter(g.shape, o, h, e.X, A * e.G), P["weite"] / h) / np.maximum(fl, 1e-6)
        nah = (np.abs(g) < 8) & (fl > 1e-5)
        Gn = G[nah]
        haut_ = np.abs(g[nah]) < 0.5 * h                        # Voxel auf der Oberfläche, je h² Fläche
        kann_zu, kann_weg = frei[nah] < g[nah] - 0.3, fest[nah] > g[nah] + 0.3
        if P["dicke"]:
            duenn = duenne_waende(g, h, P["dicke"])
            kante = duenn & wandkanten(g, h, P["dicke"])        # eine Rippe darf niedriger werden, nur nicht dünner
            kann_weg &= ~duenn[nah] | kante[nah]
            grund = np.where(kante, 99, np.where(duenn & (grund > 50), g, grund)).astype(np.float32)    # feste Vergleichslage, sonst wächst ein Steg mit jedem Glättungsrauschen
        # Dicht über der Grenze streut die Spitze von Netz zu Netz um ein paar Prozent. Wer da hängen bleibt, muss etwas tiefer zielen
        luft = 0.5 * luft if haelt else min(luft + 0.012, 0.07) if i > 4 and smax < 1.1 * grenze else luft
        fehlt = float(np.log(smax / ((P["ziel"] - luft) * grenze)))
        # Je näher eine Stelle an der Grenze liegt, desto langsamer wird dort abgenommen. Sonst pendelt jeder schlanke Stab: heiß, aufgedickt,
        # kühl, wieder abgetragen. Irgendwo ist dann immer eine Spitze
        heiss = nd.maximum_filter(_aufs_gitter(g.shape, o, h, e.X, e.s, True), 2 * int(np.ceil(P["netz"] / h)) + 1) / grenze
        # Das Spitzenmaß drückt auf alles, was nahe an der Grenze liegt. Für die letzten Spitzen würde so die halbe Form dicker. Darum sammelt
        # jede Stelle eigenes Gewicht: was über der Grenze bleibt, zählt mit jeder Runde mehr, was hält, zählt weniger
        if P["druck"] and breit < 1:
            alt = np.float32(1) if druck is None else druck
            druck = np.clip(alt * (np.maximum(heiss, 0.6) / P["ziel"])**(P["druck"] * (1 - breit)), 0.8, 1.25).astype(np.float32)
        if V.v.get("taschen"):
            V.boeden(g, h, heiss)                               # erst die Tiefe der Taschen, die Wände folgen unten
        heiss = heiss[nah]
        schonen = np.clip((0.93 - heiss) / P["schonung"], 0, 1)
        if P["dicke"]:                                          # kalte Kanten weichen schneller, bis zu einem Millimeter je Runde
            kann_weg = kann_weg * (1 + 2 * kante[nah] * np.clip((0.6 - heiss) / 0.3, 0, 1))
        brauch = np.clip(fehlt, -0.02, max(P["senken"], 0.3 * fehlt))   # weit weg vom Ziel größere Schritte
        ruhe *= np.clip(1 + 2 * (fehlt - 0.1), 1, 2)

        def bewegung(tau):                                      # mm je Voxel, plus = auftragen
            d = np.tanh(1.5 * np.log(np.maximum(Gn, 1e-3 * tau) / tau)) * ruhe
            return np.where(d > 0, d * kann_zu, d * kann_weg * np.where(Gn < -tau, 1, schonen))
        a, b = np.log(max(np.quantile(np.abs(Gn), 0.02), 1e-12)), np.log(max(np.abs(Gn).max(), 1e-11))
        for _ in range(30):                                     # Schwelle so, dass die Spitze um den gewünschten Betrag sinkt
            m = (a + b) / 2
            a, b = (m, b) if (bewegung(np.exp(m)) * Gn * haut_).sum() * h * h > brauch else (a, m)
        # Sitzt die Spitze dort, wo kein Platz zum Verdicken ist, rutscht diese Schwelle ganz nach unten, und alles würde dicker. Sobald nur
        # noch einzelne Stellen über der Grenze liegen, darf die Form darum kaum zunehmen: Was dazukommt, muss anderswo weg
        breit = float(np.clip((A * (e.s > grenze)).sum() / A.sum() / 0.01, 0, 1))
        eng = max(1.02 * P["knicken"] / lam - 1 if P["knicken"] else 0.0, auf.weg.vorhalt * e.weg / auf.weg.max - 1 if auf.weg else 0.0)
        mehr = P["rate"] * (P["zuwachs"] + breit / max(1 - breit, 1e-3) + np.clip(eng / 0.05, 0, 1)) * (g < 0).sum() * h**3 - beifang
        if ziel:                                                # unter dem Zielgewicht darf die Form zügig wachsen
            mehr = max(mehr, float(np.clip(ziel / auf.werkstoff["rho"] - inhalt, 0, 0.03 * inhalt)))
        netto = lambda tau: (bewegung(tau) * haut_).sum() * h * h  # noqa: E731
        if netto(np.exp(a)) > mehr:
            b = np.log(max(np.abs(Gn).max(), 1e-11))
            for _ in range(20):
                m = (a + b) / 2
                a, b = (m, b) if netto(np.exp(m)) > mehr else (a, m)
        d = np.zeros(g.shape, np.float32)
        v = bewegung(np.exp(a))
        # Liegt noch viel Oberfläche über der Grenze, zusätzlich überall dort auftragen, nicht nur für die Spitze
        v = np.where(heiss > 1, np.maximum(v, breit * 1.2 * np.clip(np.log(np.maximum(heiss, 1)), 0, 0.7) * kann_zu), v)
        plus, minus = (v * haut_)[v > 0].sum() * h * h, -(v * haut_)[v < 0].sum() * h * h
        # Kaltes Material geht auch dann weg, wenn anderswo noch einzelne Spitzen über der Grenze liegen: Was nahe an der Grenze arbeitet, ist
        # geschont. Das gilt in der ersten Hälfte, danach wird nur noch umgeschichtet, bis es hält. Weit darüber fehlt schlicht Material.
        grenzrate = P["rate"] * max(np.clip((1.03 - smax / grenze) / 0.03, 0, 1), (1 - 0.7 * breit) * max(0, 1 - 2 * teilweg)) * (g < 0).sum() * h**3
        if smax > 1.1 * grenze:                                 # liegen dagegen viele Stellen darüber, erst halten und dann abmagern, sonst werden es mit jeder Runde mehr
            grenzrate *= 1 - np.clip(((e.s > grenze).mean() - 5e-4) / 1e-3, 0, 1)
        grenzrate *= 1 + 1.5 * np.clip((0.9 - smax / grenze) / 0.2, 0, 1)      # weit unter der Grenze zügiger
        grenzrate -= plus * breit * np.clip((smax / grenze - 1.2) / 0.2, 0, 0.8)
        if not haelt and not beste[0][0] and bis == P["runden"] and teilweg >= 0.8:
            # gegen Ende zählt nur noch, dass es hält. Fehlt es an vielen Stellen, wächst die Form, für ein paar Knoten genügt Umschichten
            # Mit jeder Verlängerung etwas kräftiger: Was sich mit so viel Material nicht umschichten lässt, braucht mehr davon
            mut = min(4.0, 1 + max(0, letzte + 1 - P["runden"]) / 3)
            grenzrate = min(grenzrate, -P["rate"] * mut * max(breit, np.clip((smax / grenze - 1.05) / 0.3, 0, 0.5)) * (g < 0).sum() * h**3)
        if P["auskosten"] and gut:                              # einzelne Knoten knapp darüber sind geschont, der kalte Rest kann weiter weg
            grenzrate = max(grenzrate, 0.5 * P["rate"] * (g < 0).sum() * h**3)
        if ziel:                                                # nie unter das Ziel, und was fehlt, kommt dazu
            grenzrate = min(grenzrate, float(np.clip(inhalt - ziel / auf.werkstoff["rho"], -0.02 * inhalt, 0.03 * inhalt)))
        grenzrate += beifang
        hub = P["tausch"] / max(1 - breit, 1e-3) * (g < 0).sum() * h**3 / max(plus, minus, 1e-9)
        if hub < 1:                                             # nur wenig auf einmal umschichten, sonst kippt bei schlanken Formen der Kraftfluss
            v, plus, minus = v * hub, plus * hub, minus * hub
        if minus - plus > grenzrate:                            # sonst springen die Lastwege, und die Ableitung stimmt nicht mehr
            v = np.where(v < 0, v * max(0.0, grenzrate + plus) / max(minus, 1e-12), v)
        verlauf[-1].update(zu=plus * auf.werkstoff["rho"], weg=float(-(v * haut_)[v < 0].sum() * h * h * auf.werkstoff["rho"]), schwelle=float(np.exp(a)),
                           kalt=float((haut_ & (Gn < np.exp(a))).sum() / haut_.sum()), gesperrt=float((haut_ & (Gn < np.exp(a)) & (kann_weg == 0)).sum() / haut_.sum()))
        soll = inhalt + float((v * haut_).sum()) * h * h
        d[nah] = v
        # Der Schritt schwankt von Knoten zu Knoten so stark wie die Spannung auf dem groben Netz. Ungefiltert wird daraus mit den Runden eine
        # Welle in jeder Strebe. Gemittelt wird entlang der Oberfläche über eine Netzweite, der größte Teil des Rauschens hebt sich dort weg
        rand = (np.abs(g) < h).astype(np.float32)
        weit = P["netz"] / h
        d = 0.7 * nd.gaussian_filter(d * rand, weit) / np.maximum(nd.gaussian_filter(rand, weit), 1e-3) + 0.3 * nd.gaussian_filter(d, 1.5 / h)
        for teil in (1.0, 0.5, 0.25):                           # reißt ein Auge ab, die Runde mit kleinerem Schritt wiederholen
            neu = np.where(nah, g - teil * d, g).astype(np.float32)
            if P["glatt"]:                                      # im Takt mit der Schrittweite, sonst dünnt das Glätten am Ende mehr aus, als nachgelegt wird
                neu = glaetten(neu, P["glatt"] * min(1.0, takt / 0.35)**0.5, h)
            neu = np.where(grund < 50, np.minimum(neu, grund), neu)     # dünne Stege dürfen wachsen, aber nie unter ihre erste Lage
            neu = sauber(neu)
            if ganz(neu):
                break
        else:                                                   # auch der kleinste Schritt löst ein Auge: neu anschließen statt stehen zu bleiben
            try:
                neu = sauber(anbinden(auf, (neu, z[1], bau, o, h), melde=melde, hals=P["hals"])[0])
            except RuntimeError:                                # kein Weg frei: diese Runde bleibt die Form, wie sie ist
                neu, teil = g, 0.0
        if teil < 1:
            melde(f"  Schritt auf {100 * teil:.0f} % verkleinert, sonst verliert ein Auge seinen Halt")
        soll = inhalt + teil * (soll - inhalt)
        v, weg = nasen_weg(neu, fest, o, h, e.X, e.s, grenze, halb=2 * (P["dicke"] or V.dicke(1.6)))
        if weg:
            v = sauber(v)
            if ganz(v):
                melde(f"  {weg * auf.werkstoff['rho'] * 1000:.0f} g tote Enden abgenommen")
                grund = np.where(v > neu + 0.3, 99, grund).astype(np.float32)      # sonst wachsen sie als geschützter Steg gleich wieder nach
                soll -= weg
                neu = v
        if i in strak:
            v = gestrakt(neu, *strak[i])
            if ganz(v):                                         # ab hier zählt nur noch, was nach dem Straken kommt, sonst gewinnt am Ende eine wellige Form
                neu, soll, beste, druck, luft, breit, grund = v, None, None, None, 0.0, 1.0, np.full(g.shape, 99, np.float32)
            else:
                melde("  Straken hätte ein Auge gelöst und bleibt aus")
            ab, bis = i + 1, min([k for k in strak if k > i] + [P["runden"]])
        if P["wandtakt"] and i % P["wandtakt"] == 0:
            neu = wandhaltig(neu)
        verlauf[-1].update(halten=float((grund[nah] < 50)[haut_].mean()))
        g, i = neu, i + 1
    wie = "Grenze nicht überall erreicht" if not beste[0][0] else "hält überall" if verlauf[beste[2]]["max"] <= echt else "hält bis auf einzelne Knoten"
    melde(f"Umlagern: Runde {beste[2] + 1} gewählt, {wie}")
    V.boeden_lesen(beste[1], h, frei < 0, frei)
    return wandhaltig(beste[1]), verlauf, beste[0][0]


def abweichung(g, o, h, e, X, vm, grenze, bisher=None, umkreis=8.0, hoechstens=1.3):
    """Wo misst der CAD-Körper mehr als das Gitter? Feld mit dem örtlichen Verhältnis der Spitzen, sonst 1. e: Rechnung am Gitter aus
    spannungen(), X, vm: Knoten und Vergleichsspannung am CAD-Körper. Als Gewicht der Spannung lässt es das Umlagern genau dort tiefer zielen."""
    n = 2 * int(np.ceil(umkreis / h)) + 1
    cad, gitter = (nd.maximum_filter(_aufs_gitter(g.shape, o, h, np.asarray(P), np.asarray(s), True), n) for P, s in ((X, vm), (e.X, e.s)))
    k = np.where(cad > 0.96 * grenze, np.clip(cad / np.maximum(gitter, 0.5 * grenze), 1, hoechstens), 1).astype(np.float32)
    k = nd.gaussian_filter(k, 2.0 / h)
    return k if bisher is None else np.maximum(k, bisher)


def flanken(auf, g, o, h):
    """Neben den Fenstern eines Lagerrings steht der Werkstoff senkrecht auf der Bohrung. Liefe er flach aus, bliebe nach dem Ausdrehen eine
    Schneide stehen, die weder zu gießen noch zu vernetzen ist. Nimmt nur weg: Wo eine halbe Ringwand über der Bohrung nichts ist, ist auch
    darunter nichts. In der Füllung der Bohrung weitet sich das Fenster wieder, dort schneidet am Schluss die Bohrung."""
    for a in auf.anschluesse:
        if not a.fenster:
            continue
        aussen = a.R + 0.5 * a.wand
        mitte, weit = (a.p - o) / h, (np.hypot(aussen, a.L / 2) + 2) / h
        ecke = np.clip(np.floor(mitte - weit).astype(int), 0, np.array(g.shape) - 1)
        sl = tuple(slice(int(u), int(v)) for u, v in zip(ecke, np.clip(np.ceil(mitte + weit).astype(int) + 1, 1, g.shape)))
        k = np.indices([q.stop - q.start for q in sl]).reshape(3, -1).T + ecke
        s, t, z = a.koord(o + h * k)
        r = np.hypot(s, t)
        da = (r < aussen) & (r > a.R - 7) & (np.abs(z) < a.L / 2 + 1)
        k, s, t, z, r = k[da], s[da], t[da], z[da], r[da]
        X = a.p + (aussen / r * s)[:, None] * a.s + (aussen / r * t)[:, None] * a.t + z[:, None] * a.a
        v = ndimage.map_coordinates(g, ((X - o) / h).T, order=1, mode="nearest") - np.maximum(a.R - 1 - r, 0)
        g = g.copy()
        k = tuple(k.T)
        g[k] = np.maximum(g[k], v)
    return g


def uebergaenge(auf, z, runden=3, spiel=1.12):
    """Dickensprünge abflachen, die Schlichten und letzter Schliff im Guss übrig gelassen haben. Es kommt nur Material dazu, im Bauraum und so,
    dass die Form noch aushebt. spiel: Vorhalt, denn die Freiformfläche rückt an den Kanten des Bauraums noch ein Zehntel nach innen. z: (g, loch, bau, o, h). Rückgabe: Feld."""
    g, _, bau, o, h = z
    V, o, h = auf.verfahren, np.asarray(o, float), float(h)
    if not V.v.get("guss"):
        return kern.abstand(flanken(auf, g, o, h), h) if any(a.fenster for a in auf.anschluesse) else g
    stirn, zp = sperrraum(auf, nd.Gitter(o, h, g.shape)), None
    frei = bau if stirn is None else np.maximum(bau, stirn)
    for _ in range(runden):
        roh = V.abgeflacht(auf, g, o, h, spiel)
        if np.abs(roh - g)[np.abs(g) < 2].max(initial=0) < 0.05:
            break
        neu = np.maximum(roh, np.minimum(g, frei)).astype(np.float32)
        if V.zwang == "zug":
            zp = V.teilung(g, h) if zp is None else zp
            neu = np.minimum(V.formen(kern.abstand(neu, h), h, frei, None, zp), g)
        g = kern.abstand(neu, h)
    return kern.abstand(flanken(auf, g, o, h), h) if any(a.fenster for a in auf.anschluesse) else g


def nachlegen(g, bau, o, h, X, vm, grenze, ziel=0.92, weite=5.0, hoechstens=0.5, steil=4.0, weich=0.6, fern=0.97, umkreis=12.0):
    """Wenige Prozent zu viel am CAD-Körper: genau dort Zehntel auftragen, im Bauraum, alles andere bleibt unberührt. Je weiter eine Stelle
    über ziel * grenze liegt, desto mehr. X, vm: Knoten und ihre Vergleichsspannung. weich: Auslauf der Zugabe als Vielfaches von weite.
    fern: weiter als umkreis von jeder Stelle über der Grenze gilt dieses Ziel. Bei einem gut ausgelasteten Teil liegt fast alles über 92 %,
    und wegen einer einzelnen Spitze würde sonst das ganze Teil dicker."""
    zu, ab = vm > grenze, np.full(len(vm), max(ziel, fern) * grenze)
    if zu.any():
        ab[cKDTree(X[zu]).query(X, distance_upper_bound=umkreis, workers=-1)[0] <= umkreis] = ziel * grenze
    heiss = vm > ab
    if not heiss.any():
        return g
    mm = np.clip(steil * (vm[heiss] / ab[heiss] - 1), 0, hoechstens)
    # Am Lochrand liegt die nächste Fläche, die wachsen darf, oft erst hinter dem Ring. Dort muss der Auftrag weiter greifen
    platz = nd.maximum_filter(((np.abs(g) < h) & (bau < g - 0.3)).astype(np.float32), 2 * int(np.ceil(weite / h)) + 1)
    k = np.clip(np.rint((X[heiss] - o) / h).astype(int), 0, np.array(g.shape) - 1)
    nah, beule = platz[tuple(k.T)] > 0, np.zeros(g.shape, np.float32)
    for wahl, r in ((nah, weite), (~nah, 2.5 * weite)):
        if wahl.any():
            b = nd.maximum_filter(_aufs_gitter(g.shape, o, h, X[heiss][wahl], mm[wahl], True), 2 * int(np.ceil(r / h)) + 1)
            beule = np.maximum(beule, nd.gaussian_filter(b, weich * weite / h))
    return kern.abstand(np.minimum(g, np.maximum(g - beule, bau)).astype(np.float32), h)


def schlichten(auf, z, grenze, netz, sitze, knick=0.0, dicke=None, rest=1.0, runden=9, melde=print, merken=None, staerken=((10.0, 9.0), (10.0, 4.0)), mehr=1.03):
    """Huggel, Riefen und ausgefranste Ränder zum Schluss aus der ganzen Fläche nehmen. Das Umlagern legt Runde für Runde Zehntel auf, und davon
    bleibt eine unruhige Haut. Das Glätten kostet örtlich Festigkeit: Wo danach etwas über der Grenze liegt, kommt Material in langen, weichen
    Übergängen dazu statt als Pickel, bis wieder alles hält. staerken: (Stärke, größter Radius in mm) für straken(), die erste, die hält und
    höchstens mehr-mal so schwer ist, zählt. rest wie beim Umlagern. Rückgabe: (g, geschlichtet)."""
    g0, _, bau, o, h = z
    from .lastweg import wandstark
    h, o, V = float(h), np.asarray(o, float), auf.verfahren
    if V.v.get("taschen"):                                      # gefräste Wände sind eben, räumlich geglättet reißen Böden und Stufen auf
        return g0, False
    loch, raum, r = bohrungen(auf, g0.shape, o, h), nd.Gitter(o, h, g0.shape), float(np.clip(V.dicke(dicke or 1.6), 1.6, 3.0))
    fest, frei, stirn = weich_max(auf.formfelder(raum)[0], bau, 1.0).astype(np.float32), np.maximum(bau + 0.2, -1e3), sperrraum(auf, raum)
    if stirn is not None:
        frei, fest = np.maximum(frei, stirn), np.maximum(fest, stirn)
    voxel, zp = augen(auf, g0.shape, o, h, bau, loch), V.teilung(g0, h)
    lose, zahl = len(lose_augen(auf, g0, o, h, bau, voxel)[0]), flaeche.euler(flaeche.dreiecke(g0, o, h)[1])
    rand = np.clip((fest - 1) / 4, 0, 1).astype(np.float32)     # Ringe und Auflagen bleiben, wie sie sind
    masse = lambda g: float((np.maximum(g, -loch) < 0).sum()) * h**3 * auf.werkstoff["rho"]  # noqa: E731

    def sauber(g, zellen=0, erst=False):
        """Was die Fertigung verlangt. Dünne Stränge verlieren beim Glätten ein paar Prozent, bis zur Zahl zellen kommt es gleichmäßig zurück."""
        if erst:
            g = V.abgeflacht(auf, g, o, h)
        if V.stab > 1 and erst:                                 # auch der dünnste Stab behält sein Maß, 3 % Vorhalt für das Glätten danach
            g = wandstark(g, h, V.dicke(dicke or 1.6), V.stab / 1.01)
        g = np.minimum(np.maximum(g, frei), fest).astype(np.float32)
        zellen = max(zellen, ((g < 0) & (loch > 0)).sum())
        if not V.frei:
            g = V.formen(g, h, frei, fest, zp)
        if V.zwang == "zug":                                    # Entformt wird Spalte für Spalte, das hinterlässt feine Riefen quer zur Wand
            g = rand * haut.straken(g, o, h, 6.0, 9.0, runden=1, bis=2.5) + (1 - rand) * g
            g = np.minimum(np.maximum(g, frei), fest).astype(np.float32)
        if V.stab > 1:
            zu = np.where(np.abs(g) < 3, g - wandstark(g, h, V.dicke(dicke or 1.6), V.stab / 1.04), 0).astype(np.float32)
            g = np.maximum(g - 1.3 * (1 - rand) * nd.gaussian_filter(nd.maximum_filter(np.maximum(zu, 0), 3), 2.0 / h), frei)    # weich verlaufend, hart aufgesetzt gäbe es Falten
        g = kern.abstand(_groesstes(flanken(auf, g, o, h)), h)
        return kern.abstand(auf_gewicht(g, np.where(rand > 0.5, frei, g), loch, zellen), h)
    for staerke, bis in staerken:
        g = haut.dickentreu(haut.straken(g0, o, h, staerke, 15.0 if bis > 4 else 9.0, bis=bis), g0, h)
        g = np.minimum(g, haut.mindestdicke(g, h, V.dicke(dicke or 1.6)))
        g = sauber(rand * g + (1 - rand) * g0, ((g0 < 0) & (loch > 0)).sum(), True)
        if len(lose_augen(auf, g, o, h, bau, voxel)[0]) > lose or flaeche.euler(flaeche.dreiecke(g, o, h)[1]) != zahl:
            melde(f"Schlichten mit Radius bis {bis:g} mm verändert die Stränge und bleibt aus")
            continue
        alt = np.zeros(g.shape, np.float32)
        for i in range(runden):
            e = spannungen(auf, g, loch, o, h, netz, sitze, knick=1.02 * knick)
            smax = float(e.s.max())
            haelt = (smax <= grenze or smax <= rest * grenze and (e.s > grenze).sum() < 30) and (not knick or e.knick >= 1.02 * knick) and (not auf.weg or auf.weg.vorhalt * e.weg <= auf.weg.max)
            melde(f"Schlichten {i + 1}: {masse(g):.3f} kg statt {masse(g0):.3f} kg, Spitze {smax:.0f} von {grenze:.0f} MPa, {int((e.s > grenze).sum())} Knoten darüber")
            if merken:
                merken(g)
            if haelt or masse(g) > mehr * masse(g0):
                break
            if i >= 2 and smax > grenze:                        # Hilft Auftragen nicht, ist beim Glätten eine Kerbe entstanden: dort bleibt die alte Fläche, die hielt ja
                w = _aufs_gitter(g.shape, o, h, e.X[e.s > grenze], np.ones((e.s > grenze).sum(), np.float32), True)
                alt = np.maximum(alt, nd.gaussian_filter(nd.maximum_filter(w, 2 * int(np.ceil(8.0 / h)) + 1), 3.0 / h))
                g = kern.abstand((alt * g0 + (1 - alt) * g).astype(np.float32), h)
            g = nachlegen(g, frei, o, h, e.X, e.s, grenze, ziel=0.96 - 0.01 * i, weite=2.5 * r + 1, hoechstens=0.25 * r, steil=r, weich=0.75, fern=0.98)
            g = sauber(g - 0.1 if smax <= grenze else g)        # nur Knicken oder Verschiebung fehlen: überall etwas dicker
        if haelt and masse(g) <= mehr * masse(g0):
            return g, True
    return g0, False


def feinlegen(auf, z, grenze, netze, sitz=None, runden=8, melde=print, merken=None):
    """Letzter Schliff vor dem CAD-Körper: Die Form wird auf allen Prüfnetzen gerechnet, jeder Knoten zählt, auch einzelne und die an der
    Lochkante. Wo eines der Netze zu viel zeigt, kommen Zehntel dazu. Rückgabe: (g, größte Spannung über alle Netze)."""
    g, _, bau, o, h = z
    h, o = float(h), np.asarray(o, float)
    loch, beste = bohrungen(auf, g.shape, o, h), None
    for i in range(runden):
        X, s = [], []
        for j, netz in enumerate(netze):
            if j == len(netze) - 1 and X:                       # das feinste Netz wie bei der Netzkontrolle: nicht mehr, als in den Speicher passt
                netz = max(netz, netze[-2] * (len(X[-1]) / 3e5)**0.45)
            e = spannungen(auf, g, loch, o, h, netz, ((sitz, 1.0),), roh=True)
            X.append(e.X)
            s.append(e.s)
        spitzen = [float(q.max()) for q in s]
        j = int(np.argmax(spitzen))
        if beste is None or max(spitzen) < beste[1]:
            beste = g, max(spitzen)
        melde(f"Feinprüfung {i + 1}: {e.masse:.3f} kg, Spitzen {' / '.join(f'{q:.0f}' for q in spitzen)} von {grenze:.0f} MPa auf {len(netze)} Netzen, größte bei {np.round(X[j][s[j].argmax()]).astype(int).tolist()}")
        if merken:
            merken(g)
        if max(spitzen) <= grenze or i == runden - 1:
            break
        g = nachlegen(g, bau, o, h, np.vstack(X), np.concatenate(s), grenze, ziel=0.95 - 0.01 * i, fern=0.0)     # überall und jede Runde etwas früher ansetzen, Einzelspitzen wandern von Netz zu Netz
    return beste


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
