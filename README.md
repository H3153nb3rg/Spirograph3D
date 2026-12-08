# Spirograph3D

3D-Grafiken und Animationen aus einer Erweiterung der Spirographen-Logik in den Raum,
gerendert mit Blender für großformatigen Druck (bis A2 bei 360 dpi, passend zu den Epson-Druckereinstellungen).

Das Konzept steht im Projekt-Dokument „Konzept: 3D-Spirograph“.

## Aufbau

```
src/printcore/      gemeinsamer Kern aller Generatoren (nur Standardbibliothek)
  params.py         Prüfhilfen und gemeinsame Abschnitte: Licht, Kamera, Hintergrund, Ausgabe
  storage.py        JSON, Programmstand (stamp), Dateinamen (export_paths)
  metadata.py       Parameter in PNG, TIFF, SVG, PDF einbetten und auslesen; dpi im TIFF
src/spiro3d/        Geometrie-Kern (nur numpy, läuft auch im Python von Blender)
  epicycles.py      Modus D: Epizykel-Kette, Schließperiode, Hypo-/Epitrochoide
  rolling.py        Modus G: Rad auf Raumkurve (Torusknoten oder Epizykel-Führung)
  stacked.py        Modus E: gestapelte Schichten, Werte wandern mit der Höhe
  profiles.py       Verläufe mit Kurvenform (linear, Welle, Bauch, Treppe, Stützwerte …)
  sheet.py          Modus F: Fläche aus einer Kurvenschar (Band, Membran, Gitter)
  strands.py        Stränge: die Linienzüge einer Figur (eine Kurve oder viele Schichten)
  sampling.py       Abtastung nach Bogenlänge und Krümmung
  frames.py         Parallel-Transport- und Frenet-Rahmen (geschlossen oder offen)
  mesh.py           Röhre / flaches Band um die Kurve, Halbkugeln an offenen Enden
  export.py         OBJ-Export zum Ansehen ohne Blender
  vector.py         Linie als SVG/PDF, projiziert wie die Kamera
  animation.py      Zeitplan fürs Video: Drehwinkel und gezeichneter Anteil je Bild
  morph.py          Morphen: zwei Kurven gleich abtasten, ausrichten, überblenden
  params.py         Parameterformat: alle Werte eines Bildes, mit Prüfung (nutzt printcore)
  storage.py        JSON speichern/laden, Parameter in PNG und TIFF (nutzt printcore)
  pipeline.py       Parameterdatei -> Kurve, Rahmen, Netz
  __main__.py       Kommandozeile (python -m spiro3d ...)
src/voronoi3d/      Voronoi-Schichten: perforierte Platten übereinander (nur numpy)
  params.py         Parameterformat (Punkte, Zellen, Stapel, Ebenen; nutzt printcore)
  points.py         Poisson-Disk, Zufall, Raster mit Versatz, Lloyd-Glättung
  cells.py          Voronoi über Halbebenen, Einrücken, abgerundete Löcher
  layers.py         Zellen und Löcher je Ebene (base, split, own)
  plate.py          Platte mit Löchern -> Netz (Ober-, Unterseite, Wände)
  vector.py         Ebenen als SVG/PDF (Flächen oder Schnittkonturen)
  __main__.py       Kommandozeile (python -m voronoi3d ...)
blender/spiro3d_blender/  Blender-Add-on Spiro3D (Panel, Live-Vorschau, Szene, Export)
blender/voronoi3d_blender/ Blender-Add-on Voronoi3D (Ebenenliste, Materialien, Export)
blender/printcore_blender/ gemeinsame Blender-Teile: Licht, Boden, Welt, Kamera, Render, Video
scripts/            build_addon.py (Zip bauen), render.py (Rendern ohne Oberfläche)
tests/              pytest (tests/blender nur mit bpy)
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
python -m spiro3d svg examples/rosette.json -o out/rosette.svg   # Linie als SVG
python -m spiro3d pdf examples/rosette.json -o out/rosette.pdf   # Linie als PDF
python -m spiro3d new out/mein-motiv.json          # neue Datei mit allen Standardwerten
```

## Parameterformat

Jedes Bild wird durch eine JSON-Datei vollständig beschrieben
(Beispiel: [`examples/rosette.json`](examples/rosette.json)). Gruppen:

| Gruppe | Inhalt |
| --- | --- |
| `schema_version`, `generator`, `created` | Aufbau der Datei, Programmversion und Git-Commit, Zeitpunkt |
| `title`, `seed` | Name (auch für den Dateinamen), Startwert für alle Zufallsfunktionen |
| `geometry` | `mode: epicycles` (Modus D, Kreise; Frequenzen als Zahl oder Bruch `"-7/3"`), `mode: layers` (Modus E, siehe unten), `mode: surface` (Modus F, siehe unten) oder `mode: rolling` (Modus G, siehe unten) |
| `sampling` | Anzahl Punkte, Gewicht der Krümmung |
| `body` | Röhre oder Band, Radius, Dickenverlauf, Rahmen (parallel/frenet), Verdrillung |
| `material` | Farbe, Farbverlauf entlang der Kurve (`gradient`) oder von unten nach oben (`height`), Rauheit, Metall, Glas |
| `lighting` | Hauptlicht (Richtung, Größe, Stärke), Fülllicht, Umgebung, Schattenfänger |
| `camera` | orthografisch/perspektivisch, Blickrichtung, Brennweite, Rand |
| `background` | transparent oder Farbe |
| `output` | Papierformat (A2 bis A5 oder eigene Maße), Ausrichtung, dpi, Dateityp, Render-Samples; `pixels` wird berechnet |
| `vector` | Linie als SVG/PDF: Strichstärke, Tiefenwirkung, Reihenfolge, Freistellen, Ausdünnen (siehe unten) |
| `animation` | Video: Größe, Bildrate, Dauer, Drehung von Figur oder Kamera, optional Zeichnen und Morphen (siehe unten) |

Regeln:

- Beim Speichern stehen **alle** Werte in der Datei, auch Standardwerte.
- Beim Laden dürfen Werte fehlen (Standardwert), unbekannte Schlüssel und ungültige
  Werte werden mit Pfad gemeldet, z. B. `body.radius: muss größer als 0 sein`.
- Dateien mit neuerer `schema_version` als das Programm werden abgelehnt.
- Ein Export besteht aus `JJJJ-MM-TT_HHMM_titel.tif`, `….json` und `…_preview.jpg`
  (`export_paths`). Die Parameter stehen zusätzlich im Bild: bei PNG als iTXt-Block
  (`embed_png_parameters`), bei TIFF im Tag ImageDescription (`embed_tiff_parameters`,
  setzt dort auch die dpi, damit Druckprogramme das Papierformat erkennen).
  `load_document("bild.png")` bzw. `load_document("bild.tif")` liest sie wieder aus.
  Genauso bei SVG und PDF: `load_document("linie.svg")` / `load_document("linie.pdf")`.

```python
from spiro3d import load_document, build_geometry, save_document, stamp

doc = load_document("examples/rosette.json")
doc.body.radius = 0.02
geo = build_geometry(doc)                  # geo.points, geo.frames, geo.mesh
save_document(stamp(doc), "out/rosette-dick.json")   # mit Zeitstempel und Git-Commit
```

## Modus E: Gestapelte Schichten

Viele Figuren aus Modus D liegen übereinander, wie bei einer Vase oder einem Turm. Mit
der Höhe wandern Breite, Drehung und beliebige Radien oder Phasen der Kreise, jeweils
mit eigener Kurvenform. Beispiele: [`examples/vase-schichten.json`](examples/vase-schichten.json),
[`examples/turm-streben.json`](examples/turm-streben.json) (mit senkrechten Linien).

```json
"geometry": {
  "mode": "layers",
  "base": {"circles": [{"radius": 0.7, "freq": 1}, {"radius": 0.22, "freq": -6}]},
  "layers": 36,
  "height": 1.1,
  "scale": {"start": 0.55, "end": 1.0, "shape": "bulge", "power": 1.5},
  "rotation_deg": {"start": 0, "end": 40, "shape": "smooth"},
  "ramps": [{"circle": 2, "value": "radius", "start": 0.22, "end": 0.06,
             "shape": "sine", "cycles": 1.5}],
  "verticals": 0
}
```

| Wert | Bedeutung |
| --- | --- |
| `base` | Figur jeder Schicht: `circles` wie in Modus D (meist flach, Achse z) |
| `layers` | Anzahl Schichten (mindestens 2) |
| `height` | Höhe des Stapels im Verhältnis zur Breite der Grundfigur (2 · Summe der Radien) |
| `scale` | Verlauf der Breite (Faktor), unten `start`, oben `end` |
| `rotation_deg` | Verlauf der Drehung um die senkrechte Achse in Grad |
| `ramps` | Verläufe einzelner Kreiswerte: `circle` (Nummer ab 1), `value` (`radius` oder `phase` im Bogenmaß), Werte absolut |
| `verticals` | senkrechte Linien durch die Punkte mit gleichem Kurvenparameter in allen Schichten, an den Enden abgerundet |

Jeder Verlauf hat `start`, `end` und eine Kurvenform `shape`:

| `shape` | Verlauf von unten nach oben | wirkt mit |
| --- | --- | --- |
| `linear` | gleichmäßig | |
| `smooth` | sanft an und aus | |
| `ease_in` / `ease_out` | langsam beginnen / langsam enden | `power` (Stärke) |
| `sine` | Welle start → end → start | `cycles` (Wellen), `phase` (Versatz in Wellen) |
| `triangle` | Zickzack mit geraden Flanken | `cycles`, `phase` |
| `bulge` | Bauch: unten und oben `start`, Mitte `end` | `power` |
| `steps` | Treppe | `cycles` (Anzahl Stufen, mindestens 2) |
| `points` | frei über Stützwerte 0..1 in gleichen Abständen, weich verbunden ohne Überschwingen | `points`, z. B. `[0, 1, 0.3, 0.8]` |

Frequenzen und Präzession wandern nicht, damit alle Schichten sich nach derselben
Periode schließen. `sampling.points` gilt für die ganze Figur und wird auf die
Schichten verteilt (bei 36 Schichten sind 150 000 bis 200 000 Punkte ein guter Wert).
Beim Zeichnen im Video wächst der Stapel Schicht für Schicht, die senkrechten Linien
wachsen mit. Die Vektorausgabe schreibt jede Schicht als eigenen Linienzug. Morphen
geht zwischen zwei Figuren aus Modus E mit gleich vielen Schichten und senkrechten
Linien; jede Schicht geht in die gleiche Schicht der Zielfigur über.

## Modus F: Fläche aus einer Kurvenschar

Dieselbe Kurvenschar wie in Modus E, aber die Kurven werden zu einer Fläche verbunden.
Der Anteil s läuft von der ersten zur letzten Kurve; Breite, Drehung und die Verläufe
der Kreiswerte (`scale`, `rotation_deg`, `ramps`, alle Kurvenformen wie oben) wandern mit s.
Beispiele: [`examples/band-offen.json`](examples/band-offen.json),
[`examples/membran.json`](examples/membran.json).

```json
"geometry": {
  "mode": "surface",
  "base": {"circles": [{"radius": 0.7, "freq": 1}, {"radius": 0.25, "freq": -5}]},
  "rows": 60,
  "height": 0.45,
  "scale": {"start": 1.0, "end": 0.7, "shape": "smooth"},
  "rotation_deg": {"start": 0, "end": 30},
  "ramps": [],
  "s_closed": false,
  "t_start": 0.1,
  "t_span": 0.6,
  "display": "sheet",
  "thickness": 0.004,
  "grid_curves": 12,
  "grid_lines": 24
}
```

| Wert | Bedeutung |
| --- | --- |
| `rows` | Auflösung der Fläche in s (Anzahl Kurven im Netz) |
| `height` | Anstieg über die Schar im Verhältnis zur Breite: 0 = **Membran** in einer Ebene, größer = aufsteigendes **Band** |
| `t_start`, `t_span` | welcher Teil der Kurve (Anteile der Periode): `t_span` 1 = einmal ganz herum, kleiner = offen mit Lücke, durch die man die gegenüberliegende Seite sieht |
| `s_closed` | letzte Kurve wieder mit der ersten verbinden (Schlauch); passt zu `height` 0 und Verläufen, die oben beim Startwert ankommen (Welle, Bauch) |
| `display` | `sheet` (Fläche), `grid` (nur Linien als Röhren mit `body.radius`) oder `both` |
| `thickness` | Dicke der Fläche; 0 = hauchdünn ohne Kanten |
| `grid_curves`, `grid_lines` | Gitter: Kurven der Schar und Linien quer dazu |

`sampling.points` ist die Zahl der Flächenpunkte (Kurven × Punkte je Kurve). Eine ganz
flache Membran (`height` 0) liegt dort doppelt, wo sich die Kurven kreuzen; schon ein
kleiner Anstieg (z. B. 0.1) trennt die Lagen. Beim Zeichnen im Video wächst die Fläche
von der ersten zur letzten Kurve. Die Vektorausgabe zeichnet die Kurven der Schar und
die Querlinien. Morphen gibt es für Modus F noch nicht.

## Modus G: Rad auf Raumkurve

Ein Rad rollt entlang einer geschlossenen Führungskurve; die Radscheibe steht quer zur
Kurve, ausgerichtet durch einen Rahmen. Beispiel: [`examples/kleeblatt-spule.json`](examples/kleeblatt-spule.json).

```json
"geometry": {
  "mode": "rolling",
  "guide": {"type": "torus_knot", "p": 2, "q": 3, "major": 1.0, "minor": 0.4},
  "turns": "91/2",
  "pen": 0.11,
  "phase": 0.0,
  "frame": "parallel",
  "twist": 0,
  "guide_samples": 20000
}
```

| Wert | Bedeutung |
| --- | --- |
| `guide` | Führungskurve: `torus_knot` (p Umläufe um z, q um die Seele, Radien `major`/`minor`) oder `epicycles` mit `circles` wie in Modus D |
| `turns` | Radumdrehungen pro Umlauf, Zahl oder Bruch a/b; die Kurve schließt sich nach b Umläufen. Entspricht Länge / (2π · Radradius) |
| `pen` | Abstand des Stifts vom Radmittelpunkt |
| `phase` | Startwinkel des Rades |
| `frame` | `parallel` (ruhig, ohne Verdrehung) oder `frenet` (folgt der Krümmung, kann an Wendestellen springen) |
| `twist` | zusätzliche ganze Drehungen des Rahmens pro Umlauf (nur `parallel`) |

`python -m spiro3d check` zeigt Umläufe und den passenden Radradius an, im Blender-Panel
steht dieselbe Info unter den Rad-Reglern.

## Vektorausgabe (SVG/PDF)

Die Kurve als reine Linie, ohne Licht und Schatten, z. B. für einen Plotter, als
scharfe Kontur oder zum Weiterbearbeiten in Inkscape/Illustrator. Projektion und
Ausschnitt entsprechen der Kamera (`camera`), die Seitengröße kommt aus `output`
(A2 ergibt eine Seite 420 x 594 mm). Die Parameter stehen in der Datei
(SVG: `<metadata id="spiro3d">`, PDF: Info-Eintrag `/Spiro3D`).

```json
"vector": {
  "points": 100000,
  "stroke_mm": 0.3,
  "depth_width": 0.0,
  "simplify_mm": 0.02,
  "pieces": 200,
  "color_mode": "material",
  "order": "curve",
  "halo_mm": 0.0,
  "background": false
}
```

| Wert | Bedeutung |
| --- | --- |
| `points` | Abtastung vor dem Ausdünnen (dichter als für das Netz, die Datei bleibt trotzdem klein) |
| `stroke_mm` | Strichstärke in mm |
| `depth_width` | 0 = gleichmäßig; bis 1 werden nahe Linien bis 1,5-fach dicker, ferne bis 0,5-fach dünner |
| `simplify_mm` | erlaubte Abweichung beim Ausdünnen (Ramer-Douglas-Peucker), 0 = alle Punkte |
| `pieces` | Abschnitte für Farbverlauf, Tiefenbreite und Reihenfolge; für Verdecken 2000 und mehr |
| `color_mode` | `material` (Farbe bzw. Verlauf aus `material`) oder `black` |
| `order` | `curve`: in Zeichenreihenfolge, ideal für Plotter. `depth`: hinten zuerst |
| `halo_mm` | Rand in Hintergrundfarbe um jede Linie. Mit `order: depth` unterbrechen vordere Linien die hinteren an Kreuzungen, das wirkt räumlich |
| `background` | Hintergrundfarbe als Fläche mitschreiben (nur bei `background.mode: color`) |

Für einen Plotter: `order: curve`, `halo_mm: 0`, `depth_width: 0`, `color_mode: black`.
Für den Druck mit Raumwirkung z. B.: `order: depth`, `halo_mm: 0.6`, `depth_width: 0.7`,
`pieces: 3000`, `stroke_mm: 0.8`.

```python
from spiro3d import load_document, write_vector
doc = load_document("examples/kleeblatt-spule.json")
doc.vector.order, doc.vector.halo_mm = "depth", 0.6
write_vector(doc, "out/spule.pdf")      # Endung bestimmt das Format
```

## Animation (Video)

Die fertige Figur dreht sich, oder die Kamera fährt um sie herum. Auf Wunsch zeichnet
sich die Kurve dabei selbst. Ausgabe ist ein MP4 (H.264) in 4K oder eine Folge von
PNG-Bildern. Licht, Material, Blickrichtung und Rand kommen aus dem Dokument wie beim
Druckbild; nur Bildgröße, Renderer und Samples stehen in `animation`.

```json
"animation": {
  "width_px": 3840, "height_px": 2160, "fps": 30, "duration_s": 12.0,
  "orbit": "object", "orbit_deg": 360.0, "orbit_easing": "linear",
  "draw": false, "draw_start_s": 0.5, "draw_end_s": 10.0,
  "draw_easing": "smooth", "draw_speed": "pen",
  "morph": false, "morph_to": null, "morph_start_s": 1.0, "morph_end_s": 9.0,
  "morph_easing": "smooth", "morph_return": false,
  "engine": "cycles", "render_samples": 128, "file": "mp4", "quality": "high"
}
```

| Wert | Bedeutung |
| --- | --- |
| `width_px`, `height_px`, `fps`, `duration_s` | Videogröße (gerade Zahlen), Bildrate, Länge in Sekunden |
| `orbit` | `object`: die Figur dreht sich um die senkrechte Achse durch ihre Mitte, Licht und Kamera stehen, die Schatten wandern. `camera`: die Kamera fährt um die Figur, das Licht steht. `none`: keine Drehung |
| `orbit_deg` | Winkel über das ganze Video. 360 mit `linear` ergibt eine nahtlose Schleife |
| `orbit_easing` | `linear`, `smooth` (sanft an und aus), `ease_out` (sanft aus) |
| `draw` | die Kurve zeichnet sich selbst, von `draw_start_s` bis `draw_end_s`, danach steht sie |
| `draw_speed` | `pen`: Tempo des Stifts (in engen Schleifen langsamer), `even`: gleichmäßig nach Länge |
| `morph`, `morph_to` | die Figur aus `geometry` verwandelt sich in die Figur `morph_to` (eine Geometrie wie `geometry`, Modus D oder G) |
| `morph_start_s`, `morph_end_s`, `morph_easing` | Zeitraum und Verlauf des Morphens |
| `morph_return` | hin und zurück im selben Zeitraum, Umkehr in der Mitte; mit voller Drehung eine Schleife |
| `engine`, `render_samples` | Renderer und Samples für das Video (unabhängig vom Druckbild) |
| `file`, `quality` | `mp4` (Qualität `high`, `perceptually_lossless`, `medium`) oder `png` (Einzelbilder) |

Beim Morphen werden beide Kurven mit derselben Punktzahl gleichmäßig nach Länge
abgetastet; Startpunkt und Richtung der Zielkurve werden so gewählt, dass die Punkte im
Mittel kurze Wege haben. Jedes Bild ist eine gewichtete Mitte der beiden Kurven, Röhre
und Rahmen werden für jedes Bild neu gebaut. Körper, Material und Licht gelten für beide
Figuren. Beispiel: [`examples/rosette-zu-kleeblatt.json`](examples/rosette-zu-kleeblatt.json)
(12 s, volle Drehung, Rosette zur Kleeblatt-Spule und zurück).

Der Bildausschnitt bleibt während Drehung und Morphen fest und ist so gewählt, dass die Figur in
jeder Lage mit dem Rand aus `camera.margin` ins Bild passt.

Renderzeit: 12 s bei 30 fps sind 360 Bilder in 4K. Mit Cycles auf der RTX 4060 Ti ist
grob mit einigen Sekunden je Bild zu rechnen; Eevee ist deutlich schneller. Lange Videos
am besten ohne Oberfläche rendern (siehe unten, `--video`), vorher eine kleine Probe:

```powershell
& "...\blender.exe" -b -P scripts\render.py -- motiv.json --out probe --video --percent 25 --samples 16 --frames 60
& "...\blender.exe" -b -P scripts\render.py -- motiv.json --out video --video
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

## Voronoi-Schichten (voronoi3d)

Zweiter Generator: 4 bis 12 dünne Platten liegen übereinander, ihre Löcher entstehen
aus Voronoi-Zellen. Licht von schräg oben wirft die Kanten jeder Platte als Schatten
auf die Ebenen darunter. Parameterformat, Speichern und Parameter in den Bilddateien
folgen denselben Regeln wie spiro3d (gemeinsamer Kern `printcore`). Längen in mm auf
dem Blatt. Beispiele: [`examples/voronoi-ozean.json`](examples/voronoi-ozean.json), mit Dichtebild
[`examples/voronoi-verlauf.json`](examples/voronoi-verlauf.json) und als Video mit
organischem Rauschen [`examples/voronoi-stroemung.json`](examples/voronoi-stroemung.json).

```bash
python -m voronoi3d new out/ozean.json            # Beispiel mit allen Standardwerten
python -m voronoi3d check out/ozean.json --cells  # prüfen, Zellen und Löcher je Ebene
python -m voronoi3d obj out/ozean.json            # Platten als OBJ (mm)
python -m voronoi3d svg out/ozean.json            # Ebenen als SVG, Parameter eingebettet
python -m voronoi3d pdf out/ozean.json
python -m voronoi3d frames out/ozean.json --every 10   # Animation: Draufsicht je Bild (SVG)
```

| Gruppe | Inhalt |
| --- | --- |
| `points` | `distribution` (`poisson`, `random`, `jitter_grid`), `min_distance_mm` (Zellgröße), `relax` (Lloyd-Schritte) |
| `density` | Dichtefeld: wo die Zellen klein und wo sie groß sind, siehe unten |
| `cells` | `margin_mm` (Rand ohne Löcher), `edge_holes` (`clip` oder `drop`), `min_hole_area_mm2`, `segment_mm` (Feinheit der Rundungen) |
| `stack` | `spacing_mm` (Luft zwischen zwei Platten), `thickness_mm`, `bevel_mm` (Kantenfase, nur im Render) |
| `layers` | Liste von unten nach oben, jede Ebene mit allen Werten, siehe unten |
| `lighting`, `camera`, `background`, `output` | wie spiro3d; Standard hier: Kamera senkrecht von oben, kein Schattenfänger |
| `vector` | `style` (`fill` oder `cut`), `stroke_mm`, `one_file_per_layer` |
| `animation` | Video, siehe unten |

| Ebene | Bedeutung |
| --- | --- |
| `solid` | geschlossene Platte ohne Löcher (z. B. Grund) |
| `cells` | `base`: Zellen der Grundverteilung, `split`: Zellen der Ebene darunter feiner geteilt, `own`: eigene Verteilung |
| `point_scale` | bei `split`/`own`: Punktabstand relativ zu `points.min_distance_mm` |
| `web_mm` | Stegbreite zwischen zwei Löchern |
| `corner_radius_mm` | Abrundung der Löcher |
| `hole_share` | Anteil der Zellen, die ein Loch werden; bei `base` wählt ein höherer Anteil dieselben Zellen und weitere |
| `hole_choice` | bei `base`: `shared` (Standard) nimmt dieselben Zellen wie die anderen Ebenen, die Löcher liegen übereinander; `own` wählt die Löcher dieser Ebene unabhängig |
| `shift_mm` | `[x, y]`, verschiebt das Zellmuster der Ebene (bei `base` und `own`); was über den Blattrand geht, kommt gegenüber wieder herein. Standard `[0, 0]` |
| `color`, `material`, `roughness`, `metallic`, `subsurface` | Aussehen (Material-Presets: `paper`, `felt`, `matte_plastic`, `wood`, `metal`) |

Der Schatten einer Kante fällt um (Abstand + Dicke) / tan(Lichthöhe) neben die Kante;
`check` zeigt den Wert an.

**Dichte** (`density`): Jede Stelle des Blatts bekommt einen Wert 0 bis 1. Bei 0 gilt
der Punktabstand `points.min_distance_mm` (kleine Zellen), bei 1 der `range`-fache
(große Zellen), dazwischen nach `gamma` gekrümmt (< 1 mehr weite, > 1 mehr dichte
Bereiche). `invert` tauscht dicht und weit. Die Dichte wirkt auf die Grundzellen und
ebenso auf Ebenen mit eigenen oder geteilten Zellen; das Glätten (`relax`) gewichtet
nach ihr und ebnet sie daher nicht ein.

| `mode` | Wert 0 (dicht) bis 1 (weit) | Parameter |
| --- | --- | --- |
| `none` | überall gleich (Standard) | |
| `image` | Graustufen eines PNG, dunkel = dicht | `image` |
| `radial` | dicht in der Mitte, weit ab dem Radius | `center` `[x, y]` relativ zum Blatt (0 0 links unten), `radius` (Anteil der Diagonale) |
| `linear` | Verlauf | `angle_deg` (0 = links dicht, rechts weit) |
| `noise` | organisches Rauschen, Lage aus dem Seed | `scale_mm` (Strukturgröße), `octaves` (Feinheit 1 bis 6) |
| `spots` | dichte Flecken, Lage aus dem Seed | `spots` (Anzahl), `spot_size_mm` |
| `waves` | Wellenbänder | `scale_mm` (Abstand), `angle_deg` |

Das PNG bei `image` (Graustufen oder Farbe, 1 bis 16 bit) wird auf das ganze Blatt
gestreckt; Transparenz zählt als Weiß. Relative Pfade gelten vom Ordner der
Parameterdatei aus (in Blender vom Ordner der .blend-Datei; `//` am Anfang ist erlaubt).
Das Bild selbst steht nicht in den exportierten Dateien, nur sein Pfad: Wer ein Motiv
weitergibt, gibt das PNG mit. Tipp: In dichten Bereichen werden die Zellen klein, die
Stege (`web_mm`) bleiben gleich breit; dort entstehen daher kleinere oder gar keine Löcher.

Dateien mit `schema_version` 1 (`points.density_image`, `points.density_range`) werden
beim Laden umgestellt.

**Animation** (`animation`): ein Video, in dem sich die Schichten in der Ebene verändern;
Kamera und Licht stehen still. Das Video ist eine Schleife: Alle Abläufe laufen
ganzzahlig oft durch (`*_cycles`), das letzte Bild geht nahtlos ins erste über.

| Wert | Bedeutung |
| --- | --- |
| `width_px`, `height_px`, `fps`, `duration_s` | Videoformat (Standard 4K, 30 fps, 12 s). Das Blatt im Video: lange Seite wie im Druck, kurze nach dem Seitenverhältnis, die Zellen sind also so groß wie im Druck |
| `drift_mm`, `drift_scale_mm`, `drift_cycles` | **Position**: die Punkte wandern bis zu `drift_mm` in einem fließenden Feld mit Wellenlänge `drift_scale_mm`; Nachbarn bewegen sich gemeinsam |
| `density_move`, `density_cycles` | **Anzahl**: das Dichtefeld wandert auf einem Kreis (Radius als Anteil des Blatts), `noise` verändert sich zusätzlich selbst. Wo es dichter wird, entstehen Zellen, wo es lichter wird, vergehen sie. Wirkt nur mit einer Dichte (`mode` nicht `none`) |
| `fade` | **Größe**: wie sanft Löcher aus dem Nichts wachsen und wegschrumpfen (0.01 bis 1) |
| `breathe`, `breathe_cycles` | Löcher pulsieren: werden periodisch um diesen Anteil kleiner, jedes mit eigener Phase |
| `engine`, `render_samples`, `file` (`mp4`, `png`), `quality` | wie Spiro3D |

Technik: Jede Punktquelle hat einen festen Vorrat an Punkten mit einer Rangfolge
(„weitester Punkt zuerst“). Die Dichte bestimmt, bis zu welchem Rang Punkte aktiv sind;
die Zellen sind gewichtete Voronoi-Zellen (Power-Diagramm), in denen ein neuer Punkt
mit kleinem Gewicht beginnt. So wachsen Zellen und Löcher stetig, nichts springt.
`python -m voronoi3d frames` zeigt die Bilder ohne Blender als SVG oder PDF.

**In Blender** (Add-on Voronoi3D, Reiter **Voronoi3D** in der Seitenleiste): gleiche
Bedienung wie Spiro3D, dazu eine Ebenenliste (oberste Ebene oben) mit Hinzufügen
(Kopie der aktiven Ebene), Entfernen und Verschieben, und ein Knopf für einen neuen
Seed. Wechselt man das Material einer Ebene, übernimmt sie dessen typische Rauheit,
Metall- und Streuwerte; danach lassen sich alle drei frei ändern.

- Je Ebene entsteht ein Objekt *Voronoi3D Ebene 01* … (01 unten) mit eigenem Material:
  Principled BSDF in der Ebenenfarbe, je Material eine feine Oberfläche (Papierfasern,
  Filz mit Sheen, Holzmaserung, fein gekörntes Metall, glatter Kunststoff).
- Das Licht ist parallel (zwei Sonnen): Helligkeit und Schattenlänge sind auf dem
  ganzen Blatt gleich. `key_size` bestimmt wie bei Spiro3D die Weichheit,
  `key_strength` 1 macht eine weiße Fläche, die senkrecht zum Licht steht, gerade weiß.
- Die Kamera zeigt von oben genau das Blatt; Einheit in Blender ist der Meter.
- Nur Formänderungen (Punkte, Dichte, Zellen, Stapel, Stege, Rundungen, Lochanteil,
  Format) berechnen die Platten neu, bei A2 einige Sekunden. Farbe, Material, Licht und
  Kamera ändern sich sofort.
- Panel *Dichte*: Modus und nur die Regler, die zu ihm gehören.
- Panel *Animation (Video)*: *Animation vorbereiten* legt das Video in die Zeitleiste
  (Leertaste spielt ab; jedes Bild wird neu berechnet, das Abspielen ist daher langsam,
  Pfeiltasten springen Bild für Bild). Jede Änderung an einem Regler kehrt zum
  Standbild zurück. *Video rendern und speichern* schreibt MP4 oder PNG-Bilder; lange
  Videos besser ohne Oberfläche mit `scripts/render.py --video` (wie bei Spiro3D).

## Blender-Add-on

Es gibt zwei Add-ons, Spiro3D und Voronoi3D; sie lassen sich nebeneinander installieren
und folgen demselben Aufbau. Dieser Abschnitt beschreibt Spiro3D, die Unterschiede von
Voronoi3D stehen oben unter „Voronoi-Schichten“.

Das Add-on zeigt alle Parameter in der Seitenleiste des 3D-Viewports (Taste **N**,
Reiter **Spiro3D**), baut bei jeder Änderung eine Vorschau mit Licht, Schatten und
Kamera und rendert auf Knopfdruck das Druckbild. Voraussetzung: Blender 4.2 oder neuer.

**Bauen und installieren**

```bash
python scripts/build_addon.py        # -> dist/spiro3d-0.9.0.zip, dist/voronoi3d-0.1.0.zip
```

In Blender: *Bearbeiten > Einstellungen > Erweiterungen*, oben rechts im Menü
*Von Datei installieren…* und das Zip wählen. Der Kern braucht nur `numpy`, das in
Blender enthalten ist; im Blender-Python muss nichts installiert werden.

**Bedienung**

- *Spiro3D*: Titel, Seed, Live-Vorschau an/aus, Punkte der Vorschau, Laden/Speichern
  (JSON, oder Parameter aus PNG, TIFF, SVG oder PDF), Beispiel laden.
- *Geometrie*: Modus (D, E, F oder G), Liste der Kreise (Radius, Frequenz als Zahl oder
  Bruch, Phase, Achse, Präzession), Punkte für den Druck, Krümmungsgewicht. In Modus E
  zusätzlich Schichten, Höhe, senkrechte Linien, die Verläufe *Breite* und *Drehung* und
  eine Liste *Verläufe der Kreiswerte* (+ legt einen Verlauf für den aktiven Kreis an).
  Je Verlauf: unten, oben, Kurvenform und nur die Felder, die bei dieser Form wirken.
  In Modus F statt des Stapels: Darstellung (Fläche, Gitter, beides), Höhe, Auflösung,
  Schar geschlossen, Anfang und Länge auf der Kurve, Dicke, Gitterlinien.
- *Körper*, *Material*, *Licht*, *Kamera und Hintergrund*, *Ausgabe*, *Vektor*: alle übrigen Werte
  des Parameterformats.
- *Ausgabe > Druckbild rendern und speichern*: rendert in voller Größe und schreibt
  Bild, JSON und JPEG-Vorschau in den Exportordner. Blender ist währenddessen blockiert.
- *Vektor (SVG/PDF) > Vektor exportieren*: schreibt SVG, PDF oder beides und das JSON
  in den Exportordner, mit demselben Dateinamen wie das Druckbild. Die Regler dieses
  Bereichs ändern die 3D-Vorschau nicht.
- *Animation (Video)*: Größe, Dauer, Drehung, Zeichnen, Renderer. *Animation vorbereiten*
  legt die Animation mit den Vorschau-Punkten in die Zeitleiste; mit der Leertaste lässt
  sie sich im Viewport abspielen. Jede Änderung an einem anderen Regler kehrt zum Standbild
  zurück. *Video rendern und speichern* schreibt MP4 oder PNG-Bilder und das JSON.
  Zum Morphen: Zielfigur einstellen, *Aktuelle Form als Ziel*, dann die Startfigur
  einstellen; oder das Ziel *Aus Datei* laden. *Start und Ziel tauschen* zeigt die
  Zielfigur zum Bearbeiten und merkt sich die bisherige als Ziel.
- F12 rendert ein Probebild in der eingestellten *Vorschau-Render %*-Größe.

Das Add-on legt eigene Objekte in der Sammlung *Spiro3D* an (Netz, Kamera, zwei
Flächenleuchten, Schattenfänger-Boden). Würfel, Lampe und Kamera der Startdatei werden
beim ersten Start ausgeblendet. Regler speichern Zahlen mit 32 bit; beim Speichern
aus der Oberfläche werden sie auf die kürzeste passende Dezimalzahl gerundet.

**Rendern ohne Oberfläche (z. B. auf dem Rechner mit der RTX 4060 Ti)**

```powershell
& "C:\Program Files\Blender Foundation\Blender 4.2\blender.exe" -b -P scripts\render.py -- motiv.json --out export
# Probe: 25 % Größe, 64 Samples
& "...\blender.exe" -b -P scripts\render.py -- motiv.json --out probe --percent 25 --samples 64
```

Das Skript erkennt am Eintrag `generator` der Datei, ob sie zu Spiro3D oder Voronoi3D
gehört, und nutzt das Add-on aus dem Repository oder, falls kein Repository da ist, die
installierte Erweiterung. Cycles verwendet automatisch die Grafikkarte (OptiX/CUDA).

**Tests in Blender**

`tests/blender` läuft nur, wenn das Modul `bpy` verfügbar ist (sonst übersprungen).
Getestet mit `bpy` 5.3 unter Python 3.13:

```bash
pip install bpy      # Blender als Python-Modul, braucht die passende Python-Version
pytest tests/blender
```
