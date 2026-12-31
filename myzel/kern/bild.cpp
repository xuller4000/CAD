// Urheber: Tristan Glas, (c) 2026
// Bild eines Dreiecksnetzes ohne Grafikkarte: Tiefenspeicher, dazu je Bildpunkt der Wert und die Neigung der Fläche.
#include <algorithm>
#include <cmath>
#include <vector>
#include "kern.h"

// P: n x 3 x (x, y, Tiefe) in Bildpunkten, größere Tiefe liegt näher. N: Normale zum Betrachter hin, W: Wert, beide je Ecke.
// tiefe (h x b) muss mit -1e30 gefüllt sein. normale (h x b x 3) und wert (h x b) gelten dort, wo ein Dreieck getroffen wurde.
extern "C" EXPORT void mz_bild(int64_t n, const float *P, const float *N, const float *W, int32_t b, int32_t h, float *tiefe, float *normale, float *wert) {
    const int64_t baender = 32;
    par(baender, 1, [&](int64_t s0, int64_t s1) {
        for (int64_t s = s0; s < s1; s++) {
            const int y0 = int(h * s / baender), y1 = int(h * (s + 1) / baender);
            for (int64_t t = 0; t < n; t++) {
                const float *p = P + 9 * t;
                const float lo = std::min({p[1], p[4], p[7]}), hi = std::max({p[1], p[4], p[7]});
                if (hi < y0 || lo > y1) continue;
                const double f = double(p[3] - p[0]) * (p[7] - p[1]) - double(p[6] - p[0]) * (p[4] - p[1]);
                if (std::fabs(f) < 1e-12) continue;
                const int ya = std::max(y0, int(std::ceil(lo - 0.5f))), ye = std::min(y1 - 1, int(std::floor(hi - 0.5f)));
                const int xa = std::max(0, int(std::ceil(std::min({p[0], p[3], p[6]}) - 0.5f))), xe = std::min(b - 1, int(std::floor(std::max({p[0], p[3], p[6]}) - 0.5f)));
                for (int y = ya; y <= ye; y++) for (int x = xa; x <= xe; x++) {
                    const double qx = x + 0.5 - p[0], qy = y + 0.5 - p[1];
                    const double v = (qx * (p[7] - p[1]) - (p[6] - p[0]) * qy) / f, w = ((p[3] - p[0]) * qy - qx * (p[4] - p[1])) / f, u = 1 - v - w;
                    if (u < -1e-6 || v < -1e-6 || w < -1e-6) continue;
                    const int64_t i = int64_t(y) * b + x;
                    const float z = float(u * p[2] + v * p[5] + w * p[8]);
                    if (z <= tiefe[i]) continue;
                    tiefe[i] = z;
                    wert[i] = float(u * W[3 * t] + v * W[3 * t + 1] + w * W[3 * t + 2]);
                    for (int k = 0; k < 3; k++) normale[3 * i + k] = float(u * N[9 * t + k] + v * N[9 * t + 3 + k] + w * N[9 * t + 6 + k]);
                }
            }
        }
    });
}
