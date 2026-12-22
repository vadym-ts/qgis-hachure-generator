
import math
from qgis.core import *
from qgis.PyQt.QtCore import QVariant

# ==========================================
# SETTINGS
# ==========================================

# Input layers
CONTOUR_LAYER = "Contours"
SLOPE_LAYER = "Slope"
THALWEG_LAYER = "Thalwegs"

# Spacing and contour interval
SPACING = 50.0
CONTOUR_INTERVAL = 100.0

# Slope sampling
SAMPLE_STEP = 30.0
MIN_VALID_FRACTION = 0.75
PROBE_MIN_SLOPE = 3.0

# Length settings
MIN_LENGTH = 10.0
MAX_LENGTH = 1000.0

# Gradual disappearance on gentle slopes
MIN_SLOPE = 10.0
FULL_WIDTH_SLOPE = 25.0

# Shortening factors
SLOPE_FACTOR = 0.85
CONTOUR_FACTOR = 0.85
THALWEG_FACTOR = 0.85
CROSSING_FACTOR = 0.90

# Direction
SIDE = -1

# Wedge width
MIN_WIDTH = 2.0
MAX_WIDTH = 40.0
MAX_WIDTH_LENGTH_RATIO = 0.30

# Illumination
LIGHT_AZIMUTH = 315.0

# Enable individual corrections
LIMIT_BY_CONTOURS = True
LIMIT_BY_THALWEGS = True
REMOVE_CROSSINGS = True

# Output options
CREATE_LINES = False
CREATE_WEDGES = True

LINE_OUTPUT = "Bergstriche_lines"
WEDGE_OUTPUT = "Bergstriche_wedges"

EPSILON = 0.01

# ==========================================
# INPUT VALIDATION
# ==========================================

project = QgsProject.instance()


def get_layer(name):

    layers = project.mapLayersByName(name)

    if len(layers) != 1:
        raise Exception(
            f"Missing or duplicate layer: {name}"
        )

    return layers[0]


def validate_lines(layer):

    if not isinstance(layer, QgsVectorLayer):
        raise Exception(f"Invalid vector: {layer.name()}")

    if layer.geometryType() != QgsWkbTypes.LineGeometry:
        raise Exception(f"Expected lines: {layer.name()}")


contours = get_layer(CONTOUR_LAYER)
slope_raster = get_layer(SLOPE_LAYER)

validate_lines(contours)

if contours.crs().mapUnits() != QgsUnitTypes.DistanceMeters:
    raise Exception("Use a metric CRS.")

if not isinstance(slope_raster, QgsRasterLayer):
    raise Exception("Slope must be a raster.")

if not slope_raster.isValid():
    raise Exception("Invalid slope raster.")

if LIMIT_BY_THALWEGS:
    thalwegs = get_layer(THALWEG_LAYER)
    validate_lines(thalwegs)

if min(SPACING, CONTOUR_INTERVAL, SAMPLE_STEP) <= 0:
    raise Exception("Invalid spacing or sampling step.")

if not 0 < MIN_LENGTH <= MAX_LENGTH:
    raise Exception("Invalid length limits.")

if not 0 <= MIN_SLOPE < FULL_WIDTH_SLOPE < 90:
    raise Exception("Invalid slope thresholds.")

if not 0 < PROBE_MIN_SLOPE < 90:
    raise Exception("Invalid probe slope.")

if not 0 < MIN_WIDTH <= MAX_WIDTH:
    raise Exception("Invalid width limits.")

if MAX_WIDTH_LENGTH_RATIO <= 0:
    raise Exception("Invalid width/length ratio.")

if SIDE not in (-1, 1):
    raise Exception("SIDE must be 1 or -1.")

if not CREATE_LINES and not CREATE_WEDGES:
    raise Exception("Enable at least one output.")

for factor in [
    SLOPE_FACTOR,
    CONTOUR_FACTOR,
    THALWEG_FACTOR,
    CROSSING_FACTOR,
    MIN_VALID_FRACTION
]:
    if not 0 < factor <= 1:
        raise Exception("Invalid factor.")

slope_provider = slope_raster.dataProvider()

slope_transform = QgsCoordinateTransform(
    contours.crs(),
    slope_raster.crs(),
    project
)

# ==========================================
# GEOMETRY FUNCTIONS
# ==========================================


def get_parts(geom):

    if geom.isNull() or geom.isEmpty():
        return []

    if geom.isMultipart():
        return geom.asGeometryCollection()

    return [geom]


def project_point(start, azimuth, distance):

    return QgsPointXY(
        start.x() + distance * math.sin(azimuth),
        start.y() + distance * math.cos(azimuth)
    )


def make_line(start, azimuth, length):

    return QgsGeometry.fromPolylineXY([
        QgsPointXY(start),
        project_point(start, azimuth, length)
    ])


def make_wedge(start, azimuth, length, width):

    left = project_point(
        start, azimuth - math.pi / 2, width / 2
    )

    right = project_point(
        start, azimuth + math.pi / 2, width / 2
    )

    tip = project_point(
        start, azimuth, length
    )

    return QgsGeometry.fromPolygonXY([[
        left, right, tip, left
    ]])


# ==========================================
# SLOPE FUNCTIONS
# ==========================================


def sample_slope(point):

    rp = slope_transform.transform(
        QgsPointXY(point)
    )

    value, ok = slope_provider.sample(rp, 1)

    if (
        not ok
        or not math.isfinite(value)
        or value < 0
        or value >= 90
    ):
        return None

    return value


def mean_slope(start, azimuth, length):

    # Evenly spaced samples, including both ends
    n = max(
        2,
        int(math.ceil(length / SAMPLE_STEP)) + 1
    )

    values = []

    for i in range(n):

        distance = length * i / (n - 1)

        point = project_point(
            start, azimuth, distance
        )

        value = sample_slope(point)

        if value is not None:
            values.append(value)

    if len(values) / n < MIN_VALID_FRACTION:
        return None

    return sum(values) / len(values)


def length_from_slope(slope):

    slope = max(slope, PROBE_MIN_SLOPE)

    length = (
        SLOPE_FACTOR
        * CONTOUR_INTERVAL
        / math.tan(math.radians(slope))
    )

    return min(length, MAX_LENGTH)


def calculate_width(azimuth, slope, length):

    # Illumination factor
    shadow = (
        1 - math.cos(
            azimuth - math.radians(LIGHT_AZIMUTH)
        )
    ) / 2

    width = (
        MIN_WIDTH
        + (MAX_WIDTH - MIN_WIDTH) * shadow
    )

    # Gradual disappearance on gentle slopes
    slope_factor = max(
        0.0,
        min(
            1.0,
            (slope - MIN_SLOPE)
            / (FULL_WIDTH_SLOPE - MIN_SLOPE)
        )
    )

    width *= slope_factor

    # Prevent excessively wide short wedges
    width = min(
        width,
        length * MAX_WIDTH_LENGTH_RATIO
    )

    return width


# ==========================================
# SPATIAL INDEX FUNCTIONS
# ==========================================


def build_segment_index(layer, target_crs):

    index = QgsSpatialIndex(
        flags=QgsSpatialIndex.FlagStoreFeatureGeometries
    )

    transform = QgsCoordinateTransform(
        layer.crs(),
        target_crs,
        project
    )

    segment_id = 0

    for feature in layer.getFeatures():

        geom = QgsGeometry(feature.geometry())

        if geom.isNull() or geom.isEmpty():
            continue

        if layer.crs() != target_crs:
            geom.transform(transform)

        for part in get_parts(geom):

            vertices = list(part.vertices())

            for a, b in zip(
                vertices[:-1], vertices[1:]
            ):

                if a.x() == b.x() and a.y() == b.y():
                    continue

                segment = QgsFeature()
                segment.setId(segment_id)

                segment.setGeometry(
                    QgsGeometry.fromPolylineXY([
                        QgsPointXY(a),
                        QgsPointXY(b)
                    ])
                )

                index.addFeature(segment)
                segment_id += 1

    print(
        f"{layer.name()}: "
        f"{segment_id:,} indexed segments"
    )

    if segment_id == 0:
        raise Exception(
            f"No segments in {layer.name()}"
        )

    return index


def nearest_intersection(
    start,
    azimuth,
    search_length,
    index,
    ignore_origin=False
):

    ray = make_line(
        start, azimuth, search_length
    )

    nearest = None

    for fid in index.intersects(ray.boundingBox()):

        intersection = ray.intersection(
            index.geometry(fid)
        )

        if intersection.isNull() or intersection.isEmpty():
            continue

        for vertex in intersection.vertices():

            distance = math.hypot(
                vertex.x() - start.x(),
                vertex.y() - start.y()
            )

            if ignore_origin and distance <= EPSILON:
                continue

            if nearest is None or distance < nearest:
                nearest = distance

    return nearest


# ==========================================
# BUILD INDEXES
# ==========================================

print("BERGSTRICHE GENERATOR")

contour_index = None
thalweg_index = None

if LIMIT_BY_CONTOURS:

    print("Indexing contours...")

    contour_index = build_segment_index(
        contours, contours.crs()
    )

if LIMIT_BY_THALWEGS:

    print("Indexing thalwegs...")

    thalweg_index = build_segment_index(
        thalwegs, contours.crs()
    )


def limit_length(start, azimuth, length):

    methods = []

    if contour_index is not None:

        distance = nearest_intersection(
            start,
            azimuth,
            length / CONTOUR_FACTOR,
            contour_index,
            ignore_origin=True
        )

        if distance is not None:

            limit = distance * CONTOUR_FACTOR

            if limit < length:
                length = limit
                methods.append("contour")

    if thalweg_index is not None and length > 0:

        distance = nearest_intersection(
            start,
            azimuth,
            length / THALWEG_FACTOR,
            thalweg_index
        )

        if distance is not None:

            limit = distance * THALWEG_FACTOR

            if limit < length:
                length = limit
                methods.append("thalweg")

    return length, methods


# ==========================================
# GENERATE HACHURES
# ==========================================

print("Generating hachures with mean slope...")

hachures = []

sampled = 0
invalid_slope = 0
removed_flat = 0
removed_short = 0

for feature in contours.getFeatures():

    for part in get_parts(feature.geometry()):

        total_length = part.length()
        d = SPACING / 2

        while d < total_length:

            sampled += 1

            start = QgsPointXY(
                part.interpolate(d).asPoint()
            )

            angle = part.interpolateAngle(d)
            azimuth = angle + SIDE * math.pi / 2

            d += SPACING

            # Initial slope at contour
            slope_start = sample_slope(start)

            if slope_start is None:
                invalid_slope += 1
                continue

            # Preliminary length
            probe_length = length_from_slope(
                slope_start
            )

            # Restrict sampling to the same slope
            probe_length, _ = limit_length(
                start,
                azimuth,
                probe_length
            )

            if probe_length < MIN_LENGTH:
                removed_short += 1
                continue

            # Mean slope along preliminary hachure
            slope_mean = mean_slope(
                start,
                azimuth,
                probe_length
            )

            if slope_mean is None:
                invalid_slope += 1
                continue

            # Refine length using mean slope
            length = length_from_slope(slope_mean)

            initial_length = length

            length, methods = limit_length(
                start,
                azimuth,
                length
            )

            if length < MIN_LENGTH:
                removed_short += 1
                continue

            # Resample along refined geometry
            slope_mean = mean_slope(
                start,
                azimuth,
                length
            )

            if slope_mean is None:
                invalid_slope += 1
                continue

            # Final conservative length correction
            length = min(
                length,
                length_from_slope(slope_mean)
            )

            if length < MIN_LENGTH:
                removed_short += 1
                continue

            hachures.append({
                "start": start,
                "azimuth": azimuth,
                "slope_start": slope_start,
                "slope_mean": slope_mean,
                "length": length,
                "initial_length": initial_length,
                "methods": ["mean_slope"] + methods,
                "contour_id": feature.id()
            })

print(f"Initial hachures: {len(hachures):,}")

# ==========================================
# REMOVE MUTUAL CROSSINGS
# ==========================================

crossing_pairs = 0
shortened_crossings = 0

if REMOVE_CROSSINGS:

    print("Detecting mutual crossings...")

    index = QgsSpatialIndex(
        flags=QgsSpatialIndex.FlagStoreFeatureGeometries
    )

    for i, h in enumerate(hachures):

        f = QgsFeature()
        f.setId(i)

        f.setGeometry(
            make_line(
                h["start"],
                h["azimuth"],
                h["length"]
            )
        )

        index.addFeature(f)

    limits = [
        h["length"] for h in hachures
    ]

    for i, h in enumerate(hachures):

        geom = index.geometry(i)

        for j in index.intersects(geom.boundingBox()):

            if j <= i:
                continue

            intersection = geom.intersection(
                index.geometry(j)
            )

            if intersection.isNull() or intersection.isEmpty():
                continue

            crossing_pairs += 1

            p1 = h["start"]
            p2 = hachures[j]["start"]

            for vertex in intersection.vertices():

                distance1 = math.hypot(
                    vertex.x() - p1.x(),
                    vertex.y() - p1.y()
                )

                distance2 = math.hypot(
                    vertex.x() - p2.x(),
                    vertex.y() - p2.y()
                )

                limits[i] = min(
                    limits[i],
                    distance1 * CROSSING_FACTOR
                )

                limits[j] = min(
                    limits[j],
                    distance2 * CROSSING_FACTOR
                )

    for i, h in enumerate(hachures):

        if limits[i] < h["length"]:

            h["length"] = limits[i]
            h["methods"].append("crossing")
            shortened_crossings += 1

# ==========================================
# FINAL SLOPE AND WIDTH
# ==========================================

print("Calculating final wedge widths...")

final_hachures = []

for h in hachures:

    if h["length"] < MIN_LENGTH:
        removed_short += 1
        continue

    # Mean slope along final trimmed geometry
    slope_mean = mean_slope(
        h["start"],
        h["azimuth"],
        h["length"]
    )

    if slope_mean is None:
        invalid_slope += 1
        continue

    if slope_mean <= MIN_SLOPE:
        removed_flat += 1
        continue

    h["slope_mean"] = slope_mean

    h["width"] = calculate_width(
        h["azimuth"],
        slope_mean,
        h["length"]
    )

    if h["width"] <= 0:
        removed_flat += 1
        continue

    final_hachures.append(h)

# ==========================================
# CREATE OUTPUT LAYERS
# ==========================================


def create_output(name, geometry_type):

    result = QgsVectorLayer(
        geometry_type, name, "memory"
    )

    result.setCrs(contours.crs())

    provider = result.dataProvider()

    provider.addAttributes([
        QgsField("slope_start", QVariant.Double),
        QgsField("slope_mean", QVariant.Double),
        QgsField("azimuth", QVariant.Double),
        QgsField("initial_m", QVariant.Double),
        QgsField("length_m", QVariant.Double),
        QgsField("width_m", QVariant.Double),
        QgsField("method", QVariant.String),
        QgsField("contour_id", QVariant.LongLong)
    ])

    result.updateFields()

    output_features = []

    for h in final_hachures:

        f = QgsFeature(result.fields())

        if geometry_type == "Polygon":

            geom = make_wedge(
                h["start"],
                h["azimuth"],
                h["length"],
                h["width"]
            )

        else:

            geom = make_line(
                h["start"],
                h["azimuth"],
                h["length"]
            )

        f.setGeometry(geom)

        f.setAttributes([
            round(h["slope_start"], 2),
            round(h["slope_mean"], 2),
            round(math.degrees(h["azimuth"]) % 360, 2),
            round(h["initial_length"], 2),
            round(h["length"], 2),
            round(h["width"], 2),
            "+".join(h["methods"]),
            h["contour_id"]
        ])

        output_features.append(f)

    success, added = provider.addFeatures(
        output_features
    )

    if not success:
        raise Exception("Failed to create output.")

    result.updateExtents()

    if geometry_type == "Polygon":

        symbol = QgsFillSymbol.createSimple({
            "color": "0,0,0,255",
            "outline_style": "no"
        })

    else:

        symbol = QgsLineSymbol.createSimple({
            "line_color": "0,0,0,255",
            "line_width": "0.15"
        })

    result.renderer().setSymbol(symbol)

    project.addMapLayer(result)

    return result


if CREATE_LINES:

    create_output(
        LINE_OUTPUT, "LineString"
    )

if CREATE_WEDGES:

    create_output(
        WEDGE_OUTPUT, "Polygon"
    )

# ==========================================
# REPORT
# ==========================================

print("================================")
print("GENERATION COMPLETE")
print("================================")
print(f"Sampled points: {sampled:,}")
print(f"Invalid slope: {invalid_slope:,}")
print(f"Removed flat: {removed_flat:,}")
print(f"Removed short: {removed_short:,}")
print(f"Intersecting pairs: {crossing_pairs:,}")
print(f"Shortened by crossings: {shortened_crossings:,}")
print(f"Final hachures: {len(final_hachures):,}")
print("================================")
