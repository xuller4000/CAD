// Urheber: Tristan Glas, (c) 2026
// Mehrkernige Gegenstücke zu den scipy.ndimage-Bausteinen, die im Ablauf Zeit kosten. Gleiche Mathematik, gleiche Ränder.
#include <algorithm>
#include <cmath>
#include <vector>
#include "kern.h"
using std::vector;

namespace {
inline int64_t spiegel(int64_t i, int64_t n) {                      // scipy "reflect": d c b a | a b c d | d c b a
  int64_t p = 2 * n; i %= p; if (i < 0) i += p; return i < n ? i : p - 1 - i;
}
// f(Zeile rein, Zeile raus) auf Zeilenbündel: m Zeilen der Länge n, Element j der Zeile l liegt bei j * m + l
template <class T, class F> void achse(const int* n, int a, const T* x, T* y, F f) {
  int64_t s[3] = {(int64_t)n[1] * n[2], n[2], 1}, B = 64;
  int b = a == 0 ? 1 : 0, c = a == 2 ? 1 : 2; int64_t L = n[a];
  par((int64_t)n[b] * ((n[c] + B - 1) / B), 1, [&](int64_t u, int64_t v) {
    vector<double> e(L * B), r(L * B); int64_t K = (n[c] + B - 1) / B;
    for (int64_t q = u; q < v; q++) {
      int64_t i = q / K, k0 = q % K * B, m = std::min<int64_t>(B, n[c] - k0), o = i * s[b] + k0 * s[c];
      for (int64_t j = 0; j < L; j++) for (int64_t l = 0; l < m; l++) e[j * m + l] = x[o + j * s[a] + l * s[c]];
      f(e.data(), r.data(), L, m);
      for (int64_t j = 0; j < L; j++) for (int64_t l = 0; l < m; l++) y[o + j * s[a] + l * s[c]] = (T)r[j * m + l];
    }
  });
}
template <class T> void gauss(const int* n, const T* x, T* y, double sigma, double weite) {
  int R = (int)(weite * sigma + 0.5); vector<double> w(R + 1); double S = 0;
  for (int i = 0; i <= R; i++) { w[i] = exp(-0.5 / (sigma * sigma) * i * i); S += i ? 2 * w[i] : w[i]; }
  for (auto& v : w) v /= S;
  for (int a = 0; a < 3; a++) achse(n, a, a ? y : x, y, [&](const double* e, double* r, int64_t L, int64_t m) {
    for (int64_t j = 0; j < L; j++) {
      double* z = r + j * m; const double* p = e + j * m;
      for (int64_t l = 0; l < m; l++) z[l] = w[0] * p[l];
      for (int k = 1; k <= R; k++) { const double *u = e + spiegel(j - k, L) * m, *v = e + spiegel(j + k, L) * m; double g = w[k]; for (int64_t l = 0; l < m; l++) z[l] += g * (u[l] + v[l]); }
    } });
}
inline float wert(const int* n, const int64_t* s, const float* f, const double* X, const double* o, double h, int ordnung) {
  int64_t I[3][4]; double W[3][4]; int m = ordnung + 1;
  for (int q = 0; q < 3; q++) {
    double x = std::min(std::max((X[q] - o[q]) / h, 0.), n[q] - 1.); int64_t i = std::min<int64_t>((int64_t)x, std::max(n[q] - 2, 0)); double t = x - i;
    if (ordnung == 1) { W[q][0] = 1 - t; W[q][1] = t; for (int k = 0; k < 2; k++) I[q][k] = std::min<int64_t>(i + k, n[q] - 1) * s[q]; }
    else { double u = 1 - t; W[q][0] = u * u * u / 6; W[q][1] = (t * t * (t - 2) * 3 + 4) / 6; W[q][2] = (u * u * (u - 2) * 3 + 4) / 6; W[q][3] = t * t * t / 6;
      for (int k = 0; k < 4; k++) { int64_t j = i - 1 + k; if (j < 0) j = -j; if (j >= n[q]) j = 2 * n[q] - 2 - j; I[q][k] = std::min<int64_t>(std::max<int64_t>(j, 0), n[q] - 1) * s[q]; } } }
  double r = 0; for (int i = 0; i < m; i++) for (int j = 0; j < m; j++) { double z = 0; const float* g = f + I[0][i] + I[1][j]; for (int k = 0; k < m; k++) z += W[2][k] * g[I[2][k]]; r += W[0][i] * W[1][j] * z; }
  return (float)r;
}
}

extern "C" {
// Werte an N Punkten X (in mm), Rand wird fortgesetzt; ordnung 1 = linear, 3 = kubisch auf Spline-Koeffizienten
EXPORT void flt_lies(const int* n, const float* f, int64_t N, const double* X, const double* o, double h, int ordnung, float* out) {
  int64_t s[3] = {(int64_t)n[1] * n[2], n[2], 1};
  par(N, 1024, [&](int64_t a, int64_t b) { for (int64_t p = a; p < b; p++) out[p] = wert(n, s, f, X + 3 * p, o, h, ordnung); });
}
EXPORT void flt_umgittern(const int* n, const float* f, const double* o, double h, const int* m, const double* v, double g, int ordnung, float* out) {
  int64_t s[3] = {(int64_t)n[1] * n[2], n[2], 1};
  par(m[0], 1, [&](int64_t a, int64_t b) { for (int64_t i = a; i < b; i++) for (int j = 0; j < m[1]; j++) for (int k = 0; k < m[2]; k++) {
    double X[3] = {v[0] + g * i, v[1] + g * j, v[2] + g * k}; out[(i * m[1] + j) * m[2] + k] = wert(n, s, f, X, o, h, ordnung); } });
}
EXPORT void flt_gauss_f(const int* n, const float* x, float* y, double s, double w) { gauss(n, x, y, s, w); }
EXPORT void flt_gauss_d(const int* n, const double* x, double* y, double s, double w) { gauss(n, x, y, s, w); }

// Kleinster (vz = 1) oder größter (vz = -1) Wert im Würfel der ungeraden Kantenlänge g
EXPORT void flt_extrem(const int* n, const float* x, float* y, int g, int vz) {
  for (int a = 0; a < 3; a++) achse(n, a, a ? y : x, y, [&](const double* e, double* r, int64_t L, int64_t m) {
    for (int64_t j = 0; j < L; j++) { double* z = r + j * m; std::copy(e + j * m, e + j * m + m, z);
      for (int k = -(g / 2); k <= g / 2; k++) { const double* u = e + spiegel(j + k, L) * m;
        if (vz > 0) for (int64_t l = 0; l < m; l++) z[l] = std::min(z[l], u[l]); else for (int64_t l = 0; l < m; l++) z[l] = std::max(z[l], u[l]); } } });
}

// Koeffizienten der kubischen Spline-Interpolation (Spiegelrand)
EXPORT void flt_spline(const int* n, const float* x, float* y) {
  const double z = sqrt(3.) - 2;
  for (int a = 0; a < 3; a++) achse(n, a, a ? y : x, y, [&](const double* e, double* r, int64_t L, int64_t m) {
    if (L < 2) { std::copy(e, e + L * m, r); return; }
    for (int64_t i = 0; i < L * m; i++) r[i] = 6 * e[i];
    vector<double> c(r, r + m); double p = 1, q = pow(z, (double)(2 * L - 2));
    for (int64_t j = 1; j < L; j++) { p *= z; double g = j < L - 1 ? p + (p != 0 ? q / p : 0) : p; if (fabs(g) < 1e-18) break; for (int64_t l = 0; l < m; l++) c[l] += g * r[j * m + l]; }
    for (int64_t l = 0; l < m; l++) r[l] = c[l] / (1 - q);
    for (int64_t j = 1; j < L; j++) for (int64_t l = 0; l < m; l++) r[j * m + l] += z * r[(j - 1) * m + l];
    for (int64_t l = 0; l < m; l++) r[(L - 1) * m + l] = (z * r[(L - 2) * m + l] + r[(L - 1) * m + l]) * z / (z * z - 1);
    for (int64_t j = L - 2; j >= 0; j--) for (int64_t l = 0; l < m; l++) r[j * m + l] = z * (r[(j + 1) * m + l] - r[j * m + l]);
  });
}

// Abstand zu einem Zylinder (Mitte p, Achse a, Radius R, Länge L, Kantenrundung rund) auf Gitter o + h (i,j,k)
EXPORT void flt_prisma(const int* n, const double* o, double h, const double* p, const double* a, double R, double L, double rund, float* out) {
  par(n[0], 1, [&](int64_t u, int64_t v) { for (int64_t i = u; i < v; i++) for (int j = 0; j < n[1]; j++) { float* z = out + (i * n[1] + j) * n[2];
    double dx = o[0] + h * i - p[0], dy = o[1] + h * j - p[1];
    for (int k = 0; k < n[2]; k++) { double dz = o[2] + h * k - p[2], t = dx * a[0] + dy * a[1] + dz * a[2], r = sqrt(std::max(0., dx * dx + dy * dy + dz * dz - t * t));
      double A = r - R + rund, B = fabs(t) - L / 2 + rund, C = std::max(A, 0.), D = std::max(B, 0.); z[k] = (float)(std::min(std::max(A, B), 0.) + sqrt(C * C + D * D) - rund); } } });
}

// Vereinigung mit Ausrundung r; winkel = 1: nur wo die Flächen im Winkel aufeinandertreffen. vz = -1 rechnet den Schnitt.
EXPORT void flt_kehle(const int* n, const float* a, const float* b, double r, double h, int winkel, double vz, float* out) {
  int64_t s[3] = {(int64_t)n[1] * n[2], n[2], 1}; const float R = (float)r, V = (float)vz, G = (float)(r + 2 * h);
  par(n[0], 1, [&](int64_t u, int64_t v) { for (int64_t i = u; i < v; i++) for (int j = 0; j < n[1]; j++) for (int k = 0; k < n[2]; k++) {
    int64_t c = i * s[0] + j * s[1] + k; float A = V * a[c], B = V * b[c], d = fabsf(A - B), m = std::min(A, B);
    if (d < R) { float w = 1;
      if (winkel) { w = 0;
        if (fabsf(A) < G && fabsf(B) < G && i && j && k && i < n[0] - 1 && j < n[1] - 1 && k < n[2] - 1) {
          double x = 0, y = 0, z = 0; for (int q = 0; q < 3; q++) { double g = a[c + s[q]] - a[c - s[q]], e = b[c + s[q]] - b[c - s[q]]; x += g * e; y += g * g; z += e * e; }
          w = (float)std::min(std::max(1.15 * (1 - x / std::max(sqrt(y) * sqrt(z), 1e-9)), 0.), 1.); } }
      float q = (R - d) / R; m -= q * q * q * R / 6 * w; }
    out[c] = V * m; } });
}

// Quadratischer Abstand (in Zellen) zur nächsten Zelle mit maske != 0, exakt (Felzenszwalb)
EXPORT void flt_edt(const int* n, const uint8_t* maske, float* out) {
  int64_t N = (int64_t)n[0] * n[1] * n[2];
  par(N, 65536, [&](int64_t a, int64_t b) { for (int64_t i = a; i < b; i++) out[i] = maske[i] ? 0.f : 1e12f; });
  for (int a = 2; a >= 0; a--) achse(n, a, out, out, [&](const double* e, double* r, int64_t L, int64_t m) {
    vector<int64_t> v(L); vector<double> z(L + 1);
    for (int64_t l = 0; l < m; l++) { int64_t k = 0; v[0] = 0; z[0] = -1e30; z[1] = 1e30; auto f = [&](int64_t i) { return e[i * m + l]; };
      for (int64_t q = 1; q < L; q++) { double s; while (true) { s = ((f(q) + (double)q * q) - (f(v[k]) + (double)v[k] * v[k])) / (2. * q - 2. * v[k]); if (s <= z[k] && k > 0) k--; else break; }
        if (s <= z[k]) { v[0] = q; k = 0; z[1] = 1e30; } else { v[++k] = q; z[k] = s; z[k + 1] = 1e30; } }
      k = 0; for (int64_t q = 0; q < L; q++) { while (z[k + 1] < q) k++; r[q * m + l] = (double)(q - v[k]) * (q - v[k]) + f(v[k]); } } });
  par(N, 65536, [&](int64_t a, int64_t b) { for (int64_t i = a; i < b; i++) out[i] = sqrtf(out[i]); });
}
}
