"""three_d_surfaces.py
PZero© Andrea Bistacchi"""

from copy import deepcopy

from uuid import uuid4

from PySide6.QtWidgets import QDockWidget

from pyvista import PolyData as pv_PolyData

from numpy import abs as np_abs
from numpy import array as np_array
from numpy import around as np_around
from numpy import cbrt as np_cbrt
from numpy import cos as np_cos
from numpy import flip as np_flip
from numpy import float32 as np_float32
from numpy import float64 as np_float64
from numpy import ndarray as np_ndarray
from numpy import pi as np_pi
from numpy import sin as np_sin
from numpy import sqrt as np_sqrt
from numpy import zeros as np_zeros

from pandas import DataFrame as pd_DataFrame
from pandas import concat as pd_concat

from scipy.interpolate import griddata as sp_griddata

from vtk import (
    vtkAppendPolyData,
    vtkDelaunay2D,
    vtkSurfaceReconstructionFilter,
    vtkPoints,
    vtkPolyData,
    vtkContourFilter,
    vtkSmoothPolyDataFilter,
    vtkLinearExtrusionFilter,
    vtkTransform,
    vtkTransformPolyDataFilter,
    vtkDecimatePro,
    vtkQuadricDecimation,
    vtkLinearSubdivisionFilter,
    vtkButterflySubdivisionFilter,
    vtkLoopSubdivisionFilter,
    vtkStripper,
    vtkCleanPolyData,
    vtkTriangleFilter,
    vtkImageData,
    vtkCutter,
    vtkPointInterpolator2D,
    vtkVoronoiKernel,
    vtkThresholdPoints,
    vtkDataObject,
    vtkPolyDataConnectivityFilter,
    vtkClipPolyData,
    vtkIdList,
)
from vtkmodules.util import numpy_support
from vtkmodules.vtkCommonDataModel import vtkBoundingBox

from LoopStructural import GeologicalModel

from pzero.helpers.helper_dialogs import (
    multiple_input_dialog,
    input_one_value_dialog,
    input_text_dialog,
    input_combo_dialog,
    input_checkbox_dialog,
    options_dialog,
    tic,
    toc,
    progress_dialog,
    general_input_dialog,
)
from .entities_factory import (
    TriSurf,
    XsPolyLine,
    PolyLine,
    VertexSet,
    Voxet,
    XsVoxet,
    XsVertexSet,
    Attitude,
)
from .helpers.helper_functions import freeze_gui_onoff, freeze_gui_on, freeze_gui_off


def _build_extrusion_output_dict(self, input_uid, title, default_suffix):
    """Create the output entity dictionary shared by extrusion tools."""
    surf_dict = deepcopy(self.geol_coll.entity_dict)
    input_dict = {
        "name": [
            "TriSurf name: ",
            self.geol_coll.get_uid_name(input_uid) + default_suffix,
        ],
        "role": [
            "Role: ",
            self.geol_coll.valid_roles,
        ],
        "feature": [
            "Feature: ",
            self.geol_coll.get_uid_feature(input_uid),
        ],
        "scenario": ["Scenario: ", self.geol_coll.get_uid_scenario(input_uid)],
    }
    surf_dict_updt = multiple_input_dialog(title=title, input_dict=input_dict)
    if surf_dict_updt is None:
        return None
    for key in surf_dict_updt:
        surf_dict[key] = surf_dict_updt[key]
    surf_dict["topology"] = "TriSurf"
    surf_dict["vtk_obj"] = TriSurf()
    return surf_dict


def _ask_linear_extrusion_parameters(self, title):
    """Ask for extrusion direction and vertical limits."""
    trend = input_one_value_dialog(title=title, label="Trend Value", default_value=90.0)
    if trend is None:
        trend = 90.0
    plunge = input_one_value_dialog(
        title=title, label="Plunge Value", default_value=30.0
    )
    if plunge is None:
        plunge = 30.0
    extrusion_par = {"bottom": ["Lower limit:", -1000], "top": ["Higher limit", 1000]}
    vertical_extrusion = multiple_input_dialog(
        title="Vertical Extrusion", input_dict=extrusion_par
    )
    if vertical_extrusion is None:
        self.print_terminal(
            "Wrong extrusion parameters, please check the top and bottom values"
        )
        return None
    if vertical_extrusion["top"] <= vertical_extrusion["bottom"]:
        self.print_terminal(" -- Higher limit must be greater than lower limit -- ")
        return None
    return trend, plunge, vertical_extrusion


def _get_linear_extrusion_vector(trend, plunge):
    """Return extrusion direction cosines from trend/plunge."""
    x_vector = -(np_cos((trend - 90) * np_pi / 180) * np_cos(plunge * np_pi / 180))
    y_vector = np_sin((trend - 90) * np_pi / 180) * np_cos(plunge * np_pi / 180)
    z_vector = np_sin(plunge * np_pi / 180)
    return x_vector, y_vector, z_vector


def _build_sampled_extrusion_surface(
    source_line, extrusion_vector, bottom_limit, top_limit, sample_lines
):
    """Create a triangulated extrusion with intermediate profiles."""
    ordered_line = source_line.deep_copy()
    ordered_line.sort_nodes()
    if ordered_line.points_number < 2:
        return None

    source_points = np_array(ordered_line.points)
    points_per_row = source_points.shape[0]
    row_count = int(sample_lines) + 2
    if row_count < 2:
        row_count = 2

    extrusion_vector = np_array(extrusion_vector)
    scale_step = (top_limit - bottom_limit) / (row_count - 1)

    output_surface = TriSurf()
    for row_id in range(row_count):
        row_offset = bottom_limit + row_id * scale_step
        translated_row = source_points + row_offset * extrusion_vector
        for point in translated_row:
            output_surface.append_point(point)

    for row_id in range(row_count - 1):
        row_start = row_id * points_per_row
        next_row_start = (row_id + 1) * points_per_row
        for point_id in range(points_per_row - 1):
            point_00 = row_start + point_id
            point_01 = row_start + point_id + 1
            point_10 = next_row_start + point_id
            point_11 = next_row_start + point_id + 1
            output_surface.append_cell(
                cell_array=np_array([point_00, point_10, point_01])
            )
            output_surface.append_cell(
                cell_array=np_array([point_01, point_10, point_11])
            )

    output_surface.BuildLinks()
    output_surface.Modified()
    return output_surface


def get_boundary_obb_transform(boundary_coll, boundary_uid):
    """Read the current boundary frame without relying on cached point properties."""
    return boundary_coll.get_uid_obb_transform(boundary_uid)


def transform_points_to_aligned(points_df, obb_info):
    """
    Transform points from OBB-oriented space to axis-aligned space.

    The OBB algorithm stores the angle such that:
    - The rotation matrix R = [[cos(angle), sin(angle)], [-sin(angle), cos(angle)]]
      transforms points from world space to aligned (local) space.
    - This is the same as rotating by -angle using standard convention.

    Args:
        points_df: DataFrame with X, Y, Z columns (and optionally nx, ny, nz for normals)
        obb_info: dict from get_boundary_obb_transform

    Returns:
        DataFrame with transformed coordinates
    """
    from numpy import cos as np_cos
    from numpy import sin as np_sin
    from numpy import array as np_array

    if not obb_info["has_obb"]:
        return points_df

    angle = obb_info["angle"]
    center = obb_info["center"]

    # The OBB uses rotation matrix: [[cos(angle), sin(angle)], [-sin(angle), cos(angle)]]
    # This rotates from world to local (aligned) space
    c, s = np_cos(angle), np_sin(angle)
    R_to_local = np_array([[c, s], [-s, c]])

    # Transform XY coordinates: first center, then rotate to local
    xy = points_df[["X", "Y"]].values
    xy_centered = xy - center
    xy_rotated = (R_to_local @ xy_centered.T).T

    # Update dataframe
    transformed_df = points_df.copy()
    transformed_df["X"] = xy_rotated[:, 0]
    transformed_df["Y"] = xy_rotated[:, 1]
    # Z remains unchanged

    # Transform normals if present (only rotation, no translation)
    if "nx" in points_df.columns and "ny" in points_df.columns:
        nxy = points_df[["nx", "ny"]].values
        nxy_rotated = (R_to_local @ nxy.T).T
        transformed_df["nx"] = nxy_rotated[:, 0]
        transformed_df["ny"] = nxy_rotated[:, 1]
        # nz remains unchanged

    return transformed_df


def transform_vtk_to_obb(vtk_obj, obb_info, voxet_world_origin=None):
    """
    Transform a VTK object from axis-aligned (local) space back to OBB-oriented (world) space.

    The vtkContourFilter outputs surfaces using: origin + index * spacing
    but does NOT apply the direction matrix rotation. So the surface is at the
    correct translated position but not rotated.

    We need to rotate around the voxet's world origin point.

    Args:
        vtk_obj: VTK PolyData object (TriSurf, etc.)
        obb_info: dict from get_boundary_obb_transform
        voxet_world_origin: The origin of the voxet in world space (for rotation pivot)

    Returns:
        Transformed VTK object (modified in place)
    """
    from numpy import cos as np_cos
    from numpy import sin as np_sin
    from numpy import array as np_array
    from numpy import mean as np_mean

    if not obb_info["has_obb"]:
        return vtk_obj

    angle = obb_info["angle"]
    center = obb_info["center"]

    # Rotation matrix from local to world
    c, s = np_cos(angle), np_sin(angle)
    R_to_world = np_array([[c, -s], [s, c]])

    # Get points from VTK object
    points = vtk_obj.points
    if points is None or len(points) == 0:
        return vtk_obj

    xy = points[:, :2]

    # If voxet_world_origin is provided, use it as rotation pivot
    # Otherwise use the center from obb_info
    if voxet_world_origin is not None:
        pivot = np_array([voxet_world_origin[0], voxet_world_origin[1]])
    else:
        pivot = center

    # Rotate around the pivot point:
    # 1. Translate to pivot
    # 2. Rotate
    # 3. Translate back
    xy_centered = xy - pivot
    xy_rotated = (R_to_world @ xy_centered.T).T
    xy_final = xy_rotated + pivot

    # Update points in VTK object
    points[:, 0] = xy_final[:, 0]
    points[:, 1] = xy_final[:, 1]
    # Z remains unchanged

    vtk_obj.points = points

    return vtk_obj


def transform_voxet_to_obb(
    voxet, obb_info, original_origin, original_spacing, original_dimensions
):
    """
    Transform a Voxet from axis-aligned space back to OBB-oriented space.
    This is more complex as voxets are structured grids.

    For voxets, we need to transform the origin and keep track of orientation.
    Note: VTK ImageData doesn't support arbitrary orientation, so for now
    we store the transformation and apply it when extracting surfaces.

    Args:
        voxet: Voxet object
        obb_info: dict from get_boundary_obb_transform
        original_origin: original origin before OBB alignment
        original_spacing: spacing values
        original_dimensions: dimension values

    Returns:
        Transformed Voxet with OBB metadata
    """
    from numpy import cos as np_cos
    from numpy import sin as np_sin
    from numpy import array as np_array
    from numpy import full as np_full
    from numpy import tile as np_tile

    if not obb_info["has_obb"]:
        return voxet

    angle = obb_info["angle"]
    center = obb_info["center"]

    # Store OBB transformation info as field data on the voxet
    n_points = voxet.points_number

    # Add obb_angle as point data
    voxet.set_point_data(
        data_key="obb_angle",
        attribute_matrix=np_full(n_points, angle, dtype=np_float32),
    )

    # Add obb_center as point data
    voxet.set_point_data(
        data_key="obb_center",
        attribute_matrix=np_tile(center, (n_points, 1)).astype(np_float32),
    )

    return voxet


def get_aligned_bounds_from_obb(boundary_coll, boundary_uid, obb_info):
    """
    Get axis-aligned bounding box after transforming OBB boundary to local space.

    Uses the same rotation convention as transform_points_to_aligned:
    R_to_local = [[cos(angle), sin(angle)], [-sin(angle), cos(angle)]]

    Returns:
        tuple: (origin_x, origin_y, origin_z, max_x, max_y, max_z)
    """
    from numpy import min as np_min
    from numpy import max as np_max
    from numpy import cos as np_cos
    from numpy import sin as np_sin
    from numpy import array as np_array

    vtk_obj = boundary_coll.get_uid_vtk_obj(boundary_uid)
    points = vtk_obj.points

    if not obb_info["has_obb"]:
        # Return standard axis-aligned bounds
        bounds = vtk_obj.GetBounds()
        return bounds[0], bounds[2], bounds[4], bounds[1], bounds[3], bounds[5]

    angle = obb_info["angle"]
    center = obb_info["center"]

    # Use the same rotation matrix as in OBB computation: R_to_local
    c, s = np_cos(angle), np_sin(angle)
    R_to_local = np_array([[c, s], [-s, c]])

    # Transform XY coordinates to local (aligned) space
    xy = points[:, :2]
    xy_centered = xy - center
    xy_rotated = (R_to_local @ xy_centered.T).T

    # Get bounds in aligned space
    origin_x = np_min(xy_rotated[:, 0])
    origin_y = np_min(xy_rotated[:, 1])
    origin_z = np_min(points[:, 2])
    max_x = np_max(xy_rotated[:, 0])
    max_y = np_max(xy_rotated[:, 1])
    max_z = np_max(points[:, 2])

    return origin_x, origin_y, origin_z, max_x, max_y, max_z

    return origin_x, origin_y, origin_z, max_x, max_y, max_z

    return origin_x, origin_y, origin_z, max_x, max_y, max_z


def _normalize_vectors(vectors):
    """Return normalized vectors and a validity mask for non-zero rows."""
    from numpy import array as np_array
    from numpy import linalg as np_linalg
    from numpy import zeros_like as np_zeros_like

    vectors = np_array(vectors, dtype=float)
    if vectors.ndim == 1:
        vectors = vectors.reshape(1, -1)

    norms = np_linalg.norm(vectors, axis=1)
    normalized = np_zeros_like(vectors, dtype=float)
    valid = norms > 0
    if valid.any():
        normalized[valid] = vectors[valid] / norms[valid][:, None]
    return normalized, valid


def _get_normals_for_reconstruction(vtk_obj):
    """Return normalized point normals when available or computable."""
    if "Normals" not in vtk_obj.point_data_keys:
        if isinstance(vtk_obj, (TriSurf, XsPolyLine)):
            vtk_obj.vtk_set_normals()
        else:
            return None

    if "Normals" not in vtk_obj.point_data_keys:
        return None

    normals = vtk_obj.get_point_data("Normals")
    normals, valid = _normalize_vectors(normals)
    if not valid.any():
        return None
    return normals


def _estimate_reconstruction_spacing(vtk_objects):
    """Estimate a stable spacing from segment lengths or nearest-neighbour distances."""
    from numpy import array as np_array
    from numpy import max as np_max
    from numpy import median as np_median
    from numpy import min as np_min
    from numpy import linalg as np_linalg
    from scipy.spatial import cKDTree

    spacing_candidates = []
    all_points = []

    for vtk_obj in vtk_objects:
        points = (
            np_array(vtk_obj.points, dtype=float)
            if vtk_obj.points is not None
            else None
        )
        if points is None or len(points) == 0:
            continue

        all_points.append(points)

        if isinstance(vtk_obj, (PolyLine, XsPolyLine)) and len(points) > 1:
            cells = _get_polyline_segments(vtk_obj)
            if len(cells) == 0:
                continue
            segment_lengths = np_linalg.norm(
                points[cells[:, 1]] - points[cells[:, 0]], axis=1
            )
            spacing_candidates.extend(segment_lengths[segment_lengths > 0])
        elif len(points) > 1:
            tree = cKDTree(points)
            distances, _ = tree.query(points, k=2)
            nearest = distances[:, 1]
            spacing_candidates.extend(nearest[nearest > 0])

    if spacing_candidates:
        return float(np_median(np_array(spacing_candidates, dtype=float)))

    if all_points:
        stacked_points = all_points[0]
        if len(all_points) > 1:
            from numpy import vstack as np_vstack

            stacked_points = np_vstack(all_points)
        diagonal = np_linalg.norm(
            np_max(stacked_points, axis=0) - np_min(stacked_points, axis=0)
        )
        if diagonal > 0:
            return float(diagonal / 50.0)

    return 1.0


def _get_polyline_segments(vtk_obj):
    """Return a 2-column array of point-id pairs from vtkLine or vtkPolyLine cells."""
    from numpy import array as np_array
    from vtk import vtkIdList

    segment_pairs = []
    if vtk_obj.cells_number > 0:
        for cell_id in range(vtk_obj.cells_number):
            point_ids = vtkIdList()
            vtk_obj.GetCellPoints(cell_id, point_ids)
            n_ids = point_ids.GetNumberOfIds()
            if n_ids < 2:
                continue
            for idx in range(n_ids - 1):
                segment_pairs.append([point_ids.GetId(idx), point_ids.GetId(idx + 1)])

    if segment_pairs:
        return np_array(segment_pairs, dtype=int)

    if vtk_obj.points_number > 1:
        return np_array(
            [[idx, idx + 1] for idx in range(vtk_obj.points_number - 1)], dtype=int
        )

    return np_array([]).reshape(0, 2)


def _sample_polyline_for_reconstruction(vtk_obj, sample_spacing, ribbon_half_width=0.0):
    """Sample points along a polyline and optionally create a narrow tangent ribbon."""
    from numpy import array as np_array
    from numpy import ceil as np_ceil
    from numpy import cross as np_cross
    from numpy import linalg as np_linalg
    from numpy import vstack as np_vstack

    points = (
        np_array(vtk_obj.points, dtype=float) if vtk_obj.points is not None else None
    )
    if points is None or len(points) == 0:
        return np_array([]).reshape(0, 3), np_array([]).reshape(0, 3)

    cells = _get_polyline_segments(vtk_obj)
    if len(cells) == 0:
        return points.copy(), points.copy()

    normals = _get_normals_for_reconstruction(vtk_obj)
    core_points = []
    support_points = []

    for cell in cells:
        point_0 = points[int(cell[0])]
        point_1 = points[int(cell[1])]
        tangent = point_1 - point_0
        tangent_norm = np_linalg.norm(tangent)
        if tangent_norm == 0:
            continue

        tangent_unit = tangent / tangent_norm
        n_steps = max(1, int(np_ceil(tangent_norm / sample_spacing)))

        for step in range(n_steps + 1):
            if core_points and step == 0:
                continue

            weight = step / n_steps
            sampled_point = (1.0 - weight) * point_0 + weight * point_1
            core_points.append(sampled_point)
            support_points.append(sampled_point)

            if normals is None or ribbon_half_width <= 0:
                continue

            point_normal = (1.0 - weight) * normals[int(cell[0])] + weight * normals[
                int(cell[1])
            ]
            point_normal, valid = _normalize_vectors(point_normal)
            if not valid[0]:
                continue

            ribbon_direction = np_cross(point_normal[0], tangent_unit)
            ribbon_norm = np_linalg.norm(ribbon_direction)
            if ribbon_norm == 0:
                continue

            ribbon_direction = ribbon_direction / ribbon_norm
            support_points.append(sampled_point + ribbon_half_width * ribbon_direction)
            support_points.append(sampled_point - ribbon_half_width * ribbon_direction)

    if not core_points:
        return np_array([]).reshape(0, 3), np_array([]).reshape(0, 3)

    return np_vstack(core_points), np_vstack(support_points)


def _sample_object_for_reconstruction(vtk_obj, sample_spacing, ribbon_half_width):
    """Return constraint points and support points for surface reconstruction."""
    from numpy import array as np_array

    if isinstance(vtk_obj, (PolyLine, XsPolyLine)):
        return _sample_polyline_for_reconstruction(
            vtk_obj, sample_spacing=sample_spacing, ribbon_half_width=ribbon_half_width
        )

    points = (
        np_array(vtk_obj.points, dtype=float) if vtk_obj.points is not None else None
    )
    if points is None or len(points) == 0:
        return np_array([]).reshape(0, 3), np_array([]).reshape(0, 3)
    return points.copy(), points.copy()


def _trim_reconstructed_surface(
    surface, constraint_points, trim_distance, keep_largest_patch=True
):
    """Remove parts of the reconstructed mesh that are unsupported by the input data."""
    from scipy.spatial import cKDTree

    trimmed_surface = pv_PolyData(surface)
    if trimmed_surface.n_points == 0 or len(constraint_points) == 0:
        return trimmed_surface

    distances, _ = cKDTree(constraint_points).query(trimmed_surface.points, k=1)
    valid_points = distances <= trim_distance
    if valid_points.sum() < 3:
        return trimmed_surface

    trimmed_surface = trimmed_surface.extract_points(
        valid_points, adjacent_cells=False, include_cells=True
    )
    if trimmed_surface.n_cells == 0:
        return pv_PolyData(surface)

    trimmed_surface = trimmed_surface.extract_surface().triangulate().clean()
    if keep_largest_patch and trimmed_surface.n_cells > 0:
        trimmed_surface = trimmed_surface.connectivity(extraction_mode="largest")
        trimmed_surface = trimmed_surface.extract_surface().triangulate().clean()

    return trimmed_surface


def _orient_polyline_rows_consistently(row_points):
    """Flip rows when needed so adjacent rows share a consistent left-to-right order."""
    from numpy import array as np_array
    from numpy import linalg as np_linalg

    oriented_rows = []
    previous_row = None
    for row in row_points:
        current_row = np_array(row, dtype=float)
        if previous_row is not None:
            forward_cost = np_linalg.norm(
                current_row[0] - previous_row[0]
            ) + np_linalg.norm(current_row[-1] - previous_row[-1])
            reverse_cost = np_linalg.norm(
                current_row[-1] - previous_row[0]
            ) + np_linalg.norm(current_row[0] - previous_row[-1])
            if reverse_cost + 1.0e-9 < forward_cost:
                current_row = current_row[::-1].copy()
        oriented_rows.append(current_row)
        previous_row = current_row
    return oriented_rows


def _extract_regularized_slice_stack(vtk_obj):
    """Extract a structured row/column stack from a regularized multipart interpretation."""
    import numpy as np

    if vtk_obj is None or vtk_obj.GetNumberOfCells() < 2:
        return None, None

    cell_data = vtk_obj.GetCellData()
    if cell_data is None or not cell_data.HasArray("slice_index"):
        return None, None

    slice_array = cell_data.GetArray("slice_index")
    ordered_cell_ids = sorted(
        range(vtk_obj.GetNumberOfCells()),
        key=lambda cell_idx: (int(slice_array.GetValue(cell_idx)), cell_idx),
    )

    rows_by_slice = {}
    for cell_id in ordered_cell_ids:
        cell = vtk_obj.GetCell(cell_id)
        if cell is None:
            continue
        n_points = cell.GetNumberOfPoints()
        if n_points < 2:
            continue
        points = np.asarray(
            [
                vtk_obj.GetPoint(cell.GetPointId(point_idx))
                for point_idx in range(n_points)
            ],
            dtype=float,
        )
        slice_idx = int(slice_array.GetValue(cell_id))
        rows_by_slice.setdefault(slice_idx, []).append(points)

    def merge_parts(parts):
        valid_parts = [
            np.asarray(part, dtype=float)
            for part in parts
            if np.asarray(part).ndim == 2 and np.asarray(part).shape[0] >= 2
        ]
        if not valid_parts:
            return None
        merged = valid_parts.pop(0)
        while valid_parts:
            end_point = merged[-1]
            best_idx = 0
            best_reverse = False
            best_distance = None
            for idx, candidate in enumerate(valid_parts):
                forward_distance = np.linalg.norm(candidate[0] - end_point)
                reverse_distance = np.linalg.norm(candidate[-1] - end_point)
                if best_distance is None or forward_distance < best_distance:
                    best_idx = idx
                    best_reverse = False
                    best_distance = forward_distance
                if reverse_distance < best_distance:
                    best_idx = idx
                    best_reverse = True
                    best_distance = reverse_distance
            next_part = valid_parts.pop(best_idx)
            if best_reverse:
                next_part = next_part[::-1].copy()
            if np.linalg.norm(next_part[0] - merged[-1]) <= 1.0e-9:
                merged = np.vstack((merged, next_part[1:]))
            else:
                merged = np.vstack((merged, next_part))
        return merged

    slice_indices = []
    row_points = []
    point_counts = []
    for slice_idx in sorted(rows_by_slice):
        merged_points = merge_parts(rows_by_slice[slice_idx])
        if merged_points is None or merged_points.shape[0] < 2:
            continue
        slice_indices.append(int(slice_idx))
        row_points.append(merged_points)
        point_counts.append(int(merged_points.shape[0]))

    if len(row_points) < 2:
        return None, None

    row_points = _orient_polyline_rows_consistently(row_points)
    if len(set(point_counts)) != 1:
        target_col_count = int(round(float(np.median(point_counts))))
        target_col_count = max(2, target_col_count)
        resampled_rows = []
        for row in row_points:
            resampled_row = _resample_structured_curve(row, target_col_count)
            if resampled_row is None:
                return None, None
            resampled_rows.append(resampled_row)
        row_points = resampled_rows
        point_counts = [target_col_count] * len(row_points)

    return np.asarray(row_points, dtype=float), {
        "kind": "regularized_slices",
        "slice_indices": slice_indices,
        "row_count": len(row_points),
        "col_count": int(point_counts[0]),
    }


def _extract_gridded_polyline_stack(vtk_obj):
    """Extract row polylines from the gridded companion entity built in the interpretation view."""
    from numpy import array as np_array

    if vtk_obj is None or vtk_obj.GetNumberOfCells() < 4:
        return None, None

    cell_lengths = []
    for cell_id in range(vtk_obj.GetNumberOfCells()):
        cell = vtk_obj.GetCell(cell_id)
        cell_lengths.append(cell.GetNumberOfPoints() if cell is not None else 0)

    n_cells = int(vtk_obj.GetNumberOfCells())
    n_points = int(vtk_obj.GetNumberOfPoints())
    row_count = None
    col_count = None
    for candidate_row_count in range(2, n_cells - 1):
        candidate_col_count = n_cells - candidate_row_count
        if candidate_col_count < 2:
            continue
        if n_points != candidate_row_count * candidate_col_count:
            continue
        if any(
            int(cell_length) != candidate_col_count
            for cell_length in cell_lengths[:candidate_row_count]
        ):
            continue
        if any(
            int(cell_length) != candidate_row_count
            for cell_length in cell_lengths[candidate_row_count:]
        ):
            continue
        row_count = candidate_row_count
        col_count = candidate_col_count
        break

    if row_count is None or col_count is None:
        return None, None

    row_points = []
    for cell_id in range(row_count):
        cell = vtk_obj.GetCell(cell_id)
        if cell is None or cell.GetNumberOfPoints() != col_count:
            return None, None
        points = np_array(
            [
                vtk_obj.GetPoint(cell.GetPointId(point_idx))
                for point_idx in range(col_count)
            ],
            dtype=float,
        )
        row_points.append(points)

    row_points = _orient_polyline_rows_consistently(row_points)
    return np_array(row_points, dtype=float), {
        "kind": "gridded_polyline",
        "row_count": row_count,
        "col_count": col_count,
    }


def _extract_structured_point_stack(vtk_obj):
    """Detect and extract a regularized tensor-like point stack from interpretation linework."""
    stack, info = _extract_regularized_slice_stack(vtk_obj)
    if stack is not None:
        return stack, info
    return _extract_gridded_polyline_stack(vtk_obj)


def _polyline_point_groups(vtk_obj, group_array_name):
    """Split a polyline object into sticks: connected polyline pieces, additionally separated by a
    point-data label (e.g. stick_id) when present. A label reused for two disconnected pieces gives
    two sticks. Returns {key: point-id array}."""
    import numpy as np
    from vtkmodules.util.numpy_support import vtk_to_numpy

    n_points = vtk_obj.GetNumberOfPoints()
    pdata = vtk_obj.GetPointData()
    labels = None
    if pdata is not None and group_array_name and pdata.HasArray(group_array_name):
        labels = vtk_to_numpy(pdata.GetArray(group_array_name)).ravel()

    parent = np.arange(n_points)

    def find(a):
        while parent[a] != a:
            parent[a] = parent[parent[a]]
            a = parent[a]
        return a

    used = np.zeros(n_points, dtype=bool)
    for cell_id in range(vtk_obj.GetNumberOfCells()):
        cell = vtk_obj.GetCell(cell_id)
        ids = [cell.GetPointId(k) for k in range(cell.GetNumberOfPoints())]
        for a in ids:
            used[a] = True
        for a, b in zip(ids[:-1], ids[1:]):
            if labels is not None and labels[a] != labels[b]:
                continue
            ra, rb = find(a), find(b)
            if ra != rb:
                parent[rb] = ra
    groups = {}
    for pid in np.nonzero(used)[0]:
        groups.setdefault(int(find(pid)), []).append(pid)
    return {k: np.asarray(v) for k, v in groups.items()}


def _split_stick_points(points, factor=5.0):
    """Split the points of one stick label into spatially separate pieces (single linkage with a
    threshold of `factor` x the median nearest-neighbour distance). Some exports interleave two sticks
    km apart under one id; a normal stick stays in one piece."""
    import numpy as np
    from scipy.cluster.hierarchy import fcluster, linkage
    from scipy.spatial import cKDTree

    pts = np.asarray(points, dtype=float)
    if len(pts) < 4:
        return [pts]
    d, _ = cKDTree(pts).query(pts, k=2)
    nn = d[:, 1]
    med = float(np.median(nn[nn > 0])) if np.any(nn > 0) else 0.0
    if med <= 0:
        return [pts]
    labels = fcluster(linkage(pts, method="single"), t=factor * med, criterion="distance")
    return [pts[labels == lab] for lab in np.unique(labels)]


def _order_fault_stick(points):
    """Order the vertices of one (near-linear) fault stick along its main axis, shallowest end first."""
    import numpy as np

    pts = np.asarray(points, dtype=float)
    centre = pts.mean(axis=0)
    _, _, vt = np.linalg.svd(pts - centre, full_matrices=False)
    axis = vt[0]
    pts = pts[np.argsort((pts - centre) @ axis)]
    # drop duplicated vertices
    keep = np.ones(len(pts), dtype=bool)
    keep[1:] = np.linalg.norm(np.diff(pts, axis=0), axis=1) > 1.0e-6
    pts = pts[keep]
    if pts[0, 2] < pts[-1, 2]:
        pts = pts[::-1].copy()
    return pts


def _densify_polyline_keep_vertices(points, max_spacing):
    """Insert points on segments longer than max_spacing; original vertices are kept exactly."""
    import numpy as np

    pts = np.asarray(points, dtype=float)
    if max_spacing is None or max_spacing <= 0 or len(pts) < 2:
        return pts
    out = [pts[0]]
    for a, b in zip(pts[:-1], pts[1:]):
        n_sub = int(np.ceil(np.linalg.norm(b - a) / max_spacing))
        for k in range(1, n_sub):
            out.append(a + (b - a) * (k / n_sub))
        out.append(b)
    return np.asarray(out, dtype=float)


def _order_sticks_along_strike(sticks):
    """Return (sorted sticks, along-strike coordinate of each). Uses the main horizontal direction of
    the stick centroids (the fault trace); a single best-fitting plane is unreliable for long curved
    faults. Falls back to the 3D centroid axis for near-horizontal sticks."""
    import numpy as np

    centroids = np.array([s.mean(axis=0) for s in sticks])
    c_xy = centroids[:, :2] - centroids[:, :2].mean(axis=0)
    if np.ptp(c_xy, axis=0).max() > 1.0e-6:
        _, _, vt = np.linalg.svd(c_xy, full_matrices=False)
        key = c_xy @ vt[0]
    else:
        c3 = centroids - centroids.mean(axis=0)
        _, _, vt = np.linalg.svd(c3, full_matrices=False)
        key = c3 @ vt[0]
    order = np.argsort(key, kind="stable")
    return [sticks[i] for i in order], key[order]


def _split_sticks_into_segments(sticks, gap_factor=10.0, min_sticks=2):
    """Order sticks along strike and split them where the along-strike gap between consecutive sticks
    exceeds gap_factor x the median gap (separate fault segments sharing one name)."""
    import numpy as np

    sticks = [np.asarray(s, dtype=float) for s in sticks if len(s) >= 2]
    if len(sticks) < 2:
        return [sticks] if sticks else []
    sticks, key = _order_sticks_along_strike(sticks)
    gaps = np.diff(key)
    pos = gaps[gaps > 1.0e-6]
    if pos.size == 0:
        return [sticks]
    med = float(np.median(pos))
    segments, current = [], [sticks[0]]
    for s, g in zip(sticks[1:], gaps):
        if g > gap_factor * med:
            segments.append(current)
            current = []
        current.append(s)
    segments.append(current)
    return [seg for seg in segments if len(seg) >= min_sticks]


def _zip_sticks(a_ids, b_ids, z):
    """Triangulate the ribbon between two sticks (vertex ids ordered shallow -> deep), merging the two
    vertex sequences by depth so that each triangle joins points at similar elevation."""
    tris = []
    i = j = 0
    na, nb = len(a_ids), len(b_ids)
    while i < na - 1 or j < nb - 1:
        if i == na - 1:
            advance_a = False
        elif j == nb - 1:
            advance_a = True
        else:
            advance_a = z[a_ids[i + 1]] >= z[b_ids[j + 1]]
        if advance_a:
            tris.append((a_ids[i], b_ids[j], a_ids[i + 1]))
            i += 1
        else:
            tris.append((a_ids[i], b_ids[j], b_ids[j + 1]))
            j += 1
    return tris


def _fault_sticks_to_surface(sticks, spacing=0.0, min_separation=1.0):
    """
    Build a fault TriSurf directly from unordered fault sticks.

    - sticks are ordered along strike (fault trace);
    - sticks closer than min_separation x median stick spacing to the previous kept stick are skipped
      (near-duplicate or crossing picks create folds);
    - each stick keeps all its vertices and is densified to `spacing` (0 = median stick spacing,
      giving near-equilateral triangles);
    - consecutive sticks are stitched by depth (zipper), so sticks of different vertical extent join
      cleanly. No 2D projection is involved: steep, vertical and overhanging faults are fine.
    Returns (TriSurf or None, info dict).
    """
    import numpy as np

    sticks = [np.asarray(s, dtype=float) for s in sticks if len(s) >= 2]
    sticks = [s for s in sticks if np.linalg.norm(s[-1] - s[0]) > 1.0e-6]
    if len(sticks) < 2:
        return None, None
    sticks, key = _order_sticks_along_strike(sticks)
    gaps = np.diff(key)
    med_gap = float(np.median(gaps[gaps > 1.0e-6])) if np.any(gaps > 1.0e-6) else 0.0

    kept, kept_key, skipped = [sticks[0]], [key[0]], 0
    for s, k in zip(sticks[1:], key[1:]):
        if med_gap > 0 and (k - kept_key[-1]) < min_separation * med_gap:
            # keep the longer of the two near-coincident sticks
            if np.linalg.norm(s[-1] - s[0]) > np.linalg.norm(kept[-1][-1] - kept[-1][0]):
                kept[-1], kept_key[-1] = s, k
            skipped += 1
            continue
        kept.append(s)
        kept_key.append(k)
    if len(kept) < 2:
        return None, None

    if spacing is None or spacing <= 0:
        spacing = med_gap
    rows = [_densify_polyline_keep_vertices(s, spacing) for s in kept]

    points = np.vstack(rows)
    ids, start = [], 0
    for r in rows:
        ids.append(np.arange(start, start + len(r)))
        start += len(r)
    tris = []
    for a, b in zip(ids[:-1], ids[1:]):
        tris.extend(_zip_sticks(a, b, points[:, 2]))
    tris = np.asarray(tris, dtype=np.int64)
    # drop degenerate triangles
    p0, p1, p2 = points[tris[:, 0]], points[tris[:, 1]], points[tris[:, 2]]
    area2 = np.linalg.norm(np.cross(p1 - p0, p2 - p0), axis=1)
    tris = tris[area2 > 1.0e-9]
    if len(tris) == 0:
        return None, None

    surface = TriSurf()
    surface.points = points
    for t in tris:
        surface.append_cell(t)
    surface.Modified()
    surface.vtk_set_normals()
    lengths = [float(np.linalg.norm(np.diff(s, axis=0), axis=1).sum()) for s in kept]
    return surface, {
        "kind": "fault_sticks",
        "stick_count": len(sticks),
        "kept_sticks": len(kept),
        "skipped_sticks": skipped,
        "median_stick_spacing": med_gap,
        "median_stick_length": float(np.median(lengths)),
        "vertex_spacing": float(spacing),
        "n_points": int(points.shape[0]),
        "n_triangles": int(len(tris)),
    }


def _smooth_open_curve(xy, sigma):
    """Gaussian-smooth an ordered 2D point sequence (end points kept in place by 'nearest' padding)."""
    from scipy.ndimage import gaussian_filter1d

    if sigma <= 0 or len(xy) < 3:
        return xy
    return gaussian_filter1d(xy, sigma=sigma, axis=0, mode="nearest")


def _resample_open_curve(xy, step):
    """Resample an ordered 2D polyline at a uniform arc-length step. Returns (points, arclength)."""
    import numpy as np

    seg = np.linalg.norm(np.diff(xy, axis=0), axis=1)
    keep = np.r_[True, seg > 1.0e-9]
    xy = xy[keep]
    s = np.r_[0.0, np.cumsum(np.linalg.norm(np.diff(xy, axis=0), axis=1))]
    if s[-1] <= 0:
        return xy[:1], np.zeros(1)
    n = max(2, int(np.ceil(s[-1] / step)) + 1)
    t = np.linspace(0.0, s[-1], n)
    return np.c_[np.interp(t, s, xy[:, 0]), np.interp(t, s, xy[:, 1])], t


def _fault_trace_frame(sticks, step, trace_smoothing, margin):
    """
    Smoothed horizontal fault trace at the median stick elevation, densely sampled and extended at both
    ends by `margin`. Returns dict(xy, s, normal) where normal is the horizontal unit normal.
    """
    import numpy as np

    z_ref = float(np.median(np.concatenate([s[:, 2] for s in sticks])))
    ref = []
    for s in sticks:
        if np.ptp(s[:, 2]) > 1.0e-6:
            # stick position at z_ref (linear fit, extrapolated if needed)
            cx = np.polyfit(s[:, 2], s[:, 0], 1)
            cy = np.polyfit(s[:, 2], s[:, 1], 1)
            ref.append([np.polyval(cx, z_ref), np.polyval(cy, z_ref)])
        else:
            ref.append(s[:, :2].mean(axis=0))
    ref = np.asarray(ref, dtype=float)
    # first smoothing over stick index removes zig-zag between consecutive picks
    ref = _smooth_open_curve(ref, sigma=min(trace_smoothing, max(1.0, len(ref) / 6.0)))
    xy, s = _resample_open_curve(ref, step)
    if len(xy) >= 3:
        xy = _smooth_open_curve(xy, sigma=trace_smoothing * 2.0)
        xy, s = _resample_open_curve(xy, step)
    if len(xy) < 2:
        # all sticks at one position: use the horizontal direction perpendicular to the mean stick
        d = sticks[0][-1, :2] - sticks[0][0, :2]
        d = np.array([-d[1], d[0]]) if np.linalg.norm(d) > 1.0e-9 else np.array([1.0, 0.0])
        d /= np.linalg.norm(d)
        xy = np.vstack([ref.mean(axis=0) - d * step, ref.mean(axis=0) + d * step])
    # extend both ends straight
    t0 = xy[1] - xy[0]
    t1 = xy[-1] - xy[-2]
    t0 /= np.linalg.norm(t0)
    t1 /= np.linalg.norm(t1)
    n_ext = max(1, int(np.ceil(margin / step)))
    head = xy[0] - t0[None, :] * (np.arange(n_ext, 0, -1)[:, None] * step)
    tail = xy[-1] + t1[None, :] * (np.arange(1, n_ext + 1)[:, None] * step)
    xy = np.vstack([head, xy, tail])
    s = np.r_[0.0, np.cumsum(np.linalg.norm(np.diff(xy, axis=0), axis=1))]
    tang = np.gradient(xy, axis=0)
    tang /= np.linalg.norm(tang, axis=1)[:, None]
    normal = np.c_[-tang[:, 1], tang[:, 0]]
    return {"xy": xy, "s": s, "normal": normal, "z_ref": z_ref}


def _fault_sticks_fit_surface(
    sticks,
    spacing=0.0,
    smoothing=1.0,
    extend_lateral=0.0,
    extend_vertical=0.0,
    trace_smoothing=3.0,
):
    """
    Build a smooth, regularly triangulated fault surface fitted to fault sticks.

    The fault is described in a curvilinear frame attached to a smoothed fault trace:
    u = distance along the trace, z = elevation, w = horizontal offset normal to the trace.
    w = f(u, z) is fitted with a smoothing thin-plate spline through all stick points, so gaps between
    sticks are filled and the result cannot fold (single-valued in the frame: valid for steep, vertical
    and overhanging faults). The surface is then meshed on a regular (u, z) grid between the top and
    bottom envelopes of the sticks (optionally extended), mapped back to x, y, z and triangulated.

    spacing: target triangle edge length (0 = median stick spacing / 2, min 1/200 of fault length).
    smoothing: 0 = pass exactly through every stick point; larger = smoother fault (filters pick noise).
    extend_lateral / extend_vertical: extrapolate the fault beyond the sticks (useful so the fault fully
    cuts the horizons before meshing).
    Returns (TriSurf or None, info dict).
    """
    import numpy as np
    from scipy.interpolate import RBFInterpolator
    from scipy.spatial import cKDTree

    sticks = [np.asarray(s, dtype=float) for s in sticks if len(s) >= 2]
    sticks = [s for s in sticks if np.linalg.norm(s[-1] - s[0]) > 1.0e-6]
    if len(sticks) < 2:
        return None, None
    sticks, key = _order_sticks_along_strike(sticks)
    gaps = np.diff(key)
    pos = gaps[gaps > 1.0e-6]
    med_gap = float(np.median(pos)) if pos.size else 0.0
    length = float(key[-1] - key[0])
    heights = np.array([np.ptp(s[:, 2]) for s in sticks])

    if spacing is None or spacing <= 0:
        spacing = 0.5 * med_gap if med_gap > 0 else max(length, heights.max()) / 50.0
        spacing = max(spacing, max(length, float(heights.max())) / 200.0)
    spacing = float(spacing)

    margin = max(extend_lateral, 0.0) + 0.25 * max(length, spacing * 10)
    all_xy = np.vstack(sticks)[:, :2]

    def make_frame(sigma):
        fr = _fault_trace_frame(sticks, spacing / 4.0, sigma, margin)
        tr = cKDTree(fr["xy"])
        _, idx = tr.query(all_xy)
        w_all = np.einsum("ij,ij->i", all_xy - fr["xy"][idx], fr["normal"][idx])
        # radius of curvature along the trace (tangent turning rate, measured over ~one triangle)
        ang = np.unwrap(np.arctan2(fr["normal"][:, 0], -fr["normal"][:, 1]))
        k = max(1, int(round(spacing / (spacing / 4.0))))
        dtheta = np.abs(ang[k:] - ang[:-k]) / (fr["s"][k:] - fr["s"][:-k] + 1.0e-12)
        r_min = 1.0 / max(float(dtheta.max()) if dtheta.size else 0.0, 1.0e-12)
        return fr, tr, float(np.abs(w_all).max() + max(extend_vertical, 0.0)), r_min

    # The (u, w) frame is only one-to-one where the trace's radius of curvature exceeds the offsets;
    # otherwise normal lines cross and the surface would overlap itself. Smooth the trace more until safe.
    sigma = float(trace_smoothing)
    for _ in range(8):
        frame, tree, w_max, r_min = make_frame(sigma)
        if r_min > 1.5 * w_max:
            break
        sigma *= 2.0
    txy, ts, tn = frame["xy"], frame["s"], frame["normal"]

    def to_frame(p):
        _, idx = tree.query(p[:, :2])
        u = ts[idx]
        w = np.einsum("ij,ij->i", p[:, :2] - txy[idx], tn[idx])
        return u, w

    def fit(points_u, points_z, points_w, smooth):
        L_ = max(med_gap, spacing, 1.0) * 5.0
        X_ = np.c_[points_u, points_z] / L_
        Xc_ = X_.mean(axis=0)
        wc_ = float(points_w.mean())
        kw = dict(kernel="thin_plate_spline", smoothing=float(max(smooth, 0.0)), degree=1)
        if len(X_) > 4000:
            kw["neighbors"] = 300
        _, uq = np.unique(np.round(X_, 9), axis=0, return_index=True)  # RBF needs distinct sites
        uq = np.sort(uq)
        r = RBFInterpolator(X_[uq] - Xc_, points_w[uq] - wc_, **kw)
        return lambda uu, zz: r(np.c_[uu, zz] / L_ - Xc_) + wc_

    # Reject branch / outlier sticks: sticks whose median offset from a very smooth trial fit is far
    # larger than typical (e.g. a splay picked under the same fault name).
    stick_uw = [to_frame(s_) for s_ in sticks]
    rejected = 0
    if len(sticks) >= 6:
        pu = np.concatenate([q[0] for q in stick_uw])
        pw = np.concatenate([q[1] for q in stick_uw])
        pz = np.concatenate([s_[:, 2] for s_ in sticks])
        trial = fit(pu, pz, pw, max(10.0 * smoothing, 10.0))
        res = np.array([np.median(np.abs(trial(q[0], s_[:, 2]) - q[1])) for q, s_ in zip(stick_uw, sticks)])
        mad = float(np.median(res))
        bad = res > max(6.0 * mad, 3.0 * spacing)
        if bad.any() and (~bad).sum() >= 2:
            rejected = int(bad.sum())
            sticks = [s_ for s_, b_ in zip(sticks, bad) if not b_]
            stick_uw = [q for q, b_ in zip(stick_uw, bad) if not b_]

    pts = np.vstack(sticks)
    u = np.concatenate([q[0] for q in stick_uw])
    w = np.concatenate([q[1] for q in stick_uw])

    # Outer envelopes. A short stick between tall sticks must not notch the surface, so the top edge is
    # a smoothed rolling maximum of nearby stick tops (bottom: rolling minimum), and it still passes
    # through or above every stick top (below every stick bottom).
    tu, tz, bu, bz = [], [], [], []
    for (su, _), s_ in zip(stick_uw, sticks):
        it, ib = int(np.argmax(s_[:, 2])), int(np.argmin(s_[:, 2]))
        tu.append(su[it]); tz.append(s_[it, 2]); bu.append(su[ib]); bz.append(s_[ib, 2])
    tu, tz, bu, bz = map(np.asarray, (tu, tz, bu, bz))
    ot, ob = np.argsort(tu), np.argsort(bu)
    tu, tz, bu, bz = tu[ot], tz[ot], bu[ob], bz[ob]
    st_u = np.sort(np.r_[tu, bu])
    win = 2.5 * max(med_gap, spacing)
    env_u = np.linspace(min(tu[0], bu[0]), max(tu[-1], bu[-1]),
                        max(2, int(np.ceil((max(tu[-1], bu[-1]) - min(tu[0], bu[0])) / spacing)) + 1))

    def rolling(uq, uz, vals, op):
        out = np.empty(len(uq))
        for k, uu in enumerate(uq):
            m = np.abs(uz - uu) <= win
            out[k] = op(vals[m]) if m.any() else np.interp(uu, uz, vals)
        return out

    sig = max(1.0, win / spacing)
    env_top = np.maximum(_smooth_open_curve(rolling(env_u, tu, tz, np.max)[:, None], sig)[:, 0],
                         np.interp(env_u, tu, tz))
    env_bot = np.minimum(_smooth_open_curve(rolling(env_u, bu, bz, np.min)[:, None], sig)[:, 0],
                         np.interp(env_u, bu, bz))

    # final fit of w = f(u, z)
    f_w = fit(u, pts[:, 2], w, smoothing)

    # Domain in (u, z): between the stick top and bottom envelopes, from the first to the last stick
    # (plus optional extension). Vertical lattice step is shortened by the mean dip so triangles are
    # near-equilateral in 3D, not only in the (u, z) plane.
    slope = float(np.polyfit(pts[:, 2], w, 1)[0]) if np.ptp(pts[:, 2]) > 0 else 0.0
    dz = spacing / np.sqrt(1.0 + slope * slope)
    ext_l = max(extend_lateral, 0.0)
    ext_v = max(extend_vertical, 0.0)
    u0 = min(st_u[0], float(u.min())) - ext_l
    u1 = max(st_u[-1], float(u.max())) + ext_l

    def top_f(uu):
        return np.interp(uu, env_u, env_top) + ext_v

    def bot_f(uu):
        return np.minimum(np.interp(uu, env_u, env_bot), np.interp(uu, env_u, env_top) - 1.0e-3) - ext_v

    # boundary: top and bottom curves (with every stick end as a vertex) and the two end edges
    ub = np.linspace(u0, u1, max(2, int(np.ceil((u1 - u0) / spacing)) + 1))  # evenly spaced: no slivers
    top_pts = np.c_[ub, top_f(ub)]
    bot_pts = np.c_[ub, bot_f(ub)]

    def edge(uu):
        zt, zb = top_f(uu), bot_f(uu)
        n = max(2, int(np.ceil((zt - zb) / dz)) + 1)
        return np.c_[np.full(n, uu), np.linspace(zt, zb, n)][1:-1]

    # interior: equilateral lattice (rows offset by half a step), kept away from the boundary
    zmin, zmax = float(bot_f(ub).min()), float(top_f(ub).max())
    rows = np.arange(zmax - dz, zmin, -dz * np.sqrt(3.0) / 2.0)
    lat = []
    for r_i, zr in enumerate(rows):
        off = 0.5 * spacing if r_i % 2 else 0.0
        uu = np.arange(u0 + off + 0.5 * spacing, u1 - 0.25 * spacing, spacing)
        keep = (zr < top_f(uu) - 0.4 * dz) & (zr > bot_f(uu) + 0.4 * dz)
        lat.append(np.c_[uu[keep], np.full(keep.sum(), zr)])
    P2 = np.vstack([top_pts, bot_pts, edge(u0), edge(u1)] + lat)
    P2 = P2[np.unique(np.round(P2 / (spacing * 1e-3)), axis=0, return_index=True)[1]]

    # 2D Delaunay in the (u, z) parameter plane (NOT in map view), clipped to the domain
    from scipy.spatial import Delaunay

    scale = np.array([1.0, spacing / dz])  # isotropic in 3D
    tri = Delaunay(P2 * scale).simplices
    cen = P2[tri].mean(axis=1)
    inside = (cen[:, 1] <= top_f(cen[:, 0]) + 1e-6) & (cen[:, 1] >= bot_f(cen[:, 0]) - 1e-6)
    tri = tri[inside]

    W2 = f_w(P2[:, 0], P2[:, 1])
    bx = np.interp(P2[:, 0], ts, txy[:, 0])
    by = np.interp(P2[:, 0], ts, txy[:, 1])
    nx = np.interp(P2[:, 0], ts, tn[:, 0])
    ny = np.interp(P2[:, 0], ts, tn[:, 1])
    nn = np.hypot(nx, ny)
    xyz = np.c_[bx + W2 * nx / nn, by + W2 * ny / nn, P2[:, 1]]

    # drop unused vertices and degenerate triangles
    a_, b_, c_ = xyz[tri[:, 0]], xyz[tri[:, 1]], xyz[tri[:, 2]]
    tri = tri[np.linalg.norm(np.cross(b_ - a_, c_ - a_), axis=1) > 1.0e-9]
    used = np.unique(tri)
    remap = -np.ones(len(xyz), dtype=np.int64)
    remap[used] = np.arange(len(used))
    xyz, tri = xyz[used], remap[tri]
    if len(tri) == 0:
        return None, None
    surface = TriSurf()
    surface.points = xyz
    for t in tri:
        surface.append_cell(t)
    surface.Modified()
    surface.vtk_set_normals()
    nu, nz = len(ub), len(rows)
    # misfit of the input picks (horizontal offset in the frame, ~ distance for steep faults)
    misfit = np.abs(f_w(u, pts[:, 2]) - w)
    return surface, {
        "kind": "fault_sticks_fit",
        "stick_count": len(sticks),
        "rejected_sticks": rejected,
        "trace_smoothing": sigma,
        "median_stick_spacing": med_gap,
        "spacing": spacing,
        "grid": (int(nu), int(nz)),
        "n_points": int(len(xyz)),
        "n_triangles": int(len(tri)),
        "misfit_median": float(np.median(misfit)),
        "misfit_p90": float(np.percentile(misfit, 90)),
        "misfit_max": float(misfit.max()),
    }


def _extract_fault_sticks(vtk_obj, fault_array="fault_id", stick_array="stick_id"):
    """
    Detect fault sticks in a polyline object (Petrel-style sticks imported with stick_id / fault_id
    point data, or any set of separate polylines). Returns a list of (fault_label, [stick arrays]),
    one entry per fault, or [] when the input does not look like sticks.
    """
    import numpy as np
    from vtkmodules.util.numpy_support import vtk_to_numpy

    if vtk_obj is None or vtk_obj.GetNumberOfCells() < 2 or vtk_obj.GetNumberOfPoints() < 4:
        return []
    for cell_id in range(min(vtk_obj.GetNumberOfCells(), 50)):
        if vtk_obj.GetCell(cell_id).GetCellDimension() != 1:
            return []

    pts = vtk_to_numpy(vtk_obj.GetPoints().GetData()).astype(float)
    pdata = vtk_obj.GetPointData()
    fault_labels = (
        vtk_to_numpy(pdata.GetArray(fault_array)).ravel()
        if pdata is not None and pdata.HasArray(fault_array)
        else None
    )
    per_fault = {}
    for _, pids in _polyline_point_groups(vtk_obj, stick_array).items():
        if len(pids) < 2:
            continue
        if fault_labels is None:
            subsets = [(None, pids)]
        else:
            subsets = [
                (f.item() if hasattr(f, "item") else f, pids[fault_labels[pids] == f])
                for f in np.unique(fault_labels[pids])
            ]
        for f, sub in subsets:
            if len(sub) < 2:
                continue
            for piece in _split_stick_points(pts[sub]):
                if len(piece) >= 2:
                    per_fault.setdefault(f, []).append(_order_fault_stick(piece))
    out = []
    for f in sorted(per_fault, key=lambda v: (v is None, v)):
        if len(per_fault[f]) >= 2:
            out.append((f, per_fault[f]))
    return out


def _prepare_structured_curve_sampling(points):
    """Remove duplicate vertices and build cumulative arclength coordinates."""
    import numpy as np

    clean_points = np.asarray(points, dtype=float)
    if clean_points.ndim != 2 or clean_points.shape[0] < 2:
        return None, None

    keep_mask = np.ones(clean_points.shape[0], dtype=bool)
    if clean_points.shape[0] > 1:
        seg_lengths = np.linalg.norm(np.diff(clean_points, axis=0), axis=1)
        keep_mask[1:] = seg_lengths > 1.0e-9

    clean_points = clean_points[keep_mask]
    if clean_points.shape[0] < 2:
        return None, None

    seg_lengths = np.linalg.norm(np.diff(clean_points, axis=0), axis=1)
    source_s = np.concatenate(([0.0], np.cumsum(seg_lengths)))
    if source_s[-1] <= 0.0:
        return None, None
    return clean_points, source_s


def _sample_structured_curve_values(values, source_s, target_s):
    """Interpolate coordinates or vector components along arclength."""
    import numpy as np

    values = np.asarray(values, dtype=float)
    squeeze = values.ndim == 1
    if squeeze:
        values = values[:, None]

    sampled = np.empty((len(target_s), values.shape[1]), dtype=float)
    for comp_idx in range(values.shape[1]):
        sampled[:, comp_idx] = np.interp(target_s, source_s, values[:, comp_idx])

    if squeeze:
        return sampled[:, 0]
    return sampled


def _resample_structured_curve(points, target_count):
    """Uniformly resample one structured polyline while preserving its endpoints."""
    import numpy as np

    target_count = max(2, int(target_count))
    clean_points, source_s = _prepare_structured_curve_sampling(points)
    if clean_points is None or source_s is None:
        return None

    target_s = np.linspace(0.0, source_s[-1], target_count)
    return _sample_structured_curve_values(clean_points, source_s, target_s)


def _resample_point_stack_rows(point_stack, target_col_count):
    """Resample each row curve to a common number of columns."""
    import numpy as np

    stack = np.asarray(point_stack, dtype=float)
    if stack.ndim != 3 or stack.shape[0] < 2 or stack.shape[1] < 2:
        return None

    resampled_rows = []
    for row_idx in range(stack.shape[0]):
        row_curve = _resample_structured_curve(stack[row_idx, :, :], target_col_count)
        if row_curve is None:
            return None
        resampled_rows.append(row_curve)

    return np.asarray(resampled_rows, dtype=float)


def _resample_point_stack_columns(point_stack, target_row_count):
    """Resample each column curve to a common number of rows."""
    import numpy as np

    stack = np.asarray(point_stack, dtype=float)
    if stack.ndim != 3 or stack.shape[0] < 2 or stack.shape[1] < 2:
        return None

    target_row_count = max(2, int(target_row_count))
    resampled_stack = np.empty(
        (target_row_count, stack.shape[1], stack.shape[2]), dtype=float
    )
    for col_idx in range(stack.shape[1]):
        column_curve = _resample_structured_curve(
            stack[:, col_idx, :], target_row_count
        )
        if column_curve is None:
            return None
        resampled_stack[:, col_idx, :] = column_curve

    return resampled_stack


def _densify_structured_point_stack(
    point_stack, steiner_points=0, max_point_count=400000
):
    """
    Redistribute a structured grid and optionally insert Steiner points between samples.

    The same densification factor is applied across rows and columns so the generated
    surface keeps a coherent tensor-like layout.
    """
    import numpy as np

    stack = np.asarray(point_stack, dtype=float)
    if stack.ndim != 3 or stack.shape[0] < 2 or stack.shape[1] < 2:
        return None, None

    row_count, col_count, _coord_count = stack.shape
    steiner_points = max(0, int(steiner_points))
    densify_step = steiner_points + 1
    target_row_count = (row_count - 1) * densify_step + 1
    target_col_count = (col_count - 1) * densify_step + 1
    target_point_count = target_row_count * target_col_count

    info = {
        "input_row_count": int(row_count),
        "input_col_count": int(col_count),
        "target_row_count": int(target_row_count),
        "target_col_count": int(target_col_count),
        "target_point_count": int(target_point_count),
        "steiner_points": int(steiner_points),
        "redistributed_only": bool(steiner_points == 0),
        "max_point_count": int(max_point_count),
    }
    if target_point_count > int(max_point_count) and target_point_count > int(
        row_count * col_count
    ):
        info["limit_exceeded"] = True
        return None, info

    row_resampled = _resample_point_stack_rows(stack, target_col_count)
    if row_resampled is None:
        return None, info

    top_boundary = row_resampled[0, :, :].copy()
    bottom_boundary = row_resampled[-1, :, :].copy()
    left_boundary = _resample_structured_curve(row_resampled[:, 0, :], target_row_count)
    right_boundary = _resample_structured_curve(
        row_resampled[:, -1, :], target_row_count
    )
    if left_boundary is None or right_boundary is None:
        return None, info

    densified_stack = _resample_point_stack_columns(row_resampled, target_row_count)
    if densified_stack is None:
        return None, info
    densified_stack = _resample_point_stack_rows(densified_stack, target_col_count)
    if densified_stack is None:
        return None, info

    densified_stack[0, :, :] = top_boundary
    densified_stack[-1, :, :] = bottom_boundary
    densified_stack[:, 0, :] = left_boundary
    densified_stack[:, -1, :] = right_boundary
    info["limit_exceeded"] = False
    return densified_stack, info


def _build_surface_from_point_stack(point_stack):
    """Triangulate an ordered row/column stack without extending beyond its footprint."""
    from numpy import array as np_array
    from numpy import cross as np_cross
    from numpy import linalg as np_linalg

    stack = np_array(point_stack, dtype=float)
    if stack.ndim != 3 or stack.shape[0] < 2 or stack.shape[1] < 2:
        return None

    row_count, col_count, _ = stack.shape
    surface = TriSurf()
    surface.points = stack.reshape((-1, 3))

    def append_triangle_if_valid(point_ids):
        triangle = surface.points[np_array(point_ids, dtype=int)]
        area_vector = np_cross(triangle[1] - triangle[0], triangle[2] - triangle[0])
        if np_linalg.norm(area_vector) <= 1.0e-12:
            return
        surface.append_cell(np_array(point_ids, dtype=int))

    for row_idx in range(row_count - 1):
        for col_idx in range(col_count - 1):
            top_left = row_idx * col_count + col_idx
            top_right = top_left + 1
            bottom_left = (row_idx + 1) * col_count + col_idx
            bottom_right = bottom_left + 1

            diag_main = np_linalg.norm(
                surface.points[top_left] - surface.points[bottom_right]
            )
            diag_cross = np_linalg.norm(
                surface.points[top_right] - surface.points[bottom_left]
            )
            if diag_main <= diag_cross:
                append_triangle_if_valid([top_left, top_right, bottom_right])
                append_triangle_if_valid([top_left, bottom_right, bottom_left])
            else:
                append_triangle_if_valid([top_left, top_right, bottom_left])
                append_triangle_if_valid([top_right, bottom_right, bottom_left])

    surface.Modified()
    if surface.points_number == 0 or surface.cells_number == 0:
        return None
    surface.vtk_set_normals()
    return surface


@freeze_gui_onoff
def interpolation_delaunay_2d(self):
    """The vtkDelaunay2D object takes vtkPointSet (or any of its subclasses) as input and
    generates a vtkPolyData on output - typically a triangle mesh if Alpha value is not defined.
    Select the whole line of two or more vtkPointSet entities and start the algorithm.
    """
    self.print_terminal("Delaunay2D: interpolation of Points, Lines and Surfaces")
    if self.shown_table != "tabGeology":
        self.print_terminal(" -- Only geological objects can be interpolated -- ")
        return
    # Check if some vtkPolyData is selected
    if not self.selected_uids:
        self.print_terminal(" -- No input data selected -- ")
        return
    else:
        # Deep copy list of selected uids needed otherwise problems
        # can arise if the main geology table is deselected while the dataframe is being built
        input_uids = deepcopy(self.selected_uids)
    for uid in input_uids:
        if (
            isinstance(self.geol_coll.get_uid_vtk_obj(uid), PolyLine)
            or isinstance(self.geol_coll.get_uid_vtk_obj(uid), XsPolyLine)
            or isinstance(self.geol_coll.get_uid_vtk_obj(uid), VertexSet)
            or isinstance(self.geol_coll.get_uid_vtk_obj(uid), XsVertexSet)
            or isinstance(self.geol_coll.get_uid_vtk_obj(uid), TriSurf)
        ):
            pass
        else:
            self.print_terminal(" -- Error input type -- ")
            return
    # Create deepcopy of the geological entity dictionary.
    surf_dict = deepcopy(self.geol_coll.entity_dict)
    input_dict = {
        "name": [
            "TriSurf name: ",
            self.geol_coll.get_uid_name(input_uids[0]) + "_delaunay2d",
        ],
        "role": [
            "Role: ",
            self.geol_coll.valid_roles,
            self.geol_coll.get_uid_role(input_uids[0]),
        ],
        "feature": [
            "Feature: ",
            self.geol_coll.get_uid_feature(input_uids[0]),
        ],
        "scenario": ["Scenario: ", self.geol_coll.get_uid_scenario(input_uids[0])],
    }
    surf_dict_updt = multiple_input_dialog(
        title="New Delaunay 2D interpolation", input_dict=input_dict
    )
    # Check if the output of the widget is empty or not. If the Cancel button was clicked, the tool quits
    if surf_dict_updt is None:
        return
    # Ask for the Tolerance and Alpha values. Tolerance controls discarding of closely spaced points.
    # Alpha controls the 'size' of output primitivies - a 0 Alpha Value outputs a triangle mesh.
    tolerance_value = input_one_value_dialog(
        title="Delaunay2D Parameters",
        label="Tolerance Value. Discard points " "closer than the specified value",
        default_value=0,
    )
    if tolerance_value is None:
        tolerance_value = 0
    alpha_value = input_one_value_dialog(
        title="Delaunay2D Parameters",
        label="Alpha Value. Discard triangles not contained "
        "in a sphere of radius set "
        "by the specified value ",
        default_value=0,
    )
    if alpha_value is None:
        alpha_value = 0
    # Getting the values that have been typed by the user through the multiple input widget
    for key in surf_dict_updt:
        surf_dict[key] = surf_dict_updt[key]
    surf_dict["topology"] = "TriSurf"
    surf_dict["vtk_obj"] = TriSurf()
    # Create a vtkAppendPolyData filter to merge all input vtk objects. Else, it does not seem possible to
    # input multiple objects into vtkDelaunay2D
    vtkappend = vtkAppendPolyData()
    for uid in input_uids:
        vtkappend.AddInputData(self.geol_coll.get_uid_vtk_obj(uid))
    vtkappend.Update()

    bounding_box = vtkBoundingBox()
    bounding_box.ComputeBounds(vtkappend.GetOutput().GetPoints())
    diagonal = bounding_box.GetDiagonalLength()
    tolerance_value_bounding = tolerance_value / diagonal
    # Create a new instance of the interpolation class
    delaunay_2d = vtkDelaunay2D()
    delaunay_2d.SetInputDataObject(vtkappend.GetOutput())
    delaunay_2d.SetProjectionPlaneMode(1)
    trans = delaunay_2d.ComputeBestFittingPlane(vtkappend.GetOutput())
    delaunay_2d.SetTransform(trans)
    delaunay_2d.SetTolerance(tolerance_value_bounding)
    delaunay_2d.SetAlpha(alpha_value)

    delaunay_2d.Update()  # executes the interpolation
    # ShallowCopy is the way to copy the new interpolated surface into the TriSurf instance created at the beginning
    surf_dict["vtk_obj"].ShallowCopy(delaunay_2d.GetOutput())
    from .helpers.seismic_relink import inherit_surface_seismic_parent

    inherit_surface_seismic_parent(self.geol_coll, input_uids, surf_dict)
    surf_dict["vtk_obj"].Modified()
    # Add new entity from surf_dict. Function add_entity_from_dict creates a new uid
    if surf_dict["vtk_obj"].points_number > 0:
        self.geol_coll.add_entity_from_dict(surf_dict)
    else:
        self.print_terminal(" -- empty object -- ")


@freeze_gui_onoff
def regularized_grid_surface_interpolation(self):
    """Build a surface directly from a regularized interpretation grid."""
    self.print_terminal(
        "Regularized grid surface: build a footprint-preserving surface from regularized interpretation samples"
    )
    if self.shown_table != "tabGeology":
        self.print_terminal(" -- Only geological objects can be interpolated -- ")
        return
    if not self.selected_uids:
        self.print_terminal("No input data selected.")
        return
    input_uids = deepcopy(self.selected_uids)

    # Fault sticks: one or more polyline entities, each made of separate sticks. One surface per
    # fault (fault_id point data) is built directly from the sticks, without 2D Delaunay.
    if len(input_uids) > 1 or _extract_structured_point_stack(
        self.geol_coll.get_uid_vtk_obj(input_uids[0])
    )[0] is None:
        return _fault_sticks_surface_interpolation(self, input_uids)

    input_vtk_obj = self.geol_coll.get_uid_vtk_obj(input_uids[0])
    if not all(
        hasattr(input_vtk_obj, attr)
        for attr in ("GetNumberOfCells", "GetCell", "GetPoint")
    ):
        self.print_terminal(
            " -- Error input type: only VTK polyline grids are supported -- "
        )
        return

    structured_stack, structured_info = _extract_structured_point_stack(input_vtk_obj)
    if structured_stack is None:
        self.print_terminal(
            " -- Input is not a recognized regularized interpretation grid. "
            "Use a regularized multipart interpretation or its gridded companion. -- "
        )
        return

    surf_dict = deepcopy(self.geol_coll.entity_dict)
    input_dict = {
        "name": [
            "TriSurf name: ",
            self.geol_coll.get_uid_name(input_uids[0]) + "_structured_surface",
        ],
        "role": [
            "Role: ",
            self.geol_coll.valid_roles,
            self.geol_coll.get_uid_role(input_uids[0]),
        ],
        "feature": [
            "Feature: ",
            self.geol_coll.get_uid_feature(input_uids[0]),
        ],
        "scenario": ["Scenario: ", self.geol_coll.get_uid_scenario(input_uids[0])],
        "steiner_points": ["Steiner points between grid samples:", 0],
    }
    surf_dict_updt = multiple_input_dialog(
        title="Regularized Grid Surface", input_dict=input_dict
    )
    if surf_dict_updt is None:
        return
    try:
        steiner_points = max(0, int(float(surf_dict_updt.pop("steiner_points", 0))))
    except Exception:
        self.print_terminal(" -- Invalid Steiner-point value -- ")
        return
    for key in surf_dict_updt:
        surf_dict[key] = surf_dict_updt[key]
    surf_dict["topology"] = "TriSurf"
    surf_dict["vtk_obj"] = TriSurf()

    dense_stack, dense_info = _densify_structured_point_stack(
        structured_stack, steiner_points=steiner_points
    )
    if dense_stack is None:
        if dense_info and dense_info.get("limit_exceeded"):
            self.print_terminal(
                " -- Requested structured-grid densification is too large: "
                f"{dense_info['target_row_count']} x {dense_info['target_col_count']} "
                f"({dense_info['target_point_count']} points, limit {dense_info['max_point_count']}) -- "
            )
        else:
            self.print_terminal(
                " -- Could not redistribute the structured grid before triangulation -- "
            )
        return

    self.print_terminal(
        "Detected regularized interpretation grid: "
        f"{structured_info['row_count']} slices x {structured_info['col_count']} samples. "
        f"Redistributing to {dense_info['target_row_count']} x {dense_info['target_col_count']} "
        f"samples with {dense_info['steiner_points']} Steiner point(s) per grid interval."
    )
    structured_surface = _build_surface_from_point_stack(dense_stack)
    if structured_surface is None:
        self.print_terminal(
            " -- Could not build structured surface from regularized samples -- "
        )
        return

    surf_dict["vtk_obj"].ShallowCopy(structured_surface)
    from .helpers.seismic_relink import inherit_surface_seismic_parent

    inherit_surface_seismic_parent(self.geol_coll, input_uids, surf_dict)
    surf_dict["vtk_obj"].Modified()
    if surf_dict["vtk_obj"].points_number > 0:
        self.geol_coll.add_entity_from_dict(surf_dict)
    else:
        self.print_terminal(" -- empty object -- ")


def _fault_sticks_surface_interpolation(self, input_uids):
    """Build fault TriSurfs directly from fault sticks (called by regularized_grid_surface_interpolation).

    Each selected polyline entity is split into sticks (stick_id point data, or connected polylines)
    and into faults (fault_id point data, if present). For every fault the sticks are ordered along
    the fault trace and consecutive sticks are stitched by depth. All stick vertices are honoured.
    This works for steep, vertical and overhanging faults, unlike 2D Delaunay.
    """
    jobs = []
    for uid in input_uids:
        vtk_obj = self.geol_coll.get_uid_vtk_obj(uid)
        if vtk_obj is None or not hasattr(vtk_obj, "GetCell"):
            continue
        for fault_label, sticks in _extract_fault_sticks(vtk_obj):
            segments = _split_sticks_into_segments(sticks)
            for seg_idx, seg in enumerate(segments):
                part = seg_idx + 1 if len(segments) > 1 else None
                jobs.append((uid, fault_label, part, seg))
    if not jobs:
        self.print_terminal(
            " -- Input is not a recognized regularized interpretation grid or a set of fault sticks. "
            "Select a regularized multipart interpretation, its gridded companion, or polyline "
            "entities made of separate fault sticks (at least 2 sticks per fault). -- "
        )
        return

    roles = list(self.geol_coll.valid_roles)
    default_role = "fault" if "fault" in roles else self.geol_coll.get_uid_role(input_uids[0])
    methods = [
        "Fitted smooth surface (recommended)",
        "Stitch sticks (honour every pick, no smoothing)",
    ]
    input_dict = {
        "name_suffix": ["Name suffix (added to each input name): ", "_surface"],
        "role": ["Role: ", roles, default_role],
        "scenario": ["Scenario: ", self.geol_coll.get_uid_scenario(input_uids[0])],
        "method": ["Method: ", methods, methods[0]],
        "spacing": ["Triangle size (0 = auto from stick spacing):", 0],
        "smoothing": ["Fitted: smoothing (0 = through every pick, 1 = default, 10 = very smooth):", 1.0],
        "extend_lateral": ["Fitted: extend beyond end sticks (m):", 0],
        "extend_vertical": ["Fitted: extend above/below sticks (m):", 0],
        "min_separation": ["Stitch: skip sticks closer than (x median spacing):", 1.0],
    }
    opts = multiple_input_dialog(
        title=f"Fault surface from sticks ({len(jobs)} fault(s) detected)",
        input_dict=input_dict,
    )
    if opts is None:
        return
    use_fit = str(opts.get("method", methods[0])) == methods[0]
    try:
        spacing = max(0.0, float(opts.get("spacing", 0)))
        smoothing = max(0.0, float(opts.get("smoothing", 1.0)))
        extend_lateral = max(0.0, float(opts.get("extend_lateral", 0)))
        extend_vertical = max(0.0, float(opts.get("extend_vertical", 0)))
        min_separation = max(0.0, float(opts.get("min_separation", 1.0)))
    except Exception:
        self.print_terminal(" -- Invalid numeric value -- ")
        return

    from .helpers.seismic_relink import inherit_surface_seismic_parent

    faults_per_uid = {}
    for uid, fault_label, *_ in jobs:
        faults_per_uid.setdefault(uid, set()).add(fault_label)

    n_ok = 0
    for uid, fault_label, part, sticks in jobs:
        try:
            if use_fit:
                surface, info = _fault_sticks_fit_surface(
                    sticks,
                    spacing=spacing,
                    smoothing=smoothing,
                    extend_lateral=extend_lateral,
                    extend_vertical=extend_vertical,
                )
            else:
                surface, info = _fault_sticks_to_surface(
                    sticks, spacing=spacing, min_separation=min_separation
                )
        except Exception as exc:
            self.print_terminal(f" -- Fault {fault_label}: surface construction failed: {exc} -- ")
            continue
        if surface is None:
            self.print_terminal(f" -- Fault {fault_label}: could not build surface -- ")
            continue
        name = self.geol_coll.get_uid_name(uid)
        if len(faults_per_uid[uid]) > 1 and fault_label is not None:
            name = f"{name}_f{fault_label}"
        if part is not None:
            name = f"{name}_part{part}"
        surf_dict = deepcopy(self.geol_coll.entity_dict)
        surf_dict["name"] = name + str(opts.get("name_suffix", ""))
        surf_dict["role"] = opts.get("role", default_role)
        surf_dict["feature"] = self.geol_coll.get_uid_feature(uid)
        surf_dict["scenario"] = opts.get("scenario", "undef")
        surf_dict["topology"] = "TriSurf"
        surf_dict["vtk_obj"] = TriSurf()
        surf_dict["vtk_obj"].ShallowCopy(surface)
        inherit_surface_seismic_parent(self.geol_coll, [uid], surf_dict)
        surf_dict["vtk_obj"].Modified()
        if surf_dict["vtk_obj"].points_number > 0:
            self.geol_coll.add_entity_from_dict(surf_dict)
            n_ok += 1
            if use_fit:
                self.print_terminal(
                    f"Fault sticks -> fitted surface '{surf_dict['name']}': {info['stick_count']} sticks, "
                    f"{info['n_triangles']} triangles, triangle size {info['spacing']:.0f}, "
                    f"pick misfit median {info['misfit_median']:.1f} / p90 {info['misfit_p90']:.1f} / "
                    f"max {info['misfit_max']:.1f}."
                    + (f" {info['rejected_sticks']} outlier/branch stick(s) ignored."
                       if info.get("rejected_sticks") else "")
                )
            else:
                self.print_terminal(
                    f"Fault sticks -> surface '{surf_dict['name']}': {info['kept_sticks']}/{info['stick_count']} "
                    f"sticks used ({info['skipped_sticks']} near-duplicates skipped), "
                    f"{info['n_triangles']} triangles, vertex spacing {info['vertex_spacing']:.0f}."
                )
    self.print_terminal(f"Built {n_ok} fault surface(s) from sticks.")


@freeze_gui_onoff
def poisson_interpolation(self):
    """vtkSurfaceReconstructionFilter can be used to reconstruct surfaces from point clouds. Input is a vtkDataSet
    defining points assumed to lie on the surface of a 3D object."""
    self.print_terminal(
        "Poisson interpolation: reconstruct surface from points, lines, or surfaces as an implicit point-cloud surface"
    )
    if self.shown_table != "tabGeology":
        self.print_terminal(" -- Only geological objects can be interpolated -- ")
        return
    if not self.selected_uids:
        self.print_terminal("No input data selected.")
        return
    else:
        input_uids = deepcopy(self.selected_uids)
    for uid in input_uids:
        if (
            isinstance(self.geol_coll.get_uid_vtk_obj(uid), PolyLine)
            or isinstance(self.geol_coll.get_uid_vtk_obj(uid), XsPolyLine)
            or isinstance(self.geol_coll.get_uid_vtk_obj(uid), VertexSet)
            or isinstance(self.geol_coll.get_uid_vtk_obj(uid), XsVertexSet)
            or isinstance(self.geol_coll.get_uid_vtk_obj(uid), TriSurf)
        ):
            pass
        else:
            self.print_terminal(" -- Error input type -- ")
            return

    surf_dict = deepcopy(self.geol_coll.entity_dict)
    input_dict = {
        "name": [
            "TriSurf name: ",
            self.geol_coll.get_uid_name(input_uids[0]) + "_poisson",
        ],
        "role": [
            "Role: ",
            self.geol_coll.valid_roles,
            self.geol_coll.get_uid_role(input_uids[0]),
        ],
        "feature": [
            "Feature: ",
            self.geol_coll.get_uid_feature(input_uids[0]),
        ],
        "scenario": ["Scenario: ", self.geol_coll.get_uid_scenario(input_uids[0])],
    }
    surf_dict_updt = multiple_input_dialog(
        title="Poisson Interpolation", input_dict=input_dict
    )
    if surf_dict_updt is None:
        return
    for key in surf_dict_updt:
        surf_dict[key] = surf_dict_updt[key]
    surf_dict["topology"] = "TriSurf"
    surf_dict["vtk_obj"] = TriSurf()

    surf_from_points = vtkSurfaceReconstructionFilter()
    sample_spacing = input_one_value_dialog(
        title="Poisson Interpolation",
        label="Sample Spacing",
        default_value=-1.0,
    )
    if sample_spacing is not None:
        surf_from_points.SetSampleSpacing(sample_spacing)
    neighborhood_size = input_one_value_dialog(
        title="Poisson Interpolation",
        label="Neighborhood Size",
        default_value=20,
    )
    if neighborhood_size is not None:
        surf_from_points.SetNeighborhoodSize(int(neighborhood_size))

    vtkappend = vtkAppendPolyData()
    for uid in input_uids:
        topology = self.geol_coll.get_uid_topology(uid)
        if topology in ["XsPolyLine", "PolyLine", "TriSurf"]:
            point_coord = self.geol_coll.get_uid_vtk_obj(uid).points
            points = vtkPoints()
            for point_idx in range(len(point_coord)):
                points.InsertPoint(
                    point_idx,
                    point_coord[point_idx, 0],
                    point_coord[point_idx, 1],
                    point_coord[point_idx, 2],
                )
            polydata = vtkPolyData()
            polydata.SetPoints(points)
            vtkappend.AddInputData(polydata)
        elif topology in ["VertexSet", "XsVertexSet"]:
            vtkappend.AddInputData(self.geol_coll.get_uid_vtk_obj(uid))
    vtkappend.Update()

    surf_from_points.SetInputDataObject(vtkappend.GetOutput())
    surf_from_points.Update()
    contour_surface = vtkContourFilter()
    contour_surface.SetInputData(surf_from_points.GetOutput())
    contour_surface.SetValue(0, 0.0)
    contour_surface.Update()

    surf_dict["vtk_obj"].ShallowCopy(contour_surface.GetOutput())
    surf_dict["vtk_obj"].Modified()
    if surf_dict["vtk_obj"].points_number > 0:
        self.geol_coll.add_entity_from_dict(surf_dict)
    else:
        self.print_terminal(" -- empty object -- ")


@freeze_gui_onoff
def implicit_model_loop_structural(self):
    """Function to call LoopStructural's implicit modelling algorithms.
    Input Data is organized as the following columns:
    X - x component of the cartesian coordinates
    Y - y component of the cartesian coordinates
    Z - z component of the cartesian coordinates
    feature_name - unique name of the geological feature being modelled - this is not the feature generally defined in geological_collection.py, but the sequence defined in legend_manager.py
    val - value observations of the scalar field - this is the level defined in legend_manager.py
    interface - unique identifier for an interface containing similar scalar field values
    nx - x component of the gradient norm
    ny - y component of the gradient norm
    nz - z component of the gradient norm
    gx - x component of a gradient constraint
    gy - y component of a gradient constraint
    gz - z component of a gradient constraint
    tx - x component of a gradient tangent constraint
    ty - y component of a gradient tangent constraint
    tz - z component of a gradient tangent constraint
    coord - coordinate of the structural frame data point is used for ???
    """
    self.print_terminal(
        "LoopStructural implicit geomodeller\ngithub.com/Loop3D/LoopStructural"
    )
    if self.shown_table != "tabGeology":
        self.print_terminal(" -- Only geological objects can be interpolated -- ")
        return
    # Check if some vtkPolyData is selected
    if not self.selected_uids:
        self.print_terminal("No input data selected.")
        return
    else:
        # Deep copy list of selected uids needed otherwise problems can arise if the main geology table is deseselcted while the dataframe is being built
        input_uids = deepcopy(self.selected_uids)
    "Dictionary used to define the fields of the Loop input data Pandas dataframe."
    loop_input_dict = {
        "X": None,
        "Y": None,
        "Z": None,
        "feature_name": None,
        "val": None,
        "interface": None,
        "nx": None,
        "ny": None,
        "nz": None,
        "gx": None,
        "gy": None,
        "gz": None,
        "tx": None,
        "ty": None,
        "tz": None,
        "coord": None,
    }
    # Create empty dataframe to collect all input data.
    self.print_terminal("-> creating input dataframe...")
    tic(parent=self)
    all_input_data_df = pd_DataFrame(columns=list(loop_input_dict.keys()))
    # For every selected item extract interesting data: XYZ, feature_name, val, etc.
    prgs_bar = progress_dialog(
        max_value=len(input_uids),
        title_txt="Input dataframe",
        label_txt="Adding geological objects to input dataframe...",
        cancel_txt=None,
        parent=self,
    )
    for uid in input_uids:
        # Create empty dataframe to collect input data for this object.
        entity_input_data_df = pd_DataFrame(columns=list(loop_input_dict.keys()))
        # XYZ data for every selected entity.
        # Adding all columns at once is about 10% faster than adding them separately, but still slow.
        entity_input_data_df[["X", "Y", "Z"]] = self.geol_coll.get_uid_vtk_obj(
            uid
        ).points
        if "Normals" in self.geol_coll.get_uid_properties_names(uid):
            entity_input_data_df[["nx", "ny", "nz"]] = self.geol_coll.get_uid_property(
                uid=uid, property_name="Normals"
            )
        # feature_name value
        featname_single = self.geol_coll.legend_df.loc[
            (self.geol_coll.legend_df["role"] == self.geol_coll.get_uid_role(uid))
            & (
                self.geol_coll.legend_df["feature"]
                == self.geol_coll.get_uid_feature(uid)
            )
            & (
                self.geol_coll.legend_df["scenario"]
                == self.geol_coll.get_uid_scenario(uid)
            ),
            "sequence",
        ].values[0]
        entity_input_data_df["feature_name"] = featname_single
        # val value
        val_single = self.geol_coll.legend_df.loc[
            (self.geol_coll.legend_df["role"] == self.geol_coll.get_uid_role(uid))
            & (
                self.geol_coll.legend_df["feature"]
                == self.geol_coll.get_uid_feature(uid)
            )
            & (
                self.geol_coll.legend_df["scenario"]
                == self.geol_coll.get_uid_scenario(uid)
            ),
            "Level",
        ].values[0]
        if val_single == -999999.0:
            val_single = float("nan")
        entity_input_data_df["val"] = val_single
        # nx, ny and nz: TO BE IMPLEMENTED
        # gx, gy and gz: TO BE IMPLEMENTED
        # Append dataframe for this input entity to the general input dataframe.
        # Old Pandas <= 1.5.3
        # all_input_data_df = all_input_data_df.append(
        #     entity_input_data_df, ignore_index=True
        # )
        # New Pandas >= 2.0.0
        all_input_data_df = pd_concat(
            [all_input_data_df, entity_input_data_df], ignore_index=True
        )
        prgs_bar.add_one()
    toc(parent=self)
    prgs_bar.close()
    # Drop columns with no valid value (i.e. all NaNs).
    self.print_terminal("-> drop empty columns...")
    tic(parent=self)
    all_input_data_df.dropna(axis=1, how="all", inplace=True)
    toc(parent=self)
    self.print_terminal(f"all_input_data_df:\n{all_input_data_df}")
    # Ask for bounding box for the model
    input_dict = {
        "boundary": ["Boundary: ", self.boundary_coll.get_names],
        "method": ["Interpolation method: ", ["PLI", "FDI", "surfe"]],
    }
    options_dict = multiple_input_dialog(
        title="Implicit Modelling - LoopStructural algorithms", input_dict=input_dict
    )
    if options_dict is None:
        options_dict["boundary"] = self.boundary_coll.get_names[0]
        options_dict["method"] = "PLI"
    boundary_uid = self.boundary_coll.df.loc[
        self.boundary_coll.df["name"] == options_dict["boundary"], "uid"
    ].values[0]

    # Automatically check if boundary has OBB transformation
    obb_info = get_boundary_obb_transform(self.boundary_coll, boundary_uid)
    use_obb_alignment = obb_info["has_obb"]

    if use_obb_alignment:
        self.print_terminal(
            f"-> OBB boundary detected. Rotation angle: {np_around(obb_info['angle'] * 180 / np_pi, 2)} degrees"
        )
        self.print_terminal("-> Transforming data to axis-aligned coordinate system...")
        # Get aligned bounds from OBB boundary
        origin_x, origin_y, origin_z_temp, maximum_x, maximum_y, maximum_z_temp = (
            get_aligned_bounds_from_obb(self.boundary_coll, boundary_uid, obb_info)
        )
        # Transform input data to aligned coordinates
        all_input_data_df = transform_points_to_aligned(all_input_data_df, obb_info)
        self.print_terminal(
            f"-> Data transformed. New aligned bounds: X[{origin_x:.2f}, {maximum_x:.2f}], Y[{origin_y:.2f}, {maximum_y:.2f}]"
        )
    else:
        origin_x = self.boundary_coll.get_uid_vtk_obj(boundary_uid).GetBounds()[0]
        origin_y = self.boundary_coll.get_uid_vtk_obj(boundary_uid).GetBounds()[2]
        maximum_x = self.boundary_coll.get_uid_vtk_obj(boundary_uid).GetBounds()[1]
        maximum_y = self.boundary_coll.get_uid_vtk_obj(boundary_uid).GetBounds()[3]
    if (
        self.boundary_coll.get_uid_vtk_obj(boundary_uid).GetBounds()[4]
        == self.boundary_coll.get_uid_vtk_obj(boundary_uid).GetBounds()[5]
    ):
        # Boundary with no vertical dimension has been chosen. A dialog that asks for max and min Z is needed
        vertical_extension_in = {
            "message": [
                "Model vertical extension",
                "Define MAX and MIN vertical extension of the 3D implicit model.",
                "QLabel",
            ],
            "top": ["Insert top", 1000.0, "QLineEdit"],
            "bottom": ["Insert bottom", -1000.0, "QLineEdit"],
        }
        vertical_extension_updt = general_input_dialog(
            title="Implicit Modelling - LoopStructural algorithms",
            input_dict=vertical_extension_in,
        )
        if vertical_extension_updt["top"] is None:
            vertical_extension_updt["top"] = 1000.0
        if vertical_extension_updt["bottom"] is None:
            vertical_extension_updt["bottom"] = -1000.0
        if vertical_extension_updt["bottom"] > vertical_extension_updt["top"]:
            # Manages the case where mistakenly bottom > top
            origin_z = vertical_extension_updt["top"]
            maximum_z = vertical_extension_updt["bottom"]
        elif vertical_extension_updt["bottom"] == vertical_extension_updt["top"]:
            origin_z = vertical_extension_updt["bottom"] - 25.0  # arbitrary value
            maximum_z = vertical_extension_updt["bottom"] + 25.0  # arbitrary value
        else:
            origin_z = vertical_extension_updt["bottom"]
            maximum_z = vertical_extension_updt["top"]
    else:
        # Collect information on the vertical extension of the model from the Boundary vtk obj
        origin_z = self.boundary_coll.get_uid_vtk_obj(boundary_uid).GetBounds()[4]
        maximum_z = self.boundary_coll.get_uid_vtk_obj(boundary_uid).GetBounds()[5]
    edge_x = maximum_x - origin_x
    edge_y = maximum_y - origin_y
    edge_z = maximum_z - origin_z
    # Define origin and maximum extension of modelling domain
    origin = [origin_x, origin_y, origin_z]
    maximum = [maximum_x, maximum_y, maximum_z]
    self.print_terminal(f"origin: {origin}")
    self.print_terminal(f"origin: {maximum}")
    # Check if Input Data and Bounding Box overlaps. If so, gives warning and exists the tool.
    if (
        (all_input_data_df["X"].min() > maximum_x)
        or (all_input_data_df["X"].max() < origin_x)
        or (all_input_data_df["Y"].min() > maximum_y)
        or (all_input_data_df["Y"].max() < origin_y)
        or (all_input_data_df["Z"].min() > maximum_z)
        or (all_input_data_df["Z"].max() < origin_z)
    ):
        self.print_terminal("Exit tool: Bounding Box does not intersect input data")
        return
    default_spacing = np_cbrt(
        edge_x * edge_y * edge_z / (50 * 50 * 25)
    )  # default dimension in Loop is 50 x 50 x 25
    target_spacing = input_one_value_dialog(
        title="Implicit Modelling - LoopStructural algorithms",
        label="Grid target spacing in model units\n (yields a 62500 cells model)",
        default_value=default_spacing,
    )
    if target_spacing is None or target_spacing <= 0:
        target_spacing = default_spacing
    dimension_x = int(np_around(edge_x / target_spacing))
    if dimension_x == 0:
        dimension_x = 1
    dimension_y = int(np_around(edge_y / target_spacing))
    if dimension_y == 0:
        dimension_y = 1
    dimension_z = int(np_around(edge_z / target_spacing))
    if dimension_z == 0:
        dimension_z = 1
    dimensions = [dimension_x, dimension_y, dimension_z]
    spacing_x = edge_x / dimension_x
    spacing_y = edge_y / dimension_y
    spacing_z = edge_z / dimension_z
    spacing = [spacing_x, spacing_y, spacing_z]
    self.print_terminal(f"dimensions: {dimensions}")
    self.print_terminal(f"spacing: {spacing}")
    # Create model as instance of Loop GeologicalModel with limits given by origin and maximum.
    # Keep rescale=True (default) for performance and precision.
    # THIS SHOULD BE CHANGED IN FUTURE TO BETTER DEAL WITH IRREGULARLY DISTRIBUTED INPUT DATA.
    # * ``interpolatortype`` - we can either use a PiecewiseLinearInterpolator ``PLI``, a FiniteDifferenceInterpolator ``FDI`` or a radial basis interpolator ``surfe``
    # * ``nelements - int`` is the how many elements are used to discretize the resulting solution
    # * ``buffer - float`` buffer percentage around the model area
    # * ``solver`` - the algorithm to solve the least squares problem e.g. ``lu`` for lower upper decomposition, ``cg`` for conjugate gradient, ``pyamg`` for an algorithmic multigrid solver
    # * ``damp - bool`` - whether to add a small number to the diagonal of the interpolation matrix for discrete interpolators - this can help speed up the solver and makes the solution more stable for some interpolators
    self.print_terminal("-> create model...")
    tic(parent=self)
    model = GeologicalModel(origin, maximum)
    toc(parent=self)
    # Link the input data dataframe to the model.
    self.print_terminal("-> set_model_data...")
    tic(parent=self)
    model.set_model_data(all_input_data_df)
    toc(parent=self)
    # Add a foliation to the model
    self.print_terminal("-> create_and_add_foliation...")
    tic(parent=self)
    # interpolator_type can be 'PLI', 'FDI' or 'surfe'
    model.create_and_add_foliation(
        "strati_0",
        interpolator_type=options_dict["method"],
        nelements=(dimensions[0] * dimensions[1] * dimensions[2]),
    )
    # In version 1.1+ the implicit function representing a geological feature does not have to be solved to generate the model object.
    # The scalar field is solved on demand when the geological features are evaluated. This means that parts of the geological model
    # can be modified and only the older (features lower in the feature list) are updated.
    # All features in the model can be updated with model.update(verbose=True).
    # model.update(verbose=True)  # This will solve the implicit function for all features in the model and provide a progress bar -- causes crash
    # A GeologicalFeature can be extracted from the model either by name...
    # my_feature = model[feature_name_value]  # useful?
    # A regular grid inside the model bounding box can be retrieved in the following way:
    # - nsteps defines how many points in x, y and z
    # - shuffle defines whether the points should be ordered by axis x, y, z (False?) or random (True?).
    # - rescale defines whether the returned points should be in model coordinates or real world coordinates.
    # Set calculation grid resolution. Default resolution is set as to obtain a model close to 10000 cells.
    # FOR THE FUTURE: anisotropic resolution?
    # rescale is True by default
    regular_grid = model.regular_grid(nsteps=dimensions, shuffle=False, rescale=False)
    toc(parent=self)
    # Evaluate scalar field.#
    self.print_terminal("-> evaluate_feature_value...")
    tic(parent=self)
    scalar_field = model.evaluate_feature_value("strati_0", regular_grid, scale=False)
    scalar_field = scalar_field.reshape((dimension_x, dimension_y, dimension_z))
    # OLD ----------------
    # VTK image data is ordered (z,y,x) in memory, while the Loop Structural output
    # Numpy array is ordered as regular_grid, so (x,y,-z). See explanations on VTK here:
    # https://discourse.vtk.org/t/numpy-tensor-to-vtkimagedata/5154/3
    # https://discourse.vtk.org/t/the-direction-of-vtkimagedata-make-something-wrong/4997
    # scalar_field = scalar_field[:, :, ::-1]
    # scalar_field = np_flip(scalar_field, 2)
    # OLD ----------------
    # NEW ----------------
    # It looks like that the Numpy output from LoopStructural now is
    # ordered as (x,y,z), so inverting the 'z' is no more required.
    # NEW ----------------
    scalar_field = scalar_field.transpose(2, 1, 0)
    scalar_field = scalar_field.ravel()  # flatten returns a copy
    # Evaluate scalar field gradient.
    # print("-> evaluate_feature_gradient...")
    # scalar_field_gradient = model.evaluate_feature_gradient("strati_0", regular_grid, scale=False)
    toc(parent=self)
    # Create deepcopy of the Mesh3D entity dictionary.
    self.print_terminal("-> create Voxet...")
    tic(parent=self)
    voxet_dict = deepcopy(self.mesh3d_coll.entity_dict)
    # Get output Voxet name.
    model_name = input_text_dialog(
        title="Implicit Modelling - LoopStructural algorithms",
        label="Name of the output Voxet",
        default_text="Loop_model",
    )
    if model_name is None:
        model_name = "Loop_model"
    # print(model_name)
    voxet_dict["name"] = model_name
    voxet_dict["topology"] = "Voxet"
    voxet_dict["properties_names"] = ["strati_0"]
    voxet_dict["properties_components"] = [1]
    # Create new instance of Voxet() class
    voxet_dict["vtk_obj"] = Voxet()

    # Calculate origin in aligned space (cell centers)
    aligned_origin = [
        origin_x + spacing_x / 2,
        origin_y + spacing_y / 2,
        origin_z + spacing_z / 2,
    ]

    # If OBB alignment was used, transform Voxet back to world space
    if use_obb_alignment:
        from numpy import array as np_array
        from vtk import vtkMatrix3x3

        angle = obb_info["angle"]
        center = obb_info["center"]

        # Create the inverse rotation matrix (from local to world)
        # R_to_world = [[cos(angle), -sin(angle), 0], [sin(angle), cos(angle), 0], [0, 0, 1]]
        c, s = np_cos(angle), np_sin(angle)

        # Transform the origin from aligned space to world space
        origin_xy = np_array([aligned_origin[0], aligned_origin[1]])
        R_to_world_2d = np_array([[c, -s], [s, c]])
        origin_world_xy = (R_to_world_2d @ origin_xy) + center

        world_origin = [
            origin_world_xy[0],
            origin_world_xy[1],
            aligned_origin[2],  # Z unchanged
        ]

        # Set the direction matrix for the Voxet (3x3 rotation matrix)
        direction_matrix = vtkMatrix3x3()
        direction_matrix.SetElement(0, 0, c)
        direction_matrix.SetElement(0, 1, -s)
        direction_matrix.SetElement(0, 2, 0)
        direction_matrix.SetElement(1, 0, s)
        direction_matrix.SetElement(1, 1, c)
        direction_matrix.SetElement(1, 2, 0)
        direction_matrix.SetElement(2, 0, 0)
        direction_matrix.SetElement(2, 1, 0)
        direction_matrix.SetElement(2, 2, 1)

        voxet_dict["vtk_obj"].origin = world_origin
        voxet_dict["vtk_obj"].direction_matrix = direction_matrix
        # Store world_origin for surface transformation later
        voxet_world_origin = world_origin
        self.print_terminal(f"-> Voxet transformed to OBB orientation")
    else:
        voxet_dict["vtk_obj"].origin = aligned_origin
        voxet_world_origin = None

    voxet_dict["vtk_obj"].dimensions = dimensions
    voxet_dict["vtk_obj"].spacing = spacing
    # print(voxet_dict)
    toc(parent=self)
    # Pass calculated values of the LoopStructural model to the Voxet, as scalar fields
    self.print_terminal("-> populate Voxet...")
    tic(parent=self)
    voxet_dict["vtk_obj"].set_point_data(
        data_key="strati_0", attribute_matrix=scalar_field
    )
    # Create new entity in mesh3d_coll from the populated voxet dictionary
    if voxet_dict["vtk_obj"].points_number > 0:
        self.mesh3d_coll.add_entity_from_dict(voxet_dict)
    else:
        self.print_terminal(" -- empty object -- ")
        return
    voxet_dict["vtk_obj"].Modified()
    toc(parent=self)
    # Extract isosurfaces with vtkFlyingEdges3D. Documentation in:
    # https://vtk.org/doc/nightly/html/classvtkFlyingEdges3D.html
    # https://python.hotexamples.com/examples/vtk/-/vtkFlyingEdges3D/python-vtkflyingedges3d-function-examples.html
    self.print_terminal("-> extract isosurfaces...")
    tic(parent=self)
    for value in all_input_data_df["val"].dropna().unique():
        value = float(value)
        voxet_dict["vtk_obj"].GetPointData().SetActiveScalars("strati_0")
        self.print_terminal(f"-> extract iso-surface at value = {value}")
        # Get metadata of first geological feature at this level
        role = self.geol_coll.legend_df.loc[
            self.geol_coll.legend_df["Level"] == value, "role"
        ].values[0]
        feature = self.geol_coll.legend_df.loc[
            self.geol_coll.legend_df["Level"] == value, "feature"
        ].values[0]
        scenario = self.geol_coll.legend_df.loc[
            self.geol_coll.legend_df["Level"] == value, "scenario"
        ].values[0]
        # Iso-surface algorithm
        iso_surface = vtkContourFilter()
        # iso_surface = vtkFlyingEdges3D()
        # iso_surface = vtkMarchingCubes()
        iso_surface.SetInputData(voxet_dict["vtk_obj"])
        iso_surface.ComputeScalarsOn()
        iso_surface.ComputeGradientsOn()
        iso_surface.SetArrayComponent(0)
        iso_surface.GenerateTrianglesOn()
        iso_surface.UseScalarTreeOn()
        iso_surface.SetValue(0, value)
        iso_surface.Update()
        # Create new TriSurf and populate with iso-surface
        surf_dict = deepcopy(self.geol_coll.entity_dict)
        surf_dict["name"] = feature + "_from_" + model_name
        surf_dict["topology"] = "TriSurf"
        surf_dict["role"] = role
        surf_dict["feature"] = feature
        surf_dict["scenario"] = scenario
        surf_dict["vtk_obj"] = TriSurf()
        surf_dict["vtk_obj"].ShallowCopy(iso_surface.GetOutput())

        # vtkContourFilter does NOT apply the direction matrix to its output,
        # so we need to manually transform the isosurface from aligned space to OBB world space
        if use_obb_alignment:
            surf_dict["vtk_obj"] = transform_vtk_to_obb(
                surf_dict["vtk_obj"], obb_info, voxet_world_origin
            )
            self.print_terminal(f"-> iso-surface transformed to OBB coordinate system")

        surf_dict["vtk_obj"].Modified()
        if isinstance(surf_dict["vtk_obj"].points, np_ndarray):
            if len(surf_dict["vtk_obj"].points) > 0:
                # Add entity to geological collection only if it is not empty
                self.geol_coll.add_entity_from_dict(surf_dict)
                self.print_terminal(
                    f"-> iso-surface at value = {value} has been created"
                )
            else:
                self.print_terminal(" -- empty object -- ")
    toc(parent=self)
    self.print_terminal("Loop interpolation completed.")


@freeze_gui_onoff
def surface_smoothing(
    self, mode=0, convergence_value=1, boundary_smoothing=False, edge_smoothing=False
):
    """Smoothing tools adjust the positions of points to reduce the noise content in the surface."""
    self.print_terminal("Surface Smoothing: reduce the noise of the surface")
    if self.shown_table != "tabGeology":
        self.print_terminal(" -- Only geological objects can be modified -- ")
        return
    # Check if some vtkPolyData is selected
    if not self.selected_uids:
        self.print_terminal("No input data selected.")
        return
    else:
        # Deep copy list of selected uids needed otherwise problems can arise if the main geology table is deseselcted while the dataframe is being built
        input_uids = deepcopy(self.selected_uids)
    for uid in input_uids:
        if isinstance(self.geol_coll.get_uid_vtk_obj(uid), TriSurf):
            smoother = vtkSmoothPolyDataFilter()
            smoother.SetInputData(self.geol_coll.get_uid_vtk_obj(uid))
            if convergence_value is None:
                convergence_value = 1
            smoother.SetConvergence(float(convergence_value))
            smoother.SetBoundarySmoothing(boundary_smoothing)
            smoother.SetFeatureEdgeSmoothing(edge_smoothing)
            smoother.Update()
            if mode:
                return smoother.GetOutput()
            else:
                # Create deepcopy of the geological entity dictionary.
                surf_dict = deepcopy(self.geol_coll.entity_dict)
                surf_dict["name"] = self.geol_coll.get_uid_name(uid) + "_smoothed"
                surf_dict["feature"] = self.geol_coll.get_uid_feature(uid)
                surf_dict["scenario"] = self.geol_coll.get_uid_scenario(uid)
                surf_dict["role"] = self.geol_coll.get_uid_role(uid)
                surf_dict["topology"] = "TriSurf"
                surf_dict["vtk_obj"] = TriSurf()
                surf_dict["vtk_obj"].ShallowCopy(smoother.GetOutput())
                surf_dict["vtk_obj"].Modified()

                if surf_dict["vtk_obj"].points_number > 0:
                    self.geol_coll.add_entity_from_dict(surf_dict)
                else:
                    self.print_terminal(" -- empty object -- ")

        else:
            self.print_terminal(" -- Error input type: only TriSurf type -- ")
            return
    # Create deepcopy of the geological entity dictionary.
    # surf_dict = deepcopy(self.geol_coll.entity_dict)
    # input_dict = {'name': ['TriSurf name: ', self.geol_coll.get_uid_name(input_uids[0]) + '_smooth'], 'role': ['Role: ', self.parent.geol_coll.valid_roles], 'feature': ['Feature: ', self.geol_coll.get_uid_feature(input_uids[0])], 'scenario': ['Scenario: ', self.geol_coll.get_uid_scenario(input_uids[0])]}
    # surf_dict_updt = multiple_input_dialog(title='Surface smoothing', input_dict=input_dict)
    # Check if the output of the widget is empty or not. If the Cancel button was clicked, the tool quits
    # if surf_dict_updt is None:
    #     return
    # Getting the values that have been typed by the user through the multiple input widget
    # for key in surf_dict_updt:
    #     surf_dict[key] = surf_dict_updt[key]
    # surf_dict['topology'] = 'TriSurf'
    # surf_dict['vtk_obj'] = TriSurf()
    # Create a new instance of the interpolation class
    # smoother = vtkSmoothPolyDataFilter()
    # smoother.SetInputData(self.geol_coll.get_uid_vtk_obj(input_uids[0]))
    # Ask for the Convergence value (smaller numbers result in more smoothing iterations).
    # convergence_value = input_one_value_dialog(title='Surface smoothing parameters', label='Convergence Value (small values result in more smoothing)', default_value=1)
    # if convergence_value is None:
    #     convergence_value = 1
    # smoother.SetConvergence(convergence_value)
    # Ask for BoundarySmoothing (smoothing of vertices on the boundary of the mesh) and FeatureEdgeSmoothing
    # (smoothing along sharp interior edges).
    # boundary_smoothing = input_text_dialog(title='Surface smoothing parameters', label='Boundary Smoothing (ON/OFF)', default_text='OFF')
    # if boundary_smoothing is None:
    #     pass
    # elif boundary_smoothing == 'ON' or boundary_smoothing == 'on':
    #     smoother.SetBoundarySmoothing(True)
    # elif boundary_smoothing == 'OFF' or boundary_smoothing == 'off':
    #     smoother.SetBoundarySmoothing(False)
    # edge_smooth_switch = input_text_dialog(title='Surface smoothing parameters', label='Feature Edge Smoothing (ON/OFF)', default_text='OFF')
    # if edge_smooth_switch is None:
    #     pass
    # elif edge_smooth_switch == 'ON' or edge_smooth_switch == 'on':
    #     smoother.SetBoundarySmoothing(True)
    # elif edge_smooth_switch == 'OFF' or edge_smooth_switch == 'off':
    #     smoother.SetFeatureEdgeSmoothing(False)
    # smoother.Update()
    # ShallowCopy is the way to copy the new interpolated surface into the TriSurf instance created at the beginning
    # surf_dict['vtk_obj'].ShallowCopy(smoother.GetOutput())
    # surf_dict['vtk_obj'].Modified()
    # Add new entity from surf_dict. Function add_entity_from_dict creates a new uid
    # if surf_dict['vtk_obj'].points_number > 0:
    #     self.geol_coll.add_entity_from_dict(surf_dict)
    # else:
    #     print(" -- empty object -- ")


@freeze_gui_onoff
def linear_extrusion(self):
    """vtkLinearExtrusionFilter sweeps the generating primitives along a straight line path. This tool is here
    used to create fault surfaces from faults traces."""
    self.print_terminal(
        "Simple extrusion: create surface by projecting target linear object along a straight line path"
    )
    if self.shown_table != "tabGeology":
        self.print_terminal(" -- Only geological objects can be projected -- ")
        return
    # Check if some vtkPolyData is selected
    if not self.selected_uids:
        self.print_terminal("No input data selected.")
        return
    else:
        # Deep copy list of selected uids needed otherwise problems can arise if the main geology table is deselected while the dataframe is being built
        input_uids = deepcopy(self.selected_uids)
    for uid in input_uids:
        if isinstance(self.geol_coll.get_uid_vtk_obj(uid), PolyLine) or isinstance(
            self.geol_coll.get_uid_vtk_obj(uid), XsPolyLine
        ):
            pass
        else:
            self.print_terminal(
                " -- Error input type: only PolyLine and XsPolyLine type -- "
            )
            return
    surf_dict = _build_extrusion_output_dict(
        self=self,
        input_uid=input_uids[0],
        title="Simple Extrusion",
        default_suffix="_extruded",
    )
    if surf_dict is None:
        return
    extrusion_parameters = _ask_linear_extrusion_parameters(
        self=self, title="Simple Extrusion"
    )
    if extrusion_parameters is None:
        return
    trend, plunge, vertical_extrusion = extrusion_parameters
    total_extrusion = vertical_extrusion["top"] - vertical_extrusion["bottom"]
    linear_extrusion = vtkLinearExtrusionFilter()
    linear_extrusion.CappingOn()  # yes or no?
    linear_extrusion.SetExtrusionTypeToVectorExtrusion()
    x_vector, y_vector, z_vector = _get_linear_extrusion_vector(trend, plunge)
    linear_extrusion.SetVector(
        x_vector, y_vector, z_vector
    )  # double,double,double format
    linear_extrusion.SetScaleFactor(total_extrusion)  # double format
    linear_extrusion.SetInputData(self.geol_coll.get_uid_vtk_obj(input_uids[0]))
    linear_extrusion.Update()

    #  The output of vtkLinearExtrusionFilter() are triangle strips we convert them to triangles with vtkTriangleFilter
    triangle_filt = vtkTriangleFilter()
    triangle_filt.SetInputConnection(linear_extrusion.GetOutputPort())
    triangle_filt.Update()

    #  translate the plane using the xyz vector with intensity = negative extrusion value.
    translate = vtkTransform()
    translate.Translate(
        x_vector * vertical_extrusion["bottom"],
        y_vector * vertical_extrusion["bottom"],
        z_vector * vertical_extrusion["bottom"],
    )

    transform_filter = vtkTransformPolyDataFilter()
    transform_filter.SetTransform(translate)
    transform_filter.SetInputConnection(triangle_filt.GetOutputPort())
    transform_filter.Update()

    out_polydata = transform_filter.GetOutput()
    # ShallowCopy is the way to copy the new interpolated surface into the TriSurf instance created at the beginning
    surf_dict["vtk_obj"].ShallowCopy(out_polydata)
    surf_dict["vtk_obj"].Modified()
    # Add new entity from surf_dict. Function add_entity_from_dict creates a new uid
    if surf_dict["vtk_obj"].points_number > 0:
        self.geol_coll.add_entity_from_dict(surf_dict)
    else:
        self.print_terminal(" -- empty object -- ")


@freeze_gui_onoff
def enhanced_linear_extrusion(self):
    """Create a sampled extrusion surface with intermediate profiles."""
    self.print_terminal(
        "Extrusion with densification: create a surface from one polyline with internal sampled extrusion lines"
    )
    if self.shown_table != "tabGeology":
        self.print_terminal(" -- Only geological objects can be projected -- ")
        return
    if not self.selected_uids:
        self.print_terminal("No input data selected.")
        return

    input_uids = deepcopy(self.selected_uids)
    if len(input_uids) != 1:
        self.print_terminal(" -- Select a single PolyLine or XsPolyLine -- ")
        return

    input_obj = self.geol_coll.get_uid_vtk_obj(input_uids[0])
    if not isinstance(input_obj, (PolyLine, XsPolyLine)):
        self.print_terminal(
            " -- Error input type: only PolyLine and XsPolyLine type -- "
        )
        return

    surf_dict = _build_extrusion_output_dict(
        self=self,
        input_uid=input_uids[0],
        title="Extrusion with Densification",
        default_suffix="_enhanced_extruded",
    )
    if surf_dict is None:
        return

    extrusion_parameters = _ask_linear_extrusion_parameters(
        self=self, title="Extrusion with Densification"
    )
    if extrusion_parameters is None:
        return
    trend, plunge, vertical_extrusion = extrusion_parameters

    sample_lines = input_one_value_dialog(
        title="Extrusion with Densification",
        label="Internal sample lines",
        default_value=10,
    )
    if sample_lines is None:
        sample_lines = 10
    sample_lines = max(1, int(round(sample_lines)))

    extrusion_vector = _get_linear_extrusion_vector(trend, plunge)
    output_surface = _build_sampled_extrusion_surface(
        source_line=input_obj,
        extrusion_vector=extrusion_vector,
        bottom_limit=vertical_extrusion["bottom"],
        top_limit=vertical_extrusion["top"],
        sample_lines=sample_lines,
    )
    if output_surface is None or output_surface.points_number == 0:
        self.print_terminal(" -- empty object -- ")
        return

    surf_dict["vtk_obj"].ShallowCopy(output_surface)
    surf_dict["vtk_obj"].Modified()
    self.geol_coll.add_entity_from_dict(surf_dict)


@freeze_gui_onoff
def decimation_pro_resampling(self):
    """Decimation reduces the number of triangles in a triangle mesh while maintaining a faithful approximation to
    the original mesh."""
    self.print_terminal(
        "Decimation Pro: resample target surface and reduce number of triangles of the mesh"
    )
    if self.shown_table != "tabGeology":
        self.print_terminal(" -- Only geological objects can be resampled -- ")
        return
    # Check if some vtkPolyData is selected
    if not self.selected_uids:
        self.print_terminal("No input data selected.")
        return
    else:
        # Deep copy list of selected uids needed otherwise problems can arise if the main geology table is deseselcted while the dataframe is being built
        input_uids = deepcopy(self.selected_uids)
    for uid in input_uids:
        if isinstance(self.geol_coll.get_uid_vtk_obj(uid), TriSurf):
            pass
        else:
            self.print_terminal(" -- Error input type: only TriSurf type -- ")
            return
    # Create deepcopy of the geological entity dictionary.
    surf_dict = deepcopy(self.geol_coll.entity_dict)
    surf_dict["name"] = self.geol_coll.get_uid_name(input_uids[0]) + "_decimated"
    surf_dict["feature"] = self.geol_coll.get_uid_feature(input_uids[0])
    surf_dict["scenario"] = self.geol_coll.get_uid_scenario(input_uids[0])
    surf_dict["role"] = self.geol_coll.get_uid_role(input_uids[0])
    surf_dict["topology"] = "TriSurf"
    surf_dict["vtk_obj"] = TriSurf()
    # Create a new instance of the decimation class
    deci = vtkDecimatePro()
    deci.SetInputData(self.geol_coll.get_uid_vtk_obj(input_uids[0]))
    # Target Reduction value. Specify the desired reduction in the total number of polygons (e.g., when
    # Reduction is set to 0.9, this filter will try to reduce the data set to 10% of its original size).
    tar_reduct = input_one_value_dialog(
        title="Decimation Resampling parameters",
        label="Target Reduction Value",
        default_value=0.5,
    )
    if tar_reduct is None:
        tar_reduct = 0.5
    deci.SetTargetReduction(tar_reduct)
    # Preserve Topology switch. Turn on/off whether to preserve the topology of the original mesh.
    preserve_topology = input_text_dialog(
        title="Decimation Resampling parameters",
        label="Preserve Topology (ON/OFF)",
        default_text="ON",
    )
    if preserve_topology is None:
        pass
    elif preserve_topology == "ON" or preserve_topology == "on":
        deci.PreserveTopologyOn()
    elif preserve_topology == "OFF" or preserve_topology == "off":
        deci.PreserveTopologyOff()
    # Boundary Vertex Deletion switch. Turn on/off the deletion of vertices on the boundary of a mesh.
    bound_vert_del = input_text_dialog(
        title="Decimation Resampling parameters",
        label="Boundary Vertex Deletion (ON/OFF)",
        default_text="OFF",
    )
    if bound_vert_del is None:
        pass
    elif bound_vert_del == "ON" or bound_vert_del == "on":
        deci.BoundaryVertexDeletionOn()
    elif bound_vert_del == "OFF" or bound_vert_del == "off":
        deci.BoundaryVertexDeletionOff()
    # Splitting switch. Turn on/off the splitting of the mesh at corners, along edges, at non-manifold points, or
    # anywhere else a split is required.
    splitting = input_text_dialog(
        title="Decimation Resampling parameters",
        label="Splitting (ON to preserve original topology/OFF)",
        default_text="ON",
    )
    if splitting is None:
        pass
    elif splitting == "ON" or splitting == "on":
        deci.SplittingOn()
    elif splitting == "OFF" or splitting == "off":
        deci.SplittingOff()
    deci.Update()
    # ShallowCopy is the way to copy the new interpolated surface into the TriSurf instance created at the beginning
    surf_dict["vtk_obj"].ShallowCopy(deci.GetOutput())
    surf_dict["vtk_obj"].Modified()
    # Add new entity from surf_dict. Function add_entity_from_dict creates a new uid
    if surf_dict["vtk_obj"].points_number > 0:
        self.geol_coll.add_entity_from_dict(surf_dict)
    else:
        self.print_terminal(" -- empty object -- ")


@freeze_gui_onoff
def decimation_quadric_resampling(self):
    """Decimation reduces the number of triangles in a triangle mesh while maintaining a faithful approximation to
    the original mesh."""
    self.print_terminal(
        "Decimation Quadric: resample target surface and reduce number of triangles of the mesh"
    )
    if self.shown_table != "tabGeology":
        self.print_terminal(" -- Only geological objects can be resampled -- ")
        return
    # Check if some vtkPolyData is selected
    if not self.selected_uids:
        self.print_terminal("No input data selected.")
        return
    else:
        # Deep copy list of selected uids needed otherwise problems can arise if the main geology table is deseselcted while the dataframe is being built
        input_uids = deepcopy(self.selected_uids)
    for uid in input_uids:
        if isinstance(self.geol_coll.get_uid_vtk_obj(uid), TriSurf):
            pass
        else:
            self.print_terminal(" -- Error input type: only TriSurf type -- ")
            return
    # Create deepcopy of the geological entity dictionary.
    surf_dict = deepcopy(self.geol_coll.entity_dict)
    surf_dict["name"] = self.geol_coll.get_uid_name(input_uids[0]) + "_decimated"
    surf_dict["feature"] = self.geol_coll.get_uid_feature(input_uids[0])
    surf_dict["scenario"] = self.geol_coll.get_uid_scenario(input_uids[0])
    surf_dict["role"] = self.geol_coll.get_uid_role(input_uids[0])
    surf_dict["topology"] = "TriSurf"
    surf_dict["vtk_obj"] = TriSurf()
    # Create a new instance of the decimation class
    deci = vtkQuadricDecimation()
    deci.SetInputData(self.geol_coll.get_uid_vtk_obj(input_uids[0]))
    # Target Reduction value. Specify the desired reduction in the total number of polygons (e.g., when
    # Target Reduction is set to 0.9, this filter will try to reduce the data set to 10% of its original size).
    tar_reduct = input_one_value_dialog(
        title="Decimation Resampling parameters",
        label="Target Reduction Value",
        default_value=0.5,
    )
    if tar_reduct is None:
        tar_reduct = "0.5"
    deci.SetTargetReduction(tar_reduct)
    deci.Update()
    # ShallowCopy is the way to copy the new interpolated surface into the TriSurf instance created at the beginning
    surf_dict["vtk_obj"].ShallowCopy(deci.GetOutput())
    surf_dict["vtk_obj"].Modified()
    # Add new entity from surf_dict. Function add_entity_from_dict creates a new uid
    if surf_dict["vtk_obj"].points_number > 0:
        self.geol_coll.add_entity_from_dict(surf_dict)
    else:
        self.print_terminal(" -- empty object -- ")


@freeze_gui_onoff
def subdivision_resampling(self, mode=0, type="linear", n_subd=2):
    """Different types of subdivisions. Subdivides a triangular, polygonal surface; four new triangles are created for each triangle of the polygonal surface.:

    1. vtkLinearSubdivisionFilter (shape preserving)
    2. vtkButterflySubdivisionFilter  (not shape preserving)
    3. vtkLoopSubdivisionFilter (not shape preserving)"""
    self.print_terminal(
        "Subdivision resampling: resample target surface and increase number of triangles of the mesh"
    )
    if self.shown_table != "tabGeology":
        self.print_terminal(" -- Only geological objects can be resampled -- ")
        return
    # Check if some vtkPolyData is selected
    if not self.selected_uids:
        self.print_terminal("No input data selected.")
        return
    else:
        # Deep copy list of selected uids needed otherwise problems can arise if the main geology table is
        # deseselcted while the dataframe is being built
        input_uids = deepcopy(self.selected_uids)
    for uid in input_uids:
        if isinstance(self.geol_coll.get_uid_vtk_obj(uid), TriSurf):
            if type == "linear":
                subdiv_filter = vtkLinearSubdivisionFilter()
            elif type == "butterfly":
                subdiv_filter = vtkButterflySubdivisionFilter()
            elif type == "loop":
                subdiv_filter = vtkLoopSubdivisionFilter()
            # Create a new instance of the decimation class

            subdiv_filter.SetInputData(self.geol_coll.get_uid_vtk_obj(uid))
            subdiv_filter.SetNumberOfSubdivisions(int(n_subd))
            subdiv_filter.Update()
            # ShallowCopy is the way to copy the new interpolated surface into the
            #    TriSurf instance created at the beginning

            if mode:
                return subdiv_filter.GetOutput()
            else:
                # Add new entity from surf_dict. Function add_entity_from_dict creates a new uid
                # Create deepcopy of the geological entity dictionary.
                surf_dict = deepcopy(self.geol_coll.entity_dict)
                surf_dict["name"] = self.geol_coll.get_uid_name(uid) + "_subdivided"
                surf_dict["feature"] = self.geol_coll.get_uid_feature(uid)
                surf_dict["scenario"] = self.geol_coll.get_uid_scenario(uid)
                surf_dict["role"] = self.geol_coll.get_uid_role(uid)
                surf_dict["topology"] = "TriSurf"
                surf_dict["vtk_obj"] = TriSurf()
                surf_dict["vtk_obj"].ShallowCopy(subdiv_filter.GetOutput())
                surf_dict["vtk_obj"].Modified()

                if surf_dict["vtk_obj"].points_number > 0:
                    self.geol_coll.add_entity_from_dict(surf_dict)
                else:
                    self.print_terminal(" -- empty object -- ")
        else:
            self.print_terminal(" -- Error input type: only TriSurf type -- ")
            return


def xsection_intersection_polyline_parts(vtk_obj=None, vtk_plane=None):
    """Return cleaned polyline parts from cutting a polydata object with an XSection plane."""
    if vtk_obj is None or vtk_plane is None:
        return []

    cutter = vtkCutter()
    cutter.SetCutFunction(vtk_plane)
    cutter.SetInputData(vtk_obj)
    cutter.Update()

    cutter_clean = vtkCleanPolyData()
    cutter_clean.ConvertLinesToPointsOff()
    cutter_clean.ConvertPolysToLinesOff()
    cutter_clean.ConvertStripsToPolysOff()
    cutter_clean.SetTolerance(0.0)
    cutter_clean.SetInputConnection(cutter.GetOutputPort())
    cutter_clean.Update()

    cutter_clean_strips = vtkStripper()
    cutter_clean_strips.JoinContiguousSegmentsOn()
    cutter_clean_strips.SetInputConnection(cutter_clean.GetOutputPort())
    cutter_clean_strips.Update()

    cutter_clean_strips_clean = vtkCleanPolyData()
    cutter_clean_strips_clean.ConvertLinesToPointsOff()
    cutter_clean_strips_clean.ConvertPolysToLinesOff()
    cutter_clean_strips_clean.ConvertStripsToPolysOff()
    cutter_clean_strips_clean.SetTolerance(0.0)
    cutter_clean_strips_clean.SetInputConnection(cutter_clean_strips.GetOutputPort())
    cutter_clean_strips_clean.Update()

    cutter_clean_strips_clean_triangle = vtkTriangleFilter()
    cutter_clean_strips_clean_triangle.SetInputConnection(
        cutter_clean_strips_clean.GetOutputPort()
    )
    cutter_clean_strips_clean_triangle.Update()
    if cutter_clean_strips_clean_triangle.GetOutput().GetNumberOfPoints() <= 0:
        return []

    connectivity = vtkPolyDataConnectivityFilter()
    connectivity.SetInputConnection(cutter_clean_strips_clean_triangle.GetOutputPort())
    connectivity.SetExtractionModeToAllRegions()
    connectivity.Update()
    n_regions = connectivity.GetNumberOfExtractedRegions()
    connectivity.SetExtractionModeToSpecifiedRegions()
    connectivity.Update()

    out_parts = []
    for region in range(n_regions):
        connectivity.InitializeSpecifiedRegionList()
        connectivity.AddSpecifiedRegion(region)
        connectivity.Update()

        connectivity_clean = vtkCleanPolyData()
        connectivity_clean.SetInputConnection(connectivity.GetOutputPort())
        connectivity_clean.Update()
        if connectivity_clean.GetOutput().GetNumberOfPoints() <= 0:
            continue

        part = vtkPolyData()
        part.DeepCopy(connectivity_clean.GetOutput())
        out_parts.append(part)
    return out_parts


@freeze_gui_onoff
def intersection_xs(self):
    """vtkCutter is a filter to cut through data using any subclass of vtkImplicitFunction.
    HOW TO USE: select one or more Geological objects, DOMs or 3D Meshes (Source data), then function asks for XSection
    (input data) for the filter."""
    self.print_terminal(
        "Intersection with XSection: intersect Geological entities, 3D Meshes and DEM & DOMs."
    )
    # Check if some vtkPolyData is selected
    if not self.selected_uids:
        self.print_terminal("No input data selected.")
        return
    else:
        # Deep copy list of selected uids needed otherwise problems can arise if the
        # main geology table is deseselcted while the dataframe is being built
        input_uids = deepcopy(self.selected_uids)

    # Input selection dialog"
    xsect_names = input_checkbox_dialog(
        title="Intersection XSection",
        label="Choose XSections to intersect",
        choice_list=self.xsect_coll.get_names,
    )
    if xsect_names is None:
        return
    # xsect_uids = []
    for sec_name in xsect_names:  # this is redundant
        xsect_uid = self.xsect_coll.df.loc[
            self.xsect_coll.df["name"] == sec_name, "uid"
        ].values[0]
        postfix = f"_int_{sec_name}"
        if self.shown_table in ["tabGeology", "tabFluids", "tabBackgrounds"]:
            source_coll = getattr(
                self,
                {
                    "tabGeology": "geol_coll",
                    "tabFluids": "fluid_coll",
                    "tabBackgrounds": "backgrnd_coll",
                }[self.shown_table],
            )
            for uid in input_uids:
                if source_coll.get_uid_topology(uid) in [
                    "PolyLine",
                    "XsPolyLine",
                ]:
                    # Intersection for PolyLine and XsPolyLine.
                    if source_coll.get_uid_x_section(uid) != xsect_uid:
                        # cutter
                        cutter = vtkCutter()
                        cutter.SetCutFunction(
                            self.xsect_coll.get_uid_vtk_plane(xsect_uid)
                        )
                        cutter.SetInputData(source_coll.get_uid_vtk_obj(uid))
                        cutter.Update()
                        if cutter.GetOutput().GetNumberOfPoints() > 0:
                            # Create new dict for the new XsVertexSet

                            obj_dict = deepcopy(source_coll.entity_dict)
                            obj_dict["parent_uid"] = xsect_uid
                            obj_dict["topology"] = "XsVertexSet"
                            obj_dict["vtk_obj"] = XsVertexSet(
                                x_section_uid=xsect_uid, parent=self
                            )
                            obj_dict["name"] = (
                                f"{source_coll.get_uid_name(uid)}{postfix}"
                            )
                            obj_dict["role"] = source_coll.get_uid_role(uid)
                            obj_dict["feature"] = source_coll.get_uid_feature(uid)
                            obj_dict["scenario"] = source_coll.get_uid_scenario(uid)
                            obj_dict["properties_names"] = (
                                source_coll.get_uid_properties_names(uid)
                            )
                            obj_dict["properties_components"] = (
                                source_coll.get_uid_properties_components(uid)
                            )
                            obj_dict["vtk_obj"].DeepCopy(cutter.GetOutput())
                            for data_key in obj_dict["vtk_obj"].point_data_keys:
                                if not data_key in obj_dict["properties_names"]:
                                    obj_dict["vtk_obj"].remove_point_data(data_key)
                            source_coll.add_entity_from_dict(obj_dict)
                        else:
                            self.print_terminal(" -- empty object from cutter -- ")
                    else:
                        self.print_terminal(
                            " -- no intersection of XsPolyLine with its own XSection -- "
                        )
                elif source_coll.get_uid_topology(uid) == "TriSurf":
                    line_parts = xsection_intersection_polyline_parts(
                        vtk_obj=source_coll.get_uid_vtk_obj(uid),
                        vtk_plane=self.xsect_coll.get_uid_vtk_plane(xsect_uid),
                    )
                    if not line_parts:
                        self.print_terminal(
                            " -- empty object from cutter_clean_strips_clean_triangle -- "
                        )
                        continue
                    for line_part in line_parts:
                        # Create new dict for the new XsPolyLine
                        obj_dict = deepcopy(source_coll.entity_dict)
                        obj_dict["parent_uid"] = xsect_uid
                        obj_dict["topology"] = "XsPolyLine"
                        obj_dict["vtk_obj"] = XsPolyLine(
                            x_section_uid=xsect_uid, parent=self
                        )
                        obj_dict["name"] = (
                            f"{source_coll.get_uid_name(uid)}{postfix}"
                        )
                        obj_dict["role"] = source_coll.get_uid_role(uid)
                        obj_dict["feature"] = source_coll.get_uid_feature(uid)
                        obj_dict["scenario"] = source_coll.get_uid_scenario(uid)
                        obj_dict["properties_names"] = (
                            source_coll.get_uid_properties_names(uid)
                        )
                        obj_dict["properties_components"] = (
                            source_coll.get_uid_properties_components(uid)
                        )
                        obj_dict["vtk_obj"].DeepCopy(line_part)
                        for data_key in obj_dict["vtk_obj"].point_data_keys:
                            if not data_key in obj_dict["properties_names"]:
                                obj_dict["vtk_obj"].remove_point_data(data_key)
                        source_coll.add_entity_from_dict(obj_dict)
        elif self.shown_table == "tabMeshes":
            for uid in input_uids:
                if self.mesh3d_coll.get_uid_mesh3d_type(uid) == "Voxet":
                    # Get cutter - a polydata slice cut across the voxet.
                    cutter = vtkCutter()
                    cutter.SetCutFunction(self.xsect_coll.get_uid_vtk_plane(xsect_uid))
                    cutter.SetInputData(self.mesh3d_coll.get_uid_vtk_obj(uid))
                    cutter.Update()
                    if cutter.GetOutput().GetNumberOfPoints() > 0:
                        cutter.GetOutput().GetPointData().SetActiveScalars(
                            self.mesh3d_coll.get_uid_properties_names(uid)[0]
                        )
                        cutter_bounds = np_float64(cutter.GetOutput().GetBounds())
                        dim_Z = self.mesh3d_coll.get_uid_vtk_obj(uid).W_n
                        spacing_Z = self.mesh3d_coll.get_uid_vtk_obj(uid).W_step
                        if spacing_Z < 0:
                            spacing_Z *= -1
                        cutter_n_points = cutter.GetOutput().GetNumberOfPoints()
                        dim_W = int(cutter_n_points / dim_Z)
                        spacing_W = np_sqrt(
                            (cutter_bounds[1] - cutter_bounds[0]) ** 2
                            + (cutter_bounds[3] - cutter_bounds[2]) ** 2
                        ) / (dim_W - 1)
                        strike = self.xsect_coll.get_uid_strike(xsect_uid)
                        # The direction matrix is a 3x3 transformation matrix supporting scaling and rotation.
                        # (double  	e00,
                        # double  	e01,
                        # double  	e02,
                        # double  	e10,
                        # double  	e11,
                        # double  	e12,
                        # double  	e20,
                        # double  	e21,
                        # double  	e22)
                        if strike <= 90:
                            origin = [
                                cutter_bounds[0],
                                cutter_bounds[2],
                                cutter_bounds[4],
                            ]
                            direction_matrix = [
                                np_sin(strike * np_pi / 180),
                                0,
                                -(np_cos(strike * np_pi / 180)),
                                np_cos(strike * np_pi / 180),
                                0,
                                np_sin(strike * np_pi / 180),
                                0,
                                1,
                                0,
                            ]
                        elif strike <= 180:
                            origin = [
                                cutter_bounds[1],
                                cutter_bounds[2],
                                cutter_bounds[4],
                            ]
                            direction_matrix = [
                                -(np_sin(strike * np_pi / 180)),
                                0,
                                -(np_cos(strike * np_pi / 180)),
                                -(np_cos(strike * np_pi / 180)),
                                0,
                                np_sin(strike * np_pi / 180),
                                0,
                                1,
                                0,
                            ]
                        elif strike <= 270:
                            origin = [
                                cutter_bounds[0],
                                cutter_bounds[2],
                                cutter_bounds[4],
                            ]
                            direction_matrix = [
                                -(np_sin(strike * np_pi / 180)),
                                0,
                                -(np_cos(strike * np_pi / 180)),
                                -(np_cos(strike * np_pi / 180)),
                                0,
                                np_sin(strike * np_pi / 180),
                                0,
                                1,
                                0,
                            ]
                        else:
                            origin = [
                                cutter_bounds[1],
                                cutter_bounds[2],
                                cutter_bounds[4],
                            ]
                            direction_matrix = [
                                np_sin(strike * np_pi / 180),
                                0,
                                -(np_cos(strike * np_pi / 180)),
                                np_cos(strike * np_pi / 180),
                                0,
                                np_sin(strike * np_pi / 180),
                                0,
                                1,
                                0,
                            ]
                        # Create vtkImageData with the geometry to fit data from cutter
                        probe_image = vtkImageData()
                        probe_image.SetOrigin(origin)
                        probe_image.SetSpacing([spacing_W, spacing_Z, 0.0])
                        probe_image.SetDimensions([dim_W, dim_Z, 1])
                        probe_image.SetDirectionMatrix(direction_matrix)
                        probe_n_points = probe_image.GetNumberOfPoints()
                        # scipy.interpolate.griddata: get point coordinates from cutter.GetOutput() + strati_0 values +
                        # calculate point coordinates for probe_image, the final regular grid. Then, execute griddata
                        XYZ_cutter = numpy_support.vtk_to_numpy(
                            cutter.GetOutput().GetPoints().GetData()
                        )
                        values = numpy_support.vtk_to_numpy(
                            cutter.GetOutput().GetPointData().GetArray(0)
                        ).reshape((dim_Z * dim_W,))
                        XYZ_probe = np_zeros((probe_n_points, 3))
                        for point in range(probe_n_points):
                            XYZ_probe[point, :] = probe_image.GetPoint(point)
                        regular_values = sp_griddata(
                            points=XYZ_cutter,
                            values=values,
                            xi=XYZ_probe,
                            method="nearest",
                        )
                        # regular_values = sp_griddata(points=XYZ_cutter, values=values, xi=XYZ_probe, method='linear')
                        # regular_values = sp_griddata(points=XYZ_cutter, values=values, xi=XYZ_probe, method='linear', rescale=True)
                        # Pass values from griddata interpolation to probe_image
                        probe_image.GetPointData().AddArray(
                            numpy_support.numpy_to_vtk(regular_values)
                        )
                        probe_image.GetPointData().GetArray(0).SetName(
                            self.mesh3d_coll.get_uid_properties_names(uid)[0]
                        )
                        # Create new dict for the new XsVoxet
                        obj_dict = deepcopy(self.mesh3d_coll.entity_dict)
                        obj_dict["name"] = (
                            f"{self.mesh3d_coll.get_uid_name(uid)}{postfix}"
                        )
                        obj_dict["topology"] = "XsVoxet"
                        obj_dict["properties_names"] = (
                            self.mesh3d_coll.get_uid_properties_names(uid)
                        )
                        obj_dict["properties_components"] = (
                            self.mesh3d_coll.get_uid_properties_components(uid)
                        )
                        obj_dict["parent_uid"] = xsect_uid
                        obj_dict["vtk_obj"] = XsVoxet(
                            x_section_uid=xsect_uid, parent=self
                        )
                        obj_dict["vtk_obj"].ShallowCopy(probe_image)
                        if obj_dict["vtk_obj"].points_number > 0:
                            self.mesh3d_coll.add_entity_from_dict(obj_dict)
                        else:
                            self.print_terminal(" -- empty object -- ")
                    else:
                        self.print_terminal(" -- empty object -- ")
        elif self.shown_table == "tabDOMs":
            for uid in input_uids:
                if self.dom_coll.get_uid_topology(uid) == "DEM":
                    # cutter
                    cutter = vtkCutter()
                    cutter.SetCutFunction(self.xsect_coll.get_uid_vtk_plane(xsect_uid))
                    cutter.SetInputData(self.dom_coll.get_uid_vtk_obj(uid))
                    cutter.Update()
                    # Create new dict for the new DomXs
                    obj_dict = deepcopy(self.dom_coll.entity_dict)
                    obj_dict["name"] = f"{self.dom_coll.get_uid_name(uid)}{postfix}"
                    obj_dict["topology"] = "DomXs"
                    obj_dict["properties_names"] = (
                        self.dom_coll.get_uid_properties_names(uid)
                    )
                    obj_dict["properties_components"] = (
                        self.dom_coll.get_uid_properties_components(uid)
                    )
                    obj_dict["parent_uid"] = xsect_uid
                    obj_dict["vtk_obj"] = XsPolyLine(
                        x_section_uid=xsect_uid, parent=self
                    )
                    obj_dict["vtk_obj"].DeepCopy(cutter.GetOutput())
                    self.print_terminal(f"obj_dict['vtk_obj']:\n{obj_dict['vtk_obj']}")
                    if obj_dict["vtk_obj"].points_number > 0:
                        for data_key in obj_dict["vtk_obj"].point_data_keys:
                            if not data_key in obj_dict["properties_names"]:
                                obj_dict["vtk_obj"].remove_point_data(data_key)
                        self.dom_coll.add_entity_from_dict(obj_dict)
                    else:
                        self.print_terminal(" -- empty object -- ")
        else:
            self.print_terminal(
                " -- Only Geological objects, 3D Meshes and DEM & DOMs can be intersected with XSection -- "
            )


@freeze_gui_onoff
def project_2_dem(self):
    """vtkProjectedTerrainPath projects an input polyline onto a terrain image.
    HOW TO USE: at the moment, as vtkProjectedTerrainPath takes vtkImageData as input, we need to import
    DEM file also as MapImage (--> as vtkImageData) and to use this entity as source data for the
    projection"""
    # self.print_terminal("Vertical Projection: project target lines onto a terrain image")
    valid_tables = {
        "tabGeology": "geol_coll",
        "tabFluids": "fluid_coll",
        "tabBackgrounds": "backgrnd_coll",
        "tabWells": "well_coll",
    }
    if self.shown_table not in valid_tables:
        self.print_terminal(
            " -- Only geological objects and wells can be projected -- "
        )
        return
    source_coll = getattr(self, valid_tables[self.shown_table])
    is_well_projection = self.shown_table == "tabWells"
    # Check if some vtkPolyData is selected
    if not self.selected_uids:
        self.print_terminal("No input data selected.")
        return
    else:
        input_uids = deepcopy(self.selected_uids)
    # for uid in input_uids:
    #     if isinstance(self.geol_coll.get_uid_vtk_obj(uid), PolyLine):
    #         pass
    #     else:
    #         print(" -- Error input type: only PolyLine type -- ")
    #         return
    # Ask if the tool replaces the input entities, or if they shall be preserved
    replace_on_off = options_dialog(
        title="Project to Surface",
        message="Replace Original Entities?",
        yes_role="Yes",
        no_role="No",
        reject_role=None,
    )
    if replace_on_off is None:
        return
    # Ask for the DOM (/DEM), source of the projection
    dom_list_uids = self.dom_coll.get_uids
    dom_list_names = []
    for uid in dom_list_uids:
        dom_list_names.append(self.dom_coll.get_uid_name(uid))
    dom_name = input_combo_dialog(
        title="Project to Surface",
        label="Input surface for projection",
        choice_list=dom_list_names,
    )
    if dom_name is None:
        return
    dom_uid = self.dom_coll.df.loc[self.dom_coll.df["name"] == dom_name, "uid"].values[
        0
    ]
    project_linked_objects = False
    linked_uids_by_well = {}
    total_linked_objects = 0
    updated_uids_by_coll = {}

    def _register_updated_uid(collection, uid_value):
        """Track metadata updates by collection."""
        if collection not in updated_uids_by_coll:
            updated_uids_by_coll[collection] = []
        updated_uids_by_coll[collection].append(uid_value)

    def _get_well_reference_xyz(well_vtk):
        """Return the best available XYZ reference for a well head."""
        field_keys = list(well_vtk.get_field_data_keys())
        if "pmarker_head" in field_keys:
            try:
                head_xyz = np_array(
                    well_vtk.get_field_data("pmarker_head"), dtype=np_float64
                ).reshape(-1, 3)[0]
                if head_xyz[0] == head_xyz[0] and head_xyz[1] == head_xyz[1]:
                    return head_xyz
            except Exception:
                pass

        points = getattr(well_vtk, "points", None)
        if points is None or len(points) == 0:
            return None

        try:
            ref_xyz = np_array(points[0], dtype=np_float64).reshape(3)
        except Exception:
            return None

        if ref_xyz[0] != ref_xyz[0] or ref_xyz[1] != ref_xyz[1]:
            return None
        return ref_xyz

    def _get_linked_child_uids_by_well(well_uids):
        """Collect GFB entities linked to wells through parent_uid."""
        linked_map = {}
        for well_uid in well_uids:
            well_children = {}
            for collection in [self.geol_coll, self.fluid_coll, self.backgrnd_coll]:
                child_uids = collection.df.loc[
                    collection.df["parent_uid"] == well_uid, "uid"
                ].tolist()
                well_children[collection] = child_uids
            linked_map[well_uid] = well_children
        return linked_map

    def _translate_gfb_linked_entities(source_well_uid, target_parent_uid, delta_z):
        """Translate well-linked GFB entities by the same vertical offset used for the well."""
        well_children = linked_uids_by_well.get(source_well_uid, {})
        for collection, child_uids in well_children.items():
            for child_uid in child_uids:
                shifted_vtk = collection.get_uid_vtk_obj(child_uid).deep_copy()
                if (
                    not hasattr(shifted_vtk, "points_number")
                    or shifted_vtk.points_number <= 0
                ):
                    prgs_bar.add_one()
                    continue

                shifted_points = shifted_vtk.points.copy()
                shifted_points[:, 2] = shifted_points[:, 2] + delta_z
                shifted_vtk.points = shifted_points
                shifted_vtk.Modified()

                if replace_on_off == 1:
                    child_dict = deepcopy(collection.entity_dict)
                    child_dict["uid"] = None
                    child_dict["name"] = (
                        f"{collection.get_uid_name(child_uid)}_proj_DEM"
                    )
                    child_dict["scenario"] = collection.get_uid_scenario(child_uid)
                    child_dict["topology"] = collection.get_uid_topology(child_uid)
                    child_dict["role"] = collection.get_uid_role(child_uid)
                    child_dict["feature"] = collection.get_uid_feature(child_uid)
                    child_dict["properties_names"] = (
                        collection.get_uid_properties_names(child_uid)
                    )
                    child_dict["properties_components"] = (
                        collection.get_uid_properties_components(child_uid)
                    )
                    child_dict["parent_uid"] = target_parent_uid
                    child_dict["vtk_obj"] = shifted_vtk
                    collection.add_entity_from_dict(child_dict)
                else:
                    collection.replace_vtk(uid=child_uid, vtk_object=shifted_vtk)
                    collection.set_uid_name(
                        uid=child_uid,
                        name=f"{collection.get_uid_name(child_uid)}_proj_DEM",
                    )
                    _register_updated_uid(collection, child_uid)
                prgs_bar.add_one()

    if is_well_projection:
        linked_choice = options_dialog(
            title="Project well-linked objects",
            message=(
                "Do you want to translate also geology, fluids, and background "
                "objects linked to the selected well(s)?"
            ),
            yes_role="Yes",
            no_role="No",
            reject_role="Cancel",
        )
        if linked_choice in [-1, 2]:
            return
        project_linked_objects = linked_choice == 0
        if project_linked_objects:
            linked_uids_by_well = _get_linked_child_uids_by_well(input_uids)
            total_linked_objects = sum(
                len(child_uids)
                for well_children in linked_uids_by_well.values()
                for child_uids in well_children.values()
            )
            if total_linked_objects == 0:
                self.print_terminal(
                    "No geology, fluids, or background objects linked to the selected well(s)."
                )
    #     print("dom_uid ", dom_uid)
    #     Convert DEM (vtkStructuredGrid) in vtkImageData to perform the projection with vtkProjectedTerrainPath
    #     dem_to_image = vtkDEMReader()
    #     dem_to_image.SetInputData(self.dom_coll.get_uid_vtk_obj(dom_uid))
    #     dem_to_image.Update()
    #     print("dem_to_image ", dem_to_image)
    #     print("dem_to_image.GetOutput() ", dem_to_image.GetOutput())
    #     Ask for the MapImage, source of the projection
    #     image_list_uids = self.image_coll.get_uids()
    #     image_list_names = []
    #     for uid in image_list_uids:
    #         image_list_names.append(self.image_coll.get_uid_name(uid))
    #     img_name = input_combo_dialog(title='Project to Surface', label='Input surface for projection', choice_list=image_list_names)
    #     if img_name is None:
    #         return
    #     img_uid = self.image_coll.df.loc[self.image_coll.df['name'] == img_name, 'uid'].values[0]
    # ----- some check is needed here. Check if the chosen image is a 2D map with elevation values -----
    prgs_bar = progress_dialog(
        max_value=len(input_uids) + total_linked_objects,
        title_txt="Input dataframe",
        label_txt="Projecting data to DEM...",
        cancel_txt=None,
        parent=self,
    )

    for uid in input_uids:
        # Determine which entity to project
        if replace_on_off == 1:  # No - first create a copy, then project only the copy
            # Create a copy of the original entity (not projected)
            obj_dict = deepcopy(source_coll.entity_dict)
            obj_dict["uid"] = None  # Will generate new uid
            obj_dict["name"] = f"{source_coll.get_uid_name(uid)}_proj_DEM"
            obj_dict["scenario"] = source_coll.get_uid_scenario(uid)
            obj_dict["topology"] = source_coll.get_uid_topology(uid)
            obj_dict["properties_names"] = source_coll.get_uid_properties_names(uid)
            obj_dict["properties_components"] = (
                source_coll.get_uid_properties_components(uid)
            )
            if not is_well_projection:
                obj_dict["feature"] = source_coll.get_uid_feature(uid)
                obj_dict["role"] = source_coll.get_uid_role(uid)
            else:
                row_idx = source_coll.df[source_coll.df["uid"] == uid].index[0]
                obj_dict["properties_types"] = deepcopy(
                    source_coll.df.at[row_idx, "properties_types"]
                )
                obj_dict["markers"] = deepcopy(source_coll.df.at[row_idx, "markers"])

            # Create VTK object and copy geometry from original
            if is_well_projection:
                obj_dict["vtk_obj"] = source_coll.get_uid_vtk_obj(uid).deep_copy()
            elif isinstance(source_coll.get_uid_vtk_obj(uid), PolyLine):
                obj_dict["vtk_obj"] = PolyLine()
            elif isinstance(source_coll.get_uid_vtk_obj(uid), Attitude):
                obj_dict["vtk_obj"] = Attitude()
            elif isinstance(source_coll.get_uid_vtk_obj(uid), VertexSet):
                obj_dict["vtk_obj"] = VertexSet()

            if not is_well_projection:
                obj_dict["vtk_obj"].DeepCopy(source_coll.get_uid_vtk_obj(uid))

            # Add the copy to collection
            if obj_dict["vtk_obj"].points_number > 0:
                new_uid = source_coll.add_entity_from_dict(obj_dict)
                uid_to_project = new_uid
            else:
                self.print_terminal(" -- empty object -- ")
                prgs_bar.add_one()
                continue
        else:  # Yes - project original entity directly
            uid_to_project = uid

        # Now project the target entity (either original or the new copy)
        if is_well_projection:
            source_well = source_coll.get_uid_vtk_obj(uid_to_project)
            if (
                not hasattr(source_well, "points_number")
                or source_well.points_number <= 0
            ):
                self.print_terminal(
                    f" -- well {source_coll.get_uid_name(uid_to_project)} has no trace points -- "
                )
                prgs_bar.add_one()
                continue

            head_xyz = _get_well_reference_xyz(source_well)
            if head_xyz is None:
                self.print_terminal(
                    f" -- well {source_coll.get_uid_name(uid_to_project)} has no valid head/trace XY for DEM projection -- "
                )
                prgs_bar.add_one()
                continue

            head_z = head_xyz[2]
            if head_z != head_z:
                first_trace_z = np_float64(source_well.points[0][2])
                head_z = first_trace_z if first_trace_z == first_trace_z else 0.0

            head_probe = VertexSet()
            head_probe.points = np_array([head_xyz], dtype=np_float64)
            head_probe.auto_cells()

            projection = vtkPointInterpolator2D()
            projection.SetInputData(head_probe)
            projection.SetSourceData(self.dom_coll.get_uid_vtk_obj(dom_uid))
            projection.SetKernel(vtkVoronoiKernel())
            projection.SetNullPointsStrategyToClosestPoint()
            projection.SetZArrayName("elevation")
            projection.Update()

            projected_probe = VertexSet()
            projected_probe.DeepCopy(projection.GetOutput())
            if projected_probe.points_number == 0:
                self.print_terminal(" -- empty object after projection -- ")
                prgs_bar.add_one()
                continue
            elevation = np_array(
                projected_probe.get_point_data("elevation"), dtype=np_float64
            ).reshape(-1)
            if elevation.size == 0:
                self.print_terminal(
                    " -- DEM elevation not available for projected well head -- "
                )
                prgs_bar.add_one()
                continue
            target_head_z = np_float64(elevation[0])
            if target_head_z != target_head_z:
                self.print_terminal(
                    " -- DEM returned an invalid elevation for well head -- "
                )
                prgs_bar.add_one()
                continue
            delta_z = target_head_z - head_z

            projected_obj = source_well.deep_copy()
            new_points = projected_obj.points.copy()
            new_points[:, 2] = new_points[:, 2] + delta_z
            projected_obj.points = new_points

            field_keys = list(projected_obj.get_field_data_keys())
            for field_key in field_keys:
                is_position_key = field_key == "pmarker_head" or field_key.startswith(
                    "pmarker_"
                )
                if not is_position_key and field_key.startswith("p"):
                    is_position_key = (
                        field_key not in ["pname", "pMD"]
                        and field_key[1:] in field_keys
                    )
                if not is_position_key:
                    continue
                try:
                    field_xyz = np_array(
                        projected_obj.get_field_data(field_key), dtype=np_float64
                    ).reshape(-1, 3)
                except (TypeError, ValueError):
                    continue
                field_xyz[:, 2] = field_xyz[:, 2] + delta_z
                if field_key in list(projected_obj.get_field_data_keys()):
                    projected_obj.GetFieldData().RemoveArray(field_key)
                projected_obj.set_field_data(name=field_key, data=field_xyz)

            if "pmarker_head" in list(projected_obj.get_field_data_keys()):
                projected_obj.GetFieldData().RemoveArray("pmarker_head")
            projected_obj.set_field_data(
                name="pmarker_head",
                data=np_array(
                    [[head_xyz[0], head_xyz[1], target_head_z]], dtype=np_float64
                ),
            )
            projected_obj.Modified()
        else:
            projection = vtkPointInterpolator2D()
            projection.SetInputData(source_coll.get_uid_vtk_obj(uid_to_project))
            projection.SetSourceData(self.dom_coll.get_uid_vtk_obj(dom_uid))
            projection.SetKernel(vtkVoronoiKernel())
            projection.SetNullPointsStrategyToClosestPoint()
            projection.SetZArrayName("elevation")
            projection.Update()

            # Create temporary object to hold projected geometry
            projected_obj = None
            if isinstance(source_coll.get_uid_vtk_obj(uid_to_project), PolyLine):
                projected_obj = PolyLine()
            elif isinstance(source_coll.get_uid_vtk_obj(uid_to_project), Attitude):
                projected_obj = Attitude()
            elif isinstance(source_coll.get_uid_vtk_obj(uid_to_project), VertexSet):
                projected_obj = VertexSet()

            if projected_obj is None:
                self.print_terminal(
                    f" -- Unknown object type for uid {uid_to_project} -- "
                )
                prgs_bar.add_one()
                continue

            # Apply projection - use DeepCopy to ensure complete copy of geometry
            projected_obj.DeepCopy(projection.GetOutput())
            # Update Z coordinates with elevation data - recreate points array to ensure VTK recognizes the change
            elevation = projected_obj.get_point_data("elevation")
            new_points = projected_obj.points.copy()
            new_points[:, 2] = elevation
            projected_obj.points = new_points
            # Force update of internal VTK structures
            projected_obj.Modified()

        if projected_obj.points_number == 0:
            self.print_terminal(" -- empty object after projection -- ")
            prgs_bar.add_one()
            continue

        # Update the entity with projected geometry
        # Note: replace_vtk already emits geom_modified signal
        if is_well_projection:
            source_coll.set_uid_vtk_obj(uid=uid_to_project, vtk_obj=projected_obj)
            self.signals.geom_modified.emit([uid_to_project], source_coll)
        else:
            source_coll.replace_vtk(uid=uid_to_project, vtk_object=projected_obj)

        # Update entity name
        if replace_on_off == 1:  # No - set name for new entity
            source_coll.set_uid_name(
                uid=uid_to_project, name=f"{source_coll.get_uid_name(uid)}_proj_DEM"
            )
        else:  # Yes - set name for original entity
            source_coll.set_uid_name(
                uid=uid_to_project, name=f"{source_coll.get_uid_name(uid)}_proj_DEM"
            )

        if is_well_projection:
            source_coll.attr_modified_update_legend_table()

        _register_updated_uid(source_coll, uid_to_project)

        if is_well_projection and project_linked_objects:
            _translate_gfb_linked_entities(
                source_well_uid=uid,
                target_parent_uid=uid_to_project,
                delta_z=delta_z,
            )

        prgs_bar.add_one()

    prgs_bar.close()

    # Emit metadata_modified signal for name changes (geom_modified already emitted by replace_vtk)
    for collection, collection_uids in updated_uids_by_coll.items():
        if collection_uids:
            self.signals.metadata_modified.emit(
                list(dict.fromkeys(collection_uids)), collection
            )

    # Force render in all views to ensure visual update
    from pzero.views.dock_window import DockWindow

    dock_windows = self.findChildren(DockWindow)
    for dock in dock_windows:
        if hasattr(dock, "canvas") and hasattr(dock.canvas, "plotter"):
            try:
                dock.canvas.plotter.render()
            except Exception:
                pass  # Ignore if render fails

    # Clear selection in all views after projection
    for dock in dock_windows:
        if hasattr(dock, "canvas") and hasattr(dock.canvas, "clear_selection"):
            dock.canvas.clear_selection()


@freeze_gui_onoff
def project_2_xs(self):
    """Projection of a copy of point/polyline geological entities to selected planar cross sections, along an axis specified with plunge/trend."""
    valid_tables = {
        "tabGeology": "geol_coll",
        "tabFluids": "fluid_coll",
        "tabBackgrounds": "backgrnd_coll",
        "tabWells": "well_coll",
    }
    if self.shown_table not in valid_tables:
        self.print_terminal(
            " -- Only geology, fluids, background, and well objects can be projected -- "
        )
        return
    source_coll = getattr(self, valid_tables[self.shown_table])
    is_well_projection = self.shown_table == "tabWells"
    self.print_terminal(
        "Projection to X-sections: when multiple sections are selected, the first is used as reference; non-parallel sections are discarded (tollerance: ±1°)."
    )
    if not self.selected_uids:
        self.print_terminal("No input data selected.")
        return
    # Deep copy list of selected uids needed otherwise problems can arise if the
    # main geology table is deselected while the dataframe is built.
    input_uids = deepcopy(self.selected_uids)
    # Select only supported topologies.
    valid_topologies = (
        ["PolyLine", "XsPolyLine"]
        if is_well_projection
        else [
            "VertexSet",
            "PolyLine",
            "XsVertexSet",
            "XsPolyLine",
        ]
    )
    input_uids_clean = deepcopy(input_uids)
    for uid in input_uids:
        if source_coll.get_uid_topology(uid) not in valid_topologies:
            input_uids_clean.remove(uid)
    input_uids = deepcopy(input_uids_clean)
    del input_uids_clean
    if not input_uids:
        self.print_terminal("No valid input data selected.")
        return

    def _clip_polyline_to_distance_band(polyline_obj, max_dist):
        """Clip a polyline to the band |signed_distance| <= max_dist using nodal property."""
        clipped = PolyLine()
        if (
            polyline_obj.GetNumberOfPoints() <= 0
            or polyline_obj.GetNumberOfLines() <= 0
        ):
            return clipped
        if "signed_distance" not in polyline_obj.point_data_keys:
            return clipped
        points = polyline_obj.points.astype(np_float64)
        signed_vals = polyline_obj.get_point_data("signed_distance").astype(np_float64)
        lines = polyline_obj.GetLines()
        id_list = vtkIdList()
        eps = 1e-12
        lines.InitTraversal()
        while lines.GetNextCell(id_list):
            n_ids = id_list.GetNumberOfIds()
            if n_ids < 2:
                continue
            for j in range(n_ids - 1):
                i0 = id_list.GetId(j)
                i1 = id_list.GetId(j + 1)
                p0 = points[i0]
                p1 = points[i1]
                s0 = signed_vals[i0]
                s1 = signed_vals[i1]
                ds = s1 - s0
                if np_abs(ds) < eps:
                    if np_abs(s0) <= max_dist:
                        t0 = 0.0
                        t1 = 1.0
                    else:
                        continue
                else:
                    ta = (-max_dist - s0) / ds
                    tb = (max_dist - s0) / ds
                    tmin = min(ta, tb)
                    tmax = max(ta, tb)
                    t0 = max(0.0, tmin)
                    t1 = min(1.0, tmax)
                    if t1 <= t0:
                        continue
                q0 = p0 + t0 * (p1 - p0)
                q1 = p0 + t1 * (p1 - p0)
                dq = q1 - q0
                if dq[0] * dq[0] + dq[1] * dq[1] + dq[2] * dq[2] < 1e-16:
                    continue
                id0 = clipped.GetNumberOfPoints()
                clipped.append_point(np_array(q0, dtype=np_float64))
                clipped.append_point(np_array(q1, dtype=np_float64))
                clipped.append_cell(np_array([id0, id0 + 1]))
        return clipped

    def _project_xyz_to_section(
        x_coords, y_coords, z_coords, section_origin, section_normal
    ):
        """Project XYZ coordinates to a section along the chosen projection axis."""
        ox, oy, oz = section_origin
        nx, ny, nz = section_normal
        t_vals = (
            nx * (ox - x_coords) + ny * (oy - y_coords) + nz * (oz - z_coords)
        ) / (nx * alpha + ny * beta + nz * gamma)
        return (
            (x_coords + alpha * t_vals).astype(np_float32),
            (y_coords + beta * t_vals).astype(np_float32),
            (z_coords + gamma * t_vals).astype(np_float32),
            t_vals,
        )

    def _project_xyz_matrix(xyz_matrix, section_origin, section_normal):
        """Project an Nx3 coordinate matrix to a section."""
        xyz_matrix = np_array(xyz_matrix, dtype=np_float64).reshape(-1, 3)
        proj_x, proj_y, proj_z, t_vals = _project_xyz_to_section(
            xyz_matrix[:, 0],
            xyz_matrix[:, 1],
            xyz_matrix[:, 2],
            section_origin,
            section_normal,
        )
        projected_xyz = xyz_matrix.copy()
        projected_xyz[:, 0] = proj_x
        projected_xyz[:, 1] = proj_y
        projected_xyz[:, 2] = proj_z
        return projected_xyz, t_vals

    # Multi-selection dialog as in intersection_xs.
    selected_xs_names = input_checkbox_dialog(
        title="Projection XSection",
        label="Choose XSections to project",
        choice_list=self.xsect_coll.get_names,
        return_selection_order=True,
        highlight_first_selection=True,
    )
    if selected_xs_names is None:
        return
    if not selected_xs_names:
        self.print_terminal("No XSection selected.")
        return

    selected_sections = []
    for section_name in selected_xs_names:
        section_uid = self.xsect_coll.df.loc[
            self.xsect_coll.df["name"] == section_name, "uid"
        ].values[0]
        selected_sections.append((section_name, section_uid))

    # Keep only sections parallel to the first selected one.
    ref_xs_name, ref_xs_uid = selected_sections[0]
    if len(selected_sections) > 1:
        self.print_terminal(f'Reference XSection: "{ref_xs_name}".')
    ref_strike = np_float64(self.xsect_coll.get_uid_strike(ref_xs_uid))
    ref_dip = np_float64(self.xsect_coll.get_uid_dip(ref_xs_uid))
    strike_tolerance = 1.0
    dip_tolerance = 1.0

    parallel_sections = []
    for section_name, section_uid in selected_sections:
        section_strike = np_float64(self.xsect_coll.get_uid_strike(section_uid))
        section_dip = np_float64(self.xsect_coll.get_uid_dip(section_uid))
        strike_delta = np_abs((section_strike - ref_strike + 180.0) % 360.0 - 180.0)
        same_strike = strike_delta <= strike_tolerance
        opposite_strike = np_abs(strike_delta - 180.0) <= strike_tolerance

        if same_strike:
            if np_abs(section_dip - ref_dip) <= dip_tolerance:
                parallel_sections.append((section_name, section_uid))
        elif opposite_strike:
            if (
                np_abs(ref_dip - 90.0) <= dip_tolerance
                and np_abs(section_dip - 90.0) <= dip_tolerance
            ):
                parallel_sections.append((section_name, section_uid))

    if not parallel_sections:
        self.print_terminal("No parallel XSections found.")
        return

    discarded_sections = len(selected_sections) - len(parallel_sections)

    # Parameters dialog without section selector.
    default_proj_trend = round((ref_strike + 90.0) % 360.0, 2)
    default_proj_plunge = round(90.0 - ref_dip, 2)
    input_dict = {
        "parallel_info": [
            "Parallel sections:",
            f"{len(parallel_sections)} sections out of {len(selected_sections)} are parallel and were accepted for projection.",
            "QLabel",
        ],
        "proj_plunge": ["Projection axis plunge: ", default_proj_plunge, "QLineEdit"],
        "proj_trend": ["Projection axis trend: ", default_proj_trend, "QLineEdit"],
        "dist_sec": ["Maximum distance from section: ", 0.0, "QLineEdit"],
        "filter_polyline_geometry": [
            "Polyline filter:",
            "Filter polyline geometry within max distance",
            "QCheckBox",
        ],
    }
    options_dict = general_input_dialog(
        title="Projection to XSection", input_dict=input_dict
    )
    if options_dict is None:
        return
    xs_dist = options_dict["dist_sec"]
    proj_plunge = np_float64(options_dict["proj_plunge"])
    proj_trend = np_float64(options_dict["proj_trend"])
    filter_polyline_geometry = options_dict["filter_polyline_geometry"] == "check"
    if xs_dist > 0 and filter_polyline_geometry:
        self.print_terminal(
            "Polyline geometry filtering is ON: only segments within max distance are projected."
        )
        if is_well_projection:
            self.print_terminal(
                "Well traces keep their full projected geometry; max distance is used only to decide whether the projected well is kept."
            )

    # Check for projection trend parallel to accepted cross-sections.
    for _, section_uid in parallel_sections:
        section_strike = np_float64(self.xsect_coll.get_uid_strike(section_uid))
        strike_delta = min(
            np_abs((proj_trend - section_strike + 180.0) % 360.0 - 180.0),
            np_abs(
                (proj_trend - ((section_strike + 180.0) % 360.0) + 180.0) % 360.0
                - 180.0
            ),
        )
        if strike_delta < 10.0:
            self.print_terminal(
                "Plunge too close to being parallel to XSection (angle < 10 deg)"
            )
            return

    # Calculate projection direction cosines.
    alpha = np_float64(
        np_sin(proj_trend * np_pi / 180.0) * np_cos(proj_plunge * np_pi / 180.0)
    )
    beta = np_float64(
        np_cos(proj_trend * np_pi / 180.0) * np_cos(proj_plunge * np_pi / 180.0)
    )
    gamma = np_float64(-np_sin(proj_plunge * np_pi / 180.0))

    def _project_gfb_entities(collection, entity_uids):
        """Project GFB entities to all accepted sections."""
        if not entity_uids:
            return
        for xs_name, xs_uid in parallel_sections:
            section_filter_query = (
                f'not (((topology == "XsVertexSet") or (topology == "XsPolyLine")) '
                f'and (parent_uid == "{xs_uid}"))'
            )
            section_input_uids = collection.filter_uids(
                query=section_filter_query, uids=entity_uids
            )
            section_input_uids_set = set(section_input_uids)
            section_input_uids = [
                uid for uid in entity_uids if uid in section_input_uids_set
            ]

            section_origin = (
                np_float64(self.xsect_coll.get_uid_origin_x(xs_uid)),
                np_float64(self.xsect_coll.get_uid_origin_y(xs_uid)),
                np_float64(self.xsect_coll.get_uid_origin_z(xs_uid)),
            )
            section_normal = (
                np_float64(self.xsect_coll.get_uid_normal_x(xs_uid)),
                np_float64(self.xsect_coll.get_uid_normal_y(xs_uid)),
                np_float64(self.xsect_coll.get_uid_normal_z(xs_uid)),
            )
            for uid in section_input_uids:
                source_topology = collection.get_uid_topology(uid)
                if source_topology not in [
                    "VertexSet",
                    "PolyLine",
                    "XsVertexSet",
                    "XsPolyLine",
                ]:
                    continue
                entity_dict = deepcopy(collection.entity_dict)
                entity_dict["name"] = collection.get_uid_name(uid) + "_prj_" + xs_name
                entity_dict["role"] = collection.get_uid_role(uid)
                entity_dict["feature"] = collection.get_uid_feature(uid)
                entity_dict["scenario"] = collection.get_uid_scenario(uid)
                entity_dict["properties_names"] = collection.get_uid_properties_names(
                    uid
                )
                entity_dict["properties_components"] = (
                    collection.get_uid_properties_components(uid)
                )
                entity_dict["parent_uid"] = xs_uid

                if source_topology in ["VertexSet", "XsVertexSet"]:
                    entity_dict["topology"] = "XsVertexSet"
                    out_vtk = XsVertexSet(x_section_uid=xs_uid, parent=self)
                    out_vtk.DeepCopy(collection.get_uid_vtk_obj(uid))
                else:
                    entity_dict["topology"] = "XsPolyLine"
                    out_vtk = XsPolyLine(x_section_uid=xs_uid, parent=self)
                    out_vtk.DeepCopy(collection.get_uid_vtk_obj(uid))

                proj_x, proj_y, proj_z, t_vals = _project_xyz_to_section(
                    out_vtk.points_X.astype(np_float64),
                    out_vtk.points_Y.astype(np_float64),
                    out_vtk.points_Z.astype(np_float64),
                    section_origin,
                    section_normal,
                )
                out_vtk.points_X[:] = proj_x
                out_vtk.points_Y[:] = proj_y
                out_vtk.points_Z[:] = proj_z
                out_vtk.set_point_data("distance", np_abs(t_vals))
                out_vtk.set_point_data("signed_distance", t_vals)

                if entity_dict["topology"] == "XsVertexSet":
                    if xs_dist <= 0:
                        entity_dict["vtk_obj"] = out_vtk
                        collection.add_entity_from_dict(entity_dict=entity_dict)
                    else:
                        thresh = vtkThresholdPoints()
                        thresh.SetInputData(out_vtk)
                        thresh.ThresholdByLower(xs_dist)
                        thresh.SetInputArrayToProcess(
                            0,
                            0,
                            0,
                            vtkDataObject().FIELD_ASSOCIATION_POINTS,
                            "distance",
                        )
                        thresh.Update()
                        thresholded = thresh.GetOutput()
                        if thresholded.GetNumberOfPoints() > 0:
                            out_vtk.DeepCopy(thresholded)
                            entity_dict["vtk_obj"] = out_vtk
                            collection.add_entity_from_dict(entity_dict=entity_dict)
                        else:
                            self.print_terminal(
                                f'No measure found for group {entity_dict["name"]}, try to extend the maximum distance'
                            )
                    continue

                polyline_for_parts = out_vtk
                if xs_dist > 0 and filter_polyline_geometry:
                    polyline_for_parts = _clip_polyline_to_distance_band(
                        out_vtk, xs_dist
                    )
                    if polyline_for_parts.GetNumberOfPoints() > 0:
                        clip_clean = vtkCleanPolyData()
                        clip_clean.ConvertLinesToPointsOff()
                        clip_clean.ConvertPolysToLinesOff()
                        clip_clean.ConvertStripsToPolysOff()
                        clip_clean.SetTolerance(0.0)
                        clip_clean.SetInputData(polyline_for_parts)
                        clip_clean.Update()
                        clip_strips = vtkStripper()
                        clip_strips.JoinContiguousSegmentsOn()
                        clip_strips.SetInputConnection(clip_clean.GetOutputPort())
                        clip_strips.Update()
                        merged_polyline = PolyLine()
                        merged_polyline.DeepCopy(clip_strips.GetOutput())
                        polyline_for_parts = merged_polyline

                polyline_parts = polyline_for_parts.split_parts()
                if polyline_parts is None:
                    polyline_parts = []
                if not polyline_parts and polyline_for_parts.GetNumberOfPoints() > 0:
                    polyline_parts = [polyline_for_parts.deep_copy()]
                for part in polyline_parts:
                    region_output = part
                    keep_region = region_output.GetNumberOfPoints() > 0
                    if xs_dist > 0 and keep_region and not filter_polyline_geometry:
                        keep_region = False
                        dist_vtk = region_output.GetPointData().GetArray("distance")
                        if dist_vtk and dist_vtk.GetNumberOfTuples() > 0:
                            dist_vals = numpy_support.vtk_to_numpy(dist_vtk)
                            if dist_vals.min() <= xs_dist:
                                keep_region = True
                        if not keep_region:
                            signed_vtk = region_output.GetPointData().GetArray(
                                "signed_distance"
                            )
                            if signed_vtk and signed_vtk.GetNumberOfTuples() > 0:
                                signed_vals = numpy_support.vtk_to_numpy(signed_vtk)
                                if (
                                    signed_vals.min() <= 0.0
                                    and signed_vals.max() >= 0.0
                                ):
                                    keep_region = True
                    if keep_region:
                        part_entity_dict = deepcopy(entity_dict)
                        part_entity_dict["uid"] = ""
                        part_entity_dict["vtk_obj"] = XsPolyLine(
                            x_section_uid=xs_uid, parent=self
                        )
                        part_entity_dict["vtk_obj"].DeepCopy(region_output)
                        for data_key in part_entity_dict["vtk_obj"].point_data_keys:
                            if data_key not in part_entity_dict["properties_names"]:
                                part_entity_dict["vtk_obj"].remove_point_data(data_key)
                        collection.add_entity_from_dict(entity_dict=part_entity_dict)

    def _project_well_entities(well_uids):
        """Project wells in well collection, preserving well-specific field data."""
        if not well_uids:
            return
        for xs_name, xs_uid in parallel_sections:
            section_filter_query = (
                f'not ((topology == "XsPolyLine") and (parent_uid == "{xs_uid}"))'
            )
            section_input_uids = self.well_coll.filter_uids(
                query=section_filter_query, uids=well_uids
            )
            section_input_uids_set = set(section_input_uids)
            section_input_uids = [
                uid for uid in well_uids if uid in section_input_uids_set
            ]

            section_origin = (
                np_float64(self.xsect_coll.get_uid_origin_x(xs_uid)),
                np_float64(self.xsect_coll.get_uid_origin_y(xs_uid)),
                np_float64(self.xsect_coll.get_uid_origin_z(xs_uid)),
            )
            section_normal = (
                np_float64(self.xsect_coll.get_uid_normal_x(xs_uid)),
                np_float64(self.xsect_coll.get_uid_normal_y(xs_uid)),
                np_float64(self.xsect_coll.get_uid_normal_z(xs_uid)),
            )
            for uid in section_input_uids:
                entity_dict = deepcopy(self.well_coll.entity_dict)
                entity_dict["name"] = (
                    self.well_coll.get_uid_name(uid) + "_prj_" + xs_name
                )
                entity_dict["scenario"] = self.well_coll.get_uid_scenario(uid)
                entity_dict["parent_uid"] = xs_uid
                entity_dict["topology"] = "XsPolyLine"
                entity_dict["properties_names"] = (
                    self.well_coll.get_uid_properties_names(uid)
                )
                entity_dict["properties_components"] = (
                    self.well_coll.get_uid_properties_components(uid)
                )
                row_idx = self.well_coll.df[self.well_coll.df["uid"] == uid].index[0]
                entity_dict["properties_types"] = deepcopy(
                    self.well_coll.df.at[row_idx, "properties_types"]
                )
                entity_dict["markers"] = deepcopy(
                    self.well_coll.df.at[row_idx, "markers"]
                )

                out_vtk = self.well_coll.get_uid_vtk_obj(uid).deep_copy()
                proj_x, proj_y, proj_z, t_vals = _project_xyz_to_section(
                    out_vtk.points_X.astype(np_float64),
                    out_vtk.points_Y.astype(np_float64),
                    out_vtk.points_Z.astype(np_float64),
                    section_origin,
                    section_normal,
                )
                out_vtk.points_X[:] = proj_x
                out_vtk.points_Y[:] = proj_y
                out_vtk.points_Z[:] = proj_z
                out_vtk.set_point_data("distance", np_abs(t_vals))
                out_vtk.set_point_data("signed_distance", t_vals)

                field_keys = list(out_vtk.get_field_data_keys())
                for field_key in field_keys:
                    is_position_key = (
                        field_key == "pmarker_head" or field_key.startswith("pmarker_")
                    )
                    if not is_position_key and field_key.startswith("p"):
                        is_position_key = (
                            field_key not in ["pname", "pMD"]
                            and field_key[1:] in field_keys
                        )
                    if not is_position_key:
                        continue
                    try:
                        field_xyz = np_array(
                            out_vtk.get_field_data(field_key), dtype=np_float64
                        ).reshape(-1, 3)
                    except (TypeError, ValueError):
                        continue
                    projected_field_xyz, _ = _project_xyz_matrix(
                        field_xyz, section_origin, section_normal
                    )
                    out_vtk.GetFieldData().RemoveArray(field_key)
                    out_vtk.set_field_data(name=field_key, data=projected_field_xyz)

                keep_well = out_vtk.GetNumberOfPoints() > 0
                if xs_dist > 0 and keep_well:
                    keep_well = False
                    if np_abs(t_vals).min() <= xs_dist:
                        keep_well = True
                    elif t_vals.min() <= 0.0 and t_vals.max() >= 0.0:
                        keep_well = True
                if keep_well:
                    entity_dict["vtk_obj"] = out_vtk
                    self.well_coll.add_entity_from_dict(entity_dict=entity_dict)
                else:
                    self.print_terminal(
                        f'No measure found for well {entity_dict["name"]}, try to extend the maximum distance'
                    )

    def _get_linked_child_uids(well_uids):
        """Collect entities linked to wells through parent_uid in GFB collections."""
        ordered_well_uids = list(dict.fromkeys([uid for uid in well_uids if uid]))
        linked_map = {}
        for collection in [self.geol_coll, self.fluid_coll, self.backgrnd_coll]:
            linked_uids = []
            for well_uid in ordered_well_uids:
                matches = collection.df.loc[
                    collection.df["parent_uid"] == well_uid, "uid"
                ].tolist()
                linked_uids.extend(matches)
            linked_map[collection] = list(dict.fromkeys(linked_uids))
        return linked_map

    if is_well_projection:
        linked_choice = options_dialog(
            title="Project well-linked objects",
            message=(
                "Do you want to project also geology, fluids, and background "
                "objects linked to the selected well(s)?"
            ),
            yes_role="Yes",
            no_role="No",
            reject_role="Cancel",
        )
        if linked_choice in [-1, 2]:
            return
        _project_well_entities(input_uids)
        if linked_choice == 0:
            linked_map = _get_linked_child_uids(input_uids)
            total_linked = sum(len(uids) for uids in linked_map.values())
            if total_linked == 0:
                self.print_terminal(
                    "No geology, fluids, or background objects linked to the selected well(s)."
                )
            for collection, linked_uids in linked_map.items():
                if linked_uids:
                    _project_gfb_entities(collection, linked_uids)
    else:
        _project_gfb_entities(source_coll, input_uids)

    if discarded_sections > 0:
        self.print_terminal(
            f"{discarded_sections} out of {len(selected_sections)} sections were discarded because they are not parallel to the reference x-section."
        )


@freeze_gui_onoff
def split_surf(self):
    """Split two surfaces. This should be integrated with intersection_xs in one function since is the same thing"""
    if self.shown_table != "tabGeology":
        self.print_terminal(" -- Only surface objects can be intersected -- ")
        return
    if not self.selected_uids:
        self.print_terminal("No input data selected.")
        return
    else:
        # Deep copy list of selected uids needed otherwise problems can arise if the main geology table
        # is deseselcted while the dataframe is being built
        # print(self.selected_uids_all())
        # 0. Define the reference surface and target surfaces
        # if input_uids[0] not in self.geol_coll.get_uids():
        #     ref_surf = self.dom_coll.get_uid_vtk_obj(input_uids[0])
        #     pld = pv_PolyData(ref_surf.points)
        #     pld.delaunay_2d(inplace=True)
        # else:
        scissor_surf = self.geol_coll.get_uid_vtk_obj(self.selected_uids[-1])

        for paper_uid in self.selected_uids[:-1]:  # for every target surface
            paper_surf = self.geol_coll.get_uid_vtk_obj(paper_uid)

            # cutter = vtkIntersectionPolyDataFilter()
            # cutter.SetInputDataObject(0, paper_surf)
            # cutter.SetInputDataObject(1, scissor_surf)

            temp_surf = pv_PolyData()
            temp_surf.ShallowCopy(paper_surf)
            line_intersection = PolyLine()
            intersection, intersect, _ = temp_surf.intersection(
                scissor_surf, split_first=True, split_second=False
            )
            line_intersection.ShallowCopy(intersection)
            paper_intersection = TriSurf()
            paper_intersection.ShallowCopy(intersect)
            # print(temp_surf.array_names)
            implicit_dist = temp_surf.compute_implicit_distance(scissor_surf)
            implicit_dist.set_active_scalars("implicit_distance")
            intersect = vtkClipPolyData()
            intersect.SetInputData(implicit_dist)
            intersect.GenerateClippedOutputOn()

            intersect.Update()

            appender = vtkAppendPolyData()

            # The parts are always 2 even if the surf is crossed more than once
            # (the implicit distance is calculated orthogonal to the ref. surface).
            # For multiple intersections the splitting will result in a multipart
            # object that can be further split using split_parts(). We can then
            # append each single part in a multipart object and assign
            # the RegionId property using connected_calc().
            parts = [intersect.GetOutput(), intersect.GetClippedOutput()]

            for part in parts:
                temp = TriSurf()
                temp.ShallowCopy(part)
                subparts = temp.split_parts()
                for subpart in subparts:
                    appender.AddInputData(subpart)

            appender.Update()

            final_obj = TriSurf()
            final_obj.DeepCopy(appender.GetOutput())

            obj_dict = deepcopy(self.geol_coll.entity_dict)

            obj_dict["uid"] = str(uuid4())

            obj_dict["topology"] = self.geol_coll.get_uid_topology(paper_uid)

            obj_dict["vtk_obj"] = final_obj

            obj_dict["name"] = self.geol_coll.get_uid_name(paper_uid) + "_split"

            obj_dict["role"] = self.geol_coll.get_uid_role(paper_uid)

            obj_dict["feature"] = self.geol_coll.get_uid_feature(paper_uid)

            obj_dict["scenario"] = self.geol_coll.get_uid_scenario(paper_uid)

            self.geol_coll.add_entity_from_dict(obj_dict)

            # Calculate connectivity for the splitted surface

            self.geol_coll.append_uid_property(
                uid=obj_dict["uid"], property_name="RegionId", property_components=1
            )

            self.geol_coll.get_uid_vtk_obj(obj_dict["uid"]).connected_calc()

            # Add line intersection
            obj_dict = deepcopy(self.geol_coll.entity_dict)

            obj_dict["uid"] = str(uuid4())

            obj_dict["topology"] = "PolyLine"

            obj_dict["vtk_obj"] = line_intersection

            obj_dict["name"] = self.geol_coll.get_uid_name(paper_uid) + "_line_int"

            obj_dict["role"] = self.geol_coll.get_uid_role(paper_uid)

            obj_dict["feature"] = self.geol_coll.get_uid_feature(paper_uid)

            obj_dict["scenario"] = self.geol_coll.get_uid_scenario(paper_uid)

            self.geol_coll.add_entity_from_dict(obj_dict)
            self.geol_coll.append_uid_property(
                uid=obj_dict["uid"], property_name="RegionId", property_components=1
            )
            self.geol_coll.get_uid_vtk_obj(obj_dict["uid"]).connected_calc()

            self.prop_legend.update_widget(self)

            del temp_surf
            del intersection

        # 1. Calculate the implicit distance of the target surface[1,2,3,4,..] from the reference surface[0]


@freeze_gui_onoff
def retopo(self, mode=0, dec_int=0.2, n_iter=40, rel_fac=0.1):
    """Function used to retopologize a given surface. This is useful in the case of
    semplifying irregular triangulated meshes for CAD exporting or aesthetic reasons.
    The function is a combonation of two filters:

    - vtkQuadraticDecimation
    - vtkSmoothPolyDataFilter

    For now the parameters (eg. SetTargetReduction, RelaxationFactor etc etc) are fixed but
    in the future it would be nicer to have an adaptive method (maybe using vtkMeshQuality?)
    """
    if self.shown_table != "tabGeology":
        self.print_terminal(" -- Only geological objects can be retopologized -- ")
        return
    if not self.selected_uids:
        self.print_terminal("No input data selected.")
        return
    else:
        # Deep copy list of selected uids needed otherwise problems can arise if the main geology table is deseselcted while the dataframe is being built
        input_uids = deepcopy(self.selected_uids)

        for uid in input_uids:
            if isinstance(self.geol_coll.get_uid_vtk_obj(uid), TriSurf):
                mesh = self.geol_coll.get_uid_vtk_obj(uid)
                dec = vtkQuadricDecimation()
                dec.SetInputData(mesh)
                # tr.SetSourceData(bord)
                dec.SetTargetReduction(float(dec_int))
                dec.VolumePreservationOn()
                dec.Update()

                smooth = vtkSmoothPolyDataFilter()
                smooth.SetInputConnection(dec.GetOutputPort())

                # smooth.SetInputData(surf)
                smooth.SetNumberOfIterations(int(n_iter))
                smooth.SetRelaxationFactor(float(rel_fac))
                smooth.BoundarySmoothingOn()
                smooth.FeatureEdgeSmoothingOn()
                smooth.Update()

                clean = vtkCleanPolyData()
                clean.SetInputConnection(smooth.GetOutputPort())
                clean.Update()

                if mode:
                    return clean.GetOutput()
                else:
                    # Create deepcopy of the geological entity dictionary.
                    surf_dict = deepcopy(self.geol_coll.entity_dict)
                    surf_dict["name"] = self.geol_coll.get_uid_name(uid) + "_retopo"
                    surf_dict["feature"] = self.geol_coll.get_uid_feature(uid)
                    surf_dict["scenario"] = self.geol_coll.get_uid_scenario(uid)
                    surf_dict["role"] = self.geol_coll.get_uid_role(uid)
                    surf_dict["topology"] = "TriSurf"
                    surf_dict["vtk_obj"] = TriSurf()
                    surf_dict["vtk_obj"].ShallowCopy(clean.GetOutput())
                    surf_dict["vtk_obj"].Modified()

                    if surf_dict["vtk_obj"].points_number > 0:
                        self.geol_coll.add_entity_from_dict(surf_dict)
                    else:
                        self.print_terminal(" -- empty object -- ")
            else:
                self.print_terminal(" -- Error input type: only TriSurf type -- ")
                return
