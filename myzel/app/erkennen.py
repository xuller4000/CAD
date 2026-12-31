# Urheber: Tristan Glas, © 2026
"""Bauraum einlesen und seine Bohrungen finden: runde Löcher, Langlöcher, offene Nuten."""
import numpy as np

from ..aufgabe import lade_netz


def zylinder(V, F, hoechstens=80):
    """Zylinderflächen eines Dreiecksnetzes. Zwei Nachbardreiecke mit leichtem Knick legen Achse und Kreis fest; was zusammenpasst,
    ist eine Fläche. Rückgabe: Liste aus mitte, achse, radius, laenge, winkel (Grad), innen (True = Bohrung), von, bis."""
    import trimesh
    m = trimesh.Trimesh(V, F, process=False)
    adj, kante = m.face_adjacency, m.face_adjacency_edges
    n1, n2 = m.face_normals[adj[:, 0]], m.face_normals[adj[:, 1]]
    w = np.degrees(m.face_adjacency_angles)
    g = (w > 0.8) & (w < 46)
    adj, kante, w = adj[g], kante[g], w[g]
    a = V[kante[:, 1]] - V[kante[:, 0]]
    lang = np.linalg.norm(a, axis=1)
    a /= np.maximum(lang, 1e-12)[:, None]
    # Drei aufeinanderfolgende Mantellinien schneiden die Normalebene in drei Punkten eines Kreises
    dritt = lambda t, k: F[t][~(F[t][:, :, None] == k[:, None, :]).any(2)]  # noqa: E731
    ok = np.array([len(set(F[t]) - set(k)) == 1 for t, k in zip(adj[:, 0], kante)]) if len(adj) else np.zeros(0, bool)
    if not ok.any():
        return []
    q0, q1 = V[dritt(adj[:, 0], kante)], V[dritt(adj[:, 1], kante)]
    p = V[kante[:, 0]]
    eben = lambda x: x - (x * a).sum(1)[:, None] * a  # noqa: E731
    P, A, B = eben(p), eben(q0), eben(q1)
    u, v = A - P, B - P
    c = np.cross(u, v)
    c2 = (c * c).sum(1)
    gut = c2 > 1e-10
    M = np.zeros_like(P)
    M[gut] = P[gut] + (np.cross(c[gut], u[gut]) * (v[gut]**2).sum(1)[:, None] + np.cross(v[gut], c[gut]) * (u[gut]**2).sum(1)[:, None]) / (2 * c2[gut])[:, None]
    R = np.linalg.norm(P - M, axis=1)
    gut &= (R > 0.4) & (R < 1e3)
    offen, aus = gut.copy(), []
    folge = np.argsort(-lang)
    for i in folge:
        if not offen[i]:
            continue
        par = np.abs(a @ a[i])
        d = M - M[i]
        d -= np.outer(d @ a[i], a[i])
        s = offen & (par > 1 - 4e-5) & (np.abs(R - R[i]) < 0.02 * R[i] + 0.01) & (np.linalg.norm(d, axis=1) < 0.02 * R[i] + 0.02)
        offen[i] = False
        if s.sum() < 4:
            continue
        offen &= ~s
        achse, mitte, r = a[i], np.median(M[s], 0), float(np.median(R[s]))
        fl = np.unique(adj[s])
        rad = m.triangles_center[fl] - mitte
        rad -= np.outer(rad @ achse, achse)
        aussen = (m.face_normals[fl] * rad).sum(1)
        e1 = np.cross(achse, [0.3, 0.5, 0.81])
        e1 /= np.linalg.norm(e1)
        e2 = np.cross(achse, e1)
        # Längs der Achse können mehrere Bohrungen hintereinander sitzen (Gabel): an Lücken trennen
        z = V[F[fl]] @ achse
        lo, hi = z.min(1), z.max(1)
        o = np.argsort(lo)
        grenze, teile = -np.inf, []
        for j in o:
            if lo[j] > grenze + 1e-3:
                teile.append([])
            teile[-1].append(j)
            grenze = max(grenze, hi[j])
        for t in teile:
            t = np.array(t)
            k = V[np.unique(F[fl[t]])] - mitte
            k = k[np.abs(np.hypot(k @ e1, k @ e2) - r) < 0.03 * r + 0.02]
            if len(k) < 4:
                continue
            phi = np.sort(np.unique(np.round(np.arctan2(k @ e2, k @ e1), 4)))
            luecke = np.diff(np.r_[phi, phi[0] + 2 * np.pi])
            bogen = 360.0 if luecke.max() < np.radians(50) else 360 - np.degrees(luecke.max())
            if bogen < 60:
                continue
            j = int(luecke.argmax())
            mitte_w = phi[j] + luecke[j] / 2 + np.pi
            zl, zh = lo[t].min(), hi[t].max()
            if zh - zl < 0.5:
                continue
            aus.append(dict(mitte=mitte + achse * ((zl + zh) / 2 - mitte @ achse), achse=achse, radius=r, laenge=float(zh - zl), winkel=float(bogen),
                            innen=bool(np.median(aussen[t]) < 0), richtung=np.cos(mitte_w) * e1 + np.sin(mitte_w) * e2))
        if len(aus) >= hoechstens:
            break
    return aus


def _schoen(v, n=4):
    v = np.round(np.asarray(v, float), n) + 0.0
    return v.tolist()


def bohrungen(V, F):
    """Anschlussvorschläge für die Oberfläche. Halbe Zylinder, die sich gegenüberstehen, werden zum Langloch."""
    z = [q for q in zylinder(V, F) if q["innen"]]
    aus, weg = [], set()
    for i, a in enumerate(z):
        if i in weg:
            continue
        x = a["achse"] * np.sign(a["achse"][np.abs(a["achse"]).argmax()])
        d = dict(mitte=_schoen(a["mitte"]), achse=_schoen(x, 6), radius=round(a["radius"], 3), laenge=round(a["laenge"], 3))
        if a["winkel"] < 330:
            partner = None
            for j in range(i + 1, len(z)):
                b = z[j]
                v = b["mitte"] - a["mitte"]
                if (j not in weg and b["winkel"] < 330 and abs(b["radius"] / a["radius"] - 1) < 0.01 and abs(a["achse"] @ b["achse"]) > 0.9999
                        and abs(v @ x) < 0.1 + 0.05 * a["laenge"] and np.linalg.norm(v) < 12 * a["radius"] and a["richtung"] @ v < 0 < b["richtung"] @ v
                        and np.linalg.norm(v - (v @ a["richtung"]) * a["richtung"]) < 0.05 * a["radius"] + 0.05):
                    partner = j
                    break
            if partner is not None:
                weg.add(partner)
                b = z[partner]
                v = b["mitte"] - a["mitte"]
                d.update(form="langloch", mitte=_schoen((a["mitte"] + b["mitte"]) / 2), halblaenge=round(float(np.linalg.norm(v)) / 2, 3),
                         richtung=_schoen(v / np.linalg.norm(v), 6))
            else:
                d.update(form="nut", winkel=round(a["winkel"]))
        else:
            d["form"] = "bohrung"
        aus.append(d)
    aus.sort(key=lambda d: (d["form"] == "nut", -d["radius"], -d["laenge"]))
    return aus


def lies(pfad):
    """(Punkte, Dreiecke, Bohrungen) einer STEP- oder STL-Datei."""
    import trimesh
    T = np.asarray(lade_netz(pfad), float)
    m = trimesh.Trimesh(*trimesh.triangles.to_kwargs(T).values(), process=False)
    m.merge_vertices(digits_vertex=4)
    m.update_faces(m.nondegenerate_faces())
    m.remove_unreferenced_vertices()
    V, F = np.asarray(m.vertices, float), np.asarray(m.faces, np.int64)
    return V, F, bohrungen(V, F)
