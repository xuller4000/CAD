# Urheber: Tristan Glas, © 2026
"""Bindet den C++-Kern über ctypes an und baut ihn beim ersten Aufruf, falls ein Compiler da ist."""
import ctypes as ct
import os
import shutil
import subprocess
import sys
from pathlib import Path

import numpy as np

HIER = Path(__file__).parent
QUELLEN = sorted(HIER.glob("*.cpp"))
WIN = sys.platform == "win32"
LIB = HIER / ("myzelkern.dll" if WIN else "myzelkern.dylib" if sys.platform == "darwin" else "myzelkern.so")


MAC = sys.platform == "darwin"
SCHNELL = LIB.with_name(LIB.stem + "_avx2" + LIB.suffix)       # zweite Fassung im fertigen Programmpaket


def bauen(ziel=LIB, befehle=None):
    """befehle: Prozessorangabe für den Compiler, None = genau dieser Rechner."""
    try:
        import ziglang  # noqa: F401  (pip install ziglang: kompletter C++-Compiler ohne Installation)
        zig = True
    except ImportError:
        zig = False
    cc = None if WIN and zig else shutil.which("clang++") or shutil.which("g++") if WIN or MAC else shutil.which("g++") or shutil.which("clang++")
    if cc:
        cmd = [cc] + (["-march=native"] if befehle is None else befehle)
        if WIN and "g++" in Path(cc).name:                     # GCC richtet AVX-Werte auf dem Windows-Stapel nicht aus
            cmd += ["-Wa,-muse-unaligned-vector-move"]
    elif zig:
        cmd = [sys.executable, "-m", "ziglang", "c++"] + (["-mcpu=native"] if befehle is None else befehle)
    else:
        raise RuntimeError("Kein C++-Compiler gefunden. Abhilfe: pip install ziglang")
    cmd += ["-O3", "-ffast-math", "-std=c++17", "-shared", "-Wno-psabi"]
    cmd += (["-static"] if cc else []) if WIN else ["-fPIC", "-pthread"]    # GCC: Laufzeit einbinden; zig bindet sie immer ein
    cmd += ["-framework", "Accelerate", "-mmacosx-version-min=12.0"] if MAC else []
    tmp = ziel.with_name(f"{ziel.stem}_{os.getpid()}{ziel.suffix}")
    subprocess.run(cmd + [str(q) for q in QUELLEN] + ["-o", str(tmp)], check=True)
    os.replace(tmp, ziel)
    for e in (".pdb", ".lib", ".exp"):
        tmp.with_suffix(e).unlink(missing_ok=True)


def _laden():
    quellen = QUELLEN + [HIER / "kern.h"]
    if getattr(sys, "frozen", False):                          # fertiges Programm: beide Fassungen liegen bei
        k = ct.CDLL(str(LIB))
        if SCHNELL.exists() and k.mz_avx2():
            k = ct.CDLL(str(SCHNELL))
        return k
    if not LIB.exists() or LIB.stat().st_mtime < max(q.stat().st_mtime for q in quellen):
        try:
            bauen()
        except (RuntimeError, subprocess.CalledProcessError):
            if not LIB.exists():
                raise
    return ct.CDLL(str(LIB))


lib = _laden()


def zeiger(a):
    return a.ctypes.data_as(ct.c_void_p)


def feld(a, typ):
    return np.ascontiguousarray(a, typ)


lib.mz_neu.restype = ct.c_void_p
lib.mz_neu.argtypes = [ct.c_int] * 3 + [ct.c_double] * 2
lib.mz_loese.argtypes = [ct.c_void_p] * 3 + [ct.c_double, ct.c_int, ct.c_void_p]
lib.mz_param.argtypes = [ct.c_void_p, ct.c_int, ct.c_float]
lib.mz_federn.argtypes = [ct.c_void_p, ct.c_int, ct.c_void_p, ct.c_void_p]
for _n in ("mz_frei", "mz_setze", "mz_info", "mz_ke", "mz_energie", "mz_spannung", "mz_spannung_t"):
    getattr(lib, _n).argtypes = [ct.c_void_p] * {"mz_frei": 1, "mz_setze": 2, "mz_ke": 2, "mz_info": 3, "mz_spannung": 3, "mz_spannung_t": 3}.get(_n, 4)


class Loeser:
    """K(E) u = f auf einem Gitter aus n Würfelzellen der Kantenlänge h. Zellen mit E = 0 existieren nicht."""

    def __init__(self, n, h, nu):
        self.n, self.h, self.nu = tuple(int(v) for v in n), float(h), float(nu)
        self.nk = tuple(v + 1 for v in self.n)
        self._p = lib.mz_neu(*self.n, self.h, self.nu)

    def __del__(self):
        if getattr(self, "_p", None):
            lib.mz_frei(self._p)

    def federn(self, knoten, k):
        """knoten: flache Knotennummern oder (n,3) Orte in Zellen vom Gitterursprung, auch zwischen den Knoten. k: (n,3) Federsteifigkeiten in N/mm."""
        x = np.asarray(knoten)
        if x.ndim == 1:
            x = np.stack(np.unravel_index(x.astype(np.int64), self.nk), -1)
        x, k = feld(x, np.float64).reshape(-1, 3), feld(k, np.float64)
        self.feder = x, k
        lib.mz_federn(self._p, len(x), zeiger(x), zeiger(k))
        if getattr(self, "_E", None) is not None:              # der Vorkonditionierer muss die Federn kennen
            self.setze(self._E)

    def setze(self, E):
        E = feld(E, np.float32)
        assert E.shape == self.n
        self._E = E
        lib.mz_setze(self._p, zeiger(E))

    def info(self):
        z, k = (ct.c_int * 16)(), (ct.c_int * 16)()
        s = lib.mz_info(self._p, z, k)
        return list(z)[:s], list(k)[:s]

    def loese(self, f, u0=None, tol=1e-5, maxit=300):
        """f: (nx+1, ny+1, nz+1, 3). Danach self.its und self.res."""
        f = feld(f, np.float64)
        u = np.zeros_like(f) if u0 is None else feld(u0, np.float64).copy()
        r = ct.c_double()
        self.its = lib.mz_loese(self._p, zeiger(f), zeiger(u), tol, maxit, ct.byref(r))
        self.res = r.value
        return u

    def energie(self, u, v=None):
        o = np.empty(self.n, np.float32)
        lib.mz_energie(self._p, zeiger(u), zeiger(u if v is None else v), zeiger(o))
        return o

    def spannung(self, u):
        """Spannung in Zellmitte für E = 1, Reihenfolge xx yy zz xy yz zx."""
        o = np.empty(self.n + (6,), np.float32)
        lib.mz_spannung(self._p, zeiger(u), zeiger(o))
        return o

    def spannung_t(self, g):
        """Adjungierte Abbildung zu spannung(): Zellfeld (n,6) -> Knotenkräfte."""
        f = np.zeros(self.nk + (3,))
        lib.mz_spannung_t(self._p, zeiger(feld(g, np.float32)), zeiger(f))
        return f


def mises(s):
    return np.sqrt(0.5 * ((s[..., 0] - s[..., 1])**2 + (s[..., 1] - s[..., 2])**2 + (s[..., 2] - s[..., 0])**2)
                   + 3 * (s[..., 3]**2 + s[..., 4]**2 + s[..., 5]**2))


def netzabstand(dreiecke, n, o, h, band):
    """Vorzeichenbehafteter Abstand (innen negativ, auf +-band begrenzt) eines geschlossenen Netzes."""
    t, o, m = feld(dreiecke, np.float64), feld(o, np.float64), feld(n, np.int32)
    out = np.empty(tuple(n), np.float32)
    lib.geo_netzabstand(len(t), zeiger(t), zeiger(m), zeiger(o), ct.c_double(h), ct.c_double(band), zeiger(out))
    return out


def abstand(f, h):
    """Feld mit beliebiger Steigung -> Abstandsfeld mit gleicher Nullfläche."""
    f = np.array(f, np.float32, order="C")
    m = feld(f.shape, np.int32)
    lib.geo_abstand(zeiger(m), ct.c_double(h), zeiger(f))
    return f


def straenge(seg, P, R, n, o, h, band):
    """Abstandsfeld von Strängen und Nummer des nächsten Strangknotens (-1 außerhalb des Bands)."""
    seg, P, R, o, m = feld(seg, np.int32), feld(P, np.float64), feld(R, np.float64), feld(o, np.float64), feld(n, np.int32)
    f, l = np.empty(tuple(n), np.float32), np.empty(tuple(n), np.int32)
    lib.geo_straenge(len(seg), zeiger(seg), zeiger(P), zeiger(R), zeiger(m), zeiger(o), ct.c_double(h), ct.c_double(band), zeiger(f), zeiger(l))
    return f, l


lib.opt_mma.restype = ct.c_double


class MMA:
    """Method of Moving Asymptotes für x in [xl, xu]."""

    def __init__(self, xl, xu):
        self.xl, self.xu = feld(xl, np.float32), feld(xu, np.float32)
        self.a, self.b, self.lo, self.up = (np.zeros_like(self.xl) for _ in range(4))
        self.it = 0

    def schritt(self, x, df, g, dg, move=0.2):
        x = np.array(x, np.float32)
        df, dg, g = feld(df, np.float32), feld(dg, np.float32), feld(g, np.float64)
        ch = lib.opt_mma(ct.c_int64(len(x)), len(g), self.it, ct.c_double(move), *map(zeiger, (
            x, self.a, self.b, self.lo, self.up, df, g, dg, self.xl, self.xu)))
        self.it += 1
        return x, ch
lib.fr_neu.restype = ct.c_void_p
lib.fr_neu.argtypes = [ct.c_int64, ct.c_void_p, ct.c_double, ct.c_double]
lib.fr_frei.argtypes = [ct.c_void_p]
lib.fr_fall.argtypes = [ct.c_void_p, ct.c_int64, ct.c_void_p, ct.c_int, ct.c_double, ct.c_void_p]
lib.fr_hoch.argtypes = [ct.c_int, ct.c_int, ct.c_void_p, ct.c_double, ct.c_double, ct.c_void_p]
lib.fr_abtrag.argtypes = [ct.c_int, ct.c_int, ct.c_void_p] + [ct.c_double] * 3 + [ct.c_int64, ct.c_void_p, ct.c_int, ct.c_double, ct.c_int, ct.c_void_p, ct.c_void_p]
lib.fr_duenn.argtypes = [ct.c_int64, ct.c_void_p, ct.c_double, ct.c_int64, ct.c_void_p]
lib.fr_duenn.restype = ct.c_int64
