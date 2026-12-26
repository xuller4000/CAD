# Urheber: Tristan Glas, © 2026
"""Was kostet das Teil? Stückkosten je Fertigungsverfahren in Abhängigkeit von der Stückzahl, Posten für Posten.

merkmale() misst am fertigen Netz, was Geld kostet: Masse, Oberfläche, Hinterschnitte je Achse, dickste Stelle, Erreichbarkeit, Anschlussflächen.
rechne() macht daraus Posten, vergleich() die ganze Übersicht mit Kurven. Kosten gibt es deshalb erst mit dem fertigen Teil.

Aufgebaut ist es wie eine Kalkulation: Material, Fertigung, Nachbearbeitung, Zerspanung, Rüsten, Werkzeug und Ausschuss geben die Herstellkosten, danach kommen Gemeinkosten und Gewinn.
Jeder Posten der Herstellkosten weiß außerdem, was davon Material, Maschine, Lohn, Zukauf und Werkzeug ist.

Jeder Satz ist ein Tripel (von, üblich, bis). Aus den Spannen der einzelnen Posten folgt die Spanne der Summe (Wurzel der Quadratsumme).
Es sind Richtwerte zum Vergleichen und Auslegen. Ein Angebot ersetzen sie nicht. Alles netto, in Euro.

Hinter jeder Zahl steht in Klammern der Beleg, die Kürzel sind in QUELLEN aufgelöst. [A] ist eine Annahme von Myzel ohne eigene Quelle.
BELEGE ordnet jedem Posten seine Quellen zu, so steht im Kostenblatt und in der App, was belegt ist und was nicht."""
import math
import re

import numpy as np
from scipy import ndimage, spatial

from . import fertigung

QUELLEN = dict(                                                 # Kürzel: Titel, Adresse, was daraus stammt
    D=("Boothroyd Dewhurst, Kostenleitfäden", "https://www.dfma.com/resources/dfma-guides.asp", "Sandguss, Druckguss, Feinguss und Schmieden, 2026: Taktzeiten, Werkzeuge, Schmelzepreise. In $, umgerechnet mit 1,1225 $/€ (EZB, 2.10.2026)"),
    Z=("Eurostat, Außenhandel DS-045409", "https://ec.europa.eu/eurostat/databrowser/view/ds-045409/", "Mittlere Einfuhrpreise nach Deutschland 2025 aus Wert und Menge je Warennummer, für Halbzeug, Gussteile und Schmiedeteile"),
    L=("Eurostat, Arbeitskosten lc_lci_lev", "https://ec.europa.eu/eurostat/databrowser/view/lc_lci_lev/", "49,50 € je Stunde im verarbeitenden Gewerbe in Deutschland, 2025"),
    I=("intrapex, Ratgeber Sandguss und Aluminiumguss", "https://intrapex.at/blog/sandguss-verfahren-industrie-architektur", "Rohgusspreise in €/kg, Stand Q2 2026, Modellkosten 400 bis 8000 €, Druckgussformen 30.000 bis 150.000 €"),
    B=("Batesville Products, Metalcast Tooling", "https://batesvilleproducts.com/resource/metal-cast-tooling-comparing-apples-to-apples/", "Werkzeugkosten, Standmengen und Lieferzeiten"),
    E=("Extra Forge, Verfahren und Werkzeuge", "https://www.extra-forge.com/de/post/stahl-aluminium-schmieden-verfahren-werkzeuge-toleranzen", "Gesenksatz 5500 bis 9500 € für ein einfaches Teil von 1 bis 2 kg, Standmenge 30.000 in Stahl, 60.000 in Aluminium"),
    S=("SSG MFG, Forging", "https://ssgmfg.com/processes/forging", "Gesenke 5000 bis 60.000 $, Lieferzeiten"),
    C=("clean-invoice, Feinwerkmechanik 2026", "https://www.clean-invoice.com/feinwerkmechanik/kosten-und-kalkulation-feinwerkmechanik", "Fräsen 70 bis 120 €/h mit 3 Achsen, 100 bis 160 €/h mit 5 Achsen"),
    R=("RFQdecoder und Altior, 2026", "https://rfqdecoder.com/", "65 bis 95 und 90 bis 150 €/h, Programmieren 70 bis 110 €/h, Rüsten 80 min, Gemeinkosten 20 %, Gewinn 5 %"),
    Y=("Symestic, Maschinenstundensatz", "https://www.symestic.com/de-de/tools/maschinenstundensatz-rechner", "21,84 €/h für ein 5-Achs-Zentrum ohne Personal, 2026"),
    M=("MachinistX, Material Removal Rates", "https://machinistx.com/articles/material-removal-rates-guidelines-by-material-type", "Schruppen: Aluminium 200 bis 500, Stahl 50 bis 150, Titan 10 bis 30 in³/h"),
    N=("ISCAR, Material Groups nach VDI 3323", "https://www.iscar.com/lms/wp-content/uploads/2021/04/Materials-group.pdf", "Spezifische Schnittkraft je Werkstoffgruppe. Bei gleicher Leistung folgt daraus das Zeitspanvolumen für Guss, Temperguss und Kupfer aus dem von Stahl"),
    O=("T. Simpson in OpenStax, Additive Manufacturing Essentials", "https://openstax.org/books/additive-manufacturing-essentials/pages/8-3-the-business-case-definitions-and-considerations", "Tabelle 8.1: Bauzeit und Kosten im Laser-Pulverbett"),
    K=("MakerVerse, Metal powder costs, 2025", "https://www.makerverse.com/resources/3d-printing/metal-powder-costs-3d-printing/", "Metalldruck 175 bis 345 €/h als Obergrenze, Pulverpreise"),
    F=("Formlabs, Calculating SLS cost per part", "https://formlabs.com/eu/white-papers/calculating-sls-cost-per-part/", "Pulverbedarf aus Packungsdichte und Auffrischrate"),
    U=("Baumers u. a., Selective heat sintering versus laser sintering, SFF 2015", "https://utw10945.utweb.utexas.edu/sites/default/files/2015/2015-9-Baumers.pdf", "Lasersintern: 7,95 $/h Maschine und 17,16 $/h Betrieb"),
    P=("EOS, Datenblatt P 396", "https://www.eos.info/en/industrial-3d-printer/plastic/eos-p-396", "Bis 3 Liter Kammer je Stunde bei 5 % Packungsdichte"),
    W=("Wevolver und GRATZ Engineering, 2023", "https://www.wevolver.com/article/how-classic-foundries-remain-competitive-advantages", "Gedruckte Sandform im Mittel 9 € je Liter"),
    X=("Deine Eingabe", "", "Von dir eingetragener Preis"),
    V=("Angaben zum Werkstoff", "", "Beleg für den Preis steht beim Werkstoff"),
    A=("Annahme von Myzel", "", "Keine Quelle gefunden. Eigene Preise und Angebote ersetzen sie"))
BELEGE = {"Metall": "VD", "Rohling": "VD", "Rohblock": "V", "Pulver": "V", "Filament": "V", "Formen und Gießen": "DL", "Gedruckte Sandform": "WL", "Kerne": "A", "Sandkerne": "A", "Formanlage rüsten": "A", "Putzen und Strahlen": "D", "Wärmebehandlung": "D",
          "Gießen": "DL", "Kokille einbauen und heizen": "LA", "Form einbauen": "DA", "Abgraten und Trowalisieren": "D", "Keramikschale": "D", "Schmelzen, Gießen, Ausschlagen": "D", "Wachsmodell spritzen und Traube bauen": "D", "Gedrucktes Modell": "A", "Abtrennen und Verputzen": "D",
          "Erwärmen und Schmieden": "D", "Gesenk einbauen und heizen": "DA", "Strahlen und Prüfen": "A", "Schruppen": "CRMN", "Schlichten": "CRA", "Bohrungen und Anlagen": "CRA", "Spannen und Nebenzeit": "CRA", "Entgraten und Prüfen": "LA", "Maschine rüsten": "CR", "Programmieren": "R", "Programm": "R", "Programm und Vorrichtung": "RA",
          "Anschlüsse bearbeiten": "CRA", "Belichten": "OK", "Beschichten": "O", "Vorbereiten, Abtrennen, Stützen entfernen": "O", "Sintern": "PU", "Auspacken und Strahlen": "LA", "Drucken": "A", "Stützen entfernen": "LA", "Auftrag vorbereiten": "LA", "Auftrag abwickeln": "A", "Gemeinkosten": "R", "Gewinn": "R", "Ausschuss": "DA",
          "Modell aus Holz oder Kunststoff": "IB", "Modell aus Aluminium": "BD", "Modell aus Stahl": "BD", "Kokille": "B", "Druckgussform": "DI", "Wachsspritzform": "D", "Gesenk mit Abgratwerkzeug": "ES"}

USD = 1 / 1.1225                                                # € je $
LB = 2.2046 * USD                                               # aus $/lb wird €/kg
MENGEN = sorted({int(q * z) for z in (1, 10, 100, 1000, 10000) for q in (1, 1.2, 1.5, 2, 2.5, 3, 4, 5, 6, 8) if q * z == int(q * z)}) + [100000]      # runde Stückzahlen für die Kurven

# --- Sätze ---------------------------------------------------------------------------------------------------------------------------
H = dict(                                                       # €/h
    fraesen3=(65, 85, 120), fraesen5=(90, 125, 160), programm=(70, 90, 110),                        # [C] [R]
    hand=(37, 49.5, 62), werkbank=(52, 67, 85),                 # Arbeitskosten [L], Putzen ab 37,5 $/h [D]. Werkbank: dazu 18 €/h für eine einfache Maschine, etwas weniger als [Y]
    formanlage=(55, 75, 110), kokille=(55, 75, 95),                              # ein Bediener [L] und 25 €/h Anlage wie [Y], geeicht an [I] und gegengeprüft mit [Z]
    lpbf=(25, 45, 100), sls=(12, 22.5, 45), fdm=(1.5, 4, 9))                                        # ein Laser 10 bis 30 $/h, mehrere 75 bis 100 [O]; Dienstleister darüber [K]; SLS 25,1 $/h [U]; FDM [A]
ZUSCHLAG = (0.15, 0.25, 0.40)                                   # Gemeinkosten und Gewinn der Gießerei oder Schmiede [R]
ZUSCHLAG_SAND = (0.20, 0.35, 0.50)                              # Sandgießereien tragen Sandaufbereitung und Schmelzbetrieb mit, geeicht an den Rohgusspreisen aus [I]
EINFUHR = dict(gjl=2.48, gjs=2.78, stahlguss=4.64, alguss=8.70, schmieden=5.15)      # €/kg, mittlerer Einfuhrpreis fertiger Guss- und Schmiedeteile 2025, KN 7325 10 00, 7325 99 10, 7325 99 90, 7616 99 10, 7326 19 90 [Z]
ROHGUSS = dict(gjl=(2.8, 4.2), gjs=(3.5, 5.8), stahlguss=(5.5, 9.5), alguss=(5.0, 8.5))             # €/kg, zum Gegenprüfen [I]
AUSBRINGEN = dict(gjl=0.65, gjs=0.60, gjm=0.50, stahlguss=0.50, alguss=0.55, mg=0.55, cu=0.60)      # Anteil des Abgusses, der Teil wird, 0,4 bis 0,7 [D], Aufteilung [A]
SCHRUPPEN = dict(alguss=(55, 95, 137), al=(55, 95, 137), mg=(55, 110, 160), stahl=(14, 27, 41), stahlguss=(12, 26, 40), gjs=(18, 35, 53), gjl=(19, 37, 56), gjm=(18, 35, 53),
                 rostfrei=(8, 15, 25), metalldruck=(8, 15, 25), alsi_druck=(55, 95, 137), titan=(2.7, 5.5, 8.2), cu=(33, 66, 99), pa12=(60, 110, 160), kunststoff=(60, 110, 160))    # cm³/min. Al, Stahl, Titan [M]. Eisenguss und Kupfer: Stahl mal Verhältnis der Schnittkräfte (1700 zu 1300 bis 1350 und 700 N/mm²) [N]. Rostfrei nach Schnittkraft 21, wegen der Standzeit ein Drittel weniger. Kunststoff wie Aluminium
SCHLICHTEN = dict(alguss=(14, 24, 40), al=(14, 24, 40), mg=(14, 26, 45), stahl=(6, 11, 18), stahlguss=(6, 10, 17), gjs=(7, 12, 20), gjl=(8, 14, 22), gjm=(7, 12, 20),
                  rostfrei=(4, 7, 12), metalldruck=(4, 7, 12), alsi_druck=(14, 24, 40), titan=(3, 5, 9), cu=(8, 14, 24), pa12=(16, 28, 45), kunststoff=(16, 28, 45))    # cm²/min mit dem Kugelfräser, Zeilenbreite 0,4 mm [A]
PULVER = dict(al=85.0, alguss=85.0, alsi_druck=85.0, stahl=85.0, rostfrei=85.0, metalldruck=85.0, titan=330.0)                          # €/kg [K] [O]
BAURATE = dict(titan=(9.0, 0.06, 9), metalldruck=(4.0, 0.04, 12), rostfrei=(4.0, 0.04, 12), stahl=(4.0, 0.04, 12), alsi_druck=(7.4, 0.03, 12), al=(7.4, 0.03, 12), alguss=(7.4, 0.03, 12))    # mm³/s, Schicht mm, Beschichten s [O], Stahl mit 40 statt 20 µm Schicht wie bei Dienstleistern üblich [A]
IN718 = (4.2, 0.04, 9)                                          # [O]
VORLAUF = dict(sandguss=(4, 8), kokillenguss=(10, 12), druckguss=(20, 24), feinguss=(8, 12), schmieden=(6, 12), fraesen3=(1, 3), fraesen5=(1, 3), lpbf=(1, 3), sls=(1, 2), fdm=(1, 2))    # Wochen [I] [B] [S], Fräsen und Drucken [A]
SCHRITTE = ["Angebot", "Material", "Fertigung", "Nachbearbeitung", "Zerspanung", "Rüsten", "Werkzeug", "Ausschuss"]     # zusammen die Herstellkosten, in der Reihenfolge der Kalkulation
ZUSCHLAEGE = ["Gemeinkosten", "Gewinn"]                         # kommen auf die Herstellkosten drauf
HERKUNFT = ["Material", "Maschine", "Lohn", "Zukauf", "Werkzeug"]      # dieselben Herstellkosten, danach sortiert, wofür das Geld ausgegeben wird
GEWINN = 0.2                                                    # 5 von 25 % Zuschlag sind Gewinn, der Rest Gemeinkosten [R]
MARKT = 0.25                                                    # Marktübliche Stundensätze fürs Fräsen enthalten beides schon. Nach Abzug bleiben mit 3 Achsen 68 €/h: 49,50 € Lohn [L] und 18,50 € Maschine, nah an den 21,84 € aus [Y]
AUFTEILUNG = {                                                  # Posten, die die Quelle nur als Betrag je Teil nennt: wie viel davon Material, Maschine, Lohn und Zukauf ist [A]
    "Putzen und Strahlen": (0, 0.3, 0.7, 0), "Wärmebehandlung": (0, 0, 0, 1), "Kerne": (0.3, 0.3, 0.4, 0), "Sandkerne": (0.3, 0.3, 0.4, 0), "Formanlage rüsten": (0, 0.35, 0.65, 0), "Abgraten und Trowalisieren": (0, 0.5, 0.5, 0),
    "Keramikschale": (0.5, 0.2, 0.3, 0), "Schmelzen, Gießen, Ausschlagen": (0, 0.5, 0.5, 0), "Wachsmodell spritzen und Traube bauen": (0.15, 0.35, 0.5, 0), "Gedrucktes Modell": (0, 0, 0, 1), "Abtrennen und Verputzen": (0, 0.25, 0.75, 0),
    "Strahlen und Prüfen": (0, 0.4, 0.6, 0), "Vorbereiten, Abtrennen, Stützen entfernen": (0, 0.3, 0.7, 0), "Belichten": (0, 1, 0, 0), "Beschichten": (0, 1, 0, 0), "Sintern": (0, 1, 0, 0), "Drucken": (0, 1, 0, 0)}


# --- Was am Teil Geld kostet -----------------------------------------------------------------------------------------------------------

def _kasten(P, zug=None):
    """Drehung in den kleinsten Hüllquader, wenn der spürbar kleiner ist als der achsparallele. Ist die Entformungsrichtung bekannt, liegt sie auf der dritten Achse."""
    if zug is not None:
        c = np.asarray(zug, float) / np.linalg.norm(zug)
        a = np.cross(c, np.eye(3)[np.abs(c).argmin()])
        a /= np.linalg.norm(a)
        b, H = np.cross(c, a), P[spatial.ConvexHull(P).vertices]
        w = np.radians(np.arange(0, 90, 1.0))
        x, y = H @ a, H @ b
        w = w[np.argmin([np.ptp(x * np.cos(q) + y * np.sin(q)) * np.ptp(y * np.cos(q) - x * np.sin(q)) for q in w])]
        return np.array([a * np.cos(w) + b * np.sin(w), b * np.cos(w) - a * np.sin(w), c])
    import trimesh
    voll = np.prod(np.ptp(P, axis=0))
    try:
        T, mass = trimesh.bounds.oriented_bounds(P)
    except Exception:                                           # entartete Hülle
        return np.eye(3)
    return T[:3, :3] if np.prod(mass) < 0.85 * voll else np.eye(3)


def _anschluesse(aufgabe, Q, tri=None):
    """Was an den Anschlüssen bearbeitet wird: Bohrungen (Durchmesser, Länge, cm²) und ebene Flächen, und aus wie vielen Richtungen."""
    aus, achsen = [], []
    for a in aufgabe.get("anschluesse") or []:
        if a.get("typ") in ("sperre", "behalten") or a.get("typ") == "frei" and a.get("form") == "flaeche":
            continue
        n = np.asarray(a.get("achse") or [0, 0, 1.0], float)
        n = n / (np.linalg.norm(n) or 1.0)
        if a.get("form") == "flaeche":
            cm2 = 4.0
            if tri is not None and a.get("mitte") is not None:
                k = np.cross(tri[:, 1] - tri[:, 0], tri[:, 2] - tri[:, 0])
                f = np.linalg.norm(k, axis=1)
                an = (np.abs(k @ n) > 0.999 * f) & (np.abs((tri.mean(1) - np.asarray(a["mitte"], float)) @ n) < 0.1)
                cm2 = float(f[an].sum()) / 200 or 4.0
            aus.append(dict(name=a.get("name", ""), art="Fläche", cm2=cm2))
        elif a.get("radius") and a.get("laenge"):
            R, L = float(a["radius"]), float(a["laenge"])
            aus.append(dict(name=a.get("name", ""), art="Bohrung", d=2 * R, l=L, cm2=(2 * math.pi * R + 4 * float(a.get("halblaenge") or 0)) * L / 100))
        else:
            continue
        if not any(abs(n @ q) > 0.996 for q in achsen):
            achsen.append(n)
    return dict(stellen=aus, richtungen=len(achsen))


def merkmale(tri, aufgabe, zug=None, zellen=84):
    """Alles, was die Kosten treibt, am fertigen Netz (Dreiecke in mm) gemessen. zug: Richtung, auf die die Form ausgelegt ist."""
    from . import kern
    from .kern import nd
    tri = np.asarray(tri, float)
    Q = _kasten(np.unique(tri.reshape(-1, 3), axis=0), zug)
    d = tri @ Q.T
    kreuz = np.cross(d[:, 1] - d[:, 0], d[:, 2] - d[:, 0])
    V = abs(float(np.einsum("ij,ij->", d[:, 0], kreuz)) / 6)
    A = float(np.linalg.norm(kreuz, axis=1).sum() / 2)
    lo, hi = d.reshape(-1, 3).min(0), d.reshape(-1, 3).max(0)
    h = max(float((hi - lo).max()) / zellen, 2.2 * V / A / 5)      # fünf Zellen über den mittleren Strang reichen
    h = max(h, (float(np.prod(hi - lo + 1e-9)) / 1.2e6)**(1 / 3))
    n = np.ceil((hi - lo) / h).astype(int) + 7
    o = lo - 3 * h
    g = kern.abstand(kern.netzabstand(d, n, o, h, 6 * h), h)
    voll = max(1.0, float((g < 0).sum()))
    G = nd.Gitter(o, h, tuple(int(q) for q in n))
    roh = g                                                     # ohne die Anschlussbohrungen: die werden gebohrt und sind kein Hinterschnitt
    for a in aufgabe.get("anschluesse") or []:
        if a.get("form") != "flaeche" and a.get("radius") and a.get("laenge"):
            q = Q @ np.asarray(a["achse"], float)
            roh = np.minimum(roh, nd.prisma(G, Q @ np.asarray(a["mitte"], float), q / np.linalg.norm(q), float(a["radius"]) + h, float(a["laenge"]) + 0.5 * h))
    achsen, zu = [], []
    for i in range(3):
        fehlt = ndimage.binary_opening((fertigung._saeulen(roh, i) < -0.6 * h) & (roh > 0.6 * h))
        l, k = ndimage.label(fehlt)
        gross = np.bincount(l.ravel())[1:] if k else np.zeros(0)
        zu.append(fehlt)
        achsen.append(dict(hinterschnitt=float(fehlt.sum()) / voll, kerne=int((gross > 0.004 * voll).sum()), flaeche=float((roh < 0).any(i).sum()) * h * h / 100, tief=float(hi[i] - lo[i])))
    fuenf = ndimage.binary_opening((fertigung.zugaenglich(roh) < -0.6 * h) & (roh > 0.6 * h))
    reihe = sorted(range(3), key=lambda i: (round(achsen[i]["hinterschnitt"], 3), -achsen[i]["flaeche"]))
    rest, seiten = np.ones_like(zu[0]), []
    for i in reihe:                                             # so viele Achsen aufspannen, bis alles erreicht ist
        neu = rest & zu[i]
        if not seiten or neu.sum() < rest.sum():
            seiten.append(i)
            rest = neu
        if rest.sum() <= 0.003 * voll:
            break
    return dict(V=V, A=A, kasten=(hi - lo).tolist(), dick=2 * float(max(0.0, -roh.min())), achsen=achsen, achse=reihe[0], rest3=float(rest.sum()) / voll, seiten=2 * len(seiten),
                rest5=float(fuenf.sum()) / voll, **_anschluesse(aufgabe, Q, tri))


def de(x, n=2):
    s = f"{x:,.{n}f}".translate({44: ".", 46: ","})
    return s.rstrip("0").rstrip(",") if "," in s else s


def _zeit(m):
    return f"{de(m / 60, 1)} h" if m >= 90 else f"{de(m, 0 if m >= 10 else 1)} min"


# --- Rechnen ---------------------------------------------------------------------------------------------------------------------------

class Rechnung:
    """Ein Verfahren bei einer Stückzahl. w wählt aus jedem Tripel: 0 von, 1 üblich, 2 bis."""

    def __init__(self, name, F, werkstoff, menge, lose, eigen, w=1):
        self.name, self.F, self.stoff, self.N, self.lose, self.eigen, self.w = name, F, werkstoff, menge, min(lose, menge), eigen, w
        self.eigen_preis = bool(werkstoff.get("preis_fest"))
        self.g = werkstoff.get("gruppe") or "sonst"
        self.los = menge / self.lose
        self.m = F["V"] * float(werkstoff["rho"])               # kg
        self.zug = F["achsen"][F["achse"]]
        self.K = float(np.clip((F["A"] / F["V"]**(2 / 3) - 6) / 10, 0, 1))      # 0 Klotz, 1 verzweigtes Geflecht
        self.t = float(np.clip(0.5 * self.K + 0.5 * np.log(max(F["kasten"]) / 60) / np.log(1000 / 60), 0, 1))      # Größe und Verästelung zusammen: wo in der Preisspanne ein Werkzeug liegt [A]
        self.posten, self.nein, self.hinweis, self.weg = [], [], [], ""
        self.auf = []                                           # Zuschläge: (Kostenart, Gemeinkosten, Gewinn)

    def __call__(self, tripel):
        return tripel[self.w]

    def satz(self, k):
        return float(self.eigen.get("stunde") or self(H[k]))

    def arbeit(self, stunden, satz, markt=False):
        """Woraus sich Stunden mal Satz zusammensetzen: ein Bediener, der Rest ist die Maschine."""
        satz = satz / (1 + MARKT) if markt else satz
        lohn = min(self(H["hand"]), 0.75 * satz)                # ist der Satz klein, bedient einer mehrere Maschinen
        return dict(teile=dict(Lohn=stunden * lohn, Maschine=stunden * (satz - lohn)), minuten=60 * stunden, markt=markt)

    def dazu(self, art, name, betrag, text="", teile=None, minuten=None, markt=False):
        """markt: Der Betrag enthält Gemeinkosten und Gewinn schon. Beides wird herausgezogen und unten wieder draufgelegt, die Summe bleibt."""
        if markt:
            netto = betrag / (1 + MARKT)
            self.auf.append((art, (betrag - netto) * (1 - GEWINN), (betrag - netto) * GEWINN))
            betrag = netto
        if teile is None:
            teile = dict(zip(HERKUNFT, AUFTEILUNG[name])) if name in AUFTEILUNG else {art if art in ("Material", "Werkzeug") else "Lohn": 1.0}
        g = sum(teile.values()) or 1.0
        teile = {k: betrag * v / g for k, v in teile.items() if v > 0}
        beleg = BELEGE.get(name, "A")
        if art == "Material":
            beleg = "X" if self.eigen_preis else "A" if "Schätzung" in (self.stoff.get("preisart") or "") else beleg
        elif art == "Werkzeug" and self.eigen.get("werkzeug"):
            beleg = "X"
        self.posten.append(dict(art=art, name=name, betrag=float(betrag), text=text, beleg=beleg, teile=teile, minuten=minuten))

    def summe(self):
        return sum(p["betrag"] for p in self.posten)

    def preis(self, form):
        """Materialpreis €/kg in der gebrauchten Form (schmelze, stab, pulver, filament). Der Preis vom Werkstoff gilt in seiner üblichen Lieferform."""
        streu = 1.0 if self.stoff.get("preis_fest") else self((0.7, 1.0, 1.4))      # wer seinen Preis kennt, braucht keine Spanne
        p = float(self.stoff["preis"])
        name = self.stoff.get("name") or ""
        eigen = "pulver" if self.g in ("alsi_druck", "metalldruck", "pa12") or re.search("PBF|SLS", name) else "filament" if "FDM" in name else "schmelze" if self.g in fertigung.GUSS or "Druckguss" in name else "stab"
        if form == eigen:
            return p * streu
        if form == "pulver":
            return {**PULVER, "kunststoff": 75.0, "pa12": 75.0}.get(self.g, 85.0) * streu
        if form == "filament":
            return 45.0 * streu
        if form == "stab":                                      # Strangguss und Platte kosten rund das Doppelte der Schmelze, aus Pulver wird wieder Stangenware [A]
            return (2.0 * p if eigen == "schmelze" else {"alsi_druck": 5.4, "metalldruck": 5.5, "titan": 45.0}.get(self.g, 8.0)) * streu
        return p * streu

    def werkzeug(self, titel, von, bis, stand, mal=1.0, text="", fach=1):
        """Werkzeug zwischen von und bis je nach Größe und Form. Ist die Standmenge erreicht, kommt das nächste."""
        eins = float(self.eigen.get("werkzeug") or von * (bis / von)**self.t * mal * self((0.6, 1.0, 1.6)))
        n = math.ceil(self.N / (stand * fach))
        self.dazu("Werkzeug", titel, eins * n / self.N, f"{'' if n == 1 else f'{n} x '}{de(eins, 0)} €, verteilt auf {de(self.N, 0)} Stück. {text}Hält rund {de(stand * fach, 0)} Teile.")

    def ausschuss(self, anteil):
        P = [p for p in self.posten if p["art"] not in ("Werkzeug", "Rüsten")]
        a = self(anteil)
        f = a / (1 - a)
        self.dazu("Ausschuss", "Ausschuss", f * sum(p["betrag"] for p in P), f"{de(100 * a, 0)} % der Teile, samt Material und Arbeit bis dahin", {k: sum(p["teile"].get(k, 0) for p in P) for k in HERKUNFT})
        self.auf += [("Ausschuss", f * g, f * w) for art, g, w in self.auf if art != "Rüsten"]

    def zuschlag(self, satz=ZUSCHLAG, posten=None):
        s = self(satz) * sum(p["betrag"] for p in (posten or self.posten) if p["art"] != "Werkzeug")
        self.auf.append(("", s * (1 - GEWINN), s * GEWINN))

    def abschluss(self):
        """Gemeinkosten und Gewinn unter die Herstellkosten schreiben."""
        hk = sum(p["betrag"] for p in self.posten if p["art"] != "Werkzeug") or 1.0
        g, w = (sum(q[i] for q in self.auf) for i in (1, 2))
        self.dazu("Gemeinkosten", "Gemeinkosten", g, f"{de(100 * g / hk, 0)} % auf die Herstellkosten ohne Werkzeug: Verwaltung, Vertrieb, Einkauf, Lager", {})
        if self.name not in ("sls", "fdm"):                     # dort steckt es im Vorbereiten
            x = self((60, 120, 250))
            self.dazu("Gemeinkosten", "Auftrag abwickeln", x / self.N, f"Angebot, Papiere, Versand: einmalig {de(x, 0)} €", {})      # [A]
        self.dazu("Gewinn", "Gewinn", w, f"{de(100 * w / hk, 0)} % auf die Herstellkosten ohne Werkzeug", {})

    def waerme(self):
        """Wärmebehandlung nach Gewicht, wo der Werkstoffzustand sie verlangt [D]."""
        name = self.stoff.get("name") or ""
        satz = (0.15, 0.25, 0.35) if self.g in ("alguss", "al", "mg") and not re.search(r" [FO]\b|H111", name) else (0.2, 0.3, 0.4) if self.g in ("stahlguss", "stahl", "titan", "rostfrei") and not re.match(r"S\d", name) else None
        if satz:
            self.dazu("Nachbearbeitung", "Wärmebehandlung", self.m * self(satz) * LB, f"{de(self.m, 3)} kg zu {de(self(satz) * LB)} €/kg")

    def bearbeiten(self):
        """Anschlüsse am Rohteil fertig fräsen und bohren."""
        S, r = self.F["stellen"], self.F["richtungen"]
        if not S:
            return
        satz = self(H["fraesen3"])
        fein = self(SCHLICHTEN.get(self.g, (6, 11, 18))[::-1])
        t = 2.0 * r + sum(0.6 + 2 * s["cm2"] / (3 * fein) for s in S)         # Bohren und Planen läuft dreimal so schnell wie Freiformschlichten, zwei Schnitte [A]
        ruest, p = (80 + 30 * (r - 1)) / 60, 2 * self(H["programm"]) + (self((500, 1200, 3000)) if self.N > 20 else 0)
        wb = self(H["werkbank"])
        if 1.25 * (3 * t / 60 * wb + 0.5 * r * wb / self.los) < t / 60 * satz + ruest * satz / self.los + p / self.N:      # Einzelstücke bohrt man ohne Programm auf der handbedienten Maschine [A]
            self.dazu("Zerspanung", "Anschlüsse bearbeiten", 3 * t / 60 * wb, f"{len(S)} {'Stelle' if len(S) == 1 else 'Stellen'} von Hand auf der Fräsmaschine, {_zeit(3 * t)} zu {de(wb, 0)} €/h", **self.arbeit(3 * t / 60, wb))
            self.dazu("Rüsten", "Maschine rüsten", 0.5 * r * wb / self.los, f"{_zeit(30 * r)} je Los", **self.arbeit(0.5 * r / self.los, wb))
            self.zuschlag(posten=self.posten[-2:])
            return
        self.dazu("Zerspanung", "Anschlüsse bearbeiten", t / 60 * satz, f"{len(S)} {'Stelle' if len(S) == 1 else 'Stellen'} aus {r} {'Richtung' if r == 1 else 'Richtungen'}, {_zeit(t)} zu {de(satz / (1 + MARKT), 0)} €/h", **self.arbeit(t / 60, satz, True))
        self.dazu("Rüsten", "Maschine rüsten", ruest * satz / self.los, f"{_zeit(60 * ruest)} je Los", **self.arbeit(ruest / self.los, satz, True))
        self.dazu("Rüsten", "Programm und Vorrichtung" if self.N > 20 else "Programm", p / self.N, f"einmalig {de(p / (1 + MARKT), 0)} €", dict(Lohn=2 * self(H["programm"]), Werkzeug=p - 2 * self(H["programm"])), markt=True)

    # Verfahren. Jedes füllt self.posten, manche haben Varianten, dann gewinnt die günstigste -------------------------------------------

    def _metall(self, eta, form="schmelze", rueck=0.2):
        p = self.preis(form)
        guss = self.m / eta
        self.dazu("Material", "Metall", self.m * p + (guss - self.m) * p * rueck, f"{de(self.m, 3)} kg im Teil zu {de(p)} €/kg, dazu {de(guss - self.m, 3)} kg Anguss und Speiser, die wieder eingeschmolzen werden ({de(100 * rueck, 0)} % vom Preis)")

    def _kasten_zug(self):
        i = self.F["achse"]
        return sorted((self.F["kasten"][k] for k in range(3) if k != i), reverse=True)

    def _formen(self, variante):
        a, b = self._kasten_zug()
        tief = self.zug["tief"]
        kern = self.zug["kerne"]
        self._metall(AUSBRINGEN.get(self.g, 0.55))
        rand = 50.0                                             # Sand um das Teil, mm [A]
        if variante == "druck":
            liter = (a + 2 * rand) * (b + 2 * rand) * (tief + 2 * rand) / 1e6
            self.dazu("Fertigung", "Gedruckte Sandform", liter * self((6, 9, 15)) + 15 / 60 * self.satz("hand"), f"{de(liter, 1)} Liter zu {de(self((6, 9, 15)))} €, 15 min Zulegen und Gießen. Kein Modell nötig, Kerne sind mitgedruckt.", dict(Zukauf=liter * self((6, 9, 15)), Lohn=15 / 60 * self.satz("hand")), 15)
            self.weg = "gedruckte Sandform"
        else:
            fach = max(1, int(600 * 500 / ((a + rand) * (b + rand)))) if variante == "maschine" else max(1, int(500 * 400 / ((a + rand) * (b + rand))))
            fach = min(fach, 12, max(1, math.ceil(self.los)))
            gross = max(1.0, (a + 2 * rand) * (b + 2 * rand) / 3e5)
            if variante == "maschine":
                t = 4.4 * gross                                 # 13,6 Formen je Person und Stunde [D]
                self.dazu("Fertigung", "Formen und Gießen", t / 60 * self.satz("formanlage") / fach, f"Formanlage, {_zeit(t)} je Kasten zu {de(self.satz('formanlage'), 0)} €/h, {fach} {'Teil' if fach == 1 else 'Teile'} je Kasten", **self.arbeit(t / 60 / fach, self.satz("formanlage")))
                self.dazu("Rüsten", "Formanlage rüsten", self((150, 250, 500)) / self.los, f"{de(self((150, 250, 500)), 0)} € je Los")
            else:
                t = self((12, 20, 35)) * gross
                self.dazu("Fertigung", "Formen und Gießen", t / 60 * self.satz("hand") / fach, f"von Hand, {_zeit(t)} je Kasten zu {de(self.satz('hand'), 0)} €/h, {fach} {'Teil' if fach == 1 else 'Teile'} je Kasten", dict(Lohn=1), t / fach)
            self.weg = "Maschinenformen" if variante == "maschine" else "Handformen"
            if kern:
                self.dazu("Fertigung", "Kerne", kern * self((2, 6, 15)), f"{kern} {'Kern' if kern == 1 else 'Kerne'} zu {de(self((2, 6, 15)))} €")
            wahl = min((("Modell aus Holz oder Kunststoff", 400, 5000, 2500), ("Modell aus Aluminium", 2700, 17800, 50000), ("Modell aus Stahl", 8900, 44500, 180000)),
                       key=lambda q: q[1] * (q[2] / q[1])**self.t * math.ceil(self.N / (q[3] * fach)))      # [D] [I]
            mehr = 1 + 0.25 * kern + 0.3 * (fach - 1)**0.7
            self.werkzeug(wahl[0], wahl[1], wahl[2], wahl[3], mehr, f"Mit {kern} {'Kernkasten' if kern == 1 else 'Kernkästen'}. " if kern else "", fach)
        putz = float(np.interp(self.m, [0.2, 1, 10, 45], [0.7, 1.3, 2.7, 8.5])) * self((0.6, 1.0, 2.0))      # [D]
        self.dazu("Nachbearbeitung", "Putzen und Strahlen", putz, "Speiser abtrennen, Grat schleifen, strahlen")

    def sandguss(self, variante):
        self._formen(variante)
        self.waerme()
        self.ausschuss((0.03, 0.05, 0.10))
        self.zuschlag(ZUSCHLAG_SAND)
        self.bearbeiten()
        if self.zug["hinterschnitt"] > 0.003 and variante != "druck":
            self.hinweis.append(f"Die Form hat {de(100 * self.zug['hinterschnitt'], 1)} % Hinterschnitt, das kostet {self.zug['kerne'] or 1} {'Kern' if self.zug['kerne'] < 2 else 'Kerne'}.")

    def kokillenguss(self, variante=None):
        self._metall(0.6)
        t = 2 + 0.2 * self.F["dick"]                            # Schließen, Gießen, Ziehen, dazu die Erstarrung [A]
        self.dazu("Fertigung", "Gießen", t / 60 * self.satz("kokille"), f"{_zeit(t)} je Abguss zu {de(self.satz('kokille'), 0)} €/h, dickste Stelle {de(self.F['dick'], 0)} mm", **self.arbeit(t / 60, self.satz("kokille")))
        kern = self.zug["kerne"]
        if kern:
            self.dazu("Fertigung", "Sandkerne", kern * self((2, 6, 15)), f"{kern} Stück zu {de(self((2, 6, 15)))} €")
        self.dazu("Rüsten", "Kokille einbauen und heizen", 3 * self.satz("kokille") / self.los, "3 h je Los", **self.arbeit(3 / self.los, self.satz("kokille")))
        self.dazu("Nachbearbeitung", "Putzen und Strahlen", float(np.interp(self.m, [0.2, 1, 10, 45], [0.6, 1.0, 2.2, 7.0])) * self((0.6, 1.0, 2.0)), "Anguss absägen, strahlen")
        self.werkzeug("Kokille", 8900, 80000, 40000, 1 + 0.15 * kern)      # [B]
        self.waerme()
        self.ausschuss((0.03, 0.05, 0.08))
        self.zuschlag()
        self.bearbeiten()
        if self.zug["hinterschnitt"] > 0.003:
            self.hinweis.append("Hinterschnitte brauchen hier Sandkerne.")

    def druckguss(self, fach):
        kN = self.zug["flaeche"] * 1.25 * fach * 100 * 60 / 1000      # 60 MPa Gießdruck, ein Viertel Zuschlag für Anguss [A]
        if fach > 1 and (kN > 12000 or self.N < 2000 * fach):
            return False
        p = self.preis("schmelze")
        self.dazu("Material", "Metall", self.m * p * (1 + 0.8 * 0.2), f"{de(self.m, 3)} kg zu {de(p)} €/kg, der Angießlauf wird wieder eingeschmolzen")
        takt = 38 + 0.47 * self.F["dick"] + 0.004 * max(0.0, self.zug["flaeche"] * fach - 100)      # s, Erstarrung 0,47 s je mm, Rest der Zyklus 38 s [D]
        satz = float(self.eigen.get("stunde") or np.interp(kN, [2000, 20000], [71, 134]) * self((0.8, 1.0, 1.3)))      # 80 bis 150 $/h [D]
        self.dazu("Fertigung", "Gießen", takt / 3600 * satz / fach, f"{de(takt, 0)} s je Schuss zu {de(satz, 0)} €/h, Schließkraft rund {de(kN / 1000, 1)} MN{f', {fach} Teile je Schuss' if fach > 1 else ''}", **self.arbeit(takt / 3600 / fach, satz))
        self.dazu("Rüsten", "Form einbauen", 3 * satz / self.los, "3 h je Los", **self.arbeit(3 / self.los, satz))
        self.dazu("Nachbearbeitung", "Abgraten und Trowalisieren", self((0.2, 0.35, 0.8)), "Anguss abpressen, Kanten brechen")      # [D]
        stand = 180000 if self.g == "mg" else 100000
        self.werkzeug("Druckgussform", 15000, 150000, stand, fach**0.7, f"{fach} Nester. " if fach > 1 else "", fach)      # [D] [I]
        self.waerme() if "T6" in (self.stoff.get("name") or "") else None
        self.ausschuss((0.02, 0.04, 0.08))
        self.zuschlag()
        self.bearbeiten()
        self.weg = f"{fach} Nester" if fach > 1 else ""
        if self.zug["hinterschnitt"] > 0.02:
            self.nein.append(f"{de(100 * self.zug['hinterschnitt'], 0)} % Hinterschnitt. Eine Druckgussform öffnet nur geradeaus.")
        if self.F["dick"] > 8:
            self.hinweis.append(f"Mit {de(self.F['dick'], 0)} mm an der dicksten Stelle wird Druckguss porös.")
        if kN > 40000:
            self.nein.append("Zu groß für übliche Druckgussmaschinen.")

    def feinguss(self, variante):
        self._metall(0.45, "schmelze" if self.g in fertigung.GUSS else "stab", 0.5)
        gr = (self.F["A"] / 100 / 350)**0.6                      # bezogen auf ein Teil mit 350 cm² Oberfläche, etwa das Beispiel aus [D]; Exponent [A]
        self.dazu("Fertigung", "Keramikschale", self((2, 3.5, 6)) * USD * gr, f"6 bis 9 Schichten auf {de(self.F['A'] / 100, 0)} cm² Oberfläche")
        self.dazu("Fertigung", "Schmelzen, Gießen, Ausschlagen", self((3, 4.8, 8)) * USD * max(0.6, self.m / 0.8)**0.4, f"{de(self.m / 0.45, 2)} kg Abguss")
        if variante == "wachs":
            self.dazu("Fertigung", "Wachsmodell spritzen und Traube bauen", self((1.2, 2.2, 4)) * USD * max(1.0, self.m / float(self.stoff["rho"]) / 1e5)**0.4, "ein Modell je Teil, es geht beim Ausschmelzen verloren")
            i = min(k["hinterschnitt"] for k in self.F["achsen"])
            self.werkzeug("Wachsspritzform", 2000 * USD, 30000 * USD, 50000, 1.4 if i > 0.003 else 1.0, "Mit Schiebern oder löslichen Kernen für die Hinterschnitte. " if i > 0.003 else "")      # [D], Standmenge [A]
        else:
            cm3 = self.F["V"] / 1000
            self.dazu("Fertigung", "Gedrucktes Modell", 4 + cm3 * self((0.3, 0.5, 0.9)), f"{de(cm3, 0)} cm³ ausbrennbares Harz oder Wachs zu {de(self((0.3, 0.5, 0.9)))} €/cm³. Kein Werkzeug nötig.")
            self.weg = "gedruckte Modelle"
        self.dazu("Nachbearbeitung", "Abtrennen und Verputzen", self((4, 6.2, 10)) * USD * max(0.5, self.m / 0.8)**0.35, "")
        self.waerme()
        self.ausschuss((0.05, 0.08, 0.15))
        self.zuschlag()
        self.bearbeiten()
        if self.m > 40:
            self.hinweis.append("Über 40 kg gießt kaum eine Feingießerei.")

    def schmieden(self, variante=None):
        grat = 0.2 + 0.5 * self.K                               # 20 % beim einfachen Teil, oft mehr als die Hälfte bei verzweigten [D]
        p = self.preis("stab")
        roh = self.m * (1 + grat) * 1.03
        self.dazu("Material", "Rohling", roh * p, f"{de(roh, 3)} kg zu {de(p)} €/kg, davon {de(100 * grat, 0)} % Grat und 3 % Zunder")
        tonnen = self.zug["flaeche"] * 1.3 * {"al": 4, "mg": 4, "cu": 5, "titan": 9}.get(self.g, 6.5)      # t je cm² samt Gratbahn [A]
        satz = float(self.eigen.get("stunde") or np.interp(tonnen, [300, 3000, 12000], [90, 214, 450]) * self((0.8, 1.0, 1.3)))      # 240 $/h bei 3000 t [D]
        self.dazu("Fertigung", "Erwärmen und Schmieden", self((25, 35, 60)) / 3600 * satz + 0.12 * roh, f"{self((25, 35, 60))} s zu {de(satz, 0)} €/h, Presse mit rund {de(tonnen, 0)} t", **self.arbeit(self((25, 35, 60)) / 3600, satz))
        self.dazu("Rüsten", "Gesenk einbauen und heizen", 3 * satz / self.los, "3 h je Los", **self.arbeit(3 / self.los, satz))
        self.dazu("Nachbearbeitung", "Strahlen und Prüfen", float(np.interp(self.m, [0.2, 1, 10, 45], [0.5, 0.9, 2.0, 6.0])) * self((0.6, 1.0, 2.0)), "Zunder abstrahlen, Risse prüfen")
        self.werkzeug("Gesenk mit Abgratwerkzeug", 5500, 53500, {"al": 60000, "mg": 60000, "cu": 40000, "titan": 5000, "rostfrei": 15000}.get(self.g, 30000))      # [E] [S] [D]
        self.waerme()
        self.ausschuss((0.02, 0.04, 0.08))
        self.zuschlag()
        self.bearbeiten()
        if self.zug["hinterschnitt"] > 0.02:
            self.nein.append(f"{de(100 * self.zug['hinterschnitt'], 0)} % Hinterschnitt. Aus einem Gesenk kommt das Teil so nicht heraus.")
        if self.K > 0.75:
            self.hinweis.append("So verzweigte Formen füllen sich im Gesenk schlecht. Vorher mit der Schmiede sprechen.")

    def _fraesen(self, achsen, satzname):
        F, rho = self.F, float(self.stoff["rho"])
        k = [q + 6 for q in F["kasten"]]                        # 3 mm Aufmaß je Seite
        block = float(np.prod(k))
        p = self.preis("stab")
        self.dazu("Material", "Rohblock", block * rho * p, f"{' x '.join(de(q, 0) for q in sorted(k, reverse=True))} mm, {de(block * rho, 2)} kg zu {de(p)} €/kg, {de(100 * (1 - F['V'] / block), 0)} % werden Späne")
        satz, seiten = self.satz(satzname), F["seiten"] if achsen == 3 else 2
        grob = (block - F["V"]) / 1000 / self(SCHRUPPEN.get(self.g, (14, 27, 41))[::-1])
        fein = F["A"] / 100 / self(SCHLICHTEN.get(self.g, (6, 11, 18))[::-1]) * (0.85 if achsen == 5 else 1.0)
        stellen = sum(0.4 + 2 * s["cm2"] / (3 * self(SCHLICHTEN.get(self.g, (6, 11, 18))[::-1])) for s in F["stellen"])
        neben = 0.2 * (grob + fein + stellen) + 2.5 * seiten
        self.dazu("Fertigung", "Schruppen", grob / 60 * satz, f"{de((block - F['V']) / 1000, 0)} cm³ Späne in {_zeit(grob)} zu {de(satz / (1 + MARKT), 0)} €/h", **self.arbeit(grob / 60, satz, True))
        self.dazu("Fertigung", "Schlichten", fein / 60 * satz, f"{de(F['A'] / 100, 0)} cm² Freiform in {_zeit(fein)}", **self.arbeit(fein / 60, satz, True))
        if F["stellen"]:
            self.dazu("Zerspanung", "Bohrungen und Anlagen", stellen / 60 * satz, f"{len(F['stellen'])} Stellen in {_zeit(stellen)}", **self.arbeit(stellen / 60, satz, True))
        self.dazu("Fertigung", "Spannen und Nebenzeit", neben / 60 * satz, f"{seiten} Aufspannungen, Werkzeugwechsel, {_zeit(neben)}", **self.arbeit(neben / 60, satz, True))
        self.dazu("Nachbearbeitung", "Entgraten und Prüfen", (3 + 4 * self.K) / 60 * self(H["hand"]), _zeit(3 + 4 * self.K), minuten=3 + 4 * self.K)
        ruest = 80 + 40 * (seiten - 1)
        self.dazu("Rüsten", "Maschine rüsten", ruest / 60 * satz / self.los, f"{_zeit(ruest)} je Los", **self.arbeit(ruest / 60 / self.los, satz, True))
        prog = (2 + 6 * self.K) * (1.3 if achsen == 5 else 1.0)      # 1 bis 8 h [R]
        self.dazu("Rüsten", "Programmieren", prog * self(H["programm"]) / self.N, f"einmalig {de(prog, 1)} h zu {de(self(H['programm']) / (1 + MARKT), 0)} €/h", markt=True)
        self.ausschuss((0.01, 0.02, 0.05))
        rest = F["rest3"] if achsen == 3 else F["rest5"]
        if rest > 0.003:
            self.nein.append(f"{de(100 * rest, 1)} % des Volumens erreicht kein Fräser" + (", auch nicht aus sechs Richtungen." if achsen == 3 else "."))
        elif seiten > 2:
            self.hinweis.append(f"Braucht {seiten} Aufspannungen.")

    def fraesen3(self, variante=None):
        self._fraesen(3, "fraesen3")

    def fraesen5(self, variante=None):
        self._fraesen(5, "fraesen5")

    def _passt(self, v):
        """Passt das Teil in die Kammer? Sonst sagt es der Vergleich."""
        if any(a > b for a, b in zip(sorted(self.F["kasten"]), sorted(v["kammer_gross"]))):
            self.nein.append("Passt in keine übliche Baukammer.")

    def lpbf(self, variante=None):
        """Kostenmodell nach Simpson [O]: Belichten mit 80 % der Nennleistung, Beschichten je Schicht, 35 % für Vor- und Nachbereitung."""
        F, rho = self.F, float(self.stoff["rho"])
        rate, schicht, zeit = IN718 if "IN718" in (self.stoff.get("name") or "") else BAURATE.get(self.g, BAURATE["stahl"])
        stuetz = self((0.10, 0.15, 0.30))
        V = F["V"] * (1 + stuetz)
        a, b, c = sorted(F["kasten"], reverse=True)
        gross = max(F["kasten"]) > 250
        platte = (500.0, 280.0) if gross else (250.0, 250.0)
        hoch, grund = b, (a + 6) * (c + 6)                      # halb aufgestellt: guter Kompromiss zwischen Stützen und Platz
        job = max(1, min(int(0.8 * platte[0] * platte[1] / grund), math.ceil(self.los)))
        p = self.preis("pulver")
        self.dazu("Material", "Pulver", V * rho * p * 1.05, f"{de(V * rho, 3)} kg mit {de(100 * stuetz, 0)} % Stützen zu {de(p, 0)} €/kg")
        satz = self.satz("lpbf")
        licht, wisch = V / (0.8 * rate) / 3600, hoch / schicht * zeit / 3600 / job
        self.dazu("Fertigung", "Belichten", licht * satz, f"{de(licht, 1)} h zu {de(satz, 0)} €/h bei {de(0.8 * rate * 3.6, 0)} cm³/h", minuten=60 * licht)
        self.dazu("Fertigung", "Beschichten", wisch * satz, f"{de(hoch / schicht, 0)} Schichten zu {zeit} s, {job} {'Teil teilt' if job == 1 else 'Teile teilen'} sich die Bauplatte", minuten=60 * wisch)
        s = self.summe()
        self.dazu("Nachbearbeitung", "Vorbereiten, Abtrennen, Stützen entfernen", s * 0.35 / 0.65, "35 % der Gesamtkosten, dazu gehören Spannungsarmglühen und Strahlen")
        self.zuschlag()
        self.bearbeiten()
        self._passt(fertigung.VERFAHREN["lpbf"])

    def sls(self, variante=None):
        F, rho = self.F, float(self.stoff["rho"])
        dicht = self((0.17, 0.10, 0.05))                        # Packungsdichte 5 bis 17 % [F]
        faktor = max(1.0, 0.3 / dicht)                          # 30 % Auffrischrate [F]
        p = self.preis("pulver")
        self.dazu("Material", "Pulver", self.m * p * faktor, f"{de(self.m, 3)} kg zu {de(p, 0)} €/kg, mal {de(faktor, 1)}, weil loses Pulver nur zum Teil wieder verwendbar ist")
        liter = F["V"] / 1e6 / dicht
        t = liter / 0.9                                         # 0,9 l Kammer je Stunde über alles: bis 3 l/h beim Bauen [P], dazu Heizen, Abkühlen und Leerlauf
        self.dazu("Fertigung", "Sintern", t * self.satz("sls"), f"{de(liter, 1)} Liter Kammer in {de(t, 1)} h zu {de(self.satz('sls'), 0)} €/h", minuten=60 * t)
        self.dazu("Nachbearbeitung", "Auspacken und Strahlen", (4 + 4 * self.K) / 60 * self(H["hand"]), _zeit(4 + 4 * self.K), minuten=4 + 4 * self.K)
        self.dazu("Rüsten", "Auftrag vorbereiten", 30 / 60 * self(H["hand"]) / self.los, "30 min je Los")
        self.ausschuss((0.02, 0.03, 0.06))
        self.zuschlag()
        self._passt(fertigung.VERFAHREN["sls"])

    def fdm(self, variante=None):
        V = self.F["V"] * (1 + self((0.1, 0.2, 0.4)))
        p = self.preis("filament")
        self.dazu("Material", "Filament", V * float(self.stoff["rho"]) * p, f"{de(V * float(self.stoff['rho']), 3)} kg mit Stützen zu {de(p, 0)} €/kg")
        t = V / 1000 / self((35, 22, 14))                       # cm³/h [A]
        self.dazu("Fertigung", "Drucken", t * self.satz("fdm"), f"{de(t, 1)} h zu {de(self.satz('fdm'), 1)} €/h", minuten=60 * t)
        self.dazu("Nachbearbeitung", "Stützen entfernen", (4 + 8 * self.K) / 60 * self(H["hand"]), _zeit(4 + 8 * self.K), minuten=4 + 8 * self.K)
        self.dazu("Rüsten", "Auftrag vorbereiten", 20 / 60 * self(H["hand"]) / self.los, "20 min je Los")
        self.ausschuss((0.03, 0.06, 0.12))
        self.zuschlag()


VARIANTEN = dict(sandguss=("hand", "maschine", "druck"), druckguss=(1, 2, 4), feinguss=("wachs", "druck"))
WERKZEUGFREI = {"druck"}


def _eine(name, F, werkstoff, menge, lose, eigen, w, variante):
    r = Rechnung(name, F, werkstoff, menge, lose, eigen, w)
    if getattr(r, name)(variante) is False:
        return None
    r.abschluss()
    return r


def rechne(name, F, werkstoff, menge, lose=1, eigen=None, spanne=True):
    """Kosten je Stück für ein Verfahren: Posten, Summe, Spanne, einmalige Kosten."""
    menge, eigen = max(1, int(menge)), {k: float(v) for k, v in (eigen or {}).items() if isinstance(v, (int, float)) and math.isfinite(v) and v > 0}
    if not werkstoff.get("preis"):
        werkstoff = {**werkstoff, "preis": uebliches(werkstoff)}
    if eigen.get("angebot"):                                    # ein echtes Angebot schlägt jede Schätzung
        x, wz = float(eigen["angebot"]), float(eigen.get("werkzeug") or 0)
        P = [dict(art="Angebot", name="Angebot", betrag=x, text="dein eingetragener Stückpreis", beleg="X", teile={}, minuten=None)] + ([dict(art="Werkzeug", name="Werkzeug", betrag=wz / menge, text=f"{de(wz, 0)} €, verteilt auf {de(menge, 0)} Stück", beleg="X", teile={}, minuten=None)] if wz else [])
        s = x + wz / menge
        return dict(verfahren=name, stueck=s, hk=None, von=s, bis=s, gesamt=s * menge, einmalig=wz, posten=P, nein=[], hinweis=[], weg="Angebot")
    alle = [q for v in VARIANTEN.get(name, (None,)) if not (eigen.get("werkzeug") and v in WERKZEUGFREI) and (q := (v, _eine(name, F, werkstoff, menge, lose, eigen, 1, v)))[1]]
    v, r = min(alle, key=lambda q: q[1].summe())
    s = r.summe()
    aus = dict(verfahren=name, stueck=s, hk=sum(p["betrag"] for p in r.posten if p["art"] in SCHRITTE), gesamt=s * menge, einmalig=menge * sum(p["betrag"] for p in r.posten if p["art"] == "Werkzeug"), posten=r.posten, nein=r.nein, hinweis=r.hinweis, weg=r.weg)
    if spanne:
        seite = []
        for w in (0, 2):
            q = _eine(name, F, werkstoff, menge, lose, eigen, w, v)
            q = q if q else r
            d = {}
            for vz, P in ((1, q.posten), (-1, r.posten)):
                for p in P:
                    d[p["name"]] = d.get(p["name"], 0) + vz * p["betrag"]
            seite.append(math.sqrt(sum(x * x for x in d.values() if (x < 0) == (w == 0))))
        aus.update(von=max(0.0, s - seite[0]), bis=s + seite[1])
    return aus


def uebliches(werkstoff):
    """Preis €/kg für Projekte aus der Zeit vor den Preisen: der Eintrag gleichen Namens, sonst der erste der Gruppe."""
    from . import werkstoffe
    L = werkstoffe._mitgeliefert()
    name = (werkstoff.get("name") or "").replace(" (angepasst)", "")
    return next((w["preis"] for w in L if w["name"] == name), None) or next((w["preis"] for w in L if w["gruppe"] == werkstoff.get("gruppe")), 5.0)


def vergleich(F, werkstoff, menge, lose=1, eigen=None, gewaehlt="frei"):
    """Alle Verfahren, die zum Werkstoff passen (das gewählte immer), mit Kurven über der Stückzahl und den Bereichen, in denen je eines gewinnt."""
    eigen = {k: v for k, v in eigen.items() if isinstance(v, dict)} if isinstance(eigen, dict) else {}
    werkstoff = werkstoff if werkstoff.get("preis") else {**werkstoff, "preis": uebliches(werkstoff)}
    if not isinstance(werkstoff.get("rho"), (int, float)) or not werkstoff["rho"] > 0:
        raise ValueError("Beim Werkstoff fehlt die Dichte.")
    namen = [k for k in fertigung.VERFAHREN if k != "frei" and (k == gewaehlt or fertigung.passt(k, werkstoff))]
    aus = []
    for k in namen:
        r = rechne(k, F, werkstoff, menge, lose, eigen.get(k))
        r.update(titel=fertigung.VERFAHREN[k]["titel"], vorlauf=VORLAUF[k], kurve=[round(rechne(k, F, werkstoff, q, lose, eigen.get(k), False)["stueck"], 4) for q in MENGEN])
        r["belegt"] = sum(p["betrag"] for p in r["posten"] if "A" not in p["beleg"]) / (r["stueck"] or 1.0)
        aus.append(r)
    geht = [r for r in aus if not r["nein"]]
    bereiche = []
    for i, q in enumerate(MENGEN):
        if geht:
            b = min(geht, key=lambda r: r["kurve"][i])["verfahren"]
            if not bereiche or bereiche[-1]["verfahren"] != b:
                bereiche.append(dict(ab=q, verfahren=b))
    aus.sort(key=lambda r: (bool(r["nein"]), r["stueck"]))
    m = F["V"] * float(werkstoff["rho"])
    return dict(menge=int(menge), lose=int(lose), mengen=MENGEN, verfahren=aus, bereiche=bereiche, masse=m, mass=dict(flaeche=F["A"] / 100, dick=F["dick"], kerne=F["achsen"][F["achse"]]["kerne"], stellen=len(F["stellen"]), richtungen=F["richtungen"]), preis=float(werkstoff["preis"]), schritte=SCHRITTE, zuschlaege=ZUSCHLAEGE, herkunft=HERKUNFT, quellen={k: q for k, q in QUELLEN.items() if any(k in p["beleg"] for r in aus for p in r["posten"])})


def tabelle(v, werkstoff, titel):
    """Kostenblatt als CSV mit Strichpunkt, wie es ein deutsches Excel öffnet."""
    z = [["Kostenblatt", titel], ["Werkstoff", werkstoff.get("name", "")], ["Materialpreis in €/kg", de(v["preis"])], ["Masse in kg", de(v["masse"], 4)], ["Stückzahl", str(v["menge"])], ["Lose", str(v["lose"])], [],
         ["Verfahren", "Kostenart", "Posten", "€ je Stück", *[f"davon {k}" for k in HERKUNFT], "Minuten", "Wie gerechnet", "Beleg"]]
    for r in v["verfahren"]:
        zeile = lambda p: [r["titel"], p["art"], p["name"], de(p["betrag"], 3), *[de(p["teile"][k], 3) if p["teile"].get(k) else "" for k in HERKUNFT], de(p["minuten"], 1) if p["minuten"] else "", p["text"], ", ".join(p["beleg"])]  # noqa: E731
        z += [zeile(p) for k in SCHRITTE for p in r["posten"] if p["art"] == k]
        if r["hk"] is not None:
            z.append([r["titel"], "Herstellkosten", "", de(r["hk"], 3), *[de(sum(p["teile"].get(k, 0) for p in r["posten"]), 3) for k in HERKUNFT], "", "", ""])
        z += [zeile(p) for k in ZUSCHLAEGE for p in r["posten"] if p["art"] == k]
        z.append([r["titel"], "Preis", " ".join(r["nein"]) or r["weg"], de(r["stueck"]), *[""] * (len(HERKUNFT) + 1), f"Spanne {de(r['von'])} bis {de(r['bis'])} €, Auftrag {de(r['gesamt'], 0)} €", f"{de(100 * r['belegt'], 0)} % belegt"])
        z.append([])
    z.append(["Stückzahl", *[r["titel"] for r in v["verfahren"]]])
    z += [[str(q), *[de(r["kurve"][i]) for r in v["verfahren"]]] for i, q in enumerate(v["mengen"])]
    z += [[], ["Belege"]] + [[k, *q] for k, q in v["quellen"].items()]
    z += [[], ["Richtwerte ohne Steuer. Ein Angebot ersetzen sie nicht."]]
    return "\ufeff" + "\r\n".join(";".join('"' + str(x).replace('"', '""') + '"' if re.search(r'[;"\n]', str(x)) else str(x) for x in q) for q in z) + "\r\n"
