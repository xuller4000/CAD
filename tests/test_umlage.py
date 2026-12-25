# Urheber: Tristan Glas, © 2026
"""Umlagern: aus einer viel zu dünnen Form muss in wenigen Runden eine werden, die hält."""
import json

import numpy as np
import trimesh

from myzel import haut, umlage
from myzel.aufgabe import Aufgabe
from myzel.kern import nd


def test_viel_zu_duenne_form_wird_erst_dicker(tmp_path):
    trimesh.creation.box((90, 40, 24)).export(tmp_path / "b.stl")
    auge = dict(achse=[0, 0, 1], radius=5, laenge=24, wand=4)
    d = dict(name="t", bauraum="b.stl", werkstoff=dict(E=210000, nu=0.3, rho=7.85e-6, sigma_zul=200), lasten=[dict(name="F", punkt=[33, 0, 0], kraft=[0, 2500, 0], an=["B"])],
             anschluesse=[dict(name="A", typ="lager", mitte=[-33, 0, 0], **auge), dict(name="B", typ="last", mitte=[33, 0, 0], **auge)])
    d["anschluesse"][0]["dreht"] = False                        # sonst schwenkt der Stab frei um das Lager
    (tmp_path / "a.json").write_text(json.dumps(d))
    B = Aufgabe(tmp_path / "a.json", 2.0)
    haut.vorbereiten(B)
    h, o = 1.0, B.g0
    raum = nd.Gitter(o, h, tuple(2 * n + 1 for n in B.n))
    P = raum.punkte(np.ones(raum.n, bool)).reshape(*raum.n, 3)
    q = np.abs(P) - np.array([45, 20, 12])
    bau = (np.linalg.norm(np.maximum(q, 0), axis=-1) + np.minimum(q.max(-1), 0)).astype(np.float32)
    x = np.clip(P[..., 0], -33, 33)
    stab = np.sqrt((P[..., 0] - x)**2 + P[..., 1]**2 + P[..., 2]**2).astype(np.float32) - 3.0      # trägt nur einen Bruchteil der Last
    g = np.minimum(stab, np.minimum(*[np.maximum(np.hypot(P[..., 0] - m, P[..., 1]) - 9, np.abs(P[..., 2]) - 12) for m in (-33, 33)])).astype(np.float32)
    texte = []
    neu, verlauf, haelt = umlage.umlagern(B, (g, umlage.bohrungen(B, g.shape, o, h), bau, o, h), 200.0, melde=texte.append, sitze=((None, 1.0),), runden=8, netz=4.0)
    print("\n".join(texte))
    assert verlauf[0]["max"] > 3 * 200 and any("rundum" in t for t in texte)
    assert haelt and len(verlauf) < 25


def test_zulegen_nur_an_der_spitze_und_im_bauraum():
    h, o = 1.0, np.zeros(3)
    z = np.indices((60, 40, 30))[2].astype(np.float32)
    g, bau = z - 15, z - 15.4                                   # Platte, darüber noch 0,4 mm Platz
    X = np.array([[10.0, 20, 15], [50, 20, 15]])
    neu = umlage.zulegen(g, bau, o, h, X, np.array([300.0, 300]), 200.0, X[0])
    zu = (g - neu)[:, 20, 15]
    assert 0.3 < zu[10] < 0.45                                  # bis an den Bauraum, nicht darüber
    assert abs(zu[50]) < 0.05                                   # die ferne Stelle bleibt, die Spitze ist woanders
