# Urheber: Tristan Glas, © 2026
"""Schneller Nachweislöser: dieselben C3D10-Elemente und Randbedingungen wie CalculiX, aber eine Zerlegung für alle Lastfälle.

Bohrungen und Lastflächen hängen starr oder über eine elastische Schicht (Lagerring) an ihrem Bezugspunkt. Starre Knoten bleiben
aus der Matrix heraus; gelöst wird einmal mit Einheitszuständen (6 am Lastpunkt, je 1 Drehung um die Lagerachse). Jeder Lastfall
ist danach nur noch eine Überlagerung davon."""
import ctypes as ct
import os
import sys
from pathlib import Path

import numpy as np
import scipy.sparse as sp

from . import kern
from .kern import lib, zeiger

_p, _i = ct.c_void_p, ct.c_int64
if getattr(sys, "frozen", False) and "PYPARDISO_MKL_RT" not in os.environ:     # fertiges Programm: MKL liegt bei
    for q in Path(sys._MEIPASS).rglob("*mkl_rt*"):
        os.environ["PYPARDISO_MKL_RT"] = str(q)
        if sys.platform == "win32":
            os.add_dll_directory(str(q.parent))
lib.mz_tet_matrix.argtypes = [_i, _p, _p, _i, _p, _i, _p, _i, ct.c_double, ct.c_double] + [_p] * 5
lib.mz_tet_spitze.restype = ct.c_double
lib.mz_tet_spitze.argtypes = [_i, _p, _p, _i, _p, _p] + [ct.c_double] * 4 + [_p]
lib.mz_tet_spannung.argtypes = [_i, _p, _p, _i, _p, ct.c_double, ct.c_double, _p]
lib.mz_tet_geo.argtypes = [_i, _p, _p, _p, ct.c_double, ct.c_double, _p]
lib.mz_tet_geomal.argtypes = [_i, _p, _i, _p, _p, _p]
lib.mz_tet_knick.argtypes = [_i, _p, _p, _i, _p, _p, ct.c_double, ct.c_double, _p, _p]
if hasattr(lib, "ap_zerlege"):
    lib.ap_zerlege.restype = _p
    lib.ap_zerlege.argtypes = [ct.c_int, _p, _p, _p]
    lib.ap_loese.argtypes = [_p, ct.c_int, _p]
    lib.ap_frei.argtypes = [_p]
SEITEN = (((0, 1, 2), (4, 5, 6)), ((0, 1, 3), (4, 8, 7)), ((1, 2, 3), (5, 9, 8)), ((0, 2, 3), (6, 9, 7)))


def art():
    """Name des schnellsten vorhandenen Direktlösers oder None."""
    if hasattr(lib, "ap_zerlege"):
        return "Accelerate"
    try:
        import pypardiso  # noqa: F401
        return "PARDISO"
    except (ImportError, OSError):
        return None


def vorhanden():
    return art() is not None


class Zerlegung:
    """Zerlegung einer symmetrisch positiv definiten Matrix. A: voll oder nur oberes Dreieck (oben=True) als CSR."""

    def __init__(self, A, oben=False, gross=False):
        self.lo = None
        if not oben:
            A = sp.triu(A, format="csr").astype(np.float64)
            A.sort_indices()
        self.A, self.art = A, art()
        if self.art == "Accelerate":
            z, s = kern.feld(A.indptr, np.int32), kern.feld(A.indices, np.int32)
            self.lo = lib.ap_zerlege(A.shape[0], zeiger(z), zeiger(s), zeiger(kern.feld(A.data, np.float64)))
            if not self.lo:
                raise RuntimeError("Direktlöser: Matrix nicht zerlegbar (Bauteil nicht ausreichend gelagert oder Speicher voll)")
        elif self.art == "PARDISO":
            from pypardiso import PyPardisoSolver
            self.lo = PyPardisoSolver(mtype=2)
            if gross:
                self.lo.set_iparm(2, 3)                         # paralleles Umordnen
            self.lo.factorize(A)
        else:
            import scipy.sparse.linalg as spl
            self.lo = spl.splu((A + sp.triu(A, 1).T).tocsc(), permc_spec="MMD_AT_PLUS_A", diag_pivot_thresh=0, options=dict(SymmetricMode=True))

    def solve(self, b):
        b = np.asarray(b, np.float64)
        if self.art == "PARDISO":
            return self.lo.solve(self.A, np.asfortranarray(b)).reshape(b.shape)
        if self.art == "Accelerate":
            x = np.array(b, order="F")
            lib.ap_loese(self.lo, 1 if x.ndim == 1 else x.shape[1], zeiger(x))
            return x
        return self.lo.solve(b)

    def frei(self):
        if self.lo is not None:
            if self.art == "PARDISO":
                self.lo.free_memory(everything=True)
            elif self.art == "Accelerate":
                lib.ap_frei(self.lo)
            self.lo = None

    def __del__(self):
        if sys is not None and not sys.is_finalizing():
            self.frei()


def _hebel(P):
    """Verschiebung der Punkte P je Einheitsdrehung um x, y, z: (n, 3, 3)."""
    H = np.zeros((len(P), 3, 3))
    H[:, 1, 0], H[:, 2, 0] = -P[:, 2], P[:, 1]
    H[:, 0, 1], H[:, 2, 1] = P[:, 2], -P[:, 0]
    H[:, 0, 2], H[:, 1, 2] = -P[:, 1], P[:, 0]
    return H


def knotenflaeche(X, T, k):
    """Anteil der Sitzfläche je Knoten aus k (Mittelknoten tragen je ein Drittel des Dreiecks, Ecken nichts)."""
    b, A = np.zeros(len(X), bool), np.zeros(len(X))
    b[k] = True
    for ecken, mitten in SEITEN:
        t = T[b[T[:, list(ecken + mitten)]].all(1)]
        P = X[t[:, list(ecken)]]
        q = np.linalg.norm(np.cross(P[:, 1] - P[:, 0], P[:, 2] - P[:, 0]), axis=1) / 2
        for j in mitten:
            np.add.at(A, t[:, j], q / 3)
    return A[k]


class System:
    """Zerlegtes Gleichungssystem eines Netzes. Alle Lastfälle greifen an denselben Flächen (an) und am selben Punkt p an.
    Anschluss.sitz = Steifigkeit der Sitzschicht in N/mm³, None = starr.
    verteilt: Die Last geht nach Fläche gewichtet auf die Knoten, ohne sie zu versteifen (RBE3). Gerechnet wird das als sehr weiche Schicht
    zwischen Lastpunkt und Fläche: Gegen ihren Weg verschwindet jede Verformung des Teils, die Verteilung hängt nur noch an der Geometrie."""

    def __init__(self, X, T, satz, auf, an, p, verteilt=False):
        self.X, self.T = X, T = kern.feld(X, np.float64), kern.feld(T, np.int64)
        lager = [a for a in auf.anschluesse if a.typ == "lager"]
        dreht = [a for a in lager if getattr(a, "dreht", True)]
        self.m = m = 6 + len(dreht)                             # Unbekannte: Bewegung des Lastpunkts, je Drehlager ein Winkel
        starr, weich = [], []
        self.haengt = []                                        # (Knoten, Bezugspunkt, Drehachse oder None, erste Unbekannte, Federn oder None), für das Knicken

        def dazu(k, r, sitz, p_, achse=None, erste=None):
            f = knotenflaeche(X, T, k) * sitz if sitz else None
            if sitz:
                weich.append((k, r, f))
            else:
                starr.append((k, r))
            if erste is not None:
                self.haengt.append((k, r, np.asarray(p_, float), achse, erste, f))
        for a in lager:
            k = np.unique(satz[a.name])
            if not len(k):
                raise RuntimeError(f"Lager {a.name}: keine Netzknoten auf der Bohrung gefunden")
            r = np.zeros((len(k), 3, m))
            if a in dreht:
                r[:, :, 6 + dreht.index(a)] = _hebel(X[k] - a.p) @ a.a
            dazu(k, r, getattr(a, "sitz", None), a.p, a.a, 6 + dreht.index(a) if a in dreht else None)
        nach = {a.name: getattr(a, "sitz", None) or 0 for a in auf.anschluesse if hasattr(a, "name")}
        self.mittel = None
        if verteilt:
            k = np.unique(np.concatenate([satz[n] for n in an]))
            A = knotenflaeche(X, T, k)
            if not A.sum() > 0:
                raise RuntimeError(f"Lastfläche {an}: keine Netzknoten gefunden")
            k, A = k[A > 0], A[A > 0]
            weich_ = 1e-5 * auf.werkstoff["E"] / np.sqrt(A.sum())
            nach = {n: weich_ for n in an}
            B = np.concatenate([np.tile(np.eye(3), (len(k), 1, 1)), _hebel(X[k] - p)], 2)
            self.mittel = k, np.linalg.solve(np.einsum("n,nci,ncj->ij", A, B, B), np.einsum("n,nci->inc", A, B).reshape(6, -1))[:3]
        for q in sorted({nach.get(n, 0) for n in an}):
            k = np.unique(np.concatenate([satz[n] for n in an if nach.get(n, 0) == q]))
            if not len(k):
                raise RuntimeError(f"Lastfläche {an}: keine Netzknoten gefunden")
            r = np.zeros((len(k), 3, m))
            r[:, :, :3], r[:, :, 3:6] = np.eye(3), _hebel(X[k] - p)
            dazu(k, r, q, p, None, None if verteilt else 3)      # verteilte Knotenkräfte behalten beim Knicken Größe und Richtung
        nr, R, vergeben, z = np.zeros(len(X), np.int64), [np.zeros((0, 3, m))], np.zeros(len(X), bool), 0
        for k, r in starr:
            neu = ~vergeben[k]
            k, r = k[neu], r[neu]
            vergeben[k] = True
            nr[k] = -1 - np.arange(z, z + len(k))
            z += len(k)
            R.append(r)
        self.R, self.fest = np.ascontiguousarray(np.concatenate(R)), vergeben
        self.frei = frei = np.nonzero(~vergeben)[0]
        nr[frei] = np.arange(len(frei))
        self.nr = nr
        N = 3 * len(frei)
        self.E, self.nu = E, nu = auf.werkstoff["E"], auf.werkstoff["nu"]
        self.lam, self.mu = E * nu / (1 + nu) / (1 - 2 * nu), E / 2 / (1 + nu)
        zeile, KR, S = np.zeros(N + 1, np.int32), np.zeros((N, m)), np.zeros((m, m))
        R1 = self.R if len(self.R) else np.zeros((1, 3, m))

        def fuelle(spalte, wert):
            lib.mz_tet_matrix(len(T), zeiger(T), zeiger(X), len(X), zeiger(nr), len(frei), zeiger(R1), m, self.lam, self.mu, zeiger(zeile),
                              spalte, wert, zeiger(KR), zeiger(S))
        fuelle(None, None)
        spalte, wert = np.zeros(zeile[-1], np.int32), np.zeros(zeile[-1])
        fuelle(zeiger(spalte), zeiger(wert))
        K = sp.csr_matrix((wert, spalte, zeile), (N, N), copy=False)
        K.has_sorted_indices = K.has_canonical_format = True
        dg = K.indptr[:-1]                                      # obere Hälfte: der erste Eintrag jeder Zeile ist die Diagonale
        for k, r, f in weich:
            o = ~vergeben[k]                                    # Knoten, die schon starr hängen, brauchen keine Feder
            i, r, f = nr[k[o]], r[o], f[o]
            for c in range(3):
                K.data[dg[3 * i + c]] += f
                KR[3 * i + c] -= f[:, None] * r[:, c]
            S += np.einsum("n,ncm,ncq->mq", f, r, r)
        self.K, self.KR = K, KR
        self.lo = Zerlegung(K, oben=True, gross=True)
        self.Y = self.lo.solve(-KR)
        self.rest = K @ self.Y + K.T @ self.Y - K.diagonal()[:, None] * self.Y + KR
        if self.lo.art == "Accelerate":                         # ein Schritt Nachbesserung kostet fast nichts
            self.Y = self.Y - self.lo.solve(self.rest)
            self.rest = K @ self.Y + K.T @ self.Y - K.diagonal()[:, None] * self.Y + KR
        self.rest = float(np.linalg.norm(self.rest) / np.linalg.norm(KR))
        if not self.rest < 1e-6:
            self.zu()
            raise RuntimeError(f"Direktlöser: Restfehler {self.rest:.1e}, Bauteil vermutlich nicht ausreichend gelagert")
        self.S = S + KR.T @ self.Y

    def _voll(self, uf, q):
        u = np.zeros((len(self.X), 3))
        u[self.frei] = uf.reshape(-1, 3)
        if len(self.R):
            u[self.fest] = (self.R @ q)[-1 - self.nr[self.fest]]
        return u

    def verschiebung(self, last):
        """(Knotenverschiebungen, Bewegung des Lastpunkts)."""
        q = np.linalg.solve(self.S, np.r_[last["F"], last["M"], np.zeros(self.m - 6)])
        u = self._voll(self.Y @ q, q)
        return u, q[:3] if self.mittel is None else self.mittel[1] @ u[self.mittel[0]].ravel()      # mittlere Bewegung der Lastfläche

    def antwort(self, f):
        """Verschiebungen unter beliebigen Knotenkräften f (n, 3), für die adjungierte Rechnung."""
        ff = f[self.frei].ravel()
        fq = self.Y.T @ ff
        if len(self.R):
            fq = fq + np.einsum("ncm,nc->m", self.R[-1 - self.nr[self.fest]], f[self.fest])
        q = np.linalg.solve(self.S, fq)
        return self._voll(self.lo.solve(ff) + self.Y @ q, q)

    def spannung(self, u):
        s = np.zeros((len(self.X), 6))
        lib.mz_tet_spannung(len(self.T), zeiger(self.T), zeiger(self.X), len(self.X), zeiger(kern.feld(u, np.float64)), self.lam, self.mu, zeiger(s))
        return s

    def spitzengefaelle(self, u, bezug, gewicht, p=40.0):
        """(Spitzenmaß, G): G je Knoten = relative Abnahme der Spannungsspitze je mm³ Material, das dort an der Oberfläche dazukommt.
        Negatives G heißt: Material an dieser Stelle verschlechtert die Spitze."""
        f = np.zeros((len(self.X), 3))
        J = lib.mz_tet_spitze(len(self.T), zeiger(self.T), zeiger(self.X), len(self.X), zeiger(kern.feld(u, np.float64)),
                              zeiger(kern.feld(gewicht, np.float64)), self.lam, self.mu, bezug, p, zeiger(f))
        if J <= 0:
            return 0.0, np.zeros(len(self.X))
        a, b = self.spannung(u), self.spannung(self.antwort(f))
        arbeit = ((1 + self.nu) * ((a[:, :3] * b[:, :3]).sum(1) + 2 * (a[:, 3:] * b[:, 3:]).sum(1)) - self.nu * a[:, :3].sum(1) * b[:, :3].sum(1)) / self.E
        return J**(1 / p), arbeit / (p * J)

    def weggefaelle(self, last, u, uq, am_punkt=False, nachbarn=10):
        """(Weg in mm, G): größte Verschiebung am Teil oder die des Lastpunkts, und je Knoten ihre relative Abnahme je mm³ Material, das dort an der
        Oberfläche dazukommt. Eine Einzelkraft an einem Knoten wäre eine Spitze im Gefälle, darum zählt das Mittel seiner nächsten Nachbarn."""
        if am_punkt:
            weg = float(np.linalg.norm(uq))
            v = self.verschiebung(dict(F=uq / max(weg, 1e-30), M=np.zeros(3)))[0]
        else:
            w = np.linalg.norm(u, axis=1)
            i = int(w.argmax())
            weg, f = float(w[i]), np.zeros((len(self.X), 3))
            k = np.argpartition(((self.X - self.X[i])**2).sum(1), min(nachbarn, len(w) - 1))[:nachbarn]
            f[k] = u[i] / max(weg, 1e-30) / len(k)
            v = self.antwort(f)
        a, b = self.spannung(u), self.spannung(v)
        arbeit = ((1 + self.nu) * ((a[:, :3] * b[:, :3]).sum(1) + 2 * (a[:, 3:] * b[:, 3:]).sum(1)) - self.nu * a[:, :3].sum(1) * b[:, :3].sum(1)) / self.E
        return weg, arbeit / max(weg, 1e-30)

    def zu(self):
        self.lo.frei()


def loese(X, T, satz, auf, lasten, dabei=None):
    """Liste je Lastfall: (Knotenspannungen (n,6), Verschiebung am Lastpunkt, Restfehler). Eine Zerlegung je Angriffsfläche und Lastpunkt.
    dabei(i, y): weitere Auswertung des Lastfalls i, solange das zerlegte System y noch steht."""
    gruppen, aus = {}, [None] * len(lasten)
    for i, l in enumerate(lasten):
        gruppen.setdefault((tuple(sorted(l["an"])), tuple(np.round(l["p"], 9)), bool(l.get("verteilt"))), []).append(i)
    for nr in gruppen.values():
        y = System(X, T, satz, auf, lasten[nr[0]]["an"], lasten[nr[0]]["p"], bool(lasten[nr[0]].get("verteilt")))
        try:
            for i in nr:
                u, uq = y.verschiebung(lasten[i])
                aus[i] = y.spannung(u), uq, y.rest
                if dabei:
                    dabei(i, y)
        finally:
            y.zu()
    return aus
