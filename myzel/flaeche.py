# Urheber: Tristan Glas, © 2026
"""Vom Abstandsfeld zur Freiformfläche: Quadnetz -> Catmull-Clark -> bikubische Bézier-Patches -> STEP.

Alle Patches teilen sich ihre Randkurven exakt; an den Ecken liegen die Tangenten in einer Ebene.
Die Bohrungen werden zum Schluss mit echten Zylindern geschnitten.
"""
from pathlib import Path

import numpy as np
from scipy.sparse import coo_matrix

from .aufgabe import FREI
from .kern import nd, netz
from .kern.netz import selbstschnitte


class Feld:
    """Kubisch interpoliertes Abstandsfeld mit Gradient."""

    def __init__(self, f, o, h):
        self.f, self.o, self.h = np.asarray(f, np.float32), np.asarray(o, float), float(h)
        self.k = nd.spline_filter(np.clip(f, -8 * h, 8 * h))

    def __call__(self, X):
        return nd.lies(self.k, X, self.o, self.h, 3)

    def grad(self, X):
        e = 0.35 * self.h
        return np.stack([(self(X + e * d) - self(X - e * d)) / (2 * e) for d in np.eye(3)], -1)

    def projiziere(self, X, n=4):
        X = X.copy()
        for _ in range(n):
            g = self.grad(X)
            X -= np.clip(self(X), -self.h, self.h)[:, None] * g / np.maximum((g * g).sum(1), 0.2)[:, None]
        return X


def bohrfeld(g, h):
    """Bohrungen bleiben gefüllt: Der Zylinder schneidet eine ebene Stirnfläche, die Lochkante wird ein echter Kreis.
    Dazu Voxelrauschen herausfiltern; der zweite Durchgang gibt die Schrumpfung zurück."""
    s = 1.1 / h
    a = nd.gaussian_filter(np.asarray(g, np.float32), s, truncate=3)
    return a + 0.9 * (a - nd.gaussian_filter(a, s, truncate=3))


def dreiecke(f, o, h, groesste=True, ausweichen=True):
    from skimage.measure import marching_cubes
    # Flächen genau auf Gitterpunkten geben Dreiecke ohne Fläche, und an scharfen Kanten verknotet sich das neue Netz daran.
    # Fast-Null weicht deshalb um 2 % der Gitterweite aus; das Neuvernetzen zieht die Punkte wieder auf die wahre Fläche
    f = np.asarray(f, np.float32)
    if ausweichen:
        f = np.where(np.abs(f) < 0.02 * h, np.where(f < 0, -0.02 * h, 0.02 * h), f).astype(np.float32)
    V, F = marching_cubes(np.pad(f, 1, constant_values=5 * h), 0.0)[:2]
    F = F[:, ::-1] if _volumen(V, F) < 0 else F
    if groesste:
        from scipy.sparse.csgraph import connected_components
        l = connected_components(coo_matrix((np.ones(len(F) * 2), (np.r_[F[:, 0], F[:, 1]], np.r_[F[:, 1], F[:, 2]])), shape=(len(V),) * 2), False)[1]
        z = np.bincount(l)
        # abgeschlossene Hohlräume und Krümel weg, nur die Außenhaut bleibt
        F = F[l[F[:, 0]] == np.argmax(z)]
        b = np.zeros(len(V), int)
        b[F.ravel()] = 1
        n = np.cumsum(b) - 1
        V, F = V[b > 0], n[F]
    return np.asarray(o) + (V - 1) * h, F


def _volumen(V, F):
    a, b, c = (V[F[:, i]] for i in range(3))
    return float((a * np.cross(b, c)).sum() / 6)


def euler(F):
    k = np.sort(np.concatenate([F[:, [i, (i + 1) % F.shape[1]]] for i in range(F.shape[1])]), 1)
    return len(np.unique(F)) - len(np.unique(k, axis=0)) + len(F)


def dreiecksnetz(V, F, kante, feld=None, melde=print):
    """Gleichmäßiges Dreiecksnetz mit Kantenlänge ~kante, an dünnen Strängen feiner. Topologie bleibt erhalten."""
    chi = euler(F)
    for faktor in (1, 0.9, 0.8, 0.7, 0.6):
        k = kante * faktor
        g = None if feld is None else (feld.f, feld.o, feld.h)
        v, f = netz.vernetze(V, F, 0.5 * k, 4, g)
        v, f = netz.vernetze(v, f, k, 6, g, eng=1.0, fein=0.4)  # enge Radien brauchen kürzere Patches
        if euler(f) == chi and geschlossen(f):
            return (feld.projiziere(v, 6) if feld is not None else v), f
        melde(f"Dreiecksnetz {k:.1f} mm verworfen (Euler {euler(f)} statt {chi})")
    raise ValueError("Dreiecksnetz: Topologie nicht zu halten")


def geschlossen(F):
    n = F.max() + 1
    k = np.concatenate([F[:, i] * n + F[:, (i + 1) % F.shape[1]] for i in range(F.shape[1])])
    r = np.concatenate([F[:, (i + 1) % F.shape[1]] * n + F[:, i] for i in range(F.shape[1])])
    return len(np.unique(k)) == len(k) and np.array_equal(np.sort(k), np.sort(r))


def quadnetz(v, f):
    """Dreiecke paarweise zu Vierecken fügen (beste zuerst), dann ein Catmull-Clark-Schritt: nur noch Vierecke."""
    n, m = len(v), len(f)
    ka = np.concatenate([f[:, [0, 1]], f[:, [1, 2]], f[:, [2, 0]]])
    geg = np.concatenate([f[:, 2], f[:, 0], f[:, 1]])
    fl = np.tile(np.arange(m), 3)
    s = np.sort(ka, 1) @ np.array([n, 1])
    o = np.argsort(s, kind="stable")
    i, j = o[0::2], o[1::2]
    a, b = ka[i].T
    c, d = geg[i], geg[j]                                       # Viereck a d b c
    ecken = v[np.stack([a, d, b, c], 1)]
    t = np.roll(ecken, -1, 1) - ecken
    t /= np.linalg.norm(t, axis=2, keepdims=True)
    cosw = np.abs((t * np.roll(t, -1, 1)).sum(2))
    N = np.cross(t, np.roll(t, -1, 1))
    eben = (N[:, 0] * N[:, 2]).sum(1)
    guete = np.maximum(1 - cosw.max(1), 0.01) + 0.3 * np.clip(eben, 0, 1)
    paar = np.full(m, -1)
    for q in np.argsort(-guete):
        x, y = fl[i[q]], fl[j[q]]
        if paar[x] < 0 and paar[y] < 0 and guete[q] > 0.25:
            paar[x], paar[y] = q, q
    # Übrig bleibt jedes achte Dreieck. Tauschen die Paare dazwischen reihum den Partner, finden zwei freie doch noch zusammen.
    # Schiefe Vierecke bleiben dabei außen vor, die Fläche träfe das Feld dort schlechter
    nach = [[] for _ in range(m)]
    for q in np.nonzero(guete > 0.45)[0].tolist():
        x, y = int(fl[i[q]]), int(fl[j[q]])
        nach[x].append((y, q))
        nach[y].append((x, q))
    for start in np.nonzero(paar < 0)[0].tolist():
        if paar[start] >= 0:
            continue
        her, reihe, ziel = {start: None}, [start], None
        while reihe and ziel is None and len(her) < 400:
            x = reihe.pop(0)
            for y, q in nach[x]:
                if paar[y] < 0 and y != start:
                    ziel = (x, q, y)
                    break
                if paar[y] < 0 or y in her:
                    continue
                p = paar[y]
                z = int(fl[i[p]] + fl[j[p]]) - y                # der jetzige Partner von y müsste sich einen neuen suchen
                if z not in her:
                    her[y], her[z] = (x, q), (x, q)
                    reihe.append(z)
        if ziel:
            x, q, y = ziel
            while True:
                paar[x] = paar[y] = q
                if her[x] is None:
                    break
                x, q = her[x]
                y = int(fl[i[q]] + fl[j[q]]) - x
    Q = np.unique(paar[paar >= 0])
    viereck = np.stack([a[Q], d[Q], b[Q], c[Q]], 1)
    dreieck = f[paar < 0]
    return _teilen(v, [viereck, dreieck])


def _teilen(v, gruppen):
    """Topologischer Catmull-Clark-Schritt für gemischte Netze."""
    n = len(v)
    k = np.concatenate([np.sort(g[:, [i, (i + 1) % g.shape[1]]], 1) for g in gruppen for i in range(g.shape[1])])
    s, inv = np.unique(k @ np.array([n, 1]), return_inverse=True)
    mitte = (v[s // n] + v[s % n]) / 2
    P, Q, ofs, z = [v, mitte], [], 0, n + len(s)
    for g in gruppen:
        m, e = g.shape
        kn = n + inv[ofs:ofs + m * e].reshape(e, m).T
        ofs += m * e
        c = z + np.arange(m)
        z += m
        P.append(v[g].mean(1))
        Q += [np.stack([g[:, i], kn[:, i], c, kn[:, i - 1]], 1) for i in range(e)]
    return np.concatenate(P), np.concatenate(Q)


class Haut:
    """Catmull-Clark-Fläche über einem geschlossenen Quadnetz, dargestellt durch bikubische Bézier-Patches."""

    def __init__(self, C, Q):
        self.C, self.Q = C, Q
        n, m = len(C), len(Q)
        self.val = np.bincount(Q.ravel(), minlength=n)
        i = Q.ravel()
        nb, dg = np.roll(Q, -1, 1).ravel(), np.roll(Q, -2, 1).ravel()
        vor = np.roll(Q, 1, 1).ravel()
        S = lambda c, w: coo_matrix((np.full(len(i), float(w)), (i, c)), shape=(n, n))
        N = self.val.astype(float)
        D = coo_matrix((1 / (N * (N + 5)), (range(n), range(n))), shape=(n, n))
        # Grenzpunkt: (n^2 v + 4 Summe Nachbarn + Summe Diagonale) / (n (n+5)); jeder Nachbar zählt über zwei Flächen
        self.L = (D @ (coo_matrix((N * N, (range(n), range(n))), shape=(n, n)) + S(nb, 2) + S(vor, 2) + S(dg, 1))).tocsr()
        self.U = coo_matrix((np.ones(2 * len(i)), (np.r_[i, i], np.r_[nb, vor])), shape=(n, n)).tocsr()

    def anpassen(self, feld, schritte=60):
        """Steuerpunkte so verschieben, dass die Grenzfläche auf der Nullfläche liegt."""
        for k in range(schritte):
            P = self.L @ self.C
            if k < schritte - 6:      # Netz gleichmäßig halten: nur tangential glätten
                g = feld.grad(P)
                g /= np.maximum(np.linalg.norm(g, axis=1), 1e-6)[:, None]
                d = (self.U @ P) / (2 * self.val)[:, None] - P
                d -= (d * g).sum(1)[:, None] * g
                self.C = self.C + 0.6 * d
                P = self.L @ self.C
            self.C = self.C + (feld.projiziere(P, 2) - P)
        return self

    def knick_je_patch(self, w):
        """Größter Knick (Grad) an den vier Kanten jedes Patches; w wie von glattziehen()."""
        Q, m, n = self.Q, len(self.Q), len(self.C)
        o1 = np.argsort((Q * n + np.roll(Q, -1, 1)).ravel())
        o2 = np.argsort((np.roll(Q, -1, 1) * n + Q).ravel())
        partner = np.empty(4 * m, int)
        partner[o1] = o2
        halb = np.nonzero(np.arange(4 * m) < partner)[0]
        k = np.zeros(m)
        np.maximum.at(k, halb // 4, w.max(1))
        np.maximum.at(k, partner[halb] // 4, w.max(1))
        return k

    def entspannen(self, schlecht, feld, schritte=12):
        """Steuerpunkte rund um schlechte Patches glätten, danach zurück auf die Fläche."""
        z = np.zeros(len(self.C))
        z[self.Q[schlecht].ravel()] = 1
        for _ in range(2):
            z = np.maximum(z, np.minimum(self.U @ z, 1) * 0.6)
        for i in range(schritte):
            d = (self.U @ self.C) / (2 * self.val)[:, None] - self.C
            self.C = self.C + 0.5 * z[:, None] * d
            P = self.L @ self.C
            self.C = self.C + (0.3 if i < schritte - 2 else 0.7) * z[:, None] * (feld.projiziere(P, 2) - P)

    def patches(self):
        """(m,4,4,3) Bézier-Steuerpunkte. Patch-Ecke [0,0]=Q0, [3,0]=Q1, [3,3]=Q2, [0,3]=Q3."""
        C, Q = self.C, self.Q
        m = len(Q)
        N = self.val.astype(float)
        P = self.L @ C
        v, e1, f, e2 = C[Q], C[np.roll(Q, -1, 1)], C[np.roll(Q, -2, 1)], C[np.roll(Q, 1, 1)]
        nn = N[Q][..., None]
        b = (nn * v + 2 * e1 + 2 * e2 + f) / (nn + 5)              # innere Punkte je Ecke
        # Randpunkt je gerichteter Kante (Ecke -> Nachbar): Mittel der beiden anliegenden inneren Punkte
        nx = np.roll(Q, -1, 1)
        n = len(C)
        s_vor = (Q * n + nx).ravel()                               # Kante Ecke->nächste (Fläche links)
        s_rueck = (Q * n + np.roll(Q, 1, 1)).ravel()               # Kante Ecke->vorige (Fläche rechts)
        ov, orr = np.argsort(s_vor), np.argsort(s_rueck)
        assert (s_vor[ov] == s_rueck[orr]).all()
        bb = b.reshape(-1, 3)
        E = np.empty_like(bb)
        E[ov] = (bb[ov] + bb[orr]) / 2
        # an unregelmäßigen Ecken Tangenten in eine Ebene legen (Ausgleichsebene durch den Grenzpunkt)
        ec = Q.ravel()
        T = E - P[ec]
        A = np.zeros((n, 3, 3))
        np.add.at(A, ec, T[:, :, None] * T[:, None, :])
        nor = np.linalg.eigh(A)[1][:, :, 0]
        T -= (T * nor[ec]).sum(1)[:, None] * nor[ec]
        E = P[ec] + T
        Er = np.empty_like(E)
        Er[orr] = E[ov]
        E, Er = E.reshape(m, 4, 3), Er.reshape(m, 4, 3)            # E: Ecke->nächste, Er: Ecke->vorige
        B = np.empty((m, 4, 4, 3))
        ecke = [(0, 0), (3, 0), (3, 3), (0, 3)]
        vor = [(1, 0), (0, 1), (-1, 0), (0, -1)]                   # Richtung zur nächsten Ecke
        for k in range(4):
            (i, j), (a, c), (a2, c2) = ecke[k], vor[k], vor[k - 1]
            B[:, i, j] = P[Q[:, k]]
            B[:, i + a, j + c] = E[:, k]
            B[:, i - a2, j - c2] = Er[:, k]
            B[:, i + a - a2, j + c - c2] = b[:, k]
        self.nor = nor
        return B


def bern(t):
    t = np.asarray(t, float)
    return np.stack([(1 - t)**3, 3 * t * (1 - t)**2, 3 * t * t * (1 - t), t**3], -1)


def dbern(t):
    t = np.asarray(t, float)
    return np.stack([-3 * (1 - t)**2, 3 * (1 - t)**2 - 6 * t * (1 - t), 6 * t * (1 - t) - 3 * t * t, 3 * t * t], -1)


def gruppen(Q):
    """Je Vieleck des Netzes vor dem Teilen seine Patches der Reihe nach: (Vierecke x 4, Dreiecke x 3). Patch i hat die Ecken Netzecke i,
    Kantenmitte i, Vielecksmitte, Kantenmitte i-1."""
    aus = {4: np.zeros((0, 4), int), 3: np.zeros((0, 3), int)}
    o = np.argsort(Q[:, 2], kind="stable")
    _, i, n = np.unique(Q[o, 2], return_index=True, return_counts=True)
    for k in aus:
        g = [o[i[n == k]]]
        alle = o[i[n == k][:, None] + np.arange(k)]
        for _ in range(k - 1):                                  # der nächste Patch beginnt an der Kantenmitte, an der dieser aufhört
            g.append(alle[np.arange(len(alle)), np.argmax(Q[alle, 3] == Q[g[-1], 1][:, None], 1)])
        aus[k] = np.stack(g, 1)
    return aus[4], aus[3]


def zusammen(B, V):
    """Die vier Patches je Viereck als ein Feld aus 7 x 7 Steuerpunkten."""
    G, a, b = np.empty((len(V), 7, 7, 3)), *np.mgrid[:4, :4]
    for k, (i, j) in enumerate(((a, b), (6 - b, a), (6 - a, 6 - b), (b, 6 - a))):
        G[:, i, j] = B[V[:, k]]
    return G


def nahtlos(B, V, D):
    """Steuerpunkte auf den inneren Nähten der Vierecke in die Mitte ihrer Nachbarn: Dann ist jedes Viereck eine einzige stetig
    differenzierbare Fläche. Die Kantenmitten der Dreiecke gehen mit, sonst klafft dort ein Spalt."""
    for g in (V, D):
        n = np.roll(g, -1, 1)
        m = (B[g, 2, 0] + B[n, 0, 2]) / 2
        B[g, 3, 0], B[n, 0, 3] = m, m
    G, a, b = zusammen(B, V), *np.mgrid[:4, :4]
    G[:, 3] = (G[:, 2] + G[:, 4]) / 2
    G[:, :, 3] = (G[:, :, 2] + G[:, :, 4]) / 2
    for k, (i, j) in enumerate(((a, b), (6 - b, a), (6 - a, 6 - b), (b, 6 - a))):
        B[V[:, k]] = G[:, i, j]


def glattziehen(B, Q, runden=60):
    """Innere Steuerpunkte so nachführen, dass benachbarte Patches entlang jeder Kante dieselbe Tangentialebene haben. Innerhalb der
    Vierecke gehen sie sogar stetig differenzierbar ineinander über, siehe koerper()."""
    V, D = gruppen(Q)
    n = Q.max() + 1
    m = len(Q)
    s1, s2 = (Q * n + np.roll(Q, -1, 1)).ravel(), (np.roll(Q, -1, 1) * n + Q).ravel()
    o1, o2 = np.argsort(s1), np.argsort(s2)
    partner = np.empty(4 * m, int)
    partner[o1] = o2
    rand = [[(0, 0), (1, 0), (2, 0), (3, 0)], [(3, 0), (3, 1), (3, 2), (3, 3)], [(3, 3), (2, 3), (1, 3), (0, 3)], [(0, 3), (0, 2), (0, 1), (0, 0)]]
    inn = [[(0, 1), (1, 1), (2, 1), (3, 1)], [(2, 0), (2, 1), (2, 2), (2, 3)], [(3, 2), (2, 2), (1, 2), (0, 2)], [(1, 3), (1, 2), (1, 1), (1, 0)]]
    halb = np.nonzero(np.arange(4 * m) < partner)[0]
    fa, ka, fb, kb = halb // 4, halb % 4, partner[halb] // 4, partner[halb] % 4
    I = lambda tab, f, k, p: (f, np.array([tab[i][p][0] for i in range(4)])[k], np.array([tab[i][p][1] for i in range(4)])[k])
    t = np.array([0.2, 0.35, 0.5, 0.65, 0.8])
    b, db = bern(t), dbern(t)
    nahtlos(B, V, D)
    w = b[:, 1:3]                               # Einfluss der beiden inneren Punkte
    Wi = np.linalg.pinv(w)

    def quer(f, k, dreh):
        q = np.stack([B[I(inn, f, k, p)] for p in range(4)], 1)
        q = q[:, ::-1] if dreh else q
        return np.einsum("tp,kpx->ktx", b, q) - Rt
    for r in range(runden + 1):
        R = np.stack([B[I(rand, fa, ka, p)] for p in range(4)], 1)   # die Nähte in den Vierecken wandern mit
        tang, Rt = np.einsum("tp,kpx->ktx", db, R), np.einsum("tp,kpx->ktx", b, R)
        da, dbb = quer(fa, ka, False), quer(fb, kb, True)
        na, nb = np.cross(tang, da), np.cross(dbb, tang)
        na /= np.linalg.norm(na, axis=-1, keepdims=True)
        nb /= np.linalg.norm(nb, axis=-1, keepdims=True)
        winkel = np.degrees(np.arccos(np.clip((na * nb).sum(-1), -1, 1)))
        if r == runden:
            break
        nm = na + nb
        nm /= np.linalg.norm(nm, axis=-1, keepdims=True)
        for f, k, d, dreh in ((fa, ka, da, False), (fb, kb, dbb, True)):
            ziel = -(d * nm).sum(-1, keepdims=True) * nm
            c = np.einsum("pt,ktx->kpx", Wi, ziel) * 0.6
            c = c[:, ::-1] if dreh else c
            for p in (1, 2):
                np.add.at(B, I(inn, f, k, p), c[:, p - 1])
        nahtlos(B, V, D)
    return B, winkel


def auswerten(B, n):
    """Feines Dreiecksnetz aus den Patches (n Teilungen je Kante), ohne doppelte Knoten zu verschmelzen."""
    t = np.linspace(0, 1, n + 1)
    b, d = bern(t), dbern(t)
    P = np.einsum("ai,bj,mijx->mabx", b, b, B)
    N = np.cross(np.einsum("ai,bj,mijx->mabx", d, b, B), np.einsum("ai,bj,mijx->mabx", b, d, B))
    k = np.arange((n + 1)**2).reshape(n + 1, n + 1)
    a = np.stack([k[:-1, :-1], k[1:, :-1], k[1:, 1:], k[:-1, 1:]], -1).reshape(-1, 4)
    F = np.r_[a[:, [0, 1, 2]], a[:, [0, 2, 3]]]
    F = (F[None] + (np.arange(len(B)) * (n + 1)**2)[:, None, None]).reshape(-1, 3)
    N = N.reshape(-1, 3)
    return P.reshape(-1, 3), F, N / np.maximum(np.linalg.norm(N, axis=1), 1e-12)[:, None]


def verschweissen(P, F, stellen=5):
    _, i, j = np.unique(np.round(P, stellen), axis=0, return_index=True, return_inverse=True)
    F = j.ravel()[F]
    return P[i], F[(F[:, 0] != F[:, 1]) & (F[:, 1] != F[:, 2]) & (F[:, 0] != F[:, 2])]


def kruemmung(B, feld, n=4):
    """Hauptkrümmungen (Kehle positiv, Rundung negativ) in 1/mm, Orte und Flächenanteile auf den Patches, je n x n innere Punkte."""
    t = (np.arange(n) + 0.5) / n
    b, d = bern(t), dbern(t)
    dd = np.stack([6 * (1 - t), 18 * t - 12, 6 - 18 * t, 6 * t], -1)
    P, Su, Sv, Suu, Suv, Svv = (np.einsum("ui,vj,mijx->muvx", x, y, B).reshape(-1, 3) for x, y in ((b, b), (d, b), (b, d), (dd, b), (d, d), (b, dd)))
    N = np.cross(Su, Sv)
    A = np.linalg.norm(N, axis=1)
    N /= np.maximum(A, 1e-30)[:, None]
    N *= np.sign((N * feld.grad(P)).sum(1))[:, None]            # nach außen
    p = lambda x, y: (x * y).sum(1)  # noqa: E731
    E, F, G, e, f, g = p(Su, Su), p(Su, Sv), p(Sv, Sv), p(Suu, N), p(Suv, N), p(Svv, N)
    D = np.maximum(E * G - F * F, 1e-30)
    H, K = (e * G - 2 * f * F + g * E) / (2 * D), (e * g - f * f) / D
    w = np.sqrt(np.maximum(H * H - K, 0))
    return np.stack([H + w, H - w], 1), P, A / A.sum()


def freiform(V, F, feld, kante, melde=print):
    """Dreiecksnetz -> Bézier-Patches. Prüft Durchdringungen, Knicke und die größte Abweichung vom Feld, entspannt Problemstellen, wechselt
    sonst die Netzweite. An dünnen Wänden zählt jedes Zehntel, dort trägt die Fläche sonst weniger als die gerechnete Form."""
    best = None
    for faktor in (1, 0.93, 0.86, 1.07, 0.8):
        C, Q = quadnetz(*dreiecksnetz(V, F, kante * faktor, feld, melde))
        H = Haut(C, Q).anpassen(feld)
        for versuch in range(4):
            B, w = glattziehen(H.patches(), Q)
            P, D, _ = auswerten(B, 4)
            schlecht = np.zeros(len(Q), bool)
            p2, d2 = verschweissen(P, D)
            if len(d2) == len(D):                                # auswerten() legt je Patch 32 Dreiecke hintereinander ab
                schlecht[np.nonzero(selbstschnitte(p2, d2))[0] // 32] = True
            schnitt = int(schlecht.sum())
            schlecht |= H.knick_je_patch(w) > 6
            guete = (schnitt, max(float(w.max()) / 8, float(np.abs(feld(P)).max()) / (0.05 * kante)))
            if best is None or guete < best[0]:
                best = guete, B, Q, w, P
            if not schlecht.any():
                break
            H.entspannen(schlecht, feld)
        if best[0][0] == 0 and best[0][1] < 1:
            break
    (schnitt, _), B, Q, w, P = best
    knick = float(w.max())
    ab = np.abs(feld(P))
    k, _, a = kruemmung(B, feld)
    o = np.argsort(-k[:, 0])
    # kleinster Kehlradius, den mindestens ein Zehntausendstel der Oberfläche erreicht: einzelne Punkte an den Patchecken sagen nichts
    kehle = float(1 / max(k[o, 0][np.searchsorted(np.cumsum(a[o]), 1e-4)], 1e-3))
    bericht = dict(kehle=kehle, patches=len(Q), selbstschnitte=schnitt, knick_max=knick, knick_p99=float(np.quantile(w, .99)), knick_mittel=float(w.mean()),
                   abweichung_p99=float(np.quantile(ab, .99)), abweichung_max=float(ab.max()))
    melde("Freiform: {patches} Patches, Knick max {knick_max:.1f} / P99 {knick_p99:.2f} / Mittel {knick_mittel:.3f} Grad, "
          "Abweichung P99 {abweichung_p99:.3f} mm, kleinster Kehlradius {kehle:.1f} mm, Durchdringungen {selbstschnitte}".format(**bericht))
    return B, Q, bericht


def koerper(B, Q):
    """OCC-Volumenkörper aus den Patches mit gemeinsamen Kanten (kein Nähen nötig). Je vier Patches eines Vierecks werden eine B-Spline-
    Fläche mit doppeltem Knoten in der Mitte: dieselbe Form, aber nur rund ein Viertel der Flächen und eine viel kleinere Datei."""
    from OCP.BRep import BRep_Builder
    from OCP.Geom import Geom_BezierCurve, Geom_BezierSurface, Geom_BSplineCurve, Geom_BSplineSurface
    from OCP.Geom2d import Geom2d_Line
    from OCP.gp import gp_Dir2d, gp_Pnt, gp_Pnt2d
    try:
        from OCP.collections import Array1_gp_Pnt as A1, Array2_gp_Pnt as A2, Array1_double as R1, Array1_int as I1
    except ImportError:
        from OCP.TColgp import TColgp_Array1OfPnt as A1, TColgp_Array2OfPnt as A2
        from OCP.TColStd import TColStd_Array1OfInteger as I1, TColStd_Array1OfReal as R1
    from OCP.TopAbs import TopAbs_Orientation as TO
    from OCP.TopLoc import TopLoc_Location
    from OCP.TopoDS import TopoDS_Edge, TopoDS_Face, TopoDS_Shell, TopoDS_Solid, TopoDS_Vertex, TopoDS_Wire
    b = BRep_Builder()
    tol = 1e-6
    ecken, kanten = {}, {}
    knoten, fach = R1(1, 3), I1(1, 3)
    for i, (t, n) in enumerate(((0.0, 4), (1.0, 2), (2.0, 4))):
        knoten.SetValue(i + 1, t)
        fach.SetValue(i + 1, n)

    def ecke(i, p):
        if i not in ecken:
            v = TopoDS_Vertex()
            b.MakeVertex(v, gp_Pnt(*p), tol)
            ecken[i] = v
        return ecken[i]

    def kante(p, q, R):
        """Kante zwischen den Netzpunkten p und q mit den Steuerpunkten R (4 oder 6), gemeinsam für beide Flächen."""
        s, vor = (min(p, q), max(p, q)), p < q
        if s not in kanten:
            R = (R if vor else R[::-1]).tolist()
            a1 = A1(1, len(R))
            for i, x in enumerate(R):
                a1.SetValue(i + 1, gp_Pnt(*x))
            e = TopoDS_Edge()
            b.MakeEdge(e, Geom_BezierCurve(a1) if len(R) == 4 else Geom_BSplineCurve(a1, knoten, fach, 3), tol)
            b.Add(e, ecke(s[0], R[0]).Oriented(TO.TopAbs_FORWARD))
            b.Add(e, ecke(s[1], R[-1]).Oriented(TO.TopAbs_REVERSED))
            b.Range(e, 0.0, 1.0 if len(R) == 4 else 2.0)
            kanten[s] = e
        return kanten[s], vor
    schale, ort = TopoDS_Shell(), TopLoc_Location()
    b.MakeShell(schale)

    def flaeche(P, rand):
        """P: Steuerpunkte 4 x 4 oder 6 x 6. rand: (p, q, Steuerpunkte, Anfang in uv, Richtung, Länge) der Reihe nach."""
        n = len(P)
        a2 = A2(1, n, 1, n)
        for i, zeile in enumerate(P.tolist()):
            for j, x in enumerate(zeile):
                a2.SetValue(i + 1, j + 1, gp_Pnt(*x))
        F, W = TopoDS_Face(), TopoDS_Wire()
        b.MakeFace(F, Geom_BezierSurface(a2) if n == 4 else Geom_BSplineSurface(a2, knoten, knoten, fach, fach, 3, 3), ort, tol)
        b.MakeWire(W)
        for p, q, R, (x, y), (dx, dy), lang in rand:
            e, vor = kante(p, q, R)
            if not vor:
                x, y, dx, dy = x + lang * dx, y + lang * dy, -dx, -dy
            b.UpdateEdge(e, Geom2d_Line(gp_Pnt2d(x, y), gp_Dir2d(dx, dy)), F, tol)
            b.Range(e, F, 0.0, float(lang))
            b.Add(W, e.Oriented(TO.TopAbs_FORWARD if vor else TO.TopAbs_REVERSED))
        W.Closed(True)
        b.Add(F, W)
        b.Add(schale, F)
    richtung = ((1, 0), (0, 1), (-1, 0), (0, -1))
    seite = lambda P, k: (P[:, 0], P[-1], P[::-1, -1], P[0, ::-1])[k]  # noqa: E731
    V, D = gruppen(Q)
    Q = Q.tolist()
    halb = {Q[m][1] for m in D.ravel()}                         # Kantenmitten an Dreiecken: Dort bleibt die Kante geteilt
    ohne = [0, 1, 2, 4, 5, 6]                                   # mit doppeltem Knoten braucht die Fläche den Punkt auf der Naht nicht
    anfang = ((0, 0), (2, 0), (2, 2), (0, 2))
    for v, G in zip(V.tolist(), zusammen(B, V)):
        rand = []
        for k in range(4):
            p, m, q = Q[v[k]][0], Q[v[k]][1], Q[v[(k + 1) % 4]][0]
            R, (x, y), (dx, dy) = seite(G, k), anfang[k], richtung[k]
            if m in halb:
                rand += [(p, m, R[:4], (x, y), (dx, dy), 1), (m, q, R[3:], (x + dx, y + dy), (dx, dy), 1)]
            else:
                rand.append((p, q, R[ohne], (x, y), (dx, dy), 2))
        flaeche(G[ohne][:, ohne], rand)
    einzeln = ((0, 0), (1, 0), (1, 1), (0, 1))
    for m in D.ravel().tolist():
        flaeche(B[m], [(Q[m][k], Q[m][(k + 1) % 4], seite(B[m], k), einzeln[k], richtung[k], 1) for k in range(4)])
    schale.Closed(True)
    K = TopoDS_Solid()
    b.MakeSolid(K)
    b.Add(K, schale)
    return K


def bohre(K, auf, feld=None, melde=lambda *_: None):
    """Exakte Zylinderbohrungen, alle in einem Schnitt. Kontrolle über die Zahl der Zylinderflächen. Fällt die Nahtlinie eines
    Zylinders auf eine Patchkante, verliert der CAD-Kern manchmal eine Bohrung; dann mit gedrehter Naht noch einmal."""
    for naht, unscharf in ((0.0, 0), (0.37, 0), (1.13, 0), (2.31, 1e-5), (0.71, 1e-4)):
        try:
            return _bohre(K, auf, feld, naht, unscharf)
        except RuntimeError as e:
            fehler = e
            melde(f"{e}, neuer Versuch mit gedrehter Naht")
    raise fehler


def _bohre(K, auf, feld, naht, unscharf):
    from OCP.BRepAdaptor import BRepAdaptor_Surface
    from OCP.BRepAlgoAPI import BRepAlgoAPI_Cut
    from OCP.BRepPrimAPI import BRepPrimAPI_MakeCone, BRepPrimAPI_MakeCylinder
    from OCP.GeomAbs import GeomAbs_SurfaceType
    from OCP.gp import gp_Ax2, gp_Dir, gp_Pnt
    from OCP.TopAbs import TopAbs_ShapeEnum
    from OCP.TopExp import TopExp_Explorer
    from OCP.TopoDS import TopoDS
    try:
        from OCP.collections import List_TopoDS_Shape as Liste
    except ImportError:
        from OCP.TopTools import TopTools_ListOfShape as Liste
    teil, werkzeug, soll, offen = Liste(), Liste(), [], []

    def lage(p, a, v=1):
        return gp_Ax2(gp_Pnt(*p), gp_Dir(*(v * a.a)), gp_Dir(*(np.cos(naht) * a.s + np.sin(naht) * a.t)))
    teil.Append(K)
    for a in auf.anschluesse:
        if a.flaeche and a.eben:                                 # Anlage plan schneiden
            werkzeug.Append(a.koerper())
        if a.rund:
            L = a.L + 2 * FREI
            if a.typ == "frei" and feld is not None:             # freizuhaltendes Loch: vielleicht steht dort gar kein Material
                w = np.linspace(0, 2 * np.pi, 48, endpoint=False)
                rund = np.outer(np.cos(w), a.s) + np.outer(np.sin(w), a.t)
                nah = [feld(a.p + a.a * z + (a.R + 0.3) * rund) for z in np.linspace(-0.5, 0.5, 9) * a.L]
                if np.min(nah) > 0:
                    continue
            werkzeug.Append(BRepPrimAPI_MakeCylinder(lage(a.p - a.a * L / 2, a), a.R, L).Shape())
            if a.typ != "frei":                                  # frei gehaltene Löcher dürfen angeschnitten sein, die zählen nicht
                soll.append(round(a.R, 6))
            else:
                offen.append(round(a.R, 6))
            fase = a.fase
            for v in (-1, 1):                                   # Kegel über die Stirnfläche hinaus, Fase genau an der Kante
                # Steht neben dem Auge Material höher als die Stirnfläche, würde der Kegel dort eine Kerbe schneiden
                w = np.linspace(0, 2 * np.pi, 72, endpoint=False)
                ring = [a.p + v * a.a * (a.L / 2 + z) + (a.R + r) * (np.outer(np.cos(w), a.s) + np.outer(np.sin(w), a.t))
                        for r in (0.5, fase, 2 * fase, 3 * fase) for z in (0.7, 2.0, 4.0)]
                if fase <= 0 or feld is None or feld(np.concatenate(ring)).min() < 0:
                    continue
                p, t = a.p + v * a.a * (a.L / 2 - fase), 4 * fase
                werkzeug.Append(BRepPrimAPI_MakeCone(lage(p, a, v), a.R, a.R + t, t).Shape())
    if werkzeug.IsEmpty():                                      # nur Anlageflächen, keine Bohrung
        return K
    s = BRepAlgoAPI_Cut()
    s.SetArguments(teil)
    s.SetTools(werkzeug)
    s.SetRunParallel(True)
    if unscharf:
        s.SetFuzzyValue(unscharf)
    s.Build()
    if not s.IsDone():
        raise RuntimeError("Bohrungen nicht schneidbar")
    K = s.Shape()
    ist, x = [], TopExp_Explorer(K, TopAbs_ShapeEnum.TopAbs_FACE)
    while x.More():
        f = BRepAdaptor_Surface(getattr(TopoDS, "Face_s", getattr(TopoDS, "Face", None))(x.Current()))
        if f.GetType() == GeomAbs_SurfaceType.GeomAbs_Cylinder:
            ist.append(f.Cylinder().Radius())
        x.Next()
    ist = [round(r, 6) for r in ist]
    if any(ist.count(r) < soll.count(r) or ist.count(r) > soll.count(r) and r not in offen for r in {*ist, *soll}):
        raise RuntimeError(f"Bohrungen unvollständig: {sorted(ist)} statt {sorted(soll)}")
    return K


def pruefe_koerper(K):
    from OCP.BRepCheck import BRepCheck_Analyzer
    from OCP.BRepGProp import BRepGProp
    from OCP.GProp import GProp_GProps
    from OCP.TopAbs import TopAbs_ShapeEnum as T
    from OCP.TopExp import TopExp_Explorer

    def zahl(t):
        x, n = TopExp_Explorer(K, t), 0
        while x.More():
            n += 1
            x.Next()
        return n
    g = GProp_GProps()
    BRepGProp.VolumeProperties_s(K, g)
    return dict(gueltig=bool(BRepCheck_Analyzer(K).IsValid()), koerper=zahl(T.TopAbs_SOLID), flaechen=zahl(T.TopAbs_FACE), volumen=g.Mass())


def in_ursprung(K, auf):
    """Lokales KOS -> KOS der Bauraumdatei."""
    from OCP.BRepBuilderAPI import BRepBuilderAPI_Transform
    from OCP.gp import gp_Trsf
    M, o = auf.Q.T * auf.m, auf.o
    t = gp_Trsf()
    t.SetValues(*[float(v) for r in range(3) for v in (*M[r], o[r])])
    return BRepBuilderAPI_Transform(K, t, True).Shape()


def verdichten(text, stellen=5):
    """STEP-Datei ohne Leerraum, Koordinaten auf 0,00001 mm, jeder Punkt nur einmal. Der Körper bleibt derselbe, die Datei wird ein Drittel so groß."""
    import re
    kopf, daten = text.split("DATA;", 1)
    daten, ende = daten.rsplit("ENDSEC;", 1)
    daten = re.sub(r"('(?:[^']|'')*')|\s+", lambda m: m[1] or "", daten)
    kuerze = lambda m: (f"{float(m[0]):.{stellen}f}".rstrip("0")) if abs(float(m[0])) > 0.5 * 10.0**-stellen else "0."  # noqa: E731
    zeilen, erste, gleich = [], {}, {}
    for z in re.findall(r"#\d+=(?:'(?:[^']|'')*'|[^';])*;", daten):
        nr, inhalt = z.split("=", 1)
        if inhalt.startswith("CARTESIAN_POINT"):
            i = inhalt.rindex("(")
            inhalt = inhalt[:i] + re.sub(r"[-+.\dE]+", kuerze, inhalt[i:])
            if erste.setdefault(inhalt, nr) != nr:
                gleich[nr] = erste[inhalt]
                continue
        zeilen.append((nr, inhalt))
    neu = {nr: f"#{i + 1}" for i, (nr, _) in enumerate(zeilen)}
    neu.update({a: neu[b] for a, b in gleich.items()})
    um = lambda m: m[1] or neu[m[0]]  # noqa: E731
    return kopf + "DATA;\n" + "\n".join(neu[nr] + "=" + (q if q.startswith("CARTESIAN_POINT") else re.sub(r"('(?:[^']|'')*')|#\d+", um, q)) for nr, q in zeilen) + "\nENDSEC;" + ende


def schreibe_step(K, pfad):
    from OCP.Interface import Interface_Static
    from OCP.STEPControl import STEPControl_StepModelType, STEPControl_Writer
    w = STEPControl_Writer()
    Interface_Static.SetCVal_s("write.step.schema", "AP214IS")
    Interface_Static.SetIVal_s("write.surfacecurve.mode", 0)
    w.Transfer(K, STEPControl_StepModelType.STEPControl_AsIs)
    w.Write(str(pfad))
    pfad = Path(pfad)
    pfad.write_text(verdichten(pfad.read_text(encoding="latin-1")), encoding="latin-1", newline="\n")
