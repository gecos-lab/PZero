"""project_window.py
PZero© Andrea Bistacchi"""

from os import path as os_path
from os import mkdir as os_mkdir

from copy import deepcopy

from datetime import datetime, timedelta
from pathlib import Path

from numpy import cos as np_cos
from numpy import pi as np_pi
from numpy import sin as np_sin

from PySide6.QtCore import Signal as pyqtSignal
from PySide6.QtCore import QObject, QUrl
from PySide6.QtWidgets import (
    QMainWindow,
    QMessageBox,
    QDialog,
    QLabel,
    QVBoxLayout,
    QComboBox,
    QMenu,
    QWidget,
)
from PySide6.QtGui import QAction, QDesktopServices, QPixmap, QKeySequence, QShortcut
from PySide6.QtCore import Qt, QTimer, QItemSelection, QItemSelectionModel

import numpy as np
from pandas import DataFrame as pd_DataFrame
from pandas import read_csv as pd_read_csv
from pandas import read_json as pd_read_json
from pandas import concat as pd_concat

from vtk import (
    vtkPolyData,
    vtkAppendPolyData,
    vtkOctreePointLocator,
    vtkPoints,
    vtkCellArray,
    vtkTriangle,
    vtkUnstructuredGrid,
    vtkXMLPolyDataWriter,
    vtkXMLStructuredGridWriter,
    vtkXMLImageDataWriter,
    vtkXMLUnstructuredGridWriter,
    vtkXMLStructuredGridReader,
    vtkXMLPolyDataReader,
    vtkXMLImageDataReader,
    vtkXMLUnstructuredGridReader,
)

from pzero.collections.background_collection import BackgroundCollection
from pzero.collections.boundary_collection import BoundaryCollection
from pzero.collections.dom_collection import DomCollection
from pzero.collections.fluid_collection import FluidCollection
from pzero.collections.geological_collection import GeologicalCollection
from pzero.collections.image_collection import ImageCollection
from pzero.collections.mesh3d_collection import Mesh3DCollection
from pzero.collections.well_collection import WellCollection
from pzero.collections.xsection_collection import XSectionCollection
from pzero.helpers.helper_dialogs import (
    options_dialog,
    save_file_dialog,
    open_file_dialog,
    open_files_dialog,
    input_combo_dialog,
    message_dialog,
    multiple_input_dialog,
    input_one_value_dialog,
    progress_dialog,
    import_dialog,
    PreviewWidget,
    input_text_dialog,
)
from pzero.helpers.structural_topology import (
    build_stm_json,
    is_stm_json,
    read_stm_json,
    stm_base_cols,
    stm_boundary_cols,
    stm_boundary_level_col,
    stm_boundary_role_col,
    stm_domain_col,
    stm_feature_col,
    stm_level_col,
    stm_links,
    stm_table_type,
    stm_unit_cols,
    stm_unit_role_col,
)
from pzero.imports.cesium2vtk import vtk2cesium
from pzero.imports.dem2vtk import dem2vtk
from pzero.imports.dxf2vtk import vtk2dxf
from pzero.imports.gltf2vtk import vtk2gltf
from pzero.imports.gocad2vtk import (
    gocad2vtk,
    gocad2vtk_section,
    gocad2vtk_boundary,
    vtk2gocad,
)
from pzero.imports.image2vtk import geo_image2vtk, xs_image2vtk
from pzero.imports.lxml2vtk import vtk2lxml
from pzero.imports.obj2vtk import vtk2obj
from pzero.imports.pc2vtk import pc2vtk
from pzero.imports.ply2vtk import vtk2ply
from pzero.imports.pyvista2vtk import pyvista2vtk
from pzero.imports.segy2vtk import segy2vtk, read_segy_file, read_legacy_segy_file
from pzero.imports.segy_reader import get_seismic_metadata, file_identity
from pzero.helpers.project_storage import (
    write_checked,
    write_seismic_snapshot,
    publish_project_revision,
)
from pzero.helpers.edit_metadata_dialog import (
    EditMetadataDialog,
    bind_metadata_value_editors,
)
from pzero.imports.shp2vtk import shp2vtk
from pzero.imports.stl2vtk import vtk2stl, vtk2stl_dilation
from pzero.imports.table2data import import_tables
from pzero.imports.well2vtk import well2vtk
from pzero.imports.xyz2vtk import xyz2vtk
from pzero.ui.project_window_ui import Ui_ProjectWindow
from pzero.pymeshit_app.pzero_bridge import PZeroPymeshitBridge
from pzero.helpers.resources import resource_path
from .entities_factory import (
    VertexSet,
    PolyLine,
    TriSurf,
    TetraSolid,
    XsVertexSet,
    XsPolyLine,
    DEM,
    MapImage,
    Voxet,
    Seismics,
    XsVoxet,
    PCDom,
    TSDom,
    Well,
    Attitude,
    XsImage,
)
from .helpers.helper_functions import (
    uses_selection,
    tool_uids,
    entity_collection,
    active_collection,
    derived_entity_dict,
    entity_metadata_input_dict,
    uid_metadata,
)
from .helpers.helper_functions import freeze_gui_onoff
from .legend_manager import Legend, legend_level_col
from .orientation_analysis import (
    set_normals,
    invert_polarity,
    set_lineations,
    lineations2pt,
    invert_lineations,
)
from .point_clouds import decimate_pc, normals2dd, facets_pc
from .properties_manager import PropertiesCMaps, ensure_property_legend_schema
from .three_d_surfaces import (
    interpolation_delaunay_2d,
    poisson_interpolation,
    regularized_grid_surface_interpolation,
    implicit_model_loop_structural,
    surface_smoothing,
    decimation_pro_resampling,
    decimation_quadric_resampling,
    subdivision_resampling,
    intersection_xs,
    project_2_dem,
    project_2_xs,
    split_surf,
    retopo,
)

from pzero.views.dock_window import DockWindow
from .processing.CRS import CRS_list, CRS_transform_selected

# import json
from json import dump as json_dump
from json import load as json_load
from PySide6.QtWidgets import QDockWidget
from numpy import cos as np_cos
from numpy import pi as np_pi
from numpy import sin as np_sin

from PySide6.QtCore import Signal as pyqtSignal
from PySide6.QtCore import QObject, QUrl
from PySide6.QtWidgets import QMainWindow, QMessageBox, QDialog, QLabel, QVBoxLayout
from PySide6.QtGui import QAction, QDesktopServices, QPixmap
from PySide6.QtCore import Qt

PYMESHIT_MODULE_NAME = "Pymeshit_workflow_gui"
PYMESHIT_CLASS_NAME = "MeshItWorkflowGUI"
PYMESHIT_ENTRY_FILE = "Pymeshit_workflow_gui.py"
PYMESHIT_ENV_VAR = "PZERO_PYMESHIT_PATH"

from pathlib import Path
from typing import Optional

from PySide6.QtCore import Signal as pyqtSignal, Qt
from PySide6.QtCore import QObject
from PySide6.QtWidgets import (
    QMainWindow,
    QMessageBox,
    QDockWidget,
    QAbstractItemView,
    QTreeWidget,
)
from PySide6.QtGui import QAction
import importlib
import importlib.util
import os
import sys


class _PyMeshItDockWidget(QDockWidget):
    """
    Custom QDockWidget that hides instead of closing when the X button is clicked.

    This prevents PyVista/VTK OpenGL context crashes that occur when the dock
    is destroyed while plotters are still active. The dock stays in memory
    and can be re-shown via the menu.
    """

    def closeEvent(self, event):
        """Override close to hide instead of destroy."""
        # Just hide the dock instead of closing/destroying it
        self.hide()
        event.ignore()  # Prevent actual close/destruction


class ProjectSignals(QObject):
    """
    This class is used to store signals used project-wide that will be used according
    to the following pattern:

    -> within project:
    self.signals = ProjectSignals()

    -> within child objects:
    self.project.signals.specific_signal.emit(some_message)
    self.project.signals.specific_signal.connect(some_message)

    Basically in this way we add all signals by composition.
    """

    # project_close is used to delete open windows when the current project is closed (and a new one is opened).
    project_close = pyqtSignal()  # seems OK

    # prop_legend_cmap_modified is uded by the property legend manager when a color map is changed for some
    # property called "str"
    prop_legend_cmap_modified = pyqtSignal(str)  # seems OK

    # The following are signals used by entitied collected in collections.
    # "object" is used to pass a reference to the collection where the entity is stored
    # the other argument is a list of uids, or a single uid, or a list of entities
    entities_added = pyqtSignal(list, object)  # seems OK
    entities_removed = pyqtSignal(list, object)  # seems OK
    geom_modified = pyqtSignal(list, object)  # seems OK
    data_keys_added = pyqtSignal(
        list, object
    )  # seems OK - CAN BE MERGED WITH "removed"?
    data_keys_removed = pyqtSignal(
        list, object
    )  # seems OK - CAN BE MERGED WITH "added"?
    data_val_modified = pyqtSignal(list, object)  # not used at the moment
    metadata_modified = pyqtSignal(list, object)  # seems OK
    legend_color_modified = pyqtSignal(list, object)  # seems OK
    legend_thick_modified = pyqtSignal(list, object)  # seems OK
    legend_point_size_modified = pyqtSignal(list, object)  # seems OK
    legend_opacity_modified = pyqtSignal(list, object)  # seems OK

    # selection_modified is emitted by ProjectWindow.set_selection() whenever the project-level selection
    # changes, with (added_uids, removed_uids, changed_collection_names, source), where source is the object
    # that requested the change (so that it can ignore its own echo).
    selection_modified = pyqtSignal(list, list, list, object)

    # selection_changed is emitted by ProjectWindow.set_selection() once for each collection (= object) whose
    # selection changed. Legacy signal, kept until all listeners use selection_modified.
    selection_changed = pyqtSignal(object)


class ProjectWindow(QMainWindow, Ui_ProjectWindow):
    """Create project window and import UI created with Qt Designer by subclassing both"""

    # Signals defined here are meant to be broadcast TO ALL views. This is why we use signals
    # instead of functions that will act within a single view only. They all pass a list of uid's.

    """Add other signals above this line ----------------------------------------"""

    def __init__(self, *args, **kwargs):
        super(ProjectWindow, self).__init__(*args, **kwargs)
        """Import GUI from project_window_ui.py"""
        self.setupUi(self)
        self._install_import_table_action()
        self._install_import_xyz_action()
        self.TextTerminal.setReadOnly(True)
        self.actionRetriangulateSurface = QAction(self)
        self.actionRetriangulateSurface.setObjectName("actionRetriangulateSurface")
        self.actionRetriangulateSurface.setText("Retriangulate")
        self.menuSurfaces.addAction(self.actionRetriangulateSurface)
        self.actionFixGeometry = QAction("Fix Geometry", self)
        self.actionFixGeometry.setObjectName("actionFixGeometry")
        self.actionFixGeometry.triggered.connect(self.show_fix_geometry_dialog)
        self.menuSurfaces.addAction(self.actionFixGeometry)

        """Connect actionQuit.triggered SIGNAL to self.close SLOT"""
        self.actionQuit.triggered.connect(self.close)

        """Welcome message"""
        self.print_terminal(
            "Welcome to PZero!\n3D modelling application by gecos-lab, © 2020 by Andrea Bistacchi.\n"
        )

        self.signals = ProjectSignals()

        # Project-level selection store, see set_selection(). Removed entities are dropped from it.
        self._init_selection()
        self.signals.entities_removed.connect(self._prune_selection)
        # Project tables mirror the store (see connect_table_selection for the other direction).
        self.signals.selection_modified.connect(self._on_selection_modified_tables)
        # Ctrl+Shift+A (Cmd+Shift+A on macOS) deselects all in a table (Ctrl+A, select all, is built in).
        self._deselect_all_shortcuts = []
        for table_view in self.table_view_collection_dict:
            shortcut = QShortcut(QKeySequence("Ctrl+Shift+A"), table_view)
            shortcut.setContext(Qt.WidgetShortcut)
            shortcut.activated.connect(table_view.clearSelection)
            self._deselect_all_shortcuts.append(shortcut)

        # dictionary with table (key) vs. collection (value)
        self.tab_collection_dict = {
            "tabGeology": "geol_coll",
            "tabXSections": "xsect_coll",
            "tabDOMs": "dom_coll",
            "tabImages": "image_coll",
            "tabMeshes": "mesh3d_coll",
            "tabBoundaries": "boundary_coll",
            "tabWells": "well_coll",
            "tabFluids": "fluid_coll",
            "tabBackgrounds": "backgrnd_coll",
        }

        """Initialize empty project."""
        self.create_empty()

        """File>Project actions -> slots"""
        self.actionProjectNew.triggered.connect(self.new_project)
        self.actionProjectOpen.triggered.connect(self.open_project)
        self.actionProjectSave.triggered.connect(self.save_project)

        """File>Import actions -> slots"""
        self.actionImportGocad.triggered.connect(self.import_gocad)
        self.actionImportGocadXsection.triggered.connect(self.import_gocad_sections)
        self.actionImportBoundary.triggered.connect(self.import_gocad_boundary)
        self.actionImportTable.triggered.connect(self.import_tables)
        self.actionImportXYZ.triggered.connect(self.import_XYZ)
        self.actionImportPyVista.triggered.connect(lambda: pyvista2vtk(self=self))
        # Files read with PyVista: VTK formats, also PLY, OBJ, STL.
        self.actionImportPyVista.setText("Import VTK/PLY/OBJ/STL")
        self.actionImportPC.triggered.connect(self.import_PC)
        self.actionImportSHP.triggered.connect(self.import_SHP)
        self.actionImportDEM.triggered.connect(self.import_DEM)
        self.actionImportMapImage.triggered.connect(self.import_mapimage)
        self.actionImportXSectionImage.triggered.connect(self.import_xsimage)
        self.actionImportWellData.triggered.connect(self.import_welldata)
        self.actionImportSEGY.triggered.connect(self.import_SEGY)

        """File>Export actions -> slots"""
        self.actionExportCAD.triggered.connect(self.export_cad)
        self.actionExportVTK.triggered.connect(self.export_vtk)
        self.actionExportCSV.triggered.connect(self.export_csv)

        """Edit actions -> slots"""
        self.actionCloneEntity.triggered.connect(self.entity_clone)
        self.actionRemoveEntity.triggered.connect(self.entity_remove)
        self.actionConnectedParts.triggered.connect(self.connected_parts)
        self.actionMergeEntities.triggered.connect(self.entities_merge)
        self.actionSplitMultipart.triggered.connect(self.split_multipart)
        self.actionDecimatePointCloud.triggered.connect(self.decimate_pc_dialog)
        self.actionShowInfoOnEntities.triggered.connect(self.show_info_on_entities)
        self.actionAddTexture.triggered.connect(self.texture_add)
        self.actionRemoveTexture.triggered.connect(self.texture_remove)
        self.actionAddProperty.triggered.connect(self.property_add)
        self.actionRemoveProperty.triggered.connect(self.property_remove)
        self.actionCalculateNormals.triggered.connect(self.normals_calculate)
        # Dip and dip direction point properties of point clouds, from their normals.
        self.actionCalculate_Dip_Direction.triggered.connect(lambda: normals2dd(self))
        # Invert the polarity of Normals and/or dip / dip direction (e.g. overturned limbs).
        self.actionInvertPolarity = QAction("Invert normals", self)
        self.actionInvertPolarity.setObjectName("actionInvertPolarity")
        self.actionInvertPolarity.triggered.connect(lambda: invert_polarity(self))
        self.menuProperties.insertAction(
            self.actionCalculateLineations, self.actionInvertPolarity
        )
        self.actionCalculateLineations.triggered.connect(self.lineations_calculate)
        # Plunge and trend point properties from Lineations (the counterpart of Calculate Dip/Direction).
        self.actionCalculate_Plunge_Trend.triggered.connect(lambda: lineations2pt(self))
        # Invert the sense of Lineations and/or Plunge/Trend (and the node order of lines).
        self.actionInvertLineations = QAction("Invert lineations", self)
        self.actionInvertLineations.setObjectName("actionInvertLineations")
        self.actionInvertLineations.triggered.connect(lambda: invert_lineations(self))
        _properties_actions = self.menuProperties.actions()
        _after_plunge_trend = _properties_actions.index(self.actionCalculate_Plunge_Trend) + 1
        if _after_plunge_trend < len(_properties_actions):
            self.menuProperties.insertAction(
                _properties_actions[_after_plunge_trend], self.actionInvertLineations
            )
        else:
            self.menuProperties.addAction(self.actionInvertLineations)

        self.actionBuildOctree.triggered.connect(self.build_octree)

        """Interpolation actions -> slots"""
        self.actionDelaunay2D.triggered.connect(lambda: interpolation_delaunay_2d(self))
        self.actionPoisson.triggered.connect(lambda: poisson_interpolation(self))
        # One planar facet per point-cloud cluster (best-fitting plane + Delaunay 2D).
        self.actionFacetsFromPointCloud = QAction("Planar facets from PC clusters", self)
        self.actionFacetsFromPointCloud.setObjectName("actionFacetsFromPointCloud")
        self.actionFacetsFromPointCloud.triggered.connect(lambda: facets_pc(self))
        self.menuInterpolation.insertAction(
            self.actionRegularizedGridSurface, self.actionFacetsFromPointCloud
        )
        self.actionRegularizedGridSurface.triggered.connect(
            lambda: regularized_grid_surface_interpolation(self)
        )
        self.actionLoopStructural.triggered.connect(
            lambda: implicit_model_loop_structural(self)
        )
        self.actionPymeshit.triggered.connect(self.open_pymeshit_gui)
        self.actionSurfaceSmoothing.triggered.connect(self.smooth_dialog)
        self.actionSubdivisionResampling.triggered.connect(self.subd_res_dialog)
        self.actionDecimationPro.triggered.connect(
            lambda: decimation_pro_resampling(self)
        )
        self.actionDecimationQuadric.triggered.connect(
            lambda: decimation_quadric_resampling(self)
        )
        # Extrusion (simple, or with densification) is in View3D > Create, where it makes sense.
        self.menuProjection.removeAction(self.actionExtrusion)
        self.actionProject2DEM.triggered.connect(lambda: project_2_dem(self))
        self.actionProject2DEM.setText("Project to DEM/surface")
        self.actionXSectionIntersection.triggered.connect(lambda: intersection_xs(self))
        self.actionProject2XSection.triggered.connect(lambda: project_2_xs(self))
        self.actionSplitSurfaces.triggered.connect(lambda: split_surf(self))
        self.actionRetriangulateSurface.triggered.connect(
            self.retriangulate_surface_dialog
        )
        self.actionRetopologize.triggered.connect(self.retopologize_surface)

        """View actions -> slots"""
        self.action3DView.triggered.connect(
            lambda: DockWindow(parent=self, window_type="View3D")
        )
        self.actionMapView.triggered.connect(
            lambda: DockWindow(parent=self, window_type="ViewMap")
        )
        self.actionInterpretationView.triggered.connect(
            lambda: DockWindow(parent=self, window_type="ViewInterpretation")
        )
        self.actionXSectionView.triggered.connect(
            lambda: DockWindow(parent=self, window_type="ViewXsection")
        )
        self.actionStereoplotView.triggered.connect(
            lambda: DockWindow(parent=self, window_type="ViewStereoplot")
        )
        self.actionTableView = QAction("Table View", self)
        self.actionTableView.setObjectName("actionTableView")
        self.actionTableView.triggered.connect(
            lambda: DockWindow(parent=self, window_type="ViewTable")
        )
        self.menuWindows.insertAction(self.actionXYPlotView, self.actionTableView)

        """File>CRS actions -> slots"""
        self.actionTransformSelectedCRS.triggered.connect(
            lambda: CRS_transform_selected(self)
        )
        self.actionListCRS.triggered.connect(lambda: CRS_list(self))

        """Help actions -> slots"""
        self.actionHelp.triggered.connect(self.open_help_url)
        self.actionCheckForUpdates.triggered.connect(self.open_release_url)
        self.actionAbout.triggered.connect(self.show_about_dialog)

    def closeEvent(self, event):
        """Re-implement the standard closeEvent method of QWidget and ask (1) to save project, and (2) for confirmation to quit."""
        reply = QMessageBox.question(
            self,
            "Closing Pzero",
            "Save the project?",
            QMessageBox.Yes | QMessageBox.No,
            QMessageBox.No,
        )
        if reply == QMessageBox.Yes:
            self.save_project()
        reply = QMessageBox.question(
            self,
            "Closing Pzero",
            "Confirm quit?",
            QMessageBox.Yes | QMessageBox.No,
            QMessageBox.No,
        )
        if reply == QMessageBox.Yes:
            self.signals.project_close.emit()  # this is used to delete open windows when the current project is closed
            event.accept()
        else:
            event.ignore()

    def disable_actions(self):
        """Freeze all actions while doing something."""
        # self.parent.findChildren(QAction) returns a list of all actions in the application.
        for action in self.findChildren(QAction):
            try:
                # try - except added to catch an inexplicable bug with an action with text=""
                action.setDisabled(True)
            except:
                pass
        self.set_selection_frozen(True)

    def enable_actions(self):
        """Un-freeze all actions after having done something."""
        # self.parent.findChildren(QAction) returns a list of all actions in the application.
        for action in self.findChildren(QAction):
            try:
                # try - except added for symmetry with disable_actions (bug with an action with text="")
                action.setEnabled(True)
            except:
                pass
        self.set_selection_frozen(False)

    def set_selection_frozen(self, frozen: bool = True):
        """Freeze (or un-freeze) selection by the user in the project tables and in all view trees,
        together with the actions, while a tool is running (see freeze_gui_on / freeze_gui_onoff).
        The selection stays visible; tools and picking can still change it via set_selection()."""
        frozen = bool(frozen)
        if getattr(self, "_selection_frozen", False) == frozen:
            return
        self._selection_frozen = frozen
        widgets = list(self.table_view_collection_dict) + [
            tree
            for tree in self.findChildren(QTreeWidget)
            if hasattr(tree, "set_selection_from_collection")
        ]
        if frozen:
            self._unfrozen_selection_modes = {}
            for widget in widgets:
                self._unfrozen_selection_modes[widget] = widget.selectionMode()
                widget.setSelectionMode(QAbstractItemView.NoSelection)
        else:
            for widget, mode in getattr(self, "_unfrozen_selection_modes", {}).items():
                try:
                    widget.setSelectionMode(mode)
                except RuntimeError:
                    pass  # widget deleted meanwhile (e.g. view closed)
            self._unfrozen_selection_modes = {}

    @property
    def selection_frozen(self) -> bool:
        return getattr(self, "_selection_frozen", False)

    def _docked_view(self):
        """The view dock (DockWindow) currently shown in the right dock area, or None."""
        for dock in self.findChildren(DockWindow):
            if not dock.isFloating() and dock.isVisible() and not dock.visibleRegion().isEmpty():
                return dock
        return None

    # Proportion between views (right dock area) and tables/legends. It is remembered (not measured
    # during window resizes, when Qt may already have shrunk the views): set to 2/3 when the first
    # view is opened, changed only when the user moves the divider, applied on every window resize.

    def apply_view_area_ratio(self, ratio=None):
        """Set (if given) and apply the views/tables ratio to the docked view area."""
        if ratio is not None:
            self._view_area_ratio = ratio
        ratio = getattr(self, "_view_area_ratio", None)
        dock = self._docked_view()
        if dock is None or ratio is None or not 0.0 < ratio < 1.0:
            return
        # Our own resize must not be taken as a divider move: flag it until the layout is updated.
        self._applying_view_area_ratio = True
        self.resizeDocks([dock], [max(1, int(round(self.width() * ratio)))], Qt.Horizontal)
        self._view_area_ratio_window_width = self.width()
        QTimer.singleShot(0, self._end_applying_view_area_ratio)

    def _end_applying_view_area_ratio(self):
        self._applying_view_area_ratio = False

    def view_dock_resized(self, dock=None):
        """Called by a view dock when its size changes: if the project window was not resized, the
        user moved the divider, and the new proportion is remembered."""
        if (
            dock is None
            or dock.isFloating()
            # tabs behind the one in front keep stale sizes: only the shown view counts
            or dock is not self._docked_view()
            or getattr(self, "_applying_view_area_ratio", False)
            or getattr(self, "_view_area_ratio", None) is None
            or self.width() != getattr(self, "_view_area_ratio_window_width", None)
            or self.width() <= 0
        ):
            return
        self._view_area_ratio = dock.width() / self.width()

    def resizeEvent(self, event):
        """Keep the remembered proportion between views and tables/legends when the project window
        is resized (by default Qt gives all the change to the tables)."""
        super().resizeEvent(event)
        if getattr(self, "_view_area_ratio", None) is not None:
            self._applying_view_area_ratio = True
            QTimer.singleShot(0, self.apply_view_area_ratio)

    # Legend rebuilds requested while many entities are changed are merged and run once.

    def request_legend_update(self, legend=None):
        """Schedule one rebuild of legend (Legend or PropertiesCMaps) at the next event loop
        iteration; repeated requests are merged."""
        pending = self.__dict__.setdefault("_pending_legend_updates", [])
        if legend is not None and legend not in pending:
            pending.append(legend)
        if not getattr(self, "_legend_update_scheduled", False):
            self._legend_update_scheduled = True
            QTimer.singleShot(0, self.flush_legend_updates)

    def flush_legend_updates(self):
        """Run the pending legend rebuilds now (also called by views before their queued updates,
        since they read e.g. the property colormaps that the properties legend keeps updated)."""
        self._legend_update_scheduled = False
        pending = self.__dict__.get("_pending_legend_updates", [])
        self._pending_legend_updates = []
        for legend in pending:
            try:
                legend._update_widget_now(self)
            except Exception:
                import traceback

                traceback.print_exc()

    def print_terminal(self, string=None):
        """Show string in terminal, followed by exactly one empty line (trailing newlines of the
        message, e.g. in VTK descriptions, are trimmed first), so that consecutive messages are
        clearly separated."""
        try:
            string = str(string).rstrip("\r\n") + "\n"
            self.TextTerminal.appendPlainText(string)
        except:
            self.TextTerminal.appendPlainText("error printing in terminal\n")

    def show_about_dialog(self):

        dialog = QDialog(self)
        dialog.setWindowTitle("About PZero")
        dialog.setFixedWidth(420)

        layout = QVBoxLayout(dialog)

        # Logo
        image_path = QPixmap(resource_path("images/Gecos_logo.jpg"))
        logo_label = QLabel()
        pixmap = QPixmap(image_path)

        if not pixmap.isNull():
            logo_label.setPixmap(pixmap.scaledToWidth(220, Qt.SmoothTransformation))
            logo_label.setAlignment(Qt.AlignCenter)
            layout.addWidget(logo_label)

        # Text
        text_label = QLabel(
            "<b>PZero</b> © 2020 Andrea Bistacchi<br><br>"
            "Released under the <b>GNU AGPLv3</b> license.<br><br>"
            "PZero is a Python open-source 3D geological modelling application "
            "supporting explicit surface interpolation, advanced implicit modelling, "
            "and standard geomodelling data management and analysis workflows."
        )
        text_label.setWordWrap(True)
        text_label.setAlignment(Qt.AlignCenter)

        layout.addWidget(text_label)

        dialog.setLayout(layout)
        dialog.exec()

    def open_help_url(self):
        QDesktopServices.openUrl(QUrl("https://github.com/gecos-lab/PZero/wiki"))

    def open_release_url(self):
        QDesktopServices.openUrl(QUrl("https://github.com/gecos-lab/PZero/releases"))

    """Methods used to manage the entities shown in tables."""

    @property
    def shown_table(self):
        """Returns which collection table tab is shown."""
        return self.tabWidgetTopLeft.currentWidget().objectName()

    @property
    def selected_collection(self):
        """Returns which collection is shown, based on shown_table."""
        return self.tab_collection_dict[self.shown_table]

    @property
    def table_view_collection_dict(self):
        """Map table view widgets to collection attribute names."""
        return {
            self.GeologyTableView: "geol_coll",
            self.XSectionsTableView: "xsect_coll",
            self.DOMsTableView: "dom_coll",
            self.ImagesTableView: "image_coll",
            self.Meshes3DTableView: "mesh3d_coll",
            self.BoundariesTableView: "boundary_coll",
            self.WellsTableView: "well_coll",
            self.FluidsTableView: "fluid_coll",
            self.BackgroundsTableView: "backgrnd_coll",
        }

    def collection_display_name(self, collection_name: str = None) -> str:
        """Return a user-facing collection name."""
        names = {
            "geol_coll": "Geology",
            "xsect_coll": "X Sections",
            "dom_coll": "DEMs and DOMs",
            "image_coll": "Images",
            "mesh3d_coll": "Meshes and Grids",
            "boundary_coll": "Boundaries",
            "well_coll": "Wells",
            "fluid_coll": "Fluids",
            "backgrnd_coll": "Background",
        }
        return names.get(collection_name, str(collection_name))

    def bind_collection_table_context_menus(self):
        """Bind right-click context menus for all entities table views."""
        for table_view, collection_name in self.table_view_collection_dict.items():
            old_handler = getattr(table_view, "_transfer_context_handler", None)
            if old_handler:
                try:
                    table_view.customContextMenuRequested.disconnect(old_handler)
                except Exception:
                    pass
            table_view.setContextMenuPolicy(Qt.CustomContextMenu)
            handler = lambda pos, tv=table_view, src=collection_name: self.on_entities_table_context_menu(
                table_view=tv, source_collection_name=src, position=pos
            )
            table_view._transfer_context_handler = handler
            table_view.customContextMenuRequested.connect(handler)

    def show_fix_geometry_dialog(self):
        """Open the surface repair tool from the project window."""
        from pzero.helpers.fix_geometry import open_fix_geometry_dialog

        open_fix_geometry_dialog(self)

    def get_selected_uids_from_table(self, table_view=None) -> list:
        """Get selected entity UIDs from a given table view."""
        if table_view is None or table_view.selectionModel() is None:
            return []
        selected_rows = table_view.selectionModel().selectedRows(column=0)
        return list(dict.fromkeys([idx.data() for idx in selected_rows if idx.data()]))

    def on_entities_table_context_menu(
        self, table_view=None, source_collection_name: str = None, position=None
    ):
        """Open table right-click menu with transfer and metadata editing actions."""
        if table_view is None or not source_collection_name:
            return

        idx = table_view.indexAt(position)
        if idx.isValid():
            selected_rows = {
                selected_idx.row()
                for selected_idx in table_view.selectionModel().selectedRows()
            }
            if idx.row() not in selected_rows:
                table_view.clearSelection()
                table_view.selectRow(idx.row())

        selected_uids = self.get_selected_uids_from_table(table_view=table_view)
        if not selected_uids:
            return

        source_collection = getattr(self, source_collection_name, None)
        if source_collection is None:
            return

        menu = QMenu(table_view)
        copy_menu = menu.addMenu("Copy to")
        move_menu = menu.addMenu("Move to")

        action_map = {}
        for destination_collection_name in self.tab_collection_dict.values():
            destination_collection = getattr(self, destination_collection_name, None)
            if destination_collection is None:
                continue

            label = self.collection_display_name(destination_collection_name)
            copy_action = copy_menu.addAction(label)
            move_action = move_menu.addAction(label)
            action_map[copy_action] = (destination_collection_name, False)
            action_map[move_action] = (destination_collection_name, True)

            if "topology" in destination_collection.entity_dict_keys:
                compatible = (
                    "topology" in source_collection.entity_dict_keys
                    and source_collection.df.loc[
                        source_collection.df["uid"].isin(selected_uids), "topology"
                    ]
                    .isin(destination_collection.valid_topologies)
                    .all()
                )
            else:
                compatible = "topology" not in source_collection.entity_dict_keys

            copy_action.setEnabled(bool(compatible))
            move_action.setEnabled(
                bool(compatible)
                and destination_collection_name != source_collection_name
            )

        menu.addSeparator()
        edit_action = menu.addAction("Edit metadata…")
        edit_action.setEnabled(bool(source_collection.editable_columns_names))
        chosen_action = menu.exec(table_view.viewport().mapToGlobal(position))
        if chosen_action == edit_action:
            default_field = (
                table_view.model().headerData(
                    idx.column(), Qt.Horizontal, Qt.DisplayRole
                )
                if idx.isValid()
                else None
            )
            EditMetadataDialog(
                collection=source_collection,
                selected_uids=selected_uids,
                default_field=default_field,
                parent=self,
            ).exec()
            return
        if chosen_action not in action_map:
            return

        destination_collection_name, move = action_map[chosen_action]
        self.transfer_entities_between_collections(
            source_collection_name=source_collection_name,
            destination_collection_name=destination_collection_name,
            selected_uids=selected_uids,
            move=move,
        )

    def transfer_entities_between_collections(
        self,
        source_collection_name: str = None,
        destination_collection_name: str = None,
        selected_uids: list = None,
        move: bool = False,
    ) -> dict:
        """Copy/move selected UIDs between collections and log the result."""
        source_collection = getattr(self, source_collection_name, None)
        destination_collection = getattr(self, destination_collection_name, None)
        if (
            source_collection is None
            or destination_collection is None
            or not selected_uids
        ):
            return {"added_uids": [], "removed_uids": [], "failed": []}

        if move and source_collection_name == destination_collection_name:
            self.print_terminal(
                "Move cancelled: source and destination collections are the same."
            )
            return {
                "added_uids": [],
                "removed_uids": [],
                "failed": [{"uid": None, "reason": "same source and destination"}],
            }

        # A move removes the entity from the source collection, which prunes it from the
        # selection: remember which moved uids were selected and reselect them afterwards.
        moved_selected = (
            [uid for uid in selected_uids if self.is_selected(uid)] if move else []
        )

        report = source_collection.transfer_uids_to_collection(
            destination_collection=destination_collection,
            uids=selected_uids,
            move=move,
        )

        if moved_selected:
            # Collection lookup handles both moved uids and failed moves restored to the source.
            self.set_selection(
                uids=[uid for uid in moved_selected if not self.is_selected(uid)],
                mode="add",
                source=self,
            )
        if move and report["added_uids"]:
            # The table tab follows the moved entities.
            self.show_collection_tab(destination_collection_name)

        operation = "Moved" if move else "Copied"
        self.print_terminal(
            f"{operation} {len(report['added_uids'])} entities from "
            f"{self.collection_display_name(source_collection_name)} to "
            f"{self.collection_display_name(destination_collection_name)}."
        )
        for failed in report["failed"]:
            self.print_terminal(
                f"{operation} skipped for uid {failed['uid']}: {failed['reason']}"
            )
        return report

    # ========================== Project-level selection store ==========================
    # The selection is UI state shared by the project window, all views and their trees.
    # It is stored once, here, as an insertion-ordered dict {uid: collection_name}: uids are
    # unique project-wide, the pick order is preserved, and uids from several collections can
    # be selected together. Every change must go through set_selection(), which emits:
    #   - signals.selection_modified(added_uids, removed_uids, changed_collection_names, source)
    #   - signals.selection_changed(collection) for each collection whose selection changed.
    # Collections expose their share of it through collection.selected_uids.

    _SELECTION_MODES = ("replace", "add", "remove", "toggle", "clear")

    def _init_selection(self):
        """Reset the selection store without emitting signals."""
        self._selection = {}
        self._active_selection_collection = None

    @property
    def active_selection_collection(self):
        """Name of the collection where the selection was last changed, or None."""
        return getattr(self, "_active_selection_collection", None)

    def collections_of_uids(self, uids: list = None) -> dict:
        """Return {uid: collection_name} for the uids found in the project collections.
        Vectorized: one isin() per collection, whatever the number of uids."""
        found = {}
        remaining = set(uids or [])
        for collection_name in self.tab_collection_dict.values():
            if not remaining:
                break
            collection = getattr(self, collection_name, None)
            if collection is None or "uid" not in collection.df.columns:
                continue
            uid_column = collection.df["uid"]
            for uid in uid_column[uid_column.isin(remaining)]:
                found[uid] = collection_name
            remaining.difference_update(found)
        return found

    def collection_of_uid(self, uid: str = None):
        """Return the name of the collection containing uid, or None if not found."""
        return self.collections_of_uids([uid]).get(uid)

    def selection_uids(self, collection: str = None) -> list:
        """Selected uids in pick order, in all collections or in the given one."""
        selection = getattr(self, "_selection", {})
        if collection is None:
            return list(selection)
        return [uid for uid, coll in selection.items() if coll == collection]

    def selection_collections(self) -> list:
        """Names of the collections that have selected entities, in pick order."""
        return list(dict.fromkeys(getattr(self, "_selection", {}).values()))

    def is_selected(self, uid: str = None) -> bool:
        return uid in getattr(self, "_selection", {})

    def set_selection(
        self,
        uids: list = None,
        mode: str = "replace",
        collection: str = None,
        source=None,
    ) -> bool:
        """
        Single entry point to change the project-level selection.

        mode:
            "replace" - the selection within the scope becomes uids (uids already selected keep
                        their position, so the click order is preserved)
            "add"     - add uids to the selection
            "remove"  - remove uids from the selection
            "toggle"  - select unselected uids and deselect selected ones
            "clear"   - deselect everything within the scope (uids is ignored)
        collection:
            collection name (e.g. "geol_coll"). If given, uids are assumed to belong to it, and
            the scope of "replace" and "clear" is limited to it. If None, the collection of each
            uid is looked up, and the scope is the whole project. Unknown uids are ignored.
        source:
            the object requesting the change, passed on with selection_modified so that it can
            ignore its own echo.

        Returns True if the selection changed (and signals were emitted).
        """
        if mode not in self._SELECTION_MODES:
            raise ValueError(f"Invalid selection mode: {mode}")
        if not hasattr(self, "_selection"):
            self._init_selection()
        if isinstance(uids, str):
            uids = [uids]
        uids = [uid for uid in dict.fromkeys(uids or []) if uid]

        old = self._selection
        new = dict(old)

        # Resolve collections once for all uids that may be added (only when not given).
        if collection is None and mode in ("replace", "add", "toggle"):
            uid_collections = self.collections_of_uids(
                [uid for uid in uids if mode != "toggle" or uid not in new]
            )
        else:
            uid_collections = {}

        def _add(uid):
            coll = collection or uid_collections.get(uid)
            if coll is None:
                return
            if new.get(uid) != coll:
                # Pop first so that a uid that changed collection goes to the end.
                new.pop(uid, None)
                new[uid] = coll

        if mode == "clear":
            for uid in [u for u, c in new.items() if collection is None or c == collection]:
                del new[uid]
        elif mode == "replace":
            # Uids that stay selected keep their position (click order is preserved);
            # new ones are appended below, in the given order.
            keep = set(uids)
            for uid in [
                u
                for u, c in new.items()
                if (collection is None or c == collection) and u not in keep
            ]:
                del new[uid]
        if mode in ("replace", "add"):
            for uid in uids:
                _add(uid)
        elif mode == "remove":
            for uid in uids:
                new.pop(uid, None)
        elif mode == "toggle":
            for uid in uids:
                if uid in new:
                    del new[uid]
                else:
                    _add(uid)

        # Store before emitting, so that slots read the new state (and may change it again).
        self._selection = new
        if collection is not None and mode != "remove":
            self._active_selection_collection = collection
        elif mode in ("add", "toggle", "replace") and uids and uids[-1] in new:
            self._active_selection_collection = new[uids[-1]]
        if not new and collection is None:
            self._active_selection_collection = None

        # A uid that changed collection is reported as removed and added.
        moved = [uid for uid in new if uid in old and old[uid] != new[uid]]
        added = [uid for uid in new if uid not in old] + moved
        removed = [uid for uid in old if uid not in new] + moved
        if not (added or removed):
            return False

        changed_collections = list(
            dict.fromkeys([new[uid] for uid in added] + [old[uid] for uid in removed])
        )
        self.signals.selection_modified.emit(
            added, removed, changed_collections, source
        )
        for collection_name in changed_collections:
            changed_collection = getattr(self, collection_name, None)
            if changed_collection is not None:
                self.signals.selection_changed.emit(changed_collection)
        return True

    def restrict_selection_for_tool(
        self,
        valid: dict = None,
        topologies: list = None,
        require_properties: list = None,
        same_parent: bool = False,
        cross_collection: bool = False,
        min_selected: int = 1,
        max_selected: int = None,
        view=None,
        tool_name: str = None,
    ):
        """
        Before a tool runs, reduce the project selection to exactly the entities the tool will use,
        so that entities it cannot use do not stay selected.

        valid:        {collection_name: [topologies] or None (any topology)}; None = any collection.
        topologies:   with valid None, the topologies accepted in any collection (None = any).
        require_properties: only entities having all these properties (e.g. ["Normals"]) are usable.
        same_parent:  inputs and outputs must belong to the same parent (cross-section): only entities
                      with the parent_uid of the cross-section of view (a cross-section view), or else
                      of the last selected usable entity, are used (entities with no parent form their
                      own group).
        min_selected: minimum number of usable entities, otherwise nothing changes and None is returned.
        max_selected: the tool uses only the last max_selected usable entities (in click order).
        view:         for tools running in a view, entities not shown in that view are not usable.
        cross_collection: usable entities of all the allowed collections are used together (tools that
                      modify or derive each entity independently, or cut entities with another one;
                      each output stays in the collection of its input). The tool must then get the
                      collection of each uid (helper_functions.entity_collection) and the uids from
                      helper_functions.tool_uids, since ProjectWindow.selected_uids is limited to
                      the tab in front.

        Without cross_collection, the tool works on one collection: the one of the table tab in front
        if it contains usable entities, otherwise the one of the last selected usable entity.
        The tab of that collection (of the last used entity, with cross_collection) is brought to front.
        Returns the list of uids the tool will use, or None if there are not enough.
        """
        tool_label = (
            tool_name.replace("_", " ")
            if tool_name and tool_name.isidentifier()
            else "this tool"
        )
        selection = getattr(self, "_selection", {})
        view_uids = set(view.actors_df["uid"]) if view is not None else None
        # Topologies of the selected uids, one vectorized lookup per collection.
        uid_topologies = {}
        for collection_name in set(selection.values()):
            collection = getattr(self, collection_name, None)
            if collection is None or "topology" not in collection.df.columns:
                continue
            rows = collection.df[collection.df["uid"].isin(list(selection))]
            uid_topologies.update(zip(rows["uid"], rows["topology"]))

        def usable(uid):
            collection_name = selection[uid]
            if valid is not None and collection_name not in valid:
                return False
            if view_uids is not None and uid not in view_uids:
                return False
            allowed = valid.get(collection_name) if valid is not None else topologies
            if allowed is not None and uid_topologies.get(uid) not in allowed:
                return False
            if require_properties:
                # Collections without properties (e.g. cross-sections) have no such column.
                properties = uid_metadata(
                    getattr(self, collection_name), uid, "properties_names", None
                )
                properties = list(properties) if isinstance(properties, (list, tuple)) else []
                if not all(name in properties for name in require_properties):
                    return False
            return True

        candidates = [uid for uid in selection if usable(uid)]
        if cross_collection:
            chosen = candidates
        else:
            shown_collection = self.tab_collection_dict.get(self.shown_table)
            if any(selection[uid] == shown_collection for uid in candidates):
                target_collection = shown_collection
            elif candidates:
                target_collection = selection[candidates[-1]]
            else:
                target_collection = None
            chosen = [uid for uid in candidates if selection[uid] == target_collection]
        if same_parent and chosen:

            def parent_of(uid):
                parent = uid_metadata(getattr(self, selection[uid]), uid, "parent_uid", "")
                return parent if isinstance(parent, str) else ""

            # In a cross-section view, the cross-section of the view; elsewhere the parent of the
            # last selected entity.
            view_section = getattr(view, "this_x_section_uid", None)
            if isinstance(view_section, str) and view_section:
                target_parent = view_section
            else:
                target_parent = parent_of(chosen[-1])
            n_before_parent_filter = len(chosen)
            chosen = [uid for uid in chosen if parent_of(uid) == target_parent]
            if len(chosen) < n_before_parent_filter:
                self.print_terminal(
                    f" -- {tool_label}: inputs and outputs must belong to one cross-section: "
                    f"{n_before_parent_filter - len(chosen)} entities of other cross-sections "
                    f"(or not on a cross-section) are not used -- "
                )
        if max_selected:
            chosen = chosen[-max_selected:]
        if cross_collection:
            target_collection = selection[chosen[-1]] if chosen else None

        if len(chosen) < min_selected:
            if valid is None:
                needed = "/".join(topologies) if topologies else "entities"
                if require_properties:
                    needed += " with " + ", ".join(require_properties)
            else:
                needed = " or ".join(
                    f"{'/'.join(topos) if topos else 'entities'} in {self.collection_display_name(coll)}"
                    for coll, topos in valid.items()
                )
            self.print_terminal(
                f" -- {tool_label}: select at least {min_selected} {needed}"
                + (" shown in this view" if view is not None else "")
                + (" belonging to the same cross-section" if same_parent else "")
                + " -- "
            )
            return None

        previous = list(selection)
        if set(previous) != set(chosen):
            self.set_selection(uids=chosen, mode="replace", source=view or self)
            used_collections = ", ".join(
                self.collection_display_name(coll)
                for coll in dict.fromkeys(selection[uid] for uid in chosen)
            )
            self.print_terminal(
                f" -- {tool_label}: {len(previous) - len(chosen)} entities deselected, "
                f"working on {len(chosen)} in {used_collections} -- "
            )
        self.show_collection_tab(target_collection)
        return chosen

    def _prune_selection(self, uids=None, collection=None):
        """Slot for entities_removed: drop removed entities from the selection. Entities still in
        their collection (replaced in place, e.g. detached from a removed cross-section) stay."""
        if isinstance(uids, str):
            uids = [uids]
        still_there = set(collection.get_uids) if hasattr(collection, "get_uids") else set()
        uids = [
            uid for uid in (uids or [])
            if isinstance(uid, str) and self.is_selected(uid) and uid not in still_there
        ]
        if uids:
            self.set_selection(uids=uids, mode="remove", source=self)

    # ------------------- Selection adapter: project window tables -------------------
    # Outbound: a selection made in a table replaces the selection of its collection in the store.
    # Inbound: when the store changes, the tables of the changed collections are reselected from it,
    # except the table that requested the change. The selection model signals are not blocked (the
    # table view repaints from them): the _syncing_table_selection flag stops the echo instead.

    def connect_table_selection(self):
        """Connect each table's selection model and model reset to the selection store.
        Must be called after setModel(), which replaces the selection model."""
        self._syncing_table_selection = False
        for table_view, collection_name in self.table_view_collection_dict.items():
            selection_model = table_view.selectionModel()
            if selection_model is not None:
                selection_model.selectionChanged.connect(
                    lambda _selected, _deselected, tv=table_view, coll=collection_name: (
                        self._on_table_selection_changed(table_view=tv, collection_name=coll)
                    )
                )
            if table_view.model() is not None:
                # A model reset (entities added/removed) clears the table selection silently.
                table_view.model().modelReset.connect(
                    lambda tv=table_view, coll=collection_name: self._sync_table_selection(
                        table_view=tv, collection_name=coll
                    )
                )

    def _table_view_of_collection(self, collection_name: str = None):
        for table_view, coll_name in self.table_view_collection_dict.items():
            if coll_name == collection_name:
                return table_view
        return None

    def _on_table_selection_changed(self, table_view=None, collection_name: str = None):
        """Outbound: the rows selected in a table become the selection of its collection."""
        if getattr(self, "_syncing_table_selection", False):
            return
        if self.selection_frozen:
            # A tool is running: undo the change in the table.
            self._sync_table_selection(table_view=table_view, collection_name=collection_name)
            return
        self.set_selection(
            uids=self.get_selected_uids_from_table(table_view=table_view),
            mode="replace",
            collection=collection_name,
            source=table_view,
        )

    def _on_selection_modified_tables(
        self, added=None, removed=None, collections=None, source=None
    ):
        """Inbound: reselect the tables of the collections whose selection changed, then
        bring to front the tab of the collection where entities were just selected."""
        for collection_name in collections or []:
            table_view = self._table_view_of_collection(collection_name)
            if table_view is not None and table_view is not source:
                self._sync_table_selection(
                    table_view=table_view, collection_name=collection_name
                )
        self._show_tab_of_selection(added=added, source=source)

    def _show_tab_of_selection(self, added=None, source=None):
        """When entities are selected from a view or a view tree, show the table tab of
        their collection (the one of the last selected uid), so that the tab in front, used
        by selected_collection / selected_uids, matches where the user is selecting.
        Not done for selections made in the tables themselves (the tab is already in front),
        for internal updates of the store (source is the project), or for deselections."""
        if (
            not added
            or source is self
            or any(source is table_view for table_view in self.table_view_collection_dict)
        ):
            return
        self.show_collection_tab(self._selection.get(added[-1]))

    def show_collection_tab(self, collection_name: str = None):
        """Bring to front the project window table tab of collection_name (e.g. "geol_coll")."""
        tab_name = next(
            (tab for tab, coll in self.tab_collection_dict.items() if coll == collection_name),
            None,
        )
        tab_widget = getattr(self, tab_name, None) if tab_name else None
        if tab_widget is not None and self.tabWidgetTopLeft.currentWidget() is not tab_widget:
            self.tabWidgetTopLeft.setCurrentWidget(tab_widget)

    def _sync_table_selection(self, table_view=None, collection_name: str = None):
        """Select in table_view exactly the rows of the uids selected in the store, with a
        single select() call. Rows are found with isin() on the dataframe (source model rows
        are dataframe rows), merged into contiguous ranges and mapped through the proxy."""
        collection = getattr(self, collection_name, None)
        if table_view is None or collection is None:
            return
        selection_model = table_view.selectionModel()
        proxy_model = table_view.model()
        if selection_model is None or proxy_model is None:
            return
        source_model = proxy_model.sourceModel()
        selection = QItemSelection()
        selected_uids = self.selection_uids(collection=collection_name)
        if selected_uids and "uid" in collection.df.columns and source_model is not None:
            rows = np.flatnonzero(collection.df["uid"].isin(selected_uids).to_numpy())
            last_column = max(collection.df.shape[1] - 1, 0)
            source_selection = QItemSelection()
            start = previous = None
            for row in rows.tolist() + [None]:
                if start is not None and row != previous + 1:
                    source_selection.select(
                        source_model.index(start, 0),
                        source_model.index(previous, last_column),
                    )
                    start = None
                if row is not None and start is None:
                    start = row
                previous = row
            selection = proxy_model.mapSelectionFromSource(source_selection)
        self._syncing_table_selection = True
        try:
            selection_model.select(
                selection,
                QItemSelectionModel.ClearAndSelect | QItemSelectionModel.Rows,
            )
        finally:
            self._syncing_table_selection = False

    @property
    def selected_uids(self):
        """Returns the uids selected in the collection of the table tab currently shown,
        read from the project selection store (tables mirror it), in pick order."""
        return self.selection_uids(collection=self.selected_collection)

    @uses_selection(valid=None, cross_collection=True)
    def show_info_on_entities(self):
        """Print the selected entities' (of any collection) VTK descriptions in the project terminal."""
        self.tabWidgetBottomLeft.setCurrentWidget(self.tabTerminal)
        uids = tool_uids(self)
        if not uids:
            self.print_terminal("No entities selected.")
            return

        for uid in uids:
            collection = entity_collection(self, uid)
            vtk_object = collection.get_uid_vtk_obj(uid)
            self.print_terminal(f"{collection.get_uid_name(uid)} (UID: {uid})")
            self.print_terminal(
                str(vtk_object)
                if vtk_object is not None
                else "No VTK object available."
            )

    @uses_selection(valid=None, cross_collection=True)
    def entity_clone(self):
        """Clone the selected entities (of any collection), each in its own collection, using the
        shared copy-to-collection implementation."""
        self.tabWidgetBottomLeft.setCurrentWidget(self.tabTerminal)
        uids = tool_uids(self)
        if not uids:
            self.print_terminal("No entities selected.")
            return
        uids_by_collection = {}
        for uid in uids:
            uids_by_collection.setdefault(entity_collection(self, uid).collection_name, []).append(uid)
        reports = []
        for collection_name, collection_uids in uids_by_collection.items():
            reports.append(
                self.transfer_entities_between_collections(
                    source_collection_name=collection_name,
                    destination_collection_name=collection_name,
                    selected_uids=collection_uids,
                    move=False,
                )
            )
        # The clones replace the originals in the selection.
        clone_uids = [uid for report in reports for uid in report.get("added_uids", []) if uid]
        if clone_uids:
            self.set_selection(uids=clone_uids, mode="replace", source=self)
        return reports[0] if len(reports) == 1 else reports

    @uses_selection(valid=None, cross_collection=True)
    def entity_remove(self):
        """Remove the selected entities, of any collection."""
        uids = tool_uids(self)
        if not uids:
            return
        """Confirm removal dialog."""
        names = [entity_collection(self, uid).get_uid_name(uid) for uid in uids]
        if len(names) > 10:
            msg = f"{names[:10]} and {len(names[10:])} more"
        else:
            msg = f"{names}"
        check = QMessageBox.question(
            self,
            "Remove Entities",
            (f"Do you really want to remove entities\n{msg}\nPlease confirm."),
            QMessageBox.Yes | QMessageBox.No,
            QMessageBox.No,
        )
        if check == QMessageBox.No:
            return
        """Remove entities, once per collection."""
        uids_by_collection = {}
        for uid in uids:
            uids_by_collection.setdefault(entity_collection(self, uid), []).append(uid)
        section_uids = uids_by_collection.get(self.xsect_coll, [])
        if section_uids and not self._remove_or_detach_section_entities(section_uids):
            return  # cancelled
        for collection, collection_uids in uids_by_collection.items():
            # entities already removed with their cross-section are skipped
            collection_uids = [u for u in collection_uids if u in set(collection.get_uids)]
            if collection_uids:
                collection.remove_entities(collection_uids)

    # Collections that can hold entities on a cross-section (parent_uid = section uid).
    _SECTION_ENTITY_COLLECTIONS = (
        "geol_coll", "fluid_coll", "backgrnd_coll", "boundary_coll", "dom_coll", "image_coll",
        "mesh3d_coll",
    )

    def _remove_or_detach_section_entities(self, section_uids=None):
        """Before cross-sections are removed: ask whether the entities on them are removed too or
        kept, detached from the section (collection.detach_from_x_section: no parent_uid,
        XsPolyLine -> PolyLine, XsVertexSet -> VertexSet). Entities that cannot exist without
        their section (collection.can_detach_from_x_section False: DomXs, XsImage, XsVoxet) are
        removed in both cases. Returns False if cancelled."""
        on_sections = []  # (collection, uid, can be detached)
        for collection_name in self._SECTION_ENTITY_COLLECTIONS:
            collection = getattr(self, collection_name, None)
            if collection is None or "parent_uid" not in collection.df.columns:
                continue
            for uid in collection.df.loc[collection.df["parent_uid"].isin(section_uids), "uid"]:
                on_sections.append((collection, uid, collection.can_detach_from_x_section(uid)))
        if not on_sections:
            return True
        n_detachable = sum(1 for _, _, detachable in on_sections if detachable)
        n_only_removed = len(on_sections) - n_detachable
        message = f"{len(on_sections)} entities are on the cross-sections being removed."
        if n_only_removed:
            message += (
                f"\n{n_only_removed} of them (intersections of DEMs/DOMs, section images and "
                "meshes) cannot exist without their cross-section and are removed in any case."
            )
        if n_detachable:
            message += (
                "\n\nRemove the other entities too, or keep them detached from the cross-section "
                "(as PolyLine / VertexSet, no longer linked to a section)?"
            )
            choice = options_dialog(
                title="Remove cross-sections",
                message=message,
                yes_role="Remove them",
                no_role="Keep them detached",
                reject_role="Cancel",
            )
        else:
            choice = options_dialog(
                title="Remove cross-sections",
                message=message,
                yes_role="Remove them",
                no_role=None,
                reject_role="Cancel",
            )
        if choice not in (0, 1) or (choice == 1 and not n_detachable):
            return False
        to_detach, to_remove = {}, {}
        for collection, uid, detachable in on_sections:
            target = to_detach if choice == 1 and detachable else to_remove
            target.setdefault(collection, []).append(uid)
        for collection, uids in to_detach.items():
            collection.detach_from_x_section(uids)
        for collection, uids in to_remove.items():
            collection.remove_entities(uids)
        return True

    def _get_seismic_image_uids(self):
        """Return the uid set of imported seismic images currently stored in the project."""
        try:
            seismic_rows = self.image_coll.df.loc[
                self.image_coll.df["topology"] == "Seismics", "uid"
            ].to_list()
        except Exception:
            return set()
        return {str(uid).strip() for uid in seismic_rows if str(uid).strip()}

    def _collect_orphaned_seismic_parent_links(self):
        """Collect geological entities whose parent_uid points to a missing seismic volume."""
        try:
            geol_df = self.geol_coll.df
        except Exception:
            return []

        if geol_df.empty or "parent_uid" not in geol_df.columns:
            return []

        seismic_uids = self._get_seismic_image_uids()
        xsection_uids = {
            str(uid).strip() for uid in self.xsect_coll.get_uids if str(uid).strip()
        }
        well_uids = {
            str(uid).strip() for uid in self.well_coll.get_uids if str(uid).strip()
        }

        orphan_groups = {}
        for _, row in geol_df.iterrows():
            parent_uid = str(row.get("parent_uid", "") or "").strip()
            if not parent_uid:
                continue

            topology = str(row.get("topology", "") or "").strip()
            if topology.startswith("Xs"):
                continue

            if (
                parent_uid in seismic_uids
                or parent_uid in xsection_uids
                or parent_uid in well_uids
            ):
                continue

            uid = str(row.get("uid", "") or "").strip()
            if not uid:
                continue

            group = orphan_groups.setdefault(
                parent_uid,
                {
                    "parent_uid": parent_uid,
                    "uids": [],
                    "names": set(),
                    "roles": set(),
                    "features": set(),
                },
            )
            group["uids"].append(uid)

            name = str(row.get("name", "") or "").strip()
            role = str(row.get("role", "") or "").strip()
            feature = str(row.get("feature", "") or "").strip()
            if name:
                group["names"].add(name)
            if role:
                group["roles"].add(role)
            if feature:
                group["features"].add(feature)

        orphan_list = []
        from pzero.helpers.seismic_relink import (
            find_derived_surface_links,
            find_legacy_model_boundaries,
            find_legacy_reference_links,
        )

        records = geol_df.to_dict("records")
        for parent_uid, group in orphan_groups.items():
            derived = find_derived_surface_links(records, parent_uid)
            references = find_legacy_reference_links(records, parent_uid)
            boundaries = find_legacy_model_boundaries(
                records, self.boundary_coll.df.to_dict("records"), parent_uid
            )
            preview_names = ", ".join(sorted(group["names"])[:3])
            role_preview = ", ".join(sorted(group["roles"])[:2])
            label = f"{parent_uid} | {len(group['uids'])} linked objects + {len(derived)} surfaces + {len(references)} references + {len(boundaries)} model boundaries"
            if role_preview:
                label += f" | roles: {role_preview}"
            if preview_names:
                label += f" | {preview_names}"
            group["label"] = label
            orphan_list.append(group)

        orphan_list.sort(
            key=lambda item: (-len(item["uids"]), str(item["parent_uid"]).lower())
        )
        return orphan_list

    def _prompt_orphaned_seismic_relink(self, imported_file_name=None):
        """Optionally map orphaned interpretation entities to the newly imported seismic."""
        orphan_groups = self._collect_orphaned_seismic_parent_links()
        if not orphan_groups:
            return None

        choice_list = ["Do not link interpreted entities"]
        label_to_parent_uid = {choice_list[0]: None}
        for group in orphan_groups:
            choice_list.append(group["label"])
            label_to_parent_uid[group["label"]] = group["parent_uid"]

        imported_name = (
            os_path.basename(imported_file_name)
            if imported_file_name
            else "the imported SEG-Y"
        )
        selected_label = input_combo_dialog(
            parent=self,
            title="Link interpreted entities",
            label=(
                f"Link interpreted horizons/faults to {imported_name}? "
                "Legacy lines, matching derived surfaces, tagged reference horizons and model boundaries will be aligned to this import; "
                "original coordinates are retained in the object metadata."
            ),
            choice_list=choice_list,
        )
        return label_to_parent_uid.get(selected_label)

    def relink_geological_parent_uid(self, old_parent_uid=None, new_parent_uid=None):
        """Relink a seismic interpretation group and migrate its legacy frame atomically."""
        old_parent_uid = str(old_parent_uid or "").strip()
        new_parent_uid = str(new_parent_uid or "").strip()
        if not old_parent_uid or not new_parent_uid or old_parent_uid == new_parent_uid:
            return []

        try:
            mask = (
                self.geol_coll.df["parent_uid"].fillna("").astype(str).str.strip()
                == old_parent_uid
            )
            if "topology" in self.geol_coll.df.columns:
                mask = mask & (
                    ~self.geol_coll.df["topology"]
                    .fillna("")
                    .astype(str)
                    .str.startswith("Xs")
                )
        except Exception:
            return []

        updated_uids = self.geol_coll.df.loc[mask, "uid"].astype(str).to_list()
        if not updated_uids:
            return []

        from pzero.helpers.seismic_relink import (
            prepare_relinked_interpretations,
            find_derived_surface_links,
            find_legacy_model_boundaries,
            find_legacy_reference_links,
        )

        boundary_sources = find_legacy_model_boundaries(
            self.geol_coll.df.to_dict("records"),
            self.boundary_coll.df.to_dict("records"),
            old_parent_uid,
        )
        derived_sources = find_derived_surface_links(
            self.geol_coll.df.to_dict("records"), old_parent_uid
        )
        reference_sources = find_legacy_reference_links(
            self.geol_coll.df.to_dict("records"), old_parent_uid
        )
        updated_uids.extend(uid for uid in derived_sources if uid not in updated_uids)
        updated_uids.extend(uid for uid in reference_sources if uid not in updated_uids)
        target = self.image_coll.get_uid_vtk_obj(new_parent_uid)
        objects = {uid: self.geol_coll.get_uid_vtk_obj(uid) for uid in updated_uids}
        objects.update(
            {uid: self.boundary_coll.get_uid_vtk_obj(uid) for uid in boundary_sources}
        )
        try:
            replacements = prepare_relinked_interpretations(
                objects,
                target,
                old_parent_uid,
                new_parent_uid,
                dict(derived_sources, **reference_sources, **boundary_sources),
            )
        except (ValueError, OSError, KeyError) as error:
            self.print_terminal(f"Interpretation linking stopped: {error}")
            QMessageBox.warning(self, "Cannot align interpretations", str(error))
            return []
        # No object or parent link changes until the entire group validates.
        for uid, replacement in replacements.items():
            objects[uid].DeepCopy(replacement)
            objects[uid].Modified()
        self.geol_coll.df.loc[
            self.geol_coll.df["uid"].isin(updated_uids), "parent_uid"
        ] = new_parent_uid
        self.geol_coll.modelReset.emit()
        if replacements:
            changed_geology = [uid for uid in updated_uids if uid in replacements]
            self.signals.geom_modified.emit(changed_geology, self.geol_coll)
            self.print_terminal(
                f"Aligned {len(changed_geology)} geological objects (including {len(derived_sources)} recovered surfaces and {len(reference_sources)} reference horizons) and {len(boundary_sources)} model boundaries to the imported seismic coordinates and domain."
            )
        if boundary_sources:
            self.boundary_coll.df.loc[
                self.boundary_coll.df["uid"].isin(boundary_sources), "parent_uid"
            ] = new_parent_uid
            self.boundary_coll.modelReset.emit()
            self.signals.geom_modified.emit(list(boundary_sources), self.boundary_coll)
            self.signals.metadata_modified.emit(
                list(boundary_sources), self.boundary_coll
            )
        self.signals.metadata_modified.emit(updated_uids, self.geol_coll)
        return updated_uids

    @uses_selection(
        topologies=["VertexSet", "XsVertexSet", "PolyLine", "XsPolyLine", "TriSurf", "PCDom", "TSDom"],
        same_parent=True,
        min_selected=2,
    )
    @freeze_gui_onoff
    def entities_merge(self):
        """Merge entities of the same topology into a multi-part entity, in the active collection."""
        if not self.selected_uids:
            return
        # Input entities and output are in the active collection (see @uses_selection).
        collection = active_collection(self)
        # All inputs share the same parent_uid (cross-section or none): @uses_selection(same_parent=True)
        # deselected the others. The output belongs to the same parent.
        xsect_list = [collection.get_uid_x_section(uid) for uid in self.selected_uids]

        """Proceed with existing logic to collect properties and merge."""
        # Create deepcopy of the entity dictionary of the collection, and offer as choices the
        # metadata values of the selected entities, for the fields that the collection has.
        new_dict = deepcopy(collection.entity_dict)
        input_dict = {
            "name": ["New name: ", [collection.get_uid_name(uid) for uid in self.selected_uids]],
            "topology": ["Topology", [collection.get_uid_topology(uid) for uid in self.selected_uids]],
        }
        for key, label in (("role", "Role: "), ("feature", "Feature: "), ("scenario", "Scenario: ")):
            if key in new_dict:
                input_dict[key] = [
                    label,
                    [str(uid_metadata(collection, uid, key, "undef")) for uid in self.selected_uids],
                ]
        input_dict["parent_uid"] = ["XSection: ", xsect_list]
        for key in input_dict:
            input_dict[key][1] = list(dict.fromkeys(input_dict[key][1]))
        updt_dict = multiple_input_dialog(
            title="Merge entities to multi-part", input_dict=input_dict
        )
        """Check if the output of the widget is empty or not. If the Cancel sender was clicked, the tool quits"""
        if updt_dict is None:
            return
        """Set the values that have been typed by the user through the multiple input widget."""
        for key in updt_dict:
            new_dict[key] = updt_dict[key]
        """Create an empty vtk entity from classes VertexSet, PolyLine, TriSurf, XsVertexSet, XsPolyLine (geology), 
        TSDom, PCDom (DOM)."""
        if new_dict["topology"] == "VertexSet":
            new_dict["vtk_obj"] = VertexSet()
        elif new_dict["topology"] == "PolyLine":
            new_dict["vtk_obj"] = PolyLine()
        elif new_dict["topology"] == "TriSurf":
            new_dict["vtk_obj"] = TriSurf()
        elif new_dict["topology"] == "XsVertexSet":
            new_dict["vtk_obj"] = XsVertexSet()
        elif new_dict["topology"] == "XsPolyLine":
            new_dict["vtk_obj"] = XsPolyLine()
        elif new_dict["topology"] == "TSDom":
            new_dict["vtk_obj"] = TSDom()
        elif new_dict["topology"] == "PCDom":
            new_dict["vtk_obj"] = PCDom()
        else:
            return
        # A multipart entity has one topology: only entities of the chosen topology are merged, and
        # the others are deselected.
        merge_uids = [
            uid
            for uid in self.selected_uids
            if collection.get_uid_topology(uid) == new_dict["topology"]
        ]
        if len(merge_uids) < 2:
            self.print_terminal(
                f" -- Merge to multipart: select at least 2 entities of topology {new_dict['topology']} -- "
            )
            return
        if len(merge_uids) < len(self.selected_uids):
            self.print_terminal(
                f" -- Merge to multipart: {len(self.selected_uids) - len(merge_uids)} entities "
                f"of other topologies deselected -- "
            )
            self.set_selection(uids=merge_uids, mode="replace", source=self)
        # Ask whether to keep or removed merged entities.
        remove_merged_option = options_dialog(
            title="Remove merged entities?",
            message="Do you want to keep or remove merged entities?",
            yes_role="Keep",
            no_role="Remove",
            reject_role="Quit merging",
        )
        if not (remove_merged_option == 0 or remove_merged_option == 1):
            return
        # Create a vtkAppendPolyData filter to merge all input vtk objects
        vtkappend = vtkAppendPolyData()
        # Collect the entities of the chosen topology to create the merge.
        for uid in merge_uids:
            vtkappend.AddInputData(collection.get_uid_vtk_obj(uid))
            if remove_merged_option == 1:
                collection.remove_entity(uid=uid)
        vtkappend.Update()
        # ShallowCopy is the way to copy the new vtk object into the empty instance created above.
        new_dict["vtk_obj"].ShallowCopy(vtkappend.GetOutput())
        new_dict["vtk_obj"].Modified()
        # Test if the merged object is not empty.
        if new_dict["vtk_obj"].points_number == 0:
            return
        # Add new entity from surf_dict. Function add_entity_from_dict creates a new uid
        uid_new = collection.add_entity_from_dict(new_dict)
        # The merged entity is selected (as for weld).
        if uid_new:
            self.set_selection(uids=[uid_new], mode="replace", source=self)

    @uses_selection(valid={"dom_coll": None})
    def texture_add(self):
        """Add texture to selected DEMs. Just rows completely selected are considered."""
        if not self.shown_table == "tabDOMs":
            return
        if not self.selected_uids:
            return
        # Map Image selection dialog.
        map_image_names = self.image_coll.df.loc[
            self.image_coll.df["topology"] == "MapImage", "name"
        ].to_list()
        map_image_name = input_combo_dialog(
            parent=None,
            title="Add texture to DEM",
            label="Choose Map Image",
            choice_list=map_image_names,
        )
        if not map_image_name:
            return
        map_image_uid = self.image_coll.df.loc[
            self.image_coll.df["name"] == map_image_name, "uid"
        ].values[0]
        if map_image_uid not in self.image_coll.get_uids:
            return
        # Add textures.
        dom_uids = self.selected_uids
        for dom_uid in dom_uids:
            if isinstance(self.dom_coll.get_uid_vtk_obj(dom_uid), DEM):
                self.dom_coll.add_map_texture_to_dom(
                    dom_uid=dom_uid, map_image_uid=map_image_uid
                )

    @uses_selection(valid={"dom_coll": None})
    def texture_remove(self):
        """Remove texture to selected DEMs. Just rows completely selected are considered."""
        if not self.shown_table == "tabDOMs":
            return
        if not self.selected_uids:
            return
        # Map Image selection dialog.
        map_image_names = self.image_coll.df.loc[
            self.image_coll.df["topology"] == "MapImage", "name"
        ].to_list()
        map_image_name = input_combo_dialog(
            parent=None,
            title="Remove texture from DEM",
            label="Choose Map Image",
            choice_list=map_image_names,
        )
        if not map_image_name:
            return
        map_image_uid = self.image_coll.df.loc[
            self.image_coll.df["name"] == map_image_name, "uid"
        ].values[0]
        if map_image_uid not in self.image_coll.get_uids:
            return
        # Remove textures.
        if map_image_uid in self.image_coll.get_uids:
            dom_uids = self.selected_uids
            for dom_uid in dom_uids:
                self.dom_coll.remove_map_texture_from_dom(
                    dom_uid=dom_uid, map_image_uid=map_image_uid
                )

    # Cross-sections have no properties.
    @uses_selection(valid={"geol_coll": None, "fluid_coll": None, "backgrnd_coll": None, "boundary_coll": None, "dom_coll": None, "image_coll": None, "mesh3d_coll": None, "well_coll": None}, cross_collection=True)
    @freeze_gui_onoff
    def property_add(self):
        """Add an empty property to the selected entities of the active collection."""
        if not tool_uids(self):
            return
        input_dict = {
            "property_name": ["Property name: ", "new_property"],
            "property_components": ["Property components: ", 1],
        }
        updt_dict = multiple_input_dialog(
            title="Add empty property", input_dict=input_dict
        )
        if updt_dict is None:
            return
        for uid in tool_uids(self):
            collection = entity_collection(self, uid)
            if not updt_dict["property_name"] in collection.get_uid_properties_names(uid):
                collection.append_uid_property(
                    uid=uid,
                    property_name=updt_dict["property_name"],
                    property_components=updt_dict["property_components"],
                )
        # Finally update properties legend.
        self.prop_legend.update_widget(self)

    # Cross-sections have no properties.
    @uses_selection(valid={"geol_coll": None, "fluid_coll": None, "backgrnd_coll": None, "boundary_coll": None, "dom_coll": None, "image_coll": None, "mesh3d_coll": None, "well_coll": None}, cross_collection=True)
    def property_remove(self):
        """Remove a property from the selected entities (of any collection). Only properties present
        on all the selected entities are offered."""
        uids = tool_uids(self)
        if not uids:
            return
        property_name_list = entity_collection(self, uids[0]).get_uid_properties_names(uid=uids[0])
        for uid in uids[1:]:
            property_name_list = [
                name
                for name in property_name_list
                if name in entity_collection(self, uid).get_uid_properties_names(uid=uid)
            ]
        if not property_name_list:
            self.print_terminal(" -- No property shared by all selected entities -- ")
            return
        property_name = input_combo_dialog(
            parent=None,
            title="Remove selected property",
            label="Remove property",
            choice_list=property_name_list,
        )
        if property_name is None:
            return
        for uid in uids:
            entity_collection(self, uid).remove_uid_property(uid=uid, property_name=property_name)
        # Finally update properties legend.
        self.prop_legend.update_widget(self)

    @uses_selection(topologies=["VertexSet", "XsVertexSet", "TriSurf", "XsPolyLine", "PCDom"], cross_collection=True)
    def normals_calculate(self):
        """Properties > Calculate Normals: point sets (from dip/direction), TriSurfs, XsPolyLines and
        point clouds (from geometry), of any collection (see orientation_analysis.set_normals)."""
        set_normals(self)

    def lineations_calculate(self):
        """Properties > Calculate Lineations: point sets (from Plunge/Trend) and lines (from their
        segments), of any collection (see orientation_analysis.set_lineations)."""
        set_lineations(self)

    @uses_selection(valid={"dom_coll": ["PCDom"]})
    def build_octree(self):
        if self.selected_uids:
            for uid in self.selected_uids:
                if self.shown_table == "tabGeology":
                    entity = self.geol_coll.get_uid_vtk_obj(uid)
                elif self.shown_table == "tabXSections":
                    entity = self.xsect_coll.get_uid_vtk_obj(uid)
                elif self.shown_table == "tabMeshes":
                    entity = self.mesh3d_coll.get_uid_vtk_obj(uid)
                elif self.shown_table == "tabDOMs":
                    entity = self.dom_coll.get_uid_vtk_obj(uid)
                elif self.shown_table == "tabImages":
                    entity = self.image_coll.get_uid_vtk_obj(uid)
                elif self.shown_table == "tabBoundaries":
                    entity = self.boundary_coll.get_uid_vtk_obj(uid)
                elif self.shown_table == "tabWells":
                    entity = self.well_coll.get_uid_vtk_obj(uid)

                octree = vtkOctreePointLocator()
                octree.SetDataSet(entity)
                octree.BuildLocator()
                entity.locator = octree

    def _locate_pymeshit_sources(self) -> Optional[Path]:
        """Return the directory containing the PyMeshIt workflow GUI entry point."""
        pzero_dir = Path(__file__).resolve().parent
        repo_root = pzero_dir.parent

        bundled_dir = pzero_dir / "pymeshit_app"

        candidate_dirs = [bundled_dir]

        env_path = os.getenv(PYMESHIT_ENV_VAR)
        if env_path:
            env_candidate = Path(env_path).expanduser()
            if env_candidate.is_file():
                env_candidate = env_candidate.parent
            candidate_dirs.append(env_candidate)

        candidate_dirs.extend(
            [
                pzero_dir / "Pymeshit",
                pzero_dir / "MeshIt",
                pzero_dir / "MeshIt-master",
                repo_root / "Pymeshit",
                repo_root / "MeshIt",
                repo_root / "MeshIt-master",
            ]
        )

        checked = set()
        for candidate in candidate_dirs:
            if not candidate:
                continue
            candidate = candidate.expanduser().resolve()
            if candidate in checked:
                continue
            checked.add(candidate)
            if (candidate / PYMESHIT_ENTRY_FILE).exists():
                return candidate
        return None

    def _load_pymeshit_gui_class(self):
        """Load the bundled PyMeshIt workflow GUI class."""
        pymeshit_dir = self._locate_pymeshit_sources()
        if pymeshit_dir is None:
            raise FileNotFoundError(
                "PyMeshIt sources were not found. Place the 'MeshIt-master' folder next to "
                "PZero or set the PZERO_PYMESHIT_PATH environment variable."
            )

        sys_path_entry = str(pymeshit_dir)
        if sys_path_entry not in sys.path:
            sys.path.insert(0, sys_path_entry)

        entry_path = (Path(pymeshit_dir) / PYMESHIT_ENTRY_FILE).resolve()
        pymeshit_module = sys.modules.get(PYMESHIT_MODULE_NAME)

        if Path(getattr(pymeshit_module, "__file__", "")).resolve() != entry_path:
            importlib.invalidate_caches()
            sys.modules.pop(PYMESHIT_MODULE_NAME, None)
            spec = importlib.util.spec_from_file_location(
                PYMESHIT_MODULE_NAME, str(entry_path)
            )
            if spec is None or spec.loader is None:
                raise ImportError("Could not create module spec for PyMeshIt GUI")
            pymeshit_module = importlib.util.module_from_spec(spec)
            sys.modules[PYMESHIT_MODULE_NAME] = pymeshit_module
            spec.loader.exec_module(pymeshit_module)

        meshit_gui_cls = getattr(pymeshit_module, PYMESHIT_CLASS_NAME)
        return pymeshit_module, meshit_gui_cls

    def open_pymeshit_gui(self):
        """Launch the MeshIt workflow GUI as a docked panel."""
        bridge = PZeroPymeshitBridge(self)

        # Check if a PyMeshIt dock already exists and is still valid.
        existing_dock = getattr(self, "_pymeshit_dock", None)
        if existing_dock is not None:
            try:
                existing_dock.objectName()  # Raises if C++ object was deleted
                existing_dock.show()
                existing_dock.raise_()
                existing_dock.setFloating(False)
                widget = existing_dock.widget()
                if widget:
                    attach = getattr(widget, "attach_pzero_bridge", None)
                    if callable(attach):
                        attach(bridge)
                self.print_terminal("PyMeshIt dock reopened")
                return
            except RuntimeError:
                self._pymeshit_dock = None
                self._pymeshit_widget = None

        try:
            pymeshit_module, meshit_gui_cls = self._load_pymeshit_gui_class()
            module_path = Path(getattr(pymeshit_module, "__file__", "")).resolve()
            self.print_terminal(f"PyMeshIt module loaded from: {module_path}")
        except FileNotFoundError as exc:
            message = str(exc)
            self.print_terminal(message)
            QMessageBox.warning(self, "PyMeshIt not found", message)
            return
        except (ImportError, AttributeError) as exc:
            error_msg = f"Error importing PyMeshIt GUI: {exc}"
            self.print_terminal(error_msg)
            QMessageBox.critical(self, "PyMeshIt import error", error_msg)
            return

        try:
            # Hide legacy dialog from previous integration path, if present.
            legacy_dialog = getattr(self, "_pymeshit_dialog", None)
            if legacy_dialog is not None:
                try:
                    legacy_dialog.hide()
                except RuntimeError:
                    pass
                self._pymeshit_dialog = None

            # 1. Create dock host attached to the main ProjectWindow.
            dock = _PyMeshItDockWidget("PyMeshIt Workflow", self)
            dock.setObjectName("PyMeshItDock")
            dock.setAllowedAreas(Qt.LeftDockWidgetArea | Qt.RightDockWidgetArea)
            dock.setFeatures(
                QDockWidget.DockWidgetMovable
                | QDockWidget.DockWidgetFloatable
                | QDockWidget.DockWidgetClosable
            )
            dock.setMinimumWidth(max(420, int(self.width() * 0.28)))

            # 2. Instantiate MeshIt GUI as a child widget inside the dock.
            creation_attempts = [
                {"pzero_bridge": bridge, "parent": dock, "auto_show": False},
                {"pzero_bridge": bridge, "parent": dock},
                {"parent": dock, "auto_show": False},
                {"parent": dock},
            ]
            last_exc = None
            self._pymeshit_widget = None
            for kwargs in creation_attempts:
                try:
                    self._pymeshit_widget = meshit_gui_cls(**kwargs)
                    break
                except TypeError as exc:
                    last_exc = exc

            if self._pymeshit_widget is None:
                raise (
                    last_exc
                    if last_exc is not None
                    else RuntimeError("Unable to instantiate PyMeshIt GUI")
                )

            if self._pymeshit_widget.parent() is None:
                self._pymeshit_widget.setParent(dock)

            # Attach bridge if not done via constructor.
            attach = getattr(self._pymeshit_widget, "attach_pzero_bridge", None)
            if callable(attach):
                attach(bridge)

            # 3. Place widget in dock and show in the right dock area.
            dock.setWidget(self._pymeshit_widget)
            self.addDockWidget(Qt.RightDockWidgetArea, dock)
            dock.setFloating(False)
            dock.show()
            dock.raise_()

            # Keep references for reopen/reuse.
            self._pymeshit_dock = dock
            self._pymeshit_dialog = None

            self.print_terminal("PyMeshIt GUI opened as docked panel")

        except Exception as exc:
            error_msg = f"Error opening PyMeshIt GUI: {exc}"
            self.print_terminal(error_msg)
            QMessageBox.critical(self, "PyMeshIt error", error_msg)
            self._pymeshit_widget = None
            self._pymeshit_dock = None

    @uses_selection(valid={"dom_coll": ["PCDom"]})
    def decimate_pc_dialog(self):
        if self.selected_uids:
            fac = (
                input_one_value_dialog(
                    parent=self,
                    title="Decimation factor",
                    label="Set the decimation factor (% of the original)",
                    default_value=100.0,
                )
                / 100
            )
            for uid in self.selected_uids:
                if self.shown_table == "tabDOMs":
                    collection = self.dom_coll
                    entity = collection.get_uid_vtk_obj(uid)

                    vtk_object = decimate_pc(entity, fac)
                    vtk_out_dict = deepcopy(
                        collection.df.loc[collection.df["uid"] == uid]
                        .drop(["uid", "vtk_obj"], axis=1)
                        .to_dict("records")[0]
                    )
                    name = vtk_out_dict["name"]
                    vtk_out_dict["uid"] = None
                    vtk_out_dict["name"] = f"{name}_subsamp_{fac}"
                    vtk_out_dict["vtk_obj"] = vtk_object
                    collection.add_entity_from_dict(entity_dict=vtk_out_dict)
                else:
                    self.print_terminal("Only Point clouds are supported")
                    return
        else:
            self.print_terminal("No entity selected")

    @uses_selection(topologies=["TriSurf"], cross_collection=True)
    def smooth_dialog(self):
        # The order of the fields is the order of the parameters of surface_smoothing.
        input_dict = {
            "number_of_iterations": ["Number of iterations:", 20],
            "relaxation_factor": ["Relaxation factor (0-1):", 0.5],
            "convergence_value": ["Convergence (0 = run all iterations):", 0.0],
            "boundary_smoothing": ["Boundary smoothing", True],
            "edge_smoothing": ["Edge smoothing", False],
        }
        surf_dict_updt = multiple_input_dialog(
            title="Surface smoothing", input_dict=input_dict, return_widget=True
        )

        sel_uids = tool_uids(self)
        if len(sel_uids) > 1:
            self.print_terminal(
                "Multiple surfaces selected, only one will be previewed"
            )
        elif len(sel_uids) == 0:
            self.print_terminal("No selected objects")
            return

        for uid in sel_uids:
            source_coll = entity_collection(self, uid)
            mesh = source_coll.get_uid_vtk_obj(uid)

        PreviewWidget(
            parent=self,
            titles=["Original mesh", "Smoothed mesh"],
            mesh=mesh,
            opt_widget=surf_dict_updt,
            function=surface_smoothing,
        )

    @uses_selection(topologies=["TriSurf"], cross_collection=True)
    def subd_res_dialog(self):
        input_dict = {
            "type": ["Subdivision type:", ["linear", "butterfly", "loop"]],
            "n_subd": ["Number of iterations", 2],
        }
        subd_input = multiple_input_dialog(
            "Subdivision dialog", input_dict, return_widget=True
        )

        sel_uids = tool_uids(self)
        if len(sel_uids) > 1:
            self.print_terminal(
                "Multiple surfaces selected, only one will be previewed"
            )
        elif len(sel_uids) == 0:
            self.print_terminal("No selected objects")
            return

        for uid in sel_uids:
            source_coll = entity_collection(self, uid)
            mesh = source_coll.get_uid_vtk_obj(uid)

        PreviewWidget(
            parent=self,
            titles=["Original mesh", "Subdivided mesh"],
            mesh=mesh,
            opt_widget=subd_input,
            function=subdivision_resampling,
        )
        # subdivision_resampling(self,type=subd_input['type'],n_subd=subd_input['n_subd'])

    @uses_selection(topologies=["TriSurf"], cross_collection=True)
    def retopologize_surface(self):
        input_dict = {
            "dec_int": ["Decimation intensity: ", 0],
            "n_iter": ["Number of iterations: ", 40],
            "rel_fac": ["Relaxation factor: ", 0.1],
        }
        retop_par_widg = multiple_input_dialog(
            title="Retopologize surface", input_dict=input_dict, return_widget=True
        )

        sel_uids = tool_uids(self)
        if len(sel_uids) > 1:
            self.print_terminal(
                "Multiple surfaces selected, only one will be previewed"
            )
        elif len(sel_uids) == 0:
            self.print_terminal("No selected objects")
            return

        for uid in sel_uids:
            source_coll = entity_collection(self, uid)
            mesh = source_coll.get_uid_vtk_obj(uid)

        PreviewWidget(
            parent=self,
            titles=["Original mesh", "Retopologized mesh"],
            opt_widget=retop_par_widg,
            function=retopo,
        )

    @uses_selection(topologies=["TriSurf"], max_selected=1)
    @freeze_gui_onoff
    def retriangulate_surface_dialog(self):
        """Retriangulate the selected TriSurf (of any collection) using the PyMeshIt workflow."""
        # Input entities and outputs are in the active collection (see @uses_selection).
        source_coll = active_collection(self)
        if not self.selected_uids:
            self.print_terminal("No selected objects")
            return

        uid = self.selected_uids[-1]
        if len(self.selected_uids) > 1:
            self.print_terminal(
                "Multiple surfaces selected, retriangulating the last selected one only."
            )

        if source_coll.get_uid_topology(uid) != "TriSurf":
            self.print_terminal("Selected object is not a TriSurf.")
            return

        replace_on_off = options_dialog(
            title="Retriangulate surface",
            message="Replace Original Entity?",
            yes_role="Yes",
            no_role="No",
            reject_role="Cancel",
        )
        if replace_on_off not in (0, 1):
            return

        source_surface = source_coll.get_uid_vtk_obj(uid)
        points = np.asarray(source_surface.points, dtype=float)
        if points.ndim != 2 or points.shape[0] < 3:
            self.print_terminal(
                "Selected TriSurf has too few points for retriangulation."
            )
            return

        try:
            pymeshit_module, meshit_gui_cls = self._load_pymeshit_gui_class()
        except FileNotFoundError as exc:
            message = str(exc)
            self.print_terminal(message)
            QMessageBox.warning(self, "PyMeshIt not found", message)
            return
        except (ImportError, AttributeError) as exc:
            error_msg = f"Error importing PyMeshIt GUI: {exc}"
            self.print_terminal(error_msg)
            QMessageBox.critical(self, "PyMeshIt import error", error_msg)
            return

        temp_gui = None
        try:
            temp_gui = meshit_gui_cls(parent=self, auto_show=False)
            temp_gui.hide()
            temp_gui.datasets = [
                {
                    "name": source_coll.get_uid_name(uid),
                    "type": "SURFACE",
                    "points": np.asarray(points, dtype=float).copy(),
                    "visible": True,
                    "color": (0.7, 0.7, 0.7),
                }
            ]

            try:
                default_refine = float(temp_gui._calculate_default_size_for_surface(0))
                if default_refine <= 0.0:
                    default_refine = 1.0
            except Exception:
                default_refine = 1.0

            input_dict = {
                "hull_method": [
                    "Hull:",
                    ["Alpha", "Delaunay", "3D angular map"],
                    "Delaunay",
                ],
                "alpha_value": ["Alpha value:", 1.0],
                "refine_length": ["Segmentation:", float(default_refine)],
                "tri_method": [
                    "Triangulation:",
                    ["Standard CDT", "Isomap unfolding"],
                    "Standard CDT",
                ],
                "use_edges": ["Use edges", False],
            }
            retri_input = multiple_input_dialog(
                title="Retriangulate surface", input_dict=input_dict
            )
            if not retri_input:
                return

            hull_method_map = {
                "Alpha": "alpha_shape_2d",
                "Delaunay": "delaunay",
                "3D angular map": "angular_gap",
            }
            tri_method_map = {
                "Standard CDT": "standard",
                "Isomap unfolding": "isomap",
            }

            refine_length = float(retri_input["refine_length"])
            alpha_value = float(retri_input["alpha_value"])
            use_edges = bool(retri_input.get("use_edges", False))
            if refine_length <= 0.0:
                raise ValueError("Segmentation RefineByLength must be > 0.")
            if alpha_value <= 0.0:
                raise ValueError("Alpha value must be > 0.")

            temp_gui.hull_method_by_surface = {
                0: hull_method_map[retri_input["hull_method"]]
            }
            temp_gui.seg_length_by_surface[0] = refine_length
            temp_gui.tri_method_by_surface = {
                0: tri_method_map[retri_input["tri_method"]]
            }
            temp_gui.hull_alpha_spin.setValue(alpha_value)
            if hasattr(temp_gui, "tri_use_edges_checkbox"):
                temp_gui.tri_use_edges_checkbox.setChecked(use_edges)

            idw_index = temp_gui.interp_combo.findText("IDW (p=4)")
            if idw_index >= 0:
                temp_gui.interp_combo.setCurrentIndex(idw_index)

            if not temp_gui._compute_hull_for_dataset(0):
                raise RuntimeError("Hull computation failed.")
            if not temp_gui._compute_segments_for_dataset(0):
                raise RuntimeError("Segmentation failed.")
            if not temp_gui._run_triangulation_for_dataset(0):
                raise RuntimeError("Triangulation failed.")

            tri_result = temp_gui.datasets[0].get("triangulation_result") or {}
            vertices = np.asarray(tri_result.get("vertices"), dtype=float)
            triangles = np.asarray(tri_result.get("triangles"), dtype=int)
            if (
                vertices.ndim != 2
                or vertices.shape[0] < 3
                or triangles.ndim != 2
                or triangles.shape[0] < 1
            ):
                raise RuntimeError("PyMeshIt did not return a valid triangulation.")

            build_trisurf = getattr(pymeshit_module, "_build_trisurf_from_arrays", None)
            if callable(build_trisurf):
                retriangulated_surface = build_trisurf(vertices, triangles)
            else:
                retriangulated_surface = TriSurf()
                vtk_points = vtkPoints()
                for pt in vertices:
                    vtk_points.InsertNextPoint(float(pt[0]), float(pt[1]), float(pt[2]))
                retriangulated_surface.SetPoints(vtk_points)
                vtk_triangles = vtkCellArray()
                for tri in triangles:
                    triangle = vtkTriangle()
                    triangle.GetPointIds().SetId(0, int(tri[0]))
                    triangle.GetPointIds().SetId(1, int(tri[1]))
                    triangle.GetPointIds().SetId(2, int(tri[2]))
                    vtk_triangles.InsertNextCell(triangle)
                retriangulated_surface.SetPolys(vtk_triangles)

            try:
                retriangulated_surface.vtk_set_normals()
            except Exception:
                pass

            if replace_on_off == 0:
                source_coll.replace_vtk(uid, retriangulated_surface)
                self.print_terminal(
                    f"Retriangulated '{source_coll.get_uid_name(uid)}' "
                    f"({len(vertices)} vertices, {len(triangles)} triangles)"
                )
            else:
                out_dict = derived_entity_dict(
                    source_coll, uid, "_retriangulated", topology="TriSurf"
                )
                out_dict["uid"] = ""
                out_dict["parent_uid"] = source_coll.get_uid_x_section(uid)
                out_dict["properties_names"] = list(
                    retriangulated_surface.point_data_keys
                )
                out_dict["properties_components"] = [
                    retriangulated_surface.get_point_data_shape(key)[1]
                    for key in out_dict["properties_names"]
                ]
                out_dict["vtk_obj"] = retriangulated_surface
                new_uid = source_coll.add_entity_from_dict(entity_dict=out_dict)
                self.print_terminal(
                    f"Retriangulated '{source_coll.get_uid_name(uid)}' into "
                    f"'{source_coll.get_uid_name(new_uid)}' "
                    f"({len(vertices)} vertices, {len(triangles)} triangles)"
                )
        except ValueError as exc:
            QMessageBox.warning(self, "Invalid input", str(exc))
        except Exception as exc:
            error_msg = f"Retriangulation failed: {exc}"
            self.print_terminal(error_msg)
            QMessageBox.critical(self, "Retriangulate surface", error_msg)
        finally:
            if temp_gui is not None:
                try:
                    temp_gui.close()
                except Exception:
                    pass
                temp_gui.deleteLater()

    @uses_selection(topologies=["PolyLine", "TriSurf", "PCDom"], cross_collection=True)
    def connected_parts(self):
        """Label connected mesh parts or point-cloud clusters without splitting (any collection)."""
        self.tabWidgetBottomLeft.setCurrentWidget(self.tabTerminal)
        uids = tool_uids(self)
        if not uids:
            self.print_terminal("No entities selected.")
            return
        # Changed uids per collection, to emit the signals once per collection.
        changed_uids, changed_keys = {}, {}
        for uid in uids:
            collection = entity_collection(self, uid)
            obj = collection.get_uid_vtk_obj(uid)
            if isinstance(obj, (PolyLine, TriSurf)):
                property_name = "RegionId"
            elif isinstance(obj, PCDom):
                property_name = "ClusterId"
            else:
                self.print_terminal(
                    f"Skipped {collection.get_uid_name(uid)}: unsupported geometry."
                )
                continue
            try:
                count = obj.connected_calc()
            except Exception as exc:
                self.print_terminal(f"Connected Parts failed for {uid}: {exc}")
                continue

            names = collection.get_uid_properties_names(uid)
            components = collection.get_uid_properties_components(uid)
            # Register only after calculation, and repair duplicate labels from old runs.
            if names.count(property_name) != 1:
                changed_keys.setdefault(collection, []).append(uid)
            kept = [i for i, name in enumerate(names) if name != property_name]
            collection.set_uid_properties_names(
                uid, [names[i] for i in kept] + [property_name]
            )
            collection.set_uid_properties_components(
                uid, [components[i] for i in kept] + [1]
            )
            changed_uids.setdefault(collection, []).append(uid)
            self.print_terminal(
                f"{collection.get_uid_name(uid)}: found {count} connected parts. "
                f"Select {property_name} in the view tree to colour them."
                + (
                    " Point-cloud radius: 2 project units."
                    if isinstance(obj, PCDom)
                    else ""
                )
            )
        if changed_uids:
            self.prop_legend.update_widget(self)
            for collection, keys_uids in changed_keys.items():
                self.signals.data_keys_added.emit(keys_uids, collection)
            for collection, geom_uids in changed_uids.items():
                self.signals.geom_modified.emit(geom_uids, collection)

    @uses_selection(topologies=["PolyLine", "TriSurf", "PCDom"], cross_collection=True)
    def split_multipart(self):
        """Split multi-part entities into single-parts."""
        if tool_uids(self):
            split_any = False
            for uid in tool_uids(self):
                collection = entity_collection(self, uid)
                if isinstance(collection.get_uid_vtk_obj(uid), (PolyLine, TriSurf)):
                    vtk_out_list = collection.get_uid_vtk_obj(uid).split_parts()
                    if not vtk_out_list or len(vtk_out_list) <= 1:
                        self.print_terminal(
                            f"{collection.get_uid_name(uid)}: no split needed "
                            "(zero or one connected part)."
                        )
                        continue
                    if "RegionId" not in collection.get_uid_properties_names(uid):
                        collection.append_uid_property(
                            uid=uid, property_name="RegionId", property_components=1
                        )
                    for i, vtk_object in enumerate(vtk_out_list):
                        vtk_out_dict = deepcopy(
                            collection.df.loc[collection.df["uid"] == uid]
                            .drop(["uid", "vtk_obj"], axis=1)
                            .to_dict("records")[0]
                        )
                        name = vtk_out_dict["name"]
                        vtk_out_dict["uid"] = None
                        vtk_out_dict["name"] = f"{name}_{i}"
                        vtk_out_dict["vtk_obj"] = vtk_object
                        part_uid = collection.add_entity_from_dict(entity_dict=vtk_out_dict)
                        # Parts replace the removed multipart entity in the selection.
                        if part_uid:
                            self.set_selection(
                                uids=[part_uid],
                                mode="add",
                                collection=collection.collection_name,
                                source=self,
                            )
                    collection.remove_entity(uid)
                    split_any = True
                elif isinstance(collection.get_uid_vtk_obj(uid), PCDom):
                    obj = collection.get_uid_vtk_obj(uid)
                    if "ClusterId" not in obj.point_data_keys:
                        self.print_terminal(
                            f"{collection.get_uid_name(uid)}: run Connected Parts "
                            "before splitting a point cloud."
                        )
                        continue
                    # Check before split_parts(), which changes the active scalars.
                    if np.unique(obj.get_point_data("ClusterId")).size <= 1:
                        self.print_terminal(
                            f"{collection.get_uid_name(uid)}: no split needed "
                            "(zero or one connected part)."
                        )
                        continue
                    vtk_out_list = obj.split_parts()
                    if not vtk_out_list or len(vtk_out_list) <= 1:
                        continue
                    for i, vtk_object in enumerate(vtk_out_list):
                        vtk_out_dict = deepcopy(
                            collection.df.loc[collection.df["uid"] == uid]
                            .drop(["uid", "vtk_obj"], axis=1)
                            .to_dict("records")[0]
                        )
                        name = vtk_out_dict["name"]
                        vtk_out_dict["uid"] = None
                        vtk_out_dict["name"] = f"{name}_{i}"
                        vtk_out_dict["vtk_obj"] = vtk_object
                        part_uid = collection.add_entity_from_dict(entity_dict=vtk_out_dict)
                        # Parts replace the removed multipart entity in the selection.
                        if part_uid:
                            self.set_selection(
                                uids=[part_uid],
                                mode="add",
                                collection=collection.collection_name,
                                source=self,
                            )
                    collection.remove_entity(uid)
                    split_any = True

            if split_any:
                self.prop_legend.update_widget(self)

    # Methods used to save/open/create new projects.

    def create_empty(self):
        """Create empty containers for a new empty project."""
        # this is used to delete open windows when the current project is closed (and a new one is opened)
        self.signals.project_close.emit()

        # The selection belongs to the closed project: reset it silently, views have been closed.
        self._init_selection()

        self.custom_tables = {}
        self.custom_table_types = {}
        self.custom_table_options = {}

        # Create the geol_coll GeologicalCollection (a Qt QAbstractTableModel with a Pandas dataframe as attribute)
        # and connect the model to GeologyTableView (a Qt QTableView created with QTDesigner and provided by
        # Ui_ProjectWindow). Setting the model also updates the view.
        self.geol_coll = GeologicalCollection(parent=self)
        self.GeologyTableView.setModel(self.geol_coll.proxy_table_model)

        # Create the xsect_coll XSectionCollection (a Qt QAbstractTableModel with a Pandas dataframe as attribute)
        # and connect the model to XSectionsTableView (a Qt QTableView created with QTDesigner and provided by
        # Ui_ProjectWindow). Setting the model also updates the view.
        self.xsect_coll = XSectionCollection(parent=self)
        self.XSectionsTableView.setModel(self.xsect_coll.proxy_table_model)

        # Create the dom_coll DomCollection (a Qt QAbstractTableModel with a Pandas dataframe as attribute)
        # and connect the model to DOMsTableView (a Qt QTableView created with QTDesigner and provided by
        # Ui_ProjectWindow). Setting the model also updates the view.
        self.dom_coll = DomCollection(parent=self)
        self.DOMsTableView.setModel(self.dom_coll.proxy_table_model)

        # Create the image_coll ImageCollection (a Qt QAbstractTableModel with a Pandas dataframe as attribute)
        # and connect the model to ImagesTableView (a Qt QTableView created with QTDesigner and provided by
        # Ui_ProjectWindow). Setting the model also updates the view.
        self.image_coll = ImageCollection(parent=self)
        self.ImagesTableView.setModel(self.image_coll.proxy_table_model)

        # Create the mesh3d_coll Mesh3DCollection (a Qt QAbstractTableModel with a Pandas dataframe as attribute)
        # and connect the model to Meshes3DTableView (a Qt QTableView created with QTDesigner and provided by
        # Ui_ProjectWindow). Setting the model also updates the view.
        self.mesh3d_coll = Mesh3DCollection(parent=self)
        self.Meshes3DTableView.setModel(self.mesh3d_coll.proxy_table_model)

        # Create the boundary_coll BoundaryCollection (a Qt QAbstractTableModel with a Pandas dataframe as attribute)
        # and connect the model to BoundaryTableView (a Qt QTableView created with QTDesigner and provided by
        # Ui_ProjectWindow). Setting the model also updates the view.
        self.boundary_coll = BoundaryCollection(parent=self)
        self.BoundariesTableView.setModel(self.boundary_coll.proxy_table_model)

        #   Create the weel_coll WellCollection (a Qt QAbstractTableModel with a Pandas dataframe as attribute)
        # and connect the model to WellTableView (a Qt QTableView created with QTDesigner and provided by
        # Ui_ProjectWindow). Setting the model also updates the view.
        self.well_coll = WellCollection(parent=self)
        self.WellsTableView.setModel(self.well_coll.proxy_table_model)

        #   Create the fluid_coll FluidCollection (a Qt QAbstractTableModel with a Pandas dataframe as attribute)
        # and connect the model to FluidTableView (a Qt QTableView created with QTDesigner and provided by
        # Ui_ProjectWindow). Setting the model also updates the view.
        self.fluid_coll = FluidCollection(parent=self)
        self.FluidsTableView.setModel(self.fluid_coll.proxy_table_model)

        #   Create the backgrnd_coll BackgroundCollection (a Qt QAbstractTableModel with a Pandas dataframe as attribute)
        # and connect the model to FluidTableView (a Qt QTableView created with QTDesigner and provided by
        # Ui_ProjectWindow). Setting the model also updates the view.
        self.backgrnd_coll = BackgroundCollection(parent=self)
        self.BackgroundsTableView.setModel(self.backgrnd_coll.proxy_table_model)
        for table_view, collection_name in self.table_view_collection_dict.items():
            collection = getattr(self, collection_name)
            self.bind_role_click_editor(table_view=table_view, collection=collection)
            bind_metadata_value_editors(table_view, collection)
        self.bind_collection_table_context_menus()
        # setModel() above created new selection models: connect them to the selection store.
        self.connect_table_selection()

        # Create the geol_coll.legend_df legend table (a Pandas dataframe), create the corresponding QT
        # Legend self.legend (a Qt QTreeWidget that is internally connected to its data source),
        # and update the widget.
        self.geol_coll.legend_df = pd_DataFrame(
            columns=list(Legend.geol_legend_dict.keys())
        )
        self.fluid_coll.legend_df = pd_DataFrame(
            columns=list(Legend.fluids_legend_dict.keys())
        )
        self.backgrnd_coll.legend_df = pd_DataFrame(
            columns=list(Legend.backgrounds_legend_dict.keys())
        )

        self.others_legend_df = pd_DataFrame(deepcopy(Legend.others_legend_dict))
        self.legend = Legend()
        self.legend.update_widget(parent=self)

        # Create the prop_legend_df table (a Pandas dataframe), create the corresponding QT
        # PropertiesCMaps table widget self.prop_legend (a Qt QTableWidget that is internally connected to its data source),
        # and update the widget.
        # ____________________________________________________________________________________ UPDATE THIS TO ALLOW SORTING BY PROPERTY NAME
        self.prop_legend_df = ensure_property_legend_schema(
            pd_DataFrame(PropertiesCMaps.prop_cmap_dict)
        )
        self.prop_legend = PropertiesCMaps()
        self.prop_legend.update_widget(parent=self)

    def bind_role_click_editor(self, table_view=None, collection=None):
        """Bind click-to-dropdown behavior for role cells using collection.valid_roles."""
        if table_view is None or collection is None:
            return
        if "role" not in collection.df.columns or not collection.valid_roles:
            return
        role_col = collection.df.columns.get_loc("role")

        old_handler = getattr(table_view, "_role_click_handler", None)
        if old_handler:
            try:
                table_view.clicked.disconnect(old_handler)
            except:
                pass

        handler = lambda idx, tv=table_view, coll=collection, rc=role_col: self.on_role_cell_clicked(
            table_view=tv, collection=coll, role_col=rc, index=idx
        )
        table_view._role_click_handler = handler
        table_view.clicked.connect(handler)

    def on_role_cell_clicked(
        self, table_view=None, collection=None, role_col=None, index=None
    ):
        """Open an in-table combo editor for role values when clicking the role column."""
        if table_view is None or collection is None or index is None:
            return
        if not index.isValid():
            return
        if index.column() != role_col:
            self.clear_role_cell_editor(table_view=table_view)
            return

        valid_roles = [str(role) for role in collection.valid_roles]
        if not valid_roles:
            return

        self.clear_role_cell_editor(table_view=table_view)
        current_role = index.data(Qt.DisplayRole)
        current_role = "" if current_role is None else str(current_role)
        current_idx = (
            valid_roles.index(current_role) if current_role in valid_roles else 0
        )

        combo = QComboBox(table_view)
        combo.setEditable(False)
        combo.addItems(valid_roles)
        combo.setCurrentIndex(current_idx)

        table_view.setIndexWidget(index, combo)
        table_view._active_role_editor = (index, combo)

        combo.activated.connect(
            lambda _=None, tv=table_view, idx=index, cb=combo: self.commit_role_cell_editor(
                table_view=tv, index=idx, combo=cb
            )
        )
        QTimer.singleShot(0, combo.showPopup)

    def commit_role_cell_editor(self, table_view=None, index=None, combo=None):
        if table_view is None or index is None or combo is None:
            return
        if index.isValid():
            selected_role = str(combo.currentText())
            if selected_role:
                table_view.model().setData(index, selected_role, Qt.EditRole)
        self.clear_role_cell_editor(table_view=table_view)

    def clear_role_cell_editor(self, table_view=None):
        if table_view is None:
            return
        active_editor = getattr(table_view, "_active_role_editor", None)
        if not active_editor:
            return
        editor_index, editor_combo = active_editor
        try:
            table_view.setIndexWidget(editor_index, None)
        except:
            pass
        if editor_combo:
            editor_combo.deleteLater()
        table_view._active_role_editor = None

    def save_project(self):
        # ________________________________________WRITERS TO BE MOVED TO COLLECTIONS
        """Save project to file and folder"""
        # Select and open output file and folder. Saving always performs a complete backup since the output folder
        # is named with the present date and time "rev_<now>".
        self.out_file_name = save_file_dialog(
            parent=self, caption="Save project.", filter="PZero (*.p0)"
        )
        if not self.out_file_name:
            return
        # Create the folder if it does not exist already.
        if not os_path.isdir(self.out_file_name[:-3] + "_p0"):
            os_mkdir(self.out_file_name[:-3] + "_p0")
        revision_time = datetime.now()
        while True:
            now = revision_time.strftime("%Y-%m-%d-%H-%M-%S")
            out_dir_name = self.out_file_name[:-3] + "_p0/rev_" + now
            try:
                os_mkdir(out_dir_name)
                break
            except FileExistsError:
                revision_time += timedelta(seconds=1)
        self.print_terminal(
            f"Saving project as VTK files and csv tables with metada and legend.\nIn file/folder: {self.out_file_name}/{out_dir_name}\n"
        )
        was_enabled = self.isEnabled()
        self.setEnabled(False)
        try:
            self._save_project_revision(out_dir_name)
            publish_project_revision(self.out_file_name, f"rev_{now}")
        except Exception as error:
            self.print_terminal(
                f"Project save failed: {error}. The previous completed revision is unchanged."
            )
            QMessageBox.warning(self, "Project not saved", str(error))
            return
        finally:
            self.setEnabled(was_enabled)
        self.print_terminal("Project saved successfully.")
        return True

    def _save_project_revision(self, out_dir_name):
        """Write all payloads before publishing the project's revision pointer."""
        # --------------------- SAVE LEGENDS ---------------------

        # Save geological legend table to JSON file. Keep old CSV table format here in comments, in case it might be useful in the future.
        self.geol_coll.legend_df.to_json(
            out_dir_name + "/geol_legend_table.json", orient="index"
        )
        # self.geol_coll.legend_df.to_csv(out_dir_name + '/geol_legend_table.csv', encoding='utf-8', index=False)
        # Save others legend table to JSON file.
        self.others_legend_df.to_json(
            out_dir_name + "/others_legend_table.json", orient="index"
        )
        # self.others_legend_df.to_csv(out_dir_name + '/others_legend_table.csv', encoding='utf-8', index=False)
        # Save properties legend table to JSON file.
        self.prop_legend_df.to_json(
            out_dir_name + "/prop_legend_df.json", orient="index"
        )
        # self.prop_legend_df.to_csv(out_dir_name + '/prop_legend_df.csv', encoding='utf-8', index=False)

        self.fluid_coll.legend_df.to_json(
            out_dir_name + "/fluids_legend_table.json", orient="index"
        )

        self.backgrnd_coll.legend_df.to_json(
            out_dir_name + "/backgrounds_legend_table.json", orient="index"
        )

        self.save_custom_tables(out_dir_name=out_dir_name)

        # --------------------- SAVE tables ---------------------

        # Save x-section table to JSON file.
        out_cols = list(self.xsect_coll.df.columns)
        out_cols.remove("vtk_plane")
        out_cols.remove("vtk_frame")
        self.xsect_coll.df[out_cols].to_json(
            out_dir_name + "/xsection_table.json", orient="index"
        )
        # self.xsect_coll.df[out_cols].to_csv(out_dir_name + '/xsection_table.csv', encoding='utf-8', index=False)

        # Save geological collection table to JSON file and entities as VTK.
        out_cols = list(self.geol_coll.df.columns)
        out_cols.remove("vtk_obj")
        self.geol_coll.df[out_cols].to_json(
            out_dir_name + "/geological_table.json", orient="index"
        )
        # self.geol_coll.df[out_cols].to_csv(out_dir_name + '/geological_table.csv', encoding='utf-8', index=False)
        prgs_bar = progress_dialog(
            max_value=self.geol_coll.df.shape[0],
            title_txt="Save geology",
            label_txt="Saving geological objects...",
            cancel_txt=None,
            parent=self,
        )
        for uid in self.geol_coll.df["uid"].to_list():
            pd_writer = vtkXMLPolyDataWriter()
            pd_writer.SetFileName(out_dir_name + "/" + uid + ".vtp")
            pd_writer.SetInputData(self.geol_coll.get_uid_vtk_obj(uid))
            write_checked(pd_writer)
            prgs_bar.add_one()

        prgs_bar.close()

        # Save DOM collection table to JSON file and entities as VTK.
        out_cols = list(self.dom_coll.df.columns)
        out_cols.remove("vtk_obj")
        self.dom_coll.df[out_cols].to_json(
            out_dir_name + "/dom_table.json", orient="index"
        )
        # self.dom_coll.df[out_cols].to_csv(out_dir_name + '/dom_table.csv', encoding='utf-8', index=False)
        prgs_bar = progress_dialog(
            max_value=self.dom_coll.df.shape[0],
            title_txt="Save DOM",
            label_txt="Saving DOM objects...",
            cancel_txt=None,
            parent=self,
        )
        for uid in self.dom_coll.df["uid"].to_list():
            if (
                self.dom_coll.df.loc[self.dom_coll.df["uid"] == uid, "topology"].values[
                    0
                ]
                == "DEM"
            ):
                sg_writer = vtkXMLStructuredGridWriter()
                sg_writer.SetFileName(out_dir_name + "/" + uid + ".vts")
                sg_writer.SetInputData(self.dom_coll.get_uid_vtk_obj(uid))
                write_checked(sg_writer)
                prgs_bar.add_one()
            elif (
                self.dom_coll.df.loc[self.dom_coll.df["uid"] == uid, "topology"].values[
                    0
                ]
                == "DomXs"
            ):
                pl_writer = vtkXMLPolyDataWriter()
                pl_writer.SetFileName(out_dir_name + "/" + uid + ".vtp")
                pl_writer.SetInputData(self.dom_coll.get_uid_vtk_obj(uid))
                write_checked(pl_writer)
                prgs_bar.add_one()
            elif (
                self.dom_coll.df.loc[self.dom_coll.df["uid"] == uid, "topology"].values[
                    0
                ]
                == "PCDom"
            ):  # _____________ PROBABLY THE SAME WILL WORK FOR TSDOMs
                # Save PCDOm collection entities as VTK.
                pd_writer = vtkXMLPolyDataWriter()
                pd_writer.SetFileName(out_dir_name + "/" + uid + ".vtp")
                pd_writer.SetInputData(self.dom_coll.get_uid_vtk_obj(uid))
                write_checked(pd_writer)
                prgs_bar.add_one()

        prgs_bar.close()

        # Save image collection table to JSON file and entities as VTK.
        out_cols = list(self.image_coll.df.columns)
        out_cols.remove("vtk_obj")
        self.image_coll.df[out_cols].to_json(
            out_dir_name + "/image_table.json", orient="index"
        )
        # self.image_coll.df[out_cols].to_csv(out_dir_name + '/image_table.csv', encoding='utf-8', index=False)
        prgs_bar = progress_dialog(
            max_value=self.image_coll.df.shape[0],
            title_txt="Save image",
            label_txt="Saving image objects...",
            cancel_txt=None,
            parent=self,
        )
        for uid in self.image_coll.df["uid"].to_list():
            if self.image_coll.df.loc[
                self.image_coll.df["uid"] == uid, "topology"
            ].values[0] in ["MapImage", "XsImage", "TSDomImage"]:
                im_writer = vtkXMLImageDataWriter()
                im_writer.SetFileName(out_dir_name + "/" + uid + ".vti")
                im_writer.SetInputData(self.image_coll.get_uid_vtk_obj(uid))
                write_checked(im_writer)
                prgs_bar.add_one()
            elif self.image_coll.df.loc[
                self.image_coll.df["uid"] == uid, "topology"
            ].values[0] in ["Voxet", "XsVoxet"]:
                im_writer = vtkXMLImageDataWriter()
                im_writer.SetFileName(out_dir_name + "/" + uid + ".vti")
                im_writer.SetInputData(self.image_coll.get_uid_vtk_obj(uid))
                write_checked(im_writer)
                prgs_bar.add_one()
            elif self.image_coll.df.loc[
                self.image_coll.df["uid"] == uid, "topology"
            ].values[0] in ["Seismics"]:
                source_file = None
                if "seismic_source_file" in self.image_coll.df.columns:
                    try:
                        source_file = self.image_coll.df.loc[
                            self.image_coll.df["uid"] == uid, "seismic_source_file"
                        ].values[0]
                    except Exception:
                        source_file = None

                source_file = (
                    source_file
                    if isinstance(source_file, str) and source_file.strip()
                    else None
                )
                # Persist the actual grid and its domain metadata. Re-reading the
                # source alone loses import settings and later coordinate edits.
                seismic_object = self.image_coll.get_uid_vtk_obj(uid)
                from time import perf_counter

                started = perf_counter()
                self.print_terminal(
                    f"Saving seismic {uid} ({seismic_object.GetNumberOfPoints():,} points)..."
                )
                seismic_progress = progress_dialog(
                    max_value=100,
                    title_txt="Save seismic",
                    label_txt="Writing seismic snapshot...",
                    cancel_txt=None,
                    parent=self,
                    window_modality=Qt.NonModal,
                )
                # Progress dialogs process paint events; exclude input while a
                # snapshot is being written so the geometry cannot be edited.
                from PySide6.QtCore import QCoreApplication, QEventLoop

                last_percent = [-1]

                def report_progress(fraction):
                    percent = min(99, int(fraction * 100))
                    if percent != last_percent[0]:
                        last_percent[0] = percent
                        seismic_progress.setValue(percent)
                        seismic_progress.setLabelText(
                            f"Writing seismic snapshot: {percent}%"
                        )
                        seismic_progress.repaint()
                        QCoreApplication.processEvents(
                            QEventLoop.ExcludeUserInputEvents
                        )

                try:
                    write_seismic_snapshot(
                        seismic_object,
                        out_dir_name + "/" + uid + ".vts",
                        report_progress,
                    )
                finally:
                    seismic_progress.close()
                self.print_terminal(
                    f"Seismic snapshot saved in {perf_counter() - started:.1f} seconds."
                )

                seismic_metadata = {
                    "uid": uid,
                    "source_file": source_file,
                    "storage": "embedded_vts",
                    "seismic_metadata": get_seismic_metadata(seismic_object),
                }
                with open(
                    out_dir_name + "/" + uid + "_seismic_metadata.json", "w"
                ) as f:
                    json_dump(seismic_metadata, f, indent=2)
                prgs_bar.add_one()

        prgs_bar.close()

        # Save mesh3d collection table to JSON file and entities as VTK.
        out_cols = list(self.mesh3d_coll.df.columns)
        out_cols.remove("vtk_obj")
        self.mesh3d_coll.df[out_cols].to_json(
            out_dir_name + "/mesh3d_table.json", orient="index"
        )
        # self.mesh3d_coll.df[out_cols].to_csv(out_dir_name + '/mesh3d_table.csv', encoding='utf-8', index=False)
        prgs_bar = progress_dialog(
            max_value=self.mesh3d_coll.df.shape[0],
            title_txt="Save 3D mesh",
            label_txt="Saving 3D mesh objects...",
            cancel_txt=None,
            parent=self,
        )
        for uid in self.mesh3d_coll.df["uid"].to_list():
            topology = self.mesh3d_coll.df.loc[
                self.mesh3d_coll.df["uid"] == uid, "topology"
            ].values[0]
            if topology in ["Voxet", "XsVoxet"]:
                im_writer = vtkXMLImageDataWriter()
                im_writer.SetFileName(out_dir_name + "/" + uid + ".vti")
                im_writer.SetInputData(self.mesh3d_coll.get_uid_vtk_obj(uid))
                write_checked(im_writer)
            elif topology in ["TetraSolid"]:
                out_mesh_file = out_dir_name + "/" + uid + ".vtu"
                vtk_mesh = vtkUnstructuredGrid()
                vtk_mesh.DeepCopy(self.mesh3d_coll.get_uid_vtk_obj(uid))
                ug_writer = vtkXMLUnstructuredGridWriter()
                ug_writer.SetFileName(out_mesh_file)
                ug_writer.SetInputData(vtk_mesh)
                write_checked(ug_writer)
            prgs_bar.add_one()

        prgs_bar.close()

        # Save boundaries collection table to CSV and JSON files.
        out_cols = list(self.boundary_coll.df.columns)
        out_cols.remove("vtk_obj")
        self.boundary_coll.df[out_cols].to_json(
            out_dir_name + "/boundary_table.json", orient="index"
        )
        # self.boundary_coll.df[out_cols].to_csv(out_dir_name + '/boundary_table.csv', encoding='utf-8', index=False)
        prgs_bar = progress_dialog(
            max_value=self.boundary_coll.df.shape[0],
            title_txt="Save boundary",
            label_txt="Saving boundary objects...",
            cancel_txt=None,
            parent=self,
        )
        for uid in self.boundary_coll.df["uid"].to_list():
            pd_writer = vtkXMLPolyDataWriter()
            pd_writer.SetFileName(out_dir_name + "/" + uid + ".vtp")
            pd_writer.SetInputData(self.boundary_coll.get_uid_vtk_obj(uid))
            write_checked(pd_writer)
            prgs_bar.add_one()

        prgs_bar.close()

        # Save wells collection table to CSV and JSON files.

        out_cols = list(self.well_coll.df.columns)
        out_cols.remove("vtk_obj")
        self.well_coll.df[out_cols].to_json(
            out_dir_name + "/well_table.json", orient="index"
        )
        # self.boundary_coll.df[out_cols].to_csv(out_dir_name + '/boundary_table.csv', encoding='utf-8', index=False)
        prgs_bar = progress_dialog(
            max_value=self.well_coll.df.shape[0],
            title_txt="Save wells",
            label_txt="Saving well objects...",
            cancel_txt=None,
            parent=self,
        )
        for uid in self.well_coll.df["uid"].to_list():
            pd_writer = vtkXMLPolyDataWriter()
            pd_writer.SetFileName(out_dir_name + "/" + uid + ".vtp")
            pd_writer.SetInputData(self.well_coll.get_uid_vtk_obj(uid))
            write_checked(pd_writer)
            prgs_bar.add_one()

        prgs_bar.close()

        # Save fluids collection table to CSV and JSON files.
        out_cols = list(self.fluid_coll.df.columns)
        out_cols.remove("vtk_obj")
        self.fluid_coll.df[out_cols].to_json(
            out_dir_name + "/fluids_table.json", orient="index"
        )
        # self.geol_coll.df[out_cols].to_csv(out_dir_name + '/geological_table.csv', encoding='utf-8', index=False)
        prgs_bar = progress_dialog(
            max_value=self.fluid_coll.df.shape[0],
            title_txt="Save fluids",
            label_txt="Saving fluid objects...",
            cancel_txt=None,
            parent=self,
        )
        for uid in self.fluid_coll.df["uid"].to_list():
            pd_writer = vtkXMLPolyDataWriter()
            pd_writer.SetFileName(out_dir_name + "/" + uid + ".vtp")
            pd_writer.SetInputData(self.fluid_coll.get_uid_vtk_obj(uid))
            write_checked(pd_writer)
            prgs_bar.add_one()

        prgs_bar.close()

        # Save Backgrounds collection table to CSV and JSON files.
        out_cols = list(self.backgrnd_coll.df.columns)
        out_cols.remove("vtk_obj")
        self.backgrnd_coll.df[out_cols].to_json(
            out_dir_name + "/backgrounds_table.json", orient="index"
        )
        # self.geol_coll.df[out_cols].to_csv(out_dir_name + '/geological_table.csv', encoding='utf-8', index=False)
        prgs_bar = progress_dialog(
            max_value=self.backgrnd_coll.df.shape[0],
            title_txt="Save Backgrounds",
            label_txt="Saving Backgrounds objects...",
            cancel_txt=None,
            parent=self,
        )
        for uid in self.backgrnd_coll.df["uid"].to_list():
            pd_writer = vtkXMLPolyDataWriter()
            pd_writer.SetFileName(out_dir_name + "/" + uid + ".vtp")
            pd_writer.SetInputData(self.backgrnd_coll.get_uid_vtk_obj(uid))
            write_checked(pd_writer)
            prgs_bar.add_one()

        prgs_bar.close()

    def save_custom_tables(self, out_dir_name: str = None):
        """Persist user-defined tables alongside the project revision."""
        if not out_dir_name:
            return

        tables_payload = {"tables": []}
        for table_name, dataframe in self.custom_tables.items():
            table_type = self.custom_table_types.get(table_name, "manual")
            table_options = dict(self.custom_table_options.get(table_name, {}) or {})
            if table_type == stm_table_type and isinstance(
                table_options.get("stm_tables"), dict
            ):
                stm_tables = table_options.pop("stm_tables")
                locked_conformable_links = stm_links(
                    table_options.get("stm_locked_conformable_links", [])
                )
                boundary_scenarios = table_options.pop("stm_boundary_scenarios", {})
                table_options.pop("manual_units", None)
                table_options.pop("conformable_connections", None)
                table_options.pop("unconformable_connections", None)
                table_options.pop("locked_conformable_connections", None)
                table_options.pop("stm_conformable_links", None)
                table_options.pop("stm_unconformable_links", None)
                table_options.pop("stm_locked_conformable_links", None)
                table_options.pop("unit_renames", None)
                table_options.pop("stm_color_codes", None)
                tables_payload["tables"].append(
                    {
                        "name": table_name,
                        "table_type": table_type,
                        "options": table_options,
                        "stm": build_stm_json(
                            name=table_name,
                            boundaries=stm_tables.get("boundaries", []),
                            units=stm_tables.get("units", []),
                            locked_conformable_links=locked_conformable_links,
                            boundary_columns=stm_boundary_cols,
                            unit_columns=stm_unit_cols,
                            boundary_scenarios=boundary_scenarios,
                        ),
                    }
                )
                continue
            exported_df = dataframe.copy()
            exported_df = exported_df.where(exported_df.notna(), "")
            exported_df = exported_df.astype(str)
            tables_payload["tables"].append(
                {
                    "name": table_name,
                    "table_type": table_type,
                    "options": table_options,
                    "dataframe": {
                        "columns": exported_df.columns.tolist(),
                        "data": exported_df.values.tolist(),
                    },
                }
            )

        with open(out_dir_name + "/custom_tables.json", "w", encoding="utf-8") as fout:
            json_dump(tables_payload, fout, indent=2)

    def load_custom_tables(self, in_dir_name: str = None):
        """Load user-defined project tables."""
        self.custom_tables = {}
        self.custom_table_types = {}
        self.custom_table_options = {}
        if not in_dir_name:
            return

        custom_tables_path = in_dir_name + "/custom_tables.json"
        if not os_path.isfile(custom_tables_path):
            return

        with open(custom_tables_path, "r", encoding="utf-8") as fin:
            tables_payload = json_load(fin)

        for table_payload in tables_payload.get("tables", []):
            table_name = str(table_payload.get("name", "")).strip()
            if not table_name:
                continue

            table_type = table_payload.get("table_type", "manual")
            stm_payload = table_payload.get("stm")
            if table_type == stm_table_type and is_stm_json(stm_payload):
                decoded = read_stm_json(stm_payload)
                boundaries = decoded["boundaries"]
                table_rows = [
                    {
                        stm_feature_col: boundary.get(stm_feature_col, ""),
                        stm_unit_role_col: "Discontinuity",
                        stm_level_col: boundary.get(stm_boundary_level_col, ""),
                        stm_domain_col(1): "",
                    }
                    for boundary in boundaries
                    if isinstance(boundary, dict)
                ]
                self.custom_tables[table_name] = pd_DataFrame(
                    table_rows,
                    columns=stm_base_cols,
                )
                table_options = dict(table_payload.get("options", {}) or {})
                table_options["stm_tables"] = {
                    "boundaries": boundaries,
                    "units": decoded["units"],
                }
                table_options["stm_locked_conformable_links"] = decoded.get(
                    "locked_conformable_links", []
                )
                table_options["stm_boundary_scenarios"] = decoded["boundary_scenarios"]
                self.custom_table_options[table_name] = table_options
            else:
                dataframe_payload = table_payload.get("dataframe", {})
                columns = [
                    str(column_name)
                    for column_name in dataframe_payload.get("columns", [])
                ]
                data = dataframe_payload.get("data", [])
                self.custom_tables[table_name] = pd_DataFrame(
                    data=data, columns=columns
                )
                self.custom_table_options[table_name] = table_payload.get("options", {})
            self.custom_table_types[table_name] = table_type

        if self.custom_tables:
            self.print_terminal(f"Loaded {len(self.custom_tables)} custom table(s).")
        self.sync_structural_topology_tables_from_legend()
        self.refresh_custom_colormaps()

    def new_project(self):
        """Creates a new empty project, after having cleared all variables."""
        # Ask confirmation if the project already contains entities in the geological collection.
        if self.geol_coll.get_number_of_entities > 0:
            confirm_new = QMessageBox.question(
                self,
                "New Project",
                "Clear all entities and variables of the present project?",
                QMessageBox.Yes | QMessageBox.No,
                QMessageBox.No,
            )
            if confirm_new == QMessageBox.No:
                return
        # Create empty containers.
        self.create_empty()
        # """Save a new empty project to file"""
        # self.save_project()

    def open_project(self):
        """Opens a project previously saved to disk."""
        in_file_name = open_file_dialog(
            parent=self, caption="Open PZero project", filter="PZero (*.p0)"
        )
        if not in_file_name:
            return

        try:
            with open(in_file_name, "rt") as project_file:
                lines = project_file.readlines()
            last_revision = lines[2].strip()
            test_epsg = lines[4].strip() if len(lines) > 4 else "no_epsg"
            revision_root = Path(in_file_name[:-3] + "_p0")
            revisions = sorted(
                (item.name for item in revision_root.iterdir()
                 if item.is_dir() and item.name.startswith("rev_")),
                reverse=True,
            )
            if (
                last_revision
                and Path(last_revision).name == last_revision
                and (revision_root / last_revision).is_dir()
                and last_revision not in revisions
            ):
                revisions.insert(0, last_revision)
        except (OSError, IndexError) as error:
            self.print_terminal(f"Could not open project revisions: {error}")
            return

        if not revisions:
            self.print_terminal("Could not open project: no saved revisions found.")
            return
        if last_revision in revisions:
            revisions.remove(last_revision)
            revisions.insert(0, last_revision)
        labels = [
            f"{revision} (last saved)" if revision == last_revision else revision
            for revision in revisions
        ]
        selected = input_combo_dialog(
            parent=self,
            title="Open project version",
            label="Choose a saved version:",
            choice_list=labels,
        )
        if selected is None:
            return
        rev_name = revisions[labels.index(selected)]
        in_dir_name = str(revision_root / rev_name)
        if not os_path.isdir(in_dir_name):
            self.print_terminal(f"Could not open project: revision folder is missing: {in_dir_name}")
            return

        # Only clear the current project after a project and revision have been chosen.
        current_entities_n = (
            self.backgrnd_coll.get_number_of_entities
            + self.boundary_coll.get_number_of_entities
            + self.dom_coll.get_number_of_entities
            + self.fluid_coll.get_number_of_entities
            + self.geol_coll.get_number_of_entities
            + self.image_coll.get_number_of_entities
            + self.mesh3d_coll.get_number_of_entities
            + self.well_coll.get_number_of_entities
            + self.xsect_coll.get_number_of_entities
        )
        if current_entities_n > 0:
            confirm_new = options_dialog(
                title="Open project",
                message="Save current project and open a new one?",
                yes_role="Yes",
                no_role="Open without saving",
                reject_role="Abort",
            )
            if confirm_new == 0:
                if not self.save_project():
                    return
            elif confirm_new != 1:
                return

        self.create_empty()
        self.out_file_name = in_file_name

        # use try - except to avoid crashing in case a corrupted project is opened
        try:
            self.print_terminal(
                f"Opening project/revision : {in_file_name}/{rev_name}\n"
            )
            self.print_terminal(f"Project CRS : {test_epsg}\n")
            if not os_path.isdir(in_dir_name):
                self.print_terminal(in_dir_name)
                self.print_terminal("-- ERROR: missing folder --")
                return

            #  In the following it is still possible to open old projects with metadata stored
            #  as CSV tables, however JSON is used now because it leads to fewer problems and errors
            #  for numeric and list fields. In fact, reading Pandas dataframes from JSON, dtype
            #  from the class definitions specifies the type of each column.
            # ______ CONSIDER REMOVING THE POSSIBILITY TO OPEN OLD PROJECTS WITH CSV TABLES
            # ______ THAT WILL CAUSE ERRORS IN CASE OF LISTS

            # --------------------- READ LEGENDS ---------------------

            # Read geological legend tables.
            if os_path.isfile(
                (in_dir_name + "/geol_legend_table.csv")
            ) or os_path.isfile((in_dir_name + "/geol_legend_table.json")):
                if os_path.isfile((in_dir_name + "/geol_legend_table.json")):
                    new_geol_coll_legend_df = pd_read_json(
                        in_dir_name + "/geol_legend_table.json",
                        orient="index",
                        dtype=Legend.legacy_legend_dict_types,
                    )
                else:
                    new_geol_coll_legend_df = pd_read_csv(
                        in_dir_name + "/geol_legend_table.csv",
                        encoding="utf-8",
                        dtype=Legend.legacy_legend_dict_types,
                        keep_default_na=False,
                    )
                if not new_geol_coll_legend_df.empty:
                    self.geol_coll.legend_df = new_geol_coll_legend_df
                Legend.normalize_legend_dataframe(self.geol_coll.legend_df)

                in_keys = set(self.geol_coll.legend_df.keys())
                def_keys = set(Legend.geol_legend_dict.keys())
                to_add = def_keys.difference(in_keys)
                to_remove = in_keys.difference(def_keys)
                if len(to_add) > 0:
                    for col in to_add:
                        self.geol_coll.legend_df[col] = Legend.geol_legend_dict[col]
                        self.print_terminal(f"column {col} added to geological legend")
                if len(to_remove) > 0:
                    for col in to_remove:
                        self.geol_coll.legend_df.drop(columns=col)
                        self.print_terminal(
                            f"column {col} removed from geological legend"
                        )

                self.geol_coll.legend_df.sort_values(
                    by=legend_level_col, ascending=True, inplace=True
                )

            # Read fluids legend tables.
            if os_path.isfile(
                (in_dir_name + "/fluids_legend_table.csv")
            ) or os_path.isfile((in_dir_name + "/fluids_legend_table.json")):
                if os_path.isfile((in_dir_name + "/fluids_legend_table.json")):
                    new_fluids_legend_df = pd_read_json(
                        in_dir_name + "/fluids_legend_table.json",
                        orient="index",
                        dtype=Legend.legacy_legend_dict_types,
                    )
                else:
                    new_fluids_legend_df = pd_read_csv(
                        in_dir_name + "/fluids_legend_table.csv",
                        encoding="utf-8",
                        dtype=Legend.legacy_legend_dict_types,
                        keep_default_na=False,
                    )
                if not new_fluids_legend_df.empty:
                    self.fluid_coll.legend_df = new_fluids_legend_df
                Legend.normalize_legend_dataframe(self.fluid_coll.legend_df)
                in_keys = set(self.fluid_coll.legend_df.keys())
                def_keys = set(Legend.fluids_legend_dict.keys())

                diffs = def_keys.difference(in_keys)

                if len(diffs) > 0:
                    self.print_terminal(f"fluids_legend_table diffs: {diffs}")
                    for diff in diffs:
                        self.fluid_coll.legend_df[diff] = Legend.fluids_legend_dict[
                            diff
                        ]
                self.fluid_coll.legend_df.sort_values(
                    by=legend_level_col, ascending=True, inplace=True
                )

            # Read Backgrounds legend tables.
            if os_path.isfile(
                (in_dir_name + "/backgrounds_legend_table.csv")
            ) or os_path.isfile((in_dir_name + "/backgrounds_legend_table.json")):
                if os_path.isfile((in_dir_name + "/backgrounds_legend_table.json")):
                    new_backgrounds_legend_df = pd_read_json(
                        in_dir_name + "/backgrounds_legend_table.json",
                        orient="index",
                        dtype=Legend.legacy_legend_dict_types,
                    )
                else:
                    new_backgrounds_legend_df = pd_read_csv(
                        in_dir_name + "/backgrounds_legend_table.csv",
                        encoding="utf-8",
                        dtype=Legend.legacy_legend_dict_types,
                        keep_default_na=False,
                    )
                if not new_backgrounds_legend_df.empty:
                    self.backgrnd_coll.legend_df = new_backgrounds_legend_df
                Legend.normalize_legend_dataframe(self.backgrnd_coll.legend_df)
                in_keys = set(self.backgrnd_coll.legend_df.keys())
                def_keys = set(Legend.backgrounds_legend_dict.keys())

                diffs = def_keys.difference(in_keys)

                if len(diffs) > 0:
                    self.print_terminal(f"backgrounds_legend_table diffs: {diffs}")
                    for diff in diffs:
                        self.backgrnd_coll.legend_df[diff] = (
                            Legend.backgrounds_legend_dict[diff]
                        )

            # Read other legend tables.
            if os_path.isfile(
                (in_dir_name + "/others_legend_table.csv")
            ) or os_path.isfile((in_dir_name + "/others_legend_table.json")):
                if os_path.isfile((in_dir_name + "/others_legend_table.json")):
                    new_others_legend_df = pd_read_json(
                        in_dir_name + "/others_legend_table.json",
                        orient="index",
                        dtype=Legend.legend_dict_types,
                    )
                else:
                    new_others_legend_df = pd_read_csv(
                        in_dir_name + "/others_legend_table.csv",
                        encoding="utf-8",
                        dtype=Legend.legend_dict_types,
                        keep_default_na=False,
                    )
                if not new_others_legend_df.empty:
                    self.others_legend_df = new_others_legend_df
                in_keys = set(self.others_legend_df.keys())
                def_keys = set(Legend.others_legend_dict.keys())

                diffs = def_keys.difference(in_keys)

                if len(diffs) > 0:
                    self.print_terminal(f"others_legend_table diffs: {diffs}")
                    for diff in diffs:
                        if diff == "uid":
                            self.others_legend_df[diff] = ""
                        else:
                            defaults = dict(
                                zip(
                                    Legend.others_legend_dict["other_collection"],
                                    Legend.others_legend_dict[diff],
                                )
                            )
                            self.others_legend_df[diff] = self.others_legend_df[
                                "other_collection"
                            ].map(defaults)
                default_other_rows = []
                for idx, other_collection in enumerate(
                    Legend.others_legend_dict["other_collection"]
                ):
                    if (
                        other_collection
                        in self.others_legend_df["other_collection"].tolist()
                    ):
                        continue
                    default_other_rows.append(
                        {
                            key: Legend.others_legend_dict[key][idx]
                            for key in Legend.others_legend_dict.keys()
                        }
                    )
                if default_other_rows:
                    self.others_legend_df = pd_concat(
                        [
                            self.others_legend_df,
                            pd_DataFrame(default_other_rows),
                        ],
                        ignore_index=True,
                    )
                if "uid" in self.others_legend_df:
                    self.others_legend_df["uid"] = self.others_legend_df["uid"].fillna(
                        ""
                    )
                other_order = {
                    name: idx
                    for idx, name in enumerate(
                        Legend.others_legend_dict["other_collection"]
                    )
                }
                self.others_legend_df["legend_order"] = self.others_legend_df[
                    "other_collection"
                ].map(other_order)
                self.others_legend_df.sort_values(
                    by="legend_order", ascending=True, inplace=True
                )
                self.others_legend_df.drop(columns=["legend_order"], inplace=True)
                self.others_legend_df.reset_index(drop=True, inplace=True)

            if os_path.isfile((in_dir_name + "/prop_legend_df.csv")) or os_path.isfile(
                (in_dir_name + "/prop_legend_df.json")
            ):
                if os_path.isfile((in_dir_name + "/prop_legend_df.json")):
                    new_prop_legend_df = pd_read_json(
                        in_dir_name + "/prop_legend_df.json",
                        orient="index",
                        dtype=PropertiesCMaps.prop_cmap_dict_types,
                    )
                    if not new_prop_legend_df.empty:
                        self.prop_legend_df = ensure_property_legend_schema(
                            new_prop_legend_df
                        )
                else:
                    self.prop_legend.update_widget(parent=self)

            # Update all legends.
            self.legend.update_widget(parent=self)

            # --------------------- READ TABLES ---------------------

            # Read x-section table and build cross-sections. Note beginResetModel() and endResetModel().
            if os_path.isfile((in_dir_name + "/xsection_table.csv")) or os_path.isfile(
                (in_dir_name + "/xsection_table.json")
            ):
                self.xsect_coll.table_model.beginResetModel()
                if os_path.isfile((in_dir_name + "/xsection_table.json")):
                    # noinspection PyTypeChecker
                    new_xsect_coll_df = pd_read_json(
                        in_dir_name + "/xsection_table.json",
                        orient="index",
                        dtype=XSectionCollection.entity_dict_types,
                    )
                else:
                    # noinspection PyTypeChecker
                    new_xsect_coll_df = pd_read_csv(
                        in_dir_name + "/xsection_table.csv",
                        encoding="utf-8",
                        dtype=XSectionCollection.entity_dict_types,
                        keep_default_na=False,
                    )
                # reindex new_dom_coll_df to catch any problem with non-consecutive indices
                new_xsect_coll_df.reset_index(drop=True, inplace=True)
                if not new_xsect_coll_df.empty:
                    if not "height" in new_xsect_coll_df:
                        # case for old projects before simplification of cross-section collection columns
                        if "azimuth" in new_xsect_coll_df.columns:
                            new_xsect_coll_df.rename(
                                columns={"azimuth": "strike"}, inplace=True
                            )
                            self.print_terminal(
                                "column azimuth renamed as strike in x-section table"
                            )
                        if not "parent_uid" in new_xsect_coll_df.columns:
                            new_xsect_coll_df["parent_uid"] = new_xsect_coll_df["uid"]
                            self.print_terminal(
                                "column top renamed as origin_z in x-section table"
                            )

                        if not "width" in new_xsect_coll_df:
                            # case for very old projects, before the introduction of inclined cross-sections
                            # these sections have the base point on top
                            if "base_x" in new_xsect_coll_df.columns:
                                new_xsect_coll_df.rename(
                                    columns={"base_x": "origin_x"}, inplace=True
                                )
                                self.print_terminal(
                                    "column base_x renamed as origin_x in x-section table"
                                )
                            if "base_y" in new_xsect_coll_df.columns:
                                new_xsect_coll_df.rename(
                                    columns={"base_y": "origin_y"}, inplace=True
                                )
                                self.print_terminal(
                                    "column base_y renamed as origin_y in x-section table"
                                )
                            if "top" in new_xsect_coll_df.columns:
                                new_xsect_coll_df.insert(
                                    15,
                                    "height",
                                    abs(
                                        new_xsect_coll_df.top - new_xsect_coll_df.bottom
                                    ),
                                )
                                self.print_terminal(
                                    "column height added to xsect table"
                                )
                            if "top" in new_xsect_coll_df.columns:
                                if "bottom" in new_xsect_coll_df.columns:
                                    new_xsect_coll_df.loc[
                                        new_xsect_coll_df["bottom"]
                                        > new_xsect_coll_df["top"],
                                        "top",
                                    ] = new_xsect_coll_df["bottom"]
                                new_xsect_coll_df.rename(
                                    columns={"top": "origin_z"}, inplace=True
                                )
                                self.print_terminal(
                                    "column top renamed as origin_z in x-section table"
                                )
                        else:
                            # case for intermediate age projects, after the introduction of inclined cross-sections,
                            # but before columns simplification,
                            # these sections have the base point on bottom, that must be projected to the
                            # top along dip, and width was ok, and must be renames to height
                            new_xsect_coll_df.rename(
                                columns={"width": "height"}, inplace=True
                            )
                            self.print_terminal(
                                "column width renamed as height in x-section table"
                            )
                            new_xsect_coll_df.rename(
                                columns={"base_x": "origin_x"}, inplace=True
                            )
                            self.print_terminal(
                                "column base_x renamed as origin_x in x-section table"
                            )
                            new_xsect_coll_df.rename(
                                columns={"base_y": "origin_y"}, inplace=True
                            )
                            self.print_terminal(
                                "column base_y renamed as origin_y in x-section table"
                            )
                            new_xsect_coll_df.rename(
                                columns={"base_z": "origin_z"}, inplace=True
                            )
                            self.print_terminal(
                                "column base_z renamed as origin_z in x-section table"
                            )
                            new_xsect_coll_df["origin_x"] += (
                                new_xsect_coll_df["height"]
                                * np_cos(new_xsect_coll_df["dip"] * np_pi / 180)
                                * np_cos(
                                    (new_xsect_coll_df["strike"] + 180 % 360)
                                    * np_pi
                                    / 180
                                )
                            )
                            new_xsect_coll_df["origin_y"] += (
                                new_xsect_coll_df["height"]
                                * np_cos(new_xsect_coll_df["dip"] * np_pi / 180)
                                * np_sin(
                                    (new_xsect_coll_df["strike"] + 180 % 360)
                                    * np_pi
                                    / 180
                                )
                            )
                            new_xsect_coll_df["origin_z"] += new_xsect_coll_df[
                                "height"
                            ] * np_sin(new_xsect_coll_df["dip"] * np_pi / 180)

                    for new_column in new_xsect_coll_df.columns.values.tolist():
                        # drop columns not included in the standard dictionary
                        if new_column not in self.xsect_coll.df.columns.values.tolist():
                            new_xsect_coll_df.drop(new_column, axis=1, inplace=True)
                        self.print_terminal(
                            f"column {new_column} removed from xsect table"
                        )
                    for column in self.xsect_coll.df.columns.values.tolist():
                        # add missing columns with default values
                        if column not in new_xsect_coll_df.columns.values.tolist():
                            missing_column = pd_DataFrame(
                                [{column: self.xsect_coll.entity_dict[column]}]
                                * len(new_xsect_coll_df)
                            )
                            # concat with axis=1 to add the column, and ignore_index=False to keep
                            # the column names of the joined dataframes
                            new_xsect_coll_df = pd_concat(
                                [new_xsect_coll_df, missing_column],
                                ignore_index=False,
                                axis=1,
                            )
                            self.print_terminal(f"column {column} added to xsect table")

                    # Remove duplicate columns if any (can occur when loading old projects)
                    new_xsect_coll_df = new_xsect_coll_df.loc[
                        :, ~new_xsect_coll_df.columns.duplicated()
                    ]

                    # reorder columns
                    new_xsect_coll_df = new_xsect_coll_df[self.xsect_coll.df.columns]

                    # finally, set the imported dataframe into the project dataframe
                    self.xsect_coll.df = new_xsect_coll_df

                for uid in self.xsect_coll.df["uid"].tolist():
                    self.xsect_coll.set_geometry(uid=uid)
                self.xsect_coll.table_model.endResetModel()

            # Read DOM table and files. Note beginResetModel() and endResetModel().
            if os_path.isfile((in_dir_name + "/dom_table.csv")) or os_path.isfile(
                (in_dir_name + "/dom_table.json")
            ):
                self.dom_coll.table_model.beginResetModel()
                if os_path.isfile((in_dir_name + "/dom_table.json")):
                    # noinspection PyTypeChecker
                    new_dom_coll_df = pd_read_json(
                        in_dir_name + "/dom_table.json",
                        orient="index",
                        dtype=DomCollection.entity_dict_types,
                    )
                else:
                    # noinspection PyTypeChecker
                    new_dom_coll_df = pd_read_csv(
                        in_dir_name + "/dom_table.csv",
                        encoding="utf-8",
                        dtype=DomCollection.entity_dict_types,
                        keep_default_na=False,
                    )

                # reindex new_dom_coll_df to catch any problem with non-consecutive indices
                new_dom_coll_df.reset_index(drop=True, inplace=True)

                if not new_dom_coll_df.empty:
                    # fix old projects with texture_uid column name
                    if "texture_uids" in new_dom_coll_df.columns:
                        new_dom_coll_df.rename(
                            columns={"texture_uids": "textures"}, inplace=True
                        )
                        self.print_terminal(
                            "column texture_uids renamed as textures in dom table"
                        )
                    if "texture_uid" in new_dom_coll_df.columns:
                        new_dom_coll_df.rename(
                            columns={"texture_uid": "textures"}, inplace=True
                        )
                        self.print_terminal(
                            "column texture_uid renamed as textures in dom table"
                        )
                    if "x_section" in new_dom_coll_df.columns:
                        new_dom_coll_df.rename(
                            columns={"x_section": "parent_uid"}, inplace=True
                        )
                        self.print_terminal(
                            "column x_section renamed as parent_uid in dom table"
                        )

                    if None in new_dom_coll_df["textures"].to_list():
                        new_dom_coll_df["textures"] = new_dom_coll_df["textures"].apply(
                            lambda x: [] if x is None else x
                        )
                        self.print_terminal(
                            "None value replaced with [] in textures column of dom table"
                        )

                    for new_column in new_dom_coll_df.columns.values.tolist():
                        if new_column not in self.dom_coll.df.columns.values.tolist():
                            new_dom_coll_df.drop(new_column, axis=1, inplace=True)
                            self.print_terminal(
                                f"column {new_column} removed from dom table"
                            )
                    for column in self.dom_coll.df.columns.values.tolist():
                        if column not in new_dom_coll_df.columns.values.tolist():
                            missing_column = pd_DataFrame(
                                [{column: self.dom_coll.entity_dict[column]}]
                                * len(new_dom_coll_df)
                            )
                            # concat with axis=1 to add the column, and ignore_index=False to keep
                            # the column names of the joined dataframes
                            new_dom_coll_df = pd_concat(
                                [new_dom_coll_df, missing_column],
                                ignore_index=False,
                                axis=1,
                            )
                            self.print_terminal(f"column {column} added to dom table")

                    # Remove duplicate columns if any (can occur when loading old projects)
                    new_dom_coll_df = new_dom_coll_df.loc[
                        :, ~new_dom_coll_df.columns.duplicated()
                    ]

                    # reorder columns
                    new_dom_coll_df = new_dom_coll_df[self.dom_coll.df.columns]

                    self.dom_coll.df = new_dom_coll_df

                prgs_bar = progress_dialog(
                    max_value=self.dom_coll.df.shape[0],
                    title_txt="Open DOM",
                    label_txt="Opening DOM objects...",
                    cancel_txt=None,
                    parent=self,
                )
                for uid in self.dom_coll.df["uid"].to_list():
                    if self.dom_coll.get_uid_topology(uid) == "DEM":
                        if not os_path.isfile((in_dir_name + "/" + uid + ".vts")):
                            print("error: missing VTK file")
                            return
                        vtk_object = DEM()
                        sg_reader = vtkXMLStructuredGridReader()
                        sg_reader.SetFileName(in_dir_name + "/" + uid + ".vts")
                        sg_reader.Update()
                        vtk_object.ShallowCopy(sg_reader.GetOutput())
                        vtk_object.Modified()
                    elif self.dom_coll.get_uid_topology(uid) == "DomXs":
                        xsect_uid = self.dom_coll.get_uid_x_section(uid)
                        vtk_object = XsPolyLine(x_section_uid=xsect_uid, parent=self)
                        pl_reader = vtkXMLPolyDataReader()
                        pl_reader.SetFileName(in_dir_name + "/" + uid + ".vtp")
                        pl_reader.Update()
                        vtk_object.ShallowCopy(pl_reader.GetOutput())
                        vtk_object.Modified()
                    elif (
                        self.dom_coll.df.loc[
                            self.dom_coll.df["uid"] == uid, "topology"
                        ].values[0]
                        == "TSDom"
                    ):
                        # Add code to read TSDOM here__________"""
                        vtk_object = TSDom()
                    elif (
                        self.dom_coll.df.loc[
                            self.dom_coll.df["uid"] == uid, "topology"
                        ].values[0]
                        == "PCDom"
                    ):
                        # Open saved PCDoms data
                        vtk_object = PCDom()
                        pd_reader = vtkXMLPolyDataReader()
                        pd_reader.SetFileName(in_dir_name + "/" + uid + ".vtp")
                        pd_reader.Update()
                        vtk_object.ShallowCopy(pd_reader.GetOutput())
                        vtk_object.Modified()
                    self.dom_coll.set_uid_vtk_obj(uid=uid, vtk_obj=vtk_object)
                    prgs_bar.add_one()
                self.dom_coll.table_model.endResetModel()

            # Read image collection and files.
            if os_path.isfile((in_dir_name + "/image_table.csv")) or os_path.isfile(
                (in_dir_name + "/image_table.json")
            ):
                self.image_coll.table_model.beginResetModel()
                if os_path.isfile((in_dir_name + "/image_table.json")):
                    # noinspection PyTypeChecker
                    new_image_coll_df = pd_read_json(
                        in_dir_name + "/image_table.json",
                        orient="index",
                        dtype=ImageCollection.entity_dict_types,
                    )
                else:
                    # noinspection PyTypeChecker
                    new_image_coll_df = pd_read_csv(
                        in_dir_name + "/image_table.csv",
                        encoding="utf-8",
                        dtype=ImageCollection.entity_dict_types,
                        keep_default_na=False,
                    )

                # reindex new_dom_coll_df to catch any problem with non-consecutive indices
                new_image_coll_df.reset_index(drop=True, inplace=True)

                if not new_image_coll_df.empty:
                    if "x_section" in new_image_coll_df.columns:
                        new_image_coll_df.rename(
                            columns={"x_section": "parent_uid"}, inplace=True
                        )
                        self.print_terminal(
                            "column x_section renamed as parent_uid in image table"
                        )

                    for new_column in new_image_coll_df.columns.values.tolist():
                        if new_column not in self.image_coll.df.columns.values.tolist():
                            new_image_coll_df.drop(new_column, axis=1, inplace=True)
                            self.print_terminal(
                                f"column {new_column} removed from image table"
                            )
                    for column in self.image_coll.df.columns.values.tolist():
                        if column not in new_image_coll_df.columns.values.tolist():
                            missing_column = pd_DataFrame(
                                [{column: self.image_coll.entity_dict[column]}]
                                * len(new_image_coll_df)
                            )
                            # concat with axis=1 to add the column, and ignore_index=False to keep
                            # the column names of the joined dataframes
                            new_image_coll_df = pd_concat(
                                [new_image_coll_df, missing_column],
                                ignore_index=False,
                                axis=1,
                            )
                            self.print_terminal(f"column {column} added to image table")

                    # Remove duplicate columns if any (can occur when loading old projects)
                    new_image_coll_df = new_image_coll_df.loc[
                        :, ~new_image_coll_df.columns.duplicated()
                    ]

                    # reorder columns
                    new_image_coll_df = new_image_coll_df[self.image_coll.df.columns]

                    self.image_coll.df = new_image_coll_df

                prgs_bar = progress_dialog(
                    max_value=self.image_coll.df.shape[0],
                    title_txt="Open image",
                    label_txt="Opening image objects...",
                    cancel_txt=None,
                    parent=self,
                )
                for uid in self.image_coll.df["uid"].to_list():
                    if self.image_coll.df.loc[
                        self.image_coll.df["uid"] == uid, "topology"
                    ].values[0] in ["Voxet"]:
                        if not os_path.isfile((in_dir_name + "/" + uid + ".vti")):
                            print("error: missing image file")
                            return
                        vtk_object = Voxet()
                        im_reader = vtkXMLImageDataReader()
                        im_reader.SetFileName(in_dir_name + "/" + uid + ".vti")
                        im_reader.Update()
                        vtk_object.ShallowCopy(im_reader.GetOutput())
                        vtk_object.Modified()
                    elif self.image_coll.df.loc[
                        self.image_coll.df["uid"] == uid, "topology"
                    ].values[0] in ["XsVoxet"]:
                        if not os_path.isfile((in_dir_name + "/" + uid + ".vti")):
                            print("error: missing image file")
                            return
                        vtk_object = XsVoxet(
                            parent=self,
                            x_section_uid=self.image_coll.df.loc[
                                self.image_coll.df["uid"] == uid, "parent_uid"
                            ].values[0],
                        )
                        im_reader = vtkXMLImageDataReader()
                        im_reader.SetFileName(in_dir_name + "/" + uid + ".vti")
                        im_reader.Update()
                        vtk_object.ShallowCopy(im_reader.GetOutput())
                        vtk_object.Modified()
                    elif self.image_coll.df.loc[
                        self.image_coll.df["uid"] == uid, "topology"
                    ].values[0] in ["MapImage", "TSDomImage"]:
                        if not os_path.isfile((in_dir_name + "/" + uid + ".vti")):
                            print("error: missing image file")
                            return
                        vtk_object = MapImage()
                        im_reader = vtkXMLImageDataReader()
                        im_reader.SetFileName(in_dir_name + "/" + uid + ".vti")
                        im_reader.Update()
                        vtk_object.ShallowCopy(im_reader.GetOutput())
                        vtk_object.Modified()
                    elif self.image_coll.df.loc[
                        self.image_coll.df["uid"] == uid, "topology"
                    ].values[0] in ["XsImage"]:
                        if not os_path.isfile((in_dir_name + "/" + uid + ".vti")):
                            print("error: missing image file")
                            return
                        vtk_object = XsImage(
                            parent=self,
                            x_section_uid=self.image_coll.df.loc[
                                self.image_coll.df["uid"] == uid, "parent_uid"
                            ].values[0],
                        )
                        im_reader = vtkXMLImageDataReader()
                        im_reader.SetFileName(in_dir_name + "/" + uid + ".vti")
                        im_reader.Update()
                        vtk_object.ShallowCopy(im_reader.GetOutput())
                        vtk_object.Modified()
                    elif self.image_coll.df.loc[
                        self.image_coll.df["uid"] == uid, "topology"
                    ].values[0] in ["Seismics"]:
                        vtk_object = Seismics()
                        seismic_vts_path = in_dir_name + "/" + uid + ".vts"
                        seismic_metadata_path = (
                            in_dir_name + "/" + uid + "_seismic_metadata.json"
                        )

                        if os_path.isfile(seismic_vts_path):
                            sg_reader = vtkXMLStructuredGridReader()
                            sg_reader.SetFileName(seismic_vts_path)
                            sg_reader.Update()
                            if (
                                sg_reader.GetErrorCode()
                                or sg_reader.GetOutput().GetNumberOfPoints() == 0
                            ):
                                raise ValueError(
                                    f"Could not read saved seismic grid: {seismic_vts_path}"
                                )
                            vtk_object.ShallowCopy(sg_reader.GetOutput())
                        else:
                            source_file = None
                            seismic_metadata = {}
                            if os_path.isfile(seismic_metadata_path):
                                try:
                                    with open(seismic_metadata_path, "r") as fin:
                                        seismic_metadata = json_load(fin)
                                    source_file = seismic_metadata.get("source_file")
                                except Exception:
                                    source_file = None
                            if seismic_metadata.get("storage") == "embedded_vts":
                                raise ValueError(
                                    f"Missing saved seismic grid {uid}.vts. Restore the snapshot; "
                                    "the source SEG-Y cannot reproduce subsequent geometry edits."
                                )
                            if not source_file:
                                try:
                                    source_file = self.image_coll.df.loc[
                                        self.image_coll.df["uid"] == uid,
                                        "seismic_source_file",
                                    ].values[0]
                                except Exception:
                                    source_file = None
                            if not source_file or not os_path.isfile(source_file):
                                print("error: missing seismic VTK file and source file")
                                return
                            import_options = seismic_metadata.get(
                                "seismic_metadata", {}
                            ).get("import_options")
                            if import_options:
                                original_identity = seismic_metadata[
                                    "seismic_metadata"
                                ].get("source_identity")
                                if (
                                    original_identity
                                    and original_identity != file_identity(source_file)
                                ):
                                    raise ValueError(
                                        "Seismic snapshot is missing and the source SEG-Y has changed. Restore the saved .vts file."
                                    )
                                vtk_object.ShallowCopy(
                                    read_segy_file(source_file, options=import_options)
                                )
                            else:
                                self.print_terminal(
                                    "Opening legacy seismic with its original coordinate scale; "
                                    "physical units remain unknown. Reimport to configure the domain."
                                )
                                vtk_object.ShallowCopy(
                                    read_legacy_segy_file(source_file)
                                )
                        vtk_object.Modified()
                    self.image_coll.set_uid_vtk_obj(uid=uid, vtk_obj=vtk_object)
                    prgs_bar.add_one()
                self.image_coll.table_model.endResetModel()

            # Read mesh3d collection and files.
            if os_path.isfile((in_dir_name + "/mesh3d_table.csv")) or os_path.isfile(
                (in_dir_name + "/mesh3d_table.json")
            ):
                self.mesh3d_coll.table_model.beginResetModel()
                if os_path.isfile((in_dir_name + "/mesh3d_table.json")):
                    # noinspection PyTypeChecker
                    new_mesh3d_coll_df = pd_read_json(
                        in_dir_name + "/mesh3d_table.json",
                        orient="index",
                        dtype=Mesh3DCollection.entity_dict_types,
                    )
                else:
                    # noinspection PyTypeChecker
                    new_mesh3d_coll_df = pd_read_csv(
                        in_dir_name + "/mesh3d_table.csv",
                        encoding="utf-8",
                        dtype=Mesh3DCollection.entity_dict_types,
                        keep_default_na=False,
                    )

                # reindex new_dom_coll_df to catch any problem with non-consecutive indices
                new_mesh3d_coll_df.reset_index(drop=True, inplace=True)

                if not new_mesh3d_coll_df.empty:
                    if "x_section" in new_mesh3d_coll_df.columns:
                        new_mesh3d_coll_df.rename(
                            columns={"x_section": "parent_uid"}, inplace=True
                        )
                        self.print_terminal(
                            "column x_section renamed as parent_uid in mesh3d table"
                        )

                    for new_column in new_mesh3d_coll_df.columns.values.tolist():
                        if (
                            new_column
                            not in self.mesh3d_coll.df.columns.values.tolist()
                        ):
                            new_mesh3d_coll_df.drop(new_column, axis=1, inplace=True)
                            self.print_terminal(
                                f"column {new_column} removed from mesh3d table"
                            )
                    for column in self.mesh3d_coll.df.columns.values.tolist():
                        if column not in new_mesh3d_coll_df.columns.values.tolist():
                            missing_column = pd_DataFrame(
                                [{column: self.mesh3d_coll.entity_dict[column]}]
                                * len(new_mesh3d_coll_df)
                            )
                            # concat with axis=1 to add the column, and ignore_index=False to keep
                            # the column names of the joined dataframes
                            new_mesh3d_coll_df = pd_concat(
                                [new_mesh3d_coll_df, missing_column],
                                ignore_index=False,
                                axis=1,
                            )
                            self.print_terminal(
                                f"column {column} added to mesh3d table"
                            )

                    # Remove duplicate columns if any (can occur when loading old projects)
                    new_mesh3d_coll_df = new_mesh3d_coll_df.loc[
                        :, ~new_mesh3d_coll_df.columns.duplicated()
                    ]

                    # reorder columns
                    new_mesh3d_coll_df = new_mesh3d_coll_df[self.mesh3d_coll.df.columns]

                    self.mesh3d_coll.df = new_mesh3d_coll_df

                prgs_bar = progress_dialog(
                    max_value=self.mesh3d_coll.df.shape[0],
                    title_txt="Open 3D mesh",
                    label_txt="Opening 3D mesh objects...",
                    cancel_txt=None,
                    parent=self,
                )
                missing_mesh3d_uids = []
                for uid in self.mesh3d_coll.df["uid"].to_list():
                    vtk_object = None
                    topology = self.mesh3d_coll.df.loc[
                        self.mesh3d_coll.df["uid"] == uid, "topology"
                    ].values[0]
                    if topology in ["Voxet"]:
                        if not os_path.isfile((in_dir_name + "/" + uid + ".vti")):
                            self.print_terminal(
                                f"missing mesh3d file for uid {uid} ({topology})"
                            )
                            missing_mesh3d_uids.append(uid)
                            prgs_bar.add_one()
                            continue
                        vtk_object = Voxet()
                        im_reader = vtkXMLImageDataReader()
                        im_reader.SetFileName(in_dir_name + "/" + uid + ".vti")
                        im_reader.Update()
                        vtk_object.ShallowCopy(im_reader.GetOutput())
                        vtk_object.Modified()
                    elif topology in ["XsVoxet"]:
                        if not os_path.isfile((in_dir_name + "/" + uid + ".vti")):
                            self.print_terminal(
                                f"missing mesh3d file for uid {uid} ({topology})"
                            )
                            missing_mesh3d_uids.append(uid)
                            prgs_bar.add_one()
                            continue
                        vtk_object = XsVoxet(
                            x_section_uid=self.mesh3d_coll.df.loc[
                                self.mesh3d_coll.df["uid"] == uid, "parent_uid"
                            ].values[0],
                            parent=self,
                        )
                        im_reader = vtkXMLImageDataReader()
                        im_reader.SetFileName(in_dir_name + "/" + uid + ".vti")
                        im_reader.Update()
                        vtk_object.ShallowCopy(im_reader.GetOutput())
                        vtk_object.Modified()
                    elif topology in ["TetraSolid"]:
                        if not os_path.isfile((in_dir_name + "/" + uid + ".vtu")):
                            self.print_terminal(
                                f"missing mesh3d file for uid {uid} ({topology})"
                            )
                            missing_mesh3d_uids.append(uid)
                            prgs_bar.add_one()
                            continue
                        vtk_object = TetraSolid()
                        ug_reader = vtkXMLUnstructuredGridReader()
                        ug_reader.SetFileName(in_dir_name + "/" + uid + ".vtu")
                        ug_reader.Update()
                        vtk_object.ShallowCopy(ug_reader.GetOutput())
                        vtk_object.Modified()
                    else:
                        self.print_terminal(
                            f"unsupported mesh3d topology skipped on open: {topology}"
                        )
                        prgs_bar.add_one()
                        continue
                    self.mesh3d_coll.set_uid_vtk_obj(uid=uid, vtk_obj=vtk_object)
                    prgs_bar.add_one()
                if missing_mesh3d_uids:
                    self.mesh3d_coll.df.drop(
                        self.mesh3d_coll.df[
                            self.mesh3d_coll.df["uid"].isin(missing_mesh3d_uids)
                        ].index,
                        inplace=True,
                    )
                    self.mesh3d_coll.df.reset_index(drop=True, inplace=True)
                self.mesh3d_coll.table_model.endResetModel()
                self.legend.update_widget(parent=self)

            # Read boundaries collection and files.
            if os_path.isfile((in_dir_name + "/boundary_table.csv")) or os_path.isfile(
                (in_dir_name + "/boundary_table.json")
            ):
                self.boundary_coll.table_model.beginResetModel()
                if os_path.isfile((in_dir_name + "/boundary_table.json")):
                    # noinspection PyTypeChecker
                    new_boundary_coll_df = pd_read_json(
                        in_dir_name + "/boundary_table.json",
                        orient="index",
                        dtype=BoundaryCollection.entity_dict_types,
                    )
                else:
                    # noinspection PyTypeChecker
                    new_boundary_coll_df = pd_read_csv(
                        in_dir_name + "/boundary_table.csv",
                        encoding="utf-8",
                        dtype=BoundaryCollection.entity_dict_types,
                        keep_default_na=False,
                    )

                # reindex new_dom_coll_df to catch any problem with non-consecutive indices
                new_boundary_coll_df.reset_index(drop=True, inplace=True)

                if not new_boundary_coll_df.empty:
                    if "x_section" in new_boundary_coll_df.columns:
                        new_boundary_coll_df.rename(
                            columns={"x_section": "parent_uid"}, inplace=True
                        )
                        self.print_terminal(
                            "column x_section renamed as parent_uid in boundary table"
                        )

                    for new_column in new_boundary_coll_df.columns.values.tolist():
                        if (
                            new_column
                            not in self.boundary_coll.df.columns.values.tolist()
                        ):
                            new_boundary_coll_df.drop(new_column, axis=1, inplace=True)
                            self.print_terminal(
                                f"column {new_column} removed from boundary table"
                            )
                    for column in self.boundary_coll.df.columns.values.tolist():
                        if column not in new_boundary_coll_df.columns.values.tolist():
                            missing_column = pd_DataFrame(
                                [{column: self.boundary_coll.entity_dict[column]}]
                                * len(new_boundary_coll_df)
                            )
                            # concat with axis=1 to add the column, and ignore_index=False to keep
                            # the column names of the joined dataframes
                            new_boundary_coll_df = pd_concat(
                                [new_boundary_coll_df, missing_column],
                                ignore_index=False,
                                axis=1,
                            )
                            self.print_terminal(
                                f"column {column} added to boundary table"
                            )

                    # Remove duplicate columns if any (can occur when loading old projects)
                    new_boundary_coll_df = new_boundary_coll_df.loc[
                        :, ~new_boundary_coll_df.columns.duplicated()
                    ]

                    # reorder columns
                    new_boundary_coll_df = new_boundary_coll_df[
                        self.boundary_coll.df.columns
                    ]

                    self.boundary_coll.df = new_boundary_coll_df

                prgs_bar = progress_dialog(
                    max_value=self.boundary_coll.df.shape[0],
                    title_txt="Open boundary",
                    label_txt="Opening boundary objects...",
                    cancel_txt=None,
                    parent=self,
                )
                for uid in self.boundary_coll.df["uid"].to_list():
                    if not os_path.isfile((in_dir_name + "/" + uid + ".vtp")):
                        print("error: missing VTK file")
                        return
                    if self.boundary_coll.get_uid_topology(uid) == "PolyLine":
                        vtk_object = PolyLine()
                    elif self.boundary_coll.get_uid_topology(uid) == "TriSurf":
                        vtk_object = TriSurf()
                    pd_reader = vtkXMLPolyDataReader()
                    pd_reader.SetFileName(in_dir_name + "/" + uid + ".vtp")
                    pd_reader.Update()
                    vtk_object.ShallowCopy(pd_reader.GetOutput())
                    vtk_object.Modified()
                    self.boundary_coll.set_uid_vtk_obj(uid=uid, vtk_obj=vtk_object)
                    prgs_bar.add_one()
                self.boundary_coll.table_model.endResetModel()

            # Read well table and files.
            if os_path.isfile((in_dir_name + "/well_table.csv")) or os_path.isfile(
                (in_dir_name + "/well_table.json")
            ):
                self.well_coll.table_model.beginResetModel()
                if os_path.isfile((in_dir_name + "/well_table.json")):
                    # noinspection PyTypeChecker
                    new_well_coll_df = pd_read_json(
                        in_dir_name + "/well_table.json",
                        orient="index",
                        dtype=WellCollection.entity_dict_types,
                    )
                else:
                    # noinspection PyTypeChecker
                    new_well_coll_df = pd_read_csv(
                        in_dir_name + "/well_table.csv",
                        encoding="utf-8",
                        dtype=WellCollection.entity_dict_types,
                        keep_default_na=False,
                    )

                # reindex new_dom_coll_df to catch any problem with non-consecutive indices
                new_well_coll_df.reset_index(drop=True, inplace=True)

                if not new_well_coll_df.empty:
                    if "x_section" in new_well_coll_df.columns:
                        new_well_coll_df.rename(
                            columns={"x_section": "parent_uid"}, inplace=True
                        )
                        self.print_terminal(
                            "column x_section renamed as parent_uid in wells table"
                        )

                    for new_column in new_well_coll_df.columns.values.tolist():
                        if new_column not in self.well_coll.df.columns.values.tolist():
                            new_well_coll_df.drop(new_column, axis=1, inplace=True)
                            self.print_terminal(
                                f"column {new_column} removed from wells table"
                            )
                    for column in self.well_coll.df.columns.values.tolist():
                        if column not in new_well_coll_df.columns.values.tolist():
                            missing_column = pd_DataFrame(
                                [{column: self.well_coll.entity_dict[column]}]
                                * len(new_well_coll_df)
                            )
                            # concat with axis=1 to add the column, and ignore_index=False to keep
                            # the column names of the joined dataframes
                            new_well_coll_df = pd_concat(
                                [new_well_coll_df, missing_column],
                                ignore_index=False,
                                axis=1,
                            )
                            self.print_terminal(f"column {column} added to wells table")

                    # Remove duplicate columns if any (can occur when loading old projects)
                    new_well_coll_df = new_well_coll_df.loc[
                        :, ~new_well_coll_df.columns.duplicated()
                    ]

                    # reorder columns
                    new_well_coll_df = new_well_coll_df[self.well_coll.df.columns]

                    self.well_coll.df = new_well_coll_df

                prgs_bar = progress_dialog(
                    max_value=self.well_coll.df.shape[0],
                    title_txt="Open wells",
                    label_txt="Opening well objects...",
                    cancel_txt=None,
                    parent=self,
                )
                for uid in self.well_coll.df["uid"].to_list():
                    if not os_path.isfile((in_dir_name + "/" + uid + ".vtp")):
                        print("error: missing VTK file")
                        return
                    vtk_object = Well()
                    pd_reader = vtkXMLPolyDataReader()
                    pd_reader.SetFileName(in_dir_name + "/" + uid + ".vtp")
                    pd_reader.Update()
                    vtk_object.trace = pd_reader.GetOutput()

                    self.well_coll.set_uid_vtk_obj(uid=uid, vtk_obj=vtk_object.trace)
                    # Don't know if I like it.
                    # Maybe it's better to always add to the vtkobject column the
                    # Well and not the WellTrace instance and then call well.trace/head where needed
                    prgs_bar.add_one()
                self.well_coll.table_model.endResetModel()
            self.prop_legend.update_widget(parent=self)

            # Read geological table and files.
            if os_path.isfile(
                (in_dir_name + "/geological_table.csv")
            ) or os_path.isfile((in_dir_name + "/geological_table.json")):
                self.geol_coll.table_model.beginResetModel()
                if os_path.isfile((in_dir_name + "/geological_table.json")):
                    # noinspection PyTypeChecker
                    new_geol_coll_df = pd_read_json(
                        in_dir_name + "/geological_table.json",
                        orient="index",
                        dtype=GeologicalCollection.entity_dict_types,
                    )
                else:
                    # noinspection PyTypeChecker
                    new_geol_coll_df = pd_read_csv(
                        in_dir_name + "/geological_table.csv",
                        encoding="utf-8",
                        dtype=GeologicalCollection.entity_dict_types,
                        keep_default_na=False,
                    )

                # reindex new_dom_coll_df to catch any problem with non-consecutive indices
                new_geol_coll_df.reset_index(drop=True, inplace=True)

                if not new_geol_coll_df.empty:
                    if "x_section" in new_geol_coll_df.columns:
                        new_geol_coll_df.rename(
                            columns={"x_section": "parent_uid"}, inplace=True
                        )
                        self.print_terminal(
                            "column x_section renamed as parent_uid in geology table"
                        )

                    for new_column in new_geol_coll_df.columns.values.tolist():
                        if new_column not in self.geol_coll.df.columns.values.tolist():
                            new_geol_coll_df.drop(new_column, axis=1, inplace=True)
                            self.print_terminal(
                                f"column {new_column} removed from geology table"
                            )
                    for column in self.geol_coll.df.columns.values.tolist():
                        if column not in new_geol_coll_df.columns.values.tolist():
                            missing_column = pd_DataFrame(
                                [{column: self.geol_coll.entity_dict[column]}]
                                * len(new_geol_coll_df)
                            )
                            # concat with axis=1 to add the column, and ignore_index=False to keep
                            # the column names of the joined dataframes
                            new_geol_coll_df = pd_concat(
                                [new_geol_coll_df, missing_column],
                                ignore_index=False,
                                axis=1,
                            )
                            self.print_terminal(
                                f"column {column} added to geology table"
                            )

                    # Remove duplicate columns if any (can occur when loading old projects)
                    new_geol_coll_df = new_geol_coll_df.loc[
                        :, ~new_geol_coll_df.columns.duplicated()
                    ]

                    # reorder columns
                    new_geol_coll_df = new_geol_coll_df[self.geol_coll.df.columns]

                    self.geol_coll.df = new_geol_coll_df

                prgs_bar = progress_dialog(
                    max_value=self.geol_coll.df.shape[0],
                    title_txt="Open geology",
                    label_txt="Opening geological objects...",
                    cancel_txt=None,
                    parent=self,
                )
                for uid in self.geol_coll.df["uid"].to_list():
                    if not os_path.isfile((in_dir_name + "/" + uid + ".vtp")):
                        print("error: missing VTK file")
                        return
                    if self.geol_coll.get_uid_topology(uid) == "VertexSet":
                        from .orientation_analysis import DIP, find_orientation_property

                        if find_orientation_property(
                            self.geol_coll.get_uid_properties_names(uid), DIP
                        ):
                            vtk_object = Attitude()
                        else:
                            vtk_object = VertexSet()
                    elif self.geol_coll.get_uid_topology(uid) == "PolyLine":
                        vtk_object = PolyLine()
                    elif self.geol_coll.get_uid_topology(uid) == "TriSurf":
                        vtk_object = TriSurf()
                    elif self.geol_coll.get_uid_topology(uid) == "XsVertexSet":
                        vtk_object = XsVertexSet(
                            self.geol_coll.get_uid_x_section(uid), parent=self
                        )
                    elif self.geol_coll.get_uid_topology(uid) == "XsPolyLine":
                        vtk_object = XsPolyLine(
                            self.geol_coll.get_uid_x_section(uid), parent=self
                        )
                    pd_reader = vtkXMLPolyDataReader()
                    pd_reader.SetFileName(in_dir_name + "/" + uid + ".vtp")
                    pd_reader.Update()
                    vtk_object.ShallowCopy(pd_reader.GetOutput())
                    vtk_object.Modified()
                    self.geol_coll.set_uid_vtk_obj(uid=uid, vtk_obj=vtk_object)
                    prgs_bar.add_one()
                self.geol_coll.table_model.endResetModel()
            # Update legend.
            self.prop_legend.update_widget(parent=self)

            # Read fluids table and files.
            if os_path.isfile((in_dir_name + "/fluids_table.csv")) or os_path.isfile(
                (in_dir_name + "/fluids_table.json")
            ):
                self.fluid_coll.table_model.beginResetModel()
                if os_path.isfile((in_dir_name + "/fluids_table.json")):
                    # noinspection PyTypeChecker
                    new_fluids_coll_df = pd_read_json(
                        in_dir_name + "/fluids_table.json",
                        orient="index",
                        dtype=FluidCollection.entity_dict_types,
                    )
                else:
                    # noinspection PyTypeChecker
                    new_fluids_coll_df = pd_read_csv(
                        in_dir_name + "/fluids_table.csv",
                        encoding="utf-8",
                        dtype=FluidCollection.entity_dict_types,
                        keep_default_na=False,
                    )

                # reindex new_dom_coll_df to catch any problem with non-consecutive indices
                new_fluids_coll_df.reset_index(drop=True, inplace=True)

                if not new_fluids_coll_df.empty:
                    if "x_section" in new_fluids_coll_df.columns:
                        new_fluids_coll_df.rename(
                            columns={"x_section": "parent_uid"}, inplace=True
                        )
                        self.print_terminal(
                            "column x_section renamed as parent_uid in fluids table"
                        )

                    for new_column in new_fluids_coll_df.columns.values.tolist():
                        if new_column not in self.fluid_coll.df.columns.values.tolist():
                            new_fluids_coll_df.drop(new_column, axis=1, inplace=True)
                            self.print_terminal(
                                f"column {new_column} removed from fluids table"
                            )
                    for column in self.fluid_coll.df.columns.values.tolist():
                        if column not in new_fluids_coll_df.columns.values.tolist():
                            missing_column = pd_DataFrame(
                                [{column: self.fluid_coll.entity_dict[column]}]
                                * len(new_fluids_coll_df)
                            )
                            # concat with axis=1 to add the column, and ignore_index=False to keep
                            # the column names of the joined dataframes
                            new_fluids_coll_df = pd_concat(
                                [new_fluids_coll_df, missing_column],
                                ignore_index=False,
                                axis=1,
                            )
                            self.print_terminal(
                                f"column {column} added to fluids table"
                            )

                    # Remove duplicate columns if any (can occur when loading old projects)
                    new_fluids_coll_df = new_fluids_coll_df.loc[
                        :, ~new_fluids_coll_df.columns.duplicated()
                    ]

                    # reorder columns
                    new_fluids_coll_df = new_fluids_coll_df[self.fluid_coll.df.columns]

                    self.fluid_coll.df = new_fluids_coll_df

                prgs_bar = progress_dialog(
                    max_value=self.fluid_coll.df.shape[0],
                    title_txt="Open fluids",
                    label_txt="Opening fluid objects...",
                    cancel_txt=None,
                    parent=self,
                )
                for uid in self.fluid_coll.df["uid"].to_list():
                    if not os_path.isfile((in_dir_name + "/" + uid + ".vtp")):
                        print("error: missing VTK file")
                        return
                    if self.fluid_coll.get_uid_topology(uid) == "VertexSet":
                        vtk_object = VertexSet()
                    elif self.fluid_coll.get_uid_topology(uid) == "PolyLine":
                        vtk_object = PolyLine()
                    elif self.fluid_coll.get_uid_topology(uid) == "TriSurf":
                        vtk_object = TriSurf()
                    elif self.fluid_coll.get_uid_topology(uid) == "XsVertexSet":
                        vtk_object = XsVertexSet(
                            self.fluid_coll.get_uid_x_section(uid), parent=self
                        )
                    elif self.fluid_coll.get_uid_topology(uid) == "XsPolyLine":
                        vtk_object = XsPolyLine(
                            self.fluid_coll.get_uid_x_section(uid), parent=self
                        )
                    pd_reader = vtkXMLPolyDataReader()
                    pd_reader.SetFileName(in_dir_name + "/" + uid + ".vtp")
                    pd_reader.Update()
                    vtk_object.ShallowCopy(pd_reader.GetOutput())
                    vtk_object.Modified()
                    self.fluid_coll.set_uid_vtk_obj(uid=uid, vtk_obj=vtk_object)
                    prgs_bar.add_one()
                self.fluid_coll.table_model.endResetModel()
            # Update legend.
            self.prop_legend.update_widget(parent=self)

            # Read Backgrounds table and files."""
            if os_path.isfile(
                (in_dir_name + "/backgrounds_table.csv")
            ) or os_path.isfile((in_dir_name + "/backgrounds_table.json")):
                self.backgrnd_coll.table_model.beginResetModel()
                if os_path.isfile((in_dir_name + "/backgrounds_table.json")):
                    # noinspection PyTypeChecker
                    new_backgrounds_coll_df = pd_read_json(
                        in_dir_name + "/backgrounds_table.json",
                        orient="index",
                        dtype=FluidCollection.entity_dict_types,
                    )
                else:
                    # noinspection PyTypeChecker
                    new_backgrounds_coll_df = pd_read_csv(
                        in_dir_name + "/backgrounds_table.csv",
                        encoding="utf-8",
                        dtype=FluidCollection.entity_dict_types,
                        keep_default_na=False,
                    )

                # reindex new_dom_coll_df to catch any problem with non-consecutive indices
                new_backgrounds_coll_df.reset_index(drop=True, inplace=True)

                if not new_backgrounds_coll_df.empty:
                    if "x_section" in new_backgrounds_coll_df.columns:
                        new_backgrounds_coll_df.rename(
                            columns={"x_section": "parent_uid"}, inplace=True
                        )
                        self.print_terminal(
                            "column x_section renamed as parent_uid in background table"
                        )

                    for new_column in new_backgrounds_coll_df.columns.values.tolist():
                        if (
                            new_column
                            not in self.backgrnd_coll.df.columns.values.tolist()
                        ):
                            new_backgrounds_coll_df.drop(
                                new_column, axis=1, inplace=True
                            )
                            self.print_terminal(
                                f"column {new_column} removed from background table"
                            )
                    for column in self.backgrnd_coll.df.columns.values.tolist():
                        if (
                            column
                            not in new_backgrounds_coll_df.columns.values.tolist()
                        ):
                            missing_column = pd_DataFrame(
                                [{column: self.backgrnd_coll.entity_dict[column]}]
                                * len(new_backgrounds_coll_df)
                            )
                            # concat with axis=1 to add the column, and ignore_index=False to keep
                            # the column names of the joined dataframes
                            new_backgrounds_coll_df = pd_concat(
                                [new_backgrounds_coll_df, missing_column],
                                ignore_index=False,
                                axis=1,
                            )
                            self.print_terminal(
                                f"column {column} added to background table"
                            )

                    # Remove duplicate columns if any (can occur when loading old projects)
                    new_backgrounds_coll_df = new_backgrounds_coll_df.loc[
                        :, ~new_backgrounds_coll_df.columns.duplicated()
                    ]

                    # reorder columns
                    new_backgrounds_coll_df = new_backgrounds_coll_df[
                        self.backgrnd_coll.df.columns
                    ]

                    self.backgrnd_coll.df = new_backgrounds_coll_df

                prgs_bar = progress_dialog(
                    max_value=self.backgrnd_coll.df.shape[0],
                    title_txt="Open fluids",
                    label_txt="Opening fluid objects...",
                    cancel_txt=None,
                    parent=self,
                )
                for uid in self.backgrnd_coll.df["uid"].to_list():
                    if not os_path.isfile((in_dir_name + "/" + uid + ".vtp")):
                        print("error: missing VTK file")
                        return
                    if self.backgrnd_coll.get_uid_topology(uid) == "VertexSet":
                        vtk_object = VertexSet()
                    elif self.backgrnd_coll.get_uid_topology(uid) == "PolyLine":
                        vtk_object = PolyLine()
                    elif self.backgrnd_coll.get_uid_topology(uid) == "TriSurf":
                        vtk_object = TriSurf()
                    elif self.backgrnd_coll.get_uid_topology(uid) == "XsVertexSet":
                        vtk_object = XsVertexSet(
                            self.backgrnd_coll.get_uid_x_section(uid), parent=self
                        )
                    elif self.backgrnd_coll.get_uid_topology(uid) == "XsPolyLine":
                        vtk_object = XsPolyLine(
                            self.backgrnd_coll.get_uid_x_section(uid), parent=self
                        )
                    pd_reader = vtkXMLPolyDataReader()
                    pd_reader.SetFileName(in_dir_name + "/" + uid + ".vtp")
                    pd_reader.Update()
                    vtk_object.ShallowCopy(pd_reader.GetOutput())
                    vtk_object.Modified()
                    self.backgrnd_coll.set_uid_vtk_obj(uid=uid, vtk_obj=vtk_object)
                    prgs_bar.add_one()
                self.backgrnd_coll.table_model.endResetModel()
            # Update legend.
            # Failsafe for projects saved with older orientation names (dip direction, dip_dir,
            # azimuth, plunge, trend, ...): rename them to Dip, Direction, Plunge, Trend, ...
            from .orientation_analysis import normalize_orientation_names

            normalize_orientation_names(self)
            self.prop_legend.update_widget(parent=self)
            self.load_custom_tables(in_dir_name=in_dir_name)

        except BaseException as e:
            # Get current system exception
            import sys
            import traceback

            ex_type, ex_value, ex_traceback = sys.exc_info()

            # Extract unformatter stack traces as tuples
            trace_back = traceback.extract_tb(ex_traceback)

            # Format stacktrace
            stack_trace = list()

            for trace in trace_back:
                stack_trace.append(
                    "File : %s , Line : %d, Func.Name : %s, Message : %s"
                    % (trace[0], trace[1], trace[2], trace[3])
                )

            print("Exception type : %s " % ex_type.__name__)
            print("Exception message : %s" % ex_value)
            print("Stack trace : %s" % stack_trace)

            self.print_terminal("Error - tried to open invalid project.")

    # ---- Methods used to import entities from other file formats. ----

    def import_gocad(self):
        """Import Gocad ASCII file and update geological collection."""
        from .orientation_analysis import start_property_import

        start_property_import(self)  # property names converted after one confirmation per import
        self.print_terminal("Importing Gocad ASCII format")
        self.print_terminal(
            "Properties are discarded if they are not 1D, 2D, 3D, 4D, 6D or 9D (due to VTK limitations)"
        )
        # Select and open input file
        in_file_name = open_file_dialog(
            parent=self,
            caption="Import entities from Gocad ASCII file",
            filter="Gocad ASCII (*.*)",
        )
        if in_file_name:
            self.print_terminal("in_file_name: " + in_file_name)
            gocad2vtk(self=self, in_file_name=in_file_name, uid_from_name=False)
            self.prop_legend.update_widget(parent=self)

    def import_gocad_sections(self):
        """Import cross-section saved as Gocad ASCII file and update geological collection."""
        from .orientation_analysis import start_property_import

        start_property_import(self)  # property names converted after one confirmation per import
        self.print_terminal("Importing Gocad ASCII format")
        self.print_terminal(
            "Properties are discarded if they are not 1D, 2D, 3D, 4D, 6D or 9D (due to VTK limitations)"
        )
        # Select input files.
        in_file_names = open_files_dialog(
            parent=self,
            caption="Import entities from Gocad ASCII files",
            filter="Gocad ASCII (*.*)",
        )
        if not in_file_names:
            return
        # Define import options.
        scenario_default = input_text_dialog(
            parent=None,
            title="Scenario",
            label="Default scenario",
            default_text="undef",
        )
        if not scenario_default:
            scenario_default = "undef"
        role_default = input_combo_dialog(
            parent=None,
            title="Role",
            label="Default role",
            choice_list=self.geol_coll.valid_roles,
        )
        if not role_default:
            role_default = "undef"
        feature_from_name = options_dialog(
            title="Feature from name",
            message="Get geological feature from object name if not defined in file",
            yes_role="Yes",
            no_role="No",
            reject_role=None,
        )
        if feature_from_name == 0:
            feature_from_name = True
        else:
            feature_from_name = False
        append_opt = options_dialog(
            title="Append option",
            message=f"Append entities to XSections?\nSection will NOT be re-oriented.",
            yes_role="Cancel",
            no_role="OK",
            reject_role=None,
        )
        # Process files.
        for in_file_name in in_file_names:
            self.print_terminal("in_file_name: " + in_file_name)
            # Get x-section name from file.
            x_section_name = os_path.splitext(os_path.basename(in_file_name))[0]
            if x_section_name in self.xsect_coll.df["name"].to_list():
                if append_opt == 0:
                    return
                else:
                    x_section_uid = self.xsect_coll.df.loc[
                        self.xsect_coll.df["name"] == x_section_name, "uid"
                    ].values[0]
            else:
                append_opt = 0
                section_dict = deepcopy(self.xsect_coll.entity_dict)
                section_dict["name"] = x_section_name
                x_section_uid = self.xsect_coll.add_entity_from_dict(
                    entity_dict=section_dict
                )
            gocad2vtk_section(
                self=self,
                in_file_name=in_file_name,
                uid_from_name=False,
                x_section_uid=x_section_uid,
                scenario_default=scenario_default,
                role_default=role_default,
                feature_from_name=feature_from_name,
                append_opt=append_opt,
            )
            self.prop_legend.update_widget(parent=self)

    def import_gocad_boundary(self):
        """Import Gocad ASCII file and update boundary collection."""
        self.print_terminal("Importing Gocad ASCII format as boundary")
        self.print_terminal("Properties are discarded - only mesh imported.")
        # Select and open input file
        in_file_name = open_file_dialog(
            parent=self,
            caption="Import entities from Gocad ASCII file",
            filter="Gocad ASCII (*.*)",
        )
        if in_file_name:
            self.print_terminal("in_file_name: " + in_file_name)
            gocad2vtk_boundary(
                self=self,
                in_file_name=in_file_name,
                uid_from_name=False,
            )

    def import_sections(self):
        """Import section traces from different kinds of files."""
        # sections_from_file(self)
        pass

    def _install_import_xyz_action(self):
        """Add the generic XYZ import action to the File menu."""
        self.actionImportXYZ = QAction("Import XYZ", self)
        self.actionImportXYZ.setObjectName("actionImportXYZ")
        self.actionImportXYZ.setStatusTip(
            "Import multiple XYZ-like point files as VertexSet entities"
        )
        self.menuFile.insertAction(self.actionImportPC, self.actionImportXYZ)

    def _install_import_table_action(self):
        """Add the generic table import action to the File menu."""
        self.actionImportTable = QAction("Import Tables", self)
        self.actionImportTable.setObjectName("actionImportTable")
        self.actionImportTable.setStatusTip(
            "Import generic text tables into custom project tables"
        )
        self.menuFile.insertAction(self.actionImportPC, self.actionImportTable)

    def import_XYZ(self):
        """Import multiple generic XYZ point files into a selected collection."""
        self.print_terminal("Importing generic XYZ points")
        in_file_names = open_files_dialog(
            parent=self,
            caption="Import XYZ points from file(s)",
            filter=(
                "Supported XYZ files (*.csv *.dat *.txt *.xyz *.asc *.vtu *.vtk *.vtp);;"
                "Text files (*.csv *.dat *.txt *.xyz *.asc);;"
                "VTK files (*.vtu *.vtk *.vtp)"
            ),
        )
        if not in_file_names:
            return

        collection_name = input_combo_dialog(
            parent=self,
            title="Collection",
            label="Assign collection",
            choice_list=["Geology", "Fluid contacts", "Background data"],
        )
        if not collection_name:
            return

        xyz2vtk(
            self=self,
            in_file_names=in_file_names,
            collection_name=collection_name,
        )

    def import_tables(self):
        """Import generic tabular files into custom project tables."""
        self.print_terminal("Importing generic tables")
        import_tables(self=self)

    def refresh_table_views(self):
        """Refresh any open custom table views."""
        for child in self.findChildren(QWidget):
            if hasattr(child, "refresh_table_list") and callable(
                getattr(child, "refresh_table_list")
            ):
                try:
                    child.refresh_table_list()
                except Exception:
                    pass

    def get_structural_topology_legend_units(self):
        """Return STM-ready units derived from the geological legend."""
        legend_df = getattr(self.geol_coll, "legend_df", pd_DataFrame())
        if legend_df is None or legend_df.empty:
            return []

        units = []
        for _, row in legend_df.iterrows():
            feature_name = str(row.get("feature", "")).strip()
            role_name = str(row.get("role", "")).strip()
            if not feature_name:
                continue
            units.append(
                {
                    stm_feature_col: feature_name,
                    stm_unit_role_col: "Discontinuity",
                    stm_level_col: row.get(legend_level_col, 0.0),
                    stm_domain_col(1): "",
                    "feature": feature_name,
                    "role": role_name,
                    "scenario": str(row.get("scenario", "")).strip(),
                    "color_R": row.get("color_R", 255),
                    "color_G": row.get("color_G", 255),
                    "color_B": row.get("color_B", 255),
                }
            )

        return sorted(
            units,
            key=lambda unit_info: (
                str(unit_info.get(stm_feature_col, "")).casefold(),
                str(unit_info.get("role", "")).casefold(),
                str(unit_info.get("scenario", "")).casefold(),
            ),
        )

    def sync_structural_topology_table_to_legend(self, table_name=None):
        """Push STM level values from one table into the geology legend."""
        if not table_name:
            return
        if self.custom_table_types.get(table_name) != stm_table_type:
            return

        legend_df = getattr(self.geol_coll, "legend_df", pd_DataFrame())
        table_df = self.custom_tables.get(table_name, pd_DataFrame())
        if (
            legend_df is None
            or legend_df.empty
            or table_df is None
            or table_df.empty
            or stm_feature_col not in table_df.columns
            or stm_level_col not in table_df.columns
        ):
            return

        legend_features = legend_df["feature"].astype(str).str.strip()
        legend_roles = legend_df["role"].astype(str).str.strip().str.casefold()
        boundary_scenarios = self.custom_table_options.get(table_name, {}).get(
            "stm_boundary_scenarios", {}
        )
        legend_updated = False
        stm_tables = self.custom_table_options.get(table_name, {}).get("stm_tables", {})
        boundaries = (
            stm_tables.get("boundaries", []) if isinstance(stm_tables, dict) else []
        )
        if boundaries:
            for boundary in boundaries:
                if not isinstance(boundary, dict):
                    continue
                stm_feature = str(boundary.get(stm_feature_col, "")).strip()
                stm_role = (
                    str(boundary.get(stm_boundary_role_col, "")).strip().casefold()
                )
                try:
                    polarity_value = float(boundary.get(stm_boundary_level_col, ""))
                except (TypeError, ValueError):
                    continue
                mask = (legend_features == stm_feature) & (legend_roles == stm_role)
                if stm_feature in boundary_scenarios:
                    if "scenario" not in legend_df.columns:
                        continue
                    mask &= (
                        legend_df["scenario"]
                        .astype(str)
                        .str.strip()
                        .eq(boundary_scenarios[stm_feature])
                    )
                if (
                    mask.any()
                    and not legend_df.loc[mask, legend_level_col]
                    .eq(polarity_value)
                    .all()
                ):
                    self.geol_coll.legend_df.loc[mask, legend_level_col] = (
                        polarity_value
                    )
                    legend_updated = True
        else:
            for _, row in table_df.iterrows():
                stm_feature = str(row.get(stm_feature_col, "")).strip()
                try:
                    polarity_value = float(row.get(stm_level_col, ""))
                except (TypeError, ValueError):
                    continue
                mask = legend_features == stm_feature
                if (
                    mask.sum() == 1
                    and not legend_df.loc[mask, legend_level_col]
                    .eq(polarity_value)
                    .all()
                ):
                    self.geol_coll.legend_df.loc[mask, legend_level_col] = (
                        polarity_value
                    )
                    legend_updated = True

        if legend_updated:
            self.geol_coll.legend_df.sort_values(
                by=legend_level_col, ascending=True, inplace=True
            )
            if hasattr(self, "legend"):
                self.legend.update_widget(parent=self)

    def sync_structural_topology_tables_from_legend(self):
        """Refresh all STM table levels from the geology legend."""
        legend_units = self.get_structural_topology_legend_units()
        if not legend_units:
            return

        polarity_by_key = {
            (
                unit_info[stm_feature_col],
                str(unit_info.get("role", "")).strip().casefold(),
            ): unit_info.get(stm_level_col, "")
            for unit_info in legend_units
        }
        polarity_by_scenario = {
            (
                unit_info[stm_feature_col],
                str(unit_info.get("role", "")).strip().casefold(),
                str(unit_info.get("scenario", "")).strip(),
            ): unit_info.get(stm_level_col, "")
            for unit_info in legend_units
        }
        feature_counts = {}
        for feature, _ in polarity_by_key:
            feature_counts[feature] = feature_counts.get(feature, 0) + 1
        unique_feature_polarities = {
            feature: polarity
            for (feature, _), polarity in polarity_by_key.items()
            if feature_counts[feature] == 1
        }
        tables_updated = False

        for table_name, table_df in self.custom_tables.items():
            if self.custom_table_types.get(table_name) != stm_table_type:
                continue
            if table_df is None:
                continue

            first_domain_col = stm_domain_col(1)
            if (
                "Domain" in table_df.columns
                and first_domain_col not in table_df.columns
            ):
                table_df.rename(columns={"Domain": first_domain_col}, inplace=True)
            if stm_feature_col not in table_df.columns:
                table_df[stm_feature_col] = ""
            if stm_unit_role_col not in table_df.columns:
                table_df[stm_unit_role_col] = "Discontinuity"
            if stm_level_col not in table_df.columns:
                table_df[stm_level_col] = ""
            if not any(str(column).startswith("Domain") for column in table_df.columns):
                table_df[first_domain_col] = ""

            table_options = self.custom_table_options.get(table_name, {}) or {}
            boundary_scenarios = table_options.get("stm_boundary_scenarios", {})
            stm_tables = table_options.get("stm_tables", {})
            table_polarities = {}
            if isinstance(stm_tables, dict):
                for boundary in stm_tables.get("boundaries", []):
                    if not isinstance(boundary, dict):
                        continue
                    feature = str(boundary.get(stm_feature_col, "")).strip()
                    role = (
                        str(boundary.get(stm_boundary_role_col, "")).strip().casefold()
                    )
                    if feature in boundary_scenarios:
                        polarity = polarity_by_scenario.get(
                            (feature, role, boundary_scenarios[feature])
                        )
                        table_polarities[feature] = boundary.get(
                            stm_boundary_level_col, ""
                        )
                    else:
                        polarity = polarity_by_key.get((feature, role))
                    if polarity is not None:
                        boundary[stm_boundary_level_col] = polarity
                        table_polarities[feature] = polarity
            for row_label in table_df.index.tolist():
                stm_feature = str(table_df.at[row_label, stm_feature_col]).strip()
                polarity = table_polarities.get(
                    stm_feature,
                    unique_feature_polarities.get(stm_feature),
                )
                if polarity is not None:
                    table_df.at[row_label, stm_level_col] = polarity
            tables_updated = True

        if tables_updated:
            self.refresh_table_views()

    def refresh_custom_colormaps(self):
        """Register project colormaps stored as advanced tables and refresh the legend widget."""
        if hasattr(self, "prop_legend"):
            PropertiesCMaps.register_custom_colormaps(parent=self)
            self.prop_legend.update_widget(parent=self)

    def import_PC(self):
        """Import point cloud data. File extension dependent (.txt, .xyz, .las) -> Ui_ImportOptionsWindow ui to preview the data (similar to stereonet)"""
        from .orientation_analysis import start_property_import

        start_property_import(self)  # property names converted after one confirmation per import

        default_attr_list = [
            "As is",
            "X",
            "Y",
            "Z",
            "Red",
            "Green",
            "Blue",
            "Intensity",
            "Nx",
            "Ny",
            "Nz",
            "User defined",
            "N.a.",
        ]

        ext_filter = "All supported (*.txt *.csv *.xyz *.asc *.ply *.las *.laz);;Text files (*.txt *.csv *.xyz *.asc);;PLY files (*.ply);;LAS/LAZ files (*.las *.laz)"

        args = import_dialog(
            self,
            default_attr_list=default_attr_list,
            ext_filter=ext_filter,
            caption="Import point cloud data",
        ).args
        if args:
            in_file_name, col_names, row_range, index_list, delimiter, origin = args
            self.print_terminal("in_file_name: " + in_file_name)
            pc2vtk(
                in_file_name=in_file_name,
                col_names=col_names,
                row_range=row_range,
                usecols=index_list,
                delimiter=delimiter,
                self=origin,
                header_row=0,
            )

    def import_SHP(self):
        # __________________________________________________________________ UPDATE IN shp2vtk.py OR DUPLICATE THIS TO IMPORT SHP GEOLOGY OR BOUNDARY
        """Import SHP file and update geological collection."""
        self.print_terminal("Importing SHP file")
        list = ["Geology", "Fluid contacts", "Background data"]
        # Select and open input file
        in_file_name = open_file_dialog(
            parent=self, caption="Import SHP file", filter="shp (*.shp)"
        )
        coll = input_combo_dialog(
            parent=self, title="Collection", label="Assign collection", choice_list=list
        )
        if in_file_name:
            self.print_terminal("in_file_name: " + in_file_name)
            shp2vtk(self=self, in_file_name=in_file_name, collection=coll)

    def import_DEM(self):
        """Import DEM file and update DEM collection."""
        self.print_terminal("Importing DEM in supported format (geotiff)")
        list = ["DEMs and DOMs", "Fluid contacts"]

        # Select and open input file
        in_file_name = open_file_dialog(
            parent=self, caption="Import DEM from file", filter="Geotiff (*.tif)"
        )
        coll = input_combo_dialog(
            parent=self, title="Collection", label="Assign collection", choice_list=list
        )
        if in_file_name:
            self.print_terminal("in_file_name: " + in_file_name)
            dem2vtk(self=self, in_file_name=in_file_name, collection="DEMs and DOMs")

    def import_mapimage(self):
        """Import map image and update image collection."""
        # Select and open input file
        in_file_name = open_file_dialog(
            parent=self,
            caption="Import image from file",
            filter="Images (*.tif *.tiff *.jpg *.jpeg *.png);;All files (*)",
        )
        if in_file_name:
            self.print_terminal("in_file_name: " + in_file_name)
            geo_image2vtk(self=self, in_file_name=in_file_name)

    def import_xsimage(self):
        """Import XSimage and update image collection."""
        # Select and open input file
        in_file_name = open_file_dialog(
            parent=self,
            caption="Import image from file",
            filter="Images (*.tif *.tiff *.jpg *.jpeg *.png);;All files (*)",
        )
        if in_file_name:
            self.print_terminal("in_file_name: " + in_file_name)
            # Select the Xsection
            if self.xsect_coll.get_uids:
                x_section_name = input_combo_dialog(
                    parent=None,
                    title="Xsection",
                    label="Choose Xsection",
                    choice_list=self.xsect_coll.get_names,
                )
            else:
                message_dialog(title="Xsection", message="No Xsection in project")
                return
            if x_section_name:
                x_section_uid = self.xsect_coll.df.loc[
                    self.xsect_coll.df["name"] == x_section_name, "uid"
                ].values[0]
                xs_image2vtk(
                    self=self, in_file_name=in_file_name, x_section_uid=x_section_uid
                )
                self.prop_legend.update_widget(parent=self)

    def import_welldata(self):
        paths = open_files_dialog(
            parent=self, caption="Import well data", filter="XLXS files (*.xlsx)"
        )

        if not paths:
            return

        imported_paths = []
        skipped_paths = []

        for path in paths:
            self.print_terminal("in_file_name: " + path)
            try:
                well2vtk(self, path=path)
                imported_paths.append(path)
            except Exception as exc:
                skipped_paths.append(path)
                self.print_terminal(f"Could not import well file '{path}': {exc}")

        if imported_paths:
            self.prop_legend.update_widget(parent=self)
            self.print_terminal(
                f"Imported {len(imported_paths)} well file(s) successfully."
            )

        if skipped_paths:
            self.print_terminal(f"Failed to import {len(skipped_paths)} well file(s).")

        # loc_attr_list = ['As is','LocationID', 'LocationType', 'Easting', 'Northing', 'GroundLevel', 'FinalDepth', 'Trend', 'Plunge','N.a.']

        # data_attr_list = ['As is','LocationID','DepthTop', 'DepthBase','DepthPoint','GeologyCode','N.a.']

        # ext_filter = "All supported (*.txt *.csv *.xyz *.asc *.las);;Text files (*.txt *.csv *.xyz *.asc);;LAS files (*.las)"

        # locargs = import_dialog(parent=self,default_attr_list=loc_attr_list,ext_filter=ext_filter,caption='Import well location data').args

        # dataargs = import_dialog(parent=self,default_attr_list=data_attr_list,ext_filter=ext_filter,caption='Import well data',multiple=True).args

        # if locargs and dataargs:
        #     in_file_name = [locargs[0],dataargs[0]]
        #     col_names = [locargs[1],dataargs[1]]
        #     index_list = [locargs[3],dataargs[3]]
        #     delimiter = [locargs[4],dataargs[4]]
        #     origin = [locargs[5],dataargs[5]]
        #     # self.print_terminal('in_file_name: ' + in_file_name)
        #     well2vtk(in_file_name=in_file_name, col_names=col_names, usecols=index_list, delimiter=delimiter, self=self, header_row=0)

    def import_SEGY(self):
        # ___________________________________________________________ TO BE REVIEWED AND UPDATED IN MODULE segy2vtk
        """Import SEG-Y data and optionally relink orphaned interpretation entities."""
        self.print_terminal("Importing SEGY seismics file.")
        # Select and open input file
        in_file_name = open_file_dialog(
            parent=self, caption="Import SEGY from file", filter="SEGY (*.sgy *.segy)"
        )
        if in_file_name:
            before_uids = self._get_seismic_image_uids()
            self.print_terminal("in_file_name: " + in_file_name)
            segy2vtk(self=self, in_file_name=in_file_name)
            new_uids = list(self._get_seismic_image_uids() - before_uids)
            if not new_uids:
                return
            new_seismic_uid = new_uids[0]

            old_parent_uid = self._prompt_orphaned_seismic_relink(
                imported_file_name=in_file_name
            )
            if not old_parent_uid:
                return

            updated_uids = self.relink_geological_parent_uid(
                old_parent_uid=old_parent_uid,
                new_parent_uid=new_seismic_uid,
            )
            if updated_uids:
                self.print_terminal(
                    "Linked "
                    + str(len(updated_uids))
                    + " geological entities from missing seismic "
                    + old_parent_uid
                    + " to imported seismic "
                    + new_seismic_uid
                    + "."
                )
            else:
                self.print_terminal("No interpretations were relinked.")

    # Methods used to export entities to other file formats.

    def export_cad(self):
        # ________________________________________________________________ IMPLEMENT GOCAD EXPORT
        """Base method to choose a CAD format for exporting geological entities."""
        cad_format = input_combo_dialog(
            parent=self,
            title="CAD format",
            label="Choose CAD format",
            choice_list=[
                "DXF",
                "GOCAD",
                "GLTF",
                "CESIUM",
                "OBJ",
                "PLY",
                "STL",
                "STL with 1m dilation",
                "LandXML",
            ],
        )
        out_dir_name = save_file_dialog(
            parent=self, caption="Export geological entities as CAD meshes."
        )
        if not out_dir_name:
            return
        self.print_terminal(("Saving CAD surfaces in folder: " + out_dir_name))
        # Create the folder if it does not exist already.
        if not os_path.isdir(out_dir_name):
            os_mkdir(out_dir_name)
        if cad_format == "DXF":
            print("is DXF")
            if not os_path.isdir(f"{out_dir_name}/csv"):
                os_mkdir(f"{out_dir_name}/csv")
            if not os_path.isdir(f"{out_dir_name}/dxf"):
                os_mkdir(f"{out_dir_name}/dxf")
            vtk2dxf(self=self, out_dir_name=out_dir_name)
        elif cad_format == "GOCAD":
            if not self.selected_uids:
                return
            else:
                vtk2gocad(self=self, out_file_name=(out_dir_name + "/gocad_ascii.gp"))
        elif cad_format == "GLTF":
            vtk2gltf(self=self, out_dir_name=out_dir_name)
        elif cad_format == "CESIUM":
            vtk2cesium(self=self, out_dir_name=out_dir_name)
        elif cad_format == "OBJ":
            if not self.selected_uids:
                return
            else:
                vtk2obj(self=self, out_dir_name=out_dir_name)
        elif cad_format == "PLY":
            vtk2ply(self=self, out_dir_name=out_dir_name)
        elif cad_format == "STL":
            vtk2stl(self=self, out_dir_name=out_dir_name)
        elif cad_format == "STL with 1m dilation":
            vtk2stl_dilation(self=self, out_dir_name=out_dir_name, tol=1)
        elif cad_format == "LandXML":
            vtk2lxml(self=self, out_dir_name=out_dir_name)
        else:
            return
        # Save geological legend table to CSV and JSON files.
        self.geol_coll.legend_df.to_csv(
            out_dir_name + "/geol_legend_table.csv", encoding="utf-8", index=False
        )
        self.geol_coll.legend_df.to_json(
            out_dir_name + "/geol_legend_table.json", orient="index"
        )
        # Save others legend table to CSV and JSON files.
        self.others_legend_df.to_csv(
            out_dir_name + "/others_legend_table.csv", encoding="utf-8", index=False
        )
        self.others_legend_df.to_json(
            out_dir_name + "/others_legend_table.json", orient="index"
        )
        # Save x-section table to CSV and JSON files.
        out_cols = list(self.xsect_coll.df.columns)
        out_cols.remove("vtk_plane")
        out_cols.remove("vtk_frame")
        self.xsect_coll.df[out_cols].to_csv(
            out_dir_name + "/xsection_table.csv", encoding="utf-8", index=False
        )
        self.xsect_coll.df[out_cols].to_json(
            out_dir_name + "/xsection_table.json", orient="index"
        )
        # Save geological collection table to CSV and JSON files.
        out_cols = list(self.geol_coll.df.columns)
        out_cols.remove("vtk_obj")
        self.geol_coll.df[out_cols].to_csv(
            out_dir_name + "/geological_table.csv", encoding="utf-8", index=False
        )
        self.geol_coll.df[out_cols].to_json(
            out_dir_name + "/geological_table.json", orient="index"
        )
        # Save DOM collection table to CSV and JSON files.
        out_cols = list(self.dom_coll.df.columns)
        out_cols.remove("vtk_obj")
        self.dom_coll.df[out_cols].to_csv(
            out_dir_name + "/dom_table.csv", encoding="utf-8", index=False
        )
        self.dom_coll.df[out_cols].to_json(
            out_dir_name + "/dom_table.json", orient="index"
        )
        # Save image collection table to CSV and JSON files.
        out_cols = list(self.image_coll.df.columns)
        out_cols.remove("vtk_obj")
        self.image_coll.df[out_cols].to_csv(
            out_dir_name + "/image_table.csv", encoding="utf-8", index=False
        )
        self.image_coll.df[out_cols].to_json(
            out_dir_name + "/image_table.json", orient="index"
        )
        # Save mesh3d collection table to CSV and JSON files.
        out_cols = list(self.mesh3d_coll.df.columns)
        out_cols.remove("vtk_obj")
        self.mesh3d_coll.df[out_cols].to_csv(
            out_dir_name + "/mesh3d_table.csv", encoding="utf-8", index=False
        )
        self.mesh3d_coll.df[out_cols].to_json(
            out_dir_name + "/mesh3d_table.json", orient="index"
        )
        # Save boundary collection table to CSV and JSON files.
        out_cols = list(self.boundary_coll.df.columns)
        out_cols.remove("vtk_obj")
        self.boundary_coll.df[out_cols].to_csv(
            out_dir_name + "/boundary_table.csv", encoding="utf-8", index=False
        )
        self.boundary_coll.df[out_cols].to_json(
            out_dir_name + "/boundary_table.json", orient="index"
        )

        # Save well collection table to CSV and JSON files.
        out_cols = list(self.well_coll.df.columns)
        out_cols.remove("vtk_obj")
        self.well_coll.df[out_cols].to_json(
            out_dir_name + "/well_table.json", orient="index"
        )
        self.well_coll.df[out_cols].to_csv(
            out_dir_name + "/well_table.csv", encoding="utf-8", index=False
        )
        self.print_terminal("All files saved.")

    @uses_selection(valid=None, cross_collection=True)
    def export_vtk(self):
        """Function used to export selected objects (of any collection) as vtk files."""
        uids = tool_uids(self)
        if not uids:
            return
        self.out_dir_name = save_file_dialog(
            parent=self, caption="Select save directory.", directory=True
        )
        for uid in uids:
            collection = entity_collection(self, uid)
            entity = collection.get_uid_vtk_obj(uid)
            if collection.collection_name == "dom_coll":
                temp = vtkPolyData()
                temp.ShallowCopy(entity)  # I hate this
                entity = temp
            pd_writer = vtkXMLPolyDataWriter()
            pd_writer.SetFileName(f"{self.out_dir_name}/{uid}.vtp")
            pd_writer.SetInputData(entity)
            pd_writer.Write()
            if collection.collection_name == "geol_coll":
                border = entity.get_clean_boundary()
                pd_writer = vtkXMLPolyDataWriter()
                pd_writer.SetFileName(f"{self.out_dir_name}/{uid}_border.vtp")
                pd_writer.SetInputData(border)
                pd_writer.Write()
            print(f"exported {uid}")

    # Everything here is very bad, but I am short on time
    @uses_selection(valid={"geol_coll": None})
    def export_csv(self):
        if not self.selected_uids:
            return

        else:
            self.out_dir_name = save_file_dialog(
                parent=self, caption="Select save directory.", directory=True
            )
            # print(self.out_file_name)
            for (
                uid
            ) in (
                self.selected_uids
            ):  #  this could be generalized with a helper function
                if self.shown_table == "tabGeology":
                    entity = self.geol_coll.get_uid_vtk_obj(uid)

                    df = pd_DataFrame()
                    if isinstance(entity, TriSurf):
                        for key in entity.get_field_data_keys():
                            if key == "Normals" or key == "Centers":
                                data = entity.get_field_data(key).reshape(-1, 3)
                            else:
                                data = entity.get_field_data(key)
                            if data.ndim == 1:
                                df[key] = data
                            else:
                                for i in range(data.ndim + 1):
                                    df[f"{key}_{i}"] = data[:, i]

                    else:
                        for key in entity.point_data_keys:
                            data = entity.get_point_data(key)

                            if key == "Normals" and "Dip" not in entity.point_data_keys:
                                df["Direction"] = entity.points_map_dip_direction
                                df["Dip"] = entity.points_map_dip
                            if data.ndim == 1:
                                df[key] = data
                            else:
                                for i in range(data.ndim):
                                    df[f"{key}_{i}"] = data[:, i]

                    df.to_csv(f"{self.out_dir_name}/{uid}.csv")
                else:
                    print("Only geology objects are supported")
