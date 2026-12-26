# Urheber: Tristan Glas, © 2026
"""Statischer Festigkeitsnachweis mit örtlichen Spannungen nach dem Ablauf der FKM-Richtlinie (nichtgeschweißt, Raumtemperatur).

Je Knoten und Lastfall: Hauptspannungen -> gemischte Vergleichsspannung sigma_v -> Mehrachsigkeit h -> ertragbare Dehnung -> plastische Stützzahl n_pl
-> Bauteilfestigkeit sigma_SK = n_pl * Rp -> Auslastungsgrad a = sigma_v * j_ges / sigma_SK. a <= 1 hält.

Formeln und Beiwerte der FKM-Richtlinie "Rechnerischer Festigkeitsnachweis für Maschinenbauteile", entnommen aus winLIFE, FKM QUICKCHECK
(stz-verkehr.de), Kapitel 2, mit den Gleichungs- und Tabellennummern der Richtlinie. Der Verfestigungsfaktor f_R stammt aus der 7. Ausgabe.
Bewusst strenger als die Richtlinie:
  - K_p = 1, solange nichts anderes eingetragen ist: gerechnet wird linear elastisch, eine Umlagerung der Spannung wird nicht gutgeschrieben.
  - Bei K_p = 1 geht die zulässige Spannung nie über Rp. Das Teil bleibt unter der Betriebslast elastisch, sonst gälte die Rechnung nicht.
  - Der Zuschlag für wenig dehnbaren Guss ist 0,5 - sqrt(A / 50 %) statt 0,5 - sqrt(A / 24 %).
  - K_A gilt für jede Richtung, denn die Stränge laufen kreuz und quer zur Walzrichtung."""
import numpy as np

from .ermuedung import GRUPPEN, GUSS, normalgestalt
from .kern import mises

# fs: Druckfestigkeitsfaktor (Tab. 3.2.5), ft: Schubfestigkeitsfaktor, e0: kleinste ertragbare Dehnung (Tab. 3.3.1), dn, am, ap: Größeneinfluss (Tab. 3.2.1),
# doppelt: effektiver Durchmesser ist die doppelte Wanddicke (Fall 1), sonst die Wanddicke selbst
WERTE = {
    "stahl": dict(fs=1.0, ft=0.577, e0=0.05, dn=40.0, am=0.15, ap=0.3, doppelt=False),
    "rostfrei": dict(fs=1.0, ft=0.577, e0=0.05),
    "stahlguss": dict(fs=1.0, ft=0.577, e0=0.05, dn=100.0, am=0.15, ap=0.3, doppelt=False),
    "gjs": dict(fs=1.3, ft=0.65, e0=0.04, dn=60.0, am=0.15, ap=0.15, doppelt=True),
    "gjm": dict(fs=1.5, ft=0.75, e0=0.02, dn=15.0, am=0.15, ap=0.15, doppelt=True),
    "gjl": dict(fs=2.5, ft=1.0, e0=0.0, doppelt=True),
    "al": dict(fs=1.0, ft=0.577, e0=0.05),
    "alguss": dict(fs=1.5, ft=0.75, e0=0.02, doppelt=False),
}
SICHER = {"hoch": ((2.0, 1.5), (1.8, 1.35)), "mittel": ((1.85, 1.4), (1.7, 1.25)), "gering": ((1.75, 1.3), (1.6, 1.2))}    # Folgen -> (j_m, j_p), wenn die Höchstlast oft / selten auftritt (Tab. 3.5.1)
H_MAX = 4 / 3                                                   # darüber zählt auch die mittlere (hydrostatische) Spannung


def anisotropie(gruppe, rm):
    """K_A quer zur Walz- oder Schmiederichtung (Tab. 1.2.4). Guss: 1."""
    if gruppe in ("stahl", "rostfrei"):
        return 0.90 if rm <= 600 else 0.86 if rm <= 900 else 0.83 if rm <= 1200 else 0.80
    return (1.0 if rm <= 200 else 0.95 if rm <= 400 else 0.90) if gruppe == "al" else 1.0


def groesse(gruppe, wand, rm=0.0):
    """(K_d,m, K_d,p) bei der dicksten Stelle wand in mm."""
    w = WERTE[gruppe]
    d = wand * (2 if w.get("doppelt") else 1)
    if gruppe == "gjl":                                         # Kennwert gilt am 30-mm-Probestück, d_eff = 20 mm
        return (min(1.0, 1.207 * (max(d, 7.5) / 7.5)**-0.1922),) * 2
    if gruppe == "alguss":
        return (float(1.0 if d <= 12 else np.clip(1.1 * (d / 7.5)**-0.2, 0.6, 1.0)),) * 2
    if "dn" not in w:
        return 1.0, 1.0
    dn, am, ap = w["dn"], w["am"], w["ap"]
    if gruppe == "stahl" and rm > 650:                          # vergütet
        dn, am, ap = 16.0, 0.3, 0.4
        d = 2 * wand
    if d <= dn:
        return 1.0, 1.0
    return tuple(float((1 - 0.7686 * a * np.log10(d / 7.5)) / (1 - 0.7686 * a * np.log10(dn / 7.5))) for a in (am, ap))


class Statik:
    """Rechenwerte eines Werkstoffs. fkm: Block "fkm" der Aufgabe (selten, js, kp, jges), d: Block "ermuedung" (folgen, geprueft)."""

    def __init__(self, w, fkm=None, d=None):
        f, d, self.gruppe = fkm or {}, d or {}, w.get("gruppe")
        if self.gruppe not in WERTE:
            raise ValueError("Die FKM-Richtlinie gilt nicht für " + (GRUPPEN[self.gruppe]["titel"] if self.gruppe in GRUPPEN else "diesen Werkstoff") + ".")
        v = WERTE[self.gruppe]
        self.rm, self.rp, self.E = (float(w.get(k) or 0) for k in ("Rm", "Rp", "E"))
        if not (self.rm > 0 and self.rp > 0):
            raise ValueError("Für den FKM-Nachweis fehlt " + ("die Zugfestigkeit Rm" if self.rp else "die Streckgrenze Rp") + " des Werkstoffs.")
        self.A, self.stufen = float(w.get("A") or 0) / 100, bool(w.get("dicke"))
        self.fs, self.ft = v["fs"], v["ft"]
        self.q = 0.0 if self.ft < 0.58 else (3**0.5 - 1 / self.ft) / (3**0.5 - 1)
        self.K_A, self.K_dm, self.K_dp, self.wand = anisotropie(self.gruppe, self.rm), 1.0, 1.0, None
        self.kp = max(1.0, float(f.get("kp") or 1))
        self.guss = GRUPPEN[self.gruppe]["guss"]
        self.jS = float(f.get("js") or 1)
        self.jm, self.jp = SICHER[d.get("folgen", "hoch")][bool(f.get("selten"))]
        self.jG = GUSS[d.get("geprueft", "nein")] if self.guss else 1.0
        self.dj = max(0.0, 0.5 - (self.A / 0.5)**0.5) if self.guss else 0.0
        self.eigen = float(f.get("jges") or 0)
        self.zaeh = self.A >= 0.06
        self.eref = (self.A if self.ft < 0.58 else 0.4 * self.A + self.rp / self.E)
        self.e0 = min(v["e0"] if self.zaeh else self.rp / self.E, self.eref)
        self.zul = self.grenze()

    def setze_wand(self, wand):
        """Größeneinfluss aus der dicksten Stelle des Teils (mm). Kennwerte mit Dickenstufen enthalten ihn schon."""
        self.wand = float(wand)
        if not self.stufen:
            self.K_dm, self.K_dp = groesse(self.gruppe, self.wand, self.rm)

    @property
    def Rp(self):
        return self.rp * self.K_dp * self.K_A

    @property
    def Rm(self):
        return self.rm * self.K_dm * self.K_A

    @property
    def fR(self):
        return 0.5 * (1 + self.Rm / self.Rp)

    @property
    def j(self):
        return self.eigen or self.jS * (self.jG * max(self.jm * self.Rp / self.Rm, self.jp) + self.dj)

    def dehnung(self, h):
        """Ertragbare Gesamtdehnung zur Mehrachsigkeit h."""
        h = np.maximum(np.asarray(h, float), 1 / 3)
        return self.e0 + 0.3 * ((self.eref - self.e0) / 0.3)**(3 * h)

    def stuetzzahl(self, h=1 / 3):
        """n_pl = min( sqrt(E * e_ertr / Rp), f_R * K_p ). Werkstoffe unter 6 % Bruchdehnung bekommen keine."""
        return np.minimum(np.sqrt(self.E * self.dehnung(h) / self.Rp), self.fR * self.kp) if self.zaeh else np.ones_like(np.asarray(h, float))

    def grenze(self, h=1 / 3):
        """Zulässige Vergleichsspannung sigma_SK / j_ges."""
        z = self.stuetzzahl(h) * self.Rp / self.j
        z = z if self.kp > 1 else np.minimum(z, self.Rp)
        return float(z) if np.ndim(z) == 0 else z

    def nutzung(self, s, vm=None):
        """Auslastungsgrad a je Zeile von s (..., 6)."""
        vm = mises(s) if vm is None else vm
        v = normalgestalt(s, 1.0, 1 / self.fs, self.q)
        sh = (s[..., 0] + s[..., 1] + s[..., 2]) / 3
        fest = self.grenze(50.0) >= self.grenze() * (1 - 1e-9)  # die Dehnung wird bei keiner Mehrachsigkeit maßgebend
        a = v / (self.grenze() if fest else self.grenze(np.clip(sh / np.maximum(vm, 1e-9), 0, 50)).astype(v.dtype))
        hoch = np.abs(sh) > H_MAX * vm
        if hoch.any():                                          # allseitiger Zug oder Druck: dazu der Nachweis der hydrostatischen Spannung
            x = sh[hoch] * (0.75 + 0.65 * self.q) / self.grenze(H_MAX)
            a[hoch] = np.maximum(a[hoch], np.where(x > 0, x, -x / self.fs))
        return a

    def beschreibung(self):
        """Alle Zwischenwerte für den Bericht."""
        return dict(Rm=self.rm, Rp=self.rp, A=100 * self.A, wand=self.wand, K_dm=self.K_dm, K_dp=self.K_dp, K_A=self.K_A, f_R=self.fR if self.zaeh else 1.0, K_p=self.kp,
                    e_ref=100 * self.eref, e_0=100 * self.e0, n_pl=float(self.stuetzzahl()), n_dehnung=float(np.sqrt(self.E * self.eref / self.Rp)) if self.zaeh else None,
                    sigma_SK=float(self.stuetzzahl()) * self.Rp, f_sigma=self.fs, q=self.q, j_S=self.jS, j_G=self.jG, j_m=self.jm, j_p=self.jp, dj=self.dj,
                    j_ges=self.j, eigen=bool(self.eigen), zul=self.grenze())
