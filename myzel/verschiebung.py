# Urheber: Tristan Glas, © 2026
"""Verschiebung an jeder Stelle der Oberfläche, je Lastfall, im Koordinatensystem des Bauraums.

Gerechnet wird auf dem Netz des letzten Nachweises. Es steht in der Input-Datei des Ergebnisses, darum geht das auch für Projekte aus früheren
Versionen. Das Lager hält seinen Bezugspunkt fest, alle Werte zählen also gegenüber den Lagern."""
import base64
import json
import os
from pathlib import Path

import numpy as np

from . import ansicht, direkt, femdatei

DATEI = "verschiebung.json"


def rechne(X, T, satz, auf, lasten=None):
    """(V, F, Fälle): Punkte und Dreiecke der Oberfläche in den Achsen des Bauraums, je Fall name, u (n, 3) und die Bewegung des Lastpunkts."""
    lasten = auf.nachweise if lasten is None else lasten
    V, F, k = ansicht.haut_mit_spannung((X, T, np.arange(len(X))))
    voll = [None] * len(lasten)

    def dabei(i, y):
        voll[i] = y.verschiebung(lasten[i])
    direkt.loese(X, T, satz, auf, lasten, dabei)
    faelle = [dict(name=l["name"], u=u[k] @ auf.Q, punkt=auf.global_(np.asarray(l["p"], float)), am_punkt=np.asarray(q) @ auf.Q) for l, (u, q) in zip(lasten, voll)]
    return auf.global_(V), F, faelle


def schreibe(ordner):
    """Legt die Verschiebungen neben das Ergebnis. Rückgabe: Pfad."""
    ordner = Path(ordner)
    V, F, faelle = rechne(*femdatei.aus_ergebnis(ordner))
    b = lambda a, t: base64.b64encode(np.ascontiguousarray(a, t).tobytes()).decode()  # noqa: E731
    d = dict(p=b(V, "<f4"), i=b(F, "<u4"), faelle=[dict(name=f["name"], u=b(f["u"], "<f4"), punkt=f["punkt"].tolist(), am_punkt=f["am_punkt"].tolist()) for f in faelle])
    neu = ordner / (DATEI + ".neu")
    neu.write_text(json.dumps(d), encoding="utf-8")
    os.replace(neu, ordner / DATEI)
    return ordner / DATEI
