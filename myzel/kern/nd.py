# Urheber: Tristan Glas, © 2026
"""Mehrkernige Bausteine mit den Namen und Ergebnissen von scipy.ndimage."""
import ctypes as ct

import numpy as np
from scipy import ndimage

from . import feld, lib, zeiger

_p, _d, _i = ct.c_void_p, ct.c_double, ct.c_int
for _n, _a in dict(flt_gauss_f=[_p] * 3 + [_d] * 2, flt_gauss_d=[_p] * 3 + [_d] * 2, flt_extrem=[_p] * 3 + [_i] * 2, flt_spline=[_p] * 3,
                   flt_lies=[_p, _p, ct.c_int64, _p, _p, _d, _i, _p], flt_prisma=[_p, _p, _d, _p, _p, _d, _d, _d, _p],
                   flt_kehle=[_p] * 3 + [_d, _d, _i, _d, _p], flt_edt=[_p] * 3, flt_umgittern=[_p, _p, _p, _d, _p, _p, _d, _i, _p]).items():
    getattr(lib, _n).argtypes = _a


def _form(a):
    return feld(a.shape, np.int32)


def gaussian_filter(a, sigma, truncate=4.0):
    a = np.asarray(a)
    if a.ndim != 3 or np.ndim(sigma):
        return ndimage.gaussian_filter(a, sigma, truncate=truncate)
    a = feld(a, np.float32 if a.dtype == np.float32 else np.float64)
    if sigma <= 1e-15:
        return a.copy()
    out, n = np.empty_like(a), _form(a)
    (lib.flt_gauss_f if a.dtype == np.float32 else lib.flt_gauss_d)(zeiger(n), zeiger(a), zeiger(out), sigma, truncate)
    return out


def _extrem(a, size, vz):
    a = feld(a, np.float32)
    out, n = np.empty_like(a), _form(a)
    if a.ndim != 3 or size % 2 == 0:
        raise ValueError("nur 3D-Felder und ungerade Fenster")
    lib.flt_extrem(zeiger(n), zeiger(a), zeiger(out), size, vz)
    return out


def minimum_filter(a, size):
    return _extrem(a, size, 1)


def maximum_filter(a, size):
    return _extrem(a, size, -1)


def spline_filter(a):
    a = feld(a, np.float32)
    out, n = np.empty_like(a), _form(a)
    lib.flt_spline(zeiger(n), zeiger(a), zeiger(out))
    return out


def lies(f, X, o=(0, 0, 0), h=1.0, ordnung=1):
    """Feld f (Ursprung o, Schrittweite h) an den Punkten X (..., 3). ordnung 3 erwartet Koeffizienten aus spline_filter."""
    f, X, o = feld(f, np.float32), feld(X, np.float64), feld(o, np.float64)
    out, n = np.empty(X.shape[:-1], np.float32), _form(f)
    lib.flt_lies(zeiger(n), zeiger(f), X.size // 3, zeiger(X), zeiger(o), h, ordnung, zeiger(out))
    return out


class Gitter:
    """Regelmäßiges Punktgitter o + h * (i, j, k)."""

    def __init__(self, o, h, n):
        self.o, self.h, self.n = np.asarray(o, float), float(h), tuple(int(v) for v in n)

    def punkte(self, maske):
        return self.o + self.h * np.argwhere(maske)


def prisma(G, p, a, R, L, rund=0.0):
    """Abstand zu einem Zylinder (Mitte p, Achse a) auf dem Gitter G."""
    n, o, p, a = feld(G.n, np.int32), feld(G.o, np.float64), feld(p, np.float64), feld(a, np.float64)
    out = np.empty(G.n, np.float32)
    lib.flt_prisma(zeiger(n), zeiger(o), G.h, zeiger(p), zeiger(a), R, L, rund, zeiger(out))
    return out


def umgittern(f, o, h, G, ordnung):
    """Feld f (Ursprung o, Schrittweite h) auf das Gitter G lesen."""
    f, o, n, m, v = feld(f, np.float32), feld(o, np.float64), _form(f), feld(G.n, np.int32), feld(G.o, np.float64)
    out = np.empty(G.n, np.float32)
    lib.flt_umgittern(zeiger(n), zeiger(f), zeiger(o), h, zeiger(m), zeiger(v), G.h, ordnung, zeiger(out))
    return out


def kehle(a, b, r, h=0.0, winkel=False, vz=1.0):
    a, b = feld(a, np.float32), feld(b, np.float32)
    assert a.shape == b.shape and a.ndim == 3
    out, n = np.empty_like(a), _form(a)
    lib.flt_kehle(zeiger(n), zeiger(a), zeiger(b), r, h, int(winkel), vz, zeiger(out))
    return out


def abstand_zu(maske):
    """Abstand jeder Zelle zur nächsten gesetzten Zelle, in Zellen (entspricht distance_transform_edt(~maske))."""
    m = feld(maske, np.uint8)
    out, n = np.empty(m.shape, np.float32), _form(m)
    lib.flt_edt(zeiger(n), zeiger(m), zeiger(out))
    return out
