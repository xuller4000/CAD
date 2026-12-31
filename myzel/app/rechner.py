# Urheber: Tristan Glas, © 2026
"""Der Rechenlauf als eigener Prozess: schreibt Fortschritt als JSON-Zeilen nach fortschritt.jsonl und die Bilder vom Wachsen nach verlauf/."""
import errno
import json
import os
import subprocess
import sys
import threading
import time
import traceback
from pathlib import Path

from ..ansicht import haut_mit_spannung
from .zeichner import Zeichner, b64


def netz_json(V, F, s=None):
    d = dict(p=b64(V, "<f4"), i=b64(F, "<u4"))
    if s is not None:
        d["s"] = b64(s, "<f4")
    return d


def _haenge_an_myzel():
    """Stirbt Myzel ohne Abschied (Absturz, sofort beendet), rechnet dieser Prozess nicht herrenlos weiter."""
    if os.name == "nt":
        import ctypes
        k = ctypes.windll.kernel32
        k.OpenProcess.restype = ctypes.c_void_p
        h = k.OpenProcess(0x00100000, False, os.getppid())      # SYNCHRONIZE

        def warte():
            if h:
                k.WaitForSingleObject(ctypes.c_void_p(h), 0xFFFFFFFF)
                os._exit(3)
    else:
        eltern = os.getppid()

        def warte():
            while os.getppid() == eltern:
                time.sleep(1)
            import signal
            os.killpg(os.getpgrp(), signal.SIGKILL) if os.getpgrp() == os.getpid() else os._exit(3)     # samt Netzgenerator
    threading.Thread(target=warte, daemon=True).start()


def _bleib_wach():
    """Eine Rechnung über Nacht soll nicht am Ruhezustand hängen bleiben. Endet mit diesem Prozess."""
    try:
        if os.name == "nt":
            import ctypes
            ctypes.windll.kernel32.SetThreadExecutionState(0x80000001)      # dauerhaft, System gebraucht
        elif sys.platform == "darwin":
            subprocess.Popen(["/usr/bin/caffeinate", "-i", "-w", str(os.getpid())], stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    except OSError:
        pass


def main(pfad, ordner, name, stufe, gewicht="leicht"):
    """gewicht: "leicht" für so leicht wie möglich, sonst das Zielgewicht in kg."""
    from .. import ablauf, verschiebung
    _haenge_an_myzel()
    _bleib_wach()
    ordner, t0, schritt = Path(ordner), time.time(), [""]
    ordner.mkdir(parents=True, exist_ok=True)
    # Eigene Dateien statt der Standardausgabe: die gibt es im Windows-Programm ohne Konsole nicht
    roh = open(ordner / "fortschritt.jsonl", "w", encoding="utf-8", buffering=1)
    sys.stdout = sys.stderr = log = open(ordner / "rechnung.log", "w", encoding="utf-8", errors="replace", buffering=1)
    for fd in (1, 2):
        try:
            os.dup2(log.fileno(), fd)                           # auch, was Bibliotheken ausgeben
        except OSError:
            pass
    schloss = threading.Lock()                                  # Rechnung und Zeichner schreiben beide

    def sag(**k):
        with schloss:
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

    def melde(s):
        sag(text=str(s))

    def phase(name, anteil):
        schritt[0] = name
        sag(phase=name, anteil=round(float(anteil), 3))
    zeichner = Zeichner(ordner / "verlauf", sag)
    try:
        b, bild = ablauf.rechne(pfad, ordner, name, stufe, melde=melde, phase=phase,
                                vorschau=lambda f, o, h, A: zeichner.zeige(f, o, h, A, schritt[0]), leicht=gewicht == "leicht", ziel=None if gewicht == "leicht" else float(gewicht))
        from ..aufgabe import Aufgabe
        A = Aufgabe(ordner / "aufgabe_norm.json", 50.0, 1.0)
        V, F, s = haut_mit_spannung(bild)
        netz = netz_json(A.global_(V), F, s)
        if bild[4] is not None:                                 # Knickform je Punkt, größter Ausschlag 1
            k = haut_mit_spannung((*bild[:2], bild[4]))[2] @ A.Q
            netz["k"] = b64(k / max(float((k**2).sum(1).max())**0.5, 1e-30), "<f4")
        ablegen("ergebnisnetz.json", netz)
        try:
            verschiebung.schreibe(ordner)
        except Exception:                                       # das Ergebnis steht schon, die Oberfläche versucht es beim Ansehen noch einmal
            traceback.print_exc()
        zeichner.fertig()
        sag(fertig=True, bestanden=b["bestanden"])
        return 0
    except MemoryError:
        traceback.print_exc()
        sag(fehler="Der Arbeitsspeicher reicht nicht. Andere Programme schließen oder eine gröbere Stufe nehmen.")
        return 2
    except Exception as e:
        traceback.print_exc()
        if isinstance(e, OSError) and e.errno in (errno.ENOSPC, getattr(errno, "EDQUOT", errno.ENOSPC)):
            sag(fehler="Die Festplatte ist voll. Etwas Platz schaffen, dann neu berechnen.")
            return 2
        # Eigene Meldungen sind schon verständlich, alles andere bekommt den Schritt und einen Rat dazu
        eigen = isinstance(e, (ValueError, RuntimeError)) and "myzel" in Path(traceback.extract_tb(e.__traceback__)[-1].filename).parts and str(e)
        sag(fehler=str(e) if eigen else f"Im Schritt „{schritt[0]}“ ging die Rechnung nicht auf. Oft hilft eine feinere Stufe, mehr Bauraum oder eine dickere "
            f"Wand um die Bohrungen. Technisch: {type(e).__name__}, {e}")
        return 2


if __name__ == "__main__":
    sys.exit(main(*sys.argv[1:6]))
