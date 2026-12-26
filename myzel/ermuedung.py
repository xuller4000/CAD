# Urheber: Tristan Glas, © 2026
"""Ermüdung: örtlicher Nachweis nach dem Ablauf der FKM-Richtlinie (nichtgeschweißt, Normalspannungen, konstante Amplitude je Lastfall).

Jeder Lastfall trägt sein Lastverhältnis R = Unterlast / Oberlast (1 = ruhend, 0 = schwellend, -1 = wechselnd) und seine Schwingspielzahl.
Eingegeben wird immer die Oberlast. Aus den Hauptspannungen wird je Knoten eine Auslastung a gerechnet, a <= 1 hält.

Beiwerte nach FKM-Richtlinie "Rechnerischer Festigkeitsnachweis für Maschinenbauteile", entnommen aus:
  winLIFE, FKM QUICKCHECK, stz-verkehr.de; Kaur, Bachelorarbeit TH Ingolstadt 2021, opus4.kobv.de/opus4-haw; Fürst, Diss. TU Berlin, depositonce 10214.
Stützwirkung im Kerbgrund nach Stieler aus dem Spannungsgefälle, Beiwerte aus Schlecht, Maschinenelemente 1, Abb. 3.108.
Weggelassen und damit auf der sicheren Seite: Randschichtverfestigung, Kerbwirkungszahl im Rauheitsfaktor."""
import ctypes as ct

import numpy as np

from .kern import feld, lib, mises, zeiger

# fw: Wechselfestigkeit / Rm, ar und rn: Rauheitsfaktor, am und bm: Mittelspannungsempfindlichkeit, q: Anteil der Normalspannungshypothese,
# guss: Teilsicherheit für Gussfehler nötig, typ 2: kein waagerechter Ast (Aluminium, nichtrostender Stahl)
# sw: Wechselfestigkeit direkt als Amplitude in MPa bei nd Schwingspielen, Oberfläche schon enthalten (Werkstoffe außerhalb der Richtlinie),
#     mit rm: gilt für diese Zugfestigkeit, weichere Sorten bekommen anteilig weniger
# weder fw noch sw: ohne eigene Wechselfestigkeit kein Nachweis, die übrigen Beiwerte sind vorsichtig angenommen
GRUPPEN = {
    "stahl": dict(titel="Stahl", fw=0.45, ar=0.22, rn=400, am=0.35, bm=-0.1, q=0.0, guss=False, typ=1),
    "rostfrei": dict(titel="Nichtrostender Stahl", fw=0.40, ar=0.22, rn=400, am=0.35, bm=-0.1, q=0.0, guss=False, typ=2),
    "stahlguss": dict(titel="Stahlguss", fw=0.34, ar=0.20, rn=400, am=0.35, bm=0.05, q=0.0, guss=True, typ=1),
    "gjs": dict(titel="Sphäroguss", fw=0.34, ar=0.16, rn=400, am=0.35, bm=0.08, q=0.264, guss=True, typ=1),
    "gjm": dict(titel="Temperguss", fw=0.30, ar=0.12, rn=350, am=0.35, bm=0.13, q=0.544, guss=True, typ=1),
    "gjl": dict(titel="Grauguss", fw=0.34, ar=0.06, rn=100, am=0.0, bm=0.5, q=1.0, guss=True, typ=1),
    "al": dict(titel="Aluminium-Knetlegierung", fw=0.30, ar=0.22, rn=133, am=1.0, bm=-0.04, q=0.0, guss=False, typ=2),
    "alguss": dict(titel="Aluminiumguss", fw=0.30, ar=0.20, rn=133, am=1.0, bm=0.2, q=0.544, guss=True, typ=2),
    # Gedruckt, Oberfläche wie gedruckt: Afroz u. a. 2022, Fatigue behaviour of L-PBF Ti-6Al-4V, Al-Si-Mg and stainless steels, d-nb.info/1266393056/34
    # AlSi10Mg: 50 MPa bei R = -1 (Mower und Long 2016), Ti-6Al-4V: 200 MPa bei R = -1 (Kasperovich 2015, Greitemeier 2016), M aus 575 / 680 MPa bei R = -1 / 0,1
    "alsi_druck": dict(titel="AlSi10Mg, gedruckt", sw=50.0, nd=1e7, am=1.0, bm=0.2, q=0.544, guss=True, typ=2),
    "titan": dict(titel="Titan", sw=200.0, rm=895.0, nd=1e7, am=0.0, bm=0.7, q=0.0, guss=True, typ=2),
    # PA12 lasergesintert: Umlaufbiegung etwa 15 MPa (Rapid Prototyping Journal, RPJ-07-2012-0064). M ist eine Annahme.
    "pa12": dict(titel="PA12, lasergesintert", sw=15.0, nd=1e6, am=0.0, bm=0.5, q=0.0, guss=False, typ=2),
    "metalldruck": dict(titel="Stahl und Nickel, gedruckt", ar=0.22, rn=133, am=0.0, bm=0.5, q=0.0, guss=True, typ=2),
    "mg": dict(titel="Magnesium", ar=0.22, rn=133, am=0.0, bm=0.5, q=0.544, guss=True, typ=2),
    "cu": dict(titel="Kupferlegierung", ar=0.22, rn=133, am=0.0, bm=0.5, q=0.0, guss=True, typ=2),
    "kunststoff": dict(titel="Kunststoff", ar=0.22, rn=133, am=0.0, bm=0.5, q=0.0, guss=False, typ=2),
    "sonst": dict(titel="Andere", ar=0.22, rn=133, am=0.0, bm=0.5, q=0.544, guss=True, typ=2),
}
OHNE = {k for k, g in GRUPPEN.items() if "sw" not in g and "fw" not in g}    # brauchen für schwingende Last eine eigene Wechselfestigkeit
AUSSERHALB = {"alsi_druck", "titan", "pa12"} | OHNE                    # nicht von der Richtlinie gedeckt, nur ein Schätzwert
FOLGEN = {"hoch": (1.5, 1.35), "mittel": (1.4, 1.25), "gering": (1.3, 1.2)}    # j_F ohne / mit regelmäßiger Inspektion
GUSS = {"nein": 1.4, "ja": 1.25, "hochwertig": 1.0}             # j_G: zerstörungsfrei geprüft?
STUETZ = {"stahl": (0.50, 2700), "rostfrei": (0.40, 2400), "stahlguss": (0.25, 2000), "gjs": (0.05, 3200), "gjm": (-0.05, 3200), "gjl": (-0.05, 3200),
          "al": (0.05, 850), "alguss": (-0.05, 3200)}           # a_G, b_G der Stützzahl; andere Gruppen bekommen keine
RZ = 200.0                                                      # Guss-, Walz- und Schmiedehaut in µm


def normalgestalt(s, kz, kd, q):
    """q * Normalspannungs- + (1 - q) * Gestaltänderungsenergiehypothese je Zeile von s (..., 6). Zug zählt mal kz, Druck mal kd."""
    art = np.float32 if s.dtype == np.float32 else np.float64
    s, a = feld(s, art), np.empty(s.shape[:-1], art)
    (lib.mz_nutzung_f if art == np.float32 else lib.mz_nutzung)(a.size, zeiger(s), kz, kd, q, zeiger(a))
    return a


class Rand:
    """Freie Oberfläche eines Tetraedernetzes und das Spannungsgefälle senkrecht dazu, je Knoten."""

    def __init__(self, X, T):
        X, T = np.asarray(X, float), np.asarray(T)
        E = T[:, :4]
        F = E[:, [[0, 1, 2], [0, 1, 3], [0, 2, 3], [1, 2, 3]]].reshape(-1, 3)
        S = np.sort(F, 1).astype(np.int64)
        _, i, n = np.unique((S[:, 0] * len(X) + S[:, 1]) * len(X) + S[:, 2], return_index=True, return_counts=True)
        i = i[n == 1]
        a, b, c = (X[F[i, k]] for k in range(3))
        nor = np.cross(b - a, c - a)
        nor *= np.sign(np.einsum("ij,ij->i", X[E[i // 4]].mean(1) - a, nor))[:, None]     # nach innen
        N = np.stack([np.bincount(F[i].ravel(), np.repeat(nor[:, k], 3), len(X)) for k in range(3)], 1)
        self.am = np.nonzero(np.linalg.norm(N, axis=1) > 0)[0]   # Eckknoten an der Oberfläche
        self.nor = N[self.am] / np.linalg.norm(N[self.am], axis=1)[:, None]
        oben = np.zeros(len(X), bool)
        oben[self.am] = True
        self.E = E[oben[E].any(1)]
        J = X[self.E[:, 1:]] - X[self.E[:, :1]]
        V = np.linalg.det(J)
        gut = np.abs(V) > 1e-9 * np.abs(V).max()
        self.E, self.J, self.V = self.E[gut], np.linalg.inv(J[gut]), np.abs(V[gut])
        self.n = len(X)
        self.mitten = np.zeros((0, 3), int)                     # Mittelknoten der Oberfläche mit ihren beiden Ecken
        if T.shape[1] == 10:
            m = np.concatenate([np.repeat(T[i // 4], 3, 0)[np.arange(3 * len(i)), np.array([[4, 5, 6], [4, 8, 7], [6, 9, 7], [5, 9, 8]])[i % 4].ravel()]])
            self.mitten = np.unique(np.c_[m, F[i][:, [[0, 1], [1, 2], [0, 2]]].reshape(-1, 2)], axis=0)

    def gefaelle(self, a):
        """Bezogenes Spannungsgefälle G = -(da/dn) / a in 1/mm, gemittelt über die Elemente am Knoten. Das ist eine Sehne über die Elementtiefe und
        damit kleiner als das wahre Gefälle an der Oberfläche. Im Inneren 0."""
        a = np.asarray(a, float)
        g = np.einsum("eij,ej->ei", self.J, a[self.E[:, 1:]] - a[self.E[:, :1]]) * self.V[:, None]
        w = np.bincount(self.E.ravel(), np.repeat(self.V, 4), self.n)[self.am]
        m = np.stack([np.bincount(self.E.ravel(), np.repeat(g[:, k], 4), self.n)[self.am] for k in range(3)], 1) / np.maximum(w, 1e-300)[:, None]
        G = np.zeros(self.n)
        G[self.am] = np.maximum(0, -np.einsum("ij,ij->i", m, self.nor)) / np.maximum(a[self.am], 1e-9)
        if len(self.mitten):
            G[self.mitten[:, 0]] = G[self.mitten[:, 1:]].min(1)
        return G


class Ermuedung:
    """Rechenwerte eines Werkstoffs. d: Block "ermuedung" der Aufgabe (folgen, inspektion, geprueft, rz), rz: Rauheit des Fertigungsverfahrens.
    statik: gilt der FKM-Nachweis, kommen Lastfaktor, Größe und Walzrichtung von dort."""

    def __init__(self, w, d=None, rz=None, statik=None, m=1.0):
        d = d or {}
        g = GRUPPEN[w["gruppe"]]
        self.gruppe, self.zul, self.rp = w["gruppe"], float(w["sigma_zul"]), float(w.get("Rp") or np.inf)
        self.rz = float(d.get("rz") or rz or RZ)
        self.q, self.k, self.nd = g["q"], 5.0, g.get("nd", 1e6)
        rm = float(w.get("Rm") or 0)
        eigen = float(d.get("sigma_w") or w.get("sigma_w") or 0)     # eigener Kennwert am polierten Stab
        self.eigen = eigen > 0
        if "sw" in g and not eigen:
            self.sw, self.kr = g["sw"] * (min(1.0, rm / g["rm"]) if "rm" in g and rm else 1.0), 1.0
        else:
            self.sw = eigen or g.get("fw", 0) * rm
            ar, rn = g.get("ar", 0.22), g.get("rn", 400)
            self.kr = min(1.0, 1 - ar * np.log10(max(self.rz, 1.0)) * np.log10(max(2 * rm / rn, 1.0)))
        if not self.sw > 0:
            raise ValueError("Für den Ermüdungsnachweis fehlt die " + ("Wechselfestigkeit" if self.gruppe in OHNE else "Zugfestigkeit Rm") + " des Werkstoffs.")
        self.M = float(np.clip(g["am"] * 1e-3 * rm + g["bm"], 0, 0.95))
        self.typ, self.rm, self.statik, self.m = g["typ"], rm, statik, m     # m: Rechengröße -> echte Maße
        self.j = FOLGEN[d.get("folgen", "hoch")][bool(d.get("inspektion"))] * (GUSS[d.get("geprueft", "nein")] if g["guss"] else 1.0)

    @property
    def groesse(self):
        return self.statik.K_dm * self.statik.K_A if self.statik and not self.eigen else 1.0

    def stuetzzahl(self, G):
        """n_sigma nach Stieler zum bezogenen Spannungsgefälle G in 1/mm (echte Maße). Über 1/mm wird nichts mehr gutgeschrieben."""
        if self.gruppe not in STUETZ or not self.rm:
            return np.ones_like(G)
        a, b = STUETZ[self.gruppe]
        G, e = np.clip(G, 0, 1), 10**-(a + self.rm / b)
        return 1 + np.where(G <= 0.1, G * 10**0.5, np.sqrt(G)) * e

    def lebensdauer(self, n):
        """K_BK: Verhältnis der ertragbaren Amplitude bei n Schwingspielen zu der bei N_D. None = dauerfest."""
        if self.typ == 2:                                       # flacher zweiter Ast bis 1e8, danach waagerecht
            ende = max(1e8, 10 * self.nd)
            if n is None or n > self.nd:
                return float((self.nd / min(n or ende, ende))**(1 / 15))
        return 1.0 if n is None or n >= self.nd else float((self.nd / max(n, 1e3))**(1 / self.k))

    def mittel(self, r, zug):
        """K_AK für eine Hauptspannung, deren Oberwert Zug (zug=True) oder Druck ist."""
        M = self.M
        if r >= 1:
            return np.inf
        v = (1 + r) / (1 - r) * (1 if zug else -1)              # Mittelspannung / Amplitude
        if not zug:                                             # Lastverhältnis der Spannung selbst ist 1 / r
            return 1 / (1 - M) if r >= 0 else 1 / (1 + M * v)
        if r <= 0:
            return 1 / (1 + M * v)
        if r < 0.5:
            return (3 + M) / ((1 + M) * (3 + M * v))
        return (3 + M) / (3 * (1 + M)**2)

    def beiwerte(self, last):
        """(Auslastung je MPa Zug, je MPa Druck) der größten Spannung im Lastspiel; None für ruhende Last."""
        r = float(last.get("R", 1.0))
        if r >= 1:
            return None
        amp, fest = (1 - r) / 2, self.sw * self.kr * self.groesse * self.lebensdauer(last.get("spiele"))
        j = self.j * (self.statik.jS if self.statik else 1.0)
        grenze = 0.75 * self.rp                                 # mehr Amplitude lässt die Fließgrenze nicht zu
        return tuple(amp * j / min(fest * self.mittel(r, zug), grenze) for zug in (True, False))

    def nutzung(self, last, s, rand=None):
        """Auslastung je Zeile von s (..., 6); None für ruhende Last. rand: Oberfläche des Netzes, dann mit Stützwirkung."""
        k = self.beiwerte(last)
        if k is None:
            return None
        a = normalgestalt(s, *k, self.q)
        if rand is not None and self.gruppe in STUETZ:
            G = rand.gefaelle(a) / self.m
            n = self.stuetzzahl(G)
            a = np.maximum((a / n).astype(a.dtype), self.deckel(last, s))
        return a

    def deckel(self, last, s):
        """Auslastung aus der größten Amplitude 0,75 Rp. Sie gilt am Kerbgrund ohne Stützwirkung."""
        j, amp = self.j * (self.statik.jS if self.statik else 1.0), (1 - float(last["R"])) / 2
        return normalgestalt(s, *(2 * (amp * j / (0.75 * self.rp),)), self.q)

    def beschreibung(self, last):
        """Alle Zwischenwerte eines Lastfalls für den Bericht."""
        k = self.beiwerte(last)
        if k is None:
            return None
        r, n = float(last["R"]), last.get("spiele")
        return dict(R=r, spiele=n, sigma_w=self.sw, K_R=float(self.kr), Rz=self.rz, M=self.M, K_AK=float(self.mittel(r, True)), K_BK=self.lebensdauer(n),
                    j=self.j, q=self.q, oberspannung=1 / k[0], geschaetzt=self.gruppe in AUSSERHALB, eigen=self.eigen)


lib.mz_nutzung.argtypes = lib.mz_nutzung_f.argtypes = [ct.c_int64, ct.c_void_p, ct.c_double, ct.c_double, ct.c_double, ct.c_void_p]


class Huelle:
    """Größte Vergleichsspannung über alle Lastfälle, bezogen auf die zulässige Spannung zul: von Mises, oder mit FKM-Nachweis Auslastungsgrad mal zul.
    Schwingende Fälle schädigen nacheinander dieselbe Stelle, ihre Auslastungen werden deshalb nach Miner summiert: a = (Summe a_i^k)^(1/k).
    netz = (X, T): Tetraedernetz, zu dem die Spannungen gehören. Dann zählt die Stützwirkung im Kerbgrund mit."""

    def __init__(self, auf, netz=None):
        self.e, self.f, self.vm, self.st, self.d, self.k = getattr(auf, "ermuedung", None), getattr(auf, "fkm", None), 0.0, 0.0, None, 5.0
        self.rand = Rand(*netz) if netz and self.e and self.e.gruppe in STUETZ else None

    @property
    def rechnet(self):
        """Weicht die Vergleichsspannung von der reinen von-Mises-Spannung ab?"""
        return bool(self.e or self.f)

    def dazu(self, last, s, vm=None):
        """Nimmt einen Lastfall auf und gibt seine eigene Vergleichsspannung zurück."""
        vm = mises(s) if vm is None else vm
        self.vm = np.maximum(self.vm, vm)
        st = vm
        if self.f:
            st = (self.f.nutzung(s, vm) * self.f.zul).astype(vm.dtype)
        self.st = np.maximum(self.st, st)
        self.a = a = self.e.nutzung(last, s, self.rand) if self.e else None
        if a is None:
            return st
        self.k = self.e.k
        self.d = a**self.k if self.d is None else self.d + a**self.k
        return np.maximum(st, a * self.e.zul)

    def nutzung(self):
        return None if self.d is None else self.d**(1 / self.k)

    def statisch(self):
        """Auslastungsgrad des statischen FKM-Nachweises."""
        return self.st / self.f.zul if self.f else None

    def wert(self):
        a = self.nutzung()
        return self.st if a is None else np.maximum(self.st, a * self.e.zul)
