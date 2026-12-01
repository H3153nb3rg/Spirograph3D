"""Baut das installierbare Blender-Add-on (Erweiterung für Blender 4.2 und neuer).

    python scripts/build_addon.py            # -> dist/spiro3d-<version>.zip

Das Zip enthält das Add-on, den Geometrie-Kern ``spiro3d`` und die gemeinsamen Teile
``printcore`` und ``printcore_blender`` als Unterpakete.
Installation in Blender: Bearbeiten > Einstellungen > Erweiterungen > Menü (Pfeil
oben rechts) > Von Datei installieren.
"""

from __future__ import annotations

import re
import sys
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
ADDON = ROOT / "blender" / "spiro3d_blender"
CORE = ROOT / "src" / "spiro3d"
# Weitere Unterpakete im Zip: gemeinsamer Kern und gemeinsame Blender-Teile.
SHARED = [ROOT / "src" / "printcore", ROOT / "blender" / "printcore_blender"]


def _files(base: Path):
    for path in sorted(base.rglob("*")):
        if path.is_file() and "__pycache__" not in path.parts and path.suffix != ".pyc":
            yield path


def build(out_dir: Path = ROOT / "dist") -> Path:
    manifest = (ADDON / "blender_manifest.toml").read_text(encoding="utf-8")
    version = re.search(r'^version\s*=\s*"([^"]+)"', manifest, re.M).group(1)
    out_dir.mkdir(parents=True, exist_ok=True)
    target = out_dir / f"spiro3d-{version}.zip"
    with zipfile.ZipFile(target, "w", zipfile.ZIP_DEFLATED) as zf:
        for path in _files(ADDON):
            zf.write(path, path.relative_to(ADDON).as_posix())
        for path in _files(CORE):
            if path.name == "__main__.py":
                continue  # Kommandozeile wird im Add-on nicht gebraucht
            zf.write(path, ("spiro3d" / path.relative_to(CORE)).as_posix())
        for package in SHARED:
            for path in _files(package):
                zf.write(path, (package.name / path.relative_to(package)).as_posix())
    return target


if __name__ == "__main__":
    out = build(Path(sys.argv[1]) if len(sys.argv) > 1 else ROOT / "dist")
    print(f"geschrieben: {out}")
