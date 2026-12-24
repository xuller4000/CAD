"""Baut das fertige Programm für das System, auf dem dieses Skript läuft, und packt es als ZIP nach dist/.

pip install -r paket/requirements.txt
python paket/bauen.py
"""
import importlib.util
import platform
import plistlib
import shutil
import subprocess
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO))
WIN, MAC = sys.platform == "win32", sys.platform == "darwin"
ARM = platform.machine().lower() in ("arm64", "aarch64")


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
    from PIL import Image, ImageDraw
    n = 1024
    b = Image.new("RGBA", (n, n))
    z, k = ImageDraw.Draw(b), n / 72
    p = lambda x, y: ((x + 4) * k, (y + 4) * k)  # noqa: E731
    verlauf = Image.new("RGBA", (n, n))
    v = ImageDraw.Draw(verlauf)
    for y in range(n):
        t = y / n
        v.line([(0, y), (n, y)], fill=(int(47 - 37 * t), int(140 - 50 * t), int(255 - 41 * t), 255))
    maske = Image.new("L", (n, n))
    ImageDraw.Draw(maske).rounded_rectangle([*p(0, 0), *p(64, 64)], 15 * k, fill=255)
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
    pfad = ordner / ("myzel.icns" if MAC else "myzel.ico")
    b.save(pfad, **({} if MAC else dict(sizes=[(s, s) for s in (16, 24, 32, 48, 64, 128, 256)])))
    return pfad


def feinschliff(app):
    """Angaben, die PyInstaller nicht setzt: deutsche Systemdialoge und Zugriff der WebKit-Ansicht auf den eigenen Rechner. Danach neu versiegeln."""
    p = app / "Contents" / "Info.plist"
    d = plistlib.loads(p.read_bytes())
    d.update(CFBundleDevelopmentRegion="de", CFBundleLocalizations=["de"], NSAppTransportSecurity=dict(NSAllowsLocalNetworking=True),
             LSApplicationCategoryType="public.app-category.graphics-design")
    p.write_bytes(plistlib.dumps(d))
    subprocess.run(["codesign", "--force", "--sign", "-", str(app)], check=True)
    subprocess.run(["codesign", "--verify", "--deep", "--strict", str(app)], check=True)


def main():
    bau, dist = REPO / "build", REPO / "dist"
    bau.mkdir(exist_ok=True)
    trenner = ";" if WIN else ":"
    M = REPO / "myzel"
    dazu = [(M / "app" / "web", "myzel/app/web"), (M / "aufgaben" / "kragarm.json", "myzel/aufgaben"), (M / "aufgaben" / "kragarm_bauraum.stl", "myzel/aufgaben")]
    cmd = [sys.executable, "-m", "PyInstaller", "--noconfirm", "--clean", "--name", "Myzel", "--windowed", "--paths", str(REPO), "--icon", str(zeichen(bau)),
           "--distpath", str(dist), "--workpath", str(bau), "--specpath", str(bau), "--collect-submodules", "myzel", "--hidden-import", "pypardiso",
           "--copy-metadata", "trimesh", "--copy-metadata", "scikit-image"]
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
        subprocess.run(["ditto", "-c", "-k", "--keepParent", str(o), str(zipdatei)], check=True)
    else:
        shutil.copy(liesmich, inhalt)
        if WIN:
            shutil.make_archive(str(zipdatei.with_suffix("")), "zip", dist, "Myzel")
        else:                                                   # zip aus Python verliert das Ausführbar-Recht
            subprocess.run(["zip", "-q", "-r", "-y", str(zipdatei), "Myzel"], check=True, cwd=dist)
    print(f"{zipdatei}  {zipdatei.stat().st_size / 1e6:.0f} MB")


if __name__ == "__main__":
    main()
