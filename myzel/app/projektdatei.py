# Urheber: Tristan Glas, © 2026
"""Ein Projekt als eine Datei, NAME.mycel: Bauraum, alle Eingaben und das Ergebnis, zum Ablegen und Weitergeben.

Die Datei ist ein ZIP. Sie kann von fremden Rechnern kommen, darum wird beim Öffnen nur angenommen, was hier aufgezählt ist."""
import io
import json
import os
import re
import zipfile

from .. import __version__

ENDUNG = ".mycel"
FASSUNG = 1
HOECHSTENS = 2e9                                                # ausgepackt
BAURAUM = (".step", ".stp", ".stl")
ERGEBNIS = {".step", ".stl", ".inp", ".html", ".json", ".npz"}  # die Bilder vom Wachsen fehlen: Sie wären zehnmal so groß wie alles andere


def packe(o, projekt, ergebnis, werkstoffe=()):
    """Inhalt der Datei. o: Projektordner, ergebnis: liegt dort ein fertiges? werkstoffe: eigene Einträge der Datenbank, die das Projekt benutzt."""
    aus = io.BytesIO()
    with zipfile.ZipFile(aus, "w", zipfile.ZIP_DEFLATED, compresslevel=6) as z:
        j = lambda name, d: z.writestr(name, json.dumps(d, indent=1, ensure_ascii=False))  # noqa: E731
        j("myzel.json", dict(myzel="projekt", fassung=FASSUNG, version=__version__))
        j("projekt.json", projekt)
        if werkstoffe:
            j("werkstoffe.json", list(werkstoffe))
        z.write(o / projekt["aufgabe"]["bauraum"], projekt["aufgabe"]["bauraum"])
        if ergebnis:
            z.write(o / "aufgabe.json", "aufgabe.json")
            for q in sorted((o / "ergebnis").iterdir()):
                if q.is_file() and q.suffix in ERGEBNIS:
                    z.write(q, "ergebnis/" + q.name)
    return aus.getvalue()


def lies(roh):
    """Prüft den Inhalt einer Datei. dict(projekt, aufgabe, werkstoffe, bauraum, dateien={Name: Bytes})."""
    kaputt = ValueError("Die Datei ist beschädigt oder kein Projekt von Myzel.")
    try:
        z = zipfile.ZipFile(io.BytesIO(roh))
        namen = {i.filename: i for i in z.infolist() if not i.is_dir()}
        if sum(i.file_size for i in namen.values()) > HOECHSTENS:
            raise ValueError("Die Datei ist zu groß.")
        d = lambda n: json.loads(z.read(n).decode("utf-8"))  # noqa: E731
        kopf, p = d("myzel.json"), d("projekt.json")
        if kopf["myzel"] != "projekt":
            raise kaputt
        if kopf["fassung"] > FASSUNG:
            raise ValueError("Die Datei stammt aus einer neueren Fassung von Myzel. Bitte Myzel aktualisieren.")
        bau = next(n for n in (f"bauraum{e}" for e in BAURAUM) if n in namen)
        a = p["aufgabe"]
        if not isinstance(p["bohrungen"], list) or not isinstance(a["werkstoff"], dict) or not all(isinstance(q, dict) for k in ("anschluesse", "lasten") for q in a[k]):
            raise kaputt
        a["bauraum"] = bau                                      # nie einem Pfad aus der Datei folgen
        dateien = {bau: z.read(bau)}
        alt = d("aufgabe.json") if "aufgabe.json" in namen else None
        if alt:
            alt["bauraum"] = bau
            dateien |= {n: z.read(n) for n in namen if re.fullmatch(r"ergebnis/[\w\- ]+\.[a-z]+", n) and "." + n.rsplit(".", 1)[1] in ERGEBNIS}
        return dict(projekt=p, aufgabe=alt, werkstoffe=d("werkstoffe.json") if "werkstoffe.json" in namen else [], bauraum=bau, dateien=dateien)
    except (zipfile.BadZipFile, KeyError, TypeError, StopIteration, UnicodeDecodeError, json.JSONDecodeError, NotImplementedError, RuntimeError, EOFError, RecursionError):
        raise kaputt from None


def _kern(d):
    """Leere Angaben ergänzt die Oberfläche schon beim Ansehen, sie machen keinen Unterschied."""
    if isinstance(d, dict):
        return {k: w for k, v in d.items() if k != "bohrung" and (w := _kern(v)) not in (None, {}, []) and not (k == "moment" and not any(v))}
    return [_kern(v) for v in d] if isinstance(d, list) else d


def gleich(o, inhalt):
    """Steht im Projektordner o schon genau das, was in der Datei steht?"""
    try:
        p, e = json.loads((o / "projekt.json").read_text(encoding="utf-8")), "ergebnis/bauteil.json"
        lies_ = lambda n: (o / n).read_bytes() if (o / n).is_file() else None  # noqa: E731
        return _kern(p) == _kern(inhalt["projekt"]) and lies_(e) == inhalt["dateien"].get(e) and lies_(inhalt["bauraum"]) == inhalt["dateien"][inhalt["bauraum"]]
    except (OSError, ValueError):
        return False


def packe_aus(o, inhalt):
    """In den leeren Projektordner o."""
    (o / "ergebnis").mkdir() if inhalt["aufgabe"] else None
    for n, b in inhalt["dateien"].items():
        (o / n).write_bytes(b)
    for n in ("projekt", "aufgabe"):
        if inhalt[n]:
            (o / f"{n}.json").write_text(json.dumps(inhalt[n], indent=1, ensure_ascii=False), encoding="utf-8")


def marke(p):
    """Woran sich erkennen lässt, ob jemand die Datei seither geändert hat."""
    q = os.stat(p)
    return [q.st_mtime_ns, q.st_size]
