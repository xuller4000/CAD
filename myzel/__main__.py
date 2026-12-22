"""python -m myzel aufgabe.json -o ergebnis"""
import argparse
import json
import sys
import time
from pathlib import Path


def main():
    p = argparse.ArgumentParser(prog="myzel", description="Lässt aus Bauraum, Lagern und Lasten ein leichtes Bauteil wachsen.")
    p.add_argument("aufgabe", help="JSON-Datei mit Bauraum, Werkstoff, Anschlüssen und Lasten")
    p.add_argument("-o", "--ordner", default="ergebnis")
    p.add_argument("--name", help="Dateiname der Ergebnisse (Standard: Name der Aufgabe)")
    p.add_argument("--fein", default="{}", help='Einstellungen aus feinform.FEIN als JSON, z. B. \'{"kerbziel": 200}\'')
    p.add_argument("--grob", default="{}", help="Einstellungen aus lauf.VOREINSTELLUNG als JSON")
    a = p.parse_args()
    from . import ansicht, feinform
    ordner = Path(a.ordner)
    ordner.mkdir(parents=True, exist_ok=True)
    name, t0 = a.name or Path(a.aufgabe).stem, time.time()

    def melde(s):
        print(f"{time.time() - t0:6.0f} s  {s}", flush=True)
    e = feinform.alles(a.aufgabe, ordner, name, melde=melde, grob=json.loads(a.grob), **json.loads(a.fein))
    b = e["bericht"]
    ansicht.aus_nachweis(ordner / f"{name}.html", b, e["bild"], name)
    n = b["nachweis"][-1]
    melde(f"{'BESTANDEN' if b['bestanden'] else 'NICHT BESTANDEN'}: {b['masse']:.3f} kg, P99 {n['p99']:.0f} von {b['grenze']:.0f} MPa, "
          f"Spitze {n['max']:.0f}{' von %.0f' % b['spitze'] if b['spitze'] else ''} MPa. "
          f"Ergebnisse in {ordner}")
    return 0 if b["bestanden"] else 1


if __name__ == "__main__":
    sys.exit(main())
