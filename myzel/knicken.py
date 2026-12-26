# Urheber: Tristan Glas, © 2026
"""Knicken und Beulen: lineare Stabilitätsrechnung auf demselben Tetraedernetz wie der Spannungsnachweis.

Gesucht ist das Vielfache der Last, bei dem die Form ausweicht: (K + lambda Kg) phi = 0, Kg = geometrische Steifigkeit unter der
Spannung des Lastfalls. Die Zerlegung von K ist aus dem Spannungsnachweis schon da, dazu kommen ein paar Dutzend Rückwärtsschritte.
Der lineare Wert ist eine Obergrenze: Er kennt weder Vorverformung noch Fließen. Darum gehört ein deutlicher Sicherheitsabstand dazu."""
from types import SimpleNamespace

import numpy as np

from .direkt import System
from .kern import lib, zeiger

SICHERHEIT = 3.0


def _feld(a):
    return np.ascontiguousarray(a, np.float64)


def _knotenkraefte(y, u, k):
    """Innere Kräfte an den Knoten k: was das Bauteil dort auf den Sitz überträgt."""
    q = 0.1381966011250105
    drin = np.zeros(len(y.X), bool)
    drin[k] = True
    T = y.T[drin[y.T].any(1)]
    L = np.full((4, 4), q) + np.eye(4) * (0.5854101966249685 - q)
    dL = np.array([[-1., -1, -1], [1, 0, 0], [0, 1, 0], [0, 0, 1]])
    F = np.zeros((len(y.X), 3))
    for l in L:
        N = np.concatenate([(4 * l - 1)[:, None] * dL, [4 * (l[a] * dL[b] + l[b] * dL[a]) for a, b in ((0, 1), (1, 2), (0, 2), (0, 3), (1, 3), (2, 3))]])
        J = np.einsum("eai,ak->eik", y.X[T], N)
        D = np.einsum("ak,eki->eai", N, np.linalg.inv(J))
        G = np.einsum("eai,eaj->eij", u[T], D)
        s = y.mu * (G + G.transpose(0, 2, 1)) + y.lam * np.trace(G, axis1=1, axis2=2)[:, None, None] * np.eye(3)
        np.add.at(F, T.ravel(), (np.einsum("eij,eaj->eai", s, D) * (np.linalg.det(J) / 24)[:, None, None]).reshape(-1, 3))
    return F[k]


class Knicken:
    """Knickrechnung für einen Lastfall. y: zerlegtes System, last: Lastfall. Unbekannte: freie Knoten, dahinter die Lastpunkt- und Lagerdrehungen.
    bogen=False lässt die Arbeit der Sitzkräfte auf dem Drehbogen weg. So rechnet CalculiX, bei einem Lastpunkt weit neben der Bohrung ist das unsicher."""

    def __init__(self, y: System, last, bogen=True):
        self.y = y
        self.u, self.uq = y.verschiebung(last)
        q = np.linalg.solve(y.S, np.r_[last["F"], last["M"], np.zeros(y.m - 6)])
        self.Ge = np.zeros((len(y.T), 55))
        lib.mz_tet_geo(len(y.T), zeiger(y.T), zeiger(y.X), zeiger(_feld(self.u)), y.lam, y.mu, zeiger(self.Ge))
        # Dreht sich ein Sitz, wandern seine Knoten auf einem Bogen. Die Kräfte dort leisten dabei Arbeit zweiter Ordnung.
        self.H = np.zeros((y.m, y.m))
        for k, r, p, achse, i, feder in y.haengt if bogen else ():
            if feder is None:
                f = _knotenkraefte(y, self.u, k)
            else:
                f = (r @ q - self.u[k]) * feder[:, None]
            a = y.X[k] - p
            if achse is None:
                W = f.T @ a
                self.H[i:i + 3, i:i + 3] += (W + W.T) / 2 - np.trace(W) * np.eye(3)
            else:
                self.H[i, i] -= (f * (a - np.outer(a @ achse, achse))).sum()

    def _voll(self, z):
        y = self.y
        return y._voll(z[:-y.m], z[-y.m:])

    def minus_kg(self, Z):
        """-Kg Z, spaltenweise."""
        y, aus = self.y, np.empty_like(Z)
        v = np.zeros((len(y.X), 3))
        for j in range(Z.shape[1]):
            lib.mz_tet_geomal(len(y.T), zeiger(y.T), len(y.X), zeiger(self.Ge), zeiger(_feld(self._voll(Z[:, j]))), zeiger(v))
            aus[:-y.m, j] = -v[y.frei].ravel()
            q = self.H @ Z[-y.m:, j]
            if len(y.R):
                q = q + np.einsum("ncm,nc->m", y.R[-1 - y.nr[y.fest]], v[y.fest])
            aus[-y.m:, j] = -q
        return aus

    def loese(self, B):
        """K^-1 B mit den mitlaufenden Sitzen."""
        y = self.y
        x = y.lo.solve(np.asfortranarray(B[:-y.m]))
        q = np.linalg.solve(y.S, B[-y.m:] + y.Y.T @ B[:-y.m])
        return np.concatenate([x + y.Y @ q, q])

    def rechne(self, anzahl=3, beide=False, block=4, schritte=14, genau=1e-4):
        """Die kleinsten Knickfaktoren mit ihren Formen: Liste aus (lambda, phi (n, 3)), phi auf Formänderungsarbeit 1 gebracht.
        beide=True sucht auch negative Faktoren, also Knicken unter umgekehrter Last. Block-Lanczos im Skalarprodukt von K."""
        y, n = self.y, len(self.y.frei) * 3 + self.y.m
        F = np.random.default_rng(1).standard_normal((n, block))
        V, KV, AV, alt = np.zeros((n, 0)), np.zeros((n, 0)), np.zeros((n, 0)), None
        for i in range(schritte):
            W, KW = self.loese(F), F.copy()
            for _ in range(2):
                C = V.T @ KW
                W, KW = W - V @ C, KW - KV @ C
                g, q = np.linalg.eigh(W.T @ KW)
                gut = g > 1e-12 * max(g.max(), 1e-300)
                W, KW = W @ q[:, gut] / np.sqrt(g[gut]), KW @ q[:, gut] / np.sqrt(g[gut])
            if not W.shape[1]:
                break
            F = self.minus_kg(W)
            V, KV, AV = np.c_[V, W], np.c_[KV, KW], np.c_[AV, F]
            H = V.T @ AV
            mu, z = np.linalg.eigh((H + H.T) / 2)
            wahl = np.argsort(-np.abs(mu) if beide else -mu)[:anzahl]
            wahl = [j for j in wahl if beide or mu[j] > 1e-9 * np.abs(mu).max()]
            neu = mu[wahl]
            if alt is not None and len(neu) and len(alt) == len(neu) and np.abs(neu - alt).max() < genau * np.abs(neu).max():
                break
            alt = neu
        return [(1 / mu[j], self._voll(V @ z[:, j])) for j in wahl]

    def gefaelle(self, lam, phi):
        """Relative Zunahme des Knickfaktors je mm³ Material, das an einem Knoten der Oberfläche dazukommt."""
        y = self.y
        f, d = np.zeros((len(y.X), 3)), np.zeros(len(y.X))
        lib.mz_tet_knick(len(y.T), zeiger(y.T), zeiger(y.X), len(y.X), zeiger(_feld(self.u)), zeiger(_feld(phi)), y.lam, y.mu, zeiger(f), zeiger(d))
        s, a, b = y.spannung(phi), y.spannung(self.u), y.spannung(y.antwort(f))    # die Umverteilung der Last steckt in der dritten Spannung

        def arbeit(p, q):
            return ((1 + y.nu) * ((p[:, :3] * q[:, :3]).sum(1) + 2 * (p[:, 3:] * q[:, 3:]).sum(1)) - y.nu * p[:, :3].sum(1) * q[:, :3].sum(1)) / y.E
        return arbeit(s, s) + lam * (d - arbeit(a, b))


def faktoren(X, T, satz, auf, lasten, anzahl=3, bogen=True):
    """Je Lastfall: (kleinster Knickfaktor, Ort der größten Auslenkung, Form). Bei Wechsellast zählt auch die umgekehrte Richtung."""
    aus, y, vor = [], None, None
    try:
        for l in lasten:
            if y is None or sorted(l["an"]) != sorted(vor["an"]) or not np.allclose(l["p"], vor["p"]) or bool(l.get("verteilt")) != bool(vor.get("verteilt")):
                if y:
                    y.zu()
                y, vor = System(X, T, satz, auf, l["an"], l["p"], bool(l.get("verteilt"))), l
            aus.append(kleinster(Knicken(y, l, bogen), l, anzahl))
    finally:
        if y:
            y.zu()
    return aus


def kleinster(k, last, anzahl=3):
    """Maßgebender Knickfaktor eines Lastfalls als SimpleNamespace(faktor, ort, form, formen). faktor = inf: nichts gedrückt."""
    R = last.get("R", 1.0)
    gegen = min(R, 0.0)                                         # Anteil der Last, der in die Gegenrichtung wirkt
    liste = []
    for lam, phi in k.rechne(anzahl, beide=gegen < 0):
        lam_ = lam if lam > 0 else lam / gegen if gegen < 0 else np.inf
        if np.isfinite(lam_):
            liste.append((float(lam_), float(lam), phi))
    liste.sort(key=lambda t: t[0])
    if not liste:
        return SimpleNamespace(faktor=np.inf, ort=None, form=None, formen=[])
    phi = liste[0][2]
    return SimpleNamespace(faktor=liste[0][0], ort=k.y.X[np.argmax((phi**2).sum(1))].tolist(), form=phi, formen=liste)
