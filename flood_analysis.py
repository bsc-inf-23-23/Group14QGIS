# -*- coding: utf-8 -*-
"""Processing step for the School Flood Risk plugin.

For each school: finds the nearest river, measures the distance to it,
compares the DEM elevation at the school with the DEM elevation at the
nearest river point (height above river), then classifies the risk.
"""
from qgis.PyQt.QtCore import QVariant
from qgis.PyQt.QtGui import QColor
from qgis.core import (
    QgsCategorizedSymbolRenderer,
    QgsCoordinateTransform,
    QgsDataSourceUri,
    QgsFeature,
    QgsField,
    QgsGeometry,
    QgsPalLayerSettings,
    QgsPointXY,
    QgsProject,
    QgsRendererCategory,
    QgsSpatialIndex,
    QgsProviderRegistry,
    QgsSymbol,
    QgsTextBufferSettings,
    QgsTextFormat,
    QgsVectorLayer,
    QgsVectorLayerExporter,
    QgsVectorLayerSimpleLabeling,
    QgsWkbTypes,
)

OUT_NAME = "schools_flood_plugin"


def _sample(dem, transform, pt):
    """Sample DEM band 1 at a point (given in the schools/rivers CRS)."""
    p = transform.transform(QgsPointXY(pt))
    value, ok = dem.dataProvider().sample(p, 1)
    if not ok or value is None:
        return None
    return float(value)


def _label_field(layer):
    """Guess which field holds the school name."""
    names = [fld.name() for fld in layer.fields()]
    lower = {n.lower(): n for n in names}
    for candidate in ("school_name", "schoolname", "sch_name", "name",
                      "school", "names", "school_nam"):
        if candidate in lower:
            return lower[candidate]
    for n in names:
        if "name" in n.lower():
            return n
    return None


def apply_labels(layer):
    """Label the layer with the school name (if a name field is found)."""
    field = _label_field(layer)
    if field is None:
        return None

    fmt = QgsTextFormat()
    fmt.setSize(8)
    buf = QgsTextBufferSettings()
    buf.setEnabled(True)
    buf.setSize(1)
    buf.setColor(QColor("white"))
    fmt.setBuffer(buf)

    settings = QgsPalLayerSettings()
    settings.fieldName = field
    settings.setFormat(fmt)

    layer.setLabeling(QgsVectorLayerSimpleLabeling(settings))
    layer.setLabelsEnabled(True)
    return field


def postgres_connection_names():
    """Names of the PostgreSQL connections saved in QGIS."""
    md = QgsProviderRegistry.instance().providerMetadata("postgres")
    if md is None:
        return []
    return sorted(md.connections().keys())


def save_to_postgres(layer, conn_name, schema, table):
    """Write `layer` to PostgreSQL/PostGIS using a saved QGIS connection.

    Returns the new PostGIS layer (not yet added to the project).
    """
    md = QgsProviderRegistry.instance().providerMetadata("postgres")
    conns = md.connections() if md is not None else {}
    if conn_name not in conns:
        raise ValueError(
            "PostgreSQL connection '{}' was not found in QGIS.".format(conn_name)
        )
    if not table:
        raise ValueError("Please enter a table name for the database.")

    uri = QgsDataSourceUri(conns[conn_name].uri())
    uri.setDataSource(schema or "public", table, "geom")

    err, msg = QgsVectorLayerExporter.exportLayer(
        layer,
        uri.uri(False),
        "postgres",
        layer.crs(),
        False,
        {"overwrite": True},
    )
    if err != 0:
        raise RuntimeError("Could not save to PostgreSQL: {}".format(msg))

    pg_layer = QgsVectorLayer(uri.uri(False), table, "postgres")
    if not pg_layer.isValid():
        raise RuntimeError(
            "The table was written, but QGIS could not load it back."
        )
    return pg_layer


def _classify(height, dist, s):
    if height is None or dist is None:
        return "No data"
    if height <= s["high_height"] and dist <= s["high_dist"]:
        return "High"
    if height <= s["med_height"] and dist <= s["med_dist"]:
        return "Medium"
    return "Low"


def assess(s, iface=None):
    schools, rivers, dem = s["schools"], s["rivers"], s["dem"]
    if schools is None or rivers is None or dem is None:
        raise ValueError("Please select a schools, rivers and DEM layer.")
    if rivers.crs().isGeographic():
        raise ValueError(
            "The rivers layer must be in a projected CRS (e.g. UTM, "
            "EPSG:32736) so distances are in metres."
        )

    # All measuring is done in the rivers' CRS (metres).
    to_riv = QgsCoordinateTransform(
        schools.crs(), rivers.crs(), QgsProject.instance()
    )
    to_dem = QgsCoordinateTransform(
        rivers.crs(), dem.crs(), QgsProject.instance()
    )

    # Spatial index + geometry lookup for the rivers
    river_geoms = {}
    for rf in rivers.getFeatures():
        if not rf.geometry().isNull():
            river_geoms[rf.id()] = rf.geometry()
    index = QgsSpatialIndex()
    for rf in rivers.getFeatures():
        if rf.id() in river_geoms:
            index.addFeature(rf)

    # Output layer: copy of schools + 3 new fields
    geom_type = QgsWkbTypes.displayString(schools.wkbType())
    out = QgsVectorLayer(
        "{}?crs={}".format(geom_type, schools.crs().authid()),
        OUT_NAME,
        "memory",
    )
    prov = out.dataProvider()
    prov.addAttributes(list(schools.fields()))
    prov.addAttributes([
        QgsField("riv_dist_m", QVariant.Double),
        QgsField("hgt_abv_riv", QVariant.Double),
        QgsField("flood_risk", QVariant.String),
    ])
    out.updateFields()

    new_features = []
    for f in schools.getFeatures():
        g = f.geometry()
        dist = height = None

        if g is not None and not g.isNull() and not g.isEmpty():
            # Work on a copy in the rivers' CRS
            gr = QgsGeometry(g)
            gr.transform(to_riv)
            # nearestNeighbor works on bounding boxes, so test a few
            # candidates and keep the truly closest line.
            pt = gr.asPoint() if not gr.isMultipart() else gr.asMultiPoint()[0]
            best_id, best_d = None, None
            for rid in index.nearestNeighbor(QgsPointXY(pt), 5):
                d = gr.distance(river_geoms[rid])
                if best_d is None or d < best_d:
                    best_id, best_d = rid, d

            if best_id is not None:
                dist = best_d
                river_pt = river_geoms[best_id].nearestPoint(gr).asPoint()
                school_elev = _sample(dem, to_dem, pt)
                river_elev = _sample(dem, to_dem, river_pt)
                if school_elev is not None and river_elev is not None:
                    height = school_elev - river_elev

        risk = _classify(height, dist, s)
        nf = QgsFeature(out.fields())
        nf.setGeometry(g)
        nf.setAttributes(
            f.attributes()
            + [
                round(dist, 1) if dist is not None else None,
                round(height, 1) if height is not None else None,
                risk,
            ]
        )
        new_features.append(nf)

    prov.addFeatures(new_features)
    out.updateExtents()

    # Colour by class
    colours = {
        "High": "#a50000",
        "Medium": "#f08c00",
        "Low": "#2e9e2e",
        "No data": "#b050d0",
    }
    cats = []
    for label, colour in colours.items():
        sym = QgsSymbol.defaultSymbol(out.geometryType())
        sym.setColor(QColor(colour))
        cats.append(QgsRendererCategory(label, sym, label))
    out.setRenderer(QgsCategorizedSymbolRenderer("flood_risk", cats))
    apply_labels(out)

    QgsProject.instance().addMapLayer(out)

    counts = {k: 0 for k in colours}
    for nf in new_features:
        counts[nf["flood_risk"]] += 1
    msg = "{} schools: {} High, {} Medium, {} Low, {} No data".format(
        len(new_features),
        counts["High"], counts["Medium"], counts["Low"], counts["No data"],
    )
    if s.get("save_pg"):
        pg_layer = save_to_postgres(
            out, s.get("pg_conn"), s.get("pg_schema"), s.get("pg_table")
        )
        pg_layer.setRenderer(out.renderer().clone())
        apply_labels(pg_layer)
        QgsProject.instance().addMapLayer(pg_layer)
        msg += " | saved to PostgreSQL as {}.{}".format(
            s.get("pg_schema") or "public", s.get("pg_table")
        )

    if iface is not None:
        iface.messageBar().pushSuccess("School Flood Risk", msg)
    return out
