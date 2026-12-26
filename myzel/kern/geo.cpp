// Urheber: Tristan Glas, (c) 2026
// Geometrie und Optimierer: Abstandsfelder, Neuinitialisierung, MMA-Teilproblem.
#include <algorithm>
#include <atomic>
#include <cmath>
#include <cstring>
#include <thread>
#include <vector>
#include "kern.h"
using std::vector;

static double pkt_dreieck(const double* p, const double* a, const double* b, const double* c) {  // Abstand^2 (Ericson)
  double ab[3], ac[3], ap[3]; for (int i = 0; i < 3; i++) { ab[i] = b[i] - a[i]; ac[i] = c[i] - a[i]; ap[i] = p[i] - a[i]; }
  auto D = [](const double* x, const double* y) { return x[0] * y[0] + x[1] * y[1] + x[2] * y[2]; };
  double d1 = D(ab, ap), d2 = D(ac, ap), v = 0, w = 0;
  double bp[3], cp[3]; for (int i = 0; i < 3; i++) { bp[i] = p[i] - b[i]; cp[i] = p[i] - c[i]; }
  double d3 = D(ab, bp), d4 = D(ac, bp), d5 = D(ab, cp), d6 = D(ac, cp);
  double vc = d1 * d4 - d3 * d2, vb = d5 * d2 - d1 * d6, va = d3 * d6 - d5 * d4;
  if (d1 <= 0 && d2 <= 0) {}
  else if (d3 >= 0 && d4 <= d3) v = 1;
  else if (d6 >= 0 && d5 <= d6) w = 1;
  else if (vc <= 0 && d1 >= 0 && d3 <= 0) v = d1 / (d1 - d3);
  else if (vb <= 0 && d2 >= 0 && d6 <= 0) w = d2 / (d2 - d6);
  else if (va <= 0 && d4 - d3 >= 0 && d5 - d6 >= 0) { w = (d4 - d3) / ((d4 - d3) + (d5 - d6)); v = 1 - w; }
  else { double s = va + vb + vc; if (s != 0) { v = vb / s; w = vc / s; } }
  double r = 0; for (int i = 0; i < 3; i++) { double q = a[i] + v * ab[i] + w * ac[i] - p[i]; r += q * q; }
  return r;
}

extern "C" {
// Vorzeichenbehafteter Abstand (innen negativ) eines geschlossenen Dreiecksnetzes auf Gitterpunkten o + h*(i,j,k).
EXPORT void geo_netzabstand(int nt, const double* tri, const int* n, const double* o, double h, double band, float* out) {
  int64_t N = (int64_t)n[0] * n[1] * n[2];
  std::fill(out, out + N, 1e9f);
  par(n[0], 1, [&](int64_t i0, int64_t i1) {
    for (int t = 0; t < nt; t++) {
      const double* T = tri + 9 * t; int lo[3], hi[3];
      for (int q = 0; q < 3; q++) { double a = std::min({T[q], T[3 + q], T[6 + q]}) - band, b = std::max({T[q], T[3 + q], T[6 + q]}) + band; lo[q] = std::max(0, (int)ceil((a - o[q]) / h)); hi[q] = std::min(n[q] - 1, (int)floor((b - o[q]) / h)); }
      for (int64_t i = std::max<int64_t>(lo[0], i0); i <= std::min<int64_t>(hi[0], i1 - 1); i++) for (int j = lo[1]; j <= hi[1]; j++) for (int k = lo[2]; k <= hi[2]; k++) {
        double p[3] = {o[0] + h * i, o[1] + h * j, o[2] + h * k}; float d = (float)pkt_dreieck(p, T, T + 3, T + 6); float& v = out[(i * n[1] + j) * n[2] + k]; if (d < v) v = d; }
    }
    vector<vector<double>> z(n[1]);
    for (int64_t i = i0; i < i1; i++) {
      double x = o[0] + h * i + 1.2345e-5 * h; for (auto& v : z) v.clear();
      for (int t = 0; t < nt; t++) {
        const double* T = tri + 9 * t; double a = std::min({T[0], T[3], T[6]}), b = std::max({T[0], T[3], T[6]}); if (x < a || x > b) continue;
        double y0 = std::min({T[1], T[4], T[7]}), y1 = std::max({T[1], T[4], T[7]});
        for (int j = std::max(0, (int)floor((y0 - o[1]) / h)); j <= std::min(n[1] - 1, (int)ceil((y1 - o[1]) / h)); j++) {
          double y = o[1] + h * j + 2.3456e-5 * h, D = (T[3] - T[0]) * (T[7] - T[1]) - (T[6] - T[0]) * (T[4] - T[1]); if (D == 0) continue;
          double u = ((x - T[0]) * (T[7] - T[1]) - (T[6] - T[0]) * (y - T[1])) / D, w = ((T[3] - T[0]) * (y - T[1]) - (x - T[0]) * (T[4] - T[1])) / D;
          if (u >= 0 && w >= 0 && u + w <= 1) z[j].push_back(T[2] + u * (T[5] - T[2]) + w * (T[8] - T[2])); } }
      for (int j = 0; j < n[1]; j++) { auto& v = z[j]; std::sort(v.begin(), v.end()); size_t c = 0;
        for (int k = 0; k < n[2]; k++) { double q = o[2] + h * k; while (c < v.size() && v[c] < q) c++; float& d = out[(i * n[1] + j) * n[2] + k]; d = std::min((float)band, sqrtf(d)); if (c & 1) d = -d; } }
    }
  });
}

// Neuinitialisierung zum Abstandsfeld: Randzellen aus dem Gradienten, dann Fast Sweeping.
EXPORT void geo_abstand(const int* n, double hh, float* f) {
  int nx = n[0], ny = n[1], nz = n[2]; int64_t sy = nz, sx = (int64_t)ny * nz, N = nx * sx; float h = (float)hh;
  vector<float> d(N, 1e9f); vector<uint8_t> fest(N, 0);
  par(nx, 1, [&](int64_t a, int64_t b) { for (int64_t i = a; i < b; i++) for (int j = 0; j < ny; j++) for (int k = 0; k < nz; k++) {
    int64_t c = i * sx + j * sy + k; float v = f[c]; float s = 0; bool nah = false; int64_t st[3] = {sx, sy, 1}; int64_t q[3] = {i, j, k};
    for (int e = 0; e < 3; e++) { float best = 1e9f;
      for (int r = -1; r <= 1; r += 2) { if (q[e] + r < 0 || q[e] + r >= n[e]) continue; float w = f[c + r * st[e]]; if ((w < 0) != (v < 0)) { best = std::min(best, h * fabsf(v) / std::max(1e-12f, fabsf(v - w))); } }
      if (best < 1e8f) { nah = true; s += 1 / std::max(1e-12f, best * best); } }
    if (nah) { d[c] = std::min(h * 1.7f, 1 / sqrtf(s)); fest[c] = 1; } } });
  // Die Ebenenschätzung allein trägt an schmalen Rändern jedes Mal etwas ab. Nullstellen zwischen Nachbarn bleiben liegen, wenn d und f
  // beidseits im selben Verhältnis stehen: darauf wird in ein paar Schritten ausgeglichen.
  vector<int64_t> rand; for (int64_t c = 0; c < N; c++) if (fest[c]) rand.push_back(c);
  int64_t M = (int64_t)rand.size(); vector<float> alt(M), erst(M); for (int64_t m = 0; m < M; m++) erst[m] = d[rand[m]];
  const float grenze = 0.05f * h;                              // auf einem stark verzerrten Feld stimmt das Verhältnis nicht, dort führt die Ebenenschätzung
  for (int s = 0; s < 6; s++) {
    par(M, 4096, [&](int64_t a, int64_t b) { for (int64_t m = a; m < b; m++) { int64_t c = rand[m], i = c / sx, j = c / sy % ny, k = c % nz; float v = f[c], F = 0, D = 0; int64_t st[3] = {sx, sy, 1}, q[3] = {i, j, k};
      for (int e = 0; e < 3; e++) for (int r = -1; r <= 1; r += 2) { if (q[e] + r < 0 || q[e] + r >= n[e]) continue; int64_t w = c + r * st[e]; if ((f[w] < 0) != (v < 0)) { F += fabsf(f[w]); D += d[w]; } }
      alt[m] = F > 1e-6f * h ? std::min(h * 1.7f, .5f * d[c] + .5f * fabsf(v) * D / F) : d[c]; } });
    for (int64_t m = 0; m < M; m++) d[rand[m]] = std::min(std::max(alt[m], erst[m] - grenze), erst[m] + grenze);
  }
  for (int lauf = 0; lauf < 8; lauf++) {
    int di = lauf & 1 ? -1 : 1, dj = lauf & 2 ? -1 : 1, dk = lauf & 4 ? -1 : 1;
    // Scheiben in fester Reihenfolge, jede folgt der vorigen mit Abstand: parallel, aber Bit für Bit das serielle Ergebnis
    std::atomic<int> naechste{0}; vector<std::atomic<int>> fertig(nx); for (auto& q : fertig) q.store(0);
    par(64, 1, [&](int64_t, int64_t) { for (int I; (I = naechste.fetch_add(1)) < nx;) { int i = di > 0 ? I : nx - 1 - I; for (int J = 0; J < ny; J++) { int j = dj > 0 ? J : ny - 1 - J;
      if (I && J % 8 == 0) { int soll = std::min(ny, J + 8), w = 0; while (fertig[I - 1].load(std::memory_order_acquire) < soll) if (++w > 2000) std::this_thread::yield(); }
      for (int K = 0; K < nz; K++) { int k = dk > 0 ? K : nz - 1 - K;
      int64_t c = i * sx + j * sy + k; if (fest[c]) continue;
      float a = std::min(i ? d[c - sx] : 1e9f, i + 1 < nx ? d[c + sx] : 1e9f), b = std::min(j ? d[c - sy] : 1e9f, j + 1 < ny ? d[c + sy] : 1e9f), e = std::min(k ? d[c - 1] : 1e9f, k + 1 < nz ? d[c + 1] : 1e9f);
      if (a > b) std::swap(a, b); if (b > e) std::swap(b, e); if (a > b) std::swap(a, b);
      if (a >= d[c]) continue;
      float x = a + h; if (x > b) { float q = 2 * h * h - (a - b) * (a - b); x = (a + b + sqrtf(std::max(0.f, q))) / 2; if (x > e) { float S = a + b + e, Q = S * S - 3 * (a * a + b * b + e * e - h * h); x = (S + sqrtf(std::max(0.f, Q))) / 3; } }
      if (x < d[c]) d[c] = x; }
      if (J % 8 == 7 || J == ny - 1) fertig[I].store(J + 1, std::memory_order_release); } } }); }
  for (int64_t c = 0; c < N; c++) f[c] = f[c] < 0 ? -d[c] : d[c];
}

// Ein MMA-Schritt (Svanberg) mit m <= 4 Nebenbedingungen g <= 0, x in [xl,xu]. low/upp/xa/xb werden fortgeschrieben.
EXPORT double opt_mma(int64_t n, int m, int it, double move, float* x, float* xa, float* xb, float* low, float* upp, const float* df0, const double* g, const float* dg, const float* xl, const float* xu) {
  vector<float> al(n), be(n), P((m + 1) * n), Q((m + 1) * n), xn(n); vector<double> r(m);
  par(n, 8192, [&](int64_t a, int64_t b) { for (int64_t j = a; j < b; j++) {
    float R = 1;
    if (it < 3) { low[j] = x[j] - .5f * R; upp[j] = x[j] + .5f * R; }
    else { float z = (x[j] - xa[j]) * (xa[j] - xb[j]), g_ = z > 0 ? 1.2f : z < 0 ? .7f : 1.f; low[j] = x[j] - g_ * (xa[j] - low[j]); upp[j] = x[j] + g_ * (upp[j] - xa[j]);
      low[j] = std::min(std::max(low[j], x[j] - 10 * R), x[j] - .01f * R); upp[j] = std::max(std::min(upp[j], x[j] + 10 * R), x[j] + .01f * R); }
    float L = low[j], U = upp[j];
    al[j] = std::max({xl[j], L + .1f * (x[j] - L), x[j] - (float)move}); be[j] = std::min({xu[j], U - .1f * (U - x[j]), x[j] + (float)move});
    float u2 = (U - x[j]) * (U - x[j]), l2 = (x[j] - L) * (x[j] - L);
    for (int i = 0; i <= m; i++) { float d = i ? dg[(i - 1) * n + j] : df0[j], p = std::max(d, 0.f), q = std::max(-d, 0.f), e = .001f * (p + q) + 1e-5f; P[i * n + j] = u2 * (p + e); Q[i * n + j] = l2 * (q + e); }
  } });
  const int T = 64; auto summe = [&](const std::function<void(int64_t, int64_t, double*)>& f, int z, double* o) {
    vector<double> t(T * 24, 0.); par(T, 1, [&](int64_t a, int64_t b) { for (int64_t i = a; i < b; i++) f(n * i / T, n * (i + 1) / T, &t[24 * i]); });
    for (int q = 0; q < z; q++) { o[q] = 0; for (int i = 0; i < T; i++) o[q] += t[24 * i + q]; } };
  { double o[4]; summe([&](int64_t a, int64_t b, double* s) { for (int64_t j = a; j < b; j++) for (int i = 0; i < m; i++) s[i] += P[(i + 1) * n + j] / (upp[j] - x[j]) + Q[(i + 1) * n + j] / (x[j] - low[j]); }, m, o); for (int i = 0; i < m; i++) r[i] = o[i] - g[i]; }
  // Dual: max_{lam>=0} D(lam), projizierter Newton
  double lam[4] = {1, 1, 1, 1}; const double cmax = 1e5;
  auto dual = [&](const double* la, double* G, double* H) { double o[24];
    summe([&](int64_t a, int64_t b, double* s) { for (int64_t j = a; j < b; j++) {
      double p = P[j], q = Q[j]; for (int i = 0; i < m; i++) { p += la[i] * P[(i + 1) * n + j]; q += la[i] * Q[(i + 1) * n + j]; }
      double sp = sqrt(p), sq = sqrt(q), L = low[j], U = upp[j], v = (L * sp + U * sq) / (sp + sq); bool frei = v > al[j] && v < be[j]; v = std::min<double>(std::max<double>(v, al[j]), be[j]); xn[j] = (float)v;
      double iu = 1 / (U - v), il = 1 / (v - L); s[0] += p * iu + q * il; double w = 0; if (frei) w = 1 / (2 * p * iu * iu * iu + 2 * q * il * il * il);
      double hi[4]; for (int i = 0; i < m; i++) { double Pi = P[(i + 1) * n + j], Qi = Q[(i + 1) * n + j]; s[1 + i] += Pi * iu + Qi * il; hi[i] = Pi * iu * iu - Qi * il * il; }
      if (frei) for (int i = 0; i < m; i++) for (int k = 0; k < m; k++) s[5 + 4 * i + k] -= w * hi[i] * hi[k]; } }, 21, o);
    double D = o[0]; for (int i = 0; i < m; i++) { D -= la[i] * r[i]; G[i] = o[1 + i] - r[i]; for (int k = 0; k < m; k++) H[4 * i + k] = o[5 + 4 * i + k]; } return D; };
  double G[4], H[16], D = dual(lam, G, H);
  for (int k = 0; k < 60; k++) {
    double err = 0; bool akt[4]; for (int i = 0; i < m; i++) { akt[i] = !(lam[i] <= 0 && G[i] < 0) && !(lam[i] >= cmax && G[i] > 0); if (akt[i]) err = std::max(err, fabs(G[i])); }
    if (err < 1e-6) break;
    double A[4][5] = {}; for (int i = 0; i < m; i++) { for (int j = 0; j < m; j++) A[i][j] = akt[i] && akt[j] ? -H[4 * i + j] : (i == j); A[i][i] += 1e-12 + 1e-9 * fabs(A[i][i]); A[i][m] = akt[i] ? G[i] : 0; }
    for (int i = 0; i < m; i++) for (int j = 0; j < m; j++) if (i != j) { double f = A[j][i] / A[i][i]; for (int q = i; q <= m; q++) A[j][q] -= f * A[i][q]; }
    double s = 1; bool ok = false; double ln[4], Gn[4], Hn[16];
    for (int v = 0; v < 25; v++, s *= .4) { for (int i = 0; i < m; i++) { double st = A[i][m] / A[i][i]; st = std::min(st, 5 * lam[i] + 5); ln[i] = std::min(cmax, std::max(0., lam[i] + s * st)); } double Dn = dual(ln, Gn, Hn); if (Dn >= D - 1e-12 * fabs(D)) { ok = Dn > D + 1e-14 * fabs(D); D = Dn; break; } }
    memcpy(lam, ln, sizeof lam); memcpy(G, Gn, sizeof G); memcpy(H, Hn, sizeof H); if (!ok) break;
  }
  dual(lam, G, H); double ch = 0;
  for (int64_t j = 0; j < n; j++) { ch = std::max<double>(ch, fabsf(xn[j] - x[j])); xb[j] = xa[j]; xa[j] = x[j]; x[j] = xn[j]; }
  return ch;
}

// Straenge (Segmente a->b mit Radien) als Abstandsfeld. label = naechster Endknoten des naechsten Segments.
EXPORT void geo_straenge(int ns, const int* seg, const double* P, const double* R, const int* n, const double* o, double h, double band, float* f, int* label) {
  par(n[0], 1, [&](int64_t i0, int64_t i1) {
    int64_t sx = (int64_t)n[1] * n[2]; std::fill(f + i0 * sx, f + i1 * sx, (float)band); std::fill(label + i0 * sx, label + i1 * sx, -1);
    for (int s = 0; s < ns; s++) { const double *a = P + 3 * seg[2 * s], *b = P + 3 * seg[2 * s + 1]; double ra = R[seg[2 * s]], rb = R[seg[2 * s + 1]], m = std::max(ra, rb) + band; int lo[3], hi[3];
      for (int q = 0; q < 3; q++) { lo[q] = std::max(0, (int)ceil((std::min(a[q], b[q]) - m - o[q]) / h)); hi[q] = std::min(n[q] - 1, (int)floor((std::max(a[q], b[q]) + m - o[q]) / h)); }
      double d[3] = {b[0] - a[0], b[1] - a[1], b[2] - a[2]}, dd = d[0] * d[0] + d[1] * d[1] + d[2] * d[2] + 1e-12;
      for (int64_t i = std::max<int64_t>(lo[0], i0); i <= std::min<int64_t>(hi[0], i1 - 1); i++) for (int j = lo[1]; j <= hi[1]; j++) for (int k = lo[2]; k <= hi[2]; k++) {
        double p[3] = {o[0] + h * i - a[0], o[1] + h * j - a[1], o[2] + h * k - a[2]}, t = std::min(1., std::max(0., (p[0] * d[0] + p[1] * d[1] + p[2] * d[2]) / dd)), r = 0;
        for (int q = 0; q < 3; q++) { double v = p[q] - t * d[q]; r += v * v; } float v = (float)(sqrt(r) - ra - t * (rb - ra)); int64_t c = i * sx + (int64_t)j * n[2] + k; if (v < f[c]) { f[c] = v; label[c] = seg[2 * s + (t > .5)]; } } }
  });
}
}
