# Urheber: Tristan Glas, © 2026
"""Vom fertigen Teil zur Form: Schwindmaß, Bearbeitungszugabe, Teilung, Kerne, Speiser, Anguss und die beiden Formhälften.

Ablauf: Bohrungen und Stirnflächen bekommen Zugabe, das Rohteil wächst um das Schwindmaß, die Teilungsfläche folgt dem Umriss, Kerne liegen in
Kernmarken, jeder Wärmeknoten bekommt einen Speiser, der Anguss wird aus Gießzeit und Druckhöhe bemessen. Alles sind geschlossene Körper, die
exakt voneinander abgezogen werden (manifold3d). Eine Erstarrungsrechnung ersetzt das nicht: Die Auslegung ist die Handrechnung des Gießers.

Quellen (je Zahl steht der Buchstabe dabei):
  [K] VDG-Merkblatt K 200, Tab. 3.2 Schwindmaße für Gusseisen, Tab. 3.3 Zugaben oben / unten
  [I] ISO 8062:1994, Tab. 2 Bearbeitungszugaben (RMA), Tab. B.1 übliche Grade je Verfahren und Werkstoff
  [S] Sorelmetal, Ductile Iron: The Essentials of Gating and Risering, Kapitel 2 Speiser für Kugelgraphitguss
  [M] BUET, MME 346 Foundry Engineering, Versuch 6: Modulverhältnisse 1 : 1,1 : 1,2, Speiservolumen, Gießzeiten, Engstelle, Fließgeschwindigkeiten
  [D] Erbul u. a., DAAAM International Scientific Book 2017, Kap. 14, Tab. 3 und 4: Querschnitte Einguss, Lauf, Anschnitt
  [C] SFSA, Feeding & Risering Guidelines for Steel Castings: 3 % Erstarrungsschwindung, Speisungslängen
  [T] TALAT Lecture 3206, The Feeding of Castings: Aluminium 6 bis 7 % Volumendefizit
  [W] Lexikoneinträge Schwinden (Metallguss) und Metal casting: Schwindmaße Stahlguss, Temperguss, Aluminium, Volumendefizit Kupfer und Magnesium
  [G] steelinvestmentcasting.com, Glossary: Wachsmodell bis Gussteil, Aluminium 1,3 %, Stahl 2,1 %
  [U] Lehrbuch der Umformtechnik Bd. 2: Gratdicke 0,015 √A nach Brjuchanow und Rebelski, Gratbahnverhältnis 1,5 bis 13; Schwindmaß im Gesenk 1,2 bis 1,5 % für Stahl aus Gesenkunterlagen
  [X] Wikipedia, Investment casting: Keramikschale 5 bis 15 mm dick; US-Patent 5605943 und Machine Design, Net-shape metal parts: lösliche
      Wachskerne für Hinterschnitte, Wachswerkzeuge üblicherweise aus Aluminium
  [P] Druckguss: Anschnitt = Volumen / (Geschwindigkeit x Füllzeit), 20 bis 60 m/s, Füllzeit nach Wanddicke (Upmold, Die Casting Technology), Überläufe 5 bis 15 %
Ohne Buchstaben ist es eine Annahme. Alles, was der Gießer anders haben will, lässt sich überschreiben."""
import base64
import json
from functools import partial
from pathlib import Path
from types import SimpleNamespace

import manifold3d as mf
import numpy as np
from scipy import ndimage

from . import fertigung, kern

ARTEN = ("sandguss", "kokillenguss", "druckguss", "feinguss", "schmieden")
SCHWIND = dict(gjs=1.2, gjl=1.0, gjm=1.6, stahlguss=2.0, stahl=2.0, rostfrei=2.0, alguss=1.2, al=1.2, mg=1.2, cu=1.6)      # % linear [K], [W]; Magnesium und Kupfer Annahme
SCHWIND_WACHS = dict(alguss=1.3, al=1.3, stahlguss=2.1, stahl=2.1, rostfrei=2.1)      # mit dem Wachs [G]
SCHWIND_GESENK = dict(stahl=1.5, rostfrei=1.5, al=1.0, titan=0.9, mg=1.0, cu=1.5)     # [U], außer Stahl Annahme
RMA_MASS = (40, 63, 100, 160, 250, 400, 630, 1000, 1600, 2500, 4000)
RMA = dict(D=(0.3, 0.3, 0.5, 0.8, 1.0, 1.3, 1.5, 1.8, 2.0, 2.2, 2.5), E=(0.4, 0.4, 0.7, 1.1, 1.4, 1.8, 2.2, 2.5, 2.8, 3.2, 3.5), F=(0.5, 0.5, 1.0, 1.5, 2.0, 2.5, 3.0, 3.5, 4.0, 4.5, 5.0),
           G=(0.5, 0.7, 1.4, 2.2, 2.8, 3.5, 4.0, 5.0, 5.5, 6.0, 7.0), H=(0.7, 1.0, 2.0, 3.0, 4.0, 5.0, 6.0, 7.0, 8.0, 9.0, 10.0))      # mm [I] Tab. 2
GRAD = dict(sandguss="G", kokillenguss="F", druckguss="D", feinguss="E")               # [I] Tab. B.1, Stahlguss im Sand H
DEFIZIT = dict(gjs=4.0, gjl=4.0, gjm=5.0, stahlguss=3.0, stahl=3.0, rostfrei=3.0, alguss=6.5, al=6.5, mg=4.2, cu=4.9)      # Speisungsbedarf in % des Volumens [S], [C], [T], [W]; Temperguss Annahme
DICHTE = dict(alguss=2.5e-6, al=2.5e-6, mg=1.6e-6)                                     # Schmelze kg/mm³ [M], Magnesium Annahme, sonst 7,0e-6 [M]
TEMPO = dict(alguss=250.0, al=250.0, mg=250.0)                                         # höchstens im Anschnitt, mm/s [M], sonst 500 [M]
VERHAELTNIS = dict(gjs=(1.4, 1.2, 1.0), gjl=(1.4, 1.2, 1.0), alguss=(1.0, 2.0, 2.0), al=(1.0, 2.0, 2.0), mg=(1.0, 2.0, 2.0))      # Einguss : Lauf : Anschnitt [D], Leichtmetall nach Penn State, Casting Design Rules
NUTZ = 0.14                                                                            # so viel vom Zylinderspeiser fließt nach [M] Bild 3
SCHALE = 8.0                                                                           # Keramikschale in mm, üblich 5 bis 15 [X]
G = 9810.0
FARBEN = dict(roh="#9aa3ad", speiser="#c56a2d", anguss="#c99a2e", kern="#7d6bb0", unten="#b79d78", oben="#cbb794", modell_unten="#6f8fb5", modell_oben="#8aa6c8", ueberlauf="#a8763c", grat="#c99a2e",
              loeslich="#5f9e8f", kanal="#c99a2e", wachs="#d9cfa6", schale_unten="#b7aea4", schale_oben="#cdc5bb")


def zugabe(verfahren, gruppe, mass):
    """Bearbeitungszugabe in mm je Fläche nach ISO 8062 und der benutzte Grad."""
    if verfahren == "schmieden":
        return 1.5, "Annahme"
    grad = "H" if verfahren == "sandguss" and gruppe in ("stahlguss", "stahl", "rostfrei") else GRAD[verfahren]
    return RMA[grad][min(int(np.searchsorted(RMA_MASS, mass)), len(RMA_MASS) - 1)], f"Grad {grad}"


def schwindmass(verfahren, gruppe):
    t = SCHWIND_GESENK if verfahren == "schmieden" else {**SCHWIND, **SCHWIND_WACHS} if verfahren == "feinguss" else SCHWIND
    return t.get(gruppe, 1.5)


def giesszeit(gruppe, kg, wand):
    """Gießzeit in s aus Gießgewicht und Wanddicke [M]."""
    q = np.sqrt(kg)
    if gruppe == "gjs":
        return q * (2.08 if wand < 9.5 else 2.67 if wand <= 25 else 2.97)
    if gruppe == "gjl":
        return q * (1.63 if wand < 3.5 else 1.85 if wand < 8 else 2.2)
    if gruppe in ("alguss", "al", "mg"):
        return q / (0.99 if wand < 6 else 0.87 if wand <= 12 else 0.47)
    if gruppe in ("stahlguss", "stahl", "rostfrei"):
        return 1.78 * q
    return q * (1.34 + wand / 13.77)


# --- Körper --------------------------------------------------------------------------------------------------------------------------

def koerper(V, F):
    k = mf.Manifold(mf.Mesh64(np.asarray(V, np.float64), np.asarray(F, np.uint64)))
    if k.status() != mf.Error.NoError:
        raise ValueError("Die Oberfläche des Teils ist nicht geschlossen, daraus entsteht keine Form.")
    return k


def netz(k):
    m = k.to_mesh64()
    return np.asarray(m.vert_properties)[:, :3], np.asarray(m.tri_verts, np.int64)


def _rahmen(a):
    """Drehung, deren dritte Spalte a ist."""
    a = np.asarray(a, float) / np.linalg.norm(a)
    s = np.cross(a, [0, 0, 1.0] if abs(a[2]) < 0.9 else [1.0, 0, 0])
    s /= np.linalg.norm(s)
    return np.c_[s, np.cross(a, s), a]


def stab(p, q, r, r2=None, n=64, plan=None):
    """Zylinder oder Kegel von p nach q. plan: Liste, in der die Bauteile der Form für die STEP-Ausgabe mitgeschrieben werden (formstep)."""
    p, q = np.asarray(p, float), np.asarray(q, float)
    if plan is not None:
        plan.append(("kegel", p, q, float(r), float(r if r2 is None else r2)))
    l = float(np.linalg.norm(q - p))
    return mf.Manifold.cylinder(l, r, r if r2 is None else r2, n).transform(np.c_[_rahmen(q - p), p])


def huelle(P, plan=None):
    if plan is not None:
        plan.append(("huelle", np.asarray(P, float)))
    return mf.Manifold.hull_points(np.asarray(P, float))


def summe(k):
    k = [q for q in k if not q.is_empty()]
    return mf.Manifold.batch_boolean(k, mf.OpType.Add) if k else mf.Manifold()


def quader(lo, hi):
    lo, hi = np.asarray(lo, float), np.asarray(hi, float)
    return mf.Manifold.cube((hi - lo).tolist()).translate(lo.tolist())


def _ohne_splitter(k, anteil=1e-4):
    """Lose Krümel weglassen, die an der Teilung zwischen Umriss und Fläche stehen bleiben."""
    t = k.decompose()
    if len(t) < 2:
        return k
    v = [q.volume() for q in t]
    return summe([q for q, w in zip(t, v) if w > anteil * max(v)])


def stuecke(k):
    """Netz, dazu je Dreieck die Nummer seines Stücks und je Stück Volumen und mittlere Dicke. decompose() braucht bei tausend Krümeln zu viel Speicher."""
    from scipy.sparse import coo_matrix
    from scipy.sparse.csgraph import connected_components
    V, F = netz(k)
    if not len(F):
        return V, F, np.zeros(0, int), np.zeros(0), np.zeros(0)
    e = np.r_[F[:, :2], F[:, 1:]]
    n, nr = connected_components(coo_matrix((np.ones(len(e), np.int8), (e[:, 0], e[:, 1])), shape=(len(V), len(V))), directed=False)
    nr = nr[F[:, 0]]
    a, b, c = V[F].transpose(1, 0, 2)
    v = np.bincount(nr, (a * np.cross(b, c)).sum(1) / 6, n)
    f = np.bincount(nr, np.linalg.norm(np.cross(b - a, c - a), axis=1) / 2, n)
    return V, F, nr, v, 2 * v / np.maximum(f, 1e-9)


class Flaeche:
    """Teilungsfläche als Höhe über (x, y), zwischen den Stützpunkten geradlinig, außen konstant fortgesetzt."""

    def __init__(self, z, o, h, rand=0):
        """rand: So viele Reihen der Fläche liegen ringsum außerhalb des Gitters vom Teil. z hat danach die Größe dieses Gitters."""
        self.ganz, self.o, self.h = np.asarray(z, float), np.asarray(o, float)[:2] - rand * h, float(h)
        self.z = self.ganz[rand:self.ganz.shape[0] - rand, rand:self.ganz.shape[1] - rand]
        self.eben, self.fein = float(np.ptp(self.ganz)) < 1e-6, bool(rand)

    def __call__(self, x, y):
        q = np.stack([(np.asarray(x, float) - self.o[0]) / self.h, (np.asarray(y, float) - self.o[1]) / self.h])
        return ndimage.map_coordinates(self.ganz, q.reshape(2, -1), order=1, mode="nearest").reshape(np.shape(x))

    def darunter(self, lo, hi, dz=0.0, grob=False):
        """Alles unter der Fläche (um dz verschoben) im Quader lo..hi. grob: nur fürs Bild."""
        if self.eben:
            return quader(lo, (hi[0], hi[1], float(self.z.flat[0]) + dz))
        if self.fein and not grob:                                           # genau auf den Stützpunkten, sonst verschleifen steile Stufen
            achsen = [np.unique(np.clip(self.o[i] + self.h * np.arange(np.floor((lo[i] - self.o[i]) / self.h), np.ceil((hi[i] - self.o[i]) / self.h) + 1), lo[i], hi[i])) for i in (0, 1)]
        else:
            s = max(self.h, max(hi[0] - lo[0], hi[1] - lo[1]) / 260)
            achsen = [np.linspace(lo[i], hi[i], int(np.ceil((hi[i] - lo[i]) / s)) + 1) for i in (0, 1)]
        nx, ny = map(len, achsen)
        x, y = np.meshgrid(*achsen, indexing="ij")
        oben = np.c_[x.ravel(), y.ravel(), self(x, y).ravel() + dz]
        unten = oben.copy()
        unten[:, 2] = lo[2]
        n = nx * ny
        i = np.arange(n).reshape(nx, ny)
        a, b, c, d = i[:-1, :-1].ravel(), i[1:, :-1].ravel(), i[1:, 1:].ravel(), i[:-1, 1:].ravel()
        F = [np.c_[a, b, c], np.c_[a, c, d], np.c_[a, c, b] + n, np.c_[a, d, c] + n]
        for r, um in ((i[:, 0], 0), (i[-1, :], 0), (i[:, -1], 1), (i[0, :], 1)):
            p, q = (r[:-1], r[1:]) if not um else (r[1:], r[:-1])
            F += [np.c_[p + n, q + n, q], np.c_[p + n, q, p]]
        return koerper(np.r_[oben, unten], np.concatenate(F))


def durchzug(voll, o, h, rand):
    """Teilungsfläche, die jede Säule des Teils zwischen Unter- und Oberkante trifft: Dann klemmt nur, was übereinander liegt.
    Dazwischen spannt sie sich glatt wie eine Haut, außen läuft sie auf eine Ebene aus. rand: Reihen, die ringsum dazukommen."""
    a = voll < 0
    hat, k = a.any(2), np.arange(voll.shape[2])
    i, j = np.nonzero(hat)

    def kante(erste, s):                                        # Nulldurchgang zwischen zwei Gitterpunkten
        innen, aussen = voll[i, j, erste], voll[i, j, np.clip(erste + s, 0, len(k) - 1)]
        return erste + s * np.clip(innen / np.minimum(innen - aussen, -1e-9), 0, 1)
    u, v = np.zeros(hat.shape), np.zeros(hat.shape)
    u[i, j], v[i, j] = kante(a.argmax(2)[i, j], -1), kante(len(k) - 1 - a[:, :, ::-1].argmax(2)[i, j], 1)
    luft = np.minimum(0.25 * (v - u), 0.6 / h)                  # nicht genau auf die Kante
    u, v = np.pad(u + luft, rand), np.pad(v - luft, rand)
    # Der Umriss liegt zwischen den Gitterpunkten, darum hält die Fläche die Höhe noch eine Reihe weiter
    weit, (ni, nj) = ndimage.distance_transform_edt(~np.pad(hat, rand), return_indices=True)
    fest = weit < 1.5
    u, v = np.where(fest, u[ni, nj], -np.inf), np.where(fest, v[ni, nj], np.inf)
    mitte = float(np.median(((u + v) / 2)[fest]))
    aussen = np.ones(fest.shape, bool)
    aussen[3:-3, 3:-3] = False
    u[aussen], v[aussen] = mitte, mitte
    z = None
    for s in (16, 8, 4, 2, 1):                                  # grob anfangen, jede Stufe übernimmt die Lösung der vorigen
        U, V = u[::s, ::s], v[::s, ::s]
        z = np.full(U.shape, mitte) if z is None else ndimage.zoom(z, 2, order=1, grid_mode=False)[:U.shape[0], :U.shape[1]] if min(2 * q - r for q, r in zip(z.shape, U.shape)) >= 0 else np.full(U.shape, mitte)
        z = np.clip(z, U, V)
        feld_ = np.add.outer(np.arange(z.shape[0]), np.arange(z.shape[1])) % 2
        for _ in range(400 if s > 1 else 250):
            for farbe in (0, 1):
                q = np.pad(z, 1, mode="edge")
                neu = z + 1.85 * ((q[2:, 1:-1] + q[:-2, 1:-1] + q[1:-1, 2:] + q[1:-1, :-2]) / 4 - z)
                z = np.where(feld_ == farbe, np.clip(neu, U, V), z)
    for _ in range(3):                                          # Knicke an den Kanten brechen
        z = np.clip(ndimage.gaussian_filter(z, 1.0, mode="nearest"), u, v)
    return Flaeche(o[2] + h * z, o, h, rand)


# --- Rohteil -------------------------------------------------------------------------------------------------------------------------

def _kontur(a, r, w):
    """Punkte der Bohrung oder des Langlochs mit Radius r unter den Winkeln w, in der Ebene von _rahmen(a.a)."""
    q = r * np.c_[np.cos(w), np.sin(w)]
    if a.l:
        s = (_rahmen(a.a).T @ a.s)[:2] * a.l
        q = q + np.where(q @ s >= 0, 1.0, -1.0)[:, None] * s
    return q


def _drin(polygone, q):
    """Welche Punkte in den Polygonen liegen, Löcher zählen nicht."""
    m = np.zeros(len(q), bool)
    for c in polygone:
        d = np.roll(c, -1, 0)
        for (x0, y0), (x1, y1) in zip(c, d):
            k = (y0 > q[:, 1]) != (y1 > q[:, 1])
            m ^= k & (q[:, 0] < (x1 - x0) * (q[:, 1] - y0) / ((y1 - y0) or 1e-30) + x0)
    return m


def umfang(P, a, n=360):
    """Wo eine Bohrung wirklich Wand hat: (Anteil des Umfangs, Winkel mit Wand, von z, bis z). Eine Nut am Rand ist nur zum Teil umschlossen."""
    T = np.c_[_rahmen(a.a), a.p]
    R = T[:, :3]
    lokal = P.transform(np.c_[R.T, -R.T @ a.p])
    w = np.linspace(0, 2 * np.pi, n, endpoint=False)
    q = _kontur(a, a.R + 0.5, w)
    z = np.linspace(-0.49, 0.49, 25) * a.L
    m = np.array([_drin(lokal.slice(float(v)).to_polygons(), q) for v in z])
    winkel, je = m.any(0), m.mean(1)
    if not winkel.any():
        return 0.0, winkel, 0.0, 0.0
    hat = z[je > 0.5 * je.max()]
    return float(winkel.mean()), winkel, float(hat[0]), float(hat[-1])


def _abschnitte(a, winkel, innen, aussen):
    """Ringstücke zwischen zwei Radien, nur dort, wo die Bohrung Wand hat."""
    n = len(winkel)
    w = np.linspace(0, 2 * np.pi, n, endpoint=False)
    start = [i for i in range(n) if winkel[i] and not winkel[i - 1]]
    aus = []
    for i in start:
        k = 1
        while winkel[(i + k) % n]:
            k += 1
        if k > 2:
            j = np.arange(i, i + k) % n
            aus.append(np.r_[_kontur(a, aussen, w[j]), _kontur(a, innen, w[j])[::-1]])
    return aus


def _bohrung(a, r, l0, l1, plan=None):
    """Bohrung oder Langloch als Vollkörper, Radius r, von l0 bis l1 längs der Achse."""
    if not a.l:
        return stab(a.p + l0 * a.a, a.p + l1 * a.a, r, n=128, plan=plan)
    w = np.linspace(0, 2 * np.pi, 96, endpoint=False)
    rund = r * (np.outer(np.cos(w), a.s) + np.outer(np.sin(w), np.cross(a.a, a.s)))
    return huelle(np.concatenate([a.p + s * a.l * a.s + z * a.a + rund for s in (1, -1) for z in (l0, l1)]), plan)


def rohteil(P, bohrungen, zug, ab, plan=None):
    """Zugabe an Bohrungen und Stirnflächen. ab(Durchmesser, Weite nach Abzug der Zugabe, Länge): Wird die Bohrung gegossen? Rückgabe: Rohteil, dazu die Bohrungen, die gegossen werden, und die voll bleiben."""
    dazu, weg, offen, voll, ganz = [], [], [], [], []
    for a in bohrungen:
        r = a.R - zug
        anteil, winkel, z0, z1 = umfang(P, a)
        nut = anteil < 0.97                                     # am Rand offen: Zugabe nur auf der Wand, kein Kern, nichts zu bohren
        if nut and not anteil:
            continue
        T = np.c_[_rahmen(a.a), a.p]                            # KOS der Bohrung, z längs der Achse
        R = T[:, :3]
        if nut:
            ring = _abschnitte(a, winkel, max(r, 0.5), a.R + 0.25)
            for c in ring:
                dazu.append(mf.CrossSection([c]).extrude(z1 - z0).translate((0, 0, z0)).transform(T))
                if plan is not None:
                    plan.append(("prisma", np.c_[c, np.full(len(c), z0)] @ R.T + a.p, (z1 - z0) * a.a))
        else:
            ring, z0, z1 = [], -a.L / 2, a.L / 2
            ganz.append(a)
            (offen if ab(2 * a.R, 2 * r, a.L) else voll).append(a)
            dazu.append(_bohrung(a, a.R + 0.25, z0, z1, plan))
        rand = max(a.kante, a.fase) + 0.3
        lokal = P.transform(np.c_[R.T, -R.T @ a.p])
        kreis = mf.CrossSection.circle(a.R + a.l + 1.3 * a.wand + a.kante + 1.0, 128)
        for s in (1, -1):                                       # Stirnfläche: Querschnitt dicht darunter bis zur Zugabe hinausziehen
            z = z1 - rand if s > 0 else z0 + rand
            q = lokal.slice(z) ^ kreis
            q = q + mf.CrossSection.circle(a.R + 0.3, 128) if not a.l and not nut else q
            for c in ring:
                q = q + mf.CrossSection([c])
            hoch = rand + zug
            dazu.append(q.extrude(hoch).translate((0, 0, z if s > 0 else z - hoch)).transform(T))
            if plan is not None:
                for v in q.simplify(0.01).to_polygons():
                    w = np.roll(v, -1, 0)
                    if (v[:, 0] * w[:, 1] - v[:, 1] * w[:, 0]).sum() > 0:
                        plan.append(("prisma", np.c_[v, np.full(len(v), z)] @ R.T + a.p, s * hoch * a.a))
        if not nut and ab(2 * a.R, 2 * r, a.L):
            weg.append(_bohrung(a, r, -a.L / 2 - zug - 1, a.L / 2 + zug + 1))
    roh = summe([P] + dazu)
    fuellung = summe([roh] + [_bohrung(a, a.R + 0.25, -a.L / 2 - zug, a.L / 2 + zug) for a in ganz])
    return (fuellung - summe(weg) if weg else fuellung), fuellung, offen, voll


def feld(k, h, rand=6):
    """Abstandsfeld eines Körpers: (g, Ursprung). Innen negativ."""
    V, F = netz(k)
    lo, hi = V.min(0) - rand * h, V.max(0) + rand * h
    n = np.ceil((hi - lo) / h).astype(int) + 1
    return kern.netzabstand(V[F], n, lo, h, 4 * h), lo


def modul(V, A, M, wo, r):
    """Modul der Umgebung einer dicken Stelle: Volumen durch kühlende Oberfläche in einer Kugel um sie, der Schnittrand zählt nicht mit [S]."""
    zellen, h, o, g = V
    i = np.maximum(((wo - r - o) / h).astype(int), 0)
    j = ((wo + r - o) / h).astype(int) + 2
    s = tuple(slice(a, b) for a, b in zip(i, j))
    q = np.stack(np.meshgrid(*[np.arange(a, a + n) for a, n in zip(i, g[s].shape)], indexing="ij"), -1) * h + o - wo
    drin = (q * q).sum(-1) < r * r
    v = float(np.clip(0.5 - g[s][drin] / h, 0, 1).sum()) * h**3
    f = float(A[((M - wo)**2).sum(1) < r * r].sum())
    return min(v / max(f, 1e-9), r)


# --- Auslegung -----------------------------------------------------------------------------------------------------------------------

class Form:
    def __init__(self, P, bohrungen, werkstoff, verfahren, zug=None, wahl=None, melde=lambda *_: None):
        """P: Körper des fertigen Teils in mm, bohrungen: mit p, a, R, L, wand, zug: Auszugsrichtung, alles im selben Koordinatensystem."""
        self.w, self.art, self.gruppe, self.melde = werkstoff, verfahren, werkstoff.get("gruppe") or "gjs", melde
        self.wahl = {k: v for k, v in (wahl or {}).items() if v not in (None, "")}
        self.punkte, self.teile, self.eigen = [], {}, {}
        V, _ = netz(P)
        self.mass = float(np.ptp(V, axis=0).max())
        z, self.grad = zugabe(verfahren, self.gruppe, self.mass)
        self.zug_mm = float(self.wahl.get("zugabe", z))
        self.schwind = float(self.wahl.get("schwindmass", schwindmass(verfahren, self.gruppe)))
        v = fertigung.VERFAHREN[verfahren]
        ab = partial(fertigung.vorgegossen, verfahren, self.gruppe, oeffnung=v.get("oeffnung") or 0.0)
        melde("Rohteil")
        plan = []
        roh, fuellung, self.offen, self.voll = rohteil(P, bohrungen, self.zug_mm, ab, plan)
        self._ausrichten(roh, V, zug, bohrungen)
        s = 1 + self.schwind / 100
        self.s, self.T = s, np.c_[self.R * s, -(self.R @ self.mitte) * s]      # Bauraum -> Form: drehen, um das Schwindmaß vergrößern
        self.roh, self.fuellung, self.fertig = (q.transform(self.T) for q in (roh, fuellung, P))
        um = lambda q: q @ self.T[:, :3].T + self.T[:, 3]       # noqa: E731
        self.plan = [(k[0], um(k[1]), um(k[2]), k[3] * s, k[4] * s) if k[0] == "kegel" else (k[0], um(k[1]), *(q @ self.T[:, :3].T for q in k[2:])) for k in plan]
        self.h = float(np.clip(self.mass * s / (450 if verfahren == "feinguss" else 250), 0.8, 2.5))
        self.g, self.o = feld(self.roh, self.h)

    def _ausrichten(self, roh, V, zug, bohrungen=()):
        """z = Auszugsrichtung, die dicken Stellen nach oben, x längs der längeren Seite."""
        if zug is None:
            c = V - V.mean(0)
            zug = np.linalg.svd(c[::max(1, len(c) // 20000)], full_matrices=False)[2][2]      # flachste Lage
            nah = max((np.asarray(b.a, float) for b in bohrungen), key=lambda a: abs(a @ zug), default=None)
            if nah is not None and abs(nah @ zug) > 0.96:       # fast parallel zu Bohrungen: genau danach, dann stehen deren Kerne in Ziehrichtung
                zug = nah * np.sign(nah @ zug)
        z = np.asarray(zug, float) / np.linalg.norm(zug)
        if self.wahl.get("wenden"):
            z = -z
        q = V @ _rahmen(z)[:, :2]
        w = np.radians(np.arange(0, 90, 1.0))
        breite = np.stack([np.ptp(q @ np.array([[np.cos(a), -np.sin(a)], [np.sin(a), np.cos(a)]]), axis=0) for a in w])
        a = w[breite.prod(1).argmin()]
        x = _rahmen(z)[:, :2] @ np.array([np.cos(a), np.sin(a)])
        y = np.cross(z, x)
        if np.ptp(V @ y) > np.ptp(V @ x):
            x, y = y, -x
        self.R = np.stack([x, y, z])
        self.mitte = (V.min(0) + V.max(0)) / 2

    def _sag(self, titel, wert, gut=None, text=""):
        self.punkte.append(dict(titel=titel, wert=wert, gut=gut, text=text))

    def hin(self, p):
        return self.T[:, :3] @ np.asarray(p, float) + self.T[:, 3]

    # --- Kerne und Teilung ---

    def _kerne(self):
        """Je gegossener Bohrung ein Kern mit Marken an beiden Enden. Stößt eine Marke ans Teil, trägt die andere allein."""
        self.kerne, self.marken, self.achsen = [], [], []
        for a in list(self.offen):
            p, ach = self.hin(a.p), self.R @ a.a
            r, halb = (a.R - self.zug_mm) * self.s, (a.L / 2 + self.zug_mm) * self.s
            quer = abs(ach[2]) < 0.94
            q = SimpleNamespace(p=p, a=ach, s=self.R @ a.s, l=a.l * self.s)
            lang = float(np.clip(1.0 * r * 2, 15.0, 60.0))
            seiten = []
            for s in (1, -1):
                k = _bohrung(q, r + 1.0, *sorted((s * halb, s * (halb + lang))))
                frei = (k ^ self.roh).volume() < 0.002 * k.volume()
                seiten.append((s, frei))
            tragend = [s for s, f in seiten if f]
            if not tragend:
                self.offen.remove(a)
                self.voll.append(a)
                self.roh = self.roh + _bohrung(q, r + 0.05, -halb + 0.01, halb - 0.01, self.plan)
                self._sag("Kern " + a.name, "kein Platz für Kernmarken", None, "Die Bohrung wird voll gegossen und danach gebohrt.")
                continue
            lang *= 1.5 if len(tragend) == 1 else 1.0
            enden = [halb + (lang if s in tragend else 0) for s in (1, -1)]
            self.kerne.append((a.name, _bohrung(q, r, -enden[1], enden[0], self.plan)))
            for s in tragend:
                self.marken.append(_bohrung(q, r + 0.3, *sorted((s * (halb - 0.02), s * (halb + lang + 0.5))), self.plan))
            self.achsen.append((p, ach, r + q.l, enden, quer))

    def _teilung(self):
        """Höhe der Teilung über (x, y): am Teil so, dass beide Hälften ausheben, an Kernen auf Höhe der Achse."""
        h, g = self.h, self.g
        voll = feld_auf(summe([self.roh] + [k for _, k in self.kerne]), g.shape, self.o, h)
        if self.art == "feinguss":                              # Stahl oder Aluminium steht auch an steilen Stufen, Sand nicht
            self.naht = durchzug(voll, self.o, h, int(np.ceil(45 / h)))
            return self._ausheben(voll)
        zp, eben = fertigung.teilung(voll, h, 2)
        z = self.o[2] + h * np.broadcast_to(zp, g.shape[:2])
        x, y = (self.o[i] + h * np.arange(g.shape[i]) for i in (0, 1))
        X, Y = np.meshgrid(x, y, indexing="ij")
        if not eben:
            z = ndimage.gaussian_filter(z, 2.0 / h, mode="nearest")
        belegt = (voll < 0).any(2)
        if not eben:                                            # weiter draußen läuft die Fläche eben aus, dort liegen die Kästen aufeinander
            weit = ndimage.distance_transform_edt(~belegt) * h
            u = np.clip((weit - 12) / 45, 0, 1)
            u = u * u * (3 - 2 * u)
            z = z * (1 - u) + float(np.median(z[belegt])) * u
        gewicht, summe_ = np.zeros_like(X), np.zeros_like(X)
        for p, a, r, enden, quer in self.achsen:
            if not quer:
                continue
            q = a[:2] / np.linalg.norm(a[:2])
            t = (X - p[0]) * q[0] + (Y - p[1]) * q[1]
            c = np.linalg.norm(a[:2])
            d = np.hypot(np.abs((X - p[0]) * -q[1] + (Y - p[1]) * q[0]) - r - 2, 0) * (np.abs((X - p[0]) * -q[1] + (Y - p[1]) * q[0]) > r + 2)
            e = np.maximum(np.maximum(t - enden[0] * c - 1, -enden[1] * c - 1 - t), 0)
            u = np.clip(1 - np.hypot(d, e) / max(14.0, 0.8 * r), 0, 1)
            u = u * u * (3 - 2 * u)
            hoehe = p[2] + a[2] / c * np.clip(t, -enden[1] * c, enden[0] * c)
            gewicht, summe_ = gewicht + u, summe_ + u * hoehe
        eben = eben and gewicht.max(initial=0) < 1e-6
        if gewicht.any():
            m = np.maximum(gewicht, 1)
            z = z * (1 - np.minimum(gewicht, 1)) + summe_ / m
        self.naht = Flaeche(z, self.o, h)
        return self._ausheben(voll)

    def _ausheben(self, voll):
        """Was an der Teilung nicht aushebt."""
        h = self.h
        offen = fertigung.entformbar(voll, h, 2, 0.0, None, (self.naht.z - self.o[2]) / h)
        fehlt = ndimage.binary_opening((offen < -0.6 * h) & (voll > 0.6 * h))
        self._ausgehoben = offen, voll, fehlt
        self.hinterschnitt = float(fehlt.sum()) / float((voll < 0).sum())
        self.sprung = float(np.ptp(self.naht.z[(voll < 0).any(2)])) if (voll < 0).any() else 0.0
        return self.naht

    # --- Speiser ---

    def _knoten(self):
        """Wärmeknoten mit Modul, dickste zuerst."""
        h, o, g = self.h, self.o, self.g
        V, F = netz(self.roh.refine_to_length(2 * h))           # kleine Dreiecke, sonst fehlt an langen glatten Stäben die Kühlfläche
        A = np.linalg.norm(np.cross(V[F[:, 1]] - V[F[:, 0]], V[F[:, 2]] - V[F[:, 0]]), axis=1) / 2
        M = V[F].mean(1)
        wand = float(self.w.get("_wand") or 4.0)
        d = fertigung.tiefe(g, h)
        self.dicke = 2 * float(np.median(d[(d > 0) & (d >= ndimage.maximum_filter(d, 3))]))      # mittlere Wand
        aus = []
        for k in fertigung.waermeknoten(g, h, max(0.75 * wand, 2 * h)):
            p = o + h * np.asarray(k["i"], float)
            aus.append(dict(p=p, r=k["r"], M=modul((None, h, o, g), A, M, p, 2.2 * k["r"] + h)))
        zellen = np.argwhere(g < 0)[:: max(1, int((g < 0).sum() // 60000))] * h + o
        if aus:
            nah = np.stack([((zellen - k["p"])**2).sum(1) for k in aus]).argmin(0)
            for i, k in enumerate(aus):
                k["anteil"] = float((nah == i).mean()) * self.roh.volume()
        return sorted(aus, key=lambda k: -k["M"])

    def _speiser(self, knoten):
        """Zylinderspeiser mit Hals über jedem Knoten. Rückgabe: Liste mit Mitte, Durchmesser, Höhe, Hals."""
        eisen = self.gruppe in ("gjs", "gjl")
        defizit = DEFIZIT.get(self.gruppe, 5.0) / 100
        oben = np.where((self.g < 0).any(2), self.o[2] + self.h * (self.g.shape[2] - 1 - (self.g < 0)[:, :, ::-1].argmax(2)), -np.inf)
        aus, ohne = [], 0
        sperr = [(p[:2] + a[:2] * 0, r + 6) for p, a, r, _, quer in self.achsen if not quer]
        for k in knoten:
            M = k["M"]
            if eisen and M < 4.0:
                ohne += 1
                continue
            if eisen and any(np.linalg.norm(k["p"] - q["p"]) < 10 * q["mn"] for q in aus):      # so weit speist der dickere Nachbar mit [S]
                ohne += 1
                continue
            mn = M * float(np.interp(M, (6.1, 10.0, 19.0), (0.9, 0.8, 0.6))) if self.gruppe == "gjs" else 1.1 * M      # [S] Fallbeispiele, sonst [M]
            mf_ = 1.2 * mn if self.gruppe == "gjs" else 1.2 * M
            D = mf_ * 7 / 1.5                                   # Zylinder H = 1,5 D, Boden kühlt nicht: M = 1,5 D / 7
            bedarf = defizit * k["anteil"] / (NUTZ - defizit)
            D = max(D, (bedarf * 4 / (1.5 * np.pi))**(1 / 3), 20.0)
            d = min(4 * mn, 0.9 * D)                            # runder Hals: M = d / 4
            schritt = max(2.0, D / 16)
            v = np.arange(-(D - d) / 2, (D - d) / 2 + 1e-6, schritt) if D - d > 2 * schritt else np.zeros(1)
            beste = None
            for dx in v:
                for dy in v:
                    if np.hypot(dx, dy) > (D - d) / 2 + 1e-6:
                        continue
                    c = k["p"][:2] + (dx, dy)
                    z = self._hoechste(oben, c, D / 2 + 3)
                    weg = sum(max(0.0, D / 2 + r + 3 - np.linalg.norm(c - q)) for q, r in sperr)
                    wert = z + 0.1 * np.hypot(dx, dy) + 20 * weg
                    if beste is None or wert < beste[0]:
                        beste = wert, c, z
            _, c, z = beste
            unten = z + max(4.0, 0.12 * D)
            aus.append(dict(p=k["p"], mn=mn, c=c, D=float(D), H=float(1.5 * D), d=float(d), z=float(unten), M=float(M), hals=float(unten - self._hoechste(oben, k["p"][:2], d / 2))))
        i = 0
        while i < len(aus):                                     # Speiser, die sich berühren, werden einer
            j = next((j for j in range(i + 1, len(aus)) if np.linalg.norm(aus[i]["c"] - aus[j]["c"]) < (aus[i]["D"] + aus[j]["D"]) / 2 + 8), None)
            if j is None:
                i += 1
                continue
            b, a = aus.pop(j), aus[i]
            a["z"] = max(a["z"], b["z"])
            a.setdefault("mit", []).extend([b] + b.pop("mit", []))
        self.ohne_speiser = ohne
        return aus

    def _hoechste(self, oben, c, r):
        n = int(np.ceil(r / self.h)) + 1
        i, j = (int(round((c[q] - self.o[q]) / self.h)) for q in (0, 1))
        s = oben[max(i - n, 0):max(i + n + 1, 0), max(j - n, 0):max(j + n + 1, 0)]
        if not s.size:
            return float(oben.max())
        x, y = np.meshgrid(np.arange(s.shape[0]) + max(i - n, 0) - i, np.arange(s.shape[1]) + max(j - n, 0) - j, indexing="ij")
        q = s[np.hypot(x, y) * self.h <= r]
        q = q[np.isfinite(q)]
        return float(q.max()) if len(q) else float(self.naht(c[0], c[1]))

    def _speiserkoerper(self, s, plan=None):
        """Körper eines Speisers mit Hals und Kerbe im Deckel, damit er offen bleibt und nachsaugt [S]."""
        alle = [s] + s.get("mit", [])
        if len(alle) == 1:
            rumpf = stab((*s["c"], s["z"]), (*s["c"], s["z"] + s["H"]), s["D"] / 2, n=96, plan=plan)
        else:
            w = np.linspace(0, 2 * np.pi, 96, endpoint=False)
            rumpf = huelle(np.concatenate([np.c_[q["c"][0] + q["D"] / 2 * np.cos(w), q["c"][1] + q["D"] / 2 * np.sin(w), np.full(96, z)] for q in alle for z in (s["z"], s["z"] + q["H"])]), plan)
        D, oben = s["D"], s["z"] + s["H"]
        kerbe = stab((*s["c"], oben - 0.26 * D), (*s["c"], oben + 0.01), 0.01, 0.15 * D)
        if plan is not None:
            plan.append(("sand", np.array((*s["c"], oben - 0.26 * D)), np.array((*s["c"], oben + 0.01)), 0.01, 0.15 * D))
        haelse = [stab(q["p"], (q["p"][0], q["p"][1], s["z"] + 1), q["d"] / 2, plan=plan) for q in alle]
        return summe([rumpf - kerbe] + haelse)

    # --- Anguss ---

    def _bahn(self, punkte, b, h, unten, schraeg=0.12):
        """Kanal längs der Punkte auf der Teilung, Breite b, Höhe h, nach oben oder (unten) nach unten, zur Teilung hin breiter."""
        k = []
        p = np.asarray(punkte, float)
        for a, c in zip(p[:-1], p[1:]):
            n = max(1, int(np.ceil(np.linalg.norm(c - a) / 6.0)))
            k += [a + (c - a) * i / n for i in range(n)]
        k.append(p[-1])
        k = np.asarray(k)
        z = self.naht(k[:, 0], k[:, 1])
        q = p[-1] - p[0]
        q = q / max(np.linalg.norm(q), 1e-9)
        n = np.array([-q[1], q[0]])
        s = -1 if unten else 1
        ecken = []
        for (x, y), hz in zip(k, z):
            e = [(np.array([x, y]) + n * u * b / 2, hz - s * 0.4) for u in (1, -1)] + [(np.array([x, y]) + n * u * (b / 2 - schraeg * h), hz + s * h) for u in (1, -1)]
            ecken.append(np.array([(*xy, w) for xy, w in e]))
        return summe([huelle(np.r_[a, c], self.plan) for a, c in zip(ecken[:-1], ecken[1:])])

    def _sperre(self, luft=6.0):
        """Grundriss der Kerne samt Marken: Dort darf kein Kanal liegen."""
        sperre = np.zeros(self.g.shape[:2], bool)
        X, Y = np.meshgrid(*(self.o[i] + self.h * np.arange(self.g.shape[i]) for i in (0, 1)), indexing="ij")
        for p, a, r, enden, quer in self.achsen:
            q = a[:2] / max(np.linalg.norm(a[:2]), 1e-9) if quer else np.array([1.0, 0])
            c = np.linalg.norm(a[:2]) if quer else 0.0
            u, w = (X - p[0]) * q[0] + (Y - p[1]) * q[1], -(X - p[0]) * q[1] + (Y - p[1]) * q[0]
            sperre |= (np.abs(w) < r + luft) & (u < enden[0] * c + luft + 2) & (u > -enden[1] * c - luft - 2) if quer else np.hypot(u, w) < r + luft
        return sperre

    def _anguss(self, speiser):
        """Einguss, Lauf und Anschnitte. Querschnitte aus Gießzeit und Druckhöhe, Anschnitte dort, wo das Teil am Umriss dick genug ist."""
        h, g, o = self.h, self.g, self.o
        rho = DICHTE.get(self.gruppe, 7.0e-6)
        V = self.roh.volume() + sum(self._speiserkoerper(s).volume() for s in speiser)
        kg = 1.08 * V * rho
        t = giesszeit(self.gruppe, kg, self.dicke)
        steht = g < 0
        lo, hi = self.o[2] + h * steht.argmax(2), self.o[2] + h * (g.shape[2] - 1 - steht[:, :, ::-1].argmax(2))
        hat = steht.any(2)
        naht = self.naht.z
        zo = float(hi[hat].max())
        self.oben = max([zo + 45.0] + [s["z"] + max(q["H"] for q in [s] + s.get("mit", [])) + 25 for s in speiser])
        H = self.oben - float(np.median(naht[hat]))
        h2 = float(hi[hat].max() - lo[hat].min())
        h1 = float(max(hi[hat].max() - np.median(naht[hat]), 0))
        hp = max(H - 0.5 * h1**2 / h2, 0.3 * H)
        engst = kg / (rho * t * 0.8 * np.sqrt(2 * G * hp))      # Bernoulli mit Ausflussziffer 0,8 [M]
        vh = VERHAELTNIS.get(self.gruppe, (1.0, 1.2, 1.6))
        klein = min(vh)
        ein, lauf, an = (engst * q / klein for q in vh)
        tempo = TEMPO.get(self.gruppe, 500.0)
        if vh[2] >= vh[0]:                                      # drucklos: der Anschnitt darf so groß werden, dass die Schmelze ruhig eintritt
            an = max(an, min(kg / (rho * t * tempo), 3 * an))
        ein, lauf = max(ein, 50.0), max(lauf, 50.0)
        blech = float(np.clip(0.5 * self.dicke, 2.5, 12.0))     # halbe Wand, sonst entsteht am Anschnitt ein neuer Knoten [M]
        n = int(np.clip(np.ceil(max(an / (blech * 6 * blech), self.mass / 160)), 2, 8))
        breit = max(an / n / blech, 2.5 * blech)
        d_ein = 2 * np.sqrt(ein / np.pi)
        b_lauf = max(6.0, np.sqrt(lauf / 1.2))
        # Wo darf angeschnitten werden: Teilung liegt im Material und nach innen bleibt es dick genug
        tief = fertigung.tiefe(g, h)
        iz = np.clip(np.rint((naht - o[2]) / h).astype(int), 0, g.shape[2] - 1)
        mitte = np.take_along_axis(tief, iz[:, :, None], 2)[:, :, 0]
        sperre = self._sperre()
        hat2 = hat | sperre
        beste = None
        for achse in (0, 1):
            for s in (1, -1):
                f = lambda q: np.moveaxis(q, achse, 0)[::s]      # noqa: E731, vorn liegt der Lauf
                A, S, T_ = f(hat), f(sperre), f(mitte)
                k0 = int(np.nonzero(f(hat2).any(1))[0][0])       # erste belegte Reihe
                abstand = max(15.0, 1.2 * d_ein, b_lauf / 2 + 10)
                reihe = k0 - abstand / h
                # Vorn liegende Speiser halten den Lauf auf Abstand
                for q in speiser:
                    for r in [q] + q.get("mit", []):
                        kante = ((r["c"][achse] - o[achse]) / h) if s > 0 else (A.shape[0] - 1 - (r["c"][achse] - o[achse]) / h)
                        reihe = min(reihe, kante - (r["D"] / 2 + b_lauf + 6) / h)
                erste = np.where(A.any(0), A.argmax(0), -1)
                for teiler in (1.0, 0.6, 0.36):                  # passt der breite Anschnitt nicht oft genug an die Seite, dann schmalere
                    m_, b_ = int(np.ceil(n / teiler)), max(breit * teiler, 2.0 * blech)
                    halb = max(1, int(round(b_ / 2 / h)))
                    kand = []
                    for j in range(halb + 1, A.shape[1] - halb - 1):
                        e = erste[j - halb:j + halb + 1]
                        if (e < 0).any() or np.ptp(e) * h > 0.9 * b_ + 4:
                            continue
                        kopf = int(e.max())
                        if S[:kopf + 2, j - halb:j + halb + 1].any():
                            continue
                        innen = T_[kopf + 1:kopf + 2 + int(4 * blech / h), j]
                        if not len(innen) or innen.max() < 0.9 * blech:
                            continue
                        kand.append((j, kopf, (kopf - reihe) * h + 0.5 * np.ptp(e) * h))
                    if not kand:
                        continue
                    # Anschnitte gut verteilt und kurz: der Reihe nach den mit bestem Verhältnis aus Weg und Abstand
                    gew = []
                    kand.sort(key=lambda q: q[2])
                    for q in kand:
                        if all(abs(q[0] - w[0]) * h > 1.8 * b_ + 6 for w in gew):
                            gew.append(q)
                        if len(gew) == m_:
                            break
                    fehlt = max(0.0, 1 - len(gew) * b_ * blech / an)
                    wert = sum(q[2] for q in gew) / len(gew) + 60 * max(0, 2 - len(gew)) + 200 * fehlt + 0.15 * np.ptp([q[0] for q in gew]) * h + 5 * (1 - teiler)
                    if beste is None or wert < beste[0]:
                        beste = wert, achse, s, reihe, gew, A.shape, b_
        if beste is None:
            raise ValueError("Am Umriss ist keine Stelle dick genug für einen Anschnitt. Teil wenden oder ein anderes Verfahren wählen.")
        _, achse, s, reihe, gew, form, platz = beste

        def ort(r, j):
            q = np.zeros(2)
            q[achse] = o[achse] + h * (r if s > 0 else form[0] - 1 - r)
            q[1 - achse] = o[1 - achse] + h * j
            return q
        n = len(gew)
        breit = max(min(an / n / blech, 1.15 * platz), 2.0 * blech)      # mehr gibt der Umriss nicht her, dann tritt die Schmelze schneller ein
        an = n * breit * blech
        js = sorted(q[0] for q in gew)
        mj = (js[0] + js[-1]) / 2 if n > 1 else js[0] + (breit / 2 + d_ein + 6) / h
        frei = lambda j: min(abs(j - q) for q in js) * h - breit / 2 - 0.75 * d_ein - 3      # noqa: E731, der Einguss steht nicht vor einem Anschnitt
        mj = max(np.linspace(js[0] - 40 / h, js[-1] + 40 / h, 121), key=lambda j: min(frei(j), 0) * 100 - abs(j - mj))
        if js[0] < mj < js[-1]:                                 # der Einguss steht in der Mitte, jeder Arm führt die Hälfte
            b_lauf = max(6.0, np.sqrt(lauf / 2 / 1.2))
        h_lauf = 1.2 * b_lauf
        aus = (breit / 2 + 18) / h                              # Lauf geht über den letzten Anschnitt hinaus und fängt die erste, kalte Schmelze
        leicht = self.gruppe in ("alguss", "al", "mg")
        bahn = [ort(reihe, min(js[0], mj) - aus), ort(reihe, max(js[-1], mj) + aus)]
        k = [self._bahn(bahn, b_lauf, h_lauf, leicht)]
        for j, kopf, _ in gew:
            k.append(self._bahn([ort(reihe - 0.3 * b_lauf / h, j), ort(kopf + (1.0 + 0.5 * blech) / h, j)], breit, blech, not leicht, 0.05))
        e = ort(reihe, mj)
        ez = float(self.naht(e[0], e[1]))
        topf = self.oben + 1
        r_o = d_ein / 2 * np.sqrt((50 + H) / 50) if H > 50 else d_ein / 2 * 1.3      # nach oben weiter, wie der Strahl sich beim Fallen einschnürt [M]
        r_o = min(r_o, 1.8 * d_ein / 2 + 4)
        k.append(stab((*e, ez), (*e, topf), d_ein / 2, r_o, plan=self.plan))
        k.append(stab((*e, topf - 1.1 * r_o - 6), (*e, topf), r_o, 2.0 * r_o, plan=self.plan))      # Trichter
        k.append(stab((*e, ez - max(h_lauf, 10.0)), (*e, ez + 0.5 * h_lauf), 1.1 * d_ein, plan=self.plan))      # Sumpf unter dem Einguss
        self.eigen["anguss"] = dict(zeit=t, engstelle=engst, einguss=ein, lauf=lauf, anschnitt=an, anzahl=n, dicke=blech, breite=breit, druckhoehe=hp, tempo=kg / (rho * t * an), grenze=tempo, verhaeltnis=vh)
        self.eingiessen = (*e, topf)
        return summe(k)

    # --- Zusammenbau ---

    def baue(self):
        getattr(self, "_" + ("schale" if self.art == "feinguss" else "gesenk" if self.art == "schmieden" else "druck" if self.art == "druckguss" else "kasten"))()
        self._bericht()
        return self

    def _haelften(self, hohl, rand, boden, oben, kanal=None):
        """Block an der Teilung schneiden und den Hohlraum abziehen. kanal: läuft durch die Außenwand und zählt darum nicht zum Maß des Blocks."""
        lo, hi = np.array(hohl.bounding_box()[:3]), np.array(hohl.bounding_box()[3:])
        hohl = hohl + kanal if kanal is not None else hohl
        lo, hi = lo - (rand, rand, boden), hi + (rand, rand, 0)
        lo[2] = min(lo[2], float(self.naht.z.min()) - boden)
        hi[2] = oben
        block = quader(lo, hi)
        unter = self.naht.darunter(lo - (5, 5, 5), hi + (5, 5, 0)) ^ block
        unten, oben_ = unter - hohl, block - unter - hohl
        zapfen, loecher, self.fuehrung = [], [], ([], [])
        r = min(9.0, 0.28 * rand)
        for x in (lo[0] + rand / 2.4, hi[0] - rand / 2.4):      # Führungen in den Ecken, eine kleiner: Die Hälften passen nur in einer Lage
            for y in (lo[1] + rand / 2.4, hi[1] - rand / 2.4):
                k = r * (0.75 if x < lo[0] + rand and y < lo[1] + rand else 1)
                z = float(self.naht(x, y))
                zapfen.append(stab((x, y, z - 1.0), (x, y, z + 1.3 * k), k + 0.1, 0.72 * k, plan=self.fuehrung[0]))
                loecher.append(stab((x, y, z - 1.0), (x, y, z + 1.3 * k + 0.6), k + 0.4, 0.72 * k + 0.4, plan=self.fuehrung[1]))
        self.block = lo, hi
        return _ohne_splitter(summe([unten] + zapfen)), _ohne_splitter(oben_ - summe(loecher))

    def _kasten(self):
        """Sandform oder Kokille: Schwerkraft, Speiser und Einguss im Oberteil."""
        self.melde("Kerne und Teilung")
        self._kerne()
        self._teilung()
        self.melde("Speiser")
        self.knoten = self._knoten()
        self.speiser = self._speiser(self.knoten)
        self.melde("Anguss")
        an = self._anguss(self.speiser)
        sp = summe([self._speiserkoerper(s, self.plan) for s in self.speiser])
        luft = self._luft()
        self.melde("Formhälften")
        kerne = summe([k for _, k in self.kerne])
        hohl = summe([self.roh, kerne, an, sp, luft] + self.marken)
        rand = 45.0 if self.art == "sandguss" else 40.0
        unten, oben = self._haelften(hohl, rand, rand, self.oben)
        self.teile = dict(roh=self.roh, speiser=sp - self.roh, anguss=an - self.roh - sp, kern=kerne, unten=unten, oben=oben)
        lo, hi = self.block
        unter = self.naht.darunter(lo - (9, 9, 9), hi + (9, 9, 0))
        modell = summe([self.roh, kerne, an] + self.marken)     # der Kern steckt in der Marke, das Modell ist dort voll
        kappe = quader((lo[0], lo[1], lo[2]), (hi[0], hi[1], float(self.naht.z.max()) + max(60.0, 0.6 * (hi[2] - self.naht.z.max()))))
        self.teile["modell_unten"], self.teile["modell_oben"] = modell ^ unter, (modell ^ kappe) - unter

    def _luft(self):
        """Luftpfeifen auf den höchsten Stellen ohne Speiser, sie zeigen auch, wann die Form voll ist."""
        steht = self.g < 0
        hoch = np.where(steht.any(2), self.o[2] + self.h * (self.g.shape[2] - 1 - steht[:, :, ::-1].argmax(2)), -np.inf)
        weit = [np.asarray(s["c"]) for s in self.speiser]
        k = [stab((*s["c"], s["z"] + s["H"] - 0.5 * s["D"]), (*s["c"], self.oben + 1), 3.0, plan=self.plan) for s in self.speiser]
        i = np.argsort(-hoch, axis=None)[: int(0.25 * steht.any(2).sum())]
        d = fertigung.tiefe(self.g, self.h).max(2)
        n = 0
        for x, y in zip(*np.unravel_index(i, hoch.shape)):
            p = self.o[:2] + self.h * np.array([x, y])
            if d[x, y] < 2.5 or any(np.linalg.norm(p - q) < 0.22 * self.mass for q in weit):
                continue
            if any(np.linalg.norm(p - a[:2]) < r + 6 for a, _, r, _, quer in self.achsen if not quer):
                continue
            weit.append(p)
            k.append(stab((*p, hoch[x, y] - 1), (*p, self.oben + 1), 1.6, 3.5, plan=self.plan))
            n += 1
            if n == 4:
                break
        self.pfeifen = n
        return summe(k)

    def _schale(self):
        """Feinguss: Wachswerkzeug zum Spritzen des Modells, Wachstraube und die Keramikschale, die beim Tauchen um sie herum entsteht."""
        self.melde("Kerne und Teilung")
        self._kerne()
        self._teilung()
        self.g, self.o = feld(self.roh, self.h)                 # Bohrungen ohne Platz für einen Kern sind jetzt voll
        self._traube()
        self.melde("Keramikschale")
        self._keramik()
        self.melde("Wachswerkzeug")
        self._wachswerkzeug()

    def _ansatz(self, k, oben, dick, i0):
        """Wo der Anschnitt eines Knotens sitzt: möglichst am Knoten, aber von oben frei, damit er nicht erst eine andere Strebe durchstößt."""
        h, o, r = self.h, self.o, k["r"]
        n = int(np.ceil(max(3.5 * r, 14.0) / h))
        i, j = (int(round((k["p"][q] - o[q]) / h)) for q in (0, 1))
        a, b = max(i - n, 0), max(j - n, 0)
        d, z = dick[a:i + n + 1, b:j + n + 1], i0[a:i + n + 1, b:j + n + 1]
        x, y = np.meshgrid(o[0] + h * (a + np.arange(d.shape[0])), o[1] + h * (b + np.arange(d.shape[1])), indexing="ij")
        weg = np.sqrt((x - k["p"][0])**2 + (y - k["p"][1])**2 + (o[2] + h * z - k["p"][2])**2)
        wert = np.where(d > 0.55 * r, weg / r + 4 * (1 - np.minimum(d / r, 1)), np.inf)
        q = np.unravel_index(int(np.argmin(wert)), wert.shape)
        return np.array([x[q], y[q], o[2] + h * z[q]]) if np.isfinite(wert[q]) else k["p"]

    def _traube(self):
        """Wachstraube mit Anschnitten an den Knoten und einem Lauf darüber, jeder Arm nur so dick, wie seine Anschnitte es brauchen."""
        self.melde("Anschnitte")
        self.knoten = self._knoten()
        k = self.knoten[:12]
        if not k:
            raise ValueError("Keine Stelle gefunden, an der angeschnitten werden kann.")
        g, h = self.g, self.h
        tief = fertigung.tiefe(g, h)
        n = g.shape[2]
        innen = (g < 0)[:, :, ::-1]                             # von oben gesehen der erste zusammenhängende Abschnitt je Säule
        erst = innen & (np.cumsum(np.diff(innen.astype(np.int8), axis=2, prepend=0) == 1, 2) == 1)
        t = np.where(erst, tief[:, :, ::-1], 0)
        dick, i0 = t.max(2), n - 1 - t.argmax(2)
        oben = float(self.roh.bounding_box()[5])
        d = [max(5.0, 4 * 1.2 * q["M"]) for q in k]             # Stab: M = d / 4, 1,2 mal Knoten [M]
        gewaehlt = []
        for q, r in zip(k, d):                                  # Knoten dicht nebeneinander teilen sich einen Anschnitt
            p = self._ansatz(q, oben, dick, i0)
            if not any(np.linalg.norm(p[:2] - w[:2]) < 0.6 * (r + e) for w, e, _ in gewaehlt):
                gewaehlt.append((p, r, q))
        orte, d = [p[:2] for p, _, _ in gewaehlt], [r for _, r, _ in gewaehlt]
        D = max(12.0, 1.25 * max(d))
        z = oben + max(22.0, 1.2 * D)
        self.speiser = [dict(p=p, c=p[:2], D=r, H=z - p[2], d=r, z=float(p[2]), M=q["M"], hals=0.0) for p, r, q in gewaehlt]
        sp = summe([stab(p, (*p[:2], z), 0.42 * r, r / 2) for p, r, _ in gewaehlt])
        drin, rest, enden = [0], list(range(1, len(orte))), []
        while rest:                                             # kürzester Baum über alle Anschnitte
            i, j = min(((i, j) for i in drin for j in rest), key=lambda q: np.linalg.norm(orte[q[0]] - orte[q[1]]))
            enden.append((i, j))
            drin.append(j)
            rest.remove(j)
        c = np.mean(orte, axis=0)
        ein, m = min((((i, j), orte[i] + (orte[j] - orte[i]) * s) for i, j in (enden or [(0, 0)]) for s in (0, 0.25, 0.5, 0.75, 1)), key=lambda q: np.linalg.norm(q[1] - c))

        def seite(kante, start):                                # Anschnitte, die an diesem Ende hängen
            da, neu = {start}, [start]
            while neu:
                a = neu.pop()
                for e in enden:
                    b = e[1] if e[0] == a else e[0] if e[1] == a else None
                    if e != kante and b is not None and b not in da:
                        da.add(b)
                        neu.append(b)
            return da
        stark = {}
        for e in enden:
            s = [seite(e, i) for i in e]
            hier = set.union(*s) if e == ein else next(q for q in s if not set(ein) <= q)      # vom Trichter weg
            stark[e] = max(12.0, 1.25 * max(d[i] for i in hier))
        balken = [stab((*orte[i], z), (*orte[j], z), w / 2) for (i, j), w in stark.items()]
        balken += [mf.Manifold.sphere(max([w for e, w in stark.items() if i in e] or [D]) / 2, 48).translate((*p, z)) for i, p in enumerate(orte)]
        self.oben = z + 49 + D
        an = summe(balken + [mf.Manifold.sphere(0.6 * D, 48).translate((*m, z)), stab((*m, z), (*m, z + 50), 0.6 * D, 0.7 * D), stab((*m, z + 49), (*m, self.oben), 0.7 * D, 1.5 * D)])
        self.teile = dict(roh=self.roh, speiser=sp - self.roh, anguss=an - sp - self.roh, modell=summe([self.roh, sp, an]))
        self.ohne_speiser = max(0, len(self.knoten) - len(self.speiser))
        self.eigen["traube"] = dict(balken=D, stifte=len(gewaehlt))

    def _keramik(self):
        """Schale gleicher Dicke um die Traube, oben am Trichter offen. Zum Hineinsehen an der Teilung in zwei Hälften geschnitten."""
        from skimage.measure import marching_cubes
        dick = float(self.wahl.get("schale", SCHALE))
        V, F = netz(self.teile["modell"])
        h = max(1.2, self.mass * self.s / 260)
        lo, hi = V.min(0) - dick - 3 * h, V.max(0) + dick + 3 * h
        g = kern.netzabstand(V[F], np.ceil((hi - lo) / h).astype(int) + 1, lo, h, dick + 2 * h)
        W, G_, _, _ = marching_cubes(g, dick)
        aussen = koerper(W * h + lo, G_)
        if aussen.volume() < 0:
            aussen = koerper(W * h + lo, G_[:, ::-1])
        schale = aussen.simplify(0.15) - self.teile["modell"] - quader(lo - 5, (*hi[:2] + 5, self.oben - 0.5)).translate((0, 0, self.oben - 0.5 - lo[2] + 5))
        unter = self.naht.darunter(lo - 9, hi + 9, grob=True)
        self.teile.update(schale=schale, schale_unten=_ohne_splitter(schale ^ unter, 1e-3), schale_oben=_ohne_splitter(schale - unter, 1e-3))
        self.eigen["schale"] = dick

    def _wachswerkzeug(self):
        """Zwei Hälften mit Stahlkernen. Was sich nicht ausheben lässt, füllen lösliche Kerne [X]."""
        from skimage.measure import marching_cubes
        f, voll, fehlt = self._ausgehoben
        h = self.h
        kerne = summe([k for _, k in self.kerne])
        loes, stueck = mf.Manifold(), []
        if fehlt.any():
            # Nur echte Hinterschnitte, um 3 mm erweitert und geglättet, dann noch einmal in Ziehrichtung aufgefüllt.
            # Das Feld fällt dann zur Teilung hin nur ab, darum heben die Hälften ohne Nacharbeit aus
            nah = ndimage.binary_dilation(fehlt, iterations=2)
            weit = ndimage.distance_transform_edt(~fehlt) * h
            spalt = np.where(nah, np.maximum(f, -voll), np.maximum(weit, h)).astype(np.float32)
            dick = ndimage.gaussian_filter(np.minimum(kern.abstand(spalt, h), weit) - 3.0, 1.2, mode="nearest")
            u = fertigung.entformbar(np.minimum(voll, dick).astype(np.float32), h, 2, 0.0, None, (self.naht.z - self.o[2]) / h)
            V, F, _, _ = marching_cubes(np.pad(u, 1, constant_values=2 * h), -0.1 * h)
            k = koerper((V - 1) * h + self.o, F)
            k = k if k.volume() > 0 else koerper((V - 1) * h + self.o, F[:, ::-1])
            stueck = [q for q in (k - self.roh - kerne - summe(self.marken)).decompose() if q.volume() > 60 and 2 * q.volume() / q.surface_area() > 0.8]
            loes = summe(stueck)
        self.loesliche = len(stueck)
        bb = self.roh.bounding_box()
        kanal = self._wachskanal(np.array(summe([self.roh, kerne, loes] + self.marken).bounding_box()), 30.0)
        hohl = summe([self.roh, kerne, loes] + self.marken)
        unten, oben = self._haelften(hohl, 30.0, 25.0, max(float(bb[5]), float(hohl.bounding_box()[5])) + 25, kanal)
        # Hauchdünne Säume, die das Gitter nicht auflöst, am Werkzeug freischneiden. Dickere bleiben stehen und fallen in klemmt() auf
        innen, self.saum = summe([self.roh, kerne, loes]), 0.0
        halb = []
        for q, s in ((unten, 1), (oben, -1)):
            for d in (1.0, 3.0, 10.0):
                V, F, nr, v, dick = stuecke(q ^ innen.translate((0, 0, s * d)))
                duenn = (dick < 0.6) & (v > 0.02)
                if duenn.any():
                    self.saum = max(self.saum, float(dick[duenn & (v > 1)].max(initial=0)))
                    q = q - koerper(V, F[duenn[nr]])
            halb.append(_ohne_splitter(q))
        unten, oben = halb
        w = 1 + float(self.wahl.get("wachs", 0)) / 100
        self.sw = w
        neu = dict(wachs=self.roh, kern=kerne, loeslich=loes, kanal=kanal - self.roh - loes, unten=unten, oben=oben)
        self.teile.update({k: q.scale((w, w, w)) if w != 1 else q for k, q in neu.items()})

    def _wachskanal(self, bb, rand):
        """Ein Spritzkanal in der Teilung, von der Seite mit dem kürzesten Weg, außen mit Trichter für die Düse. bb: Maß des Hohlraums, rand: Wand bis zur Außenseite."""
        beste = None
        for r in ((0, 1), (0, -1), (1, 1), (1, -1)):
            achse, s = r
            erste, ort, gut = self._rand(r, 14.0)
            for j in np.nonzero(gut)[0]:
                innen, raus = ort(int(erste[j]), int(j)), ort(0, int(j))
                raus[achse] = bb[achse] - rand if s > 0 else bb[3 + achse] + rand
                wert = abs(raus - innen).sum() + 0.15 * self.h * abs(j - len(erste) / 2)
                if beste is None or wert < beste[0]:
                    beste = wert, ort(int(erste[j]) + 2.5 / self.h, int(j)), raus
        if beste is None:
            self._sag("Spritzkanal", "kein Platz", False, "Auf jeder Seite steht ein Kern im Weg. Den Kanal von Hand setzen.")
            return mf.Manifold()
        _, innen, raus = beste
        q = (raus - innen) / np.linalg.norm(raus - innen)
        z = float(self.naht(*raus))
        weg = np.array([innen + (raus - innen) * u for u in np.linspace(0, 1, 5)])
        k = [self._bahn(weg, 7.0, 5.0, False), stab((*(raus - 14 * q), z), (*raus, z), 3.0, 8.0)]
        return summe(k) ^ quader((bb[0] - rand, bb[1] - rand, -1e4), (bb[3] + rand, bb[4] + rand, 1e4))      # bündig mit der Außenseite

    def _umriss(self, k, d):
        return k.project().simplify(0.05).offset(d, mf.JoinType.Round, 2.0, 32)

    def _gesenk(self):
        """Gesenkhälften mit Gratbahn und Gratrille ringsum."""
        self.melde("Teilung")
        self._kerne()
        self._teilung()
        self.knoten, self.speiser = [], []
        A = self.roh.project().area()
        s = max(1.0, 0.015 * np.sqrt(A))                        # [U]
        b = float(self.wahl.get("gratbahn", 5.0)) * s
        rille, tief = 5 * b, 4 * s
        self.melde("Grat")
        k1, k2 = self._umriss(self.roh, b), self._umriss(self.roh, b + rille)
        k0 = self._umriss(self.roh, -2.5)
        bb = np.array(self.roh.bounding_box())
        lo, hi = bb[:3] - b - rille - 60, bb[3:] + b + rille + 60
        band = lambda d: self.naht.darunter(lo, hi, d / 2) - self.naht.darunter(lo - 1, hi + 1, -d / 2)      # noqa: E731
        z0, dz = float(lo[2]), float(hi[2] - lo[2])
        bahn = band(s) ^ (k1 - k0).extrude(dz).translate((0, 0, z0))
        nut = band(tief) ^ (k2 - k1).extrude(dz).translate((0, 0, z0))
        grat = summe([bahn, nut])
        self.oben = float(bb[5]) + 50
        self.melde("Gesenkhälften")
        unten, oben = self._haelften(summe([self.roh, grat]), 45.0, 50.0, self.oben)
        self.teile = dict(roh=self.roh, grat=grat - self.roh, unten=unten, oben=oben)
        self.eigen["grat"] = dict(dicke=s, bahn=b, rille=rille, einsatz=(self.roh.volume() + 0.7 * grat.volume()) / self.s**3 * 1.02)

    def _druck(self):
        """Druckgießform: Anschnitt aus Füllzeit und Geschwindigkeit, Lauf, Pressrest und Überläufe gegenüber."""
        self.melde("Kerne und Teilung")
        self._kerne()
        self._teilung()
        self.knoten, self.speiser = self._knoten(), []
        V = self.roh.volume()
        t = float(np.interp(self.dicke, (1.5, 2.0, 3.0, 6.0), (0.03, 0.04, 0.075, 0.1)))      # Mitte der Spannen [P]
        v = 40000.0
        A = 1.1 * V / (v * t)
        blech = float(np.clip(0.6 * self.dicke, 0.8, 3.0))
        self._druckwerte = A, blech, t, v
        self.melde("Anguss")
        an, seite = self._druckanguss(A, blech, V)
        self.oben = float(self.roh.bounding_box()[5]) + 45
        ueber = self._ueberlaeufe(seite, 0.1 * V)
        kerne = summe([k for _, k in self.kerne])
        self.melde("Formhälften")
        unten, oben = self._haelften(summe([self.roh, kerne, an, ueber] + self.marken), 45.0, 45.0, self.oben)
        self.teile = dict(roh=self.roh, anguss=an - self.roh, ueberlauf=ueber - self.roh, kern=kerne, unten=unten, oben=oben)

    def _rand(self, richtung, breit=10.0):
        """Umriss von einer Seite: je Spalte erste belegte Reihe, dazu die Umrechnung in Orte."""
        achse, s = richtung
        g, o, h = self.g, self.o, self.h
        f = lambda q: np.moveaxis(q, achse, 0)[::s]             # noqa: E731
        naht = np.clip(np.rint((self.naht.z - o[2]) / h).astype(int), 0, g.shape[2] - 1)
        hat = f(np.take_along_axis(g, naht[:, :, None], 2)[:, :, 0] < 0)
        n = hat.shape[0]

        def ort(r, j):
            q = np.zeros(2)
            q[achse] = o[achse] + h * (r if s > 0 else n - 1 - r)
            q[1 - achse] = o[1 - achse] + h * j
            return q
        erste = np.where(hat.any(0), hat.argmax(0), -1)
        zu = np.cumsum(f(self._sperre()), 0) > 0                # ein Kern auf dem Weg nach außen
        halb = max(1, int(breit / 2 / h))
        gut = np.array([e >= 0 and not zu[:e + 1, max(0, j - halb):j + halb + 1].any() and (erste[max(0, j - halb):j + halb + 1] >= 0).all() for j, e in enumerate(erste)])
        return erste, ort, gut

    def _druckanguss(self, A, blech, V):
        beste = None
        for r in ((0, 1), (0, -1), (1, 1), (1, -1)):
            erste, ort, gut = self._rand(r)
            j = np.nonzero(gut)[0]
            if len(j) * self.h < 25:
                continue
            vorn = erste[erste >= 0].min()
            wert = float(np.mean(erste[j] - vorn)) * self.h - 0.3 * len(j) * self.h
            if beste is None or wert < beste[0]:
                beste = wert, r, erste, ort, j, vorn
        if beste is None:
            raise ValueError("Auf jeder Seite steht ein Kern im Weg, hier findet der Anguss keinen Platz.")
        _, r, erste, ort, j, vorn = beste
        breite = A / blech
        n = int(np.clip(round(len(j) * self.h / 60), 1, 6))
        b = max(breite / n, 3 * blech)
        plaetze = [q[int(np.argmin(erste[q] + 0.3 * np.abs(q - q.mean())))] for q in np.array_split(j, n) if len(q)]
        sperr = np.nonzero(np.moveaxis(self._sperre(), r[0], 0)[::r[1]].any(1))[0]
        reihe = min(vorn, sperr[0] if len(sperr) else vorn) - 28 / self.h
        bl = float(np.sqrt(2.5 * A / 1.0)) + 4
        k = [self._bahn([ort(reihe, min(plaetze) - b / self.h), ort(reihe, max(plaetze) + b / self.h)], bl, 0.8 * bl, False)]
        for p in plaetze:
            k.append(self._bahn([ort(reihe, p), ort(erste[p] + 2.5 / self.h, p)], b, blech, False, 0.05))
        m = ort(reihe - 45 / self.h, float(np.mean(plaetze)))
        ez = float(self.naht(*m))
        rest = np.sqrt(4 * 1.3 * V / (np.pi * 0.5 * 350))       # Füllkammer halb voll, 350 mm Hub
        self.kammer = float(np.clip(rest, 40, 160))
        m = ort(reihe - (self.kammer / 2 + 12) / self.h, float(np.mean(plaetze)))
        ez = float(self.naht(*m))
        k.append(self._bahn([m, ort(reihe, float(np.mean(plaetze)))], 1.4 * bl, 0.8 * bl, False))
        k.append(stab((*m, ez - 0.4), (*m, ez + 25), self.kammer / 2, n=96, plan=self.plan))
        self.eigen["anguss"] = dict(zeit=self._druckwerte[2], anschnitt=A, anzahl=n, dicke=blech, breite=b, tempo=self._druckwerte[3], kammer=self.kammer)
        return summe(k), r

    def _ueberlaeufe(self, seite, V):
        """Überläufe auf der Gegenseite nehmen Oxide und die erste Schmelze auf."""
        lang = (self._rand((seite[0], -seite[1]))[0] >= 0).sum() * self.h
        n = int(np.clip(round(lang / 55), 2, 6))
        r = (V / n / (0.55 * np.pi * 0.69))**(1 / 3)             # flache Bohne, zur Teilung hin weiter
        erste, ort, gut = self._rand((seite[0], -seite[1]), 2 * r + 4)
        j = np.nonzero(gut)[0]
        k = []
        n = min(n, int(len(j) * self.h / (2 * r + 6)) + 1)
        for q in np.array_split(j, n) if len(j) else ():
            p = q[len(q) // 2]
            m = ort(erste[p] - (r + 6) / self.h, p)
            z = float(self.naht(*m))
            k.append(stab((*m, z + 0.4), (*m, z - 0.55 * r), r, 0.65 * r, plan=self.plan))
            k.append(self._bahn([m, ort(erste[p] + 2.0 / self.h, p)], max(8.0, r), 1.0, True, 0.05))
        return summe(k)

    # --- Zahlen ---

    def _bericht(self):
        de = lambda x, s=1: f"{x:.{s}f}".replace(".", ",")      # noqa: E731
        rho, sag, w = float(self.w["rho"]), self._sag, self.eigen
        kalt = self.s**3                                        # Volumen in der Form -> kaltes Gussteil
        roh = self.roh.volume() / kalt * rho
        fertig = self.fertig.volume() / kalt * rho
        guss = sum(self.teile[k].volume() for k in ("roh", "speiser", "anguss", "ueberlauf") if k in self.teile) / kalt * rho
        w.update(masse=fertig, rohmasse=roh, giessmasse=guss, schwindmass=self.schwind, zugabe=self.zug_mm, grad=self.grad)
        sag("Schwindmaß", de(self.schwind) + " %", None, "So viel ist die Form größer als das Teil. Richtwert, die Gießerei kennt ihren Werkstoff genauer." if self.art != "schmieden" else "So viel ist die Gravur größer als das kalte Teil.")
        sag("Bearbeitungszugabe", de(self.zug_mm) + " mm", None, f"An Bohrungen und ihren Stirnflächen, ISO 8062 {self.grad}." if self.grad != "Annahme" else "An Bohrungen und ihren Stirnflächen, Annahme.")
        if self.voll:
            sag("Voll, danach gebohrt", str(len(self.voll)), None, ", ".join(a.name for a in self.voll))
        sag("Rohteil", de(roh, 2) + " kg", None, f"Fertig {de(fertig, 2)} kg.")
        if self.art == "schmieden":
            q = w["grat"]
            sag("Einsatzmasse", de(q["einsatz"] * rho, 2) + " kg", None, "Rohteil, Grat zu 70 % gefüllt und 2 % Abbrand.")
            sag("Gratbahn", f"{de(q['dicke'])} x {de(q['bahn'])} mm", None, "Dicke 0,015 √A nach Brjuchanow und Rebelski, Breite das Fünffache (üblich 1,5 bis 13).")
        else:
            sag("Gießmasse", de(guss, 2) + " kg", None, f"Ausbringen {de(100 * roh / guss, 0)} %.")
        if self.art == "feinguss":
            sag("Keramikschale", de(w["schale"], 0) + " mm", None, "Üblich sind 5 bis 15 mm. Sie entsteht durch Tauchen und Besanden der Wachstraube und wird nach dem Guss zerschlagen. Die Teilung im Bild dient nur zum Hineinsehen.")
            n = self.loesliche
            sag("Lösliche Kerne", str(n) if n else "keine nötig", None, f"{de(self.teile['loeslich'].volume() / 1000, 0)} cm³. Sie füllen Hinterschnitte, die das Werkzeug nicht ausheben kann, und werden vor dem Tauchen ausgewaschen. Für wenige Teile das Wachsmodell besser drucken." if n else "Das Wachswerkzeug hebt überall aus.")
            klemmt = self.klemmt()
            sag("Werkzeug öffnet", "frei" if klemmt < 0.2 else f"klemmt {de(klemmt)} mm", klemmt < 0.2, "Beide Hälften 2 und 10 mm weit aufgezogen und auf Berührung geprüft." + (f" Schmale Säume sind im Werkzeug freigeschnitten, das Wachs wird dort bis {de(self.saum)} mm dicker." if self.saum >= 0.05 else ""))
            sag("Wachsschwindung", de(100 * (self.sw - 1)) + " %" if self.sw != 1 else "fehlt noch", None if self.sw != 1 else False, "Nur im Wachswerkzeug enthalten, der Wert kommt vom Wachshersteller." if self.sw != 1 else "Das Wachswerkzeug muss um die Schwindung des Wachses größer sein. Den Wert nennt der Wachshersteller, oben eintragen.")
        else:
            sag("Teilung", "eben" if self.naht.eben else f"gekröpft, {de(self.sprung, 0)} mm", None, "")
            gut = self.hinterschnitt < 0.004
            sag("Hinterschnitt", "keiner" if gut else de(100 * self.hinterschnitt) + " % vom Volumen", gut, "" if gut else "Mit einem Modell lässt sich das nicht ausheben. Eine gedruckte Sandform geht trotzdem." if self.art == "sandguss" else "Hier braucht es einen Schieber oder eine andere Teilung.")
        if self.kerne:
            sag("Kerne", str(len(self.kerne)), None, ", ".join(n for n, _ in self.kerne))
        a = w.get("anguss")
        if self.art in ("sandguss", "kokillenguss"):
            n = len(self.speiser)
            text = "Modul Teil : Hals : Speiser wie 1 : 1,1 : 1,2." if self.gruppe not in ("gjs", "gjl") else "Unter 4 mm Modul speist der Anschnitt mit, das Graphit dehnt sich beim Erstarren aus."
            sag("Speiser", str(n) if n else "keiner nötig", None, text)
            lang = [s for s in self.speiser if s["hals"] > s["D"] / 3 + 4]
            if lang:
                sag("Speiserhals", f"bis {de(max(s['hals'] for s in lang), 0)} mm lang", False, "Ein langer Hals friert früh zu. Dort einen isolierenden Hals oder ein Kühleisen vorsehen.")
            sag("Gießzeit", de(a["zeit"]) + " s", None, "")
            sag("Einguss, Lauf, Anschnitt", f"{de(a['einguss'], 0)}, {de(a['lauf'], 0)}, {de(a['anschnitt'], 0)} mm²", None, f"{a['anzahl']} Anschnitte, je {de(a['breite'], 0)} x {de(a['dicke'])} mm.")
            schnell = a["tempo"] > 1.6 * a["grenze"] and a["verhaeltnis"][2] >= a["verhaeltnis"][0]
            sag("Tempo im Anschnitt", de(a["tempo"] / 1000, 2) + " m/s", False if schnell else None, f"Ruhig bis {de(a['grenze'] / 1000, 2)} m/s. " + ("Mit Filter gießen." if a["tempo"] > a["grenze"] else ""))
            druck = DICHTE.get(self.gruppe, 7e-6) * a["druckhoehe"] * self.roh.project().area()
            w["auftrieb"] = druck
            sag("Beschwerung", f"mindestens {de(1.5 * druck, 0)} kg", None, "Der flüssige Guss drückt den Oberkasten hoch, 1,5-fach gerechnet.")
        elif self.art == "druckguss":
            sag("Füllzeit", de(1000 * a["zeit"], 0) + " ms", None, "Nach der Wanddicke.")
            sag("Anschnitt", f"{de(a['anschnitt'], 0)} mm²", None, f"{a['anzahl']} Stück, je {de(a['breite'], 0)} x {de(a['dicke'])} mm bei 40 m/s.")
            sag("Kammer", f"⌀ {de(a['kammer'], 0)} mm", None, "Halb voll bei 350 mm Hub, Annahme.")
        elif self.art == "feinguss":
            sag("Anschnitte", str(len(self.speiser)), None, "An den dicksten Knoten, sie speisen zugleich. Modul 1,2-fach.")
        lo, hi = getattr(self, "block", (None, None))
        if lo is not None:
            w["block"] = (hi - lo).tolist()
            sag("Form außen", " x ".join(de(q, 0) for q in hi - lo) + " mm", None, "")

    def klemmt(self):
        """Wie dick das Wachswerkzeug beim Öffnen an Modell und Kernen hängen bleibt: mittlere Dicke der größten Überschneidung in mm."""
        t, w = self.teile, 0.0
        innen = summe([t["wachs"], t["kern"], t["loeslich"]])
        for name, s in (("unten", -1), ("oben", 1)):
            for d in (2.0, 10.0):
                _, _, _, v, dick = stuecke(t[name].translate((0, 0, s * d)) ^ innen)
                w = max(w, float(dick[v > 1].max(initial=0)))
        return w

    def ansichten(self):
        """Was zusammen gezeigt wird: beim Feinguss Werkzeug und Schale getrennt."""
        return [("werkzeug", "Wachswerkzeug", ("unten", "oben", "kern", "loeslich", "kanal", "wachs")), ("schale", "Keramikschale", ("schale_unten", "schale_oben", "roh", "speiser", "anguss"))] if self.art == "feinguss" else []

    def pruefe(self):
        """Gegenprobe an den Körpern: Hälften, Kerne und Hohlraum füllen zusammen genau den Block, nichts durchdringt sich."""
        aus = {}
        if "unten" in self.teile:
            lo, hi = self.block
            w = 1 / getattr(self, "sw", 1)
            t = {k: q.scale((w, w, w)) for k, q in self.teile.items() if k in ("unten", "oben", "loeslich")}
            aus["durchdringung"] = max((t["unten"] ^ t["oben"]).volume(), *(((k ^ t[q]).volume() - 0) for _, k in self.kerne for q in ("unten", "oben"))) if self.kerne else (t["unten"] ^ t["oben"]).volume()
            aus["teil_in_form"] = max((self.roh ^ t[q]).volume() for q in ("unten", "oben"))
        aus["fehlt"] = (self.fertig - self.roh).volume() / self.fertig.volume()      # das Rohteil muss das Fertigteil überall enthalten
        return aus


def feld_auf(k, form, o, h):
    V, F = netz(k)
    return kern.netzabstand(V[F], form, o, h, 4 * h)


# --- Ergebnis im Projektordner ------------------------------------------------------------------------------------------------------

NAMEN = dict(roh="Rohteil", speiser="Speiser", anguss="Anguss", kern="Kerne", unten="Unterteil", oben="Oberteil", modell_unten="Modell unten", modell_oben="Modell oben", modell="Wachstraube", grat="Grat", ueberlauf="Überläufe",
             loeslich="Lösliche Kerne", kanal="Spritzkanal", wachs="Wachsmodell", schale="Keramikschale", schale_unten="Schale unten", schale_oben="Schale oben")
FEIN = dict(roh="Gussteil", speiser="Anschnitte", anguss="Lauf und Trichter", kern="Stahlkerne", unten="Werkzeug unten", oben="Werkzeug oben")


def fertigung_von(ordner):
    return json.loads((Path(ordner) / "bauteil.json").read_text(encoding="utf-8")).get("fertigung") or {}


def lade(ordner):
    """Fertiges Teil aus dem Ergebnisordner: Körper, Bohrungen, Werkstoff in den Achsen des Bauraums."""
    import trimesh

    from .aufgabe import Aufgabe
    auf = Aufgabe(Path(ordner) / "aufgabe_norm.json", 1e3, 1.0)
    m = trimesh.load(Path(ordner) / "bauteil.stl")
    b = [SimpleNamespace(name=a.name, p=auf.global_(a.p), a=a.a @ auf.Q, s=a.s @ auf.Q, l=a.l, R=a.R, L=a.L, wand=a.wand or 0.0, kante=getattr(a, "kante", 1.5), fase=a.fase) for a in auf.anschluesse if not a.flaeche]
    return koerper(m.vertices, m.faces), b, {**auf.werkstoff, "_wand": getattr(auf.verfahren, "wand", 0) or None}


def aus_ergebnis(ordner, wahl=None, melde=lambda *_: None):
    """Form zum fertigen Teil im Ergebnisordner. wahl: verfahren, schwindmass, zugabe, wenden."""
    ordner, wahl = Path(ordner), dict(wahl or {})
    e = fertigung_von(ordner)
    art = wahl.get("verfahren") or e.get("verfahren")
    if art not in ARTEN:
        raise ValueError("Für dieses Verfahren gibt es keine Form. Bei Fertigung ein Gießverfahren wählen.")
    P, b, w = lade(ordner)
    return Form(P, b, w, art, e.get("zug"), wahl, melde).baue()


def schreibe(ordner, ziel, wahl=None, melde=lambda *_: None, f=None):
    """STL je Teil und die Beschreibung für die Oberfläche. Rückgabe: Beschreibung."""
    f = f or aus_ergebnis(ordner, wahl, melde)
    ziel = Path(ziel)
    ziel.mkdir(parents=True, exist_ok=True)
    b = lambda a, t: base64.b64encode(np.ascontiguousarray(a, t).tobytes()).decode()  # noqa: E731
    R, teile = f.T[:, :3] / f.s, []
    ansicht = f.ansichten()
    for k, q in f.teile.items():
        if q.is_empty():
            continue
        V, F = netz(q)
        titel = FEIN.get(k, NAMEN[k]) if f.art == "feinguss" else NAMEN[k]
        _stl(ziel / f"{k}.stl", V, F)
        zeigt = next((a for a, _, w in ansicht if k in w), None)
        if ansicht and zeigt is None:                           # nur als Datei: im Bild lägen dieselben Flächen doppelt
            teile.append(dict(art=k, name=titel, volumen=q.volume()))
            continue
        V, F = netz(q.simplify(0.04))
        X = V @ R + f.mitte                                     # zurück in die Achsen des Bauraums, noch mit Schwindmaß
        teile.append(dict(art=k, name=titel, ansicht=zeigt, farbe=FARBEN.get(k, "#9aa3ad"), p=b(X, "<f4"), i=b(F, "<u4"), volumen=q.volume(), dreiecke=len(F)))
    d = dict(verfahren=f.art, punkte=f.punkte, werte=f.eigen, oben=f.R[2].tolist(), quer=f.R[1].tolist(), teile=teile, ansichten=[(a, n) for a, n, _ in ansicht], wahl={k: v for k, v in f.wahl.items()}, schwindmass=f.schwind, zugabe=f.zug_mm)
    (ziel / "form.json").write_text(json.dumps(d, ensure_ascii=False), encoding="utf-8")
    return d


def _stl(pfad, V, F):
    P = np.asarray(V, np.float32)[F]
    n = np.cross(P[:, 1] - P[:, 0], P[:, 2] - P[:, 0])
    n /= np.maximum(np.linalg.norm(n, axis=1, keepdims=True), 1e-12)
    q = np.zeros(len(F), np.dtype([("n", "<f4", 3), ("p", "<f4", (3, 3)), ("a", "<u2")]))
    q["n"], q["p"] = n, P
    with open(pfad, "wb") as d:
        d.write(b"Myzel".ljust(80, b" ") + np.uint32(len(F)).tobytes())
        d.write(q.tobytes())
