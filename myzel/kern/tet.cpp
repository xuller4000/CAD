// Urheber: Tristan Glas, (c) 2026
// Quadratische Tetraeder (C3D10, 4 Integrationspunkte): Steifigkeit als CSR (oberes Dreieck) und Knotenspannungen.
#include "kern.h"
#include <atomic>
#include <algorithm>
#include <cmath>
#include <cstdint>
#include <memory>
#include <thread>
#include <vector>

namespace {
constexpr double A = 0.5854101966249685, B = 0.1381966011250105;
const int KN[6][2] = {{0, 1}, {1, 2}, {0, 2}, {0, 3}, {1, 3}, {2, 3}};

template <class F> void teile(int64_t n, F f) { par(n, 256, f); }

// Ableitungen der 10 Ansatzfunktionen nach x am Integrationspunkt g; Rückgabe: Jacobi-Determinante
double ableitung(const double *X, const int64_t *t, int g, double D[10][3]) {
    double l[4] = {B, B, B, B};
    if (g < 4) l[g] = A;
    else for (int i = 0; i < 4; i++) l[i] = i == g - 4;                 // g >= 4: Ecken
    static const double dL[4][3] = {{-1, -1, -1}, {1, 0, 0}, {0, 1, 0}, {0, 0, 1}};
    double N[10][3], J[3][3] = {}, I[3][3];
    for (int k = 0; k < 3; k++) {
        for (int a = 0; a < 4; a++) N[a][k] = (4 * l[a] - 1) * dL[a][k];
        for (int a = 0; a < 6; a++) N[4 + a][k] = 4 * (l[KN[a][0]] * dL[KN[a][1]][k] + l[KN[a][1]] * dL[KN[a][0]][k]);
    }
    for (int a = 0; a < 10; a++) for (int i = 0; i < 3; i++) for (int k = 0; k < 3; k++) J[i][k] += X[3 * t[a] + i] * N[a][k];
    for (int i = 0; i < 3; i++) for (int k = 0; k < 3; k++) {
        int a = (k + 1) % 3, b = (k + 2) % 3, c = (i + 1) % 3, d = (i + 2) % 3;
        I[i][k] = J[a][c] * J[b][d] - J[a][d] * J[b][c];
    }
    double det = J[0][0] * I[0][0] + J[1][0] * I[0][1] + J[2][0] * I[0][2];
    for (int a = 0; a < 10; a++) for (int i = 0; i < 3; i++) D[a][i] = (N[a][0] * I[0][i] + N[a][1] * I[1][i] + N[a][2] * I[2][i]) / det;
    return det;
}
}

// Ermüdungsauslastung aus Spannungen (xx yy zz xy yz zx): Hauptspannungen, Zug mit kz und Druck mit kd gewichtet, daraus
// q * größte Normalspannung + (1 - q) * Gestaltänderungsenergie. e: Hauptwerte geschlossen, ohne Iteration.
template <class Z> static void nutzung(int64_t n, const Z *S, double kz, double kd, double q, Z *a) {
    teile(n, [&](int64_t a0, int64_t b0) {
        for (int64_t i = a0; i < b0; i++) {
            const Z *s = S + 6 * i;
            double m = ((double)s[0] + s[1] + s[2]) / 3, x = s[0] - m, y = s[1] - m, z = s[2] - m, e[3];
            double j = (x * x + y * y + z * z) / 6 + ((double)s[3] * s[3] + (double)s[4] * s[4] + (double)s[5] * s[5]) / 3;
            if (!(j > 0)) { e[0] = e[1] = e[2] = m; }
            else {
                double p = std::sqrt(j), d = (x * (y * z - (double)s[4] * s[4]) - s[3] * ((double)s[3] * z - (double)s[4] * s[5]) + s[5] * ((double)s[3] * s[4] - y * s[5])) / (2 * j * p);
                double w = std::acos(std::min(1.0, std::max(-1.0, d))) / 3;
                e[0] = m + 2 * p * std::cos(w); e[1] = m + 2 * p * std::cos(w + 2.0943951023931953); e[2] = m + 2 * p * std::cos(w - 2.0943951023931953);
            }
            for (double &v : e) v *= v > 0 ? kz : kd;
            double gh = std::sqrt(0.5 * ((e[0] - e[1]) * (e[0] - e[1]) + (e[1] - e[2]) * (e[1] - e[2]) + (e[2] - e[0]) * (e[2] - e[0])));
            double nh = std::max(std::fabs(e[0]), std::max(std::fabs(e[1]), std::fabs(e[2])));
            a[i] = (Z)(q * nh + (1 - q) * gh);
        }
    });
}
extern "C" {
// nr[k] >= 0: laufende Nummer des freien Knotens; nr[k] < 0: Starrkörperknoten -1-nr[k] mit den Spalten R (nr x 3 x m).
// Aufruf 1 (wert == nullptr) füllt nur zeile (3 nf + 1), Aufruf 2 alles. koppel: 3 nf x m, starr: m x m.
EXPORT void mz_tet_matrix(int64_t ne, const int64_t *T, const double *X, int64_t nk, const int64_t *nr, int64_t nf, const double *R, int64_t m,
                   double lam, double mu, int32_t *zeile, int32_t *spalte, double *wert, double *koppel, double *starr) {
    std::vector<int64_t> an(nf + 1, 0);
    for (int64_t i = 0; i < 10 * ne; i++) if (nr[T[i]] >= 0) an[nr[T[i]] + 1]++;
    for (int64_t i = 0; i < nf; i++) an[i + 1] += an[i];
    std::vector<int64_t> el(an[nf]), p(an.begin(), an.end() - 1);
    for (int64_t i = 0; i < 10 * ne; i++) if (nr[T[i]] >= 0) el[p[nr[T[i]]]++] = i / 10;
    auto nachbarn = [&](int64_t k, std::vector<int32_t> &v) {
        v.clear();
        for (int64_t j = an[k]; j < an[k + 1]; j++) for (int a = 0; a < 10; a++) {
            int64_t q = nr[T[10 * el[j] + a]];
            if (q >= k) v.push_back((int32_t)q);
        }
        std::sort(v.begin(), v.end());
        v.erase(std::unique(v.begin(), v.end()), v.end());
    };
    if (!wert) {
        teile(nf, [&](int64_t a, int64_t b) {
            std::vector<int32_t> v;
            for (int64_t k = a; k < b; k++) { nachbarn(k, v); for (int d = 0; d < 3; d++) zeile[3 * k + d + 1] = 3 * (int)v.size() - d; }
        });
        zeile[0] = 0;
        for (int64_t i = 0; i < 3 * nf; i++) zeile[i + 1] += zeile[i];
        return;
    }
    teile(nf, [&](int64_t a, int64_t b) {
        std::vector<int32_t> v;
        for (int64_t k = a; k < b; k++) {
            nachbarn(k, v);
            for (int d = 0; d < 3; d++) {
                int32_t *s = spalte + zeile[3 * k + d];
                for (size_t j = 0; j < v.size(); j++) for (int e = j ? 0 : d; e < 3; e++) *s++ = 3 * v[j] + e;
            }
        }
    });
    std::fill(wert, wert + zeile[3 * nf], 0.0);
    std::fill(koppel, koppel + 3 * nf * m, 0.0);
    std::fill(starr, starr + m * m, 0.0);
    std::unique_ptr<std::atomic_flag[]> schloss(new std::atomic_flag[4097]);
    for (int i = 0; i < 4097; i++) schloss[i].clear();
    auto zu = [&](int64_t i) { while (schloss[i].test_and_set(std::memory_order_acquire)) std::this_thread::yield(); };
    auto auf = [&](int64_t i) { schloss[i].clear(std::memory_order_release); };
    teile(ne, [&](int64_t a0, int64_t b0) {
        for (int64_t e = a0; e < b0; e++) {
            const int64_t *t = T + 10 * e;
            double K[10][10][3][3] = {};
            for (int g = 0; g < 4; g++) {
                double D[10][3], w = ableitung(X, t, g, D) / 24;
                for (int a = 0; a < 10; a++) for (int b = 0; b < 10; b++) {
                    double s = mu * (D[a][0] * D[b][0] + D[a][1] * D[b][1] + D[a][2] * D[b][2]);
                    for (int i = 0; i < 3; i++) {
                        for (int j = 0; j < 3; j++) K[a][b][i][j] += w * (lam * D[a][i] * D[b][j] + mu * D[a][j] * D[b][i]);
                        K[a][b][i][i] += w * s;
                    }
                }
            }
            for (int a = 0; a < 10; a++) {
                int64_t p = nr[t[a]];
                if (p >= 0) {
                    zu(p % 4096);
                    for (int b = 0; b < 10; b++) {
                        int64_t q = nr[t[b]];
                        if (q < 0) {
                            const double *r = R + 3 * m * (-1 - q);
                            for (int i = 0; i < 3; i++) for (int j = 0; j < 3; j++) for (int64_t c = 0; c < m; c++) koppel[(3 * p + i) * m + c] += K[a][b][i][j] * r[j * m + c];
                        } else if (q >= p) {
                            const int32_t *s = spalte + zeile[3 * p], *f = std::lower_bound(s, (const int32_t *)spalte + zeile[3 * p + 1], (int32_t)(3 * q));
                            int64_t v = f - s;
                            for (int i = 0; i < 3; i++) for (int j = (q == p ? i : 0); j < 3; j++) wert[zeile[3 * p + i] + v + j - i] += K[a][b][i][j];
                        }
                    }
                    auf(p % 4096);
                } else for (int b = 0; b < 10; b++) if (nr[t[b]] < 0) {
                    const double *r = R + 3 * m * (-1 - p), *q = R + 3 * m * (-1 - nr[t[b]]);
                    zu(4096);
                    for (int i = 0; i < 3; i++) for (int j = 0; j < 3; j++) for (int64_t c = 0; c < m; c++) for (int64_t d = 0; d < m; d++) starr[c * m + d] += r[i * m + c] * K[a][b][i][j] * q[j * m + d];
                    auf(4096);
                }
            }
        }
    });
}

// Spannung an den Integrationspunkten, linear auf die Ecken übertragen, Mittelknoten = Mittel der Ecken, über die Elemente gemittelt
EXPORT void mz_tet_spannung(int64_t ne, const int64_t *T, const double *X, int64_t nk, const double *u, double lam, double mu, double *S) {
    std::fill(S, S + 6 * nk, 0.0);
    std::vector<double> E(60 * ne);
    teile(ne, [&](int64_t a0, int64_t b0) {
        const double c = 1 / (A - B), d = -B / (A - B);
        for (int64_t e = a0; e < b0; e++) {
            const int64_t *t = T + 10 * e;
            double s[4][6], *z = &E[60 * e];
            for (int g = 0; g < 4; g++) {
                double D[10][3], G[3][3] = {};
                ableitung(X, t, g, D);
                for (int a = 0; a < 10; a++) for (int i = 0; i < 3; i++) for (int j = 0; j < 3; j++) G[i][j] += u[3 * t[a] + i] * D[a][j];
                double p = lam * (G[0][0] + G[1][1] + G[2][2]);
                for (int i = 0; i < 3; i++) s[g][i] = p + 2 * mu * G[i][i];
                s[g][3] = mu * (G[0][1] + G[1][0]); s[g][4] = mu * (G[1][2] + G[2][1]); s[g][5] = mu * (G[0][2] + G[2][0]);
            }
            for (int q = 0; q < 6; q++) {
                double m = s[0][q] + s[1][q] + s[2][q] + s[3][q];
                for (int a = 0; a < 4; a++) z[6 * a + q] = c * s[a][q] + d * m;
                for (int a = 0; a < 6; a++) z[24 + 6 * a + q] = 0.5 * (z[6 * KN[a][0] + q] + z[6 * KN[a][1] + q]);
            }
        }
    });
    std::vector<int32_t> n(nk, 0);
    for (int64_t i = 0; i < 10 * ne; i++) { n[T[i]]++; for (int q = 0; q < 6; q++) S[6 * T[i] + q] += E[6 * i + q]; }
    for (int64_t k = 0; k < nk; k++) if (n[k]) for (int q = 0; q < 6; q++) S[6 * k + q] /= n[k];
}

EXPORT void mz_nutzung(int64_t n, const double *S, double kz, double kd, double q, double *a) { nutzung(n, S, kz, kd, q, a); }
EXPORT void mz_nutzung_f(int64_t n, const float *S, double kz, double kd, double q, float *a) { nutzung(n, S, kz, kd, q, a); }

// Spitzenmaß: Summe (Vergleichsspannung / bezug)^p über alle Integrationspunkte und ihre Ableitung nach den Knotenverschiebungen.
// gew: Gewicht je Element. Rückgabe: Summe, f (nk x 3) = Ableitung.
EXPORT double mz_tet_spitze(int64_t ne, const int64_t *T, const double *X, int64_t nk, const double *u, const double *gew, double lam, double mu,
                            double bezug, double p, double *f) {
    std::fill(f, f + 3 * nk, 0.0);
    std::vector<double> F(30 * ne, 0.0), J(ne, 0.0);
    teile(ne, [&](int64_t a0, int64_t b0) {
        for (int64_t e = a0; e < b0; e++) if (gew[e] > 0) {
            const int64_t *t = T + 10 * e;
            for (int g = 0; g < 4; g++) {
                double D[10][3], G[3][3] = {}, s[3][3], Q[3][3];
                ableitung(X, t, g, D);
                for (int a = 0; a < 10; a++) for (int i = 0; i < 3; i++) for (int j = 0; j < 3; j++) G[i][j] += u[3 * t[a] + i] * D[a][j];
                double q = lam * (G[0][0] + G[1][1] + G[2][2]);
                for (int i = 0; i < 3; i++) for (int j = 0; j < 3; j++) s[i][j] = mu * (G[i][j] + G[j][i]) + (i == j ? q : 0);
                double m = (s[0][0] + s[1][1] + s[2][2]) / 3, v = 0;
                for (int i = 0; i < 3; i++) for (int j = 0; j < 3; j++) { Q[i][j] = s[i][j] - (i == j ? m : 0); v += 1.5 * Q[i][j] * Q[i][j]; }
                v = std::sqrt(v);
                if (v < 1e-12) continue;
                double w = gew[e] * std::pow(v / bezug, p);
                J[e] += w;
                double k = w * p / (v * v) * 1.5 * 2 * mu;          // d vm / d G = 1.5 dev / vm * 2 mu
                for (int a = 0; a < 10; a++) for (int i = 0; i < 3; i++) for (int j = 0; j < 3; j++) F[30 * e + 3 * a + i] += k * Q[i][j] * D[a][j];
            }
        }
    });
    double S = 0;
    for (int64_t e = 0; e < ne; e++) if (J[e] > 0) {
        S += J[e];
        for (int a = 0; a < 10; a++) for (int i = 0; i < 3; i++) f[3 * T[10 * e + a] + i] += F[30 * e + 3 * a + i];
    }
    return S;
}

// Geometrische Steifigkeit je Element unter der Spannung aus u: Integral grad N_a . sigma . grad N_b, je Raumrichtung gleich.
// Ge: ne x 55, oberes Dreieck der 10 x 10 Matrix zeilenweise.
EXPORT void mz_tet_geo(int64_t ne, const int64_t *T, const double *X, const double *u, double lam, double mu, double *Ge) {
    teile(ne, [&](int64_t a0, int64_t b0) {
        for (int64_t e = a0; e < b0; e++) {
            const int64_t *t = T + 10 * e;
            double *K = Ge + 55 * e;
            std::fill(K, K + 55, 0.0);
            for (int g = 0; g < 4; g++) {
                double D[10][3], G[3][3] = {}, s[3][3], w = ableitung(X, t, g, D) / 24;
                for (int a = 0; a < 10; a++) for (int i = 0; i < 3; i++) for (int j = 0; j < 3; j++) G[i][j] += u[3 * t[a] + i] * D[a][j];
                double p = lam * (G[0][0] + G[1][1] + G[2][2]);
                for (int i = 0; i < 3; i++) for (int j = 0; j < 3; j++) s[i][j] = mu * (G[i][j] + G[j][i]) + (i == j ? p : 0);
                for (int a = 0, z = 0; a < 10; a++) {
                    double v[3];
                    for (int j = 0; j < 3; j++) v[j] = w * (D[a][0] * s[0][j] + D[a][1] * s[1][j] + D[a][2] * s[2][j]);
                    for (int b = a; b < 10; b++) K[z++] += v[0] * D[b][0] + v[1] * D[b][1] + v[2] * D[b][2];
                }
            }
        }
    });
}

// y = Kg x mit den Elementmatrizen aus mz_tet_geo, x und y: nk x 3
EXPORT void mz_tet_geomal(int64_t ne, const int64_t *T, int64_t nk, const double *Ge, const double *x, double *y) {
    std::fill(y, y + 3 * nk, 0.0);
    std::vector<double> F(30 * ne);
    teile(ne, [&](int64_t a0, int64_t b0) {
        for (int64_t e = a0; e < b0; e++) {
            const int64_t *t = T + 10 * e;
            const double *K = Ge + 55 * e;
            double *f = &F[30 * e];
            std::fill(f, f + 30, 0.0);
            for (int a = 0, z = 0; a < 10; a++) for (int b = a; b < 10; b++, z++) for (int i = 0; i < 3; i++) {
                f[3 * a + i] += K[z] * x[3 * t[b] + i];
                if (b > a) f[3 * b + i] += K[z] * x[3 * t[a] + i];
            }
        }
    });
    for (int64_t e = 0; e < ne; e++) for (int a = 0; a < 10; a++) for (int i = 0; i < 3; i++) y[3 * T[10 * e + a] + i] += F[30 * e + 3 * a + i];
}

// Zum Knickgefälle, eta_ij = Summe phi_k,i phi_k,j: f (nk x 3) = Ableitung von Integral sigma(u) : eta nach u, dichte (nk) = sigma : eta je Knoten
EXPORT void mz_tet_knick(int64_t ne, const int64_t *T, const double *X, int64_t nk, const double *u, const double *phi, double lam, double mu, double *f, double *dichte) {
    std::fill(f, f + 3 * nk, 0.0); std::fill(dichte, dichte + nk, 0.0);
    std::vector<double> F(30 * ne, 0.0), E(10 * ne);
    teile(ne, [&](int64_t a0, int64_t b0) {
        const double c = 1 / (A - B), d = -B / (A - B);
        for (int64_t e = a0; e < b0; e++) {
            const int64_t *t = T + 10 * e;
            double q[4], *z = &E[10 * e];
            for (int g = 0; g < 4; g++) {
                double D[10][3], G[3][3] = {}, P[3][3] = {}, h[3][3] = {}, w = ableitung(X, t, g, D) / 24;
                for (int a = 0; a < 10; a++) for (int i = 0; i < 3; i++) for (int j = 0; j < 3; j++) { G[i][j] += u[3 * t[a] + i] * D[a][j]; P[i][j] += phi[3 * t[a] + i] * D[a][j]; }
                for (int i = 0; i < 3; i++) for (int j = 0; j < 3; j++) for (int k = 0; k < 3; k++) h[i][j] += P[k][i] * P[k][j];
                double p = lam * (G[0][0] + G[1][1] + G[2][2]), sp = lam * (h[0][0] + h[1][1] + h[2][2]);
                q[g] = 0;
                for (int i = 0; i < 3; i++) for (int j = 0; j < 3; j++) q[g] += (mu * (G[i][j] + G[j][i]) + (i == j ? p : 0)) * h[i][j];
                for (int a = 0; a < 10; a++) for (int i = 0; i < 3; i++) {
                    double v = sp * D[a][i];
                    for (int j = 0; j < 3; j++) v += 2 * mu * h[i][j] * D[a][j];
                    F[30 * e + 3 * a + i] += w * v;
                }
            }
            double m = q[0] + q[1] + q[2] + q[3];
            for (int a = 0; a < 4; a++) z[a] = c * q[a] + d * m;
            for (int a = 0; a < 6; a++) z[4 + a] = 0.5 * (z[KN[a][0]] + z[KN[a][1]]);
        }
    });
    std::vector<int32_t> n(nk, 0);
    for (int64_t e = 0; e < ne; e++) for (int a = 0; a < 10; a++) {
        int64_t k = T[10 * e + a];
        n[k]++; dichte[k] += E[10 * e + a];
        for (int i = 0; i < 3; i++) f[3 * k + i] += F[30 * e + 3 * a + i];
    }
    for (int64_t k = 0; k < nk; k++) if (n[k]) dichte[k] /= n[k];
}

// Je Element kleinste Jacobi-Determinante an Ecken und Integrationspunkten (bezogen aufs gerade Element) und Volumen
EXPORT void mz_tet_guete(int64_t ne, const int64_t *T, const double *X, double *klein, double *vol) {
    teile(ne, [&](int64_t a0, int64_t b0) {
        for (int64_t e = a0; e < b0; e++) {
            const int64_t *t = T + 10 * e;
            double D[10][3], m = 1e300, v = 0, k[3][3];
            for (int g = 0; g < 8; g++) { double d = ableitung(X, t, g, D); m = std::min(m, d); if (g < 4) v += d / 24; }
            for (int i = 0; i < 3; i++) for (int j = 0; j < 3; j++) k[i][j] = X[3 * t[i + 1] + j] - X[3 * t[0] + j];
            double d0 = k[0][0] * (k[1][1] * k[2][2] - k[1][2] * k[2][1]) - k[0][1] * (k[1][0] * k[2][2] - k[1][2] * k[2][0]) + k[0][2] * (k[1][0] * k[2][1] - k[1][1] * k[2][0]);
            klein[e] = m / d0; vol[e] = v;
        }
    });
}
}
