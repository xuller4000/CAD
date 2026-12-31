# Myzel

Myzel lässt aus Bauraum, Lagern und Lasten ein leichtes Bauteil wachsen, so wie ein Pilzgeflecht Stränge dorthin legt, wo es sich lohnt. Heraus kommt ein STEP-Körper aus Freiformflächen mit exakt runden Bohrungen, nachgerechnet mit CalculiX.

```
pip install -r myzel/requirements.txt
python -m myzel                                                      # Oberfläche
python -m myzel myzel/aufgaben/kragarm.json -o ergebnis --stufe standard   # ohne Oberfläche
python -m myzel selbsttest                                           # rechnet das Beispiel durch und prüft alles
```

Der C++-Kern baut sich beim ersten Start selbst. Fehlt ein Compiler (typisch unter Windows), reicht `pip install ziglang`. CalculiX ist freiwillig: Liegt `ccx` im Pfad oder steht sein Ort in der Umgebungsvariable `CCX`, rechnet es den schärfsten Lastfall zur Kontrolle nach. Ohne CalculiX rechnet der eigene Löser (PARDISO, auf dem Mac Accelerate), dieselben Elemente und Randbedingungen.

Im Ergebnisordner liegen STEP, STL, die INP-Dateien für CalculiX, eine JSON mit allen Zahlen und eine HTML-Datei mit drehbarem Modell und Spannungsfarben, die ohne Internet läuft. Der Rückgabewert ist 0, wenn der Nachweis bestanden ist, sonst 1.

`--stufe entwurf` braucht für das Beispiel rund 2 Minuten auf 4 Kernen und zeigt die Richtung. `standard` und `fein` rechnen mit feineren Netzen und mehr Runden.

## Ablauf

| Schritt | Datei | Was passiert |
|---|---|---|
| Nährboden | `naehrboden.py` | Konvexe Optimierung, liefert die Dichteverteilung und eine untere Schranke für die Nachgiebigkeit |
| Lastwege | `lastweg.py` | Topologie auf feinem Gitter (rund 300 000 Zellen), daraus eine glatte Fläche, darauf Wanddicken nach dem Gefälle des Spitzenmaßes. Findet offene Schalen und schlanke Stäbe |
| Keimung | `geflecht.py` | Stränge wachsen entlang der Hauptspannungslinien |
| Topologie | `optimum.py` | SIMP mit MMA, Start aus Nährboden und Geflecht |
| Haut | `haut.py: wachsen` | Material wandert zu heißen Stellen und weg von kalten |
| Strangprüfung | `pruefen.py` | Jeder verdächtige Strang wird gekappt und neu gerechnet. Kostet er weniger Steifigkeit als Masse, fliegt er raus |
| Straken | `haut.py: straken` | Beulen verschwinden, die mittlere Dicke bleibt |
| Formen | `haut.py: formen` | Dicke nach Spannung, als glattes Feld auf der stehenden Fläche |
| Kerbschleife | `kerben.py` | CalculiX misst die Oberfläche, an Kerben wächst Material nach |
| Umlagern | `umlage.py` | Tetraedernetz und adjungierte Rechnung: Material wandert dorthin, wo es die Spitze am stärksten senkt, bis jeder Knoten hält, auch am Bohrungsrand |
| Spitzen (älter) | `spitzen.py` | Ein adjungierter Gradient zeigt, wo Material die letzten Spitzen senkt oder erhöht. Mulden an der Bauraumgrenze werden gestreckt |
| CAD | `flaeche.py` | Bézier-Patches, exakte Zylinderbohrungen, STEP |
| Anlageflächen | `anlage.py` | Lager und Lasten an Flächen, Aufmaß und planer Schnitt |
| Nachweis | `nachweis.py` | C3D10-Netz vom CAD-Körper, mehrere Netzweiten |
| FKM statisch | `fkm.py` | Auslastungsgrad je Knoten nach dem Ablauf der FKM-Richtlinie, Kapitel 3. Mit dem Block `fkm` in der Aufgabe ersetzt er von Mises gegen `sigma_zul` in Formen, Umlagern und Nachweis. Abweichungen zur sicheren Seite stehen am Anfang der Datei |
| Ermüdung | `ermuedung.py` | Ertragbarer Ausschlag je Knoten, angelehnt an den örtlichen FKM-Nachweis. Geht als umgerechnete Spannung in Formen und Umlagern ein |
| Knicken | `knicken.py` | Lineare Beulrechnung am selben Netz. Der kleinste Faktor formt mit, sobald er unter die Vorgabe rutscht |
| Fertigung | `fertigung.py` | Formzwang je Verfahren (Hinterschnitte füllen, Schräge, Gusskehlen, Mindestwand) und die Prüfung am fertigen Körper |
| Kosten | `kosten.py` | Merkmale am fertigen Netz messen, Posten je Verfahren mit Spanne, Kurven über der Stückzahl, Kostenblatt. Jeder Posten mit Quelle oder als Annahme gekennzeichnet |

`ablauf.py` geht vom Nährboden über die Lastwege direkt zum Umlagern. Die Schritte von Keimung bis Kerbschleife sind der ältere Weg mit dickeren Strängen, er springt nur ein, wenn das feine Gitter keine tragende Form liefert. `ablauf.py` leitet auch die Einstellungen aus Bauraumgröße, zulässiger Spannung und Stufe ab. Sehr kleine und sehr große Teile rechnet es auf Normalgröße umskaliert.

## Oberfläche

`app/server.py` ist ein kleiner Webserver, der nur auf 127.0.0.1 hört und jede Anfrage mit einem Sitzungsschlüssel prüft. Die Seite liegt in `app/web`, ohne Fremdbibliotheken. Jeder Rechenlauf ist ein eigener Prozess (`app/rechner.py`), Abbrechen beendet ihn sofort. `app/fenster.py` zeigt die Seite in einem eigenen Programmfenster (pywebview, also WebKit unter macOS und WebView2 unter Windows) und öffnet die Dateidialoge des Systems; ohne pywebview dient der Browser. Nebenher zeichnet `app/zeichner.py` in einem eigenen Faden jede neue Form nach `ergebnis/verlauf`: je Punkt, wie weit die Fläche seit dem vorigen Bild gewandert ist, dazu die Haut weggefallener Stränge und die Gramm dazu und weg. `app/web/aufbau.js` zeigt das live und spielt es später ab. Projekte liegen unter `~/Myzel`. `app/erkennen.py` findet Bohrungen, Langlöcher und offene Nuten im Bauraum, `app/pruefung.py` prüft die Eingaben, darunter ob die Lager das Teil überhaupt halten.

## Fertiges Programm bauen

`pip install -r paket/requirements.txt` und `python paket/bauen.py` legen das Paket für das eigene System nach `dist/`, am Mac als DMG. Auf GitHub baut `.github/workflows/pakete.yml` Windows, macOS (Apple Silicon und Intel) und Linux und lässt jedes fertige Programm einmal komplett rechnen.

## Aufgabe beschreiben

Vorlage ist `aufgaben/kragarm.json`. Einheiten: mm, N, MPa, kg/mm³. Der Bauraum kommt als STEP oder geschlossene STL und enthält die Bohrungen schon. `anschluesse` kennt die Typen `lager` (alle Verschiebungen fest, Drehung um die Bohrungsachse frei), `last` und `frei`. `"dreht": false` spannt ein Lager fest ein. `sitz` ist die Bettung zwischen Bohrung und Lager in N/mm³: 50000 entspricht etwa einem 5 mm dicken Stahlring, ohne Angabe ist der Sitz starr. `fase` 0 lässt die Kante scharf, `stirn` hält den Raum über der Ringfläche frei: `[Rand, Radius, Steigung]`. Mit `wand` legst du die Mindestwanddicke des Auges fest. Mit `"form": "flaeche"` sitzt ein Lager oder eine Last an einer Fläche des Bauraums: `mitte` ist ein Punkt darauf, `achse` die Normale nach außen, `radius` begrenzt auf einen Kreis (`null` = ganze Fläche), `wand` ist die Dicke der Auflage, `laenge` entfällt. Solche Lager sind fest eingespannt. An Flächen gibt es zwei weitere Typen: `behalten` lässt dort Material der Dicke `wand` stehen, `sperre` hält den Raum davor auf den Abstand `wand` frei. Im Lastfall wählt `kopplung`, wie die Kraft hineingeht: `"starr"` (kinematisch), `"verteilt"` (nach Fläche gewichtet, wie RBE3) oder ohne Angabe über `sitz`. Unter `sperrzonen_loeschen` lassen sich Durchgangslöcher im Bauraum schließen, die nicht frei bleiben müssen.

Stellschrauben stehen in `lauf.VOREINSTELLUNG` und `feinform.FEIN`, auf der Kommandozeile gehen sie als JSON hinein: `--fein '{"kerbziel": 200}'`.

Für deutlich niedrigere Spannungen reicht es nicht, nur `spitze` zu senken: Die Topologie muss mehr Masse bekommen. Ein brauchbarer Startpunkt für 233 MPa am Querlenker (dort in Teilläufen gerechnet, nicht als ein Durchlauf geprüft): `--grob '{"masse": 3.8, "p99": 150}'` und `--fein '{"ziele": [147, 122], "kerbziel": 138, "grenze": 195, "spitze": 233, "spitzen": {"tempo": 0.9, "breit_q": 0.96}}'`. `masse` gehört zum Bauteil und muss angepasst werden.

Mit `"fkm": {"an": true}` gilt statt `sigma_zul` der statische FKM-Nachweis. Dazu gehören wahlweise `"selten"` (Höchstlast selten), `"js"` (Lastfaktor), `"kp"` (plastische Formzahl) und `"jges"` (Gesamtsicherheit von Hand). Schadensfolgen und Gussprüfung stehen im Block `ermuedung`: `"folgen"` hoch, mittel oder gering und `"geprueft"` nein, ja oder hochwertig. Der Werkstoff braucht `"gruppe"`, `"Rp"`, `"Rm"` und `"A"` in Prozent.

Für schwingende Lasten bekommt der Lastfall `"R"` (kleinste durch größte Last, also 0 für schwellend und -1 für wechselnd) und wahlweise `"spiele"`; ohne Angabe ist dauerfest gemeint. Der Werkstoff braucht dann `"gruppe"` und `"Rm"`. `"knicken": 3` fordert den dreifachen Abstand zur Knicklast. `"fertigung": {"verfahren": "sandguss"}` schaltet den Formzwang ein, dazu wahlweise `zug` (Richtung oder `"x"`, `"y"`, `"z"`), `wand`, `radius`, `schraege` und `oeffnung` (kleinste lichte Weite von Taschen und Fenstern).

## Grenzen

- Statik, linear-elastisch. Kontakt und Plastifizieren kommen nicht vor.
- FKM statisch und Ermüdung folgen der Richtlinie im Aufbau, ersetzen sie aber nicht. Die Beiwerte sind aus Zweitquellen (winLIFE FKM QUICKCHECK, Schlecht). Eigenspannungen und Schweißnähte fehlen, die Kennwerte der Druckwerkstoffe stammen aus Veröffentlichungen.
- Knicken wird an der idealen Form gerechnet. Krumm gewachsene Stäbe tragen weniger, deshalb die 3 als Voreinstellung.
- Bei der Fertigung zählen geometrische Regeln. Ob die Form sauber füllt und lunkerfrei erstarrt, zeigt nur eine Gießsimulation oder der erste Abguss.
- Bei starrem Sitz zählt die Spannung ab 3 mm Abstand zur Bohrung, direkt am Rand entstehen Spitzen ohne Aussage. Mit elastischem Sitz (`sitz`) zählt jeder Knoten bis an den Bohrungsrand. Zusätzlich muss das Maximum in diesem Bereich unter `spitze` bleiben (Standard 350 MPa, die Streckgrenze von EN-GJS-450-18). Beide Grenzen gehören zum Werkstoff, bei anderem Material also `grenze` und `spitze` anpassen.
- Auf einem einzelnen groben Netz kann ein Ausreißer auftauchen. Maßgebend ist die feinste Stufe, immer mit der nächstgröberen vergleichen.
- Glieder unter etwa 5 mm Dicke werden aufgedickt.
