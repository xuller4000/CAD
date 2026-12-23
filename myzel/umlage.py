"""Letzte Runde: Material umlagern, bis jeder Knoten unter der Grenze liegt, auch am Bohrungsrand.

Gerechnet wird auf dem Tetraedernetz der Form (nicht auf Voxeln), mit mehreren Lagersteifigkeiten zugleich. Eine adjungierte Rechnung
sagt für jede Stelle der Oberfläche, wie stark ein Kubikmillimeter dort die Spannungsspitze senkt. Material wandert von Stellen mit
kleiner Wirkung zu Stellen mit großer; wo Material Biegung anzieht und die Spitze hebt, verschwindet es. Die leichteste Form, die
hält, gewinnt."""
import time
from types import SimpleNamespace

import numpy as np

from . import direkt, flaeche, haut, kern, nachweis
from .aufgabe import weich_max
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
    rate=0.007,         # höchstens dieser Massenanteil geht je Runde netto weg
    senken=0.015,       # höchstens so viel Spannungsabnahme (relativ) je Runde ansetzen
    glatt=1.0,          # Glättung je Runde in mm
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


def spannungen(auf, g, loch, o, h, netz, sitze, grenze=None, p=24.0, melde=lambda *_: None):
    """Netz, Masse, gewichtete Hüllspannung s je Knoten, je Sitz (größte Spannung, Verschiebung). Mit grenze dazu das Gefälle G."""
    f = np.maximum(flaeche.bohrfeld(g, h), -loch)
    X, T, satz, vol, _ = nachweis.volumennetz((f, o, h), netz, auf, melde=melde)
    alt, s, liste, faelle, y, zuletzt = [a.sitz for a in auf.anschluesse], np.zeros(len(X)), [], [], None, None
    try:
        for faktor, gewicht in sitze:
            zaehlt = np.ones(len(X), bool)
            for a, q in zip(auf.anschluesse, alt):
                k = faktor.get(a.name, 1.0) if isinstance(faktor, dict) else faktor
                a.sitz = q * k if q and k else None
                r, zz = a.radial(X)                             # die Lochkante selbst löst erst der CAD-Nachweis auf
                zaehlt &= np.hypot(np.abs(r - a.R), np.maximum(np.abs(zz) - a.L / 2, 0)) >= (h if a.sitz else 3)
            gew = zaehlt[T].all(1).astype(float)
            v, umax = np.zeros(len(X)), 0.0
            for last in auf.nachweise:
                if y is None or last["an"] != zuletzt["an"] or not np.allclose(last["p"], zuletzt["p"]):
                    if y:
                        y.zu()
                    y, zuletzt = direkt.System(X, T, satz, auf, last["an"], last["p"]), last
                u, uq = y.verschiebung(last)
                w = mises(y.spannung(u)) * zaehlt
                v, umax = np.maximum(v, w), max(umax, float(np.linalg.norm(uq)))
                if grenze:
                    J, G = y.spitzengefaelle(u, grenze / gewicht, gew, p)
                    # Fälle nach ihrer Spitze gewichten: was weit unter der Grenze bleibt, redet kaum mit
                    faelle.append((float(w.max()) * gewicht, G))
            y.zu()
            y = None
            liste.append((float(v.max()), umax))
            s = np.maximum(s, v * gewicht)
    finally:
        for a, q in zip(auf.anschluesse, alt):
            a.sitz = q
    G = None
    if faelle:
        w = np.array([(q[0] / max(f[0] for f in faelle))**20 for q in faelle])
        G = sum(a * q[1] for a, q in zip(w / w.sum(), faelle))
    return SimpleNamespace(X=X, T=T, satz=satz, masse=float(vol.sum() * auf.werkstoff["rho"]), s=s, sitze=liste, G=G)


def duenne_waende(g, h, r):
    """Umgebung aller Stellen, in die keine Kugel mit Radius r passt. Gezählt wird erst ab 0,6 h Tiefe: gekrümmte Oberflächen
    verlieren beim Öffnen auf dem Gitter immer ein paar Zehntel, ohne dünn zu sein."""
    kern_weg = (g < -0.6 * h) & (haut.oeffnen(g, h, r) > 0)
    return kern.abstand(np.where(kern_weg, -0.5 * h, 0.5 * h).astype(np.float32), h) < r + h if kern_weg.any() else kern_weg


def umlagern(auf, z, grenze, melde=print, merken=None, **kw):
    """z: (g, loch, bau, o, h) wie aus endform(). Rückgabe: (g der leichtesten haltenden Form, Verlauf, gehalten)."""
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

    def sauber(g):
        return kern.abstand(_groesstes(np.minimum(np.maximum(g, frei), fest).astype(np.float32)), h)
    t0, verlauf, beste, versuch = time.time(), [], None, 1.0
    g = sauber(g)
    for i in range(P["runden"]):
        e = spannungen(auf, g, loch, o, h, P["netz"], P["sitze"], grenze, P["p"])
        smax, ort = float(e.s.max()), e.X[e.s.argmax()]
        haelt = smax <= grenze
        verlauf.append(dict(runde=i, masse=e.masse, max=smax, u=e.sitze[0][1], ueber=int((e.s > grenze).sum()), sitze=e.sitze))
        melde(f"Umlagern {i + 1}/{P['runden']}: {e.masse:.3f} kg, Spitze {smax:.0f} von {grenze:.0f} MPa bei {np.round(ort).astype(int).tolist()}, "
              f"{verlauf[-1]['ueber']} Knoten darüber ({time.time() - t0:.0f} s)")
        if merken:
            merken(i, g, e)
        wert = (haelt, -e.masse if haelt else -smax)
        if beste is None or wert > beste[0]:
            beste = wert, g.copy(), i
        if i == P["runden"] - 1:
            break
        ruhe = max(0.35, 1 - i / P["runden"]) * P["schritt"]    # gegen Ende kleinere Schritte
        A = _randflaeche(e.X, e.T)
        fl = nd.gaussian_filter(_aufs_gitter(g.shape, o, h, e.X, A), P["weite"] / h)
        G = nd.gaussian_filter(_aufs_gitter(g.shape, o, h, e.X, A * e.G), P["weite"] / h) / np.maximum(fl, 1e-6)
        nah = (np.abs(g) < 8) & (fl > 1e-5)
        Gn = G[nah]
        haut_ = np.abs(g[nah]) < 0.5 * h                        # Voxel auf der Oberfläche, je h² Fläche
        kann_zu, kann_weg = frei[nah] < g[nah] - 0.3, fest[nah] > g[nah] + 0.3
        if P["dicke"]:
            kann_weg &= ~duenne_waende(g, h, P["dicke"])[nah]
        fehlt = float(np.log(smax / (P["ziel"] * grenze)))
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
        plus, minus = (v * haut_)[v > 0].sum() * h * h, -(v * haut_)[v < 0].sum() * h * h
        grenzrate = P["rate"] * (g < 0).sum() * h**3
        if minus - plus > grenzrate:                            # sonst springen die Lastwege, und die Ableitung stimmt nicht mehr
            v = np.where(v < 0, v * (grenzrate + plus) / minus, v)
        verlauf[-1].update(zu=plus * auf.werkstoff["rho"], weg=float(-(v * haut_)[v < 0].sum() * h * h * auf.werkstoff["rho"]), schwelle=float(np.exp(a)),
                           kalt=float((haut_ & (Gn < np.exp(a))).sum() / haut_.sum()), gesperrt=float((haut_ & (Gn < np.exp(a)) & ~kann_weg).sum() / haut_.sum()))
        d[nah] = v
        d = nd.gaussian_filter(d, 1.5 / h)
        g = np.where(nah, g - d, g).astype(np.float32)
        if P["glatt"]:
            q = nd.gaussian_filter(np.clip(g, -12, 12).astype(np.float32), P["glatt"] / h)
            q = q + (q - nd.gaussian_filter(q, P["glatt"] / h))     # zweiter Durchgang gibt die Schrumpfung dünner Wände zurück
            g = np.where(np.abs(g) < 8, q, g)
        g = sauber(g)
    melde(f"Umlagern: Runde {beste[2] + 1} gewählt, {'hält überall' if beste[0][0] else 'Grenze nicht überall erreicht'}")
    return beste[1], verlauf, beste[0][0]


def _groesstes(f):
    from scipy.ndimage import label
    l, n = label(f < 0)
    if n < 2:
        return f
    c = np.bincount(l.ravel())
    c[0] = 0
    return np.where((l > 0) & (l != c.argmax()), 0.5, f).astype(np.float32)
