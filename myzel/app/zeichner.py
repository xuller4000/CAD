# Urheber: Tristan Glas, © 2026
"""Bilder vom Wachsen: jede gezeigte Form trägt je Punkt, wie weit die Fläche seit dem vorigen Bild gewandert ist, dazu die Haut dessen, was ganz wegfiel."""
import base64
import gzip
import json
import os
import threading
import time
import traceback
from pathlib import Path

import numpy as np
from scipy.ndimage import map_coordinates


def b64(a, typ):
    return base64.b64encode(np.ascontiguousarray(a, typ).tobytes()).decode()


def _lies(f, o, h, X):
    return map_coordinates(f, ((X - o) / h).T, order=1, mode="nearest", prefilter=False)


def wanderung(bild, X, grenze):
    """Abstand der Punkte X zur Fläche von bild = (Feld, Ursprung, h, ...) in mm, außen positiv, auf +-grenze gekappt.

    Durch das Gefälle geteilt, damit auch Dichtefelder ohne echte Abstände passen."""
    f, o, h = bild[:3]
    d = _lies(f, o, h, X)
    g2 = sum((_lies(f, o, h, X + e) - _lies(f, o, h, X - e))**2 for e in 0.5 * h * np.eye(3))
    return np.clip(d / np.maximum(np.sqrt(g2) / h, 0.15), -grenze, grenze)


def _fuellung(f, h):
    return np.clip(0.5 - f / h, 0, 1)


def unterschied(neu, alt):
    """(Volumen neu, dazugekommen, weggefallen) in mm³. Bilder sind (Feld, Ursprung, h, Rechenweite).

    Die Füllung einer Zelle folgt der Rechenweite: Dichtefelder enden bei ihrer halben Weite, mit der Weite eines
    ausgedünnten Rasters gemessen wäre jede leere Zelle noch zu einem Viertel voll."""
    f, o, h, w = neu
    a = _fuellung(f, w)
    if alt is None:
        return float(a.sum()) * h**3, None, None
    if alt[0].shape == f.shape and alt[2] == h and np.allclose(alt[1], o):
        b = _fuellung(alt[0], alt[3])
    else:                                                       # anderes Raster: Zelle für Zelle nachschlagen
        x = [(o[k] + h * np.arange(f.shape[k]) - alt[1][k]) / alt[2] for k in range(3)]
        b = _fuellung(map_coordinates(alt[0], np.meshgrid(*x, indexing="ij"), order=1, mode="nearest", prefilter=False), alt[3])
    d = a - b
    d[np.abs(d) < 0.04] = 0                                     # Rauschen vom Umrastern
    return float(a.sum()) * h**3, float(np.maximum(d, 0).sum()) * h**3, float(np.maximum(-d, 0).sum()) * h**3


def _haut(V, F, d=None, dm=1.0):
    """Netz knapp verpackt: Lage auf 16 Bit, Wanderung auf 8 Bit."""
    k, F = np.unique(F, return_inverse=True)
    V = V[k]
    lo = V.min(0)
    s = max(float((V.max(0) - lo).max()), 1e-9) / 65535
    aus = dict(o=lo.tolist(), s=s, p=b64(np.rint((V - lo) / s), "<u2"), i=b64(F.ravel(), "<u4"))
    if d is not None:
        aus["d"] = b64(np.rint(d[k] / dm * 127), "i1")
    return aus


class Zeichner:
    """Zeichnet nebenher im eigenen Faden. Kommt die Rechnung schneller voran, zählt der neueste Stand: verloren geht nichts,
    weil jedes Bild mit dem zuletzt gezeigten verglichen wird."""

    def __init__(self, ordner, sag, zellen=2.0e6, pause=0.5):
        self.ordner, self.sag, self.zellen, self.pause = Path(ordner), sag, zellen, pause
        self.ordner.mkdir(parents=True, exist_ok=True)
        self.nr, self.alt, self.wartet, self.ende = 0, None, None, False
        self.neu = threading.Condition()
        self.faden = threading.Thread(target=self._laufe, daemon=True)
        self.faden.start()

    def zeige(self, f, o, h, auf, was=""):
        """Kehrt sofort zurück; f wird kopiert."""
        s = max(1, int(np.ceil((np.prod(f.shape) / self.zellen)**(1 / 3) - 0.15)))
        w, voll = float(h), float(_fuellung(np.asarray(f, np.float32), h).sum(dtype=float)) * float(h)**3      # Masse aus allen Zellen, nicht nur den gezeigten
        f = np.array(f[::s, ::s, ::s], np.float32)
        h = w * s
        with self.neu:
            self.wartet = np.clip(f, -4 * h, 4 * h, out=f), np.asarray(o, float), h, w, voll, auf, was
            self.neu.notify()

    def fertig(self, warte=60):
        with self.neu:
            self.ende = True
            self.neu.notify()
        self.faden.join(warte)

    def _laufe(self):
        while True:
            with self.neu:
                while self.wartet is None and not self.ende:
                    self.neu.wait()
                if self.wartet is None:
                    return
                b, self.wartet = self.wartet, None
            t0 = time.time()
            try:
                self._zeichne(*b)
            except Exception:                                   # ein fehlendes Bild darf die Rechnung nie aufhalten
                traceback.print_exc()
            if not self.ende:
                time.sleep(max(0.0, self.pause - (time.time() - t0)))

    def _zeichne(self, f, o, h, w, voll, auf, was):
        from .. import flaeche
        if not (f < 0).any() or not (f > 0).any():
            return
        V, F = flaeche.dreiecke(f, o, h, groesste=False, ausweichen=False)
        bild, m, dm = (f, o, h, w), getattr(auf, "m", 1.0), 2 * h
        _, plus, minus = unterschied(bild, self.alt and self.alt[0])
        aus = dict(dm=dm * m)
        if self.alt is None:
            aus["neu"] = _haut(auf.global_(V), F)
        else:
            d = wanderung(self.alt[0], V, dm)
            _, W, G = self.alt
            weg = wanderung(bild, W, dm) > 0.5 * dm              # mehr als eine Zelle: ein Strang ist fort, nicht nur dünner
            G = G[weg[G].all(1)]
            if np.abs(d).max(initial=0) < 0.01 * h and not len(G):
                return                                          # nichts geschehen
            aus["neu"] = _haut(auf.global_(V), F, d, dm)
            if len(G):
                aus["weg"] = _haut(auf.global_(W), G)
        self.alt = bild, V, F
        self.nr += 1
        tmp = self.ordner / f"{self.nr}.neu"
        tmp.write_bytes(gzip.compress(json.dumps(aus).encode(), 1))
        os.replace(tmp, self.ordner / f"{self.nr}.json.gz")
        g = 1e3 * auf.werkstoff["rho"]
        self.sag(vorschau=dict(nr=self.nr, was=was, masse=round(voll * g, 3), plus=None if plus is None else round(plus * g, 3), minus=None if minus is None else round(minus * g, 3)))
