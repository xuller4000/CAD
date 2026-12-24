"""Ermüdung: örtlicher Nachweis nach dem Ablauf der FKM-Richtlinie (nichtgeschweißt, Normalspannungen, konstante Amplitude je Lastfall).

Jeder Lastfall trägt sein Lastverhältnis R = Unterlast / Oberlast (1 = ruhend, 0 = schwellend, -1 = wechselnd) und seine Schwingspielzahl.
Eingegeben wird immer die Oberlast. Aus den Hauptspannungen wird je Knoten eine Auslastung a gerechnet, a <= 1 hält.

Beiwerte nach FKM-Richtlinie "Rechnerischer Festigkeitsnachweis für Maschinenbauteile", entnommen aus:
  winLIFE, FKM QUICKCHECK, stz-verkehr.de; Kaur, Bachelorarbeit TH Ingolstadt 2021, opus4.kobv.de/opus4-haw; Fürst, Diss. TU Berlin, depositonce 10214.
Weggelassen und damit auf der sicheren Seite: Stützwirkung im Kerbgrund, Randschichtverfestigung, Kerbwirkungszahl im Rauheitsfaktor."""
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
RZ = 200.0                                                      # Guss-, Walz- und Schmiedehaut in µm


class Ermuedung:
    """Rechenwerte eines Werkstoffs. d: Block "ermuedung" der Aufgabe (folgen, inspektion, geprueft, rz), rz: Rauheit des Fertigungsverfahrens."""

    def __init__(self, w, d=None, rz=None):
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
        self.typ = g["typ"]
        self.j = FOLGEN[d.get("folgen", "hoch")][bool(d.get("inspektion"))] * (GUSS[d.get("geprueft", "nein")] if g["guss"] else 1.0)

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
        amp, fest = (1 - r) / 2, self.sw * self.kr * self.lebensdauer(last.get("spiele"))
        grenze = 0.75 * self.rp                                 # mehr Amplitude lässt die Fließgrenze nicht zu
        return tuple(amp * self.j / min(fest * self.mittel(r, zug), grenze) for zug in (True, False))

    def nutzung(self, last, s):
        """Auslastung je Zeile von s (..., 6); None für ruhende Last."""
        k = self.beiwerte(last)
        if k is None:
            return None
        art = np.float32 if s.dtype == np.float32 else np.float64
        s, a = feld(s, art), np.empty(s.shape[:-1], art)
        (lib.mz_nutzung_f if art == np.float32 else lib.mz_nutzung)(a.size, zeiger(s), *k, self.q, zeiger(a))
        return a

    def vergleich(self, last, s, vm=None):
        """Vergleichsspannung, die mit der zulässigen Spannung verglichen wird: von Mises, oder mehr, wenn die Ermüdung strenger ist."""
        vm = mises(s) if vm is None else vm
        a = self.nutzung(last, s)
        return vm if a is None else np.maximum(vm, a * self.zul)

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
    """Größte Vergleichsspannung über alle Lastfälle. Schwingende Fälle schädigen nacheinander dieselbe Stelle, ihre Auslastungen
    werden deshalb nach Miner summiert: a = (Summe a_i^k)^(1/k)."""

    def __init__(self, auf):
        self.e, self.vm, self.d, self.k = getattr(auf, "ermuedung", None), 0.0, None, 5.0

    def dazu(self, last, s, vm=None):
        """Nimmt einen Lastfall auf und gibt seine eigene Vergleichsspannung zurück."""
        vm = mises(s) if vm is None else vm
        self.vm = np.maximum(self.vm, vm)
        a = self.e.nutzung(last, s) if self.e else None
        if a is None:
            return vm
        self.k = self.e.k
        self.d = a**self.k if self.d is None else self.d + a**self.k
        return np.maximum(vm, a * self.e.zul)

    def nutzung(self):
        return None if self.d is None else self.d**(1 / self.k)

    def wert(self):
        a = self.nutzung()
        return self.vm if a is None else np.maximum(self.vm, a * self.e.zul)
