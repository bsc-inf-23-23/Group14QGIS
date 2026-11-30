from qgis.PyQt import QtWidgets
from qgis.core import QgsMapLayerProxyModel, QgsProject
from qgis.gui import QgsMapLayerComboBox


class SchoolFloodRiskDialog(QtWidgets.QDialog):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle("School Flood Risk")
        self.setMinimumWidth(440)

        layout = QtWidgets.QVBoxLayout(self)

        # ---- Input layers ----
        layers_box = QtWidgets.QGroupBox("Input layers")
        layers_form = QtWidgets.QFormLayout(layers_box)

        self.schoolsCombo = QgsMapLayerComboBox()
        self.schoolsCombo.setFilters(QgsMapLayerProxyModel.PointLayer)
        self.riversCombo = QgsMapLayerComboBox()
        self.riversCombo.setFilters(QgsMapLayerProxyModel.LineLayer)
        self.demCombo = QgsMapLayerComboBox()
        self.demCombo.setFilters(QgsMapLayerProxyModel.RasterLayer)

        layers_form.addRow("Schools (points):", self.schoolsCombo)
        layers_form.addRow("Rivers (lines):", self.riversCombo)
        layers_form.addRow("Elevation (DEM):", self.demCombo)
        layout.addWidget(layers_box)

        # ---- Thresholds ----
        thr_box = QtWidgets.QGroupBox("Risk thresholds")
        thr_form = QtWidgets.QFormLayout(thr_box)

        self.highHeight = self._spin(5)
        self.highDist = self._spin(1000)
        self.medHeight = self._spin(15)
        self.medDist = self._spin(2000)

        thr_form.addRow("High: height above river up to:", self.highHeight)
        thr_form.addRow("High: distance to river up to:", self.highDist)
        thr_form.addRow("Medium: height above river up to:", self.medHeight)
        thr_form.addRow("Medium: distance to river up to:", self.medDist)
        layout.addWidget(thr_box)

        # ---- PostgreSQL output ----
        self.pgBox = QtWidgets.QGroupBox("Save result to PostgreSQL / PostGIS")
        self.pgBox.setCheckable(True)
        self.pgBox.setChecked(False)
        pg_form = QtWidgets.QFormLayout(self.pgBox)

        self.pgConn = QtWidgets.QComboBox()
        self.pgSchema = QtWidgets.QLineEdit("public")
        self.pgTable = QtWidgets.QLineEdit("schools_flood")

        pg_form.addRow("Connection:", self.pgConn)
        pg_form.addRow("Schema:", self.pgSchema)
        pg_form.addRow("Table name:", self.pgTable)
        layout.addWidget(self.pgBox)

        # ---- Buttons ----
        buttons = QtWidgets.QDialogButtonBox(
            QtWidgets.QDialogButtonBox.Ok | QtWidgets.QDialogButtonBox.Cancel
        )
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)

        # ---- Pre-select the layers by name ----
        self._preselect(self.schoolsCombo, "schools_utm")
        self._preselect(self.riversCombo, "rivers_utm")
        self._preselect(self.demCombo, "dem_utm30")

        self.refresh_connections()

    def showEvent(self, event):
        # Re-read the saved connections every time the dialog opens
        self.refresh_connections()
        super().showEvent(event)

    def refresh_connections(self):
        from .flood_analysis import postgres_connection_names
        current = self.pgConn.currentText()
        self.pgConn.clear()
        self.pgConn.addItems(postgres_connection_names())
        if current:
            idx = self.pgConn.findText(current)
            if idx >= 0:
                self.pgConn.setCurrentIndex(idx)

    def _spin(self, value):
        spin = QtWidgets.QDoubleSpinBox()
        spin.setRange(0, 100000)
        spin.setDecimals(0)
        spin.setSuffix(" m")
        spin.setValue(value)
        return spin

    def _preselect(self, combo, name):
        found = QgsProject.instance().mapLayersByName(name)
        combo.setLayer(found[0] if found else combo.currentLayer())

    def settings(self):
        """Return everything the user chose, for the processing step."""
        return {
            "schools": self.schoolsCombo.currentLayer(),
            "rivers": self.riversCombo.currentLayer(),
            "dem": self.demCombo.currentLayer(),
            "high_height": self.highHeight.value(),
            "high_dist": self.highDist.value(),
            "med_height": self.medHeight.value(),
            "med_dist": self.medDist.value(),
            "save_pg": self.pgBox.isChecked(),
            "pg_conn": self.pgConn.currentText(),
            "pg_schema": self.pgSchema.text().strip(),
            "pg_table": self.pgTable.text().strip(),
        }
