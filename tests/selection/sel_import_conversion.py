"""Headless check: importers convert property names to the PZero conventions after one confirmation
per import: orientation names (e.g. "Dip (degrees)", "dip_direction", "plunge") to Dip, Direction,
Plunge, Trend; normals components and lowercase normals to the 3-component Normals (sign kept);
R, G, B to RGB for point clouds. Point clouds, GOCAD and VTK files."""
import os
import sys
import tempfile
import types

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, str(__import__("pathlib").Path(__file__).resolve().parents[2]))

from PySide6.QtWidgets import QApplication

app = QApplication.instance() or QApplication(sys.argv)
import numpy as np  # noqa: E402
import pyvista as pv  # noqa: E402
import pzero.orientation_analysis as oa  # noqa: E402
import pzero.imports.pyvista2vtk as pv2  # noqa: E402
from pzero.project_window import ProjectWindow  # noqa: E402
from pzero.imports.gocad2vtk import gocad2vtk  # noqa: E402
from pzero.imports.pc2vtk import pc2vtk  # noqa: E402

failed = False


def check(label, cond):
    global failed
    print(("PASS " if cond else "FAIL ") + label)
    failed |= not cond


# ---- plans
plan = oa.describe_property_plan(oa.plan_imported_properties(
    ["Nx", "Ny", "Nz", "Dip (degrees)", "Dip direction (degrees)", "Intensity"]))
check("plan: normals components merged, names with units converted",
      plan == ["Nx, Ny, Nz -> Normals (3 components)", "Dip (degrees) -> Dip", "Dip direction (degrees) -> Direction"])
check("plan: colour channels merged only when asked (point clouds)",
      "R, G, B -> RGB (3 components)" in oa.describe_property_plan(oa.plan_imported_properties(["R", "G", "B"], rgb=True))
      and not oa.plan_imported_properties(["R", "G", "B"]))
check("plan: plunge / azimuth -> Plunge / Trend; normals -> Normals; nothing if already canonical",
      oa.describe_property_plan(oa.plan_imported_properties(["plunge", "azimuth"])) == ["plunge -> Plunge", "azimuth -> Trend"]
      and oa.describe_property_plan(oa.plan_imported_properties(["normals"])) == ["normals -> Normals"]
      and oa.plan_imported_properties(["Normals", "Dip", "Direction", "value"]) == [])

pw = ProjectWindow()
terminal = []
pw.print_terminal = lambda string=None: terminal.append(str(string))
asked = []
answer = {"value": 0}  # 0 = Convert, 1 = Keep
oa.options_dialog = lambda **kw: asked.append(kw["message"]) or answer["value"]
tmp = tempfile.mkdtemp(prefix="pzero_import_")

# ---- GOCAD: two objects in one file, one question
gocad_file = os.path.join(tmp, "attitudes.vs")
with open(gocad_file, "w") as f:
    for name in ("set_a", "set_b"):
        f.write(f"GOCAD VSet 1\nHEADER {{\nname:{name}\n}}\nPROPERTIES dip dip_direction\nESIZES 1 1\n"
                "PVRTX 1 0 0 0 30 90\nPVRTX 2 1 0 0 135 270\nEND\n")
import pzero.imports.gocad2vtk as g2v  # noqa: E402

# the importer's own dialogs: default scenario and role, feature from name (no), legend reset (no)
g2v.input_text_dialog = lambda **kw: "undef"
g2v.input_combo_dialog = lambda **kw: kw["choice_list"][0]
g2v.options_dialog = lambda **kw: 1
oa.start_property_import(pw)
gocad2vtk(self=pw, in_file_name=gocad_file, uid_from_name=False)
gocad_uids = pw.geol_coll.df["uid"].tolist()
check("GOCAD: both objects imported", len(gocad_uids) == 2)
check("GOCAD: dip, dip_direction -> Dip, Direction (metadata and arrays)",
      all(pw.geol_coll.get_uid_properties_names(u) == ["Dip", "Direction"]
          and {"Dip", "Direction"} <= set(pw.geol_coll.get_uid_vtk_obj(u).point_data_keys) for u in gocad_uids))
check("GOCAD: asked once for the two objects of the import", len(asked) == 1 and "attitudes.vs" in asked[0])

# ---- VTK file: lowercase normals, plunge / trend with units; answered "Keep"
asked.clear()
answer["value"] = 1
mesh = pv.Plane(i_resolution=2, j_resolution=2).triangulate()
mesh.point_data["normals"] = np.tile([0.0, 0.0, 1.0], (mesh.n_points, 1))  # upward: kept as given
mesh.point_data["Plunge (deg)"] = np.zeros(mesh.n_points)
vtk_file = os.path.join(tmp, "surface.vtp")
mesh.save(vtk_file)
pv2.QFileDialog = types.SimpleNamespace(getOpenFileName=lambda *a, **k: (vtk_file, ""))
pv2.input_combo_dialog = lambda **kw: kw["choice_list"][0]  # TriSurf in Geology
pv2.pyvista2vtk(pw)
kept_uid = pw.geol_coll.df["uid"].iloc[-1]
check("VTK: conversion refused -> original names kept",
      len(asked) == 1 and {"normals", "Plunge (deg)"} <= set(pw.geol_coll.get_uid_properties_names(kept_uid)))
asked.clear()
answer["value"] = 0
pv2.pyvista2vtk(pw)
conv_uid = pw.geol_coll.df["uid"].iloc[-1]
conv = pw.geol_coll.get_uid_vtk_obj(conv_uid)
check("VTK: normals -> Normals, Plunge (deg) -> Plunge; normals keep their sign",
      {"Normals", "Plunge"} <= set(pw.geol_coll.get_uid_properties_names(conv_uid))
      and np.allclose(conv.get_point_data("Normals")[:, 2], 1.0))
check("menu label: Import VTK/PLY/OBJ/STL", pw.actionImportPyVista.text() == "Import VTK/PLY/OBJ/STL")

# ---- point cloud: R G B, nx ny nz (one upward), Dip (degrees)
asked.clear()
pc_file = os.path.join(tmp, "cloud.csv")
with open(pc_file, "w") as f:
    f.write("x,y,z,R,G,B,nx,ny,nz,Dip (degrees)\n")
    f.write("0,0,0,255,0,0,0,0,-1,10\n1,0,0,0,255,0,0,0,1,170\n0,1,0,0,0,255,0.6,0,-0.8,37\n")
origin = types.SimpleNamespace(parent=pw)
oa.start_property_import(pw)
pc2vtk(in_file_name=pc_file, col_names=["X", "Y", "Z", "R", "G", "B", "nx", "ny", "nz", "Dip (degrees)"],
       row_range=range(1, 4), header_row=0, usecols=list(range(10)), delimiter=",", self=origin)
pc_uid = pw.dom_coll.df["uid"].iloc[-1]
pc = pw.dom_coll.get_uid_vtk_obj(pc_uid)
names = pw.dom_coll.get_uid_properties_names(pc_uid)
check("point cloud: R, G, B -> RGB; nx, ny, nz -> Normals; Dip (degrees) -> Dip",
      {"RGB", "Normals", "Dip"} <= set(names) and not {"R", "nx", "Dip (degrees)"} & set(names))
check("point cloud: RGB values and normals kept as given (upward normal not flipped)",
      np.array_equal(pc.get_point_data("RGB")[0], [255, 0, 0]) and pc.get_point_data("Normals")[1, 2] > 0)
check("point cloud: asked once", len(asked) == 1)

# ---- Import VTK/PLY/OBJ/STL: the user chooses entity type and collection
offered = []


def import_as(path, label_start):
    pv2.QFileDialog = types.SimpleNamespace(getOpenFileName=lambda *a, **k: (path, ""))

    def choose(**kw):
        offered.append(kw["choice_list"])
        return next(c for c in kw["choice_list"] if c.startswith(label_start))

    pv2.input_combo_dialog = choose
    pv2.pyvista2vtk(pw)


rng_i = np.random.default_rng(4)
small_cloud = pv.PolyData(rng_i.random((50, 3)))
small_cloud.point_data["RGB"] = (rng_i.random((50, 3)) * 255).astype(np.uint8)
small_ply = os.path.join(tmp, "small_cloud.ply")
small_cloud.save(small_ply, texture="RGB")
n_dom = len(pw.dom_coll.df)
import_as(small_ply, "Point cloud (PCDom)")
check("points: offered as VertexSet in Geology, Fluids, Background, or point cloud (PCDom) in DEMs and DOMs",
      offered[-1] == ["VertexSet in Geology", "VertexSet in Fluids", "VertexSet in Background",
                      "Point cloud (PCDom) in DEMs and DOMs"])
check("points imported as a point cloud in DEMs and DOMs, with RGB",
      len(pw.dom_coll.df) == n_dom + 1 and pw.dom_coll.df["topology"].iloc[-1] == "PCDom"
      and "RGB" in pw.dom_coll.df["properties_names"].iloc[-1])
big_cloud = pv.PolyData(rng_i.random((12000, 3)))
big_ply = os.path.join(tmp, "big_cloud.ply")
big_cloud.save(big_ply)
n_fluid = len(pw.fluid_coll.df)
import_as(big_ply, "VertexSet in Fluids")
check("large point set: point cloud proposed first; imported as VertexSet in Fluids when chosen",
      offered[-1][0].startswith("Point cloud") and len(pw.fluid_coll.df) == n_fluid + 1
      and pw.fluid_coll.df["topology"].iloc[-1] == "VertexSet")
line_file = os.path.join(tmp, "line.vtp")
pv.Line((0, 0, 0), (1, 1, 0), resolution=4).save(line_file)
n_bound = len(pw.boundary_coll.df)
import_as(line_file, "PolyLine in Boundaries")
check("lines: PolyLine in Geology, Fluids, Background, Boundaries; imported in Boundaries",
      offered[-1] == ["PolyLine in Geology", "PolyLine in Fluids", "PolyLine in Background", "PolyLine in Boundaries"]
      and len(pw.boundary_coll.df) == n_bound + 1 and pw.boundary_coll.df["topology"].iloc[-1] == "PolyLine")
quad_file = os.path.join(tmp, "quads.stl")
pv.Plane(i_resolution=3, j_resolution=3).triangulate().save(quad_file)
n_dom = len(pw.dom_coll.df)
import_as(quad_file, "DOM surface (TSDom)")
check("surfaces: TriSurf in the four collections or DOM surface (TSDom); imported as TSDom",
      offered[-1][-1] == "DOM surface (TSDom) in DEMs and DOMs" and len(offered[-1]) == 5
      and pw.dom_coll.df["topology"].iloc[-1] == "TSDom" and len(pw.dom_coll.df) == n_dom + 1)
obj_file = os.path.join(tmp, "quads.obj")
pv.Plane(i_resolution=3, j_resolution=3).save(obj_file)  # quads: triangulated
n_geo = len(pw.geol_coll.df)
import_as(obj_file, "TriSurf in Geology")
added = pw.geol_coll.get_uid_vtk_obj(pw.geol_coll.df["uid"].iloc[-1])
check("quad surface (OBJ) triangulated into a TriSurf in Geology",
      len(pw.geol_coll.df) == n_geo + 1 and pw.geol_coll.df["topology"].iloc[-1] == "TriSurf"
      and added.GetNumberOfPolys() == 18)
vtu_file = os.path.join(tmp, "triangles.vtu")
pv.Plane(i_resolution=2, j_resolution=2).triangulate().cast_to_unstructured_grid().save(vtu_file)
import_as(vtu_file, "TriSurf in Fluids")
check("unstructured grid of triangles (.vtu) imported as a TriSurf",
      pw.fluid_coll.df["topology"].iloc[-1] == "TriSurf"
      and pw.fluid_coll.get_uid_vtk_obj(pw.fluid_coll.df["uid"].iloc[-1]).GetNumberOfPolys() == 8)

# empty (or damaged, e.g. all zero bytes) file: reported, nothing imported, no question
empty_file = os.path.join(tmp, "damaged.obj")
with open(empty_file, "wb") as f:
    f.write(bytes(1000))
counts = [len(c.df) for c in (pw.geol_coll, pw.fluid_coll, pw.dom_coll)]
offered.clear()
terminal.clear()
import_as(empty_file, "TriSurf")
check("damaged file: reported as containing no points, nothing imported, no question",
      not offered and any("contains no points" in t for t in terminal)
      and counts == [len(c.df) for c in (pw.geol_coll, pw.fluid_coll, pw.dom_coll)])

# TSDom (not fully implemented): shown as a plain surface, without "actor with no class"
from pzero.views.view_3d import View3D  # noqa: E402
from pzero.views.view_map import ViewMap  # noqa: E402

tsdom_uid = pw.dom_coll.df.loc[pw.dom_coll.df["topology"] == "TSDom", "uid"].iloc[-1]
terminal.clear()
for view_class in (View3D, ViewMap):
    view = view_class(parent=pw)
    for _ in range(3):
        app.processEvents()
    actor_row = view.actors_df.loc[view.actors_df["uid"] == tsdom_uid]
    check(f"{view_class.__name__}: TSDom shown as a surface (temporary failsafe)",
          len(actor_row) == 1 and actor_row["actor"].values[0] is not None)
    view.close()
check("no 'actor with no class' for TSDom", not any("no class" in t for t in terminal))

__import__("shutil").rmtree(tmp, ignore_errors=True)
print("RESULT:", "FAILED" if failed else "ALL PASSED")
