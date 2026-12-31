# Urheber: Tristan Glas, © 2026
"""Aufgabe = Bauraum + Anschlüsse + Lasten, gelesen aus einer JSON-Datei.

Alle Angaben der JSON stehen im KOS der Bauraum-Datei. Gerechnet wird im lokalen KOS
("kos"), dessen Achsen am Gitter liegen. Felder: Abstand in mm, innen negativ.
"""
import json
from pathlib import Path
from types import SimpleNamespace

import numpy as np

from . import anlage, fertigung, kern
from .ermuedung import Ermuedung
from .fkm import Statik
from .kern import nd
from scipy import ndimage


FREI = 10.0      # Montagefreiraum vor jeder Bohrung in mm


def lade_netz(pfad, genau=0.05):
    """STEP oder STL -> Dreiecke (n,3,3)."""
    import trimesh
    pfad = Path(pfad)
    if pfad.suffix.lower() in (".stp", ".step"):
        from OCP.STEPControl import STEPControl_Reader
        from OCP.TopAbs import TopAbs_SOLID
        from OCP.TopExp import TopExp_Explorer
        from .nachweis import cad_netz
        r = STEPControl_Reader()
        if int(r.ReadFile(str(pfad))) != 1:
            raise ValueError("kein gültiges STEP")
        r.TransferRoots()
        s = r.OneShape()
        try:
            m = cad_netz(s, genau, 0.1, TopExp_Explorer(s, TopAbs_SOLID).More())    # nur bei einem echten Volumenkörper Lücken schließen
        except (RuntimeError, ValueError):
            raise ValueError(f"Bauraum ist nicht geschlossen: {pfad}") from None
    else:
        m = trimesh.load(pfad, force="mesh")
    if not m.is_watertight:
        raise ValueError(f"Bauraum ist nicht geschlossen: {pfad}")
    return m.triangles


def einheit(v):
    v = np.asarray(v, float)
    return v / np.linalg.norm(v)


def weich_min(a, b, r):
    """Vereinigung zweier Abstandsfelder mit Ausrundung (Radius ~ r)."""
    return nd.kehle(a, b, r)


def weich_max(a, b, r):
    return nd.kehle(a, b, r, vz=-1.0)


def kehl_min(a, b, r, h):
    """Vereinigung mit Ausrundung nur dort, wo die Flächen im Winkel aufeinandertreffen (beliebig oft anwendbar)."""
    return nd.kehle(a, b, r, h, winkel=True)


def kehl_max(a, b, r, h):
    return nd.kehle(a, b, r, h, winkel=True, vz=-1.0)


def fensterplan(R, L, wand, kleinste):
    """Ring aussparen: Zwei Bunde und Stege dazwischen bleiben, dazwischen gibt der Ring Fenster frei. Die Bohrung behält Länge und Maß.
    Bunde und Stege sind doppelt so breit wie die Wand, wenigstens 5 mm (Annahme). kleinste: Mindestwand des Verfahrens.
    Rückgabe: Zahl und Maße der Fenster samt Volumen, das sie sparen, None = der Ring ist dafür zu kurz oder zu eng."""
    steg = max(2 * wand, 2 * kleinste, 5.0)
    hoch, um = L - 2 * steg, 2 * np.pi * (R + wand / 2)
    if not wand > 0 or hoch < max(6.0, steg):
        return None
    n = max(5, int(round(um / (min(hoch, 0.35 * um) + steg))))
    n = n if um / n - steg >= 6 else 4
    breit = um / n - steg
    if breit < 6:
        return None
    return SimpleNamespace(n=n, breit=breit, hoch=hoch, steg=steg, spart=n * wand * (breit * hoch - (1 - np.pi / 4) * min(breit, hoch)**2))


class Anschluss:
    """Bohrung oder Langloch: Prisma um eine Strecke (Halblänge l entlang s), Achse a, Radius R, Länge L."""
    flaeche = verteilt = False                                   # verteilt: siehe Aufgabe.kopplung

    def __init__(self, d, zu_lokal, drehe, m=1.0):
        self.name, self.typ = d["name"], d["typ"]          # lager | last | frei, an Flächen auch behalten: Dort bleibt Material stehen, ohne Lager oder Last
        self.p = zu_lokal(d["mitte"])
        self.a = einheit(drehe(d["achse"]))
        self.R, self.L = float(d["radius"]) / m, float(d["laenge"]) / m
        self.wand = 0.0 if d.get("wand") is None and self.typ == "frei" else d.get("wand")
        if self.wand is not None:                               # sonst gibt das Verfahren die Wand vor, siehe Aufgabe
            self.ring(float(self.wand) / m)
        self.l = float(d.get("halblaenge", 0)) / m
        self.fase = float(d["fase"]) / m if d.get("fase") is not None else 1.0 if self.R >= 15 else 0.8   # Einführfase; am hoch belasteten Sitz kleiner wählen
        q = d.get("sitz")
        self.sitz = float(q) * m if q else None                      # N/mm³: elastische Schicht zwischen Bohrung und Lager, None = starr
        self.dreht = bool(d.get("dreht", True))                  # Lager: Drehung um die Bohrungsachse frei, False = fest eingespannt
        self.stirn = (d["stirn"][0] / m, d["stirn"][1] / m, float(d["stirn"][2])) if d.get("stirn") else None    # freier Raum über der Ringfläche, siehe umlage.stirnraum
        s = drehe(d["richtung"]) if self.l else np.cross(self.a, [0.3, 0.5, 0.81])
        self.s = einheit(s - self.a * (s @ self.a))
        self.t = np.cross(self.a, self.s)
        self.aussparen, self.fenster = bool(d.get("aussparen")), None

    def ring(self, wand):
        """wand: So dick ist der Ring um die Bohrung wenigstens."""
        self.wand = wand
        self.kante = min(1.5, 0.45 * wand) if self.R >= 15 else 1.5     # Außenradius des Auges, klein genug, dass die Stirn fast voll trägt

    def material(self, X):
        """Pflichtmaterial um die Bohrung, die Bohrung selbst gefüllt."""
        g = self.prisma(X, self.wand, rund=self.kante)
        F = self.fenster
        if not F:
            return g
        gitter = isinstance(X, nd.Gitter)
        k = np.argwhere(g < 9) if gitter else None
        s, t, z = self.koord(X.o + X.h * k if gitter else np.asarray(X))
        r = np.hypot(s, t)
        teilung = 2 * np.pi / F.n
        u = ((np.arctan2(t, s) + teilung / 2) % teilung - teilung / 2) * np.maximum(r, 0.5 * self.R)
        ecke = 0.5 * min(F.breit, F.hoch)                       # Langlöcher, keine Ecke fängt Spannung
        a, b = np.abs(u) - F.breit / 2 * r / (self.R + self.wand / 2) + ecke, np.abs(z) - F.hoch / 2 + ecke
        offen = ecke - np.minimum(np.maximum(a, b), 0) - np.hypot(np.maximum(a, 0), np.maximum(b, 0))      # innen im Fenster positiv
        v = g[tuple(k.T)] if gitter else g
        v = np.maximum(v, offen) + np.maximum(1 - np.abs(v - offen), 0)**2 / 4      # Kanten der Fenster gerundet
        v = np.minimum(v, self.zapfen(X.o + X.h * k if gitter else X))
        if not gitter:
            return np.asarray(v, np.float32)
        g[tuple(k.T)] = v
        return g

    def zapfen(self, X):
        """Füllung der Bohrung bis zum Schnitt am Schluss. Sie endet in der Stirnfläche, sonst entsteht dort eine Schneide. Hinter Fenstern
        tritt sie so weit zurück, dass die Ausrundung zu ihr in der Bohrung verschwindet."""
        return self.prisma(X, -min(6.0, 0.35 * self.R) if self.fenster else 2.0, L=self.L - 1.0)

    def koord(self, X):
        q = X - self.p
        return q @ self.s, q @ self.t, q @ self.a

    def radial(self, X):
        s, t, z = self.koord(X)
        return np.hypot(np.maximum(np.abs(s) - self.l, 0), t), z

    def prisma(self, X, dR=0.0, L=None, rund=0.0):
        if isinstance(X, nd.Gitter):
            return nd.prisma(X, self.p, self.a, self.R + dR, self.L if L is None else L, rund)
        r, z = self.radial(X)
        a = r - self.R - dR + rund
        b = np.abs(z) - (self.L if L is None else L) / 2 + rund
        return (np.minimum(np.maximum(a, b), 0) + np.hypot(np.maximum(a, 0), np.maximum(b, 0)) - rund).astype(np.float32)


def loch_schliessen(T, p, a, R):
    """Durchgangsloch (Achse durch p, Richtung a, Radius R) aus einem geschlossenen Dreiecksnetz entfernen."""
    import trimesh
    m = trimesh.Trimesh(*trimesh.triangles.to_kwargs(T).values(), process=False)
    m.merge_vertices(digits_vertex=5)
    q = m.vertices - p
    r = np.linalg.norm(q - np.outer(q @ a, a), axis=1)
    wand = (r[m.faces] < 1.01 * R).all(1) & (np.abs(m.face_normals @ a) < 0.5)
    if not wand.any():
        raise ValueError(f"Kein Loch mit Radius {R} an {np.round(p, 1)} gefunden")
    e = np.cross(a, [0.3, 0.5, 0.81])
    w = np.sort(np.arctan2(m.triangles_center[wand] @ np.cross(a, e) - p @ np.cross(a, e), (m.triangles_center[wand] - p) @ e))
    if np.diff(np.r_[w, w[0] + 2 * np.pi]).max() > 0.7:
        raise ValueError("offene Nut, kein umlaufendes Loch")
    F = m.faces[~wand]
    k = np.concatenate([F[:, [0, 1]], F[:, [1, 2]], F[:, [2, 0]]])
    da = set(map(tuple, k.tolist()))
    naechste = {j: i for i, j in da if (j, i) not in da}
    V, neu = [m.vertices], []
    n = len(m.vertices)
    while naechste:
        s = next(iter(naechste))
        ring = [s]
        while (w := naechste.pop(ring[-1])) != s:
            ring.append(w)
        V.append(m.vertices[ring].mean(0)[None])
        neu += [(n, ring[i], ring[(i + 1) % len(ring)]) for i in range(len(ring))]
        n += 1
    m = trimesh.Trimesh(np.concatenate(V), np.r_[F, neu], process=False)
    if not m.is_watertight:
        raise ValueError("Loch ließ sich nicht sauber schließen")
    return m.triangles


def windung(tri, P):
    """Wie oft das geschlossene Dreiecksnetz die Punkte umschließt: 1 innen, 0 außen."""
    aus = []
    for p in P:
        a, b, c = (np.asarray(tri, float) - p).transpose(1, 0, 2)
        la, lb, lc = (np.linalg.norm(q, axis=1) for q in (a, b, c))
        aus.append(np.arctan2((a * np.cross(b, c)).sum(1), la * lb * lc + (a * b).sum(1) * lc + (b * c).sum(1) * la + (c * a).sum(1) * lb).sum() / (2 * np.pi))
    return np.abs(aus)


class Aufgabe:
    def __init__(self, pfad, h=2.0, massstab=None):
        self.pfad = Path(pfad)
        d = self.d = json.loads(self.pfad.read_text(encoding="utf-8"))
        k = d.get("kos", {"ursprung": [0, 0, 0], "x": [1, 0, 0], "z": [0, 0, 1]})
        self.o = np.array(k["ursprung"], float)
        z = einheit(k["z"])
        x = einheit(np.array(k["x"]) - z * (np.array(k["x"]) @ z))
        self.Q = np.array([x, np.cross(z, x), z])           # lokal = Q (global - o)
        # Ähnlichkeit: sehr kleine und sehr große Teile werden auf Normalgröße gerechnet. Kräfte gehen mit dem Quadrat des Maßstabs mit,
        # Spannungen und Masse bleiben dadurch die des wirklichen Teils. global_() rechnet auf echte Maße zurück.
        self.m = m = float(massstab or d.get("massstab", 1))
        self.werkstoff = {**d["werkstoff"], "rho": d["werkstoff"]["rho"] * m**3}
        raum = self.pfad.parent / d["bauraum"]
        if not raum.is_file():                              # Projekt umbenannt oder aus einer .mycel-Datei geöffnet: Der Bauraum liegt neben dem Ergebnis
            raum = next((q for q in (self.pfad.parent / raum.name, self.pfad.parent.parent / raum.name) if q.is_file()), raum)
        self.tri = (lade_netz(raum, 0.05 * m) - self.o) @ self.Q.T / m
        drehe = lambda v: self.Q @ np.asarray(v, float)  # noqa: E731
        for l in d.get("sperrzonen_loeschen", []):             # Löcher im Bauraum, die Material sein dürfen
            p = self.lokal(l["mitte"]) if "mitte" in l else np.array(l["mitte_lokal"], float) / m
            self.tri = loch_schliessen(self.tri, p, einheit(drehe(l["achse"]) if "achse" in l else l["achse_lokal"]), float(l["radius"]) / m)
        netz = anlage.verschweisst(self.tri) if any(a.get("form") == "flaeche" for a in d["anschluesse"]) else None
        self.anschluesse = [anlage.Anlage(a, netz, self.lokal, drehe, m) if a.get("form") == "flaeche" else Anschluss(a, self.lokal, drehe, m) for a in d["anschluesse"] if a["typ"] != "sperre"]
        self.sperren = [anlage.Anlage(a, netz, self.lokal, drehe, m) for a in d["anschluesse"] if a["typ"] == "sperre"]     # Flächen, vor denen kein Material stehen darf, siehe umlage.sperrraum
        # Bauraum ohne die Anschlussbohrungen: die Endform bekommt sie als exakte Zylinder
        self.tri_zu = self.tri
        for a in self.anschluesse:
            a.rund = False
            if not a.l and not a.flaeche:
                try:
                    self.tri_zu, a.rund = loch_schliessen(self.tri_zu, a.p, a.a, a.R), True
                except (ValueError, KeyError, RuntimeError):      # volles Material: wird gebohrt. Offene Nut: bleibt Teil des Bauraums
                    w = np.linspace(0, 2 * np.pi, 8, endpoint=False)
                    ring = np.concatenate([a.p + z * a.L * a.a + 0.9 * a.R * (np.outer(np.cos(w), a.s) + np.outer(np.sin(w), a.t)) for z in (-0.4, 0, 0.4)])
                    a.rund = bool((windung(self.tri, np.vstack([ring, a.p])) > 0.5).all())
        dreh = np.eye(3) if d.get("lasten_im_lokalen_kos") else self.Q
        self.lasten = [dict(name=l["name"], p=self.lokal(l["punkt"]), F=dreh @ np.array(l["kraft"], float) / m**2,
                            M=dreh @ np.array(l.get("moment", [0, 0, 0]), float) / m**3, an=l["an"],
                            gewicht=float(l.get("gewicht", 1)), nachweis=bool(l.get("nachweis", len(d["lasten"]) == 1)),
                            R=float(1 if l.get("R") is None else l["R"]), spiele=float(l["spiele"]) if l.get("spiele") else None,
                            verteilt=l.get("kopplung") == "verteilt")
                       for l in d["lasten"]]
        self.nachweise = [l for l in self.lasten if l["nachweis"]] or self.lasten[:1]
        self.kopplung()
        self.verfahren = fertigung.lies(d.get("fertigung"), self.werkstoff, m, self.tri)._richten(self.Q)
        for a in self.anschluesse:
            if a.wand is None:
                a.ring(self.verfahren.auge(a.R * m) / m)
            if not a.flaeche and a.aussparen and a.typ != "frei" and a.rund and self.verfahren.zwang != "zug":     # aus einer geteilten Form kämen Fenster nur mit Kernen
                a.fenster = fensterplan(a.R, a.L, a.wand, self.verfahren.wand / m)
        self.fkm = Statik(self.werkstoff, d["fkm"], d.get("ermuedung")) if d.get("fkm") else None     # statischer FKM-Nachweis, sonst zählt von Mises gegen sigma_zul
        if self.fkm:
            self.werkstoff["sigma_zul"] = self.fkm.zul
        self.ermuedung = Ermuedung(self.werkstoff, d.get("ermuedung"), self.verfahren.rz, self.fkm, m) if any(l["R"] < 1 for l in self.nachweise) else None
        self.knicken = float(d.get("knicken") or 0)             # geforderter Abstand zur Knicklast, 0 = nicht rechnen
        w = d.get("verschiebung") or {}                         # Vorgabe für die Verschiebung in mm: höchstens max, möglichst wenigstens min, gemessen überall oder nur am Lastpunkt
        self.weg = SimpleNamespace(max=float(w["max"]) / m, min=float(w.get("min") or 0) / m, last=w.get("ort") == "last", vorhalt=1.01) if w.get("max") else None
        self.gitter(h)

    def kopplung(self):
        """Wie eine Last in die Knoten ihrer Fläche geht, steht im Lastfall: "sitz" = über die Sitzschicht des Anschlusses (Vorgabe),
        "starr" = kinematisch, alle Knoten folgen dem Lastpunkt wie ein starrer Körper, "verteilt" = die Kraft verteilt sich nach Fläche auf
        die Knoten, das Teil bleibt dort so weich, wie es ist."""
        art = {}
        for l in self.d["lasten"]:
            for n in l["an"]:
                art.setdefault(n, set()).add(l.get("kopplung") or "sitz")
        for a in self.anschluesse:
            q = art.get(a.name, set())
            if a.typ == "last":
                a.verteilt = q == {"verteilt"}
                if "starr" in q:
                    a.sitz = None

    def lokal(self, p):
        return self.Q @ (np.asarray(p, float) - self.o) / self.m

    def global_(self, X):
        return np.asarray(X) * self.m @ self.Q + self.o

    def gitter(self, h, rand=3):
        """Knotengitter, Ursprung des lokalen KOS liegt auf einem Knoten."""
        self.h = h
        lo, hi = self.tri.reshape(-1, 3).min(0), self.tri.reshape(-1, 3).max(0)
        i0 = np.floor(lo / h).astype(int) - rand
        self.n = tuple(int(v) for v in np.ceil(hi / h).astype(int) + rand - i0)
        self.g0 = i0 * h
        self.nk = tuple(v + 1 for v in self.n)
        self.felder()

    def punkte(self, zellen=False):
        n, v = (self.n, 0.5) if zellen else (self.nk, 0)
        g = [self.g0[q] + self.h * (np.arange(n[q]) + v) for q in range(3)]
        return np.stack(np.meshgrid(*g, indexing="ij"), -1)

    def zellen(self):
        """Gitter der Zellmitten, ohne die Punkte auszuschreiben."""
        return nd.Gitter(self.g0 + self.h / 2, self.h, self.n)

    def felder(self):
        """Abstandsfelder auf Zellmitten."""
        X = self.punkte(True)
        h = self.h
        self.f_bau = kern.netzabstand(self.tri, self.n, self.g0 + h / 2, h, 6 * h)
        self.f_bau = kern.abstand(self.f_bau, h)
        G = self.zellen()
        if self.sperren or any(a.stirn for a in self.anschluesse):      # gesperrter Raum gehört nicht zum Bauraum
            from .umlage import sperrraum
            self.f_bau = np.maximum(self.f_bau, sperrraum(self, G)).astype(np.float32)
        self.f_fest, self.f_loch = self.formfelder(G)
        self.f_fest = np.maximum(self.f_fest, self.f_bau)
        self.innen = (self.f_bau < 0) & (self.f_loch > 0)
        self.fest = self.innen & (self.f_fest < 0)
        # Starre Dorne: Bolzen in Lagern, Lasteinleitungskörper
        self.dorn = np.zeros(self.n, bool)
        for a in self.anschluesse:
            if a.flaeche:                                        # starre Schicht außen auf der Fläche, bei verteilter Last keine
                if not a.verteilt:
                    self.dorn |= (a.prisma(G, 1.8 * h) < 0) & (self.f_bau > 0)
            elif a.typ != "frei":
                self.dorn |= a.prisma(G, max(0.0, 0.9 * h - a.R)) < 0
        last = [a for a in self.anschluesse if a.typ == "last" and not a.flaeche]
        if len(last) > 1:   # alle Lastanschlüsse starr verbinden: Platte über der Fläche, außerhalb des Bauraums
            r = np.min([a.radial(X)[0] - a.R for a in last], 0)
            z = last[0].koord(X)[2]
            zp = z - last[0].L / 2
            huelle = r < 17
            nahe = ndimage.binary_dilation(self.innen, np.ones((3, 3, 3)))
            # eine Zelle Luft ringsum: sonst hängt sich die Form an die Platte statt an die Schraubstellen
            self.dorn |= huelle & (zp > h) & (zp < 4 * h) & (self.f_bau > 0.7 * h) & ~nahe
            for a in last:
                self.dorn |= (a.radial(X)[0] < a.R - 0.3 * h) & (zp > -h) & (zp < 4 * h) & (self.f_bau > 0)
        self.dorn &= ~(self.innen)
        self.innen &= ~self.dorn

    def formfelder(self, X):
        """(Pflichtmaterial, Freiraum in Bohrungen) an beliebigen Punkten."""
        fest = np.full(X.n if isinstance(X, nd.Gitter) else X.shape[:-1], 1e3, np.float32)
        loch = fest.copy()
        for a in self.anschluesse:
            if a.wand > 0:
                fest = np.minimum(fest, a.material(X))
            loch = np.minimum(loch, a.prisma(X, 0, L=a.L + 2 * FREI))
        return fest, loch

    def lagerung(self):
        """(Orte in Zellen vom Gitterursprung, Federn): die Bohrungsachse ist fest, die Drehung um sie bleibt frei."""
        X = self.punkte()
        kn, k = [], []
        for a in self.anschluesse:
            if a.typ != "lager":
                continue
            if a.flaeche:
                n = np.nonzero((a.prisma(nd.Gitter(self.g0, self.h, self.nk), 1.1 * self.h) < 0).ravel() & (self._dornzellen() >= 4).ravel())[0]
                kn.append(n)
                k.append(np.full((len(n), 3), 10.0 * self.werkstoff["E"] * self.h))
                continue
            r, z = a.radial(X)
            if not a.dreht:                                      # eingespannt: der ganze Dorn hält
                # kleine Bohrung im groben Gitter: notfalls alle Knoten, die noch Dornzellen berühren
                for tief in (1.0, 0.3, -0.5):
                    n = np.nonzero(((r < max(a.R, 0.9 * self.h) - tief * self.h) & (np.abs(z) < a.L / 2 - 0.5 * self.h)).ravel())[0]
                    if len(n) > 8:
                        break
                kn.append(n)
                k.append(np.full((len(n), 3), 10.0 * self.werkstoff["E"] * self.h))
                continue
            # Drehbar: Punkte genau auf der Achse, nicht die nächsten Knoten. Steht die Achse schräg zum Gitter, bilden die eine Zickzackreihe, und die
            # sperrt die Drehung: Die Suche rechnete dann mit einem eingespannten Lager, und der Nachweis fand die zehnfache Spannung
            n = max(3, int(np.ceil(a.L / self.h)))
            z = ((np.arange(n) + 0.5) / n - 0.5) * a.L
            kn.append((a.p + z[:, None] * a.a - self.g0) / self.h)
            k.append(np.full((n, 3), 30.0 * self.werkstoff["E"] * self.h))
        return np.concatenate([q if q.ndim == 2 else np.stack(np.unravel_index(q, self.nk), -1) for q in kn]).astype(float), np.concatenate(k)

    def _dornzellen(self, d=None):
        """Zahl der Zellen aus d (Vorgabe: Dorn) rings um jeden Knoten."""
        d = np.pad(self.dorn if d is None else d, 1)
        v = np.zeros(self.nk, np.int8)
        for s in np.ndindex(2, 2, 2):
            v += d[tuple(slice(q, q + e) for q, e in zip(s, self.nk))]
        return v

    def lastvektoren(self, lasten=None):
        """Je Lastfall ein Knotenfeld mit exakter Resultierender und exaktem Moment um den Angriffspunkt."""
        X = self.punkte()
        out = []
        for l in self.lasten if lasten is None else lasten:
            v, teil = self._dornzellen(), self._dornzellen(self.innen)
            an = [a for a in self.anschluesse if a.name in l["an"]]
            for tief, zellen in ((1.5, 8), (0.5, 8), (0.0, 4), (-1.0, 1)):   # kleine Bohrung im groben Gitter: Rand mitnehmen
                m = np.zeros(self.nk, bool)
                for a in an:
                    if a.flaeche:                                # Knoten an der Fläche: verteilt am Bauteil selbst, sonst an der starren Schicht
                        m |= (a.prisma(nd.Gitter(self.g0, self.h, self.nk), 1.1 * self.h) < 0) & ((teil if a.verteilt else v) >= min(zellen, 4))
                        continue
                    r, z = a.radial(X)
                    m |= (r < a.R - tief * self.h) & (np.abs(z) < a.L / 2 - min(0.5, tief) * self.h) & (v >= zellen)
                P = X[m] - l["p"]
                B = np.zeros((len(P), 6, 3))
                B[:, :3] = np.eye(3)
                B[:, 3, 1], B[:, 3, 2] = -P[:, 2], P[:, 1]
                B[:, 4, 0], B[:, 4, 2] = P[:, 2], -P[:, 0]
                B[:, 5, 0], B[:, 5, 1] = -P[:, 1], P[:, 0]
                A = np.einsum("nij,nkj->ik", B, B)
                skala = np.sqrt(np.maximum(np.diag(A), 1e-30))
                if len(P) > 2 and np.linalg.cond(A / np.outer(skala, skala)) < 1e5:
                    break
            else:
                raise ValueError(f"Last an {', '.join(l['an'])}: für das Rechengitter zu klein. Bohrung oder Fläche größer ansetzen oder Stufe „Fein“ wählen.")
            c = np.linalg.solve(A, np.r_[l["F"], l["M"]])
            f = np.zeros(self.nk + (3,))
            f[m] = np.einsum("nij,i->nj", B, c)
            out.append(f)
        return out
