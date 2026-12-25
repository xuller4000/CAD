// Urheber: Tristan Glas, (c) 2026
// Direktloeser auf dem Mac: Cholesky-Zerlegung aus Apples Accelerate, laeuft auf Apple- und Intel-Chips ohne Zusatzpaket.
#include "kern.h"
#ifdef __APPLE__
#include <Accelerate/Accelerate.h>
#include <cstdlib>
#include <vector>

namespace {
struct Z {
    std::vector<long> an;
    std::vector<int> sp;
    std::vector<double> w;
    SparseOpaqueFactorization_Double f;
    bool da = false;
    int n;
    ~Z() { if (da) SparseCleanup(f); }
};
}

extern "C" {
// Oberes Dreieck als CSR (Diagonale enthalten) = unteres Dreieck spaltenweise
EXPORT void *ap_zerlege(int n, const int *zeile, const int *spalte, const double *wert) {
    Z *z = new Z;
    z->n = n;
    z->an.assign(zeile, zeile + n + 1);
    z->sp.assign(spalte, spalte + zeile[n]);
    z->w.assign(wert, wert + zeile[n]);
    SparseMatrix_Double A{};
    A.structure.rowCount = n;
    A.structure.columnCount = n;
    A.structure.columnStarts = z->an.data();
    A.structure.rowIndices = z->sp.data();
    A.structure.attributes.kind = SparseSymmetric;
    A.structure.attributes.triangle = SparseLowerTriangle;
    A.structure.blockSize = 1;
    A.data = z->w.data();
    SparseSymbolicFactorOptions s{};
    s.control = SparseDefaultControl;
    s.orderMethod = n > 3000 ? SparseOrderMetis : SparseOrderAMD;
    s.malloc = malloc;
    s.free = free;
    s.reportError = [](const char *) {};
    SparseNumericFactorOptions t{};
    t.control = SparseDefaultControl;
    t.scalingMethod = SparseScalingDefault;
    t.pivotTolerance = 0.01;
    t.zeroTolerance = 1e-300;
    z->f = SparseFactor(SparseFactorizationCholesky, A, s, t);
    z->da = true;
    if (z->f.status != SparseStatusOK) { delete z; return nullptr; }
    z->w.clear();
    z->w.shrink_to_fit();
    return z;
}
// m rechte Seiten, spaltenweise hintereinander, Loesung an Ort und Stelle
EXPORT int ap_loese(void *p, int m, double *b) {
    Z *z = (Z *)p;
    DenseMatrix_Double B{};
    B.rowCount = z->n;
    B.columnCount = m;
    B.columnStride = z->n;
    B.data = b;
    SparseSolve(z->f, B);
    return 0;
}
EXPORT void ap_frei(void *p) { delete (Z *)p; }
}
#endif
