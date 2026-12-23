"""Schneller Nachweislöser: dieselben C3D10-Elemente und Randbedingungen wie CalculiX, aber eine Zerlegung für alle Lastfälle.

Bohrungen und Lastflächen hängen starr oder über eine elastische Schicht (Lagerring) an ihrem Bezugspunkt. Starre Knoten bleiben
aus der Matrix heraus; gelöst wird einmal mit Einheitszuständen (6 am Lastpunkt, je 1 Drehung um die Lagerachse). Jeder Lastfall
ist danach nur noch eine Überlagerung davon."""
import ctypes as ct
import sys

import numpy as np
import scipy.sparse as sp

from . import kern
from .kern import lib, zeiger

_p, _i = ct.c_void_p, ct.c_int64
lib.mz_tet_matrix.argtypes = [_i, _p, _p, _i, _p, _i, _p, _i, ct.c_double, ct.c_double] + [_p] * 5
lib.mz_tet_spannung.argtypes = [_i, _p, _p, _i, _p, ct.c_double, ct.c_double, _p]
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


def loese(X, T, satz, auf, lasten):
    """Liste je Lastfall: (Knotenspannungen (n,6), Verschiebung am Lastpunkt, Restfehler). Alle Lastfälle greifen an
    denselben Flächen und am selben Punkt an. Anschluss.sitz = Steifigkeit der Sitzschicht in N/mm³, None = starr."""
    X, T = kern.feld(X, np.float64), kern.feld(T, np.int64)
    an, p = lasten[0]["an"], lasten[0]["p"]
    if any(sorted(l["an"]) != sorted(an) or not np.allclose(l["p"], p) for l in lasten):
        raise ValueError("Lastfälle mit verschiedenen Angriffsflächen brauchen getrennte Rechnungen")
    lager = [a for a in auf.anschluesse if a.typ == "lager"]
    m = 6 + len(lager)
    starr, weich = [], []

    def dazu(k, r, sitz):
        if sitz:
            weich.append((k, r, knotenflaeche(X, T, k) * sitz))
        else:
            starr.append((k, r))
    for j, a in enumerate(lager):
        k = np.unique(satz[a.name])
        if not len(k):
            raise RuntimeError(f"Lager {a.name}: keine Netzknoten auf der Bohrung gefunden")
        r = np.zeros((len(k), 3, m))
        r[:, :, 6 + j] = _hebel(X[k] - a.p) @ a.a
        dazu(k, r, getattr(a, "sitz", None))
    nach = {a.name: getattr(a, "sitz", None) for a in auf.anschluesse if hasattr(a, "name")}
    for q in sorted({nach.get(q) or 0 for q in an}):
        k = np.unique(np.concatenate([satz[n] for n in an if (nach.get(n) or 0) == q]))
        if not len(k):
            raise RuntimeError(f"Lastfläche {an}: keine Netzknoten gefunden")
        r = np.zeros((len(k), 3, m))
        r[:, :, :3], r[:, :, 3:6] = np.eye(3), _hebel(X[k] - p)
        dazu(k, r, q)
    nr, R, vergeben, z = np.zeros(len(X), np.int64), [np.zeros((0, 3, m))], np.zeros(len(X), bool), 0
    for k, r in starr:
        neu = ~vergeben[k]
        k, r = k[neu], r[neu]
        vergeben[k] = True
        nr[k] = -1 - np.arange(z, z + len(k))
        z += len(k)
        R.append(r)
    R = np.ascontiguousarray(np.concatenate(R))
    frei = np.nonzero(~vergeben)[0]
    nr[frei] = np.arange(len(frei))
    N = 3 * len(frei)
    E, nu = auf.werkstoff["E"], auf.werkstoff["nu"]
    lam, mu = E * nu / (1 + nu) / (1 - 2 * nu), E / 2 / (1 + nu)
    zeile, KR, S = np.zeros(N + 1, np.int32), np.zeros((N, m)), np.zeros((m, m))
    R1 = R if len(R) else np.zeros((1, 3, m))

    def fuelle(spalte, wert):
        lib.mz_tet_matrix(len(T), zeiger(T), zeiger(X), len(X), zeiger(nr), len(frei), zeiger(R1), m, lam, mu, zeiger(zeile),
                          spalte, wert, zeiger(KR), zeiger(S))
    fuelle(None, None)
    spalte, wert = np.zeros(zeile[-1], np.int32), np.zeros(zeile[-1])
    fuelle(zeiger(spalte), zeiger(wert))
    K = sp.csr_matrix((wert, spalte, zeile), (N, N), copy=False)
    K.has_sorted_indices = K.has_canonical_format = True
    dg = K.indptr[:-1]                                          # obere Hälfte: der erste Eintrag jeder Zeile ist die Diagonale
    for k, r, f in weich:
        o = ~vergeben[k]                                        # Knoten, die schon starr hängen, brauchen keine Feder
        i, r, f = nr[k[o]], r[o], f[o]
        for c in range(3):
            K.data[dg[3 * i + c]] += f
            KR[3 * i + c] -= f[:, None] * r[:, c]
        S += np.einsum("n,ncm,ncq->mq", f, r, r)
    lo = Zerlegung(K, oben=True, gross=True)
    try:
        Y = lo.solve(-KR)
        rest = K @ Y + K.T @ Y - K.diagonal()[:, None] * Y + KR
        if lo.art == "Accelerate":                              # ein Schritt Nachbesserung kostet fast nichts
            Y = Y - lo.solve(rest)
            rest = K @ Y + K.T @ Y - K.diagonal()[:, None] * Y + KR
    finally:
        lo.frei()
    rest = np.linalg.norm(rest) / np.linalg.norm(KR)
    if not rest < 1e-6:
        raise RuntimeError(f"Direktlöser: Restfehler {rest:.1e}, Bauteil vermutlich nicht ausreichend gelagert")
    S = S + KR.T @ Y
    aus = []
    for l in lasten:
        q = np.linalg.solve(S, np.r_[l["F"], l["M"], np.zeros(len(lager))])
        u = np.zeros((len(X), 3))
        u[frei] = (Y @ q).reshape(-1, 3)
        u[vergeben] = (R @ q)[-1 - nr[vergeben]]
        s = np.zeros((len(X), 6))
        lib.mz_tet_spannung(len(T), zeiger(T), zeiger(X), len(X), zeiger(kern.feld(u, np.float64)), lam, mu, zeiger(s))
        aus.append((s, q[:3], float(rest)))
    return aus
