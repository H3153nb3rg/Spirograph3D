"""Baut die installierbaren Blender-Add-ons (Erweiterungen für Blender 4.2 und neuer).

    python scripts/build_addon.py            # -> dist/spiro3d-<version>.zip
                                             #    dist/voronoi3d-<version>.zip

Jedes Zip enthält das Add-on, seinen Geometrie-Kern (``spiro3d`` bzw. ``voronoi3d``)
und die gemeinsamen Teile ``printcore`` und ``printcore_blender`` als Unterpakete.
Beide Add-ons lassen sich nebeneinander installieren.
Installation in Blender: Bearbeiten > Einstellungen > Erweiterungen > Menü (Pfeil
oben rechts) > Von Datei installieren.
"""

from __future__ import annotations

import re
import sys
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
GENERATORS = ("spiro3d", "voronoi3d")
# Weitere Unterpakete im Zip: gemeinsamer Kern und gemeinsame Blender-Teile.
SHARED = [ROOT / "src" / "printcore", ROOT / "blender" / "printcore_blender"]


def _files(base: Path):
    for path in sorted(base.rglob("*")):
        if path.is_file() and "__pycache__" not in path.parts and path.suffix != ".pyc":
            yield path


def build(out_dir: Path = ROOT / "dist", generator: str = "spiro3d") -> Path:
    addon = ROOT / "blender" / f"{generator}_blender"
    core = ROOT / "src" / generator
    manifest = (addon / "blender_manifest.toml").read_text(encoding="utf-8")
    version = re.search(r'^version\s*=\s*"([^"]+)"', manifest, re.M).group(1)
    out_dir.mkdir(parents=True, exist_ok=True)
    target = out_dir / f"{generator}-{version}.zip"
    with zipfile.ZipFile(target, "w", zipfile.ZIP_DEFLATED) as zf:
        for path in _files(addon):
            zf.write(path, path.relative_to(addon).as_posix())
        for path in _files(core):
            if path.name == "__main__.py":
                continue  # Kommandozeile wird im Add-on nicht gebraucht
            zf.write(path, (generator / path.relative_to(core)).as_posix())
        for package in SHARED:
            for path in _files(package):
                zf.write(path, (package.name / path.relative_to(package)).as_posix())
    return target


def build_all(out_dir: Path = ROOT / "dist") -> list[Path]:
    return [build(out_dir, generator) for generator in GENERATORS]


if __name__ == "__main__":
    for out in build_all(Path(sys.argv[1]) if len(sys.argv) > 1 else ROOT / "dist"):
        print(f"geschrieben: {out}")
