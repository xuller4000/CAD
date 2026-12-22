"""Schneller Nachweislöser: dieselben C3D10-Elemente und Randbedingungen wie CalculiX, aber eine Zerlegung für alle Lastfälle.

Bohrungen und Lastflächen sind Starrkörper. Sie bleiben aus der Matrix heraus; gelöst wird einmal mit 8 Einheitszuständen
(6 am Lastpunkt, je 1 Drehung um die Lagerachse). Jeder Lastfall ist danach nur noch eine Überlagerung davon."""
import ctypes as ct

import numpy as np
import scipy.sparse as sp

from . import kern
from .kern import lib, zeiger

_p, _i = ct.c_void_p, ct.c_int64
lib.mz_tet_matrix.argtypes = [_i, _p, _p, _i, _p, _i, _p, _i, ct.c_double, ct.c_double] + [_p] * 5
lib.mz_tet_spannung.argtypes = [_i, _p, _p, _i, _p, ct.c_double, ct.c_double, _p]


def vorhanden():
    try:
        import pypardiso  # noqa: F401
        return True
    except (ImportError, OSError):
        return False


def _hebel(P):
    """Verschiebung der Punkte P je Einheitsdrehung um x, y, z: (n, 3, 3)."""
    H = np.zeros((len(P), 3, 3))
    H[:, 1, 0], H[:, 2, 0] = -P[:, 2], P[:, 1]
    H[:, 0, 1], H[:, 2, 1] = P[:, 2], -P[:, 0]
    H[:, 0, 2], H[:, 1, 2] = -P[:, 1], P[:, 0]
    return H


def loese(X, T, satz, auf, lasten):
    """Liste je Lastfall: (Knotenspannungen (n,6), Verschiebung am Lastpunkt, Restfehler). Alle Lastfälle greifen an denselben
    Flächen und am selben Punkt an."""
    from pypardiso import PyPardisoSolver
    X, T = kern.feld(X, np.float64), kern.feld(T, np.int64)
    an, p = lasten[0]["an"], lasten[0]["p"]
    if any(l["an"] != an or not np.allclose(l["p"], p) for l in lasten):
        raise ValueError("Lastfälle mit verschiedenen Angriffsflächen brauchen getrennte Rechnungen")
    lager = [a for a in auf.anschluesse if a.typ == "lager"]
    m = 6 + len(lager)
    nr, R, vergeben = np.zeros(len(X), np.int64), [], np.zeros(len(X), bool)
    gruppen = []
    for j, a in enumerate(lager):
        k = np.unique(satz[a.name])
        r = np.zeros((len(k), 3, m))
        r[:, :, 6 + j] = _hebel(X[k] - a.p) @ a.a
        gruppen.append((k, r))
    k = np.unique(np.concatenate([satz[q] for q in an]))
    r = np.zeros((len(k), 3, m))
    r[:, :, :3], r[:, :, 3:6] = np.eye(3), _hebel(X[k] - p)
    gruppen.append((k, r))
    z = 0
    for k, r in gruppen:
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

    def fuelle(spalte, wert):
        lib.mz_tet_matrix(len(T), zeiger(T), zeiger(X), len(X), zeiger(nr), len(frei), zeiger(R), m, lam, mu, zeiger(zeile),
                          spalte, wert, zeiger(KR), zeiger(S))
    fuelle(None, None)
    spalte, wert = np.zeros(zeile[-1], np.int32), np.zeros(zeile[-1])
    fuelle(zeiger(spalte), zeiger(wert))
    K = sp.csr_matrix((wert, spalte, zeile), (N, N), copy=False)
    K.has_sorted_indices = K.has_canonical_format = True
    lo = PyPardisoSolver(mtype=2)
    lo.set_iparm(2, 3)                                          # paralleles Umordnen
    try:
        lo.factorize(K)
        Y = lo.solve(K, np.asfortranarray(-KR))
    finally:
        lo.free_memory(everything=True)
    rest = np.linalg.norm(K @ Y + K.T @ Y - K.diagonal()[:, None] * Y + KR) / np.linalg.norm(KR)
    if not rest < 1e-6:
        raise RuntimeError(f"Direktlöser: Restfehler {rest:.1e}")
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


class Zerlegung:
    """Zerlegung einer symmetrisch positiv definiten Matrix, Ersatz für scipy.sparse.linalg.splu."""

    def __init__(self, A):
        from pypardiso import PyPardisoSolver
        self.A = sp.triu(A, format="csr").astype(np.float64)
        self.A.sort_indices()
        self.lo = PyPardisoSolver(mtype=2)
        self.lo.factorize(self.A)

    def solve(self, b):
        return self.lo.solve(self.A, np.asfortranarray(b, np.float64)).reshape(np.shape(b))

    def __del__(self):
        if hasattr(self, "lo"):
            self.lo.free_memory(everything=True)
