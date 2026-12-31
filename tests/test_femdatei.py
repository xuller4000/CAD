# Urheber: Tristan Glas, © 2026
"""Die Dateien für fremde FEM-Programme: jede wird mit einem eigenen kleinen Leser zurückgelesen und gelöst, das Ergebnis muss unserem gleichen.
Mit den Programmen selbst geprüft (nicht Teil der Tests, weil sie nicht überall liegen): Nastran-Datei mit MYSTRAN, Code_Aster-Datei mit code_aster."""
import copy
import re
import subprocess
import zipfile

import numpy as np
import pytest
import scipy.sparse as sp
from scipy.sparse.linalg import spsolve
from scipy.spatial.transform import Rotation

from myzel import direkt, femdatei, kern, nachweis
from test_sitz import lasche

FAELLE = ["starr", "weich", "gemischt", "verteilt", "schraeg", "fest"]


@pytest.fixture(scope="module")
def netz():
    return lasche(14.0)[1:]


def modell(netz, fall):
    (X, T, satz, *_), auf, last = copy.deepcopy(netz)
    for a, k in zip(auf.anschluesse, dict(starr=[None] * 3, weich=[2e4] * 3).get(fall, [2e4, None, 4e4])):
        a.sitz = k
    last.update(M=np.array([0, 700.0, 300.0]), F=np.asarray(last["F"], float), verteilt=fall == "verteilt")
    if fall == "fest":
        auf.anschluesse[0].dreht = False
    if fall == "schraeg":
        Q, o = Rotation.from_euler("xyz", [25, 40, -15], degrees=True).as_matrix(), np.array([10.0, 20, 30])
        X = np.ascontiguousarray(X @ Q.T) + o
        for a in auf.anschluesse:
            a.p, a.a, a.s, a.t = Q @ a.p + o, Q @ a.a, Q @ a.s, Q @ a.t
        last.update(p=Q @ last["p"] + o, F=Q @ last["F"], M=Q @ last["M"])
    return X, T, satz, auf, last


def soll(m):
    fe = []
    direkt.loese(*m[:4], [m[4]], lambda i, y: fe.append(y.verschiebung(m[4])[0]))
    return fe[0]


def loese(X, T, E, nu, federn, gleichungen, fest, kraft, n):
    """Volumen + Federn (i, j, Grad, c) unter Gleichungen [(Knoten, Grad, Beiwert) ...], 6 Freiheitsgrade je Knoten. Der erste Eintrag wird eliminiert."""
    K = steif(X, T, E, nu, n)
    if federn:
        i, j, d, c = (np.array(q) for q in zip(*federn))
        a, b = 6 * i + d, 6 * j + d
        K = K + sp.coo_matrix((np.r_[c, c, -c, -c], (np.r_[a, b, a, b], np.r_[a, b, b, a])), shape=K.shape)
    weg = {6 * g[0][0] + g[0][1] for g in gleichungen}
    z, s, w = [], [], []
    for g in gleichungen:
        for k, d, c in g[1:]:
            assert 6 * k + d not in weg                         # keine verketteten Gleichungen
            z.append(6 * g[0][0] + g[0][1]), s.append(6 * k + d), w.append(-c / g[0][2])
    frei = np.array([q for q in range(6 * n) if q not in weg])
    B = (sp.coo_matrix((np.ones(len(frei)), (frei, frei)), shape=K.shape) + sp.coo_matrix((w, (z, s)), shape=K.shape)).tocsr()
    A = (B.T @ K @ B).tocsr()
    belegt = np.setdiff1d(np.nonzero(np.asarray(abs(A).sum(1)).ravel() > 0)[0], [6 * k + d for k, d in fest])
    f = np.zeros(6 * n)
    for k, d, v in kraft:
        f[6 * k + d] += v
    u = np.zeros(6 * n)
    u[belegt] = spsolve(A[belegt][:, belegt].tocsc(), (B.T @ f)[belegt])
    return (B @ u).reshape(n, 6)


def steif(X, T, E, nu, n):
    """Steifigkeit der Tetraeder mit vier Stützstellen, unabhängig vom Kern."""
    a, b = 0.5854101966249685, 0.1381966011250105
    D = np.zeros((6, 6))
    D[:3, :3] = nu
    D[range(3), range(3)] = 1 - nu
    D[range(3, 6), range(3, 6)] = (1 - 2 * nu) / 2
    D *= E / (1 + nu) / (1 - 2 * nu)
    P, KE = X[T], np.zeros((len(T), 30, 30))
    dL = np.array([[-1.0, -1, -1], [1, 0, 0], [0, 1, 0], [0, 0, 1]])
    for q in range(4):
        L = np.full(4, b)
        L[q] = a
        dN = np.vstack([(4 * L[i] - 1) * dL[i] for i in range(4)] + [4 * (L[i] * dL[j] + L[j] * dL[i]) for i, j in ((0, 1), (1, 2), (0, 2), (0, 3), (1, 3), (2, 3))])
        J = np.einsum("ia,eib->eab", dN, P)
        G = np.einsum("eab,ib->eia", np.linalg.inv(J), dN)
        B = np.zeros((len(T), 6, 30))
        for r, (i, j) in enumerate(((0, 0), (1, 1), (2, 2))):
            B[:, r, i::3] = G[:, :, j]
        for r, (i, j) in enumerate(((0, 1), (0, 2), (1, 2)), 3):
            B[:, r, i::3], B[:, r, j::3] = G[:, :, j], G[:, :, i]
        KE += np.einsum("eri,rs,esj,e->eij", B, D, B, np.linalg.det(J) / 24, optimize=True)
    k = (6 * T[:, :, None] + np.arange(3)).reshape(len(T), 30)
    return sp.coo_matrix((KE.ravel(), (np.repeat(k, 30, 1).ravel(), np.tile(k, 30).ravel())), shape=(6 * n, 6 * n)).tocsr()


def starr(ref, folgt, P):
    """u = u_ref + Drehung x Abstand, als Gleichungen."""
    aus = []
    for k in folgt:
        r = P[k] - P[ref]
        for d, t in enumerate(((((4, r[2]), (5, -r[1]))), ((5, r[0]), (3, -r[2])), ((3, r[1]), (4, -r[0])))):
            aus.append([(k, d, 1.0), (ref, d, -1.0)] + [(ref, g, -c) for g, c in t if c])
    return aus


GRAD = dict(UX=0, UY=1, UZ=2, ROTX=3, ROTY=4, ROTZ=5, FX=0, FY=1, FZ=2, MX=3, MY=4, MZ=5)


def lies_ansys(t):
    Z, i = t.splitlines(), 0
    P, T, E, art, wert, satz, wahl, typ, real, fest, kraft, gl = {}, [], {}, {}, {}, {}, None, 1, 1, [], [], []
    federn = []
    while i < len(Z):
        q = [w.strip() for w in Z[i].split(",")]
        if q[0] == "NBLOCK":
            assert Z[i + 1] == "(3i9,6e21.13e3)" and int(q[3]) == int(q[4])
            for l in Z[i + 2:i + 2 + int(q[4])]:
                assert len(l) == 27 + 63
                P[int(l[:9])] = [float(l[27 + 21 * k:48 + 21 * k]) for k in range(3)]
            i += 2 + int(q[4])
            assert Z[i].startswith("N,R5.3,LOC,-1")
        elif q[0] == "EBLOCK":
            for k in range(int(q[4])):
                a, b = Z[i + 2 + 2 * k], Z[i + 3 + 2 * k]
                f = [int(a[j:j + 9]) for j in range(0, len(a), 9)]
                assert len(f) == 19 and f[8] == 10 and f[10] == k + 1
                T.append(f[11:] + [int(b[j:j + 9]) for j in range(0, len(b), 9)])
            i += 2 + 2 * int(q[4])
            assert Z[i].strip() == "-1"
        elif q[0] == "CMBLOCK":
            n = (int(q[3]) + 7) // 8
            satz[q[1]] = [int(v) for l in Z[i + 2:i + 2 + n] for v in re.findall(".{10}", l)]
            assert len(satz[q[1]]) == int(q[3])
            i += 1 + n
        elif q[0] == "ET":
            art[int(q[1])] = (q[2], q[3:])
        elif q[0] == "MP":
            E[q[1]] = float(q[3])
        elif q[0] == "R":
            wert[int(q[1])] = [float(v) for v in q[2:]]
        elif q[0] == "TYPE":
            typ = int(q[1])
        elif q[0] == "REAL":
            real = int(q[1])
        elif q[0] == "EN" and art[typ][0] == "COMBIN14":
            federn.append((int(q[2]), int(q[3]), int(art[typ][1][1]) - 1, wert[real][0]))
        elif q[0] == "CMSEL":
            wahl = satz[q[2]]
        elif q[0] == "CERIG":
            assert q[2:] == ["ALL", "UXYZ"]
            gl.append((int(q[1]), wahl))
        elif q[0] == "CE":
            g = q[3:]
            gl.append([(int(g[k]), GRAD[g[k + 1]], float(g[k + 2])) for k in range(0, len(g), 3)])
        elif q[0] == "D":
            fest.append((int(q[1]), GRAD[q[2]]))
        elif q[0] == "F":
            kraft.append((int(q[1]), GRAD[q[2]], float(q[3])))
        i += 1
    P = np.array([P[k] for k in range(1, len(P) + 1)])
    G = []
    for g in gl:
        G += starr(g[0] - 1, [k - 1 for k in g[1]], P) if isinstance(g, tuple) else [[(k - 1, d, c) for k, d, c in g if c]]
    return loese(P, np.array(T) - 1, E["EX"], E["PRXY"], [(a - 1, b - 1, d, c) for a, b, d, c in federn], G, [(k - 1, d) for k, d in fest], [(k - 1, d, v) for k, d, v in kraft], len(P))


def lies_nastran(t):
    Z = [l for l in t.split("BEGIN BULK\n")[1].splitlines()]
    K, i = [], 0
    while Z[i] != "ENDDATA":
        l, gross = Z[i], "*" in Z[i][:8]
        if l.startswith("PARAM"):
            i += 1
            continue
        w = 16 if gross else 8
        f = [l[j:j + w].strip() for j in range(8, 72, w)]
        i += 1
        while Z[i][:8].strip() in ("*", "+"):
            f += [Z[i][j:j + w].strip() for j in range(8, 72, w)]
            i += 1
        K.append((l[:8].strip(" *"), f))
    zahl = lambda s: float(re.sub(r"(?<=\d)([+-]\d+)$", r"E\1", s))  # noqa: E731
    knoten = {int(f[0]): ([zahl(v) for v in f[2:5]], int(f[5] or 0)) for k, f in K if k == "GRID"}
    P = np.array([knoten[k][0] for k in range(1, len(knoten) + 1)])
    T = np.array([[int(v) for v in f[2:12]] for k, f in K if k == "CTETRA"]) - 1
    E, nu = next((zahl(f[1]), zahl(f[3])) for k, f in K if k == "MAT1")
    achse = {}
    for k, f in K:
        if k == "CORD2R":
            A, B, C = (np.array([zahl(v) for v in f[j:j + 3]]) for j in (2, 5, 8))
            e3 = (B - A) / np.linalg.norm(B - A)
            e2 = np.cross(e3, C - A)
            e2 /= np.linalg.norm(e2)
            achse[int(f[0])] = np.array([np.cross(e2, e3), e2, e3])
    federn = [(int(f[2]) - 1, int(f[4]) - 1, int(f[3]) - 1, zahl(f[1])) for k, f in K if k == "CELAS2"]
    G, fest, kraft = [], [], []
    for k, f in K:
        if k == "RBE2":
            assert f[2] == "123"
            G += starr(int(f[1]) - 1, [int(v) - 1 for v in f[3:] if v], P)
        elif k in ("FORCE", "MOMENT"):
            kraft += [(int(f[1]) - 1, d + 3 * (k == "MOMENT"), zahl(f[3]) * zahl(f[4 + d])) for d in range(3)]
        elif k == "SPC1":
            assert f[1] in ("12356", "123456")
            r = int(f[2]) - 1
            fest += [(r, d) for d in range(3)]
            if len(f[1]) == 6:
                fest += [(r, d) for d in (3, 4, 5)]
            else:                                               # nur die Drehung um die Bohrungsachse bleibt: örtlich 1 = Bohrungsachse
                a = achse[knoten[r + 1][1]][0]
                fest.append((r, a))
    return drehbar(P, T, E, nu, federn, G, fest, kraft)


def drehbar(P, T, E, nu, federn, G, fest, kraft):
    """Festhaltungen (Knoten, Achse) heißen: nur Drehung um diese Achse. Dafür wird ROTX zur Drehung um die Achse."""
    um = {r: a for r, a in fest if not np.isscalar(a)}
    H = []
    for g in G:
        neu = [q for q in g if q[0] not in um or q[1] < 3]
        c = sum(c * um[k][d - 3] for k, d, c in g if k in um and d > 2)
        H.append(neu + ([(next(k for k, d, _ in g if k in um and d > 2), 3, c)] if c else []))
    return loese(P, T, E, nu, federn, H, [(r, a) for r, a in fest if np.isscalar(a)] + [(r, d) for r in um for d in (4, 5)], kraft, len(P))


def lies_abaqus(t):
    K = []
    for l in t.splitlines():
        if l.startswith("*"):
            K.append(([w.strip() for w in l.split(",")], []))
        else:
            K[-1][1].append([w.strip() for w in l.split(",")])
    P, T, satz, el, G, fest, kraft, federn, achse, flaeche = {}, [], {}, {}, [], [], [], [], {}, {}
    for k, z in K:
        p = dict(w.split("=", 1) for w in k[1:] if "=" in w)
        if k[0] == "*NODE":
            P.update({int(q[0]): [float(v) for v in q[1:]] for q in z})
        elif k[0] == "*ELEMENT" and p["TYPE"] == "C3D10":
            T = [[int(v) for v in q[1:]] for q in z]
        elif k[0] == "*ELEMENT":
            el[p["ELSET"]] = [[int(v) for v in q[1:]] for q in z]
        elif k[0] == "*NSET":
            satz[p["NSET"]] = [int(v) for q in z for v in q if v]
        elif k[0] == "*ELASTIC":
            E, nu = map(float, z[0])
        elif k[0] == "*SPRING":
            assert z[0][0] == z[0][1]
            federn += [(a - 1, b - 1, int(z[0][0]) - 1, float(z[1][0])) for a, b in el[p["ELSET"]]]
        elif k[0] == "*SURFACE":
            flaeche[p["NAME"]] = satz[z[0][0]]
        elif k[0] == "*COUPLING":
            kopplung = (int(p["REF NODE"]), flaeche[p["SURFACE"]])
        elif k[0] == "*KINEMATIC":
            assert z == [["1", "3"]]
            G.append(kopplung)
        elif k[0] == "*TRANSFORM":
            achse[p["NSET"]] = np.array([float(v) for v in z[0][:3]])
        elif k[0] == "*BOUNDARY":
            for q in z:
                r, a, b = satz[q[0]][0] - 1, int(q[1]), int(q[-1])
                fest += [(r, d - 1) for d in range(a, b + 1)] if (a, b) != (5, 6) or q[0] not in achse else [(r, achse[q[0]])]
        elif k[0] == "*CLOAD":
            kraft = [(k - 1, int(q[1]) - 1, float(q[2])) for q in z for k in (satz.get(q[0]) or [int(q[0])])]
    P = np.array([P[k] for k in range(1, len(P) + 1)])
    return drehbar(P, np.array(T) - 1, E, nu, federn, [g for r, L in G for g in starr(r - 1, [k - 1 for k in L], P)], fest, kraft)


@pytest.mark.parametrize("fall", FAELLE)
def test_fremde_datei_rechnet_wie_wir(netz, fall, tmp_path):
    m = modell(netz, fall)
    U = soll(m)
    for programm, lies in (("abaqus", lies_abaqus), ("ansys", lies_ansys), ("nastran", lies_nastran)):
        p = tmp_path / f"a{femdatei.ENDUNG[programm]}"
        femdatei.schreibe(p, programm, *m)
        t = p.read_text(encoding="ascii")
        assert max(map(len, t.splitlines())) <= dict(nastran=80, abaqus=256, ansys=180)[programm]
        u = lies(t)[:len(m[0]), :3]
        assert np.abs(u - U).max() < 2e-3 * np.abs(U).max(), programm       # der eigene Leser hat weniger Stützstellen als der Kern


@pytest.mark.parametrize("fall", ["gemischt", "schraeg", "verteilt"])
def test_aster_datei_ist_vollstaendig(netz, fall, tmp_path):
    X, T, satz, auf, last = m = modell(netz, fall)
    femdatei.schreibe(tmp_path / "a.zip", "aster", *m)
    with zipfile.ZipFile(tmp_path / "a.zip") as z:
        assert sorted(z.namelist()) == ["bauteil.comm", "bauteil.export", "bauteil.mail"]
        mail, comm = z.read("bauteil.mail").decode("ascii"), z.read("bauteil.comm").decode("ascii")
    compile(comm, "bauteil.comm", "exec")
    assert max(map(len, mail.splitlines())) <= 80
    P = np.array([l.split()[1:] for l in mail.split("COOR_3D\n")[1].split("\nFINSF")[0].splitlines()], float)
    assert np.allclose(P[:len(X)], X, atol=1e-10)
    V = np.array(re.sub(r"[VN]", "", mail.split("TETRA10\n")[1].split("\nFINSF")[0]).split(), int).reshape(-1, 11)
    assert (V[:, 1:] == T + 1).all()
    if fall != "verteilt":
        assert np.allclose([float(re.search(rf"{k}=([-\d.e+]+)", comm.split("FORCE_NODALE")[1])[1]) for k in ("FX", "FY", "FZ")], last["F"], atol=1e-6)


@pytest.mark.skipif(not nachweis.finde_ccx(), reason="CalculiX fehlt")
@pytest.mark.parametrize("fall", ["weich", "gemischt", "verteilt"])
def test_abaqus_datei_laeuft_in_calculix(netz, fall, tmp_path):
    """CalculiX liest dieselben Karten, solange die Bohrungsachse längs einer Achse liegt."""
    m = modell(netz, fall)
    femdatei.schreibe(tmp_path / "a.inp", "abaqus", *m)
    t = (tmp_path / "a.inp").read_text()
    t = t.replace(", PERTURBATION", "").replace("*OUTPUT, FIELD\n*NODE OUTPUT\nU, RF\n*ELEMENT OUTPUT, ELSET=TEIL\nS", "*NODE FILE\nU")
    (tmp_path / "a.inp").write_text(t)
    subprocess.run([nachweis.finde_ccx(), "a"], cwd=tmp_path, capture_output=True, timeout=120)
    u, U = nachweis.lies_frd(tmp_path / "a.frd", "DISP", 3)[:len(m[0]), 1:], soll(m)
    assert np.abs(u - U).max() < 1e-3 * np.abs(U).max()
