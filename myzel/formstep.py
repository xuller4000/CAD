# Urheber: Tristan Glas, © 2026
"""Formhälften als STEP: Der Hohlraum bleibt die echte Freiformfläche des Teils, nicht ihre Dreiecke.

gussform.Form schreibt beim Bauen mit, aus welchen einfachen Körpern die Form besteht (Kegel, konvexe Hüllen, Prismen). Hier entstehen dieselben
Körper im CAD-Kern und werden zusammen mit dem Teil aus der STEP-Datei vom Block abgezogen. Kontrolle ist das Volumen gegen die Dreiecksform."""
import numpy as np
from scipy.spatial import ConvexHull


def _st(k, name):
    return getattr(k, name + "_s", None) or getattr(k, name)


def _liste(*k):
    try:
        from OCP.collections import List_TopoDS_Shape as Liste
    except ImportError:
        from OCP.TopTools import TopTools_ListOfShape as Liste
    l = Liste()
    for q in k:
        l.Append(q)
    return l


def lies(pfad):
    from OCP.STEPControl import STEPControl_Reader
    r = STEPControl_Reader()
    r.ReadFile(str(pfad))
    r.TransferRoots()
    return r.OneShape()


def volumen(k):
    from OCP.BRepGProp import BRepGProp
    from OCP.GProp import GProp_GProps
    g = GProp_GProps()
    _st(BRepGProp, "VolumeProperties")(k, g)
    return g.Mass()


def netzvolumen(k, fein=0.15):
    """Volumen über eine Vernetzung: unabhängig von der Integration des CAD-Kerns, die an der Teilungsfläche mit ihren vielen Feldern ungenau ist."""
    from OCP.BRep import BRep_Tool
    from OCP.BRepMesh import BRepMesh_IncrementalMesh
    from OCP.TopAbs import TopAbs_Orientation, TopAbs_ShapeEnum
    from OCP.TopExp import TopExp_Explorer
    from OCP.TopLoc import TopLoc_Location
    from OCP.TopoDS import TopoDS
    BRepMesh_IncrementalMesh(k, fein, False, 0.4, True)
    x, v = TopExp_Explorer(k, TopAbs_ShapeEnum.TopAbs_FACE), 0.0
    while x.More():
        f, l = _st(TopoDS, "Face")(x.Current()), TopLoc_Location()
        n = _st(BRep_Tool, "Triangulation")(f, l)
        if n is None:
            x.Next()                                            # Splitterfläche ohne Dreiecke; eine große fiele am Volumen auf
            continue
        M = l.Transformation()
        P = np.array([[q.X(), q.Y(), q.Z()] for q in (n.Node(i).Transformed(M) for i in range(1, n.NbNodes() + 1))])
        D = np.array([[n.Triangle(i).Value(m) for m in (1, 2, 3)] for i in range(1, n.NbTriangles() + 1)]) - 1
        a, b, c = P[D[:, 0]], P[D[:, 1]], P[D[:, 2]]
        w = np.einsum("ij,ij->", a, np.cross(b, c)) / 6
        v += -w if f.Orientation() == TopAbs_Orientation.TopAbs_REVERSED else w
        x.Next()
    return float(v)


def versetzt(k, T):
    """T: 3 x 4, Drehung mal Maßstab und Verschiebung."""
    from OCP.BRepBuilderAPI import BRepBuilderAPI_Transform
    from OCP.gp import gp_Trsf
    t = gp_Trsf()
    t.SetValues(*[float(v) for v in np.asarray(T, float).ravel()])
    return BRepBuilderAPI_Transform(k, t, True).Shape()


def _verknuepfe(art, a, b, unscharf=0.0):
    from OCP import BRepAlgoAPI as B
    s = getattr(B, "BRepAlgoAPI_" + art)()
    s.SetArguments(_liste(*a))
    s.SetTools(_liste(*b))
    s.SetRunParallel(True)
    if unscharf:
        s.SetFuzzyValue(unscharf)
    s.Build()
    if not s.IsDone():
        raise RuntimeError("Der CAD-Kern konnte die Form nicht schneiden")
    return s.Shape()


def _vieleck(P):
    """Ebene Fläche aus einem Polygon."""
    from OCP.BRepBuilderAPI import BRepBuilderAPI_MakeFace, BRepBuilderAPI_MakePolygon
    from OCP.gp import gp_Pnt
    m = BRepBuilderAPI_MakePolygon()
    for p in P:
        m.Add(gp_Pnt(*map(float, p)))
    m.Close()
    return BRepBuilderAPI_MakeFace(m.Wire(), True).Face()


def _huelle(P):
    """Konvexer Körper aus Punkten, Dreiecke in einer Ebene zu einer Fläche zusammengefasst."""
    from OCP.BRepBuilderAPI import BRepBuilderAPI_MakeSolid, BRepBuilderAPI_Sewing
    from OCP.TopAbs import TopAbs_ShapeEnum
    from OCP.TopExp import TopExp_Explorer
    from OCP.TopoDS import TopoDS
    H = ConvexHull(P)
    ebenen = {}
    for s, e in zip(H.simplices, H.equations):
        k = next((k for k in ebenen if np.abs(np.array(k) - e).max() < 1e-6), None)
        ebenen.setdefault(k if k is not None else tuple(e), set()).update(s.tolist())
    n = BRepBuilderAPI_Sewing(1e-5)
    for e, i in ebenen.items():
        i, a = np.array(sorted(i)), np.array(e[:3])
        s = np.cross(a, [0.3, 0.5, 0.81])
        s /= np.linalg.norm(s)
        c = P[i].mean(0)
        w = np.arctan2((P[i] - c) @ np.cross(a, s), (P[i] - c) @ s)
        n.Add(_vieleck(P[i[np.argsort(w)]]))
    n.Perform()
    x = TopExp_Explorer(n.SewedShape(), TopAbs_ShapeEnum.TopAbs_SHELL)
    k = BRepBuilderAPI_MakeSolid(_st(TopoDS, "Shell")(x.Current())).Solid()
    return k if volumen(k) > 0 else k.Reversed()


def bauteil(q):
    """Ein mitgeschriebener Körper im CAD-Kern."""
    from OCP.BRepPrimAPI import BRepPrimAPI_MakeCone, BRepPrimAPI_MakeCylinder, BRepPrimAPI_MakePrism
    from OCP.gp import gp_Ax2, gp_Dir, gp_Pnt, gp_Vec
    if q[0] in ("kegel", "sand"):
        _, p, e, r1, r2 = q
        l = float(np.linalg.norm(e - p))
        ax = gp_Ax2(gp_Pnt(*map(float, p)), gp_Dir(*map(float, (e - p) / l)))
        return (BRepPrimAPI_MakeCylinder(ax, r1, l) if abs(r1 - r2) < 1e-9 else BRepPrimAPI_MakeCone(ax, r1, r2, l)).Shape()
    if q[0] == "huelle":
        return _huelle(np.asarray(q[1], float))
    return BRepPrimAPI_MakePrism(_vieleck(q[1]), gp_Vec(*map(float, q[2]))).Shape()


def _kasten(lo, hi):
    from OCP.BRepPrimAPI import BRepPrimAPI_MakeBox
    from OCP.gp import gp_Pnt
    return BRepPrimAPI_MakeBox(gp_Pnt(*map(float, lo)), gp_Pnt(*map(float, hi))).Shape()


def _unter(naht, lo, hi, schritt=6.0):
    """Körper unter der Teilungsfläche. Gekröpft ist sie eine glatte B-Spline-Fläche durch ein Punktraster."""
    if naht.eben:
        return _kasten((lo[0] - 5, lo[1] - 5, lo[2] - 5), (hi[0] + 5, hi[1] + 5, float(naht.z.flat[0])))
    from OCP.BRepBuilderAPI import BRepBuilderAPI_MakeFace
    from OCP.BRepPrimAPI import BRepPrimAPI_MakePrism
    from OCP.Geom import Geom_BSplineSurface
    from OCP.gp import gp_Pnt, gp_Vec
    from scipy.interpolate import RectBivariateSpline
    try:
        from OCP.collections import Array1_double as R1, Array1_int as I1, Array2_gp_Pnt as A2
    except ImportError:
        from OCP.TColgp import TColgp_Array2OfPnt as A2
        from OCP.TColStd import TColStd_Array1OfInteger as I1, TColStd_Array1OfReal as R1
    x, y = (np.linspace(lo[i] - 5, hi[i] + 5, int(np.ceil((hi[i] - lo[i] + 10) / schritt)) + 1) for i in (0, 1))
    s = RectBivariateSpline(x, y, naht(*np.meshgrid(x, y, indexing="ij")), s=0)
    knoten = s.get_knots()
    c = s.get_coeffs().reshape(len(x), len(y))
    # Steuerpunkte über den Greville-Stellen: x und y laufen linear mit, die Fläche ist ein Höhenfeld und kann sich nicht falten
    gx, gy = (np.array([k[i + 1:i + 4].mean() for i in range(len(k) - 4)]) for k in knoten)
    a = A2(1, len(gx), 1, len(gy))
    for i, u in enumerate(gx):
        for j, v in enumerate(gy):
            a.SetValue(i + 1, j + 1, gp_Pnt(float(u), float(v), float(c[i, j])))
    teile = []
    for k in knoten:
        w, n = np.unique(k, return_counts=True)
        r, m = R1(1, len(w)), I1(1, len(w))
        for i in range(len(w)):
            r.SetValue(i + 1, float(w[i]))
            m.SetValue(i + 1, int(n[i]))
        teile.append((r, m))
    f = Geom_BSplineSurface(a, teile[0][0], teile[1][0], teile[0][1], teile[1][1], 3, 3)
    k = BRepPrimAPI_MakePrism(BRepBuilderAPI_MakeFace(f, 1e-6).Face(), gp_Vec(0, 0, float(lo[2] - c.max() - 60))).Shape()
    return k if volumen(k) > 0 else k.Reversed()


def _groesste(k, anteil=1e-4):
    """Nur die Körper behalten, die mehr als Splitter an der Teilung sind."""
    from OCP.BRep import BRep_Builder
    from OCP.TopAbs import TopAbs_ShapeEnum
    from OCP.TopExp import TopExp_Explorer
    from OCP.TopoDS import TopoDS_Compound
    x, alle = TopExp_Explorer(k, TopAbs_ShapeEnum.TopAbs_SOLID), []
    while x.More():
        alle.append((volumen(x.Current()), x.Current()))
        x.Next()
    if not alle:
        return k
    v = max(q[0] for q in alle)
    gut = [q for w, q in alle if w > anteil * v]
    if len(gut) == 1:
        return gut[0]
    b, c = BRep_Builder(), TopoDS_Compound()
    b.MakeCompound(c)
    for q in gut:
        b.Add(c, q)
    return c


def _teil(form, pfad):
    return versetzt(lies(pfad), form.T)


def _pruefe(k, soll, was):
    v = netzvolumen(k)
    if abs(v - soll) > 0.004 * soll:
        raise RuntimeError(f"{was}: Volumen {v:.0f} statt {soll:.0f} mm³")
    return k


def _kacheln(k, groesse=4000.0):
    """Große Flächen in Kacheln teilen: Der Schnitt mit den tausend Feldern des Teils sieht dann je Kachel nur die Nachbarn."""
    from OCP.ShapeUpgrade import ShapeUpgrade_ShapeDivideArea
    d = ShapeUpgrade_ShapeDivideArea(k)
    d.MaxArea = groesse
    d.Perform(False)
    return d.Result()


def haelften(form, pfad, melde=lambda *_: None):
    """(Unterteil, Oberteil) als CAD-Körper im KOS der Form."""
    lo, hi = form.block
    teil = _teil(form, pfad)
    dazu = [bauteil(q) for q in form.plan if q[0] != "sand"]
    sand = [bauteil(q) for q in form.plan if q[0] == "sand"]
    block, unter = _kasten(lo, hi), _unter(form.naht, lo, hi)
    aus = []
    for name, was, art, extra, drauf in (("unten", "Unterteil", "Common", (), [bauteil(q) for q in form.fuehrung[0]]),
                                         ("oben", "Oberteil", "Cut", form.fuehrung[1], sand)):
        melde(f"{was} schneiden")
        roh = _verknuepfe(art, [block], [unter])
        if not form.naht.eben:
            roh = _kacheln(roh)
        for unscharf in (0.0, 1e-5, 1e-4):
            try:
                k = _verknuepfe("Cut", [roh], dazu + [bauteil(q) for q in extra], unscharf)
                k = _verknuepfe("Cut", [k], [teil], unscharf)
                if drauf:
                    k = _verknuepfe("Fuse", [k], drauf, unscharf)
                aus.append(_pruefe(_groesste(k), form.teile[name].volume(), was))
                break
            except RuntimeError as e:
                fehler = e
        else:
            raise fehler
    return aus


def schreibe(ordner, ziel, wahl=None, melde=lambda *_: None, f=None):
    """Unterteil und Oberteil als STEP. Rückgabe: Dateinamen. Koordinaten: z ist die Ziehrichtung."""
    from pathlib import Path

    from . import flaeche, gussform
    f = f or gussform.aus_ergebnis(ordner, wahl, melde)
    if "unten" not in f.teile:
        raise ValueError("Beim Feinguss gibt es keine Formhälften, nur die Wachstraube")
    ziel = Path(ziel)
    namen = []
    for name, k in zip(("unten", "oben"), haelften(f, Path(ordner) / "bauteil.step", melde)):
        melde("STEP schreiben")
        flaeche.schreibe_step(k, ziel / f"{name}.step")
        namen.append(f"{name}.step")
    return namen
