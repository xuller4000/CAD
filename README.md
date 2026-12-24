# Myzel

Myzel lässt aus Bauraum, Lagern und Lasten ein möglichst leichtes Bauteil wachsen. Heraus kommt ein STEP-Körper mit glatten Freiformflächen und exakt runden Bohrungen, samt Festigkeitsnachweis. Alles rechnet lokal auf dem eigenen Rechner.

![Oberfläche mit Ergebnis](paket/bild.png)

## Herunterladen und starten

Fertige Programme liegen unter [Releases](../../releases). Solange dort nichts steht: unter [Actions, Pakete](../../actions/workflows/pakete.yml) den obersten grünen Lauf öffnen und unten bei Artifacts das passende ZIP laden (dafür muss man bei GitHub angemeldet sein).

| System | Datei | Starten |
|---|---|---|
| Windows 10/11 | `Myzel-Windows-x64.zip` | Entpacken, `Myzel.exe` doppelklicken. Bei der blauen SmartScreen-Meldung: Weitere Informationen, Trotzdem ausführen |
| Mac mit M-Chip | `Myzel-macOS-AppleSilicon.zip` | Entpacken, `Myzel.app` öffnen. Blockt macOS: Systemeinstellungen, Datenschutz & Sicherheit, „Dennoch öffnen“ |
| Mac mit Intel | `Myzel-macOS-Intel.zip` | wie oben |
| Linux | `Myzel-Linux-x64.zip` | Entpacken, `./Myzel/Myzel` |

Die Warnungen kommen, weil die Programme nicht mit einem gekauften Zertifikat signiert sind. macOS schreibt dabei, es könne nicht prüfen, ob Myzel frei von Schadsoftware ist: „Fertig“ klicken, dann wie beschrieben freigeben.

Unter Windows und macOS ist Myzel ein eigenes Programmfenster, unter Linux öffnet es sich im Browser.

## Aus dem Quelltext

Oben auf „Code, Download ZIP“ klicken, entpacken, im Ordner ein Terminal öffnen (Python 3.10 bis 3.13):

```
pip install -r myzel/requirements.txt
python -m myzel
```

## Bedienung

1. **Bauraum** als STEP oder STL laden. Er muss die Bohrungen für Lager und Schrauben schon enthalten.
2. **Anschlüsse**: Bohrung anklicken, Lager (drehbar oder fest eingespannt), Last oder frei wählen.
3. **Lasten**: Kraft und Moment eintragen, bei Bedarf mehrere Lastfälle.
4. **Werkstoff** wählen oder eigene Werte eingeben, dazu die zulässige Spannung.
5. **Rechnen**: Entwurf, Standard oder Fein. Das Teil wächst sichtbar mit: Grün ist, was gerade dazukommt, Rot, was wegfällt. Über die Zeitleiste lässt sich jeder Schritt zurückholen, auch später im Ergebnis unter „Aufbau“.
6. **Ergebnis**: Masse, Spannungen, Verschiebung und die Dateien (STEP, STL, INP für CalculiX, 3D-Bericht).

Gerechnet wird statisch und linear-elastisch. Ermüdung, Knicken und Gießbarkeit prüft Myzel nicht, der Nachweis für ein echtes Bauteil gehört in fachkundige Hände.

Wie der Rechenkern arbeitet, steht in [myzel/README.md](myzel/README.md).
