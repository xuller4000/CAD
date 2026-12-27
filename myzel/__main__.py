# Urheber: Tristan Glas, © 2026
"""python -m myzel              öffnet die Oberfläche
python -m myzel teil.step      öffnet die Oberfläche mit diesem Bauraum
python -m myzel aufgabe.json  rechnet ohne Oberfläche"""
import json
import multiprocessing
import sys
import time
from pathlib import Path


def _oberflaeche(a):
    from .app import server
    server.starte(a.port, not a.ohne_fenster, a.projekte, 0 if a.ohne_fenster else 200, a.aufgabe)
    return 0


def _rechnen(a):
    ordner, name, t0 = Path(a.ordner), a.name or Path(a.aufgabe).stem, time.time()

    def melde(s):
        print(f"{time.time() - t0:6.0f} s  {s}", flush=True)
    if a.fein or a.grob:                                        # eigene Stellschrauben statt einer Stufe
        from . import ansicht, feinform
        e = feinform.alles(a.aufgabe, ordner, name, melde=melde, grob=json.loads(a.grob or "{}"), **json.loads(a.fein or "{}"))
        b = e["bericht"]
        ansicht.aus_nachweis(ordner / f"{name}.html", b, e["bild"], name)
    else:
        from . import ablauf
        b, _ = ablauf.rechne(a.aufgabe, ordner, name, a.stufe, a.anteil, melde=melde, leicht=a.leicht, ziel=a.ziel)
    n, spitze = b["nachweis"][-1], max(x["max"] for x in b["nachweis"])
    st = int(b["grenze"] < 100 or not b["bestanden"])           # knapp daneben muss man auch sehen
    melde(f"{'BESTANDEN' if b['bestanden'] else 'NICHT BESTANDEN'}: {b['masse']:.3f} kg, P99 {n['p99']:.0f} von {b['grenze']:.0f} MPa, "
          f"Spitze {spitze:.{st}f}{f' von %.{st}f' % b['spitze'] if b['spitze'] else ''} MPa"
          f"{' an Bohrung ' + b['stelle'] if b.get('stelle') and not b['bestanden'] else ''}. Ergebnisse in {ordner}")
    if b.get("voll"):
        melde(f"Auch der volle Bauraum käme auf {b['voll']['max']:.0f} MPa{' an Bohrung ' + b['voll']['stelle'] if b['voll']['stelle'] else ''}: "
              "Dort fehlt Platz, oder die Last ist zu groß.")
    return 0 if b["bestanden"] else 1


def main(argv=None):
    import argparse
    argv = sys.argv[1:] if argv is None else argv
    for s in (sys.stdout, sys.stderr):
        if s is not None and hasattr(s, "reconfigure"):
            s.reconfigure(encoding="utf-8", errors="replace")
    if argv[:1] == ["rechner"]:                                 # so startet die Oberfläche ihren Rechenprozess
        from .app import rechner
        return rechner.main(*argv[1:6])
    if argv[:1] == ["selbsttest"]:
        from .app import selbsttest
        return selbsttest.main(argv[1:])
    if argv[:1] == ["fenstertest"]:
        from .app import fenster
        return fenster.probe(argv[1:])
    p = argparse.ArgumentParser(prog="myzel", description="Lässt aus Bauraum, Lagern und Lasten ein leichtes Bauteil wachsen. Ohne Aufgabe startet die Oberfläche.")
    p.add_argument("aufgabe", nargs="?", help="JSON-Datei mit Bauraum, Werkstoff, Anschlüssen und Lasten. Eine STEP-, STL- oder Mycel-Datei öffnet die Oberfläche")
    p.add_argument("-o", "--ordner", default="ergebnis")
    p.add_argument("--name", help="Dateiname der Ergebnisse (Standard: Name der Aufgabe)")
    p.add_argument("--stufe", choices=("entwurf", "standard", "fein"), default="standard")
    p.add_argument("--anteil", type=float, default=0.2, help="Startmasse als Anteil des vollen Bauraums")
    p.add_argument("--ziel", type=float, help="Zielgewicht in kg. Reicht es nicht, wird das Teil so leicht, wie es hält")
    p.add_argument("--leicht", action="store_true", help="mehrere Anfänge durchsuchen, mit dem leichtesten weiterrechnen")
    p.add_argument("--fein", help='Einstellungen aus feinform.FEIN als JSON, z. B. \'{"kerbziel": 200}\'. Ersetzt --stufe')
    p.add_argument("--grob", help="Einstellungen aus lauf.VOREINSTELLUNG als JSON. Ersetzt --stufe")
    p.add_argument("--port", type=int, default=0, help="Oberfläche: fester Port")
    p.add_argument("--projekte", help="Oberfläche: Projektordner statt ~/Myzel")
    p.add_argument("--ohne-fenster", action="store_true", help="Oberfläche: nur Server, Adresse steht in der Ausgabe")
    a = p.parse_args(argv)
    return _rechnen(a) if a.aufgabe and Path(a.aufgabe).suffix.lower() not in (".step", ".stp", ".stl", ".mycel") else _oberflaeche(a)


if __name__ == "__main__":
    multiprocessing.freeze_support()
    sys.exit(main())
