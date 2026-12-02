"""pyvista2vtk.py
PZero© Andrea Bistacchi"""

from uuid import uuid4
from pyvista import read as pv_read
from qtpy.QtWidgets import QFileDialog
from copy import deepcopy
import os
from vtk import vtkXMLImageDataReader
from pzero.helpers.helper_dialogs import input_combo_dialog

from pzero.entities_factory import (
    VertexSet,
    PolyLine,
    TriSurf,
    TetraSolid,
    Voxet,
    XsVoxet,
    PCDom,
    TSDom,
)


def _read_dataset(in_file_name):
    """Use a direct VTK reader for .vti files and fall back to PyVista otherwise."""
    if os.path.splitext(in_file_name)[1].lower() == ".vti":
        reader = vtkXMLImageDataReader()
        reader.SetFileName(in_file_name)
        reader.Update()
        return reader.GetOutput()
    return pv_read(in_file_name)


def _collect_properties_metadata(vtk_obj):
    """Extract array metadata without materializing NumPy views of large datasets."""
    properties_names = []
    properties_components = []
    properties_types = []

    point_data = vtk_obj.GetPointData()
    if point_data:
        for idx in range(point_data.GetNumberOfArrays()):
            array = point_data.GetArray(idx)
            if array is None:
                continue
            name = array.GetName()
            if not name:
                continue
            properties_names.append(name)
            properties_components.append(array.GetNumberOfComponents())
            properties_types.append(array.GetDataTypeAsString())

    cell_data = vtk_obj.GetCellData()
    if cell_data:
        for idx in range(cell_data.GetNumberOfArrays()):
            array = cell_data.GetArray(idx)
            if array is None:
                continue
            name = array.GetName()
            if not name or name in properties_names:
                continue
            properties_names.append(name)
            properties_components.append(array.GetNumberOfComponents())
            properties_types.append(array.GetDataTypeAsString())

    return properties_names, properties_components, properties_types


def _choose_volume_output_collection(self, topology):
    """Ask whether a structured volume should be stored in Images or Meshes."""
    collection_name = input_combo_dialog(
        parent=self,
        title="Collection",
        label=f"Assign {topology} to collection",
        choice_list=["Images", "Meshes"],
    )
    if collection_name == "Images":
        return self.image_coll
    if collection_name == "Meshes":
        return self.mesh3d_coll
    return None


# Collections offered for points, lines and surfaces (wells and cross-sections need their own data).
_GEOMETRY_COLLECTIONS = ("geol_coll", "fluid_coll", "backgrnd_coll", "boundary_coll")
# Point sets with more points than this are proposed as point clouds first.
_POINT_CLOUD_PROPOSAL = 10000


def _choose_destination(self, kind, n_points, file_label):
    """Ask what an imported dataset becomes: points -> VertexSet (in a collection that accepts it)
    or point cloud (PCDom, DEMs and DOMs); lines -> PolyLine; surfaces -> TriSurf or DOM surface
    (TSDom, DEMs and DOMs). Returns (topology, collection) or None if cancelled."""
    topology = {"points": "VertexSet", "lines": "PolyLine", "surface": "TriSurf"}[kind]
    options = []
    for collection_name in _GEOMETRY_COLLECTIONS:
        collection = getattr(self, collection_name, None)
        if collection is not None and topology in collection.valid_topologies:
            label = f"{topology} in {self.collection_display_name(collection_name)}"
            options.append((label, topology, collection))
    dom_label = self.collection_display_name("dom_coll")
    if kind == "points":
        cloud = (f"Point cloud (PCDom) in {dom_label}", "PCDom", self.dom_coll)
        if n_points > _POINT_CLOUD_PROPOSAL:
            options.insert(0, cloud)
        else:
            options.append(cloud)
    elif kind == "surface":
        options.append((f"DOM surface (TSDom) in {dom_label}", "TSDom", self.dom_coll))
    what = {"points": f"{n_points} points", "lines": "lines", "surface": "surface"}[kind]
    choice = input_combo_dialog(
        parent=self,
        title="Import VTK/PLY/OBJ/STL",
        label=f"{file_label} ({what}): import as",
        choice_list=[option[0] for option in options],
    )
    if choice is None:
        return None
    return next((topology, collection) for label, topology, collection in options if label == choice)


def pyvista2vtk(self):
    """
    Read various file formats handled by PyVista and add, to the appropriate collection, all the pointset, polyline, triangulated
    surface and tetrahedral meshes as VTK polydata entities.
    <self> is the calling ProjectWindow() instance.
    """
    self.print_terminal("Importing VTK, PLY, OBJ or STL file (formats read by PyVista)")
    self.print_terminal(
        "Compatible data - VTK: points, lines, surfaces, tetrahedral meshes, voxets; "
        "PLY / OBJ / STL: points, lines, surfaces"
    )
    from pzero.orientation_analysis import convert_imported_entity, start_property_import

    start_property_import(self)
    self.print_terminal(
        "Properties are discarded if they are not 1D, 2D, 3D, 4D, 6D or 9D (due to VTK limitations)"
    )

    #           VTK cell topology from documentation at https://vtk.org/doc/nightly/html/vtkCellType_8h.html
    #           VTK_EMPTY_CELL = 0, VTK_VERTEX = 1, VTK_POLY_VERTEX = 2, VTK_LINE = 3,
    #           VTK_POLY_LINE = 4, VTK_TRIANGLE = 5, VTK_TRIANGLE_STRIP = 6, VTK_POLYGON = 7,
    #           VTK_PIXEL = 8, VTK_QUAD = 9, VTK_TETRA = 10, VTK_VOXEL = 11,
    #           VTK_HEXAHEDRON = 12, VTK_WEDGE = 13, VTK_PYRAMID = 14, VTK_PENTAGONAL_PRISM = 15,
    #           VTK_HEXAGONAL_PRISM = 16, VTK_QUADRATIC_EDGE = 21, VTK_QUADRATIC_TRIANGLE = 22, VTK_QUADRATIC_QUAD = 23,
    #           VTK_QUADRATIC_POLYGON = 36, VTK_QUADRATIC_TETRA = 24, VTK_QUADRATIC_HEXAHEDRON = 25, VTK_QUADRATIC_WEDGE = 26,
    #           VTK_QUADRATIC_PYRAMID = 27, VTK_BIQUADRATIC_QUAD = 28, VTK_TRIQUADRATIC_HEXAHEDRON = 29, VTK_QUADRATIC_LINEAR_QUAD = 30,
    #           VTK_QUADRATIC_LINEAR_WEDGE = 31, VTK_BIQUADRATIC_QUADRATIC_WEDGE = 32, VTK_BIQUADRATIC_QUADRATIC_HEXAHEDRON = 33, VTK_BIQUADRATIC_TRIANGLE = 34,
    #           VTK_CUBIC_LINE = 35, VTK_CONVEX_POINT_SET = 41, VTK_POLYHEDRON = 42, VTK_PARAMETRIC_CURVE = 51,
    #           VTK_PARAMETRIC_SURFACE = 52, VTK_PARAMETRIC_TRI_SURFACE = 53, VTK_PARAMETRIC_QUAD_SURFACE = 54, VTK_PARAMETRIC_TETRA_REGION = 55,
    #           VTK_PARAMETRIC_HEX_REGION = 56, VTK_HIGHER_ORDER_EDGE = 60, VTK_HIGHER_ORDER_TRIANGLE = 61, VTK_HIGHER_ORDER_QUAD = 62,
    #           VTK_HIGHER_ORDER_POLYGON = 63, VTK_HIGHER_ORDER_TETRAHEDRON = 64, VTK_HIGHER_ORDER_WEDGE = 65, VTK_HIGHER_ORDER_PYRAMID = 66,
    #           VTK_HIGHER_ORDER_HEXAHEDRON = 67, VTK_LAGRANGE_CURVE = 68, VTK_LAGRANGE_TRIANGLE = 69, VTK_LAGRANGE_QUADRILATERAL = 70,
    #           VTK_LAGRANGE_TETRAHEDRON = 71, VTK_LAGRANGE_HEXAHEDRON = 72, VTK_LAGRANGE_WEDGE = 73, VTK_LAGRANGE_PYRAMID = 74,
    #           VTK_BEZIER_CURVE = 75, VTK_BEZIER_TRIANGLE = 76, VTK_BEZIER_QUADRILATERAL = 77, VTK_BEZIER_TETRAHEDRON = 78,
    #           VTK_BEZIER_HEXAHEDRON = 79, VTK_BEZIER_WEDGE = 80, VTK_BEZIER_PYRAMID = 81, VTK_NUMBER_OF_CELL_TYPES

    # Get topology (CellType) of first cell in object - THEN ASSUMES ALL CELLS ARE OF THE SAME TYPE
    # Select and open input file
    in_file_name = QFileDialog.getOpenFileName(
        self,
        "Import VTK (points, lines, surfaces, tetra meshes, voxets) or PLY/OBJ/STL (points, lines, surfaces)",
        "",
        "All supported formats (*.vtk *.vtp *.vtu *.vts *.vti *.ply *.obj *.stl);;"
        "VTK - points, lines, surfaces, tetra meshes, voxets (*.vtk *.vtp *.vtu *.vts *.vti);;"
        "PLY, OBJ, STL - points, lines, surfaces (*.ply *.obj *.stl);;"
        "All files (*.*)",
    )[0]
    if in_file_name:
        self.print_terminal(f"in_file_name: {in_file_name}")
        # Initialize
        cell_type = -1
        out_coll = self.geol_coll

        # Read file and detect topology
        try:
            curr_obj = _read_dataset(in_file_name)

            if not curr_obj.IsA("vtkImageData") and curr_obj.GetNumberOfCells() > 0:
                # Get topology (CellType) of first cell in object
                cell_type = curr_obj.GetCellType(0)
        except Exception as e:
            self.print_terminal(
                f"pyvista2vtk - entity topology not recognized ERROR: {e}"
            )
            return  # Exit the function if reading fails
        if curr_obj.GetNumberOfPoints() == 0:
            self.print_terminal(
                f"pyvista2vtk - {os.path.basename(in_file_name)} contains no points: "
                "the file is empty, damaged or in an unsupported variant. Nothing imported."
            )
            return

        # If curr_obj is a recognized topology, assign to PZero class
        if curr_obj.IsA("vtkImageData"):
            if sum(dim > 1 for dim in curr_obj.GetDimensions()) <= 2:
                topology = "XsVoxet"
                wrapped_obj = XsVoxet(parent=self)
            else:
                topology = "Voxet"
                wrapped_obj = Voxet()
            wrapped_obj.ShallowCopy(curr_obj)
            curr_obj = wrapped_obj
            out_coll = _choose_volume_output_collection(self, topology)
            if out_coll is None:
                self.print_terminal("pyvista2vtk - import cancelled by user.")
                return
        elif cell_type in (-1, 1, 2, 3, 4, 5, 6, 7, 8, 9) and curr_obj.GetNumberOfPoints() > 0:
            # Points (also files without cells, e.g. point-cloud PLY), lines or surfaces: the user
            # chooses the entity type and the collection.
            kind = "points" if cell_type in (-1, 1, 2) else ("lines" if cell_type in (3, 4) else "surface")
            destination = _choose_destination(
                self, kind, curr_obj.GetNumberOfPoints(), os.path.basename(in_file_name)
            )
            if destination is None:
                self.print_terminal("Import cancelled by user.")
                return
            topology, out_coll = destination
            if not curr_obj.IsA("vtkPolyData"):
                # e.g. an unstructured grid (.vtu) of triangles or lines -> polydata
                from vtkmodules.vtkFiltersGeometry import vtkGeometryFilter

                geometry = vtkGeometryFilter()
                geometry.SetInputData(curr_obj)
                geometry.Update()
                curr_obj = geometry.GetOutput()
            if kind == "surface" and cell_type != 5:
                # strips, polygons, quads -> triangles
                from vtkmodules.vtkFiltersCore import vtkTriangleFilter

                triangles = vtkTriangleFilter()
                triangles.SetInputData(curr_obj)
                triangles.Update()
                curr_obj = triangles.GetOutput()
            entity_class = {
                "VertexSet": VertexSet,
                "PolyLine": PolyLine,
                "TriSurf": TriSurf,
                "PCDom": PCDom,
                "TSDom": TSDom,
            }[topology]
            wrapped_obj = entity_class()
            wrapped_obj.ShallowCopy(curr_obj)
            if topology in ("PCDom", "VertexSet") and wrapped_obj.GetNumberOfVerts() == 0:
                # points without vertex cells
                if topology == "PCDom":
                    wrapped_obj.generate_cells()
                else:
                    wrapped_obj.auto_cells()
            curr_obj = wrapped_obj
        elif cell_type == 10:
            wrapped_obj = TetraSolid()
            wrapped_obj.ShallowCopy(curr_obj)
            curr_obj = wrapped_obj
            topology = "TetraSolid"
            out_coll = self.mesh3d_coll
            self.print_terminal(
                "pyvista2vtk - TetraSolid imported into Meshes. "
                "Interpretation view currently supports structured volumes only."
            )
        else:
            self.print_terminal("pyvista2vtk - unrecognized cell type.")
            return  # Exit if cell type is not recognized

        # Create the entity dictionary similar to dem2vtk.py
        curr_obj_attributes = deepcopy(out_coll.entity_dict)
        curr_obj_attributes["uid"] = str(uuid4())
        curr_obj_attributes["name"] = os.path.basename(in_file_name)
        curr_obj_attributes["topology"] = topology
        curr_obj_attributes["vtk_obj"] = curr_obj
        properties_names, properties_components, properties_types = (
            _collect_properties_metadata(curr_obj)
        )

        curr_obj_attributes["properties_names"] = properties_names
        curr_obj_attributes["properties_components"] = properties_components
        curr_obj_attributes["properties_types"] = properties_types

        # Property names to the PZero conventions (e.g. normals -> Normals), after confirmation.
        convert_imported_entity(self, curr_obj_attributes, os.path.basename(in_file_name))

        # Add the entity to the appropriate collection
        out_coll.add_entity_from_dict(entity_dict=curr_obj_attributes)

        # Clean up
        del curr_obj
        del curr_obj_attributes
