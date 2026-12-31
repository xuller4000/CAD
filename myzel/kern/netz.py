# Urheber: Tristan Glas, © 2026
"""Dreiecksnetze: neu vernetzen und Durchdringungen suchen (C++-Teil in netz.cpp)."""
import ctypes as ct

import numpy as np

from . import feld, lib, zeiger

_p, _i = ct.c_void_p, ct.c_int64
lib.netz_neu.restype = _p
lib.netz_neu.argtypes = [_i, _p, _i, _p, _p, ct.c_int, _p, _p, _p] + [ct.c_double] * 5
for _n in ("netz_groesse", "netz_hole"):
    getattr(lib, _n).argtypes = [_p] * (3 if _n == "netz_groesse" else 4)
lib.netz_frei.argtypes = [_p]
lib.netz_schnitte.argtypes = [_i, _p, _i, _p, _p]


def vernetze(V, F, kante, runden=5, abstand=None, eng=1.2, fein=0.5, hohl=None):
    """Gleichmäßiges Dreiecksnetz. kante: Zielkantenlänge, als Zahl oder je Punkt. abstand: (f, Ursprung, Schrittweite), dann bleiben
    die Punkte auf der Nullfläche und die Kanten werden an Radien unter kante / eng kürzer, höchstens um den Faktor fein.
    hohl: eigenes (eng, fein) für Hohlkehlen.
    Die Topologie bleibt erhalten."""
    V, F = feld(V, np.float64), feld(F, np.int64)
    L = feld(np.broadcast_to(np.asarray(kante, float), len(V)), np.float64)
    if abstand is None:
        n = f = o = None
        h = 1.0
    else:
        f, o, h = feld(abstand[0], np.float32), feld(abstand[1], np.float64), float(abstand[2])
        n = feld(f.shape, np.int32)
    z = lambda a: None if a is None else zeiger(a)  # noqa: E731
    p = lib.netz_neu(len(V), zeiger(V), len(F), zeiger(F), zeiger(L), int(runden), z(n), z(f), z(o), h, eng, fein, *(hohl or (eng, fein)))
    if not p:
        raise ValueError("Oberfläche ist nicht geschlossen oder berührt sich selbst")
    try:
        a, b = _i(), _i()
        lib.netz_groesse(p, ct.byref(a), ct.byref(b))
        V, F, L = np.empty((a.value, 3)), np.empty((b.value, 3), np.int64), np.empty(a.value)
        lib.netz_hole(p, zeiger(V), zeiger(F), zeiger(L))
    finally:
        lib.netz_frei(p)
    return V, F


def selbstschnitte(V, F):
    """Maske der Dreiecke, die sich gegenseitig durchdringen."""
    V, F = feld(V, np.float64), feld(F, np.int64)
    m = np.zeros(len(F), np.uint8)
    lib.netz_schnitte(len(V), zeiger(V), len(F), zeiger(F), zeiger(m))
    return m.astype(bool)
