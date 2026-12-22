"""Unabhängiger Nachweis mit CalculiX: der fertige CAD-Körper, quadratische Tetraeder (C3D10), eigenes Randbedingungsmodell.

Einheiten mm / N / t / MPa. Lager: Bohrung starr an Bezugspunkt, Verschiebung fest, Drehung um die Bohrungsachse frei.
Last: Lastbohrungen und Nut starr an den Lastangriffspunkt.
"""
import os
import re
import shutil
import subprocess
from pathlib import Path

import numpy as np


def cad_netz(K, genau=0.03, winkel=0.2):
    """Wasserdichtes Dreiecksnetz des CAD-Körpers."""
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
        if not m.is_watertight:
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
    """Wie _volumennetz, probiert bei einem TetGen-Abbruch leicht andere Netzweiten."""
    for faktor in (1, 0.96, 1.05, 0.9, 1.1, 0.85):
        try:
            return _volumennetz(m, h * faktor, auf, **kw)
        except RuntimeError as e:
            fehler = e
            if kw.get("melde", print) is print:
                print(f"  Netzweite {h * faktor:.2f}: {e}", flush=True)
    raise RuntimeError(f"Kein Volumennetz möglich: {fehler}")


def _volumennetz(m, h, auf, melde=print, feld=0.8):
    """(Knoten, C3D10-Elemente, Bohrungsknoten, Elementvolumen, Randknoten).

    Das Rechennetz entsteht aus dem Abstandsfeld des CAD-Körpers, nicht aus dem Optimierungsgitter.
    """
    import pymeshlab as ml
    from . import flaeche, haut, kern
    if isinstance(m, tuple):                                    # direkt ein Abstandsfeld (f, Ursprung, Schrittweite)
        f, o, hf = m
    elif not hasattr(m, "cad_feld"):
        o = m.vertices.min(0) - 3 * feld
        n = tuple(int(v) for v in np.ceil((m.vertices.max(0) - o) / feld) + 4)
        m.cad_feld = kern.netzabstand(m.triangles, n, o, feld, 5 * feld), o, feld
    if not isinstance(m, tuple):
        f, o, hf = m.cad_feld
    F_ = flaeche.Feld(f, o, hf)
    V, F = flaeche.dreiecke(f, o, hf)
    chi = flaeche.euler(F)

    def einrasten(V):                                           # Bohrungsknoten exakt auf den Zylinder
        for a in auf.anschluesse:
            s, t, z = a.koord(V)
            r = np.hypot(s, t)
            k = (np.abs(r - a.R) < 0.05 * min(h, 4)) & (np.abs(z) < a.L / 2 + 5)
            V[k] += ((a.R / r[k] - 1)[:, None]) * (s[k, None] * a.s + t[k, None] * a.t)
        return V

    def neu(V, F, L, n):
        ms = ml.MeshSet(verbose=False)
        ms.add_mesh(ml.Mesh(V, F))
        # 180 Grad: auch entlang der Bohrungskanten dürfen Splitter verschmelzen, die Form holt die Projektion zurück
        ms.meshing_isotropic_explicit_remeshing(selectedonly=False, iterations=n, targetlen=ml.PureValue(L), featuredeg=180, checksurfdist=False)
        c = ms.current_mesh()
        c.compact()
        return np.array(c.vertex_matrix()), np.array(c.face_matrix())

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
        s = flaeche.selbstschnitte(V, F)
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
        return P, T, d

    for opt in (dict(mindihedral=10, minratio=1.4, nobisect=True), dict(mindihedral=0, minratio=1.6, nobisect=True), dict(mindihedral=5, minratio=1.6)):
        try:
            P, T, d = tetraeder(**opt)
            break
        except RuntimeError as e:
            grund = f"{e}; {grund}" if 'grund' in locals() else e
    else:
        raise RuntimeError(f"TetGen: {grund}")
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
        schlecht = _kleinste_jacobi(X, T10) < 0.15
        if not schlecht.any():
            break
        kn_ = np.unique(T10[schlecht, 4:])
        X[kn_] = 0.5 * X[kn_] + 0.5 * gerade[kn_]
    satz = {}
    for a in auf.anschluesse:
        r, z = a.radial(X[rk])
        satz[a.name] = rk[(np.abs(r - a.R) < 0.02 + 0.6 * h * h / 8 / a.R) & (np.abs(z) < a.L / 2 + 0.3)]
    vol = np.abs(d) / 6
    a_, b_ = 0.5854101966249685, 0.1381966011250105             # Volumen der gekrümmten Elemente
    v_ = 0
    dL = np.array([[-1, -1, -1], [1, 0, 0], [0, 1, 0], [0, 0, 1]], float)
    for l in np.full((4, 4), b_) + (a_ - b_) * np.eye(4):
        dN = np.concatenate([(4 * l - 1)[:, None] * dL, [4 * (l[i] * dL[j] + l[j] * dL[i]) for i, j in kn]])
        v_ = v_ + np.linalg.det(np.einsum("nk,enx->ekx", dN, X[T10])) / 24
    vol = v_
    melde(f"C3D10-Netz h={h}: {len(X)} Knoten, {len(T)} Elemente, kleinstes Volumen {vol.min():.1e} mm3, "
          + ", ".join(f"{k} {len(v)}" for k, v in satz.items()))
    return X, T10, satz, vol, rk


def _kleinste_jacobi(X, T):
    """Kleinste Jacobi-Determinante an Ecken und Integrationspunkten, bezogen auf das gerade Element."""
    a, b = 0.5854101966249685, 0.1381966011250105
    L = np.r_[np.eye(4), np.full((4, 4), b) + (a - b) * np.eye(4)]
    dL = np.array([[-1, -1, -1], [1, 0, 0], [0, 1, 0], [0, 0, 1]], float)
    kn = [(0, 1), (1, 2), (0, 2), (0, 3), (1, 3), (2, 3)]
    P = X[T]
    d0 = np.linalg.det(np.stack([P[:, i] - P[:, 0] for i in (1, 2, 3)], 1))
    aus = np.full(len(T), np.inf)
    for l in L:
        dN = np.concatenate([(4 * l - 1)[:, None] * dL, [4 * (l[i] * dL[j] + l[j] * dL[i]) for i, j in kn]])
        aus = np.minimum(aus, np.linalg.det(np.einsum("nk,enx->ekx", dN, P)) / d0)
    return aus


def schreibe_inp(pfad, X, T, satz, auf, last):
    w = auf.werkstoff
    N = len(X)
    z = ["*HEADING", "Myzel-Nachweis, mm N t MPa", "*NODE, NSET=NALL"]
    z += ["%d,%.13g,%.13g,%.13g" % (i + 1, *p) for i, p in enumerate(X)]
    z.append("*ELEMENT, TYPE=C3D10, ELSET=TEIL")
    z += [",".join(map(str, t)) for t in (np.c_[np.arange(len(T)), T] + 1).tolist()]
    rand, ref = [], N + 1
    vergeben = np.zeros(0, int)

    def nset(name, k):
        z.append(f"*NSET, NSET={name}")
        k = (np.asarray(k) + 1).tolist()
        z.extend(",".join(map(str, k[i:i + 12])) for i in range(0, len(k), 12))
    gruppen = [(a.name, np.setdiff1d(satz[a.name], vergeben), a.p, a) for a in auf.anschluesse if a.typ == "lager"]
    gruppen.append(("LAST", np.unique(np.concatenate([satz[k] for k in last["an"]])), last["p"], None))
    refs = {}
    for name, k, p, a in gruppen:
        z += [f"*NODE, NSET=R{name}", "%d,%.9g,%.9g,%.9g" % (ref, *p), f"*NODE, NSET=D{name}", "%d,%.9g,%.9g,%.9g" % (ref + 1, *p)]
        nset(f"B{name}", k)
        z.append(f"*RIGID BODY, NSET=B{name}, REF NODE={ref}, ROT NODE={ref + 1}")
        if a is not None:
            frei = int(np.argmax(np.abs(a.a))) + 1
            if abs(a.a[frei - 1]) < 0.999:
                raise ValueError(f"Lagerachse {name} liegt nicht achsparallel im lokalen KOS")
            rand += [f"{ref},1,3"] + [f"{ref + 1},{d},{d}" for d in (1, 2, 3) if d != frei]
        refs[name] = ref
        ref += 2
    z += ["*MATERIAL, NAME=GJS", "*ELASTIC", f"{w['E']},{w['nu']}", "*SOLID SECTION, ELSET=TEIL, MATERIAL=GJS", "*BOUNDARY"] + rand
    z += ["*STEP", "*STATIC, SOLVER=ITERATIVE CHOLESKY" if N > 420000 else "*STATIC, SOLVER=SPOOLES", "*CLOAD"]
    z += [f"{refs['LAST']},{d + 1},{last['F'][d]:.9g}" for d in range(3)]
    z += [f"{refs['LAST'] + 1},{d + 1},{last['M'][d]:.9g}" for d in range(3) if last["M"][d]]
    z += ["*NODE FILE", "U", "*EL FILE", "S"]
    for a in auf.anschluesse:
        if a.typ == "lager":
            z += [f"*NODE PRINT, NSET=R{a.name}", "RF"]
    z += ["*NODE PRINT, NSET=RLAST", "U", "*END STEP"]
    Path(pfad).write_text("\n".join(z) + "\n")
    return refs


def lies_frd(pfad, name, n):
    aus, an = [], False
    for l in open(pfad):
        if l.startswith(" -4"):
            an = l[5:13].strip() == name
        elif l.startswith(" -3"):
            an = False
        elif an and l.startswith(" -1"):
            aus.append((int(l[3:13]), *[float(l[13 + 12 * i:25 + 12 * i]) for i in range(n)]))
    return np.array(aus)


def rechne(ordner, name, X, T, satz, vol, auf, last, rk, abstand=3.0, melde=print, kerne=None):
    ccx = os.environ.get("CCX") or shutil.which("ccx") or shutil.which("ccx_dynamic")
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
    S, U = lies_frd(ordner / f"{name}.frd", "STRESS", 6), lies_frd(ordner / f"{name}.frd", "DISP", 3)
    s = np.zeros((len(X), 6))
    k = S[:, 0].astype(int) - 1
    ok = k < len(X)
    s[k[ok]] = S[ok, 1:]
    from .kern import mises
    vm = mises(s)
    # Volumengewicht je Knoten, damit das Quantil nicht vom Netz abhängt
    g = np.bincount(T.ravel(), np.repeat(vol / 10, 10), len(X))
    fern = np.ones(len(X), bool)
    for a in auf.anschluesse:
        r, z = a.radial(X)
        fern &= ~((r < a.R + abstand) & (np.abs(z) < a.L / 2 + abstand))

    def quantil(m, q):
        o = np.argsort(vm[m])
        c = np.cumsum(g[m][o])
        return float(vm[m][o][np.searchsorted(c, q * c[-1])])
    dat = (ordner / f"{name}.dat").read_text()
    zahl = [[float(v) for v in l.split()] for l in dat.splitlines() if re.match(r"^\s+\d+\s+[-\d.]", l)]
    lager = [a.name for a in auf.anschluesse if a.typ == "lager"]
    RF = {n: np.array(z[1:4]) for n, z in zip(lager, zahl)}
    u = np.array(zahl[len(lager)][1:4])
    fehler = float(np.linalg.norm(sum(RF.values()) + last["F"]) / np.linalg.norm(last["F"]))
    if fehler > 1e-3:
        raise RuntimeError(f"CalculiX {name}: Lagerkräfte weichen {fehler * 100:.2f} % von der Last ab, Ergebnis verworfen")
    i = np.nonzero(fern)[0][np.argmax(vm[fern])]
    aus = dict(knoten=len(X), elemente=len(T), masse=float(vol.sum() * auf.werkstoff["rho"]), u=float(np.linalg.norm(u)), u_vektor=u.tolist(),
               p99=quantil(fern, .99), p999=quantil(fern, .999), max=float(vm[i]), ort=X[i].tolist(),
               reaktionen={k: v.tolist() for k, v in RF.items()}, gleichgewicht=fehler)
    melde(f"CalculiX {name}: {aus['masse']:.3f} kg  u {aus['u']:.2f} mm  P99 {aus['p99']:.0f}  P99,9 {aus['p999']:.0f}  "
          f"max {aus['max']:.0f} MPa bei {np.round(X[i], 0)}  Gleichgewicht {fehler * 100:.4f} %")
    return aus, vm


def rechne_sicher(ordner, name, m, h, auf, last, melde=print):
    """Vernetzen und rechnen. SPOOLES liefert mit mehreren Threads sporadisch örtlich falsche Lösungen; die fallen über
    das Gleichgewicht auf und werden mit einem Thread wiederholt. Hilft das nicht, kommt ein neues Netz."""
    for faktor in (1, 1.05, 0.96):
        X, E, satz, vol, rk = volumennetz(m, h * faktor, auf, melde=melde)
        for kerne in (None, 1):
            try:
                e, vm = rechne(ordner, name, X, E, satz, vol, auf, last, rk, melde=melde, kerne=kerne)
                return e, X, E, vm, rk
            except RuntimeError as f:
                fehler = f
                melde(str(f)[-300:])
    raise RuntimeError(f"Nachweis nicht möglich: {fehler}")
