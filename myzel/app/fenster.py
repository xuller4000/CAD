"""Myzel als eigenes Programmfenster: unter macOS über WebKit, unter Windows über WebView2. Beides bringt das System mit, ein Browser ist nicht nötig."""
import os
import sys
import threading
import time
from pathlib import Path

DEUTSCH = {
    "global.quitConfirmation": "Myzel wirklich beenden?", "global.ok": "OK", "global.quit": "Beenden", "global.cancel": "Abbrechen", "global.saveFile": "Sichern",
    "cocoa.menu.about": "Über", "cocoa.menu.services": "Dienste", "cocoa.menu.view": "Darstellung", "cocoa.menu.edit": "Bearbeiten", "cocoa.menu.hide": "Ausblenden:",
    "cocoa.menu.hideOthers": "Andere ausblenden", "cocoa.menu.showAll": "Alle einblenden", "cocoa.menu.quit": "Beenden:", "cocoa.menu.fullscreen": "Vollbild",
    "cocoa.menu.cut": "Ausschneiden", "cocoa.menu.copy": "Kopieren", "cocoa.menu.paste": "Einsetzen", "cocoa.menu.selectAll": "Alles auswählen",
    "windows.fileFilter.allFiles": "Alle Dateien", "windows.fileFilter.otherFiles": "Andere Dateien",
}


def _entsperren():
    """Windows vermerkt an jeder Datei aus einem geladenen ZIP die Herkunft, und .NET lädt solche Bibliotheken nicht.
    Wer Myzel starten durfte, hat das Paket schon freigegeben, also fällt der Vermerk an den eigenen .NET-Dateien weg."""
    basis = getattr(sys, "_MEIPASS", None)
    for q in Path(basis).rglob("*.dll") if basis else ():
        if any(t in q.name for t in ("WebView2", "Python.Runtime", "ClrLoader", "WebBrowserInterop")):
            try:
                os.remove(f"{q}:Zone.Identifier")
            except OSError:
                pass


def bibliothek():
    """pywebview, falls dieses System damit ein ordentliches Fenster öffnen kann, sonst None."""
    if sys.platform not in ("darwin", "win32") and not os.environ.get("MYZEL_FENSTER"):
        return None
    try:
        if sys.platform == "win32":
            _entsperren()
        import webview
        if sys.platform == "darwin":
            import webview.platforms.cocoa  # noqa: F401
        elif sys.platform == "win32":
            from webview.platforms import winforms
            if winforms.renderer != "edgechromium":             # ohne WebView2 bliebe nur der alte Internet Explorer
                return None
        return webview
    except Exception as e:
        print(f"Kein eigenes Fenster möglich: {type(e).__name__}: {e}", file=sys.stderr)
        return None


def _platz():
    """Freie Bildschirmfläche ohne Taskleiste oder Dock, in den Einheiten, in denen Fenstergrößen angegeben werden."""
    try:
        if sys.platform == "darwin":
            from AppKit import NSScreen
            g = NSScreen.mainScreen().visibleFrame().size
            return g.width, g.height
        if sys.platform == "win32":
            import ctypes
            from ctypes import wintypes
            u, r = ctypes.windll.user32, wintypes.RECT()
            u.SetProcessDPIAware()
            u.SystemParametersInfoW(0x30, 0, ctypes.byref(r), 0)
            k = u.GetDpiForSystem() / 96
            return (r.right - r.left) / k, (r.bottom - r.top) / k
    except Exception as e:
        print(f"Bildschirmgröße unbekannt: {e}", file=sys.stderr)
    return 1530, 960


class Fenster:
    """Das Fenster lebt im Hauptfaden, der Server in einem eigenen. Fenster zu heißt Programm aus."""

    def __init__(self, webview, server, aufraeumen=lambda: None):
        self.webview, self.server, self.aufraeumen = webview, server, aufraeumen
        self.dialog = threading.Lock()
        webview.settings["ALLOW_DOWNLOADS"] = True
        webview.settings["ALLOW_FILE_URLS"] = False
        b, h = (int(min(g, 0.94 * p)) for g, p in zip((1440, 920), _platz()))
        self.w = webview.create_window("Myzel", server.adresse, width=b, height=h, min_size=(min(820, b), min(600, h)), background_color="#F5F5F7", text_select=True)
        self.w.events.closing += self._schliessen
        server.fenster = self

    def laufe(self, dazu=None):
        """Kehrt zurück, wenn das Fenster zu ist."""
        if sys.platform == "darwin":                            # sonst legt macOS das Programm im Hintergrund schlafen
            from Foundation import NSProcessInfo
            self.wach = NSProcessInfo.processInfo().beginActivityWithOptions_reason_(0x00EFFFFF, "Myzel rechnet")
        self.webview.start(dazu, localization=DEUTSCH)

    def nach_vorn(self):
        self.w.restore()
        self.w.show()

    def _dialog(self, art, **k):
        if not self.dialog.acquire(blocking=False):
            raise ValueError("Es ist schon ein Dateifenster offen.")
        try:
            r = self.w.create_file_dialog(art, **k)
        finally:
            self.dialog.release()
        return Path(r if isinstance(r, str) else r[0]) if r else None

    def waehle(self):
        return self._dialog(self.webview.FileDialog.OPEN, file_types=("Bauraum (*.step;*.stp;*.stl)",))

    def sichere(self, name):
        d = Path.home() / "Downloads"
        return self._dialog(self.webview.FileDialog.SAVE, directory=str(d if d.is_dir() else Path.home()), save_filename=name)

    def _frage(self):
        """Läuft im Hauptfaden, darum der Systemdialog von Hand."""
        text = "Die Rechnung läuft noch. Wenn du Myzel jetzt beendest, wird sie abgebrochen."
        if sys.platform == "darwin":
            from webview.platforms.cocoa import BrowserView
            return not BrowserView.display_confirmation_dialog("Weiterrechnen", "Abbrechen und beenden", text)
        if sys.platform == "win32":
            import ctypes
            return ctypes.windll.user32.MessageBoxW(self.w.native.Handle.ToInt64(), text + "\n\nTrotzdem beenden?", "Myzel", 0x4 | 0x30 | 0x100) == 6
        return True

    def _schliessen(self):
        """Kommt auch bei Cmd+Q. Danach beendet macOS den Prozess ohne Rückkehr nach Python, also hier schon aufräumen."""
        l = self.server.werkstatt.lauf
        if l and not l.ende and not self._frage():
            return False
        time.sleep(0.4)                                         # die Seite sichert Eingaben 0,25 s nach der letzten Änderung
        self.aufraeumen()
        return True


def probe(args):
    """Myzel fenstertest ordner: öffnet das Fenster wirklich, bedient die Seite darin, rechnet an und schließt wieder. Protokoll in fenstertest.log."""
    import json
    import traceback
    from . import server
    ordner = Path(args[0])
    ordner.mkdir(parents=True, exist_ok=True)
    log = open(ordner / "fenstertest.log", "w", encoding="utf-8", buffering=1)
    code, t0 = [1], time.time()

    def sag(t):
        for ziel in (sys.stdout, log):
            if ziel:
                print(f"{time.time() - t0:6.1f} s  {t}", file=ziel, flush=True)
    wv = bibliothek()
    if not wv:
        sag("FEHLER: kein eigenes Fenster möglich")
        return 1
    sag("Fensterbibliothek geladen")
    s = server.mach_server(ordner / "Projekte")
    sag("Server bereit")
    threading.Thread(target=s.serve_forever, daemon=True).start()
    raus = []
    f = Fenster(wv, s, lambda: (raus.append(1), s.werkstatt.lauf and s.werkstatt.lauf.stopp()))

    f.w.events.shown += lambda: sag("Fenster sichtbar")
    f.w.events.loaded += lambda: sag("Seite geladen")

    def js(t):
        r = f.w.run_js(t)
        while isinstance(r, str):
            try:
                r = json.loads(r)
            except ValueError:
                break
        return r

    def warte(t, was, zeit=60):
        bis = time.time() + zeit
        while time.time() < bis:
            if t() if callable(t) else js(t):
                return sag(was)
            time.sleep(0.3)
        raise AssertionError("dauert zu lange: " + was)

    def bild(name, halt=6):                                     # solange kann der Bauplan ein Bildschirmfoto machen
        (ordner / f"{name}.bereit").touch()
        time.sleep(halt)

    def im_hauptfaden(tu):
        if sys.platform == "darwin":
            from PyObjCTools import AppHelper
            AppHelper.callAfter(tu)
        elif sys.platform == "win32":
            from System import Action
            f.w.native.BeginInvoke(Action(tu))
        else:
            f.w.destroy()

    def schliesse():
        im_hauptfaden(lambda: f.w.native.performClose_(None) if sys.platform == "darwin" else f.w.native.Close())

    def ablauf():
        try:
            f.w.events.shown.wait(60)
            bild("start", 2)
            warte("!!(window.myzel && myzel.S.start)", "Seite lebt im eigenen Fenster", 120)
            assert js("JSON.stringify(myzel.S.start.eigen)") is True
            try:
                warte("!!myzel.A.gl", "3D-Ansicht läuft", 40)
            except AssertionError:                              # Rechner ohne Grafikkarte: die Oberfläche muss trotzdem ganz bedienbar bleiben
                sag("OHNE 3D-ANSICHT: dieser Rechner gibt keinen Grafikkontext her")
            sag("Zeichnet mit " + str(js("(() => { const g = document.querySelector('#bild').getContext('webgl2'), i = g && g.getExtension('WEBGL_debug_renderer_info'); return !g || g.isContextLost() ? JSON.stringify('nichts') : JSON.stringify(g.getParameter(i ? i.UNMASKED_RENDERER_WEBGL : g.RENDERER)); })()")))
            if sys.platform in ("darwin", "win32"):             # der echte Dateidialog: aufgehen lassen und abbrechen
                js("document.querySelector('#datei').click(); 1")
                warte(f.dialog.locked, "Dateidialog ist offen", 20)
                time.sleep(3)
                bild("dialog")
                if sys.platform == "darwin":
                    import AppKit
                    im_hauptfaden(lambda: AppKit.NSApp().modalWindow().cancel_(None))
                else:
                    import ctypes
                    for k in (0, 2):
                        ctypes.windll.user32.keybd_event(0x1B, 0, k, 0)
                warte(lambda: not f.dialog.locked(), "Dateidialog wieder zu", 20)
            echt, stl = f._dialog, Path(server.BEISPIEL) / "kragarm_bauraum.stl"
            f._dialog = lambda art, **k: stl
            js("document.querySelector('#datei').click(); 1")
            warte("!!(myzel.S.P && myzel.S.P.bohrungen.length == 3)", "Datei aus dem Dialog geladen")
            f._dialog = echt
            js("document.querySelector('#heim').click(); 1")
            warte("!myzel.S.P", "zurück zur Übersicht")
            js("document.querySelector('#beispiel').click(); 1")
            warte("!!(myzel.S.P && myzel.S.P.aufgabe.lasten.length)", "Beispiel offen")
            js("document.querySelector('#tab-rechnen').click(); 1")
            js("[...document.querySelectorAll('button')].find(b => b.textContent == 'Entwurf').click(); 1")
            js("document.querySelector('#starten').click(); 1")
            warte("myzel.B.liste.length > 7", "Bauteil wächst im Fenster", 120)
            bild("rechnet")
            lauf = s.werkstatt.lauf
            gefragt = []
            f._frage = lambda: gefragt.append(1) or len(gefragt) > 1
            schliesse()
            warte(lambda: len(gefragt) == 1, "Schließen fragt nach")
            time.sleep(1)
            assert not raus and lauf.p.poll() is None and js("!!myzel.S.P")
            sag("„Weiterrechnen“ lässt Fenster und Rechnung in Ruhe")
            code[0] = 2
            schliesse()
        except BaseException:
            traceback.print_exc(file=log)
            traceback.print_exc()
            try:
                sag("Stand der Seite: " + str(js("""JSON.stringify({ort: location.origin + location.pathname, schluessel: location.hash.length, bereit: document.readyState,
                    meldung: document.querySelector('#meldung')?.textContent, webgl2: !!document.createElement('canvas').getContext('webgl2'),
                    webgl: !!document.createElement('canvas').getContext('webgl'), myzel: typeof window.myzel, text: document.body?.innerText.slice(0, 300), browser: navigator.userAgent})""")))
            except Exception:
                traceback.print_exc(file=log)
            bild("fehler", 3)
            f._frage = lambda: True
            schliesse()
    f.laufe(ablauf)
    if code[0] == 2 and raus:
        s.werkstatt.lauf.p.wait(20)
        sag("Fenster zu, Rechnung beendet")
        sag("ALLES IN ORDNUNG")
        code[0] = 0
    return code[0]
