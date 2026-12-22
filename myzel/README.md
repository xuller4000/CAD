# Myzel

Myzel lässt aus Bauraum, Lagern und Lasten ein leichtes Bauteil wachsen, so wie ein Pilzgeflecht Stränge dorthin legt, wo es sich lohnt. Heraus kommt ein STEP-Körper aus Freiformflächen mit exakt runden Bohrungen, nachgerechnet mit CalculiX.

```
pip install -r myzel/requirements.txt
python -m myzel myzel/aufgaben/kragarm.json -o ergebnis
```

Der C++-Kern baut sich beim ersten Start selbst. Fehlt ein Compiler (typisch unter Windows), reicht `pip install ziglang`. CalculiX muss als `ccx` im Pfad liegen, sonst den Pfad in die Umgebungsvariable `CCX` schreiben.

Im Ergebnisordner liegen STEP, STL, eine JSON mit allen Zahlen und eine HTML-Datei mit drehbarem Modell und Spannungsfarben, die ohne Internet läuft. Der Rückgabewert ist 0, wenn der Nachweis bestanden ist, sonst 1.

## Ablauf

| Schritt | Datei | Was passiert |
|---|---|---|
| Nährboden | `naehrboden.py` | Konvexe Optimierung, liefert die Dichteverteilung und eine untere Schranke für die Nachgiebigkeit |
| Keimung | `geflecht.py` | Stränge wachsen entlang der Hauptspannungslinien |
| Topologie | `optimum.py` | SIMP mit MMA, Start aus Nährboden und Geflecht |
| Haut | `haut.py: wachsen` | Material wandert zu heißen Stellen und weg von kalten |
| Strangprüfung | `pruefen.py` | Jeder verdächtige Strang wird gekappt und neu gerechnet. Kostet er weniger Steifigkeit als Masse, fliegt er raus |
| Straken | `haut.py: straken` | Beulen verschwinden, die mittlere Dicke bleibt |
| Formen | `haut.py: formen` | Dicke nach Spannung, als glattes Feld auf der stehenden Fläche |
| Kerbschleife | `kerben.py` | CalculiX misst die Oberfläche, an Kerben wächst Material nach |
| Spitzen | `spitzen.py` | Ein adjungierter Gradient zeigt, wo Material die letzten Spitzen senkt oder erhöht. Mulden an der Bauraumgrenze werden gestreckt |
| CAD | `flaeche.py` | Bézier-Patches, exakte Zylinderbohrungen, STEP |
| Nachweis | `nachweis.py` | C3D10-Netz vom CAD-Körper, mehrere Netzweiten |

## Aufgabe beschreiben

Vorlage ist `aufgaben/kragarm.json`. Einheiten: mm, N, MPa, kg/mm³. Der Bauraum kommt als STEP oder geschlossene STL und muss die Bohrungen schon enthalten. `anschluesse` kennt die Typen `lager` (alle Verschiebungen fest, Drehung um die Bohrungsachse frei), `last` und `frei`. Mit `wand` legst du die Mindestwanddicke des Auges fest. Unter `sperrzonen_loeschen` lassen sich Durchgangslöcher im Bauraum schließen, die nicht frei bleiben müssen.

Stellschrauben stehen in `lauf.VOREINSTELLUNG` und `feinform.FEIN`, auf der Kommandozeile gehen sie als JSON hinein: `--fein '{"kerbziel": 200}'`.

Für deutlich niedrigere Spannungen reicht es nicht, nur `spitze` zu senken: Die Topologie muss mehr Masse bekommen. Ein brauchbarer Startpunkt für 233 MPa am Querlenker (dort in Teilläufen gerechnet, nicht als ein Durchlauf geprüft): `--grob '{"masse": 3.8, "p99": 150}'` und `--fein '{"ziele": [147, 122], "kerbziel": 138, "grenze": 195, "spitze": 233, "spitzen": {"tempo": 0.9, "breit_q": 0.96}}'`. `masse` gehört zum Bauteil und muss angepasst werden.

## Grenzen

- Statik, linear-elastisch. Beulen, Ermüdung und Gießbarkeit (Entformung, Kerne) prüft das Programm nicht.
- Bewertet wird das 99-%-Quantil der Vergleichsspannung ab 3 mm Abstand zu den Bohrungen. Die Bohrungen sind starr gekoppelt, direkt am Rand entstehen dadurch Spitzen ohne Aussage. Zusätzlich muss das Maximum in diesem Bereich unter `spitze` bleiben (Standard 350 MPa, die Streckgrenze von EN-GJS-450-18). Beide Grenzen gehören zum Werkstoff, bei anderem Material also `grenze` und `spitze` anpassen.
- Auf einem einzelnen groben Netz kann ein Ausreißer auftauchen. Maßgebend ist die feinste Stufe, immer mit der nächstgröberen vergleichen.
- Glieder unter etwa 5 mm Dicke werden aufgedickt.
