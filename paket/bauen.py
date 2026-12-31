# Urheber: Tristan Glas, © 2026
"""Baut das fertige Programm für das System, auf dem dieses Skript läuft, und packt es nach dist/: als DMG am Mac, sonst als ZIP.

pip install -r paket/requirements.txt
python paket/bauen.py
"""
import importlib.util
import platform
import plistlib
import shutil
import struct
import subprocess
import sys
import tempfile
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO))
from myzel import __copyright__ as URHEBER, __version__  # noqa: E402

WIN, MAC = sys.platform == "win32", sys.platform == "darwin"
ARM = platform.machine().lower() in ("arm64", "aarch64")
MACOS = (12, 3)                                                 # älteste Version, auf der das Paket laufen soll


def alte_macs():
    """pip nimmt auf dem Baurechner die Fassungen für macOS 14. Hier kommen dieselben Versionen für ältere Systeme."""
    import importlib.metadata as im
    with tempfile.TemporaryDirectory() as t:
        subprocess.run([sys.executable, "-m", "pip", "download", "-q", "--no-deps", "--only-binary=:all:", "--python-version", f"{sys.version_info[0]}.{sys.version_info[1]}",
                        "--platform", f"macosx_{MACOS[0]}_0_{'arm64' if ARM else 'x86_64'}", "-d", t, *(f"{p}=={im.version(p)}" for p in ("numpy", "scipy"))], check=True)
        subprocess.run([sys.executable, "-m", "pip", "install", "-q", "--force-reinstall", "--no-deps", *map(str, Path(t).glob("*.whl"))], check=True)


def verlangt(datei):
    """Kleinste macOS-Version, für die eine Programmdatei gebaut ist (Mach-O), sonst None."""
    b = datei.read_bytes()
    if b[:4] == b"\xca\xfe\xba\xbe":
        anfang = [struct.unpack_from(">I", b, 16 + 20 * k)[0] for k in range(struct.unpack_from(">I", b, 4)[0])]
    else:
        anfang = [0]
    aus = None
    for o in anfang:
        if b[o:o + 4] != b"\xcf\xfa\xed\xfe":
            continue
        p = o + 32
        for _ in range(struct.unpack_from("<I", b, o + 16)[0]):
            art, laenge = struct.unpack_from("<II", b, p)
            if art in (0x24, 0x32):                             # LC_VERSION_MIN_MACOSX, LC_BUILD_VERSION
                v = struct.unpack_from("<I", b, p + (8 if art == 0x24 else 12))[0]
                aus = max(aus or (0, 0), (v >> 16, v >> 8 & 255))
            p += laenge
    return aus


def kerne():
    """Rechenkern für fremde Prozessoren: eine sparsame Fassung und eine mit AVX2. Welche läuft, entscheidet sich beim Start."""
    from myzel import kern
    zig = WIN and importlib.util.find_spec("ziglang")
    ziel = REPO / "build" / "kern"                              # Windows tauscht keine geladene DLL aus, daher ein eigener Ordner
    ziel.mkdir(parents=True, exist_ok=True)
    lib, schnell = ziel / kern.LIB.name, ziel / kern.SCHNELL.name
    if ARM:
        kern.bauen(lib, ["-mcpu=apple-m1"] if MAC else ["-march=armv8-a"])
        return [lib]
    kern.bauen(lib, ["-mcpu=x86_64_v2" if zig else "-march=x86-64-v2"])
    kern.bauen(schnell, ["-mcpu=x86_64_v3" if zig else "-march=x86-64-v3"])
    return [lib, schnell]


def mkl():
    """Nur die Teile von Intel MKL, die PARDISO braucht."""
    if MAC or ARM:
        return []
    teile = ("mkl_rt", "mkl_core", "mkl_intel_thread", "mkl_intel_lp64", "mkl_avx2", "mkl_avx512", "mkl_def", "iomp5")
    aus = []
    for o in (Path(sys.prefix) / "Library" / "bin", Path(sys.prefix) / "lib"):
        aus += [q for q in o.glob("*") if q.is_file() and not q.is_symlink() and (".so" in q.name or q.suffix == ".dll")
                and any(t in q.name for t in teile) and "ilp64" not in q.name]
    if not any("mkl_rt" in q.name for q in aus):
        raise SystemExit("MKL nicht gefunden: pip install -r paket/requirements.txt")
    return aus


def zeichen(ordner):
    """Programmsymbol aus der SVG-Vorlage nachgezeichnet, damit kein SVG-Werkzeug nötig ist."""
    from PIL import Image, ImageDraw, ImageFilter
    n = 2048                                                    # doppelt so groß gezeichnet, dann verkleinert: glatte Kanten
    b = Image.new("RGBA", (n, n))
    rand, k = (n * 100 / 1024, n * 824 / 1024 / 64) if MAC else (n / 18, n / 72)      # Raster von Apple: 824 von 1024 Punkten, sonst wirkt das Symbol im Dock zu groß
    z = ImageDraw.Draw(b)
    p = lambda x, y: (x * k + rand, y * k + rand)  # noqa: E731
    verlauf = Image.new("RGBA", (n, n))
    v = ImageDraw.Draw(verlauf)
    for y in range(n):
        t = min(1, max(0, (y - rand) / (n - 2 * rand)))
        v.line([(0, y), (n, y)], fill=(int(31 - 25 * t), int(95 - 57 * t), int(196 - 104 * t), 255))
    maske = Image.new("L", (n, n))
    ImageDraw.Draw(maske).rounded_rectangle([*p(0, 0), *p(64, 64)], 14.4 * k if MAC else 15 * k, fill=255)
    if MAC:                                                     # der übliche weiche Schatten
        s = Image.new("RGBA", (n, n))
        s.paste((0, 0, 0, 77), (0, n * 12 // 1024), maske)
        b.alpha_composite(s.filter(ImageFilter.GaussianBlur(n * 10 / 1024)))
        z = ImageDraw.Draw(b)
    b.paste(verlauf, (0, 0), maske)

    def bogen(*q):
        punkte = []
        for a, c, d, e in q:
            for i in range(41):
                t = i / 40
                punkte.append(p(*[(1 - t)**3 * a[j] + 3 * (1 - t)**2 * t * c[j] + 3 * (1 - t) * t * t * d[j] + t**3 * e[j] for j in (0, 1)]))
        for x, y in punkte:
            z.ellipse([x - 2.5 * k, y - 2.5 * k, x + 2.5 * k, y + 2.5 * k], fill="white")
    bogen(((15, 47), (22, 44), (25, 36), (32, 33)), ((32, 33), (39, 30), (44, 25), (49, 17)))
    bogen(((32, 33), (37, 35), (42, 40), (49, 46)), ((15, 19), (20, 21), (24, 28), (32, 33)))
    for x, y in ((15, 47), (15, 19), (49, 17), (49, 46)):
        z.ellipse([*p(x - 5.5, y - 5.5), *p(x + 5.5, y + 5.5)], fill="white")
    b = b.resize((1024, 1024), Image.LANCZOS)
    pfad = ordner / ("myzel.icns" if MAC else "myzel.ico")
    b.save(pfad, **({} if MAC else dict(sizes=[(s, s) for s in (16, 24, 32, 48, 64, 128, 256)])))
    return pfad


def dmg(o, ziel):
    """Installationsbild mit Myzel links und dem Ordner Programme rechts. Die Fensteraufteilung schreibt dmgbuild direkt, ohne den Finder fernzusteuern."""
    import dmgbuild
    ziel.unlink(missing_ok=True)
    dmgbuild.build_dmg(str(ziel), "Myzel", settings=dict(
        files=[str(o / "Myzel.app"), (str(o / "LIESMICH.txt"), "Beim ersten Start.txt")], symlinks={"Programme": "/Applications"}, icon=str(o / "Myzel.app" / "Contents" / "Resources" / "myzel.icns"),
        window_rect=((240, 180), (600, 400)), icon_size=112, text_size=13, icon_locations={"Myzel.app": (165, 130), "Programme": (435, 130), "Beim ersten Start.txt": (300, 290)}, format="ULFO"), detach_retries=30)


def feinschliff(app):
    """Angaben, die PyInstaller nicht setzt: deutsche Systemdialoge und Zugriff der WebKit-Ansicht auf den eigenen Rechner. Danach neu versiegeln."""
    neu = {q.name: v for q in app.rglob("*") if q.is_file() and not q.is_symlink() and (v := verlangt(q)) and v > MACOS}
    if neu:
        raise SystemExit(f"Läuft nicht ab macOS {MACOS[0]}.{MACOS[1]}: {neu}")
    p = app / "Contents" / "Info.plist"
    d = plistlib.loads(p.read_bytes())
    d.update(CFBundleShortVersionString=__version__, CFBundleVersion=__version__, CFBundleDevelopmentRegion="de", CFBundleLocalizations=["de"], NSAppTransportSecurity=dict(NSAllowsLocalNetworking=True),
             LSMinimumSystemVersion=f"{MACOS[0]}.{MACOS[1]}",
             LSApplicationCategoryType="public.app-category.graphics-design", NSHumanReadableCopyright=URHEBER,
             CFBundleDocumentTypes=[dict(CFBundleTypeName="Mycel-Projekt", CFBundleTypeRole="Editor", LSHandlerRank="Owner", LSItemContentTypes=["de.myzel.projekt"], CFBundleTypeIconFile="myzel.icns"),
                                    dict(CFBundleTypeName="STEP-Modell", CFBundleTypeRole="Viewer", LSHandlerRank="Alternate", LSItemContentTypes=["de.myzel.step"]),
                                    dict(CFBundleTypeName="STL-Netz", CFBundleTypeRole="Viewer", LSHandlerRank="Alternate", LSItemContentTypes=["public.standard-tesselated-geometry-format"])],
             UTExportedTypeDeclarations=[dict(UTTypeIdentifier="de.myzel.projekt", UTTypeDescription="Mycel-Projekt", UTTypeIconFile="myzel.icns", UTTypeConformsTo=["public.data", "public.content"],
                                              UTTypeTagSpecification={"public.filename-extension": ["mycel"], "public.mime-type": ["application/x-mycel"]})],
             UTImportedTypeDeclarations=[dict(UTTypeIdentifier="de.myzel.step", UTTypeDescription="STEP-Modell", UTTypeConformsTo=["public.data", "public.content"],
                                              UTTypeTagSpecification={"public.filename-extension": ["step", "stp"]})])
    p.write_bytes(plistlib.dumps(d))
    subprocess.run(["codesign", "--force", "--sign", "-", str(app)], check=True)
    subprocess.run(["codesign", "--verify", "--deep", "--strict", str(app)], check=True)


def windows_angaben(ordner):
    """Was Windows unter Eigenschaften, Details zeigt."""
    v = tuple(int(x) for x in (__version__ + ".0.0.0").split(".")[:4])
    f = ordner / "version.txt"
    f.write_text(f"""VSVersionInfo(ffi=FixedFileInfo(filevers={v}, prodvers={v}, mask=0x3f, flags=0x0, OS=0x40004, fileType=0x1, subtype=0x0, date=(0, 0)),
  kids=[StringFileInfo([StringTable('040704B0', [StringStruct('CompanyName', 'Tristan Glas'), StringStruct('FileDescription', 'Myzel'), StringStruct('FileVersion', '{__version__}'),
    StringStruct('InternalName', 'Myzel'), StringStruct('LegalCopyright', '{URHEBER}'), StringStruct('OriginalFilename', 'Myzel.exe'), StringStruct('ProductName', 'Myzel'), StringStruct('ProductVersion', '{__version__}')])]),
    VarFileInfo([VarStruct('Translation', [1031, 1200])])])""", encoding="utf-8")
    return f


def main():
    bau, dist = REPO / "build", REPO / "dist"
    bau.mkdir(exist_ok=True)
    if MAC:
        alte_macs()
    trenner = ";" if WIN else ":"
    M = REPO / "myzel"
    dazu = [(M / "app" / "web", "myzel/app/web"), (M / "aufgaben" / "kragarm.json", "myzel/aufgaben"), (M / "aufgaben" / "kragarm_bauraum.stl", "myzel/aufgaben"), (M / "schrift", "myzel/schrift")]
    cmd = [sys.executable, "-m", "PyInstaller", "--noconfirm", "--clean", "--name", "Myzel", "--windowed", "--paths", str(REPO), "--icon", str(zeichen(bau)),
           "--distpath", str(dist), "--workpath", str(bau), "--specpath", str(bau), "--collect-submodules", "myzel", "--hidden-import", "pypardiso",
           "--copy-metadata", "trimesh", "--copy-metadata", "scikit-image"]
    if WIN:
        cmd += ["--version-file", str(windows_angaben(bau))]
    for q, z in dazu:
        cmd += ["--add-data", f"{q}{trenner}{z}"]
    for q in kerne():
        cmd += ["--add-binary", f"{q}{trenner}myzel/kern"]
    for q in mkl():
        cmd += ["--add-binary", f"{q}{trenner}."]
    if MAC:
        cmd += ["--osx-bundle-identifier", "de.myzel.programm"]
    for m in ("matplotlib", "tkinter", "IPython", "pytest", "vtkmodules", "pyvista", "pandas", "ziglang", "PyQt5", "PyQt6", "PySide6"):
        cmd += ["--exclude-module", m]
    subprocess.run([*cmd, str(REPO / "paket" / "start.py")], check=True, cwd=REPO)
    name = f"Myzel-{'Windows' if WIN else 'macOS' if MAC else 'Linux'}-{'AppleSilicon' if MAC and ARM else 'Intel' if MAC else 'arm64' if ARM else 'x64'}"
    inhalt = dist / ("Myzel.app" if MAC else "Myzel")
    liesmich = dist / "LIESMICH.txt"
    shutil.copy(REPO / "paket" / "LIESMICH.txt", liesmich)
    zipdatei = dist / f"{name}.zip"
    zipdatei.unlink(missing_ok=True)
    if MAC:                                                     # ditto erhält Verknüpfungen und Rechte im App-Paket
        feinschliff(inhalt)
        o = dist / name
        shutil.rmtree(o, ignore_errors=True)
        o.mkdir()
        subprocess.run(["ditto", str(inhalt), str(o / "Myzel.app")], check=True)
        shutil.copy(liesmich, o)
        zipdatei = dist / f"{name}.dmg"
        dmg(o, zipdatei)
    else:
        shutil.copy(liesmich, inhalt)
        if WIN:
            shutil.make_archive(str(zipdatei.with_suffix("")), "zip", dist, "Myzel")
        else:                                                   # zip aus Python verliert das Ausführbar-Recht
            subprocess.run(["zip", "-q", "-r", "-y", str(zipdatei), "Myzel"], check=True, cwd=dist)
    print(f"{zipdatei}  {zipdatei.stat().st_size / 1e6:.0f} MB")


if __name__ == "__main__":
    main()
