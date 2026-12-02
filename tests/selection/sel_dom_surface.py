"""Headless check: DOM surfaces (TSDom) are shown with the legend colour, a point or cell property,
a component, or their true colours ("RGB total") from a point or cell RGB / RGBA property, in the 3D
and map views; the tree drop-down offers "RGB total"."""
import os
import sys
from copy import deepcopy
from uuid import uuid4

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, str(__import__("pathlib").Path(__file__).resolve().parents[2]))

from PySide6.QtWidgets import QApplication, QComboBox

app = QApplication.instance() or QApplication(sys.argv)
import numpy as np  # noqa: E402
import pyvista as pv  # noqa: E402
from PySide6.QtCore import Qt  # noqa: E402
from pzero.project_window import ProjectWindow  # noqa: E402
from pzero.entities_factory import TSDom  # noqa: E402
from pzero.views.view_3d import View3D  # noqa: E402
from pzero.views.view_map import ViewMap  # noqa: E402

failed = False


def check(label, cond):
    global failed
    print(("PASS " if cond else "FAIL ") + label)
    failed |= not cond


pw = ProjectWindow()
terminal = []
pw.print_terminal = lambda string=None: terminal.append(str(string))
rng = np.random.default_rng(3)


def add_tsdom(name, mesh):
    obj = TSDom()
    obj.ShallowCopy(mesh)
    names, comps = [], []
    for data in (obj.GetPointData(), obj.GetCellData()):
        for i in range(data.GetNumberOfArrays()):
            names.append(data.GetArrayName(i))
            comps.append(data.GetArray(i).GetNumberOfComponents())
    d = deepcopy(pw.dom_coll.entity_dict)
    d.update(name=name, uid=str(uuid4()), topology="TSDom", vtk_obj=obj,
             properties_names=names, properties_components=comps)
    return pw.dom_coll.add_entity_from_dict(entity_dict=d)


# vertex colours (uint8) and a point scalar; face colours (RGBA floats 0-1) and a cell scalar
base = pv.Plane(i_resolution=4, j_resolution=4).triangulate()
point_mesh = base.copy()
point_mesh.point_data["RGB"] = (rng.random((point_mesh.n_points, 3)) * 255).astype(np.uint8)
point_mesh.point_data["height"] = rng.random(point_mesh.n_points)
point_uid = add_tsdom("vertex_colours", point_mesh)
cell_mesh = base.copy()
cell_mesh.point_data.clear()
cell_mesh.cell_data["RGBA"] = rng.random((cell_mesh.n_cells, 4))
cell_mesh.cell_data["roughness"] = rng.random(cell_mesh.n_cells)
cell_uid = add_tsdom("face_colours", cell_mesh)


def combo_items(view, uid):
    tree = view.tree_from_coll(coll=pw.dom_coll)
    for item in tree.findItems("", Qt.MatchContains | Qt.MatchRecursive):
        if tree.get_item_uid(item) == uid:
            for column in range(tree.columnCount()):
                widget = tree.itemWidget(item, column)
                if isinstance(widget, QComboBox):
                    return [widget.itemText(i) for i in range(widget.count())]
    return []


# VTK: colour mode 1 = colormap, 2 = direct colours; scalar mode 1 = point data, 2 = cell data
def mapper(view, uid):
    return view.get_actor_by_uid(uid).GetMapper()


for view_class in (View3D, ViewMap):
    name = view_class.__name__
    view = view_class(parent=pw)
    for _ in range(3):
        app.processEvents()
    check(f"{name}: both DOM surfaces shown", all(view.get_actor_by_uid(u) is not None for u in (point_uid, cell_uid)))
    check(f"{name}: tree offers RGB total for point RGB and cell RGBA",
          "RGB total" in combo_items(view, point_uid) and "RGB total" in combo_items(view, cell_uid))

    view.toggle_property(collection_name="dom_coll", uid=point_uid, prop_text="RGB total")
    m = mapper(view, point_uid)
    check(f"{name}: RGB total from vertex colours -> direct colours on points",
          m.GetScalarVisibility() and m.GetColorMode() == 2 and m.GetScalarMode() == 1
          and m.GetInput().GetNumberOfPoints() == point_mesh.n_points)

    view.toggle_property(collection_name="dom_coll", uid=cell_uid, prop_text="RGB total")
    m = mapper(view, cell_uid)
    check(f"{name}: RGB total from face colours (RGBA floats) -> direct colours on cells",
          m.GetScalarVisibility() and m.GetColorMode() == 2 and m.GetScalarMode() == 2)

    view.toggle_property(collection_name="dom_coll", uid=cell_uid, prop_text="roughness")
    m = mapper(view, cell_uid)
    check(f"{name}: cell scalar property mapped on cells with a colormap",
          m.GetScalarVisibility() and m.GetColorMode() == 1 and m.GetScalarMode() == 2)

    view.toggle_property(collection_name="dom_coll", uid=point_uid, prop_text="RGB[1]")
    m = mapper(view, point_uid)
    check(f"{name}: a component (RGB[1]) mapped with a colormap",
          m.GetScalarVisibility() and m.GetColorMode() == 1 and m.GetScalarMode() == 1)

    view.toggle_property(collection_name="dom_coll", uid=point_uid, prop_text="none")
    check(f"{name}: none -> legend colour", not mapper(view, point_uid).GetScalarVisibility())
    view.close()

check("no 'actor with no class'", not any("no class" in t for t in terminal))
print("RESULT:", "FAILED" if failed else "ALL PASSED")
