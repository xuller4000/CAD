# Urheber: Tristan Glas, © 2026
"""Anlageflächen: Lager oder Last an einer Fläche des Bauraums statt an einer Bohrung, ganz oder nur in einem Kreis um einen Punkt.

In der Aufgabe: form "flaeche", mitte = Punkt auf der Fläche, achse = Normale nach außen, radius = Kreis um den Punkt oder None = ganze Fläche.
Unter der Fläche bleibt eine Lage Material der Dicke wand stehen."""
import numpy as np
from scipy import ndimage
from scipy.sparse import coo_matrix
from scipy.sparse.csgraph import connected_components
from scipy.spatial import cKDTree

from . import kern
from .kern import nd


def verschweisst(T):
    """Dreiecke (n, 3, 3) -> Netz mit gemeinsamen Ecken."""
    import trimesh
    m = trimesh.Trimesh(*trimesh.triangles.to_kwargs(np.asarray(T, float)).values(), process=False)
    m.merge_vertices(digits_vertex=4)
    return m


def gebiete(m, knick=30.0):
    """Nummer der Fläche je Dreieck. Ebene Stücke gehören zusammen, dazu benachbarte Stücke einer gekrümmten Fläche. Eine Ebene und die Rundung,
    die tangential an sie anschließt, bleiben getrennt: Die Streifen der Rundung sind viel kleiner als die Ebene."""
    n, adj, w = len(m.faces), m.face_adjacency, np.degrees(m.face_adjacency_angles)

    def gruppen(k):
        return connected_components(coo_matrix((np.ones(k.sum()), adj[k].T), shape=(n, n)), False)[1]
    eben = gruppen(w < 0.3)
    A = np.bincount(eben, m.area_faces)
    a, b = A[eben[adj[:, 0]]], A[eben[adj[:, 1]]]
    return gruppen((w < 0.3) | (w < knick) & (np.maximum(a, b) < 12 * np.minimum(a, b)))


def liste(V, F):
    """Flächen für die Oberfläche: (Nummer je Dreieck, Liste aus mitte (Schwerpunkt), punkt (sicher auf der Fläche), achse, flaeche in mm², eben)."""
    import trimesh
    m = trimesh.Trimesh(V, F, process=False)
    nr, aus = gebiete(m), []
    n, A, M = m.face_normals, m.area_faces, m.triangles_center
    neu = np.full(nr.max() + 1, -1)
    for i in np.argsort(-np.bincount(nr, A), kind="stable"):
        k = np.nonzero(nr == i)[0]
        if A[k].sum() <= 0:
            continue
        c = (A[k, None] * M[k]).sum(0) / A[k].sum()
        d = ((M[k] - c)**2).sum(1)
        t = k[d.argmin()]
        innen = np.linalg.norm(trimesh.triangles.closest_point(m.triangles[k], np.repeat(c[None], len(k), 0)) - c, axis=1)
        eben = bool((n[k] @ n[t]).min() > 0.99999)
        neu[i] = len(aus)
        aus.append(dict(mitte=np.round(c, 4).tolist(), punkt=np.round(c if eben and innen.min() < 1e-6 else M[t], 4).tolist(),
                        achse=np.round(n[t], 6).tolist(), flaeche=round(float(A[k].sum()), 2), eben=eben))
    return neu[nr], aus


def ausschnitt(m, p, a, R=None):
    """Dreiecke der Fläche von m, auf der p liegt. a: Normale dort. R: nur der Teil im Kreis um p."""
    import trimesh
    q = trimesh.triangles.closest_point(m.triangles, np.repeat(np.asarray(p, float)[None], len(m.faces), 0))
    d = np.linalg.norm(q - p, axis=1) + 1e3 * (m.face_normals @ a < 0.5)
    i = int(d.argmin())
    if d[i] > 0.02 * float(np.linalg.norm(m.extents)) + 0.1:
        raise ValueError("Die gewählte Fläche liegt nicht auf dem Bauraum")
    nr = gebiete(m)
    k = nr == nr[i]
    if R is None:
        return m.triangles[k]
    # Im Kreis zählt nur, was der Blick längs der Normalen auch trifft und zusammenhängt: nicht die Rückseite eines Rohres
    V, F = m.vertices, m.faces[k & (m.face_normals @ a > 0.2)]
    s = np.cross(a, np.eye(3)[np.abs(a).argmin()])
    s /= np.linalg.norm(s)
    t = np.cross(a, s)
    for w in np.linspace(0, 2 * np.pi, 48, endpoint=False):
        e = np.cos(w) * s + np.sin(w) * t
        V, F = trimesh.intersections.slice_faces_plane(V, F, -e, p + R / np.sinc(1 / 48) * e)[:2]
        if not len(F):
            raise ValueError("Der Kreis trifft die gewählte Fläche nicht")
    T = V[F]
    return T[np.linalg.norm(np.cross(T[:, 1] - T[:, 0], T[:, 2] - T[:, 0]), axis=1) > 1e-9]


def umrisse(T):
    """Geschlossene Randzüge einer Dreiecksmenge, Ecken auf geraden Stücken weggelassen."""
    m = verschweisst(T)
    F = np.asarray(m.faces)
    e = np.concatenate([F[:, [0, 1]], F[:, [1, 2]], F[:, [2, 0]]])
    e = e[e[:, 0] != e[:, 1]]
    da = set(map(tuple, e.tolist()))
    folge = {}
    for a, b in e.tolist():
        if (b, a) not in da:
            folge.setdefault(a, []).append(b)
    aus = []
    while folge:
        zug = [next(iter(folge))]
        while True:
            q = folge.get(zug[-1])
            if not q:
                raise ValueError("Rand der Fläche ist nicht geschlossen")
            n = q.pop()
            if not q:
                del folge[zug[-1]]
            if n == zug[0]:
                break
            zug.append(n)
        P = np.asarray(m.vertices)[zug]
        v, w = P - np.roll(P, 1, 0), np.roll(P, -1, 0) - P
        P = P[np.linalg.norm(np.cross(v, w), axis=1) > 1e-6 * np.linalg.norm(v, axis=1) * np.linalg.norm(w, axis=1)]
        if len(P) > 2:
            aus.append(P)
    return aus


def ecken_rund(K, w, r=4.0):
    """Ausspringende Ecken eines ebenen Abstandsfelds mit Rasterweite w runden. Sonst treffen sich zwei gerundete Kanten der Auflage in einer
    Spitze, die feiner ist als die Freiform. Schmale Stellen, die dabei ganz verschwänden, bekommen einen kleineren Radius."""
    r = min(r, -0.5 * float(K.min()))
    while r > 2 * w:
        d, i = ndimage.distance_transform_edt(K > -r, return_indices=True)
        d = d * w + np.minimum(K[tuple(i)] + r, 0)              # Bruchteil der Zelle, sonst stünde der Rand in Stufen
        auf = np.where(K > -r, d - r, K)
        l, n = ndimage.label((auf > 0) & (K < 0))
        if not n or np.bincount(l.ravel())[1:].max() * w * w < r * r:
            return np.maximum(auf, K)
        r /= 2
    return K


class Anlage:
    """Verhält sich gegenüber dem Rechenkern wie ein Anschluss mit starrem Dorn, nur sitzt der Dorn außen auf der Fläche statt in einem Loch.
    radial() liefert den Abstand zur Fläche, auf R aufgesetzt: Alles, was Umgebungen über Radius und Länge abfragt, passt damit von selbst."""
    flaeche, l, rund, fase, stirn, L = True, 0.0, False, 0.0, None, 0.0
    AUFMASS = 1.5                                                # mm Zugabe zum Planschneiden
    verteilt, aussparen, fenster = False, False, None

    def __init__(self, d, m_, zu_lokal, drehe, m=1.0):
        self.name, self.typ = d["name"], d["typ"]
        self.a = np.asarray(drehe(d["achse"]), float)
        self.a = self.a / np.linalg.norm(self.a)
        try:
            self.T = ausschnitt(m_, zu_lokal(d["mitte"]), self.a, float(d["radius"]) / m if d.get("radius") else None)
        except ValueError as e:
            raise ValueError(f"{self.name}: {e}") from None
        k = np.cross(self.T[:, 1] - self.T[:, 0], self.T[:, 2] - self.T[:, 0])
        A = np.linalg.norm(k, axis=1) / 2
        self.A = float(A.sum())
        self.n = k / np.maximum(2 * A, 1e-30)[:, None]
        self.p = (A[:, None] * self.T.mean(1)).sum(0) / self.A       # Bezugspunkt: Schwerpunkt der Fläche
        self.R = float(np.sqrt(self.A / np.pi))
        self.wand = float(d.get("wand") or 4 * m) / m
        self.kante = 0.0
        self.sitz = float(d["sitz"]) * m if d.get("sitz") else None
        self.verteilt = self.typ == "behalten"                   # bleibt nur stehen: keine starre Schicht davor, die das Teil versteift
        self.dreht = False                                       # eine Fläche hält immer alle Richtungen
        self.s = np.cross(self.a, np.eye(3)[np.abs(self.a).argmin()])
        self.s /= np.linalg.norm(self.s)
        self.t = np.cross(self.a, self.s)
        # Stützpunkte auf den Dreiecken, dicht genug, dass das nächste Dreieck unter den Nachbarn ist
        w = self._w = max(0.4, np.sqrt(self.A) / 100)
        P, N = [], []
        lang = np.linalg.norm(self.T - np.roll(self.T, 1, 1), axis=2).max(1)
        for j, n in enumerate(np.clip(np.ceil(lang / w).astype(int), 1, 200)):
            u, v = np.meshgrid(np.arange(n + 1), np.arange(n + 1), indexing="ij")
            g = u + v <= n
            b = np.c_[u[g], v[g], n - u[g] - v[g]] / n
            P.append(b @ self.T[j])
            N.append(np.full(len(b), j))
        self._P, self._N = np.concatenate(P), np.concatenate(N)
        self._baum = cKDTree(self._P)
        self.umriss, self._karte, self._kreis = [], None, float(d["radius"]) / m if d.get("radius") else None
        if (self.n @ self.a).min() > 0.99999 and np.ptp(self.T.reshape(-1, 3) @ self.a) < 0.01:
            try:                                                 # eben: Die Anlage wird am CAD exakt plan geschnitten
                self.umriss = umrisse(self.T)
            except ValueError:
                pass
        if self.eben or self._kreis:                            # Außenkante der Auflage, siehe teller()
            self.kante = min(1.5, 0.45 * self.wand)
        # Ein Kreis darf überstehen, damit er innen voll trägt. Eine ganze Fläche endet meist an der Kante des Bauraums, dort liegt die Rundung innen
        self.steht = self.kante if self._kreis else 0.0
        self.einzug = 0.8 if self._kreis else self.kante + 0.1

    def abstand(self, X, bis=np.inf):
        """Abstand beliebiger Punkte zur Fläche, ab bis nur noch ungefähr."""
        import trimesh
        X = np.asarray(X, float)
        P = X.reshape(-1, 3)
        d = self._baum.query(P, workers=-1)[0]
        nah = np.nonzero(d < min(bis, 4 * self._w))[0]          # weiter weg liegt der nächste Stützpunkt schon so gut wie das Dreieck
        if len(nah):
            if len(self.T) <= 1000:                             # wenige, oft schmale Dreiecke: alle prüfen
                d[nah] = np.min([np.linalg.norm(trimesh.triangles.closest_point(np.repeat(t[None], len(nah), 0), P[nah]) - P[nah], axis=1) for t in self.T], 0)
            else:
                i = self._N[self._baum.query(P[nah], k=min(24, len(self._P)), workers=-1)[1].reshape(len(nah), -1)]
                q = np.repeat(P[nah], i.shape[1], 0)
                d[nah] = np.linalg.norm(trimesh.triangles.closest_point(self.T[i.ravel()], q) - q, axis=1).reshape(i.shape).min(1)
        return d.reshape(X.shape[:-1])

    @property
    def eben(self):
        return len(self.umriss) > 0

    def innen(self, s, t):
        """Abstand zum Umriss in der Ebene der Anlage mit runden Ecken, innen negativ. Aus einer Karte mit 0,25 mm Raster, bei großen Flächen gröber."""
        if self._karte is None:
            Z = [np.stack(self.koord(P)[:2], 1) for P in self.umriss]
            A, B = np.concatenate(Z), np.concatenate([np.roll(q, -1, 0) for q in Z])
            lo, hi = A.min(0) - 6, A.max(0) + 6
            w = max(0.25, (hi - lo).max() / 700)
            x, y = np.meshgrid(*[np.arange(p, q + w, w) for p, q in zip(lo, hi)], indexing="ij")
            d, drin = np.full(x.shape, 1e9), np.zeros(x.shape, bool)
            for p, q in zip(A, B):
                r = q - p
                u = np.clip(((x - p[0]) * r[0] + (y - p[1]) * r[1]) / (r @ r), 0, 1)
                d = np.minimum(d, (x - p[0] - u * r[0])**2 + (y - p[1] - u * r[1])**2)
                if r[1]:
                    drin ^= ((p[1] > y) != (q[1] > y)) & (x < p[0] + (y - p[1]) * r[0] / r[1])
            self._karte = lo, w, ecken_rund(np.where(drin, -1, 1) * np.sqrt(d), w)
        lo, w, K = self._karte
        s, t = np.asarray(s), np.asarray(t)
        return ndimage.map_coordinates(K, [(s.ravel() - lo[0]) / w, (t.ravel() - lo[1]) / w], order=1, mode="nearest").reshape(s.shape)

    def aufmass(self, G):
        """Feld der Zugabe zum Planschneiden: Die Lage reicht über die Ebene hinaus, die Flanke läuft unter 45 Grad ins Teil. 1e3 = weit weg."""
        out = np.full(G.n, 1e3, np.float32)
        rand = self.AUFMASS + 6 * G.h
        lo = np.clip(np.floor((self.T.min((0, 1)) - rand - G.o) / G.h).astype(int), 0, G.n)
        hi = np.clip(np.ceil((self.T.max((0, 1)) + rand - G.o) / G.h).astype(int) + 1, 0, G.n)
        if (hi > lo).all():
            X = np.stack(np.meshgrid(*[G.o[i] + G.h * np.arange(lo[i], hi[i]) for i in range(3)], indexing="ij"), -1)
            s, t, z = self.koord(X)
            f = np.maximum(np.maximum((self.innen(s, t) + self.einzug + z) / np.sqrt(2), z - self.AUFMASS), -z - 0.6 * self.wand)
            out[tuple(slice(a, b) for a, b in zip(lo, hi))] = np.where(f < 4 * G.h, f, 1e3)
        return out

    def einrasten(self, V):
        """Netzknoten auf der planen Anlage exakt in deren Ebene legen."""
        if self.eben:
            s, t, z = self.koord(V)
            k = np.abs(z) < 0.8
            k[k] = self.innen(s[k], t[k]) < -self.einzug - np.abs(z[k])
            V[k] -= z[k, None] * self.a

    def koerper(self):
        """Prisma über der Anlage als Schneidkörper."""
        from OCP.BRepBuilderAPI import BRepBuilderAPI_MakeFace, BRepBuilderAPI_MakePolygon
        from OCP.BRepPrimAPI import BRepPrimAPI_MakePrism
        from OCP.gp import gp_Dir, gp_Pln, gp_Pnt, gp_Vec
        Z = sorted(self.umriss, key=lambda P: -abs(np.cross(P - P[0], np.roll(P, -1, 0) - P[0]).sum(0) @ self.a))
        f = None
        for P in Z:                                              # erst der äußere Rand, dann die Löcher
            q = BRepBuilderAPI_MakePolygon()
            for v in P - ((P - self.p) @ self.a)[:, None] * self.a:
                q.Add(gp_Pnt(*map(float, v)))
            q.Close()
            if f is None:
                f = BRepBuilderAPI_MakeFace(gp_Pln(gp_Pnt(*map(float, self.p)), gp_Dir(*map(float, self.a))), q.Wire(), True)
            else:
                f.Add(q.Wire())
        return BRepPrimAPI_MakePrism(f.Face(), gp_Vec(*map(float, 6 * self.AUFMASS * self.a))).Shape()

    def koord(self, X):
        q = X - self.p
        return q @ self.s, q @ self.t, q @ self.a

    def radial(self, X):
        d = self.abstand(X, 12.0)
        return self.R + d, np.zeros(d.shape)

    def teller(self, X, dR, d):
        """Auflage mit Dicke dR als Scheibe, die ringsum steht mm übersteht und deren Kanten mit dem Radius kante gerundet sind. d: Abstand zur Fläche.
        Ohne die Rundung liefe die Lage am Rand spitz in die Oberfläche des Bauraums, und die Freiform franst dort aus."""
        r = self.kante
        s, t, z = self.koord(X)
        if self.eben:
            q, tief = self.innen(s, t), -z
        else:
            q = np.hypot(s, t) - self._kreis
            tief = np.sqrt(np.maximum(d * d - np.maximum(q, 0)**2, 0))
        a, b = q - self.steht + r, np.abs(tief - dR / 2) - dR / 2 + r
        return np.hypot(np.maximum(a, 0), np.maximum(b, 0)) + np.minimum(np.maximum(a, b), 0) - r

    def material(self, X):
        return self.prisma(X, self.wand, rund=self.kante)

    def prisma(self, X, dR=0.0, L=None, rund=0.0):
        """Abstandsfeld der Lage mit Dicke dR um die Fläche, mit rund als Scheibe mit runden Kanten. dR = 0 fragt nach dem Loch, eine Fläche hat keins."""
        if not isinstance(X, nd.Gitter):
            if dR and rund and self.kante:
                return self.teller(X, dR, self.abstand(X)).astype(np.float32)
            return (self.abstand(X) - dR).astype(np.float32) if dR else np.full(X.shape[:-1], 1e3, np.float32)
        out = np.full(X.n, 1e3, np.float32)
        if not dR:
            return out
        rand = dR + 12.0
        lo = np.clip(np.floor((self.T.min((0, 1)) - rand - X.o) / X.h).astype(int), 0, X.n)
        hi = np.clip(np.ceil((self.T.max((0, 1)) + rand - X.o) / X.h).astype(int) + 1, 0, X.n)
        if (hi > lo).all():
            f = np.abs(kern.netzabstand(self.T, hi - lo, np.asarray(X.o) + lo * X.h, X.h, rand + 2 * X.h))
            if rund and self.kante:
                P = np.stack(np.meshgrid(*[X.o[i] + X.h * np.arange(lo[i], hi[i]) for i in range(3)], indexing="ij"), -1)
                f = np.where(f < rand, self.teller(P, dR, f), 1e3)
            else:
                f = f - dR
            out[tuple(slice(a, b) for a, b in zip(lo, hi))] = np.where(f < 11.5, f, 1e3)
        return out
