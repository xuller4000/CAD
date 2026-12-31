# Urheber: Tristan Glas, © 2026
"""Myzel als eigenes Programmfenster: unter macOS über WebKit, unter Windows über WebView2. Beides bringt das System mit, ein Browser ist nicht nötig."""
import os
import sys
import threading
import time
from pathlib import Path

from . import menue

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


def _haupt(tu):
    """macOS lässt Fenster nur im Hauptfaden anfassen."""
    from PyObjCTools import AppHelper

    def sicher():
        try:
            tu()
        except Exception as e:                                  # Zierde darf nie etwas anhalten
            print(f"Mac-Fenster: {type(e).__name__}: {e}", file=sys.stderr)
    AppHelper.callAfter(sicher)


def _dunkel():
    """Steht Windows auf dunkel? Sonst blitzt das Fenster beim Öffnen weiß auf. Der Mac regelt das selbst."""
    if sys.platform != "win32":
        return False
    try:
        import winreg
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, r"Software\Microsoft\Windows\CurrentVersion\Themes\Personalize") as k:
            return winreg.QueryValueEx(k, "AppsUseLightTheme")[0] == 0
    except OSError:
        return False


class Mac:
    """Was das Fenster am Mac zum Mac-Fenster macht: Kopfzeile und Titelleiste in einem, 120 Bilder je Sekunde, spürbares Trackpad, Fortschritt im Dock."""
    HOEHE = 72                                                  # Kopfzeile der Seite

    def __init__(self, fenster):
        self.f, self.n, self.frei, self.kopf, self.marke = fenster, None, None, False, None

    def richte_ein(self):
        import AppKit
        from webview.platforms.cocoa import BrowserView
        n, w = self.f.w.native, BrowserView.instances[self.f.w.uid].webview
        self.n = n
        n.setContentView_(w)                                    # pywebview hängt die Seite sonst erst ein, wenn sie geladen ist
        n.makeFirstResponder_(w)
        n.setBackgroundColor_(AppKit.NSColor.windowBackgroundColor())       # hell und dunkel, wie das System gerade ist
        w.setValue_forKey_(False, "drawsBackground")            # kein weißer Blitz beim Start im dunklen Modus
        w.setAllowsMagnification_(False)                        # Spreizen gehört der 3D-Ansicht
        try:                                                    # WebKit zeichnet sonst auf 120-Hz-Bildschirmen nur 60 Bilder je Sekunde
            from WebKit import WKPreferences
            for m in WKPreferences._features():
                if m.key() == "PreferPageRenderingUpdatesNear60FPSEnabled":
                    w.configuration().preferences()._setEnabled_forFeature_(False, m)
        except Exception as e:
            print(f"120 Hz nicht einstellbar: {e}", file=sys.stderr)
        maske, sicht = n.styleMask(), n.titleVisibility()
        n.setStyleMask_(maske | AppKit.NSWindowStyleMaskFullSizeContentView)
        n.setTitlebarAppearsTransparent_(True)
        n.setTitleVisibility_(AppKit.NSWindowTitleHidden)
        leiste = n.standardWindowButton_(AppKit.NSWindowCloseButton).superview().superview()
        if leiste.respondsToSelector_("setBackgroundColor:"):   # pywebview färbt sie ein, dann läge ein Balken über der Kopfzeile
            leiste.setBackgroundColor_(AppKit.NSColor.clearColor())
        self.hoch, durch = self.HOEHE, False
        for self.hoch in (self.HOEHE, 0):                       # 0: Leiste so niedrig lassen, wie macOS sie macht
            self._ampel()
            r = n.frame().size
            ziel = w.superview().hitTest_((r.width / 2, r.height - 36))
            durch = ziel is not None and (ziel == w or ziel.isDescendantOf_(w))
            print(f"Kopfzeile mit Leiste {self.hoch}: Klicks landen in {ziel.className() if ziel else None}", file=sys.stderr)
            if durch:
                break
        if not durch:                                           # die Titelleiste schluckt die Klicks: dann lieber das gewöhnliche Fenster
            n.setStyleMask_(maske)
            n.setTitlebarAppearsTransparent_(False)
            n.setTitleVisibility_(sicht)
            return
        self.kopf = True
        z = AppKit.NSNotificationCenter.defaultCenter()
        for name in ("NSWindowDidResizeNotification", "NSWindowDidExitFullScreenNotification", "NSWindowDidBecomeKeyNotification", "NSWindowDidResignKeyNotification"):
            z.addObserverForName_object_queue_usingBlock_(name, n, None, lambda _: self._ampel())
        z.addObserverForName_object_queue_usingBlock_("NSWindowWillEnterFullScreenNotification", n, None, lambda _: self._voll(w, "true"))
        z.addObserverForName_object_queue_usingBlock_("NSWindowWillExitFullScreenNotification", n, None, lambda _: self._voll(w, "false"))
        self.horcher = AppKit.NSEvent.addLocalMonitorForEventsMatchingMask_handler_(AppKit.NSEventMaskLeftMouseDown, self._maus)

    def _voll(self, w, ja):
        w.evaluateJavaScript_completionHandler_(f"window.vollbild && vollbild({ja})", None)

    def _ampel(self):
        """Schließen, Minimieren und Zoomen auf die Mitte der Kopfzeile setzen."""
        import AppKit
        if self.n.styleMask() & AppKit.NSWindowStyleMaskFullScreen:
            return
        for i, k in enumerate((AppKit.NSWindowCloseButton, AppKit.NSWindowMiniaturizeButton, AppKit.NSWindowZoomButton)):
            b = self.n.standardWindowButton_(k)
            leiste = b.superview()                              # die Leiste ist niedriger als die Kopfzeile, also erst sie höher machen
            kasten = leiste.superview()
            r = kasten.frame()
            if i == 0 and self.hoch and abs(r.size.height - self.hoch) > 0.5:
                oben = r.origin.y + r.size.height
                kasten.setFrame_(((r.origin.x, oben - self.hoch), (r.size.width, self.hoch)))
            g = b.frame().size
            b.setFrameOrigin_((24 + 22 * i, (leiste.frame().size.height - g.height) / 2))

    def _maus(self, e):
        """Neben den Knöpfen der Kopfzeile lässt sich das Fenster ziehen, Doppelklick zoomt."""
        import AppKit
        try:
            if e.window() == self.n and self.frei is not None:
                p, r = e.locationInWindow(), self.n.frame().size
                voll = self.n.styleMask() & AppKit.NSWindowStyleMaskFullScreen
                if not voll and r.height - self.HOEHE < p.y < r.height - 4 and p.x > 96 and not any(a <= p.x <= b for a, b in self.frei):
                    if e.clickCount() == 2:
                        self.n.performZoom_(None)
                    else:
                        self.n.performWindowDragWithEvent_(e)
                    return None
        except Exception as x:
            print(f"Ziehen am Kopf: {x}", file=sys.stderr)
        return e

    def tippe(self):
        import AppKit
        _haupt(lambda: AppKit.NSHapticFeedbackManager.defaultPerformer().performFeedbackPattern_performanceTime_(AppKit.NSHapticFeedbackPatternAlignment, AppKit.NSHapticFeedbackPerformanceTimeNow))

    def dock(self, text):
        import AppKit
        if text != self.marke:
            self.marke = text
            _haupt(lambda: AppKit.NSApp().dockTile().setBadgeLabel_(text))

    def fertig(self):
        """Das Symbol hüpft einmal, wenn gerade ein anderes Programm vorn ist."""
        import AppKit
        _haupt(lambda: AppKit.NSApp().requestUserAttention_(AppKit.NSInformationalRequest))


class Fenster:
    """Das Fenster lebt im Hauptfaden, der Server in einem eigenen. Fenster zu heißt Programm aus."""

    def __init__(self, webview, server, aufraeumen=lambda: None):
        self.webview, self.server, self.aufraeumen = webview, server, aufraeumen
        self.dialog, self.menue, self.stand, self.gebracht = threading.Lock(), None, None, None
        webview.settings["ALLOW_DOWNLOADS"] = True
        webview.settings["ALLOW_FILE_URLS"] = False
        b, h = (int(min(g, 0.94 * p)) for g, p in zip((1440, 920), _platz()))
        self.w = webview.create_window("Myzel", server.adresse, width=b, height=h, min_size=(min(820, b), min(600, h)), background_color="#101013" if _dunkel() else "#E9EBEF", text_select=True)
        self.w.events.closing += self._schliessen
        self.mac = Mac(self) if sys.platform == "darwin" else None
        if self.mac:
            self.eingerichtet = threading.Event()
            menue.nimm_dateien(self.bringe)
            self.w.events.before_show += self._mac_an           # läuft im Hauptfaden, bevor das Fenster zu sehen ist
        server.fenster = self

    def _mac_an(self):
        try:
            self.mac.richte_ein()
        except Exception as e:                                  # dann eben das gewöhnliche Fenster
            print(f"Mac-Fenster: {type(e).__name__}: {e}", file=sys.stderr)
        try:
            menue.merke_groesse(self.w.native)
            self.menue = menue.baue(self._gewaehlt, lambda: dict(self.stand, dialog=True) if self.stand and self.dialog.locked() else self.stand)
            leiste = self.menue[1]                              # pywebview setzt gleich nach dem Zeigen seine eigene, danach kommt diese dran
            _haupt(lambda: self._leiste(leiste))
        except Exception as e:
            print(f"Menüleiste: {type(e).__name__}: {e}", file=sys.stderr)
        finally:
            self.eingerichtet.set()

    def _leiste(self, leiste):
        import AppKit
        AppKit.NSApp().setMainMenu_(leiste)

    def _seite(self, js):
        """Ruft die Seite, ohne auf Antwort zu warten. Nur am Mac, nur im Hauptfaden."""
        from webview.platforms.cocoa import BrowserView
        BrowserView.instances[self.w.uid].webview.evaluateJavaScript_completionHandler_(js, None)

    def _gewaehlt(self, aktion):
        """Ein Punkt der Menüleiste."""
        if aktion == "finder":
            return menue.zeige_im_finder(self.server.werkstatt.pfad())
        self._seite(f"window.menue && menue({aktion!r})")

    def bringe(self, dateien):
        """Datei aus dem Finder oder von einem zweiten Start. Die Seite holt sie ab, sobald sie so weit ist."""
        self.gebracht = next((q for q in dateien if q.lower().endswith((".step", ".stp", ".stl", ".mycel"))), None)
        if self.gebracht and self.w.events.loaded.is_set():
            if sys.platform == "darwin":
                _haupt(lambda: self._seite("window.myzel && menue('gebracht')"))
            else:
                self.w.run_js("window.myzel && menue('gebracht')")

    @property
    def kopf(self):
        """Liegt die Kopfzeile der Seite in der Titelleiste?"""
        return bool(self.mac and self.eingerichtet.wait(3) and self.mac.kopf)

    def belegt(self, belegt, menue=None):
        """Meldung der Seite: wo in der Kopfzeile Knöpfe sitzen und was die Menüleiste gerade anbieten kann."""
        self.stand = menue
        if self.mac:
            frei = [(float(a), float(b)) for a, b in belegt]
            if frei != self.mac.frei:
                self.mac.frei = frei
                _haupt(self.mac._ampel)

    def tippe(self):
        if self.mac:
            self.mac.tippe()

    def _zeige_stand(self):
        """Fortschritt am Programmsymbol, solange gerechnet wird."""
        lief = None
        while True:
            time.sleep(1)
            if self.mac.kopf:                                   # macOS ordnet die Titelleiste bei manchen Anlässen neu, etwa beim Umschalten auf dunkel
                _haupt(self.mac._ampel)
            l = self.server.werkstatt.lauf
            if l and not l.ende:
                lief = l
                self.mac.dock(f"{100 * l.anteil:.0f} %")
            elif lief:
                self.mac.dock(None)
                if lief.ende == "fertig":
                    self.mac.fertig()
                lief = None

    def laufe(self, dazu=None):
        """Kehrt zurück, wenn das Fenster zu ist."""
        if sys.platform == "darwin":                            # sonst legt macOS das Programm im Hintergrund schlafen
            from Foundation import NSProcessInfo
            threading.Thread(target=self._zeige_stand, daemon=True).start()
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

    def waehle(self, art="Bauraum oder Projekt (*.step;*.stp;*.stl;*.mycel)"):
        return self._dialog(self.webview.FileDialog.OPEN, file_types=(art,))

    def sichere(self, name, ordner=None):
        d = ordner or Path.home() / "Downloads"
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


def mac_probe(f, js, sag, im_hauptfaden):
    """Kopfzeile in der Titelleiste, 120 Hz, Klicks dort, Ziehen, Trackpad und Dock am echten Fenster prüfen."""
    import AppKit
    erg = {}

    def pruefe(gut, mangel):
        sag(f"MANGEL AM MAC: {mangel}") if not gut else None

    def warte_auf(tu):
        fertig = threading.Event()

        def lauf():
            try:
                erg["r"] = tu()
            except Exception as e:
                erg["r"] = e
            fertig.set()
        im_hauptfaden(lauf)
        assert fertig.wait(10)
        if isinstance(erg["r"], Exception):
            raise erg["r"]
        return erg["r"]
    n = f.w.native
    sag(f"Kopfzeile in der Titelleiste: {f.kopf}, Belegung {f.mac.frei}, Fenster {tuple(n.frame().size)}, Inhalt {tuple(n.contentView().frame().size)}")
    pruefe(f.kopf and js("document.body.classList.contains('mac')"), "Die Kopfzeile liegt nicht in der Titelleiste")
    ampel = warte_auf(lambda: [tuple(n.standardWindowButton_(k).convertRect_toView_(n.standardWindowButton_(k).bounds(), None).origin) for k in (0, 1, 2)])
    hoch = n.frame().size.height
    sag(f"Ampel bei {[(round(x), round(hoch - y)) for x, y in ampel]}")
    pruefe(all(25 < hoch - y < 60 for _, y in ampel), "Die Fensterknöpfe sitzen nicht auf der Kopfzeile")
    x, y = js("(() => { const r = document.querySelector('#heim').getBoundingClientRect(); return JSON.stringify([r.left + r.width / 2, r.top + r.height / 2]); })()")
    js("window.__klicks = 0; document.querySelector('#heim').addEventListener('click', () => window.__klicks++, true); 1")

    def klick(x, y):
        for art in (AppKit.NSEventTypeLeftMouseDown, AppKit.NSEventTypeLeftMouseUp):
            AppKit.NSApp().sendEvent_(AppKit.NSEvent.mouseEventWithType_location_modifierFlags_timestamp_windowNumber_context_eventNumber_clickCount_pressure_(
                art, (x, hoch - y), 0, time.time(), n.windowNumber(), None, 0, 1, 1.0))
    warte_auf(lambda: klick(x, y))
    time.sleep(1)
    klicks = js("window.__klicks")
    pruefe(klicks == 1, f"Ein Klick auf die Kopfzeile kommt nicht an ({klicks})")
    e = AppKit.NSEvent.mouseEventWithType_location_modifierFlags_timestamp_windowNumber_context_eventNumber_clickCount_pressure_(
        AppKit.NSEventTypeLeftMouseDown, (x, hoch - y), 0, time.time(), n.windowNumber(), None, 0, 1, 1.0)
    pruefe(warte_auf(lambda: f.mac._maus(e)) is e, "Der Knopf würde das Fenster ziehen")
    f.tippe()
    dunkel = lambda q: warte_auf(lambda: AppKit.NSApp().setAppearance_(AppKit.NSAppearance.appearanceNamed_(q) if q else None))  # noqa: E731
    dunkel("NSAppearanceNameDarkAqua")
    time.sleep(0.8)
    pruefe(js("matchMedia('(prefers-color-scheme: dark)').matches"), "Der Dunkelmodus kommt in der Seite nicht an")
    ampel = warte_auf(lambda: [tuple(n.standardWindowButton_(k).convertRect_toView_(n.standardWindowButton_(k).bounds(), None).origin) for k in (0, 1, 2)])
    pruefe(all(25 < hoch - y < 60 for _, y in ampel), f"Im Dunkelmodus sitzen die Fensterknöpfe falsch: {ampel}")
    yield "macdunkel"
    dunkel(None)
    vorher = tuple(n.frame().size)
    warte_auf(lambda: n.toggleFullScreen_(None))
    time.sleep(3)
    weiss = js("document.body.classList.contains('voll')")
    sag(f"Vollbild {bool(n.styleMask() & AppKit.NSWindowStyleMaskFullScreen)}, Seite weiß es: {weiss}")
    yield "macvoll"
    if n.styleMask() & AppKit.NSWindowStyleMaskFullScreen:
        warte_auf(lambda: n.toggleFullScreen_(None))
        time.sleep(3)
        pruefe(tuple(n.frame().size) == vorher and not js("document.body.classList.contains('voll')"), "Nach dem Vollbild ist das Fenster nicht wie vorher")
        ampel = warte_auf(lambda: [tuple(n.standardWindowButton_(k).convertRect_toView_(n.standardWindowButton_(k).bounds(), None).origin) for k in (0, 1, 2)])
        pruefe(all(25 < hoch - y < 60 for _, y in ampel), f"Nach dem Vollbild sitzen die Fensterknöpfe falsch: {ampel}")
    f.mac.dock("42 %")
    time.sleep(0.5)
    pruefe(warte_auf(lambda: str(AppKit.NSApp().dockTile().badgeLabel())) == "42 %", "Das Dock zeigt den Fortschritt nicht")
    f.mac.dock(None)
    js("window.__bilder = 0; (() => { const t0 = performance.now(), z = () => { window.__bilder++; if (performance.now() - t0 < 1000) requestAnimationFrame(z); }; requestAnimationFrame(z); })(); 1")
    time.sleep(1.5)
    bilder = js("window.__bilder")
    sag(f"Trackpad und Dock ansprechbar, {bilder} Bilder je Sekunde, Bildschirm {n.screen().maximumFramesPerSecond()} Hz")


def menue_probe(f, js, sag, warte, im_hauptfaden, stl):
    """Die Menüleiste mit offenem Beispiel: Punkte wählen, Sperren prüfen, eine Datei wie aus dem Finder öffnen."""
    import AppKit
    leiste = AppKit.NSApp().mainMenu()
    titel = [str(leiste.itemAtIndex_(i).submenu().title()) for i in range(leiste.numberOfItems())]
    sag(f"Menüleiste: {titel}")
    assert titel == [t for t, _ in menue.MENUE], titel

    def frei():
        fertig, aus = threading.Event(), {}

        def lies():
            for i in range(leiste.numberOfItems()):
                m = leiste.itemAtIndex_(i).submenu()
                m.update()
                aus.update({str(p.title()): bool(p.isEnabled()) for p in (m.itemAtIndex_(k) for k in range(m.numberOfItems()))})
            fertig.set()
        im_hauptfaden(lies)
        assert fertig.wait(10)
        return aus

    def waehle(oben, text):
        warte(lambda: frei()[text], f"„{text}“ ist wählbar", 15)
        m = leiste.itemWithTitle_(oben).submenu()
        im_hauptfaden(lambda: m.performActionForItemAtIndex_(m.indexOfItemWithTitle_(text)))
    warte(lambda: frei()["Lasten"], "Menüpunkte für das offene Projekt wählbar", 15)
    an = frei()
    sag(f"Wählbar: {[k for k, v in an.items() if v]}")
    assert an["Berechnen"] and an["Im Finder zeigen"] and not an["Ergebnis"] and not an["Bauteil sichern …"] and not an["Rechnung abbrechen"], an
    waehle("Bauteil", "Lasten")
    warte("myzel.S.schritt == 'lasten'", "Menü Bauteil, Lasten", 15)
    waehle("Bauteil", "Werkstoffe")
    warte("document.querySelector('#stoffe').open", "Menü Bauteil, Werkstoffe", 15)
    warte(lambda: not frei()["Lasten"], "bei offenem Blatt sind die Seiten gesperrt", 15)
    js("document.querySelector('.stoffblatt [aria-label=\"Schließen\"]').click(); 1")
    waehle("Hilfe", "Protokoll")
    warte("!!document.querySelector('#protokoll')", "Menü Hilfe, Protokoll", 15)
    js("document.querySelector('#protokoll [aria-label=\"Schließen\"]').click(); 1")
    warte("!document.querySelector('#protokoll')", "Protokoll wieder zu", 15)
    vorher = js("JSON.stringify([myzel.S.name])")[0]
    im_hauptfaden(lambda: AppKit.NSApp().delegate().application_openFiles_(AppKit.NSApp(), [str(stl)]))
    warte(lambda: js("JSON.stringify([myzel.S.name])")[0] not in (None, vorher), "Datei aus dem Finder geöffnet", 30)
    mycel = Path(stl).with_name("Aus dem Finder.mycel")
    mycel.write_bytes(f.server.werkstatt.projektdatei()[0])
    js("myzel.S.P.stufe = 'fein'; 1")                           # seither geändert, also muss ein neues Projekt aufgehen
    im_hauptfaden(lambda: AppKit.NSApp().delegate().application_openFiles_(AppKit.NSApp(), [str(mycel)]))
    warte("myzel.S.name == 'Aus dem Finder' && myzel.S.P.stufe != 'fein'", "Projekt als Mycel-Datei aus dem Finder geöffnet", 30)
    assert js("getComputedStyle(document.querySelector('#ablegen')).display") == "none", "Sichern steht am Mac in der Menüleiste, nicht im Fenster"
    waehle("Ablage", "Projekt sichern")
    warte(lambda: f.server.werkstatt.ablage()[1] and "Gesichert" in str(js("JSON.stringify([document.querySelector('#meldung').textContent])")), "Projekt ohne Rückfrage in dieselbe Datei gesichert", 30)
    waehle("Ablage", "Projekte")
    warte("!myzel.S.P", "Menü Ablage, Projekte", 15)
    js("document.querySelector('#beispiel').click(); 1")
    warte("!!(myzel.S.P && myzel.S.P.aufgabe.lasten.length)", "Beispiel wieder offen")


# Klick, worauf danach gewartet wird, was dann im Protokoll steht
STOFFPROBE = [
    ("document.querySelector('#tab-werkstoff').click()", "!!document.querySelector('#stoffwahl')", "Seite Werkstoff"),
    ("document.querySelector('#stoffwahl').click()", "document.querySelector('#stoffe').open && document.querySelector('.stoffblatt h2').textContent == myzel.S.P.aufgabe.werkstoff.name", "Werkstoffdatenbank offen"),
    ("[...document.querySelectorAll('.stoffblatt .knopf')].find(b => b.textContent == 'Duplizieren').click()", "!!document.querySelector('.blattinhalt input')", "Eingabe für einen eigenen Werkstoff"),
    ("[...document.querySelectorAll('.stoffblatt .knopf')].find(b => b.textContent == 'Sichern').click()", "myzel.S.start.werkstoffe.some(v => v.herkunft == 'eigen') && /Kopie/.test(document.querySelector('.stoffblatt h2').textContent)", "eigener Werkstoff gesichert"),
    ("[...document.querySelectorAll('.stoffblatt .knopf')].find(b => b.textContent == 'Löschen').click()", "!myzel.S.start.werkstoffe.some(v => v.herkunft == 'eigen')", "eigener Werkstoff gelöscht"),
    ("document.querySelector('.stoffblatt [aria-label=\"Schließen\"]').click()", "!document.querySelector('#stoffe').open", "Werkstoffdatenbank wieder zu"),
]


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
            if sys.platform == "darwin":
                bild("mac", 3)
                try:
                    for name in mac_probe(f, js, sag, im_hauptfaden):
                        bild(name, 3)
                except Exception as e:
                    sag(f"MANGEL AM MAC: {type(e).__name__}: {e}")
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
            if sys.platform == "darwin":
                menue_probe(f, js, sag, warte, im_hauptfaden, stl)
            for klick, bis, was in STOFFPROBE:
                js(klick + "; 1")
                warte(bis, was)
                if "gesichert" in was:
                    bild("stoffe")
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
