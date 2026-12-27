# Urheber: Tristan Glas, © 2026
"""Bilder des Bauteils für den Bericht, ohne Fenster und Grafikkarte: Parallelprojektion, Farbe nach Auslastung, Schattierung."""
import ctypes as ct

import numpy as np

from .kern import feld, lib, zeiger

lib.mz_bild.argtypes = [ct.c_int64, ct.c_void_p, ct.c_void_p, ct.c_void_p, ct.c_int32, ct.c_int32, ct.c_void_p, ct.c_void_p, ct.c_void_p]
ANSICHTEN = {                                                   # Name: (Blickrichtung ins Bild, oben), wie in der App in den Achsen der STEP-Datei
    "Vorn": ((0, 1, 0), (0, 0, 1)), "Hinten": ((0, -1, 0), (0, 0, 1)), "Links": ((1, 0, 0), (0, 0, 1)), "Rechts": ((-1, 0, 0), (0, 0, 1)),
    "Oben": ((0, 0, -1), (0, 1, 0)), "Unten": ((0, 0, 1), (0, 1, 0)), "Schräg vorn": ((-1, 1, -0.8), (0, 0, 1)), "Schräg hinten": ((1, -1, -0.8), (0, 0, 1))}
GRAU = np.array([0.80, 0.82, 0.86])


def farbe(x):
    """Farbskala Turbo (A. Mikhailov, Google, Apache 2.0) für x von 0 bis 1, darüber Violett."""
    x = np.asarray(x, float)
    t = np.clip(x, 0, 1)[..., None]
    v = np.concatenate([t**k for k in range(6)], -1)
    k = np.array([[0.13572138, 4.61539260, -42.66032258, 132.13108234, -152.94239396, 59.28637943], [0.09140261, 2.19418839, 4.84296658, -14.18503333, 4.27729857, 2.82956604],
                  [0.10667330, 12.64194608, -60.58204836, 110.36276771, -89.90310912, 27.34824973]])
    return np.where(x[..., None] > 1.0005, [0.72, 0.0, 0.62], np.clip(v @ k.T, 0, 1))


def achsen(blick, oben):
    """Bildachsen (rechts, oben, zum Betrachter) als Zeilen."""
    z = -np.asarray(blick, float)
    z /= np.linalg.norm(z)
    x = np.cross(oben, z)
    x /= np.linalg.norm(x)
    return np.array([x, np.cross(z, x), z])


class Netzbild:
    """V: Punkte, F: Dreiecke nach außen orientiert, w: Auslastung je Punkt oder None für einfarbig."""

    def __init__(self, V, F, w=None):
        self.V, self.F, self.w = np.asarray(V, float), np.asarray(F), None if w is None else np.asarray(w, float)
        n = np.cross(self.V[F[:, 1]] - self.V[F[:, 0]], self.V[F[:, 2]] - self.V[F[:, 0]])
        self.nor = np.stack([np.bincount(F.ravel(), np.repeat(n[:, k], 3), len(V)) for k in range(3)], 1)
        self.nor /= np.maximum(np.linalg.norm(self.nor, axis=1), 1e-30)[:, None]

    def rahmen(self, blick, oben):
        """Mitte und Breite x Höhe (mm) des Teils in dieser Ansicht."""
        q = self.V @ achsen(blick, oben).T
        return (q.min(0) + q.max(0)) / 2 @ achsen(blick, oben), np.ptp(q, axis=0)[:2]

    def zeichne(self, blick, oben, mitte, breite, punkte, fein=2):
        """Bildausschnitt um mitte (mm), breite in mm, punkte = (Breite, Höhe). Rückgabe: (Pillow-Bild, Abbildung mm -> Bildpunkt mit Tiefe, Tiefenspeicher)."""
        from PIL import Image
        A, (b, h) = achsen(blick, oben), (int(punkte[0]) * fein, int(punkte[1]) * fein)
        m = b / breite
        ab = lambda X: ((np.asarray(X, float) - mitte) @ A.T) * [m, -m, m] + [b / 2, h / 2, 0]  # noqa: E731
        P, N = ab(self.V)[self.F], (self.nor @ A.T)[self.F]
        W = np.zeros(self.F.shape) if self.w is None else self.w[self.F]
        innen = (P[..., 0].max(1) > 0) & (P[..., 0].min(1) < b) & (P[..., 1].max(1) > 0) & (P[..., 1].min(1) < h)
        P, N, W = (feld(q[innen], np.float32) for q in (P, N, W))
        z, nor, wert = np.full((h, b), -1e30, np.float32), np.zeros((h, b, 3), np.float32), np.zeros((h, b), np.float32)
        lib.mz_bild(len(P), zeiger(P), zeiger(N), zeiger(W), b, h, zeiger(z), zeiger(nor), zeiger(wert))
        da = z > -1e29
        nor /= np.maximum(np.linalg.norm(nor, axis=-1), 1e-9)[..., None]
        licht = np.array([-0.35, 0.55, 0.76])
        hell = 0.62 + 0.38 * np.clip(nor @ licht, 0, 1) + 0.10 * np.clip(2 * (nor @ licht) * nor[..., 2] - licht[2], 0, 1)**12
        c = (GRAU if self.w is None else farbe(wert)) * hell[..., None]
        c = np.where(da[..., None], np.clip(c, 0, 1), 1.0)
        bild = Image.fromarray((c * 255 + 0.5).astype(np.uint8))
        klein = bild.resize((b // fein, h // fein), Image.LANCZOS) if fein > 1 else bild
        return klein, lambda X: ab(X) / [fein, fein, 1], (z, fein)


def sichtbar(ab, tiefe, X, luft):
    """Ist der Punkt X im Bild zu sehen? luft: Toleranz in mm mal Bildmaßstab."""
    z, fein = tiefe
    x, y, t = ab(X)
    i, j = int(y * fein), int(x * fein)
    return 0 <= i < z.shape[0] and 0 <= j < z.shape[1] and t >= z[i, j] - luft
