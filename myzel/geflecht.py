# Urheber: Tristan Glas, © 2026
"""Das Myzel als Geometrie: Stränge mit veränderlichem Radius statt Voxel.

1. Hyphen wachsen von allen Anschlüssen aus entlang der Hauptspannungslinien des vollen Bauraums
   (Michell-Linien), verzweigen sich und verschmelzen, wenn sie aufeinandertreffen.
2. Das Netz passt sich an: Radius nach Beanspruchung, Lage nach der Verteilung der Energie im Strang,
   unterforderte Stränge sterben ab.
Die Form ist ein Abstandsfeld und damit unabhängig vom Rechengitter.
"""
import time

import numpy as np
from scipy import ndimage
from scipy.spatial import cKDTree

from . import kern
from .kern import nd
from .aufgabe import weich_max, weich_min
from .umlage import sperrraum
from .wachstum import Statik


def probe(f, X, auf, zellen=True):
    c = (np.asarray(X) - auf.g0) / auf.h - (0.5 if zellen else 0)
    return ndimage.map_coordinates(f, c.T, order=1, mode="nearest")


class Netz:
    def __init__(self, P, seg, R, geburt):
        self.P, self.seg, self.R, self.geburt = P, seg, R, geburt

    def kopie(self):
        return Netz(self.P.copy(), self.seg.copy(), self.R.copy(), self.geburt.copy())

    def aufraeumen(self, segok):
        self.seg = self.seg[segok]
        b = np.zeros(len(self.P), bool)
        b[self.seg.ravel()] = True
        neu = np.cumsum(b) - 1
        self.seg = neu[self.seg]
        self.P, self.R, self.geburt = self.P[b], self.R[b], self.geburt[b]
        return b

    def vernetzen(self, lmin=1.6, lmax=4.5, fest=None):
        """Sehr nahe Knoten verschmelzen (Anastomose), lange Segmente teilen, Doppelte entfernen."""
        N = len(self.P)
        tr = cKDTree(self.P)
        paare = tr.query_pairs(0.8 * self.R.max(), output_type="ndarray")
        d = np.linalg.norm(self.P[paare[:, 0]] - self.P[paare[:, 1]], axis=1)
        ziel = np.maximum(0.55 * np.minimum(self.R[paare[:, 0]], self.R[paare[:, 1]]), lmin)
        k = d < ziel
        paare = paare[k][np.argsort(d[k])]
        wurzel = np.arange(N)
        frei = np.ones(N, bool)
        nachbar = set(map(tuple, np.sort(self.seg, 1)))
        for a, b in paare:                      # jeder Knoten höchstens eine Fusion je Aufruf
            if frei[a] and frei[b]:
                frei[a] = frei[b] = False
                wurzel[b] = a
                ra, rb = self.R[a], self.R[b]
                self.P[a] = (self.P[a] * ra**2 + self.P[b] * rb**2) / (ra**2 + rb**2)
                self.R[a] = max(ra, rb) if (min(a, b), max(a, b)) in nachbar else min(1.25 * max(ra, rb), np.hypot(ra, rb))
                self.geburt[a] = min(self.geburt[a], self.geburt[b])
        s = np.sort(wurzel[self.seg], 1)
        self.seg = np.unique(s[s[:, 0] != s[:, 1]], axis=0)
        L = np.linalg.norm(self.P[self.seg[:, 0]] - self.P[self.seg[:, 1]], axis=1)
        z = np.nonzero(L > lmax)[0]
        a, b = self.seg[z].T
        neu = len(self.P) + np.arange(len(z))
        self.P = np.r_[self.P, (self.P[a] + self.P[b]) / 2]
        self.R = np.r_[self.R, (self.R[a] + self.R[b]) / 2]
        self.geburt = np.r_[self.geburt, np.maximum(self.geburt[a], self.geburt[b])]
        self.seg[z, 1] = neu
        self.seg = np.r_[self.seg, np.c_[neu, b]]
        self.aufraeumen(np.ones(len(self.seg), bool))

    def glaetten(self, auf, schritte=12):
        """Stränge zu weichen Bögen entspannen; Wurzeln in den Anschlüssen bleiben, Bauraum wird eingehalten."""
        gb = np.stack(np.gradient(nd.gaussian_filter(auf.f_bau, 1), auf.h), -1)
        for _ in range(schritte):
            fst = probe(auf.f_fest, self.P, auf) < 0
            g = self.grad()
            k = np.where(g == 2, 0.5, np.where(g > 2, 0.3, 0.0))
            k[fst] = 0
            self.P = self.P + k[:, None] * (self.mittel(self.P) - self.P)
            ueber = np.clip(probe(auf.f_bau, self.P, auf) + self.R, 0, 2) * ~fst
            c = tuple(np.clip(((self.P - auf.g0) / auf.h).astype(int), 0, np.array(auf.n) - 1).T)
            self.P -= ueber[:, None] * gb[c]
            if _ % 4 == 3:
                self.vernetzen()

    def straenge(self):
        """Nummer des Strangs (Kette zwischen zwei Verzweigungen) je Segment."""
        g = self.grad()
        gr = np.repeat(np.arange(len(self.seg)), 2)
        k = self.seg.ravel()
        o = np.argsort(k, kind="stable")
        k, gr = k[o], gr[o]
        i = np.nonzero((k[:-1] == k[1:]) & (g[k[:-1]] == 2))[0]
        from scipy.sparse import coo_matrix
        from scipy.sparse.csgraph import connected_components
        n = len(self.seg)
        return connected_components(coo_matrix((np.ones(len(i)), (gr[i], gr[i + 1])), shape=(n, n)), False)[1]

    def grad(self):
        return np.bincount(self.seg.ravel(), minlength=len(self.P))

    def mittel(self, w):
        """Mittel der Nachbarknoten entlang der Stränge."""
        s = np.zeros((len(self.P),) + w.shape[1:])
        np.add.at(s, self.seg[:, 0], w[self.seg[:, 1]])
        np.add.at(s, self.seg[:, 1], w[self.seg[:, 0]])
        g = np.maximum(self.grad(), 1)
        return s / g.reshape((-1,) + (1,) * (w.ndim - 1))


def keimen(auf, statik, n_keime=130, abstand=9.0, ds=3.0, saat=0, r0=3.0, rmax=400, zweig=0.045, dichte=None, sporen=1.6):
    rng = np.random.default_rng(saat)
    S = statik.L.spannung(statik.u(statik.haupt[0])).astype(np.float64)
    vm = kern.mises(S)
    innen = auf.innen
    T = np.stack([nd.gaussian_filter(S[..., q], 1.0) / np.maximum(nd.gaussian_filter(innen * 1.0, 1.0), .05) for q in range(6)], -1)
    T = T[..., [0, 3, 5, 3, 1, 4, 5, 4, 2]].reshape(auf.n + (3, 3))
    if dichte is not None:      # Nährboden: Stränge wachsen dort, wo die optimale Verteilung Material hat
        dg = nd.gaussian_filter(dichte, 1.2)
        gd = np.stack(np.gradient(nd.gaussian_filter(dichte, 2.0), auf.h), -1)
        gd /= np.maximum(np.linalg.norm(gd, axis=-1, keepdims=True), 0.02)
        vm = vm * dg
        ref = np.quantile(vm[innen & (dichte > 0.3)], 0.5)
    else:
        dg = None
        ref = np.quantile(vm[innen], 0.5)
    gb = np.stack(np.gradient(auf.f_bau, auf.h), -1)
    df = kern.abstand(auf.f_fest, auf.h)
    gf = np.stack(np.gradient(nd.gaussian_filter(df, 1), auf.h), -1)
    zelle = lambda X: tuple(np.clip(((X - auf.g0) / auf.h).astype(int), 0, np.array(auf.n) - 1).T)
    # Keime gleichmäßig (Farthest Point) auf den Rändern der Anschlüsse, dort wo Bauraum anschließt
    rand = np.argwhere((np.abs(df) < 0.8 * auf.h) & innen & (auf.f_bau < -r0) & (vm > 0.15 * ref))
    K = auf.g0 + (rand + 0.5) * auf.h
    w = np.sqrt(np.clip(vm[tuple(rand.T)] / ref, 0.2, 4))
    if dichte is not None:
        saum = (np.abs(df) < 0.8 * auf.h) & innen
        for frei in ((auf.f_bau < -r0) & (dg > 0.03), auf.f_bau < -0.5 * r0, innen):    # enger Bauraum: weniger wählerisch
            rand = np.argwhere(saum & frei)
            if len(rand):
                break
        K, w = auf.g0 + (rand + 0.5) * auf.h, np.ones(len(rand))
    i = int(np.argmax(w))
    d = np.linalg.norm(K - K[i], axis=1)
    wahl = [i]
    while len(wahl) < min(n_keime, len(K)):
        i = int(np.argmax(d * w))
        if d[i] < 0.6 * abstand:
            break
        wahl.append(i)
        d = np.minimum(d, np.linalg.norm(K - K[i], axis=1))
    X = K[wahl]
    P = [x - 3 * gf[zelle(x[None])][0] for x in X] + list(X)       # Wurzel sitzt im Anschluss
    m = len(X)
    seg = [(i, m + i) for i in range(m)]
    geb = [0] * (2 * m)
    faden = list(range(m)) * 2
    R = gf[zelle(X)].copy()
    kopf, fid, art = np.arange(m) + m, np.arange(m), np.zeros(m, int)
    alter = np.zeros(m, int)
    nf = m
    if dichte is not None:      # Sporen im Nährboden, jede wächst in vier Richtungen
        kand = np.argwhere((dg > 0.3) & innen & ~auf.fest & (auf.f_bau < -r0))
        kand = auf.g0 + (kand[rng.permutation(len(kand))] + 0.5) * auf.h
        d = cKDTree(X).query(kand)[0]
        neu = []
        while (d > sporen * abstand).any():
            i = int(np.argmax(d > sporen * abstand))
            neu.append(kand[i])
            d = np.minimum(d, np.linalg.norm(kand - kand[i], axis=1))
        neu = np.array(neu).reshape(-1, 3)
        w_, V_ = np.linalg.eigh(T[zelle(neu)])
        o_ = np.argsort(-np.abs(w_), 1)
        for q, x in enumerate(neu):
            P.append(x)
            geb.append(0)
            faden.append(nf)
            for a_ in (0, 1):
                for vz in (-1, 1):
                    X = np.r_[X, x[None]]
                    R = np.r_[R, vz * V_[q, :, o_[q, a_]][None]]
                    kopf, fid = np.r_[kopf, len(P) - 1], np.r_[fid, nf]
                    art, alter = np.r_[art, a_], np.r_[alter, 0]
            nf += 1
    for t in range(1, rmax):
        if len(X) == 0:
            break
        c = zelle(X)
        w, V = np.linalg.eigh(T[c])
        o = np.argsort(-np.abs(w), 1)
        D = V[np.arange(len(X)), :, o[np.arange(len(X)), art]]
        D *= np.where((D * R).sum(1) < 0, -1, 1)[:, None]
        R = 0.75 * R + 0.55 * D + 0.10 * rng.standard_normal(R.shape)
        fb = probe(auf.f_bau, X, auf)
        nah = np.clip((fb + r0 + 3) / 3, 0, 1)[:, None]          # am Bauraumrand entlanggleiten
        g = gb[c]
        aus = (R * g).sum(1)[:, None]
        R = R - nah * np.maximum(aus, 0) * g - 0.4 * np.clip((fb + r0)[:, None], 0, 1) * g
        if dg is not None:
            R = R + 0.35 * gd[c] * np.clip(1 - dg[c], 0, 1)[:, None]
        R /= np.linalg.norm(R, axis=1)[:, None]
        Y = X + ds * R
        A = np.array(P)
        Fd = np.array(faden)
        tr = cKDTree(A)
        ende = np.zeros(len(X), bool)
        for q in range(len(X)):
            if alter[q] < 3:
                continue
            nb = [j for j in tr.query_ball_point(Y[q], abstand * 0.62) if Fd[j] != fid[q]]
            if nb:     # Anastomose: mit dem vorderen Nachbarn verschmelzen
                j = nb[int(np.argmin([np.linalg.norm(A[j] - Y[q]) - 0.5 * (A[j] - X[q]) @ R[q] for j in nb]))]
                seg.append((kopf[q], j))
                ende[q] = True
        fest = probe(auf.f_fest, Y, auf) < -1.0
        tot = (probe(auf.f_bau, Y, auf) > 0) | (probe(auf.f_loch, Y, auf) < 0.5)
        if dg is not None:
            tot |= (probe(dg, Y, auf) < 0.06) & (alter > 8)
        ende |= tot
        for q in np.nonzero(~ende)[0]:
            P.append(Y[q])
            geb.append(t)
            faden.append(fid[q])
            seg.append((kopf[q], len(P) - 1))
            kopf[q] = len(P) - 1
        ende |= fest & (alter > 6)
        l = ~ende
        X, R, kopf, fid, art, alter = Y[l], R[l], kopf[l], fid[l], art[l], alter[l] + 1
        if len(X):
            z = (rng.random(len(X)) < zweig * np.clip(vm[zelle(X)] / ref, 0.3, 2.5)) & (alter > 2)
            if z.any():
                k = int(z.sum())
                c = zelle(X[z])
                w, V = np.linalg.eigh(T[c])
                o = np.argsort(-np.abs(w), 1)
                a2 = np.where(art[z] == 0, 1, 0)
                D = V[np.arange(k), :, o[np.arange(k), a2]] * rng.choice([-1, 1], k)[:, None]
                X, R = np.r_[X, X[z]], np.r_[R, 0.5 * R[z] + D]
                R /= np.linalg.norm(R, axis=1)[:, None]
                kopf, fid = np.r_[kopf, kopf[z]], np.r_[fid, np.arange(nf, nf + k)]
                art, alter = np.r_[art, a2], np.r_[alter, np.zeros(k, int)]
                nf += k
    netz = Netz(np.array(P), np.array(seg), np.full(len(P), r0), np.array(geb))
    if dichte is not None:
        leitwege(auf, netz, dg, r0)
    return netz


def _wurzeln(auf, netz):
    """Je Anschluss die Knoten, die in seinem Pflichtmaterial sitzen."""
    return {a.name: np.nonzero(a.prisma(netz.P, a.wand, rund=a.kante if a.flaeche else 0.0) < 0.5)[0] for a in auf.anschluesse if a.wand > 0}


def verbunden(auf, netz, W=None):
    """True, wenn alle Lager und Lastanschlüsse über Stränge zusammenhängen (Lastgruppe zählt als ein Körper)."""
    from scipy.sparse import coo_matrix
    from scipy.sparse.csgraph import connected_components
    W, N = W or _wurzeln(auf, netz), len(netz.P)
    lager = [a.name for a in auf.anschluesse if a.typ == "lager"]
    last = [a.name for a in auf.anschluesse if a.typ == "last"]
    E = [netz.seg]
    for k in lager:
        E.append(np.c_[np.full(len(W[k]), N + lager.index(k)), W[k]])
    for k in last:
        E.append(np.c_[np.full(len(W[k]), N + len(lager)), W[k]])
    E, M = np.concatenate(E), N + len(lager) + 1
    l = connected_components(coo_matrix((np.ones(len(E)), E.T), shape=(M, M)), False)[1]
    return len(set(l[N:])) == 1


def leitwege(auf, netz, dg, r0, je=3):
    """Kürzeste Wege durch den Nährboden zwischen den Anschlüssen: garantieren den Kraftfluss zu jedem Lager."""
    from skimage.graph import MCP_Geometric
    frei = auf.innen & (auf.f_bau < -r0)
    kosten = np.where(frei | auf.fest, 1 / (0.04 + dg), np.inf)
    zahl = auf.punkte(True)
    kerne = {a.name: auf.innen & (a.prisma(zahl, a.wand, rund=a.kante if a.flaeche else 0.0) < 0) for a in auf.anschluesse}
    lager = [a.name for a in auf.anschluesse if a.typ == "lager"]
    ziel = np.any([kerne[a.name] for a in auf.anschluesse if a.typ == "last"], 0)
    for a in lager:
        ziele = [ziel] + [kerne[b] for b in lager if b != a]
        for z in ziele:
            k = kosten.copy()
            for _ in range(je):
                w = MCP_Geometric(k)
                c, _t = w.find_costs(np.argwhere(kerne[a]))
                e = np.argwhere(z)
                q = np.array(w.traceback(tuple(e[np.argmin(c[z])])))
                if len(q) < 4:
                    break
                bel = np.zeros(auf.n, bool)
                bel[tuple(q.T)] = True
                k = np.where(nd.abstand_zu(bel) * auf.h < 14, k * 6, k)   # nächster Weg weicht aus
                x = auf.g0 + (q + 0.5) * auf.h
                roh = x
                x = ndimage.gaussian_filter1d(x, 4, axis=0, mode="nearest")
                i_ = np.arange(len(x))[:, None]                 # Enden bleiben im Auge verankert
                x = x + (roh[0] - x[0]) * np.exp(-i_ / 4) + (roh[-1] - x[-1]) * np.exp(-(len(x) - 1 - i_) / 4)
                L = np.r_[0, np.cumsum(np.linalg.norm(np.diff(x, axis=0), axis=1))]
                s_ = np.linspace(0, L[-1], max(3, int(L[-1] / 3)))
                x = np.stack([np.interp(s_, L, x[:, j]) for j in range(3)], 1)
                N = len(netz.P)
                netz.P = np.r_[netz.P, x]
                netz.R = np.r_[netz.R, np.full(len(x), r0 * 1.3)]
                m = np.minimum(np.arange(len(x)), len(x) - 1 - np.arange(len(x)))
                netz.geburt = np.r_[netz.geburt, m]
                netz.seg = np.r_[netz.seg, N + np.c_[np.arange(len(x) - 1), np.arange(1, len(x))]]
    netz.vernetzen()


def form(auf, netz, n=None, o=None, h=None, glatt=1.6, band=14.0, mit_loch=True, X=None):
    """Abstandsfeld des Bauteils auf Zellmitten (oder beliebigem Gitter o + h*(i,j,k)); innen negativ."""
    if n is None:
        n, o, h = auf.n, auf.g0 + auf.h / 2, auf.h
        fest, loch, bau = auf.f_fest_glatt, auf.f_loch, auf.f_bau
    else:
        X = np.stack(np.meshgrid(*[o[q] + h * np.arange(n[q]) for q in range(3)], indexing="ij"), -1) if X is None else X
        fest, loch = auf.formfelder(X)
        bau = kern.netzabstand(auf.tri, n, o, h, 4 * h + 6)
        zu = sperrraum(auf, nd.Gitter(np.asarray(o, float), h, tuple(n)))
        bau = bau if zu is None else np.maximum(bau, zu)
        fest = weich_max(fest, bau, 1.0)
    f, lab = kern.straenge(netz.seg, netz.P, netz.R, n, o, h, band)
    # Glätten rundet jede Kehle zwischen zwei Strängen aus (Radius ~ 2-3 x glatt)
    f = nd.gaussian_filter(f, glatt / h, truncate=3)
    f = f - 0.18 * glatt
    f = weich_min(f, fest, 9.0)
    f = weich_max(f, bau, 2.5)
    if mit_loch:
        f = np.maximum(f, -loch)
    return f, lab


def anpassen(auf, netz, sigma, schritte=40, rmin=2.4, rmax=9.0, tod=0.22, melde=print, merken=None, tol=5e-3):
    """Fortschreitende Anpassung auf gleichmäßige Beanspruchung sigma (MPa)."""
    t0 = time.time()
    st = Statik(auf)
    st.nur_nachweis()
    from .aufgabe import weich_max as wm
    fest, _ = auf.formfelder(auf.zellen())
    auf.f_fest_glatt = wm(fest, auf.f_bau, 1.0)
    h = auf.h
    gb = np.stack(np.gradient(nd.gaussian_filter(auf.f_bau, 1), h), -1)
    Xz = auf.punkte(True)
    verl = []
    sicher, sperre = None, 0
    for it in range(schritte):
        f, lab = form(auf, netz)
        rho = np.clip(0.5 - f / h, 0, 1) * auf.innen
        st.rechne(rho, 1.0, tol=tol)
        vm = st.mises()
        m = (rho > 0.5) & (lab >= 0)
        N = len(netz.P)
        l = lab[m]
        s, x = vm[m].astype(np.float64), Xz[m]
        cnt = np.bincount(l, minlength=N)
        q = 5.0
        sp = (np.bincount(l, s**q, N) / np.maximum(cnt, 1))**(1 / q)
        leer = cnt < 2
        sp[leer] = np.nan
        nb = netz.mittel(np.nan_to_num(sp))
        sp = np.where(leer, nb, sp)
        # Verschiebung zur höher beanspruchten Seite (Formableitung eines Stabs)
        e = s**2
        em = np.bincount(l, e, N) / np.maximum(cnt, 1)
        mv = np.stack([np.bincount(l, (e - em[l]) * (x[:, k] - netz.P[l, k]), N) for k in range(3)], 1)
        mv /= (np.maximum(cnt, 1) * np.maximum(em, 1e-9))[:, None]
        mv[leer] = 0
        fst = probe(auf.f_fest, netz.P, auf) < 0
        netz.verlauf_sigma = sp
        masse = rho.sum() * h**3 * auf.werkstoff["rho"]
        ma = rho > 0.5
        c = st.arbeit()
        if not c > 0 or np.quantile(vm[ma], .5) > 20 * sigma:
            raise RuntimeError(f"Netz trägt nicht (Schritt {it}, Nachgiebigkeit {c:.3g}): Anschluss abgetrennt?")
        verl.append(dict(it=it, masse=float(masse), p99=float(np.quantile(vm[ma], .99)), max=float(vm[ma].max()), c=c, n=len(netz.seg), t=time.time() - t0))
        if merken:
            merken(it, netz, sp, f)
        if melde and (it % 5 == 0 or it == schritte - 1):
            v = verl[-1]
            melde(f"Anpassung {it + 1}/{schritte}  {masse:.3f} kg  P99 {v['p99']:.0f}  max {v['max']:.0f} MPa  Nachgiebigkeit {c:.0f}  Segmente {v['n']}  CG {st.its}  {v['t']:.0f} s")
        if it == schritte - 1:
            break
        # Sicherung: hat das letzte Absterben das Netz spürbar geschwächt, wird es zurückgenommen
        if sicher is not None and c > 1.12 * sicher[1]:
            netz, sperre = sicher[0], 4
            sicher = None
            continue
        sicher = None
        # Radius: voll beanspruchtes Netz, gedämpft und entlang der Stränge geglättet
        spg = sp
        for _ in range(3):
            spg = 0.5 * spg + 0.5 * netz.mittel(spg)
        netz.R = np.clip(netz.R * np.clip((spg / sigma)**0.45, 0.82, 1.2), 0.98 * rmin, rmax)
        for _ in range(3):
            netz.R = 0.5 * netz.R + 0.5 * netz.mittel(netz.R)
        # Lage: Energie-Trieb + Glättung der Stränge
        g = netz.grad()
        for _ in range(3):
            mv = 0.5 * mv + 0.5 * netz.mittel(mv)
        spitz = netz.mittel(netz.P) - netz.P
        k = np.where(g == 2, 0.45, np.where(g > 2, 0.22, 0.0))[:, None]
        dP = k * spitz + 1.5 * np.clip(mv, -1.5, 1.5) * (it < 0.8 * schritte)
        dP[fst] = 0
        P = netz.P + dP
        ub = probe(auf.f_bau, P, auf) + 0.95 * netz.R            # Strang bleibt rund im Bauraum
        c_ = tuple(np.clip(((P - auf.g0) / h).astype(int), 0, np.array(auf.n) - 1).T)
        P -= np.where(fst, 0, np.clip(ub, 0, 2))[:, None] * gb[c_]
        netz.P = P
        # Absterben: ganze Stränge, schwächste zuerst, höchstens einige je Schritt
        st_nr = netz.straenge()
        n_s = st_nr.max() + 1
        ss = np.zeros(n_s)
        np.maximum.at(ss, st_nr, np.maximum(spg[netz.seg[:, 0]], spg[netz.seg[:, 1]]))
        lose = np.zeros(n_s, bool)                               # freie Enden sind immer nutzlos
        e = (g[netz.seg] == 1) & ~fst[netz.seg]
        lose[st_nr[e.any(1)]] = True
        tot = lose.copy()
        if sperre > 0:
            sperre -= 1
        elif 4 <= it < schritte - 6:
            schwelle = sigma * tod * min(1, it / (0.5 * schritte))
            kand = np.argsort(ss)
            tot[kand[ss[kand] < schwelle][:max(2, int(0.05 * n_s))]] = True
            sicher = (netz.kopie(), c)
            probe_ = netz.kopie()
            probe_.aufraeumen(~tot[st_nr])
            if not verbunden(auf, probe_):
                tot = lose
        netz.aufraeumen(~tot[st_nr])
        if sicher is not None:                                   # Kopie ohne lose Enden behalten
            sicher[0].aufraeumen(~lose[st_nr])
        if it % 2 == 1 and it < schritte - 4 and sicher is None or it % 6 == 5 and it < schritte - 4:
            netz.vernetzen()
            sicher = None
    return netz, verl, st, f
