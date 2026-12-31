# Urheber: Tristan Glas, © 2026
"""Streben wandern auf ihre Stützlinie."""
import numpy as np
from scipy.spatial import cKDTree
from test_umlage import kragarm

from myzel import haut, kern, stuetzlinie, umlage


def bogen(tmp_path, r, hoch):
    """Der Stab zwischen den Augen ist um hoch ausgebaucht und wird längs gezogen."""
    B, (_, loch, bau, o, h) = kragarm(tmp_path, r)
    for f in B.lasten:
        f["F"] = np.array([2500.0, 0, 0])
    P = np.moveaxis(np.indices(loch.shape), 0, -1) * h + o
    x = np.linspace(-33, 33, 200)
    achse = np.c_[x, hoch * np.cos(np.pi * x / 66)**2, 0 * x]
    stab = cKDTree(achse).query(P.reshape(-1, 3), workers=-1)[0].reshape(loch.shape) - r
    ringe = np.minimum(*[np.maximum(np.hypot(P[..., 0] - m, P[..., 1]) - 9, np.abs(P[..., 2]) - 12) for m in (-33, 33)])
    return B, (np.minimum(stab, ringe).astype(np.float32), loch, bau, o, h)


def test_krummer_zugstab_wird_gerade(tmp_path):
    B, z = bogen(tmp_path, 3.0, 6.0)
    texte = []
    g, arbeit = stuetzlinie.ausrichten(B, z, 4.0, melde=texte.append)
    print("\n".join(texte), arbeit)
    h, o = z[4], z[3]

    def mitte(g):                                               # Höhe der Stabachse in der Mitte
        k = int(round(-o[0] / h))
        return float((np.argwhere(g[k] < 0) * h + o[1:]).mean(0)[0])
    assert 5 < mitte(z[0]) < 7 and mitte(g) < 3
    assert min(arbeit) < 0.6 * arbeit[0]
    voll = [((q < 0) & (z[1] > 0)).sum() for q in (z[0], g)]
    assert abs(voll[1] / voll[0] - 1) < 0.02                    # gleiche Masse
    e = [umlage.spannungen(B, q, *z[1:2], o, h, 4.0, ((None, 1.0),)) for q in (z[0], g)]
    assert e[1].s.max() < 0.8 * e[0].s.max()                    # und deutlich weniger Spannung


def test_im_bauraum_und_schraege_streben_haengen_zusammen(tmp_path):
    B, (g, loch, bau, o, h) = bogen(tmp_path, 3.0, 6.0)
    P = np.moveaxis(np.indices(g.shape), 0, -1) * h + o
    eng = np.maximum(bau, 3.0 - P[..., 1] - 100 * (np.abs(P[..., 0]) > 15)).astype(np.float32)     # in der Mitte ist unter y = 3 kein Platz
    neu, _ = stuetzlinie.ausrichten(B, (np.maximum(g, eng), loch, eng, o, h), 4.0, runden=3, melde=lambda *_: None)
    assert ((neu < -0.2) & (eng > 0.2)).sum() == 0
    # Eine schräge Strebe von 3,6 mm hält das Auge auch dann, wenn das Gitter ihren abgeschälten Kern nur über Ecken verbindet
    x = np.linspace(-33, 33, 400)
    d = cKDTree(np.c_[x, 0.3 * x, 0.21 * x]).query(P.reshape(-1, 3), workers=-1)[0].reshape(g.shape) - 1.8
    ringe = np.minimum(*[np.maximum(np.hypot(P[..., 0] - m, P[..., 1]) - 14, np.abs(P[..., 2]) - 12) for m in (-33, 33)])
    schraeg = kern.abstand(np.minimum(d, ringe).astype(np.float32), h)
    voxel = umlage.augen(B, g.shape, o, h, bau, loch)
    assert not umlage.lose_augen(B, schraeg, o, h, bau, voxel, 1.0)[0]
    assert umlage.lose_augen(B, haut.oeffnen(schraeg, h, 2.0), o, h, bau, voxel, 1.0)[0]
