# Urheber: Tristan Glas, © 2026
"""Unabhängiger Nachweis mit CalculiX: der fertige CAD-Körper, quadratische Tetraeder (C3D10), eigenes Randbedingungsmodell.

Einheiten mm / N / t / MPa. Lager: Bohrung starr an Bezugspunkt, Verschiebung fest, Drehung um die Bohrungsachse frei.
Last: Lastbohrungen und Nut starr an den Lastangriffspunkt.
Anschlüsse mit "sitz" hängen statt starr über eine elastische Schicht (N/mm³) an ihrem Bezugspunkt, wie ein eingepresster Ring.
"""
import ctypes as ct
import os
import re
import shutil
import subprocess
import unicodedata
from pathlib import Path

import numpy as np

from . import kern


def cad_netz(K, genau=0.03, winkel=0.2, fuellen=True):
    """Wasserdichtes Dreiecksnetz des CAD-Körpers. fuellen: hauchdünne Flächen, die OCC auslässt, dürfen geschlossen werden."""
    import tempfile
    import trimesh
    from OCP.BRepMesh import BRepMesh_IncrementalMesh
    from OCP.StlAPI import StlAPI_Writer
    from OCP.BRepTools import BRepTools
    # Schneidet die Bohrung einen hauchdünnen Rest von einem Patch ab, vernetzt OCC ihn nicht; meist hilft eine andere Feinheit
    for f in (1, 0.6, 1.5, 0.35):
        getattr(BRepTools, "Clean_s", getattr(BRepTools, "Clean", None))(K)
        BRepMesh_IncrementalMesh(K, genau * f, False, winkel * f**0.5, True)
        with tempfile.TemporaryDirectory() as t:
            w = StlAPI_Writer()
            w.ASCIIMode = False
            w.Write(K, f"{t}/x.stl")
            m = trimesh.load(f"{t}/x.stl")
        m.merge_vertices(digits_vertex=5)
        m.update_faces(m.nondegenerate_faces())
        m.remove_unreferenced_vertices()
        if not m.is_watertight and fuellen:
            trimesh.repair.fill_holes(m)
        if m.is_watertight:
            return m
    raise RuntimeError("CAD-Körper ließ sich nicht wasserdicht vernetzen")


def _tetgen(V, F, opt, rohr):
    import tetgen
    try:
        a = tetgen.TetGen(V, F).tetrahedralize(order=1, steinerleft=-1, **opt)
        rohr.send((np.asarray(a[0]), np.asarray(a[1])))
    except Exception as e:
        rohr.send(str(e))


def tetgen_sicher(V, F, opt, frist):
    """TetGen in eigenem Prozess: Endlosverfeinerung und Absturz treffen dann nicht den ganzen Lauf."""
    import multiprocessing as mp
    c = mp.get_context("spawn")
    ein, aus = c.Pipe(False)
    p = c.Process(target=_tetgen, args=(V, F, opt, aus), daemon=True)
    p.start()
    aus.close()
    try:
        if not ein.poll(frist):
            raise RuntimeError("TetGen: Zeitlimit")
        r = ein.recv()
    except EOFError:
        raise RuntimeError("TetGen abgestürzt") from None
    finally:
        p.kill()
        p.join()
    if isinstance(r, str):
        raise RuntimeError(r)
    return r


def volumennetz(m, h, auf, **kw):
    """Wie _volumennetz, probiert bei einem Abbruch leicht andere Netzweiten und ohne feinere Hohlkehlen. Zuletzt werden Schneiden gebrochen,
    die dünner sind, als ein Netz auflösen kann (stumpf in mm)."""
    for faktor, hohl, stumpf in ((1, 0.7, 0), (0.96, 0.7, 0), (1.05, 0.9, 0), (1, None, 0), (1, 0.7, 0.4), (1, None, 0.8), (0.95, None, 0.4), (1.05, None, 0.8),
                                 (0.9, None, 0.4), (1.1, None, 0.8), (0.85, None, 0.8)):
        try:
            r = _volumennetz(m, h * faktor, auf, hohl=hohl, stumpf=stumpf, **kw)
            if stumpf and kw.get("melde", print):
                kw.get("melde", print)(f"Schneiden im Rechennetz um {stumpf:g} mm gebrochen")
            return r
        except RuntimeError as e:
            fehler = e
            if kw.get("melde", print) is print:
                print(f"  Netzweite {h * faktor:.2f}: {e}", flush=True)
    raise RuntimeError(f"Kein Volumennetz möglich: {fehler}")


def _volumennetz(m, h, auf, melde=print, feld=0.8, hohl=0.7, stumpf=0):
    """(Knoten, C3D10-Elemente, Bohrungsknoten, Elementvolumen, Randknoten).

    Das Rechennetz entsteht aus dem Abstandsfeld des CAD-Körpers, nicht aus dem Optimierungsgitter.
    """
    from . import flaeche
    from .kern import netz
    if isinstance(m, tuple):                                    # direkt ein Abstandsfeld (f, Ursprung, Schrittweite)
        f, o, hf = m
    elif not hasattr(m, "cad_feld"):
        o = m.vertices.min(0) - 3 * feld
        n = tuple(int(v) for v in np.ceil((m.vertices.max(0) - o) / feld) + 4)
        m.cad_feld = kern.netzabstand(m.triangles, n, o, feld, 5 * feld), o, feld
    if not isinstance(m, tuple):
        f, o, hf = m.cad_feld
    if stumpf:
        from . import haut
        f = haut.oeffnen(kern.abstand(np.array(f, np.float32), hf), hf, stumpf)
    F_ = flaeche.Feld(f, o, hf)
    V, F = flaeche.dreiecke(f, o, hf)
    chi = flaeche.euler(F)

    def einrasten(V):                                           # Bohrungsknoten exakt auf den Zylinder
        for a in auf.anschluesse:
            if a.flaeche:
                a.einrasten(V)
                continue
            s, t, z = a.koord(V)
            r = np.hypot(s, t)
            k = (np.abs(r - a.R) < 0.05 * min(h, 4)) & (np.abs(z) < a.L / 2 + 5)
            V[k] += ((a.R / r[k] - 1)[:, None]) * (s[k, None] * a.s + t[k, None] * a.t)
        return V

    def neu(V, F, L, n):
        return netz.vernetze(V, F, L, n, (f, o, hf), hohl=hohl and (hohl, 0.5 * hohl))    # Hohlkehlen feiner, dort sitzen die Spitzen

    def schlecht(V, F):
        a, b, c = V[F[:, 0]], V[F[:, 1]], V[F[:, 2]]
        l2 = ((a - b)**2).sum(1) + ((b - c)**2).sum(1) + ((c - a)**2).sum(1)
        return 3.4641 * np.linalg.norm(np.cross(b - a, c - a), axis=1) / np.maximum(l2, 1e-12) < 0.12
    L = h / 1.6                                                 # Kantenlänge außen, innen vergröbert TetGen selbst
    for n in (5, 3):
        V, F = neu(V, F, L, n)
        V = F_.projiziere(V, 3)
    V = einrasten(V)
    for i in range(24):                                         # Falten und Splitter örtlich glattziehen
        s = netz.selbstschnitte(V, F)
        if i < 18:
            s = s | schlecht(V, F)
        if not s.any():
            break
        if i % 6 == 5 and i < 18:
            V, F = neu(V, F, L, 1)
            continue
        z = np.zeros(len(V), bool)
        z[F[s]] = True
        for _ in range(1 + i // 6):
            z[F[z[F].any(1)]] = True
        nb = np.concatenate([F[:, [0, 1]], F[:, [1, 2]], F[:, [2, 0]]])
        zahl = np.maximum(np.bincount(nb[:, 0], minlength=len(V)), 1)[:, None]
        for _ in range(3):
            S = np.zeros_like(V)
            np.add.at(S, nb[:, 0], V[nb[:, 1]])
            V[z] = 0.4 * V[z] + 0.6 * (S / zahl)[z]
        if i % 2 == 0 and i < 16:
            V[z] = F_.projiziere(V[z], 2)
    else:
        raise RuntimeError(f"Oberflächennetz durchdringt sich bei {np.round(V[F[s]].mean(1)[:5], 1).tolist()}")
    if len(F) and melde:
        melde(f"Oberflächennetz {len(F)} Dreiecke, {i} Reparaturen, {schlecht(V, F).sum()} spitze")
    if flaeche.euler(F) != chi:
        raise RuntimeError("Topologie des Rechennetzes weicht vom CAD ab")
    def tetraeder(**opt):
        aus = tetgen_sicher(V, F, opt, 12 + len(F) / 4000)
        P, T = np.asarray(aus[0]), np.asarray(aus[1], np.int64)[:, :4]
        d = np.einsum("ij,ij->i", P[T[:, 1]] - P[T[:, 0]], np.cross(P[T[:, 2]] - P[T[:, 0]], P[T[:, 3]] - P[T[:, 0]]))
        T[d < 0] = T[d < 0][:, [0, 2, 1, 3]]
        # Flache Splitter auf ebenen Oberflächen: ohne Volumen, zwei Seiten liegen außen. Weglassen dreht dort nur die
        # Dreiecksdiagonale um. Bleibt innen einer übrig, wäre das ein Riss, dann wird neu vernetzt.
        d = np.abs(d)
        while True:
            platt = d / 6 < 1e-5 * h**3
            if not platt.any():
                break
            f = np.sort(np.concatenate([T[:, [0, 1, 2]], T[:, [0, 1, 3]], T[:, [1, 2, 3]], T[:, [0, 2, 3]]]), 1)
            _, i, z = np.unique(f @ np.array([len(P)**2, len(P), 1]), return_inverse=True, return_counts=True)
            weg = platt & ((z[i].reshape(4, -1) == 1).sum(0) >= 2)
            if not weg.any() or weg.sum() > 0.01 * len(T):
                raise RuntimeError(f"{platt.sum()} entartete Tetraeder im Inneren")
            T, d = T[~weg], d[~weg]
        k = np.unique(T)                                        # Punkte ohne Element machen die Steifigkeitsmatrix singulär
        return P[k], np.searchsorted(k, T), d

    grund = []
    for opt in (dict(mindihedral=10, minratio=1.4, nobisect=True), dict(mindihedral=0, minratio=1.6, nobisect=True), dict(mindihedral=5, minratio=1.6)):
        try:
            P, T, d = tetraeder(**opt)
            break
        except RuntimeError as e:
            grund.append(str(e))
    else:
        raise RuntimeError(f"TetGen: {'; '.join(grund)}")
    kn = [(0, 1), (1, 2), (0, 2), (0, 3), (1, 3), (2, 3)]
    E = np.sort(np.concatenate([T[:, k] for k in kn]), 1)
    s, inv = np.unique(E @ np.array([len(P), 1]), return_inverse=True)
    M = (P[s // len(P)] + P[s % len(P)]) / 2
    T10 = np.c_[T, len(P) + inv.reshape(6, -1).T]
    f = np.concatenate([T[:, [0, 1, 2]], T[:, [0, 1, 3]], T[:, [1, 2, 3]], T[:, [0, 2, 3]]])
    fs = np.sort(f, 1) @ np.array([len(P)**2, len(P), 1])
    _, i, z = np.unique(fs, return_index=True, return_counts=True)
    rf = f[i[z == 1]]                                           # Randflächen
    rand = np.unique(rf)
    re_ = np.unique(np.sort(np.concatenate([rf[:, [0, 1]], rf[:, [1, 2]], rf[:, [0, 2]]]), 1) @ np.array([len(P), 1]))
    X = np.r_[P, M]
    rk = np.r_[rand, len(P) + np.searchsorted(s, re_)]          # alle Randknoten inkl. Mittelknoten
    # Mittelknoten der Randkanten auf die Fläche ziehen; wo ein Element dadurch kippt, bleibt die Kante gerade
    mk = len(P) + np.searchsorted(s, re_)
    ziel = einrasten(F_.projiziere(X[mk], 4))
    d_ = ziel - X[mk]
    lang = np.linalg.norm(P[re_ // len(P)] - P[re_ % len(P)], axis=1)
    d_ *= np.minimum(1, 0.25 * lang / np.maximum(np.linalg.norm(d_, axis=1), 1e-9))[:, None]
    X[mk] += d_
    gerade = np.r_[P, M]
    for _ in range(20):
        schlecht = _guete(X, T10)[0] < 0.15
        if not schlecht.any():
            break
        kn_ = np.unique(T10[schlecht, 4:])
        X[kn_] = 0.5 * X[kn_] + 0.5 * gerade[kn_]
    satz = saetze(X, rk, h, auf)
    vol = _guete(X, T10)[1]                                     # Volumen der gekrümmten Elemente
    melde(f"C3D10-Netz h={h}: {len(X)} Knoten, {len(T)} Elemente, kleinstes Volumen {vol.min():.1e} mm3, "
          + ", ".join(f"{k} {len(v)}" for k, v in satz.items()))
    return X, T10, satz, vol, rk


def saetze(X, rk, h, auf):
    """Je Anschluss die Randknoten auf seiner Mantelfläche."""
    satz = {}
    for a in auf.anschluesse:
        if a.flaeche:
            satz[a.name] = rk[a.abstand(X[rk], 2.0) < 0.12 + 0.03 * h]
            continue
        r, z = a.radial(X[rk])
        satz[a.name] = rk[(np.abs(r - a.R) < 0.02 + 0.6 * h * h / 8 / a.R) & (np.abs(z) < a.L / 2 + 0.3)]
    return satz


def _guete(X, T):
    """(kleinste Jacobi-Determinante an Ecken und Integrationspunkten bezogen auf das gerade Element, Volumen) je Element."""
    X, T = kern.feld(X, np.float64), kern.feld(T, np.int64)
    klein, vol = np.zeros(len(T)), np.zeros(len(T))
    kern.lib.mz_tet_guete(ct.c_int64(len(T)), *map(kern.zeiger, (T, X, klein, vol)))
    return klein, vol


def kennungen(auf):
    """Namen der Bohrungen, wie sie in einer INP stehen dürfen: nur A-Z, 0-9, eindeutig, nie gleich einer eigenen Menge."""
    ascii_ = lambda s: re.sub(r"[^A-Z0-9]", "", unicodedata.normalize("NFKD", s.upper()))[:20]  # noqa: E731
    return {a.name: f"{i + 1}_{ascii_(a.name)}" for i, a in enumerate(auf.anschluesse)}


def _starrbewegung(X, p):
    from .direkt import _hebel
    return np.concatenate([np.tile(np.eye(3), (len(X), 1, 1)), _hebel(X - p)], 2)


def knotenkraefte(X, T, satz, last):
    """Verteilte Kopplung: (Knoten, Kräfte (n, 3)) mit genau der Kraft und dem Moment des Lastfalls um den Lastpunkt, nach Fläche gewichtet."""
    from .direkt import knotenflaeche
    k = np.unique(np.concatenate([satz[n] for n in last["an"]]))
    A = knotenflaeche(X, T, k)
    k, A = k[A > 0], A[A > 0]
    B = _starrbewegung(X[k], last["p"])
    c = np.linalg.solve(np.einsum("n,nci,ncj->ij", A, B, B), np.r_[last["F"], last["M"]])
    return k, A[:, None] * (B @ c)


def _federkopplung(hilf, teil, r, ref, achsen=None):
    """*EQUATION: Weg des Hilfsknotens = Weg des Bauteilknotens minus Weg des starren Lagers an dieser Stelle (Hebel r zum Punkt ref).
    Der Drehknoten ref + 1 zählt in den Achsen (erste Achse, Richtung der zweiten) wie bei *TRANSFORM, sonst in x, y, z."""
    e = np.eye(3)
    if achsen is not None:
        x = np.asarray(achsen[0], float) / np.linalg.norm(achsen[0])
        q = np.cross(x, achsen[1])
        e = np.array([x, np.cross(q, x) / np.linalg.norm(q), q / np.linalg.norm(q)])
    dreh = np.cross(e[None], np.asarray(r, float)[:, None])     # Knoten, Drehachse, Richtung
    aus = ["*EQUATION"]
    for h, t, c in zip(hilf, teil, dreh):
        for d in range(3):
            g = [f"{h},{d + 1},1.", f"{t},{d + 1},-1.", f"{ref},{d + 1},1."] + ["%d,%d,%.12g" % (ref + 1, i + 1, c[i, d]) for i in range(3) if abs(c[i, d]) > 1e-9]
            aus += [str(len(g)), ",".join(g[:4])] + ([",".join(g[4:])] if len(g) > 4 else [])
    return aus


def schreibe_inp(pfad, X, T, satz, auf, last, knicken=0):
    """knicken: Anzahl der gesuchten Knickfaktoren, 0 = statische Rechnung.

    Die Datei rechnet direkt in CalculiX und nach dem Import in PrePoMax. PrePoMax verwirft Federelemente und Randbedingungen vor
    dem ersten *STEP und verteilt unbekannte Karten, übrig bleibt ein Modell, das CalculiX abweist. Darum stehen Kopplungen und
    Federn in einem Block mit Leerzeichen am Stern: CalculiX streicht Leerzeichen, PrePoMax reicht den Block unverändert durch."""
    w = auf.werkstoff
    N = len(X)
    z = ["*HEADING", "Myzel-Nachweis, mm N t MPa", "*NODE, NSET=NALL"]
    z += ["%d,%.13g,%.13g,%.13g" % (i + 1, *p) for i, p in enumerate(X)]
    z.append("*ELEMENT, TYPE=C3D10, ELSET=TEIL")
    z += [",".join(map(str, t)) for t in (np.c_[np.arange(len(T)), T] + 1).tolist()]
    rand, block = [], []
    vergeben = np.zeros(0, int)

    def nset(name, k):
        z.append(f"*NSET, NSET={name}")
        k = (np.asarray(k) + 1).tolist()
        z.extend(",".join(map(str, k[i:i + 12])) for i in range(0, len(k), 12))
    from .direkt import knotenflaeche
    refs, i0, e0 = {}, N, len(T)
    sitz, kenn = {a.name: a.sitz for a in auf.anschluesse}, kennungen(auf)
    gruppen = [(kenn[a.name], satz[a.name], a.p, a, a.sitz) for a in auf.anschluesse if a.typ == "lager"]
    verteilt = knotenkraefte(X, T, satz, last) if last.get("verteilt") else None
    for j, q in enumerate(sorted({sitz[n] or 0 for n in last["an"]}) if verteilt is None else ()):
        gruppen.append(("LAST" + "B" * j, np.unique(np.concatenate([satz[n] for n in last["an"] if (sitz[n] or 0) == q])), last["p"], None, q))
    for name, k, p, a, steif in sorted(gruppen, key=lambda g: bool(g[4])):      # starre Sitze zuerst, sie haben Vorrang
        if steif:
            # Ein Hilfsknoten je Sitzknoten trägt den Weg des Bauteils gegen das starre Lager (*EQUATION) und hängt an einer Feder gegen
            # null. Direkt am Bauteil würde CalculiX die Spannung null der Feder in den Knotenwert mitteln. Federn mit zwei Knoten
            # stünden in der Ergebnisdatei, PrePoMax macht aus jeder ein eigenes Teil und hängt beim Öffnen. Die
            # Lagerkraft ist die Summe der Federkräfte, am Lagerpunkt druckt CalculiX bis 2.21 bei *EQUATION null.
            A = knotenflaeche(X, T, k) * steif
            k, A = k[(A > 0) & ~np.isin(k, vergeben)], A[(A > 0) & ~np.isin(k, vergeben)]
            n = len(k)
            z.append(f"*NODE, NSET=T{name}")
            z += ["%d,%.13g,%.13g,%.13g" % (i0 + 1 + j, *X[q]) for j, q in enumerate(k)]
            ref = refs.get("LAST") if name.startswith("LAST") else None      # mehrere Lastflächen folgen demselben Punkt
            neu, ref = ref is None, ref or i0 + n + 1
            block += _federkopplung(range(i0 + 1, i0 + 1 + n), k + 1, X[k] - p, ref, None if a is None else (a.a, a.s))
            stufe = np.round(np.log(A) * 40)                    # Steifigkeiten auf 1,3 % gebündelt, sonst ein *SPRING je Knoten
            for g in np.unique(stufe):
                js = np.nonzero(stufe == g)[0]
                for d in (1, 2, 3):
                    es = f"F{name}{d}_{int(g)}".replace("-", "M")
                    block.append(f"*ELEMENT, TYPE=SPRING1, ELSET={es}")
                    for j in js:
                        e0 += 1
                        block.append(f"{e0},{i0 + 1 + j}")
                    block += [f"*SPRING, ELSET={es}", f"{d}", "%.6e" % A[js].mean()]
            i0 += n
        else:
            k = np.setdiff1d(k, vergeben)
            nset(f"B{name}", k)
            neu, ref = True, i0 + 1
        vergeben = np.union1d(vergeben, k)
        if not neu:
            continue
        i0, refs[name] = ref + 1, ref
        z += [f"*NODE, NSET=R{name}", "%d,%.9g,%.9g,%.9g" % (ref, *p), f"*NODE, NSET=D{name}", "%d,%.9g,%.9g,%.9g" % (ref + 1, *p)]
        if not steif:
            block.append(f"*RIGID BODY, NSET=B{name}, REF NODE={ref}, ROT NODE={ref + 1}")
        if a is not None:
            # Drehung nur um die Bohrungsachse: örtliche 1-Achse des Drehknotens = Achse, auch wenn sie schräg liegt
            if not steif:
                block += [f"*TRANSFORM, NSET=D{name}, TYPE=R", ",".join("%.13g" % c for c in (*a.a, *a.s))]
            rand += [f"R{name},1,3", f"D{name},{2 if a.dreht else 1},3"]
    stoff = re.sub(r"[^A-Z0-9]+", "_", str(w.get("name") or "").upper().translate({196: "AE", 214: "OE", 220: "UE"})).strip("_")[:60] or "WERKSTOFF"
    z += [f"*MATERIAL, NAME={stoff}", "*ELASTIC", f"{w['E']},{w['nu']}", f"*SOLID SECTION, ELSET=TEIL, MATERIAL={stoff}"]
    if block:
        z += ["* " + block[0][1:]] + [" " + b if b[0] == "*" else b for b in block[1:]]
    rand.insert(0, "*BOUNDARY")
    if knicken:
        z += rand + ["*STEP", "*BUCKLE", f"{knicken},1e-4"]
    else:                                                       # ohne SOLVER nimmt jedes CalculiX den Löser, der eingebaut ist
        z += ["*STEP", "*STATIC, SOLVER=ITERATIVE CHOLESKY" if N > 420000 else "*STATIC"] + rand
    if verteilt is not None:                                    # verteilte Kopplung: die Last steht schon fertig an den Knoten der Fläche
        z += ["* CLOAD"] + ["%d,%d,%.9g" % (n + 1, d + 1, f[d]) for n, f in zip(*verteilt) for d in range(3) if f[d]]
    else:
        z += ["*CLOAD"] + [f"{s},{d + 1},{last[v][d]:.9g}" for s, v in (("RLAST", "F"), ("DLAST", "M")) for d in range(3) if last[v][d]]
    if knicken:
        z += ["*NODE FILE", "U", "*END STEP"]
        Path(pfad).write_text("\n".join(z) + "\n", encoding="utf-8")
        return refs
    z += ["*NODE FILE", "U", "*EL FILE", "S"]
    for a in auf.anschluesse:
        if a.typ == "lager":
            z += [f"*NODE PRINT, NSET=T{kenn[a.name]}, TOTALS=ONLY" if a.sitz else f"*NODE PRINT, NSET=R{kenn[a.name]}", "RF"]
    z += ["*NODE PRINT, NSET=RLAST", "U"] if verteilt is None else []
    z.append("*END STEP")
    Path(pfad).write_text("\n".join(z) + "\n", encoding="utf-8")
    return refs


def erneuere_inp(pfad):
    """Rechendateien bis Myzel 1.13.6 brachen nach dem Import in PrePoMax ab. Schreibt so eine Datei in die heutige Form um, Netz,
    Steifigkeiten und Lasten bleiben gleich. Ergebnis: True, wenn etwas umgeschrieben wurde."""
    pfad = Path(pfad)
    t = pfad.read_text(encoding="utf-8")
    schritt = t.find("\n*STEP")
    if not t.startswith("*HEADING\nMyzel-Nachweis") or not 0 < t.find("\n*BOUNDARY\n") < schritt:
        return False
    karte = lambda x: [("*" + k).split("\n") for k in ("\n" + x).split("\n*")[1:]]      # noqa: E731
    alle = karte(t[:schritt])
    zahl = lambda k: np.array([[float(q) for q in z.split(",")] for z in k[1:]])      # noqa: E731
    satz = {k[0].split("NSET=")[1]: k for k in alle if k[0].startswith("*NODE, NSET=") and "NALL" not in k[0]}
    achse = {k[0].split("=")[1].split(",")[0]: zahl(k)[0] for k in alle if k[0].startswith("*TRANSFORM")}
    punkt = {k[1].split(",")[0]: n for n, k in satz.items() if n[0] in "RD"}
    weich = {n[1:] for n in satz if n[0] == "L"}
    netz, block, teil = [], [], {}
    for k in alle:                                              # welcher Bauteilknoten zu welchem Hilfsknoten gehört
        if k[0] == "*EQUATION" and k[2].split(",")[0] not in punkt:
            teil.update({int(z.split(",")[0]): int(z.split(",")[3]) for z in k[2::2]})
    for k in alle:
        art = k[0].split(",")[0]
        if art == "*NODE" and k[0].split("NSET=")[1][0] == "L" and k[0].split("NSET=")[1] in satz:
            continue
        if art == "*BOUNDARY":
            rand = k
        elif art == "*RIGID BODY" and k[0].split("NSET=")[1].split(",")[0][0] == "L":
            n = k[0].split("NSET=L")[1].split(",")[0]
            h, ref, w = zahl(satz["T" + n]), zahl(satz["R" + n])[0], achse.get("D" + n)
            block += _federkopplung(h[:, 0].astype(int), [teil[int(q)] for q in h[:, 0]], h[:, 1:] - ref[1:], int(ref[0]), None if w is None else (w[:3], w[3:]))
        elif art == "*EQUATION" and k[2].split(",")[0] not in punkt or art == "*TRANSFORM" and k[0].split("NSET=D")[1].split(",")[0] in weich:
            continue
        elif "SPRING2" in k[0]:
            block += [k[0].replace("SPRING2", "SPRING1"), *(z.rsplit(",", 1)[0] for z in k[1:])]
        elif art == "*SPRING":
            block += [k[0], k[1][0], k[2]]
        elif art in ("*EQUATION", "*RIGID BODY", "*TRANSFORM"):
            block += k
        else:
            netz += k
    benannt = lambda z: [",".join([punkt.get(q.split(",")[0], q.split(",")[0]), *q.split(",")[1:]]) for q in z]      # noqa: E731
    aus = netz + ["* " + block[0][1:]] + [" " + z if z[0] == "*" else z for z in block[1:]]
    for k in karte(t[schritt + 1:].rstrip("\n")):
        if k[0] == "*CLOAD":
            viele = len(k) > 7                                  # verteilte Last: ein Eintrag je Knoten
            aus += rand[:1] + benannt(rand[1:]) + (["* CLOAD", *k[1:]] if viele else k[:1] + benannt(k[1:]))
        elif k[0].startswith("*NODE PRINT, NSET=R") and k[1] == "RF" and k[0].split("NSET=R")[1] in weich:
            aus += [k[0].replace("NSET=R", "NSET=T") + ", TOTALS=ONLY", *k[1:]]
        else:
            aus += [k[0].replace(", SOLVER=SPOOLES", ""), *k[1:]]
    neu = pfad.with_suffix(".neu")
    neu.write_text("\n".join(aus) + "\n", encoding="utf-8")
    neu.replace(pfad)
    return True


def lies_frd(pfad, name, n):
    aus, an = [], False
    for l in open(pfad, encoding="ascii", errors="replace"):
        if l.startswith(" -4"):
            an = l[5:13].strip() == name
        elif l.startswith(" -3"):
            an = False
        elif an and l.startswith(" -1"):
            aus.append((int(l[3:13]), *[float(l[13 + 12 * i:25 + 12 * i]) for i in range(n)]))
    return np.array(aus)


def finde_ccx():
    return os.environ.get("CCX") or shutil.which("ccx") or shutil.which("ccx_dynamic")


def calculix(ordner, name, X, T, satz, auf, last, kerne=None):
    """Ein Lastfall mit CalculiX: (Knotenspannungen, Verschiebung am Lastpunkt, Lagerkräfte, Gleichgewichtsfehler)."""
    ccx = finde_ccx()
    if not ccx:
        raise RuntimeError("CalculiX (ccx) nicht gefunden; Pfad in der Umgebungsvariable CCX angeben")
    ordner = Path(ordner)
    ordner.mkdir(parents=True, exist_ok=True)
    schreibe_inp(ordner / f"{name}.inp", X, T, satz, auf, last)
    frist = max(300, len(X) / 700)      # SPOOLES bleibt mit mehreren Threads selten hängen; üblich ist ein Viertel dieser Zeit
    try:
        p = subprocess.run([ccx, "-i", name], cwd=ordner, capture_output=True, text=True, timeout=None if kerne == 1 else frist,
                           env={**os.environ, "OMP_NUM_THREADS": str(kerne or os.environ.get("OMP_NUM_THREADS", "2"))})
    except subprocess.TimeoutExpired:
        raise RuntimeError(f"CalculiX {name}: nach {frist:.0f} s abgebrochen, der Gleichungslöser hängt") from None
    log = p.stdout + p.stderr
    if p.returncode or "*ERROR" in log or not (ordner / f"{name}.frd").exists():
        raise RuntimeError("CalculiX-Fehler:\n" + "\n".join(z for z in log.splitlines() if "ERROR" in z)[-1500:] + log[-600:])
    S = lies_frd(ordner / f"{name}.frd", "STRESS", 6)
    s = np.zeros((len(X), 6))
    k = S[:, 0].astype(int) - 1
    ok = k < len(X)
    s[k[ok]] = S[ok, 1:]
    dat = (ordner / f"{name}.dat").read_text(encoding="ascii", errors="replace")
    druck, satzname = {}, None                                  # je Knotensatz die letzte Zahlenzeile, ohne Knotennummer
    for l in dat.splitlines():
        if m := re.search(r"for set (\S+) and time", l):
            satzname = m[1]
        elif satzname and re.match(r"^\s+[-\d.]", l):
            druck[satzname] = np.array([float(v) for v in l.split()[-3:]])
    kenn = kennungen(auf)
    RF = {a.name: -druck[f"T{kenn[a.name]}"] if a.sitz else druck[f"R{kenn[a.name]}"] for a in auf.anschluesse if a.typ == "lager"}
    bezug = max(np.linalg.norm(last["F"]), 1e-3 * sum(np.linalg.norm(r) for r in RF.values()), 1e-9)      # reines Moment: Summe der Kräfte ist null
    fehler = float(np.linalg.norm(sum(RF.values()) + last["F"]) / bezug)
    if fehler > 1e-3:
        raise RuntimeError(f"CalculiX {name}: Lagerkräfte weichen {fehler * 100:.2f} % von der Last ab, Ergebnis verworfen")
    if last.get("verteilt"):                                    # mittlere Bewegung der Lastfläche
        from .direkt import knotenflaeche
        U = lies_frd(ordner / f"{name}.frd", "DISP", 3)
        u = np.zeros((len(X), 3))
        n = U[:, 0].astype(int) - 1
        u[n[n < len(X)]] = U[n < len(X), 1:]
        k = np.unique(np.concatenate([satz[n] for n in last["an"]]))
        B, A = _starrbewegung(X[k], last["p"]), knotenflaeche(X, T, k)
        return s, np.linalg.solve(np.einsum("n,nci,ncj->ij", A, B, B), np.einsum("n,nci,nc->i", A, B, u[k]))[:3], RF, fehler
    return s, druck["RLAST"], RF, fehler


def calculix_knicken(ordner, name, X, T, satz, auf, last, anzahl=3):
    """Die kleinsten Knickfaktoren eines Lastfalls mit CalculiX (*BUCKLE), aufsteigend nach Betrag."""
    ccx, ordner = finde_ccx(), Path(ordner)
    if not ccx:
        raise RuntimeError("CalculiX (ccx) nicht gefunden")
    ordner.mkdir(parents=True, exist_ok=True)
    schreibe_inp(ordner / f"{name}.inp", X, T, satz, auf, last, anzahl)
    p = subprocess.run([ccx, "-i", name], cwd=ordner, capture_output=True, text=True, timeout=max(600, len(X) / 200),
                       env={**os.environ, "OMP_NUM_THREADS": os.environ.get("OMP_NUM_THREADS", "2")})
    dat = ordner / f"{name}.dat"
    zeilen = dat.read_text(encoding="ascii", errors="replace").splitlines() if dat.exists() else []
    aus = [float(l.split()[1]) for l in zeilen if re.match(r"^\s+\d+\s+[-+]?\d*\.\d+E[-+]\d+\s*$", l)]
    if not aus:
        raise RuntimeError("CalculiX-Knickrechnung ohne Ergebnis:\n" + (p.stdout + p.stderr)[-600:])
    return sorted(aus, key=abs)


def auswerten(X, T, vol, auf, vm, abstand=3.0):
    """Kennwerte eines Spannungsfelds. Rings um starre Sitze wächst die Spannung mit jeder Netzverfeinerung, diese Knoten zählen
    nicht. An elastischen Sitzen zählt jeder Knoten bis an den Bohrungsrand."""
    g = np.bincount(T.ravel(), np.repeat(vol / 10, 10), len(X))      # Volumengewicht: das Quantil hängt nicht vom Netz ab
    fern = np.ones(len(X), bool)
    for a in auf.anschluesse:
        if a.sitz or a.verteilt:
            continue
        r, z = a.radial(X)
        fern &= ~((r < a.R + abstand) & (np.abs(z) < a.L / 2 + abstand))
    o = np.argsort(vm[fern])
    c = np.cumsum(g[fern][o])
    q99, q999 = (float(vm[fern][o][np.searchsorted(c, q * c[-1])]) for q in (.99, .999))
    i = np.nonzero(fern)[0][np.argmax(vm[fern])]
    return dict(p99=q99, p999=q999, max=float(vm[i]), ort=X[i].tolist())


def rechne(ordner, name, X, T, satz, vol, auf, lasten, melde=print, kerne=None, loeser="auto", knick=False):
    """Alle Lastfälle auf einem Netz. Rückgabe: Kennwerte (Einhüllende und je Fall), größte Vergleichsspannung je Knoten.
    Schwingende Lastfälle zählen in max und p99 mit ihrer Ermüdungsauslastung mal zulässiger Spannung, "mises" bleibt die reine Spannung.
    knick=True: dazu der kleinste Knickfaktor je Lastfall, die Form der maßgebenden steht danach in aus["knicken"]["form"]."""
    from . import direkt, knicken
    from .ermuedung import Huelle
    from .kern import mises
    schnell = loeser == "direkt" or loeser == "auto" and (direkt.vorhanden() or not finde_ccx())
    stab, wege = {}, {}

    def dabei(i, y):
        w = np.linalg.norm(y.verschiebung(lasten[i])[0], axis=1)        # am ganzen Teil, nicht nur am Lastpunkt
        wege[i] = dict(max=float(w.max()), ort=X[w.argmax()].tolist())
        if knick:
            stab[i] = knicken.kleinster(knicken.Knicken(y, lasten[i]), lasten[i], 2)
    if schnell:
        roh = [(s, u, None, f) for s, u, f in direkt.loese(X, T, satz, auf, lasten, dabei)]
    else:
        roh = [calculix(ordner, name + (f"_{i + 1}" if len(lasten) > 1 else ""), X, T, satz, auf, l, kerne) for i, l in enumerate(lasten)]
        if knick or auf.weg and loeser == "auto":
            direkt.loese(X, T, satz, auf, lasten, dabei)
    sammel, faelle, e, fk = Huelle(auf, (X, T)), [], getattr(auf, "ermuedung", None), getattr(auf, "fkm", None)
    for i, (l, (s, u, RF, fehler)) in enumerate(zip(lasten, roh)):
        vm = mises(s)
        voll = sammel.dazu(l, s, vm)
        f = dict(name=l["name"], kraft=np.asarray(l["F"]).tolist(), u=float(np.linalg.norm(u)), u_vektor=np.asarray(u).tolist(), **auswerten(X, T, vol, auf, voll),
                 reaktionen=None if RF is None else {k: v.tolist() for k, v in RF.items()}, fehler=fehler)
        if e or fk:
            f.update(mises=auswerten(X, T, vol, auf, vm)["max"])
        if e:
            f.update(R=l["R"], spiele=l["spiele"], nutzung=None if sammel.a is None else auswerten(X, T, vol, auf, sammel.a)["max"])
        if fk:
            f.update(fkm=auswerten(X, T, vol, auf, fk.nutzung(s, vm))["max"])
        if i in wege:
            f.update(weg=wege[i])
        if i in stab:
            f.update(knickfaktor=float(stab[i].faktor))
        faelle.append(f)
    huelle = sammel.wert()
    aus = dict(loeser=(direkt.art() or "SuperLU") if schnell else "CalculiX", knoten=len(X), elemente=len(T), masse=float(vol.sum() * auf.werkstoff["rho"]),
               u=max(f["u"] for f in faelle), **auswerten(X, T, vol, auf, huelle), faelle=faelle)
    if wege:
        aus.update(weg=max(wege.values(), key=lambda w: w["max"]))
    if e or fk:
        w = auswerten(X, T, vol, auf, sammel.vm)
        aus.update(mises=w["max"], mises_ort=w["ort"])
    if fk:
        w = auswerten(X, T, vol, auf, sammel.statisch())
        aus.update(fkm=dict(nutzung=w["max"], ort=w["ort"]))
    if e:
        a = sammel.nutzung()
        if a is not None:
            w = auswerten(X, T, vol, auf, a)
            aus.update(ermuedung=dict(nutzung=w["max"], ort=w["ort"], werte={l["name"]: e.beschreibung(l) for l in lasten if l["R"] < 1}))
    if stab:
        i = min(stab, key=lambda i: stab[i].faktor)
        aus.update(knicken=dict(faktor=float(stab[i].faktor), fall=lasten[i]["name"], ort=stab[i].ort, form=stab[i].form))
    melde(f"{aus['loeser']} {name}: {aus['masse']:.3f} kg  u {aus['u']:.2f} mm  P99 {aus['p99']:.0f}  P99,9 {aus['p999']:.0f}  "
          f"max {aus['max']:.0f} MPa bei {np.round(aus['ort']).astype(int).tolist()}"
          + ("  (" + ", ".join(f"{f['name']} {f['max']:.0f}" for f in faelle) + ")" if len(faelle) > 1 else "")
          + (f"  Knickfaktor {aus['knicken']['faktor']:.2f}" if stab else "") + (f"  Ermüdung {100 * aus['ermuedung']['nutzung']:.0f} %" if "ermuedung" in aus else "")
          + (f"  FKM statisch {100 * aus['fkm']['nutzung']:.0f} %" if fk else ""))
    return aus, huelle


def rechne_sicher(ordner, name, m, h, auf, lasten, melde=print, loeser="auto", knick=False, **kw):
    """Vernetzen und rechnen, bei einem Fehler neu vernetzen. SPOOLES (in CalculiX) liefert mit mehreren Threads sporadisch
    örtlich falsche Lösungen; die fallen über das Gleichgewicht auf und werden mit einem Thread wiederholt."""
    for faktor in (1, 1.05, 0.96):
        X, E, satz, vol, rk = volumennetz(m, h * faktor, auf, melde=melde, **kw)
        for kerne in (None, 1):
            try:
                e, vm = rechne(ordner, name, X, E, satz, vol, auf, lasten, melde=melde, kerne=kerne, loeser=loeser, knick=knick)
                return e, X, E, vm, rk
            except RuntimeError as f:
                fehler = f
                melde(str(f)[-300:])
    raise RuntimeError(f"Nachweis nicht möglich: {fehler}")
