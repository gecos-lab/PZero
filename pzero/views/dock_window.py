"""dock_window.py
PZero© Andrea Bistacchi"""

# PySide6 imports____
from PySide6.QtWidgets import QDockWidget
from PySide6.QtCore import Qt

# PZero imports____
from .view_3d import View3D
from .view_map import ViewMap
from .view_xsection import ViewXsection
from .view_stereoplot import ViewStereoplot
from .view_interpretation import ViewInterpretation
from .table_view_dialog import ViewTable
from .abstract_view_vtk import ViewVTK
from PySide6.QtCore import QTimer


class DockWindow(QDockWidget):
    """Creates a QDockWidget and then fills it with a single QWidget that includes all objects of a dockable graphical window.
    Each window needs its specific dock widget in order to be dockable, movable anc closable independently.
    In the following code, copied from Qt Designer (Form > View Python code - layout saved as project_window_with_dock_widget.ui),
    the dock widget is locked to the right dock area, floatable, movable and closable, hence it will only appear in the
    right dock area or undocked on the desktop."""

    def __init__(self, parent=None, window_type=None, *args, **kwargs):
        super(DockWindow, self).__init__(parent, *args, **kwargs)

        # Connect signal and set attribute to delete dock widget (not only hide it) when the project is closed.
        parent.signals.project_close.connect(self._close_for_project)
        self.setAttribute(Qt.WA_DeleteOnClose, True)

        # Set other dock window graphical properties.
        self.sizePolicy().setHorizontalStretch(2)
        self.setWindowTitle(window_type)
        self.setFeatures(
            QDockWidget.DockWidgetClosable
            | QDockWidget.DockWidgetFloatable
            | QDockWidget.DockWidgetMovable
        )
        self.setAllowedAreas(Qt.RightDockWidgetArea)

        # Create the graphical window as a QWidget to be included in the QDockWidget as its canvas content
        # This list must be updated if new window classes are added.
        view_classes = {
            "View3D": View3D,
            "ViewMap": ViewMap,
            "ViewXsection": ViewXsection,
            "ViewStereoplot": ViewStereoplot,
            "ViewInterpretation": ViewInterpretation,
            "ViewTable": ViewTable,
        }
        self.canvas = None
        if window_type not in view_classes:
            # Exit doing nothing in case the window type is not supported/recognized.
            parent.print_terminal(f"Window type not recognized: {window_type}")
            self._discard(parent)
            return
        # Views already on the project window: a view that fails in its constructor is found as
        # the new one (the constructor never returns it).
        views_before = set(self._child_views(parent))
        try:
            self.canvas = view_classes[window_type](parent=parent)
            # Add the content widget to the dock widget and add the dock widget to the main project
            # window. After this has been set, self.canvas is the same object as self.widget().
            self.setWidget(self.canvas)
        except Exception as exc:
            # A view that fails (or is cancelled, e.g. no cross-section chosen) while it opens must
            # not stay on the project window as a stray dock or canvas, drawn at its top left.
            cancelled = (
                window_type == "ViewXsection"
                and self.canvas is not None
                and not getattr(self.canvas, "this_x_section_uid", None)
            )
            if not cancelled:  # a cancelled choice needs no message
                import traceback

                parent.print_terminal(
                    f"{window_type} could not be opened: {exc}\n{traceback.format_exc()}"
                )
            self._discard(
                parent, [v for v in self._child_views(parent) if v not in views_before]
            )
            return
        # Cross-section views show the name of their section in the tab (chosen when the view opens).
        x_section_name = getattr(self.canvas, "this_x_section_name", None)
        if window_type == "ViewXsection" and x_section_name:
            self.setWindowTitle(f"Xsection {x_section_name}")
        parent.addDockWidget(Qt.RightDockWidgetArea, self)

        # Make all dock widgets tabbed if more than one is open: tab this view with the first other
        # docked view (findChildren also returns this dock itself, so it cannot be used directly).
        # Only docks really in the right dock area: tabifying with a dock outside the layout (e.g.
        # left over by a view that failed to open) would take this dock out of the layout too.
        other_docked_views = [
            dock
            for dock in parent.findChildren(DockWindow)
            if dock is not self
            and not dock.isFloating()
            and getattr(dock, "canvas", None) is not None
            and parent.dockWidgetArea(dock) == Qt.RightDockWidgetArea
            and not dock.isHidden()
        ]
        if other_docked_views:
            parent.tabifyDockWidget(other_docked_views[0], self)
        # When the first view is opened, give 2/3 of the project window width to the views and 1/3
        # to tables and legends (later views are tabbed in the same area and keep this split).
        if not any(
            dock is not self for dock in parent.findChildren(DockWindow)
        ):
            QTimer.singleShot(0, lambda: self._give_two_thirds_to_views(parent))
        # else:
        #     if window_type == "View3D":
        #         parent.print_terminal(
        #             "\nWarning: as far as the orientation widget problem is not solved, please resize the window to make it smaller.\n"
        #         )
        if window_type == "View3D":
            QTimer.singleShot(0, self._resize_then_init_3d_camera_widget)

    def _give_two_thirds_to_views(self, parent):
        """Resize the right dock area (views) to 2/3 of the project window width; the project window
        keeps this proportion on resize (see ProjectWindow.apply_view_area_ratio)."""
        try:
            if not self.isFloating():
                parent.apply_view_area_ratio(2.0 / 3.0)
        except RuntimeError:
            pass  # dock already closed

    def resizeEvent(self, event):
        """Report size changes to the project window, which remembers divider moves."""
        super().resizeEvent(event)
        try:
            self.parent().view_dock_resized(self)
        except (AttributeError, RuntimeError):
            pass

    # Temporary fix for issue 242 and 243: the 3D camera orientation widget
    # is not correctly displayed when the 3D view is first opened.
    def _resize_then_init_3d_camera_widget(self):
        """Nudge dock size, then rebuild the 3D camera orientation widget."""
        try:
            # Trigger the same layout refresh users do manually by resizing the dock.
            width = max(int(self.width()), 4)
            height = max(int(self.height()), 4)
            self.resize(width - 1, height)
            self.resize(width, height)
            self.canvas.plotter.clear_camera_widgets()
            self.canvas.plotter.add_camera_orientation_widget()
        except Exception:
            pass

    @staticmethod
    def _child_views(parent=None):
        """Views (QMainWindow) that are direct children of the project window, i.e. not in a dock."""
        from PySide6.QtWidgets import QMainWindow

        return [w for w in parent.findChildren(QMainWindow) if w.parentWidget() is parent]

    def _discard(self, parent=None, stray_views=()):
        """Remove this dock, and its view if it was built (or the views left by a failed
        constructor, stray_views), after a failed or cancelled opening."""
        try:
            parent.signals.project_close.disconnect(self._close_for_project)
        except (RuntimeError, TypeError):
            pass
        canvases = [c for c in [self.canvas, *stray_views] if c is not None]
        self.canvas = None
        for canvas in dict.fromkeys(canvases):
            self._remove_view(canvas)
        self._canvas_disposed = True
        self.hide()
        self.setParent(None)
        self.deleteLater()

    @staticmethod
    def _remove_view(canvas=None):
        """Disconnect, close the plotter of and delete a view that is not in a dock."""
        from shiboken6 import isValid

        try:
            if isValid(canvas):
                try:
                    canvas.disconnect_all_signals()
                except Exception:
                    pass
                plotter = getattr(canvas, "plotter", None)
                if plotter is not None:
                    try:
                        plotter.close()
                    except Exception:
                        pass
                canvas.hide()
                canvas.setParent(None)
                canvas.deleteLater()
        except RuntimeError:
            pass  # view whose base class was never initialised: nothing to remove

    def _dispose_canvas(self):
        """Disconnect before deletion, including project changes via deleteLater."""
        if getattr(self, "_canvas_disposed", False):
            return
        self._canvas_disposed = True
        self.canvas.disconnect_all_signals()
        if isinstance(self.canvas, ViewVTK):
            self.canvas.plotter.close()

    def _close_for_project(self):
        # deleteLater does not call closeEvent. Floating docks must be disposed
        # too, rather than taking the normal "dock again" close-button route.
        self._dispose_canvas()
        self.deleteLater()

    def closeEvent(self, event):
        """Override the standard closeEvent method in two cases:
        1) when a window is floating, "closing" it actually brings it back in
        the docking area;
        2) when really closing/deleting a window, self.plotter.close() is needed
        to cleanly close the vtk plotter and disconnect_all_lambda_signals."""
        # Case to send floating window back to docking area.
        if self.isFloating():
            self.setFloating(False)
            event.ignore()
            return
        # Case to actually close/delete a window, disconnecting all signals
        # of BaseView(), then cleanly close the VTK plotter.
        self.canvas.enable_actions()
        self._dispose_canvas()
        event.accept()
