# Urheber: Tristan Glas, © 2026
"""Druckdaten: G-Code für Filamentdrucker (FDM), Schichtdaten (CLI) und 3MF für das Pulverbett (SLS, L-PBF) und den Sanddrucker.

Der Slicer schneidet das Dreiecksnetz in Schichten, legt Wandbahnen als Parallelen zur Kontur, füllt voll oder im Raster und stützt Überhänge.
Der geschriebene G-Code wird wieder eingelesen: Gefördertes Volumen, Grenzen des Druckbetts und Temperatur werden daran geprüft.

Quellen: [P] Prusa, Filament Material Guide (Düse, Bett, höchster Volumenstrom), [F] Slic3r Manual, Flow Math (Querschnitt der Raupe, Bahnabstand),
[C] Common Layer Interface 2.0 (Aufbau der CLI-Datei). Geschwindigkeiten, Kühlung und Rückzug: Annahme."""
import json
import re
import zipfile
from pathlib import Path

import manifold3d as mf
import numpy as np

from . import fertigung, gussform

# Düse, Bett in °C, höchster Volumenstrom mm³/s, Lüfter %, Dichte g/cm³
FILAMENT = dict(
    pla=("PLA", 215, 60, 15.0, 100, 1.24), petg=("PETG", 245, 85, 8.0, 50, 1.27), asa=("ASA", 260, 105, 11.0, 15, 1.07), abs=("ABS", 250, 105, 11.0, 15, 1.04),
    pc=("PC", 275, 110, 8.0, 15, 1.20), pa=("PA (Nylon)", 270, 90, 8.0, 0, 1.12), pp=("PP", 235, 85, 8.0, 50, 0.90))      # Temperaturen innerhalb der Spannen aus [P]; Strom für PC, PA, PP wie PETG: Annahme
KAMMER = ("asa", "abs", "pc", "pa")                              # brauchen einen geschlossenen Bauraum [P]
TEMPO = dict(aussen=45.0, innen=60.0, voll=80.0, raster=80.0, stuetze=60.0, dach=40.0, rand=25.0)      # mm/s
TYP = dict(aussen="External perimeter", innen="Perimeter", voll="Solid infill", raster="Internal infill", stuetze="Support material", dach="Support material interface", rand="Skirt/Brim")
LEER, BESCHL, SCHICHTZEIT = 150.0, 1500.0, 8.0                   # Leerfahrt mm/s, Beschleunigung mm/s², kürzeste Schicht s
BETT = (250.0, 210.0, 210.0)


def raupe(b, h):
    """Querschnitt einer Raupe und Abstand zweier Raupen [F]."""
    return h * (b - h) + np.pi * h * h / 4, b - h * (1 - np.pi / 4)


def zeilen(polygone, abstand, winkel):
    """Parallele Linien im Winkel (Grad), an den Polygonen geschnitten: Feld (k, 2, 2) und Zeilennummern."""
    c, s = np.cos(np.radians(winkel)), np.sin(np.radians(winkel))
    M = np.array([[c, -s], [s, c]])
    a = [np.asarray(p) @ M for p in polygone if len(p) > 2]
    if not a:
        return np.empty((0, 2, 2)), np.empty(0, int)
    P, Q = np.vstack(a), np.vstack([np.roll(p, -1, 0) for p in a])
    u, v = np.minimum(P[:, 1], Q[:, 1]) / abstand, np.maximum(P[:, 1], Q[:, 1]) / abstand
    erst, zahl = np.ceil(u - 0.5).astype(int), np.ceil(v - 0.5).astype(int) - np.ceil(u - 0.5).astype(int)
    k = np.repeat(np.arange(len(P)), zahl)
    nr = erst[k] + np.arange(len(k)) - np.repeat(np.cumsum(zahl) - zahl, zahl)
    y = (nr + 0.5) * abstand
    d = Q[k] - P[k]
    x = P[k, 0] + (y - P[k, 1]) / np.where(d[:, 1] == 0, 1, d[:, 1]) * d[:, 0]
    i = np.lexsort((x, nr))
    x, y, nr = x[i], y[i], nr[i]
    n = len(x) // 2 * 2
    seg = np.stack([np.c_[x[:n:2], y[:n:2]], np.c_[x[1:n:2], y[1:n:2]]], 1)
    gut = (nr[:n:2] == nr[1:n:2]) & (seg[:, 1, 0] - seg[:, 0, 0] > 0.3)
    return seg[gut] @ M.T, nr[:n:2][gut]


def kette(seg, nr, nah):
    """Zeilen im Wechsel hin und her aneinanderhängen, wo die Enden nah beieinander liegen."""
    if not len(seg):
        return []
    anf = np.unique(nr, return_index=True)
    reihe = {k: list(range(a, b)) for k, a, b in zip(anf[0].tolist(), anf[1].tolist(), [*anf[1][1:].tolist(), len(nr)])}
    aus = []
    for k in sorted(reihe):
        while reihe[k]:
            i = reihe[k].pop(0)
            z, m = [seg[i, 0], seg[i, 1]], k + 1
            while reihe.get(m):
                j = np.array(reihe[m])
                d = np.linalg.norm(seg[j] - z[-1], axis=2)
                a, e = np.unravel_index(d.argmin(), d.shape)
                if d[a, e] > nah:
                    break
                i = reihe[m].pop(int(a))
                z += [seg[i, e], seg[i, 1 - e]]
                m += 1
            aus.append(np.array(z))
    return aus


class Slicer:
    """Teil in Drucklage: auf der Platte bei z = 0, Mitte über dem Ursprung."""

    def __init__(self, P, wahl=None, richtung=None, melde=lambda *_: None):
        self.wahl, self.melde, self.punkte = dict(wahl or {}), melde, []
        w = self.wahl
        self.h, self.b = float(w.get("schicht") or 0.2), float(w.get("duese") or 0.4) * 1.125      # 0,45 mm bei der 0,4er Düse
        self.A, self.s = raupe(self.b, self.h)
        self.stoff = w.get("filament") if w.get("filament") in FILAMENT else "petg"
        self.dicht = float(np.clip(float(w.get("fuellung") or 100) / 100, 0.05, 1))
        self.wand, self.ueberhang = int(w.get("waende") or 3), float(w.get("ueberhang") or 45)
        self.P, self.R = lage(P, richtung, self.ueberhang)
        b = np.array(self.P.bounding_box())
        self.groesse = b[3:] - b[:3]
        self.volumen = self.P.volume()

    def schneide(self):
        n = max(1, int(round(self.groesse[2] / self.h)))
        self.z = self.h * np.arange(1, n + 1)
        self.melde("Schichten schneiden")
        self.q = [self.P.slice(float(z - self.h / 2)).simplify(0.01) for z in self.z]
        return self

    def stuetzen(self):
        """Von oben nach unten: was über der nächsten Schicht zu weit hinausragt, bekommt eine Stütze bis zur Platte oder bis zum Teil."""
        self.melde("Stützen")
        n, aus = len(self.q), []
        leer = mf.CrossSection()
        frei, S = self.h / np.tan(np.radians(self.ueberhang)), leer
        self.st, self.dach = [leer] * n, [leer] * n
        if self.wahl.get("stuetzen") is False:
            return self
        neu = [leer] * n
        for i in range(n - 2, -1, -1):
            u = (self.q[i + 1] - self.q[i].offset(frei + 0.02, mf.JoinType.Round, 2.0, 16)).offset(-0.15).offset(0.15 + self.b)
            neu[i] = leer if u.is_empty() or u.area() < 1.0 else u - self.q[i]
        for i in range(n - 2, -1, -1):                          # eine Schicht Luft zum Teil nach oben, 0,6 mm zur Seite
            S = S + neu[i + 1] if i + 1 < n else S
            if S.is_empty():
                continue
            S = (S - self.q[i].offset(0.6, mf.JoinType.Round, 2.0, 16)).simplify(0.02)
            S = _ohne_krumen(S)
            self.st[i] = S
        for i in range(n):
            if not self.st[i].is_empty():
                oben = [neu[k + 1] for k in range(i, min(i + 3, n - 1)) if not neu[k + 1].is_empty()]
                if oben:
                    self.dach[i] = self.st[i] ^ mf.CrossSection.batch_boolean(oben, mf.OpType.Add)
        return self

    def bahnen(self):
        """Je Schicht eine Liste (Art, Punkte n x 2)."""
        self.melde("Bahnen")
        n, s, b = len(self.q), self.s, self.b
        self.schicht = []
        decke = max(3, int(np.ceil(0.8 / self.h)))
        for i, q in enumerate(self.q):
            z = []
            if not self.st[i].is_empty():
                w = 0 if i // 4 % 2 == 0 else 90                 # alle vier Schichten kreuzen
                rest = self.st[i] - self.dach[i] if not self.dach[i].is_empty() else self.st[i]
                z += [("stuetze", p) for p in kette(*zeilen(rest.to_polygons(), 2.5 if i else 1.2, w), 4.0)]
                z += [("dach", p) for p in kette(*zeilen(self.dach[i].to_polygons(), 2 * s, 0), 2.0)]
            ringe = []
            for k in range(self.wand):
                r = q.offset(-(b / 2 + k * s), mf.JoinType.Round, 2.0, 32).simplify(0.008)
                if r.is_empty():
                    break
                ringe.append([("aussen" if k == 0 else "innen", np.vstack([p, p[:1]])) for p in r.to_polygons() if abs(_flaeche(p)) > 0.02])
            for r in ringe[::-1]:                                # innen zuerst, dann haften Überhänge besser
                z += r
            kern = q.offset(-(b / 2 + (self.wand - 0.5) * s), mf.JoinType.Round, 2.0, 32)
            if not kern.is_empty():
                w = 45 if i % 2 else -45
                voll, sparsam = kern, None
                if self.dicht < 0.995:
                    um = [self.q[k] if 0 <= k < n else mf.CrossSection() for k in [*range(i - decke, i), *range(i + 1, i + decke + 1)]]
                    if not any(u.is_empty() for u in um):
                        innen = mf.CrossSection.batch_boolean([kern, *um], mf.OpType.Intersect)
                        voll, sparsam = (kern - innen).offset(-0.1).offset(0.6) ^ kern, innen
                # die Zeile endet eine viertel Raupe vor der Mitte der innersten Wandbahn
                if not voll.is_empty():
                    z += [("voll", p) for p in kette(*zeilen(voll.offset(-0.25 * s).to_polygons(), s, w), 2.5 * s)]
                if sparsam is not None and not sparsam.is_empty():
                    z += [("raster", p) for p in kette(*zeilen(sparsam.offset(0.25 * s).to_polygons(), s / self.dicht, w), 1.0)]
            if i == 0:
                z = self._rand(q) + z
            self.schicht.append(z)
        return self

    def _rand(self, q):
        """Haftrand, wenn das Teil wenig Fläche auf der Platte hat, sonst eine Linie rundherum zum Anfahren."""
        fuss = q if self.st[0].is_empty() else q + self.st[0]
        breit = 5.0 if self.wahl.get("haftrand") or (self.wahl.get("haftrand") is None and (q.area() < 1500 or self.groesse[2] > 2 * np.sqrt(max(q.area(), 1e-9)))) else 0
        self.haftrand = breit
        abst = [self.b / 2 + k * self.s for k in range(int(breit / self.s), -1, -1)] if breit else [4.0]
        aus = []
        for a in abst:
            aus += [("rand", np.vstack([p, p[:1]])) for p in fuss.offset(a, mf.JoinType.Round, 2.0, 32).simplify(0.02).to_polygons() if _flaeche(p) > 0]
        return aus

    # --- G-Code ---

    def gcode(self, titel="Bauteil"):
        """Marlin-Dialekt mit relativer Förderung (M83). Läuft auf Marlin, Klipper, RepRap und den Prusa-Druckern."""
        name, duese, bett, strom, luft, rho = FILAMENT[self.stoff]
        self.melde("G-Code")
        D = 1.75
        mitte = np.array(self.wahl.get("bett") or BETT, float)[:2] / 2
        rueck, k = float(self.wahl.get("rueckzug") or 0.8), self.A / (np.pi * D * D / 4)
        z = [f"; {re.sub(r'[^A-Za-z0-9 _.,-]', '', titel.translate(_ohne))}", f"; {name}, Duese {self.b / 1.125:.2g} mm, Schicht {self.h:g} mm, {self.wand} Waende, Fuellung {self.dicht * 100:.0f} %",
             f"M140 S{bett}", f"M104 S{duese}", "G21", "G90", "M83", "G28", f"M190 S{bett}", f"M109 S{duese}", "G92 E0",
             "G1 Z0.3 F600", "G1 X5 Y5 F6000", "G1 X65 Y5 E9 F1000", f"G1 E-{rueck:g} F2100", "M107"]
        ort, drin, zeit, vol = np.array([65.0, 5.0]), True, 0.0, {}
        for i, sch in enumerate(self.schicht):
            z += [";LAYER_CHANGE", f";Z:{self.z[i]:.3f}", f";HEIGHT:{self.h:g}", f"G1 Z{self.z[i]:.3f} F600"]
            if i == 1:
                z.append(f"M106 S{round(luft * 2.55)}")
            alles = [(a, p + mitte) for a, p in sch]
            tempo = {a: min(v if i else 20.0, strom / self.A) for a, v in TEMPO.items()}
            t = 0.0
            for a, p in alles:
                l = np.linalg.norm(np.diff(p, axis=0), axis=1)
                t += l.sum() / tempo[a] + len(l) * 0.3 * tempo[a] / BESCHL
            bremse = 1.0
            if t < SCHICHTZEIT and i:                            # kleine Schichten langsamer, sonst bleibt das Filament weich
                bremse = max(t / SCHICHTZEIT, 10.0 / max(tempo.values()))
            zeit += t / bremse
            art = None
            for a, p in self._folge(alles, ort):
                if a != art:
                    z += [f";TYPE:{TYP[a]}", f";WIDTH:{self.b:.3g}"]
                    art = a
                weg = float(np.linalg.norm(p[0] - ort))
                zeit += weg / LEER
                if weg > 0.05:
                    if weg > 2 and not drin:
                        z.append(f"G1 E-{rueck:g} F2100")
                        drin = True
                    z.append(f"G1 X{p[0, 0]:.3f} Y{p[0, 1]:.3f} F{LEER * 60:.0f}")
                if drin:
                    z.append(f"G1 E{rueck:g} F2100")
                    drin = False
                l = np.linalg.norm(np.diff(p, axis=0), axis=1)
                q, l = p[1:][l > 1e-4], l[l > 1e-4]
                vol[a] = vol.get(a, 0.0) + float(l.sum()) * self.A
                z.append(f"G1 F{tempo[a] * bremse * 60:.0f}")
                z += [f"G1 X{x:.3f} Y{y:.3f} E{e:.5f}" for (x, y), e in zip(q.tolist(), (l * k).tolist())]
                ort = p[-1]
        z += [f"G1 E-{rueck:g} F2100", f"G1 Z{min(self.z[-1] + 10, (self.wahl.get('bett') or BETT)[2]):.2f} F600", "M107", "M104 S0", "M140 S0", "G1 X5 Y200 F6000", "M84"]
        self.zeit, self.foerder = zeit / 60, vol
        self.masse = sum(vol.values()) * rho / 1e3
        return "\n".join(z) + "\n"

    def _folge(self, alles, ort):
        """Innerhalb einer Art immer die nächste Bahn, geschlossene Bahnen an der nächsten Stelle beginnen."""
        gruppen, k = [], 0
        while k < len(alles):
            e = k
            while e < len(alles) and alles[e][0] == alles[k][0]:
                e += 1
            gruppen.append((alles[k][0], [p for _, p in alles[k:e]]))
            k = e
        for a, offen in gruppen:
            zu = [np.array_equal(p[0], p[-1]) for p in offen]
            A, B = np.array([p[0] for p in offen]), np.array([p[-1] for p in offen])
            da = np.ones(len(offen), bool)
            for _ in range(len(offen)):
                d0, d1 = np.where(da, np.linalg.norm(A - ort, axis=1), 1e9), np.where(da, np.linalg.norm(B - ort, axis=1), 1e9)
                i = int(np.argmin(np.minimum(d0, d1)))
                p = offen[i]
                if zu[i]:
                    j = int(np.argmin(np.linalg.norm(p[:-1] - ort, axis=1)))
                    p = np.vstack([p[j:-1], p[:j + 1]])
                elif d1[i] < d0[i]:
                    p = p[::-1]
                da[i] = False
                ort = p[-1]
                yield a, p

    def pruefe(self, text):
        """Programm wieder einlesen: Volumen aus der Förderung, Grenzen, Schichten."""
        x = y = z = 0.0
        vol, art, lo, hi, warm, rueck = {}, None, np.full(3, 1e9), np.full(3, -1e9), False, 0.0
        for l in text.splitlines():
            if l.startswith(";TYPE:"):
                art = l[6:]
            elif l.startswith("M109"):
                warm = True
            elif l.startswith("G1"):
                w = {t[0]: float(t[1:]) for t in l.split()[1:]}
                x, y, z, e = w.get("X", x), w.get("Y", y), w.get("Z", z), w.get("E", 0.0)
                if e and ("X" in w or "Y" in w):
                    if not warm:
                        raise ValueError("Förderung vor dem Aufheizen")
                    if art:
                        vol[art] = vol.get(art, 0.0) + e
                        lo, hi = np.minimum(lo, (x, y, z)), np.maximum(hi, (x, y, z))
                else:
                    rueck += e
        f = np.pi * 1.75**2 / 4
        vol = {k: v * f for k, v in vol.items()}
        teil = sum(v for k, v in vol.items() if not k.startswith(("Support", "Skirt")))
        return dict(volumen=vol, teil=teil, lo=lo, hi=hi, rueckzug=rueck)

    def bewerte(self, text):
        r = self.pruefe(text)
        p = self.punkte = []
        bett = np.array(self.wahl.get("bett") or BETT, float)
        passt = bool((r["lo"][:2] >= 0).all() and (r["hi"] <= bett).all())
        zahl = lambda v, n=0: f"{v:.{n}f}".replace(".", ",")     # noqa: E731
        p.append(dict(titel="Bauraum", wert=" x ".join(zahl(v) for v in self.groesse) + " mm", gut=passt, text="Größe in Drucklage. " + ("Passt samt Rand auf das Druckbett." if passt else "Größer als das Druckbett. Anderes Bett wählen oder teilen.")))
        a = r["teil"] / self.volumen
        ziel = self.dicht if self.dicht > 0.995 else None
        p.append(dict(titel="Material im Teil", wert=f"{zahl(100 * a, 1)} %", gut=ziel is None or 0.95 <= a <= 1.04, text="Aus dem fertigen G-Code zurückgerechnet und durch das Volumen des Teils geteilt." + ("" if ziel is None or a >= 0.95 else " Wände dünner als zwei Raupen werden nicht ganz gefüllt.")))
        p.append(dict(titel="Druckzeit", wert=_dauer(self.zeit), gut=None, text="Aus Weglänge, Geschwindigkeit und Beschleunigung geschätzt. Der Drucker weicht davon ab."))
        p.append(dict(titel="Filament", wert=f"{zahl(self.masse)} g {FILAMENT[self.stoff][0]}", gut=None, text="Mit Stützen und Haftrand." + (" Braucht einen geschlossenen Bauraum." if self.stoff in KAMMER else "")))
        st = sum(v for k, v in r["volumen"].items() if k.startswith("Support"))
        if st > 1:
            p.append(dict(titel="Stützen", wert=f"{zahl(st / 1000, 1)} cm³", gut=None, text=f"Unter Flächen, die flacher als {self.ueberhang:.0f} Grad hängen. Nach dem Druck abbrechen."))
        return p


_ohne = str.maketrans(dict(zip("äöüÄÖÜß⌀", ["ae", "oe", "ue", "Ae", "Oe", "Ue", "ss", "D"])))


def _dauer(m):
    return f"{int(m // 60)} h {int(m % 60):02d} min" if m >= 60 else f"{m:.0f} min"


def _ohne_krumen(q):
    p = [p for p in q.to_polygons() if abs(_flaeche(p)) > 0.5]
    return mf.CrossSection(p) if p else mf.CrossSection()


def _flaeche(c):
    d = np.roll(c, -1, 0)
    return float((c[:, 0] * d[:, 1] - c[:, 1] * d[:, 0]).sum() / 2)


def lage(P, richtung=None, ueberhang=45.0):
    """In Drucklage drehen: richtung zeigt nach oben. Ohne Angabe die Lage mit der kleinsten gestützten Fläche."""
    V, F = gussform.netz(P)
    if richtung is None:
        import trimesh
        richtung = fertigung.baulage(trimesh.Trimesh(V, F, process=False), ueberhang)["richtung"]
    from .fraesen import _lage
    R = _lage(V, richtung)
    q = V @ R.T
    lo, hi = q.min(0), q.max(0)
    return P.transform(np.c_[R, [-(lo[0] + hi[0]) / 2, -(lo[1] + hi[1]) / 2, -lo[2]]]), R


# --- Pulverbett -----------------------------------------------------------------------------------------------------------------------

def cli(s, pfad, titel="Bauteil"):
    """Schichtkonturen nach [C]: Teil als Nummer 1, Stützen als offene Linien mit Nummer 2. s: fertig geschnittener Slicer."""
    b = np.array(s.P.bounding_box())
    f = lambda v: f"{v:.4f}"                                     # noqa: E731
    stuetze = any(not q.is_empty() for q in s.st)
    with open(pfad, "w", encoding="ascii", newline="\n") as d:
        d.write("$$HEADERSTART\n$$ASCII\n$$UNITS/1.0\n$$VERSION/200\n" + '$$LABEL/1,"' + re.sub(r"[^A-Za-z0-9 _.-]", "", titel.translate(_ohne)) + '"\n' + ('$$LABEL/2,"Stuetzen"\n' if stuetze else ""))
        d.write("$$DIMENSION/" + ",".join(map(f, b)) + f"\n$$LAYERS/{len(s.q) + 1}\n$$HEADEREND\n$$GEOMETRYSTART\n$$LAYER/0.0\n")
        for i, q in enumerate(s.q):
            d.write(f"$$LAYER/{s.z[i]:.4f}\n")
            for p in q.to_polygons():
                p = np.vstack([p, p[:1]])
                d.write(f"$$POLYLINE/1,{int(_flaeche(p[:-1]) > 0)},{len(p)}," + ",".join(map(f, p.ravel())) + "\n")
            if not s.st[i].is_empty():
                for w in (0, 90):
                    for p in zeilen(s.st[i].to_polygons(), 1.0, w)[0]:
                        d.write("$$POLYLINE/2,2,2," + ",".join(map(f, p.ravel())) + "\n")
        d.write("$$GEOMETRYEND\n")


def lies_cli(pfad):
    """Schichten aus einer CLI-Datei: Liste (z, [(Nummer, Richtung, Punkte)])."""
    aus = []
    for l in Path(pfad).read_text(encoding="ascii").splitlines():
        if l.startswith("$$LAYER/"):
            aus.append((float(l[8:]), []))
        elif l.startswith("$$POLYLINE/"):
            t = l[11:].split(",")
            aus[-1][1].append((int(t[0]), int(t[1]), np.array(t[3:], float).reshape(int(t[2]), 2)))
    return aus


def dreimf(koerper, pfad):
    """3MF mit einem Objekt je Körper. koerper: {Name: Manifold}, Maße in mm."""
    z = ['<?xml version="1.0" encoding="UTF-8"?>\n<model unit="millimeter" xml:lang="de-DE" xmlns="http://schemas.microsoft.com/3dmanufacturing/core/2015/02">\n<metadata name="Application">Myzel</metadata>\n<resources>\n']
    from xml.sax.saxutils import quoteattr
    for k, (name, q) in enumerate(koerper.items(), 1):
        V, F = gussform.netz(q)
        z.append(f"<object id=\"{k}\" name={quoteattr(name)} type=\"model\"><mesh><vertices>\n")
        z.append("".join(f'<vertex x="{x:.5f}" y="{y:.5f}" z="{t:.5f}"/>' for x, y, t in V.tolist()))
        z.append("</vertices><triangles>\n")
        z.append("".join(f'<triangle v1="{a}" v2="{b}" v3="{c}"/>' for a, b, c in F.tolist()))
        z.append("</triangles></mesh></object>\n")
    z.append("</resources>\n<build>" + "".join(f'<item objectid="{k}"/>' for k in range(1, len(koerper) + 1)) + "</build>\n</model>\n")
    with zipfile.ZipFile(pfad, "w", zipfile.ZIP_DEFLATED) as d:
        d.writestr("[Content_Types].xml", '<?xml version="1.0" encoding="UTF-8"?>\n<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types"><Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/><Default Extension="model" ContentType="application/vnd.ms-package.3dmanufacturing-3dmodel+xml"/></Types>')
        d.writestr("_rels/.rels", '<?xml version="1.0" encoding="UTF-8"?>\n<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships"><Relationship Target="/3D/3dmodel.model" Id="rel0" Type="http://schemas.microsoft.com/3dmanufacturing/2013/01/3dmodel"/></Relationships>')
        d.writestr("3D/3dmodel.model", "".join(z))
