// Urheber: Tristan Glas, (c) 2026
// Fraeser auf ein Dreiecksnetz fallen lassen (exakt: Flaeche, Kante, Ecke) und Material auf einem Hoehenfeld abtragen.
#include <algorithm>
#include <cmath>
#include <vector>

#include "kern.h"

namespace {
struct Dreieck { double p[3][3], n[3], zmax; };
struct Halde {
    std::vector<Dreieck> d;
    std::vector<int64_t> anf;
    std::vector<int32_t> nr;
    double x0, y0, g;
    int nx, ny;
    double boden;
};

inline bool drin(const Dreieck& t, double x, double y) {
    double s[3];
    for (int k = 0; k < 3; k++) {
        const double *a = t.p[k], *b = t.p[(k + 1) % 3];
        s[k] = (b[0] - a[0]) * (y - a[1]) - (b[1] - a[1]) * (x - a[0]);
    }
    const double e = 1e-10;
    return (s[0] >= -e && s[1] >= -e && s[2] >= -e) || (s[0] <= e && s[1] <= e && s[2] <= e);
}

// Hoehe der Werkzeugspitze ueber einem Dreieck, sonst z unveraendert
inline double fall(const Dreieck& t, double x, double y, int kugel, double R, double z) {
    if (t.n[2] > 1e-9) {
        double cx, cy, dz = 0;
        if (kugel) {
            cx = x - R * t.n[0]; cy = y - R * t.n[1]; dz = R * t.n[2] - R;
        } else {
            double l = std::sqrt(t.n[0] * t.n[0] + t.n[1] * t.n[1]);
            cx = l > 1e-12 ? x - R * t.n[0] / l : x; cy = l > 1e-12 ? y - R * t.n[1] / l : y;
        }
        if (drin(t, cx, cy)) {
            const double* a = t.p[0];
            z = std::max(z, a[2] - (t.n[0] * (cx - a[0]) + t.n[1] * (cy - a[1])) / t.n[2] + dz);
        }
    }
    for (int k = 0; k < 3; k++) {
        const double *a = t.p[k], *b = t.p[(k + 1) % 3];
        double ax = a[0] - x, ay = a[1] - y, q = ax * ax + ay * ay;
        if (kugel && q < R * R) z = std::max(z, a[2] + std::sqrt(R * R - q) - R);
        double dx = b[0] - a[0], dy = b[1] - a[1], l2 = dx * dx + dy * dy;
        if (l2 < 1e-18) { if (!kugel && q < R * R) z = std::max(z, std::max(a[2], b[2])); continue; }
        double w = (ax * dy - ay * dx), w2 = w * w / l2;
        if (w2 >= R * R) continue;
        double m = -(ax * dx + ay * dy) / l2, r = std::sqrt(R * R - w2), l = std::sqrt(l2), s = (b[2] - a[2]) / l;
        if (kugel) {                                            // Kreis vom Radius r rollt in der senkrechten Ebene ueber die Kante
            double c = 1 / std::sqrt(1 + s * s), ort = m + r * s * c / l;
            if (ort >= 0 && ort <= 1) z = std::max(z, a[2] + (b[2] - a[2]) * m + r / c - R);
        } else {
            double u = std::max(0.0, m - r / l), v = std::min(1.0, m + r / l);
            if (u <= v) z = std::max(z, a[2] + (b[2] - a[2]) * (s > 0 ? v : u));
        }
    }
    return z;
}
}  // namespace

extern "C" {
EXPORT void* fr_neu(int64_t nt, const double* tri, double g, double boden) {
    auto* H = new Halde;
    H->boden = boden; H->g = g; H->d.resize(nt);
    double lo[2] = {1e300, 1e300}, hi[2] = {-1e300, -1e300};
    for (int64_t i = 0; i < nt; i++) {
        auto& t = H->d[i];
        for (int k = 0; k < 9; k++) t.p[k / 3][k % 3] = tri[9 * i + k];
        double u[3], v[3];
        for (int k = 0; k < 3; k++) { u[k] = t.p[1][k] - t.p[0][k]; v[k] = t.p[2][k] - t.p[0][k]; }
        double n[3] = {u[1] * v[2] - u[2] * v[1], u[2] * v[0] - u[0] * v[2], u[0] * v[1] - u[1] * v[0]}, l = std::sqrt(n[0] * n[0] + n[1] * n[1] + n[2] * n[2]);
        double s = l > 1e-18 ? 1 / l : 0;
        for (int k = 0; k < 3; k++) t.n[k] = n[k] * s;
        t.zmax = std::max({t.p[0][2], t.p[1][2], t.p[2][2]});
        for (int k = 0; k < 3; k++) for (int j = 0; j < 2; j++) { lo[j] = std::min(lo[j], t.p[k][j]); hi[j] = std::max(hi[j], t.p[k][j]); }
    }
    H->x0 = lo[0] - 1e-6; H->y0 = lo[1] - 1e-6;
    H->nx = std::max(1, (int)std::floor((hi[0] - H->x0) / g) + 1); H->ny = std::max(1, (int)std::floor((hi[1] - H->y0) / g) + 1);
    H->anf.assign((int64_t)H->nx * H->ny + 1, 0);
    for (int gang = 0; gang < 2; gang++) {
        for (int64_t i = 0; i < nt; i++) {
            auto& t = H->d[i];
            if (t.n[2] < -1e-9) continue;                       // Unterseiten liegen immer unter einer Oberseite, ihre Kanten gehoeren auch den Nachbarn
            int a[2], b[2];
            for (int j = 0; j < 2; j++) {
                double l = std::min({t.p[0][j], t.p[1][j], t.p[2][j]}), r = std::max({t.p[0][j], t.p[1][j], t.p[2][j]}), o = j ? H->y0 : H->x0;
                a[j] = (int)std::floor((l - o) / g); b[j] = (int)std::floor((r - o) / g);
            }
            for (int x = a[0]; x <= b[0]; x++) for (int y = a[1]; y <= b[1]; y++) {
                int64_t c = (int64_t)x * H->ny + y;
                if (gang) H->nr[H->anf[c]++] = (int32_t)i; else H->anf[c + 1]++;
            }
        }
        if (!gang) { for (size_t c = 1; c < H->anf.size(); c++) H->anf[c] += H->anf[c - 1]; H->nr.resize(H->anf.back()); }
    }
    for (size_t c = H->anf.size() - 1; c > 0; c--) H->anf[c] = H->anf[c - 1];
    H->anf[0] = 0;
    for (size_t c = 0; c + 1 < H->anf.size(); c++)              // hoechste zuerst, dann darf die Suche frueh aufhoeren
        std::sort(H->nr.begin() + H->anf[c], H->nr.begin() + H->anf[c + 1], [&](int32_t a, int32_t b) { return H->d[a].zmax > H->d[b].zmax; });
    return H;
}
EXPORT void fr_frei(void* p) { delete (Halde*)p; }

EXPORT void fr_fall(void* p, int64_t n, const double* xy, int kugel, double R, double* z) {
    auto& H = *(Halde*)p;
    par(n, 256, [&](int64_t a, int64_t b) {
        for (int64_t i = a; i < b; i++) {
            double x = xy[2 * i], y = xy[2 * i + 1], w = H.boden;
            int x0 = std::max(0, (int)std::floor((x - R - H.x0) / H.g)), x1 = std::min(H.nx - 1, (int)std::floor((x + R - H.x0) / H.g));
            int y0 = std::max(0, (int)std::floor((y - R - H.y0) / H.g)), y1 = std::min(H.ny - 1, (int)std::floor((y + R - H.y0) / H.g));
            for (int u = x0; u <= x1; u++) for (int v = y0; v <= y1; v++) {
                int64_t c = (int64_t)u * H.ny + v;
                for (int64_t k = H.anf[c]; k < H.anf[c + 1]; k++) {
                    const auto& t = H.d[H.nr[k]];
                    if (t.zmax <= w) break;                     // die Spitze liegt nie hoeher als der hoechste Punkt darunter
                    w = fall(t, x, y, kugel, R, w);
                }
            }
            z[i] = w;
        }
    });
}

// Groesster Wert im Kreis vom Radius r um jeden Gitterpunkt
EXPORT void fr_hoch(int nx, int ny, const float* H, double h, double r, float* aus) {
    int m = (int)std::floor(r / h + 1e-9);
    std::vector<int> b(m + 1);
    for (int i = 0; i <= m; i++) b[i] = (int)std::floor(std::sqrt(std::max(0.0, r * r / (h * h) - (double)i * i)) + 1e-9);
    par(nx, 4, [&](int64_t a, int64_t e) {
        std::vector<float> g(ny + 4 * m + 4), vor(g.size()), rueck(g.size());
        for (int64_t x = a; x < e; x++) {
            float* z = aus + x * ny;
            std::fill(z, z + ny, -1e30f);
            for (int i = -m; i <= m; i++) {
                int64_t u = x + i;
                if (u < 0 || u >= nx) continue;
                int q = b[std::abs(i)], w = 2 * q + 1, n = ny + 2 * q;      // gleitendes Maximum der Breite w, Aufwand unabhaengig von w
                const float* s = H + u * ny;
                if (!q) { for (int v = 0; v < ny; v++) z[v] = std::max(z[v], s[v]); continue; }
                std::fill(g.begin(), g.begin() + q, -1e30f); std::copy(s, s + ny, g.begin() + q); std::fill(g.begin() + q + ny, g.begin() + n, -1e30f);
                for (int v = 0; v < n; v++) vor[v] = v % w ? std::max(vor[v - 1], g[v]) : g[v];
                rueck[n - 1] = g[n - 1];
                for (int v = n - 2; v >= 0; v--) rueck[v] = (v + 1) % w ? std::max(rueck[v + 1], g[v]) : g[v];
                for (int v = 0; v < ny; v++) z[v] = std::max(z[v], std::max(rueck[v], vor[v + w - 1]));
            }
        }
    });
}

// Werkzeug laengs der Bahn P (n Punkte xyz) durch das Hoehenfeld ziehen. weg: Abtrag je Strecke in mm3, tief: groesste Eindringtiefe je Strecke.
// nur_pruefen: Feld bleibt, wie es ist (Eilgang)
EXPORT void fr_abtrag(int nx, int ny, float* H, double ox, double oy, double h, int64_t n, const double* P, int kugel, double R, int nur_pruefen, double* weg, double* tief) {
    for (int64_t i = 0; i + 1 < n; i++) {
        const double *a = P + 3 * i, *b = a + 3;
        double l = std::sqrt((b[0] - a[0]) * (b[0] - a[0]) + (b[1] - a[1]) * (b[1] - a[1])), lz = std::fabs(b[2] - a[2]);
        int s = std::max(1, (int)std::ceil(std::max(l / (0.5 * h), l > 1e-9 ? lz / (0.5 * h) : 0.0)));
        double w = 0, t = 0;
        for (int k = i == 0 ? 0 : 1; k <= s; k++) {
            double f = (double)k / s, x = a[0] + f * (b[0] - a[0]), y = a[1] + f * (b[1] - a[1]), z = a[2] + f * (b[2] - a[2]);
            int u0 = std::max(0, (int)std::ceil((x - R - ox) / h)), u1 = std::min(nx - 1, (int)std::floor((x + R - ox) / h));
            for (int u = u0; u <= u1; u++) {
                double dx = ox + h * u - x, r2 = R * R - dx * dx;
                if (r2 <= 0) continue;
                double r = std::sqrt(r2);
                int v0 = std::max(0, (int)std::ceil((y - r - oy) / h)), v1 = std::min(ny - 1, (int)std::floor((y + r - oy) / h));
                float* q = H + (int64_t)u * ny;
                for (int v = v0; v <= v1; v++) {
                    double zz = z;
                    if (kugel) { double dy = oy + h * v - y, e = r2 - dy * dy; zz += R - std::sqrt(e > 0 ? e : 0); }
                    double d = q[v] - zz;
                    if (d > 0) { w += d; if (d > t) t = d; if (!nur_pruefen) q[v] = (float)zz; }
                }
            }
        }
        weg[i] = w * h * h; tief[i] = t;
    }
}

// Punkte weglassen, die weniger als tol neben der Geraden liegen. Rueckgabe: Zahl der behaltenen, ihre Nummern in behalten
EXPORT int64_t fr_duenn(int64_t n, const double* P, double tol, int64_t weit, int64_t* behalten) {
    int64_t m = 0, a = 0;
    if (n <= 0) return 0;
    behalten[m++] = 0;
    auto gut = [&](int64_t a, int64_t b) {
        const double *p = P + 3 * a, *q = P + 3 * b;
        double d[3] = {q[0] - p[0], q[1] - p[1], q[2] - p[2]}, l2 = d[0] * d[0] + d[1] * d[1] + d[2] * d[2];
        for (int64_t i = a + 1; i < b; i++) {
            const double* c = P + 3 * i;
            double e[3] = {c[0] - p[0], c[1] - p[1], c[2] - p[2]}, t = l2 > 0 ? (e[0] * d[0] + e[1] * d[1] + e[2] * d[2]) / l2 : 0;
            t = std::min(1.0, std::max(0.0, t));
            double s = 0;
            for (int k = 0; k < 3; k++) { double w = e[k] - t * d[k]; s += w * w; }
            if (s > tol * tol) return false;
        }
        return true;
    };
    while (a < n - 1) {
        int64_t b = a + 1, s = 1;
        while (b + s < n && b + s - a <= weit && gut(a, b + s)) { b += s; s *= 2; }
        for (; s >= 1; s /= 2) while (b + s < n && b + s - a <= weit && gut(a, b + s)) b += s;
        behalten[m++] = b; a = b;
    }
    return m;
}
}
