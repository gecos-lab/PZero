"""view_3d.py
PZero© Andrea Bistacchi"""

# General Python imports____
from copy import deepcopy
from shutil import make_archive, rmtree
from uuid import uuid4

# PySide6 imports____
from PySide6.QtGui import QAction
from PySide6.QtWidgets import QMenu

# Numpy imports____
import numpy as np
from numpy import append as np_append
from numpy import array as np_array
from numpy import linspace as np_linspace
from numpy import argmin as np_argmin
from numpy import argmax as np_argmax
from numpy import mean as np_mean
from numpy import asarray as np_asarray
from numpy import linalg as np_linalg
from numpy import max as np_max
from numpy import min as np_min
from numpy import sum as np_sum
from numpy import diff as np_diff
from numpy import zeros as np_zeros
from numpy import vstack as np_vstack
from numpy import empty as np_empty
from numpy import ones as np_ones
from numpy import abs as np_abs
from numpy import count_nonzero as np_count_nonzero
from numpy import cross as np_cross
from numpy import dot as np_dot
from numpy import any as np_any

# VTK imports____
from vtkmodules.util import numpy_support
from vtkmodules.vtkCommonDataModel import vtkSphere
from vtkmodules.vtkFiltersPoints import vtkExtractPoints
from vtk import vtkJSONSceneExporter, vtkAppendPolyData, vtkFeatureEdges

from PySide6.QtWidgets import (
    QMainWindow,
    QMenu,
    QAbstractItemView,
    QDockWidget,
    QSizePolicy,
    QMessageBox,
    QDialog,
    QDialogButtonBox,
    QFormLayout,
    QVBoxLayout,
    QGroupBox,
    QHBoxLayout,
    QLabel,
    QComboBox,
    QCheckBox,
    QSlider,
    QLabel,
    QPushButton,
    QSpinBox,
    QInputDialog,
    QApplication,
    QLineEdit,
    QRadioButton,
    QStackedWidget,
    QWidget,
    QDoubleSpinBox,
    QProgressDialog,
)
import time
from PySide6.QtGui import QAction
from PySide6.QtCore import Qt, QEventLoop
from PySide6.QtCore import Signal as pyqtSignal
from PySide6.QtWidgets import QWidget

# PyVista imports____
from pyvista import plot as pv_plot
import pyvista as pv

# PZero imports____
from .abstract_view_vtk import ViewVTK
from ..helpers.helper_dialogs import (
    save_file_dialog,
    multiple_input_dialog,
    progress_dialog,
)
from ..helpers.helper_functions import best_fitting_plane, gen_frame, freeze_gui_off
from ..helpers.extend_surface import (
    direction_from_trend_plunge,
    extend_geology_entity,
    mean_attitude,
)
from ..properties_manager import _get_collection_property_datasets
from ..collections.geological_collection import GeologicalCollection
from ..entities_factory import PolyData, Attitude, PolyLine, TriSurf, Seismics
from ..two_d_lines import draw_line_3d
from pzero.point_clouds import (
    normals2dd,
    cut_pc,
    decimate_pc,
    segment_pc,
    facets_pc,
    calibration_pc,
    auto_pick,
    thresh_filt,
)


class View3D(ViewVTK):
    """Create 3D view and import UI created with Qt Designer by subclassing base view.
    Parent is the QT object that is launching this one, hence the ProjectWindow() instance in this case.
    """

    def __init__(self, *args, **kwargs):
        super(View3D, self).__init__(*args, **kwargs)

        self.plotter.enable_trackball_style()
        self.plotter.disable_parallel_projection()
        """Rename Base View, Menu and Tool"""
        self.setWindowTitle("3D View")
        self.tog_att = -1  # Attitude picker disabled
        self.trace_method = (
            "trace"  # visualization method for boreholes properties (trace or cylinder)
        )
        self.toggle_bore_geo = -1
        self.toggle_bore_litho = -1

        self.trigger_event = "LeftButtonPressEvent"

        # Track singleton Mesh Slicer dialog instance
        self.mesh_slicer_dialog = None

        # Small epsilon to keep slice planes inside bounds when clamping
        self._slice_edge_epsilon = 1e-6

        # Ensure mesh-slice visuals react to property colormap changes
        try:
            if hasattr(self.parent, "signals") and hasattr(
                self.parent.signals, "prop_legend_cmap_modified"
            ):
                self.parent.signals.prop_legend_cmap_modified.connect(
                    self.update_slices_for_property_change
                )
        except Exception:
            pass

    # ================================  General methods shared by all views - built incrementally =====================

    # def initialize_menu_tools(self):
    #     """This method collects menus and actions in superclasses and then adds custom ones, specific to this view."""
    #     # append code from superclass
    #     super().initialize_menu_tools()

    #     # Remove 2D line drawing from 3D view (use "Draw line (3D mode)" instead)
    #     if hasattr(self, "drawLineButton"):
    #         self.drawLineButton.setEnabled(False)
    #         self.drawLineButton.setVisible(False)
    #         if hasattr(self, "menuCreate"):
    #             self.menuCreate.removeAction(self.drawLineButton)

    #     # Ensure any inherited 3D line action is removed before re-adding it here
    #     if hasattr(self, "drawLine3DButton") and hasattr(self, "menuCreate"):
    #         self.menuCreate.removeAction(self.drawLine3DButton)

    #     # then add new code specific to this class
    #     self.saveHomeView = QAction("Save home view", self)
    #     self.saveHomeView.triggered.connect(self.save_home_view)
    #     self.menuView.insertAction(self.zoomActive, self.saveHomeView)

    #     self.zoomHomeView = QAction("Zoom to home", self)
    #     self.zoomHomeView.triggered.connect(self.zoom_home_view)
    #     self.menuView.insertAction(self.zoomActive, self.zoomHomeView)

    #     # Add 3D-specific line drawing tool that uses point picking
    #     # proper connection to the action
    #     self.drawLine3DButton = QAction("Draw line (3D mode)", self)
    #     self.drawLine3DButton.triggered.connect(lambda: draw_line_3d(self))
    #     self.menuCreate.addAction(self.drawLine3DButton)

    #     self.menuBoreTraceVis = QMenu("Borehole visualization methods", self)

    #     self.actionBoreTrace = QAction("Trace", self)
    #     self.actionBoreTrace.triggered.connect(lambda: self.change_bore_vis("trace"))

    #     self.actionBoreCylinder = QAction("Cylinder", self)
    #     self.actionBoreCylinder.triggered.connect(
    #         lambda: self.change_bore_vis("cylinder")
    #     )

    #     self.actionToggleLithology = QAction("Toggle lithology", self)
    #     self.actionToggleLithology.triggered.connect(
    #         lambda: self.change_bore_vis("litho")
    #     )

    #     self.actionToggleGeology = QAction("Toggle geology", self)
    #     self.actionToggleGeology.triggered.connect(lambda: self.change_bore_vis("geo"))

    #     self.menuBoreTraceVis.addAction(self.actionBoreTrace)
    #     self.menuBoreTraceVis.addAction(self.actionBoreCylinder)
    #     self.menuBoreTraceVis.addAction(self.actionToggleLithology)
    #     self.menuBoreTraceVis.addAction(self.actionToggleGeology)

    #     self.menuView.addMenu(self.menuBoreTraceVis)

    #     self.actionExportGltf = QAction("Export as GLTF", self)
    #     self.actionExportGltf.triggered.connect(self.export_gltf)
    #     self.menuView.addAction(self.actionExportGltf)

    #     self.actionExportHtml = QAction("Export as HTML", self)
    #     self.actionExportHtml.triggered.connect(self.export_html)
    #     self.menuView.addAction(self.actionExportHtml)

    #     self.actionExportObj = QAction("Export as OBJ", self)
    #     self.actionExportObj.triggered.connect(self.export_obj)
    #     self.menuView.addAction(self.actionExportObj)

    #     self.actionExportVtkJSON = QAction("Export as vtkJSON scene", self)
    #     self.actionExportVtkJSON.triggered.connect(self.export_vtkJS)
    #     self.menuView.addAction(self.actionExportVtkJSON)

    # self.menuOrbit = QMenu("Orbit around", self)
    # self.actionOrbitEntity = QAction("Entity", self)
    # self.actionOrbitEntity.triggered.connect(lambda: self.orbit_entity())
    # self.menuOrbit.addAction(self.actionOrbitEntity)
    # self.menuWindow.addMenu(self.menuOrbit)
    #
    # self.actionThresholdf.triggered.connect(lambda: thresh_filt(self))
    # self.actionSurface_densityf.triggered.connect(lambda: self.surf_den_filt())
    # self.actionRoughnessf.triggered.connect(lambda: self.rough_filt())
    # self.actionCurvaturef.triggered.connect(lambda: self.curv_filt())
    # self.actionNormalsf.triggered.connect(lambda: self.norm_filt())
    # self.actionManualBoth.triggered.connect(lambda: cut_pc(self))
    # self.actionManualInner.triggered.connect(lambda: cut_pc(self, "inner"))
    # self.actionManualOuter.triggered.connect(lambda: cut_pc(self, "outer"))
    #
    # self.actionCalibration.triggered.connect(lambda: calibration_pc(self))
    # self.actionManual_picking.triggered.connect(lambda: self.act_att())
    # self.actionSegment.triggered.connect(lambda: segment_pc(self))
    # self.actionPick.triggered.connect(lambda: auto_pick(self))
    # self.actionFacets.triggered.connect(lambda: facets_pc(self))
    #
    # # self.actionCalculate_normals.triggered.connect(lambda: self.normalGeometry())
    # self.actionNormals_to_DDR.triggered.connect(lambda: normals2dd(self))
    #
    # self.showOct = QAction("Show octree structure", self)
    # self.showOct.triggered.connect(self.show_octree)
    # self.menuBaseView.addAction(self.showOct)
    # self.toolBarBase.addAction(self.showOct)

    def toggle_property(self, collection_name=None, uid=None, prop_text=None):
        """Extend base property toggle to keep Mesh Slicer slices in sync."""
        super().toggle_property(
            collection_name=collection_name, uid=uid, prop_text=prop_text
        )
        # Rebuild any active slice actors for this entity with the newly selected property.
        self.on_property_toggled(
            collection_name=collection_name, uid=uid, prop_text=prop_text
        )

    def _get_component_scalar_array(self, dataset=None, property_name=None):
        if dataset is None or not isinstance(property_name, str):
            return None
        if not property_name.endswith("]") or "[" not in property_name:
            return None
        try:
            pos = property_name.rindex("[")
            base_name = property_name[:pos]
            component_idx = int(property_name[pos + 1 : -1])
        except ValueError:
            return None

        for data_store_name in ("point_data", "cell_data", "field_data"):
            try:
                data_store = getattr(dataset, data_store_name)
                if base_name not in data_store:
                    continue
                values = data_store[base_name]
                if values is None:
                    return None
                if getattr(values, "ndim", 1) == 1:
                    return values if component_idx == 0 else None
                if values.shape[-1] <= component_idx:
                    return None
                return values[..., component_idx].reshape(-1)
            except Exception:
                continue
        return None

    def _resolve_slice_actor_style(
        self, slice_data=None, prop_text=None, main_uid=None
    ):
        scalar_array = None
        cmap = None
        clim = None
        color_RGB = None

        if not prop_text or prop_text == "none":
            color_RGB = self._legend_color_for_uid(main_uid)
            return scalar_array, cmap, clim, color_RGB

        if prop_text in ["X", "Y", "Z"]:
            idx = {"X": 0, "Y": 1, "Z": 2}[prop_text]
            scalar_array = slice_data.points[:, idx]
        else:
            component_array = self._get_component_scalar_array(
                dataset=slice_data, property_name=prop_text
            )
            if component_array is not None:
                scalar_array = component_array
            elif prop_text in slice_data.array_names:
                scalar_array = prop_text

        if scalar_array is None:
            color_RGB = self._legend_color_for_uid(main_uid)
            return scalar_array, cmap, clim, color_RGB

        # Slice movement does not change the project-wide scalar range. Avoid
        # scanning entire seismic volumes again for every slider/widget event.
        legend = self.parent.prop_legend_df
        row = legend.loc[legend["property_name"] == prop_text]
        signature = (
            tuple(row.astype(str).to_numpy().ravel()),
            tuple(
                (str(dataset.__this__), dataset.GetMTime())
                for dataset in _get_collection_property_datasets(self.parent)
            ),
        )
        if not hasattr(self, "_slicer_style_cache"):
            self._slicer_style_cache = {}
        cached = self._slicer_style_cache.get(prop_text)
        if cached is None or cached[0] != signature:
            settings = self._get_property_render_settings(property_name=prop_text)
            self._slicer_style_cache[prop_text] = (signature, settings)
        else:
            settings = cached[1]
        cmap = settings.get("cmap")
        clim = settings.get("clim")
        return scalar_array, cmap, clim, color_RGB

    def _update_slicer_actor(self, slice_uid, slice_data, prop_text, main_uid):
        """Replace slice geometry without losing its scalar selection or colours."""
        scalars, cmap, clim, color = self._resolve_slice_actor_style(
            slice_data=slice_data, prop_text=prop_text, main_uid=main_uid
        )
        actor = self.slice_actors.get(slice_uid)
        if actor is None:
            actor = self.plotter.add_mesh(
                slice_data,
                name=slice_uid,
                scalars=scalars,
                cmap=cmap,
                clim=clim,
                color=color,
                show_scalar_bar=False,
                interpolate_before_map=True,
                reset_camera=False,
                render=False,
            )
            self.slice_actors[slice_uid] = actor
        else:
            mapper = actor.mapper
            mapper.dataset = slice_data
            if scalars is None:
                mapper.scalar_visibility = False
                if color is not None:
                    actor.prop.color = color
            else:
                values = (
                    slice_data.get_array(scalars, preference="point")
                    if isinstance(scalars, str)
                    else scalars
                )
                # Rebind component/coordinate arrays as well as named arrays.
                # SetInputData alone drops the array selected by the old mapper.
                mapper.set_scalars(values, scalars_name=prop_text, cmap=cmap, clim=clim)
                mapper.scalar_visibility = True
            mapper.Update()
        return actor

    # Called by View3D.toggle_property after main actor's property changes via tree combo
    def on_property_toggled(self, collection_name=None, uid=None, prop_text=None):
        try:
            # Find the entity label used in the slicer combo for this uid
            collection = getattr(self.parent, collection_name)
            entity_name = collection.get_uid_name(uid)
            # Prepend prefix as used in the slicer (e.g., "Image: <name>")
            prefix_map = {
                "mesh3d_coll": "Mesh",
                "geol_coll": "Geological",
                "xsect_coll": "Cross-section",
                "boundary_coll": "Boundary",
                "dom_coll": "DOM",
                "image_coll": "Image",
                "well_coll": "Well",
                "fluid_coll": "Fluid",
                "backgrnd_coll": "Background",
            }
            prefix = prefix_map.get(collection_name, None)
            labeled_name = f"{prefix}: {entity_name}" if prefix else entity_name

            # Persist property for this entity (used by slice updates)
            if not hasattr(self, "slice_prop_by_entity"):
                self.slice_prop_by_entity = {}
            self.slice_prop_by_entity[labeled_name] = prop_text

            # Update any existing slices for this entity immediately (single-slice axes)
            for axis in ["X", "Y", "Z"]:
                slice_uid = f"{labeled_name}_{axis}"
                if hasattr(self, "slice_actors") and slice_uid in self.slice_actors:
                    self._rebuild_slice_actor(
                        labeled_name, axis, enforced_prop=prop_text
                    )
            # Update any existing grid slices for this entity (multi-slice)
            if hasattr(self, "slice_actors"):
                for sid in [
                    uid_
                    for uid_ in list(self.slice_actors.keys())
                    if uid_.startswith(f"{labeled_name}_") and "_grid_" in uid_
                ]:
                    self._rebuild_grid_slice_actor(sid, enforced_prop=prop_text)
            # Render once after updates
            if hasattr(self, "plotter"):
                self.plotter.render()
        except Exception:
            pass

    def _rebuild_slice_actor(self, labeled_name, axis, enforced_prop=None):
        try:
            if not hasattr(self, "slice_actors"):
                return
            slice_uid = f"{labeled_name}_{axis}"
            if slice_uid not in self.slice_actors:
                return
            actor = self.slice_actors[slice_uid]
            entity = self.get_entity_by_name(labeled_name)
            if entity is None:
                return
            pv_entity = pv.wrap(entity)
            slice_data = None

            # Reuse current slice geometry if available. This avoids axis-specific
            # positioning issues (especially W/Z when vertical exaggeration is active).
            try:
                mapper = actor.GetMapper()
                if mapper is not None and mapper.GetInput() is not None:
                    slice_data = pv.wrap(mapper.GetInput())
            except Exception:
                slice_data = None

            # Fallback: reconstruct slice geometry from actor center.
            if slice_data is None or slice_data.n_points <= 0:
                norm = self._normalized_slicer_position_from_point(
                    dataset=pv_entity,
                    slice_type=axis,
                    point=actor.GetCenter(),
                    display_coordinates=True,
                )
                slice_data, _plane_info = self._extract_slice_data_for_slicer(
                    dataset=pv_entity,
                    slice_type=axis,
                    normalized_position=norm,
                )

            if slice_data is None or slice_data.n_points <= 0:
                return
            # Resolve property
            main_uid = self.get_entity_uid_by_name(labeled_name)
            prop_text = enforced_prop
            if prop_text is None:
                if (
                    hasattr(self, "slice_prop_by_entity")
                    and labeled_name in self.slice_prop_by_entity
                ):
                    prop_text = self.slice_prop_by_entity[labeled_name]
                elif main_uid is not None:
                    prop_text = self.actors_df.loc[
                        self.actors_df["uid"] == main_uid, "show_property"
                    ].values[0]
            # Style
            vis = actor.GetVisibility()
            self._update_slicer_actor(slice_uid, slice_data, prop_text, main_uid)
            self.slice_actors[slice_uid].SetVisibility(vis)
        except Exception:
            pass

    @staticmethod
    def _slice_axis_index(slice_type):
        return {"X": 0, "Y": 1, "Z": 2}.get(slice_type, 0)

    def _get_structured_slicer_affine(self, dataset):
        """
        Return affine axis vectors for structured datasets so slicer planes follow
        the dataset I/J/K orientation rather than raw world X/Y/Z bounds.
        """
        try:
            vtk_obj = dataset
            if (
                vtk_obj is None
                or not hasattr(vtk_obj, "GetDimensions")
                or not hasattr(vtk_obj, "GetPoint")
            ):
                return None

            dimensions = [0, 0, 0]
            vtk_obj.GetDimensions(dimensions)
            dims = tuple(int(v) for v in dimensions)
            if len(dims) != 3 or any(v <= 0 for v in dims):
                return None

            origin = np.array(vtk_obj.GetPoint(0), dtype=float)
            a0 = (
                np.array(vtk_obj.GetPoint(1), dtype=float) - origin
                if dims[0] > 1
                else np.array([1.0, 0.0, 0.0], dtype=float)
            )
            a1 = (
                np.array(vtk_obj.GetPoint(dims[0]), dtype=float) - origin
                if dims[1] > 1
                else np.array([0.0, 1.0, 0.0], dtype=float)
            )
            a2 = (
                np.array(vtk_obj.GetPoint(dims[0] * dims[1]), dtype=float) - origin
                if dims[2] > 1
                else np.array([0.0, 0.0, 1.0], dtype=float)
            )

            matrix = np.column_stack([a0, a1, a2])
            if np.linalg.matrix_rank(matrix) < 3:
                return None

            return {
                "origin": origin,
                "axes": (a0, a1, a2),
                "dims": dims,
                "matrix": matrix,
                "inverse": np.linalg.pinv(matrix),
            }
        except Exception:
            return None

    def _structured_slice_index(
        self, dims, slice_type, normalized_position, interior=False
    ):
        axis_idx = self._slice_axis_index(slice_type)
        axis_dim = int(dims[axis_idx]) if dims and len(dims) > axis_idx else 0
        if axis_dim <= 1:
            return 0

        try:
            t = float(normalized_position)
        except Exception:
            t = 0.5
        t = max(0.0, min(1.0, t))

        idx = int(t * (axis_dim - 1))
        if interior and axis_dim > 2:
            idx = max(1, min(axis_dim - 2, idx))
        else:
            idx = max(0, min(axis_dim - 1, idx))
        return idx

    @staticmethod
    def _project_points_to_plane(points, center, normal):
        pts = np.asarray(points, dtype=np.float64)
        ctr = np.asarray(center, dtype=np.float64)
        nrm = np.asarray(normal, dtype=np.float64)
        n_norm = float(np.linalg.norm(nrm))
        if n_norm == 0.0:
            return pts
        nrm = nrm / n_norm
        d = np.dot(pts - ctr, nrm)
        return pts - d[:, None] * nrm[None, :]

    def _slice_plane_from_dataset(
        self,
        dataset,
        slice_type,
        normalized_position=None,
        slice_index=None,
    ):
        """
        Build the slicer plane in world coordinates.

        Structured datasets use their affine I/J/K axes so rotated voxets are sliced
        along their true orientation.
        """
        affine = self._get_structured_slicer_affine(dataset)
        if affine is not None:
            origin = affine["origin"]
            a0, a1, a2 = affine["axes"]
            dims = affine["dims"]
            if slice_index is None:
                slice_index = self._structured_slice_index(
                    dims=dims,
                    slice_type=slice_type,
                    normalized_position=normalized_position,
                )

            if slice_type == "X":
                base = origin + slice_index * a0
                row_vec = a1
                col_vec = a2
                center = (
                    base
                    + 0.5 * max(dims[1] - 1, 0) * row_vec
                    + 0.5 * max(dims[2] - 1, 0) * col_vec
                )
            elif slice_type == "Y":
                base = origin + slice_index * a1
                row_vec = a0
                col_vec = a2
                center = (
                    base
                    + 0.5 * max(dims[0] - 1, 0) * row_vec
                    + 0.5 * max(dims[2] - 1, 0) * col_vec
                )
            else:
                base = origin + slice_index * a2
                row_vec = a0
                col_vec = a1
                center = (
                    base
                    + 0.5 * max(dims[0] - 1, 0) * row_vec
                    + 0.5 * max(dims[1] - 1, 0) * col_vec
                )

            normal = np.cross(row_vec, col_vec)
            n_norm = float(np.linalg.norm(normal))
            if n_norm > 0.0:
                normal = normal / n_norm

            return {
                "center": center,
                "normal": normal,
                "row_vec": row_vec,
                "col_vec": col_vec,
                "dims": dims,
                "index": slice_index,
                "affine": affine,
            }

        try:
            pv_entity = dataset if isinstance(dataset, pv.DataSet) else pv.wrap(dataset)
            bounds = pv_entity.bounds
        except Exception:
            return None

        try:
            t = float(normalized_position)
        except Exception:
            t = 0.5
        t = max(0.0, min(1.0, t))

        if slice_type == "X":
            center = np.array(
                [
                    bounds[0] + t * (bounds[1] - bounds[0]),
                    0.5 * (bounds[2] + bounds[3]),
                    0.5 * (bounds[4] + bounds[5]),
                ],
                dtype=float,
            )
            normal = np.array([1.0, 0.0, 0.0], dtype=float)
        elif slice_type == "Y":
            center = np.array(
                [
                    0.5 * (bounds[0] + bounds[1]),
                    bounds[2] + t * (bounds[3] - bounds[2]),
                    0.5 * (bounds[4] + bounds[5]),
                ],
                dtype=float,
            )
            normal = np.array([0.0, 1.0, 0.0], dtype=float)
        else:
            center = np.array(
                [
                    0.5 * (bounds[0] + bounds[1]),
                    0.5 * (bounds[2] + bounds[3]),
                    bounds[4] + t * (bounds[5] - bounds[4]),
                ],
                dtype=float,
            )
            normal = np.array([0.0, 0.0, 1.0], dtype=float)

        return {
            "center": center,
            "normal": normal,
            "dims": None,
            "index": None,
            "affine": None,
        }

    def _normalized_slicer_position_from_point(
        self,
        dataset,
        slice_type,
        point,
        display_coordinates=False,
    ):
        try:
            p = np.asarray(point, dtype=float).copy()
        except Exception:
            return 0.5

        if display_coordinates:
            v_exag = getattr(self, "v_exaggeration", 1.0)
            if v_exag not in [0, 1.0, None]:
                p[2] = p[2] / v_exag

        affine = self._get_structured_slicer_affine(dataset)
        axis_idx = self._slice_axis_index(slice_type)
        if affine is not None:
            try:
                ijk = affine["inverse"].dot(p - affine["origin"])
                axis_dim = int(affine["dims"][axis_idx])
                if axis_dim <= 1:
                    return 0.0
                return max(0.0, min(1.0, float(ijk[axis_idx]) / max(axis_dim - 1, 1)))
            except Exception:
                pass

        try:
            pv_entity = dataset if isinstance(dataset, pv.DataSet) else pv.wrap(dataset)
            bounds = pv_entity.bounds
            if slice_type == "X" and bounds[1] > bounds[0]:
                return max(
                    0.0, min(1.0, float((p[0] - bounds[0]) / (bounds[1] - bounds[0])))
                )
            if slice_type == "Y" and bounds[3] > bounds[2]:
                return max(
                    0.0, min(1.0, float((p[1] - bounds[2]) / (bounds[3] - bounds[2])))
                )
            if slice_type == "Z" and bounds[5] > bounds[4]:
                return max(
                    0.0, min(1.0, float((p[2] - bounds[4]) / (bounds[5] - bounds[4])))
                )
        except Exception:
            pass

        return 0.5

    def _extract_structured_subset_slice(self, pv_entity, slice_type, slice_index):
        dims = pv_entity.dimensions
        if slice_type == "X":
            subset = pv_entity.extract_subset(
                [slice_index, slice_index, 0, dims[1] - 1, 0, dims[2] - 1]
            )
        elif slice_type == "Y":
            subset = pv_entity.extract_subset(
                [0, dims[0] - 1, slice_index, slice_index, 0, dims[2] - 1]
            )
        else:
            subset = pv_entity.extract_subset(
                [0, dims[0] - 1, 0, dims[1] - 1, slice_index, slice_index]
            )
        return subset.extract_surface() if subset.n_points > 0 else subset

    def _build_affine_image_slice_surface(
        self, pv_entity, slice_type, slice_index, affine
    ):
        """
        Build slice geometry explicitly from the image affine instead of trusting
        `extract_subset()` geometry for oriented image data.

        On the current VTK/PyVista stack, oriented `vtkImageData` subset geometry can
        end up translated in-plane even when the normal is correct. Constructing the
        slice from the voxet's own affine grid keeps the slice exactly on the displayed
        voxet position.
        """
        if affine is None:
            return None

        origin = affine["origin"]
        a0, a1, a2 = affine["axes"]
        nx, ny, nz = affine["dims"]

        if slice_type == "X":
            rows, cols = ny, nz
        elif slice_type == "Y":
            rows, cols = nx, nz
        else:
            rows, cols = nx, ny
        if rows <= 0 or cols <= 0:
            return None

        # Vectorize the same row-major indexing; large seismic slices can contain
        # hundreds of thousands of vertices, making Python loops very expensive.
        row, col = np.indices((rows, cols)).reshape(2, -1)
        indices = np.empty((row.size, 3), dtype=np.int64)
        axis = self._slice_axis_index(slice_type)
        indices[:, axis] = slice_index
        other_axes = [index for index in range(3) if index != axis]
        indices[:, other_axes[0]] = row
        indices[:, other_axes[1]] = col
        points = origin + indices @ np.column_stack((a0, a1, a2)).T
        point_ids = indices @ np.asarray([1, nx, nx * ny], dtype=np.int64)

        if rows > 1 and cols > 1:
            p0 = (np.arange(rows - 1)[:, None] * cols + np.arange(cols - 1)).ravel()
            faces = np.column_stack(
                (np.full(p0.size, 4), p0, p0 + 1, p0 + cols + 1, p0 + cols)
            )
            slice_surface = pv.PolyData(points, faces.ravel())
        else:
            slice_surface = pv.PolyData(points)

        try:
            for array_name in list(pv_entity.point_data.keys()):
                array_values = np.asarray(pv_entity.point_data[array_name])[point_ids]
                slice_surface.point_data[array_name] = array_values
            active_name = pv_entity.active_scalars_name
            if active_name and active_name in slice_surface.point_data:
                slice_surface.set_active_scalars(active_name)
        except Exception:
            pass

        return slice_surface

    def _extract_slice_data_for_slicer(
        self,
        dataset,
        slice_type,
        normalized_position,
        nudge_inside=True,
    ):
        """
        Extract one slicer plane from any supported dataset.

        For structured datasets we preserve the exact I/J/K slice index and then
        project the extracted geometry back onto the true oriented plane so rotated
        voxets do not fall back to axis-aligned slicing.
        """
        pv_entity = dataset if isinstance(dataset, pv.DataSet) else pv.wrap(dataset)
        affine = self._get_structured_slicer_affine(pv_entity)
        axis_idx = self._slice_axis_index(slice_type)
        slice_data = None
        plane_info = None

        if affine is not None and isinstance(pv_entity, pv.ImageData):
            idx = self._structured_slice_index(
                dims=affine["dims"],
                slice_type=slice_type,
                normalized_position=normalized_position,
            )
            plane_info = self._slice_plane_from_dataset(
                pv_entity,
                slice_type=slice_type,
                slice_index=idx,
            )
            slice_data = self._build_affine_image_slice_surface(
                pv_entity=pv_entity,
                slice_type=slice_type,
                slice_index=idx,
                affine=affine,
            )

            if (
                (slice_data is None or slice_data.n_points <= 0)
                and nudge_inside
                and affine["dims"][axis_idx] > 2
            ):
                idx = self._structured_slice_index(
                    dims=affine["dims"],
                    slice_type=slice_type,
                    normalized_position=normalized_position,
                    interior=True,
                )
                plane_info = self._slice_plane_from_dataset(
                    pv_entity,
                    slice_type=slice_type,
                    slice_index=idx,
                )
                slice_data = self._build_affine_image_slice_surface(
                    pv_entity=pv_entity,
                    slice_type=slice_type,
                    slice_index=idx,
                    affine=affine,
                )

            if slice_data is not None and slice_data.n_points > 0:
                return slice_data, plane_info

        if affine is not None and affine["dims"][axis_idx] > 1:
            idx = self._structured_slice_index(
                dims=affine["dims"],
                slice_type=slice_type,
                normalized_position=normalized_position,
            )
            plane_info = self._slice_plane_from_dataset(
                pv_entity,
                slice_type=slice_type,
                slice_index=idx,
            )
            try:
                slice_data = self._extract_structured_subset_slice(
                    pv_entity=pv_entity,
                    slice_type=slice_type,
                    slice_index=idx,
                )
            except Exception:
                slice_data = None

            if (
                (slice_data is None or slice_data.n_points <= 0)
                and nudge_inside
                and affine["dims"][axis_idx] > 2
            ):
                idx = self._structured_slice_index(
                    dims=affine["dims"],
                    slice_type=slice_type,
                    normalized_position=normalized_position,
                    interior=True,
                )
                plane_info = self._slice_plane_from_dataset(
                    pv_entity,
                    slice_type=slice_type,
                    slice_index=idx,
                )
                try:
                    slice_data = self._extract_structured_subset_slice(
                        pv_entity=pv_entity,
                        slice_type=slice_type,
                        slice_index=idx,
                    )
                except Exception:
                    slice_data = None

            if (
                slice_data is not None
                and slice_data.n_points > 0
                and plane_info is not None
            ):
                try:
                    slice_data.points = self._project_points_to_plane(
                        slice_data.points,
                        plane_info["center"],
                        plane_info["normal"],
                    )
                except Exception:
                    pass
                return slice_data, plane_info

        plane_info = self._slice_plane_from_dataset(
            pv_entity,
            slice_type=slice_type,
            normalized_position=normalized_position,
        )
        if plane_info is None:
            return None, None

        try:
            slice_data = pv_entity.slice(
                normal=plane_info["normal"],
                origin=plane_info["center"],
            )
        except Exception:
            slice_data = None

        if (
            slice_data is not None
            and slice_data.n_points > 0
            and plane_info is not None
        ):
            try:
                slice_data.points = self._project_points_to_plane(
                    slice_data.points,
                    plane_info["center"],
                    plane_info["normal"],
                )
            except Exception:
                pass
        return slice_data, plane_info

    def _rebuild_grid_slice_actor(self, slice_uid, enforced_prop=None):
        try:
            if not hasattr(self, "slice_actors") or slice_uid not in self.slice_actors:
                return
            # Parse entity and axis from uid pattern: <entity_name>_<X|Y|Z>_grid_<n>
            if "_grid_" not in slice_uid:
                return
            before, _, _ = slice_uid.rpartition("_grid_")
            entity_name, _, axis = before.rpartition("_")
            actor = self.slice_actors[slice_uid]
            entity = self.get_entity_by_name(entity_name)
            if entity is None:
                return
            pv_entity = pv.wrap(entity)
            slice_data = None

            # Reuse existing grid-slice geometry when possible.
            try:
                mapper = actor.GetMapper()
                if mapper is not None and mapper.GetInput() is not None:
                    slice_data = pv.wrap(mapper.GetInput())
            except Exception:
                slice_data = None

            # Fallback: reconstruct from actor center.
            if slice_data is None or slice_data.n_points <= 0:
                norm = self._normalized_slicer_position_from_point(
                    dataset=pv_entity,
                    slice_type=axis,
                    point=actor.GetCenter(),
                    display_coordinates=True,
                )
                slice_data, _plane_info = self._extract_slice_data_for_slicer(
                    dataset=pv_entity,
                    slice_type=axis,
                    normalized_position=norm,
                )

            if slice_data is None or slice_data.n_points <= 0:
                return
            # Determine prop
            main_uid = self.get_entity_uid_by_name(entity_name)
            prop_text = enforced_prop
            if prop_text is None:
                if (
                    hasattr(self, "slice_prop_by_entity")
                    and entity_name in self.slice_prop_by_entity
                ):
                    prop_text = self.slice_prop_by_entity[entity_name]
                elif main_uid is not None:
                    prop_text = self.actors_df.loc[
                        self.actors_df["uid"] == main_uid, "show_property"
                    ].values[0]
            vis = actor.GetVisibility()
            self._update_slicer_actor(slice_uid, slice_data, prop_text, main_uid)
            self.slice_actors[slice_uid].SetVisibility(vis)
        except Exception:
            pass

    # ================================  Methods required by ViewVTK(), (re-)implemented here ==========================

    def set_orientation_widget(self):
        # The oreintation widget can be turned off and on again, e.g. to export a scene, with:
        # self.plotter.clear_camera_widgets()
        # self.plotter.add_camera_orientation_widget()
        self.plotter.add_camera_orientation_widget()

    def show_qt_canvas(self):
        """Show the Qt Window. Reimplements the base method in ViewVTK()."""
        self.show()
        self.init_zoom = self.plotter.camera.distance
        # self.picker = self.plotter.enable_mesh_picking(callback= self.pkd_mesh,show_message=False)

    def vert_exag(self):
        """Override parent's vertical exaggeration to store value and refresh plane widgets."""
        from ..helpers.helper_dialogs import input_one_value_dialog

        # Get current scale value as default
        current_scale = 1.0
        if hasattr(self, "v_exaggeration"):
            current_scale = self.v_exaggeration
        elif self.plotter.scale is not None and len(self.plotter.scale) >= 3:
            current_scale = self.plotter.scale[2]

        exag_value = input_one_value_dialog(
            parent=self,
            title="Vertical exaggeration options",
            label="Set vertical exaggeration",
            default_value=current_scale,
        )

        if exag_value is None:
            return

        # Store the exaggeration value for plane widgets to use
        self.v_exaggeration = exag_value

        # Apply the scale to the plotter
        self.plotter.set_scale(zscale=exag_value)

        # Refresh plane widgets if mesh slicer is open with manipulation enabled
        self._refresh_plane_widgets_for_exaggeration()

        self.plotter.render()

    def _refresh_plane_widgets_for_exaggeration(self):
        """Refresh plane widgets when vertical exaggeration changes."""
        # Check if mesh slicer dialog is open
        if not hasattr(self, "mesh_slicer_dialog") or self.mesh_slicer_dialog is None:
            return

        try:
            dialog = self.mesh_slicer_dialog
            if not dialog.isVisible():
                return

            # Find the enable manipulation checkbox
            for checkbox in dialog.findChildren(QCheckBox):
                if (
                    checkbox.text() == "Enable Direct Manipulation"
                    and checkbox.isChecked()
                ):
                    # Refresh the active mode, including multi-slice widgets.
                    checkbox.setChecked(False)
                    checkbox.setChecked(True)

        except Exception as e:
            print(f"Error refreshing plane widgets: {e}")

    # ================================  Methods specific to 3D views ==================================================

    def end_pick(self, pos):
        """Function used to disable actor picking. Due to some slight difference,
        must be reimplemented in subclasses.
        Do not use @freeze_gui_onoff here, that is used at a higher level."""
        # Remove the selector observer
        self._remove_actor_pick_observer()
        # Remove the right click observer
        self.plotter.untrack_click_position(side="right")
        # Remove the left click observer
        self.plotter.untrack_click_position(side="left")

        # Specific to View3D() implementation.
        self.plotter.enable_trackball_style()
        # Closing settings
        self.plotter.reset_key_events()
        # self.enable_actions()
        freeze_gui_off(self)

    def orbit_entity(self):
        uid_list = self.actors_df["uid"].to_list()

        in_dict = {
            "uid": ["Actor uid", uid_list],
            "up_x": ["Orbital plane (Nx)", 0.0],
            "up_y": ["Orbital plane (Ny)", 0.0],
            "up_z": ["Orbital plane (Nz)", 1.0],
            "fac": ["Zoom factor", 1.0],
            "ele": ["Elevation above surface", 0],
            "fps": ["Fps", 60],
            "length": ["Movie length [sec]:", 60],
            "name": ["gif name", "test"],
        }

        opt_dict = multiple_input_dialog(
            title="Orbiting options", input_dict=in_dict, return_widget=False
        )
        if opt_dict is None:
            return

        uid = opt_dict["uid"]
        # entity = self.actors_df.loc[self.actors_df["uid"] == uid, "actor"].values[0]
        entity = self.get_actor_by_uid(uid)

        focus = entity.GetCenter()
        view_up = [
            float(opt_dict["up_x"]),
            float(opt_dict["up_y"]),
            float(opt_dict["up_z"]),
        ]
        factor = float(opt_dict["fac"])

        # time = int(opt_dict['length']/60)

        # print(factor)

        off_screen_plot = pv_plot(off_screen=True)
        # off_screen_plot.set_background('Green')

        # visible_actors = self.actors_df.loc[
        #     self.actors_df["show"] == True, "actor"
        # ].values
        # for actor in visible_actors:
        #     off_screen_plot.add_actor(actor)
        for uid in self.shown_uids:
            off_screen_plot.add_actor(self.get_actor_by_uid(uid))

        # off_screen_plot.show(auto_close=False)
        n_points = int(opt_dict["fps"] * opt_dict["length"])
        path = off_screen_plot.generate_orbital_path(
            n_points=n_points,
            factor=factor,
            viewup=view_up,
            shift=float(opt_dict["ele"]),
        )

        # off_screen_plot.store_image = True
        # off_screen_plot.open_gif(f'{opt_dict["name"]}.gif')

        points = path.points
        off_screen_plot.set_focus(focus)
        off_screen_plot.set_viewup(view_up)
        images = []
        prgs = progress_dialog(
            max_value=n_points,
            title_txt="Writing gif",
            label_txt="Saving frames",
            parent=self,
        )
        # print('Creating gif')
        for point in range(n_points):
            # print(f'{point}/{n_points}',end='\r')
            off_screen_plot.set_position(points[point])

            # off_screen_plot.write_frame()
            img = off_screen_plot.screenshot(transparent_background=True)
            images.append(gen_frame(img))
            prgs.add_one()
        duration = 1000 / opt_dict["fps"]
        images[0].save(
            f'{opt_dict["name"]}.gif',
            save_all=True,
            append_images=images,
            loop=0,
            duration=duration,
            disposal=2,
        )
        # off_screen_plot.orbit_on_path(path=path,focus=focus, write_frames=True,progress_bar=True,threaded=False)
        # off_screen_plot.close()

    def act_att(self):
        """Used to activate pkd_point, which returns data from picking on point clouds."""
        print("start picking")
        if self.tog_att == -1:
            input_dict = {
                "name": ["Set name: ", "Set_0"],
                "role": [
                    "Role: ",
                    self.parent.geol_coll.valid_roles,
                ],
            }
            set_opt = multiple_input_dialog(
                title="Create measure set", input_dict=input_dict
            )
            if set_opt is None:
                return
            self.plotter.enable_point_picking(
                callback=lambda mesh, pid: self.pkd_point(mesh, pid, set_opt),
                show_message=False,
                color="yellow",
                use_mesh=True,
            )
            self.tog_att *= -1
            self.print_terminal("Picking enabled")
        else:
            self.plotter.disable_picking()
            self.tog_att *= -1
            self.print_terminal("Picking disabled")

    def pkd_point(self, mesh, pid, set_opt):
        """Used by  pkd_point, which returns data from picking on point clouds."""
        obj = mesh

        sph_r = 0.2  # radius of the selection sphere
        center = mesh.points[pid]

        sphere = vtkSphere()
        sphere.SetCenter(center)
        sphere.SetRadius(sph_r)

        extr = vtkExtractPoints()

        extr.SetImplicitFunction(sphere)
        extr.SetInputData(obj)
        extr.ExtractInsideOn()
        extr.Update()
        #  We could try to do this with vtkPCANormalEstimation
        points = numpy_support.vtk_to_numpy(extr.GetOutput().GetPoints().GetData())
        plane_c, plane_n = best_fitting_plane(points)

        if plane_n[2] > 0:  # If Z is positive flip the normals
            plane_n *= -1

        if set_opt["name"] in self.parent.geol_coll.df["name"].values:
            uid = self.parent.geol_coll.get_name_uid(set_opt["name"])
            old_vtk_obj = self.parent.geol_coll.get_uid_vtk_obj(uid)

            old_vtk_obj.append_point(point_vector=plane_c)
            old_plane_n = old_vtk_obj.get_point_data("Normals")
            old_plane_n = np_append(old_plane_n, plane_n).reshape(-1, 3)
            old_vtk_obj.set_point_data("Normals", old_plane_n)
            old_vtk_obj.auto_cells()
            self.parent.geol_coll.replace_vtk(uid, old_vtk_obj)
        else:
            att_point = Attitude()

            att_point.append_point(point_vector=plane_c)
            att_point.auto_cells()

            att_point.init_point_data(data_key="Normals", dimension=3)

            att_point.set_point_data(data_key="Normals", attribute_matrix=plane_n)

            properties_name = att_point.point_data_keys
            properties_components = [
                att_point.get_point_data_shape(i)[1] for i in properties_name
            ]

            curr_obj_dict = deepcopy(self.parent.geol_coll.entity_dict)
            curr_obj_dict["uid"] = str(uuid4())
            curr_obj_dict["name"] = set_opt["name"]
            curr_obj_dict["role"] = set_opt["role"]
            curr_obj_dict["topology"] = "VertexSet"
            curr_obj_dict["feature"] = set_opt["name"]
            curr_obj_dict["properties_names"] = properties_name
            curr_obj_dict["properties_components"] = properties_components
            curr_obj_dict["vtk_obj"] = att_point
            # Add to entity collection.
            self.parent.geol_coll.add_entity_from_dict(entity_dict=curr_obj_dict)

            del extr
            del sphere

    def plot_PC_3D(
        self,
        uid=None,
        plot_entity=None,
        visible=None,
        color_RGB=None,
        show_property=None,
        color_bar_range=None,
        show_property_title=None,
        plot_rgb_option=None,
        point_size=1.0,
        points_as_spheres=True,
        opacity=1.0,
    ):
        # Plot the point cloud
        if not self.actors_df.empty:
            """This stores the camera position before redrawing the actor.
            Added to avoid a bug that sometimes sends the scene to a very distant place.
            Could be used as a basis to implement saved views widgets, synced 3D views, etc.
            The is is needed to avoid sending the camera to the origin that is the
            default position before any mesh is plotted."""
            camera_position = self.plotter.camera_position
        if show_property is not None and plot_rgb_option is None:
            show_property_cmap, color_bar_range = self._resolve_scalar_range_and_cmap(
                property_name=show_property_title, color_bar_range=color_bar_range
            )
        else:
            show_property_cmap = None
        this_actor = self.plotter.add_points(
            plot_entity,
            name=uid,
            style="points",
            point_size=point_size,
            render_points_as_spheres=points_as_spheres,
            color=color_RGB,
            scalars=show_property,
            n_colors=256,
            clim=color_bar_range,
            flip_scalars=False,
            interpolate_before_map=True,
            cmap=show_property_cmap,
            scalar_bar_args=None,
            rgb=plot_rgb_option,
            show_scalar_bar=False,
            opacity=opacity,
        )
        # self.n_points = plot_entity.GetNumberOfPoints()
        if not visible:
            this_actor.SetVisibility(False)
        if not self.actors_df.empty:
            # See above.
            self.plotter.camera_position = camera_position
        return this_actor

    def show_octree(self):
        # vis_uids = self.actors_df.loc[self.actors_df["show"] == True, "uid"]
        # for uid in vis_uids:
        for uid in self.shown_uids:
            vtk_obj = self.parent.dom_coll.get_uid_vtk_obj(uid)
            octree = PolyData()  #  possible recursion problem
            # print(vtk_obj.locator)
            vtk_obj.locator.GenerateRepresentation(3, octree)

            self.plotter.add_mesh(octree, style="wireframe", color="red")

    def plot_volume_3D(self, uid=None, plot_entity=None):
        if not self.actors_df.empty:
            """This stores the camera position before redrawing the actor.
            Added to avoid a bug that sometimes sends the scene to a very distant place.
            Could be used as a basis to implement saved views widgets, synced 3D views, etc.
            The is is needed to avoid sending the camera to the origin that is the
            default position before any mesh is plotted."""
            camera_position = self.plotter.camera_position
        this_actor = self.plotter.add_volume(plot_entity, name=uid)
        if not self.actors_df.empty:
            # See above.
            self.plotter.camera_position = camera_position
        return this_actor

    def _refresh_well_trace_properties(self):
        """
        Re-render all well property actors so they reflect the current trace visualization method.
        """
        if not hasattr(self, "actors_df") or self.actors_df.empty:
            return
        try:
            well_rows = self.actors_df[(self.actors_df["collection"] == "well_coll")]
        except Exception:
            return

        if well_rows.empty:
            return

        for _, row in well_rows.iterrows():
            prop = row.get("show_property")
            if prop in (None, "none", "Marker", "Annotations"):
                continue
            try:
                self.toggle_property(
                    collection_name="well_coll", uid=row["uid"], prop_text=prop
                )
            except Exception:
                continue

    def change_bore_vis(self, method):
        actors = set(self.plotter.renderer.actors.copy())
        wells = set(self.parent.well_coll.get_uids)

        well_actors = actors.intersection(wells)
        if method == "trace":
            self.trace_method = method
            self._refresh_well_trace_properties()
        elif method == "cylinder":
            self.trace_method = method
            self._refresh_well_trace_properties()
        elif method == "geo":
            for uid in well_actors:
                if "_geo" in uid:
                    pass
                else:
                    plot_entity = self.parent.well_coll.get_uid_vtk_obj(uid)
                    if self.toggle_bore_geo == 1:
                        self.plotter.remove_actor(f"{uid}_geo")
                    elif self.toggle_bore_geo == -1:
                        self.plotter.remove_actor(f"{uid}_litho")
                        geo = plot_entity.plot_tube("GEOLOGY")
                        if geo != None:
                            self.plotter.add_mesh(geo, name=f"{uid}_geo", rgb=True)

            self.toggle_bore_geo *= -1
        elif method == "litho":
            for uid in well_actors:
                if "_litho" in uid:
                    pass
                else:
                    plot_entity = self.parent.well_coll.get_uid_vtk_obj(uid)
                    if self.toggle_bore_litho == 1:
                        self.plotter.remove_actor(f"{uid}_litho")
                    elif self.toggle_bore_litho == -1:
                        self.plotter.remove_actor(f"{uid}_geo")
                        litho = plot_entity.plot_tube("LITHOLOGY")
                        if litho != None:
                            self.plotter.add_mesh(litho, name=f"{uid}_litho", rgb=True)

            self.toggle_bore_litho *= -1

    def export_gltf(self):
        out_file_name = save_file_dialog(
            parent=self, caption="Export 3D view as GLTF.", filter="gltf (*.gltf)"
        ).removesuffix(".gltf")
        self.plotter.export_gltf(f"{out_file_name}.gltf")

    def export_html(self):
        out_file_name = save_file_dialog(
            parent=self, caption="Export 3D view as HTML.", filter="html (*.html)"
        ).removesuffix(".html")
        self.plotter.export_html(f"{out_file_name}.html")

    def export_vtksz(self):
        out_file_name = save_file_dialog(
            parent=self, caption="Export 3D view as VTKsz.", filter="zip (*.zip)"
        ).removesuffix(".zip")
        self.plotter.export_vtksz(f"{out_file_name}.zip", format="zip")

    def export_vtkJS(self):
        out_file_name = save_file_dialog(
            parent=self, caption="Export 3D view as VTKsz.", filter="zip (*.zip)"
        ).removesuffix(".zip")

        self.plotter.clear_camera_widgets()
        exporter = vtkJSONSceneExporter()
        exporter.SetFileName(out_file_name)
        exporter.SetInput(self.plotter.renderer.GetRenderWindow())
        exporter.SetActiveRenderer(self.plotter.renderer)
        exporter.Write()
        make_archive(out_file_name, "zip", out_file_name)
        rmtree(out_file_name)
        self.plotter.add_camera_orientation_widget()

    def export_obj(self):
        out_file_name = save_file_dialog(
            parent=self, caption="Export 3D view as OBJ.", filter="obj (*.obj)"
        ).removesuffix(".obj")
        self.plotter.export_obj(f"{out_file_name}.obj")

    def show_mesh_slicer_dialog(self):
        """Create and show a unified control panel for mesh slicing in both single and multi-slice modes."""
        # Reuse existing dialog if already open
        try:
            if (
                getattr(self, "mesh_slicer_dialog", None) is not None
                and self.mesh_slicer_dialog.isVisible()
            ):
                # Bring to front and inform the user
                try:
                    self.mesh_slicer_dialog.raise_()
                    self.mesh_slicer_dialog.activateWindow()
                except Exception:
                    pass
                QMessageBox.information(
                    self, "Mesh Slicer", "Mesh Slicer is already open."
                )
                return self.mesh_slicer_dialog
        except Exception:
            # If anything goes wrong, reset the reference and continue to create a new dialog
            self.mesh_slicer_dialog = None
        # Create the control panel window
        control_panel = QDialog(self)
        control_panel.setWindowTitle("Mesh Slicer")
        # Ensure the widget is deleted on close so we can recreate later
        try:
            control_panel.setAttribute(Qt.WA_DeleteOnClose, True)
        except Exception:
            pass
        # Set dialog flags to prevent default Enter key behavior
        control_panel.setWindowFlags(
            control_panel.windowFlags() | Qt.WindowType.CustomizeWindowHint
        )
        # Disable default button behavior
        control_panel.setModal(False)
        layout = QVBoxLayout()

        # Add mode selection at the top
        mode_group = QGroupBox("Slice Mode")
        mode_layout = QHBoxLayout()

        single_mode_radio = QRadioButton("Single Slice Mode")
        multi_mode_radio = QRadioButton("Multi Slice Mode")
        single_mode_radio.setChecked(True)  # Default to single mode

        mode_layout.addWidget(single_mode_radio)
        mode_layout.addWidget(multi_mode_radio)
        mode_group.setLayout(mode_layout)
        layout.addWidget(mode_group)

        # Create stacked widget to hold both UIs
        stack = QStackedWidget()
        single_slice_widget = QWidget()
        multi_slice_widget = QWidget()

        # Initialize containers for UI groups
        single_slice_layout = QVBoxLayout(single_slice_widget)
        multi_slice_layout = QVBoxLayout(multi_slice_widget)

        # Add widgets to stack
        stack.addWidget(single_slice_widget)
        stack.addWidget(multi_slice_widget)
        layout.addWidget(stack)

        # Connect mode selection to stack switching
        single_mode_radio.toggled.connect(
            lambda checked: stack.setCurrentIndex(0) if checked else None
        )
        multi_mode_radio.toggled.connect(
            lambda checked: stack.setCurrentIndex(1) if checked else None
        )

        # Create custom line edit class to handle Enter key properly
        class SlicerLineEdit(QLineEdit):
            def keyPressEvent(self, event):
                if event.key() == Qt.Key.Key_Return or event.key() == Qt.Key.Key_Enter:
                    # Handle Enter key internally - don't propagate to dialog
                    self.editingFinished.emit()
                    event.accept()
                else:
                    # Handle other keys normally
                    super().keyPressEvent(event)

        # Initialize slice actors dictionary if it doesn't exist
        if not hasattr(self, "slice_actors"):
            self.slice_actors = {}
        # Track metadata for each slice to avoid parsing names later
        if not hasattr(self, "slice_meta"):
            self.slice_meta = {}

        # Initialize plane widgets list if it doesn't exist
        if not hasattr(self, "plane_widgets"):
            self.plane_widgets = []

        # Initialize throttle time for UI updates
        self.last_slider_update = time.time()
        slider_throttle = 1 / 60.0  # 60 FPS for smoother updates

        # Entity cache for fast slice updates - avoids repeated lookups
        self._slicer_entity_cache = {
            "entity_name": None,
            "entity": None,
            "pv_entity": None,
            "bounds": None,
            "main_uid": None,
        }

        # Create entity selection group (shared between modes)
        entity_group = QGroupBox("Entity Selection")
        entity_layout = QVBoxLayout()

        entity_label = QLabel("Select Entity:")
        entity_combo = QComboBox()
        entity_combo.addItems(self.getSliceableEntities())
        entity_combo.setObjectName("mesh_slicer_entity_combo")

        entity_layout.addWidget(entity_label)
        entity_layout.addWidget(entity_combo)
        entity_group.setLayout(entity_layout)

        # Add to both layouts
        single_slice_layout.addWidget(entity_group)

        # Clone entity selection for multi-slice mode
        multi_entity_group = QGroupBox("Entity Selection")
        multi_entity_layout = QVBoxLayout()

        multi_entity_label = QLabel("Select Entity:")
        multi_entity_combo = QComboBox()
        multi_entity_combo.addItems(self.getSliceableEntities())
        multi_entity_combo.setObjectName("mesh_slicer_multi_entity_combo")

        multi_entity_layout.addWidget(multi_entity_label)
        multi_entity_layout.addWidget(multi_entity_combo)
        multi_entity_group.setLayout(multi_entity_layout)

        # Add to multi-slice layout
        multi_slice_layout.addWidget(multi_entity_group)

        # Keep entity combos in sync
        def sync_entity_selection(text):
            if entity_combo.currentText() != text:
                entity_combo.setCurrentText(text)
            if multi_entity_combo.currentText() != text:
                multi_entity_combo.setCurrentText(text)

        entity_combo.currentTextChanged.connect(sync_entity_selection)
        multi_entity_combo.currentTextChanged.connect(sync_entity_selection)

        # Single slice mode components
        # ----------------------------

        # Slice toggle group
        slice_toggle_group = QGroupBox("Slice Visibility")
        slice_toggle_layout = QVBoxLayout()

        u_slice_check = QCheckBox("U Slice")
        v_slice_check = QCheckBox("V Slice")
        w_slice_check = QCheckBox("W Slice")
        for name, check in [
            ("u", u_slice_check),
            ("v", v_slice_check),
            ("w", w_slice_check),
        ]:
            check.setObjectName(f"{name}_slice_check")

        slice_toggle_layout.addWidget(u_slice_check)
        slice_toggle_layout.addWidget(v_slice_check)
        slice_toggle_layout.addWidget(w_slice_check)
        slice_toggle_group.setLayout(slice_toggle_layout)

        single_slice_layout.addWidget(slice_toggle_group)

        # Position control group - create sliders, labels and values
        position_group = QGroupBox("Position Control")
        position_layout = QVBoxLayout()

        # Create UI components using a more compact approach
        sliders = {}
        value_labels = {}
        value_inputs = {}

        for label_text, slice_type in [
            ("U Position:", "X"),
            ("V Position:", "Y"),
            ("W Position:", "Z"),
        ]:
            slider = QSlider(Qt.Horizontal)
            slider.setMinimum(0)
            slider.setMaximum(100)
            slider.setValue(50)

            label = QLabel(label_text)
            value_label = QLabel("0.50")
            value_input = SlicerLineEdit()  # Use our custom line edit class
            value_input.setObjectName(f"mesh_slicer_{slice_type}_input")
            slider.setObjectName(f"mesh_slicer_{slice_type}_slider")
            value_input.setFixedWidth(80)
            value_input.setText(
                "50"
            )  # Default value (normalized percentage or slice number will be updated later)

            # Store references
            sliders[slice_type] = slider
            value_labels[slice_type] = value_label
            value_inputs[slice_type] = value_input

            # Create layout
            slider_layout = QHBoxLayout()
            slider_layout.addWidget(label)
            slider_layout.addWidget(slider)
            slider_layout.addWidget(value_label)
            slider_layout.addWidget(value_input)
            position_layout.addLayout(slider_layout)

        position_group.setLayout(position_layout)
        single_slice_layout.addWidget(position_group)

        # Assign variables for easier reference
        u_slider, v_slider, w_slider = sliders["X"], sliders["Y"], sliders["Z"]
        u_value, v_value, w_value = (
            value_labels["X"],
            value_labels["Y"],
            value_labels["Z"],
        )
        u_input, v_input, w_input = (
            value_inputs["X"],
            value_inputs["Y"],
            value_inputs["Z"],
        )

        # Add manipulation control group
        # manipulation_group = QGroupBox("Manipulation Control")
        # manipulation_layout = QVBoxLayout()

        # enable_manipulation = QCheckBox("Enable Direct Manipulation")
        # enable_manipulation.setChecked(False)  # Default to disabled

        # manipulation_layout.addWidget(enable_manipulation)
        # manipulation_group.setLayout(manipulation_layout)
        #   single_slice_layout.addWidget(manipulation_group)

        # Multi-slice mode components (taken from grid section manager)
        # ------------------------------

        # Direction selection
        direction_layout = QHBoxLayout()
        direction_layout.addWidget(QLabel("Direction:"))
        direction_combo = QComboBox()
        direction_combo.addItems(["U Direction", "V Direction", "W Direction"])
        direction_layout.addWidget(direction_combo)
        multi_slice_layout.addLayout(direction_layout)

        # Add position slider for multi-slice mode
        multi_position_group = QGroupBox("Position Range")
        multi_position_layout = QVBoxLayout()

        # Start position slider
        start_layout = QHBoxLayout()
        start_layout.addWidget(QLabel("Start:"))
        start_slider = QSlider(Qt.Horizontal)
        start_slider.setMinimum(0)
        start_slider.setMaximum(100)
        start_slider.setValue(0)  # Default to start (0%)
        start_label = QLabel("0.00")
        start_layout.addWidget(start_slider)
        start_layout.addWidget(start_label)
        multi_position_layout.addLayout(start_layout)

        # End position slider
        end_layout = QHBoxLayout()
        end_layout.addWidget(QLabel("End:"))
        end_slider = QSlider(Qt.Horizontal)
        end_slider.setMinimum(0)
        end_slider.setMaximum(100)
        end_slider.setValue(100)  # Default to end (100%)
        end_label = QLabel("1.00")
        end_layout.addWidget(end_slider)
        end_layout.addWidget(end_label)
        multi_position_layout.addLayout(end_layout)

        # Connect slider events
        def update_start_label():
            normalized_pos = start_slider.value() / 100.0
            start_label.setText(f"{normalized_pos:.2f}")

        def update_end_label():
            normalized_pos = end_slider.value() / 100.0
            end_label.setText(f"{normalized_pos:.2f}")

        start_slider.valueChanged.connect(update_start_label)
        end_slider.valueChanged.connect(update_end_label)

        # Make sure start doesn't exceed end
        def enforce_slider_limits():
            if start_slider.value() > end_slider.value():
                start_slider.setValue(end_slider.value())

        start_slider.valueChanged.connect(enforce_slider_limits)

        multi_position_group.setLayout(multi_position_layout)
        multi_slice_layout.addWidget(multi_position_group)

        # Number of slices
        slices_layout = QHBoxLayout()
        slices_layout.addWidget(QLabel("Number of slices:"))
        slices_spin = QSpinBox()
        slices_spin.setRange(2, 50)
        slices_spin.setValue(7)
        slices_layout.addWidget(slices_spin)
        multi_slice_layout.addLayout(slices_layout)

        # Create buttons
        create_btn = QPushButton("Create Slices")
        remove_btn = QPushButton("Remove Slices")
        create_xsection_btn = QPushButton("Create Section")

        # Add buttons to layout
        buttons_layout = QHBoxLayout()
        buttons_layout.addWidget(create_btn)
        buttons_layout.addWidget(remove_btn)
        multi_slice_layout.addLayout(buttons_layout)
        multi_slice_layout.addWidget(create_xsection_btn)

        # Add direct manipulation option for multi-slice grid
        multi_manipulation_group = QGroupBox("Grid Visualization")
        multi_manipulation_layout = QVBoxLayout()

        # show_grid_box = QCheckBox("Show Grid Lines")
        # show_grid_box.setChecked(False)  # Default to not showing grid

        # Add direct manipulation option for multi-slice view
        multi_direct_manip = QCheckBox("Enable Direct Manipulation")
        multi_direct_manip.setChecked(False)  # Default to disabled

        # multi_manipulation_layout.addWidget(show_grid_box)
        multi_manipulation_layout.addWidget(multi_direct_manip)
        multi_manipulation_group.setLayout(multi_manipulation_layout)
        multi_slice_layout.addWidget(multi_manipulation_group)

        # Connect multi-slice direct manipulation toggle
        def toggle_multi_manipulation(state):
            is_checked = state == Qt.CheckState.Checked.value
            print(f"Multi-slice direct manipulation: {is_checked}")

            # Release the previous widgets before validating a new selection.
            self._remove_slicer_plane_widgets(getattr(self, "multi_plane_widgets", []))
            self.multi_plane_widgets = []
            if not is_checked:
                self.plotter.render()
                return

            # Get the current entity
            entity_name = multi_entity_combo.currentText()
            if not entity_name:
                print("No entity selected for multi-slice manipulation")
                return

            # Get entity
            entity = self.get_entity_by_name(entity_name)
            if not entity:
                print(f"Entity {entity_name} not found")
                return

            # Get direction and slice type
            direction = direction_combo.currentText()
            slice_type = direction_to_slice_type(direction)

            if is_checked:
                # Enable manipulation: Create a widget for EACH existing grid slice
                print(
                    f"Enabling manipulation for existing grid slices ({entity_name}, {direction})..."
                )
                try:
                    # Convert to PyVista object if needed
                    if not isinstance(entity, pv.DataSet):
                        pv_entity = pv.wrap(entity)
                    else:
                        pv_entity = entity
                    bounds = pv_entity.bounds

                    # Initialize widget list
                    if not hasattr(self, "multi_plane_widgets"):
                        self.multi_plane_widgets = []

                    # Find existing grid slices for this entity and direction
                    slice_prefix = f"{entity_name}_{slice_type}_grid_"
                    existing_slice_ids = [
                        uid
                        for uid in self.slice_actors.keys()
                        if uid.startswith(slice_prefix)
                    ]

                    if not existing_slice_ids:
                        print(
                            "No existing grid slices found to manipulate. Create slices first."
                        )
                        # Uncheck the box if no slices exist
                        multi_direct_manip.setChecked(False)
                        return

                    # Create a widget for each slice
                    for slice_id in existing_slice_ids:
                        actor = self.slice_actors.get(slice_id)
                        if not actor:
                            continue

                        # Calculate normalized position from actor's current position
                        origin = actor.GetCenter()  # Get the center of the slice actor
                        normalized_pos = self._normalized_slicer_position_from_point(
                            dataset=pv_entity,
                            slice_type=slice_type,
                            point=origin,
                            display_coordinates=True,
                        )

                        print(
                            f"  Creating widget for {slice_id} at norm_pos={normalized_pos:.3f}"
                        )

                        # --- Define NEW callback for individual slice widgets ---
                        def create_slice_update_callback(
                            target_slice_id, target_entity_name, target_slice_type
                        ):
                            def slice_update_callback(normal, widget_origin):
                                # Calculate normalized position from widget interaction
                                current_entity = self.get_entity_by_name(
                                    target_entity_name
                                )
                                new_normalized_pos = (
                                    self._normalized_slicer_position_from_point(
                                        dataset=current_entity,
                                        slice_type=target_slice_type,
                                        point=widget_origin,
                                        display_coordinates=True,
                                    )
                                )

                                # Clamp slightly inside [0,1] to prevent disappearing at exact bounds
                                eps = getattr(self, "_slice_edge_epsilon", 1e-6)
                                if new_normalized_pos <= 0.0:
                                    new_normalized_pos = eps
                                elif new_normalized_pos >= 1.0:
                                    new_normalized_pos = 1.0 - eps

                                # Update the specific slice visualization using the main function
                                update_slice_visualization(
                                    target_entity_name,
                                    target_slice_type,
                                    new_normalized_pos,
                                    fast_update=True,
                                    specific_slice_id=target_slice_id,
                                )

                            return slice_update_callback

                        # --- End NEW callback ---

                        # Create the widget with the specific callback for this slice_id
                        widget = self.create_single_plane_widget(
                            slice_type,
                            normalized_pos,
                            bounds,
                            create_slice_update_callback(
                                slice_id, entity_name, slice_type
                            ),  # Pass slice_id to callback context
                            entity=pv_entity,
                        )

                        if widget:
                            self.multi_plane_widgets.append(widget)
                        else:
                            print(f"  Failed to create widget for {slice_id}")

                    if self.multi_plane_widgets:
                        # Render the changes once after adding all widgets
                        self.plotter.render()
                        print(
                            f"Multi-slice direct manipulation enabled for {len(self.multi_plane_widgets)} slices."
                        )
                    else:
                        print("Failed to create any manipulation widgets.")
                        multi_direct_manip.setChecked(False)  # Uncheck if failed

                except Exception as e:
                    print(f"Error setting up multi-slice manipulation: {e}")
                    import traceback

                    traceback.print_exc()
                    multi_direct_manip.setChecked(False)  # Uncheck on error
            else:
                # Manipulation disabled - cleanup already happened at the start
                print("Multi-slice direct manipulation disabled")
            # --- End Modification ---

            # Enforce property sync on all grid slices of current entity+direction
            try:
                entity_name_sync = multi_entity_combo.currentText()
                direction_sync = direction_combo.currentText()
                slice_type_sync = direction_to_slice_type(direction_sync)
                main_uid_sync = self.get_entity_uid_by_name(entity_name_sync)
                prop_text_sync = None
                if (
                    hasattr(self, "slice_prop_by_entity")
                    and entity_name_sync in self.slice_prop_by_entity
                ):
                    prop_text_sync = self.slice_prop_by_entity[entity_name_sync]
                elif main_uid_sync is not None:
                    prop_text_sync = self.actors_df.loc[
                        self.actors_df["uid"] == main_uid_sync, "show_property"
                    ].values[0]
                for sid in [
                    uid
                    for uid in list(self.slice_actors.keys())
                    if uid.startswith(f"{entity_name_sync}_{slice_type_sync}_grid_")
                ]:
                    self._rebuild_grid_slice_actor(sid, enforced_prop=prop_text_sync)
                self.plotter.render()
            except Exception:
                pass

        # NOTE: update_multi_slice_position is no longer needed for direct manipulation,
        # but keep it for the start/end sliders if they are still used elsewhere.
        # Remove or comment out if the sliders only define the *range* for creation.
        def update_multi_slice_position(widget_type, normalized_pos, slider, label):
            """Update the position of a multi-slice boundary based on widget movement"""
            try:
                # Update slider value
                slider_value = int(normalized_pos * 100)
                slider.setValue(slider_value)

                # Update label
                label.setText(f"{normalized_pos:.2f}")

                # Enforce limits (start <= end)
                if widget_type == "start" and start_slider.value() > end_slider.value():
                    end_slider.setValue(start_slider.value())
                    end_label.setText(f"{normalized_pos:.2f}")
                elif widget_type == "end" and end_slider.value() < start_slider.value():
                    start_slider.setValue(end_slider.value())
                    start_label.setText(f"{normalized_pos:.2f}")

                # Update the visualization if slices are already created
                print(f"Updated {widget_type} position to {normalized_pos:.2f}")

            except Exception as e:
                print(f"Error updating multi-slice position: {e}")

        multi_direct_manip.stateChanged.connect(toggle_multi_manipulation)

        # Connect show grid checkbox
        def toggle_grid_lines(state):
            # This function would implement showing grid lines for the multi-slice view
            is_checked = state == Qt.CheckState.Checked.value
            print(f"Grid lines visibility: {is_checked}")
            # Future implementation: Show/hide grid lines

        # show_grid_box.stateChanged.connect(toggle_grid_lines)

        # Helper method to convert direction name to slice type
        def direction_to_slice_type(direction):
            mapping = {"U Direction": "X", "V Direction": "Y", "W Direction": "Z"}
            return mapping.get(direction, "X")

        def extract_slice_data_for_position(
            pv_entity, slice_type, normalized_pos, bounds
        ):
            """Create one slice at a normalized position, respecting dataset orientation."""
            slice_data, _plane_info = self._extract_slice_data_for_slicer(
                dataset=pv_entity,
                slice_type=slice_type,
                normalized_position=normalized_pos,
            )
            return slice_data

        # Multi-slice implementation functions
        def create_grid_slices():
            """Create multiple slices along the selected direction"""
            entity_name = multi_entity_combo.currentText()
            direction = direction_combo.currentText()
            n_slices = slices_spin.value()

            if not entity_name:
                print("No entity selected for grid slices")
                return

            # Get entity
            entity = self.get_entity_by_name(entity_name)
            if not entity:
                print(f"Entity {entity_name} not found")
                return

            # Convert to PyVista dataset
            if not isinstance(entity, pv.DataSet):
                entity = pv.wrap(entity)

            # Get bounds and slice type
            bounds = entity.bounds
            slice_type = direction_to_slice_type(direction)

            # Get the start and end positions from sliders
            start_norm = start_slider.value() / 100.0
            end_norm = end_slider.value() / 100.0

            # Generate evenly spaced positions between start and end position
            import numpy as np

            positions = np_linspace(
                start_norm, end_norm, n_slices
            )  # Normalized positions

            print(
                f"Creating {n_slices} slices for {entity_name} along {direction} from {start_norm:.2f} to {end_norm:.2f}"
            )

            # Create slices
            for i, normalized_pos in enumerate(positions):
                slice_id = f"{entity_name}_{slice_type}_grid_{i}"

                # Skip if already exists
                if slice_id in self.slice_actors:
                    print(f"Slice {slice_id} already exists, skipping")
                    continue

                try:
                    slice_data = extract_slice_data_for_position(
                        entity, slice_type, normalized_pos, bounds
                    )

                    # Skip empty slices
                    if slice_data.n_points <= 0:
                        print(f"Skipping empty slice at position {normalized_pos}")
                        continue

                    # Determine scalars/color based on main entity property for full sync
                    scalar_array = None
                    cmap = None
                    clim = None
                    color_RGB = None
                    try:
                        main_uid = self.get_entity_uid_by_name(entity_name)
                        prop_text = None
                        if (
                            hasattr(self, "slice_prop_by_entity")
                            and entity_name in self.slice_prop_by_entity
                        ):
                            prop_text = self.slice_prop_by_entity[entity_name]
                        elif main_uid is not None:
                            prop_text = self.actors_df.loc[
                                self.actors_df["uid"] == main_uid, "show_property"
                            ].values[0]
                        (
                            scalar_array,
                            cmap,
                            clim,
                            color_RGB,
                        ) = self._resolve_slice_actor_style(
                            slice_data=slice_data,
                            prop_text=prop_text,
                            main_uid=main_uid,
                        )
                    except Exception:
                        pass

                    # Add slice to visualization
                    actor = self.plotter.add_mesh(
                        slice_data,
                        name=slice_id,
                        scalars=scalar_array,
                        cmap=cmap,
                        clim=clim,
                        show_scalar_bar=False,
                        opacity=1.0,
                        interpolate_before_map=True,
                        color=color_RGB,
                    )

                    self.slice_actors[slice_id] = actor
                    try:
                        if hasattr(self, "slice_meta"):
                            self.slice_meta[slice_id] = (entity_name, slice_type)
                    except Exception:
                        pass
                    print(f"Created slice {slice_id}")

                except Exception as e:
                    print(f"Error creating grid slice: {e}")
                    import traceback

                    traceback.print_exc()
                    continue

            self.plotter.render()

        def remove_grid_slices():
            """Remove all grid slices for the selected direction"""
            entity_name = multi_entity_combo.currentText()
            direction = direction_combo.currentText()
            slice_type = direction_to_slice_type(direction)

            if not entity_name:
                print("No entity selected for removing grid slices")
                return

            print(f"Removing grid slices for {entity_name} along {direction}")

            multi_direct_manip.setChecked(False)

            # Get all grid slices for this direction and entity
            grid_slices = [
                uid
                for uid in list(self.slice_actors.keys())
                if f"{entity_name}_{slice_type}_grid_" in uid
            ]

            for uid in grid_slices:
                if uid in self.slice_actors:
                    actor = self.slice_actors[uid]
                    self.plotter.remove_actor(actor, render=False)
                    del self.slice_actors[uid]
                    try:
                        if hasattr(self, "slice_meta") and uid in self.slice_meta:
                            del self.slice_meta[uid]
                    except Exception:
                        pass
                    print(f"Removed slice {uid}")

            self.plotter.render()

        # Connect buttons for multi-slice mode (single-pass creation with property sync)
        def create_grid_slices_sync():
            """Create or replace the requested grid, including changed ranges/counts."""
            entity_name = multi_entity_combo.currentText()
            if not entity_name or getattr(self, "_slicer_building", False):
                return
            update_entity_cache(entity_name)
            if self._slicer_entity_cache["entity"] is None:
                return
            slice_type = direction_to_slice_type(direction_combo.currentText())
            positions = np_linspace(
                start_slider.value() / 100.0,
                end_slider.value() / 100.0,
                slices_spin.value(),
            )
            prefix = f"{entity_name}_{slice_type}_grid_"
            requested_ids = {f"{prefix}{index}" for index in range(len(positions))}
            restore_manipulation = multi_direct_manip.isChecked()
            self._slicer_building = True
            create_btn.setEnabled(False)
            progress = QProgressDialog(
                "Creating slices...", "", 0, len(positions), control_panel
            )
            progress.setCancelButton(None)
            progress.setWindowModality(Qt.ApplicationModal)
            progress.setMinimumDuration(0)
            progress.show()
            QApplication.processEvents(QEventLoop.ExcludeUserInputEvents)
            try:
                multi_direct_manip.setChecked(False)
                for index, normalized_pos in enumerate(positions):
                    progress.setLabelText(
                        f"Creating slice {index + 1} of {len(positions)}..."
                    )
                    update_slice_visualization(
                        entity_name,
                        slice_type,
                        float(normalized_pos),
                        fast_update=True,
                        specific_slice_id=f"{prefix}{index}",
                    )
                    progress.setValue(index + 1)
                # A smaller requested count must not leave the old extra slices behind.
                for slice_id in list(self.slice_actors):
                    if slice_id.startswith(prefix) and slice_id not in requested_ids:
                        self.plotter.remove_actor(
                            self.slice_actors.pop(slice_id), render=False
                        )
                        self.slice_meta.pop(slice_id, None)
                self.plotter.render()
            finally:
                progress.close()
                progress.deleteLater()
                self._slicer_building = False
                create_btn.setEnabled(True)
                multi_direct_manip.setChecked(restore_manipulation)

        def create_section_from_slice():
            """Create one section at a seismic slice or mesh coordinate."""
            entity_name = multi_entity_combo.currentText()
            if not entity_name:
                self.print_terminal("No entity selected.")
                return
            entity = self.get_entity_by_name(entity_name)
            if entity is None:
                self.print_terminal("Selected entity could not be found.")
                return
            is_seismic = isinstance(entity, Seismics)
            default_direction = direction_combo.currentText()
            plain_name = (
                entity_name.split(": ", 1)[1] if ": " in entity_name else entity_name
            )
            dialog = QDialog(control_panel)
            dialog.setWindowTitle("Create Section")
            form = QFormLayout(dialog)
            direction_input = QComboBox(dialog)
            direction_input.setObjectName("section_direction")
            direction_input.addItems(["U Direction", "V Direction", "W Direction"])
            direction_input.setCurrentText(default_direction)
            position_input = QLineEdit(dialog)
            position_input.setObjectName("section_position")
            range_label = QLabel(dialog)
            range_label.setObjectName("section_range")
            name_input = QLineEdit(f"XS_{plain_name.replace(' ', '_')}", dialog)
            form.addRow("Direction", direction_input)
            form.addRow("Slice number" if is_seismic else "Coordinate", position_input)
            form.addRow("Valid range", range_label)
            form.addRow("Section name", name_input)
            buttons = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel, parent=dialog)
            form.addRow(buttons)

            def update_range():
                axis = direction_to_slice_type(direction_input.currentText())
                try:
                    low, high = self._section_position_range(entity, axis, is_seismic)
                except ValueError as exc:
                    range_label.setText(str(exc))
                    position_input.clear()
                    return
                range_label.setText(f"{low:.12g} to {high:.12g}" + (" (1-based)" if is_seismic else " (project coordinates)"))
                middle = (int(low) + int(high)) // 2 if is_seismic else (low + high) / 2
                position_input.setText(str(middle))

            def accept_position():
                axis = direction_to_slice_type(direction_input.currentText())
                try:
                    self._section_position_to_slice(entity, axis, position_input.text(), is_seismic)
                except ValueError as exc:
                    QMessageBox.warning(dialog, "Invalid position", str(exc))
                    return
                dialog.accept()

            direction_input.currentTextChanged.connect(update_range)
            buttons.accepted.connect(accept_position)
            buttons.rejected.connect(dialog.reject)
            update_range()
            if dialog.exec() != QDialog.Accepted:
                return
            direction = direction_input.currentText()
            slice_type = direction_to_slice_type(direction)
            normalized_pos, slice_index = self._section_position_to_slice(
                entity, slice_type, position_input.text(), is_seismic
            )
            section_name = name_input.text().strip() or "new_section"

            xuid = self._create_xsection_from_slicer_slice(
                entity_name=entity_name,
                slice_type=slice_type,
                normalized_position=normalized_pos,
                section_name=section_name,
                slice_index=slice_index,
                world_axis=not is_seismic,
            )
            if not xuid:
                self.print_terminal("Failed to create X-Section from selected slice.")
                return

            xs_data_uid = self._add_xsection_data_from_entity(
                entity_name=entity_name, xuid=xuid
            )
            if not xs_data_uid:
                self.print_terminal(
                    "Warning: Section created, but slice data could not be attached."
                )

            created_name = self.parent.xsect_coll.get_uid_name(xuid)
            self.print_terminal(
                f"Created section '{created_name}' at {direction} position {position_input.text()}."
            )
            self._open_xsection_view_for_uid(xuid)

        create_btn.clicked.connect(create_grid_slices_sync)
        remove_btn.clicked.connect(remove_grid_slices)
        create_xsection_btn.clicked.connect(create_section_from_slice)

        # Helper functions (shared between both modes)
        # ------------------------------------

        def cleanup_on_close():
            """Clean up all slices and plane widgets when dialog closes"""
            print("Cleaning up mesh slicer resources...")

            # Disable single-slice manipulation to remove plane widgets
            if enable_manipulation.isChecked():
                enable_manipulation.setChecked(False)
                self.toggle_mesh_manipulation(
                    False,
                    u_slider,
                    v_slider,
                    w_slider,
                    u_value,
                    v_value,
                    w_value,
                    entity_combo,
                    u_slice_check,
                    v_slice_check,
                    w_slice_check,
                    update_slice_visualization,
                )

            # Disable multi-slice manipulation to remove plane widgets
            if multi_direct_manip.isChecked():
                multi_direct_manip.setChecked(False)
                # Clean up multi-slice manipulation widgets
                if hasattr(self, "multi_plane_widgets"):
                    for widget in self.multi_plane_widgets:
                        try:
                            if hasattr(widget, "SetEnabled"):
                                widget.SetEnabled(0)
                            if hasattr(self.plotter, "remove_widget"):
                                self.plotter.remove_widget(widget)
                            elif hasattr(self.plotter.iren, "remove_widget"):
                                self.plotter.iren.remove_widget(widget)
                        except Exception as e:
                            print(f"Warning: Error removing widget: {e}")
                    self.multi_plane_widgets = []

            # Remove all slice actors
            for slice_uid, actor in list(self.slice_actors.items()):
                try:
                    print(f"Removing slice {slice_uid}")
                    self.plotter.remove_actor(actor, render=False)
                except Exception as e:
                    print(f"Error removing slice {slice_uid}: {e}")
            self.slice_actors = {}
            if hasattr(self, "slice_meta"):
                self.slice_meta = {}

            # Force a final render
            self.plotter.render()

        def get_scalar_and_cmap(pv_object):
            """Get the scalar array and colormap for a PyVista object."""
            scalar_array = None
            cmap = None

            # Try to find a scalar array
            if hasattr(pv_object, "point_data") and len(pv_object.point_data) > 0:
                for name in pv_object.point_data.keys():
                    scalar_array = name
                    break

            # Try to find a colormap
            if (
                scalar_array
                and hasattr(self, "parent")
                and hasattr(self.parent, "prop_legend_df")
            ):
                if self.parent.prop_legend_df is not None:
                    try:
                        prop_row = self.parent.prop_legend_df[
                            self.parent.prop_legend_df["property_name"] == scalar_array
                        ]
                        if not prop_row.empty:
                            cmap = prop_row["colormap"].iloc[0]
                    except Exception as e:
                        print(f"Error getting colormap: {e}")

            return scalar_array, cmap

        def get_dimension_info(entity, slice_type):
            """Get dimension information like real inline/xline numbers if available"""
            try:
                # Convert to PyVista object if needed
                pv_entity = pv.wrap(entity)
                bounds = pv_entity.bounds

                # Get dimensions based on entity type
                dim_size = None
                step_size = None

                # Check if it's a seismic mesh with dimensions property
                if hasattr(pv_entity, "dimensions"):
                    dims = pv_entity.dimensions

                    # For seismic data, use dimension sizes directly
                    if slice_type == "X":
                        min_val, max_val = bounds[0], bounds[1]
                        dim_size = dims[0]  # inline dimension
                        step_size = (
                            (max_val - min_val) / (dim_size - 1) if dim_size > 1 else 1
                        )
                    elif slice_type == "Y":
                        min_val, max_val = bounds[2], bounds[3]
                        dim_size = dims[1]  # crossline dimension
                        step_size = (
                            (max_val - min_val) / (dim_size - 1) if dim_size > 1 else 1
                        )
                    else:  # Z
                        min_val, max_val = bounds[4], bounds[5]
                        dim_size = dims[2]  # z/time/depth dimension
                        step_size = (
                            (max_val - min_val) / (dim_size - 1) if dim_size > 1 else 1
                        )
                else:
                    # Handle different slice types for non-seismic entities
                    if slice_type == "X":
                        min_val, max_val = bounds[0], bounds[1]

                        # Try to get real dimensions if available
                        if hasattr(entity, "U_n") and hasattr(entity, "U_step"):
                            dim_size = entity.U_n
                            step_size = entity.U_step
                    elif slice_type == "Y":
                        min_val, max_val = bounds[2], bounds[3]

                        # Try to get real dimensions if available
                        if hasattr(entity, "V_n") and hasattr(entity, "V_step"):
                            dim_size = entity.V_n
                            step_size = entity.V_step
                    else:  # Z
                        min_val, max_val = bounds[4], bounds[5]

                        # Try to get real dimensions if available
                        if hasattr(entity, "W_n") and hasattr(entity, "W_step"):
                            dim_size = entity.W_n
                            step_size = entity.W_step

                return {
                    "min_val": min_val,
                    "max_val": max_val,
                    "dim_size": dim_size,
                    "step_size": step_size,
                }
            except Exception as e:
                print(f"Error getting dimension info: {e}")
                return {"min_val": 0, "max_val": 1, "dim_size": None, "step_size": None}

        def calculate_real_position(entity, slice_type, normalized_pos):
            """Calculate real position (inline/xline/zslice) from normalized position"""
            info = get_dimension_info(entity, slice_type)

            if info["dim_size"] is not None:
                # For seismic data or mesh with dimensions, calculate real slice number
                # For seismic data, slice numbers typically start from 1
                if hasattr(entity, "dimensions"):
                    # Calculate real inline/xline/zslice number starting from 1
                    real_pos = int(1 + normalized_pos * (info["dim_size"] - 1))
                else:
                    # For non-seismic data with dimensions
                    real_pos = int(normalized_pos * (info["dim_size"] - 1))
                return real_pos
            else:
                # Fall back to showing percentage
                return normalized_pos

        def calculate_normalized_from_real(entity, slice_type, real_pos):
            """Calculate normalized position from real slice number"""
            info = get_dimension_info(entity, slice_type)

            if info["dim_size"] is not None:
                try:
                    # Convert to float instead of int to preserve precision
                    real_pos = float(real_pos)

                    # For seismic data, adjust calculation since slice numbers typically start from 1
                    if hasattr(entity, "dimensions"):
                        # Ensure it's within valid range (1 to dim_size)
                        real_pos = max(1, min(info["dim_size"], real_pos))
                        # Calculate normalized position (accounting for 1-based indexing)
                        normalized_pos = (real_pos - 1) / (info["dim_size"] - 1)
                    else:
                        # For regular data (0-based indexing)
                        real_pos = max(0, min(info["dim_size"] - 1, real_pos))
                        normalized_pos = real_pos / (info["dim_size"] - 1)

                    return normalized_pos
                except ValueError:
                    return 0.5
            else:
                # Try to interpret as a float between 0-1
                try:
                    normalized_pos = float(real_pos)
                    return max(0, min(1, normalized_pos))
                except ValueError:
                    return 0.5

        def update_value_displays(entity_name, slice_type, normalized_pos):
            """Update both the normalized value label and the real position input"""
            if not entity_name:
                return

            # Use cached entity if available for better performance
            if self._slicer_entity_cache["entity_name"] == entity_name:
                entity = self._slicer_entity_cache["entity"]
            else:
                entity = self.get_entity_by_name(entity_name)
                if not entity:
                    return

            # Get the right input field and value label
            input_field = None
            value_label = None
            if slice_type == "X":
                input_field = u_input
                value_label = u_value
                if hasattr(self, "_updating_u_input") and self._updating_u_input:
                    return
            elif slice_type == "Y":
                input_field = v_input
                value_label = v_value
                if hasattr(self, "_updating_v_input") and self._updating_v_input:
                    return
            else:  # Z
                input_field = w_input
                value_label = w_value
                if hasattr(self, "_updating_w_input") and self._updating_w_input:
                    return

            # Update the normalized value label
            value_label.setText(f"{normalized_pos:.2f}")

            # Calculate real position
            real_pos = calculate_real_position(entity, slice_type, normalized_pos)

            # Only update the input field if it doesn't have focus
            if not input_field.hasFocus():
                if isinstance(real_pos, int):
                    input_field.setText(str(real_pos))
                else:
                    input_field.setText(f"{real_pos:.2f}")

        # Create separate handlers for each input field for more explicit connections
        def on_u_input_entered():
            entity_name = entity_combo.currentText()
            if not entity_name or not u_slice_check.isChecked():
                return

            # Use cached entity if available
            if self._slicer_entity_cache["entity_name"] == entity_name:
                entity = self._slicer_entity_cache["entity"]
            else:
                entity = self.get_entity_by_name(entity_name)
                if not entity:
                    return

            try:
                # Store the original user input to preserve it
                original_input = u_input.text()

                # Set flag to prevent recursive updates
                if hasattr(self, "_updating_u_input") and self._updating_u_input:
                    return
                self._updating_u_input = True

                try:
                    normalized_pos = calculate_normalized_from_real(
                        entity, "X", original_input
                    )
                    u_slider.blockSignals(True)
                    u_slider.setValue(int(normalized_pos * 100))
                    u_slider.blockSignals(False)
                    update_slice_visualization(entity_name, "X", normalized_pos)
                    u_value.setText(f"{normalized_pos:.2f}")

                    # Keep the original user input in the text field
                    u_input.setText(original_input)
                finally:
                    self._updating_u_input = False
            except Exception as e:
                print(f"Error processing U input: {e}")

        def on_v_input_entered():
            entity_name = entity_combo.currentText()
            if not entity_name or not v_slice_check.isChecked():
                return

            # Use cached entity if available
            if self._slicer_entity_cache["entity_name"] == entity_name:
                entity = self._slicer_entity_cache["entity"]
            else:
                entity = self.get_entity_by_name(entity_name)
                if not entity:
                    return

            try:
                # Store the original user input to preserve it
                original_input = v_input.text()

                # Set flag to prevent recursive updates
                if hasattr(self, "_updating_v_input") and self._updating_v_input:
                    return
                self._updating_v_input = True

                try:
                    normalized_pos = calculate_normalized_from_real(
                        entity, "Y", original_input
                    )
                    v_slider.blockSignals(True)
                    v_slider.setValue(int(normalized_pos * 100))
                    v_slider.blockSignals(False)
                    update_slice_visualization(entity_name, "Y", normalized_pos)
                    v_value.setText(f"{normalized_pos:.2f}")

                    # Keep the original user input in the text field
                    v_input.setText(original_input)
                finally:
                    self._updating_v_input = False
            except Exception as e:
                print(f"Error processing V input: {e}")

        def on_w_input_entered():
            entity_name = entity_combo.currentText()
            if not entity_name or not w_slice_check.isChecked():
                return

            # Use cached entity if available
            if self._slicer_entity_cache["entity_name"] == entity_name:
                entity = self._slicer_entity_cache["entity"]
            else:
                entity = self.get_entity_by_name(entity_name)
                if not entity:
                    return

            try:
                # Store the original user input to preserve it
                original_input = w_input.text()

                # Set flag to prevent recursive updates
                if hasattr(self, "_updating_w_input") and self._updating_w_input:
                    return
                self._updating_w_input = True

                try:
                    normalized_pos = calculate_normalized_from_real(
                        entity, "Z", original_input
                    )
                    w_slider.blockSignals(True)
                    w_slider.setValue(int(normalized_pos * 100))
                    w_slider.blockSignals(False)
                    update_slice_visualization(entity_name, "Z", normalized_pos)
                    w_value.setText(f"{normalized_pos:.2f}")

                    # Keep the original user input in the text field
                    w_input.setText(original_input)
                finally:
                    self._updating_w_input = False
            except Exception as e:
                print(f"Error processing W input: {e}")

        # Helper function to update entity cache
        def update_entity_cache(entity_name):
            """Update the entity cache for fast slice updates."""
            entity = self.get_entity_by_name(entity_name)
            if not entity:
                return

            pv_entity = pv.wrap(entity)
            main_uid = self.get_entity_uid_by_name(entity_name)

            self._slicer_entity_cache = {
                "entity_name": entity_name,
                "entity": entity,
                "pv_entity": pv_entity,
                "bounds": pv_entity.bounds,
                "main_uid": main_uid,
            }

        # Event handlers
        def update_slice_visualization(
            entity_name,
            slice_type,
            normalized_position,
            fast_update=False,
            specific_slice_id=None,
        ):
            """Update the slice visualization. Can update a specific slice if specific_slice_id is provided."""
            if not entity_name:
                return

            # Use the specific ID if provided, otherwise construct the standard single-slice ID
            slice_uid = (
                specific_slice_id
                if specific_slice_id
                else f"{entity_name}_{slice_type}"
            )

            # Use cached entity for fast updates to avoid expensive lookups
            if fast_update and self._slicer_entity_cache["entity_name"] == entity_name:
                entity = self._slicer_entity_cache["entity"]
                pv_entity = self._slicer_entity_cache["pv_entity"]
                bounds = self._slicer_entity_cache["bounds"]
                main_uid = self._slicer_entity_cache["main_uid"]
            else:
                # Full lookup for non-cached or non-fast updates
                entity = self.get_entity_by_name(entity_name)
                if not entity:
                    print(f"Entity {entity_name} not found")
                    return

                # Convert to PyVista object
                pv_entity = pv.wrap(entity)
                bounds = pv_entity.bounds
                main_uid = self.get_entity_uid_by_name(entity_name)

                # Update cache for future fast updates
                self._slicer_entity_cache = {
                    "entity_name": entity_name,
                    "entity": entity,
                    "pv_entity": pv_entity,
                    "bounds": bounds,
                    "main_uid": main_uid,
                }

            # Determine and persist the current main-mesh property for this entity (skip for fast updates)
            if not fast_update:
                try:
                    if main_uid is not None:
                        current_prop = self.actors_df.loc[
                            self.actors_df["uid"] == main_uid, "show_property"
                        ].values[0]
                        if not hasattr(self, "slice_prop_by_entity"):
                            self.slice_prop_by_entity = {}
                        self.slice_prop_by_entity[entity_name] = current_prop
                except Exception:
                    pass

            try:
                slice_data, _plane_info = self._extract_slice_data_for_slicer(
                    dataset=pv_entity,
                    slice_type=slice_type,
                    normalized_position=normalized_position,
                )
                if slice_data is None or slice_data.n_points <= 0:
                    if slice_uid in self.slice_actors:
                        self.slice_actors[slice_uid].SetVisibility(True)
                    return

                # Store current visibility if the slice exists
                current_visibility = True
                if slice_uid in self.slice_actors:
                    # If updating a specific slice, ensure it remains visible if it was already
                    # Otherwise (single slice mode), visibility is handled by on_check_changed
                    if specific_slice_id:
                        current_visibility = self.slice_actors[
                            slice_uid
                        ].GetVisibility()

                # Always bind the selected scalars and colour map to the new
                # geometry. Updating the input alone loses component arrays.
                current_prop = getattr(self, "slice_prop_by_entity", {}).get(
                    entity_name
                )
                if current_prop is None and main_uid is not None:
                    rows = self.actors_df.loc[
                        self.actors_df["uid"] == main_uid, "show_property"
                    ]
                    if not rows.empty:
                        current_prop = rows.iloc[0]
                actor = self._update_slicer_actor(
                    slice_uid, slice_data, current_prop, main_uid
                )
                actor.SetVisibility(current_visibility)
                self.slice_meta[slice_uid] = (entity_name, slice_type)

                # Skip render for fast updates - the calling function handles it
                # This avoids double-rendering and improves performance
                if not fast_update:
                    self.plotter.render()
                return actor

            except Exception as e:
                print(f"Error updating slice {slice_uid}: {e}")
                import traceback

                traceback.print_exc()

        # Event handler functions
        def on_manipulation_toggled(state):
            """Handle manipulation toggle state changes"""
            print(f"Manipulation toggle state changed: {state}")
            is_checked = state == 2  # Qt.Checked equals 2
            print(f"Enabling direct manipulation: {is_checked}")

            # Toggle manipulation
            self.toggle_mesh_manipulation(
                is_checked,
                u_slider,
                v_slider,
                w_slider,
                u_value,
                v_value,
                w_value,
                entity_combo,
                u_slice_check,
                v_slice_check,
                w_slice_check,
                update_slice_visualization,
                u_input,
                v_input,
                w_input,
                calculate_real_position=calculate_real_position,
            )

            # When manipulation is turned on for any slice, hide/uncheck main entity
            try:
                if is_checked:
                    entity_name = entity_combo.currentText()
                    # Persist the main-mesh property at toggle time to avoid transient UI races
                    try:
                        if not hasattr(self, "slice_prop_by_entity"):
                            self.slice_prop_by_entity = {}
                        main_uid_tmp = self.get_entity_uid_by_name(entity_name)
                        if main_uid_tmp is not None:
                            self.slice_prop_by_entity[entity_name] = self.actors_df.loc[
                                self.actors_df["uid"] == main_uid_tmp, "show_property"
                            ].values[0]
                    except Exception:
                        pass
                    main_uid = self.get_entity_uid_by_name(entity_name)
                    if main_uid:
                        self.hide_uids([main_uid])
                        coll_name = self.actors_df.loc[
                            self.actors_df["uid"] == main_uid, "collection"
                        ].values[0]
                        self._set_tree_checked_for_uid(coll_name, main_uid, False)
            except Exception:
                pass

        def on_check_changed(check_box, slice_type):
            """Handle slice visibility checkbox changes"""
            entity_name = entity_combo.currentText()
            if not entity_name:
                return

            checked = check_box.isChecked()

            # Update slice visibility
            slice_uid = f"{entity_name}_{slice_type}"
            if slice_uid in self.slice_actors:
                # Update existing slice - fast path
                self.slice_actors[slice_uid].SetVisibility(checked)
            elif checked:
                # Create new slice - ensure cache is populated first
                if self._slicer_entity_cache["entity_name"] != entity_name:
                    update_entity_cache(entity_name)

                # Use cached main_uid
                main_uid = self._slicer_entity_cache.get("main_uid")

                # Persist the current property for colormap inheritance BEFORE creating slice
                if main_uid is not None:
                    try:
                        current_prop = self.actors_df.loc[
                            self.actors_df["uid"] == main_uid, "show_property"
                        ].values[0]
                        if not hasattr(self, "slice_prop_by_entity"):
                            self.slice_prop_by_entity = {}
                        self.slice_prop_by_entity[entity_name] = current_prop
                    except Exception:
                        pass

                norm_pos = None
                if slice_type == "X":
                    norm_pos = u_slider.value() / 100.0
                elif slice_type == "Y":
                    norm_pos = v_slider.value() / 100.0
                else:  # Z
                    norm_pos = w_slider.value() / 100.0

                # Create slice - update_slice_visualization will use slice_prop_by_entity for colormap
                update_slice_visualization(entity_name, slice_type, norm_pos)

                # Hide/uncheck main entity in collection when slicer is turned on
                if main_uid:
                    try:
                        self.hide_uids([main_uid])
                        coll_name = self.actors_df.loc[
                            self.actors_df["uid"] == main_uid, "collection"
                        ].values[0]
                        self._set_tree_checked_for_uid(coll_name, main_uid, False)
                    except Exception:
                        pass

            # If direct manipulation is enabled, update plane widgets to match currently checked slices
            if enable_manipulation.isChecked():
                # Toggle manipulation on to refresh the widgets with all currently checked slices
                self.toggle_mesh_manipulation(
                    True,
                    u_slider,
                    v_slider,
                    w_slider,
                    u_value,
                    v_value,
                    w_value,
                    entity_combo,
                    u_slice_check,
                    v_slice_check,
                    w_slice_check,
                    update_slice_visualization,
                    u_input,
                    v_input,
                    w_input,
                    is_refresh=True,
                    calculate_real_position=calculate_real_position,
                )

            self.plotter.render()

        def on_slider_changed(slider_type, force=False):
            """Handle slider value changes."""
            if (
                hasattr(self, "_updating_visualization")
                and self._updating_visualization
            ):
                return

            entity_name = entity_combo.currentText()
            if not entity_name:
                return

            # Throttle updates for smoother performance
            current_time = time.time()
            if not force and current_time - self.last_slider_update < slider_throttle:
                return

            try:
                self._updating_visualization = True

                normalized_pos = slider_type.value() / 100.0
                needs_render = False

                # Update the value displays (both normalized and real)
                if slider_type == u_slider:
                    update_value_displays(entity_name, "X", normalized_pos)
                    if u_slice_check.isChecked():
                        update_slice_visualization(
                            entity_name, "X", normalized_pos, fast_update=True
                        )
                        needs_render = True
                elif slider_type == v_slider:
                    update_value_displays(entity_name, "Y", normalized_pos)
                    if v_slice_check.isChecked():
                        update_slice_visualization(
                            entity_name, "Y", normalized_pos, fast_update=True
                        )
                        needs_render = True
                else:  # w_slider
                    update_value_displays(entity_name, "Z", normalized_pos)
                    if w_slice_check.isChecked():
                        update_slice_visualization(
                            entity_name, "Z", normalized_pos, fast_update=True
                        )
                        needs_render = True

                # Single render call after fast update
                if needs_render:
                    self.plotter.render()

                self.last_slider_update = current_time

            finally:
                self._updating_visualization = False

        def initialize_entity_controls(entity_name):
            """Initialize controls when a new entity is selected."""
            if not entity_name:
                return

            # Pre-cache the entity for fast slice updates (does the lookup once)
            update_entity_cache(entity_name)

            # Check if cache was populated successfully
            if self._slicer_entity_cache["entity"] is None:
                return

            # Uncheck all checkboxes
            u_slice_check.setChecked(False)
            v_slice_check.setChecked(False)
            w_slice_check.setChecked(False)

            # Hide existing slices (still using X, Y, Z for internal identifiers)
            for slice_type in ["X", "Y", "Z"]:
                slice_uid = f"{entity_name}_{slice_type}"
                if slice_uid in self.slice_actors:
                    self.slice_actors[slice_uid].SetVisibility(False)

            # Set default slider positions (middle)
            u_slider.setValue(50)
            v_slider.setValue(50)
            w_slider.setValue(50)

            # Update value displays with default positions
            # Note: using X, Y, Z for internal mapping to U, V, W
            update_value_displays(entity_name, "X", 0.5)  # U direction
            update_value_displays(entity_name, "Y", 0.5)  # V direction
            update_value_displays(entity_name, "Z", 0.5)  # W direction

            # Reset manipulation
            if enable_manipulation.isChecked():
                enable_manipulation.setChecked(False)
                self.toggle_mesh_manipulation(
                    False,
                    u_slider,
                    v_slider,
                    w_slider,
                    u_value,
                    v_value,
                    w_value,
                    entity_combo,
                    u_slice_check,
                    v_slice_check,
                    w_slice_check,
                    update_slice_visualization,
                    u_input,
                    v_input,
                    w_input,
                    is_refresh=True,
                    calculate_real_position=calculate_real_position,
                )

            self.plotter.render()

        # Add manipulation control group
        manipulation_group = QGroupBox("Manipulation Control")
        manipulation_layout = QVBoxLayout()

        enable_manipulation = QCheckBox("Enable Direct Manipulation")
        enable_manipulation.setObjectName("enable_manipulation")
        enable_manipulation.setChecked(False)  # Default to disabled

        # Connect the manipulation toggle
        enable_manipulation.stateChanged.connect(on_manipulation_toggled)

        manipulation_layout.addWidget(enable_manipulation)
        manipulation_group.setLayout(manipulation_layout)
        single_slice_layout.addWidget(manipulation_group)

        # No need to add these groups to the main layout again - they're already in the stacked layout
        # layout.addWidget(entity_group)
        # layout.addWidget(slice_toggle_group)
        # layout.addWidget(position_group)
        # layout.addWidget(manipulation_group)

        # Connect signals
        u_slider.valueChanged.connect(lambda: on_slider_changed(u_slider))
        v_slider.valueChanged.connect(lambda: on_slider_changed(v_slider))
        w_slider.valueChanged.connect(lambda: on_slider_changed(w_slider))
        # Always apply the final position, even if the last drag event was throttled.
        for slider in (u_slider, v_slider, w_slider):
            slider.sliderReleased.connect(
                lambda current=slider: on_slider_changed(current, force=True)
            )

        # Connect text input events to their specific handlers
        u_input.editingFinished.connect(on_u_input_entered)

        v_input.editingFinished.connect(on_v_input_entered)

        w_input.editingFinished.connect(on_w_input_entered)

        u_slice_check.toggled.connect(
            lambda checked: on_check_changed(u_slice_check, "X")
        )
        v_slice_check.toggled.connect(
            lambda checked: on_check_changed(v_slice_check, "Y")
        )
        w_slice_check.toggled.connect(
            lambda checked: on_check_changed(w_slice_check, "Z")
        )

        entity_combo.currentTextChanged.connect(initialize_entity_controls)
        # A widget belongs to the entity/direction it was created for.
        multi_entity_combo.currentTextChanged.connect(
            lambda _text: multi_direct_manip.setChecked(False)
        )
        direction_combo.currentTextChanged.connect(
            lambda _text: multi_direct_manip.setChecked(False)
        )

        # Mode switching
        # --------------

        def on_mode_switch(mode_index):
            """Handle switching between single and multi slice modes."""
            if mode_index == 0:  # Single slice mode
                # Disable multi-slice manipulation if enabled
                if multi_direct_manip.isChecked():
                    multi_direct_manip.setChecked(False)
                    # Clean up manipulation widgets for multi-slice
                    if hasattr(self, "multi_plane_widgets"):
                        for widget in self.multi_plane_widgets:
                            try:
                                if hasattr(widget, "SetEnabled"):
                                    widget.SetEnabled(0)
                                if hasattr(self.plotter, "remove_widget"):
                                    self.plotter.remove_widget(widget)
                                elif hasattr(self.plotter.iren, "remove_widget"):
                                    self.plotter.iren.remove_widget(widget)
                            except Exception as e:
                                print(f"Warning: Error removing widget: {e}")
                        self.multi_plane_widgets = []
                        self.plotter.render()

                # Hide all multi-slice actors when switching back to single mode
                if hasattr(self, "slice_actors"):
                    for uid, actor in list(self.slice_actors.items()):
                        if "_grid_" in uid:
                            actor.SetVisibility(False)

                # Update the single slice visibility instead
                entity_name = entity_combo.currentText()
                if entity_name:
                    for slice_type, check_box in [
                        ("X", u_slice_check),
                        ("Y", v_slice_check),
                        ("Z", w_slice_check),
                    ]:
                        slice_uid = f"{entity_name}_{slice_type}"
                        if slice_uid in self.slice_actors and check_box.isChecked():
                            self.slice_actors[slice_uid].SetVisibility(True)

            else:  # Multi-slice mode
                # Restore grids hidden when returning to single-slice mode.
                for slice_uid, actor in self.slice_actors.items():
                    if "_grid_" in slice_uid:
                        actor.SetVisibility(True)
                # Disable single-slice manipulation if enabled
                if enable_manipulation.isChecked():
                    enable_manipulation.setChecked(False)
                    self.toggle_mesh_manipulation(
                        False,
                        u_slider,
                        v_slider,
                        w_slider,
                        u_value,
                        v_value,
                        w_value,
                        entity_combo,
                        u_slice_check,
                        v_slice_check,
                        w_slice_check,
                        update_slice_visualization,
                        u_input,
                        v_input,
                        w_input,
                        calculate_real_position=calculate_real_position,
                    )

                # Hide all single slice actors when switching to multi-slice mode
                entity_name = entity_combo.currentText()
                if entity_name and hasattr(self, "slice_actors"):
                    for slice_type in ["X", "Y", "Z"]:
                        slice_uid = f"{entity_name}_{slice_type}"
                        if slice_uid in self.slice_actors:
                            self.slice_actors[slice_uid].SetVisibility(False)

            self.plotter.render()

        # Connect mode switch signals
        single_mode_radio.toggled.connect(
            lambda checked: on_mode_switch(0) if checked else None
        )
        multi_mode_radio.toggled.connect(
            lambda checked: on_mode_switch(1) if checked else None
        )

        # Set up dialog
        control_panel.setLayout(layout)
        control_panel.show()

        # Expose key widgets and helpers for external callers (e.g., tree context menus)
        control_panel.single_entity_combo = entity_combo
        control_panel.multi_entity_combo = multi_entity_combo
        control_panel.initialize_entity_controls = initialize_entity_controls

        # Add this after creating the control_panel
        control_panel.finished.connect(cleanup_on_close)
        # Maintain singleton reference and clean it up on close/destroy
        try:
            self.mesh_slicer_dialog = control_panel
            control_panel.finished.connect(
                lambda _result: setattr(self, "mesh_slicer_dialog", None)
            )
            control_panel.destroyed.connect(
                lambda _obj=None: setattr(self, "mesh_slicer_dialog", None)
            )
        except Exception:
            pass

        # Initialize controls for the current entity
        if entity_combo.count() > 0:
            initialize_entity_controls(entity_combo.currentText())

        return control_panel

    def getSliceableEntities(self):
        """Get list of entities that can be sliced from all collections."""
        sliceable_entities = []

        # Define sliceable topologies
        sliceable_topologies = [
            "Seismics",  # For seismic data
            "TetraSolid",  # For volumetric meshes
            "Voxet",  # For voxel data
            "XsVoxet",  # For cross-section voxel data
            "Image3D",  # For 3D image data
        ]

        # Directly access parent's collections if they exist
        try:
            # Try image collection first - most likely to have Seismics
            if hasattr(self.parent, "image_coll"):
                for _, row in self.parent.image_coll.df.iterrows():
                    if row["topology"] in sliceable_topologies:
                        sliceable_entities.append(f"Image: {row['name']}")

            # Try mesh3d collection
            if hasattr(self.parent, "mesh3d_coll"):
                for _, row in self.parent.mesh3d_coll.df.iterrows():
                    if row["topology"] in sliceable_topologies:
                        sliceable_entities.append(f"Mesh: {row['name']}")

            # Try other collections
            for coll_name, prefix in [
                ("geol_coll", "Geological"),
                ("dom_coll", "DOM"),
                ("xsect_coll", "Cross-section"),
                ("boundary_coll", "Boundary"),
                ("fluid_coll", "Fluid"),
                ("well_coll", "Well"),
                ("backgrnd_coll", "Background"),
            ]:
                if hasattr(self.parent, coll_name):
                    collection = getattr(self.parent, coll_name)
                    if hasattr(collection, "df"):
                        for _, row in collection.df.iterrows():
                            if (
                                "topology" in row
                                and row["topology"] in sliceable_topologies
                            ):
                                sliceable_entities.append(f"{prefix}: {row['name']}")

        except Exception as e:
            self.print_terminal(f"Error getting sliceable entities: {str(e)}")
            print(f"Error getting sliceable entities: {str(e)}")

        return sliceable_entities

    def get_entity_by_name(self, name):
        """Get entity object by name from any collection."""
        try:
            # Split the prefix and actual name
            if ":" not in name:
                return None

            prefix, entity_name = name.split(": ", 1)

            # Map prefix to collection attribute name
            collection_map = {
                "Mesh": "mesh3d_coll",
                "Geological": "geol_coll",
                "Cross-section": "xsect_coll",
                "Boundary": "boundary_coll",
                "DOM": "dom_coll",
                "Image": "image_coll",
                "Well": "well_coll",
                "Fluid": "fluid_coll",
                "Background": "backgrnd_coll",
            }

            coll_name = collection_map.get(prefix)
            if not coll_name:
                return None

            # Get the collection and entity
            if hasattr(self.parent, coll_name):
                collection = getattr(self.parent, coll_name)

                # Handle different method names in different collections
                if hasattr(collection, "get_uid_by_name"):
                    uid = collection.get_uid_by_name(entity_name)
                elif hasattr(collection, "get_name_uid"):
                    uid_list = collection.get_name_uid(entity_name)
                    uid = uid_list[0] if uid_list else None
                else:
                    # Try direct lookup in the dataframe
                    matching_rows = collection.df[collection.df["name"] == entity_name]
                    if not matching_rows.empty:
                        uid = matching_rows.iloc[0]["uid"]
                    else:
                        uid = None

                if uid:
                    vtk_obj = collection.get_uid_vtk_obj(uid)
                    return vtk_obj
        except Exception as e:
            self.print_terminal(f"Error getting entity: {str(e)}")
            print(f"Error getting entity: {str(e)}")

        return None

    def get_entity_uid_by_name(self, name):
        """Return the uid for an entity label like 'Mesh: Name'."""
        try:
            if ":" not in name:
                return None
            prefix, entity_name = name.split(": ", 1)
            collection_map = {
                "Mesh": "mesh3d_coll",
                "Geological": "geol_coll",
                "Cross-section": "xsect_coll",
                "Boundary": "boundary_coll",
                "DOM": "dom_coll",
                "Image": "image_coll",
                "Well": "well_coll",
                "Fluid": "fluid_coll",
                "Background": "backgrnd_coll",
            }
            coll_name = collection_map.get(prefix)
            if not coll_name or not hasattr(self.parent, coll_name):
                return None
            collection = getattr(self.parent, coll_name)
            if hasattr(collection, "get_uid_by_name"):
                return collection.get_uid_by_name(entity_name)
            if hasattr(collection, "get_name_uid"):
                uid_list = collection.get_name_uid(entity_name)
                return uid_list[0] if uid_list else None
            matching_rows = collection.df[collection.df["name"] == entity_name]
            if not matching_rows.empty:
                return matching_rows.iloc[0]["uid"]
        except Exception:
            return None
        return None

    def _unique_xsection_name(self, base_name):
        """Return a unique cross-section name within the project."""
        try:
            existing = set(self.parent.xsect_coll.get_names)
        except Exception:
            existing = set()

        name = base_name if base_name else "new_section"
        if name not in existing:
            return name

        idx = 1
        while f"{name}_{idx}" in existing:
            idx += 1
        return f"{name}_{idx}"

    def _section_position_range(self, entity, slice_type, is_seismic):
        """Return the valid one-based seismic indices or world-coordinate bounds."""
        axis = self._slice_axis_index(slice_type)
        if is_seismic:
            dimensions = [0, 0, 0]
            entity.GetDimensions(dimensions)
            if dimensions[axis] < 1:
                raise ValueError("The seismic volume has no slices in this direction.")
            return 1, dimensions[axis]
        bounds = entity.GetBounds()
        low, high = float(bounds[2 * axis]), float(bounds[2 * axis + 1])
        if not np.isfinite(low) or not np.isfinite(high) or low > high:
            raise ValueError("The selected mesh has no valid bounds.")
        return low, high

    def _section_position_to_slice(self, entity, slice_type, value, is_seismic):
        low, high = self._section_position_range(entity, slice_type, is_seismic)
        try:
            position = float(value)
        except (TypeError, ValueError):
            raise ValueError("Enter a valid number.") from None
        if not np.isfinite(position) or not low <= position <= high:
            raise ValueError(f"Position must be between {low:.12g} and {high:.12g}.")
        if is_seismic:
            if not position.is_integer():
                raise ValueError("The seismic slice number must be a whole number.")
            index = int(position) - 1
            return (index / (high - 1) if high > 1 else 0.0), index
        return ((position - low) / (high - low) if high > low else 0.0), None

    def _create_xsection_from_slicer_slice(
        self, entity_name, slice_type, normalized_position, section_name=None,
        slice_index=None, world_axis=False,
    ):
        """
        Create one XSection aligned to the selected slicer plane and fit its frame
        to the source entity extents projected onto that plane.
        """
        import numpy as np

        entity = self.get_entity_by_name(entity_name)
        if entity is None:
            return None

        pv_entity = pv.wrap(entity)
        bounds = pv_entity.bounds
        t = max(0.0, min(1.0, float(normalized_position)))

        if world_axis:
            axis = self._slice_axis_index(slice_type)
            center = np.array([(bounds[i] + bounds[i + 1]) / 2 for i in (0, 2, 4)])
            center[axis] = bounds[axis * 2] + t * (bounds[axis * 2 + 1] - bounds[axis * 2])
            normal = np.zeros(3)
            normal[axis] = 1.0
            plane_info = {"center": center, "normal": normal}
        else:
            plane_info = self._slice_plane_from_dataset(
                dataset=pv_entity,
                slice_type=slice_type,
                normalized_position=t,
                slice_index=slice_index,
            )
        if plane_info is None:
            return None
        origin = np.asarray(plane_info["center"], dtype=float)
        normal = np.asarray(plane_info["normal"], dtype=float)

        if slice_type == "Z" and normal[2] > 0:
            # Keep geological convention (normal points downwards when possible).
            normal = -normal

        if normal[2] > 0:
            normal = -normal

        strike = (float(np.degrees(np.arctan2(normal[0], normal[1]))) + 90.0) % 360.0
        dip = 90.0 - float(np.degrees(np.arcsin(float(-normal[2]))))

        # Create base cross-section.
        xs_dict = deepcopy(self.parent.xsect_coll.entity_dict)
        xs_dict["name"] = self._unique_xsection_name(
            section_name if section_name else f"XS_{slice_type}"
        )
        xs_dict["origin_x"] = float(origin[0])
        xs_dict["origin_y"] = float(origin[1])
        xs_dict["origin_z"] = float(origin[2])
        xs_dict["strike"] = float(strike)
        xs_dict["dip"] = float(dip)
        xs_dict["length"] = 1.0
        xs_dict["height"] = 1.0
        xuid = self.parent.xsect_coll.add_entity_from_dict(entity_dict=xs_dict)

        # Fit frame to source entity bounds projected to the section plane.
        b = bounds
        corners = np.array(
            [
                [b[0], b[2], b[4]],
                [b[0], b[2], b[5]],
                [b[0], b[3], b[4]],
                [b[0], b[3], b[5]],
                [b[1], b[2], b[4]],
                [b[1], b[2], b[5]],
                [b[1], b[3], b[4]],
                [b[1], b[3], b[5]],
            ],
            dtype=float,
        )
        strike_vector = self.parent.xsect_coll.get_uid_strike_vect(section_uid=xuid)
        dip_vector = self.parent.xsect_coll.get_uid_dip_vect(section_uid=xuid)
        U = (corners - origin) @ strike_vector
        V = (corners - origin) @ dip_vector

        min_u = float(np.min(U))
        max_u = float(np.max(U))
        min_v = float(np.min(V))
        max_v = float(np.max(V))

        # Small padding avoids a frame touching data bounds exactly.
        pad = 0.02 * max(max_u - min_u, max_v - min_v)
        if pad <= 0.0:
            pad = 1.0
        min_u -= pad
        max_u += pad
        min_v -= pad
        max_v += pad

        fitted_origin = origin + min_u * strike_vector + min_v * dip_vector
        self.parent.xsect_coll.set_uid_length(xuid, float(max_u - min_u))
        self.parent.xsect_coll.set_uid_width(xuid, float(max_v - min_v))
        self.parent.xsect_coll.set_uid_origin_x(xuid, float(fitted_origin[0]))
        self.parent.xsect_coll.set_uid_origin_y(xuid, float(fitted_origin[1]))
        self.parent.xsect_coll.set_uid_origin_z(xuid, float(fitted_origin[2]))
        self.parent.xsect_coll.set_geometry(uid=xuid)
        self.parent.xsect_coll.modelReset.emit()
        self.parent.signals.geom_modified.emit([xuid], self.parent.xsect_coll)
        return xuid

    def _open_xsection_view_for_uid(self, xuid):
        """Open an XSection view focused on the provided cross-section uid."""
        if not xuid:
            return
        try:
            self.parent._next_xsection_uid = xuid
            if hasattr(self.parent, "actionXSectionView"):
                self.parent.actionXSectionView.trigger()
                return
        except Exception:
            pass
        try:
            from .dock_window import DockWindow

            self.parent._next_xsection_uid = xuid
            DockWindow(parent=self.parent, window_type="ViewXsection")
        except Exception:
            pass

    def _add_xsection_data_from_entity(self, entity_name, xuid):
        """
        Build and attach XSection data from a slicable entity.
        Structured volumes are converted to XsVoxet; non-structured meshes fall back
        to a cutter-based geologic section entity.
        """
        try:
            import numpy as np
            from scipy.interpolate import griddata as sp_griddata
            from vtk import vtkImageData
            from vtkmodules.vtkFiltersCore import (
                vtkCleanPolyData,
                vtkCutter,
                vtkStripper,
            )
            from ..entities_factory import TriSurf, XsPolyLine, XsVertexSet, XsVoxet

            if ":" not in entity_name:
                return None

            prefix, plain_name = entity_name.split(": ", 1)
            collection_map = {
                "Mesh": "mesh3d_coll",
                "Geological": "geol_coll",
                "Cross-section": "xsect_coll",
                "Boundary": "boundary_coll",
                "DOM": "dom_coll",
                "Image": "image_coll",
                "Well": "well_coll",
                "Fluid": "fluid_coll",
                "Background": "backgrnd_coll",
            }
            coll_name = collection_map.get(prefix)
            if not coll_name or not hasattr(self.parent, coll_name):
                return None

            source_coll = getattr(self.parent, coll_name)
            src_uids = source_coll.get_name_uid(plain_name)
            if not src_uids:
                return None
            src_uid = src_uids[0]

            src_obj = source_coll.get_uid_vtk_obj(src_uid)
            if src_obj is None:
                return None

            def cut_section(plane):
                cutter = vtkCutter()
                cutter.SetInputData(src_obj)
                cutter.SetCutFunction(plane)
                cutter.Update()
                cut = cutter.GetOutput()
                if cut.GetNumberOfPoints():
                    return cut
                # VTK may produce an empty cut exactly on a dataset boundary.
                bounds = np.asarray(src_obj.GetBounds(), dtype=float)
                corners = np.array([[x, y, z] for x in bounds[:2] for y in bounds[2:4] for z in bounds[4:6]])
                normal = np.asarray(plane.GetNormal(), dtype=float)
                normal /= np.linalg.norm(normal)
                origin = np.asarray(plane.GetOrigin(), dtype=float)
                distances = (corners - origin) @ normal
                epsilon = max(np.linalg.norm(bounds[1::2] - bounds[::2]) * 1e-7, 1e-9)
                if min(abs(distances.min()), abs(distances.max())) > epsilon:
                    return cut
                inward = np.sign((corners.mean(axis=0) - origin) @ normal)
                if not inward:
                    return cut
                from vtk import vtkPlane

                offset_plane = vtkPlane()
                offset_plane.SetNormal(normal)
                offset_plane.SetOrigin(origin + inward * epsilon * normal)
                cutter.SetCutFunction(offset_plane)
                cutter.Update()
                cut = cutter.GetOutput()
                if cut.GetNumberOfPoints():
                    points = numpy_support.vtk_to_numpy(cut.GetPoints().GetData()).astype(float)
                    points -= ((points - origin) @ normal)[:, None] * normal
                    cut.GetPoints().SetData(numpy_support.numpy_to_vtk(points, deep=True))
                return cut

            try:
                src_topology = source_coll.get_uid_topology(src_uid)
            except Exception:
                src_topology = ""

            try:
                source_scenario = source_coll.get_uid_scenario(src_uid)
            except Exception:
                source_scenario = "undef"

            try:
                source_props = list(source_coll.get_uid_properties_names(src_uid))
            except Exception:
                source_props = []
            try:
                source_comps = list(source_coll.get_uid_properties_components(src_uid))
            except Exception:
                source_comps = []

            def _unique_name(collection, base_name):
                existing_names = set(collection.df["name"].tolist())
                out_name = base_name
                idx = 1
                while out_name in existing_names:
                    idx += 1
                    out_name = f"{base_name}_{idx}"
                return out_name

            structured_topologies = {"Seismics", "Image3D", "Voxet", "XsVoxet"}
            if src_topology in structured_topologies:
                scalar_name = None
                try:
                    if (
                        hasattr(self, "slice_prop_by_entity")
                        and entity_name in self.slice_prop_by_entity
                    ):
                        cand = self.slice_prop_by_entity[entity_name]
                        if (
                            cand
                            and cand not in ["none", "X", "Y", "Z"]
                            and not cand.endswith("]")
                        ):
                            scalar_name = cand
                except Exception:
                    pass
                if scalar_name is None and source_props:
                    scalar_name = source_props[0]

                plane = self.parent.xsect_coll.get_uid_vtk_plane(xuid)
                cut_out = cut_section(plane)
                if cut_out is None or cut_out.GetNumberOfPoints() <= 0:
                    return None

                point_data = cut_out.GetPointData()
                arr = point_data.GetArray(scalar_name) if scalar_name else None
                if arr is None:
                    arr = point_data.GetArray(0)
                    if arr is None:
                        return None
                    scalar_name = arr.GetName() if arr.GetName() else scalar_name
                else:
                    point_data.SetActiveScalars(scalar_name)

                values = numpy_support.vtk_to_numpy(arr)
                if values.ndim > 1:
                    values = values[:, 0]
                values = values.reshape((-1,))

                cutter_bounds = np.array(cut_out.GetBounds(), dtype=float)
                if np.any(~np.isfinite(cutter_bounds)):
                    return None

                try:
                    src_dims = [0, 0, 0]
                    src_obj.GetDimensions(src_dims)
                    strike = float(self.parent.xsect_coll.get_uid_strike(xuid))
                    normal = np.asarray(
                        self.parent.xsect_coll.get_uid_normal_vect(section_uid=xuid),
                        dtype=float,
                    )
                    normal_abs = np.abs(normal)
                    axis_idx = int(np.argmax(normal_abs))
                    if axis_idx == 0:  # X-normal slice
                        dim_w = int(max(2, src_dims[1]))
                        dim_z = int(max(2, src_dims[2]))
                        spacing_z = abs(
                            (src_obj.GetBounds()[5] - src_obj.GetBounds()[4])
                            / max(src_dims[2] - 1, 1)
                        )
                    elif axis_idx == 1:  # Y-normal slice
                        dim_w = int(max(2, src_dims[0]))
                        dim_z = int(max(2, src_dims[2]))
                        spacing_z = abs(
                            (src_obj.GetBounds()[5] - src_obj.GetBounds()[4])
                            / max(src_dims[2] - 1, 1)
                        )
                    else:  # Z-normal slice
                        dim_w = int(max(2, src_dims[0]))
                        dim_z = int(max(2, src_dims[1]))
                        spacing_z = abs(
                            (src_obj.GetBounds()[3] - src_obj.GetBounds()[2])
                            / max(src_dims[1] - 1, 1)
                        )
                except Exception:
                    strike = float(self.parent.xsect_coll.get_uid_strike(xuid))
                    npts = int(cut_out.GetNumberOfPoints())
                    dim_z = int(max(2, round(np.sqrt(max(npts, 4)))))
                    dim_w = int(max(2, round(max(npts, 4) / dim_z)))
                    spacing_z = abs(cutter_bounds[5] - cutter_bounds[4]) / max(
                        dim_z - 1, 1
                    )

                spacing_w = np.sqrt(
                    (cutter_bounds[1] - cutter_bounds[0]) ** 2
                    + (cutter_bounds[3] - cutter_bounds[2]) ** 2
                ) / max(dim_w - 1, 1)
                if spacing_w <= 0:
                    spacing_w = 1.0
                if spacing_z <= 0:
                    spacing_z = 1.0

                if strike <= 90:
                    origin = [cutter_bounds[0], cutter_bounds[2], cutter_bounds[4]]
                    direction_matrix = [
                        np.sin(strike * np.pi / 180),
                        0,
                        -(np.cos(strike * np.pi / 180)),
                        np.cos(strike * np.pi / 180),
                        0,
                        np.sin(strike * np.pi / 180),
                        0,
                        1,
                        0,
                    ]
                elif strike <= 180:
                    origin = [cutter_bounds[1], cutter_bounds[2], cutter_bounds[4]]
                    direction_matrix = [
                        -(np.sin(strike * np.pi / 180)),
                        0,
                        -(np.cos(strike * np.pi / 180)),
                        -(np.cos(strike * np.pi / 180)),
                        0,
                        np.sin(strike * np.pi / 180),
                        0,
                        1,
                        0,
                    ]
                elif strike <= 270:
                    origin = [cutter_bounds[0], cutter_bounds[2], cutter_bounds[4]]
                    direction_matrix = [
                        -(np.sin(strike * np.pi / 180)),
                        0,
                        -(np.cos(strike * np.pi / 180)),
                        -(np.cos(strike * np.pi / 180)),
                        0,
                        np.sin(strike * np.pi / 180),
                        0,
                        1,
                        0,
                    ]
                else:
                    origin = [cutter_bounds[1], cutter_bounds[2], cutter_bounds[4]]
                    direction_matrix = [
                        np.sin(strike * np.pi / 180),
                        0,
                        -(np.cos(strike * np.pi / 180)),
                        np.cos(strike * np.pi / 180),
                        0,
                        np.sin(strike * np.pi / 180),
                        0,
                        1,
                        0,
                    ]

                probe_image = vtkImageData()
                probe_image.SetOrigin(origin)
                probe_image.SetSpacing([float(spacing_w), float(spacing_z), 0.0])
                probe_image.SetDimensions([int(dim_w), int(dim_z), 1])
                probe_image.SetDirectionMatrix(direction_matrix)

                xyz_cutter = numpy_support.vtk_to_numpy(cut_out.GetPoints().GetData())
                n_probe_pts = probe_image.GetNumberOfPoints()
                xyz_probe = np.zeros((n_probe_pts, 3), dtype=float)
                for i in range(n_probe_pts):
                    xyz_probe[i, :] = probe_image.GetPoint(i)

                regular_values = sp_griddata(
                    points=xyz_cutter, values=values, xi=xyz_probe, method="nearest"
                )
                if regular_values is None:
                    return None

                vtk_vals = numpy_support.numpy_to_vtk(np.asarray(regular_values))
                vtk_vals.SetName(scalar_name)
                probe_image.GetPointData().AddArray(vtk_vals)
                probe_image.GetPointData().SetActiveScalars(scalar_name)

                obj_dict = deepcopy(self.parent.mesh3d_coll.entity_dict)
                base_name = (
                    f"{plain_name}_xs_{self.parent.xsect_coll.get_uid_name(xuid)}"
                )
                obj_dict["name"] = _unique_name(self.parent.mesh3d_coll, base_name)
                obj_dict["scenario"] = source_scenario
                obj_dict["topology"] = "XsVoxet"
                obj_dict["parent_uid"] = xuid
                obj_dict["properties_names"] = [scalar_name]
                obj_dict["properties_components"] = [1]
                obj_dict["properties_types"] = ["float"]
                obj_dict["vtk_obj"] = XsVoxet(x_section_uid=xuid, parent=self.parent)
                obj_dict["vtk_obj"].ShallowCopy(probe_image)
                if obj_dict["vtk_obj"].points_number <= 0:
                    return None
                return self.parent.mesh3d_coll.add_entity_from_dict(obj_dict)

            # Generic mesh fallback: create section polyline/surface from cutter output.
            plane = self.parent.xsect_coll.get_uid_vtk_plane(xuid)
            cut_out = cut_section(plane)
            if cut_out is None or cut_out.GetNumberOfPoints() <= 0:
                return None

            base_name = f"{plain_name}_xs_{self.parent.xsect_coll.get_uid_name(xuid)}"
            obj_dict = deepcopy(self.parent.geol_coll.entity_dict)
            obj_dict["name"] = _unique_name(self.parent.geol_coll, base_name)
            obj_dict["scenario"] = source_scenario
            obj_dict["role"] = "undef"
            obj_dict["feature"] = "undef"
            obj_dict["parent_uid"] = xuid
            obj_dict["properties_names"] = source_props
            obj_dict["properties_components"] = source_comps

            line_data = None
            if cut_out.GetNumberOfLines() > 0:
                clean = vtkCleanPolyData()
                clean.SetInputData(cut_out)
                clean.SetTolerance(0.0)
                clean.Update()
                stripper = vtkStripper()
                stripper.JoinContiguousSegmentsOn()
                stripper.SetInputConnection(clean.GetOutputPort())
                stripper.Update()
                stripped = stripper.GetOutput()
                if (
                    stripped
                    and stripped.GetNumberOfPoints() > 0
                    and stripped.GetNumberOfLines() > 0
                ):
                    line_data = stripped

            if line_data is not None:
                obj_dict["topology"] = "XsPolyLine"
                obj_dict["vtk_obj"] = XsPolyLine(x_section_uid=xuid, parent=self.parent)
                obj_dict["vtk_obj"].DeepCopy(line_data)
            elif cut_out.GetNumberOfPolys() > 0:
                obj_dict["topology"] = "TriSurf"
                obj_dict["vtk_obj"] = TriSurf()
                obj_dict["vtk_obj"].DeepCopy(cut_out)
            else:
                obj_dict["topology"] = "XsVertexSet"
                obj_dict["vtk_obj"] = XsVertexSet(
                    x_section_uid=xuid, parent=self.parent
                )
                obj_dict["vtk_obj"].DeepCopy(cut_out)

            try:
                for data_key in obj_dict["vtk_obj"].point_data_keys:
                    if data_key not in obj_dict["properties_names"]:
                        obj_dict["vtk_obj"].remove_point_data(data_key)
            except Exception:
                pass

            if obj_dict["vtk_obj"].GetNumberOfPoints() <= 0:
                return None
            return self.parent.geol_coll.add_entity_from_dict(obj_dict)
        except Exception:
            self.print_terminal(
                "Warning: could not attach section data for new X-Section."
            )
            return None

    def _set_tree_checked_for_uid(self, coll_name, uid, checked: bool):
        """Programmatically set the checkbox state in the collection tree for a given uid."""
        try:
            # Resolve the tree widget from the collection name
            tree_name = self.collection_tree_dict.get(coll_name)
            if not tree_name:
                return
            tree = getattr(self, tree_name, None)
            if not tree:
                return
            # Block signals to avoid feedback loops
            tree.blockSignals(True)
            for item in tree.findItems("", Qt.MatchContains | Qt.MatchRecursive):
                if tree.get_item_uid(item) == uid:
                    item.setCheckState(0, Qt.Checked if checked else Qt.Unchecked)
                    break
            tree.blockSignals(False)
            # Emit consolidated state to keep view in sync
            tree.emit_checkbox_toggled()
        except Exception:
            pass

    def _legend_color_for_uid(self, uid):
        """Return normalized RGB color for an entity uid based on its collection legend."""
        try:
            coll_name = self.actors_df.loc[
                self.actors_df["uid"] == uid, "collection"
            ].values[0]
            collection = getattr(self.parent, coll_name)
            if coll_name in ["geol_coll", "fluid_coll", "backgrnd_coll", "well_coll"]:
                leg = collection.get_uid_legend(uid=uid)
            else:
                leg = collection.get_legend()
            r = leg["color_R"] / 255
            g = leg["color_G"] / 255
            b = leg["color_B"] / 255
            return [r, g, b]
        except Exception:
            return None

    def initialize_menu_tools(self):
        """Add 3D-specific menu tools."""
        # Call parent's initialize_menu_tools first to ensure menus and toolbars are created
        super().initialize_menu_tools()

        self.actionAuto_picking = QAction("Auto-Pick", self)
        self.actionAuto_picking.triggered.connect(
            lambda: self.run_point_cloud_tool(auto_pick)
        )
        self.menuSelect.addAction(self.actionAuto_picking)

        # Remove 2D line drawing from 3D view (use "Draw line (3D mode)" instead)
        if hasattr(self, "drawLineButton"):
            self.drawLineButton.setEnabled(False)
            self.drawLineButton.setVisible(False)
            if hasattr(self, "menuCreate"):
                self.menuCreate.removeAction(self.drawLineButton)

        # Re-add 3D line drawing with point-picking (ensure proper connection)
        if hasattr(self, "drawLine3DButton") and hasattr(self, "menuCreate"):
            self.menuCreate.removeAction(self.drawLine3DButton)
        from ..two_d_lines import draw_line_3d

        self.drawLine3DButton = QAction("Draw line (3D mode)", self)
        self.drawLine3DButton.triggered.connect(lambda: draw_line_3d(self))
        self.menuCreate.addAction(self.drawLine3DButton)

        self.actionExtendSurface = QAction("Extend surface", self)
        self.actionExtendSurface.triggered.connect(self.open_extend_surface_dialog)
        self.menuModify.addAction(self.actionExtendSurface)

        self.actionCalculate_dip_dir = QAction(
            "Calculate dips and directions (PC)", self
        )
        self.actionCalculate_dip_dir.triggered.connect(
            lambda: self.run_point_cloud_tool(normals2dd)
        )
        self.menuCreate.addAction(self.actionCalculate_dip_dir)

        self.actionCreate_facet = QAction("Create mesh (PC)", self)
        self.actionCreate_facet.triggered.connect(
            lambda: self.run_point_cloud_tool(facets_pc)
        )
        self.menuCreate.addAction(self.actionCreate_facet)

        self.actionCut_Pc = QAction("Cut Point Cloud", self)
        self.actionCut_Pc.triggered.connect(lambda: self.run_point_cloud_tool(cut_pc))
        self.menuModify.addAction(self.actionCut_Pc)

        self.actionDecimate_Pc = QAction("Decimate Point Cloud", self)
        self.actionDecimate_Pc.triggered.connect(self.decimate_selected_pc)
        self.menuModify.addAction(self.actionDecimate_Pc)

        self.actionSegment_Pc = QAction("Segment Point Cloud", self)
        self.actionSegment_Pc.triggered.connect(
            lambda: self.run_point_cloud_tool(segment_pc)
        )
        self.menuModify.addAction(self.actionSegment_Pc)

        self.actionProperty_filter = QAction("Filter Point Cloud with a property", self)
        self.actionProperty_filter.triggered.connect(
            lambda: self.run_point_cloud_tool(thresh_filt)
        )
        self.menuModify.addAction(self.actionProperty_filter)

        self.actionCalibrate_Pc = QAction(
            "Calculate distance with the best plane", self
        )
        self.actionCalibrate_Pc.triggered.connect(
            lambda: self.run_point_cloud_tool(calibration_pc)
        )
        self.menuAnalysis.addAction(self.actionCalibrate_Pc)

        # Create Mesh Tools menu if it doesn't exist
        if not hasattr(self, "menuMeshTools"):
            self.menuMeshTools = QMenu("Mesh Tools", self)
            self.menuBar().addMenu(self.menuMeshTools)

        # Add unified mesh slicer action
        self.actionMeshSlicer = QAction("Mesh Slicer", self)
        self.actionMeshSlicer.triggered.connect(self.show_mesh_slicer_dialog)

        # Add to menu
        self.menuMeshTools.addAction(self.actionMeshSlicer)

        self.actionHorizonCrossings = QAction("Horizon crossing inspector", self)
        self.actionHorizonCrossings.triggered.connect(self.show_horizon_crossing_dialog)
        self.menuMeshTools.addAction(self.actionHorizonCrossings)

        self.actionFaultCut = QAction("Cut horizons at faults (remove ramp)", self)
        self.actionFaultCut.triggered.connect(self.show_fault_cut_dialog)
        self.menuMeshTools.addAction(self.actionFaultCut)

    def show_fault_cut_dialog(self):
        """Open the tool that removes horizon ramps along faults and rebuilds clean cut-offs."""
        from ..helpers.fault_cut import open_fault_cut_dialog

        open_fault_cut_dialog(self)

    def show_horizon_crossing_dialog(self):
        """Open the horizon crossing inspector (gap colouring, crossing lines, explode)."""
        from ..helpers.horizon_crossings import open_horizon_crossing_dialog

        open_horizon_crossing_dialog(self)

    def _resolve_extend_surface_selection(self):
        """Find the single selected geological entity in the table or 3D view."""
        selected = []
        if self.parent.shown_table == "tabGeology":
            selected = self.parent.get_selected_uids_from_table(
                self.parent.GeologyTableView
            )
        if not selected:
            selected = list(getattr(self, "selected_uids", []))
        geological_uids = set(self.parent.geol_coll.df["uid"])
        if len(selected) != 1 or selected[0] not in geological_uids:
            self.print_terminal(
                "Select exactly one geological surface or line to extend."
            )
            return None
        return selected[0]

    @staticmethod
    def _default_extension_distance(vtk_obj):
        bounds = vtk_obj.GetBounds()
        size = np_array(
            [bounds[1] - bounds[0], bounds[3] - bounds[2], bounds[5] - bounds[4]],
            dtype=float,
        )
        return max(float(np_linalg.norm(size)) * 0.1, 0.001)

    def _build_extended_geology_entity(
        self, vtk_obj, topology, direction, distance, side
    ):
        result = extend_geology_entity(vtk_obj, topology, direction, distance, side)
        if result is None:
            self.print_terminal(
                "Cannot extend this entity with the selected vector and side."
            )
        return result

    def _build_extension_preview_geometry(
        self, vtk_obj, topology, direction, distance, side
    ):
        result = extend_geology_entity(vtk_obj, topology, direction, distance, side)
        if result is None:
            return None
        # Show only the added cells; overlaying the source causes depth flicker.
        return (
            pv.wrap(result)
            .extract_cells(range(vtk_obj.GetNumberOfCells(), result.GetNumberOfCells()))
            .extract_surface()
        )

    def _cleanup_extend_surface_preview(self):
        self.plotter.remove_actor("_extend_surface_preview", render=False)
        self.plotter.remove_actor("_extend_surface_preview_edge", render=False)
        self.plotter.render()

    def _show_extend_surface_preview(self, uid, vtk_obj, outline=False):
        self.plotter.remove_actor("_extend_surface_preview", render=False)
        self.plotter.remove_actor("_extend_surface_preview_edge", render=False)
        if vtk_obj is not None:
            self.plotter.add_mesh(
                vtk_obj,
                name="_extend_surface_preview",
                color="cyan",
                opacity=0.35 if outline else 0.5,
                pickable=False,
                render=False,
            )
            if outline:
                # boundary dilation moves the existing boundary: show the new boundary line
                edge = pv.wrap(vtk_obj).extract_feature_edges(
                    boundary_edges=True,
                    feature_edges=False,
                    manifold_edges=False,
                    non_manifold_edges=False,
                )
                if edge.n_cells:
                    self.plotter.add_mesh(
                        edge,
                        name="_extend_surface_preview_edge",
                        color="cyan",
                        line_width=5,
                        render_lines_as_tubes=True,
                        pickable=False,
                        render=False,
                    )
        self.plotter.render()

    def open_extend_surface_dialog(self):
        """Open a live-preview tool to extend the selected geological surface/line."""
        uid = self._resolve_extend_surface_selection()
        if not uid:
            return
        vtk_obj = self.parent.geol_coll.get_uid_vtk_obj(uid)
        topology = self.parent.geol_coll.get_uid_topology(uid)
        role = self.parent.geol_coll.get_uid_role(uid)
        name = self.parent.geol_coll.get_uid_name(uid)

        if topology not in ["TriSurf", "PolyLine"]:
            self.print_terminal(
                "Extend surface currently supports geological TriSurf and PolyLine objects only."
            )
            return

        if hasattr(self, "extend_surface_dialog") and self.extend_surface_dialog:
            try:
                self.extend_surface_dialog.close()
            except Exception:
                pass

        default_distance = self._default_extension_distance(vtk_obj=vtk_obj)
        attitude = mean_attitude(vtk_obj, topology)
        is_surface = topology == "TriSurf"

        dialog = QDialog(self)
        dialog.setModal(False)
        dialog.setWindowTitle("Extend surface")
        dialog.resize(480, 300)
        layout = QVBoxLayout(dialog)

        # --- Selection: what is being extended and how it is oriented -------
        info_group = QGroupBox("Selection", dialog)
        info_layout = QFormLayout(info_group)
        info_layout.addRow("Entity:", QLabel(f"{name} [{topology}]"))
        info_layout.addRow("Role:", QLabel(role if role else "undef"))
        if is_surface:
            attitude_txt = (
                "undefined"
                if attitude is None
                else f"dip {attitude[0]:.1f}° → {attitude[1]:05.1f}°  "
                f"(strike {attitude[2]:05.1f}°, RHR)"
            )
            info_layout.addRow("Mean attitude:", QLabel(attitude_txt))
        else:
            attitude_txt = (
                "undefined"
                if attitude is None
                else f"trend {attitude[0]:05.1f}°, plunge {attitude[1]:.1f}°"
            )
            info_layout.addRow("Line orientation:", QLabel(attitude_txt))
        layout.addWidget(info_group)

        # --- Method ---------------------------------------------------------
        method_group = QGroupBox("Method", dialog)
        method_layout = QVBoxLayout(method_group)
        mode_combo = QComboBox(method_group)
        mode_combo.addItem("Directional extension", "vector")
        if is_surface:
            mode_combo.addItem("Boundary dilation (all edges outward)", "dilation")
        mode_combo.setToolTip(
            "Directional: grow the selected boundaries toward a geological "
            "direction, following the local surface slope.\n"
            "Boundary dilation: move every open edge outward by the distance, in steps."
        )
        method_layout.addWidget(mode_combo)
        live_preview_check = QCheckBox("Live preview", method_group)
        live_preview_check.setChecked(True)
        method_layout.addWidget(live_preview_check)
        layout.addWidget(method_group)

        # --- Directional extension ----------------------------------------------
        direction_group = QGroupBox("Directional extension", dialog)
        direction_form = QFormLayout(direction_group)

        preset_combo = QComboBox(direction_group)
        if is_surface:
            preset_combo.addItem("Down-dip", "down_dip")
            preset_combo.addItem("Up-dip", "up_dip")
            preset_combo.addItem("Along strike", "strike")
        else:
            preset_combo.addItem("Along line", "along_line")
        preset_combo.addItem("Custom trend / plunge", "custom")
        preset_combo.setToolTip(
            "Presets use the mean attitude of the selection. Editing trend or "
            "plunge switches to Custom."
        )
        direction_form.addRow("Direction:", preset_combo)

        trend_spin = QDoubleSpinBox(direction_group)
        trend_spin.setRange(0.0, 360.0)
        trend_spin.setWrapping(True)
        trend_spin.setDecimals(1)
        trend_spin.setSingleStep(5.0)
        trend_spin.setSuffix(" °")
        trend_spin.setToolTip("Azimuth of the growth direction, clockwise from north (+Y).")
        direction_form.addRow("Trend (azimuth):", trend_spin)

        plunge_spin = QDoubleSpinBox(direction_group)
        plunge_spin.setRange(-90.0, 90.0)
        plunge_spin.setDecimals(1)
        plunge_spin.setSingleStep(5.0)
        plunge_spin.setSuffix(" °")
        plunge_spin.setToolTip(
            "Angle below horizontal: positive = downward, negative = upward."
        )
        direction_form.addRow("Plunge:", plunge_spin)

        distance_spin = QDoubleSpinBox(direction_group)
        distance_spin.setDecimals(3)
        distance_spin.setRange(0.0, 1e9)
        distance_spin.setSingleStep(max(default_distance / 10.0, 0.001))
        distance_spin.setValue(default_distance)
        distance_spin.setToolTip(
            "Extension length in model units. On surfaces the growth follows the "
            "local slope, so this is measured along the surface."
        )
        direction_form.addRow("Distance:", distance_spin)

        side_combo = QComboBox(direction_group)
        if is_surface:
            side_combo.addItem("Leading edge (toward direction)", "positive")
            side_combo.addItem("Trailing edge (opposite)", "negative")
            side_combo.addItem("Both edges", "both")
        else:
            side_combo.addItem("End", "positive")
            side_combo.addItem("Start", "negative")
            side_combo.addItem("Both ends", "both")
        side_combo.setCurrentIndex(2)
        direction_form.addRow("Extend:", side_combo)

        vector_label = QLabel(direction_group)
        vector_label.setToolTip("Resulting offset in model coordinates.")
        direction_form.addRow("ΔX, ΔY, ΔZ:", vector_label)
        layout.addWidget(direction_group)

        # --- Boundary dilation ----------------------------------------------
        dilation_group = QGroupBox("Boundary dilation", dialog)
        dilation_form = QFormLayout(dilation_group)
        dilation_distance_spin = QDoubleSpinBox(dilation_group)
        dilation_distance_spin.setDecimals(1)
        dilation_distance_spin.setRange(0.0, 1e9)
        dilation_distance_spin.setSingleStep(max(round(default_distance / 10.0, 1), 1.0))
        # Boundary dilation only moves the boundary vertices (the edge triangles stretch), so keep
        # the default modest: a fifth of the directional default.
        dilation_distance_spin.setValue(round(default_distance / 5.0, 1))
        dilation_distance_spin.setToolTip(
            "Total distance every open edge moves outwards, parallel to its boundary triangles."
        )
        dilation_form.addRow("Distance:", dilation_distance_spin)
        iterations_spin = QSpinBox(dilation_group)
        iterations_spin.setRange(1, 1000)
        iterations_spin.setValue(10)
        iterations_spin.setToolTip(
            "The distance is applied in this many steps (distance / steps each); "
            "more steps follow the boundary shape more smoothly."
        )
        dilation_form.addRow("Steps:", iterations_spin)
        if is_surface:
            layout.addWidget(dilation_group)

        buttons_layout = QHBoxLayout()
        apply_button = QPushButton("Apply", dialog)
        close_button = QPushButton("Close", dialog)
        buttons_layout.addWidget(apply_button)
        buttons_layout.addWidget(close_button)
        layout.addLayout(buttons_layout)

        def preset_trend_plunge(preset):
            if attitude is None:
                return None
            if preset == "down_dip":
                return attitude[1], attitude[0]
            if preset == "up_dip":
                return (attitude[1] + 180.0) % 360.0, -attitude[0]
            if preset == "strike":
                return attitude[2], 0.0
            if preset == "along_line":
                return attitude
            return None

        def get_direction():
            return direction_from_trend_plunge(trend_spin.value(), plunge_spin.value())

        def update_controls():
            dilation_mode = mode_combo.currentData() == "dilation"
            direction_group.setEnabled(not dilation_mode)
            dilation_group.setEnabled(dilation_mode)
            offset = get_direction() * distance_spin.value()
            vector_label.setText(
                f"{offset[0]:.3f}, {offset[1]:.3f}, {offset[2]:.3f}"
            )

        def build(preview):
            if mode_combo.currentData() == "dilation":
                steps = iterations_spin.value()
                tol = float(dilation_distance_spin.value()) / steps
                if tol <= 0.0:
                    return None
                out_obj = vtk_obj
                for _ in range(steps):
                    out_obj = out_obj.boundary_dilation(tol=tol)
                return out_obj
            builder = (
                self._build_extension_preview_geometry
                if preview
                else self._build_extended_geology_entity
            )
            return builder(
                vtk_obj=vtk_obj,
                topology=topology,
                direction=get_direction(),
                distance=float(distance_spin.value()),
                side=side_combo.currentData(),
            )

        def update_preview():
            update_controls()
            if not live_preview_check.isChecked():
                self._cleanup_extend_surface_preview()
                return
            try:
                preview_obj = build(preview=True)
            except Exception as exc:
                self.print_terminal(f"Extend surface preview failed: {exc}")
                self._cleanup_extend_surface_preview()
                return
            self._show_extend_surface_preview(
                uid=uid,
                vtk_obj=preview_obj,
                outline=mode_combo.currentData() == "dilation",
            )

        def apply_preset():
            values = preset_trend_plunge(preset_combo.currentData())
            if values is not None:
                for spin, value in ((trend_spin, values[0]), (plunge_spin, values[1])):
                    spin.blockSignals(True)
                    spin.setValue(float(value))
                    spin.blockSignals(False)
            update_preview()

        def angles_edited():
            if preset_combo.currentData() != "custom":
                preset_combo.blockSignals(True)
                preset_combo.setCurrentIndex(preset_combo.findData("custom"))
                preset_combo.blockSignals(False)
            update_preview()

        # Faults usually need growth down-dip (to depth); other surfaces
        # along strike. Without a defined attitude fall back to Custom.
        initial_preset = (
            "custom"
            if attitude is None
            else "along_line"
            if not is_surface
            else "down_dip"
            if role == "fault"
            else "strike"
        )
        preset_combo.setCurrentIndex(preset_combo.findData(initial_preset))
        values = preset_trend_plunge(initial_preset)
        if values is not None:
            trend_spin.setValue(float(values[0]))
            plunge_spin.setValue(float(values[1]))

        preset_combo.currentIndexChanged.connect(apply_preset)
        trend_spin.valueChanged.connect(angles_edited)
        plunge_spin.valueChanged.connect(angles_edited)
        distance_spin.valueChanged.connect(update_preview)
        side_combo.currentIndexChanged.connect(update_preview)
        mode_combo.currentIndexChanged.connect(update_preview)
        iterations_spin.valueChanged.connect(update_preview)
        dilation_distance_spin.valueChanged.connect(update_preview)
        live_preview_check.toggled.connect(update_preview)

        def apply_extension():
            out_obj = build(preview=False)
            if out_obj is None:
                return
            self._cleanup_extend_surface_preview()
            self.parent.geol_coll.replace_vtk(uid=uid, vtk_object=out_obj)
            dialog.close()

        def close_dialog():
            self._cleanup_extend_surface_preview()
            dialog.close()

        def dialog_finished(*_args):
            self._cleanup_extend_surface_preview()
            if getattr(self, "extend_surface_dialog", None) is dialog:
                self.extend_surface_dialog = None

        apply_button.clicked.connect(apply_extension)
        close_button.clicked.connect(close_dialog)
        dialog.finished.connect(dialog_finished)

        self.extend_surface_dialog = dialog
        update_preview()
        dialog.show()

    def sync_point_cloud_selection(self):
        """Sync old point-cloud tools with current DOM tree/table selection."""
        if self.selected_uids:
            return

        dom_selected_uids = getattr(self.parent.dom_coll, "selected_uids", [])
        if dom_selected_uids:
            self.selected_uids = dom_selected_uids.copy()
            return

        if getattr(self.parent, "shown_table", None) == "tabDOMs":
            self.selected_uids = self.parent.selected_uids

    def run_point_cloud_tool(self, tool):
        """Run a point-cloud tool after syncing DOM selection into the view."""
        self.sync_point_cloud_selection()
        tool(self)

    def decimate_selected_pc(self):
        """Decimate the selected point cloud and add the result as a DOM entity."""
        self.sync_point_cloud_selection()
        if len(self.selected_uids) == 0:
            print("No entities selected, make sure to have the right tab open")
            return

        uid = self.selected_uids[0]
        vtk_obj = self.parent.dom_coll.get_uid_vtk_obj(uid)
        if not hasattr(vtk_obj, "GetNumberOfPoints"):
            print("Entity not point cloud or multiple entities visible")
            return

        fac, ok = QInputDialog.getDouble(
            self,
            "Decimate point cloud",
            "Fraction of points to keep (0-1):",
            0.5,
            0.0,
            1.0,
            3,
        )
        if not ok:
            return

        decimated = decimate_pc(vtk_obj, fac)
        if decimated is None:
            return

        entity_dict = deepcopy(self.parent.dom_coll.entity_dict)
        entity_dict["uid"] = str(uuid4())
        entity_dict["name"] = (
            self.parent.dom_coll.get_uid_name(uid) + f"_decimated_{fac:g}"
        )
        entity_dict["topology"] = "PCDom"
        entity_dict["properties_names"] = self.parent.dom_coll.get_uid_properties_names(
            uid
        )
        entity_dict["properties_components"] = (
            self.parent.dom_coll.get_uid_properties_components(uid)
        )
        entity_dict["vtk_obj"] = decimated
        self.parent.dom_coll.add_entity_from_dict(entity_dict=entity_dict)
        self.clear_selection()

    def toggle_mesh_manipulation(
        self,
        enabled,
        u_slider,
        v_slider,
        w_slider,
        u_value,
        v_value,
        w_value,
        entity_combo,
        u_slice_check,
        v_slice_check,
        w_slice_check,
        update_slice_func=None,
        u_input=None,
        v_input=None,
        w_input=None,
        is_refresh=False,
        calculate_real_position=None,
    ):
        """Toggle mesh manipulation mode."""
        print(
            f"Toggle mesh manipulation called with enabled={enabled}, is_refresh={is_refresh}"
        )

        # Initialize plane_widgets as a list if it doesn't exist
        if not hasattr(self, "plane_widgets"):
            self.plane_widgets = []

        # Define the callback creator function FIRST (before using it)
        def create_callback(slice_type, slider, value_label, value_input):
            def callback(normal, origin):
                # Get entity bounds
                entity_name = entity_combo.currentText()
                entity = self.get_entity_by_name(entity_name)
                if not entity:
                    return

                pv_entity = pv.wrap(entity)
                bounds = pv_entity.bounds

                # Calculate normalized position based on current origin
                normalized_pos = self._normalized_slicer_position_from_point(
                    dataset=pv_entity,
                    slice_type=slice_type,
                    point=origin,
                    display_coordinates=True,
                )

                # Clamp slightly inside [0,1] to prevent disappearing at exact bounds
                eps = getattr(self, "_slice_edge_epsilon", 1e-6)
                if normalized_pos <= 0.0:
                    normalized_pos = eps
                elif normalized_pos >= 1.0:
                    normalized_pos = 1.0 - eps

                # Update slider and label with new position without triggering value changed events
                # This prevents double rendering
                slider.blockSignals(True)
                slider_value = int(normalized_pos * 100)
                slider.setValue(slider_value)
                slider.blockSignals(False)
                value_label.setText(f"{normalized_pos:.2f}")

                # Update the text input with real position if available
                if value_input:
                    # Try to get real position (inline/xline/zslice)
                    try:
                        # Calculate and display real position based on entity type
                        if calculate_real_position:
                            real_pos = calculate_real_position(
                                entity, slice_type, normalized_pos
                            )
                            if isinstance(real_pos, int):
                                value_input.setText(str(real_pos))
                            else:
                                value_input.setText(f"{real_pos:.2f}")
                        else:
                            # Fallback if function not found
                            value_input.setText(f"{normalized_pos:.2f}")
                    except Exception as e:
                        print(
                            f"Error updating text input for {slice_type_to_uvw(slice_type)} direction: {e}"
                        )
                        value_input.setText(f"{normalized_pos:.2f}")

                # Update the slice visualization (always use fast_update for direct manipulation)
                if update_slice_func:
                    update_slice_func(entity_name, slice_type, normalized_pos, True)

            return callback

        # Helper to convert slice type to UVW label
        def slice_type_to_uvw(slice_type):
            if slice_type == "X":
                return "U"
            elif slice_type == "Y":
                return "V"
            else:  # Z
                return "W"

        # Update slider and input states based on manipulation mode
        if not is_refresh:
            self.update_slider_states(
                enabled, u_slider, v_slider, w_slider, u_input, v_input, w_input
            )

        # Clean up existing plane widgets when disabling
        if not enabled:
            self.cleanup_plane_widgets()
            return

        # Get the selected entity
        entity_name = entity_combo.currentText() if entity_combo.currentText() else None
        if not entity_name:
            print("No entity selected")
            return

        # Get the entity object
        entity = self.get_entity_by_name(entity_name)
        if not entity:
            print(f"Entity {entity_name} not found")
            return

        try:
            # Convert to PyVista object and get bounds
            pv_entity = pv.wrap(entity)
            bounds = pv_entity.bounds

            # Get current slider values as normalized positions
            normalized_positions = {
                "X": u_slider.value() / 100.0,
                "Y": v_slider.value() / 100.0,
                "Z": w_slider.value() / 100.0,
            }

            # A typed slice index can be more precise than the 0-100 slider.
            for axis in normalized_positions:
                actor = self.slice_actors.get(f"{entity_name}_{axis}")
                if actor is not None:
                    normalized_positions[axis] = (
                        self._normalized_slicer_position_from_point(
                            dataset=pv_entity,
                            slice_type=axis,
                            point=actor.GetCenter(),
                            display_coordinates=True,
                        )
                    )

            # Clean up any existing plane widgets
            self.cleanup_plane_widgets()

            # Create plane widgets for each checked slice direction
            if u_slice_check.isChecked():
                # Update the real position value for U direction before creating widget
                try:
                    real_pos = calculate_real_position(
                        entity, "X", normalized_positions["X"]
                    )
                    if isinstance(real_pos, int):
                        u_input.setText(str(real_pos))
                    else:
                        u_input.setText(f"{real_pos:.2f}")
                except Exception as e:
                    print(f"Error updating U input: {e}")

                # Use the local create_callback function with text input field
                callback_func = create_callback("X", u_slider, u_value, u_input)

                # Create plane widget for U slice
                widget = self.create_single_plane_widget(
                    "X",
                    normalized_positions["X"],
                    bounds,
                    callback_func,
                    entity=pv_entity,
                )
                if widget:
                    self.plane_widgets.append(widget)
                    print(
                        f"Added U plane widget, total widgets: {len(self.plane_widgets)}"
                    )

            if v_slice_check.isChecked():
                # Update the real position value for V direction before creating widget
                try:
                    real_pos = calculate_real_position(
                        entity, "Y", normalized_positions["Y"]
                    )
                    if isinstance(real_pos, int):
                        v_input.setText(str(real_pos))
                    else:
                        v_input.setText(f"{real_pos:.2f}")
                except Exception as e:
                    print(f"Error updating V input: {e}")

                # Use the local create_callback function with text input field
                callback_func = create_callback("Y", v_slider, v_value, v_input)

                # Create plane widget for V slice
                widget = self.create_single_plane_widget(
                    "Y",
                    normalized_positions["Y"],
                    bounds,
                    callback_func,
                    entity=pv_entity,
                )
                if widget:
                    self.plane_widgets.append(widget)
                    print(
                        f"Added V plane widget, total widgets: {len(self.plane_widgets)}"
                    )

            if w_slice_check.isChecked():
                # Update the real position value for W direction before creating widget
                try:
                    real_pos = calculate_real_position(
                        entity, "Z", normalized_positions["Z"]
                    )
                    if isinstance(real_pos, int):
                        w_input.setText(str(real_pos))
                    else:
                        w_input.setText(f"{real_pos:.2f}")
                except Exception as e:
                    print(f"Error updating W input: {e}")

                # Use the local create_callback function with text input field
                callback_func = create_callback("Z", w_slider, w_value, w_input)

                # Create plane widget for W slice
                widget = self.create_single_plane_widget(
                    "Z",
                    normalized_positions["Z"],
                    bounds,
                    callback_func,
                    entity=pv_entity,
                )
                if widget:
                    self.plane_widgets.append(widget)
                    print(
                        f"Added W plane widget, total widgets: {len(self.plane_widgets)}"
                    )

            # Render the scene to show the widgets
            self.plotter.render()

        except Exception as e:
            print(f"Error toggling mesh manipulation: {e}")
            import traceback

            traceback.print_exc()

    def update_slider_states(
        self,
        enabled,
        u_slider,
        v_slider,
        w_slider,
        u_input=None,
        v_input=None,
        w_input=None,
    ):
        """Update slider and input field states based on manipulation mode"""
        print(f"Updating slider states: enabled={enabled}")
        u_slider.setEnabled(not enabled)
        v_slider.setEnabled(not enabled)
        w_slider.setEnabled(not enabled)

        # Also disable text input fields when in manipulation mode
        if u_input:
            u_input.setEnabled(not enabled)
        if v_input:
            v_input.setEnabled(not enabled)
        if w_input:
            w_input.setEnabled(not enabled)

        # Apply visual indication of disabled state
        style = (
            "QSlider::groove:horizontal {background-color: #cccccc;}" if enabled else ""
        )
        u_slider.setStyleSheet(style)
        v_slider.setStyleSheet(style)
        w_slider.setStyleSheet(style)

    def _remove_slicer_plane_widgets(self, widgets):
        """Release only the slicer's widgets, leaving other view tools intact."""
        registered = getattr(self.plotter, "plane_widgets", [])
        for widget in list(widgets):
            widget.Off()
            widget.RemoveAllObservers()
            if widget in registered:
                registered.remove(widget)
        widgets.clear()
        active_widgets = getattr(self, "plane_widgets", []) + getattr(
            self, "multi_plane_widgets", []
        )
        if hasattr(self, "_slicer_previous_picking_manager") and not any(
            widget in registered for widget in active_widgets
        ):
            manager = self.plotter.iren.interactor.GetPickingManager()
            manager.SetEnabled(self._slicer_previous_picking_manager)
            del self._slicer_previous_picking_manager
            interactor = self.plotter.iren.interactor
            for tag in getattr(self, "_slicer_middle_button_observers", {}).values():
                interactor.RemoveObserver(tag)
            if hasattr(self, "_slicer_middle_button_observers"):
                del self._slicer_middle_button_observers

    def cleanup_plane_widgets(self):
        """Clean up single-slice manipulation widgets."""
        self._remove_slicer_plane_widgets(getattr(self, "plane_widgets", []))
        self.plane_widgets = []
        self.plotter.render()

    def get_world_positions(self, normalized_positions, bounds):
        """Remove this method as it's now redundant"""
        # This method is redundant as we calculate positions directly in toggle_mesh_manipulation
        pass

        # Add this method to the View3D class

    def update_slices_for_property_change(self, property_name):
        """Restyle only slices displaying the property whose legend changed."""
        getattr(self, "_slicer_style_cache", {}).pop(property_name, None)
        for slice_uid, actor in list(getattr(self, "slice_actors", {}).items()):
            entity_name, axis = getattr(self, "slice_meta", {}).get(
                slice_uid, (None, None)
            )
            if entity_name is None:
                prefix = slice_uid.rsplit("_grid_", 1)[0]
                entity_name, _, axis = prefix.rpartition("_")
            main_uid = self.get_entity_uid_by_name(entity_name)
            selected_prop = getattr(self, "slice_prop_by_entity", {}).get(entity_name)
            if main_uid is not None:
                rows = self.actors_df.loc[
                    self.actors_df["uid"] == main_uid, "show_property"
                ]
                if not rows.empty:
                    selected_prop = rows.iloc[0]
            if selected_prop != property_name:
                continue
            data = actor.mapper.dataset
            if data is not None and data.n_points > 0:
                self._update_slicer_actor(slice_uid, data, selected_prop, main_uid)
        self.plotter.render()

    def create_single_plane_widget(
        self, slice_type, normalized_position, bounds, update_callback, entity=None
    ):
        """Create a single plane widget for the given slice type and position."""
        try:
            # Get current vertical exaggeration value
            v_exag = 1.0
            if hasattr(self, "v_exaggeration"):
                v_exag = self.v_exaggeration

            print(
                f"Creating plane widget for {slice_type} slice with vertical exaggeration: {v_exag}"
            )

            # Apply vertical exaggeration to Z bounds for ALL slice types
            # PyVista's set_scale scales from origin (0,0,0), so we multiply Z by v_exag
            widget_bounds = list(bounds)
            if v_exag != 1.0:
                widget_bounds[4] = bounds[4] * v_exag  # z_min scaled
                widget_bounds[5] = bounds[5] * v_exag  # z_max scaled

            plane_info = self._slice_plane_from_dataset(
                dataset=entity,
                slice_type=slice_type,
                normalized_position=normalized_position,
            )
            if plane_info is None:
                return None

            origin = np.asarray(plane_info["center"], dtype=float).copy()
            normal = np.asarray(plane_info["normal"], dtype=float).copy()

            if v_exag != 1.0:
                origin[2] = origin[2] * v_exag
                normal[2] = normal[2] / v_exag
                n_norm = float(np.linalg.norm(normal))
                if n_norm > 0.0:
                    normal = normal / n_norm

            # Create the plane widget with the properly scaled bounds
            try:

                def move_slice(_normal, widget_origin, widget):
                    # Constrain dragging to the source's U/V/W plane, including
                    # rotated grids, exact slice indices and vertical exaggeration.
                    position = self._normalized_slicer_position_from_point(
                        dataset=entity,
                        slice_type=slice_type,
                        point=widget_origin,
                        display_coordinates=True,
                    )
                    plane = self._slice_plane_from_dataset(entity, slice_type, position)
                    if plane is None:
                        return
                    center = np.asarray(plane["center"], dtype=float).copy()
                    center[2] *= v_exag
                    widget.SetOrigin(center)
                    widget.SetNormal(normal)
                    update_callback(normal, center)
                    self.plotter.render()

                plane_widget = self.plotter.add_plane_widget(
                    move_slice,
                    normal=normal.tolist(),
                    origin=origin.tolist(),
                    bounds=widget_bounds,
                    color="white",
                    normal_rotation=False,  # Disable normal rotation on manipulator
                    factor=1.0,
                    pass_widget=True,
                    test_callback=False,
                    interaction_event="end",
                )
                # VTK needs a nonzero opacity to pick the plane for mouse dragging.
                plane_widget.GetPlaneProperty().SetOpacity(0.5)
                # Right-click must not resize the manipulation box.
                plane_widget.ScaleEnabledOff()
                plane_widget.GetSelectedOutlineProperty().SetColor(1.0, 1.0, 1.0)
                # Coordinate overlapping widgets so the nearest clicked slice wins.
                manager = self.plotter.iren.interactor.GetPickingManager()
                if not hasattr(self, "_slicer_previous_picking_manager"):
                    self._slicer_previous_picking_manager = manager.GetEnabled()
                manager.EnabledOn()
                # Middle-button dragging translates the whole VTK plane/box.
                # Block it only while slicer manipulation widgets are active.
                if not hasattr(self, "_slicer_middle_button_observers"):
                    tags = self._slicer_middle_button_observers = {}

                    def block_middle_button(interactor, event):
                        interactor.GetCommand(tags[event]).SetAbortFlag(1)

                    interactor = self.plotter.iren.interactor
                    for event in ("MiddleButtonPressEvent", "MiddleButtonReleaseEvent"):
                        tags[event] = interactor.AddObserver(
                            event, block_middle_button, 10.0
                        )
                return plane_widget
            except Exception as e:
                print(f"Error creating plane widget with PyVista: {e}")
                return None

        except Exception as e:
            print(f"Error creating plane widget for {slice_type} slice: {e}")
            import traceback

            traceback.print_exc()
            return None

    def update_slices_for_vertical_exaggeration(self):
        """Update all slices and plane widgets when vertical exaggeration changes"""
        if not hasattr(self, "slice_actors") or not self.slice_actors:
            return

        print("Updating slices for vertical exaggeration...")

        # Remember which slices have manipulation enabled
        has_manipulation = False
        entity_name = None
        u_checked = False
        v_checked = False
        w_checked = False

        # Find the mesh slicer dialog if it's openss
        for child in self.findChildren(QDialog):
            if hasattr(child, "windowTitle") and child.windowTitle() == "Mesh Slicer":
                # Find the manipulation checkbox
                enable_manipulation = child.findChild(QCheckBox, "enable_manipulation")
                if enable_manipulation and enable_manipulation.isChecked():
                    has_manipulation = True

                    # Get entity and which slices are checked
                    entity_combo = child.findChild(QComboBox, "entity_combo")
                    if entity_combo:
                        entity_name = entity_combo.currentText()

                    u_check = child.findChild(QCheckBox, "u_slice_check")
                    v_check = child.findChild(QCheckBox, "v_slice_check")
                    w_check = child.findChild(QCheckBox, "w_slice_check")

                    if u_check:
                        u_checked = u_check.isChecked()
                    if v_check:
                        v_checked = v_check.isChecked()
                    if w_check:
                        w_checked = w_check.isChecked()

                    # Temporarily disable manipulation
                    enable_manipulation.setChecked(False)
                    QApplication.processEvents()  # Process UI events
                    break

        # Clean up existing plane widgets
        self.cleanup_plane_widgets()

        # Update all slice positions with the new exaggeration
        for slice_uid in list(self.slice_actors.keys()):
            parts = slice_uid.split("_")
            if len(parts) >= 2:
                entity_name_from_slice = "_".join(parts[:-1])
                slice_type = parts[-1]

                # Get the entity
                entity = self.get_entity_by_name(entity_name_from_slice)
                if entity:
                    # Force update the visualization (recompute actor with current cmap)
                    try:
                        pv_entity = pv.wrap(entity)
                        actor = self.slice_actors.get(slice_uid)
                        normalized_position = (
                            self._normalized_slicer_position_from_point(
                                dataset=pv_entity,
                                slice_type=slice_type,
                                point=(
                                    actor.GetCenter()
                                    if actor is not None
                                    else pv_entity.center
                                ),
                                display_coordinates=True,
                            )
                        )
                        slice_data, _plane_info = self._extract_slice_data_for_slicer(
                            dataset=pv_entity,
                            slice_type=slice_type,
                            normalized_position=normalized_position,
                        )

                        if slice_data is not None and slice_data.n_points > 0:
                            # Mirror the main entity's current property choice for re-sliced view
                            scalar_array = None
                            cmap = None
                            clim = None
                            color_RGB = None
                            try:
                                main_uid = self.get_entity_uid_by_name(
                                    entity_name_from_slice
                                )
                                current_prop = None
                                if main_uid is not None:
                                    current_prop = self.actors_df.loc[
                                        self.actors_df["uid"] == main_uid,
                                        "show_property",
                                    ].values[0]
                                (
                                    scalar_array,
                                    cmap,
                                    clim,
                                    color_RGB,
                                ) = self._resolve_slice_actor_style(
                                    slice_data=slice_data,
                                    prop_text=current_prop,
                                    main_uid=main_uid,
                                )
                            except Exception:
                                pass
                            # Build uid consistently
                            slice_uid = f"{entity_name_from_slice}_{slice_type}"
                            if slice_uid in self.slice_actors:
                                vis = self.slice_actors[slice_uid].GetVisibility()
                                self.plotter.remove_actor(self.slice_actors[slice_uid])
                            else:
                                vis = True
                            self.slice_actors[slice_uid] = self.plotter.add_mesh(
                                slice_data,
                                name=slice_uid,
                                scalars=scalar_array,
                                cmap=cmap,
                                clim=clim,
                                show_scalar_bar=False,
                                opacity=1.0,
                                interpolate_before_map=True,
                                color=color_RGB,
                            )
                            self.slice_actors[slice_uid].SetVisibility(vis)
                    except Exception:
                        pass

        # Re-enable manipulation if it was on before
        if has_manipulation and entity_name:
            # Find the dialog again to ensure it's still open
            for child in self.findChildren(QDialog):
                if (
                    hasattr(child, "windowTitle")
                    and child.windowTitle() == "Mesh Slicer"
                ):
                    enable_manipulation = child.findChild(
                        QCheckBox, "enable_manipulation"
                    )
                    if enable_manipulation:
                        print("Re-enabling manipulation with new vertical exaggeration")
                        enable_manipulation.setChecked(True)
                    break

        # Force a final render
        self.plotter.render()

    def create_grid_section_manager(self):
        """Redirects to the unified mesh slicer dialog with multi-slice mode activated."""
        # Create the unified dialog
        dialog = self.show_mesh_slicer_dialog()

        # Find the multi-slice radio button and set it to checked
        # This assumes the dialog follows the layout we created
        for child in dialog.findChildren(QRadioButton):
            if child.text() == "Multi Slice Mode":
                child.setChecked(True)
                break
        return dialog
