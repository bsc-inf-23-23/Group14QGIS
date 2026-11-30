# -*- coding: utf-8 -*-
"""
SchoolFloodRisk - A QGIS plugin
Identifies schools at risk of flooding for education planning
Copyright (C) 2026 by group14
This program is free software; you can redistribute it and/or modify
it under the terms of the GNU General Public License as published by
the Free Software Foundation; either version 2 of the License, or
(at your option) any later version.
"""
import os.path

from qgis.PyQt.QtCore import QLocale, QTranslator, QCoreApplication
from qgis.PyQt.QtGui import QIcon
from qgis.PyQt.QtWidgets import QAction
from qgis.core import QgsSettings

from .school_flood_risk_dialog import SchoolFloodRiskDialog


class SchoolFloodRisk:
    """QGIS Plugin Implementation."""

    def __init__(self, iface):
        self.iface = iface
        self.plugin_dir = os.path.dirname(__file__)

        locale = QgsSettings().value('locale/userLocale', QLocale().name())[0:2]
        locale_path = os.path.join(
            self.plugin_dir, 'i18n', '{}.qm'.format(locale))

        if os.path.exists(locale_path):
            self.translator = QTranslator()
            self.translator.load(locale_path)
            QCoreApplication.installTranslator(self.translator)

        self.actions = []
        self.menu = self.tr(u'&School Flood Risk')
        self.first_start = None

    def tr(self, message):
        return QCoreApplication.translate('SchoolFloodRisk', message)

    def add_action(
            self,
            icon_path,
            text,
            callback,
            enabled_flag=True,
            add_to_menu=True,
            add_to_toolbar=True,
            status_tip=None,
            whats_this=None,
            parent=None):
        icon = QIcon(icon_path)
        action = QAction(icon, text, parent)
        action.triggered.connect(callback)
        action.setEnabled(enabled_flag)

        if status_tip is not None:
            action.setStatusTip(status_tip)

        if whats_this is not None:
            action.setWhatsThis(whats_this)

        if add_to_toolbar:
            self.iface.addToolBarIcon(action)

        if add_to_menu:
            self.iface.addPluginToMenu(self.menu, action)

        self.actions.append(action)
        return action

    def initGui(self):
        """Create the menu entries and toolbar icons inside the QGIS GUI."""
        icon_path = os.path.join(os.path.dirname(__file__), 'icon.png')
        self.add_action(
            icon_path,
            text=self.tr(u'Assess School Flood Risk'),
            callback=self.run,
            parent=self.iface.mainWindow())
        self.first_start = True

    def unload(self):
        """Removes the plugin menu item and icon from QGIS GUI."""
        for action in self.actions:
            self.iface.removePluginMenu(
                self.tr(u'&School Flood Risk'),
                action)
            self.iface.removeToolBarIcon(action)

    def run(self):
        """Show the dialog and run the analysis when OK is pressed."""
        if self.first_start == True:
            self.first_start = False
            self.dlg = SchoolFloodRiskDialog()

        self.dlg.show()
        result = self.dlg.exec_()
        if result:
            from .flood_analysis import assess
            try:
                assess(self.dlg.settings(), self.iface)
            except Exception as e:
                self.iface.messageBar().pushCritical(
                    "School Flood Risk", str(e))