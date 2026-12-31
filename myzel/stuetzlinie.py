# Urheber: Tristan Glas, © 2026
"""Streben auf ihre Stützlinie schieben.

Läuft die Kraft einer Strebe neben deren Achse, wird die Strebe gebogen: Eine Seite steht an der Grenze, die Mitte und die andere Seite tun
fast nichts. Umlagern kann das kaum heilen, denn es verschiebt Zehntel an der Oberfläche. Hier wandert die Achse als Ganzes.

Aus den Spannungen folgen für jeden Querschnitt die Kraft F und das Moment M um seinen Schwerpunkt. Verschiebt man die Achse um u, bleibt
M + F x u übrig. Gesucht ist das u, das die Biegearbeit |M + F x u|² / I über alle Lastfälle am kleinsten macht, gemittelt über die Nachbarschaft,
damit an den Knoten alle Streben gemeinsam wandern. Wo kaum Kraft fließt, bleibt die Achse stehen. Nach jedem Schritt wird neu gerechnet, denn
mit der Form ändert sich auch, welchen Weg die Kraft nimmt."""
from types import SimpleNamespace

import numpy as np
from scipy import ndimage
from scipy.spatial import cKDTree

from . import direkt, flaeche, haut, kern, nachweis, umlage
from .kern import nd

BREIT = 5.0                                                     # so weit reicht die Mittelung der Wünsche längs und über Knoten hinweg, mm
_L = 0.13819660 + 0.44721360 * np.eye(4)                        # Gaußpunkte des Tetraeders in Eckenkoordinaten
_N = np.c_[_L * (2 * _L - 1), np.stack([4 * _L[:, a] * _L[:, b] for a, b in ((0, 1), (1, 2), (2, 0), (0, 3), (1, 3), (2, 3))], 1)]


def rechne(auf, g, loch, o, h, netz):
    """FE-Rechnung an der Form g. arbeit: Formänderungsarbeit über alle Lastfälle mal Volumen, das Maß für den
    Umweg, den die Kräfte nehmen. Mit dem Volumen vergleicht es auch Formen, die ein wenig schwerer geworden sind."""
    f = flaeche.bohrfeld(auf.verfahren.boden(g, h), h)
    f = np.maximum(f, -umlage.fasen(auf, f, loch, o, h))
    X, T, satz, vol, _ = nachweis.volumennetz((f, o, h), netz, auf, melde=lambda *_: None)
    if any(a.typ != "frei" and not len(satz[a.name]) for a in auf.anschluesse):
        return None
    S, E, nu, arbeit = [], auf.werkstoff["E"], auf.werkstoff["nu"], 0.0
    for s, *_ in direkt.loese(X, T, satz, auf, auf.nachweise):
        s = np.asarray(s, float)
        w = (1 + nu) * ((s[:, :3]**2).sum(1) + 2 * (s[:, 3:]**2).sum(1)) - nu * s[:, :3].sum(1)**2
        arbeit += float((w[T].mean(1) * vol).sum() / (2 * E))
        S.append(s)
    return SimpleNamespace(X=X, T=T, vol=vol, S=S, arbeit=arbeit * float(vol.sum()))


def achsen(g, h, duenn):
    """Punkte auf den Achsen aller Streben mit halber Dicke bis duenn: (Ort ab Gitterursprung, Richtung, Nummer der Strebe, halbe Dicke)."""
    aus = []
    for j, Q in enumerate(haut.mittellinien(g < 0, h, 8.0)):
        P, halb = Q * float(h), float(np.median(-g[tuple(Q.T)]))
        if halb > duenn or len(P) < 4:
            continue
        s = np.r_[0, np.cumsum(np.linalg.norm(np.diff(P, axis=0), axis=1))]
        w = np.exp(-0.5 * ((s[:, None] - s[None]) / 2.0)**2)
        P = (w / w.sum(1, keepdims=True)) @ P                   # das Skelett springt von Zelle zu Zelle
        t = np.gradient(P, axis=0)
        aus.append((P, t / np.maximum(np.linalg.norm(t, axis=1, keepdims=True), 1e-9), np.full(len(P), j), np.full(len(P), halb)))
    return [np.concatenate(q) for q in zip(*aus)] if aus else None


def schnittkraefte(e, o, P, t, nr, r):
    """Je Achspunkt die Gleichung A u = b für die beste Verschiebung u der Achse, dazu der Anteil Biegung an Biegung plus Zug."""
    x = np.einsum("ka,eax->ekx", _L, e.X[e.T[:, :4]] - o).reshape(-1, 3)
    v, S = np.repeat(e.vol / 4, 4), [np.einsum("ka,eax->ekx", _N, s[e.T]).reshape(-1, 6) for s in e.S]
    d, i = cKDTree(P).query(x, workers=-1)
    ok = d < 1.7 * r[i] + 1
    x, v, S, zu = x[ok], v[ok], [s[ok] for s in S], nr[i[ok]]   # jeder Punkt gehört nur zur nächsten Strebe
    A, b, biegung = np.zeros((len(P), 3, 3)), np.zeros((len(P), 3)), np.zeros(len(P))
    for n, k in enumerate(cKDTree(x).query_ball_point(P, 1.7 * r + 4, workers=-1)):
        k = np.asarray(k, int)
        k = k[zu[k] == nr[n]]
        if len(k) < 8:
            continue
        z, q = t[n], x[k] - P[n]
        w = v[k] * np.exp(-0.5 * (q @ z / 2.0)**2) / (2.0 * np.sqrt(2 * np.pi))     # weiche Scheibe von 2 mm, die Summe ist die Querschnittsfläche
        flaeche_ = w.sum()
        q = q - w @ q / flaeche_
        q -= np.outer(q @ z, z)
        traeg = max(float(w @ (q**2).sum(1)) / 2, 1e-6)
        for s in S:
            s = s[k]
            zug = (w[:, None] * s[:, :3]).sum(0) @ z**2 + 2 * float(w @ (s[:, 3] * z[0] * z[1] + s[:, 4] * z[1] * z[2] + s[:, 5] * z[0] * z[2]))
            normal = s[:, :3] @ z**2 + 2 * (s[:, 3] * z[0] * z[1] + s[:, 4] * z[1] * z[2] + s[:, 5] * z[0] * z[2])
            F, M = zug * z, np.cross(q, normal[:, None] * z * w[:, None]).sum(0)
            A[n] += (F @ F * np.eye(3) - np.outer(F, F)) / traeg
            b[n] += np.cross(F, M) / traeg
            a_, b_ = abs(zug) / flaeche_, np.linalg.norm(M) * r[n] / traeg
            biegung[n] = max(biegung[n], b_ / max(a_ + b_, 1e-9))
    return A, b, biegung


def verschiebe(g, h, fest, P, U, duenn):
    """Jeder Querschnitt fährt als Ganzes mit seiner Achse mit. Rückgabe: Feld nach der Bewegung."""
    baum, groesster = cKDTree(P), float(np.linalg.norm(U, axis=1).max())
    band = np.argwhere(g < groesster + 4 * h)
    x = band * float(h)
    weg = np.zeros_like(x)
    for _ in range(3):                                          # gesucht ist, woher der Punkt kommt, nicht wohin er geht
        d, i = baum.query(x - weg, k=min(8, len(P)), workers=-1)
        w = np.exp(-0.5 * ((d - d[:, :1]) / 2.0)**2)
        weg = (w[..., None] * U[i]).sum(1) / w.sum(1)[:, None] * np.clip((3 * duenn - d[:, :1]) / duenn, 0, 1)
    weg *= np.clip((fest[tuple(band.T)] - 1) / 10, 0, 1)[:, None]
    neu = g.copy()
    neu[tuple(band.T)] = ndimage.map_coordinates(g, ((x - weg) / h).T, order=1, mode="nearest")
    return kern.abstand(neu.astype(np.float32), h)


def ausrichten(auf, z, netz, runden=8, melde=print, merken=None, mass=0.5, hoechstens=1.0, duenn=6.5, dicke=1.6, hals=1.4):
    """z: (g, loch, bau, o, h). Streben schrittweise auf ihre Stützlinie schieben, die Masse bleibt. Rückgabe: (g, Verlauf der Formänderungsarbeit).

    Es gewinnt die Form mit der kleinsten Arbeit. Bringt ein Schritt weniger als 1,5 %, ist Schluss. Gefräste Taschen bleiben, wie sie sind.
    hals: wie beim Umlagern, kein Auge darf an einem dünneren hängen als vorher."""
    g, loch, bau, o, h = z
    V, o, h = auf.verfahren, np.asarray(o, float), float(h)
    if V.v.get("taschen"):
        return g, []
    raum = nd.Gitter(o, h, g.shape)
    loch, fest, frei = umlage.bohrungen(auf, g.shape, o, h), auf.formfelder(raum)[0].astype(np.float32), np.maximum(bau, -1e3).astype(np.float32)
    stirn = umlage.sperrraum(auf, raum)
    if stirn is not None:
        frei = np.maximum(frei, stirn)
    fest = np.maximum(fest, frei)
    voxel, zellen = umlage.augen(auf, g.shape, o, h, bau, loch), ((g < 0) & (loch > 0)).sum()
    # Zwei Grenzen: Wer schon an einem schmalen Hals hängt, darf ihn nicht noch weiter verlieren
    haelse = lambda g: [len(umlage.lose_augen(auf, g, o, h, bau, voxel, q * hals)[0]) for q in (1.0, 0.85)]  # noqa: E731
    lose, zp = haelse(g), V.teilung(g, h)
    bei = lambda f, x: ndimage.map_coordinates(f, (x / h).T, order=1, mode="nearest")  # noqa: E731
    g = kern.abstand(np.asarray(g, np.float32), h)
    beste, verlauf = (np.inf, g), []
    for i in range(runden + 1):
        try:
            e = rechne(auf, g, loch, o, h, netz)
        except RuntimeError:
            e = None
        if e is None:                                           # vernetzt nicht oder hängt nicht mehr zusammen: die letzte gute Form gilt
            break
        verlauf.append(e.arbeit)
        gewinn = 1 - e.arbeit / beste[0]
        if e.arbeit < beste[0]:
            beste = e.arbeit, g
        if merken:
            merken(g)
        a = achsen(g, h, duenn) if i < runden and gewinn > 0.015 else None
        if a is None:
            break
        P, t, nr, r = a
        A, b, biegung = schnittkraefte(e, o, P, t, nr, r)
        melde(f"Stützlinie {i + 1}: Verformung {100 * e.arbeit / verlauf[0]:.0f} % vom Anfang, Biegung macht {100 * np.median(biegung):.0f} % der Spannung in den Streben aus")
        halt = 0.15 * np.median(np.trace(A, axis1=1, axis2=2)) + 1e-9
        U = np.zeros_like(P)
        for n, k in enumerate(cKDTree(P).query_ball_point(P, 3 * BREIT, workers=-1)):
            w = np.exp(-0.5 * ((P[k] - P[n])**2).sum(1) / BREIT**2)
            U[n] = np.linalg.solve(np.tensordot(w, A[k], 1) / w.sum() + halt * np.eye(3), w @ b[k] / w.sum())
        U *= mass
        U *= np.minimum(1, hoechstens / np.maximum(np.linalg.norm(U, axis=1, keepdims=True), 1e-9))
        jetzt, dann = bei(frei, P) + r + 0.3, bei(frei, P + U) + r + 0.3                    # die Strebe bleibt mit ihrer ganzen Dicke im Bauraum
        U *= np.where((dann > 0) & (dann > jetzt), np.clip(-jetzt / np.maximum(dann - jetzt, 1e-6), 0, 1), 1)[:, None]
        U *= np.clip((bei(fest, P) - 1) / 10, 0, 1)[:, None]
        for teil, stark in ((1.0, 1.0), (1.0, 1.45), (0.5, 1.45)):      # löst sich ein Auge, erst die dünnsten Streben stärken, dann den Schritt halbieren
            neu = np.minimum(np.maximum(verschiebe(g, h, fest, P, teil * U, duenn), frei), fest).astype(np.float32)
            neu = np.maximum(haut.mindestdicke(kern.abstand(neu, h), h, stark * V.dicke(dicke)), frei)
            neu = np.minimum(neu, fest)                         # Pflichtmaterial überlebt auch das Entfernen haarfeiner Reste
            if not V.frei:
                neu = V.formen(neu, h, frei, fest, zp)
            neu = kern.abstand(umlage._groesstes(neu), h)
            neu = kern.abstand(umlage.auf_gewicht(neu, frei, loch, zellen), h)
            if all(a <= b for a, b in zip(haelse(neu), lose)):
                break
        else:
            break
        g = neu
    if verlauf:
        melde(f"Stützlinie: Verformung bei gleicher Masse {100 * (1 - beste[0] / verlauf[0]):.0f} % kleiner")
    return beste[1], verlauf
