# Urheber: Tristan Glas, © 2026
"""Das fertige Rechenmodell für andere FEM-Programme: Netz, Werkstoff, Lager und Last, bereit zum Lösen.

Einheiten überall mm, N, t, MPa. Netz und Randbedingungen sind dieselben wie im eigenen Nachweis:
  starrer Sitz      alle Knoten der Bohrung folgen dem Bezugspunkt
  elastischer Sitz  je Sitzknoten ein deckungsgleicher Hilfsknoten, der dem Bezugspunkt folgt, dazwischen drei Federn in x, y und z
  verteilte Last    fertige Kräfte an den Knoten der Fläche
Am Lager sind die Wege des Bezugspunkts fest und alle Drehungen außer der um die Bohrungsachse.
CalculiX hat in nachweis.schreibe_inp seine eigene Fassung, weil PrePoMax beim Einlesen Karten verwirft.

Die Mittelknoten zählen in allen Programmen hier gleich: 12, 23, 31, 14, 24, 34."""
import json
import re
import unicodedata
import zipfile
from pathlib import Path
from types import SimpleNamespace

import numpy as np

from . import nachweis
from .direkt import knotenflaeche

PROGRAMME = [                                                   # Kürzel, Name, wofür noch, Endung
    ("calculix", "CalculiX", "auch PrePoMax", ".inp"),
    ("abaqus", "Abaqus", "", ".inp"),
    ("ansys", "Ansys", "Mechanical APDL, in Workbench über External Model", ".cdb"),
    ("nastran", "Nastran", "MSC, Simcenter, Femap, HyperMesh, Inventor", ".bdf"),
    ("aster", "Code_Aster", "auch Salome-Meca", ".zip"),
]
ENDUNG = {k: e for k, _, _, e in PROGRAMME}


def _ascii(s):
    s = str(s).translate({196: "Ae", 214: "Oe", 220: "Ue", 228: "ae", 246: "oe", 252: "ue", 223: "ss"})
    return "".join(c for c in unicodedata.normalize("NFKD", s) if 32 <= ord(c) < 127)


def bindungen(X, T, satz, auf, last):
    """Was hängt woran? Liste aus Lagern und Lastflächen mit den Knoten ab 0. Jeder Knoten gehört nur zu einer, starre Sitze haben Vorrang.
    Lager: art "lager", dazu achse, quer und dreht. Lastflächen teilen sich den Lastpunkt."""
    kenn, sitz = nachweis.kennungen(auf), {a.name: a.sitz or 0 for a in auf.anschluesse}
    roh = [SimpleNamespace(art="lager", name=kenn[a.name], titel=a.name, k=satz[a.name], p=np.asarray(a.p, float), a=np.asarray(a.a, float), s=np.asarray(a.s, float), dreht=bool(a.dreht), sitz=a.sitz or 0)
           for a in auf.anschluesse if a.typ == "lager"]
    if not last.get("verteilt"):
        for j, q in enumerate(sorted({sitz[n] for n in last["an"]})):
            roh.append(SimpleNamespace(art="last", name="LAST" + "B" * j, titel=last["name"], k=np.unique(np.concatenate([satz[n] for n in last["an"] if sitz[n] == q])), p=np.asarray(last["p"], float), sitz=q))
    vergeben, aus = np.zeros(len(X), bool), []
    for b in sorted(roh, key=lambda b: bool(b.sitz)):
        k = np.asarray(b.k)
        A = knotenflaeche(X, T, k) if b.sitz else np.ones(len(k))
        frei = (A > 0) & ~vergeben[k]
        b.k, b.c = k[frei], (A[frei] * b.sitz if b.sitz else None)      # c: Federsteifigkeit je Knoten in N/mm
        vergeben[b.k] = True
        aus.append(b)
    return aus


class Modell:
    """Nummerierung für alle Schreiber: Bauteilknoten ab 1, dann Hilfsknoten elastischer Sitze, dann Bezugspunkte."""

    def __init__(self, X, T, satz, auf, last):
        self.X, self.T, self.last, self.w = np.asarray(X, float), np.asarray(T), last, auf.werkstoff
        self.name = _ascii(last.get("name") or "Last")
        self.stoff = re.sub(r"[^A-Z0-9]+", "_", _ascii(self.w.get("name") or "").upper()).strip("_")[:60] or "WERKSTOFF"
        self.B, n = bindungen(X, T, satz, auf, last), len(self.X)
        for b in self.B:
            b.folgt = b.k + 1                                   # was dem Bezugspunkt folgt
            if b.sitz:
                b.folgt = np.arange(n + 1, n + 1 + len(b.k))
                n += len(b.k)
        self.lastpunkt = None
        for b in self.B:
            if b.art == "last" and self.lastpunkt:
                b.ref = self.lastpunkt
                continue
            n += 1
            b.ref = n
            if b.art == "last":
                self.lastpunkt = n
        self.N = n
        self.punkte = {b.ref: b.p for b in self.B}
        self.kraefte = nachweis.knotenkraefte(X, T, satz, last) if last.get("verteilt") else None
        self.rho = float(self.w["rho"]) / 1000                  # kg/mm³ in t/mm³

    def knoten(self):
        """(Nummern, Koordinaten) aller Knoten."""
        P = [self.X] + [self.X[b.k] for b in self.B if b.sitz] + [np.array([self.punkte[i]]) for i in sorted(self.punkte)]
        return np.arange(1, self.N + 1), np.vstack(P)

    def federgruppen(self, b):
        """Steifigkeiten auf 1,3 % gebündelt, sonst bräuchte jede Feder ihren eigenen Kennwert: (Steifigkeit, Stellen in b.k)."""
        stufe = np.round(np.log(b.c) * 40)
        for g in np.unique(stufe):
            j = np.nonzero(stufe == g)[0]
            yield float(b.c[j].mean()), j


def _reihen(k, n, trenner=","):
    k = [str(i) for i in k]
    return [trenner.join(k[i:i + n]) for i in range(0, len(k), n)]


def abaqus(m):
    N, P = m.knoten()
    n = len(m.X)
    z = ["*HEADING", f"Myzel, {m.name}, mm N t MPa", "*NODE, NSET=TEILKNOTEN"]
    z += ["%d, %.13g, %.13g, %.13g" % (i, *p) for i, p in zip(N[:n], P[:n])]
    if m.N > n:
        z += ["*NODE"] + ["%d, %.13g, %.13g, %.13g" % (i, *p) for i, p in zip(N[n:], P[n:])]
    z.append("*ELEMENT, TYPE=C3D10, ELSET=TEIL")
    z += [", ".join(map(str, t)) for t in (np.c_[np.arange(len(m.T)), m.T] + 1).tolist()]
    z += [f"*MATERIAL, NAME={m.stoff}", "*ELASTIC", f"{m.w['E']}, {m.w['nu']}", "*DENSITY", f"{m.rho:.6g}", f"*SOLID SECTION, ELSET=TEIL, MATERIAL={m.stoff}"]
    e, rand, kennwerte = len(m.T), [], []
    for b in m.B:
        z += [f"*NSET, NSET=B{b.name}", *_reihen(b.folgt, 12, ", ")]
        if b.sitz:
            for g, (c, j) in enumerate(m.federgruppen(b), 1):
                for d in (1, 2, 3):
                    z.append(f"*ELEMENT, TYPE=SPRING2, ELSET=F{b.name}_{g}_{d}")
                    z += [f"{e + i + 1}, {b.folgt[q]}, {b.k[q] + 1}" for i, q in enumerate(j)]
                    e += len(j)
                    kennwerte += [f"*SPRING, ELSET=F{b.name}_{g}_{d}", f"{d}, {d}", f"{c:.6E}"]
        if b.art == "lager" or b.ref == m.lastpunkt and not any(q.startswith("*NSET, NSET=RLAST") for q in z):
            z += [f"*NSET, NSET=R{b.name}", str(b.ref)]
        z += [f"*SURFACE, TYPE=NODE, NAME=S{b.name}", f"B{b.name}", f"*COUPLING, CONSTRAINT NAME=K{b.name}, REF NODE={b.ref}, SURFACE=S{b.name}", "*KINEMATIC", "1, 3"]
        if b.art == "lager":
            rand.append(f"R{b.name}, 1, 3")
            gerade = np.nonzero(np.abs(b.a) > (1 - 1e-9) * np.linalg.norm(b.a))[0]
            if not b.dreht:
                rand.append(f"R{b.name}, 4, 6")
            elif len(gerade):                                   # Bohrungsachse längs x, y oder z
                rand += [f"R{b.name}, {d}" for d in (4, 5, 6) if d != 4 + gerade[0]]
            else:                                               # sonst örtliche 1-Achse des Bezugspunkts = Bohrungsachse
                z += [f"*TRANSFORM, NSET=R{b.name}, TYPE=R", ", ".join("%.13g" % c for c in (*b.a, *b.s))]
                rand.append(f"R{b.name}, 5, 6")
    z += kennwerte
    z += [f"*STEP, NAME={re.sub(r'[^A-Za-z0-9]+', '_', m.name).strip('_')[:60] or 'Last'}, PERTURBATION", "*STATIC", "*BOUNDARY", *rand, "*CLOAD"]
    if m.kraefte is not None:
        z += [f"{i + 1}, {d + 1}, {f[d]:.9g}" for i, f in zip(*m.kraefte) for d in range(3) if f[d]]
    else:
        z += [f"RLAST, {d + 1}, {v:.9g}" for d, v in enumerate([*m.last["F"], *m.last["M"]]) if v]
    z += ["*OUTPUT, FIELD", "*NODE OUTPUT", "U, RF", "*ELEMENT OUTPUT, ELSET=TEIL", "S", "*END STEP"]
    return "\n".join(z) + "\n"


def nastran(m):
    N, P = m.knoten()
    f16 = lambda x: f"{x:16.9E}"  # noqa: E731
    dreh = {b.ref: j for j, b in enumerate((b for b in m.B if b.art == "lager"), 1)}      # Achsen der Bezugspunkte, 1 = Bohrungsachse
    z = [f"$ Myzel, {m.name}, mm N t MPa", "SOL 101", "CEND", f"TITLE = Myzel {m.name}"[:70], "ECHO = NONE", "SUBCASE 1", "  SPC = 1", "  LOAD = 1", "  DISPLACEMENT(PLOT) = ALL",
         "  STRESS(PLOT,VONMISES) = ALL", "  SPCFORCES(PRINT) = ALL", "BEGIN BULK", "PARAM,POST,-1"]
    for b in m.B:
        if b.ref in dreh:                                       # z-Achse und ein Punkt in der xz-Ebene legen das System fest
            x, q = b.a / np.linalg.norm(b.a), np.cross(b.a, b.s)
            A, B, C = b.p, b.p + q / np.linalg.norm(q), b.p + x
            w = [f16(v) for v in (*A, *B, *C)]
            z += [f"{'CORD2R*':8}{dreh[b.ref]:16d}{0:16d}{w[0]}{w[1]}", f"{'*':8}{w[2]}{w[3]}{w[4]}{w[5]}", f"{'*':8}{w[6]}{w[7]}{w[8]}"]
    for i, p in zip(N, P):
        z += [f"{'GRID*':8}{i:16d}{'':16}{f16(p[0])}{f16(p[1])}", f"{'*':8}{f16(p[2])}{dreh[i] if i in dreh else '':>16}"]
    z += [f"MAT1    {1:8d}{f"{m.w['E']:.0f}.":>8}{'':8}{m.w['nu']:8.4f}{m.rho:8.1E}", f"PSOLID  {1:8d}{1:8d}"]
    acht = lambda q: "".join(f"{v:8d}" for v in q)  # noqa: E731
    for i, t in enumerate((m.T + 1).tolist(), 1):
        z += [f"CTETRA  {i:8d}{1:8d}{acht(t[:6])}", f"{'+':8}{acht(t[6:])}"]
    e = len(m.T)
    for b in m.B:
        e += 1
        z.append(f"RBE2    {e:8d}{b.ref:8d}{123:8d}{acht(b.folgt[:5])}")
        z += [f"{'+':8}{acht(b.folgt[i:i + 8])}" for i in range(5, len(b.folgt), 8)]
        for q, t, c in zip(b.k + 1, b.folgt, b.c if b.sitz else ()):
            for d in (1, 2, 3):
                e += 1
                z += [f"{'CELAS2*':8}{e:16d}{f16(c)}{q:16d}{d:16d}", f"{'*':8}{t:16d}{d:16d}"]
        if b.art == "lager":
            z.append(f"SPC1    {1:8d}{12356 if b.dreht else 123456:8d}{b.ref:8d}")
    if m.kraefte is not None:
        L = [("FORCE*", i + 1, f) for i, f in zip(*m.kraefte)]
    else:
        L = [(k, m.lastpunkt, v) for k, v in (("FORCE*", m.last["F"]), ("MOMENT*", m.last["M"])) if np.any(v)]
    for k, i, v in L:
        z += [f"{k:8}{1:16d}{i:16d}{0:16d}{f16(1.0)}", f"{'*':8}{f16(v[0])}{f16(v[1])}{f16(v[2])}"]
    return "\n".join(z + ["ENDDATA"]) + "\n"


def ansys(m):
    N, P = m.knoten()
    z = ["/COM, Myzel, mm N t MPa", f"/TITLE, Myzel {m.name.replace(',', ' ')}"[:72], "/PREP7", "ET,1,SOLID187", f"MP,EX,1,{m.w['E']}", f"MP,PRXY,1,{m.w['nu']}", f"MP,DENS,1,{m.rho:.6g}",
         "ET,2,MASS21,,,0", "R,2,0,0,0,0,0,0", "ET,3,COMBIN14,,1", "ET,4,COMBIN14,,2", "ET,5,COMBIN14,,3", f"NBLOCK,6,SOLID,{m.N},{m.N}", "(3i9,6e21.13e3)"]
    e21 = lambda x: re.sub(r"E([+-])(\d\d)$", r"E\g<1>0\2", f"{x:.13E}").rjust(21)  # noqa: E731
    z += [f"{i:9d}{0:9d}{0:9d}{e21(p[0])}{e21(p[1])}{e21(p[2])}" for i, p in zip(N, P)]
    z += ["N,R5.3,LOC,-1,", f"EBLOCK,19,SOLID,{len(m.T)},{len(m.T)}", "(19i9)"]
    neun = lambda q: "".join(f"{v:9d}" for v in q)  # noqa: E731
    for i, t in enumerate((m.T + 1).tolist(), 1):
        z += [neun([1, 1, 1, 1, 0, 0, 0, 0, 10, 0, i, *t[:8]]), neun(t[8:])]
    z.append(f"{-1:9d}")
    e, r = len(m.T), 2
    for i in sorted(m.punkte):                                  # Punktelement ohne Masse: gibt dem Bezugspunkt seine Drehungen
        e += 1
        z += ["TYPE,2", "REAL,2", f"EN,{e},{i}"]
    for b in m.B:
        for c, j in m.federgruppen(b) if b.sitz else ():
            r += 1
            z += [f"R,{r},{c:.6E}", f"REAL,{r}"]
            for d in (3, 4, 5):
                z.append(f"TYPE,{d}")
                z += [f"EN,{e + i + 1},{b.k[q] + 1},{b.folgt[q]}" for i, q in enumerate(j)]
                e += len(j)
        z += [f"CMBLOCK,B{b.name[:28]},NODE,{len(b.folgt)}", "(8i10)"] + ["".join(f"{v:10d}" for v in b.folgt[i:i + 8]) for i in range(0, len(b.folgt), 8)]
        gerade = b.art != "lager" or not b.dreht or np.abs(b.a).max() > (1 - 1e-9) * np.linalg.norm(b.a)
        if gerade:
            z += [f"CMSEL,S,B{b.name[:28]},NODE", f"NSEL,A,NODE,,{b.ref}", f"CERIG,{b.ref},ALL,UXYZ", "ALLSEL"]
        else:                                                   # schräge Bohrungsachse: ROTX des Bezugspunkts steht für die Drehung um sie
            for i, w in zip(b.folgt, np.cross(b.a / np.linalg.norm(b.a), m.X[b.k] - b.p)):
                z += [f"CE,NEXT,0,{i},{c},1,{b.ref},{c},-1,{b.ref},ROTX,{-v:.9g}" for c, v in zip(("UX", "UY", "UZ"), w)]
        if b.art == "lager":
            frei = "ROTX" if not gerade else ("ROTX", "ROTY", "ROTZ")[int(np.abs(b.a).argmax())] if b.dreht else ""
            z += [f"D,{b.ref},{c},0" for c in ("UX", "UY", "UZ", "ROTX", "ROTY", "ROTZ") if c != frei]
    z += ["/SOLU", "ANTYPE,STATIC"]
    if m.kraefte is not None:
        z += [f"F,{i + 1},{c},{f[d]:.9g}" for i, f in zip(*m.kraefte) for d, c in enumerate(("FX", "FY", "FZ")) if f[d]]
    else:
        z += [f"F,{m.lastpunkt},{c},{v:.9g}" for c, v in zip(("FX", "FY", "FZ", "MX", "MY", "MZ"), [*m.last["F"], *m.last["M"]]) if v]
    return "\n".join(z + ["ALLSEL", "FINISH", "! Rechnen: /SOLU, SOLVE, FINISH. Ansehen: /POST1, SET,LAST, PLNSOL,S,EQV"]) + "\n"


def aster(m):
    """(Netz im Aster-Format, Befehlsdatei, Startdatei)"""
    N, P = m.knoten()
    n = len(m.X)
    z = ["TITRE", f"Myzel {m.name}"[:70], "FINSF", "COOR_3D"] + ["N%d %.13E %.13E %.13E" % (i, *p) for i, p in zip(N, P)] + ["FINSF", "TETRA10"]
    z += [f"V{i} " + " ".join(f"N{k}" for k in t[:5]) + "\n" + " ".join(f"N{k}" for k in t[5:]) for i, t in enumerate((m.T + 1).tolist(), 1)] + ["FINSF"]
    z += ["POI1"] + [f"P{i} N{i}" for i in sorted(m.punkte)] + ["FINSF"]
    gruppe, federn = {}, []
    satz = lambda art, name, L: z.extend([f"{art} NOM={name}", *_reihen(L, 8, " "), "FINSF"])  # noqa: E731
    seg = []
    for j, b in enumerate(m.B, 1):
        for g, (c, q) in enumerate(m.federgruppen(b) if b.sitz else (), 1):
            name = f"F{j}_{g}"
            gruppe[name] = [f"S{b.folgt[i]}" for i in q]
            seg += [f"S{b.folgt[i]} N{b.k[i] + 1} N{b.folgt[i]}" for i in q]
            federn.append((name, c))
    if seg:
        z += ["SEG2", *seg, "FINSF"]
    satz("GROUP_MA", "TEIL", (f"V{i + 1}" for i in range(len(m.T))))
    satz("GROUP_MA", "PUNKTE", (f"P{i}" for i in sorted(m.punkte)))
    satz("GROUP_NO", "TEILK", (f"N{i + 1}" for i in range(n)))
    for k, L in gruppe.items():
        satz("GROUP_MA", k, L)
    if gruppe:
        satz("GROUP_MA", "FEDERN", (s for L in gruppe.values() for s in L))
    for j, b in enumerate(m.B, 1):
        satz("GROUP_NO", f"B{j}", (f"N{i}" for i in (*b.folgt, b.ref)))
        satz("GROUP_NO", f"R{j}", [f"N{b.ref}"])
    z.append("FIN")
    zahl = lambda v: ", ".join(f"{x:.12g}" for x in v)  # noqa: E731
    fest, dreh = [], []
    for j, b in enumerate(m.B, 1):
        if b.art != "lager":
            continue
        fest.append(f"        _F(GROUP_NO='R{j}', DX=0.0, DY=0.0, DZ=0.0{'' if b.dreht else ', DRX=0.0, DRY=0.0, DRZ=0.0'}),")
        if b.dreht:
            q = np.cross(b.a, b.s)
            for v in (q / np.linalg.norm(q), np.cross(q, b.a) / np.linalg.norm(np.cross(q, b.a))):
                t = [(c, x) for c, x in zip(("DRX", "DRY", "DRZ"), v) if abs(x) > 1e-12]
                dreh.append(f"        _F(GROUP_NO=({', '.join([repr(f'R{j}')] * len(t))},), DDL=({', '.join(repr(c) for c, _ in t)},), COEF_MULT=({zahl(x for _, x in t)},), COEF_IMPO=0.0),")
    last = [f"        _F(NOEUD='N{i + 1}', FX={f[0]:.9g}, FY={f[1]:.9g}, FZ={f[2]:.9g})," for i, f in zip(*m.kraefte)] if m.kraefte is not None else [
        f"        _F(GROUP_NO='R{next(j for j, b in enumerate(m.B, 1) if b.art == 'last')}', " + ", ".join(f"{c}={v:.9g}" for c, v in zip(("FX", "FY", "FZ", "MX", "MY", "MZ"), [*m.last["F"], *m.last["M"]])) + "),"]
    c = [f"# Myzel, {m.name}, mm N t MPa", "DEBUT(LANG='EN')", "netz = LIRE_MAILLAGE(FORMAT='ASTER', UNITE=20)",
         "modell = AFFE_MODELE(MAILLAGE=netz, AFFE=(", "    _F(GROUP_MA='TEIL', PHENOMENE='MECANIQUE', MODELISATION='3D'),", "    _F(GROUP_MA='PUNKTE', PHENOMENE='MECANIQUE', MODELISATION='DIS_TR'),",
         *(["    _F(GROUP_MA='FEDERN', PHENOMENE='MECANIQUE', MODELISATION='DIS_T'),"] if federn else []), "))",
         f"stoff = DEFI_MATERIAU(ELAS=_F(E={float(m.w['E'])!r}, NU={float(m.w['nu'])!r}, RHO={m.rho:.6g}))", "feld = AFFE_MATERIAU(MAILLAGE=netz, AFFE=_F(GROUP_MA='TEIL', MATER=stoff))",
         "federn = AFFE_CARA_ELEM(MODELE=modell, DISCRET=(", "    _F(GROUP_MA='PUNKTE', CARA='K_TR_D_N', VALE=(0.0, 0.0, 0.0, 0.0, 0.0, 0.0)),",
         *(f"    _F(GROUP_MA='{k}', CARA='K_T_D_L', VALE=({v:.7g}, {v:.7g}, {v:.7g}), REPERE='GLOBAL')," for k, v in federn), "))",
         "lager = AFFE_CHAR_MECA(MODELE=modell,", "    DDL_IMPO=(", *fest, "    ),", *(["    LIAISON_DDL=(", *dreh, "    ),"] if dreh else []),
         "    LIAISON_SOLIDE=(", *(f"        _F(GROUP_NO='B{j}')," for j in range(1, len(m.B) + 1)), "    ))",
         "last = AFFE_CHAR_MECA(MODELE=modell, FORCE_NODALE=(", *last, "))",
         "erg = MECA_STATIQUE(MODELE=modell, CHAM_MATER=feld, CARA_ELEM=federn, EXCIT=(_F(CHARGE=lager), _F(CHARGE=last)), SOLVEUR=_F(METHODE='MUMPS'))",
         "erg = CALC_CHAMP(reuse=erg, RESULTAT=erg, GROUP_MA='TEIL', CONTRAINTE='SIGM_NOEU', CRITERES='SIEQ_NOEU')",
         "IMPR_RESU(FORMAT='MED', UNITE=80, RESU=_F(RESULTAT=erg, GROUP_MA='TEIL', NOM_CHAM=('DEPL', 'SIGM_NOEU', 'SIEQ_NOEU')))", "FIN()"]
    e = ["P actions make_etude", "P mode interactif", "P version stable", "A memjeveux 1024.0", "A tpmax 7200.0", "F comm bauteil.comm D 1", "F mail bauteil.mail D 20", "F mess bauteil.mess R 6", "F rmed bauteil.rmed R 80"]
    return "\n".join(z) + "\n", "\n".join(c) + "\n", "\n".join(e) + "\n"


def schreibe(pfad, programm, X, T, satz, auf, last):
    """Ein Lastfall für ein Programm."""
    pfad = Path(pfad)
    if programm == "calculix":
        return nachweis.schreibe_inp(pfad, X, T, satz, auf, last)
    m = Modell(X, T, satz, auf, last)
    if programm != "aster":
        return pfad.write_text(dict(abaqus=abaqus, ansys=ansys, nastran=nastran)[programm](m), encoding="ascii")
    with zipfile.ZipFile(pfad, "w", zipfile.ZIP_DEFLATED) as z:
        for name, t in zip(("bauteil.mail", "bauteil.comm", "bauteil.export"), aster(m)):
            z.writestr(name, t)


def aus_ergebnis(ordner):
    """Netz, Sitzflächen und Aufgabe eines fertigen Ergebnisses: (X, T, satz, Aufgabe). Alles in echten Maßen, in den Achsen der Rechnung."""
    from .aufgabe import Aufgabe
    ordner = Path(ordner)
    b, norm = json.loads((ordner / "bauteil.json").read_text(encoding="utf-8")), ordner / "aufgabe_norm.json"
    q = next((q for q in (ordner / "bauteil.inp", ordner / "bauteil_1.inp") if q.is_file()), None)
    if q is None or not norm.is_file():
        raise ValueError("Zu diesem Ergebnis fehlt das Rechennetz. Bitte einmal neu berechnen.")
    t = q.read_text(encoding="utf-8")
    teil = lambda a: t[t.index("\n", t.index(a)) + 1:]  # noqa: E731
    lies = lambda s, n, typ: np.fromstring(s[:s.index("\n*")].replace("\n", ","), typ, sep=",").reshape(-1, n)[:, 1:]  # noqa: E731
    X, T = lies(teil("*NODE, NSET=NALL"), 4, float), lies(teil("*ELEMENT, TYPE=C3D10"), 11, float).astype(np.int64) - 1
    auf, klein = Aufgabe(norm, 1e3, 1.0), Aufgabe(norm, 1e3)    # satz entstand in Rechengröße, dort gelten seine Toleranzen
    f = np.sort(np.concatenate([T[:, list(e)] for e in ((0, 1, 2), (0, 1, 3), (1, 2, 3), (0, 2, 3))]), 1)
    s = np.concatenate([T[:, list(e)] for e in ((4, 5, 6), (4, 8, 7), (5, 9, 8), (6, 9, 7))])
    _, i, z = np.unique(f @ np.array([len(X)**2, len(X), 1]), return_index=True, return_counts=True)
    rand = np.unique(np.concatenate([f[i[z == 1]].ravel(), s[i[z == 1]].ravel()]))
    satz = nachweis.saetze(X / klein.m, rand, b["nachweis"][-1]["netz"], klein)
    return X, T, satz, auf


def wie_step(X, auf, lasten):
    """Aus den Achsen der Rechnung ins Koordinatensystem der STEP-Datei: (X, Aufgabe, Lastfälle)."""
    L = [SimpleNamespace(name=a.name, typ=a.typ, sitz=a.sitz, verteilt=a.verteilt, dreht=a.dreht, p=auf.global_(a.p), a=a.a @ auf.Q, s=a.s @ auf.Q) for a in auf.anschluesse]
    return auf.global_(X), SimpleNamespace(anschluesse=L, werkstoff=auf.werkstoff), [{**l, "p": auf.global_(l["p"]), "F": l["F"] @ auf.Q, "M": l["M"] @ auf.Q} for l in lasten]


def exportiere(ordner, programm, ziel, name="Bauteil"):
    """Schreibt das Ergebnis im Ordner für ein Programm. Mehrere Lastfälle kommen als ZIP mit einer Datei je Fall. Rückgabe: Pfad."""
    ziel, endung, dateien = Path(ziel), ENDUNG[programm], []
    ziel.mkdir(parents=True, exist_ok=True)
    X, T, satz, auf = aus_ergebnis(ordner)
    X, auf, lasten = wie_step(X, auf, auf.nachweise)
    for i, l in enumerate(lasten):
        q = ziel / f"{programm}_{i + 1}{endung}"
        schreibe(q, programm, X, T, satz, auf, l)
        dateien.append(q)
    if len(dateien) == 1:
        return dateien[0]
    aus = ziel / f"{programm}.zip"
    with zipfile.ZipFile(aus, "w", zipfile.ZIP_DEFLATED) as z:
        for i, q in enumerate(dateien, 1):
            z.write(q, f"{name} Lastfall {i}{q.suffix}")
    return aus
