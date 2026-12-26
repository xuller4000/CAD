# Urheber: Tristan Glas, © 2026
"""Startet das ausgepackte Programm mit "fenstertest" und macht unterwegs Bildschirmfotos (nur im Bauplan auf GitHub).

python paket/fensterprobe.py PROGRAMM AUSGEPACKT ZIELORDNER
"""
import subprocess
import sys
import time
from pathlib import Path


def main(programm, ausgepackt, ziel):
    ziel = Path(ziel)
    ziel.mkdir(parents=True, exist_ok=True)
    if sys.platform == "win32":                                 # wie nach dem Laden im Browser: jede Datei trägt den Herkunftsvermerk
        for q in Path(ausgepackt).rglob("*"):
            if q.suffix in (".dll", ".exe"):
                Path(f"{q}:Zone.Identifier").write_text("[ZoneTransfer]\nZoneId=3\n")
    p, t0 = subprocess.Popen([programm, "fenstertest", str(ziel)]), time.time()
    offen = ["start", "mac", "macdunkel", "macvoll", "dialog", "stoffe", "rechnet", "fehler"]
    while p.poll() is None and time.time() - t0 < 300:
        for n in [n for n in offen if (ziel / f"{n}.bereit").exists()]:
            offen.remove(n)
            time.sleep(1)
            try:
                from PIL import ImageGrab
                ImageGrab.grab().save(ziel / f"{n}.png")
            except Exception as e:                              # nur zum Ansehen, kein Prüfpunkt
                print("Kein Bildschirmfoto:", e)
        time.sleep(0.2)
    haengt = p.poll() is None
    if haengt:
        p.kill()
    if sys.platform == "darwin":                                # fragt macOS nach dem lokalen Netzwerk, steht hier, warum
        r = subprocess.run(["log", "show", "--last", "4m", "--style", "compact", "--predicate",
                            '(eventMessage CONTAINS[c] "local network" OR eventMessage CONTAINS[c] "localnetwork") AND (eventMessage CONTAINS[c] "myzel" OR process == "Myzel" OR process == "com.apple.WebKit.Networking")'], capture_output=True, text=True)
        print("\n".join(z[:400] for z in r.stdout.splitlines()[:40]))
    log = ziel / "fenstertest.log"
    text = log.read_text(encoding="utf-8") if log.exists() else "kein Protokoll"
    sys.stdout.reconfigure(encoding="utf-8")
    print(text, "\nRückgabe", p.wait(), "(hing)" if haengt else "")
    return 0 if not haengt and p.returncode == 0 and "ALLES IN ORDNUNG" in text else 1


if __name__ == "__main__":
    sys.exit(main(*sys.argv[1:]))
