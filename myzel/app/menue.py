# Urheber: Tristan Glas, © 2026
"""Menüleiste, Öffnen aus dem Finder und Fenstergröße am Mac: das, woran man ein richtiges Mac-Programm erkennt."""
import sys

# (Text, Taste, Aktion). Aktionen mit Doppelpunkt erledigt macOS, die anderen führt die Seite aus (window.menue in app.js). Taste: ^ Control, ~ Option, + Umschalt, sonst nur Befehl
STRICH = (None, None, None)
SEITEN = (("Bauraum", "bauraum"), ("Anschlüsse", "anschluesse"), ("Lasten", "lasten"), ("Werkstoff", "werkstoff"), ("Fertigung", "fertigung"), ("Rechnen", "rechnen"), ("Ergebnis", "ergebnis"), ("Kosten", "kosten"), ("Herstellung", "herstellung"))
MENUE = (
    ("Myzel", (("Über Myzel", "", "orderFrontStandardAboutPanel:"), STRICH, ("Dienste", "", "dienste"), STRICH, ("Myzel ausblenden", "h", "hide:"), ("Andere ausblenden", "~h", "hideOtherApplications:"), ("Alle einblenden", "", "unhideAllApplications:"),
               STRICH, ("Myzel beenden", "q", "terminate:"))),
    ("Ablage", (("Öffnen …", "o", "oeffnen"), ("Projekte", "+o", "projekte"), ("Beispiel öffnen", "", "beispiel"), STRICH, ("Projekt sichern", "s", "projekt_sichern"), ("Projekt sichern unter …", "+s", "projekt_unter"), STRICH,
                ("Bauteil sichern …", "e", "sichern"), ("Kostenblatt sichern …", "+e", "kostenblatt"),
                ("Im Finder zeigen", "+r", "finder"), STRICH, ("Fenster schließen", "w", "performClose:"))),
    ("Bearbeiten", (("Widerrufen", "z", "undo:"), ("Wiederholen", "+z", "redo:"), STRICH, ("Ausschneiden", "x", "cut:"), ("Kopieren", "c", "copy:"), ("Einsetzen", "v", "paste:"), ("Alles auswählen", "a", "selectAll:"))),
    ("Bauteil", (*((t, str(i + 1), "seite:" + k) for i, (t, k) in enumerate(SEITEN)), STRICH, ("Berechnen", "r", "rechnen"), ("Rechnung abbrechen", ".", "stopp"), STRICH, ("Werkstoffe", "+w", "werkstoffe"))),
    ("Darstellung", (("Ansicht einpassen", "0", "einpassen"), STRICH, ("Vollbild", "^f", "toggleFullScreen:"))),
    ("Fenster", (("Im Dock ablegen", "m", "performMiniaturize:"), ("Zoomen", "", "performZoom:"), STRICH, ("Alle nach vorne bringen", "", "arrangeInFront:"))),
    ("Hilfe", (("Protokoll", "+p", "protokoll"),)),
)


def systemsache(aktion):
    return aktion.endswith(":")


def geht(aktion, stand):
    """Ist der Menüpunkt gerade wählbar? `stand` meldet die Seite: projekt, ergebnis, rechnet, dialog, seite."""
    s, frei = stand or {}, not (stand or {}).get("dialog")
    if not s:                                                   # die Seite lädt noch
        return False
    if aktion in ("oeffnen", "beispiel", "werkstoffe"):
        return frei
    if aktion == "stopp":
        return bool(s.get("rechnet"))
    if aktion in ("sichern", "kostenblatt", "seite:ergebnis"):
        return bool(frei and s.get("projekt") and s.get("ergebnis"))
    return bool(frei and s.get("projekt")) and not (aktion == "rechnen" and s.get("rechnet"))


def baue(tu, stand):
    """Baut die Menüleiste, eingesetzt wird sie erst nach dem Start: pywebview leert vorher die, die gerade gilt. tu(aktion) führt einen Punkt aus, stand() sagt, was gerade offen ist. Rückgabe festhalten, das Menü selbst tut es nicht."""
    import AppKit

    class MyzelMenue(AppKit.NSObject):
        def waehle_(self, punkt):
            tu(str(punkt.representedObject()))

        def validateMenuItem_(self, punkt):
            a, s = str(punkt.representedObject()), stand()
            if a.startswith("seite:"):
                punkt.setState_(int(bool(s) and bool(s.get("projekt")) and s.get("seite") == a[6:]))
            return geht(a, s)

    ziel, leiste, app = MyzelMenue.alloc().init(), AppKit.NSMenu.alloc().init(), AppKit.NSApp()
    for titel, punkte in MENUE:
        m = AppKit.NSMenu.alloc().initWithTitle_(titel)
        for text, taste, aktion in punkte:
            if text is None:
                m.addItem_(AppKit.NSMenuItem.separatorItem())
                continue
            halter = AppKit.NSEventModifierFlagCommand
            for z, f in (("^", AppKit.NSEventModifierFlagControl), ("~", AppKit.NSEventModifierFlagOption), ("+", AppKit.NSEventModifierFlagShift)):
                if taste[:1] == z and len(taste) > 1:
                    taste, halter = taste[1:], halter | f
            p = m.addItemWithTitle_action_keyEquivalent_(text, None if aktion == "dienste" else aktion if systemsache(aktion) else "waehle:", taste)
            p.setKeyEquivalentModifierMask_(halter)
            if aktion == "dienste":
                d = AppKit.NSMenu.alloc().initWithTitle_(text)
                p.setSubmenu_(d)
                app.setServicesMenu_(d)
            elif not systemsache(aktion):
                p.setTarget_(ziel)
                p.setRepresentedObject_(aktion)
        kopf = leiste.addItemWithTitle_action_keyEquivalent_(titel, None, "")
        kopf.setSubmenu_(m)
        if titel == "Fenster":
            app.setWindowsMenu_(m)
        elif titel == "Hilfe":                                  # macOS setzt sein Suchfeld für alle Menüs hinein
            app.setHelpMenu_(m)
    return ziel, leiste


def nimm_dateien(tu):
    """Dateien, die aufs Dock-Symbol gezogen oder im Finder mit Myzel geöffnet werden. Muss vor dem Start des Programms stehen."""
    import objc
    from webview.platforms.cocoa import BrowserView

    def application_openFiles_(self, app, namen):
        try:
            tu([str(n) for n in namen])
            app.replyToOpenOrPrint_(0)
        except Exception as e:
            print(f"Öffnen aus dem Finder: {type(e).__name__}: {e}", file=sys.stderr)
    objc.classAddMethods(BrowserView.AppDelegate, [objc.selector(application_openFiles_, signature=b"v@:@@")])


def merke_groesse(n):
    """Größe und Platz des Fensters wie beim letzten Mal."""
    n.setFrameUsingName_("Myzel")
    n.setFrameAutosaveName_("Myzel")


def zeige_im_finder(pfad):
    import AppKit
    from Foundation import NSURL
    AppKit.NSWorkspace.sharedWorkspace().activateFileViewerSelectingURLs_([NSURL.fileURLWithPath_(str(pfad))])
