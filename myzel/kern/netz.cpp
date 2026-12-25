// Urheber: Tristan Glas, (c) 2026
// Oberflaechennetze: gleichmaessig neu vernetzen (teilen, zusammenziehen, kippen, entspannen) und Durchdringungen finden.
// Nur geschlossene, orientierte Dreiecksnetze. Halbkanten h = 3 t + i laufen von F[h] nach F[next(h)].
#include "kern.h"
#include <algorithm>
#include <atomic>
#include <cmath>
#include <cstdint>
#include <memory>
#include <vector>

namespace {
struct V3 {
    double x, y, z;
    V3 operator+(const V3 &b) const { return {x + b.x, y + b.y, z + b.z}; }
    V3 operator-(const V3 &b) const { return {x - b.x, y - b.y, z - b.z}; }
    V3 operator*(double s) const { return {x * s, y * s, z * s}; }
};
double dot(const V3 &a, const V3 &b) { return a.x * b.x + a.y * b.y + a.z * b.z; }
V3 kreuz(const V3 &a, const V3 &b) { return {a.y * b.z - a.z * b.y, a.z * b.x - a.x * b.z, a.x * b.y - a.y * b.x}; }
double laenge(const V3 &a) { return std::sqrt(dot(a, a)); }

struct Feld {                                   // Abstandsfeld, trilinear
    const int *n; const float *f; const double *o; double h;
    double wert(V3 p, V3 *g) const {
        double q[3] = {(p.x - o[0]) / h, (p.y - o[1]) / h, (p.z - o[2]) / h}, t[3];
        int64_t i[3];
        for (int k = 0; k < 3; k++) {
            q[k] = std::min(std::max(q[k], 0.0), n[k] - 1.001);
            i[k] = (int64_t)q[k]; t[k] = q[k] - i[k];
        }
        double w[2][2][2];
        for (int a = 0; a < 2; a++) for (int b = 0; b < 2; b++) for (int c = 0; c < 2; c++)
            w[a][b][c] = f[((i[0] + a) * n[1] + i[1] + b) * n[2] + i[2] + c];
        double s = 0, d[3] = {};
        for (int a = 0; a < 2; a++) for (int b = 0; b < 2; b++) for (int c = 0; c < 2; c++) {
            double x = a ? t[0] : 1 - t[0], y = b ? t[1] : 1 - t[1], z = c ? t[2] : 1 - t[2];
            s += w[a][b][c] * x * y * z;
            d[0] += w[a][b][c] * (a ? 1 : -1) * y * z; d[1] += w[a][b][c] * x * (b ? 1 : -1) * z; d[2] += w[a][b][c] * x * y * (c ? 1 : -1);
        }
        *g = {d[0] / h, d[1] / h, d[2] / h};
        return s;
    }
};

struct Netz {
    const Feld *feld = nullptr;
    std::vector<V3> P;
    std::vector<double> L;                      // Zielkantenlaenge je Punkt
    std::vector<int> F, opp, vh;                // Ursprung je Halbkante, Gegenkante, eine ausgehende Halbkante je Punkt
    static int nx(int h) { return h % 3 == 2 ? h - 2 : h + 1; }
    static int pv(int h) { return h % 3 == 0 ? h + 2 : h - 1; }
    bool tot(int h) const { return F[h / 3 * 3] < 0; }
    int ziel(int h) const { return F[nx(h)]; }
    void paar(int a, int b) { opp[a] = b; opp[b] = a; }
    template <class G> void um(int v, G g) const {          // alle ausgehenden Halbkanten
        int s = vh[v], h = s, n = 0;
        do { if (!g(h)) return; h = opp[pv(h)]; } while (h != s && ++n < 1000);
    }
    // Lage eines Dreiecks zur wahren Flaeche: Kosinus zwischen Dreiecks- und Feldnormale im Schwerpunkt
    double lage(const V3 &a, const V3 &b, const V3 &c) const {
        if (!feld) return 1;
        V3 g, n = kreuz(b - a, c - a);
        feld->wert((a + b + c) * (1 / 3.0), &g);
        double l = laenge(g) * laenge(n);
        return l > 1e-12 ? dot(g, n) / l : 1;
    }
    int grad(int v) const { int n = 0; um(v, [&](int) { n++; return true; }); return n; }
    double soll(int h) const { return 0.5 * (L[F[h]] + L[ziel(h)]); }
    double lang(int h) const { return laenge(P[F[h]] - P[ziel(h)]); }

    bool baue() {
        size_t m = F.size();
        opp.assign(m, -1);
        vh.assign(P.size(), -1);
        std::vector<int> an(P.size() + 1, 0), li(m);
        for (size_t h = 0; h < m; h++) an[F[h] + 1]++;
        for (size_t i = 0; i < P.size(); i++) an[i + 1] += an[i];
        std::vector<int> k(an.begin(), an.end() - 1);
        for (size_t h = 0; h < m; h++) li[k[F[h]]++] = (int)h, vh[F[h]] = (int)h;
        std::atomic<bool> gut{true};
        par((int64_t)m, 4096, [&](int64_t a, int64_t b) {
            for (int64_t h = a; h < b; h++) {
                int u = F[h], w = ziel((int)h), n = 0;
                for (int i = an[w]; i < an[w + 1]; i++) if (ziel(li[i]) == u) opp[h] = li[i], n++;
                if (n != 1) gut = false;
            }
        });
        if (!gut) return false;
        for (size_t h = 0; h < m; h++) if (opp[opp[h]] != (int)h) return false;
        for (size_t v = 0; v < P.size(); v++) if (vh[v] >= 0 && grad((int)v) != an[v + 1] - an[v]) return false;   // zwei Faecher in einem Punkt
        return true;
    }
    void teile(int h) {
        int g = opp[h], h1 = nx(h), g1 = nx(g), a = F[h], b = F[g], c = F[pv(h)], d = F[pv(g)], oh1 = opp[h1], og1 = opp[g1];
        int m = (int)P.size(), n = (int)F.size(), s = n + 3;
        P.push_back((P[a] + P[b]) * 0.5);
        L.push_back(0.5 * (L[a] + L[b]));
        vh.push_back(n);
        for (int v : {m, b, c, m, a, d}) F.push_back(v);
        opp.resize(F.size());
        F[h1] = m; F[g1] = m;
        paar(h, s); paar(n, g); paar(n + 1, oh1); paar(h1, n + 2); paar(s + 1, og1); paar(g1, s + 2);
        vh[a] = h; vh[b] = g; vh[c] = pv(h); vh[d] = pv(g);
    }
    void kippe(int h) {
        int g = opp[h], h1 = nx(h), h2 = pv(h), g1 = nx(g), g2 = pv(g), a = F[h], b = F[g], c = F[h2], d = F[g2];
        int oh1 = opp[h1], oh2 = opp[h2], og1 = opp[g1], og2 = opp[g2];
        F[h] = d; F[h1] = c; F[h2] = a; F[g] = c; F[g1] = d; F[g2] = b;
        paar(h, g); paar(h1, oh2); paar(h2, og1); paar(g1, og2); paar(g2, oh1);
        vh[a] = h2; vh[b] = g2; vh[c] = h1; vh[d] = g1;
    }
    bool verbunden(int u, int w) const { bool j = false; um(u, [&](int h) { return !(j = ziel(h) == w); }); return j; }
    // Punkt von F[h] uebernimmt den Zielpunkt, neue Lage p
    bool ziehe(int h) {
        int g = opp[h], h1 = nx(h), h2 = pv(h), g1 = nx(g), g2 = pv(g), a = F[h], b = F[g], c = F[h2], d = F[g2];
        if (c == d || grad(c) < 4 || grad(d) < 4 || grad(a) + grad(b) < 7) return false;
        int gem = 0;
        um(a, [&](int k) { int w = ziel(k); if (w != b && verbunden(b, w)) gem++; return true; });
        if (gem != 2) return false;
        V3 p = (P[a] + P[b]) * 0.5;
        double Lm = std::min(L[a], L[b]);
        bool ok = true;
        for (int v : {a, b}) if (ok) um(v, [&](int k) {
            int t = k / 3, x = ziel(k), y = F[pv(k)];
            if (t == h / 3 || t == g / 3) return true;
            if (laenge(P[x] - p) > 1.3334 * 0.5 * (Lm + L[x])) return ok = false;
            V3 alt = kreuz(P[x] - P[v], P[y] - P[v]), neu = kreuz(P[x] - p, P[y] - p);
            double la = laenge(alt), ln = laenge(neu), e = std::max({dot(P[x] - p, P[x] - p), dot(P[y] - p, P[y] - p), dot(P[x] - P[y], P[x] - P[y])});
            return ok = dot(alt, neu) > 0.6 * la * ln && ln > 0.08 * e && lage(p, P[x], P[y]) > std::min(0.5, lage(P[v], P[x], P[y]) - 1e-9);
        });
        if (!ok) return false;
        std::vector<int> aus;
        um(b, [&](int k) { aus.push_back(k); return true; });
        for (int k : aus) F[k] = a;
        int oh1 = opp[h1], oh2 = opp[h2], og1 = opp[g1], og2 = opp[g2];
        paar(oh1, oh2); paar(og1, og2);
        for (int t : {h / 3, g / 3}) for (int i = 0; i < 3; i++) F[3 * t + i] = -1;
        P[a] = p; L[a] = Lm;
        vh[a] = oh2; vh[b] = -1; vh[c] = oh1; vh[d] = og1;
        return true;
    }
    void packe() {
        std::vector<int> neu(P.size(), -1), G;
        std::vector<V3> Q;
        std::vector<double> M;
        for (size_t t = 0; t < F.size(); t += 3) if (F[t] >= 0) for (int i = 0; i < 3; i++) {
            int &n = neu[F[t + i]];
            if (n < 0) n = (int)Q.size(), Q.push_back(P[F[t + i]]), M.push_back(L[F[t + i]]);
            G.push_back(n);
        }
        P.swap(Q); L.swap(M); F.swap(G);
    }
};

double winkelmin(const V3 &a, const V3 &b, const V3 &c) {
    auto w = [](V3 u, V3 v) { return dot(u, v) / std::max(laenge(u) * laenge(v), 1e-30); };
    return -std::max({w(b - a, c - a), w(a - b, c - b), w(a - c, b - c)});
}

bool strecke_dreieck(const V3 &p, const V3 &q, const V3 &a, const V3 &b, const V3 &c) {
    V3 d = q - p, e = b - a, f = c - a, n = kreuz(e, f);
    double det = -dot(d, n);
    if (std::fabs(det) < 1e-14 * laenge(d) * laenge(n)) return false;
    V3 s = p - a;
    double t = dot(s, n) / det;
    if (t < 0 || t > 1) return false;
    V3 x = kreuz(s, d);
    double u = dot(f, x) / det, v = -dot(e, x) / det;
    return u >= 0 && v >= 0 && u + v <= 1;
}
}

extern "C" {
// V (nv x 3), F (nf x 3), L Zielkantenlaenge je Punkt. Feld f (n, o, h) darf null sein; sonst bleibt das Netz auf der Nullflaeche.
EXPORT void *netz_neu(int64_t nv, const double *V, int64_t nf, const int64_t *F, const double *L, int runden,
                      const int *n, const float *f, const double *o, double h, double eng, double fein, double eng_hohl, double fein_hohl) {
    std::unique_ptr<Netz> N(new Netz);
    N->P.resize(nv);
    for (int64_t i = 0; i < nv; i++) N->P[i] = {V[3 * i], V[3 * i + 1], V[3 * i + 2]};
    N->L.assign(L, L + nv);
    N->F.assign(F, F + 3 * nf);
    N->packe();
    if (!N->baue()) return nullptr;
    Feld G{n, f, o, h};
    if (f) N->feld = &G;
    if (f && eng > 0) {                                                    // kurze Kanten an engen Radien, weich auslaufend
        std::vector<V3> g(N->P.size());
        for (size_t v = 0; v < g.size(); v++) { G.wert(N->P[v], &g[v]); g[v] = g[v] * (1 / std::max(laenge(g[v]), 1e-9)); }
        std::vector<double> kr(g.size(), 0), kh(g.size(), 0);              // allgemein, nur hohl
        for (size_t k = 0; k < N->F.size(); k++) {
            double q = laenge(g[N->F[k]] - g[N->ziel((int)k)]) / std::max(N->lang((int)k), 0.5 * h);
            kr[N->F[k]] = std::max(kr[N->F[k]], q);
            V3 d = N->P[N->F[k]] - N->P[N->ziel((int)k)];
            if (dot(g[N->F[k]] - g[N->ziel((int)k)], d) < 0) kh[N->F[k]] = std::max(kh[N->F[k]], q);
        }
        for (size_t v = 0; v < g.size(); v++) N->L[v] = std::min(std::max(fein * N->L[v], std::min(N->L[v], eng / std::max(kr[v], 1e-9))),
                                                                  std::max(fein_hohl * N->L[v], std::min(N->L[v], eng_hohl / std::max(kh[v], 1e-9))));
        for (int d = 0; d < 30; d++) {
            bool neu = false;
            for (size_t k = 0; k < N->F.size(); k++) {
                double x = N->L[N->ziel((int)k)] + 0.35 * N->lang((int)k);
                if (N->L[N->F[k]] > x + 1e-9) N->L[N->F[k]] = x, neu = true;
            }
            if (!neu) break;
        }
    }
    for (int it = 0; it < runden; it++) {
        for (int d = 0; d < 4; d++) {                                      // lange Kanten teilen
            int m = (int)N->F.size(), z = 0;
            for (int k = 0; k < m; k++) if (k < N->opp[k] && N->lang(k) > 1.3334 * N->soll(k)) N->teile(k), z++;
            if (!z) break;
        }
        std::vector<std::pair<double, int>> kurz;                          // kurze zusammenziehen, kuerzeste zuerst
        for (int d = 0; d < 6; d++) {
            kurz.clear();
            for (int k = 0; k < (int)N->F.size(); k++) if (!N->tot(k) && k < N->opp[k]) {
                double q = N->lang(k) / N->soll(k);
                if (q < 0.8) kurz.push_back({q, k});
            }
            std::sort(kurz.begin(), kurz.end());
            int z = 0;
            for (auto &q : kurz) if (!N->tot(q.second) && N->lang(q.second) < 0.8 * N->soll(q.second)) z += N->ziehe(q.second);
            if (!z) break;
        }
        N->packe();
        if (!N->baue()) return nullptr;
        std::vector<int> grad(N->P.size(), 0);
        for (int v : N->F) grad[v]++;
        for (int d = 0; d < 2; d++) for (int k = 0; k < (int)N->F.size(); k++) if (k < N->opp[k]) {     // Kanten kippen
            int g = N->opp[k], a = N->F[k], b = N->F[g], c = N->F[Netz::pv(k)], e = N->F[Netz::pv(g)];
            if (grad[a] < 4 || grad[b] < 4 || c == e || N->verbunden(c, e)) continue;
            const V3 &A = N->P[a], &B = N->P[b], &C = N->P[c], &D = N->P[e];
            V3 n1 = kreuz(B - A, C - A), n2 = kreuz(A - B, D - B), m1 = kreuz(D - A, C - A), m2 = kreuz(B - D, C - D);
            double w = std::min(winkelmin(A, B, C), winkelmin(B, A, D)), x = std::min(winkelmin(A, D, C), winkelmin(D, B, C));
            auto q = [&](int v, int s) { int t = grad[v] + s - 6; return t * t; };
            int alt = q(a, 0) + q(b, 0) + q(c, 0) + q(e, 0), neu = q(a, -1) + q(b, -1) + q(c, 1) + q(e, 1);
            double eben = dot(n1, n2) / std::max(laenge(n1) * laenge(n2), 1e-30), danach = dot(m1, m2) / std::max(laenge(m1) * laenge(m2), 1e-30);
            if (danach < std::min(0.94, eben - 1e-9) || dot(m1, n1 + n2) <= 0 || dot(m2, n1 + n2) <= 0) continue;
            if (std::min(N->lage(A, D, C), N->lage(D, B, C)) < std::min(0.6, std::min(N->lage(A, B, C), N->lage(B, A, D)) - 1e-9)) continue;
            if (!((neu < alt && x > -0.985) || (neu == alt && x > w + 1e-9) || (w < -0.94 && x > w + 0.02))) continue;
            N->kippe(k);
            grad[a]--; grad[b]--; grad[c]++; grad[e]++;
        }
        int64_t m = (int64_t)N->P.size();
        for (int d = 0; d < 2; d++) {                                      // tangential entspannen und auf die Flaeche zurueck
            std::vector<V3> Q(m);
            par(m, 512, [&](int64_t a, int64_t b) {
                for (int64_t v = a; v < b; v++) {
                    V3 s{0, 0, 0}, nn{0, 0, 0}, p = N->P[v];
                    double w = 0;
                    N->um((int)v, [&](int k) {
                        const V3 &x = N->P[N->ziel(k)], &y = N->P[N->F[Netz::pv(k)]];
                        V3 c = kreuz(x - p, y - p);
                        double g = laenge(c) / std::pow((N->L[v] + N->L[N->ziel(k)] + N->L[N->F[Netz::pv(k)]]) / 3, 2);
                        nn = nn + c; s = s + (p + x + y) * (g / 3); w += g;
                        return true;
                    });
                    double l = laenge(nn);
                    if (w <= 0 || l <= 0) { Q[v] = p; continue; }
                    nn = nn * (1 / l);
                    V3 e = s * (1 / w) - p;
                    p = p + (e - nn * dot(e, nn)) * 0.8;
                    if (f) for (int j = 0; j < 3; j++) {
                        V3 g;
                        double x = G.wert(p, &g), y = dot(g, g);
                        if (y < 1e-4) break;
                        double st = std::max(-0.5 * h, std::min(0.5 * h, x / std::sqrt(y)));
                        p = p - g * (st / std::sqrt(y));
                    }
                    Q[v] = p;
                }
            });
            for (int r = 0; r < 12; r++) {                                  // wer ein Dreieck umklappt, geht einen Teil des Wegs zurueck
                std::vector<std::atomic<char>> weg(m);
                for (auto &x : weg) x = 0;
                std::atomic<bool> gut{true};
                par((int64_t)N->F.size() / 3, 1024, [&](int64_t t0, int64_t t1) {
                    for (int64_t t = 3 * t0; t < 3 * t1; t += 3) {
                        int a = N->F[t], b = N->F[t + 1], c = N->F[t + 2];
                        V3 alt = kreuz(N->P[b] - N->P[a], N->P[c] - N->P[a]), neu = kreuz(Q[b] - Q[a], Q[c] - Q[a]);
                        double la = laenge(alt), ln = laenge(neu);
                        bool um = N->feld ? N->lage(Q[a], Q[b], Q[c]) < std::min(0.5, N->lage(N->P[a], N->P[b], N->P[c]) - 1e-9) : dot(alt, neu) < 0.7 * la * ln;
                        if (um || ln < 0.2 * la) for (int v : {a, b, c}) weg[v] = 1, gut = false;
                    }
                });
                if (gut) break;
                for (int64_t v = 0; v < m; v++) if (weg[v]) Q[v] = r < 8 ? N->P[v] + (Q[v] - N->P[v]) * 0.5 : N->P[v];
            }
            N->P.swap(Q);
        }
    }
    N->feld = nullptr;
    return N.release();
}
EXPORT void netz_groesse(void *p, int64_t *nv, int64_t *nf) { auto *N = (Netz *)p; *nv = N->P.size(); *nf = N->F.size() / 3; }
EXPORT void netz_hole(void *p, double *V, int64_t *F, double *L) {
    auto *N = (Netz *)p;
    for (size_t i = 0; i < N->P.size(); i++) V[3 * i] = N->P[i].x, V[3 * i + 1] = N->P[i].y, V[3 * i + 2] = N->P[i].z, L[i] = N->L[i];
    std::copy(N->F.begin(), N->F.end(), F);
}
EXPORT void netz_frei(void *p) { delete (Netz *)p; }

// maske[i] = 1, wenn Dreieck i ein anderes durchdringt. Nachbarn mit gemeinsamer Kante zaehlen nicht.
EXPORT void netz_schnitte(int64_t nv, const double *V, int64_t nf, const int64_t *F, uint8_t *maske) {
    std::fill(maske, maske + nf, 0);
    if (!nf) return;
    auto P = [&](int64_t i) { return V3{V[3 * i], V[3 * i + 1], V[3 * i + 2]}; };
    double lo[3] = {1e300, 1e300, 1e300}, hi[3] = {-1e300, -1e300, -1e300}, mittel = 0;
    std::vector<double> K(6 * nf);
    for (int64_t t = 0; t < nf; t++) for (int d = 0; d < 3; d++) {
        double a = V[3 * F[3 * t] + d], b = V[3 * F[3 * t + 1] + d], c = V[3 * F[3 * t + 2] + d];
        K[6 * t + d] = std::min({a, b, c}); K[6 * t + 3 + d] = std::max({a, b, c});
        lo[d] = std::min(lo[d], K[6 * t + d]); hi[d] = std::max(hi[d], K[6 * t + 3 + d]);
        mittel += (K[6 * t + 3 + d] - K[6 * t + d]) / (3.0 * nf);
    }
    double z = std::max(1.5 * mittel, 1e-9);
    int64_t n[3];
    for (;; z *= 1.3) {
        for (int d = 0; d < 3; d++) n[d] = (int64_t)((hi[d] - lo[d]) / z) + 1;
        if (n[0] * n[1] * n[2] < 40000000) break;
    }
    std::vector<int> an(n[0] * n[1] * n[2] + 1, 0), li;
    auto zellen = [&](int64_t t, auto g) {
        int64_t a[3], b[3];
        for (int d = 0; d < 3; d++) a[d] = (int64_t)((K[6 * t + d] - lo[d]) / z), b[d] = std::min(n[d] - 1, (int64_t)((K[6 * t + 3 + d] - lo[d]) / z));
        for (int64_t i = a[0]; i <= b[0]; i++) for (int64_t j = a[1]; j <= b[1]; j++) for (int64_t k = a[2]; k <= b[2]; k++) g((i * n[1] + j) * n[2] + k);
    };
    for (int64_t t = 0; t < nf; t++) zellen(t, [&](int64_t c) { an[c + 1]++; });
    for (size_t c = 1; c < an.size(); c++) an[c] += an[c - 1];
    li.resize(an.back());
    std::vector<int> k(an.begin(), an.end() - 1);
    for (int64_t t = 0; t < nf; t++) zellen(t, [&](int64_t c) { li[k[c]++] = (int)t; });
    std::vector<std::atomic<uint8_t>> m(nf);
    for (auto &x : m) x = 0;
    par((int64_t)an.size() - 1, 8192, [&](int64_t ca, int64_t cb) {
        for (int64_t c = ca; c < cb; c++) for (int i = an[c]; i < an[c + 1]; i++) for (int j = i + 1; j < an[c + 1]; j++) {
            int s = li[i], t = li[j];
            if (m[s] && m[t]) continue;
            bool weit = false;
            for (int d = 0; d < 3; d++) weit |= K[6 * s + d] > K[6 * t + 3 + d] || K[6 * t + d] > K[6 * s + 3 + d];
            if (weit) continue;
            const int64_t *A = F + 3 * s, *B = F + 3 * t;
            int gem = 0, ga = -1, gb = -1;
            for (int a = 0; a < 3; a++) for (int b = 0; b < 3; b++) if (A[a] == B[b]) gem++, ga = a, gb = b;
            if (gem > 1) continue;
            V3 p[3] = {P(A[0]), P(A[1]), P(A[2])}, q[3] = {P(B[0]), P(B[1]), P(B[2])};
            bool x = false;
            if (gem == 1) x = strecke_dreieck(p[(ga + 1) % 3], p[(ga + 2) % 3], q[0], q[1], q[2]) || strecke_dreieck(q[(gb + 1) % 3], q[(gb + 2) % 3], p[0], p[1], p[2]);
            else for (int e = 0; e < 3 && !x; e++) x = strecke_dreieck(p[e], p[(e + 1) % 3], q[0], q[1], q[2]) || strecke_dreieck(q[e], q[(e + 1) % 3], p[0], p[1], p[2]);
            if (x) m[s] = 1, m[t] = 1;
        }
    });
    for (int64_t t = 0; t < nf; t++) maske[t] = m[t];
}
}
