# Spirograph3D

3D-Grafiken und Animationen aus einer Erweiterung der Spirographen-Logik in den Raum,
gerendert mit Blender für großformatigen Druck (bis A2 bei 300 dpi).

Das Konzept steht im Projekt-Dokument „Konzept: 3D-Spirograph“.

## Aufbau

```
src/spiro3d/        Geometrie-Kern (nur numpy, läuft auch im Python von Blender)
  epicycles.py      Modus D: Epizykel-Kette, Schließperiode, Hypo-/Epitrochoide
  sampling.py       Abtastung nach Bogenlänge und Krümmung
  frames.py         Parallel-Transport- und Frenet-Rahmen für geschlossene Kurven
  mesh.py           Röhre / flaches Band um die Kurve
  export.py         OBJ-Export zum Ansehen ohne Blender
  params.py         Parameterformat: alle Werte eines Bildes, mit Prüfung
  storage.py        JSON speichern/laden, Dateinamen, Parameter im PNG
  pipeline.py       Parameterdatei -> Kurve, Rahmen, Netz
  __main__.py       Kommandozeile (python -m spiro3d ...)
tests/              pytest
examples/           Beispiel-Parameterdateien
```

## Virtuelles Environment einrichten

Voraussetzung: Python 3.10 oder neuer.

**Windows (PowerShell):**

```powershell
py -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
pip install -e ".[dev]"
```

Falls PowerShell das Aktivieren blockiert, einmalig:
`Set-ExecutionPolicy -Scope CurrentUser RemoteSigned`.
Alternativ `scripts\setup_venv.ps1` ausführen, das die Schritte oben erledigt.

**Linux / macOS:**

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -e ".[dev]"
```

`-e` installiert das Paket „editierbar“: Änderungen im Quellcode wirken sofort.
Laufzeit-Abhängigkeit ist nur `numpy`, für die Entwicklung kommt `pytest` dazu.

## Tests und Beispiel

```bash
pytest
python -m spiro3d check examples/rosette.json     # Datei prüfen
python -m spiro3d obj examples/rosette.json -o out/rosette.obj
python -m spiro3d new out/mein-motiv.json          # neue Datei mit allen Standardwerten
```

## Parameterformat

Jedes Bild wird durch eine JSON-Datei vollständig beschrieben
(Beispiel: [`examples/rosette.json`](examples/rosette.json)). Gruppen:

| Gruppe | Inhalt |
| --- | --- |
| `schema_version`, `generator`, `created` | Aufbau der Datei, Programmversion und Git-Commit, Zeitpunkt |
| `title`, `seed` | Name (auch für den Dateinamen), Startwert für alle Zufallsfunktionen |
| `geometry` | Modus und Kreise der Epizykel-Kette; Frequenzen als Zahl oder Bruch (`"-7/3"`) |
| `sampling` | Anzahl Punkte, Gewicht der Krümmung |
| `body` | Röhre oder Band, Radius, Dickenverlauf, Rahmen (parallel/frenet), Verdrillung |
| `material` | Farbe oder Farbverlauf, Rauheit, Metall, Glas |
| `lighting` | Hauptlicht (Richtung, Größe, Stärke), Fülllicht, Umgebung, Schattenfänger |
| `camera` | orthografisch/perspektivisch, Blickrichtung, Brennweite, Rand |
| `background` | transparent oder Farbe |
| `output` | Papierformat (A2 bis A5 oder eigene Maße), Ausrichtung, dpi, Dateityp, Render-Samples; `pixels` wird berechnet |
| `animation` | Platzhalter für die Animationsstufe |

Regeln:

- Beim Speichern stehen **alle** Werte in der Datei, auch Standardwerte.
- Beim Laden dürfen Werte fehlen (Standardwert), unbekannte Schlüssel und ungültige
  Werte werden mit Pfad gemeldet, z. B. `body.radius: muss größer als 0 sein`.
- Dateien mit neuerer `schema_version` als das Programm werden abgelehnt.
- Ein Export besteht aus `JJJJ-MM-TT_HHMM_titel.tif`, `….json` und `…_preview.jpg`
  (`export_paths`). Bei PNG stehen die Parameter zusätzlich im Bild
  (`embed_png_parameters`), `load_document("bild.png")` liest sie wieder aus.

```python
from spiro3d import load_document, build_geometry, save_document, stamp

doc = load_document("examples/rosette.json")
doc.body.radius = 0.02
geo = build_geometry(doc)                  # geo.points, geo.frames, geo.mesh
save_document(stamp(doc), "out/rosette-dick.json")   # mit Zeitstempel und Git-Commit
```

## Kurzbeispiel

```python
from spiro3d import Circle, EpicycleParams, adaptive_parameters, evaluate
from spiro3d import parallel_transport_frames, tube_mesh, write_obj

params = EpicycleParams(circles=[
    Circle(1.0, 1),
    Circle(0.42, "-7/3", phase=0.3, axis=(0.2, 0, 1)),
    Circle(0.15, 19, phase=1.1, axis=(1, 0, 0.3), precession="1/5"),
])
t = adaptive_parameters(params, 20000)        # Punkte dichter in engen Schleifen
points = evaluate(params, t)
frames = parallel_transport_frames(points)
mesh = tube_mesh(points, frames, radius=0.012, segments=12)
write_obj("rosette.obj", mesh.vertices, mesh.faces)
```

Frequenzen dürfen Brüche sein (`"-7/3"`); die Kurve schließt sich dann nach der Periode,
die `closing_period(params)` liefert. `params.to_dict()` / `EpicycleParams.from_dict()`
sind die Grundlage für das spätere JSON-Parameterformat.

## Blender

Der Kern nutzt nur `numpy`, das in Blender enthalten ist. Das Blender-Add-on (nächster
Schritt) bindet `src/spiro3d` direkt ein; im virtuellen Environment muss dafür nichts
installiert werden.
