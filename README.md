<img width="800" height="800" alt="Layout 15_cr" src="https://github.com/user-attachments/assets/bde417b1-aed5-4486-b9bc-c46f3447426e" />
# Relief Hachure Generator for QGIS

A PyQGIS script for generating traditional relief hachures (Bergstriche) from digital elevation data.

## 1. Prepare the input data

Download a DEM, such as Copernicus DEM GLO-30. Use **Warp (reproject)** to reproject it into a projected CRS with metre units. Use bilinear resampling and an appropriate resolution (e.g. 30 m).

### 1.1. Slope

1. Open Processing Toolbox and search for **Slope (GDAL)**.
2. Select the reprojected DEM and calculate slope in degrees, not percentages.
3. Rename the output raster `Slope`.

Slope determines hachure length and controls their gradual disappearance on gentle terrain.

### 1.2. Contours

1. Search for **Contour (GDAL)**.
2. Select the DEM and set the contour interval (e.g. 100 m).
3. Rename the output line layer `Contours`.

Contours determine hachure starting positions and orientation and limit their length. The interval must match `CONTOUR_INTERVAL` in the script.

### 1.3. Thalwegs

1. Search for **r.stream.extract (GRASS)**.
2. Select the DEM as elevation input and leave the accumulation input empty.
3. Set the minimum flow accumulation threshold (e.g. 50 for a 30 m DEM).
4. Save the stream raster output.
5. Use **r.to.vect (GRASS)** with the stream raster as input and feature type **line**.
6. Rename the resulting line layer `Thalwegs`.

The algorithm models downhill water flow and identifies locations where runoff accumulates. Lower thresholds produce denser drainage networks, including small gullies and dry valleys. Thalwegs act as geometric barriers, preventing hachures from crossing narrow valley floors. Both contours and thalwegs can be reused in the final map design.

### 1.4. Filter and smooth thalwegs (optional)

1. In Raster Calculator enter `"Slope@1" >= 10`.
2. Use **Polygonize (raster to vector)** with field name `DN`.
3. Use **Extract by expression** with `"DN" = 1`.
4. Use **Clip** with thalwegs as input and the extracted polygons as overlay.
5. Apply **Simplify** (e.g. 15 m tolerance) and **Smooth** (two iterations, offset 0.25).
6. Rename the final layer `Thalwegs`.

These are suggested starting values, not fixed requirements.

## 2. Configure and run the script

Load `Slope` (raster), `Contours` (lines) and `Thalwegs` (lines). Using the same projected CRS is recommended.

1. Download [Hachure_generator.py](Hachure_generator.py).
2. Open the QGIS Python Console (`Ctrl + Alt + P`) and click **Show Editor**.
3. Open the script and adjust its settings.
4. Click **Run Script**.
5. Check that hachures point downhill. If necessary, change `SIDE` from -1 to 1 or vice versa and rerun.

### Configuration parameters

Edit the SETTINGS section of the script. Distances are in metres on the ground, not millimetres on paper.

#### Input layers

| Parameter | Default | Description |
|---|---|---|
| `CONTOUR_LAYER` | `Contours` | Contour line layer name. |
| `SLOPE_LAYER` | `Slope` | Slope raster layer name; values in degrees. |
| `THALWEG_LAYER` | `Thalwegs` | Thalweg line layer name. |

#### Spacing and sampling

| Parameter | Default | Description |
|---|---|---|
| `SPACING` | `50 m` | Distance between starting points along contours. |
| `CONTOUR_INTERVAL` | `100 m` | Vertical contour interval; must match input contours. |
| `SAMPLE_STEP` | `30 m` | Maximum spacing between slope samples. |
| `MIN_VALID_FRACTION` | `0.75` | Minimum fraction of valid samples. |
| `PROBE_MIN_SLOPE` | `3°` | Lower slope bound in length calculations. |

#### Length and slope

| Parameter | Default | Description |
|---|---|---|
| `MIN_LENGTH` | `10 m` | Discard shorter hachures. |
| `MAX_LENGTH` | `1000 m` | Maximum length. |
| `SLOPE_FACTOR` | `0.85` | Multiplier of contour interval divided by tangent of slope. |
| `MIN_SLOPE` | `10°` | Discard hachures at or below this final mean slope. |
| `FULL_WIDTH_SLOPE` | `25°` | Full illumination-dependent width; width fades linearly between slope thresholds. |

#### Geometric corrections

| Parameter | Default | Description |
|---|---|---|
| `CONTOUR_FACTOR` | `0.85` | Fraction of distance to intersecting contour. |
| `THALWEG_FACTOR` | `0.85` | Fraction of distance to intersecting thalweg. |
| `CROSSING_FACTOR` | `0.90` | Fraction of distance to mutual centre-line intersection. |
| `SIDE` | `-1` | Side of contour; reverse to 1 if strokes point uphill. |
| `EPSILON` | `0.01 m` | Tolerance for ignoring contour intersections at origin. |

#### Width and illumination

| Parameter | Default | Description |
|---|---|---|
| `MIN_WIDTH` | `2 m` | Base width on illuminated slopes before reductions. |
| `MAX_WIDTH` | `40 m` | Base width on shaded slopes before reductions. |
| `MAX_WIDTH_LENGTH_RATIO` | `0.30` | Maximum width relative to final length. |
| `LIGHT_AZIMUTH` | `315°` | Light direction clockwise from north; northwest. |

#### Switches and output

| Parameter | Default | Description |
|---|---|---|
| `LIMIT_BY_CONTOURS` | `True` | Enable contour length limits. |
| `LIMIT_BY_THALWEGS` | `True` | Enable thalweg length limits. |
| `REMOVE_CROSSINGS` | `True` | Shorten intersecting centre lines. |
| `CREATE_LINES` | `False` | Generate centre-line output. |
| `CREATE_WEDGES` | `True` | Generate triangular polygons. |
| `LINE_OUTPUT` | `Bergstriche_lines` | Output line layer name. |
| `WEDGE_OUTPUT` | `Bergstriche_wedges` | Output polygon layer name. |

### Output attributes

| Field | Description |
|---|---|
| `slope_start` | Starting slope in degrees |
| `slope_mean` | Final mean slope in degrees |
| `azimuth` | Orientation clockwise from north |
| `initial_m` | Initial mean-slope-based length |
| `length_m` | Final length in metres |
| `width_m` | Final width in metres |
| `method` | Applied correction methods |
| `contour_id` | Source contour feature ID |

## 3. Save and style the results

The default output is `Bergstriche_wedges`, a temporary polygon layer. Right-click it and select **Export → Save Features As** to save it to GeoPackage. Style the hachures, contours and thalwegs as desired.

## 4. Current limitations

- Direction is controlled manually by `SIDE`, not automatically by the DEM.
- Drainage lines approximate thalwegs.
- Intersection detection uses centre lines and does not guarantee that wedge polygons never overlap.
- Parameters may require adjustment for different terrain and map scales.

