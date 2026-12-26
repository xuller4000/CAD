# Urheber: Tristan Glas, © 2026
"""Örtliche Spannungsspitzen senken: Formgradient statt Faustregel.

"Heiß heißt wachsen" versagt, wo die Spitze am Rand des Bauraums sitzt oder die Umgebung zu steif ist. Hier liefert ein
adjungiertes System für jeden Punkt der Oberfläche, ob Material dort die Spitze senkt oder erhöht. CalculiX eicht dabei die
Spannung des schnellen Lösers."""
import time
from pathlib import Path

import numpy as np
import scipy.sparse as sp
import scipy.sparse.csgraph
from scipy import ndimage
from scipy.spatial import cKDTree

from . import haut, kern, nachweis
from .aufgabe import kehl_max, kehl_min, weich_max
from .kerben import riefen_weg
from .lauf import lagermantel, umfuellen
from .optimum import MI
from .wachstum import Statik
from .kern import nd


def _fern(auf, X, abstand=3.0):
    ok = np.ones(X.shape[:-1], bool)
    for a in auf.anschluesse:
        r, z = a.radial(X)
        ok &= ~((r < a.R + abstand) & (np.abs(z) < a.L / 2 + abstand))
    return ok


def richtung(st, rho, eich, zone, ziel, p):
    """(größte geeichte Spannung/ziel, Ableitung der P-Norm nach der Steifigkeit je Zelle)."""
    E = st.auf.werkstoff["E"]
    S = [st.L.spannung(u) * E for u in st.ub]
    vm = [np.maximum(kern.mises(s), 1e-6) for s in S]
    q = [np.where(zone & (rho > 0.6), v * eich / ziel, 0) for v in vm]
    pn = sum((x.astype(np.float64)**p).sum() for x in q)**(1 / p)
    adj, dJ = getattr(st, "adj", None) or [None] * len(S), 0
    for i, u in enumerate(st.ub):
        if q[i].max() < 0.5 * max(x.max() for x in q):              # trägt zur P-Norm nichts bei
            continue
        g = ((q[i] / pn)**(p - 1) * eich / ziel / vm[i]).astype(np.float32)[..., None] * (S[i] @ MI) * E
        adj[i] = st.L.loese(st.L.spannung_t(g), adj[i], 5e-3, 200)
        dJ = dJ - E * st.L.energie(u, adj[i]) * st.maske
    st.adj = adj
    return np.max(q, 0), dJ


def mulden_strecken(bau, fest, o, h, P, vm, erledigt, sigma=8.0, melde=print):
    """Sitzt eine Spitze in einer Mulde an der Bauraumgrenze, kann die Mulde nicht gefüllt werden. Dann werden die Buckel
    daneben flacher: Als Grenze gilt dort die geglättete Bauraumfläche, durch die Muldengründe gelegt. Jede Stelle nur einmal."""
    def lies(f, X):
        return nd.lies(f, np.atleast_2d(X), o, h)
    if not len(P):
        return bau
    k = (lies(bau, P) > -1.5) & (lies(fest, P) > 6)
    P, vm = P[k], vm[k]
    if len(erledigt) and len(P):
        k = cKDTree(np.array(erledigt)).query(P)[0] > 25
        P, vm = P[k], vm[k]
    if not len(P):
        return bau
    lab = sp.csgraph.connected_components(cKDTree(P).sparse_distance_matrix(cKDTree(P), 40.0) + sp.eye(len(P)), False)[1]
    for j in np.unique(lab):
        Q = P[lab == j]
        erledigt.extend(Q.tolist())
        u = np.clip(np.floor((Q.min(0) - 60 - o) / h).astype(int), 0, None)
        v = np.minimum(np.ceil((Q.max(0) + 60 - o) / h).astype(int) + 1, bau.shape)
        sl = tuple(slice(a, b) for a, b in zip(u, v))
        gl = nd.gaussian_filter(np.clip(bau[sl], -25, 25), sigma / h, truncate=3)
        grund = ndimage.map_coordinates(gl, ((Q - o) / h - u).T, order=1)
        X = np.stack(np.meshgrid(*[o[a] + h * np.arange(u[a], v[a]) for a in range(3)], indexing="ij"), -1)
        a = cKDTree(Q).query(X.reshape(-1, 3), workers=-1)[0].reshape(X.shape[:3])
        keil = gl - grund.max() - np.clip(a - 22, 0, None)**2 / 40
        keil = np.where(fest[sl] > 4, keil, -50)
        tief = float(np.clip(keil - np.maximum(bau[sl], -50), 0, None)[np.abs(bau[sl]) < 1].max())
        bau = bau.copy()
        bau[sl] = np.maximum(bau[sl], keil)
        melde(f"  Mulde um {np.round(Q.mean(0)).astype(int).tolist()} ({vm[lab == j].max():.0f} MPa): Buckel daneben bis {tief:.1f} mm flacher")
    return bau


def spitzen_senken(auf, g, loch, bau, o, h, grenze=350.0, runden=8, schritte=6, h_netz=4.0, breite=4.0, kante=1.8, rmin=2.7,
                   ordner="ccx", melde=print, merken=None, p99=267.0, p=14.0, bogen=14.0, tempo=0.6, breit_q=0.995, mulden=True, sparen=0.0):
    """auf: Aufgabe auf dem Rechengitter des schnellen Lösers; g: feines Feld ohne Bohrungen. Rückgabe: Feld,
    Bauraumfeld (an Innenecken und Mulden zurückgenommen), Verlauf.
    tempo: größter Zuwachs je Schritt in mm; breit_q: je kleiner, desto mehr Fläche wächst mit vollem Tempo; mulden: Mulden an der
    Bauraumgrenze strecken; sparen > 0: weiterrechnen und kaltes Material abtragen, es gewinnt der leichteste Stand unter der Grenze."""
    n, flaechig = g.shape, 0.94 * p99
    X = nd.Gitter(o, h, n)
    fest = weich_max(auf.formfelder(X)[0], bau, 1.0).astype(np.float32)
    voll_loch = np.full(n, 1e3, np.float32)
    for a in auf.anschluesse:
        voll_loch = np.minimum(voll_loch, a.prisma(X, 0, L=a.L + 20))
    kruemmung, frei_gestellt, erledigt = None, set(), []
    mantel = lagermantel(auf, bau, o, h)
    st = Statik(auf)
    st.nur_nachweis()
    H, O = auf.h, auf.g0 + auf.h / 2
    XG = auf.punkte(True)
    zone = _fern(auf, XG) & auf.innen
    ziel, best, verl = 0.92 * grenze, None, []

    def lies(f, P, o=o, h=h):
        return nd.lies(f, P, o, h)
    # Feste Ausgangsfläche, aufaddierte Dicke D: So summiert sich der Verlust aus dem Glätten nicht über die Runden
    V0, F = haut._netz(g, o, h, kante)
    N0 = haut._normalen(V0, F)
    L, fl = haut._matrizen(V0, F, kante)
    weich = haut._loese(sp.diags(fl) + breite**2 * L)
    r0 = haut._radius(g, o, h, V0, N0)
    frei = np.clip((lies(fest, V0) - 0.3) / 1.5, 0, 1)
    D, schutz = np.zeros(len(V0)), np.zeros(len(V0), bool)
    for r in range(runden + 1):
        t0 = time.time()
        if merken:
            merken(r, g, bau)
        e, K, E, vm, rk = nachweis.rechne_sicher(Path(ordner), f"spitze{r}", (np.maximum(g, -voll_loch), o, h), h_netz, auf, auf.nachweise, lambda *_: None)
        verl.append(e)
        melde(f"Spitzen {r}/{runden}  {e['masse']:.3f} kg  u {e['u']:.2f} mm  P99 {e['p99']:.0f}  P99,9 {e['p999']:.0f}  "
              f"max {e['max']:.0f} MPa bei {np.round(e['ort']).astype(int).tolist()}  {time.time() - t0:.0f} s")
        zuviel = max(e["max"] / (0.985 * grenze), e["p99"] / p99)
        guete = (0, e["masse"]) if zuviel <= 1 else (1, zuviel)      # leichtester Stand, der hält, sonst der mit der kleinsten Spitze
        if best is None or guete < best[0]:
            best = guete, g.copy(), bau
        if r == runden or (not sparen and e["max"] < 0.97 * grenze and e["p99"] < 0.99 * p99):
            break
        t0 = time.time()
        heiss = K[_fern(auf, K) & (vm > ziel)]
        # Scharfe Innenecke des Bauraums über einer Schraubenauflage: Hineinfüllen geht nicht. Die Auflage bleibt stehen,
        # die Schräge dahinter weicht auf einen Bogen zurück, der tangential aus der Auflage kommt.
        if kruemmung is None:
            kruemmung = ndimage.gaussian_laplace(bau, 1.5 / h) / h**2
            bau0 = bau
        ecke = heiss[(lies(bau0, heiss) > -1.5) & (lies(kruemmung, heiss) < -0.13)]
        for a in auf.anschluesse:
            if a.R >= 15 or not len(ecke):
                continue
            rho, z = a.radial(ecke)
            for v in (-1, 1):
                k = (rho < a.wand + 15) & (np.abs(v * z - a.L / 2) < 3)
                if k.sum() < 5 or (a.name, v) in frei_gestellt:
                    continue
                frei_gestellt.add((a.name, v))
                XX = np.stack(np.meshgrid(*[o[q] + h * np.arange(n[q], dtype=np.float32) for q in range(3)], indexing="ij"), -1)
                R_, Z_ = a.radial(XX)
                x = R_ - np.quantile(rho[k], 0.1)                # Abstand hinter der Ecke; 45 Grad ab x = 0.71 R
                xk = bogen * np.sqrt(0.5)
                hub = np.where(x < xk, bogen - np.sqrt(bogen**2 - np.clip(x, 0, xk)**2), bogen * (1 - np.sqrt(0.5)) + x - xk)
                keil = np.where((x > -3) & (x < 2.5 * bogen), (v * Z_ - a.L / 2 - hub) * 0.8, -1e3)
                bau = np.maximum(bau, keil).astype(np.float32)
                melde(f"  Innenecke an {a.name}: Schräge auf Bogen R{bogen:g} zurückgenommen")
        k = k_alle = rk[_fern(auf, K[rk])]
        k = k[vm[k] > (np.inf if not mulden else max(0.95 * grenze, 1.08 * e["p999"]))]        # nur Ausreißer, nicht breit belastete Flächen
        bau = mulden_strecken(bau, fest, o, h, K[k], vm[k], erledigt, melde=melde)
        V1 = V0 + D[:, None] * N0
        baum = cKDTree(K)
        d, i = cKDTree(K[rk]).query(V1, k=6, workers=-1)
        oben = np.maximum(weich.solve(fl * np.maximum(vm[rk][i].mean(1), 1.0)**6), 1.0)**(1 / 6) / flaechig
        schutz |= oben > 1                                           # wo es einmal heiß war, wird nicht abgetragen
        breit = 0.25 * np.clip(4 * (oben - 1), 0, 1)                 # flächig hohe Spannung hebt P99
        # Bedarf je Strang: Klebt die heiße Seite am Bauraum, müssen die freien Seiten im Umkreis die Dicke liefern
        gitter = np.round((K[k_alle] - O) / H).astype(int).T
        summe, zahl = np.zeros(auf.n), np.zeros(auf.n)
        np.add.at(summe, tuple(gitter), np.maximum(vm[k_alle], 1.0)**8)
        np.add.at(zahl, tuple(gitter), 1.0)
        summe, zahl = (nd.gaussian_filter(q, 7.0 / H) for q in (summe, zahl))
        raum = lies((summe / np.maximum(zahl, 1e-9))**0.125, V1, O, H) / flaechig
        strang = 2.0 / schritte * np.clip(4 * (raum - 1), 0, 1)
        weit_weg = e["max"] > 1.1 * grenze or e["p99"] > 1.05 * p99
        mager = 0.0 if weit_weg else np.clip(r0 * (oben / 0.8 - 1) / 2.5, -max(sparen, 0.02) * r0, 0) / schritte * ~schutz      # kühle Flächen geben Material ab
        bau_grob = umfuellen(bau, (o, h), (O, auf.n, H))
        nah = np.clip(1.5 - cKDTree(heiss).query(V1)[0] / 25, 0, 1)      # abtragen nur im Umkreis der Spitzen
        eich, spur, gut = None, [], None
        schub = tempo * np.clip((e["max"] / grenze - 0.94) / 0.08, 0.05, 1) if sparen else tempo      # nur so viel Zuwachs wie nötig
        for s in range(schritte + 1):
            V = V0 + D[:, None] * N0
            f = np.maximum(kern.netzabstand(V[F], auf.n, O, H, 6 * H), bau_grob)
            f = np.minimum(f, auf.f_fest_glatt)
            rho = np.clip(0.5 - np.maximum(f, -auf.f_loch) / H, 0, 1) * auf.innen
            st.rechne(rho, 1.0, tol=3e-3)
            if eich is None:
                m = rho > 0.6
                eigen = st.mises()
                d, i = baum.query(XG[m], k=4, workers=-1)
                # Jede Zelle startet genau bei ihrem CalculiX-Wert; neue Zellen erben die Eichung der nächsten alten
                eich = np.ones(auf.n, np.float32)
                eich[m] = np.clip(vm[i].max(1) / np.maximum(eigen[m], 5), 0.05, 2.5)
                j = ndimage.distance_transform_edt(~m, return_distances=False, return_indices=True)
                eich = eich[tuple(j)]
            q, dJ = richtung(st, rho, eich, zone, ziel, p)
            spur.append(q.max() * ziel)
            if s and (gut is None or spur[-1] < gut[0]):         # ein einzelner Schritt kann im groben Gitter ausreißen
                gut = spur[-1], D.copy()
            w = nd.gaussian_filter((rho > 0.5).astype(np.float32), 0.8)
            dJ = nd.gaussian_filter(np.where(rho > 0.5, dJ, 0), 0.8) / np.maximum(w, 0.05)
            nutzen = -lies(dJ, V - 0.8 * H * N0, O, H)           # > 0: Material hier senkt die Spitze
            nutzen = weich.solve(fl * nutzen) * frei
            nutzen /= np.quantile(np.abs(nutzen), breit_q)
            v = np.where(nutzen > 0, schub, 0.25 * nah) * np.sign(nutzen) * np.clip((np.abs(nutzen) - 0.12) / 0.88, 0, 1)
            v = np.where(nutzen < 0.12, v + mager * frei, v)
            v = np.maximum(v, breit * frei)
            v = np.where(nutzen > -0.02, np.maximum(v, strang * frei), v)
            v = np.where(lies(bau, V) > -0.3, np.minimum(v, 0), v)
            unten = -(0.15 + 3 * sparen) * r0
            unten = np.maximum(unten, np.minimum(rmin - r0, 0)) * (frei > 0.5)
            D = np.maximum(D + weich.solve(fl * v), unten)
        D = gut[1]
        melde("  schneller Löser: Spitze " + " > ".join(f"{x:.0f}" for x in spur) + f" MPa, {time.time() - t0:.0f} s")
        neu = kern.abstand(kern.netzabstand((V0 + D[:, None] * N0)[F], n, o, h, 8 * h), h)
        neu = haut.mindestdicke(neu, h)
        neu = kehl_max(kehl_min(neu, fest, 5.0, h), bau, 3.0, h)
        g = riefen_weg(kern.abstand(np.asarray(neu, np.float32), h), fest, mantel, bau, o, h)
    return *best[1:], verl
