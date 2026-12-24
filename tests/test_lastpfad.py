"""Kein Glättungsschritt darf einen tragenden Strang kosten."""
from pathlib import Path

import numpy as np
import pytest

from myzel import feinform, haut
from myzel.aufgabe import Aufgabe

AUFGABE = Path(feinform.__file__).parent / "aufgaben" / "kragarm.json"


@pytest.fixture(scope="module")
def voll():
    auf = Aufgabe(str(AUFGABE), 4.0)
    haut.vorbereiten(auf)
    return auf, np.maximum(auf.f_bau, -auf.f_loch).astype(np.float32)


def scheibe_raus(auf, f):
    """Mitte des Bauteils quer zur längsten Seite durchtrennt."""
    f, i = f.copy(), int(np.argmax(auf.n))
    s = [slice(None)] * 3
    s[i] = slice(auf.n[i] // 2 - 2, auf.n[i] // 2 + 2)
    f[tuple(s)] = 6.0
    return f


def test_riss_treibt_die_nachgiebigkeit(voll):
    auf, f = voll
    heil, gerissen = feinform.nachgiebigkeit(auf, f), feinform.nachgiebigkeit(auf, scheibe_raus(auf, f))
    assert heil > 0
    assert not 0 < gerissen < 1.2 * heil


def test_glaettung_die_reisst_wird_verworfen(voll, monkeypatch):
    auf, f = voll
    z = f, -auf.f_loch, auf.f_bau, auf.g0 + auf.h / 2, auf.h
    staerken = []

    def glaetten(a, z, staerke, melde):
        staerken.append(staerke)
        return (scheibe_raus(auf, z[0]) if staerke > 0.9 else z[0], *z[1:])
    monkeypatch.setattr(feinform, "_nachstraken", glaetten)
    g = feinform.nachstraken(auf, z, melde=lambda *_: None)[0]
    assert staerken == [2.0, 1.0, 0.5]
    assert np.array_equal(g, f)


def test_hilft_kein_glaetten_wird_die_form_dicker(voll, monkeypatch):
    auf, f = voll
    d = np.maximum(f + 6, auf.f_bau).astype(np.float32)         # rundum 6 mm dünner als der Bauraum, damit Platz zum Zulegen ist
    d = np.where(auf.f_fest < 0, f, d)

    def glaetten(a, z, staerke, melde):
        return (scheibe_raus(auf, z[0]) if z[0].min() > d.min() - 0.7 else z[0], *z[1:])
    monkeypatch.setattr(feinform, "_nachstraken", glaetten)
    texte = []
    g = feinform.nachstraken(auf, (d, -auf.f_loch, auf.f_bau, auf.g0 + auf.h / 2, auf.h), melde=texte.append)[0]
    assert sum("mm dicker" in t for t in texte) == 1            # 0,4 mm genügen noch nicht, 0,8 mm schon
    assert (g < 0).sum() > (d < 0).sum()
    assert (g >= auf.f_bau - 1e-4).all()


def test_spitze_wird_der_bohrung_zugeordnet(voll):
    from myzel.ablauf import bohrung_bei
    auf, _ = voll
    for a in auf.anschluesse:
        assert bohrung_bei(auf, a.p + a.R * a.t + 0.49 * a.L * a.a) == a.name
        assert bohrung_bei(auf, a.p + (a.R + 8) * a.t) is None
