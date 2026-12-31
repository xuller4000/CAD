# Urheber: Tristan Glas, © 2026
"""Fertigungsverfahren: was ein Verfahren von der Form verlangt, und ob die fertige Form es einhält.

Formzwang: Beim Gießen in geteilte Formen, beim Gesenkschmieden und beim Fräsen darf es keine Stelle geben, an die weder Modell noch
Werkzeug herankommt. Solche Stellen füllt der Formzwang bei jedem Wachstumsschritt auf, dazu kommt die Formschräge. Gedruckt und im
Wachsausschmelzverfahren gegossen wird frei, dort gelten nur Wanddicke, Radien und das Verbot geschlossener Hohlräume.

Richtwerte (Listen unten, je Eintrag steht die Quelle dabei):
  [B] Bralla, Design for Manufacturability Handbook, 2. Auflage, Tabellen aus den NPTEL-Vorlesungen 107103012 (archive.nptel.ac.in):
      Modul 2 Vorlesung 1 Sandguss, 2 Feinguss, 3 Druckguss, Modul 4 Vorlesung 7 Gesenkschmieden
      Benachbarte Querschnitte unter 2 : 1, sonst 4 : 1 abflachen. Durchgangsbohrungen im Feinguss bei Eisen höchstens 4, sonst 5 mal so tief wie weit
  [P] Batesville Products, Design Guide for permanent mold aluminum casting, 2024 (Kokillenguss)
  [H] Protolabs Network (Hubs), Knowledge Base: CNC machining, metal 3D printing, SLS, key design considerations
      (Innenradius beim Fräsen: wenigstens ein Drittel der Taschentiefe)
  [E] 3ERP, Design Guidelines for CNC Milled Parts: Wände höchstens zehnmal so hoch wie dick; gestützte Wände ebenso bei SendCutSend
  [F] FKM-Richtlinie: Guss-, Walz- und Schmiedehaut Rz = 200 µm
Wo keine Quelle dabeisteht, ist der Wert eine Annahme und im Programm so gekennzeichnet. Jeder Wert lässt sich in der Aufgabe überschreiben."""
from types import SimpleNamespace

import numpy as np
from scipy import ndimage

from . import kern
from .kern import nd

GUSS = ("gjs", "gjl", "gjm", "stahlguss", "alguss")
KNET = ("stahl", "rostfrei", "al", "titan")
# wand: Zahl, je Gruppe eine Zahl oder Stützstellen (Länge mm, Wand mm); schraege: Grad oder Stützstellen (Tiefe mm, Grad)
VERFAHREN = {
    "frei": dict(titel="Ohne Vorgabe", kurz="Nur Festigkeit zählt"),
    "sandguss": dict(titel="Sandguss", kurz="Zweiteilige Form, kernlos", zwang="zug", gruppen=GUSS + ("mg", "cu"), rz=200.0, guss=True,
                     wand=dict(gjs=((300, 5.0), (1200, 13.0), (3600, 19.0)), gjl=((300, 6.0), (1200, 13.0), (3600, 25.0)), gjm=((300, 3.0), (1200, 6.0)),
                               stahlguss=((300, 8.0), (1200, 13.0), (3600, 25.0)), alguss=((300, 5.0), (1200, 8.0), (3600, 16.0))),
                     schraege=2.0, radius=5.0, oeffnung=19.0, ballen=(1.0, 1.5), stab=1.75,
                     quelle="Wand [B] Tab. M2.1.4, Schräge [B] Tab. M2.1.3 (Metallmodell, Formmaschine), Öffnung [B] Bild M2.1.13, Taschentiefe [B], Rauheit [F], Radius und Stabdicke Annahme"),
    "kokillenguss": dict(titel="Kokillenguss", kurz="Dauerform aus Stahl, Schwerkraft", zwang="zug", gruppen=("alguss", "mg", "cu"), rz=200.0, guss=True, wand=4.6,
                         schraege=((12.7, 7.0), (25.4, 5.0), (127.0, 3.0), (305.0, 2.0)), radius=4.0, oeffnung=12.0, stab=1.75, quelle="Wand und Schräge [P], Rauheit [F], Radius, Öffnung und Stabdicke Annahme"),
    "druckguss": dict(titel="Druckguss", kurz="Dünnwandig, große Stückzahl", zwang="zug", gruppen=("alguss", "mg"), rz=200.0, guss=True, hoechstwand=6.0,
                      wand="flaeche", schraege=((15.0, 3.0), (25.0, 2.2), (50.0, 1.5), (100.0, 1.0)), radius="1,5 x Wand", oeffnung=6.0,
                      quelle="Wand [B] Tab. M2.3.2, Schräge [B] Tab. M2.3.3 (Innenwand), Radius [B], Rauheit [F], Öffnung Annahme. Magnesium wie Aluminium"),
    "feinguss": dict(titel="Feinguss", kurz="Wachsmodell, Hinterschnitte möglich", gruppen=GUSS + ("rostfrei", "stahl"), rz=200.0, guss=True,
                     wand=dict(stahlguss=1.8, stahl=1.5, rostfrei=1.5, alguss=1.0, gjs=1.8, gjl=1.8, gjm=1.8), radius=1.5,
                     quelle="Wand [B] Tab. M2.2.2 (Eisenguss wie kohlenstoffarmer Stahl, Annahme), Radius [B], Rauheit [F]"),
    "schmieden": dict(titel="Gesenkschmieden", kurz="Zwei Gesenkhälften mit Gratnaht", zwang="zug", gruppen=KNET + ("mg", "cu"), rz=200.0, wand=6.0,
                      schraege=dict(stahl=7.0, rostfrei=8.0, al=2.0, titan=6.0), radius=((13, 5.0), (25, 6.3), (50, 10.0), (100, 10.0), (200, 25.0)), oeffnung=25.0,
                      quelle="Schräge [B] Tab. M4.7.2, Radius [B] Tab. M4.7.3, Rauheit [F], Wand und Öffnung Annahme (DIN 7523-2 beim Schmied erfragen)"),
    "fraesen3": dict(titel="Fräsen, 3 Achsen", kurz="Taschen mit senkrechten Wänden, von oben und unten", zwang="zug", rz=25.0, wand=dict(pa12=1.5, kunststoff=1.5, _=0.8), schraege=0.0, radius=3.0,
                     schlank=10.0, taschen=True, quelle="Wand [H] und höchstens zehnmal so hoch wie dick [E], Radius ein Drittel der Taschentiefe [H], Taschentiefe [H], Rauheit und Stufen Annahme"),
    "fraesen5": dict(titel="Fräsen, 5 Achsen", kurz="Zugang aus 26 Richtungen", zwang="rundum", rz=25.0, wand=dict(pa12=1.5, kunststoff=1.5, _=0.8), radius=3.0, schlank=10.0,
                     quelle="Wand [H] und höchstens zehnmal so hoch wie dick [E], Radius ein Drittel der Taschentiefe [H], Rauheit Annahme"),
    "lpbf": dict(titel="Metalldruck (L-PBF)", kurz="Laser im Pulverbett", gruppen=("alsi_druck", "titan", "metalldruck", "rostfrei", "stahl"), rz=200.0, wand=0.4, radius=1.0, pulver=3.5, ueberhang=45.0,
                 kammer=(250.0, 150.0, 150.0), kammer_gross=(500.0, 280.0, 360.0), quelle="Wand, Überhang und Bauraum [H], Öffnung für das Pulver wie bei SLS [H], Rauheit und Radius Annahme"),
    "sls": dict(titel="Kunststoffdruck (SLS)", kurz="Lasersintern, ohne Stützen", gruppen=("pa12", "kunststoff"), wand=0.8, radius=0.8, pulver=3.5,
                kammer=(300.0, 300.0, 300.0), kammer_gross=(700.0, 380.0, 580.0), quelle="Wand, Öffnung und Bauraum [H], Radius Annahme"),
    "fdm": dict(titel="Filamentdruck (FDM)", kurz="Schicht für Schicht, mit Stützen", gruppen=("pa12", "kunststoff"), wand=0.8, radius=0.8, ueberhang=45.0, quelle="Wand und Überhang [H], Radius Annahme"),
}
FLAECHE = ((25, 1.3), (100, 1.8), (500, 2.2), (2000, 2.8), (5000, 6.3))    # Druckguss: Oberfläche cm², Wand mm [B]
FEIN_AB = 5.0                                                   # Feinguss: so weit muss die gegossene Bohrung nach Abzug der Zugabe sein, mm. [B] nennt 2,2, darunter wird die Keramik unsicher (Annahme)
KERN_AB = 19.0                                                  # Bohrungen darunter werden gebohrt statt gegossen, mm [B] Bild M2.1.13
HALS = 0.85                                                     # ein Knoten braucht eigene Speisung, wenn der Weg zum nächsten dickeren enger ist als das (Annahme)
BODEN = 3.0                                                     # Eckradius des Fräsers zwischen Taschenboden und Wand, mm (Annahme)
STUFE = 5.0                                                     # Fräsen mit 3 Achsen: kleinster Höhenunterschied zwischen zwei Taschenböden, mm (Annahme)
ACHSEN = dict(x=(1.0, 0, 0), y=(0, 1.0, 0), z=(0, 0, 1.0))


def passt(name, w):
    """Ist das Verfahren für den Werkstoff üblich? Die Angabe am Werkstoff geht vor, ohne sie entscheidet die Gruppe."""
    if name == "frei":
        return True
    if w.get("verfahren"):
        return name in w["verfahren"]
    v = VERFAHREN[name].get("gruppen")
    return not v or w.get("gruppe") in (None, "", "sonst", *v)


def _stuetz(v, x):
    """Wert aus Stützstellen, dazwischen geradlinig."""
    if isinstance(v, (int, float)):
        return float(v)
    return float(np.interp(x, [q[0] for q in v], [q[1] for q in v]))


def vektor(zug):
    """Entformungsrichtung im KOS der Bauraum-Datei oder None, wenn das Programm sie wählen soll."""
    if zug in (None, "", "auto"):
        return None
    v = np.asarray(ACHSEN[zug] if isinstance(zug, str) else zug, float)
    return v / np.linalg.norm(v)


def lies(d, w, m=1.0, tri=None):
    """Verfahren aus dem Block "fertigung" der Aufgabe. w: Werkstoff, m: Maßstab, tri: Bauraum in Rechengröße."""
    d = d or {}
    return Verfahren(d.get("verfahren") or "frei", d, w.get("gruppe"), m, tri)


class Verfahren:
    def __init__(self, name, d, gruppe, m, tri):
        v = VERFAHREN[name]
        self.name, self.titel, self.v, self.m, self.gruppe = name, v["titel"], v, float(m), gruppe
        self.zug, self.achse = vektor(d.get("zug")), None
        mass = np.ptp(np.asarray(tri, float).reshape(-1, 3), axis=0) * m if tri is not None else np.zeros(3)
        cm2 = np.linalg.norm(np.cross(tri[:, 1] - tri[:, 0], tri[:, 2] - tri[:, 0]), axis=1).sum() / 2 * m * m / 100 if tri is not None else 0
        wand = v.get("wand", 0.0)
        if wand == "flaeche":
            wand = FLAECHE
        elif isinstance(wand, dict):
            wand = wand.get(gruppe, wand.get("_", max((_stuetz(q, 300) for k, q in wand.items() if k != "_"), default=0)))
        self.richtwand = self.wand = float(d.get("wand") or _stuetz(wand, cm2 if v.get("wand") == "flaeche" else float(mass.max())))
        self._schraege, self._radius, self._eigen, self.mass = v.get("schraege", 0.0), v.get("radius", 0.0), d, mass
        self._lagen, self.hub = {}, np.zeros(0)                 # hub: Verschiebung der Taschenböden in mm
        self.oeffnung = float(d.get("oeffnung") or v.get("oeffnung") or 0) if v.get("zwang") == "zug" else 0.0      # kleinste lichte Weite von Taschen und Fenstern
        self.rz = float(v["rz"]) if v.get("rz") else None
        self.zwang = v.get("zwang")
        self._richten(None)

    def _richten(self, Q):
        """Q: lokales KOS (Zeilen = Achsen). Legt fest, längs welcher Gitterachse entformt wird, und davon abhängig Schräge und Radius."""
        if self.zwang == "zug" and self.zug is not None and Q is not None:
            l = Q @ self.zug
            self.achse = int(np.abs(l).argmax())
            if abs(l[self.achse]) < 0.9999:
                raise ValueError("Die Entformungsrichtung liegt nicht am Rechengitter")
        tief = float(self.mass[self.achse]) / 2 if self.achse is not None else float(self.mass.min()) / 2
        s, r = self._schraege, self._radius
        if isinstance(s, dict):
            s = s.get(self.gruppe, max(s.values()))
        self.schraege = float(self._eigen["schraege"]) if self._eigen.get("schraege") is not None else _stuetz(s, tief)
        if self.v.get("schlank"):                               # Fräsen: hohe Wände müssen dicker sein, tiefe Taschen brauchen einen dickeren Fräser
            if not self._eigen.get("wand"):
                self.wand = max(self.richtwand, min(2 * tief / self.v["schlank"], 6.0))
            r = float(np.clip(tief / 3, r, 10.0))
        self.radius = float(self._eigen.get("radius") or (1.5 * self.wand if isinstance(r, str) else _stuetz(r, tief)))
        self.tan = float(np.tan(np.radians(self.schraege + 0.5))) if self.schraege else 0.0      # halbes Grad Vorhalt, das Glätten der Fläche kostet davon wieder etwas
        return self

    @property
    def frei(self):
        return self.name == "frei"

    def auge(self, R):
        """Wand um eine Bohrung mit Radius R in mm, wenn keine vorgegeben ist. Nur die Untergrenze: Wo der Ring mehr braucht, legt die Auslegung dort Material an.
        Ein Zehntel vom Radius, damit der Ring beim Bearbeiten rund bleibt, wenigstens 2,5 mm, nie unter der Mindestwand des Verfahrens (Annahme)."""
        return max(self.wand, min(6.0, 0.4 * R + 1.5, max(2.5, 0.1 * R)))

    def dicke(self, r):
        """Halbe Mindestwand in Rechengröße, wenigstens r. 6 % Vorhalt, das Glätten nimmt dünnen Wänden etwas ab."""
        return max(r, 1.06 * self.wand / 2 / self.m)

    @property
    def stab(self):
        """So viel mal dicker als eine Wand muss ein Stab sein. Er kühlt ringsum ab: Bei gleicher Dicke ist sein Modul (Volumen durch Oberfläche)
        nur halb so groß, er friert ein, bevor die Form voll ist."""
        return float(self.v.get("stab", 1.0))

    def kehle(self, r):
        return max(r, self.radius / self.m)

    # --- Formzwang -------------------------------------------------------------------------------------------------------------------

    def bohrung(self, R, L):
        """Halbe Weite in mm, mit der eine Bohrung mit Radius R und Länge L gegossen wird, None = voll gegossen und danach gebohrt."""
        from .gussform import zugabe
        r = R - zugabe(self.name, self.gruppe, float(self.mass.max()))[0]
        return r if vorgegossen(self.name, self.gruppe, 2 * R, 2 * r, L, self.oeffnung) else None

    def gusszustand(self, auf, g, o, h):
        """g mit den Bohrungen, wie sie aus der Form kommen: mit Bearbeitungszugabe, die engen und quer liegenden noch voll."""
        g, X = np.asarray(g, np.float32), nd.Gitter(o, h, g.shape)
        for a in auf.anschluesse:
            if a.flaeche or self.zwang == "zug" and abs(a.a[self.achse]) < 0.99:
                continue
            r = self.bohrung(a.R * self.m, a.L * self.m)
            if r:
                g = np.maximum(g, -a.prisma(X, r / self.m - a.R, L=a.L + 20))
        return kern.abstand(g.astype(np.float32), h)

    @property
    def dick(self):
        """Halbe Dicke in Rechengröße, ab der eine Stelle langsamer erstarrt als ihre Umgebung. Bis zur anderthalbfachen Mindestwand läuft es von selbst voll (Annahme)."""
        return 0.75 * self.wand / self.m

    def abgeflacht(self, auf, g, o, h, spiel=1.06):
        """g ohne Dickensprünge über 1 : 2. Nur für Guss, bei dem die dicken Stellen gespeist werden."""
        if not self.v.get("guss") or self.v.get("hoechstwand"):
            return g
        return abflachen(g, self.gusszustand(auf, g, o, h), h, max(self.dick, 2.5 * h), spiel)

    def formen(self, g, h, grenze, fest=None, zp=None):
        """Form so weit auffüllen, dass sie sich fertigen lässt. grenze: Bauraum (innen negativ), fest: Pflichtmaterial, zp: vorgegebene Teilungsfläche."""
        if self.frei:
            return g
        g = np.asarray(g, np.float32)
        if fest is not None:
            g = np.minimum(g, fest)
        g = hohlraeume_zu(g, h)
        if self.v.get("taschen") and self.achse is not None:
            g = taschenform(g, h, self.achse, *self._stufen(g.shape[self.achse], h, np.asarray(grenze) < 0, grenze), r=self.radius / self.m)
        elif self.zwang == "zug" and self.achse is not None:
            g = entformbar(g, h, self.achse, self.tan, grenze, zp)
            g = kehlen(g, h, self.achse, self.kehle(3.0))
            if self.oeffnung:
                g = self._ballen(g, h, zp)
        elif self.zwang == "rundum":
            g = zugaenglich(g)
        else:
            return kern.abstand(g, h)
        g = np.maximum(g, grenze)
        if fest is not None:
            g = np.minimum(g, fest)
        return kern.abstand(np.asarray(g, np.float32), h)

    def boden(self, g, h):
        """Fuß der Taschenwände mit dem Eckradius des Fräsers ausrunden. Scharf stünde dort eine Spannungsspitze, die kein Material wegbekommt.
        Gehört nicht in formen(): Wiederholt angewendet wanderten die Wände nach außen."""
        if not self.v.get("taschen") or self.achse is None:
            return g
        from . import haut
        return haut.rillen_fuellen(kern.abstand(g, h), h, BODEN / self.m)

    def _ballen(self, g, h, zp=None):
        return sandballen(g, h, self.achse, teilung(g, h, self.achse)[0] if zp is None else zp, 0.95 * self.oeffnung / self.m, self.v.get("ballen"))

    def _stufen(self, n, h, innen, feld=None):
        """(Nummer der Höhenstufe je Schicht, Höhe der Grenzen dazwischen in Schichten). Der Bauraum wird in gleich hohe Stufen geteilt, Taschenböden liegen nur auf ihren Grenzen. Die
        Stufen hängen am Bauraum und nicht am Gitter, damit sie beim Wechsel des Gitters bleiben, wo sie sind."""
        if (n, h) not in self._lagen:
            a = np.moveaxis(innen, self.achse, 0).reshape(n, -1)
            k = np.nonzero(a.any(1))[0]
            if not len(k):
                return np.zeros(n, int), np.zeros(0)
            lo, hi = (k[0] - 0.5) * h, (k[-1] + 0.5) * h
            if feld is not None:
                f = np.moveaxis(np.asarray(feld), self.achse, 0).reshape(n, -1)
                lo, hi = k[0] * h + max(float(f[k[0]].min()), -h), k[-1] * h - max(float(f[k[-1]].min()), -h)
            hoch = float(self.mass[self.achse]) or (hi - lo) * self.m      # Zahl der Stufen aus dem Bauraum selbst: Ein paar Zehntel Vorhalt am Rand dürfen sie nicht ändern
            stufen = max(1, int(hoch / max(self.wand, STUFE) + 1e-3))
            self._lagen[n, h] = lo, hi, stufen
        lo, hi, stufen = self._lagen[n, h]
        if len(self.hub) != stufen - 1:
            self.hub = np.zeros(stufen - 1)
        z = lo + (hi - lo) * np.arange(1, stufen) / stufen + self.hub
        return np.searchsorted(z, np.arange(n) * h), z / h

    def boeden_lesen(self, g, h, innen, feld=None):
        """Lage der Taschenböden aus der Form ablesen: Mehrere Wege rechnen mit demselben Verfahren, und jeder hat seine eigenen Böden."""
        if not self.v.get("taschen") or self.achse is None:
            return
        self._stufen(g.shape[self.achse], h, innen, feld)
        a = np.moveaxis(np.asarray(g, np.float32), self.achse, 0)
        lo, hi, stufen = self._lagen[len(a), h]
        i, x, y = np.nonzero((a[1:] < 0) != (a[:-1] < 0))
        z = (i + a[i, x, y] / (a[i, x, y] - a[i + 1, x, y])) * h
        for k, soll in enumerate(lo + (hi - lo) * np.arange(1, stufen) / stufen):
            nah = np.sort(z[np.abs(z - soll) < 0.4 * (hi - lo) / stufen])
            voll = np.searchsorted(nah, nah + 0.3 * h) - np.arange(len(nah))      # so viele liegen auf fast derselben Höhe
            k0 = int(voll.argmax()) if len(nah) else 0
            eben = len(nah) and voll[k0] > max(60, 0.4 * len(nah))      # sonst sind es nur schräge Wände
            self.hub[k] = np.clip(np.median(nah[k0:k0 + voll[k0]]) - soll, -0.35 * (hi - lo) / stufen, 0.35 * (hi - lo) / stufen) if eben else 0.0

    def boeden(self, g, h, heiss):
        """Taschenböden in der Höhe verschieben. Sie bleiben eben, jeder folgt der am höchsten belasteten Stelle, die auf ihm liegt.
        heiss: Auslastung je Zelle. Rückgabe: größte Verschiebung in mm."""
        a, heiss = (np.moveaxis(np.asarray(q), self.achse, 0) for q in (g, heiss))
        lo, hi, stufen = self._lagen[len(a), h]
        weg = np.zeros(stufen - 1)
        for k, z in enumerate(lo + (hi - lo) * np.arange(1, stufen) / stufen + self.hub):
            i = int(np.floor(z / h))
            if not 1 <= i < len(a) - 2:
                continue
            hot, wunsch = np.zeros(2), np.zeros(2)
            for s, (voll, leer) in enumerate(((i, i + 1), (i + 1, i))):      # Boden mit Material darunter, dann darüber
                da = ndimage.binary_erosion((a[voll] < 0) & (a[leer] >= 0))
                if da.sum() > 12:
                    q = np.maximum(heiss[voll], heiss[leer])[da]
                    hot[s] = np.sort(q)[-6]
                    wunsch[s] = np.clip(3 * (hot[s] - 0.97), -0.15, 0.6)
            s = int(hot.argmax())
            if hot[s] > 0:
                weg[k] = wunsch[s] * (1 if s == 0 else -1)
        neu = np.clip(self.hub + weg, -0.35 * (hi - lo) / stufen, 0.35 * (hi - lo) / stufen)
        weg, self.hub = np.abs(neu - self.hub).max(initial=0), neu
        return float(weg)

    def teilung(self, g, h):
        return teilung(g, h, self.achse)[0] if self.zwang == "zug" and self.achse is not None else None

    def dichte(self, x, fest, innen=None, h=1.0):
        """Dasselbe für ein Dichtefeld: (aufgefüllte Dichte, Funktion für die Ableitung rückwärts). innen: Zellen des Bauraums, h: Zellgröße."""
        if self.zwang == "zug" and self.achse is not None:
            r = [np.eye(3, dtype=int)[self.achse] * s for s in (1, -1)]
        elif self.zwang == "rundum":
            r = RUNDUM
        else:
            return x, lambda d: d
        y, k = _blockiert(np.where(fest, np.float32(1), x), r, index=True)
        if self.v.get("taschen") and innen is not None:         # innerhalb einer Höhenstufe steht eine gefräste Wand senkrecht
            y, k = (np.moveaxis(q, self.achse, 0).copy() for q in (y, k))
            lage, drin = self._stufen(len(y), h, innen)[0], np.moveaxis(innen, self.achse, 0)
            for s in np.unique(lage):
                t = np.nonzero(lage == s)[0]
                b = np.where(drin[t], y[t], -1).argmax(0)[None]
                y[t], k[t] = np.take_along_axis(y[t], b, 0), np.take_along_axis(k[t], b, 0)
            y, k = np.moveaxis(y, 0, self.achse), np.moveaxis(k, 0, self.achse)
        if self.oeffnung and not self.v.get("taschen"):         # was enger ist als die kleinste Öffnung, zählt von Anfang an als voll
            y, k = _enges_zu(y, k, self.achse, self.oeffnung / self.m / 2 / h)

        def zurueck(d):
            return np.where(fest, 0, np.bincount(k.ravel(), np.asarray(d, np.float64).ravel(), x.size).reshape(x.shape))
        return y, zurueck

    # --- Prüfungen ------------------------------------------------------------------------------------------------------------------

    def pruefe(self, auf, g, o, h, bau, netz=None):
        """Fertige Form prüfen. g: Feld ohne Bohrungen, netz: CAD-Netz (trimesh) in Rechengröße. Rückgabe für Bericht und Oberfläche, in echten Maßen."""
        if self.frei:
            return None
        m, v, punkte, marken = self.m, self.v, [], []
        o = np.asarray(o, float)
        g = kern.abstand(np.asarray(g, np.float32), h)          # der Rauschfilter vor dem CAD stumpft die Wandmitten ab, das sähe zu dünn aus

        def sag(titel, wert, soll, gut, text=""):
            punkte.append(dict(titel=titel, wert=wert, soll=soll, gut=None if gut is None else bool(gut), text=text))    # NumPys False ist nicht False

        def ort(i):
            return auf.global_(o + h * np.asarray(i, float)).tolist()
        de = lambda x, s=1: f"{x:.{s}f}".replace(".", ",")  # noqa: E731
        loch = _bohrungen(auf, g.shape, o, h)
        voll = float((g < 0).sum())
        if not passt(self.name, auf.werkstoff):
            sag("Werkstoff", "passt nicht", "", False, f"{auf.werkstoff.get('name', 'Der Werkstoff')} ist für {self.titel} nicht üblich.")
        loecher = [a for a in auf.anschluesse if not a.flaeche]
        quer = [a for a in loecher if self.zwang == "zug" and abs(a.a[self.achse]) < 0.99]
        spanend = [a for a in loecher if self.zwang == "zug" and self.name != "fraesen3" and (a in quer or not self.bohrung(a.R * m, a.L * m))]
        # Was nachträglich gebohrt wird, ist in der Form noch voll. Der Ring darum darf dünner werden als eine gegossene Wand
        offen = [a for a in loecher if a not in spanend]
        d, wo = kleinste_wand(np.maximum(g, -_bohrungen(auf, g.shape, o, h, offen)) if offen else g, h, self.wand / m)
        wand_gut = d >= 0.93 * self.wand / m
        sag("Kleinste Wand", ("über " if d >= self.wand / m else "") + de(min(d * m, self.wand)) + " mm", f"mindestens {de(self.wand)} mm", wand_gut,
            "" if wand_gut else "Dünner als für das Verfahren üblich, Stelle ist im Bild markiert.")
        if not wand_gut and wo is not None:
            marken.append(dict(art="wand", ort=ort(wo), text=f"Wand {de(d * m)} mm"))
        if self.stab > 1:
            soll = self.stab * self.wand
            d, wo = kleinste_wand(np.where(ndimage.binary_dilation(stabanteil(g, h, self.wand / m) > 0.5, iterations=2), g, -9).astype(np.float32), h, soll / m)
            gut = d >= 0.9 * soll / m
            sag("Dünnster Stab", ("über " if d >= soll / m else "") + de(min(d * m, soll)) + " mm", f"mindestens {de(soll)} mm", gut, "" if gut else "Ein so dünner Stab friert ein, bevor die Form voll ist. Die Stelle ist im Bild markiert.")
            if not gut and wo is not None:
                marken.append(dict(art="wand", ort=ort(wo), text=f"Stab {de(d * m)} mm"))
        if self.zwang:
            zu = _saeulen(g, self.achse) if self.zwang == "zug" else zugaenglich(g)
            fehlt = ndimage.binary_opening((zu < -0.6 * h) & (g > 0.6 * h))
            teil = float(fehlt.sum()) / voll
            wieso = ""
            if fehlt.any():
                l = ndimage.label(fehlt)[0]
                n = np.bincount(l.ravel())
                n[0] = 0
                i = np.argwhere(l == n.argmax()).mean(0)
                if teil > 0.003:
                    marken.append(dict(art="hinterschnitt", ort=ort(i), text="Hinterschnitt" if self.zwang == "zug" else "Nicht erreichbar"))
                aussen = float((fehlt & (bau > -0.6 * h)).sum()) / max(1.0, float(fehlt.sum()))
                wieso = "Der Bauraum selbst lässt an dieser Stelle kein Material zu." if aussen > 0.5 else ""
            sag("Hinterschnitt" if self.zwang == "zug" else "Werkzeugzugang", "keiner" if teil <= 0.003 and self.zwang == "zug" else "überall" if teil <= 0.003 else de(100 * teil) + " % des Volumens",
                "keiner" if self.zwang == "zug" else "überall", teil <= 0.003, "" if teil <= 0.003 else (wieso or "Hier braucht es einen Kern, einen Schieber oder eine weitere Aufspannung."))
        if self.zwang == "zug" and self.tan > 0 and netz is not None:
            steil = _steil(auf, netz, self.achse, self.schraege, o[self.achse] + h * teilung(g, h, self.achse)[0], o, h)
            sag("Formschräge", f"{de(100 * steil)} % der Fläche steiler", f"mindestens {de(self.schraege)}°", steil < 0.08,
                "" if steil < 0.08 else "Meist sind das Wände, die der Bauraum oder ein Auge senkrecht vorgibt.")
        zugvektor = teilung_ = None
        if self.zwang == "zug":
            zugvektor = auf.Q[self.achse].tolist()
            zp, eben = teilung(g, h, self.achse)
            hat = (g < 0).any(self.achse)
            sprung = float(np.ptp(zp[hat])) * h * m
            q = [0.0, 0, 0]
            for i in range(3):
                q[i] = float((o[i] + h * (g.shape[i] - 1) / 2))
            q[self.achse] = float(o[self.achse] + h * np.median(zp[hat]))
            teilung_ = dict(ort=auf.global_(q).tolist(), eben=bool(eben), sprung=0.0 if eben else sprung)
            if v.get("guss") or self.name == "schmieden":
                sag("Teilungsebene", "eben" if eben else f"gekröpft, {de(sprung, 0)} mm Höhenunterschied", "", None, "")
        if self.zwang == "zug" and self.name != "fraesen3" or v.get("guss"):
            klein = [a.name for a in spanend or loecher if v.get("guss") and not self.bohrung(a.R * m, a.L * m) or a in spanend]
            if klein:
                sag("Bohrungen", f"{len(klein)} von {len(loecher)} spanend", "", None, f"Voll gegossen und danach gebohrt: {', '.join(klein)}." if v.get("guss") else f"Nachträglich gebohrt: {', '.join(klein)}.")
        elif quer:
            sag("Bohrungen", f"{len(quer)} quer", "", None, f"Eigene Aufspannung nötig für {', '.join(a.name for a in quer)}.")
        if self.oeffnung and self.achse is not None:
            eng = (self._ballen(g, h) < -0.6 * h) & (g > 0.6 * h) & (bau < -0.6 * h)
            eng = ndimage.binary_opening(eng)
            gut = eng.sum() * h**3 < 0.004 * voll * h**3
            if not gut:
                l = ndimage.label(eng)[0]
                n = np.bincount(l.ravel())
                n[0] = 0
                marken.append(dict(art="hinterschnitt", ort=ort(np.argwhere(l == n.argmax()).mean(0)), text="Zu enge Tasche"))
            b = v.get("ballen")
            sag("Öffnungen und Taschen", "weit genug" if gut else "zu eng", f"ab {de(self.oeffnung, 0)} mm" + (f", höchstens {de(b[0])} bis {de(b[1])} x so tief wie breit" if b else ""), gut,
                "" if gut else "Dort bricht der Sand beim Ausheben des Modells ab." if b else "Dort ist für das Werkzeug kein Platz.")
        if v.get("guss"):
            roh = self.gusszustand(auf, g, o, h)
            knoten = waermeknoten(roh, h, max(self.dick, 2.5 * h))
            for k in knoten:
                marken.append(dict(art="speiser", ort=ort(k["i"]), text=f"Knoten ⌀ {de(2 * k['r'] * m, 0)} mm"))
            if v.get("hoechstwand"):
                D = 2 * m * knoten[0]["r"] if knoten else 0
                sag("Größte Wand", de(D) + " mm", f"höchstens {de(v['hoechstwand'], 0)} mm", D <= 1.1 * v["hoechstwand"], "" if D <= 1.1 * v["hoechstwand"] else "Dicke Stellen werden im Druckguss porös. Kokillenguss passt hier besser.")
            else:
                P, r, soll = dickensprung(roh, h, max(self.dick, 2.5 * h))
                verh = 2 * soll / np.maximum(r, 0.5 * h)
                sprung = max(1.0, float(verh.max(initial=0)))
                if sprung >= 2.05:
                    marken.append(dict(art="wand", ort=ort(P[verh.argmax()]), text=f"Dickensprung 1 : {de(sprung)}"))
                sag("Speisung", f"{len(knoten)} Knoten", "", None, f"Dickste Stelle ⌀ {de(2 * m * knoten[0]['r'], 0)} mm. " + ("Erstarrt gerichtet auf eine Stelle zu, ein Speiser genügt." if len(knoten) == 1 else
                    f"{len(knoten)} Stellen erstarren zuletzt und brauchen je einen Speiser oder ein Kühleisen, sie sind im Bild markiert.") if knoten else "")
                sag("Querschnittssprung", f"1 : {de(sprung)}", "höchstens 1 : 2", sprung < 2.05, "Was darüber hinausgeht, läuft mit 1 : 4 aus." if sprung < 2.05 else "Größere Sprünge fördern Lunker und Risse, der Übergang gehört auf 1 : 4 abgeflacht.")
        if v.get("pulver"):
            rest, i = eingeschlossen(np.maximum(g, -loch), h, v["pulver"] / 2 / m)
            sag("Pulver", "kommt heraus" if rest < 0.002 * voll else f"{de(rest * (h * m)**3 / 1000)} cm³ eingeschlossen", f"Öffnung mindestens {de(v['pulver'])} mm", rest < 0.002 * voll, "")
            if rest >= 0.002 * voll:
                marken.append(dict(art="hinterschnitt", ort=ort(i), text="Pulver eingeschlossen"))
        lage = None
        if (v.get("ueberhang") or v.get("kammer")) and netz is not None:
            lage = baulage(netz, v.get("ueberhang"), m)
            if v.get("ueberhang"):
                sag("Stützen", f"{de(lage['flaeche'] / 100, 0)} cm² Überhang", "", None, f"In der besten von 26 Lagen, {de(100 * lage['anteil'], 0)} % der Oberfläche, Bauhöhe {de(lage['hoehe'], 0)} mm.")
            lage["richtung"] = (np.asarray(lage["richtung"]) @ auf.Q).tolist()
            if v.get("kammer"):
                mass = sorted(np.ptp(netz.vertices, axis=0) * m)
                klein, gross = sorted(v["kammer"]), sorted(v["kammer_gross"])
                hinein = all(a <= b for a, b in zip(mass, klein))
                geht = all(a <= b for a, b in zip(mass, gross))
                sag("Baukammer", " x ".join(de(q, 0) for q in mass[::-1]) + " mm", "bis " + " x ".join(de(q, 0) for q in (klein if hinein else gross)[::-1]) + " mm", geht,
                    "" if hinein else "Braucht eine große Anlage." if geht else "Passt in keine übliche Anlage, das Teil müsste geteilt werden.")
        if self.name.startswith("fraesen") and netz is not None:
            kasten = float(np.prod(np.ptp(netz.vertices, axis=0)))
            sag("Zerspanung", f"{de(100 * (1 - abs(netz.volume) / kasten), 0)} % vom Block", "", None, f"Rohblock {de(kasten * auf.werkstoff['rho'], 2)} kg.")
        if v.get("taschen"):
            tief, i = taschen(g, h, self.achse)
            sag("Taschen", f"Tiefe {de(tief)} x Breite", "höchstens 4 x Breite", tief <= 4.2, "" if tief <= 4.2 else "Tiefer als 4 x Werkzeugdurchmesser: langes Werkzeug, langsamer Vorschub, bis etwa 6 x machbar." if tief <= 6.5 else "Zu tief und zu eng für übliche Fräser.")
            if tief > 4.2:
                marken.append(dict(art="hinterschnitt", ort=ort(i), text="Enge Tasche"))
        return dict(verfahren=self.name, titel=self.titel, punkte=punkte, marken=marken[:16], zug=zugvektor, teilung=teilung_, lage=lage, quelle=v.get("quelle", ""),
                    bestanden=all(p["gut"] is not False for p in punkte), werte=dict(wand=self.wand, schraege=self.schraege if self.zwang == "zug" else None, radius=self.radius, oeffnung=self.oeffnung or None, rz=self.rz))


# --- Felder -------------------------------------------------------------------------------------------------------------------------

RUNDUM = [np.array([i, j, k]) for i in (-1, 0, 1) for j in (-1, 0, 1) for k in (-1, 0, 1) if (i, j, k) != (0, 0, 0)]


def _schau(x, d, index):
    """Größter Wert, dem man vom Punkt aus in Richtung d begegnet (Punkt eingeschlossen), und wo er liegt."""
    q = min((i for i in range(3) if d[i]), key=lambda i: x.shape[i])
    X = np.moveaxis(x, q, 0)
    u = [int(d[i]) for i in range(3) if i != q]
    c = X.copy()
    k = np.moveaxis(np.arange(x.size, dtype=np.int64).reshape(x.shape), q, 0).copy() if index else None
    n = X.shape[0]
    folge = range(n - 2, -1, -1) if d[q] > 0 else range(1, n)
    nach = 1 if d[q] > 0 else -1

    def versatz(v):
        return (slice(max(0, -v), None if v <= 0 else -v), slice(max(0, v), None if v >= 0 else v))
    (za, qa), (zb, qb) = versatz(u[0]), versatz(u[1])
    for i in folge:
        hier, dort = c[i][za, zb], c[i + nach][qa, qb]
        if index:
            w = dort > hier
            k[i][za, zb] = np.where(w, k[i + nach][qa, qb], k[i][za, zb])
        np.maximum(hier, dort, out=hier)
    return np.moveaxis(c, 0, q), np.moveaxis(k, 0, q) if index else None


def _blockiert(x, richtungen, index=False):
    """Kleinster dieser Werte über alle Richtungen: groß heißt, aus keiner Richtung kommt man an den Punkt heran."""
    y = k = None
    for d in richtungen:
        a, b = _schau(x, d, index)
        if y is None:
            y, k = np.array(a), None if b is None else np.array(b)
        else:
            w = a < y
            y = np.where(w, a, y)
            if index:
                k = np.where(w, b, k)
    return y, k


def zugaenglich(g):
    """Alles auffüllen, was aus keiner der 26 Richtungen erreichbar ist."""
    return -_blockiert(-np.asarray(g, np.float32), RUNDUM)[0]


def _saeulen(g, achse):
    """Lücken zwischen Material und Material längs der Achse schließen."""
    e = np.eye(3, dtype=int)[achse]
    return -_blockiert(-np.asarray(g, np.float32), [e, -e])[0]


def hohlraeume_zu(g, h):
    """Geschlossene Hohlräume füllen: Kern, Wachs oder Pulver kämen nicht mehr heraus."""
    l, n = ndimage.label(g >= 0)
    if n < 2:
        return g
    rand = np.unique(np.concatenate([np.unique(np.take(l, i, q)) for q in range(3) for i in (0, -1)]))
    offen = np.isin(np.arange(n + 1), rand)
    offen[0] = True
    zu = ~offen[l]
    return kern.abstand(np.where(zu, -0.5 * h, g).astype(np.float32), h) if zu.any() else g


def teilung(g, h, achse, weite=16.0):
    """Teilungsfläche: Lage in Gitterschritten je Säule. Eben, wenn das fast nichts kostet, sonst eine sanft gekröpfte Fläche."""
    a = np.moveaxis(g < 0, achse, 0)
    n, hat = a.shape[0], a.any(0)
    if not hat.any():
        return np.full(hat.shape, (n - 1) / 2), True
    lo, hi = a.argmax(0).astype(float), n - 1.0 - a[::-1].argmax(0)
    l, r = lo[hat], hi[hat]
    kosten = lambda z: float((np.maximum(l - z, 0) + np.maximum(z - r, 0)).sum())  # noqa: E731
    kand = np.unique(np.round(np.quantile((l + r) / 2, np.linspace(0.05, 0.95, 19)) * 2) / 2)
    k = [kosten(z) for z in kand]
    if min(k) <= 0.02 * (r - l + 1).sum():
        gut = kand[np.asarray(k) <= min(k) + 1e-9]
        return np.full(hat.shape, float(gut[np.abs(gut - np.median(gut)).argmin()])), True
    w = np.where(hat, 1 / (hi - lo + 1), 0)                     # dünne Säulen lassen der Teilung am wenigsten Spielraum
    s = weite / h
    oben, unten = (ndimage.gaussian_filter(q, s, mode="nearest", truncate=6) for q in (w * (lo + hi) / 2, w))
    mitte = np.average((l + r) / 2, weights=w[hat])
    e = 1e-6 * unten.max()
    # Die sanfte Fläche läuft an manchem Strang vorbei, und der würde bis zu ihr hin aufgefüllt. Sie weicht dort aus, höchstens mit 45 Grad
    p = (oben + e * mitte) / (unten + e)
    hoch, tief = _kegel(np.where(hat, hi, np.inf)), -_kegel(np.where(hat, -lo, np.inf))
    nah = np.isfinite(hoch) & np.isfinite(tief)
    return np.where(nah, np.clip(p, np.minimum(tief, (np.where(nah, tief, 0) + np.where(nah, hoch, 0)) / 2), np.maximum(hoch, (np.where(nah, tief, 0) + np.where(nah, hoch, 0)) / 2)), p), False


def _kegel(f, schritte=64):
    """Größte Fläche unter f, die nirgends steiler ist als 45 Grad, in Gitterschritten."""
    f = np.asarray(f, float).copy()
    for _ in range(schritte):
        alt = f.copy()
        for i, j in ((0, 1), (1, 0), (1, 1), (1, -1)):
            for v in (1, -1):
                hin = tuple(slice(max(0, v * q), n + min(0, v * q)) for q, n in zip((i, j), f.shape))
                her = tuple(slice(max(0, -v * q), n + min(0, -v * q)) for q, n in zip((i, j), f.shape))
                f[hin] = np.minimum(f[hin], alt[her] + np.hypot(i, j))
        if np.array_equal(f, alt):
            break
    return f


def entformbar(g, h, achse, tan=0.0, grenze=None, zp=None):
    """Hinterschnitte längs der Achse auffüllen und Wände zur Teilung hin um tan je mm dicker machen.
    Wo der Bauraum das nicht zulässt, geht die Schräge nach innen."""
    if zp is None:
        zp = teilung(g, h, achse)[0]
    a = np.moveaxis(np.asarray(g, np.float32), achse, 0)
    n, d = a.shape[0], np.float32(h * tan)
    von_unten, von_oben = a.copy(), a.copy()
    for i in range(1, n):
        np.minimum(a[i], von_unten[i - 1] - d, out=von_unten[i])
    for i in range(n - 2, -1, -1):
        np.minimum(a[i], von_oben[i + 1] - d, out=von_oben[i])
    z = np.arange(n, dtype=np.float32)[:, None, None]
    f = np.where(z >= zp, von_oben, von_unten)
    if tan and grenze is not None:
        b = np.moveaxis(np.asarray(grenze, np.float32), achse, 0)
        f = np.maximum(f, b)
        haut_ = np.abs(z - zp).astype(np.float32) * d * 1.5 + 0.5 * h     # nur die Schräge selbst darf weg, nie ein ganzer Steg
        c = f.copy()
        for i in range(1, n):                                   # über der Teilung nach oben
            ok = i - 1 >= zp
            c[i] = np.where(ok, np.maximum(f[i], c[i - 1] + d), f[i])
        e = f.copy()
        for i in range(n - 2, -1, -1):
            ok = i + 1 <= zp
            e[i] = np.where(ok, np.maximum(f[i], e[i + 1] + d), f[i])
        c = np.where(z >= zp, c, e)
        f = np.where((f > -haut_) & (b > -haut_ - 1.5 * h), np.minimum(c, np.maximum(f, 0.5 * h)), f)
    return np.moveaxis(f, 0, achse)


def _abstand2(f, h, bis):
    """Genauer Abstand zur Nulllinie in der Ebene, innen negativ, bis auf bis mm. Der Umweg über das Raumgitter läge auf 7 mm schon ein
    halbes Millimeter daneben, und die Taschen schrumpften mit jedem Durchgang."""
    from scipy.spatial import cKDTree
    from skimage.measure import find_contours
    aus = np.where(f < 0, -bis, bis).astype(np.float32)
    linien = find_contours(np.asarray(f, float), 0.0)
    if not linien:
        return aus
    P = np.concatenate(linien)
    vor, nach = np.concatenate([np.vstack([c[-2] if (c[0] == c[-1]).all() else c[0], c[:-1]]) for c in linien]), np.concatenate([np.vstack([c[1:], c[1] if (c[0] == c[-1]).all() else c[-1]]) for c in linien])
    nah = np.argwhere(ndimage.binary_dilation(f < 0, iterations=int(bis / h) + 1) & ndimage.binary_dilation(f >= 0, iterations=int(bis / h) + 1))
    d, k = cKDTree(P).query(nah, distance_upper_bound=bis / h, workers=-1)
    da = np.isfinite(d)
    nah, d, k = nah[da], d[da], k[da]
    for ende in (vor, nach):                                    # der nächste Punkt liegt meist zwischen zwei Eckpunkten der Linie
        e = ende[k] - P[k]
        t = np.clip(((nah - P[k]) * e).sum(1) / np.maximum((e * e).sum(1), 1e-12), 0, 1)
        d = np.minimum(d, np.linalg.norm(nah - P[k] - t[:, None] * e, axis=1))
    i = tuple(nah.T)
    aus[i] = np.where(f[i] < 0, -d, d) * h
    return aus


def taschenform(g, h, achse, lage, hoehe, r):
    """Form, wie sie ein Schaftfräser hinterlässt: In jeder Höhenstufe stehen die Wände senkrecht, die Böden liegen eben auf den Stufengrenzen,
    und in keine Innenecke der Draufsicht passt ein kleinerer Radius als r. Engere Taschen und Löcher bleiben voll.
    lage: Stufe je Schicht, hoehe: Grenzen dazwischen in Schichten."""
    a = np.moveaxis(np.asarray(_saeulen(g, achse), np.float32), achse, 0)
    ebenen = []
    for s in range(int(lage.max()) + 1):
        t = a[lage == s]
        if not len(t):
            ebenen.append(ebenen[-1] if ebenen else np.full(a.shape[1:], 1e3, np.float32))
            continue
        # Voll wird die Stufe ab halber Füllung, gerechnet mit angeschnittenen Schichten: sonst wächst ein Boden schon bei einem Hauch Auftrag
        # um eine ganze Stufe und kommt nie mehr herunter
        f = (0.5 - np.clip(0.5 - t / h, 0, 1).mean(0)) * h * len(t)
        m = np.median(t[1:-1] if len(t) > 2 else t, 0)          # in den Schichten am Boden steht dessen Abstand, nicht der zur Wand
        f = np.where((m < 0) == (f < 0), m, f)
        f = _abstand2(f, h, r + 3 * h)
        zu = f - _abstand2(_abstand2(f - r, h, r + 3 * h) + r, h, r + 3 * h)     # nur echte Ecken füllen: Auf dem Gitter hebt das Schließen jeden Bogen ein paar Hundertstel an
        ebenen.append(f - zu * np.clip((zu / h - 0.25) / 0.25, 0, 1))
    e = np.array(ebenen)                                        # das Ausrunden darf zwischen zwei Stufen keine Lücke lassen
    e = np.minimum(e, np.maximum(np.minimum.accumulate(e, 0), np.minimum.accumulate(e[::-1], 0)[::-1]))
    f = e[lage].copy()
    for z in hoehe:                                             # ebener Boden genau auf der Grenze
        i = int(np.floor(z))
        if 0 <= i < len(f) - 1:
            sprung = (f[i] < 0) != (f[i + 1] < 0)
            for k, t in ((i, z - i), (i + 1, i + 1 - z)):
                t = max(float(t), 0.02) * h
                f[k][sprung] = np.where(f[k][sprung] < 0, -t, t)
    return np.moveaxis(f, 0, achse)


def _scheiben(r):
    """Versätze einer Kreisscheibe mit Radius r in Zellen."""
    n = int(r)
    return [(i, j) for i in range(-n, n + 1) for j in range(-n, n + 1) if i * i + j * j <= r * r]


def _enges_zu(y, k, achse, r):
    """Dichtefeld in jeder Schicht schließen: Lücken, in die keine Scheibe mit Radius r (Zellen) passt, bekommen die Dichte ihrer Ufer.
    k: Herkunft jedes Werts für die Ableitung, wandert mit."""
    y, k = np.moveaxis(y, achse, 0), np.moveaxis(k, achse, 0)

    def lauf(y, k, besser):
        a, b = y.copy(), k.copy()
        for i, j in _scheiben(r):
            if (i, j) == (0, 0) or abs(i) >= y.shape[1] or abs(j) >= y.shape[2]:
                continue
            hin = (slice(None), slice(max(0, i), y.shape[1] + min(0, i)), slice(max(0, j), y.shape[2] + min(0, j)))
            her = (slice(None), slice(max(0, -i), y.shape[1] + min(0, -i)), slice(max(0, -j), y.shape[2] + min(0, -j)))
            w = besser(y[her], a[hin])
            a[hin][w], b[hin][w] = y[her][w], k[her][w]
        return a, b
    y, k = lauf(*lauf(y, k, np.greater), np.less)
    return np.moveaxis(y, 0, achse), np.moveaxis(k, 0, achse)


def sandballen(g, h, achse, zp, weite, tief=None):
    """Taschen und Fenster schließen, in denen kein Formstoff stehen bleibt. In jeder Schicht muss eine Scheibe mit Durchmesser weite Platz
    haben, und mit tief = (oben, unten) auch eine, die höchstens so viel mal schmaler ist, als die Tasche von ihrem Rand aus tief ist. Ecken
    bis zum rechten Winkel bleiben, wie sie sind."""
    a = np.moveaxis(np.asarray(g, np.float32), achse, 0)
    n, z = a.shape[0], np.arange(a.shape[0], dtype=np.float32)[:, None, None]
    polster = int(np.ceil(2 * weite / h)) + 2
    a = np.pad(a, ((0, 0), (polster,) * 2, (polster,) * 2), constant_values=4 * h)      # um das Teil herum steht der Formstoff frei
    zp = np.pad(np.asarray(zp, np.float32), polster, mode="edge")
    oben = z >= zp
    voll = a < 0
    luft = _ebenenweit(~voll, h, a) + 0.35 * h                    # Abstand zum Material in derselben Schicht; die Mitte der Lücke liegt meist neben dem Gitterpunkt
    hoehe = np.zeros(a.shape, np.float32)
    if tief:
        hat = voll.any(0)
        spitze, sohle = np.where(hat, n - 1.0 - voll[::-1].argmax(0), -np.inf), np.where(hat, voll.argmax(0), np.inf)
    zahl = [weite / 2]
    if tief:
        ganz = float(np.ptp(np.nonzero(voll.any((1, 2)))[0])) * h if voll.any() else 0.0
        while 2 * zahl[-1] * min(tief) < ganz:
            zahl.append(1.4 * zahl[-1])
    fern = np.full(a.shape, np.inf, np.float32)                 # Abstand zum nächsten Platz, an dem der Formstoff hält, in Radien gemessen
    for r in zahl:
        mitte = luft >= r
        if tief:                                                # wie hoch das Material rings um die Scheibe über dieser Schicht steht
            q = int(np.ceil(1.45 * r / h))
            auf_, ab_ = (_kreismax(np.where(np.isfinite(s), s, -9 * n), q) for s in (spitze, -sohle))
            hoehe = np.where(oben, auf_ - np.maximum(z, zp), ab_ + np.minimum(z, zp)) * h
            mitte &= hoehe <= 2 * r * np.where(oben, tief[0], tief[1])
            if r < zahl[-1]:                                    # ohne Ufer in der Nähe entscheidet die nächstgrößere Scheibe
                mitte &= hoehe > -n * h / 2
        fern = np.minimum(fern, np.maximum(0, _ebenenweit(~mitte, h) - r) / r)
    neu = np.minimum(a, (0.42 - fern) * weite / 2 + 0.75 * h)
    neu = np.where(voll, a, neu)[:, polster:-polster, polster:-polster]
    return np.moveaxis(neu, 0, achse)


def _kreismax(f, q):
    """Größter Wert im Umkreis von q Zellen, zeilenweise zusammengesetzt."""
    aus = np.full(f.shape, -np.inf)
    for j in range(-min(q, len(f) - 1), min(q, len(f) - 1) + 1):
        z = ndimage.maximum_filter1d(f[max(0, j):len(f) + min(0, j)], 2 * int(np.sqrt(q * q - j * j)) + 1, axis=1, mode="nearest")
        ziel = aus[max(0, -j):len(f) + min(0, -j)]
        np.maximum(ziel, z, out=ziel)
    return aus


def _ebenenweit(frei, h, feld=None):
    """Abstand jeder freien Zelle zur nächsten nicht freien in derselben Schicht, mm. Schichten ohne eine solche liegen unendlich weit weg.
    feld: Abstandsfeld dazu, dann zählt die Fläche selbst und nicht die Mitte der Randzelle."""
    from concurrent.futures import ThreadPoolExecutor

    def eine(f, w):
        if f.all():
            return np.full(f.shape, 1e6, np.float32)
        if w is None:
            return ndimage.distance_transform_edt(f).astype(np.float32) * np.float32(h)
        d, k = ndimage.distance_transform_edt(f, return_indices=True)
        return np.where(f, d * h + np.clip(w[tuple(k)], -h, 0), 0).astype(np.float32)
    with ThreadPoolExecutor(4) as p:
        return np.stack(list(p.map(eine, frei, [None] * len(frei) if feld is None else feld)))


def kehlen(g, h, achse, r, mal=6):
    """Innenecken in der Draufsicht ausrunden, bis kein Radius mehr unter r liegt. Beim Auffüllen der Säulen treffen Umrisse aus
    verschiedenen Höhen scharf aufeinander; dort reißt der Guss, und dort sitzt die Spannungsspitze. Gemittelt wird in jeder Schicht
    gleich, darum bleiben Schrägen erhalten und es entsteht kein neuer Hinterschnitt."""
    s = 1.2 * h
    weite = [0.0 if k == achse else s / h for k in range(3)]
    g = np.asarray(g, np.float32)
    for _ in range(mal):
        g = np.minimum(g, nd.gaussian_filter(g, weite) + np.asarray(s * s / (2 * r), np.float32))
    return g


def _bohrungen(auf, form, o, h, wahl=None):
    X, f = nd.Gitter(o, h, form), np.full(form, 1e3, np.float32)
    for a in auf.anschluesse if wahl is None else wahl:
        f = np.minimum(f, a.prisma(X, 0, L=a.L + 20))
    return f


def kleinste_wand(g, h, bis):
    """Dicke des dünnsten Steges oder der dünnsten Wand, gesucht nur unterhalb von bis. Rückgabe (Dicke, Gitterplatz). Zugespitzte Ränder zählen nicht."""
    from . import haut
    fest = g < -0.6 * h
    for d in np.linspace(0.3, 1.0, 8) * bis:
        if d < 2.5 * h:                                         # feiner löst das Gitter eine Wand nicht auf
            continue
        offen = haut.oeffnen(g, h, d / 2)
        mitte = fest & (offen > min(0.8, 0.3 * d)) & (g <= nd.minimum_filter(g, 3) + 0.25 * h)
        if mitte.sum() > 6:
            i = np.argwhere(mitte)                              # die Mitte der Wand liegt meist zwischen den Gitterpunkten, aus den Nachbarn folgt, wo
            vor, nach = (np.stack([g[tuple(np.clip(i + v * e, 0, np.array(g.shape) - 1).T)] for e in np.eye(3, dtype=int)], 1) for v in (1, -1))
            t = 2 * (np.linalg.norm(np.clip(0.5 * (vor - nach), -0.5 * h, 0.5 * h), axis=1) - g[mitte])
            if (t < d).sum() > 6:
                return float(np.sort(t)[6]), i[t.argmin()]
    return float("inf"), None


def stabanteil(g, h, wand):
    """1 in Stäben, 0 in Wänden. Ein Stab hat eine Mittellinie, eine Wand eine Mittelfläche: Gezählt wird, wie viel Mitte im Umkreis liegt.
    Das hängt nicht an der Dicke, und auch ein Knoten, in dem mehrere Stäbe zusammenlaufen, bleibt ein Knoten aus Stäben."""
    from scipy.signal import fftconvolve
    from .kern import nd
    R = 2.5 * wand
    x = np.arange(-int(R / h), int(R / h) + 1) * h
    k = (x[:, None, None]**2 + x[None, :, None]**2 + x[None, None, :]**2 <= R * R).astype(np.float32)
    mitte = (g < -0.35 * h) & (g <= nd.minimum_filter(g, 3) + 0.35 * h)      # mit Spiel, sonst reißt die Mitte in schräg zulaufenden Wänden auf
    flaeche = fftconvolve(mitte.astype(np.float32), k, mode="same") * h * h / (np.pi * R * R)
    # Am Rand einer Wand fehlt die halbe Umgebung. Zählte er deshalb als Stab, bekäme die Kante mit jedem Aufruf neue Knubbel.
    # Darum gilt für ein Glied überall, was in seiner Mitte gilt
    flaeche = ndimage.maximum_filter(np.where(mitte, flaeche, 0).astype(np.float32), 2 * int(np.ceil(1.5 * wand / h)) + 1)
    return np.clip((0.42 - flaeche) / 0.1, 0, 1).astype(np.float32)


def tiefe(g, h):
    """Abstand zur Oberfläche im Inneren. Genauer als kern.abstand, das in Kugelmitten bis zu 10 % zu wenig zeigt."""
    d, k = ndimage.distance_transform_edt(g < 0, return_indices=True)
    return np.where(g < 0, d * h - np.clip(g[tuple(k)], 0, h), -1.0)


def waermeknoten(g, h, ab):
    """Stellen, die beim Erstarren zuletzt fest werden: Mitten der größten einbeschriebenen Kugeln (Heuverssche Kreise räumlich).
    Je Knoten Radius r, Platz i und hals = engste Kugel auf dem Weg zum nächsten dickeren Knoten (None beim dicksten)."""
    d = tiefe(g, h)
    dmax = float(d.max())
    if dmax < ab:
        ab = 0.6 * dmax
    spitzen = []                                                # [Platz, r, hals oder None]
    for t in np.geomspace(0.985 * dmax, max(0.5 * ab, h), 34):
        l, n = ndimage.label(d > t, np.ones((3, 3, 3)))
        if not n:
            continue
        drin = {}
        for s in spitzen:
            if s[2] is None:
                drin.setdefault(l[s[0]], []).append(s)
        for k in drin.values():                                 # zwei Knoten verbinden sich: der kleinere hat ab hier seinen Hals
            k.sort(key=lambda s: -s[1])
            for s in k[1:]:
                s[2] = t
        neu = [k for k in range(1, n + 1) if k not in drin]
        if neu and t >= ab:
            i = np.flatnonzero(l)                               # nur die Zellen im Inneren, das ganze Gitter zu sortieren dauert zehnmal so lang
            for (p,) in ndimage.maximum_position(d.flat[i], l.flat[i], neu):
                p = tuple(int(q) for q in np.unravel_index(i[p], d.shape))
                spitzen.append([p, float(d[p]), None])
    if not spitzen:
        return []
    gross = max(spitzen, key=lambda s: s[1])
    aus = [s for s in spitzen if s is gross or s[2] is not None and s[2] < HALS * s[1]]
    return [dict(i=s[0], r=s[1], hals=None if s is gross else s[2]) for s in sorted(aus, key=lambda s: -s[1])][:12]


def vorgegossen(verfahren, gruppe, D, weite, L, oeffnung=0.0):
    """Kommt eine Bohrung schon aus der Form? D: fertiger Durchmesser, weite: was nach Abzug der Zugabe davon offen ist, L: Länge, mm."""
    if verfahren == "schmieden":
        return False
    if verfahren == "feinguss":
        return weite >= FEIN_AB and L <= weite * (5 if gruppe in ("alguss", "al", "cu") else 4)
    return D >= (oeffnung or KERN_AB) and weite >= 6            # dünnere Sandkerne brechen (Annahme)


def dickensprung(g, h, ab, d=None):
    """Benachbarte Querschnitte höchstens 1 : 2, sonst flacht der dicke mit 1 : 4 ab [B]. g: gegossene Form, ab: dünnere Stellen gelten nie als dick, d: tiefe(g, h).
    Gemessen wird auf den Mittellinien. Rückgabe: (Gitterplätze, halbe Dicke, halbe Dicke, die dort wenigstens stehen muss)."""
    from scipy.sparse import coo_matrix
    from scipy.sparse.csgraph import dijkstra
    from scipy.spatial import cKDTree
    from skimage.morphology import skeletonize
    from .kern import nd
    leer = np.zeros((0, 3), int), np.zeros(0), np.zeros(0)
    d = nd.maximum_filter((tiefe(g, h) if d is None else d).astype(np.float32), 3)       # die Mitte liegt oft zwischen zwei Zellen
    P = np.argwhere(skeletonize(g < 0) > 0)
    if len(P) < 2:
        return leer
    r, baum = d[tuple(P.T)].astype(float), cKDTree(P)
    k = baum.query_pairs(1.75, output_type="ndarray")
    w = np.linalg.norm(P[k[:, 0]] - P[k[:, 1]], axis=1) * h
    N = coo_matrix((np.r_[w, w], (np.r_[k[:, 0], k[:, 1]], np.r_[k[:, 1], k[:, 0]])), (len(P), len(P))).tocsr()
    soll = np.zeros(len(P))
    if r.max() > ab:
        for q in np.geomspace(ab, r.max(), 1 + int(np.ceil(np.log(r.max() / ab) / 0.06))):
            s = dijkstra(N, indices=np.nonzero(r >= q - 1e-9)[0], min_only=True, limit=9 * q)
            soll = np.maximum(soll, np.where(np.isfinite(s), np.minimum(q / 2, 9 / 8 * q - s / 8), 0))
    # Was in der Kugel einer dickeren Stelle liegt, gehört noch zu ihr: der Ansatz eines Stabs, die Enden der Mittellinie in einem Klotz
    dick = np.nonzero(r > ab)[0]
    if len(dick):
        nah = cKDTree(P[dick] * h).query(P * h, k=min(24, len(dick)))
        a, i = (np.reshape(q, (len(P), -1)) for q in nah)
        soll[(a < r[dick][i] - 0.5 * h).any(1) & (r < 0.95 * np.where(a < r[dick][i] - 0.5 * h, r[dick][i], 0).max(1))] = 0
    return P, r, np.maximum(soll, 0)


def abflachen(g, roh, h, ab, spiel=1.06):
    """g an den Stellen dicker machen, an denen roh (dieselbe Form im Gusszustand) einen Dickensprung hat. Der Auftrag läuft weich aus."""
    from scipy.spatial import cKDTree
    innen = roh < 0
    if not innen.any():
        return g
    sl = tuple(slice(max(int(q.min()) - 8, 0), int(q.max()) + 9) for q in (np.nonzero(innen.any(tuple({0, 1, 2} - {i})))[0] for i in range(3)))
    if any(q.stop - q.start < n for q, n in zip(sl, g.shape)):  # leere Ränder kosten nur Zeit
        aus = np.array(g)
        aus[sl] = abflachen(g[sl], roh[sl], h, ab, spiel)
        return aus
    innen = tiefe(roh, h)
    P, r, soll = dickensprung(roh, h, ab, innen)
    zu = r < spiel * soll
    if not zu.any():
        return g
    achse = P[zu].astype(float)
    # Die Mitte des Glieds liegt zwischen den Gitterpunkten, aus den Nachbarn folgt, wo
    form = np.array(g.shape) - 1
    for i, e in enumerate(np.eye(3, dtype=int)):
        vor, nach = (innen[tuple(np.clip(P[zu] + v * e, 0, form).T)] for v in (1, -1))
        achse[:, i] += np.clip(0.5 * (vor - nach) / h, -0.5, 0.5)
    ziel = spiel * soll[zu]
    band = np.argwhere(ndimage.binary_dilation(_marke(P[zu], g.shape), iterations=int(np.ceil((ziel.max() + 3) / h))))
    a, i = cKDTree(achse * h).query(band * h, k=min(6, len(achse)), distance_upper_bound=float(ziel.max()) + 4, workers=-1)
    a, i = a.reshape(len(band), -1), i.reshape(len(band), -1)
    v = np.where(np.isfinite(a), a - np.r_[ziel, 0][i], 99).min(1).astype(np.float32)
    alt, neu = g[tuple(band.T)], g.copy()
    w = np.clip(0.5 + 0.5 * (alt - v) / 2.0, 0, 1)
    neu[tuple(band.T)] = np.where(v < 3, np.minimum(alt, v) - 2.0 * w * (1 - w) * 0.5, alt)
    return neu.astype(np.float32)


def _marke(P, form):
    m = np.zeros(form, bool)
    m[tuple(P.T)] = True
    return m


def eingeschlossen(g, h, r):
    """(Anzahl der Zellen, Platz) von Hohlräumen, die nach außen nur Öffnungen unter 2 r haben."""
    leer = np.pad(g, 1, constant_values=1e3)
    gross = leer > r
    l = ndimage.label(gross)[0]
    aussen = kern.abstand(np.where(l == l[0, 0, 0], -0.5 * h, 0.5 * h).astype(np.float32), h) < r + 1.5 * h
    zu = ndimage.binary_opening((leer > 0.5 * h) & ~aussen & (kern.abstand(np.where(gross & (l != l[0, 0, 0]), -0.5 * h, 0.5 * h).astype(np.float32), h) < r + h))
    return float(zu.sum()), np.argwhere(zu).mean(0) - 1 if zu.any() else None


def _steil(auf, netz, achse, winkel, naht, o, h):
    """Flächenanteil, der steiler steht als die Formschräge. Bohrungswände zählen nicht, ebenso je 1,5 mm links und rechts der Teilungsnaht:
    dort geht jede runde Kante durch die Senkrechte. naht: Höhe der Teilung je Säule."""
    n, F, M = netz.face_normals, netz.area_faces, netz.triangles_center
    ok = np.ones(len(F), bool)
    for a in auf.anschluesse:
        r, z = a.radial(M)
        ok &= ~((np.abs(r - a.R) < 0.2 + 0.02 * a.R) & (np.abs(z) < a.L / 2 + 0.5))
    quer = [i for i in range(3) if i != achse]
    ij = np.clip(np.rint((M[:, quer] - np.asarray(o)[quer]) / h).astype(int), 0, np.array(naht.shape) - 1)
    ok &= np.abs(M[:, achse] - naht[tuple(ij.T)]) > 1.5 / auf.m
    steil = np.abs(n[:, achse]) < np.sin(np.radians(max(winkel - 0.7, 0.1)))
    return float(F[ok & steil].sum() / max(F[ok].sum(), 1e-9))


def baulage(netz, ueberhang, m=1.0):
    """Beste Druckrichtung aus 26: wenig Fläche, die flacher als ueberhang Grad zur Platte hängt, bei Gleichstand die niedrigere."""
    n, F, V, M = netz.face_normals, netz.area_faces, netz.vertices, netz.triangles_center
    beste = None
    for d in RUNDUM:
        z = d / np.linalg.norm(d)
        hoch = V @ z
        lo, hoehe = hoch.min(), float(np.ptp(hoch))
        haengt = (n @ z < -np.cos(np.radians(ueberhang or 45.0))) & (M @ z > lo + 0.01 * hoehe + 0.3)
        fl = float(F[haengt].sum()) if ueberhang else 0.0
        wert = fl / F.sum() + 0.15 * hoehe / float(np.ptp(V, axis=0).max())
        if beste is None or wert < beste[0] - 1e-9:
            beste = wert, z, fl, hoehe
    return dict(richtung=beste[1].tolist(), flaeche=beste[2] * m * m, anteil=beste[2] / float(F.sum()), hoehe=beste[3] * m)


def taschen(g, h, achse):
    """Schlankste Tasche: größtes Verhältnis Tiefe / Breite einer von oben oder unten offenen Vertiefung, und wo sie sitzt."""
    a = np.moveaxis(g < 0, achse, 0)
    schlimm, wo = 0.0, None
    for unten in (False, True):
        b = a[::-1] if unten else a
        n, hat = b.shape[0], b.any(0)
        if not hat.any():
            continue
        oben = n - 1 - b[::-1].argmax(0)
        k = np.nonzero(b.any((1, 2)))[0]
        for i in range(k[-1] - 1, k[0], -max(1, int(1.5 / h))):
            zu = hat & (oben >= i)                              # in dieser Höhe steht Material
            frei = ~zu
            r = ndimage.distance_transform_edt(np.pad(frei, 1, constant_values=True))[1:-1, 1:-1] * h - 0.5 * h
            rand = ndimage.label(np.pad(frei, 1, constant_values=True))[0]
            innen = (rand != rand[0, 0])[1:-1, 1:-1] & frei     # ringsum geschlossen, sonst fährt der Fräser von der Seite hinein
            if not innen.any():
                continue
            l, z = ndimage.label(innen)
            for j, (br, p) in enumerate(zip(ndimage.maximum(r, l, range(1, z + 1)), ndimage.maximum_position(r, l, range(1, z + 1))), 1):
                ring = ndimage.binary_dilation(l == j, iterations=max(2, int(4 / h))) & hat
                tiefe = (np.quantile(oben[ring], 0.8) - i + 1) * h if ring.any() else 0
                if br > h and tiefe / (2 * br) > schlimm:
                    q = [p[0], p[1]]
                    q.insert(achse, n - 1 - i if unten else i)
                    schlimm, wo = float(tiefe / (2 * br)), q
    return schlimm, wo


def zugachse(auf, x):
    """Gitterachse, längs der die Lastwege x am wenigsten Füllmaterial brauchen. Rückgabe (Achse, Kosten je Achse)."""
    ziel = np.sort(x[auf.innen])[::-1]
    t = ziel[int(0.6 * np.searchsorted(np.cumsum(ziel), 0.999 * ziel.sum()))]
    form = np.where(auf.innen & (x >= max(t, 0.15)), 1.0, 0).astype(np.float32)
    kosten = []
    for q in range(3):
        r = [np.eye(3, dtype=int)[q] * s for s in (1, -1)]
        zu = _blockiert(form, r)[0]
        gesperrt = _blockiert(auf.innen.astype(np.float32), r)[0].sum() / auf.innen.sum() - 1    # Hinterschnitt im Bauraum selbst ist nicht zu heilen
        kosten.append(float(zu.sum() / form.sum() - 1 + 3 * gesperrt))
    return int(np.argmin(kosten)), kosten


def leer():
    """Verfahren „ohne Vorgabe“ für Aufgaben, die aus dem Code heraus gebaut werden."""
    return SimpleNamespace(frei=True, zwang=None, achse=None, rz=None, name="frei", dicke=lambda r: r, kehle=lambda r: r, formen=lambda g, *a, **k: g,
                           teilung=lambda *a: None, dichte=lambda x, fest, *a: (x, lambda d: d), pruefe=lambda *a, **k: None)
