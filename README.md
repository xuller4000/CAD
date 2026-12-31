# Myzel

Myzel lässt aus Bauraum, Lagern und Lasten ein möglichst leichtes Bauteil wachsen. Heraus kommt ein STEP-Körper mit glatten Freiformflächen und exakt runden Bohrungen, samt Festigkeitsnachweis. Alles rechnet lokal auf dem eigenen Rechner.

![Oberfläche mit Ergebnis](paket/bild.png)

## Herunterladen und starten

Fertige Programme liegen unter [Releases](../../releases). Solange dort nichts steht: unter [Actions, Pakete](../../actions/workflows/pakete.yml) den obersten grünen Lauf öffnen und unten bei Artifacts das passende Paket laden (dafür muss man bei GitHub angemeldet sein).

| System | Datei | Starten |
|---|---|---|
| Windows 10/11 | `Myzel-Windows-x64.zip` | Entpacken, `Myzel.exe` doppelklicken. Bei der blauen SmartScreen-Meldung: Weitere Informationen, Trotzdem ausführen |
| Mac mit M-Chip | `Myzel-macOS-AppleSilicon.dmg` | Öffnen, Myzel auf „Programme“ ziehen, von dort starten. Blockt macOS: Systemeinstellungen, Datenschutz & Sicherheit, „Dennoch öffnen“ |
| Mac mit Intel | `Myzel-macOS-Intel.dmg` | wie oben |
| Linux | `Myzel-Linux-x64.zip` | Entpacken, `./Myzel/Myzel` |

Die Warnungen kommen, weil die Programme nicht mit einem gekauften Zertifikat signiert sind. macOS schreibt dabei, es könne nicht prüfen, ob Myzel frei von Schadsoftware ist: „Fertig“ klicken, dann wie beschrieben freigeben.

Unter Windows und macOS ist Myzel ein eigenes Programmfenster, unter Linux öffnet es sich im Browser. Am Mac gehören die Menüleiste mit Kurzbefehlen (⌘1 bis ⌘8 für die Seiten, ⌘R rechnet), „Öffnen mit“ im Finder, das Ablegen auf dem Dock-Symbol und der Fortschritt im Dock dazu.

## Aus dem Quelltext

Oben auf „Code, Download ZIP“ klicken, entpacken, im Ordner ein Terminal öffnen (Python 3.10 bis 3.13):

```
pip install -r myzel/requirements.txt
python -m myzel
```

## Bedienung

1. **Bauraum** als STEP oder STL laden. Bohrungen für Lager und Schrauben gehören schon hinein, nötig sind sie nicht.
2. **Anschlüsse**: Im Bild eine Bohrung oder eine beliebige Fläche antippen und sagen, ob dort ein Lager sitzt (hier wird das Teil festgehalten) oder die Last angreift. Bei Flächen zählt die ganze Fläche oder ein Kreis um den angeklickten Punkt. Mit **Behalten** bleibt eine Fläche am Bauteil stehen, auch wenn sie nichts trägt; Myzel bindet sie an. **Freihalten** macht das Gegenteil: Vor der Fläche bleibt der Raum im angegebenen Abstand leer, nur die Ringe und Auflagen der Anschlüsse gehen vor. Bohrungen können auch nur frei bleiben. Der Ring um eine Bohrung ist so dünn, wie Verfahren und Durchmesser es erlauben, und wächst dort, wo er mehr trägt. Eine eigene Mindestwand geht vor. Mit **Ring aussparen** bleiben nur zwei Bunde und Stege dazwischen stehen, die Bohrung behält Länge und Maß. Das Lager liegt dann nur noch auf einem Teil der Fläche an (nicht bei Verfahren mit geteilter Form). Ein Klick auf die Zeile zeigt Einzelheiten wie Wandstärke und feste Einspannung.
3. **Lasten**: Wirken mehrere Kräfte gleichzeitig, gehören sie in einen Lastfall. Mehrere Lastfälle an derselben Stelle fragt Myzel vor dem Rechnen ab und fasst sie auf Wunsch zusammen. Mit „An Fläche koppeln“ und einem Klick im Bild hängt die Last an einer Fläche oder Bohrung, auch an mehreren; Striche zeigen die Kopplung. Der Angriffspunkt liegt in ihrer Mitte oder frei, auch neben dem Teil, und lässt sich im Bild anklicken. Größe der Kraft eintragen, die Richtung als Achse, über Winkel oder mit Anteilen. Mit „Richtung an Fläche ausrichten“ und einem Klick im Bild entsteht ein eigenes Koordinatensystem: Z zeigt aus der Fläche heraus (bei Bohrungen längs der Achse), X läuft an der längsten Kante entlang. Das System lässt sich drehen, an einer Linie zwischen zwei Anschlüssen ausrichten und für mehrere Lastfälle benutzen. An Flächen verteilt sich die Kraft nach Fläche (verteilte Kopplung) oder die Stelle folgt dem Angriffspunkt als starrer Körper (kinematische Kopplung). Momente liegen zugeklappt unter „Erweitert“. Mehrere Lastfälle wirken nacheinander, das Teil muss jeden aushalten. Was in Wirklichkeit zugleich wirkt, gehört in einen Lastfall; „Zu einer Last zusammenfassen“ macht das.
4. **Werkstoff** aus der Datenbank nehmen oder eigene Werte eingeben, dann den Nachweis wählen: eigene Sicherheit oder FKM. Vorausgewählt ist nichts. Der Sicherheitsfaktor beginnt bei 1,5 gegen die Streckgrenze, die zulässige Spannung rechnet Myzel daraus aus. Die Knicksicherheit beginnt bei 3. Beide lassen sich ändern.
5. **Fertigung**: Verfahren wählen. Mindestwand, Radien, Formschräge und die kleinste Öffnung sind vorbelegt und lassen sich überschreiben. Beim Sandguss bleiben Öffnungen unter 19 mm zu, Taschen werden höchstens so tief wie breit (im Unterkasten das 1,5-Fache), und Stäbe sind dicker als Wände, weil sie von allen Seiten abkühlen. Bei Sandguss, Kokillenguss und Feinguss sind benachbarte Querschnitte höchstens doppelt so dick; was darüber hinausgeht, läuft mit 1 : 4 aus. Im Feinguss kommen Bohrungen ab 5 mm Restweite schon aus der Form, solange sie höchstens viermal so tief sind (bei Aluminium und Kupfer fünfmal). Beim Fräsen mit 3 Achsen entstehen Taschen mit senkrechten Wänden und ebenen Böden.
6. **Rechnen**: Entwurf, Standard oder Fein. „So leicht wie möglich“ sucht von drei Anfängen aus und rechnet mit dem leichtesten weiter; das kostet dreimal die Suche. Danach lässt Myzel schwach ausgelastete Streben an der Mindestwand probeweise weg und behält das nur, wenn das Teil dadurch leichter wird. Danach rücken die Streben auf ihre Kraftlinie: Läuft die Kraft neben der Achse, wird eine Strebe gebogen, eine Seite ist voll belastet und die andere kaum. Auch die Form wird auf zwei Arten geglättet und die leichtere genommen, die hält. Dass es nirgends noch ein leichteres Teil gibt, kann keine Suche dieser Art beweisen. Mit „Zielgewicht“ wird das Teil so schwer wie eingetragen und nutzt das Material für möglichst wenig Spannung. Hält es mit dieser Masse nicht, nimmt Myzel das leichteste Teil, das hält, und sagt das im Ergebnis. Das Teil wächst sichtbar mit: Grün ist, was gerade dazukommt, Rot, was wegfällt. Über die Zeitleiste lässt sich jeder Schritt zurückholen, auch später im Ergebnis unter „Aufbau“. Danach nimmt Myzel Huggel, Riefen und ausgefranste Kanten aus der Fläche und legt weich nach, bis wieder alles hält. Zum Schluss prüft es die Form (außer beim Entwurf) auf drei Netzen und legt nur dort Zehntel nach, wo eines davon noch zu viel zeigt. Was Myzel dabei im Einzelnen tut, steht im Protokoll: am Mac in der Menüleiste unter „Hilfe“, sonst auf der Seite „Rechnen“.
7. **Ergebnis**: Masse, Auslastung auf Festigkeit, Ermüdung und Knicken, die Prüfungen des Verfahrens und die Dateien (STEP, STL, 3D-Bericht, FKM-Bericht als PDF und das fertige Rechenmodell für CalculiX, PrePoMax, Abaqus, Ansys, Nastran oder Code_Aster). Die Farbskala lässt sich ziehen: oben die obere Grenze, unten die untere, Doppelklick stellt sie zurück.
8. **Kosten**: Stückzahl eintragen und sehen, was ein Stück kostet, woraus sich der Preis zusammensetzt und ab welcher Menge ein anderes Verfahren günstiger wird. Das geht, sobald das Teil gerechnet ist.
9. **Herstellung**: Gussform, Fräsprogramme oder Druckdaten zum fertigen Teil erzeugen, im Bild ansehen und sichern.

## Herstellung

**Form.** Aus dem Teil wird das Rohteil mit Schwindmaß, Bearbeitungszugabe nach ISO 8062 und Formschräge, dazu Teilung, Kerne, Speiser nach dem Modulverfahren, Einguss, Lauf und Anschnitte. Heraus kommen Ober- und Unterteil als STEP und STL, beim Sandguss auch beide Modellhälften, beim Feinguss die Wachstraube, die Keramikschale und das Wachswerkzeug aus zwei Hälften mit Stahlkernen (Hinterschnitte füllen lösliche Kerne; nur als STL). Im Bild lässt sich jede Form auf- und zuklappen. Schwindmaß und Zugabe lassen sich überschreiben. Eine Erstarrungssimulation ist das nicht: Speiser und Anguss sind nach Richtwerten ausgelegt, die Gießerei muss sie bestätigen.

**Fräsen.** Myzel spannt das Teil in einen Rahmen mit Haltestegen, fräst von oben und unten und auf Wunsch über eine Drehachse. Schruppen, Restmaterial, Bohrungen, Planflächen und Schlichten bekommen ihre Schnittwerte aus einem Werkzeugkatalog nach Werkstoff und Auskragung. Programme gibt es für ISO-Steuerungen (Fanuc, Haas, LinuxCNC), Siemens, Heidenhain und GRBL, dazu ein Einrichteblatt und das eingespannte Werkstück als STL. Auch Modellplatten, Kokillen und Gesenke lassen sich so fräsen. Jedes fertige Programm liest Myzel wieder ein und fährt es am Rohteil nach: Eilgang im Material oder ein Schnitt in die Kontur steht dann unter „Geprüft“. Spannmittel, Halter und die Maschine selbst kennt es nicht, also vor dem ersten Lauf simulieren und trocken einfahren.

**Drucken.** Für Filamentdrucker schneidet ein eigener Slicer das Teil in Schichten, setzt Stützen und schreibt G-Code für Marlin und verwandte Firmware (PLA, PETG, ASA, ABS, PC, PA, PP). Für Pulverbettmaschinen gibt es Schichtdaten als CLI, Laserwerte setzt die Software der Maschine. Beim Sandguss lassen sich so auch beide Formhälften und die Kerne direkt aus Formsand drucken. Ein 3MF für andere Slicer ist immer dabei.

## FKM-Bericht

„FKM-Bericht als PDF“ im Ergebnis rechnet das fertige Teil noch einmal nach und schreibt den Festigkeitsnachweis auf: Annahmen mit Herkunft, Rechenmodell, Lager und Lasten, Kennwerte und Sicherheiten, sechs Ansichten im gleichen Maßstab und zwei räumliche. Bis zu sechs kritische Stellen sucht Myzel selbst. Jede bekommt eine Seite mit Ausschnitt, Spannungen und der ganzen Rechnung bis zum Auslastungsgrad, statisch und, bei schwingender Last, auf Ermüdung. Am Ende steht, wo die Rechnung von der Richtlinie abweicht. Das geht auch für Teile, die nicht nach FKM ausgelegt wurden, und für ältere Projekte.

Für Titan, Magnesium, Kupfer und Kunststoffe gibt es keinen Bericht, sie deckt der statische Teil nicht ab. Die Beiwerte stammen aus Zweitquellen; vor einer Freigabe gehören sie mit der gültigen Ausgabe der Richtlinie abgeglichen.

## Projekt als Datei

Am Mac in der Menüleiste unter „Ablage“, „Projekt sichern“ (Befehl+S), sonst mit dem Knopf neben „Berechnen“ (Strg+S) lässt sich das ganze Projekt als `NAME.mycel` sichern: Bauraum, Anschlüsse, Lasten, Koordinatensysteme, Werkstoff, Fertigung, Kosten, Recheneinstellungen und das Ergebnis mit allen Dateien. Öffnen geht über denselben Weg wie beim Bauraum, am Mac auch per Doppelklick. Nur die Zeitleiste vom Aufbau bleibt draußen, sie wäre viel größer als der ganze Rest. Steht der Inhalt schon als Projekt da, geht dieses auf, sonst entsteht ein neues; überschrieben wird beim Öffnen nie etwas.

## Werkstoffdatenbank

Mitgeliefert sind 230 Werkstoffe: Stahl, nichtrostender Stahl, Stahlguss, Sphäroguss, Grauguss, Temperguss, Aluminium und Aluminiumguss, Titan, Magnesium, Kupfer, Kunststoffe und Druckwerkstoffe. Jeder Eintrag trägt E-Modul, Querkontraktion, Dichte, Streckgrenze und Zugfestigkeit, dazu Bruchdehnung, Härte und die Abstufung nach Dicke, soweit die Quelle sie nennt. Der Link zur Quelle steht im Datenblatt.

Jeder Wert lässt sich ändern, neue Werkstoffe kommen über das Plus dazu. Ein geänderter Eintrag zeigt daneben den mitgelieferten Wert und lässt sich zurücksetzen. Alles Eigene liegt in `werkstoffe.json` im Arbeitsordner und wandert per Export und Import auf andere Rechner. Projekte behalten die Zahlen, mit denen sie angelegt wurden; hat sich in der Datenbank etwas geändert, sagt die Seite Werkstoff das und bietet die neuen Werte an.

Die Daten stehen in [myzel/werkstoffdaten.py](myzel/werkstoffdaten.py). Sie sind gegen Datenblätter geprüft, für den Nachweis zählt trotzdem das Zeugnis zum Werkstoff.

## Kosten

Kosten gibt es, sobald das Teil fertig gerechnet ist, denn sie hängen an der Form und am Verfahren. Myzel misst am fertigen Teil Masse, Oberfläche, dickste Stelle, Hinterschnitte je Achse, unerreichbare Stellen und die Anschlüsse. Daraus rechnet es für jedes der zehn Verfahren Posten für Posten: Material mit Anguss oder Spänen, Fertigung, Nachbearbeitung (Putzen, Strahlen, Wärmebehandlung), Zerspanung der Anschlüsse, Rüsten je Los, Werkzeug samt Standmenge und Ausschuss. Das sind die Herstellkosten. Gemeinkosten und Gewinn stehen getrennt darunter. Ein Klick sortiert dieselben Herstellkosten nach Material, Maschine, Lohn, Zukauf und Werkzeug. Beim Guss sucht es sich den günstigsten Weg selbst (Handformen, Maschinenformen oder gedruckte Sandform, Holz- oder Metallmodell, Zahl der Nester). Unter jedem Posten steht, wie er zustande kommt, und das Kostenblatt nimmt alles als CSV mit.

Der Preis pro Kilogramm steht bei jedem Werkstoff in der Datenbank und lässt sich ändern. Eigene Stundensätze, Werkzeugkosten oder ein echtes Angebot trägt man auf der Kostenseite ein.

Jeder Posten nennt seinen Beleg. Unter „Belege“ steht, welcher Anteil des Preises aus Quellen stammt und welcher auf Annahmen, im Kostenblatt hat jede Zeile ihr Kürzel. Die Werkstoffpreise kommen vor allem aus der Außenhandelsstatistik von Eurostat (2025), aus Kostenleitfäden und Händlerlisten; 21 von 230 sind noch geschätzt und so gekennzeichnet. Geeicht ist das Modell an den Beispielrechnungen von Boothroyd Dewhurst und an den Rohgusspreisen einer Gießerei. Gegenprobe in Serie: Guss- und Schmiedeteile kommen 15 bis 42 % über dem mittleren Einfuhrpreis heraus. Es sind Richtwerte ohne Steuer mit einer Spanne, kein Angebot.

## Was nachgewiesen wird

| Thema | Wie | Grenze der Aussage |
|---|---|---|
| Festigkeit | Vergleichsspannung nach von Mises an jedem Knoten, linear-elastisch, Gegenprobe mit CalculiX | kein Plastifizieren, kein Kontakt |
| Festigkeit nach FKM | statischer Nachweis mit örtlichen Spannungen: gemischte Vergleichsspannung für Guss, Mehrachsigkeit, plastische Stützzahl, Größe, Walzrichtung und Teilsicherheiten. Das Teil wird von Anfang an darauf ausgelegt | nichtgeschweißt, Raumtemperatur; gilt für Stahl, Eisenguss und Aluminium. Die Beiwerte stammen aus Zweitquellen, für eine Abnahme gegen die Richtlinie prüfen |
| Ermüdung | örtlicher Nachweis nach dem Ablauf der FKM-Richtlinie, mit Mittelspannung, Rauheit und Stützwirkung aus dem gerechneten Spannungsgefälle | ersetzt keinen geprüften FKM-Nachweis, Druckwerkstoffe nur mit Literaturwerten |
| Knicken | lineare Beulrechnung, der kleinste Faktor zählt | ohne Vorverformung, darum ist 3 als Sicherheit voreingestellt |
| Fertigung | Sandguss, Kokillenguss, Druckguss, Feinguss, Gesenkschmieden, Fräsen mit 3 oder 5 Achsen, Metalldruck, SLS, FDM | geometrische Regeln, keine Füll- oder Erstarrungssimulation |

Das Verfahren redet schon beim Wachsen mit: Bei geteilten Formen entstehen keine Hinterschnitte, die Schräge ist eingebaut, dünne Stege werden dicker. Schafft selbst der volle Bauraum die Last nicht, sagt Myzel das und nennt die Stelle, an der es klemmt.

Ebene Anlageflächen bekommen Aufmaß und werden im STEP exakt plan geschnitten, ihre Kanten sind mit 1,5 mm gerundet. Gewölbte Anlageflächen folgen dem Bauraum als Freiform, im Probeteil auf 0,3 mm genau. Ein Lager an einer Fläche ist immer fest eingespannt.

Den Nachweis für ein echtes Bauteil muss trotzdem jemand mit Fachkenntnis prüfen und unterschreiben.

Wie der Rechenkern arbeitet, steht in [myzel/README.md](myzel/README.md).

© 2026 Tristan Glas
