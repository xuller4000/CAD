# Urheber: Tristan Glas, © 2026
"""Festigkeitsnachweis nach FKM als PDF: Annahmen, Modell, Lasten, Ansichten, Kennwerte und je kritischer Stelle die ganze Rechnung mit Zahlen.

Das fertige Ergebnis wird neu durchgerechnet (gleiches Netz, gleiche Lager), der Bericht geht deshalb auch zu Teilen aus älteren Fassungen.
Was an der Rechnung strenger ist als die Richtlinie, steht in fkm.py und im Bericht selbst."""
import datetime
import io
import json
from pathlib import Path
from urllib.parse import urlparse

import numpy as np

from . import __version__, ansicht, bild, direkt, femdatei
from .ermuedung import AUSSERHALB, FOLGEN, GRUPPEN, GUSS, Huelle, Ermuedung, Rand
from .fkm import H_MAX, SICHER, Statik
from .kern import mises

STELLEN = 6                                                     # so viele kritische Stellen kommen höchstens in den Bericht
SCHRIFT = Path(__file__).with_name("schrift")
BLAU, TEXT, LEISE, LINIE, FELD, GUT, ROT, KRAFT = "#0A3578", "#1D1D1F", "#6E6E73", "#D9DBE1", "#F3F5F9", "#1B7F3B", "#B3261E", "#D9600F"


def de(x, n=2):
    s = f"{x:,.{n}f}".translate({44: ".", 46: ","})
    return s[1:] if s.startswith("-") and not s.strip("-0.,") else s


# --- Rechnen ---------------------------------------------------------------------------------------------------------------------------

def hauptspannungen(s):
    """sigma_1 >= sigma_2 >= sigma_3 aus (xx, yy, zz, xy, yz, xz)."""
    return np.linalg.eigvalsh([[s[0], s[3], s[5]], [s[3], s[1], s[4]], [s[5], s[4], s[2]]])[::-1]


def _hypothesen(e, q):
    gh = float(np.sqrt(0.5 * ((e[0] - e[1])**2 + (e[1] - e[2])**2 + (e[2] - e[0])**2)))
    nh = float(np.abs(e).max())
    return nh, gh, q * nh + (1 - q) * gh


def statisch(f, s):
    """Der statische Nachweis an einem Punkt, jeder Zwischenwert einzeln. f: Statik, s: Spannungstensor."""
    h = hauptspannungen(s)
    vm, sh = float(mises(np.asarray(s, float))), float(h.sum() / 3)
    nh, gh, v = _hypothesen(np.where(h > 0, h, h / f.fs), f.q)
    mehr = float(np.clip(sh / max(vm, 1e-9), 0, 50))
    n = float(f.stuetzzahl(mehr))
    zul = f.grenze(mehr)
    hydro = abs(sh) > H_MAX * vm
    a = v / zul
    if hydro:
        x = sh * (0.75 + 0.65 * f.q) / f.grenze(H_MAX)
        a = max(a, x if x > 0 else -x / f.fs)
    return dict(haupt=h, vm=vm, sh=sh, nh=nh, gh=gh, v=v, h=mehr, dehnung=float(f.dehnung(mehr)) if f.zaeh else None, n_dehnung=float(np.sqrt(f.E * f.dehnung(mehr) / f.Rp)) if f.zaeh else None,
                n_pl=n, sigma_SK=n * f.Rp, gedeckelt=n * f.Rp / f.j > zul * (1 + 1e-9), zul=zul, hydro=bool(hydro), a=float(a))


def schwingend(e, last, s, G):
    """Der Ermüdungsnachweis an einem Punkt. e: Ermuedung, G: bezogenes Spannungsgefälle in 1/mm. None bei ruhender Last."""
    k = e.beiwerte(last)
    if k is None:
        return None
    R, h = float(last["R"]), hauptspannungen(s)
    jS = e.statik.jS if e.statik else 1.0
    n = float(e.stuetzzahl(np.array([G]))[0])
    nh, gh, v = _hypothesen(np.where(h > 0, h * k[0], h * k[1]), e.q)
    deckel = _hypothesen(h * (1 - R) / 2 * e.j * jS / (0.75 * e.rp), e.q)[2]
    KBK = e.lebensdauer(last.get("spiele"))
    return dict(R=R, spiele=last.get("spiele"), haupt=h, amplitude=(1 - R) / 2 * h, mittel=(1 + R) / 2 * h, G=float(G), n_sigma=n, K_AK=(float(e.mittel(R, True)), float(e.mittel(R, False))), K_BK=KBK,
                sigma_WK=e.sw * e.kr * e.groesse, j=e.j * jS, nh=nh / n, gh=gh / n, a=float(max(v / n, deckel)), deckel=float(deckel) if deckel > v / n else None)


def stellen(X, a, erlaubt, groesse, anzahl=STELLEN):
    """Örtliche Höchstwerte der Auslastung, die größte zuerst. Jede ist der höchste Wert in ihrer Umgebung und liegt weit genug von den anderen."""
    from scipy.spatial import cKDTree
    k = np.nonzero(erlaubt & (a >= 0.35 * a[erlaubt].max()))[0]
    k = k[np.argsort(-a[k])]
    baum, nah, weit = cKDTree(X[k]), 0.05 * groesse, 0.11 * groesse
    aus = []
    for i, n in enumerate(k):
        if all(np.linalg.norm(X[n] - X[m]) > weit for m in aus) and min(baum.query_ball_point(X[n], nah)) >= i:
            aus.append(int(n))
            if len(aus) == anzahl:
                break
    return aus


def daten(ordner):
    """Rechnet das fertige Ergebnis im Ordner nach und stellt alles zusammen, was der Bericht zeigt. Koordinaten wie in der STEP-Datei."""
    ordner = Path(ordner)
    b = json.loads((ordner / "bauteil.json").read_text(encoding="utf-8"))
    n_ = b["nachweis"][-1]
    X, T, satz, auf = femdatei.aus_ergebnis(ordner)
    d, w = auf.d, auf.werkstoff
    if not w.get("gruppe"):
        raise ValueError("Für den FKM-Bericht fehlt die Werkstoffgruppe. Bitte unter Werkstoff einen Eintrag aus der Datenbank wählen und neu berechnen.")
    f = Statik(w, d.get("fkm"), d.get("ermuedung"))
    wand = (b.get("fkm") or {}).get("wand")
    if not wand:
        from .umlage import dickste
        z = np.load(ordner / "bauteil_feld.npz")
        wand = float(d.get("massstab", 1)) * dickste(z["g"].astype(np.float32), z["loch"].astype(np.float32), float(z["h"]))
    f.setze_wand(wand)
    auf.fkm, auf.werkstoff["sigma_zul"] = f, f.zul
    lasten = auf.nachweise
    e = auf.ermuedung = Ermuedung(w, d.get("ermuedung"), auf.verfahren.rz, f) if any(l["R"] < 1 for l in lasten) else None
    roh = direkt.loese(X, T, satz, auf, lasten)
    rand = Rand(X, T)
    sammel, faelle = Huelle(auf, (X, T)), []
    for l, (s, u, rest) in zip(lasten, roh):
        sammel.dazu(l, s, mises(s))
        k = e.beiwerte(l) if e else None
        from .ermuedung import normalgestalt
        G = None if k is None else rand.gefaelle(normalgestalt(s, *k, e.q))
        faelle.append(dict(last=l, s=s, u=np.asarray(u), rest=float(rest), statisch=f.nutzung(s), ermuedung=sammel.a, G=G))
    a_s, a_e = sammel.statisch(), sammel.nutzung()
    a = a_s if a_e is None else np.maximum(a_s, a_e)
    fern = np.ones(len(X), bool)                                # Ringe um starre Sitze, wie in nachweis.auswerten
    for q in auf.anschluesse:
        if not q.sitz and not q.verteilt:
            r, z = q.radial(X)
            fern &= ~((r < q.R + 3) & (np.abs(z) < q.L / 2 + 3))
    aussen = np.zeros(len(X), bool)
    aussen[rand.am] = True
    aussen[rand.mitten[:, 0]] = True
    orte = stellen(X, a, fern & aussen, float(np.linalg.norm(np.ptp(X, axis=0))))
    P = []
    for n in orte:
        je = [dict(name=q["last"]["name"], s=q["s"][n], statisch=statisch(f, q["s"][n]), ermuedung=schwingend(e, q["last"], q["s"][n], q["G"][n]) if q["G"] is not None else None) for q in faelle]
        P.append(dict(knoten=n, ort=auf.global_(X[n]), a=float(a[n]), a_s=float(a_s[n]), a_e=None if a_e is None else float(a_e[n]), faelle=je))
    V, F, wert = ansicht.haut_mit_spannung((X, T, a))
    return dict(bericht=b, aufgabe=auf, statik=f, ermuedung=e, loeser=n_["loeser"], lasten=lasten, faelle=faelle, punkte=P, a=float(a[fern].max()), a_s=float(a_s[fern].max()), a_e=None if a_e is None else float(a_e[fern].max()),
                haut=(auf.global_(V), F, wert), knoten=len(X), elemente=len(T), ringe=bool((~fern).any()), eigenes=bool(d.get("fkm")))


# --- Seiten ----------------------------------------------------------------------------------------------------------------------------

def _werkzeug():
    """Alles aus reportlab an einer Stelle. Es wird erst geladen, wenn wirklich ein Bericht entsteht."""
    from reportlab.lib.colors import HexColor
    from reportlab.lib.enums import TA_RIGHT
    from reportlab.lib.styles import ParagraphStyle
    from reportlab.pdfbase import pdfmetrics
    from reportlab.pdfbase.ttfonts import TTFont
    for n in ("Regular", "SemiBold"):
        if f"Inter-{n}" not in pdfmetrics.getRegisteredFontNames():
            pdfmetrics.registerFont(TTFont(f"Inter-{n}", str(SCHRIFT / f"Inter-{n}.ttf")))
    pdfmetrics.registerFontFamily("Inter-Regular", normal="Inter-Regular", bold="Inter-SemiBold", italic="Inter-Regular", boldItalic="Inter-SemiBold")
    p = lambda name, g, zeile, farbe=TEXT, fett=False, **k: ParagraphStyle(name, fontName="Inter-SemiBold" if fett else "Inter-Regular", fontSize=g, leading=zeile, textColor=HexColor(farbe), **k)  # noqa: E731
    return dict(text=p("text", 9, 13), leise=p("leise", 7.5, 10.5, LEISE), zelle=p("zelle", 8, 11), zelle_r=p("zelle_r", 8, 11, alignment=TA_RIGHT), kopf=p("kopf", 7.5, 10, LEISE, True), kopf_r=p("kopf_r", 7.5, 10, LEISE, True, alignment=TA_RIGHT),
                titel=p("titel", 24, 29, fett=True), h1=p("h1", 15, 20, fett=True, spaceBefore=4, spaceAfter=6, keepWithNext=1), h2=p("h2", 10.5, 15, BLAU, True, spaceBefore=9, spaceAfter=3, keepWithNext=1), unter=p("unter", 11, 15, LEISE))


class _Bau:
    """Sammelt die Seiten."""

    def __init__(self, D, name):
        from reportlab.lib.units import mm
        self.D, self.name, self.st, self.mm, self.S = D, name, _werkzeug(), mm, []
        V, F, w = D["haut"]
        self.netz, self.grau = bild.Netzbild(V, F, w), bild.Netzbild(V, F)
        self.breite = 170.0                                     # mm nutzbar

    # Bausteine
    def p(self, text, stil="text"):
        from reportlab.platypus import Paragraph
        g = self.st[stil].fontSize
        return Paragraph(text.replace("<sub>", f'<sub rise="{0.16 * g:.2f}" size="{0.72 * g:.2f}">').replace("<super>", f'<super rise="{0.36 * g:.2f}" size="{0.72 * g:.2f}">'), self.st[stil])

    def dazu(self, *q):
        self.S.extend(q)

    def luft(self, x=3):
        from reportlab.platypus import Spacer
        self.dazu(Spacer(1, x * self.mm))

    def seite(self, titel):
        from reportlab.platypus import PageBreak
        self.dazu(PageBreak(), self.p(titel, "h1"))

    def tabelle(self, zeilen, breiten, kopf=True, rechts=(), fett=(), zusammen=True):
        from reportlab.lib.colors import HexColor
        from reportlab.platypus import Table
        z = [[q if not isinstance(q, str) else self.p(q, ("kopf" if kopf and i == 0 else "zelle") + ("_r" if k in rechts else "")) for k, q in enumerate(r)] for i, r in enumerate(zeilen)]
        s = sum(breiten)
        t = Table(z, [self.breite * self.mm * b / s for b in breiten], repeatRows=1 if kopf else 0)
        stil = [("VALIGN", (0, 0), (-1, -1), "MIDDLE"), ("LEFTPADDING", (0, 0), (-1, -1), 5), ("RIGHTPADDING", (0, 0), (-1, -1), 5), ("TOPPADDING", (0, 0), (-1, -1), 2.6), ("BOTTOMPADDING", (0, 0), (-1, -1), 3.4), ("LINEBELOW", (0, 0), (-1, -2), 0.4, HexColor(LINIE))]
        stil += [("BACKGROUND", (0, i), (-1, i), HexColor(FELD)) for i in fett]
        if kopf:
            stil += [("LINEBELOW", (0, 0), (-1, 0), 0.8, HexColor(TEXT))]
        t.setStyle(stil)
        return t

    def block(self, *q):
        from reportlab.platypus import KeepTogether
        self.dazu(KeepTogether(list(q)))

    def ansicht(self, blick, oben, breite, hoehe, mitte, weite, marken=(), pfeile=(), punkte=(), netz=None, titel=None, stab=True, rahmen=False):
        """Bild als Baustein. marken: (Nummer, Ort), pfeile: (Ort, Richtung, Text), punkte: (Ort, Text, Farbe). breite, hoehe in mm auf dem Papier, weite: mm des Teils über die Bildbreite."""
        from reportlab.lib.colors import HexColor, white
        from reportlab.lib.utils import ImageReader
        from reportlab.platypus import Flowable
        mm, dpmm = self.mm, 10
        roh, ab, tiefe = (netz or self.netz).zeichne(blick, oben, mitte, weite, (breite * dpmm, hoehe * dpmm))
        puffer = io.BytesIO()
        roh.save(puffer, "JPEG", quality=90)
        A = bild.achsen(blick, oben)
        ort = lambda X: (ab(X)[0] / dpmm * mm, (hoehe - ab(X)[1] / dpmm) * mm)  # noqa: E731
        zu_sehen = [(n, ort(X)) for n, X in marken if bild.sichtbar(ab, tiefe, X, 0.02 * breite * dpmm)]
        lang = 10 ** np.floor(np.log10(weite / 3))
        lang *= max(q for q in (1, 2, 5) if q * lang <= weite / 3)

        class Bild(Flowable):
            def __init__(b):
                super().__init__()
                b.width, b.height = breite * mm, (hoehe + (5 if titel else 0)) * mm

            def wrap(b, *_):
                return b.width, b.height

            def draw(b):
                c = b.canv
                c.saveState()
                if rahmen:
                    w = c.beginPath()
                    w.roundRect(0, 0, breite * mm, hoehe * mm, 5)
                    c.clipPath(w, 0, 0)
                c.drawImage(ImageReader(puffer), 0, 0, breite * mm, hoehe * mm)
                c.restoreState()
                if rahmen:
                    c.setStrokeColor(HexColor(LINIE))
                    c.setLineWidth(0.5)
                    c.roundRect(0, 0, breite * mm, hoehe * mm, 5)
                c.setFont("Inter-SemiBold", 8)
                c.setFillColor(HexColor(TEXT))
                if titel:
                    c.drawString(1.5 * mm, (hoehe + 1.2) * mm, titel)
                for X, text, f in punkte:
                    x, y = ort(X)
                    c.setFillColor(HexColor(f))
                    c.circle(x, y, 1.2 * mm, 0, 1)
                    b.schild(x + 2.2 * mm, y + 1.6 * mm, text, f)
                for X, F, text in pfeile:
                    x, y = ort(X)
                    q = A @ (np.asarray(F, float) / np.linalg.norm(F)) * 22 * mm
                    b.pfeil(x, y, x + q[0], y + q[1], KRAFT)
                    b.schild(x + 1.12 * q[0] - (c.stringWidth(text, 'Inter-SemiBold', 7) + 6 if q[0] < 0 else -4), y + 1.12 * q[1] - 5, text, KRAFT)
                for n, (x, y) in zu_sehen:
                    r = np.array([x - breite * mm / 2, y - hoehe * mm / 2])
                    r = r / np.linalg.norm(r) if np.linalg.norm(r) > 1 else np.array([0.7, 0.7])
                    tx, ty = np.clip(x + r[0] * 8 * mm, 3 * mm, (breite - 3) * mm), np.clip(y + r[1] * 8 * mm, 3 * mm, (hoehe - 3) * mm)
                    c.setStrokeColor(HexColor(TEXT))
                    c.setLineWidth(0.7)
                    c.line(x, y, tx, ty)
                    c.setFillColor(white)
                    c.circle(x, y, 0.8 * mm, 1, 1)
                    c.setFillColor(HexColor(TEXT))
                    c.circle(tx, ty, 2.3 * mm, 0, 1)
                    c.setFillColor(white)
                    c.setFont("Inter-SemiBold", 7.5)
                    c.drawCentredString(tx, ty - 2.6, str(n))
                if stab:
                    c.setStrokeColor(HexColor(LEISE))
                    c.setFillColor(HexColor(LEISE))
                    c.setLineWidth(0.7)
                    c.setFont("Inter-Regular", 6.5)
                    l = lang / weite * breite * mm
                    c.line(2 * mm, 2 * mm, 2 * mm + l, 2 * mm)
                    c.line(2 * mm, 1.4 * mm, 2 * mm, 2.6 * mm)
                    c.line(2 * mm + l, 1.4 * mm, 2 * mm + l, 2.6 * mm)
                    c.drawString(3 * mm + l, 1.3 * mm, f"{lang:g} mm".replace(".", ","))
                    for k, f in enumerate(("#C03A2B", "#2E8B45", "#1F4FA8")):      # Achsenkreuz unten rechts
                        q, x, y = A[:, k] * 5 * mm, (breite - 9) * mm, 8 * mm
                        if np.hypot(q[0], q[1]) > 0.8 * mm:
                            b.pfeil(x, y, x + q[0], y + q[1], f, 0.8, 1.3)
                            c.setFillColor(HexColor(f))
                            c.setFont("Inter-SemiBold", 6)
                            c.drawCentredString(x + 1.45 * q[0], y + 1.45 * q[1] - 2, "XYZ"[k])

            def pfeil(b, x0, y0, x1, y1, f, dicke=1.6, kopf=2.6):
                c, v = b.canv, np.array([x1 - x0, y1 - y0])
                n = np.linalg.norm(v)
                if n < 1:
                    return
                v = v / n * kopf * mm * min(1, n / (1.5 * kopf * mm))
                c.setStrokeColor(HexColor(f))
                c.setFillColor(HexColor(f))
                c.setLineWidth(dicke)
                c.line(x0, y0, x1 - 0.8 * v[0], y1 - 0.8 * v[1])
                w = c.beginPath()
                w.moveTo(x1, y1)
                w.lineTo(x1 - v[0] - 0.42 * v[1], y1 - v[1] + 0.42 * v[0])
                w.lineTo(x1 - v[0] + 0.42 * v[1], y1 - v[1] - 0.42 * v[0])
                w.close()
                c.drawPath(w, 0, 1)

            def schild(b, x, y, text, f):
                c = b.canv
                l = c.stringWidth(text, "Inter-SemiBold", 7) + 4
                x, y = min(max(0, x), breite * mm - l), min(max(0, y), hoehe * mm - 10)
                c.setFillColor(white)
                c.setStrokeColor(HexColor(LINIE))
                c.setLineWidth(0.4)
                c.roundRect(x, y, l, 10, 3, 1, 1)
                c.setFillColor(HexColor(f))
                c.setFont("Inter-SemiBold", 7)
                c.drawString(x + 2, y + 2.7, text)
        return Bild()

    def skala(self, breite=80):
        """Farbskala der Auslastung, waagerecht."""
        from reportlab.lib.colors import HexColor
        from reportlab.platypus import Flowable
        mm = self.mm

        class Skala(Flowable):
            def __init__(b):
                super().__init__()
                b.width, b.height = breite * mm, 9 * mm

            def wrap(b, *_):
                return b.width, b.height

            def draw(b):
                c, n = b.canv, 120
                for i in range(n):
                    r = bild.farbe((i + 0.5) / n)
                    c.setFillColorRGB(*r)
                    c.rect(breite * mm * i / n, 4.5 * mm, breite * mm / n + 0.4, 3 * mm, 0, 1)
                c.setFillColorRGB(*bild.farbe(2.0))
                c.rect(breite * mm + 1 * mm, 4.5 * mm, 5 * mm, 3 * mm, 0, 1)
                c.setFont("Inter-Regular", 6.5)
                c.setFillColor(HexColor(LEISE))
                for i in range(5):
                    c.drawCentredString(breite * mm * i / 4, 1.5 * mm, f"{25 * i} %")
                c.drawString((breite + 7.5) * mm, 4.9 * mm, "über 100 %, Auslastungsgrad a")
        return Skala()

    # Inhalt
    def deckblatt(self):
        from reportlab.lib.colors import HexColor
        from reportlab.platypus import Table
        D, b = self.D, self.D["bericht"]
        gut = D["a"] <= 1
        self.dazu(self.p("Festigkeitsnachweis nach FKM", "titel"), self.p(f"{_x(self.name)}, {'statisch und Ermüdung' if D['a_e'] is not None else 'statisch'}, mit örtlichen Spannungen", "unter"))
        self.luft(5)
        m, (w, h) = self.netz.rahmen(*bild.ANSICHTEN["Schräg vorn"])
        self.dazu(self.ansicht(*bild.ANSICHTEN["Schräg vorn"], 170, 92, m, 1.08 * max(w, h * 170 / 92), marken=[(i + 1, q["ort"]) for i, q in enumerate(D["punkte"])]), self.skala())
        self.luft(4)
        farbe = GUT if gut else ROT
        t = Table([[self.p(f'<font name="Inter-SemiBold" size="15" color="{farbe}">{"Nachweis erfüllt" if gut else "Nachweis nicht erfüllt"}</font>'), self.p(f'<font name="Inter-SemiBold" size="15">a = {de(D["a"])}</font>', "zelle_r")]], [120 * self.mm, 50 * self.mm])
        t.setStyle([("BACKGROUND", (0, 0), (-1, -1), HexColor(FELD)), ("TOPPADDING", (0, 0), (-1, -1), 9), ("BOTTOMPADDING", (0, 0), (-1, -1), 11), ("LEFTPADDING", (0, 0), (-1, -1), 10), ("RIGHTPADDING", (0, 0), (-1, -1), 10), ("ROUNDEDCORNERS", [6, 6, 6, 6]), ("VALIGN", (0, 0), (-1, -1), "MIDDLE")])
        self.dazu(t)
        self.luft(4)
        w = D["aufgabe"].werkstoff
        z = [["Statischer Nachweis", f"a<sub>SK</sub> = {de(D['a_s'])} (zulässig 1,00), j<sub>ges</sub> = {de(D['statik'].j)}"]]
        if D["a_e"] is not None:
            z.append(["Ermüdungsnachweis", f"a<sub>BK</sub> = {de(D['a_e'])} (zulässig 1,00), j<sub>D</sub> = {de(D['ermuedung'].j * D['statik'].jS)}"])
        p = D["punkte"][0]
        z += [["Maßgebende Stelle", f"Stelle 1 bei x = {de(p['ort'][0], 1)}, y = {de(p['ort'][1], 1)}, z = {de(p['ort'][2], 1)} mm"], ["Werkstoff", _x(w.get("name", ""))], ["Masse", ansicht.gewicht(b["masse"])],
              ["Fertigung", _x((b.get("fertigung") or {}).get("titel") or "nicht festgelegt")], ["Datum", f"{datetime.date.today():%d.%m.%Y}, gerechnet mit Myzel {__version__}"]]
        self.dazu(self.tabelle(z, (50, 120), kopf=False))
        self.luft(9)
        self.dazu(self.tabelle([["Bearbeitet:", "", "Geprüft:", ""]], (22, 63, 20, 65), kopf=False))

    def annahmen(self):
        D, d = self.D, self.D["aufgabe"].d
        f, e, er = D["statik"], D["ermuedung"], d.get("ermuedung") or {}
        self.seite("1  Aufgabe, Ablauf und Annahmen")
        self.dazu(self.p("Nachgewiesen wird die Festigkeit des nichtgeschweißten Bauteils mit örtlichen, linear elastisch gerechneten Spannungen. Der Ablauf folgt der FKM-Richtlinie „Rechnerischer Festigkeitsnachweis für Maschinenbauteile“. Ein Punkt gilt als fest, wenn sein Auslastungsgrad a höchstens 1 ist."))
        self.dazu(self.p("Ablauf der Richtlinie und wo er hier steht", "h2"))
        z = [["Schritt", "Inhalt", "Abschnitt"], ["Nachweispunkte", "Stellen mit der höchsten Auslastung am ganzen Bauteil gesucht, nicht vorgegeben", "5"], ["Spannungskennwerte", "Spannungstensor und Hauptspannungen je Lastfall aus der FEM", "2, 6"],
             ["Werkstoffkennwerte", "R<sub>m</sub>, R<sub>p</sub> mit Größeneinfluss K<sub>d</sub> und Anisotropie K<sub>A</sub>", "4"], ["Konstruktionskennwerte", "plastische Stützzahl n<sub>pl</sub>" + (", dazu Rauheit, Stützwirkung, Mittelspannung" if e else ""), "4, 6"],
             ["Bauteilfestigkeit", "σ<sub>SK</sub>" + (" und σ<sub>BK</sub>" if e else ""), "6"], ["Sicherheitsfaktoren", "j<sub>m</sub>, j<sub>p</sub>, j<sub>G</sub>" + (", j<sub>F</sub>" if e else "") + " nach Schadensfolge und Prüfung", "4"], ["Nachweis", "Auslastungsgrad je Stelle und Lastfall", "6, 7"]]
        self.dazu(self.tabelle(z, (38, 110, 22), rechts=(2,)))
        self.dazu(self.p("Annahmen", "h2"))
        folgen = {"hoch": "hoch", "mittel": "mittel", "gering": "gering"}[er.get("folgen", "hoch")]
        z = [["Größe", "Festlegung", "Herkunft"], ["Schadensfolgen", folgen, "eingegeben" if "folgen" in er else "Vorgabe, strengster Fall"], ["Höchstlast tritt auf", "selten" if (d.get("fkm") or {}).get("selten") else "oft", "eingegeben" if "selten" in (d.get("fkm") or {}) else "Vorgabe, strengerer Fall"]]
        if f.guss:
            z.append(["Guss zerstörungsfrei geprüft", {"nein": "nein", "ja": "ja", "hochwertig": "ja, höhere Anforderungen"}[er.get("geprueft", "nein")], "eingegeben" if "geprueft" in er else "Vorgabe, strengster Fall"])
        if e:
            z.append(["Regelmäßige Inspektion", "ja" if er.get("inspektion") else "nein", "eingegeben" if "inspektion" in er else "Vorgabe, strengerer Fall"])
        z += [["Lastsicherheit j<sub>S</sub>", de(f.jS), "eingegeben" if (d.get("fkm") or {}).get("js") else "Vorgabe: Die Lasten enthalten ihre Sicherheit schon"], ["Formzahl K<sub>p</sub>", de(f.kp), "eingegeben" if (d.get("fkm") or {}).get("kp") else "gesetzt: Umlagerung der Spannung im Querschnitt wird nicht gutgeschrieben"],
              ["Temperatur, Umgebung", "Raumtemperatur, keine Korrosion", "gesetzt"], ["Werkstoffverhalten", "linear elastisch, isotrop", "gesetzt"], ["Eigenspannungen", "nicht angesetzt", "gesetzt"]]
        self.dazu(self.tabelle(z, (48, 48, 74)))
        if not D["eigenes"]:
            w = D["aufgabe"].d["werkstoff"]
            self.luft(2)
            self.dazu(self.p(f"Das Teil wurde in Myzel nicht nach FKM ausgelegt, sondern gegen {de(D['bericht']['grenze'], 0)} MPa von-Mises-Spannung{' (Sicherheit ' + de(w['sicherheit'], 1) + ' gegen die Streckgrenze)' if w.get('sicherheit') else ''}. Dieser Bericht weist es nachträglich nach. Soll die Form selbst nach FKM entstehen, unter Werkstoff den FKM-Nachweis wählen und neu berechnen."))

    def modell(self):
        D, b, auf = self.D, self.D["bericht"], self.D["aufgabe"]
        self.seite("2  Rechenmodell")
        n = b["nachweis"][-1]
        z = [["Geometrie", f"fertiger CAD-Körper, {de(b['cad']['volumen'] / 1000, 1)} cm³, ein geschlossener Volumenkörper"], ["Elemente", f"{de(D['elemente'], 0)} Tetraeder mit 10 Knoten, {de(D['knoten'], 0)} Knoten, Netzweite {de(n['netz'], 1)} mm, an Kerben feiner"],
             ["Löser", f"direkter Gleichungslöser ({D['loeser']}) in Myzel, größter Restfehler {_zehn(max(q['rest'] for q in D['faelle']))}"]]
        g = b.get("gegenprobe")
        if g:
            r = b["nachweis"][-1]["faelle"][g.get("fall") or 0]
            z.append(["Gegenprobe", f"{g['loeser']} auf demselben Netz: Verschiebung {de(g['u'], 4)} mm statt {de(r['u'], 4)} mm, höchste Vergleichsspannung {de(g.get('mises') or g['max'], 1)} MPa statt {de(r.get('mises') or r['max'], 1)} MPa"])
        k = b.get("feinnetz")
        z.append(["Netzkontrolle", f"mit {de(k['netz'], 1)} mm gerechnet ändert sich der Höchstwert um {de(100 * k['aenderung'], 1)} %" if k else "keine zweite Netzweite gerechnet. Die Gründlichkeit „Fein“ in Myzel rechnet sie mit, für eine Abgabe ist das zu empfehlen."])
        if D["ringe"]:
            z.append(["Starre Kopplungen", "Ein Rand von 3 mm um starr gekoppelte Flächen zählt nicht mit. Dort wächst die Spannung mit jeder Verfeinerung."])
        self.dazu(self.tabelle(z, (34, 136), kopf=False))
        self.luft(6)
        self.dazu(self.p("3  Lager und Lasten", "h1"))
        P, L = [], []
        for a in auf.anschluesse:
            if a.typ in ("lager", "last"):
                P.append((auf.global_(a.p), a.name, BLAU if a.typ == "lager" else KRAFT))
        for l in D["lasten"]:
            if np.linalg.norm(l["F"]) > 0:
                L.append((auf.global_(l["p"]), l["F"] @ auf.Q, f"{de(np.linalg.norm(l['F']), 0)} N" + (f", {l['name']}" if len(D["lasten"]) > 1 else "")))
        m, (w, h) = self.grau.rahmen(*bild.ANSICHTEN["Schräg vorn"])
        self.dazu(self.ansicht(*bild.ANSICHTEN["Schräg vorn"], 170, 82, m, 1.45 * max(w, h * 170 / 82), pfeile=L, punkte=P, netz=self.grau))
        z = [["Lager", "Lage in mm (x, y, z)", "Bindung"]]
        for a in auf.anschluesse:
            if a.typ == "lager":
                o = auf.global_(a.p)
                z.append([_x(a.name), ", ".join(de(q, 1) for q in o).replace(", ", " / "), ("elastischer Sitz " + de(a.sitz, 0) + " N/mm³" if a.sitz else "starr") + (", Drehung um die Achse frei" if a.dreht else ", fest eingespannt")])
        self.dazu(self.tabelle(z, (45, 55, 70)))
        self.luft(3)
        z = [["Lastfall", "Kraft in N (x / y / z)", "Betrag", "Moment in Nm (x / y / z)", "R", "Lastspiele"]]
        for l in D["lasten"]:
            F, M = l["F"] @ auf.Q, l["M"] @ auf.Q / 1000
            z.append([_x(l["name"]), " / ".join(de(q, 0) for q in F), de(np.linalg.norm(F), 0) + " N", " / ".join(de(q, 1) for q in M) if np.linalg.norm(M) > 1e-9 else "keins", "ruhend" if l["R"] >= 1 else de(l["R"], 2), "" if l["R"] >= 1 else de(l["spiele"], 0) if l["spiele"] else "dauerfest"])
        self.dazu(self.tabelle(z, (30, 44, 22, 40, 14, 22), rechts=(1, 2, 3, 4, 5)))
        self.luft(1)
        self.dazu(self.p("Koordinaten und Richtungen wie in der STEP-Datei. Die Kraft ist die Oberlast des Lastfalls, R das Verhältnis von Unter- zu Oberlast.", "leise"))

    def kennwerte(self):
        D, f, e, w = self.D, self.D["statik"], self.D["ermuedung"], self.D["aufgabe"].werkstoff
        self.seite("4  Kennwerte und Sicherheiten")
        d = D["aufgabe"].d
        er = d.get("ermuedung") or {}
        quelle = next((q for q in __import__("myzel.werkstoffe", fromlist=["x"])._mitgeliefert() if q["name"] == (w.get("name") or "").replace(" (angepasst)", "")), None)
        self.dazu(self.p(f"Werkstoff: {_x(w.get('name', ''))}, {GRUPPEN[f.gruppe]['titel']}. Elastizitätsmodul {de(f.E, 0)} MPa, Querkontraktionszahl {de(w['nu'], 3)}, Dichte {de(1e6 * w['rho'])} g/cm³." + (" Kennwerte aus der Datenbank von Myzel: " + ", ".join(_netz(q) for q in quelle["quelle"]) + "." if quelle and "(angepasst)" not in w.get("name", "") else " Kennwerte vom Anwender eingetragen.")))
        z = [["Zeichen", "Bedeutung", "Rechnung", "Wert"], ["R<sub>m,N</sub>, R<sub>p,N</sub>", "Zugfestigkeit, Streckgrenze", "Werkstoff", f"{de(f.rm, 0)} / {de(f.rp, 0)} MPa"], ["A", "Bruchdehnung", "Werkstoff", f"{de(100 * f.A, 1)} %"], ["s", "dickste Stelle", "größte Kugel, die ins Teil passt", f"{de(f.wand, 1)} mm"],
             ["K<sub>d,m</sub>, K<sub>d,p</sub>", "Größeneinfluss", "im Kennwert schon enthalten" if f.stufen else "Tab. 3.2.1", f"{de(f.K_dm, 3)} / {de(f.K_dp, 3)}"], ["K<sub>A</sub>", "Anisotropie", "Tab. 1.2.4" if not f.guss else "Guss: 1", de(f.K_A)],
             ["R<sub>m</sub>", "Zugfestigkeit im Bauteil", f"{de(f.rm, 0)} · {de(f.K_dm, 3)} · {de(f.K_A)}", f"{de(f.Rm, 1)} MPa"], ["R<sub>p</sub>", "Streckgrenze im Bauteil", f"{de(f.rp, 0)} · {de(f.K_dp, 3)} · {de(f.K_A)}", f"{de(f.Rp, 1)} MPa"],
             ["f<sub>σ</sub>, f<sub>τ</sub>", "Druck- und Schubfestigkeitsfaktor", "Tab. 3.2.5", f"{de(f.fs)} / {de(f.ft, 3)}"], ["q", "Anteil der Normalspannungshypothese", "(√3 - 1/f<sub>τ</sub>) / (√3 - 1)" if f.q else "zäher Werkstoff: 0", de(f.q, 3)]]
        if f.zaeh:
            z += [["f<sub>R</sub>", "Verfestigung", "0,5 · (1 + R<sub>m</sub> / R<sub>p</sub>)", de(f.fR, 3)], ["K<sub>p</sub>", "plastische Formzahl", "gesetzt", de(f.kp)],
                  ["ε<sub>ref</sub>, ε<sub>0</sub>", "ertragbare Dehnung: einachsig, Kleinstwert", ("A" if f.ft < 0.58 else "0,4 · A + R<sub>p</sub> / E") + "; Tab. 3.3.1", f"{de(100 * f.eref, 1)} / {de(100 * f.e0, 1)} %"]]
        else:
            z.append(["n<sub>pl</sub>", "plastische Stützzahl", "Bruchdehnung unter 6 %: keine", "1,00"])
        self.dazu(self.p("Statische Festigkeit", "h2"), self.tabelle(z, (25, 56, 56, 33), rechts=(3,)))
        z = [["Zeichen", "Bedeutung", "Rechnung", "Wert"]]
        if f.eigen:
            z.append(["j<sub>ges</sub>", "Gesamtsicherheit", "vom Anwender festgelegt", de(f.eigen)])
        else:
            z += [["j<sub>m</sub>, j<sub>p</sub>", "gegen Bruch, gegen Fließen", "Tab. 3.5.1", f"{de(f.jm)} / {de(f.jp)}"], ["j<sub>G</sub>", "Gussfaktor", "zerstörungsfreie Prüfung" if f.guss else "kein Guss", de(f.jG)]]
            if f.guss:
                z.append(["Δj", "Zuschlag für wenig dehnbaren Guss", "0,5 - √(A / 50 %), wenigstens 0", de(f.dj)])
            z += [["j<sub>S</sub>", "Lastsicherheit", "eingegeben" if (d.get("fkm") or {}).get("js") else "Vorgabe", de(f.jS)],
                  ["j<sub>ges</sub>", "Gesamtsicherheit", f"{de(f.jS)} · [{de(f.jG)} · max({de(f.jm)} · {de(f.Rp, 0)} / {de(f.Rm, 0)}; {de(f.jp)}) + {de(f.dj)}]", f"<b>{de(f.j, 3)}</b>"]]
        self.block(self.p("Sicherheit im statischen Nachweis", "h2"), self.tabelle(z, (25, 56, 56, 33), rechts=(3,)))
        if e:
            jF, jG = FOLGEN[er.get("folgen", "hoch")][bool(er.get("inspektion"))], GUSS[er.get("geprueft", "nein")] if GRUPPEN[e.gruppe]["guss"] else 1.0
            g = GRUPPEN[e.gruppe]
            z = [["Zeichen", "Bedeutung", "Rechnung", "Wert"], ["σ<sub>W,zd</sub>", "Wechselfestigkeit Zug-Druck", "eigener Kennwert" if e.eigen else f"{de(g['fw'])} · R<sub>m,N</sub>" if "fw" in g else "Versuchswert", f"{de(e.sw, 1)} MPa"],
                 ["K<sub>d</sub> · K<sub>A</sub>", "Größe und Anisotropie", "wie oben", de(e.groesse, 3)], ["K<sub>R</sub>", "Rauheitsfaktor", "im Kennwert enthalten" if "sw" in g and not e.eigen else f"1 - {de(g.get('ar', 0.22))} · lg({de(e.rz, 0)}) · lg(2 · {de(e.rm, 0)} / {de(g.get('rn', 400), 0)})", de(e.kr, 3)],
                 ["σ<sub>WK</sub>", "Bauteilwechselfestigkeit ohne Stützwirkung", "σ<sub>W,zd</sub> · K<sub>d</sub> · K<sub>A</sub> · K<sub>R</sub>", f"{de(e.sw * e.kr * e.groesse, 1)} MPa"], ["M<sub>σ</sub>", "Mittelspannungsempfindlichkeit", f"{de(g['am'])} · 10<super>-3</super> · R<sub>m</sub> + {de(g['bm'])}", de(e.M, 3)],
                 ["j<sub>F</sub>, j<sub>G</sub>", "Teilsicherheit, Gussfaktor", "Folgen, Inspektion, Prüfung", f"{de(jF)} / {de(jG)}"], ["j<sub>D</sub>", "Gesamtsicherheit Ermüdung", f"{de(f.jS)} · {de(jF)} · {de(jG)}", f"<b>{de(e.j * f.jS, 3)}</b>"]]
            self.block(self.p("Ermüdungsfestigkeit", "h2"), self.tabelle(z, (25, 56, 56, 33), rechts=(3,)))

    def ansichten(self):
        from reportlab.platypus import Table
        self.seite("5  Ansichten und kritische Stellen")
        self.dazu(self.p(f"Auslastungsgrad a, größter Wert aller Lastfälle{' und beider Nachweise' if self.D['a_e'] is not None else ''}. Alle sechs Ansichten haben denselben Maßstab."), self.skala())
        M, (b, h) = [(i + 1, q["ort"]) for i, q in enumerate(self.D["punkte"])], (84, 58)
        sechs = ("Vorn", "Hinten", "Links", "Rechts", "Oben", "Unten")
        R = {k: self.netz.rahmen(*bild.ANSICHTEN[k]) for k in bild.ANSICHTEN}
        weite = 1.12 * max(max(w, x * b / h) for w, x in (R[k][1] for k in sechs))
        z = [[self.ansicht(*bild.ANSICHTEN[k], b, h, R[k][0], weite, marken=M, titel=k, rahmen=True) for k in sechs[i:i + 2]] for i in (0, 2, 4)]
        t = Table(z, [86 * self.mm] * 2)
        t.setStyle([("LEFTPADDING", (0, 0), (-1, -1), 0), ("RIGHTPADDING", (0, 0), (-1, -1), 0), ("TOPPADDING", (0, 0), (-1, -1), 2), ("BOTTOMPADDING", (0, 0), (-1, -1), 3)])
        self.dazu(t)
        from reportlab.platypus import PageBreak
        self.dazu(PageBreak())
        for k in ("Schräg vorn", "Schräg hinten"):
            self.dazu(self.ansicht(*bild.ANSICHTEN[k], 170, 78, R[k][0], 1.08 * max(R[k][1][0], R[k][1][1] * 170 / 78), marken=M, titel=k, rahmen=True))
            self.luft(2)
        z = [["Stelle", "x", "y", "z in mm", "maßgebend", "σ<sub>v</sub> in MPa", "a<sub>SK</sub>"] + (["a<sub>BK</sub>"] if self.D["a_e"] is not None else []) + ["a"]]
        for i, q in enumerate(self.D["punkte"]):
            k = _massgebend(q)
            z.append([str(i + 1), *(de(x, 1) for x in q["ort"]), ("Ermüdung" if q["a_e"] is not None and q["a_e"] > q["a_s"] else "statisch") + (f", {_x(k['name'])}" if len(q["faelle"]) > 1 else ""), de(max(p["statisch"]["v"] for p in q["faelle"]), 1), de(q["a_s"])] + ([de(q["a_e"])] if q["a_e"] is not None else []) + [f"<b>{de(q['a'])}</b>"])
        n = len(z[0])
        self.block(self.p("Kritische Stellen", "h2"), self.tabelle(z, (14, 16, 16, 18, 42, 22, 16) + ((16,) if n == 9 else ()) + (14,), rechts=tuple(k for k in range(n) if k not in (0, 4))),
                   self.p("Jede Stelle ist der höchste Wert in ihrer Umgebung. Zwischen zwei Stellen liegen wenigstens 11 % der Bauteilgröße.", "leise"))

    def stelle(self, nr, q):
        """Eine Seite je kritischer Stelle: Ausschnitt und Rechnung am maßgebenden Lastfall."""
        from reportlab.platypus import Table
        D, f, e = self.D, self.D["statik"], self.D["ermuedung"]
        self.seite(f"6.{nr}  Stelle {nr}")
        n = self.netz.nor[np.argmin(((self.netz.V - q["ort"])**2).sum(1))]
        gross = float(np.linalg.norm(np.ptp(self.netz.V, axis=0)))
        n, oben = self.blick(np.asarray(q["ort"]), n, 0.22 * gross)
        k = max(q["faelle"], key=lambda p: p["statisch"]["a"])
        s, r = k["statisch"], k["s"]
        nah = self.ansicht(-n, oben, 78, 58, q["ort"], 0.22 * gross, marken=[(nr, q["ort"])], rahmen=True)
        lage = [["Lage", " / ".join(de(x, 1) for x in q["ort"]) + " mm"], ["Knoten", de(q["knoten"] + 1, 0)], ["Lastfall", _x(k["name"])], ["σ<sub>xx</sub> / σ<sub>yy</sub> / σ<sub>zz</sub>", " / ".join(de(x, 1) for x in self._step(r)[:3]) + " MPa"],
                ["τ<sub>xy</sub> / τ<sub>yz</sub> / τ<sub>xz</sub>", " / ".join(de(x, 1) for x in self._step(r)[3:]) + " MPa"], ["σ<sub>1</sub> / σ<sub>2</sub> / σ<sub>3</sub>", " / ".join(de(x, 1) for x in s["haupt"]) + " MPa"], ["Auslastungsgrad", f"<b>a = {de(q['a'])}</b>, {'hält' if q['a'] <= 1 else 'hält nicht'}"]]
        alt, self.breite = self.breite, 88.0
        t = self.tabelle(lage, (34, 54), kopf=False)
        self.breite = alt
        t = Table([[nah, t]], [82 * self.mm, 88 * self.mm])
        t.setStyle([("LEFTPADDING", (0, 0), (-1, -1), 0), ("RIGHTPADDING", (0, 0), (-1, -1), 0), ("VALIGN", (0, 0), (-1, -1), "TOP")])
        self.dazu(t)
        h = s["haupt"]
        gew = [x if x > 0 else x / f.fs for x in h]
        z = [["Größe", "Rechnung", "Wert"], ["Vergleichsspannung nach von Mises", "√(½ · [(σ<sub>1</sub>-σ<sub>2</sub>)² + (σ<sub>2</sub>-σ<sub>3</sub>)² + (σ<sub>3</sub>-σ<sub>1</sub>)²])", f"{de(s['vm'], 1)} MPa"], ["Mittlere Spannung σ<sub>H</sub>", f"({' + '.join(_k(x) for x in h)}) / 3", f"{de(s['sh'], 1)} MPa"], ["Mehrachsigkeit h", f"{de(s['sh'], 1)} / {de(s['vm'], 1)}" + (", wenigstens 0" if s["sh"] < 0 else ""), de(s["h"], 3)]]
        if f.fs > 1 and min(h) < 0:
            z.append(["Druck abgewertet", f"negative Hauptspannungen / {de(f.fs)}", " / ".join(de(x, 1) for x in gew) + " MPa"])
        if f.q:
            z += [["σ<sub>NH</sub>, σ<sub>GH</sub>", "Normalspannungs-, Gestaltänderungsenergiehypothese", f"{de(s['nh'], 1)} / {de(s['gh'], 1)} MPa"]]
        z.append(["Vergleichsspannung σ<sub>v</sub>", f"{de(f.q, 3)} · {de(s['nh'], 1)} + {de(1 - f.q, 3)} · {de(s['gh'], 1)}" if f.q else "σ<sub>GH</sub>", f"{de(s['v'], 1)} MPa"])
        if f.zaeh:
            z += [["Ertragbare Dehnung ε<sub>ertr</sub>", f"{de(f.e0, 3)} + 0,3 · (({de(f.eref, 3)} - {de(f.e0, 3)}) / 0,3)<super>3h</super>, h wenigstens 1/3", f"{de(100 * s['dehnung'], 2)} %"],
                  ["Plastische Stützzahl n<sub>pl</sub>", f"min(√({de(f.E, 0)} · {de(s['dehnung'], 4)} / {de(f.Rp, 0)}); {de(f.fR, 3)} · {de(f.kp)}) = min({de(s['n_dehnung'])}; {de(f.fR * f.kp, 3)})", de(s["n_pl"], 3)]]
        z += [["Bauteilfestigkeit σ<sub>SK</sub>", f"{de(s['n_pl'], 3)} · {de(f.Rp, 1)}", f"{de(s['sigma_SK'], 1)} MPa"], ["Zulässige Spannung", f"{de(s['sigma_SK'], 1)} / {de(f.j, 3)}" + (", begrenzt auf R<sub>p</sub>" if s["gedeckelt"] else ""), f"{de(s['zul'], 1)} MPa"]]
        if s["hydro"]:
            z.append(["Allseitiger Zug oder Druck", f"|h| über 4/3: dazu σ<sub>H</sub> · {de(0.75 + 0.65 * f.q, 3)} gegen {de(f.grenze(H_MAX), 1)} MPa", "maßgebend, wenn größer"])
        z.append(["<b>Auslastungsgrad a<sub>SK</sub></b>", f"{de(s['v'], 1)} / {de(s['zul'], 1)}", f"<b>{de(s['a'], 3)}</b>"])
        self.dazu(self.p("Statischer Nachweis", "h2"), self.tabelle(z, (50, 80, 40), rechts=(2,), fett=(len(z) - 1,)))
        E = [p for p in q["faelle"] if p["ermuedung"]]
        if E:
            k = max(E, key=lambda p: p["ermuedung"]["a"])
            m, g, js = k["ermuedung"], GRUPPEN[e.gruppe], f.jS
            H = m["haupt"]
            zug, druck = m["sigma_WK"] * m["K_AK"][0] * m["K_BK"] * m["n_sigma"], m["sigma_WK"] * m["K_AK"][1] * m["K_BK"] * m["n_sigma"]
            deckel = 0.75 * e.rp
            z = [["Größe", "Rechnung", "Wert"], ["Lastfall", f"{_x(k['name'])}, R = {de(m['R'])}, " + (f"{de(m['spiele'], 0)} Lastspiele" if m["spiele"] else "dauerfest"), ""],
                 ["Amplituden σ<sub>a,1…3</sub>", f"(1 - R) / 2 = {de((1 - m['R']) / 2)} mal Hauptspannung", " / ".join(de(x, 1) for x in m["amplitude"]) + " MPa"], ["Mittelspannungen σ<sub>m,1…3</sub>", f"(1 + R) / 2 = {de((1 + m['R']) / 2)} mal Hauptspannung", " / ".join(de(x, 1) for x in m["mittel"]) + " MPa"],
                 ["Bezogenes Spannungsgefälle G", "aus der FEM, senkrecht zur Oberfläche", f"{de(m['G'], 3)} 1/mm"], ["Stützzahl n<sub>σ</sub>", "nach Stieler, G höchstens 1/mm", de(m["n_sigma"], 3)],
                 ["Mittelspannungsfaktor K<sub>AK</sub>", f"M<sub>σ</sub> = {de(e.M, 3)}, Zug und Druck", f"{de(m['K_AK'][0], 3)} / {de(m['K_AK'][1], 3)}"], ["Betriebsfestigkeitsfaktor K<sub>BK</sub>", "Lastspiele gegen N<sub>D</sub> = " + (f"{de(e.nd, 0)}"), de(m["K_BK"], 3)],
                 ["Ertragbare Amplitude σ<sub>BK</sub>", f"{de(m['sigma_WK'], 1)} · K<sub>AK</sub> · {de(m['K_BK'], 3)} · {de(m['n_sigma'], 3)}, höchstens {de(deckel, 0)} (0,75 R<sub>p</sub>)", f"{de(min(zug, deckel), 1)} / {de(min(druck, deckel), 1)} MPa"],
                 ["Vergleich", (f"{de(e.q, 3)} · {de(m['nh'], 3)} + {de(1 - e.q, 3)} · {de(m['gh'], 3)}" if e.q else "Gestaltänderungsenergiehypothese") + f", j<sub>D</sub> = {de(m['j'], 3)} enthalten" + (", Grenze 0,75 R<sub>p</sub> maßgebend" if m["deckel"] else ""), de(m["a"], 3)]]
            if len(E) > 1:
                z.append(["Alle schwingenden Lastfälle", f"(Σ a<sub>i</sub><super>{de(e.k, 0)}</super>)<super>1/{de(e.k, 0)}</super> = nach Miner aus " + ", ".join(de(p["ermuedung"]["a"]) for p in E), de(q["a_e"], 3)])
            z.append(["<b>Auslastungsgrad a<sub>BK</sub></b>", "", f"<b>{de(q['a_e'], 3)}</b>"])
            self.block(self.p("Ermüdungsnachweis", "h2"), self.tabelle(z, (50, 78, 42), rechts=(2,), fett=(len(z) - 1,)))

    def blick(self, ort, n, weite):
        """Blickrichtung auf eine Stelle: möglichst senkrecht, aber so, dass nichts davor liegt."""
        e = np.linalg.svd(n[None])[2][1:]
        wahl = [n] + [np.cos(w) * n + np.sin(w) * (np.cos(p) * e[0] + np.sin(p) * e[1]) for w in np.radians((20, 40, 60, 75)) for p in np.arange(8) * np.pi / 4]
        for v in wahl:
            oben = (0, 0, 1) if abs(v[2]) < 0.9 else (0, 1, 0)
            _, ab, tiefe = self.netz.zeichne(-v, oben, ort, weite, (160, 120), fein=1)
            if bild.sichtbar(ab, tiefe, ort, 0.03 * 160):
                return v, oben
        return n, (0, 0, 1) if abs(n[2]) < 0.9 else (0, 1, 0)

    def _step(self, s):
        """Spannungstensor aus den Achsen der Rechnung in die der STEP-Datei."""
        Q = self.D["aufgabe"].Q
        M = Q.T @ np.array([[s[0], s[3], s[5]], [s[3], s[1], s[4]], [s[5], s[4], s[2]]]) @ Q
        return [M[0, 0], M[1, 1], M[2, 2], M[0, 1], M[1, 2], M[0, 2]]

    def ergebnis(self):
        D, f, e = self.D, self.D["statik"], self.D["ermuedung"]
        self.seite("7  Ergebnis")
        z = [["Lastfall", *(f"Stelle {i + 1}" for i in range(len(D["punkte"])))]]
        for i, l in enumerate(D["lasten"]):
            z.append([_x(l["name"]) + (", statisch" if e else ""), *(de(q["faelle"][i]["statisch"]["a"]) for q in D["punkte"])])
            if e and l["R"] < 1:
                z.append([_x(l["name"]) + ", Ermüdung", *(de(q["faelle"][i]["ermuedung"]["a"]) for q in D["punkte"])])
        z.append(["<b>maßgebend</b>", *(f"<b>{de(q['a'])}</b>" for q in D["punkte"])])
        self.dazu(self.p("Auslastungsgrad je Lastfall und Stelle", "h2"), self.tabelle(z, (50,) + (120 / len(D["punkte"]),) * len(D["punkte"]), rechts=range(1, len(z[0])), fett=(len(z) - 1,)))
        self.luft(3)
        gut, p = D["a"] <= 1, D["punkte"][0]
        art = "Ermüdung" if p["a_e"] is not None and p["a_e"] > p["a_s"] else "statische Überlastung"
        self.dazu(self.p(f"<b>Das Bauteil {'hält' if gut else 'hält nicht'}.</b> Maßgebend ist Stelle 1, Lastfall {_x(_massgebend(p)['name'])}, Versagensart {art}, mit a = {de(D['a'])}. " + ("Damit ist die Festigkeit ausgeschöpft." if gut and D["a"] > 0.99 else f"Bis zur Grenze der Richtlinie bleiben {de(100 * (1 / D['a'] - 1), 0)} % Last." if gut else f"Die Last müsste auf {de(100 / D['a'], 0)} % sinken, oder die Stelle braucht mehr Querschnitt, einen größeren Radius oder einen festeren Werkstoff.")))
        k = D["bericht"].get("knicken")
        if k and k.get("faktor"):
            self.dazu(self.p(f"Knicken ist nicht Teil der Richtlinie, wurde aber mitgerechnet: Das Teil knickt beim {de(k['faktor'], 1)}-fachen der Last, gefordert ist das {de(k['soll'], 1)}-fache."))
        v = D["bericht"].get("verschiebung")
        if v:
            self.dazu(self.p(f"Auch die Verschiebung ist nicht Teil der Richtlinie: {'Der Lastpunkt' if v['ort'] == 'last' else 'Die am weitesten bewegte Stelle'} bewegt sich um {de(v['ist'], 3)} mm, erlaubt sind {de(v['max'], 3)} mm."))
        self.dazu(self.p("Wo diese Rechnung von der Richtlinie abweicht", "h2"))
        L = ["K<sub>p</sub> = 1, solange nichts anderes eingetragen ist. Eine Umlagerung der Spannung im Querschnitt wird nicht gutgeschrieben (strenger)."] if f.kp == 1 else [f"K<sub>p</sub> = {de(f.kp)} stammt aus der Eingabe und ist gesondert zu belegen."]
        if f.kp == 1:
            L.append("Die zulässige Spannung geht nie über R<sub>p</sub>, damit das Teil unter Betriebslast elastisch bleibt (strenger).")
        if f.guss:
            L.append("Der Zuschlag für wenig dehnbaren Guss rechnet mit 50 % statt 24 % Bezugsdehnung (strenger).")
        else:
            L.append("Der Anisotropiefaktor gilt für jede Richtung, weil die Stränge quer und längs zur Walzrichtung laufen (strenger).")
        if e:
            L.append("Randschichtverfestigung und Kerbwirkungszahl im Rauheitsfaktor sind weggelassen (strenger).")
            L.append("Die Stützzahl folgt Stieler aus dem Spannungsgefälle der FEM.")
            if e.gruppe in AUSSERHALB:
                L.append("Dieser Werkstoff liegt beim Ermüdungsnachweis außerhalb der Richtlinie, das Ergebnis ist ein Schätzwert.")
        self.dazu(*(self.p(f"{i + 1}.  {t}") for i, t in enumerate(L)))
        self.dazu(self.p("Grenzen der Aussage", "h2"))
        self.dazu(self.p("Der Nachweis gilt für die angegebenen Lasten, Lager und Kennwerte und für das nichtgeschweißte Bauteil bei Raumtemperatur ohne Korrosion. Lagersteifigkeit und Lastannahmen sind Eingaben und nicht Teil der Prüfung. " + ("" if D["bericht"].get("feinnetz") else "Die Spannungen stammen aus einer Netzweite, der Netzeinfluss ist nicht beziffert. ") + "Formeln und Beiwerte stammen aus frei zugänglichen Darstellungen der Richtlinie (winLIFE, FKM QUICKCHECK). Vor einer verbindlichen Freigabe sind sie mit der gültigen Ausgabe abzugleichen."))
        self.dazu(self.p("Quellen", "h2"), self.p("FKM-Richtlinie „Rechnerischer Festigkeitsnachweis für Maschinenbauteile“, Forschungskuratorium Maschinenbau. Beiwerte nach winLIFE, FKM QUICKCHECK, stz-verkehr.de. " + ("Stützwirkung nach Stieler, Beiwerte aus Schlecht, Maschinenelemente 1. Ablauf des Ermüdungsnachweises nach Kaur (TH Ingolstadt 2021) und Fürst (TU Berlin)." if e else ""), "leise"))


def _x(t):
    return str(t).replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")


def _zehn(x):
    """1,9 · 10⁻¹⁴"""
    if not x > 0:
        return "0"
    e = int(np.floor(np.log10(x)))
    return f"{de(x / 10.0**e, 1)} · 10<super>{e}</super>"


def _netz(q):
    """Quelle als kurzer Name, bei Internetseiten mit Verweis auf die ganze Adresse."""
    q = str(q)
    return f'<a href="{_x(q)}" color="{BLAU}">{_x(urlparse(q).netloc.removeprefix("www."))}</a>' if q.startswith("http") else _x(q)


def _k(x):
    return f"({de(x, 1)})" if x < 0 else de(x, 1)


def _massgebend(q):
    """Lastfall, der an dieser Stelle die größte Auslastung bringt."""
    return max(q["faelle"], key=lambda p: max(p["statisch"]["a"], (p["ermuedung"] or {}).get("a", 0)))


def schreibe(ordner, ziel, name="Bauteil"):
    """Nachweis zum Ergebnis im Ordner als PDF. Rückgabe: Pfad."""
    from reportlab.lib.colors import HexColor
    from reportlab.lib.pagesizes import A4
    from reportlab.lib.units import mm
    from reportlab.pdfgen.canvas import Canvas
    from reportlab.platypus import SimpleDocTemplate
    b = _Bau(daten(ordner), name)
    b.deckblatt()
    b.annahmen()
    b.modell()
    b.kennwerte()
    b.ansichten()
    for i, q in enumerate(b.D["punkte"]):
        b.stelle(i + 1, q)
    b.ergebnis()

    class Blatt(Canvas):
        """Kennt am Ende die Seitenzahl."""

        def __init__(self, *a, **k):
            super().__init__(*a, **k)
            self.merk = []

        def showPage(self):
            self.merk.append(dict(self.__dict__))
            self._startPage()

        def save(self):
            for i, z in enumerate(self.merk):
                self.__dict__.update(z)
                self.setFont("Inter-Regular", 7)
                self.setFillColor(HexColor(LEISE))
                self.drawString(20 * mm, 11 * mm, f"{name}, Festigkeitsnachweis nach FKM")
                self.drawRightString(190 * mm, 11 * mm, f"Seite {i + 1} von {len(self.merk)}")
                super().showPage()
            super().save()
    ziel = Path(ziel)
    neu = ziel.with_suffix(".neu")
    d = SimpleDocTemplate(str(neu), pagesize=A4, leftMargin=20 * mm - 6, rightMargin=20 * mm - 6, topMargin=17 * mm, bottomMargin=17 * mm, title=f"Festigkeitsnachweis nach FKM: {name}", author="", creator=f"Myzel {__version__}", lang="de")
    d.build(b.S, canvasmaker=Blatt)
    neu.replace(ziel)
    return ziel
