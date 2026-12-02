"""Headless check: a view that fails while opening, or a cross-section view opened without choosing
a section, leaves no stray dock or view on the project window (drawn at its top left), reports in
the terminal, and later views still go to the right dock area, tabbed."""
import os
import sys

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, str(__import__("pathlib").Path(__file__).resolve().parents[2]))

from PySide6.QtWidgets import QApplication, QMainWindow

app = QApplication.instance() or QApplication(sys.argv)
from PySide6.QtCore import Qt  # noqa: E402
from pzero.project_window import ProjectWindow  # noqa: E402
import pzero.views.view_3d as v3  # noqa: E402
import pzero.views.view_xsection as vx  # noqa: E402
from pzero.views.dock_window import DockWindow  # noqa: E402

failed = False


def check(label, cond):
    global failed
    print(("PASS " if cond else "FAIL ") + label)
    failed |= not cond


pw = ProjectWindow()
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))  # this folder (helper)
from headless_vtk import disable_vtk_rendering  # noqa: E402

disable_vtk_rendering()  # shown windows: no rendering without OpenGL
pw.show()
terminal = []
pw.print_terminal = lambda string=None: terminal.append(str(string))


def docks():
    for _ in range(3):
        app.processEvents()
    return pw.findChildren(DockWindow)


def all_docked():
    return all(pw.dockWidgetArea(d) == Qt.RightDockWidgetArea and d.canvas is not None for d in docks())


def stray_views():
    return [w for w in pw.findChildren(QMainWindow) if w.parentWidget() is pw]


DockWindow(parent=pw, window_type="View3D")
check("first view docked", len(docks()) == 1 and all_docked())

vx.message_dialog = lambda **kw: None  # no cross-sections in the project
DockWindow(parent=pw, window_type="ViewXsection")
check("cross-section view without a section: no dock left, no error message",
      len(docks()) == 1 and not stray_views() and not terminal)

original = v3.View3D.initialize_menu_tools
v3.View3D.initialize_menu_tools = lambda self: (original(self), 1 / 0)
DockWindow(parent=pw, window_type="View3D")
v3.View3D.initialize_menu_tools = original
check("view failing in its constructor: no dock or view left, error reported",
      len(docks()) == 1 and not stray_views() and any("could not be opened" in t for t in terminal))

DockWindow(parent=pw, window_type="ViewMap")
DockWindow(parent=pw, window_type="View3D")
check("later views docked in the right area and tabbed",
      len(docks()) == 3 and all_docked() and not stray_views()
      and all(pw.tabifiedDockWidgets(d) for d in docks()))
print("RESULT:", "FAILED" if failed else "ALL PASSED")
