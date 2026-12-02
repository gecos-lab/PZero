"""abstract_view_vtk.py
PZero© Andrea Bistacchi"""

# Standard library imports____
from functools import wraps

# PySide6 imports____
from PySide6.QtCore import QTimer
from PySide6.QtGui import QAction
from PySide6.QtWidgets import QAbstractItemView

# numpy import____
from numpy import column_stack as np_column_stack
from numpy import ndarray as np_ndarray

# VTK imports incl. VTK-Numpy interface____
from vtkmodules.vtkRenderingCore import vtkCellPicker, vtkMapper
from vtkmodules.vtkCommonDataModel import vtkPolyData
from vtkmodules.vtkFiltersCore import vtkFeatureEdges
from vtkmodules.vtkFiltersGeometry import vtkGeometryFilter
from vtk import vtkAppendPolyData

# PyVista imports____
from pyvista import global_theme as pv_global_theme
from pyvistaqt import QtInteractor as pvQtInteractor
from pyvista import Box as pv_Box
from pyvista import wrap as pv_wrap
from pyvista import Line as pv_Line
from pyvista import Disc as pv_Disc
from pyvista import PointSet as pvPointSet

# PZero imports____
from .abstract_base_view import BaseView
from ..helpers.helper_functions import freeze_gui_onoff, freeze_gui_on, freeze_gui_off
from ..orientation_analysis import get_dip_dir_vectors
from ..helpers.helper_dialogs import input_one_value_dialog, save_file_dialog
from ..helpers.screenshot_dialog import ScreenshotExportDialog
from ..helpers.gif_export_dialog import GifExportDialog
from ..properties_manager import get_property_render_settings
from ..entities_factory import (
    VertexSet,
    PolyLine,
    TriSurf,
    TSDom,
    XsVertexSet,
    XsPolyLine,
    DEM,
    PCDom,
    MapImage,
    Voxet,
    TetraSolid,
    Seismics,
    XsImage,
    WellMarker,
    WellTrace,
    Attitude,
)


def _highlight_aware_actor_method(func):
    """Wrap a method that (re)creates the actor of one uid (show_actor_with_property): the old actor
    is un-highlighted before, and the new one is highlighted after, if the uid is selected."""

    @wraps(func)
    def wrapper(self, *args, **kwargs):
        uid = kwargs.get("uid", args[0] if args else None)
        self._unhighlight_actor(uid)
        result = func(self, *args, **kwargs)
        if uid is not None and self.parent.is_selected(uid):
            self._highlight_actor(uid)
        return result

    wrapper._highlight_aware = True
    return wrapper


def _highlight_aware_style_method(func):
    """Wrap a method that changes the style of actors (change_actor_color etc.): highlighted actors
    get their original style back before, so the change applies to it, and are re-highlighted after."""

    # Highlight kinds whose saved style overlaps the style changed by each method: other highlights
    # (e.g. border outlines, separate actors) are not touched, nor anything for opacity.
    affected_kinds = {
        "change_actor_color": ("line_point",),
        "change_actor_line_thick": ("line_point", "surface"),
        "change_actor_point_size": ("line_point",),
        "change_actor_opacity": (),
    }.get(func.__name__, ("line_point", "surface", "outline"))

    @wraps(func)
    def wrapper(self, *args, **kwargs):
        uids = kwargs.get("updated_uids", args[0] if args else None) or []
        highlighted = [
            uid
            for uid in uids
            if self._highlighted.get(uid, {}).get("kind") in affected_kinds
        ]
        for uid in highlighted:
            self._unhighlight_actor(uid)
        try:
            return func(self, *args, **kwargs)
        finally:
            for uid in highlighted:
                self._highlight_actor(uid)

    wrapper._highlight_aware = True
    return wrapper


# Methods wrapped automatically in ViewVTK and in all its subclasses that (re)implement them,
# so that the selection highlight survives actor re-creation and legend changes.
_HIGHLIGHT_AWARE_METHODS = {
    "show_actor_with_property": _highlight_aware_actor_method,
    "change_actor_color": _highlight_aware_style_method,
    "change_actor_opacity": _highlight_aware_style_method,
    "change_actor_line_thick": _highlight_aware_style_method,
    "change_actor_point_size": _highlight_aware_style_method,
}


def _wrap_highlight_aware_methods(cls):
    for name, decorator in _HIGHLIGHT_AWARE_METHODS.items():
        method = cls.__dict__.get(name)
        if method is not None and not getattr(method, "_highlight_aware", False):
            setattr(cls, name, decorator(method))


class ViewVTK(BaseView):
    """Abstract class used as a base for all classes using the VTK/PyVista plotting canvas."""

    RGB_TOTAL_PROPERTY = "RGB total"
    _coincident_topology_rendering_enabled = False

    # Selection highlight. Selected actors are drawn with a modified style of their own property
    # (no extra actors), except for collections or datasets where this would be too heavy or not
    # visible, which get a bounding box outline named f"{uid}_silh".
    HIGHLIGHT_COLOR = (1.0, 1.0, 0.0)
    _HIGHLIGHT_OUTLINE_COLLECTIONS = ("dom_coll", "mesh3d_coll")

    def __init_subclass__(cls, **kwargs):
        super().__init_subclass__(**kwargs)
        _wrap_highlight_aware_methods(cls)

    def __init__(self, *args, **kwargs):
        # Must exist before BaseView.__init__ creates the actors.
        self._highlighted = {}  # uid -> {"kind", "actor", "saved"}
        self._pending_highlight = set()  # uids whose highlight must be updated at next flush
        self._highlight_timer = None
        super(ViewVTK, self).__init__(*args, **kwargs)

    # ================================  Selection highlight ===========================================================

    def selection_modified_update_actors(self, added=None, removed=None, source=None):
        """Queue the uids whose selection changed; they are processed in the deferred pass of the
        view (see BaseView._run_deferred), after the queued entity updates (so that new actors
        exist), with one render. Uids without an actor in this view are skipped then."""
        changed = list(removed or []) + list(added or [])
        if not changed:
            return
        self._pending_highlight.update(changed)
        self._schedule_deferred()

    def _apply_pending_highlight(self):
        """Apply the project selection state to the queued uids (no render)."""
        pending, self._pending_highlight = self._pending_highlight, set()
        if not pending:
            return
        actors = self.plotter.renderer.actors
        for uid in pending:
            if uid not in actors and uid not in self._highlighted:
                continue  # not shown in this view
            if self.parent.is_selected(uid):
                self._highlight_actor(uid)
            else:
                self._unhighlight_actor(uid)

    def _flush_highlight(self):
        """Process the queued updates and highlight now, then render (kept for callers/tests)."""
        self.flush_pending_updates()

    def _run_deferred(self):
        """Deferred pass of BaseView with rendering suppressed (adding or replacing actors renders
        by default), and a single render at the end."""
        plotter = getattr(self, "plotter", None)
        if plotter is None:
            return super()._run_deferred()
        plotter.render = lambda *args, **kwargs: None
        try:
            super()._run_deferred()
        finally:
            try:
                del plotter.render  # back to the class method
                plotter.render()
            except Exception:
                pass

    def _highlight_actor(self, uid=None):
        """Highlight the actor of uid (idempotent). Does not render."""
        self._unhighlight_actor(uid)
        actor = self.get_actor_by_uid(uid)
        mapper = actor.GetMapper() if actor is not None else None
        if mapper is None:
            return
        data = mapper.GetInput()
        collection = self.actors_df.loc[self.actors_df["uid"] == uid, "collection"]
        collection = collection.values[0] if not collection.empty else None
        prop = actor.GetProperty()
        is_polydata = isinstance(data, vtkPolyData)
        is_surface = (
            is_polydata
            and data.GetNumberOfPolys() + data.GetNumberOfStrips() > 0
            and prop.GetRepresentation() == 2  # VTK_SURFACE
        )

        # Surfaces, DEMs/DOMs, images, meshes: yellow line along the outer border. Closed surfaces
        # have no border and get yellow edges; point clouds and closed volumes get a bounding box.
        # Lines in those collections (e.g. DomXs, intersections of DEMs and DOMs with a
        # cross-section) turn yellow like all other lines.
        is_line = (
            is_polydata
            and data.GetNumberOfLines() > 0
            and data.GetNumberOfPolys() + data.GetNumberOfStrips() == 0
        )
        if (
            is_surface
            or (collection in self._HIGHLIGHT_OUTLINE_COLLECTIONS and not is_line)
            or not is_polydata
        ):
            border = self._highlight_border(uid, data)
            if border is not None or not is_surface:
                self._highlighted[uid] = {
                    "kind": "outline",
                    "actor": actor,
                    "saved": None,
                }
                if actor.GetVisibility():
                    if border is not None:
                        outline_actor = self.plotter.add_mesh(
                            border,
                            name=f"{uid}_silh",
                            color=self.HIGHLIGHT_COLOR,
                            line_width=3,
                            pickable=False,
                            reset_camera=False,
                            render=False,
                        )
                        # The border is in data coordinates: follow the actor transform
                        # (e.g. vertical exaggeration).
                        outline_actor.SetUserMatrix(actor.GetUserMatrix())
                        outline_actor.SetScale(actor.GetScale())
                        outline_actor.SetOrigin(actor.GetOrigin())
                        outline_actor.SetOrientation(actor.GetOrientation())
                        outline_actor.SetPosition(actor.GetPosition())
                    else:
                        self.plotter.add_mesh(
                            pv_Box(actor.GetBounds()),
                            name=f"{uid}_silh",
                            color=self.HIGHLIGHT_COLOR,
                            style="wireframe",
                            line_width=3,
                            pickable=False,
                            reset_camera=False,
                            render=False,
                        )
                return

        if is_surface:
            saved = {
                "edge_visibility": prop.GetEdgeVisibility(),
                "edge_color": prop.GetEdgeColor(),
                "line_width": prop.GetLineWidth(),
            }
            prop.EdgeVisibilityOn()
            prop.SetEdgeColor(self.HIGHLIGHT_COLOR)
            prop.SetLineWidth(max(saved["line_width"], 2.0))
            kind = "surface"
        else:
            # Lines and points: the yellow color must win over scalar colors, which are
            # restored on deselection.
            saved = {
                "color": prop.GetColor(),
                "line_width": prop.GetLineWidth(),
                "point_size": prop.GetPointSize(),
                "scalar_visibility": mapper.GetScalarVisibility(),
            }
            prop.SetColor(self.HIGHLIGHT_COLOR)
            prop.SetLineWidth(saved["line_width"] + 3.0)
            prop.SetPointSize(saved["point_size"] + 4.0)
            mapper.ScalarVisibilityOff()
            kind = "line_point"
        self._highlighted[uid] = {"kind": kind, "actor": actor, "saved": saved}

    def _highlight_border(self, uid=None, data=None):
        """Outer border (boundary edges) of the surface of data, as polydata, or None if it has
        none (closed surfaces, volumes, point clouds). Cached per uid until data is modified."""
        if data is None:
            return None
        cache = self.__dict__.setdefault("_highlight_border_cache", {})
        key = (id(data), data.GetMTime())
        cached = cache.get(uid)
        if cached is not None and cached[0] == key:
            return cached[1]
        surface = data
        if not isinstance(data, vtkPolyData):
            geometry = vtkGeometryFilter()
            geometry.SetInputData(data)
            geometry.Update()
            surface = geometry.GetOutput()
        border = None
        if surface.GetNumberOfPolys() + surface.GetNumberOfStrips() > 0:
            edges = vtkFeatureEdges()
            edges.SetInputData(surface)
            edges.BoundaryEdgesOn()
            edges.FeatureEdgesOff()
            edges.NonManifoldEdgesOff()
            edges.ManifoldEdgesOff()
            edges.ColoringOff()
            edges.Update()
            if edges.GetOutput().GetNumberOfCells() > 0:
                border = pv_wrap(edges.GetOutput())
        cache[uid] = (key, border)
        return border

    def _unhighlight_actor(self, uid=None):
        """Remove the highlight of uid, if any (idempotent). Does not render."""
        record = self._highlighted.pop(uid, None)
        if record is None:
            return
        if record["kind"] == "outline":
            self.plotter.remove_actor(f"{uid}_silh", render=False)
            return
        actor = record["actor"]
        if actor is not self.get_actor_by_uid(uid):
            # The actor was replaced or removed: the new one is not highlighted.
            return
        prop, saved = actor.GetProperty(), record["saved"]
        if record["kind"] == "surface":
            prop.SetEdgeVisibility(saved["edge_visibility"])
            prop.SetEdgeColor(saved["edge_color"])
            prop.SetLineWidth(saved["line_width"])
        else:
            prop.SetColor(saved["color"])
            prop.SetLineWidth(saved["line_width"])
            prop.SetPointSize(saved["point_size"])
            actor.GetMapper().SetScalarVisibility(saved["scalar_visibility"])

    # ================================  General methods shared by all views - built incrementally =====================

    @classmethod
    def _configure_coincident_topology_rendering(cls):
        """Render coincident lines/points in front of filled polygons without moving data."""
        if ViewVTK._coincident_topology_rendering_enabled:
            return
        vtkMapper.SetResolveCoincidentTopologyToPolygonOffset()
        vtkMapper.SetResolveCoincidentTopologyPolygonOffsetParameters(0.0, 0.0)
        vtkMapper.SetResolveCoincidentTopologyLineOffsetParameters(0.0, -4.0)
        vtkMapper.SetResolveCoincidentTopologyPointOffsetParameter(-8.0)
        ViewVTK._coincident_topology_rendering_enabled = True

    # Names of the colour property of DOM surfaces shown by "RGB total" (RGBA: alpha ignored).
    DOM_SURFACE_RGB_NAMES = ("RGB", "RGBA")

    def _dom_surface_scalars(self, plot_entity=None, show_property=None):
        """Values to colour a DOM surface (TSDom) by: (values, rgb, preference). Properties can be
        point or cell data (preference "point" or "cell"). "RGB total" (or a whole 3-component
        property) gives true colours from the RGB / RGBA property: uint8 0-255, or floats 0-1 (floats
        above 1 are taken as 0-255). A component, e.g. RGB[0], is shown with the legend colormap.
        Values are None to show the legend colour."""
        from numpy import clip as np_clip
        from numpy import uint8 as np_uint8
        from vtkmodules.util.numpy_support import vtk_to_numpy

        if show_property in (None, "", "none"):
            return None, None, "point"
        if show_property in ("X", "Y", "Z"):
            return getattr(plot_entity, f"points_{show_property}"), None, "point"
        index = None
        if show_property == self.RGB_TOTAL_PROPERTY:
            names = self.DOM_SURFACE_RGB_NAMES
        elif show_property.endswith("]") and "[" in show_property:
            names = (show_property[: show_property.index("[")],)
            index = int(show_property[show_property.index("[") + 1 : -1])
        else:
            names = (show_property,)
        for data, preference in (
            (plot_entity.GetPointData(), "point"),
            (plot_entity.GetCellData(), "cell"),
        ):
            for name in names:
                array = data.GetArray(name) if data is not None else None
                if array is None:
                    continue
                n_components = array.GetNumberOfComponents()
                values = vtk_to_numpy(array).reshape(-1, n_components)
                if index is not None:
                    if index >= n_components:
                        return None, None, "point"
                    return values[:, index], None, preference
                if n_components == 1:
                    return values[:, 0], None, preference
                if n_components >= 3 and (
                    show_property == self.RGB_TOTAL_PROPERTY or n_components == 3
                ):
                    rgb = values[:, :3]
                    if rgb.dtype != np_uint8 and rgb.size and rgb.max() > 1.0:
                        rgb = np_clip(rgb, 0, 255).astype(np_uint8)
                    return rgb, True, preference
                return None, None, "point"
        return None, None, "point"

    def show_dom_surface(
        self,
        uid=None,
        plot_entity=None,
        color_RGB=None,
        show_property=None,
        show_property_title=None,
        line_thick=None,
        visible=None,
        opacity=None,
    ):
        """Actor of a DOM surface (TSDom): legend colour, X/Y/Z, a point or cell property, or its
        true colours ("RGB total"). Textures of DOM surfaces are not implemented yet."""
        if plot_entity.GetNumberOfPoints() == 0:
            return None
        values, rgb, preference = self._dom_surface_scalars(plot_entity, show_property)
        return self.plot_mesh(
            uid=uid,
            plot_entity=plot_entity,
            color_RGB=color_RGB,
            show_property=values,
            color_bar_range=None,
            show_property_title=show_property_title,
            line_thick=line_thick,
            plot_texture_option=False,
            plot_rgb_option=rgb,
            visible=visible,
            opacity=opacity,
            preference=preference,
        )

    def _get_point_cloud_rgb_total(self, plot_entity):
        """Return a Nx3 RGB array for point-cloud rendering, if available.

        Supports either a vector 'RGB' array or separate scalar arrays named
        'RGB[0]', 'RGB[1]', 'RGB[2]'.
        """
        if plot_entity is None:
            return None

        try:
            if "RGB" in plot_entity.point_data_keys:
                rgb = plot_entity.get_point_data("RGB")
                if isinstance(rgb, np_ndarray) and (
                    (
                        rgb.ndim == 2
                        and rgb.shape[1] >= 3
                        and rgb.shape[0] == plot_entity.points_number
                    )
                    or (
                        rgb.ndim == 1
                        and plot_entity.points_number == 1
                        and rgb.shape[0] >= 3
                    )
                ):
                    if rgb.ndim == 1:
                        return rgb[:3].reshape((1, 3))
                    return rgb[:, :3]
        except Exception:
            pass

        try:
            keys = ("RGB[0]", "RGB[1]", "RGB[2]")
            if all(key in plot_entity.point_data_keys for key in keys):
                r = plot_entity.get_point_data(keys[0])
                g = plot_entity.get_point_data(keys[1])
                b = plot_entity.get_point_data(keys[2])
                return np_column_stack((r, g, b))
        except Exception:
            pass

        return None

    def _get_property_render_settings(self, property_name=None):
        return get_property_render_settings(
            parent=self.parent, property_name=property_name
        )

    def image_property_texture(self, image=None, show_property=None):
        """Texture of an image (MapImage, XsImage) for the property chosen in the tree drop-down:
        a whole RGB / RGBA property is used as is; one band (a component such as RGB[0], or a
        single-component property) is painted with the colormap and range of that item in the
        properties legend. None if the property does not exist."""
        from matplotlib import colormaps
        from numpy import clip as np_clip
        from numpy import isfinite as np_isfinite
        from numpy import nan_to_num as np_nan_to_num
        from numpy import nanmax as np_nanmax
        from numpy import nanmin as np_nanmin
        from numpy import uint8 as np_uint8
        from pyvista import ImageData as pv_ImageData
        from pyvista import image_to_texture as pv_image_to_texture
        from vtkmodules.util.numpy_support import vtk_to_numpy

        name = str(show_property)
        base = name.split("[")[0]
        array = image.GetPointData().GetArray(base)
        if array is None:
            return None
        n_components = array.GetNumberOfComponents()
        component = int(name[name.index("[") + 1 : name.index("]")]) if name.endswith("]") else None
        if component is None and n_components >= 3:
            # Whole RGB / RGBA property: the texture is made from the active array.
            image.GetPointData().SetActiveScalars(base)
            return image.texture
        values = vtk_to_numpy(array).reshape(-1, n_components)[:, component or 0].astype(float)
        cmap_name, clim = self._resolve_scalar_range_and_cmap(property_name=name)
        if clim is None or not all(np_isfinite(clim)) or clim[0] >= clim[1]:
            clim = (float(np_nanmin(values)), float(np_nanmax(values)))
        span = (clim[1] - clim[0]) or 1.0
        normalized = np_clip(np_nan_to_num((values - clim[0]) / span), 0.0, 1.0)
        try:
            cmap = colormaps[cmap_name] if cmap_name else colormaps["rainbow"]
        except KeyError:
            cmap = colormaps["rainbow"]
        band = pv_ImageData()
        band.CopyStructure(image)
        band.point_data["band_rgb"] = (cmap(normalized)[:, :3] * 255).astype(np_uint8)
        band.set_active_scalars("band_rgb")
        return pv_image_to_texture(band)

    def _resolve_scalar_range_and_cmap(self, property_name=None, color_bar_range=None):
        if property_name is None:
            return None, color_bar_range
        if color_bar_range is not None:
            settings = self._get_property_render_settings(property_name=property_name)
            return settings.get("cmap"), color_bar_range

        settings = self._get_property_render_settings(property_name=property_name)
        return settings.get("cmap"), settings.get("clim")

    def initialize_menu_tools(self):
        """This method collects menus and actions in superclasses and then adds custom ones, specific to this view."""
        # append code from superclass
        super().initialize_menu_tools()

        # then add new code specific to this class

        self.zoomActive = QAction("Zoom to active", self)
        self.zoomActive.triggered.connect(self.zoom_active)
        self.menuView.addAction(self.zoomActive)

        self.selectLineButton = QAction("Select entity", self)
        self.selectLineButton.triggered.connect(self.select_actor_with_mouse)
        self.menuSelect.addAction(self.selectLineButton)

        self.clearSelectionButton = QAction("Clear Selection", self)
        self.clearSelectionButton.triggered.connect(self.clear_selection)
        self.menuSelect.addAction(self.clearSelectionButton)

        self.removeEntityButton = QAction("Remove Entity", self)
        self.removeEntityButton.triggered.connect(self.remove_entity)
        self.menuModify.addAction(self.removeEntityButton)

        self.vertExagButton = QAction("Vertical exaggeration", self)
        self.vertExagButton.triggered.connect(self.vert_exag)
        self.menuView.addAction(self.vertExagButton)

        self.actionExportScreen = QAction("Take screenshot", self)
        self.actionExportScreen.triggered.connect(self.export_screen)
        self.menuView.addAction(self.actionExportScreen)

        self.actionCreateGif = QAction("Create animated GIF", self)
        self.actionCreateGif.triggered.connect(self.create_gif)
        self.menuView.addAction(self.actionCreateGif)

        self.CheckGridView = QAction("Show grid", self, checkable=True)
        self.CheckGridView.triggered.connect(self.toggle_grid)
        self.menuView.insertAction(self.CheckGridView, self.CheckGridView)

    # ================================  Methods required by BaseView(), (re-)implemented here =========================

    def closeEvent(self, event):
        """Override the standard closeEvent method by (i) disconnecting all signals and,
        (ii) closing the plotter for vtk windows."""
        self.enable_actions()
        self.disconnect_all_signals()
        # Close the vtk plotter (this also finalizes its render window; vtkRenderer has no Finalize).
        # This is the only difference with the closeEvent() method in the BaseView() class.
        self.plotter.close()
        event.accept()

    def get_actor_by_uid(self, uid: str = None):
        """
        Get an actor by uid in a VTK/PyVista plotter (actor name = uid).
        PyVista builds renderer.actors with a linear scan of all actors at every call, which made
        operations on many entities quadratic: a uid -> actor cache is used, checked with the fast
        vtkRenderer.HasViewProp and rebuilt from one scan when stale.
        """
        cache = self.__dict__.setdefault("_actor_cache", {})
        renderer = self.plotter.renderer
        actor = cache.get(uid)
        if actor is not None and renderer.HasViewProp(actor):
            return actor
        cache.clear()
        cache.update(renderer.actors)
        return cache.get(uid)

    def get_uid_from_actor(self, actor=None):
        """
        Get the uid of an actor in a VTK/PyVista plotter. Here we use self.plotter.renderer.actors
        that is a dictionary with key = uid string and value = actor.
        """
        uid = None
        for uid_i, actor_i in self.plotter.renderer.actors.items():
            if actor_i == actor:
                uid = uid_i
                break
        return uid

    def actor_shown(self, uid: str = None):
        """Method to check if an actor is shown in a VTK/PyVista plotter. Returns a boolean."""
        actors = self.plotter.renderer.actors
        if uid not in actors:
            return False
        return actors[uid].GetVisibility()

    def show_actors(self, uids: list = None):
        """Method to show actors in uids list in a VTK/PyVista plotter."""
        actors = self.plotter.renderer.actors
        for uid, actor in actors.items():
            if uid in uids:
                actor.SetVisibility(True)

    def hide_actors(self, uids: list = None):
        """Method to show actors in uids list in a VTK/PyVista plotter."""
        actors = self.plotter.renderer.actors
        for uid, actor in actors.items():
            if uid in uids:
                actor.SetVisibility(False)

    def change_actor_color(self, updated_uids: list = None, collection=None):
        """Change color for VTK plots."""
        uids_in_view = set(self.uids_in_view)  # built once, not per uid
        for uid in updated_uids:
            if uid in uids_in_view:
                # Get color from legend (one lookup)
                legend = collection.get_uid_legend(uid=uid)
                color_R = legend["color_R"]
                color_G = legend["color_G"]
                color_B = legend["color_B"]
                color_RGB = [color_R / 255, color_G / 255, color_B / 255]
                # Now update color for actor uid
                self.get_actor_by_uid(uid).GetProperty().SetColor(color_RGB)
            else:
                continue

    def change_actor_opacity(self, updated_uids: list = None, collection=None):
        """Change opacity for actor uid"""
        uids_in_view = set(self.uids_in_view)  # built once, not per uid
        for uid in updated_uids:
            if uid in uids_in_view:
                # Get color from legend
                opacity = collection.get_uid_legend(uid=uid)["opacity"] / 100
                # Now update color for actor uid
                self.get_actor_by_uid(uid).GetProperty().SetOpacity(opacity)
            else:
                continue

    def change_actor_line_thick(self, updated_uids: list = None, collection=None):
        """Change line thickness for actor uid"""
        uids_in_view = set(self.uids_in_view)  # built once, not per uid
        for uid in updated_uids:
            if uid in uids_in_view:
                # Get color from legend
                line_thick = collection.get_uid_legend(uid=uid)["line_thick"]
                # Now update color for actor uid
                self.get_actor_by_uid(uid).GetProperty().SetLineWidth(line_thick)
            else:
                continue

    def change_actor_point_size(self, updated_uids: list = None, collection=None):
        """Change point size for actor uid"""
        uids_in_view = set(self.uids_in_view)  # built once, not per uid
        for uid in updated_uids:
            if uid in uids_in_view:
                point_size = collection.get_uid_legend(uid=uid)["point_size"]

                # Check if this uid is showing Normals
                show_property = self.actors_df.loc[
                    self.actors_df["uid"] == uid, "show_property"
                ].values[0]

                if show_property is not None and (
                    show_property == "Normals"
                    or (
                        isinstance(show_property, str)
                        and show_property.startswith("Normals[")
                    )
                ):
                    coll_name = self.actors_df.loc[
                        self.actors_df["uid"] == uid, "collection"
                    ].values[0]
                    show = self.actors_df.loc[
                        self.actors_df["uid"] == uid, "show"
                    ].values[0]
                    self.show_actor_with_property(
                        uid=uid,
                        coll_name=coll_name,
                        show_property=show_property,
                        visible=show,
                    )
                else:
                    self.get_actor_by_uid(uid).GetProperty().SetPointSize(point_size)

    def set_actor_visible(self, uid=None, visible=None, name=None):
        """Set actor uid visible or invisible (visible = True or False)"""
        # if uid not in self.actors_df["uid"].to_list():
        #     return
        collection = self.actors_df.loc[
            self.actors_df["uid"] == uid, "collection"
        ].values[0]
        actors = getattr(self.plotter.renderer, "actors", {})
        if not hasattr(self, "_hidden_actor_pickability"):
            self._hidden_actor_pickability = {}

        def _set_visibility_for(key):
            try:
                actor = actors[key]
                if not visible:
                    self._hidden_actor_pickability.setdefault(key, actor.GetPickable())
                    actor.PickableOff()
                elif key in self._hidden_actor_pickability:
                    actor.SetPickable(self._hidden_actor_pickability.pop(key))
                actor.SetVisibility(visible)
                # Hidden entities stay selected; an outline highlight follows visibility.
                if (
                    key == uid
                    and self._highlighted.get(uid, {}).get("kind") == "outline"
                ):
                    if visible:
                        self._highlight_actor(uid)
                    else:
                        self.plotter.remove_actor(f"{uid}_silh", render=False)
            except Exception:
                pass

        try:
            this_actor = actors[uid]
        except Exception:
            return

        if collection == "well_coll":
            if name == "Markers":
                _set_visibility_for(f"{uid}_marker-labels")
                _set_visibility_for(f"{uid}_marker-points")
                return
            # Default behaviour toggles trace and any auxiliary actors (property, geo, litho)
            _set_visibility_for(uid)
            _set_visibility_for(f"{uid}_prop")
            _set_visibility_for(f"{uid}_geo")
            _set_visibility_for(f"{uid}_litho")
            return
        elif collection == "backgrnd_coll":
            # case for BACKGROUNDS
            _set_visibility_for(f"{uid}_name-labels")

        _set_visibility_for(uid)

    def remove_actor_in_view(self, uid=None, redraw=False):
        """ "Remove actor from plotter"""
        # plotter.remove_actor can remove a single entity or a list of entities as actors ->
        # here we remove a single entity
        if not self.actors_df.loc[self.actors_df["uid"] == uid].empty:
            try:
                this_actor = self.get_actor_by_uid(uid)
            except Exception:
                this_actor = None
            if this_actor is not None:
                try:
                    self.plotter.remove_actor(this_actor, render=redraw)
                except Exception:
                    pass

    def initialize_interactor(self):
        """Add the pyvista interactor object to self.ViewFrameLayout ->
        the layout of an empty frame generated with Qt Designer"""
        # print(self.ViewFrame)
        self.plotter = pvQtInteractor(self.ViewFrame)
        # Shared VTK render setting used by all ViewVTK subclasses. Changing
        # these offsets affects Map, Xsection, Interpretation and 3D views.
        self._configure_coincident_topology_rendering()
        # background color - could be made interactive in the future
        self.plotter.set_background("black")
        self.ViewFrameLayout.addWidget(self.plotter.interactor)
        # self.plotter.show_axes_all()

        # Set orientation widget

        # # In an old version it was turned on after the qt canvas was shown, but this does not seem necessary
        # if isinstance(self, View3D):
        #     self.plotter.add_camera_orientation_widget()
        #     # self.cam_orient_widget = vtkCameraOrientationWidget()
        #     # self.cam_orient_widget.SetParentRenderer(self.plotter.renderer)
        #     # self.cam_orient_widget.On()
        # elif isinstance(self, ViewXsection):
        #     self.plotter.add_orientation_widget(
        #         pv_Arrow(direction=(0.0, 1.0, 0.0), scale=0.3),
        #         interactive=None,
        #         color="gold",
        #     )
        # elif isinstance(self, ViewMap):
        #     self.plotter.add_north_arrow_widget(interactive=None, color="gold")

        # Set default orientation horizontal because vertical colorbars interfere with the camera widget.
        pv_global_theme.colorbar_orientation = "horizontal"

        # Manage home view
        self.default_view = self.plotter.camera_position
        # self.plotter.track_click_position(
        #    lambda pos: self.plotter.camera.SetFocalPoint(pos), side="left", double=True
        # )

        self.set_orientation_widget()

    def show_actor_with_property(
        self, uid=None, coll_name=None, show_property=None, visible=None
    ):
        """
        Show actor with scalar property (default None). See details in:
        https://github.com/pyvista/pyvista/blob/140b15be1d4021b81ded46b1c212c70e86a98ee7/pyvista/plotting/plotting.py#L1045
        """

        # First get the vtk object from its collection.
        if show_property:
            show_property_title = show_property
        else:
            show_property_title = None
        this_coll = eval(f"self.parent.{coll_name}")
        if coll_name in ["geol_coll", "fluid_coll", "backgrnd_coll", "well_coll"]:
            color_R = this_coll.get_uid_legend(uid=uid)["color_R"]
            color_G = this_coll.get_uid_legend(uid=uid)["color_G"]
            color_B = this_coll.get_uid_legend(uid=uid)["color_B"]
            color_RGB = [color_R / 255, color_G / 255, color_B / 255]
            line_thick = this_coll.get_uid_legend(uid=uid)["line_thick"]
            point_size = this_coll.get_uid_legend(uid=uid)["point_size"]
            opacity = this_coll.get_uid_legend(uid=uid)["opacity"] / 100
            plot_entity = this_coll.get_uid_vtk_obj(uid)
        elif coll_name in [
            "xsect_coll",
            "boundary_coll",
            "mesh3d_coll",
            "dom_coll",
            "image_coll",
        ]:
            color_R = this_coll.get_legend()["color_R"]
            color_G = this_coll.get_legend()["color_G"]
            color_B = this_coll.get_legend()["color_B"]
            color_RGB = [color_R / 255, color_G / 255, color_B / 255]
            line_thick = this_coll.get_legend()["line_thick"]
            point_size = this_coll.get_legend()["point_size"]
            opacity = this_coll.get_legend()["opacity"] / 100
            plot_entity = this_coll.get_uid_vtk_obj(uid)
        else:
            # catch errors
            self.print_terminal(f"no collection: {coll_name}")
            this_actor = None
        # Then plot the vtk object with proper options.
        if isinstance(plot_entity, TSDom):
            # DOM surface: legend colour, X/Y/Z, point or cell property, or true colours (RGB total).
            this_actor = self.show_dom_surface(
                uid=uid,
                plot_entity=plot_entity,
                color_RGB=color_RGB,
                show_property=show_property,
                show_property_title=show_property_title,
                line_thick=line_thick,
                visible=visible,
                opacity=opacity,
            )
        elif isinstance(plot_entity, (PolyLine, TriSurf, XsPolyLine)) and not isinstance(
            plot_entity, WellTrace
        ):
            plot_rgb_option = None
            if isinstance(plot_entity.points, np_ndarray):
                # This check is needed to avoid errors when trying to plot an empty
                # PolyData, just created at the beginning of a digitizing session.
                if show_property == "none":
                    show_property = None
                elif show_property == None:
                    show_property = None
                elif not show_property:
                    show_property = None
                elif show_property == "X":
                    show_property = plot_entity.points_X
                elif show_property == "Y":
                    show_property = plot_entity.points_Y
                elif show_property == "Z":
                    show_property = plot_entity.points_Z
                elif show_property[-1] == "]":
                    # We can identify multicomponents properties such as RGB[0] or Normals[0] by
                    # taking the last character of the property name ("]").
                    # Get the start and end index of the [n_component]
                    pos1 = show_property.index("[")
                    pos2 = show_property.index("]")
                    # Get the original property (e.g. RGB[0] -> RGB)
                    original_prop = show_property[:pos1]
                    # Get the column index (the n_component value)
                    index = int(show_property[pos1 + 1 : pos2])
                    show_property = plot_entity.get_point_data(original_prop)[:, index]
                else:
                    # Safely check for multicomponent scalar arrays
                    try:
                        shape = plot_entity.get_point_data_shape(show_property)
                    except Exception:
                        shape = None
                    if shape and shape[-1] == 3:
                        # 3-component properties (e.g. Normals, RGB) are shown as RGB colors.
                        # They are listed in the property legend only per component
                        # (e.g. Normals[0]), so they must not be checked against it.
                        plot_rgb_option = True
                    elif (
                        not show_property
                        in self.parent.prop_legend_df["property_name"].tolist()
                    ):
                        # last option to catch unexpected cases
                        show_property = None
                this_actor = self.plot_mesh(
                    uid=uid,
                    plot_entity=plot_entity,
                    color_RGB=color_RGB,
                    show_property=show_property,
                    color_bar_range=None,
                    show_property_title=show_property_title,
                    line_thick=line_thick,
                    plot_texture_option=False,
                    plot_rgb_option=plot_rgb_option,
                    visible=visible,
                    point_size=point_size,
                    opacity=opacity,
                )
            else:
                this_actor = None
        elif isinstance(plot_entity, (VertexSet, XsVertexSet, WellMarker, Attitude)):
            if isinstance(plot_entity, Attitude):
                pickable = False
            else:
                pickable = True
            style = "points"
            plot_rgb_option = None
            texture = False
            smooth_shading = False
            if isinstance(plot_entity.points, np_ndarray):
                # This  check is needed to avoid errors when trying to plot an empty
                # PolyData, just created at the beginning of a digitizing session.
                if show_property == "none" or show_property is None:
                    show_property = None
                elif show_property == "X":
                    show_property = plot_entity.points_X
                elif show_property == "Y":
                    show_property = plot_entity.points_Y
                elif show_property == "Z":
                    show_property = plot_entity.points_Z
                # handle multicomponent properties like 'PropName[index]' and treat 'Normals[n]' as full-normal glyphs
                elif isinstance(show_property, str) and show_property.endswith("]"):
                    pos1 = show_property.index("[")
                    pos2 = show_property.index("]")
                    original_prop = show_property[:pos1]
                    comp_index = int(show_property[pos1 + 1 : pos2])
                    if original_prop == "Normals":
                        # draw discs for normals (same as plain 'Normals')
                        show_property_title = None
                        show_property = None
                        style = "surface"
                        appender = vtkAppendPolyData()
                        r = point_size
                        points = plot_entity.points
                        normals = plot_entity.get_point_data("Normals")
                        dip_vectors, dir_vectors = get_dip_dir_vectors(normals=normals)
                        line1 = pv_Line(pointa=(0, 0, 0), pointb=(r, 0, 0))
                        line2 = pv_Line(pointa=(-r, 0, 0), pointb=(r, 0, 0))
                        for point, normal in zip(points, normals):
                            base = pv_Disc(
                                center=point, normal=normal, inner=0, outer=r, c_res=30
                            )
                            appender.AddInputData(base)
                        dip_glyph = plot_entity.glyph(geometry=line1, prop=dip_vectors)
                        dir_glyph = plot_entity.glyph(geometry=line2, prop=dir_vectors)
                        appender.AddInputData(dip_glyph)
                        appender.AddInputData(dir_glyph)
                        appender.Update()
                        plot_entity = appender.GetOutput()
                    else:
                        # extract the specified component from the vector property
                        show_property = plot_entity.get_point_data(original_prop)[
                            :, comp_index
                        ]
                elif show_property == "Normals":
                    show_property_title = None
                    show_property = None
                    style = "surface"
                    appender = vtkAppendPolyData()
                    r = point_size
                    points = plot_entity.points
                    normals = plot_entity.get_point_data("Normals")
                    dip_vectors, dir_vectors = get_dip_dir_vectors(normals=normals)
                    line1 = pv_Line(pointa=(0, 0, 0), pointb=(r, 0, 0))
                    line2 = pv_Line(pointa=(-r, 0, 0), pointb=(r, 0, 0))

                    for point, normal in zip(points, normals):
                        # base = pv_Plane(center=point, direction=normal,i_size=r,j_size=r)
                        base = pv_Disc(
                            center=point, normal=normal, inner=0, outer=r, c_res=30
                        )
                        appender.AddInputData(base)

                    dip_glyph = plot_entity.glyph(geometry=line1, prop=dip_vectors)
                    dir_glyph = plot_entity.glyph(geometry=line2, prop=dir_vectors)

                    appender.AddInputData(dip_glyph)
                    appender.AddInputData(dir_glyph)
                    appender.Update()
                    plot_entity = appender.GetOutput()

                elif show_property == "name":
                    point = plot_entity.points
                    name_value = plot_entity.get_field_data("name")
                    self.plotter.add_point_labels(
                        point,
                        name_value,
                        always_visible=True,
                        show_points=False,
                        font_size=15,
                        shape_opacity=0.5,
                        name=f"{uid}_name",
                    )
                    show_property = None
                    show_property_title = None

                else:
                    # handle multicomponent properties like 'PropName[index]'
                    if isinstance(show_property, str) and show_property.endswith("]"):
                        pos1 = show_property.index("[")
                        pos2 = show_property.index("]")
                        original_prop = show_property[:pos1]
                        comp_index = int(show_property[pos1 + 1 : pos2])
                        show_property = plot_entity.get_point_data(original_prop)[
                            :, comp_index
                        ]
                    else:
                        # Safely check for multicomponent scalar arrays
                        try:
                            shape = plot_entity.get_point_data_shape(show_property)
                            if shape and shape[-1] == 3:
                                plot_rgb_option = True
                        except Exception:
                            pass
                this_actor = self.plot_mesh(
                    uid=uid,
                    plot_entity=plot_entity,
                    color_RGB=color_RGB,
                    show_property=show_property,
                    color_bar_range=None,
                    show_property_title=show_property_title,
                    line_thick=line_thick,
                    plot_texture_option=False,
                    plot_rgb_option=plot_rgb_option,
                    visible=visible,
                    style=style,
                    point_size=point_size,
                    points_as_spheres=True,
                    pickable=pickable,
                    opacity=opacity,
                )
            else:
                this_actor = None
        elif isinstance(plot_entity, DEM):
            # Show texture specified in show_property
            if (
                show_property
                in self.parent.dom_coll.df.loc[
                    self.parent.dom_coll.df["uid"] == uid, "textures"
                ].values[0]
            ):
                plot_entity.set_active_texture(show_property)
                active_image = self.parent.image_coll.get_uid_vtk_obj(show_property)
                active_image_texture = active_image.texture
                # active_image_properties_components = active_image.properties_components[0]  # IF USED THIS MUST BE FIXED FOR TEXTURES WITH MORE THAN 3 COMPONENTS
                this_actor = self.plot_mesh(
                    uid=uid,
                    plot_entity=plot_entity,
                    color_RGB=None,
                    show_property=None,
                    color_bar_range=None,
                    show_property_title=None,
                    line_thick=None,
                    plot_texture_option=active_image_texture,
                    plot_rgb_option=False,
                    visible=visible,
                    opacity=opacity,
                )
            else:
                plot_rgb_option = None
                if show_property == "none" or show_property is None:
                    show_property = None
                elif show_property == "X":
                    show_property = plot_entity.points_X
                elif show_property == "Y":
                    show_property = plot_entity.points_Y
                elif show_property == "Z":
                    show_property = plot_entity.points_Z
                elif show_property == "RGB":
                    show_property = None
                else:
                    if plot_entity.get_point_data_shape(show_property)[-1] == 3:
                        plot_rgb_option = True
                this_actor = self.plot_mesh(
                    uid=uid,
                    plot_entity=plot_entity,
                    color_RGB=color_RGB,
                    show_property=show_property,
                    color_bar_range=None,
                    show_property_title=show_property_title,
                    line_thick=line_thick,
                    plot_texture_option=False,
                    plot_rgb_option=plot_rgb_option,
                    visible=visible,
                    opacity=opacity,
                )
        elif isinstance(plot_entity, PCDom):
            plot_rgb_option = None
            new_plot = pvPointSet()
            new_plot.ShallowCopy(plot_entity)  # this is temporary
            file = self.parent.dom_coll.df.loc[
                self.parent.dom_coll.df["uid"] == uid, "name"
            ].values[0]
            if isinstance(plot_entity.points, np_ndarray):
                # This check is needed to avoid errors when trying to plot an empty
                # PolyData, just created at the beginning of a digitizing session.
                show_property_value = None
                if show_property == "none" or show_property is None:
                    pass
                elif show_property == self.RGB_TOTAL_PROPERTY:
                    show_property_value = self._get_point_cloud_rgb_total(plot_entity)
                    if show_property_value is not None:
                        plot_rgb_option = True
                elif show_property == "X":
                    show_property_value = plot_entity.points_X
                elif show_property == "Y":
                    show_property_value = plot_entity.points_Y
                elif show_property == "Z":
                    show_property_value = plot_entity.points_Z
                elif isinstance(show_property, str) and show_property.endswith("]"):
                    # We can identify multicomponents properties such as RGB[0] or Normals[0] by
                    # taking the last character of the property name ("]").
                    # Get the start and end index of the [n_component]
                    pos1 = show_property.index("[")
                    pos2 = show_property.index("]")
                    # Get the original property (e.g. RGB[0] -> RGB)
                    original_prop = show_property[:pos1]
                    # Get the column index (the n_component value)
                    index = int(show_property[pos1 + 1 : pos2])
                    try:
                        show_property_value = plot_entity.get_point_data(original_prop)[
                            :, index
                        ]
                    except Exception:
                        show_property_value = None
                else:
                    try:
                        prop_names = self.parent.dom_coll.get_uid_properties_names(uid)
                        prop_index = prop_names.index(show_property)
                        n_comp = self.parent.dom_coll.get_uid_properties_components(
                            uid
                        )[prop_index]
                        show_property_value = plot_entity.get_point_data(show_property)
                    except Exception:
                        show_property_value = None
                    else:
                        # Get the n of components for the given property. If it's > 1 then treat it as RGB(A).
                        if n_comp > 1:
                            plot_rgb_option = True
            this_actor = self.plot_PC_3D(
                uid=uid,
                plot_entity=new_plot,
                color_RGB=color_RGB,
                show_property=show_property_value,
                color_bar_range=None,
                show_property_title=show_property_title,
                plot_rgb_option=plot_rgb_option,
                visible=visible,
                point_size=line_thick,
                opacity=opacity,
            )

        elif isinstance(plot_entity, (MapImage, XsImage)):
            # Do not plot directly image - it is much slower.
            # Texture options according to type.
            if show_property == "none" or show_property is None:
                plot_texture_option = None
            else:
                plot_texture_option = self.image_property_texture(plot_entity, show_property)
            this_actor = self.plot_mesh(
                uid=uid,
                plot_entity=plot_entity.frame,
                color_RGB=None,
                show_property=None,
                color_bar_range=None,
                show_property_title=None,
                line_thick=line_thick,
                plot_texture_option=plot_texture_option,
                plot_rgb_option=False,
                visible=visible,
                opacity=opacity,
            )
        elif isinstance(plot_entity, Seismics):
            plot_rgb_option = None
            if isinstance(plot_entity.points, np_ndarray):
                # This check is needed to avoid errors when trying to plot an empty
                # PolyData, just created at the beginning of a digitizing session.
                if show_property == "none" or show_property is None:
                    show_property = None
                elif show_property == "X":
                    show_property = plot_entity.points_X
                elif show_property == "Y":
                    show_property = plot_entity.points_Y
                elif show_property == "Z":
                    show_property = plot_entity.points_Z
                else:
                    if plot_entity.get_point_data_shape(show_property)[-1] == 3:
                        plot_rgb_option = True
                this_actor = self.plot_mesh(
                    uid=uid,
                    plot_entity=plot_entity,
                    color_RGB=color_RGB,
                    show_property=show_property,
                    color_bar_range=None,
                    show_property_title=show_property_title,
                    line_thick=line_thick,
                    plot_texture_option=False,
                    plot_rgb_option=plot_rgb_option,
                    visible=visible,
                    opacity=opacity,
                )
            else:
                this_actor = None
        elif isinstance(plot_entity, TetraSolid):
            plot_rgb_option = None
            preference = "point"
            if plot_entity.GetNumberOfCells() > 0:
                if show_property == "none" or show_property is None:
                    show_property = None
                elif show_property == "X":
                    show_property = plot_entity.points_X
                elif show_property == "Y":
                    show_property = plot_entity.points_Y
                elif show_property == "Z":
                    show_property = plot_entity.points_Z
                elif isinstance(show_property, str) and show_property.endswith("]"):
                    pos1 = show_property.index("[")
                    pos2 = show_property.index("]")
                    original_prop = show_property[:pos1]
                    index = int(show_property[pos1 + 1 : pos2])
                    if original_prop in plot_entity.point_data_keys:
                        show_property = plot_entity.get_point_data(original_prop)[
                            :, index
                        ]
                    elif original_prop in plot_entity.cell_data_keys:
                        show_property = plot_entity.get_cell_data(original_prop)[
                            :, index
                        ]
                        preference = "cell"
                    else:
                        show_property = None
                elif show_property in plot_entity.point_data_keys:
                    if plot_entity.get_point_data_shape(show_property)[-1] == 3:
                        plot_rgb_option = True
                elif show_property in plot_entity.cell_data_keys:
                    if plot_entity.get_cell_data_shape(show_property)[-1] == 3:
                        plot_rgb_option = True
                    preference = "cell"
                else:
                    show_property = None
                this_actor = self.plot_mesh(
                    uid=uid,
                    plot_entity=plot_entity,
                    color_RGB=color_RGB,
                    show_property=show_property,
                    color_bar_range=None,
                    show_property_title=show_property_title,
                    line_thick=line_thick,
                    plot_texture_option=False,
                    plot_rgb_option=plot_rgb_option,
                    visible=visible,
                    opacity=opacity,
                    preference=preference,
                )
            else:
                this_actor = None
        elif isinstance(plot_entity, Voxet):
            plot_rgb_option = None
            if plot_entity.cells_number > 0:
                # This  check is needed to avoid errors when trying to plot an empty Voxet.
                # Here we treat X, Y, Z as None, in order to avoid a crash related to the fact that Voxets
                # do not have XYZ coordinates stored explicitly. This can be improved in the future.
                if any(
                    [
                        show_property == "none",
                        show_property is None,
                        show_property == "X",
                        show_property == "Y",
                        show_property == "Z",
                    ]
                ):
                    show_property = None
                elif isinstance(show_property, str) and show_property.endswith("]"):
                    pos1 = show_property.index("[")
                    pos2 = show_property.index("]")
                    original_prop = show_property[:pos1]
                    index = int(show_property[pos1 + 1 : pos2])
                    show_property = plot_entity.get_point_data(original_prop)[
                        :, :, :, index
                    ]
                else:
                    if plot_entity.get_point_data_shape(show_property)[-1] == 3:
                        plot_rgb_option = True
                # The legend colour is used when no property is shown (with no colour, PyVista
                # would colour the Voxet by its active array).
                this_actor = self.plot_mesh(
                    uid=uid,
                    plot_entity=plot_entity,
                    color_RGB=color_RGB,
                    show_property=show_property,
                    color_bar_range=None,
                    show_property_title=show_property_title,
                    line_thick=line_thick,
                    plot_texture_option=False,
                    plot_rgb_option=plot_rgb_option,
                    visible=visible,
                    opacity=opacity,
                )
            else:
                this_actor = None
        elif isinstance(plot_entity, WellTrace):
            plot_rgb_option = None
            if show_property == "none" or show_property is None:
                show_property = None
                self.plotter.remove_actor(f"{uid}_prop")
            elif show_property == "X":
                self.plotter.remove_actor(f"{uid}_prop")
                show_property = plot_entity.points_X
            elif show_property == "Y":
                self.plotter.remove_actor(f"{uid}_prop")
                show_property = plot_entity.points_Y
            elif show_property == "Z":
                self.plotter.remove_actor(f"{uid}_prop")
                show_property = plot_entity.points_Z
            elif show_property == "MD":
                self.plotter.remove_actor(f"{uid}_prop")
                show_property = plot_entity.get_point_data(data_key="MD")
            elif isinstance(
                show_property, str
            ) and show_property.strip().upper().startswith("LITHOLOGY"):
                # LITHOLOGY RGB property stored as point_data (handles [0], [1], [2] suffixes for RGB components)
                self.plotter.remove_actor(f"{uid}_prop")
                # Use original property name for lookup
                show_property = plot_entity.get_point_data(data_key="LITHOLOGY")
                plot_rgb_option = True
            else:
                self.plotter.remove_actor(f"{uid}_prop")
                prop = plot_entity.plot_along_trace(
                    show_property, method=self.trace_method, camera=self.plotter.camera
                )
                self.plotter.add_actor(prop, name=f"{uid}_prop")
                show_property = None
                show_property_title = None
            this_actor = self.plot_mesh(
                uid=uid,
                plot_entity=plot_entity,
                color_RGB=color_RGB,
                show_property=show_property,
                color_bar_range=None,
                show_property_title=show_property_title,
                line_thick=line_thick,
                plot_texture_option=False,
                plot_rgb_option=plot_rgb_option,
                visible=visible,
                render_lines_as_tubes=False,
                opacity=opacity,
            )
        else:
            # catch errors
            self.print_terminal("error - actor with no class")
            this_actor = None
        return this_actor

    def show_markers(self, uid=None, show_property=None):
        plot_entity = self.parent.well_coll.get_uid_vtk_obj(uid)
        marker_data = self.parent.well_coll.get_uid_marker_names(uid)
        if show_property == "none" or show_property is None:
            show_property = None
            self.plotter.remove_actor(f"{uid}_marker-labels")
            self.plotter.remove_actor(f"{uid}_marker-points")
        elif show_property in marker_data:
            points_pos, points_labels = plot_entity.plot_markers(show_property)
            # print(points_pos,points_labels)
            this_actor = self.plotter.add_point_labels(
                points_pos,
                points_labels,
                always_visible=True,
                show_points=True,
                render_points_as_spheres=True,
                point_size=15,
                font_size=30,
                shape_opacity=0.5,
                name=f"{uid}_marker",
            )
            show_property = None
            show_property_title = None

    def show_labels(self, uid=None, coll_name=None, show_property=None):
        if coll_name == "geol_coll":
            plot_entity = self.parent.geol_coll.get_uid_vtk_obj(uid)
            point = plot_entity.GetCenter()
            name_value = self.parent.geol_coll.get_uid_name(uid)
        elif coll_name == "xsect_coll":
            plot_entity = self.parent.xsect_coll.get_uid_vtk_obj(uid)
            point = plot_entity.GetCenter()
            name_value = self.parent.xsect_coll.get_uid_name(uid)
        elif coll_name == "boundary_coll":
            plot_entity = self.parent.boundary_coll.get_uid_vtk_obj(uid)
            point = plot_entity.GetCenter()
            name_value = self.parent.boundary_coll.get_uid_name(uid)
        elif coll_name == "mesh3d_coll":
            plot_entity = self.parent.mesh3d_coll.get_uid_vtk_obj(uid)
            point = plot_entity.GetCenter()
            name_value = self.parent.mesh3d_coll.get_uid_name(uid)
        elif coll_name == "dom_coll":
            plot_entity = self.parent.dom_coll.get_uid_vtk_obj(uid)
            point = plot_entity.GetCenter()
            name_value = self.parent.dom_coll.get_uid_name(uid)
        elif coll_name == "image_coll":
            plot_entity = self.parent.image_coll.get_uid_vtk_obj(uid)
            point = plot_entity.GetCenter()
            name_value = self.parent.image_coll.get_uid_name(uid)
        elif coll_name == "well_coll":
            plot_entity = self.parent.well_coll.get_uid_vtk_obj(uid)
            point = plot_entity.points[0].reshape(-1, 3)
            name_value = [self.parent.well_coll.get_uid_well_name(uid)]
        elif coll_name == "fluid_coll":
            plot_entity = self.parent.fluid_coll.get_uid_vtk_obj(uid)
            point = plot_entity.GetCenter()
            name_value = self.parent.fluid_coll.get_uid_name(uid)
        elif coll_name == "backgrnd_coll":
            plot_entity = self.parent.backgrnd_coll.get_uid_vtk_obj(uid)
            if self.parent.backgrnd_coll.get_uid_topology(uid) == "PolyLine":
                point = plot_entity.GetCenter()
            else:
                point = plot_entity.points
            name = plot_entity.get_field_data_keys()[0]
            name_value = plot_entity.get_field_data(name)
        if show_property == "none" or show_property is None:
            show_property = None
            self.plotter.remove_actor(f"{uid}_name-labels")
        else:
            self.plotter.add_point_labels(
                point,
                name_value,
                always_visible=True,
                show_points=False,
                font_size=15,
                shape_opacity=0.5,
                name=f"{uid}_name",
            )

    def save_home_view(self):
        self.default_view = self.plotter.camera_position

    def zoom_home_view(self):
        self.plotter.camera_position = self.default_view

    def zoom_active(self):
        self.plotter.reset_camera()

    def toggle_grid(self, checked):
        if checked:
            self.plotter.show_grid(
                color="white",
                font_size=8,
                n_xlabels=3,
                n_ylabels=3,
                n_zlabels=2,
                fmt="%.0f",
                minor_ticks=False,
            )
        else:
            self.plotter.remove_bounds_axes()

    def export_screen(self):
        """Open the screenshot export dialog for high-quality figure export.

        This dialog provides comprehensive options including resolution presets,
        format selection, colormap options, and quality settings.
        """
        # Determine view name based on class type
        view_name = self._get_view_name()

        # Open the screenshot export dialog
        dialog = ScreenshotExportDialog(
            parent=self,
            plotter=self.plotter,
            view_name=view_name,
        )
        dialog.exec()

    def _get_view_name(self):
        """Get a descriptive name for the current view type.

        Returns:
            str: Name of the view (e.g., '3D View', 'Map View', 'XSection View')
        """
        class_name = self.__class__.__name__
        if "3D" in class_name or class_name == "View3D":
            return "3D View"
        elif "Map" in class_name:
            return "Map View"
        elif "Xsection" in class_name or "XSection" in class_name:
            return "XSection View"
        else:
            return "View"

    def create_gif(self):
        """Open the GIF export dialog for creating animated GIFs.

        This dialog provides comprehensive options for creating animated GIFs
        including camera orbit controls, animation presets, and quality settings.
        Perfect for showcasing 3D geomodelling structures in presentations.
        """
        # Determine view name based on class type
        view_name = self._get_view_name()

        # Open the GIF export dialog
        dialog = GifExportDialog(
            parent=self,
            plotter=self.plotter,
            view_name=view_name,
        )
        dialog.exec()

    # ================================  Methods specific to VTK views =================================================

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
        """Plot point clouds in PyVista interactive plotter."""
        if not self.actors_df.empty:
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
        if not visible:
            this_actor.SetVisibility(False)
        if not self.actors_df.empty:
            self.plotter.camera_position = camera_position
        return this_actor

    def plot_mesh(
        self,
        uid=None,
        plot_entity=None,
        color_RGB=None,
        show_property=None,
        color_bar_range=None,
        show_property_title=None,
        line_thick=None,
        plot_texture_option=None,
        plot_rgb_option=None,
        visible=None,
        style="surface",
        point_size=None,
        points_as_spheres=False,
        render_lines_as_tubes=False,
        pickable=True,
        opacity=1.0,
        smooth_shading=False,
        preference="point",
    ):
        """Plot mesh in PyVista interactive plotter."""
        if not self.actors_df.empty:
            # This stores the camera position before redrawing the actor. Added to avoid a bug that sometimes sends
            # the scene to a very distant place or to the origin that is the default position before any mesh is plotted.
            camera_position = self.plotter.camera_position
        if show_property_title is not None and show_property_title != "none":
            show_property_cmap, color_bar_range = self._resolve_scalar_range_and_cmap(
                property_name=show_property_title, color_bar_range=color_bar_range
            )
        else:
            show_property_cmap = None

        this_actor = self.plotter.add_mesh(
            plot_entity,
            color=color_RGB,  # string, RGB list, or hex string, overridden if scalars are specified
            style=style,  # 'surface' (default), 'wireframe', or 'points'
            scalars=show_property,  # str pointing to vtk property or numpy.ndarray
            clim=color_bar_range,  # color bar range for scalars, e.g. [-1, 2]
            show_edges=None,  # bool
            edge_color=None,  # default black
            point_size=point_size,  # was 5.0
            line_width=line_thick,
            opacity=opacity,  # single value > uniform opacity, but string can be specified to map the scalars range to opacity.
            flip_scalars=False,  # flip direction of cmap
            lighting=None,  # bool to enable view-direction lighting
            n_colors=256,  # number of colors to use when displaying scalars
            interpolate_before_map=True,  # bool for smoother scalars display (default True)
            cmap=show_property_cmap,  # name of the Matplotlib colormap, includes 'colorcet' and 'cmocean', and custom colormaps like ['green', 'red', 'blue']
            label=None,  # string label for legend with pyvista.BasePlotter.add_legend
            reset_camera=None,
            scalar_bar_args=None,  # keyword arguments for scalar bar, see pyvista.BasePlotter.add_scalar_bar
            show_scalar_bar=False,  # bool (default True)
            multi_colors=False,  # for MultiBlock datasets
            name=uid,  # actor name
            texture=plot_texture_option,  # vtk.vtkTexture or np_ndarray or boolean, will work if input mesh has texture coordinates. True > first available texture. String > texture with that name already associated to mesh.
            render_points_as_spheres=points_as_spheres,
            render_lines_as_tubes=render_lines_as_tubes,
            smooth_shading=smooth_shading,
            ambient=0.0,
            diffuse=1.0,
            specular=0.0,
            specular_power=100.0,
            nan_color=None,  # color to use for all nan values
            nan_opacity=1.0,  # opacity to use for all nan values
            culling=None,  # 'front', 'back', 'false' (default) > does not render faces that are culled
            rgb=plot_rgb_option,  # True > plot array values as RGB(A) colors
            categories=False,  # True > number of unique values in the scalar used as 'n_colors' argument
            use_transparency=False,  # invert the opacity mapping as transparency mapping
            below_color=None,  # solid color for values below the scalars range in 'clim'
            above_color=None,  # solid color for values above the scalars range in 'clim'
            annotations=None,  # dictionary of annotations for scale bar witor 'points'h keys = float values and values = string annotations
            pickable=pickable,  # bool
            preference=preference,
            log_scale=False,
        )
        if not visible:
            this_actor.SetVisibility(False)
        if not self.actors_df.empty:
            # See above.
            self.plotter.camera_position = camera_position
        return this_actor

    @freeze_gui_on
    def select_actor_with_mouse(self):
        """Function used for actor selection. As long as selection goes on, other actions are
        not allowed by @freeze_gui_on, which is relased later on with freeze_gui_off(self).
        """
        # self.disable_actions()
        self._actor_pick_observer_tag = self.plotter.iren.interactor.AddObserver(
            "LeftButtonPressEvent", self.select_actor
        )
        # self.plotter.iren.interactor.AddObserver('KeyPressEvent',self.clear_selected)
        self.plotter.track_click_position(self.end_pick)
        # No "c" shortcut to clear the selection (confusing): use the Clear selection button.

    def _remove_actor_pick_observer(self):
        """Stop actor selection without removing the camera widget's click handlers."""
        tag = getattr(self, "_actor_pick_observer_tag", None)
        if tag is not None:
            self.plotter.iren.interactor.RemoveObserver(tag)
            self._actor_pick_observer_tag = None

    def end_pick(self, pos):
        """Function used to disable actor picking. Due to some slight difference,
        must be reimplemented in subclasses.
        Do not use @freeze_gui_onoff here, that is used at a higher level."""
        pass

    def clear_selection(self):
        """Deselect, in the project selection, all entities shown in this view.
        The highlight is removed when the selection store notifies the view."""
        self.plotter.remove_bounding_box()
        uids = self.selected_uids
        if uids:
            self.parent.set_selection(uids=uids, mode="remove", source=self)

    def select_actor(self, obj, event):
        """Select actor with VTK picking: click selects only the picked entity among those shown
        in this view, Shift-click toggles it. The selection goes to the project selection store."""
        # initialize render interaction
        style = obj.GetInteractorStyle()
        style.SetDefaultRenderer(self.plotter.renderer)
        pos = obj.GetEventPosition()
        shift = obj.GetShiftKey()

        # create picker
        # Note that https://discourse.vtk.org/t/get-picked-vtk-actor/3474 says vtkPropPicker() is problematic
        # picker = vtkPropPicker()
        # picker_output = picker.PickProp(pos[0], pos[1], style.GetDefaultRenderer())
        # on the other hand vtkCellPicker() allows setting the tolerance for picking
        picker = vtkCellPicker()
        picker.SetTolerance(0.01)
        picker_output = picker.Pick(pos[0], pos[1], 0, style.GetDefaultRenderer())
        actor = picker.GetActor()
        if actor is None or not actor.GetVisibility() or not actor.GetPickable():
            return None

        # show messages in terminal
        self.print_terminal(f"Picker tolerance: {picker.GetTolerance()}")
        self.print_terminal(f"Picker output: {picker_output}")
        # self.print_terminal(f"Picker actor: {actor}")

        # proceed if an actor is selected
        if self.get_uid_from_actor(actor=actor):
            # Get uid of picked actor
            sel_uid = self.get_uid_from_actor(actor=actor)
            self.print_terminal(f"Picked uid: {sel_uid}")

            collection = self.actors_df.loc[
                self.actors_df["uid"] == sel_uid, "collection"
            ]
            collection = collection.values[0] if not collection.empty else None

            if shift:
                # Shift-click toggles the picked entity in the selection.
                self.parent.set_selection(
                    uids=[sel_uid], mode="toggle", collection=collection, source=self
                )
            else:
                # Click: the picked entity replaces the selection of the entities in this view
                # (entities not shown here keep their selection state).
                others = [uid for uid in self.selected_uids if uid != sel_uid]
                if others:
                    self.parent.set_selection(uids=others, mode="remove", source=self)
                self.parent.set_selection(
                    uids=[sel_uid], mode="add", collection=collection, source=self
                )
                # Picking an already selected entity changes nothing, but shows its tab.
                self.parent.show_collection_tab(collection)
            self.print_terminal(f"Selected uids: {self.selected_uids}")

        else:
            return None

    def remove_entity(self):
        """Remove selected entities through the project and let its signal update all views."""
        self.parent.entity_remove()

    def vert_exag(self):
        exag_value = input_one_value_dialog(
            parent=self,
            title="Vertical exaggeration options",
            label="Set vertical exaggeration",
            default_value=1.0,
        )

        self.plotter.set_scale(zscale=exag_value)

    # ================================  Placeholders for required methods, implemented in child classes ===============

    def set_orientation_widget(self):
        """Set the orientation widget to the correct orientation.
        To be implementyed in subclasses."""
        pass

    def show_qt_canvas(self):
        """Show the Qt Window. To be reimplemented in some subclass."""
        pass


# __init_subclass__ wraps the methods re-implemented in subclasses; wrap ViewVTK's own here.
_wrap_highlight_aware_methods(ViewVTK)
