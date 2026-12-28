# Urheber: Tristan Glas, © 2026
"""Fräsprogramme für das Teil und für Formhälften: Schruppen, Planflächen, Bohrungen, Schlichten, dazu eine eigene Abtragsimulation.

Jede Werkzeugbahn kommt aus dem exakten Fall des Fräsers auf die Dreiecke (kern/fraes.cpp). Das fertige Programm wird danach als Text wieder
eingelesen und an einem Höhenfeld nachgefahren: Eilgang im Material, Verletzung der Kontur und stehen gebliebenes Material fallen dort auf.

Das Teil hängt beim Fräsen an Stegen in einem Rahmen aus dem Rohteil. Erst kommt die Oberseite, dann wird um die X-Achse gewendet.
Nullpunkt ist in jeder Aufspannung die Mitte der Rohteiloberseite.

Quellen: [H] Hartner, Katalog Fräser 2022, Technischer Teil S. 142 (TF 100: Nuten, Schruppen, Schlichten je Werkstoff und Durchmesser) und S. 144
(Radiusfräser); Zustellung dort: Nuten ap 0,5 bis 1 D, Schruppen ae 0,4 bis 0,9 D; Auskraglänge 3 bis 5 D: 80 %, darüber 60 % von vc und fz. Ohne Buchstaben Annahme."""
import json
import re
from pathlib import Path
from types import SimpleNamespace

import manifold3d as mf
import numpy as np
from scipy import ndimage
from scipy.spatial import ConvexHull
from skimage import measure

from . import fertigung, gussform, kern

DURCH = (3.0, 6.0, 8.0, 10.0, 12.0, 16.0, 20.0)                 # Durchmesser zu den Zahnvorschüben
_A, _B, _C, _D, _E, _F = (.02, .04, .055, .07, .085, .1, .12), (.02, .04, .05, .065, .08, .095, .11), (.018, .035, .045, .06, .07, .09, .1), (.016, .03, .04, .055, .065, .08, .095), (.015, .03, .04, .05, .06, .07, .09), (.015, .025, .035, .045, .05, .065, .08)
_K, _L = (.03, .04, .045, .05, .07, .1, .12), (.025, .03, .04, .045, .05, .07, .1)
# vc in m/min für Nuten, Schruppen, Schlichten, Kugel; dazu die Zahnvorschübe; Zähne am Schaftfräser; Zustellung in Durchmessern
SCHNITT = dict(
    stahl=((180, 200, 280, 300), (_C, _A, _D, _K), 4, 0.5), stahl_mittel=((160, 180, 220, 300), (_C, _A, _D, _K), 4, 0.5), stahl_fest=((135, 160, 200, 280), (_D, _B, _E, _K), 4, 0.5),
    rostfrei=((80, 120, 140, 180), (_F, _D, _E, _L), 4, 0.5), titan=((60, 90, 130, 150), (_F, _D, _D, _L), 4, 0.5),
    guss=((160, 180, 220, 300), (_B, _A, _C, _K), 4, 0.5), guss_fest=((140, 160, 200, 230), (_D, _B, _C, _K), 4, 0.5),
    al=((500, 600, 1000, 350), (_B, _A, _C, _K), 3, 0.7), alguss=((230, 280, 350, 350), (_D, _B, _C, _K), 3, 0.7), mg=((180, 220, 280, 280), (_D, _B, _C, _K), 3, 0.7),
    cu=((250, 300, 400, 400), (_F, _D, _D, _K), 3, 0.5), kunststoff=((230, 280, 350, 350), (_B, _A, _C, _K), 3, 1.0))      # [H], Kunststoff wie Aluminiumguss: Annahme
SAETZE = dict(stahlguss="stahl_mittel", rostfrei="rostfrei", metalldruck="rostfrei", titan="titan", al="al", alguss="alguss", alsi_druck="alguss", mg="mg", cu="cu", pa12="kunststoff", kunststoff="kunststoff")
SORTIMENT = (20.0, 16.0, 12.0, 10.0, 8.0, 6.0, 5.0, 4.0, 3.0)
STEUERUNGEN = [("iso", "Fanuc, Haas, LinuxCNC, Mach3", "nc"), ("siemens", "Siemens Sinumerik", "mpf"), ("heidenhain", "Heidenhain Klartext", "h"), ("grbl", "GRBL, Estlcam (eine Datei je Werkzeug)", "nc")]
AUF = 0.3                                                       # Aufmaß nach dem Schruppen, mm
LUFT = 5.0                                                      # Sicherheitsebene über dem Rohteil, mm
EILGANG = 8000.0                                                # mm/min, nur für die Zeit
MARGE = 1.0                                                     # Rohteil über und unter dem Teil, mm
RAUHEIT = dict(grob=0.035, normal=0.02, fein=0.006)              # Rillentiefe beim Schlichten, mm


def schnitt(w):
    """Schnittwertsatz zum Werkstoff."""
    g, Rm = w.get("gruppe"), w.get("Rm") or 0
    if g in ("gjs", "gjl", "gjm"):
        return SCHNITT["guss_fest" if Rm > 650 else "guss"]
    if g == "stahl" or g not in SAETZE:
        return SCHNITT["stahl" if Rm <= 850 else "stahl_mittel" if Rm <= 1200 else "stahl_fest"]
    return SCHNITT[SAETZE[g]]


class Halde:
    """Dreiecksnetz, auf das Fräser fallen."""

    def __init__(self, tri, boden):
        self.t = np.ascontiguousarray(tri, np.float64).reshape(-1, 9)
        g = float(np.clip(np.sqrt(np.prod(np.ptp(self.t.reshape(-1, 3)[:, :2], axis=0)) / max(len(self.t), 1)) * 1.5, 0.4, 8.0))
        self.p = kern.lib.fr_neu(len(self.t), kern.zeiger(self.t), g, float(boden))

    def __del__(self):
        if getattr(self, "p", None):
            kern.lib.fr_frei(self.p)

    def fall(self, xy, R, kugel):
        xy = np.ascontiguousarray(xy, np.float64).reshape(-1, 2)
        z = np.empty(len(xy))
        kern.lib.fr_fall(self.p, len(xy), kern.zeiger(xy), int(kugel), float(R), kern.zeiger(z))
        return z


def duenn(P, tol=0.004, weit=400):
    P = np.ascontiguousarray(P, np.float64)
    i = np.empty(len(P) + 1, np.int64)
    return i[:kern.lib.fr_duenn(len(P), kern.zeiger(P), float(tol), int(weit), kern.zeiger(i))].copy()


def hoch(H, h, r):
    H = np.ascontiguousarray(H, np.float32)
    a = np.empty_like(H)
    kern.lib.fr_hoch(*H.shape, kern.zeiger(H), float(h), float(r), kern.zeiger(a))
    return a


def abtrag(H, o, h, P, R, kugel, pruefen=False):
    """Material im Höhenfeld H (float32, wird geändert) längs der Bahn abtragen. Rückgabe: Volumen und Eindringtiefe je Strecke."""
    P = np.ascontiguousarray(P, np.float64)
    v, t = np.zeros(max(len(P) - 1, 1)), np.zeros(max(len(P) - 1, 1))
    kern.lib.fr_abtrag(*H.shape, kern.zeiger(H), float(o[0]), float(o[1]), float(h), len(P), kern.zeiger(P), int(kugel), float(R), int(pruefen), kern.zeiger(v), kern.zeiger(t))
    return v[:len(P) - 1], t[:len(P) - 1]


def _strecken(maske):
    """Anfang und Ende (einschließlich) der zusammenhängenden Stücke einer Reihe."""
    d = np.diff(np.concatenate([[0], maske.view(np.int8), [0]]))
    return np.c_[np.nonzero(d == 1)[0], np.nonzero(d == -1)[0] - 1]


def _teilen(P, weit):
    """Linie in Stücke von höchstens weit teilen."""
    P = np.asarray(P, float)
    if len(P) < 2:
        return P
    n = np.maximum(1, np.ceil(np.linalg.norm(np.diff(P, axis=0), axis=1) / weit).astype(int))
    i = np.repeat(np.arange(len(n)), n)
    f = (np.arange(len(i)) - np.repeat(np.cumsum(n) - n, n)) / n[i]
    return np.vstack([P[i] + f[:, None] * (P[i + 1] - P[i]), P[-1:]])


class Spannung:
    """Eine Aufspannung: Modell in Maschinenlage (z = Werkzeugachse, 0 = Rohteiloberseite), Rohteil als Höhenfeld, Arbeitsgänge."""

    def __init__(self, name, modell, teil, lo, hi, h, satz, wahl, melde, tiefste=None, S=None, nur=None):
        """modell: Manifold, das nicht verletzt werden darf (Teil, Stege, Rahmen). teil: nur das Teil. tiefste(x, y): so tief geht es in dieser Aufspannung."""
        self.name, self.lo, self.hi, self.h, self.satz, self.wahl, self.melde = name, np.asarray(lo, float), np.asarray(hi, float), h, satz, wahl, melde
        n = np.ceil((self.hi[:2] - self.lo[:2]) / h).astype(int) + 1
        self.o, self.n = self.lo[:2], n
        self.x, self.y = self.o[0] + h * np.arange(n[0]), self.o[1] + h * np.arange(n[1])
        X, Y = np.meshgrid(self.x, self.y, indexing="ij")
        self.XY = np.c_[X.ravel(), Y.ravel()]
        V, F = gussform.netz(modell)
        self.halde = Halde(V[F], self.lo[2])
        V, F = gussform.netz(teil)
        self.teilhalde = Halde(V[F], self.lo[2] - 100)
        self.boden = np.full(X.shape, self.lo[2]) if tiefste is None else np.maximum(tiefste(X, Y), self.lo[2])
        self.tiefste = tiefste or (lambda x, y: np.full(np.shape(x), self.lo[2]))
        self.S = np.zeros(X.shape, np.float32) if S is None else S.astype(np.float32).copy()
        self.S0 = self.S.copy()
        self.H = self.halde.fall(self.XY, 1e-6, False).reshape(X.shape)
        self.T = self.teilhalde.fall(self.XY, 1e-6, False).reshape(X.shape)
        self.ziel = (self.T > self.boden + 0.02) & (self.T >= self.H - 0.02)      # hier entsteht eine Fläche des Teils
        self.nur, self.plan = None, np.zeros(tuple(n), bool)
        if nur is not None:                                     # nur diese Stellen fehlen noch
            nur = hoch(nur, h, 1.0)
            self.ziel &= nur > 0
            self.nur = hoch(nur, h, 14.0) > 0
        self.gaenge, self.werkzeuge, self.karten = [], [], {}
        self.null, self.winkel = 0.0, None

    # --- Werkzeuge ---

    def werkzeug(self, art, D):
        for w in self.werkzeuge:
            if w["art"] == art and w["D"] == D:
                return w
        vc, fz, z, ap = self.satz
        nmax, vmax = float(self.wahl.get("drehzahl") or 12000), float(self.wahl.get("vorschub") or 5000)
        fall = dict(schaft=(0, 1, 2), kugel=(3, 3, 3), bohrer=(0, 0, 0))[art]
        z = 2 if art != "schaft" else z
        def satz(i):                                             # noqa: E306
            n = min(nmax, 1000 * vc[i] * (0.4 if art == "bohrer" else 1) / (np.pi * D))
            return n, min(vmax, n * z * float(np.interp(D, DURCH, fz[i])) * (0.6 if art == "bohrer" else 1))
        n = satz(fall[1])[0]
        w = dict(nr=len(self.werkzeuge) + 1, art=art, D=D, zaehne=z, n=round(n / 10) * 10, nut=satz(fall[0]), schrupp=satz(fall[1]), schlicht=satz(fall[2]), ap=ap * D, frei=0.0)
        self.werkzeuge.append(w)
        return w

    def karte(self, D, kugel, auf=0.0):
        """Tiefste erlaubte Lage der Fräserspitze an jedem Gitterpunkt."""
        k = D, kugel, auf
        if k not in self.karten:
            z = self.halde.fall(self.XY, D / 2 + auf, kugel).reshape(self.n) + (2 * auf if kugel else auf)
            self.karten[k] = np.maximum(z, self.boden + auf)
        return self.karten[k]

    def tief(self, xy, D, kugel, auf=0.0):
        """Dasselbe an beliebigen Punkten."""
        xy = np.asarray(xy, float).reshape(-1, 2)
        return np.maximum(self.halde.fall(xy, D / 2 + auf, kugel) + (2 * auf if kugel else auf), self.tiefste(xy[:, 0], xy[:, 1]) + auf)

    def ij(self, xy):
        q = np.rint((np.asarray(xy) - self.o) / self.h).astype(int)
        return np.clip(q[..., 0], 0, self.n[0] - 1), np.clip(q[..., 1], 0, self.n[1] - 1)

    # --- Bahnen zu einem Arbeitsgang verbinden ---

    def gang(self, name, w, bahnen, vorschub, kugel=False, nah=None):
        """bahnen: Liste von n x 3, jede beginnt mit freiem Eintauchen von oben. nah: so weit darf unten verbunden werden."""
        bahnen = [b for b in bahnen if len(b) > 1]
        if not bahnen:
            return None
        R = w["D"] / 2
        frei = hoch(self.S, self.h, R + self.h)
        teile, eil = [], []
        zuletzt = None
        for b in bahnen:
            if zuletzt is not None and nah and np.linalg.norm(b[0, :2] - zuletzt[:2]) <= nah:
                q = _teilen(np.array([zuletzt[:2], b[0, :2]]), 0.5 * self.h)
                z = ndimage.maximum_filter1d(np.maximum(self.tief(q, w["D"], kugel), min(zuletzt[2], b[0, 2])), 3, mode="nearest") + 0.02      # zwischen zwei Punkten kann eine Kante liegen
                if z.max() <= max(zuletzt[2], b[0, 2]) + 3:
                    v = self._kanten(np.vstack([zuletzt, np.c_[q, z][1:-1], b[:1]]), np.zeros(len(q), int), self.h)[0][1:-1]
                    teile.append(np.vstack([v, b]))
                    eil.append(np.zeros(len(v) + len(b), bool))
                    zuletzt = b[-1]
                    continue
            i, j = self.ij(b[0, :2])
            z = min(LUFT, max(float(frei[i, j]) + 1.0, b[0, 2] + 0.5))
            kopf = [] if zuletzt is None else [(*zuletzt[:2], LUFT)]
            teile.append(np.vstack([np.array(kopf + [(*b[0, :2], LUFT), (*b[0, :2], z)]), b]))
            e = np.zeros(len(teile[-1]), bool)
            e[:len(kopf) + 2] = True
            eil.append(e)
            zuletzt = b[-1]
        P, E = np.vstack(teile + [np.array([(*zuletzt[:2], LUFT)])]), np.concatenate(eil + [np.array([True])])
        return self._bewerte(name, w, P, E, vorschub, kugel)

    def _bewerte(self, name, w, P, E, vorschub, kugel):
        """Abtrag mitrechnen, Vorschub nach Eingriff setzen, Bahn ausdünnen, freie Länge des Fräsers bestimmen."""
        R = w["D"] / 2
        # Halter: um den Fräser herum darf in der Höhe der freien Länge nichts stehen
        grob = max(1, int(round(2.0 / self.h)))
        g = self.S[:self.S.shape[0] // grob * grob, :self.S.shape[1] // grob * grob].reshape(self.S.shape[0] // grob, grob, -1, grob).max((1, 3))
        halter = hoch(g, grob * self.h, max(1.6 * w["D"], 20.0) + 2)
        i = np.clip(np.rint((P[:, :2] - self.o) / (grob * self.h)).astype(int), 0, np.array(halter.shape) - 1)
        frei = float((halter[i[:, 0], i[:, 1]] - P[:, 2]).max()) + 2
        w["frei"] = max(w["frei"], frei)
        lang = 1.0 if frei <= 3 * w["D"] else 0.8 if frei <= 5 * w["D"] else 0.6      # weit ausgespannt: vc und fz zurück [H]
        tab, nut = (w[vorschub][0] * lang, w[vorschub][1] * lang**2), w["nut"][1] * lang**2
        F = np.full(len(P), tab[1])
        if vorschub == "schrupp":                               # lange Züge stückeln, damit jeder Abschnitt seinen Vorschub bekommt
            n = np.maximum(1, np.ceil(np.linalg.norm(np.diff(P, axis=0), axis=1) / (0.5 * w["D"])).astype(int))
            n[E[1:]] = 1
            i = np.repeat(np.arange(len(n)), n)
            f = (np.arange(len(i)) - np.repeat(np.cumsum(n) - n, n) + 1) / n[i]
            P, E = np.vstack([P[:1], P[i] + f[:, None] * (P[i + 1] - P[i])]), np.concatenate([E[:1], E[i + 1]])
        v, tiefe = np.zeros(len(P) - 1), np.zeros(len(P) - 1)
        a = 0                                                   # Eilgänge nur prüfen, Vorschübe tragen ab
        wechsel = np.nonzero(np.diff(E[1:].astype(np.int8)))[0] + 1
        for b in [*wechsel, len(P) - 1]:
            v[a:b], tiefe[a:b] = abtrag(self.S, self.o, self.h, P[a:b + 1], R, kugel, bool(E[a + 1]))
            a = b
        L = np.linalg.norm(np.diff(P, axis=0), axis=1)
        if vorschub == "schrupp":
            quer = v / np.maximum(L * w["ap"], 1e-9) / w["D"]   # Eingriffsbreite im Verhältnis zum Durchmesser
            F = np.concatenate([[tab[1]], np.where(quer > 0.62, nut, np.where(v < 1e-3, min(3 * tab[1], 5000), tab[1]))])
        runter = np.concatenate([[0], np.diff(P[:, 2])]) < -0.6 * np.concatenate([[1], np.maximum(np.linalg.norm(np.diff(P[:, :2], axis=0), axis=1), 1e-9)])
        F = np.where(runter & ~E, np.minimum(F, 0.35 * nut), F)      # steil abwärts schneidet die Mitte mit
        F = np.where(E, 0, np.maximum(1, np.round(F)))
        halt = [0]
        grenzen = np.nonzero(np.diff(F[1:]))[0] + 1
        a = 0
        for b in [*grenzen, len(P) - 1]:
            if b > a:
                halt.extend((a + (duenn(P[a:b + 1]) if not E[b] else np.arange(b - a + 1)))[1:].tolist())
            a = b
        halt = np.array(halt)
        g = dict(name=name, w=w, P=P[halt], F=F[halt], abtrag=float(v[~E[1:]].sum()), eiltief=float(tiefe[E[1:]].max(initial=0.0)), kugel=kugel, n=int(round(tab[0] / 10) * 10))
        L = np.linalg.norm(np.diff(g["P"], axis=0), axis=1)
        g["zeit"] = float((L / np.where(g["F"][1:] > 0, g["F"][1:], EILGANG)).sum())      # min
        self.gaenge.append(g)
        return g

    # --- Schruppen in Ebenen ---

    def schruppen(self, D, ap=None, ae=0.5, name="Schruppen", auf=AUF, rest=False):
        """rest: Es steht nur noch etwas an den Wänden, dann der Kontur nach statt in Zeilen."""
        w = self.werkzeug("schaft", D)
        Z, h, R = self.karte(D, False, auf), self.h, D / 2
        ap = ap or w["ap"]
        unten = float(Z[(Z < -0.05) & (True if self.nur is None else self.nur)].min(initial=0.0))
        n = max(1, int(np.ceil(-unten / ap - 1e-6)))
        schritt = max(1, int(ae * D / h))
        bahnen = []
        S = self.S.copy()
        for z in np.linspace(0, unten, n + 1)[1:]:
            darf = Z <= z + 1e-6
            noetig = darf & (hoch(S, h, 0.97 * R) > z + 0.12)
            if self.nur is not None:
                noetig &= self.nur
            if noetig.sum() * h * h < 0.02 * D * D:
                continue
            frei = darf & (hoch(S, h, R + h) <= z + 0.05)       # hier steht der Fräser auf Tiefe im Freien
            nah = ndimage.distance_transform_edt(~frei, return_distances=False, return_indices=True) if frei.any() else None

            def fahre(linien):
                for q in linien:
                    b = self._rampe(self._einfahrt(q, darf, frei, nah, 2.5 * D), z, S, R)
                    if b is not None:
                        abtrag(S, self.o, h, b, R, False)
                        bahnen.append(b)

            if rest:
                fahre(self._ringe(darf, noetig, ae * D, D))
                noetig = darf & (hoch(S, h, 0.9 * R) > z + 0.3)
                noetig = ndimage.binary_opening(noetig, iterations=2)
                if noetig.sum() * h * h > 0.1 * D * D:
                    fahre(self._zeilen(darf, noetig, schritt, z, D))
            else:
                fahre(self._zeilen(darf, noetig, schritt, z, D) + self._rand(Z, darf, noetig, z, D))
        return self.gang(name, w, bahnen, "schrupp")

    def _zeilen(self, darf, noetig, schritt, z, D):
        """Hin und her durch alles, was in dieser Ebene noch steht."""
        h, luecke = self.h, int(1.5 * D / self.h)
        reihen = []
        js = np.nonzero(noetig.any(0))[0]
        if not len(js):
            return []
        rand = max(1, int(0.25 * D / h))
        for j in range(js[0] + min(rand, max(0, (js[-1] - js[0]) // 2)), js[-1] + 1, schritt):
            m = noetig[:, max(0, j - schritt // 2):j + schritt // 2 + 1].any(1) & darf[:, j]
            q = _strecken(m)
            z_ = []
            for a, b in q:                                       # kleine Lücken überfahren, wenn der Weg frei ist
                if z_ and a - z_[-1][1] <= luecke and darf[z_[-1][1]:a + 1, j].all():
                    z_[-1][1] = b
                else:
                    z_.append([a, b])
            reihen.append((j, [q for q in z_ if q[1] - q[0] >= 1]))
        aus, offen = [], [list(r[1]) for r in reihen]
        for k in range(len(reihen)):
            while offen[k]:
                a, b = offen[k].pop(0)
                P = [(a, reihen[k][0]), (b, reihen[k][0])]
                m = k + 1
                while m < len(reihen):
                    x, y = P[-1]
                    kand = [(min(abs(c - x), abs(d - x)), i) for i, (c, d) in enumerate(offen[m])]
                    kand = [q for q in kand if q[0] * h < 1.5 * D]
                    ok = False
                    for _, i in sorted(kand):
                        c, d = offen[m][i]
                        s, e = (c, d) if abs(c - x) < abs(d - x) else (d, c)
                        t = np.linspace(0, 1, 2 + 2 * int(max(abs(s - x), abs(reihen[m][0] - y))))
                        if darf[np.rint(x + t * (s - x)).astype(int), np.rint(y + t * (reihen[m][0] - y)).astype(int)].all():
                            P += [(s, reihen[m][0]), (e, reihen[m][0])]
                            offen[m].pop(i)
                            ok = True
                            break
                    if not ok:
                        break
                    m += 1
                aus.append(self.o + h * np.array(P, float))
        return aus

    def _ringe(self, darf, noetig, schritt, D):
        """Bahnen im gleichen Abstand zur Kontur, von außen zur Wand hin."""
        d = ndimage.distance_transform_edt(np.pad(darf, 1, constant_values=True))[1:-1, 1:-1] * self.h
        weit = float(d[noetig].max())
        aus, nah = [], self._nah(noetig, 0.75 * D)
        for k in range(int(weit / schritt), 0, -1):
            m = d >= k * schritt
            aus += self._rand(np.where(m, 0.0, 1.0), m, None, 0.5, D, nah)
        return aus + self._rand(np.where(darf, 0.0, 1.0), darf, None, 0.5, D, nah)

    def _einfahrt(self, q, darf, frei, nah, weit):
        """Linie so beginnen lassen, dass der Fräser neben dem Material auf Tiefe geht und seitlich einfährt."""
        if nah is None or len(q) < 2:
            return q
        i, j = self.ij(q)
        k = np.nonzero(frei[i, j])[0]
        if len(k):
            if np.linalg.norm(q[0] - q[-1]) < 2 * self.h:       # geschlossen: einfach dort anfangen
                return np.vstack([q[k[0]:], q[1:k[0] + 1]])
            if k[0] == 0 or k[-1] == len(q) - 1:
                return q if k[0] == 0 else q[::-1]
            return np.vstack([q[k[0]::-1], q[1:]])
        for p, l in ((q[0], q), (q[-1], q[::-1])):
            i, j = self.ij(p)
            s = np.array([nah[0, i, j], nah[1, i, j]])
            a = np.linalg.norm(s - (i, j))
            if a * self.h > weit:
                continue
            t = np.linspace(0, 1, 2 + 2 * int(a))[:, None]
            w = np.rint((i, j) + t * (s - (i, j))).astype(int)
            if darf[w[:, 0], w[:, 1]].all():
                return np.vstack([self.o + self.h * s, l])
        return q

    def _rand(self, Z, darf, noetig, z, D, nah=None):
        """Einmal an der Kontur entlang, dort lassen die Zeilen Zipfel stehen."""
        nah = self._nah(noetig, 0.75 * D) if nah is None else nah
        aus = []
        for c in measure.find_contours(np.where(Z > z + 1e-6, 1.0, 0.0), 0.5):
            if len(c) < 6:
                continue
            i = np.rint(c).astype(int)
            # auf die erlaubte Seite ziehen
            u, v = np.floor(c).astype(int), np.ceil(c).astype(int)
            p = np.where(darf[np.clip(u[:, 0], 0, self.n[0] - 1), np.clip(u[:, 1], 0, self.n[1] - 1)][:, None], u, v)
            gut = darf[p[:, 0], p[:, 1]] & nah[i[:, 0], i[:, 1]]
            for a, b in _strecken(gut):
                if (b - a) * self.h > 0.3 * D:
                    q = p[a:b + 1].astype(float)
                    q = q[np.concatenate([[True], np.abs(np.diff(q, axis=0)).sum(1) > 0])]
                    q = self._glatt(q, darf)
                    aus.append(self.o + self.h * q)
        return aus

    def _glatt(self, q, darf):
        """Treppen des Gitters herausnehmen, ohne den erlaubten Bereich zu verlassen."""
        if len(q) < 5:
            return q
        r = q.copy()
        for _ in range(3):
            r[1:-1] = (r[:-2] + 2 * r[1:-1] + r[2:]) / 4
        i = np.rint(r).astype(int)
        gut = darf[i[:, 0], i[:, 1]] & darf[np.floor(r[:, 0]).astype(int), np.floor(r[:, 1]).astype(int)] & darf[np.ceil(r[:, 0]).astype(int), np.ceil(r[:, 1]).astype(int)]
        return np.where(gut[:, None], r, q)

    def _rampe(self, xy, z, S, R):
        """Linie auf Tiefe z, vorn mit 3 Grad schräg eintauchen, wenn dort Material steht. None: zu kurz zum Eintauchen."""
        i, j = self.ij(xy[0])
        m = int(R / self.h)
        a = S[max(0, i - m):i + m + 1, max(0, j - m):j + m + 1]
        oben = float(a.max())
        ganz = np.c_[xy, np.full(len(xy), z)]
        if oben <= z + 0.05:
            return ganz
        L = np.linalg.norm(np.diff(xy, axis=0), axis=1)
        if L.sum() < 0.6 * R:
            return None
        lang = min(L.sum(), max(6 * R, 10.0))
        weg = (oben + 0.3 - z) / np.tan(np.radians(3.0))
        s = np.concatenate([[0], np.cumsum(L)])
        n = max(2, 2 * int(np.ceil(weg / lang / 2)))            # gerade Zahl, damit die Rampe wieder am Anfang endet
        knick = np.arange(n + 1) * lang
        stellen = np.unique(np.concatenate([knick, *[(k * lang + (s[(s > 0) & (s < lang)] if k % 2 == 0 else lang - s[(s > 0) & (s < lang)])) for k in range(n)]]))
        ort = np.abs((stellen + lang) % (2 * lang) - lang)
        p = np.c_[np.interp(ort, s, xy[:, 0]), np.interp(ort, s, xy[:, 1]), oben + 0.3 - (oben + 0.3 - z) * stellen / stellen[-1]]
        return np.vstack([p, ganz[1:]])

    # --- Schlichten ---

    def senkrecht(self, d):
        """Höhenabstand in Abstand quer zur Fläche umrechnen: An einer steilen Wand sind 0,3 mm in der Höhe nur wenige Mikrometer."""
        g = np.zeros(self.H.shape)
        for a in (0, 1):
            e = np.abs(np.diff(self.H, axis=a)) / self.h
            u = [(1, 0), (0, 0)] if a == 0 else [(0, 0), (1, 0)]
            g = np.maximum(g, np.maximum(np.pad(e, u), np.pad(e, [v[::-1] for v in u])))
        return d / np.sqrt(1 + g * g)

    def _neigung(self, Z):
        gx, gy = np.gradient(Z, self.h)
        return np.hypot(gx, gy)

    def _nah(self, maske, r):
        return hoch(maske.astype(np.float32), self.h, r) > 0

    def planflaechen(self, D, vor=None):
        """Waagerechte Flächen des Teils mit dem Schaftfräser in einem Zug auf Maß. vor: Maske, die ein größerer Fräser schon geschafft hat. Liefert die eigene."""
        t = self.teilhalde.t.reshape(-1, 3, 3)
        n = np.cross(t[:, 1] - t[:, 0], t[:, 2] - t[:, 0])
        A = np.linalg.norm(n, axis=1) / 2
        eben = n[:, 2] > 2 * A * 0.999999
        if not eben.any():
            return vor
        zs, i = np.unique(np.round(t[eben][:, :, 2].mean(1), 2), return_inverse=True)
        flaeche = np.bincount(i, A[eben])
        w, h = self.werkzeug("schaft", D), self.h
        Z, bahnen = self.karte(D, False), []
        sauber = np.zeros(self.n, bool)
        for z, a in sorted(zip(zs, flaeche), reverse=True):
            if a < 25:
                continue
            da = (np.abs(self.T - z) < 0.02) & self.ziel
            if da.sum() * h * h < 20:
                continue
            darf = Z <= z + 0.004
            offen = da if vor is None else da & ~vor
            if vor is not None and offen.sum() * h * h < 20:
                continue
            self.plan |= da
            m = darf & self._nah(offen, D / 2 * 0.98)
            sauber |= da & self._nah(m, D / 2 * 0.95)
            schritt = max(1, int(0.6 * D / h))
            for q in self._zeilen(m, m, schritt, z, D) + self._rand(np.where(m, z, z + 1), m, m, z, D):
                bahnen.append(np.c_[q, np.full(len(q), z)])
        self.gang("Planflächen schlichten" if vor is None else "Plane Ecken schlichten", w, bahnen, "schlicht", nah=2 * D)
        return sauber

    def zeilen(self, D, rille, wo=None, name="Freiform schlichten"):
        """Flache Bereiche in Zeilen mit dem Kugelfräser, Zeilenabstand aus der Rillentiefe."""
        w, h, R = self.werkzeug("kugel", D), self.h, D / 2
        Z = self.karte(D, True)
        s = float(np.sqrt(8 * R * rille))
        ziel = self.ziel & ~self.plan if wo is None else wo
        m = self._nah(ziel, 0.75 * R) & (Z > self.boden + 0.01) & (Z < -0.02) & (self._neigung(Z) < np.tan(np.radians(52)))
        if m.sum() * h * h < 5:
            return None
        js = np.nonzero(m.any(0))[0]
        ys = np.arange(self.y[js[0]], self.y[js[-1]] + 0.5 * s, s)
        reihen = []
        for y in ys:
            j = min(int(round((y - self.o[1]) / h)), self.n[1] - 1)
            q = _strecken(m[:, j].copy())
            z_ = []
            for a, b in q:
                if z_ and a - z_[-1][1] <= int(2.0 / h):
                    z_[-1][1] = b
                else:
                    z_.append([a, b])
            reihen.append([self.x[q] for q in z_ if q[1] - q[0] >= 2])
        bahnen = []
        for k in range(len(reihen)):
            while reihen[k]:
                a, b = reihen[k].pop(0)
                P, r = [(a, ys[k]), (b, ys[k])], k + 1
                while r < len(reihen):
                    x = P[-1][0]
                    kand = sorted((min(abs(c - x), abs(d - x)), i) for i, (c, d) in enumerate(reihen[r]))
                    if not kand or kand[0][0] > max(4 * s, 2.0):
                        break
                    c, d = reihen[r].pop(kand[0][1])
                    P += [(c, ys[r]), (d, ys[r])] if abs(c - x) < abs(d - x) else [(d, ys[r]), (c, ys[r])]
                    r += 1
                bahnen.append(_teilen(np.array(P), h))
        return self.gang(name, w, self._lege(bahnen, D, True), "schlicht", True, nah=6 * R)

    def _lege(self, bahnen, D, kugel):
        """Linien in der Ebene auf die Fläche legen und dort nachteilen, wo eine Strecke mehr als 5 µm abweicht."""
        if not bahnen:
            return []
        nr = np.repeat(np.arange(len(bahnen)), [len(b) for b in bahnen])
        P = np.vstack(bahnen)
        P = np.c_[P, self.tief(P, D, kugel)]
        offen = np.nonzero(nr[1:] == nr[:-1])[0]
        for _ in range(9):
            m, z = self._zwischen(P, offen, D, kugel)
            d = z - m[:, 2]
            lang = np.linalg.norm(P[offen + 1, :2] - P[offen, :2], axis=1)
            schlecht = ((d > 0.004) | (d < -0.012)) & (lang > 0.01)
            if not schlecht.any():
                break
            i = offen[schlecht]
            neu = np.c_[m[schlecht, :2], z[schlecht]]
            P, nr = np.insert(P, i + 1, neu, 0), np.insert(nr, i + 1, nr[i])
            k = i + np.arange(len(i))
            offen = np.unique(np.concatenate([k, k + 1]))
        return self._kanten(P, nr)

    def _zwischen(self, P, i, D, kugel):
        """Je Strecke die Stelle, an der die Kontur am weitesten hineinragt: Nur die Mitte anzusehen übersieht einen Grat daneben."""
        s = np.array([0.5, 0.25, 0.75])
        m = P[i] + s[:, None, None] * (P[i + 1] - P[i])
        z = self.tief(m[..., :2].reshape(-1, 2), D, kugel).reshape(3, -1)
        d = z - m[..., 2]
        k = np.where(d.max(0) > 0.004, d.argmax(0), 0)
        j = np.arange(len(i))
        return m[k, j], z[k, j]

    def _kanten(self, P, nr, weit=0.02):
        """An einer senkrechten Wand erst in der Höhe des oberen Punkts hinüber, dann hinunter, sonst schneidet die Strecke die Kante an."""
        i = np.nonzero((nr[1:] == nr[:-1]) & (np.linalg.norm(np.diff(P[:, :2], axis=0), axis=1) <= weit) & (np.abs(np.diff(P[:, 2])) > 0.05))[0]
        ab = P[i, 2] > P[i + 1, 2]
        P, nr = np.insert(P, i + 1, np.c_[np.where(ab[:, None], P[i + 1, :2], P[i, :2]), np.maximum(P[i, 2], P[i + 1, 2])], 0), np.insert(nr, i + 1, nr[i])
        return np.split(P, np.nonzero(np.diff(nr))[0] + 1)

    def hoehenlinien(self, D, rille, wo=None, name="Wände schlichten"):
        """Steile Bereiche in Höhenlinien. Jeder Punkt liegt durch Halbieren auf 0,01 mm genau auf der Kontur."""
        w, h, R = self.werkzeug("kugel", D), self.h, D / 2
        Z = self.karte(D, True)
        dz = 0.8 * float(np.sqrt(8 * R * rille))
        ziel = self.ziel if wo is None else wo
        m = self._nah(ziel & (self.T < -0.05), R + 1.5 * h) & (hoch(self._neigung(Z), h, 1.5 * h) > np.tan(np.radians(46))) & (Z > self.boden - 1)
        if m.sum() * h * h < 5:
            return None
        oben, unten = float(np.minimum(Z[m], 0).max()), float(Z[m].min())
        innen, aussen, stuecke, wert = [], [], [], []
        for z in np.arange(oben - 0.5 * dz, unten, -dz):
            for c in measure.find_contours(np.where(Z > z, 1.0, 0.0), 0.5):
                i = np.rint(c).astype(int)
                for a, b in _strecken(m[i[:, 0], i[:, 1]]):
                    if (b - a) * h < 0.8:
                        continue
                    q = c[a:b + 1]
                    u, v = np.floor(q), np.ceil(q)
                    tiefer = Z[u[:, 0].astype(int), u[:, 1].astype(int)] <= z
                    innen.append(np.where(tiefer[:, None], u, v))
                    aussen.append(np.where(tiefer[:, None], v, u))
                    stuecke.append(len(q))
                    wert.append(z)
        if not stuecke:
            return None
        A, B, z = self.o + h * np.vstack(innen), self.o + h * np.vstack(aussen), np.repeat(wert, stuecke)
        for _ in range(max(4, int(np.ceil(np.log2(h / 0.008))))):
            M = (A + B) / 2
            drin = self.tief(M, D, True) <= z + 1e-9
            A, B = np.where(drin[:, None], M, A), np.where(drin[:, None], B, M)
        bahnen = np.split(np.c_[A, z], np.cumsum(stuecke)[:-1])
        # Sehnen über Ecken prüfen: ragt die Kontur hinein, fährt der Punkt dazwischen darüber
        bahnen = self._heben(bahnen, D)
        return self.gang(name, w, self._ordne(bahnen, dz), "schlicht", True, nah=3 * R)

    def _heben(self, bahnen, D):
        nr = np.repeat(np.arange(len(bahnen)), [len(b) for b in bahnen])
        P = np.vstack(bahnen)
        offen = np.nonzero(nr[1:] == nr[:-1])[0]
        for _ in range(9):
            m, z = self._zwischen(P, offen, D, True)
            lang = np.linalg.norm(P[offen + 1, :2] - P[offen, :2], axis=1)
            schlecht = (z > m[:, 2] + 0.006) & (lang > 0.01)
            if not schlecht.any():
                break
            i = offen[schlecht]
            P, nr = np.insert(P, i + 1, np.c_[m[schlecht, :2], z[schlecht]], 0), np.insert(nr, i + 1, nr[i])
            k = i + np.arange(len(i))
            offen = np.unique(np.concatenate([k, k + 1]))
        return self._kanten(P, nr)

    def _ordne(self, bahnen, dz):
        """Von oben nach unten, zusammenhängende Wände hintereinander, damit der Fräser selten abhebt."""
        ebenen = {}
        for b in bahnen:
            ebenen.setdefault(round(float(b[0, 2]), 4), []).append(b)
        zs = sorted(ebenen, reverse=True)
        offen = [list(ebenen[z]) for z in zs]
        aus = []
        for k in range(len(zs)):
            while offen[k]:
                b = offen[k].pop(0)
                aus.append(b)
                r = k + 1
                while r < len(zs) and offen[r]:
                    d = [min(np.linalg.norm(q[0, :2] - b[-1, :2]), np.linalg.norm(q[-1, :2] - b[-1, :2])) for q in offen[r]]
                    i = int(np.argmin(d))
                    if d[i] > 3.0:
                        break
                    q = offen[r].pop(i)
                    b = q if np.linalg.norm(q[0, :2] - b[-1, :2]) <= np.linalg.norm(q[-1, :2] - b[-1, :2]) else q[::-1]
                    aus.append(b)
                    r += 1
        return aus

    # --- Bohrungen ---

    def bohrung(self, p, R, oben, unten):
        """Bohrung längs der Werkzeugachse: ab 6 mm als Schraubenlinie mit dem Schaftfräser, darunter gebohrt."""
        c = np.asarray(p[:2], float)
        i, j = self.ij(c)
        oben = min(0.0, max(oben, float(self.S[i, j])))
        if R < 3.0:
            w = self.werkzeug("bohrer", round(2 * R, 2))
            z, P = oben + 1.0, [(*c, oben + 1.0)]
            while z > unten:                                     # entspanen, das versteht jede Steuerung auch ohne Bohrzyklus
                z = max(unten, z - 3 * R)
                P += [(*c, z), (*c, oben + 1.0)]
            return self.gang(f"Bohren ⌀ {2 * R:.4g}", w, [np.array(P)], "schrupp")
        D = next(d for d in SORTIMENT if d <= 1.35 * R)
        w = self.werkzeug("schaft", D)
        def schraube(r, z0, steigung):                           # noqa: E306
            n = int(np.ceil(np.pi / np.arccos(1 - min(0.002 / r, 0.5))))      # Sehnenfehler 2 µm
            um = int(np.ceil((z0 - unten) / steigung * n))
            t = np.arange(um + n + 1)
            z = np.maximum(z0 - steigung * t / n, unten)
            return np.c_[c[0] + r * np.cos(2 * np.pi * t / n), c[1] + r * np.sin(2 * np.pi * t / n), z]      # gegen den Uhrzeiger: Gleichlauf
        bahnen, r = [], min(R - D / 2 - 0.2, 0.45 * D)
        while True:
            bahnen.append(schraube(r, oben + 0.3, min(np.tan(np.radians(3)) * 2 * np.pi * r, w["ap"])))
            if r >= R - D / 2 - 0.2 - 1e-9:
                break
            r = min(r + 0.6 * D, R - D / 2 - 0.2)
        self.gang(f"Bohrung ⌀ {2 * R:.4g} ausfräsen", w, bahnen, "schrupp")
        return self.gang(f"Bohrung ⌀ {2 * R:.4g} fertig", w, [schraube(R - D / 2, oben + 0.3, 0.5 * D)], "schlicht")

    # --- Ganzer Ablauf ---

    def rechne(self, D, kugel, rille, bohrungen=()):
        m = self.melde
        m(f"{self.name}: Schruppen")
        self.schruppen(D)
        klein = next((d for d in SORTIMENT if d <= 0.62 * D), 3.0)
        m(f"{self.name}: Restmaterial")
        self.schruppen(klein, ap=min(1.5, 0.25 * klein + 0.3), name="Restschruppen", ae=0.4, rest=True)
        for b in bohrungen:
            self.bohrung(*b)
        m(f"{self.name}: Schlichten")
        self.planflaechen(max(klein, 4.0), self.planflaechen(D) if D > max(klein, 4.0) else None)
        self.zeilen(kugel, rille)
        self.hoehenlinien(kugel, rille)
        rest = self.ziel & (self.senkrecht(self.S - self.T) > 0.05)
        rest = ndimage.binary_opening(rest, iterations=1)
        if kugel > 3 and rest.sum() * self.h**2 > 40:            # enge Kehlen noch einmal mit dem halben Kugelfräser
            m(f"{self.name}: Kehlen")
            k = next((d for d in SORTIMENT if d <= 0.55 * kugel), 3.0)
            self.zeilen(k, rille, rest, "Kehlen schlichten")
            self.hoehenlinien(k, rille, rest, "Enge Wände schlichten")
        return self

    @property
    def zeit(self):
        return sum(g["zeit"] for g in self.gaenge) + 0.25 * len(self.werkzeuge)      # 15 s je Werkzeugwechsel


# --- Vom Teil zu den Aufspannungen ----------------------------------------------------------------------------------------------------

def _lage(V, d):
    """Drehung mit d nach +z und der langen Seite des kleinsten Rechtecks längs x."""
    d = np.asarray(d, float) / np.linalg.norm(d)
    a = np.cross(d, np.eye(3)[np.abs(d).argmin()])
    a /= np.linalg.norm(a)
    b = np.cross(d, a)
    q = V @ np.c_[a, b]
    q = q[ConvexHull(q).vertices]
    beste = None
    for w in np.radians(np.arange(0, 180, 1.0)):
        c, s = np.cos(w), np.sin(w)
        l = np.ptp(q @ np.array([[c, -s], [s, c]]), axis=0)
        if l[0] >= l[1] - 1e-9 and (beste is None or l[0] * l[1] < beste[0] - 1e-6):
            beste = l[0] * l[1], w
    c, s = np.cos(beste[1]), np.sin(beste[1])
    x = c * a + s * b
    return np.array([x, np.cross(d, x), d])


def _kugel(tief):
    """Kugelfräser zum Schlichten: so dick, dass er bis zur Teilung nicht weiter als viermal seinen Durchmesser auskragt."""
    return next((d for d in SORTIMENT[::-1] if d >= max(6.0, tief / 2 / 4)), 12.0)


def _fraeser(mass):
    return next((d for d in SORTIMENT if d <= np.clip(mass / 22, 6, 20)), 6.0)


class Teil:
    """Das Bauteil aus dem Vollen, von oben und unten, mit Rahmen und Haltestegen."""

    def __init__(self, P, bohrungen, werkstoff, zug, wahl=None, melde=lambda *_: None):
        self.wahl = w = dict(wahl or {})
        self.satz, self.w, self.melde, self.punkte = schnitt(werkstoff), werkstoff, melde, []
        V, F = gussform.netz(P)
        self.R = _lage(V, zug if zug is not None else _flach(V, [b.a for b in bohrungen]))
        if w.get("rundum"):                                      # Querbohrungen senkrecht zur Drehachse legen, sonst kommt der Fräser nie heran
            quer = [d for d in (self.R @ b.a for b in bohrungen if not b.l) if abs(d[2]) < 0.02]
            if quer:
                y = max(quer, key=lambda d: sum(abs(d @ e) > 0.9999 for e in quer)) @ self.R
                self.R[0] = np.cross(y, self.R[2]) / np.linalg.norm(np.cross(y, self.R[2]))
                self.R[1] = np.cross(self.R[2], self.R[0])
        q = V @ self.R.T
        self.mitte = (q.min(0) + q.max(0)) / 2
        T = np.c_[self.R, -self.mitte]
        teil, P = P, P.transform(T)
        self.groesse = np.ptp(q, axis=0)
        b = [(a.name, self.R @ a.p - self.mitte, self.R @ a.a, a) for a in bohrungen if gussform.umfang(teil, a, 180)[0] >= 0.97]      # eine Nut am Rand fräst die Kontur mit
        self.D = float(w.get("fraeser") or _fraeser(float(self.groesse[:2].max())))
        self.kugel = float(w.get("kugel") or _kugel(self.groesse[2]))
        self.rille = RAUHEIT.get(w.get("guete"), RAUHEIT["normal"])
        # Bohrungen längs der Fräsachse zu: Die Flächenbahnen fahren darüber weg, die Bohrung bekommt ihren eigenen Arbeitsgang
        self.gerade = [(n, p, a) for n, p, d, a in b if abs(d[2]) > 0.9999 and not a.l]
        self.rundum = bool(w.get("rundum"))
        self.schraeg = [(n, p, SimpleNamespace(R=a.R, L=a.L, d=d if d[2] > -0.5 else -d)) for n, p, d, a in b if self.rundum and abs(d[2]) <= 0.9999 and abs(d[0]) < 0.01 and not a.l]
        self.quer = [n for n, p, d, a in b if abs(d[2]) <= 0.9999 and n not in [q[0] for q in self.schraeg]]
        self._halden = {}
        z = np.array([0, 0, 1.0])
        zu = [gussform.stab(p - q * a.L / 2, p + q * a.L / 2, a.R + 0.05, n=128) for p, q, a in [(p, z, a) for _, p, a in self.gerade] + [(p, a.d, a) for _, p, a in self.schraeg]]
        self.P, self.teil = P, gussform.summe([P] + zu)
        self._teilung()
        self._rahmen()

    def _teilung(self):
        h = float(np.clip(self.groesse.max() / 250, 0.6, 2.0))
        g, o = gussform.feld(self.teil, h)
        zp, self.eben = fertigung.teilung(g, h, 2)
        self.zp = gussform.Flaeche(o[2] + h * zp, o, h)

    def _rahmen(self):
        """Rohteil, Kanal um das Teil, Stege. Der Kanal ist etwas breiter als der Schruppfräser."""
        kanal, dick = self.D + 2 * AUF + 1.5, max(8.0, 0.6 * self.D)
        umriss = self.teil.project()
        aussen = mf.CrossSection([c for c in umriss.offset(kanal, mf.JoinType.Round, 2.0, 64).to_polygons() if _flaeche(c) > 0])
        x0, y0, x1, y1 = aussen.bounds()
        auf = lambda v: float(np.ceil(v / 5 - 1e-9) * 5)         # noqa: E731
        dick = max(dick, 20.0) if self.rundum else dick           # an den Enden wird gespannt
        bx, by, bz = auf(x1 - x0 + 2 * dick), auf(y1 - y0 + 2 * dick), float(np.ceil(self.groesse[2] + 2 * MARGE - 1e-9))
        mx, my = (x0 + x1) / 2, (y0 + y1) / 2
        self.verschub = np.array([mx, my, 0.0])                  # Rohteilmitte wird Nullpunkt
        um = lambda k: k.translate((-mx, -my, 0.0))              # noqa: E731
        self.P, self.teil = um(self.P), um(self.teil)
        self.lo, self.hi = np.array([-bx / 2, -by / 2, -bz / 2]), np.array([bx / 2, by / 2, bz / 2])
        self.gerade = [(n, p - self.verschub, a) for n, p, a in self.gerade]
        self.schraeg = [(n, p - self.verschub, a) for n, p, a in self.schraeg]
        zp = self.zp
        self.naht = lambda x, y: zp(np.asarray(x) + mx, np.asarray(y) + my)
        if self.rundum:                                          # nur die beiden Enden bleiben stehen
            aussen = aussen + mf.CrossSection.square((x1 - x0, by + 2), True).translate((mx, my))
        rahmen = um((mf.CrossSection.square((bx, by), True).translate((mx, my)) - aussen).extrude(bz, 0, 0.0, (1.0, 1.0)).translate((0, 0, -bz / 2)))
        self.stege = self._stege(umriss.translate((-mx, -my)), kanal)
        self.modell = gussform.summe([self.teil, rahmen] + self.stege)
        self.rahmen = rahmen

    def _stege(self, umriss, kanal):
        """Haltestege dort, wo das Teil am Rand dick ist und keine Bohrung sitzt, gleichmäßig verteilt."""
        ringe = [c for c in umriss.to_polygons() if _flaeche(c) > 0]
        c = np.asarray(max(ringe, key=_flaeche))
        c = _teilen(np.vstack([c, c[:1]]), 1.0)
        L = np.linalg.norm(np.diff(c, axis=0), axis=1)
        s = np.concatenate([[0], np.cumsum(L)])
        n = int(np.clip(round(s[-1] / 130), 4, 10))
        V, F = gussform.netz(self.teil)
        oben = Halde(V[F], -1e6)
        unten = Halde((V * (1, 1, -1))[F][:, ::-1], -1e6)
        m = int(4 / max(L.mean(), 1e-6)) + 1
        t = c[(np.arange(len(c)) + m) % len(c)] - c[(np.arange(len(c)) - m) % len(c)]
        t /= np.maximum(np.linalg.norm(t, axis=1, keepdims=True), 1e-9)
        a = np.c_[t[:, 1], -t[:, 0]]                             # nach außen, der Umriss läuft gegen den Uhrzeiger
        innen = c - 3.0 * a
        zo, zu = oben.fall(innen, 1e-6, False), -unten.fall(innen, 1e-6, False)
        dick = np.where(zo > -1e5, zo - zu, 0)
        for _, p, b in self.gerade:
            dick[np.linalg.norm(c - p[:2], axis=1) < b.R + 6] *= 0.2
        aus, self.stegmass = [], []
        for k in range(n):
            f = (s >= s[-1] * k / n) & (s < s[-1] * (k + 1) / n)
            i = np.nonzero(f)[0]
            if self.rundum:                                      # Stege nur zu den Enden hin
                i = i[np.abs(a[i, 0]) > 0.9]
                x = c[i, 0]
                i = i[(x < c[:, 0].min() + kanal) | (x > c[:, 0].max() - kanal)]
                if not len(i):
                    continue
            q = s[i] / s[-1] * n - k
            i = i[np.argmax(np.minimum(dick[i], 12) - 6 * np.abs(q - 0.5))]
            if dick[i] < 1.5:
                continue
            hoehe, breite = float(np.clip(0.5 * dick[i], 1.5, 4.0)), 8.0
            z = float(np.clip(self.naht(*c[i]), zu[i] + hoehe / 2 + 0.3, zo[i] - hoehe / 2 - 0.3)) if dick[i] > hoehe + 0.6 else (zo[i] + zu[i]) / 2
            q = np.array([t[i], a[i]])
            e = [(u, v, w) for u in (-breite / 2, breite / 2) for v in (-2.5, kanal + 3) for w in (z - hoehe / 2, z + hoehe / 2)]
            aus.append(gussform.huelle(np.array([(*(c[i] + u * q[0] + v * q[1]), w) for u, v, w in e])))
            self.stegmass.append((hoehe, breite))
        return aus

    def aufspannungen(self):
        h = float(self.wahl.get("raster") or np.clip((self.hi - self.lo)[:2].max() / 900, 0.2, 0.6))
        aus = [self._spanne("1 Oberseite", 0.0, h), self._spanne("2 Unterseite", 180.0, h)]
        self._proben()
        for s in aus:
            self._erreicht(s)
        if self.rundum:
            stoff = Voxel(self.lo, self.hi, max(1.5 * h, 0.5))
            for s in aus:
                stoff.schneide(s)
            offen = [w for w in (90.0, 270.0, 45.0, 135.0, 225.0, 315.0)]
            fest = sorted({_winkel(a.d) for _, _, a in self.schraeg})
            for _ in range(4 + len(fest)):
                if fest:
                    w = fest.pop(0)
                    offen = [o for o in offen if o != w]
                else:
                    gewinn = [self._sicht(w, stoff)[1] for w in offen]
                    if not offen or max(gewinn) < 0.01:
                        break
                    w = offen.pop(int(np.argmax(gewinn)))
                s = self._spanne(f"{len(aus) + 1} Drehachse {w:.0f}°", w, h, stoff)
                if s.gaenge:
                    stoff.schneide(s)
                    self._erreicht(s)
                    aus.append(s)
        self.spannungen = aus
        return aus

    def _spanne(self, name, winkel, h, stoff=None):
        """winkel: Das Werkzeug steht um so viel Grad um die X-Achse gegen das Teil gedreht (rechte Hand)."""
        c, n = np.cos(np.radians(winkel)), np.sin(np.radians(winkel))
        M = np.round(np.array([[1.0, 0, 0], [0, c, n], [0, -n, c]]), 12)
        halb = np.abs(M) @ self.hi
        T = np.c_[M, [0, 0, -halb[2]]]                           # Rohteiloberseite auf 0
        lo, hi = np.array([-halb[0], -halb[1], -2 * halb[2]]), np.array([halb[0], halb[1], 0.0])
        ov, z0 = self.kugel / 2 + 0.4, float(halb[2])            # der Kugelfräser muss mit dem Bauch über die Trennlinie hinaus
        nur = S = None
        if stoff is None:
            tief = (lambda x, y: self.naht(x, y) - ov - z0) if winkel == 0 else (lambda x, y: -self.naht(x, -np.asarray(y)) - ov - z0)
        else:
            sicht, _ = self._sicht(winkel, stoff)
            q = self.proben[sicht] @ M.T + T[:, 3]
            S = stoff.oben(M, lo, hi, h) - z0
            nur, tiefe = np.zeros(S.shape, np.float32), np.zeros(S.shape, np.float32)
            i = np.rint((q[:, :2] - lo[:2]) / h).astype(int)
            i = np.clip(i[:, 0], 0, S.shape[0] - 1), np.clip(i[:, 1], 0, S.shape[1] - 1)
            nur[i] = 1
            np.maximum.at(tiefe, i, (ov - q[:, 2]).astype(np.float32))
            tiefe = -hoch(tiefe, h, 15.0)                        # nur so tief, wie in der Nähe etwas fehlt

            def tief(x, y):
                i, j = (np.clip(np.rint((np.asarray(a) - o) / h).astype(int), 0, k - 1) for a, o, k in zip((x, y), lo, tiefe.shape))
                return tiefe[i, j].astype(float)
        s = Spannung(name, self.modell.transform(T), self.teil.transform(T), lo, hi, h, self.satz, self.wahl, self.melde, tief, S, nur)
        s.winkel, s.M, s.T3, s.null = winkel, M, T[:, 3], z0 if self.rundum else 0.0
        b = []
        for n, p, a in (self.gerade if winkel == 0 else [q for q in self.schraeg if _winkel(q[2].d) == winkel]):
            q = M @ p + T[:, 3]
            b.append((q, a.R, q[2] + a.L / 2, max(q[2] - a.L / 2 - 0.3, lo[2] + 0.2)))
        return s.rechne(self.D, self.kugel, self.rille, b)

    # --- Was ist wirklich gefräst ---

    def _proben(self):
        """Punkte auf der Oberfläche des Teils, ohne die Stege."""
        V, F = gussform.netz(self.teil)
        t = V[F]
        n = np.cross(t[:, 1] - t[:, 0], t[:, 2] - t[:, 0])
        A = np.linalg.norm(n, axis=1) / 2
        rng = np.random.default_rng(0)
        i = rng.choice(len(F), 60000, p=A / A.sum())
        u = rng.dirichlet((1, 1, 1), len(i))
        p, n = (u[:, :, None] * t[i]).sum(1), n[i] / (2 * A[i, None])
        gut = np.ones(len(p), bool)
        for k in self.stege:
            W, G = gussform.netz(k)
            gut &= _aussen(W, G, p, 0.5)
        self.proben, self.proben_n = p[gut], n[gut]
        self.fertig = np.zeros(len(self.proben), bool)

    def _erreicht(self, s):
        """Punkte, über denen in dieser Aufspannung kein Material mehr steht. 0,1 mm Rest gelten als fertig."""
        q = (self.proben + 0.1 * self.proben_n) @ s.M.T + s.T3
        i = np.floor((q[:, :2] - s.o) / s.h).astype(int)
        tief = np.full(len(q), np.inf)
        for a in (0, 1):
            for b in (0, 1):
                tief = np.minimum(tief, s.S[np.clip(i[:, 0] + a, 0, s.n[0] - 1), np.clip(i[:, 1] + b, 0, s.n[1] - 1)])
        self.fertig |= tief <= q[:, 2] + 0.02

    def _sicht(self, winkel, stoff):
        """Noch offene Punkte, an die das Werkzeug unter diesem Winkel herankommt, und ihr Anteil an der ganzen Fläche."""
        c, n = np.cos(np.radians(winkel)), np.sin(np.radians(winkel))
        M = np.array([[1.0, 0, 0], [0, c, n], [0, -n, c]])
        if winkel not in self._halden:
            V, F = gussform.netz(self.modell)
            self._halden[winkel] = Halde((V @ M.T)[F], -1e6)
        q = (self.proben + 0.05 * self.proben_n) @ M.T
        i = np.nonzero(~self.fertig & (self.proben_n @ M[2] > 0.05))[0]
        frei = self._halden[winkel].fall(q[i, :2], 1.0, True) <= q[i, 2] + 0.3
        halb = np.abs(M) @ self.hi                               # weiter als achtmal der Durchmesser kragt kein Fräser aus
        S = hoch(stoff.oben(M, -halb, halb, 2.0), 2.0, 22.0)
        k = np.clip(np.rint((q[i, :2] + halb[:2]) / 2.0).astype(int), 0, np.array(S.shape) - 1)
        frei &= S[k[:, 0], k[:, 1]] - q[i, 2] <= 8 * self.kugel
        m = np.zeros(len(q), bool)
        m[i[frei]] = True
        return m, float(m.mean())


class Voxel:
    """Was nach den bisherigen Aufspannungen vom Rohteil noch steht, im Raster des Rohteils."""

    def __init__(self, lo, hi, h):
        self.h, self.achsen = h, [np.arange(a, b + h, h) for a, b in zip(lo, hi)]
        self.voll = np.ones([len(a) for a in self.achsen], bool)

    def _yz(self, M):
        Y, Z = np.meshgrid(*self.achsen[1:], indexing="ij")
        return (Y * M[1, 1] + Z * M[1, 2]).ravel(), (Y * M[2, 1] + Z * M[2, 2]).ravel()

    def schneide(self, s):
        y, z = self._yz(s.M)
        i = np.clip(np.rint((self.achsen[0] - s.o[0]) / s.h).astype(int), 0, s.n[0] - 1)
        j = np.clip(np.rint((y - s.o[1]) / s.h).astype(int), 0, s.n[1] - 1)
        self.voll &= (z + s.T3[2] <= s.S[i][:, j] + 0.5 * self.h).reshape(self.voll.shape)

    def oben(self, M, lo, hi, h):
        """Höhenfeld des Rests von der neuen Seite, eher zu hoch als zu tief."""
        y, z = self._yz(M)
        n = np.ceil((hi[:2] - lo[:2]) / h).astype(int) + 1
        nr = np.rint((y - lo[1]) / self.h).astype(int)
        v = self.voll.reshape(len(self.achsen[0]), -1)
        S = np.full((len(self.achsen[0]), nr.max() + 2), lo[2] + (hi[2] - lo[2]) / 2, np.float32)
        S[:] = -(hi[2] - lo[2]) / 2
        folge = np.lexsort((-z, nr))
        ende = np.r_[np.nonzero(np.diff(nr[folge]))[0] + 1, len(folge)]
        a = 0
        for e in ende:
            k = folge[a:e]
            w = v[:, k]
            erst = w.argmax(1)
            S[:, nr[k[0]]] = np.where(w[np.arange(len(w)), erst], z[k[erst]] + 0.75 * self.h, S[:, nr[k[0]]])
            a = e
        S = hoch(S, self.h, 1.5 * self.h)
        i = np.clip(np.rint(np.arange(n[0]) * h / self.h).astype(int), 0, S.shape[0] - 1)
        j = np.clip(np.rint(np.arange(n[1]) * h / self.h).astype(int), 0, S.shape[1] - 1)
        return np.minimum(S[i][:, j], (hi[2] - lo[2]) / 2)


def _winkel(a):
    """Stellung der Drehachse für eine Bohrung quer zu X."""
    return round(float(np.degrees(np.arctan2(-a[1], a[2]))) % 360, 3)


def _aussen(V, F, p, luft):
    """Liegt der Punkt außerhalb des konvexen Körpers (mit etwas Luft)?"""
    n = np.cross(V[F[:, 1]] - V[F[:, 0]], V[F[:, 2]] - V[F[:, 0]])
    n /= np.maximum(np.linalg.norm(n, axis=1, keepdims=True), 1e-12)
    return ((p @ n.T - (n * V[F[:, 0]]).sum(1)) > luft).any(1)


def _flaeche(c):
    c = np.asarray(c)
    d = np.roll(c, -1, 0)
    return float((c[:, 0] * d[:, 1] - c[:, 1] * d[:, 0]).sum() / 2)


def _flach(V, achsen):
    """Ohne vorgegebene Richtung: die flachste Lage, und wenn dort ungefähr Bohrungen hinzeigen, genau deren Achse."""
    q = V - V.mean(0)
    d = np.linalg.eigh(q.T @ q)[1][:, 0]
    nah = [np.asarray(a) * np.sign(a @ d) for a in map(np.asarray, achsen) if abs(a @ d) > 0.9]
    return max(nah, key=lambda a: (sum(a @ b > 0.9999 for b in nah), a @ d)) if nah else d


class Haelfte:
    """Eine Formhälfte oder Gesenkhälfte aus dem Block, nur von der Seite der Kontur."""

    def __init__(self, k, zeigt, werkstoff, wahl=None, melde=lambda *_: None):
        self.wahl, self.satz, self.melde = dict(wahl or {}), schnitt(werkstoff), melde
        k = k if zeigt > 0 else k.rotate((180, 0, 0))
        b = np.array(k.bounding_box())
        self.k = k.translate((*(-(b[:2] + b[3:5]) / 2), -b[5] - MARGE))
        self.lo, self.hi = np.append(-(b[3:5] - b[:2]) / 2, -(b[5] - b[2]) - MARGE), np.append((b[3:5] - b[:2]) / 2, 0.0)
        self.groesse = b[3:] - b[:3]

    def aufspannungen(self):
        D = float(self.wahl.get("fraeser") or _fraeser(float(self.groesse[:2].max()) / 1.6))
        h = float(self.wahl.get("raster") or np.clip(self.groesse[:2].max() / 900, 0.2, 0.6))
        rand = mf.Manifold.cube((*(self.hi - self.lo)[:2] + 2 * D + 4, 0.02)).translate((*(self.lo[:2] - D - 2), self.lo[2]))      # Schraubstock darunter
        s = Spannung("1 Kontur", gussform.summe([self.k, rand]), self.k, self.lo, self.hi, h, self.satz, self.wahl, self.melde)
        return [s.rechne(D, float(self.wahl.get("kugel") or _kugel(float(self.groesse[2]))), RAUHEIT.get(self.wahl.get("guete"), RAUHEIT["normal"]))]


# --- Steuerungen ----------------------------------------------------------------------------------------------------------------------

ARTNAME = dict(schaft="Schaftfraeser", kugel="Kugelfraeser", bohrer="Bohrer")
_ohne = str.maketrans(dict(zip("äöüÄÖÜß⌀()", ["ae", "oe", "ue", "Ae", "Oe", "Ue", "ss", "D", "", ""])))


def sauber(t):
    """Text für Dateinamen und Kommentare der Steuerung."""
    return re.sub(r"[^A-Za-z0-9]+", "_", t.translate(_ohne)).strip("_")


def _z(x, n=3):
    t = f"{x:.{n}f}".rstrip("0")
    return "0." if t in ("-0.", "0.") else t


def programm(s, steuerung, titel, gaenge=None):
    """Ein Programm für eine Aufspannung als Text."""
    gaenge = s.gaenge if gaenge is None else gaenge
    klar, siem = steuerung == "heidenhain", steuerung == "siemens"
    titel = re.sub(r"[^A-Za-z0-9 _.,-]", "", titel.translate(_ohne))
    kommentar = (lambda t: f"; {t.translate(_ohne)}") if klar or siem else (lambda t: f"({t.translate(_ohne)})")
    z, lo, hi = [], s.lo, s.hi
    name = re.sub(r"[^A-Z0-9]", "_", titel.upper())[:24] or "MYZEL"
    if klar:
        z += [f"BEGIN PGM {name} MM", f"BLK FORM 0.1 Z X{lo[0]:+.3f} Y{lo[1]:+.3f} Z{lo[2]:+.3f}", f"BLK FORM 0.2 X{hi[0]:+.3f} Y{hi[1]:+.3f} Z{hi[2]:+.3f}"]
    elif siem:
        z += [f"; {titel}", "G17 G71 G90 G94 G40", "G54"]
    elif steuerung == "grbl":
        z += [kommentar(titel), "G21 G17 G90 G94 G54"]
    else:
        z += ["%", f"O1001 ({titel})", "G21 G17 G40 G49 G80 G90 G94"]
    z += [kommentar(f"Rohteil {_z(hi[0] - lo[0], 1)} x {_z(hi[1] - lo[1], 1)} x {_z(hi[2] - lo[2], 1)} mm, Nullpunkt Mitte Oberseite"), kommentar("Vor dem Start ohne Werkstueck oder in Wachs einfahren")]
    hoehe = 50.0 + s.null
    if s.null:
        z[-2] = kommentar(f"Rohteil um X auf {s.winkel:g} Grad gedreht, Nullpunkt Mitte Rohteil auf der Drehachse")
        z.append(f"L A{s.winkel:+.3f} R0 FMAX" if klar else f"G0 A{_z(s.winkel)}")
    alt = None
    for g in gaenge:
        w = g["w"]
        z.append(kommentar(g["name"]))
        if w is not alt:
            text = f"{ARTNAME[w['art']]} D{w['D']:g}, Z{w['zaehne']}, frei {np.ceil(w['frei']):.0f} mm"
            if klar:
                z += [kommentar(text), "M5 M9" if alt else "M5", f"TOOL CALL {w['nr']} Z S{g['n']}", f"L Z{hoehe:+.3f} R0 FMAX M3", "M8"]
            elif siem:
                z += [kommentar(text)] + (["M5 M9", f"G0 Z{_z(hoehe)}"] if alt else []) + [f"T{w['nr']} D1", "M6", f"S{g['n']} M3", f"G0 G54 Z{_z(hoehe)} M8"]
            elif steuerung == "grbl":
                z += [kommentar(text), f"S{g['n']} M3", "G4 P3", f"G0 Z{_z(hoehe)}", "M8"]
            else:
                z += [kommentar(text)] + (["M5 M9", "G91 G28 Z0", "G90"] if alt else []) + [f"T{w['nr']} M6", f"S{g['n']} M3", f"G0 G54 G43 H{w['nr']} Z{_z(hoehe)} M8"]
            alt = w
        elif g is not gaenge[0]:
            z.append(f"TOOL CALL S{g['n']}" if klar else f"S{g['n']}")
        z += _saetze(g["P"] + (0, 0, s.null), g["F"], klar)
    if klar:
        z += [f"L Z{hoehe:+.3f} R0 FMAX M9", "M5", "M30", f"END PGM {name} MM"]
        z = [f"{i} {q}" for i, q in enumerate(z)]
    else:
        z += [f"G0 Z{_z(hoehe)} M9", "M5", "M30"] + (["%"] if steuerung == "iso" else [])
    return "\n".join(z) + "\n"


def _saetze(P, F, klar):
    aus, x, y, q, f, m = [], None, None, None, None, None
    for (a, b, c), v in zip(np.round(P, 3).tolist(), F.tolist()):
        eil = v == 0
        t = []
        if x is None or a != x:
            t.append(f"X{a:+.3f}" if klar else "X" + _z(a))
        if y is None or b != y:
            t.append(f"Y{b:+.3f}" if klar else "Y" + _z(b))
        if q is None or c != q:
            t.append(f"Z{c:+.3f}" if klar else "Z" + _z(c))
        if x is None:                                           # erst über die Stelle, dann hinunter
            aus.append(("L " + " ".join(t[:2]) + " R0 FMAX") if klar else "G0 " + " ".join(t[:2]))
            t = t[2:]
            m = 0
        x, y, q = a, b, c
        if not t:
            continue
        if klar:
            aus.append("L " + " ".join(t) + (" R0 FMAX" if eil else f" F{v:.0f}" if v != f else ""))
            f = None if eil else v
            continue
        kopf = "" if m == (0 if eil else 1) else ("G0 " if eil else "G1 ")
        m = 0 if eil else 1
        aus.append(kopf + " ".join(t) + (f" F{v:.0f}" if not eil and v != f else ""))
        f = f if eil else v
    return aus


# --- Gegenprobe am fertigen Text ------------------------------------------------------------------------------------------------------

def lies(text, oben=50.0):
    """Programmtext -> Liste (Werkzeugnummer, Punkte, Vorschub; 0 = Eilgang). Liest iso, siemens, grbl und Klartext."""
    ort, eil, f, nr, aus = [0.0, 0.0, oben], True, 0.0, None, []
    P, F = [list(ort)], [0.0]
    zahl = re.compile(r"([XYZF])([-+]?\d*\.?\d+)")
    for zeile in text.splitlines():
        t = re.sub(r"\([^)]*\)|;.*", "", zeile)
        klar = re.match(r"\d+ (.*)", t)
        if klar:
            t = klar[1]
        m = re.search(r"TOOL CALL (\d+)|(?:^|\s)T(\d+)", t)
        if m:
            if len(P) > 1:
                aus.append((nr, np.array(P), np.array(F)))
            nr, ort = int(m[1] or m[2]), [ort[0], ort[1], oben]
            P, F = [list(ort)], [0.0]
            continue
        if "BLK" in t or "G28" in t:
            continue
        if klar and t.startswith("L "):
            eil = "FMAX" in t
        elif re.search(r"\bG0\b", t):
            eil = True
        elif re.search(r"\bG1\b", t):
            eil = False
        w = dict(zahl.findall(t.replace("FMAX", "")))
        if "F" in w:
            f = float(w["F"])
        neu = [float(w.get(k, v)) for k, v in zip("XYZ", ort)]
        if neu != ort:
            ort = neu
            P.append(ort)
            F.append(0.0 if eil else f)
    aus.append((nr, np.array(P), np.array(F)))
    return aus


def pruefe(s, text, werkzeug=None):
    """Programm an einem frischen Rohteil nachfahren. eilgang: tiefste Berührung im Eilgang, verletzt: tiefster Schnitt ins Modell, rest: stehen gebliebenes Material."""
    S = s.S0.copy()
    eil = 0.0
    for nr, P, F in lies(text, 50.0 + s.null):
        P = P - (0, 0, s.null)
        w = next((w for w in s.werkzeuge if w["nr"] == nr), None) if nr else werkzeug
        if w is None:
            continue
        a = 0
        e = F[1:] == 0
        for b in [*(np.nonzero(np.diff(e.astype(np.int8)))[0] + 1), len(P) - 1]:
            if b <= a:
                continue
            _, t = abtrag(S, s.o, s.h, P[a:b + 1], w["D"] / 2, w["art"] == "kugel", bool(e[a]))
            if e[a]:
                eil = max(eil, float(t.max(initial=0.0)))
            a = b
    # Bohrungen sind im Modell zu, dort ist tiefer richtig
    offen = np.zeros(S.shape, bool)
    for g in s.gaenge:
        if g["name"].startswith("Bohr"):
            c = g["P"][:, :2].mean(0) if g["w"]["art"] == "bohrer" else (g["P"][1:-1, :2].min(0) + g["P"][1:-1, :2].max(0)) / 2
            r = np.linalg.norm(g["P"][1:-1, :2] - c, axis=1).max() + g["w"]["D"] / 2 + 1.5 * s.h
            offen |= np.hypot(s.x[:, None] - c[0], s.y[None] - c[1]) <= r
    d = s.senkrecht(S - s.H)
    i = np.nonzero((d < -0.01) & ~offen)                        # An steilen Wänden sagt die Höhe wenig: Wie weit ist es zur Seite bis ins Freie? Mehr ist nicht weggeschnitten
    for weit in (0.1, 0.05, 0.03, 0.02, 0.01, 0.005) if len(i[0]) else ():
        for k in np.arange(12) * np.pi / 6:
            q = np.c_[s.x[i[0]], s.y[i[1]]] + weit * np.array([np.cos(k), np.sin(k)])
            d[i] = np.where(s.halde.fall(q, 1e-6, False) <= S[i] + 1e-3, np.maximum(d[i], -weit), d[i])
    ziel = s.ziel & ~offen
    r = np.maximum(d[ziel], 0) if ziel.any() else np.zeros(1)
    return dict(eilgang=eil, verletzt=float(max(0.0, -d[~offen & (S < s.S0 - 1e-3)].min(initial=0.0))), rest=dict(mittel=float(r.mean()), p95=float(np.percentile(r, 95)), flaeche=float((r > 0.1).mean())), S=S)


# --- Ergebnis im Projektordner --------------------------------------------------------------------------------------------------------

def aus_ergebnis(ordner, wahl=None, melde=lambda *_: None):
    """Teil und Aufspannungen zum Ergebnisordner. wahl: rundum, fraeser, kugel, guete, drehzahl, vorschub, wenden."""
    e = gussform.fertigung_von(ordner)
    P, b, w = gussform.lade(ordner)
    wahl = {"rundum": e.get("verfahren") == "fraesen5", **{k: v for k, v in (wahl or {}).items() if v not in (None, "")}}
    zug = e.get("zug")
    t = Teil(P, b, w, None if zug is None else -np.asarray(zug, float) if wahl.get("wenden") else zug, wahl, melde)
    t.aufspannungen()
    return t
