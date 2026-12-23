"""Der Rechenlauf als eigener Prozess: schreibt Fortschritt als JSON-Zeilen nach fortschritt.jsonl und die Form von unterwegs in vorschau.json."""
import base64
import json
import os
import sys
import time
import traceback
from pathlib import Path

import numpy as np


def b64(a, typ):
    return base64.b64encode(np.ascontiguousarray(a, typ).tobytes()).decode()


def netz_json(V, F, s=None):
    d = dict(p=b64(V, "<f4"), i=b64(F, "<u4"))
    if s is not None:
        d["s"] = b64(s, "<f4")
    return d


def haut_mit_spannung(bild):
    """Außenhaut des Tetraedernetzes, gekrümmte Dreiecke in vier geteilt."""
    X, E, vm, _ = bild
    f = np.concatenate([E[:, [0, 2, 1]], E[:, [0, 1, 3]], E[:, [1, 2, 3]], E[:, [0, 3, 2]]])
    m = np.concatenate([E[:, [6, 5, 4]], E[:, [4, 8, 7]], E[:, [5, 9, 8]], E[:, [7, 9, 6]]])
    _, i, z = np.unique(np.sort(f, 1), axis=0, return_index=True, return_counts=True)
    f, m = f[i[z == 1]], m[i[z == 1]]
    F = np.concatenate([np.c_[f[:, 0], m[:, 0], m[:, 2]], np.c_[m[:, 0], f[:, 1], m[:, 1]], np.c_[m[:, 2], m[:, 1], f[:, 2]], m])
    k, F = np.unique(F, return_inverse=True)
    F = F.reshape(-1, 3)
    V = X[k]
    if np.einsum("ij,ij->", V[F[:, 0]], np.cross(V[F[:, 1]], V[F[:, 2]])) < 0:
        F = F[:, ::-1]
    return V, F, vm[k]


def main(pfad, ordner, name, stufe, anteil):
    from .. import ablauf, flaeche
    ordner, t0, letzte = Path(ordner), time.time(), [0.0]
    ordner.mkdir(parents=True, exist_ok=True)
    # Eigene Dateien statt der Standardausgabe: die gibt es im Windows-Programm ohne Konsole nicht
    roh = open(ordner / "fortschritt.jsonl", "w", encoding="utf-8", buffering=1)
    sys.stdout = sys.stderr = log = open(ordner / "rechnung.log", "w", encoding="utf-8", errors="replace", buffering=1)
    for fd in (1, 2):
        try:
            os.dup2(log.fileno(), fd)                           # auch, was Bibliotheken ausgeben
        except OSError:
            pass
    nr = [0]

    def sag(**k):
        roh.write(json.dumps({"t": round(time.time() - t0, 1), **k}, ensure_ascii=False) + "\n")

    def ablegen(datei, inhalt):
        tmp = ordner / (datei + ".neu")
        tmp.write_text(json.dumps(inhalt), encoding="utf-8")
        for _ in range(20):                                     # Windows: die Oberfläche liest die Datei vielleicht gerade
            try:
                os.replace(tmp, ordner / datei)
                return
            except PermissionError:
                time.sleep(0.05)

    def vorschau(f, o, h, A):
        if time.time() - letzte[0] < 1.5:
            return
        letzte[0] = time.time()
        s = max(1, int(round((np.prod(f.shape) / 1.2e6)**(1 / 3))))
        f = np.asarray(f, np.float32)[::s, ::s, ::s]
        if not (f < 0).any() or not (f > 0).any():
            return
        V, F = flaeche.dreiecke(np.clip(f, -4 * h * s, 4 * h * s), o, h * s, groesste=False)
        nr[0] += 1
        ablegen("vorschau.json", dict(nr=nr[0], **netz_json(A.global_(V), F)))
        sag(vorschau=nr[0])

    def melde(s):
        sag(text=str(s))
        k = getattr(melde, "kurve", None)
        if k:
            sag(kurve=k)
    try:
        b, bild = ablauf.rechne(pfad, ordner, name, stufe, anteil, melde=melde, phase=lambda n, a: sag(phase=n, anteil=round(float(a), 3)), vorschau=vorschau)
        from ..aufgabe import Aufgabe
        A = Aufgabe(pfad, 50.0)
        V, F, s = haut_mit_spannung(bild)
        ablegen("ergebnisnetz.json", netz_json(A.global_(V), F, s))
        sag(fertig=True, bestanden=b["bestanden"])
        return 0
    except Exception as e:
        traceback.print_exc()
        sag(fehler=f"{e}" or type(e).__name__)
        return 2


if __name__ == "__main__":
    sys.exit(main(*sys.argv[1:5], float(sys.argv[5])))
