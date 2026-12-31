// Urheber: Tristan Glas, (c) 2026
// Myzel-Kern: duennbesetzter, matrixfreier 3D-FEM-Loeser (Hexaeder, float-Mehrgitter in double-CG).
// Es werden nur Zellen mit Material gespeichert und gerechnet. Keine Abhaengigkeiten ausser der C++-Stdlib.
#include <algorithm>
#include <atomic>
#include <cmath>
#include <condition_variable>
#include <cstdint>
#include <cstring>
#include <functional>
#include <memory>
#include <mutex>
#include <thread>
#include <vector>
#ifdef __APPLE__
#include <pthread/qos.h>
#endif
#include "kern.h"
using std::vector;
typedef int32_t i32;

// ---------------------------------------------------------------- Thread-Pool
// Apple-Chips: ohne diese Angabe darf macOS die Rechenfaeden auf die sparsamen Kerne schieben, dann wartet jede Schleife auf den langsamsten
static void auf_schnelle_kerne() {
#ifdef __APPLE__
  pthread_set_qos_class_self_np(QOS_CLASS_USER_INITIATED, 0);
#endif
}
struct Pool {
  std::mutex m;
  std::condition_variable cv;
  const std::function<void(int)>* job = nullptr;
  std::atomic<int> naechste{0}, offen{0};
  int nteile = 0;
  std::atomic<uint64_t> gen{0};
  int n = 0;
  void start(int k) {
    if (n) return;
    n = k > 0 ? k : std::max(1u, std::thread::hardware_concurrency());
    auf_schnelle_kerne();
    for (int i = 1; i < n; i++) std::thread([this] {
      auf_schnelle_kerne();
      uint64_t g = 0;
      for (;;) {
        for (int s = 0; s < 4000 && gen.load(std::memory_order_acquire) == g; s++) std::this_thread::yield();
        if (gen.load(std::memory_order_acquire) == g) {
          std::unique_lock<std::mutex> l(m);
          cv.wait(l, [&] { return gen.load() != g; });
        }
        g = gen.load();
        arbeite();
        offen.fetch_sub(1, std::memory_order_release);
      }
    }).detach();
  }
  void arbeite() {
    for (int i; (i = naechste.fetch_add(1)) < nteile;) (*job)(i);
  }
  void lauf(int teile, const std::function<void(int)>& f) {
    start(0);
    if (n == 1 || teile == 1) { for (int i = 0; i < teile; i++) f(i); return; }
    job = &f; nteile = teile; naechste = 0; offen = n - 1;
    { std::lock_guard<std::mutex> l(m); gen.fetch_add(1); }
    cv.notify_all();
    arbeite();
    while (offen.load(std::memory_order_acquire) > 0) std::this_thread::yield();
  }
};
// absichtlich nie zerstoert: sonst haengt das Prozessende an wartenden Threads
static Pool& pool = *new Pool;

void par(int64_t n, int64_t korn, const std::function<void(int64_t, int64_t)>& f) {
  if (n <= 0) return;
  int64_t teile = std::min<int64_t>((n + korn - 1) / korn, 64);
  if (teile <= 1) { f(0, n); return; }
  pool.lauf((int)teile, [&](int i) { f(n * i / teile, n * (i + 1) / teile); });
}
extern "C" EXPORT void mz_threads(int n) { pool.start(n); }
extern "C" EXPORT int mz_avx2() {
#if defined(__x86_64__) || defined(_M_X64)
  __builtin_cpu_init();
  return __builtin_cpu_supports("avx2") && __builtin_cpu_supports("fma");
#else
  return 0;
#endif
}

// ---------------------------------------------------------------- Elementmatrix
static void c_mat(double nu, double C[6][6]) {
  double lam = nu / ((1 + nu) * (1 - 2 * nu)), mu = 1 / (2 * (1 + nu));
  memset(C, 0, 36 * sizeof(double));
  for (int i = 0; i < 3; i++) { for (int j = 0; j < 3; j++) C[i][j] = lam; C[i][i] += 2 * mu; C[i + 3][i + 3] = mu; }
}
static void b_mat(const double x[3], double h, double B[6][24]) {
  memset(B, 0, 144 * sizeof(double));
  for (int a = 0; a < 8; a++) {
    int d[3] = {(a >> 2) & 1, (a >> 1) & 1, a & 1};
    double f[3], s[3];
    for (int q = 0; q < 3; q++) { f[q] = d[q] ? x[q] : 1 - x[q]; s[q] = (d[q] ? 1. : -1.) / h; }
    double X = s[0] * f[1] * f[2], Y = f[0] * s[1] * f[2], Z = f[0] * f[1] * s[2];
    int c = 3 * a;
    B[0][c] = X; B[1][c + 1] = Y; B[2][c + 2] = Z;
    B[3][c] = Y; B[3][c + 1] = X; B[4][c + 1] = Z; B[4][c + 2] = Y; B[5][c] = Z; B[5][c + 2] = X;
  }
}

typedef float vf __attribute__((vector_size(64)));
typedef double vd __attribute__((vector_size(64)));
template <class V> struct Bahn;
template <> struct Bahn<vf> { typedef float S; static const int L = 16; };
template <> struct Bahn<vd> { typedef double S; static const int L = 8; };

struct Stufe {
  int nx, ny, nz;               // Zellen
  vector<i32> zelle, knoten;    // dichte Karten -> Index oder -1
  vector<i32> conn;             // 8 je Zelle
  vector<i32> slab;             // Zellbereich je x-Scheibe
  vector<i32> kid;              // Knoten -> dichte Nummer
  int nc = 0, nk = 0;
  vector<float> E;              // nur feinste Stufe
  vector<double> KE;            // 576 je Zelle (voruebergehend, grobe Stufen)
  vector<i32> nb;               // 27 Nachbarn je Knoten (grob), -1 -> Nullknoten nk
  vector<float> A;              // 9*32 je Knoten
  vector<double> Ad;            // dasselbe doppelt genau, nur waehrend des Aufbaus: sehr steife Lager neben duennen Streben loeschen sonst alle Stellen aus
  vector<float> Di;             // 3x3 inverse Diagonalbloecke (9 je Knoten)
  vector<float> feder;          // 9 je Knoten, Diagonalblock-Zusatz
  vector<float> x, r, p, y;
  float lam = 1;
  // Prolongation: Elternzelle ueber Koordinaten
  vector<i32> pi; vector<float> pw;  // 8 je Knoten zur groeberen Stufe
  vector<i32> rp, ri; vector<float> rw;  // Transponierte
};

struct Loeser {
  int nx, ny, nz;
  double h, nu;
  double Ke[24][24], C[6][6];
  double Hb[8][3][3];  // blockdiagonale Form
  double T[8][576];
  vector<Stufe> st;
  struct Feder { double x[3], k[3]; int m; int64_t kn[8]; double w[8]; };   // Ort in Zellen, dazu die Knoten der Zelle mit Gewicht
  vector<Feder> federn;
  vector<float> L; int nL = 0; vector<i32> Lp;  // Dichtes LDL auf der groebsten Stufe
  int grad = 3; float verh = 8;
  double res = 0;
};

static void baue_elem(Loeser& S) {
  c_mat(S.nu, S.C);
  memset(S.Ke, 0, sizeof S.Ke);
  double g[2] = {0.5 - 0.5 / sqrt(3.), 0.5 + 0.5 / sqrt(3.)}, B[6][24], CB[6][24];
  for (int q = 0; q < 8; q++) {
    double x[3] = {g[q >> 2], g[(q >> 1) & 1], g[q & 1]};
    b_mat(x, S.h, B);
    for (int i = 0; i < 6; i++) for (int j = 0; j < 24; j++) { CB[i][j] = 0; for (int k = 0; k < 6; k++) CB[i][j] += S.C[i][k] * B[k][j]; }
    for (int i = 0; i < 24; i++) for (int j = 0; j < 24; j++) for (int k = 0; k < 6; k++) S.Ke[i][j] += B[k][i] * CB[k][j] * S.h * S.h * S.h / 8;
  }
  // Hadamard-Basis: Komponente q mit Muster s gehoert zum Block t = s ^ bit(q)
  const int bit[3] = {4, 2, 1};
  for (int t = 0; t < 8; t++) for (int q = 0; q < 3; q++) for (int w = 0; w < 3; w++) {
    double v = 0;
    int s1 = t ^ bit[q], s2 = t ^ bit[w];
    for (int a = 0; a < 8; a++) for (int b = 0; b < 8; b++) {
      int sg = (__builtin_popcount(a & s1) + __builtin_popcount(b & s2)) & 1;
      v += (sg ? -1 : 1) * S.Ke[3 * a + q][3 * b + w];
    }
    S.Hb[t][q][w] = v / 64;
  }
  // T[c] = P_c^T Ke P_c
  for (int c = 0; c < 8; c++) {
    double W[8][8];
    for (int a = 0; a < 8; a++) for (int b = 0; b < 8; b++) {
      W[a][b] = 1;
      for (int q = 0; q < 3; q++) { double x = (((c >> q) & 1) + ((a >> q) & 1)) * 0.5; W[a][b] *= ((b >> q) & 1) ? x : 1 - x; }
    }
    for (int i = 0; i < 8; i++) for (int j = 0; j < 8; j++) for (int q = 0; q < 3; q++) for (int w = 0; w < 3; w++) {
      double v = 0;
      for (int a = 0; a < 8; a++) for (int b = 0; b < 8; b++) v += W[a][i] * S.Ke[3 * a + q][3 * b + w] * W[b][j];
      S.T[c][(3 * i + q) * 24 + 3 * j + w] = v;
    }
  }
}

template <class V> static inline void hadamard(V* u) {  // u[8*3], Schritt 3
  for (int b = 1; b < 8; b <<= 1)
    for (int a = 0; a < 8; a++) if (!(a & b))
      for (int q = 0; q < 3; q++) { V p = u[3 * a + q], m = u[3 * (a | b) + q]; u[3 * a + q] = p + m; u[3 * (a | b) + q] = p - m; }
}

// y += K x auf der feinsten Stufe
template <class V> static void mul_fein(const Loeser& S, const Stufe& s, const typename Bahn<V>::S* x, typename Bahn<V>::S* y) {
  typedef typename Bahn<V>::S R; const int L = Bahn<V>::L;
  R Hb[8][3][3];
  for (int t = 0; t < 8; t++) for (int q = 0; q < 3; q++) for (int w = 0; w < 3; w++) Hb[t][q][w] = (R)S.Hb[t][q][w];
  par(s.nk, 20000, [&](int64_t a, int64_t b) { memset(y + 3 * a, 0, 3 * (b - a) * sizeof(R)); });
  for (int farbe = 0; farbe < 2; farbe++) {
    pool.lauf((s.nx - farbe + 1) / 2, [&](int ii) {
      int i = 2 * ii + farbe;
      const int bit[3] = {4, 2, 1};
      alignas(64) V u[24], f[24], e;
      R* U = (R*)u; R* F = (R*)f; R* E = (R*)&e;
      for (i32 c = s.slab[i]; c < s.slab[i + 1]; c += L) {
        int m = std::min<int>(L, s.slab[i + 1] - c);
        if (m < L) { memset(u, 0, sizeof u); memset(&e, 0, sizeof e); }
        const i32* cn = &s.conn[8 * (size_t)c];
        for (int l = 0; l < m; l++) {
          E[l] = s.E[c + l];
          for (int a = 0; a < 8; a++) {
            const R* v = x + 3 * (size_t)cn[8 * l + a];
            U[(3 * a) * L + l] = v[0]; U[(3 * a + 1) * L + l] = v[1]; U[(3 * a + 2) * L + l] = v[2];
          }
        }
        hadamard(u);
        for (int t = 0; t < 8; t++) {
          V a = u[3 * (t ^ 4)], b = u[3 * (t ^ 2) + 1], d = u[3 * (t ^ 1) + 2];
          for (int q = 0; q < 3; q++) f[3 * (t ^ bit[q]) + q] = e * (Hb[t][q][0] * a + Hb[t][q][1] * b + Hb[t][q][2] * d);
        }
        hadamard(f);
        for (int l = 0; l < m; l++)
          for (int a = 0; a < 8; a++) {
            R* v = y + 3 * (size_t)cn[8 * l + a];
            v[0] += F[(3 * a) * L + l]; v[1] += F[(3 * a + 1) * L + l]; v[2] += F[(3 * a + 2) * L + l];
          }
      }
    });
  }
  if (!s.feder.empty())
    for (auto& fd : S.federn) {
      double u[3] = {0, 0, 0};
      for (int e = 0; e < fd.m; e++) { i32 k = s.knoten[fd.kn[e]]; if (k >= 0) for (int q = 0; q < 3; q++) u[q] += fd.w[e] * x[3 * (size_t)k + q]; }
      for (int e = 0; e < fd.m; e++) { i32 k = s.knoten[fd.kn[e]]; if (k >= 0) for (int q = 0; q < 3; q++) y[3 * (size_t)k + q] += (R)(fd.w[e] * fd.k[q] * u[q]); }
    }
}

static void mul_grob(const Stufe& s, const float* x, float* y) {
  par(s.nk, 512, [&](int64_t a, int64_t b) {
    alignas(64) float u[3][32] = {};
    for (int64_t k = a; k < b; k++) {
      const i32* nb = &s.nb[27 * k];
      for (int j = 0; j < 27; j++) { const float* v = x + 3 * (size_t)nb[j]; u[0][j] = v[0]; u[1][j] = v[1]; u[2][j] = v[2]; }
      const float* A = &s.A[288 * k];
      const vf* U = (const vf*)u;
      for (int q = 0; q < 3; q++) {
        vf t = {};
        for (int w = 0; w < 3; w++) for (int z = 0; z < 2; z++) {
          vf m; memcpy(&m, A + 32 * (3 * q + w) + 16 * z, 64);
          t += m * U[2 * w + z];
        }
        float sum = 0; for (int z = 0; z < 16; z++) sum += t[z];
        y[3 * k + q] = sum;
      }
    }
  });
}
static void mul(const Loeser& S, int l, const float* x, float* y) {
  if (l == 0) mul_fein<vf>(S, S.st[0], x, y); else mul_grob(S.st[l], x, y);
}

static void karten(Stufe& s, const vector<uint8_t>& belegt) {
  int64_t n = (int64_t)s.nx * s.ny * s.nz, N = (int64_t)(s.nx + 1) * (s.ny + 1) * (s.nz + 1);
  s.zelle.assign(n, -1); s.knoten.assign(N, -1); s.slab.assign(s.nx + 1, 0); s.nc = 0;
  int64_t sy = s.nz + 1, sx = (s.ny + 1) * sy;
  for (int i = 0, c = 0; i < s.nx; i++) {
    for (int j = 0; j < s.ny; j++) for (int k = 0; k < s.nz; k++, c++) if (belegt[c]) {
      s.zelle[c] = s.nc++;
      int64_t n0 = i * sx + j * sy + k;
      for (int a = 0; a < 8; a++) s.knoten[n0 + (a >> 2) * sx + ((a >> 1) & 1) * sy + (a & 1)] = 0;
    }
    s.slab[i + 1] = s.nc;
  }
  s.nk = 0; s.kid.clear();
  for (int64_t i = 0; i < N; i++) if (s.knoten[i] == 0) { s.knoten[i] = s.nk++; s.kid.push_back((i32)i); }
  s.conn.resize(8 * (size_t)s.nc);
  par(s.nx, 1, [&](int64_t a0, int64_t b0) {
    for (int64_t i = a0; i < b0; i++) for (int j = 0; j < s.ny; j++) for (int k = 0; k < s.nz; k++) {
      i32 z = s.zelle[(i * s.ny + j) * s.nz + k];
      if (z < 0) continue;
      int64_t n0 = i * sx + j * sy + k;
      for (int a = 0; a < 8; a++) s.conn[8 * (size_t)z + a] = s.knoten[n0 + (a >> 2) * sx + ((a >> 1) & 1) * sy + (a & 1)];
    }
  });
}

static void inv3(const double* m, float* o) {
  double a = m[0], b = m[1], c = m[2], d = m[3], e = m[4], f = m[5], g = m[6], h = m[7], i = m[8];
  double D = a * (e * i - f * h) - b * (d * i - f * g) + c * (d * h - e * g);
  if (!(D > 1e-30 * (a + e + i) * (a + e + i) * (a + e + i))) { for (int q = 0; q < 9; q++) o[q] = 0; double q = (a + e + i) / 3; if (q > 0) o[0] = o[4] = o[8] = (float)(1 / q); return; }
  double v[9] = {e * i - f * h, c * h - b * i, b * f - c * e, f * g - d * i, a * i - c * g, c * d - a * f, d * h - e * g, b * g - a * h, a * e - b * d};
  for (int q = 0; q < 9; q++) o[q] = (float)(v[q] / D);
}

static double lammax(const Loeser& S, int l) {
  const Stufe& s = S.st[l];
  vector<float> v(3 * (size_t)s.nk + 3), y(v.size());
  uint32_t z = 1; for (int i = 0; i < 3 * s.nk; i++) { z = z * 1664525u + 1013904223u; v[i] = (float)((z >> 8) & 0xffff) / 65536.f - .5f; }
  double lam = 1;
  for (int it = 0; it < 12; it++) {
    double nv = 0; for (int i = 0; i < 3 * s.nk; i++) nv += (double)v[i] * v[i]; nv = sqrt(nv);
    mul(S, l, v.data(), y.data());
    double ny = 0;
    for (int k = 0; k < s.nk; k++) { const float* D = &s.Di[9 * (size_t)k]; float* q = &y[3 * (size_t)k]; float o[3];
      for (int i = 0; i < 3; i++) o[i] = D[3 * i] * q[0] + D[3 * i + 1] * q[1] + D[3 * i + 2] * q[2];
      for (int i = 0; i < 3; i++) { v[3 * (size_t)k + i] = o[i]; ny += (double)o[i] * o[i]; } }
    ny = sqrt(ny); lam = ny / nv;
    float f = (float)(1 / ny); for (int i = 0; i < 3 * s.nk; i++) v[i] *= f;
  }
  return lam;
}

static void setze(Loeser& S, const float* E) {
  S.st.clear();
  { Stufe s; s.nx = S.nx; s.ny = S.ny; s.nz = S.nz;
    size_t n = (size_t)s.nx * s.ny * s.nz; vector<uint8_t> b(n);
    for (size_t i = 0; i < n; i++) b[i] = E[i] > 0;
    karten(s, b);
    s.E.resize(s.nc); for (size_t i = 0; i < n; i++) if (s.zelle[i] >= 0) s.E[s.zelle[i]] = E[i];
    s.feder.assign(9 * (size_t)s.nk, 0);
    for (auto& f : S.federn) for (int e = 0; e < f.m; e++) { i32 k = s.knoten[f.kn[e]]; if (k >= 0) for (int q = 0; q < 3; q++) s.feder[9 * (size_t)k + 4 * q] += (float)(f.w[e] * f.w[e] * f.k[q]); }
    vector<double> D(9 * (size_t)s.nk, 0.);
    for (i32 c = 0; c < s.nc; c++) for (int a = 0; a < 8; a++) { double* d = &D[9 * (size_t)s.conn[8 * (size_t)c + a]]; for (int q = 0; q < 3; q++) for (int w = 0; w < 3; w++) d[3 * q + w] += s.E[c] * S.Ke[3 * a + q][3 * a + w]; }
    s.Di.resize(9 * (size_t)s.nk);
    for (int k = 0; k < s.nk; k++) { for (int q = 0; q < 9; q++) D[9 * (size_t)k + q] += s.feder[9 * (size_t)k + q]; inv3(&D[9 * (size_t)k], &s.Di[9 * (size_t)k]); }
    S.st.push_back(std::move(s)); }
  while (S.st.back().nk > 650 && S.st.size() < 9) {
    Stufe& f = S.st.back();
    Stufe g; g.nx = (f.nx + 1) / 2; g.ny = (f.ny + 1) / 2; g.nz = (f.nz + 1) / 2;
    vector<uint8_t> b((size_t)g.nx * g.ny * g.nz, 0);
    for (int i = 0, c = 0; i < f.nx; i++) for (int j = 0; j < f.ny; j++) for (int k = 0; k < f.nz; k++, c++) if (f.zelle[c] >= 0) b[((size_t)(i / 2) * g.ny + j / 2) * g.nz + k / 2] = 1;
    karten(g, b);
    g.KE.assign(576 * (size_t)g.nc, 0);
    bool erste = S.st.size() == 1;
    par(g.nx, 1, [&](int64_t a0, int64_t b0) {
      for (int64_t I = a0; I < b0; I++) for (int J = 0; J < g.ny; J++) for (int K = 0; K < g.nz; K++) {
        i32 m = g.zelle[(I * g.ny + J) * g.nz + K]; if (m < 0) continue;
        double* M = &g.KE[576 * (size_t)m];
        for (int c = 0; c < 8; c++) {
          int64_t i = 2 * I + (c >> 2); int j = 2 * J + ((c >> 1) & 1), k = 2 * K + (c & 1);
          if (i >= f.nx || j >= f.ny || k >= f.nz) continue;
          i32 z = f.zelle[(i * f.ny + j) * f.nz + k]; if (z < 0) continue;
          if (erste) { double e = f.E[z]; const double* t = S.T[c]; for (int q = 0; q < 576; q++) M[q] += e * t[q]; }
          else {
            const double* Q = &f.KE[576 * (size_t)z];
            double W[8][8], t[8][8][9] = {};
            for (int a = 0; a < 8; a++) for (int b = 0; b < 8; b++) { W[a][b] = 1; for (int q = 0; q < 3; q++) { double x = (((c >> q) & 1) + ((a >> q) & 1)) * 0.5; W[a][b] *= ((b >> q) & 1) ? x : 1 - x; } }
            for (int a = 0; a < 8; a++) for (int d = 0; d < 8; d++) for (int b = 0; b < 8; b++) if (W[d][b] != 0)
              for (int q = 0; q < 3; q++) for (int w = 0; w < 3; w++) t[a][b][3 * q + w] += Q[(3 * a + q) * 24 + 3 * d + w] * W[d][b];
            for (int a = 0; a < 8; a++) for (int e = 0; e < 8; e++) if (W[a][e] != 0) for (int b = 0; b < 8; b++)
              for (int q = 0; q < 3; q++) for (int w = 0; w < 3; w++) M[(3 * e + q) * 24 + 3 * b + w] += W[a][e] * t[a][b][3 * q + w];
          }
        }
      }
    });
    f.KE = vector<double>(); f.Ad = vector<double>();
    // Transfer
    f.pi.resize(8 * (size_t)f.nk); f.pw.assign(8 * (size_t)f.nk, .125f);
    int64_t fy = f.nz + 1, fx = (f.ny + 1) * fy, gy = g.nz + 1, gx = (g.ny + 1) * gy;
    par(f.nk, 20000, [&](int64_t a0, int64_t b0) { for (int64_t k = a0; k < b0; k++) {
      int64_t id = f.kid[k], i = id / fx, j = (id % fx) / fy, l = id % fy;
      for (int a = 0; a < 8; a++) f.pi[8 * k + a] = g.knoten[((i + (a >> 2)) / 2) * gx + ((j + ((a >> 1) & 1)) / 2) * gy + (l + (a & 1)) / 2];
    } });
    // Zusammenfassen gleicher Eintraege: gerade Koordinaten geben doppelte Indizes
    for (int64_t k = 0; k < f.nk; k++) for (int a = 0; a < 8; a++) for (int b = a + 1; b < 8; b++) if (f.pw[8 * k + b] > 0 && f.pi[8 * k + b] == f.pi[8 * k + a] && f.pw[8 * k + a] > 0) { f.pw[8 * k + a] += f.pw[8 * k + b]; f.pw[8 * k + b] = 0; }
    f.rp.assign(g.nk + 1, 0);
    for (size_t e = 0; e < f.pi.size(); e++) { if (f.pi[e] < 0) { f.pi[e] = 0; f.pw[e] = 0; } if (f.pw[e] > 0) f.rp[f.pi[e] + 1]++; }
    for (int k = 0; k < g.nk; k++) f.rp[k + 1] += f.rp[k];
    f.ri.resize(f.rp[g.nk]); f.rw.resize(f.rp[g.nk]);
    { vector<i32> pos(f.rp.begin(), f.rp.end() - 1); for (size_t e = 0; e < f.pi.size(); e++) if (f.pw[e] > 0) { i32 q = pos[f.pi[e]]++; f.ri[q] = (i32)(e / 8); f.rw[q] = f.pw[e]; } }
    // Block-Stencil zusammenbauen
    g.nb.assign(27 * (size_t)g.nk, g.nk); g.Ad.assign(288 * (size_t)g.nk, 0);
    par(g.nk, 256, [&](int64_t a0, int64_t b0) { for (int64_t k = a0; k < b0; k++) {
      int64_t id = g.kid[k]; int i = (int)(id / gx), j = (int)((id % gx) / gy), l = (int)(id % gy);
      for (int d = 0; d < 27; d++) { int x = i + d / 9 - 1, y = j + (d / 3) % 3 - 1, z = l + d % 3 - 1;
        if (x < 0 || y < 0 || z < 0 || x > g.nx || y > g.ny || z > g.nz) continue; i32 q = g.knoten[x * gx + y * gy + z]; if (q >= 0) g.nb[27 * k + d] = q; }
      for (int a = 0; a < 8; a++) { int x = i - (a >> 2), y = j - ((a >> 1) & 1), z = l - (a & 1);
        if (x < 0 || y < 0 || z < 0 || x >= g.nx || y >= g.ny || z >= g.nz) continue; i32 m = g.zelle[((int64_t)x * g.ny + y) * g.nz + z]; if (m < 0) continue;
        const double* M = &g.KE[576 * (size_t)m];
        for (int b = 0; b < 8; b++) { int d = ((b >> 2) - (a >> 2) + 1) * 9 + (((b >> 1) & 1) - ((a >> 1) & 1) + 1) * 3 + (b & 1) - (a & 1) + 1;
          for (int q = 0; q < 3; q++) for (int w = 0; w < 3; w++) g.Ad[288 * k + 32 * (3 * q + w) + d] += M[(3 * a + q) * 24 + 3 * b + w]; } }
    } });
    // Federn: P^T F P (Federmatrix auf jeder Stufe direkt aus den feinen Knoten)
    for (auto& fd : S.federn) {
      { bool da = false; for (int e = 0; e < fd.m; e++) da |= S.st[0].knoten[fd.kn[e]] >= 0; if (!da) continue; }
      double sk = 1 << S.st.size(); double c[3] = {fd.x[0] / sk, fd.x[1] / sk, fd.x[2] / sk};
      int o[3] = {std::min((int)c[0], g.nx - 1), std::min((int)c[1], g.ny - 1), std::min((int)c[2], g.nz - 1)}; i32 id[8]; double w[8];
      for (int a = 0; a < 8; a++) { int d[3] = {a >> 2, (a >> 1) & 1, a & 1}; double v = 1; for (int q = 0; q < 3; q++) { double x = c[q] - o[q]; v *= d[q] ? x : 1 - x; } w[a] = v; id[a] = g.knoten[(o[0] + d[0]) * gx + (o[1] + d[1]) * gy + o[2] + d[2]]; }
      for (int a = 0; a < 8; a++) for (int b = 0; b < 8; b++) if (id[a] >= 0 && id[b] >= 0 && w[a] * w[b] != 0) {
        int d = ((b >> 2) - (a >> 2) + 1) * 9 + (((b >> 1) & 1) - ((a >> 1) & 1) + 1) * 3 + (b & 1) - (a & 1) + 1;
        for (int q = 0; q < 3; q++) g.Ad[288 * (size_t)id[a] + 32 * (4 * q) + d] += w[a] * w[b] * fd.k[q]; }
    }
    g.A.resize(g.Ad.size());
    par(g.nk, 1024, [&](int64_t a0, int64_t b0) { for (int64_t i = 288 * a0; i < 288 * b0; i++) g.A[i] = (float)g.Ad[i]; });
    g.Di.resize(9 * (size_t)g.nk);
    for (int k = 0; k < g.nk; k++) { double d[9]; for (int q = 0; q < 9; q++) d[q] = g.Ad[288 * (size_t)k + 32 * q + 13]; inv3(d, &g.Di[9 * (size_t)k]); }
    S.st.push_back(std::move(g));
  }
  for (size_t l = 0; l < S.st.size(); l++) { Stufe& s = S.st[l]; for (auto* v : {&s.x, &s.r, &s.p, &s.y}) v->assign(3 * (size_t)s.nk + 3, 0.f);
    if (l + 1 < S.st.size() || S.st.size() == 1) s.lam = (float)(1.1 * lammax(S, (int)l)); }
  // Dichte Cholesky-Zerlegung auf der groebsten Stufe
  Stufe& g = S.st.back(); int n = S.nL = 3 * g.nk;
  if (S.st.size() > 1) {
    vector<double> M((size_t)n * n, 0.);
    for (int k = 0; k < g.nk; k++) for (int d = 0; d < 27; d++) { i32 m = g.nb[27 * (size_t)k + d]; if (m < g.nk) for (int q = 0; q < 3; q++) for (int w = 0; w < 3; w++) M[(size_t)(3 * k + q) * n + 3 * m + w] = g.Ad[288 * (size_t)k + 32 * (3 * q + w) + d]; }
    vector<double> diag(n); for (int i = 0; i < n; i++) diag[i] = M[(size_t)i * n + i] *= 1 + 1e-6;
    g.Ad = vector<double>();
    const int B = 48;
    for (int k0 = 0; k0 < n; k0 += B) {
      int k1 = std::min(n, k0 + B);
      for (int k = k0; k < k1; k++) {
        double* Lk = &M[(size_t)k * n]; double d = Lk[k]; for (int j = k0; j < k; j++) d -= Lk[j] * Lk[j];
        d = d > 1e-11 * diag[k] ? sqrt(d) : 1e30; Lk[k] = d;     // darunter ist nur noch Rundung: Freiheitsgrad der feineren Stufe ueberlassen
        for (int i = k + 1; i < k1; i++) { double* Li = &M[(size_t)i * n]; double v = Li[k]; for (int j = k0; j < k; j++) v -= Li[j] * Lk[j]; Li[k] = v / d; }
      }
      par(n - k1, 8, [&](int64_t a, int64_t b) { for (int64_t i = k1 + a; i < k1 + b; i++) { double* Li = &M[(size_t)i * n]; for (int k = k0; k < k1; k++) { double* Lk = &M[(size_t)k * n]; double v = Li[k]; for (int j = k0; j < k; j++) v -= Li[j] * Lk[j]; Li[k] = v / Lk[k]; } } });
      par(n - k1, 8, [&](int64_t a, int64_t b) { for (int64_t i = k1 + a; i < k1 + b; i++) { double* Li = &M[(size_t)i * n]; for (int j = k1; j <= i; j++) { const double* Lj = &M[(size_t)j * n]; double v = 0; for (int k = k0; k < k1; k++) v += Li[k] * Lj[k]; Li[j] -= v; } } });
    }
    S.L.resize((size_t)n * n);
    for (int i = 0; i < n; i++) for (int j = 0; j < n; j++) S.L[(size_t)i * n + j] = (float)(j <= i ? M[(size_t)i * n + j] : M[(size_t)j * n + i]);
  }
}

static void grob_loesen(const Loeser& S, float* x) {
  int n = S.nL; const float* L = S.L.data();
  for (int i = 0; i < n; i++) { const float* l = L + (size_t)i * n; float v = 0; for (int j = 0; j < i; j++) v += l[j] * x[j]; x[i] = (x[i] - v) / l[i]; }
  for (int i = n - 1; i >= 0; i--) { const float* l = L + (size_t)i * n; float v = 0; for (int j = i + 1; j < n; j++) v += l[j] * x[j]; x[i] = (x[i] - v) / l[i]; }
}

// Tschebyscheff mit 3x3-Block-Jacobi; r = Residuum wird mitgefuehrt
static void glaetten(Loeser& S, int l) {
  Stufe& s = S.st[l];
  float lmax = s.lam, lmin = lmax / S.verh, th = (lmax + lmin) / 2, de = (lmax - lmin) / 2, sig = th / de, rho = 1 / sig, a = 0, c = 1 / th;
  for (int g = 0; g < S.grad; g++) {
    par(s.nk, 8192, [&](int64_t k0, int64_t k1) {
      const float* D = &s.Di[9 * k0]; const float* r = &s.r[3 * k0]; float* p = &s.p[3 * k0]; float* x = &s.x[3 * k0];
      for (int64_t k = k0; k < k1; k++, D += 9, r += 3, p += 3, x += 3) for (int q = 0; q < 3; q++) { p[q] = a * p[q] + c * (D[3 * q] * r[0] + D[3 * q + 1] * r[1] + D[3 * q + 2] * r[2]); x[q] += p[q]; }
    });
    mul(S, l, s.p.data(), s.y.data());
    par(3 * (int64_t)s.nk, 32768, [&](int64_t i0, int64_t i1) { float* r = s.r.data(); const float* y = s.y.data(); for (int64_t i = i0; i < i1; i++) r[i] -= y[i]; });
    float rn = 1 / (2 * sig - rho); a = rn * rho; c = 2 * rn / de; rho = rn;
  }
}

static void vzyk(Loeser& S, int l) {  // Eingang st[l].r, Ausgang st[l].x
  Stufe& s = S.st[l];
  if (l + 1 == (int)S.st.size() && l > 0) { memcpy(s.x.data(), s.r.data(), 3 * (size_t)s.nk * 4); grob_loesen(S, s.x.data()); return; }
  std::fill(s.x.begin(), s.x.end(), 0.f);
  glaetten(S, l);
  if (l + 1 < (int)S.st.size()) {
    Stufe& g = S.st[l + 1];
    par(g.nk, 2048, [&](int64_t a, int64_t b) { for (int64_t k = a; k < b; k++) { float v[3] = {0, 0, 0}; for (i32 e = s.rp[k]; e < s.rp[k + 1]; e++) { const float* r = &s.r[3 * (size_t)s.ri[e]]; for (int q = 0; q < 3; q++) v[q] += s.rw[e] * r[q]; } for (int q = 0; q < 3; q++) g.r[3 * k + q] = v[q]; } });
    vzyk(S, l + 1);
    par(s.nk, 8192, [&](int64_t a, int64_t b) { for (int64_t k = a; k < b; k++) { float v[3] = {0, 0, 0}; for (int e = 0; e < 8; e++) { float w = s.pw[8 * k + e]; const float* x = &g.x[3 * (size_t)s.pi[8 * k + e]]; for (int q = 0; q < 3; q++) v[q] += w * x[q]; } for (int q = 0; q < 3; q++) { s.p[3 * k + q] = v[q]; s.x[3 * k + q] += v[q]; } } });
    mul(S, l, s.p.data(), s.y.data());
    par(3 * (int64_t)s.nk, 32768, [&](int64_t i0, int64_t i1) { for (int64_t i = i0; i < i1; i++) s.r[i] -= s.y[i]; });
  }
  glaetten(S, l);
}

// -ffast-math rechnet isfinite() weg, darum am Bitmuster
static bool endlich(double x) { uint64_t b; memcpy(&b, &x, 8); return ((b >> 52) & 0x7ff) != 0x7ff; }

static double dot(const vector<double>& a, const vector<double>& b) {
  int64_t n = a.size(); double t[64] = {}; int64_t T = 64;
  pool.lauf(64, [&](int i) { double s = 0; for (int64_t k = n * i / T; k < n * (i + 1) / T; k++) s += a[k] * b[k]; t[i] = s; });
  double s = 0; for (double v : t) s += v; return s;
}

extern "C" {
EXPORT void* mz_neu(int nx, int ny, int nz, double h, double nu) { auto* S = new Loeser; S->nx = nx; S->ny = ny; S->nz = nz; S->h = h; S->nu = nu; baue_elem(*S); return S; }
EXPORT void mz_frei(void* p) { delete (Loeser*)p; }
EXPORT void mz_param(void* p, int grad, float verh) { ((Loeser*)p)->grad = grad; ((Loeser*)p)->verh = verh; }
// Federn an beliebigen Punkten: x in Zellen vom Gitterursprung, die Verschiebung dort kommt linear aus den acht Knoten der Zelle
EXPORT void mz_federn(void* p, int n, const double* x, const double* k) {
  auto& S = *(Loeser*)p; S.federn.clear(); const int N[3] = {S.nx, S.ny, S.nz};
  for (int i = 0; i < n; i++) {
    Loeser::Feder f; int o[3]; f.m = 0;
    for (int q = 0; q < 3; q++) { f.x[q] = std::min(std::max(x[3 * i + q], 0.), (double)N[q]); f.k[q] = k[3 * i + q]; o[q] = std::min((int)f.x[q], N[q] - 1); }
    for (int a = 0; a < 8; a++) {
      int d[3] = {a >> 2, (a >> 1) & 1, a & 1}; double w = 1;
      for (int q = 0; q < 3; q++) { double r = f.x[q] - o[q]; w *= d[q] ? r : 1 - r; }
      if (w > 1e-9) { f.w[f.m] = w; f.kn[f.m++] = ((int64_t)(o[0] + d[0]) * (S.ny + 1) + o[1] + d[1]) * (S.nz + 1) + o[2] + d[2]; }
    }
    S.federn.push_back(f);
  }
}
EXPORT void mz_setze(void* p, const float* E) { setze(*(Loeser*)p, E); }
EXPORT int mz_info(void* p, int* zellen, int* knoten) { auto& S = *(Loeser*)p; for (size_t l = 0; l < S.st.size(); l++) { zellen[l] = S.st[l].nc; knoten[l] = S.st[l].nk; } return (int)S.st.size(); }
EXPORT void mz_ke(void* p, double* o) { memcpy(o, ((Loeser*)p)->Ke, sizeof(double) * 576); }

// f, u: 3 je Knoten des vollen Gitters. u ist zugleich Startwert.
EXPORT int mz_loese(void* pp, const double* f, double* u, double tol, int maxit, double* resOut) {
  auto& S = *(Loeser*)pp; Stufe& s = S.st[0]; size_t n = 3 * (size_t)s.nk;
  vector<double> x(n), r(n), p(n), y(n), z(n), ra(n), b(n);
  par(s.nk, 20000, [&](int64_t a, int64_t e) { for (int64_t k = a; k < e; k++) for (int q = 0; q < 3; q++) { b[3 * k + q] = f[3 * (size_t)s.kid[k] + q]; x[3 * k + q] = u[3 * (size_t)s.kid[k] + q]; } });
  mul_fein<vd>(S, s, x.data(), y.data());
  double nb = sqrt(dot(b, b)); if (nb == 0) nb = 1;
  for (size_t i = 0; i < n; i++) r[i] = b[i] - y[i];
  { double q = sqrt(dot(r, r)); if (q > nb) { std::fill(x.begin(), x.end(), 0.); r = b; } }
  double rz = 0, res = 0, en = 1; int it = 0; bool einfach = false, neu = true;
  for (;; it++) {
    res = sqrt(dot(r, r)) / nb;
    if (res < tol * 1e-3 || it >= maxit) break;
    par(n, 32768, [&](int64_t a, int64_t e) { for (int64_t i = a; i < e; i++) s.r[i] = (float)(r[i] / (nb * res)); });
    if (einfach) par(s.nk, 8192, [&](int64_t a, int64_t e) { for (int64_t k = a; k < e; k++) { const float* D = &s.Di[9 * k]; const float* q = &s.r[3 * k]; for (int i = 0; i < 3; i++) s.x[3 * k + i] = D[3 * i] * q[0] + D[3 * i + 1] * q[1] + D[3 * i + 2] * q[2]; } });
    else vzyk(S, 0);
    double sk = nb * res;
    par(n, 32768, [&](int64_t a, int64_t e) { for (int64_t i = a; i < e; i++) z[i] = s.x[i] * sk; });
    double rn = dot(r, z), be = 0;
    // Fehlerschaetzung in der Energienorm: |r|_M^-1 gegen die Arbeit der Last
    double arbeit = std::abs(dot(b, x)); en = arbeit > 0 ? sqrt(std::max(0., rn) / arbeit) : 1;
    if (!endlich(rn) || !(rn > 0)) {                           // Mehrgitter nicht positiv: von hier mit Block-Jacobi weiter, langsam, aber sicher
      if (einfach) { en = res; break; }
      einfach = neu = true; maxit = std::max(3000, 30 * maxit); continue;
    }
    if (en < tol) break;
    if (!neu) be = std::max(0., (rn - dot(ra, z)) / rz);
    neu = false;
    par(n, 32768, [&](int64_t a, int64_t e) { for (int64_t i = a; i < e; i++) p[i] = z[i] + be * p[i]; });
    mul_fein<vd>(S, s, p.data(), y.data());
    double al = rn / dot(p, y); if (!endlich(al)) break;
    par(n, 32768, [&](int64_t a, int64_t e) { for (int64_t i = a; i < e; i++) { x[i] += al * p[i]; ra[i] = r[i]; r[i] -= al * y[i]; } });
    rz = rn;
  }
  memset(u, 0, sizeof(double) * 3 * s.knoten.size());
  for (int k = 0; k < s.nk; k++) for (int q = 0; q < 3; q++) u[3 * (size_t)s.kid[k] + q] = x[3 * (size_t)k + q];
  if (resOut) *resOut = en;
  return it;
}

// Energiedichte-Form ue^T Ke ve je aktiver Zelle (E = 1), 0 sonst
EXPORT void mz_energie(void* pp, const double* u, const double* v, float* out) {
  auto& S = *(Loeser*)pp; Stufe& s = S.st[0]; int64_t N = s.zelle.size();
  par(N, 4096, [&](int64_t a0, int64_t b0) { for (int64_t c = a0; c < b0; c++) { i32 z = s.zelle[c]; out[c] = 0; if (z < 0) continue;
    double U[24], V[24]; for (int a = 0; a < 8; a++) for (int q = 0; q < 3; q++) { size_t g = 3 * (size_t)s.kid[s.conn[8 * (size_t)z + a]] + q; U[3 * a + q] = u[g]; V[3 * a + q] = v[g]; }
    double e = 0; for (int i = 0; i < 24; i++) { double t = 0; for (int j = 0; j < 24; j++) t += S.Ke[i][j] * V[j]; e += t * U[i]; } out[c] = (float)e; } });
}
// Spannung fuer E = 1 in Zellmitte, Voigt xx yy zz xy yz zx
EXPORT void mz_spannung(void* pp, const double* u, float* out) {
  auto& S = *(Loeser*)pp; Stufe& s = S.st[0]; int64_t N = s.zelle.size(); double B[6][24], x[3] = {.5, .5, .5}, CB[6][24]; b_mat(x, S.h, B);
  for (int i = 0; i < 6; i++) for (int j = 0; j < 24; j++) { CB[i][j] = 0; for (int k = 0; k < 6; k++) CB[i][j] += S.C[i][k] * B[k][j]; }
  par(N, 4096, [&](int64_t a0, int64_t b0) { for (int64_t c = a0; c < b0; c++) { i32 z = s.zelle[c]; double t[6] = {}; if (z >= 0) for (int a = 0; a < 8; a++) for (int q = 0; q < 3; q++) { double w = u[3 * (size_t)s.kid[s.conn[8 * (size_t)z + a]] + q]; for (int i = 0; i < 6; i++) t[i] += CB[i][3 * a + q] * w; } for (int i = 0; i < 6; i++) out[6 * c + i] = (float)t[i]; } });
}
// Transponierte dazu: Knotenkräfte f = Summe (C B)^T g je Zelle (rechte Seite des adjungierten Problems)
EXPORT void mz_spannung_t(void* pp, const float* g, double* f) {
  auto& S = *(Loeser*)pp; Stufe& s = S.st[0]; int64_t N = s.zelle.size(); double B[6][24], x[3] = {.5, .5, .5}, CB[6][24]; b_mat(x, S.h, B);
  for (int i = 0; i < 6; i++) for (int j = 0; j < 24; j++) { CB[i][j] = 0; for (int k = 0; k < 6; k++) CB[i][j] += S.C[i][k] * B[k][j]; }
  for (int64_t c = 0; c < N; c++) { i32 z = s.zelle[c]; const float* t = g + 6 * c; if (z < 0 || (!t[0] && !t[1] && !t[2] && !t[3] && !t[4] && !t[5])) continue;
    for (int a = 0; a < 8; a++) for (int q = 0; q < 3; q++) { double w = 0; for (int i = 0; i < 6; i++) w += CB[i][3 * a + q] * t[i]; f[3 * (size_t)s.kid[s.conn[8 * (size_t)z + a]] + q] += w; } }
}
}
