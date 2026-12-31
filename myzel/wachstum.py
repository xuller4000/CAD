# Urheber: Tristan Glas, © 2026
"""Myzelwachstum: Hyphen keimen an den Anschlüssen, das Geflecht wird nach Beanspruchung dicker oder stirbt ab."""
import time

import numpy as np
from scipy import fft, ndimage

from . import kern
from .ermuedung import Huelle

DORN = 30.0      # Steifigkeit der starren Dorne relativ zum Werkstoff
LEER = 0.02      # Zellen unter dieser Dichte existieren für den Löser nicht


class Statik:
    """Löst alle Lastfälle einer Aufgabe; linear abhängige Lastfälle werden überlagert statt gerechnet."""

    def __init__(self, auf):
        self.auf = auf
        self.L = kern.Loeser(auf.n, auf.h, auf.werkstoff["nu"])
        self.L.federn(*auf.lagerung())
        self.f = auf.lastvektoren()
        G = np.array([f.reshape(-1, 3)[::1].sum(0) for f in self.f])
        V = np.stack([np.r_[l["F"], l["M"] + np.cross(l["p"], l["F"])] for l in auf.lasten])
        assert np.allclose(G, V[:, :3], atol=1e-6 * abs(V).max())
        gleich = all(l["an"] == auf.lasten[0]["an"] for l in auf.lasten)
        self.basis = list(range(len(V)))
        if gleich and len(V) > 1:
            self.basis = []
            for i in range(len(V))[::-1]:
                if np.linalg.matrix_rank(V[self.basis + [i]], tol=1e-9 * abs(V).max()) > len(self.basis):
                    self.basis.append(i)
        self.komb = np.linalg.lstsq(V[self.basis].T, V.T, rcond=None)[0].T   # Lastfall = komb @ Basis
        self.ub = [None] * len(self.basis)
        self.g = np.array([l["gewicht"] for l in auf.lasten])
        self.haupt = [i for i, l in enumerate(auf.lasten) if l["nachweis"]] or [0]
        self.anker = np.zeros(auf.n, bool)
        self.anker |= auf.dorn

    def zusammenhang(self, m):
        """Nur Material, das mit einem Dorn verbunden ist (Lose Inseln machen das System singulär)."""
        l, n = ndimage.label(m | self.anker)
        ok = np.zeros(n + 1, bool)
        ok[np.unique(l[self.anker])] = True
        ok[0] = False
        # von mehreren getrennten Dorngruppen bleibt alles erhalten, was einen Dorn berührt
        return ok[l] & m

    def rechne(self, rho, penal=3.0, tol=2e-3, maxit=120):
        m = self.zusammenhang(rho > LEER)
        self.rel = np.where(m, rho.astype(np.float64)**penal, 0)
        E = self.rel * self.auf.werkstoff["E"]
        E[self.anker] = DORN * self.auf.werkstoff["E"]
        self.L.setze(E.astype(np.float32))
        self.its = []
        for b, i in enumerate(self.basis):
            self.ub[b] = self.L.loese(self.f[i], self.ub[b], tol, maxit)
            self.its.append(self.L.its)
        self.maske = m
        return m

    def u(self, i):
        return sum(k * u for k, u in zip(self.komb[i], self.ub) if abs(k) > 1e-12)

    def nur_nachweis(self):
        """Ab jetzt nur noch die Nachweis-Lastfälle rechnen, jeden für sich."""
        self.basis = list(self.haupt)
        self.vergiss()
        self.u = lambda i: self.ub[self.basis.index(i)]

    def vergiss(self):
        self.ub = [None] * len(self.basis)

    def arbeit(self):
        """Nachgiebigkeit, summiert über die Nachweis-Lastfälle."""
        return float(sum((self.f[i] * self.u(i)).sum() for i in self.haupt))

    def weg(self, rho):
        """(größte Verschiebung in mm, Lastfall, Knotenfeld der Einheitskraft in ihrer Richtung) nach der Vorgabe auf.weg. Das Gefälle dazu
        nimmt immer den Lastpunkt: Wo das Teil am weitesten ausweicht, bewegt es sich im selben Takt."""
        if getattr(self, "eins", None) is None:
            self.eins = {i: self.auf.lastvektoren([{**self.auf.lasten[i], "F": e, "M": np.zeros(3)} for e in np.eye(3)]) for i in self.haupt}
        beste = 0.0, self.haupt[0], None
        for i in self.haupt:
            u = self.u(i)
            q = np.array([(f * u).sum() for f in self.eins[i]])
            punkt = weg = float(np.linalg.norm(q))
            if not self.auf.weg.last:
                da = self.auf._dornzellen((rho > 0.5) & self.maske & self.auf.innen) > 0
                weg = max(weg, float(np.linalg.norm(np.asarray(u).reshape(*da.shape, 3)[da], axis=1).max(initial=0)))
            if weg > beste[0]:
                beste = weg, i, sum(a * f for a, f in zip(q / max(punkt, 1e-30), self.eins[i])), punkt
        return beste

    def weggefaelle(self, rho, penal=1.0, tol=1e-2, maxit=200):
        """(Weg in mm, relative Zunahme des Wegs je Dichte der Zelle)."""
        weg, i, f, *punkt = self.weg(rho)
        self.adj_weg = self.L.loese(f.astype(np.float32), getattr(self, "adj_weg", None), tol, maxit)
        return weg, -penal * np.maximum(rho, 1e-3)**(penal - 1) * self.auf.werkstoff["E"] * self.L.energie(self.u(i), self.adj_weg) * self.maske / max(punkt[0], 1e-30)

    def energie_nachweis(self):
        return sum(self.L.energie(self.u(i)) for i in self.haupt)

    def nachgiebigkeit(self):
        return np.array([float((self.f[i] * self.u(i)).sum()) for i in range(len(self.f))])

    def energie(self):
        """Gewichtete Energiedichte sum w_i ue^T Ke ue (E = 1)."""
        e = 0
        for i, g in enumerate(self.g):
            if g:
                e = e + g * self.L.energie(self.u(i)).astype(np.float64)
        return e

    def mises(self):
        """Größte Vergleichsspannung über die Nachweis-Lastfälle, je Zelle, in MPa. Schwingende Lastfälle zählen mit ihrer Ermüdung."""
        if not (getattr(self.auf, "ermuedung", None) or getattr(self.auf, "fkm", None)):
            return np.max([kern.mises(self.L.spannung(self.u(i))) for i in self.haupt], 0) * self.auf.werkstoff["E"]
        h = Huelle(self.auf)
        for i in self.haupt:
            h.dazu(self.auf.lasten[i], self.L.spannung(self.u(i)) * np.float32(self.auf.werkstoff["E"]))
        return h.wert()


class Faltung:
    """Gewichtetes Mittel über eine Kugel, normiert auf die gültigen Zellen."""

    def __init__(self, r, maske, kegel=True):
        n = maske.shape
        q = int(np.ceil(r))
        g = np.mgrid[-q:q + 1, -q:q + 1, -q:q + 1]
        d = np.sqrt((g**2).sum(0))
        w = np.maximum(0, r - d) if kegel else (d <= r).astype(float)
        self.s = [fft.next_fast_len(v + 2 * q, real=True) for v in n]
        k = np.zeros(self.s, np.float32)
        k[tuple(slice(0, 2 * q + 1) for _ in n)] = w / w.sum()
        k = np.roll(k, (-q,) * 3, (0, 1, 2))
        self.K = fft.rfftn(k, workers=-1)
        self.n, self.m = n, maske.astype(np.float32)
        self.N = np.maximum(self._f(self.m), 1e-6)

    def _f(self, a):
        return fft.irfftn(fft.rfftn(a, self.s, workers=-1) * self.K, self.s, workers=-1)[tuple(slice(0, v) for v in self.n)]

    def __call__(self, a):
        return self._f(a * self.m) / self.N * self.m

    def T(self, a):
        return self._f(a * self.m / self.N) * self.m
