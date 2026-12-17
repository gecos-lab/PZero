"""CRS.py
PZero© Andrea Bistacchi"""

from numpy import column_stack as np_column_stack
from numpy import asarray as np_asarray
from numpy import (
    allclose as np_allclose,
    arctan2 as np_arctan2,
    array as np_array,
    cos as np_cos,
    cross as np_cross,
    deg2rad as np_deg2rad,
    diag as np_diag,
    eye as np_eye,
    float64 as np_float64,
    hypot as np_hypot,
    isfinite as np_isfinite,
    polyfit as np_polyfit,
    ptp as np_ptp,
    rad2deg as np_rad2deg,
    sign as np_sign,
    sin as np_sin,
    where as np_where,
    zeros as np_zeros,
)
from numpy.linalg import det as np_linalg_det
from numpy.linalg import norm as np_linalg_norm
from numpy.linalg import svd as np_linalg_svd
from pyproj import CRS, Transformer
from vtk import vtkImageData, vtkLandmarkTransform, vtkPoints
from vtkmodules.util.numpy_support import numpy_to_vtk, vtk_to_numpy
from vtkmodules.vtkFiltersGeneral import vtkTransformFilter

from pzero.helpers.helper_functions import (
    freeze_gui_onoff,
    freeze_gui_on,
    freeze_gui_off,
)
from pzero.helpers.import_crs import NO_CRS, _crs_authid, ask_crs, describe_crs


def CRS_show_project(self):
    """Print the current project CRS."""
    self.print_terminal(
        f"Project CRS: {describe_crs(getattr(self, 'project_crs_epsg', NO_CRS))}"
    )


def CRS_transform_uid_accurate(
    self, uid=None, collection=None, from_CRS=None, to_CRS=None
):
    """Function used to transform CRS of a single entity."""
    self.print_terminal(f"Transforming entity {uid} from {from_CRS} to {to_CRS}")
    in_entity = collection.get_uid_vtk_obj(uid)
    # create PROJ transformer with always_xy option ensuring that coordinate order is always easting, northing.
    transformer = Transformer.from_crs(from_CRS, to_CRS, always_xy=True)
    points_X, points_Y = transformer.transform(in_entity.points_X, in_entity.points_Y)
    in_entity.points = np_column_stack((points_X, points_Y, in_entity.points_Z))
    in_entity.Modified()
    self.parent.signals.geom_modified.emit([uid], collection)


def CRS_fit_transformation(uid=None, collection=None, from_CRS=None, to_CRS=None):
    """Calculate transformation_matrix with PROJ from object bounds."""
    from_points = (
        np_asarray(collection.get_uid_vtk_obj(uid).bounds).reshape((3, 2)).transpose()
    )
    # create PROJ transformer with always_xy option ensuring that coordinate order is always easting, northing.
    transformer = Transformer.from_crs(from_CRS, to_CRS, always_xy=True)
    to_points_X, to_points_Y = transformer.transform(
        from_points[:, 0], from_points[:, 1]
    )
    to_points = np_column_stack((to_points_X, to_points_Y, from_points[:, 2]))
    from_points_vtk = vtkPoints()
    from_points_vtk.SetData(numpy_to_vtk(from_points))
    to_points_vtk = vtkPoints()
    to_points_vtk.SetData(numpy_to_vtk(to_points))
    # create VTK transformer.
    transformation_matrix = vtkLandmarkTransform()
    transformation_matrix.SetSourceLandmarks(from_points_vtk)
    transformation_matrix.SetTargetLandmarks(to_points_vtk)
    transformation_matrix.Update()
    return transformation_matrix


def CRS_apply_transformation(uid=None, collection=None, transformation_matrix=None):
    """Apply VTK generic linear transformation defined by transformation_matrix."""
    in_entity = collection.get_uid_vtk_obj(uid)
    in_entity_topology = collection.get_uid_topology(uid)
    transform_filter = vtkTransformFilter()
    transform_filter.SetTransform(transformation_matrix)
    transform_filter.SetInputData(in_entity)
    transform_filter.Update()
    out_entity = eval(f"{in_entity_topology}()")
    out_entity = out_entity.ShallowCopy(transform_filter.GetOutput())
    collection.replace_vtk(uid=uid, vtk_object=out_entity)


@freeze_gui_onoff
def CRS_transform_selected(self):
    """Function used to transform CRS of selected entities.
    Only the transformation of entities exposing the .points property is accurate.
    Objects with a regular grid, such as images, are transformed with a simple roto-translation best-fit on corners.
    """
    if not self.selected_uids:
        self.print_terminal("No input data selected.")
        return
    self.print_terminal(
        "Transform CRS of selected entities.\n"
        "Only the transformation of entities exposing the .points property is accurate.\n"
        "Objects with a regular grid, such as images, are transformed with a simple "
        "roto-translation best-fit on corners."
    )
    # select CRSs
    from_CRS = ask_crs(
        parent=self, title="Select CRSs", message="From CRS:",
        default_text=_crs_authid(getattr(self, "project_crs_epsg", NO_CRS)) or "",
    )
    if from_CRS is None:
        return
    to_CRS = ask_crs(parent=self, title="Select CRSs", message="To CRS:")
    if to_CRS is None:
        return
    # run different methods based on collection and entity
    collection = eval(f"self.{self.selected_collection}")
    for uid in self.selected_uids:
        if self.selected_collection == "xsect_coll":
            # # affine transformation of a cross-section and all its child entities
            # transformation_matrix = CRS_fit_transformation(uid=uid,
            #                                                collection=collection,
            #                                                from_CRS=from_CRS,
            #                                                to_CRS=to_CRS)
            # all_entities= collection.get_all_xsect_entities(xuid=uid)
            # for entity_coll_name, uid_list in all_entities.items():
            #     for entity_uid in uid_list:
            #         entity_coll = eval(f"self.{entity_coll_name}")
            #         CRS_apply_transformation(uid=entity_uid,
            #                                  collection=entity_coll,
            #                                  transformation_matrix=transformation_matrix)
            return
        else:
            # transformation of individual entities.
            if collection.get_uid_topology(uid) in ["Voxet", "MapImage", "Image3D"]:
                # # affine transformation of the regular grid
                # transformation_matrix = CRS_fit_transformation(uid=uid, collection=collection, from_CRS=from_CRS, to_CRS=to_CRS)
                # CRS_apply_transformation(uid=uid, collection=collection, transformation_matrix=transformation_matrix)
                return
            else:
                # precise transformation of entities exposing point coordinates, excluding entities
                # belonging to cross-sections and image-like entities
                CRS_transform_uid_accurate(
                    self=self,
                    uid=uid,
                    collection=collection,
                    from_CRS=from_CRS,
                    to_CRS=to_CRS,
                )


# ---------------------------------------------------------------------------
# Project-wide CRS transformation
# ---------------------------------------------------------------------------
# Changing projected CRS is not a rigid motion: points move non-uniformly and
# grid north rotates (meridian convergence) and the scale factor changes.
# Every entity type is therefore handled explicitly:
#   - point-based entities: exact reprojection of X, Y (Z unchanged); vector
#     point data (Normals, Lineations) rotated by the local grid rotation;
#   - cross-sections: origin and end point reprojected, strike and length
#     recomputed, plane/frame rebuilt with set_geometry;
#   - entities lying on a cross-section (Xs*): mapped with the section's own
#     affine transform, so they stay exactly on the new section plane;
#   - regular grids (vtkImageData): best-fit on the grid corners, similarity
#     for grids supporting a direction matrix, axis-aligned scale+translation
#     for MapImage (its frame and DEM draping assume axis-aligned images).
# The transformation is all-or-nothing: every change is computed first, and
# applied changes are rolled back if anything fails.

CRS_VECTOR_KEYS = ("Normals", "Lineations")
CRS_IMAGE_TOLERANCE_PX = 0.5  # max corner misfit, as a fraction of pixel size
CRS_ROTATION_STEP = 1.0  # [metres] used to measure local grid rotation
CRS_ROTATION_STEP_DEG = 1e-5  # same, for geographic source CRSs (~1 m)
CRS_TRANSFORM_COLLECTIONS = (
    "xsect_coll", "geol_coll", "fluid_coll", "backgrnd_coll", "boundary_coll",
    "dom_coll", "image_coll", "mesh3d_coll", "well_coll",
)


class CRSTransformError(Exception):
    """Raised when an entity cannot be transformed within tolerance."""


def _project_xy(transformer, x, y):
    """Reproject X, Y arrays. Single entry point for coordinates, so that the
    future project CRS shift can be removed before and re-applied after here."""
    new_x, new_y = transformer.transform(
        np_asarray(x, dtype=np_float64), np_asarray(y, dtype=np_float64)
    )
    new_x = np_asarray(new_x, dtype=np_float64)
    new_y = np_asarray(new_y, dtype=np_float64)
    if not (np_isfinite(new_x).all() and np_isfinite(new_y).all()):
        raise CRSTransformError("coordinates fall outside the target CRS domain")
    return new_x, new_y


def _grid_rotation(transformer, x, y):
    """Local rotation [rad] of grid north between the two CRSs, per point.
    Positive means that azimuths increase (clockwise rotation)."""
    step = CRS_ROTATION_STEP_DEG if transformer.source_crs.is_geographic else CRS_ROTATION_STEP
    x0, y0 = _project_xy(transformer, x, y)
    x1, y1 = _project_xy(transformer, x, np_asarray(y, dtype=np_float64) + step)
    return np_arctan2(x1 - x0, y1 - y0)


def _rotate_vectors(vectors, angle):
    """Rotate the horizontal components of Nx3 vectors by azimuth angle [rad]."""
    rotated = np_array(vectors, dtype=np_float64, copy=True)
    cos_a, sin_a = np_cos(angle), np_sin(angle)
    rotated[:, 0] = vectors[:, 0] * cos_a + vectors[:, 1] * sin_a
    rotated[:, 1] = -vectors[:, 0] * sin_a + vectors[:, 1] * cos_a
    return rotated


def _strike_dip_vectors(strike, dip):
    """Same conventions as XSectionCollection.get_uid_strike/dip/normal_vect."""
    strike_vct = np_array([np_sin(np_deg2rad(strike)), np_cos(np_deg2rad(strike)), 0.0])
    dip_vct = np_array([
        np_sin(np_deg2rad(strike + 90)) * np_cos(np_deg2rad(dip)),
        np_cos(np_deg2rad(strike + 90)) * np_cos(np_deg2rad(dip)),
        -np_sin(np_deg2rad(dip)),
    ])
    return np_column_stack((strike_vct, dip_vct, np_cross(strike_vct, dip_vct)))


class _Change:
    """A precomputed modification of one entity, with its inverse."""

    def __init__(self, collection, uid, apply, restore):
        self.collection = collection
        self.uid = uid
        self.apply = apply
        self.restore = restore


def _plan_xsection(project, transformer, uid):
    """Plan the change of a cross-section; return (change, section mapping)."""
    coll = project.xsect_coll
    origin = np_asarray(coll.get_uid_origin(uid), dtype=np_float64)
    strike = float(coll.get_uid_strike(uid))
    dip = float(coll.df.loc[coll.df["uid"] == uid, "dip"].values[0])
    length = float(coll.get_uid_length(uid))
    old_frame = _strike_dip_vectors(strike, dip)
    end = origin + old_frame[:, 0] * length
    new_x, new_y = _project_xy(transformer, [origin[0], end[0]], [origin[1], end[1]])
    new_origin = np_array([new_x[0], new_y[0], origin[2]])
    if length > 0:
        new_strike = float(np_rad2deg(np_arctan2(new_x[1] - new_x[0], new_y[1] - new_y[0])) % 360.0)
        new_length = float(np_hypot(new_x[1] - new_x[0], new_y[1] - new_y[0]))
        scale = new_length / length
    else:
        rotation = float(_grid_rotation(transformer, [origin[0]], [origin[1]])[0])
        new_strike, new_length, scale = (strike + np_rad2deg(rotation)) % 360.0, 0.0, 1.0
    new_frame = _strike_dip_vectors(new_strike, dip)
    # Linear part: old (strike, dip, normal) components -> new, along-strike scaled.
    linear = new_frame @ np_diag([scale, 1.0, 1.0]) @ old_frame.T
    rotation = np_deg2rad((new_strike - strike + 180.0) % 360.0 - 180.0)
    mapping = {"origin": origin, "new_origin": new_origin, "linear": linear, "rotation": rotation}

    def set_values(values):
        coll.set_uid_origin_x(uid, values[0])
        coll.set_uid_origin_y(uid, values[1])
        coll.set_uid_strike(uid, values[2])
        coll.set_uid_length(uid, values[3])
        coll.set_geometry(uid=uid)

    old_values = (origin[0], origin[1], strike, length)
    new_values = (new_origin[0], new_origin[1], new_strike, new_length)
    change = _Change(coll, uid, lambda: set_values(new_values), lambda: set_values(old_values))
    return change, mapping


def _map_on_section(mapping, points):
    return mapping["new_origin"] + (points - mapping["origin"]) @ mapping["linear"].T


def _vector_arrays(entity, points_n):
    """Return {name: (vtk_array, numpy Nx3 copy)} for vector point data to rotate."""
    arrays = {}
    point_data = entity.GetPointData()
    for key in CRS_VECTOR_KEYS:
        vtk_array = point_data.GetArray(key)
        if vtk_array is None or vtk_array.GetNumberOfComponents() != 3:
            continue
        if vtk_array.GetNumberOfTuples() != points_n:
            continue
        arrays[key] = (vtk_array, vtk_to_numpy(vtk_array).astype(np_float64))
    return arrays


def _plan_points(transformer, collection, uid, entity, section):
    old_points = np_array(entity.points, copy=True)
    if old_points.size == 0:
        return None
    points64 = old_points.astype(np_float64)
    if section is not None:
        new_points = _map_on_section(section, points64)
        rotation = section["rotation"]
    else:
        new_x, new_y = _project_xy(transformer, points64[:, 0], points64[:, 1])
        new_points = np_column_stack((new_x, new_y, points64[:, 2]))
        rotation = None
    new_points = new_points.astype(old_points.dtype)

    old_arrays = _vector_arrays(entity, len(old_points))
    new_arrays = {}
    if old_arrays:
        if rotation is None:
            rotation = _grid_rotation(transformer, points64[:, 0], points64[:, 1])
        for key, (vtk_array, values) in old_arrays.items():
            new_vtk = numpy_to_vtk(
                _rotate_vectors(values, rotation).astype(vtk_to_numpy(vtk_array).dtype),
                deep=True,
            )
            new_vtk.SetName(key)
            new_arrays[key] = new_vtk

    def set_state(points, arrays):
        entity.points = points
        for vtk_array in arrays:
            entity.GetPointData().AddArray(vtk_array)  # same name: replaces in place
        entity.Modified()

    return _Change(
        collection, uid,
        lambda: set_state(new_points, new_arrays.values()),
        lambda: set_state(old_points, [item[0] for item in old_arrays.values()]),
    )


def _image_geometry(image):
    origin = np_array(image.GetOrigin(), dtype=np_float64)
    spacing = np_array(image.GetSpacing(), dtype=np_float64)
    direction = np_eye(3)
    matrix = image.GetDirectionMatrix()
    for row in range(3):
        for col in range(3):
            direction[row, col] = matrix.GetElement(row, col)
    return origin, spacing, direction


def _image_corners(image, origin, index_to_world):
    extent = image.GetExtent()
    corners = {
        (i, j, k)
        for i in extent[0:2] for j in extent[2:4] for k in extent[4:6]
    }
    ijk = np_array(sorted(corners), dtype=np_float64)
    return origin + ijk @ index_to_world.T


def _fit_similarity_2d(source, target):
    """Least-squares q = scale * R p + t (Umeyama). Returns (A, t)."""
    src_mean, tgt_mean = source.mean(axis=0), target.mean(axis=0)
    src, tgt = source - src_mean, target - tgt_mean
    u, singular, vt = np_linalg_svd(tgt.T @ src)
    sign = np_diag([1.0, np_sign(np_linalg_det(u @ vt)) or 1.0])
    rotation = u @ sign @ vt
    variance = (src ** 2).sum()
    scale = (singular * np_diag(sign)).sum() / variance if variance > 0 else 1.0
    linear = scale * rotation
    return linear, tgt_mean - linear @ src_mean


def _fit_axis_aligned_2d(source, target):
    """Least-squares x' = a x + b, y' = c y + d. Returns (A, t)."""
    linear, offset = np_eye(2), np_zeros(2)
    for axis in range(2):
        values = source[:, axis]
        if np_ptp(values) > 0:
            slope, intercept = np_polyfit(values, target[:, axis], 1)
        else:
            slope, intercept = 1.0, (target[:, axis] - values).mean()
        linear[axis, axis], offset[axis] = slope, intercept
    return linear, offset


def _plan_image(transformer, collection, uid, entity, section):
    origin, spacing, direction = _image_geometry(entity)
    index_to_world = direction @ np_diag(spacing)
    topology = collection.get_uid_topology(uid)
    if section is not None:
        new_origin = _map_on_section(section, origin)
        new_index_to_world = section["linear"] @ index_to_world
    else:
        corners = _image_corners(entity, origin, index_to_world)
        new_x, new_y = _project_xy(transformer, corners[:, 0], corners[:, 1])
        target = np_column_stack((new_x, new_y))
        axis_aligned = topology == "MapImage"
        fit = _fit_axis_aligned_2d if axis_aligned else _fit_similarity_2d
        linear, offset = fit(corners[:, :2], target)
        misfit = np_linalg_norm(corners[:, :2] @ linear.T + offset - target, axis=1).max()
        # Pixel size in target units, so the tolerance is valid for any source units.
        pixel_sizes = np_linalg_norm(linear @ index_to_world[:2, :2], axis=0)
        pixel = pixel_sizes[pixel_sizes > 0].min() if (pixel_sizes > 0).any() else 1.0
        if misfit > CRS_IMAGE_TOLERANCE_PX * pixel:
            hint = (" MapImage must stay aligned with the map axes, so the grid rotation"
                    " cannot be absorbed." if axis_aligned else "")
            raise CRSTransformError(
                f"{topology} '{collection.get_uid_name(uid)}' cannot be transformed as a regular grid: "
                f"corner misfit {misfit:.3f} exceeds {CRS_IMAGE_TOLERANCE_PX} pixel ({pixel:.3f})."
                f"{hint} Reproject it outside PZero and re-import it."
            )
        new_origin = origin.copy()
        new_origin[:2] = linear @ origin[:2] + offset
        new_index_to_world = index_to_world.copy()
        new_index_to_world[:2, :] = linear @ index_to_world[:2, :]

    if topology == "MapImage" and section is None:
        # Axis-aligned image: keep the direction matrix, rescale spacing per axis.
        if not np_allclose(direction, np_diag(np_diag(direction))):
            raise CRSTransformError(
                f"MapImage '{collection.get_uid_name(uid)}' has a rotated direction matrix, which is not supported."
            )
        new_direction = direction
        new_spacing = spacing * np_array([linear[0, 0], linear[1, 1], 1.0])
    else:
        # Split index-to-world into positive spacing and unit direction columns.
        norms = np_linalg_norm(new_index_to_world, axis=0)
        valid = norms > 0
        new_spacing = np_where(valid, norms, spacing)
        new_direction = direction.copy()
        new_direction[:, valid] = new_index_to_world[:, valid] / norms[valid]

    def set_state(state_origin, state_spacing, state_direction):
        entity.SetOrigin(*state_origin)
        entity.SetSpacing(*state_spacing)
        entity.SetDirectionMatrix(*[float(value) for value in state_direction.ravel()])
        entity.Modified()

    return _Change(
        collection, uid,
        lambda: set_state(new_origin, new_spacing, new_direction),
        lambda: set_state(origin, spacing, direction),
    )


def _entity_section(collection, uid, entity, sections):
    """Return the cross-section mapping an entity lies on, if any."""
    xuid = getattr(entity, "x_section_uid", None)
    if not xuid and str(collection.get_uid_topology(uid)).startswith("Xs"):
        try:
            xuid = collection.get_uid_x_section(uid)
        except Exception:
            xuid = None
    return sections.get(xuid) if xuid else None


def _plan_crs_transform(project, transformer, only=None):
    """Compute every change without modifying the project.
    only: optional {collection name: set of uids} restricting the entities to transform
    (e.g. the entities just imported); None transforms the whole project."""
    def selected(coll_name):
        collection = getattr(project, coll_name)
        uids = list(collection.get_uids)
        return collection, uids if only is None else [uid for uid in uids if uid in only.get(coll_name, ())]

    changes, sections = [], {}
    # Only sections that are transformed themselves carry their entities along.
    for uid in selected("xsect_coll")[1]:
        change, sections[uid] = _plan_xsection(project, transformer, uid)
        changes.append(change)
    for coll_name in CRS_TRANSFORM_COLLECTIONS:
        if coll_name == "xsect_coll":
            continue
        collection, uids = selected(coll_name)
        for uid in uids:
            entity = collection.get_uid_vtk_obj(uid)
            if entity is None:
                continue
            section = _entity_section(collection, uid, entity, sections)
            if isinstance(entity, vtkImageData):
                change = _plan_image(transformer, collection, uid, entity, section)
            elif _has_settable_points(entity):
                change = _plan_points(transformer, collection, uid, entity, section)
            else:
                raise CRSTransformError(
                    f"unsupported entity type {type(entity).__name__} "
                    f"('{collection.get_uid_name(uid)}' in {coll_name})"
                )
            if change is not None:
                changes.append(change)
    return changes


def _apply_changes(project, changes):
    """Apply planned changes all-or-nothing and refresh views. Raises CRSTransformError
    (with the project restored) if any change fails."""
    applied = []
    try:
        for change in changes:
            change.apply()
            applied.append(change)
    except Exception as error:
        rollback_errors = 0
        for change in reversed(applied):
            try:
                change.restore()
            except Exception:
                rollback_errors += 1
        if rollback_errors:
            raise CRSTransformError(
                f"{error}. WARNING: {rollback_errors} entities could not be restored; "
                "reload the last saved revision."
            ) from error
        raise CRSTransformError(f"{error} (entities restored)") from error
    by_collection = {}
    for change in changes:
        by_collection.setdefault(id(change.collection), (change.collection, []))[1].append(change.uid)
    for collection, uids in by_collection.values():
        project.signals.geom_modified.emit(uids, collection)


def entity_uids_snapshot(project):
    """{collection name: set of uids} of every collection that can be transformed."""
    return {name: set(getattr(project, name).get_uids) for name in CRS_TRANSFORM_COLLECTIONS}


def reproject_imported_entities(project, from_crs, to_crs, before):
    """Reproject the entities added since the snapshot `before` from from_crs to to_crs.
    If they cannot be reprojected, they are removed so that nothing in the wrong CRS
    remains in the project. Returns True on success."""
    after = entity_uids_snapshot(project)
    new_uids = {name: after[name] - before.get(name, set()) for name in after}
    new_uids = {name: uids for name, uids in new_uids.items() if uids}
    if not new_uids:
        return True
    try:
        transformer = Transformer.from_crs(from_crs, to_crs, always_xy=True)
        _apply_changes(project, _plan_crs_transform(project, transformer, only=new_uids))
    except Exception as error:
        for name, uids in new_uids.items():
            getattr(project, name).remove_entities(list(uids))
        project.print_terminal(
            f"Import undone: the imported entities could not be reprojected from "
            f"{describe_crs(from_crs)} to {describe_crs(to_crs)}: {error}"
        )
        return False
    count = sum(len(uids) for uids in new_uids.values())
    project.print_terminal(
        f"Reprojected {count} imported entities from {describe_crs(from_crs)} to {describe_crs(to_crs)}."
    )
    return True


def _has_settable_points(entity):
    prop = getattr(type(entity), "points", None)
    return isinstance(prop, property) and prop.fset is not None


@freeze_gui_onoff
def CRS_transform_project(self):
    """Transform all project coordinates from the current project CRS."""
    from_CRS = _crs_authid(getattr(self, "project_crs_epsg", NO_CRS))
    if from_CRS is None:
        # Without a source CRS nothing can be transformed: assign one instead.
        assigned = ask_crs(
            parent=self, title="Set Project CRS",
            message=("The project has no CRS. Set the CRS its coordinates are already in\n"
                     "(coordinates are not changed)."),
        )
        if assigned is not None:
            self.project_crs_epsg = assigned
            self.print_terminal(f"Project CRS set to {describe_crs(assigned)}.")
        return
    to_CRS = ask_crs(
        parent=self, title="Transform Project CRS",
        message=f"Current project CRS: {describe_crs(from_CRS)}\nTarget CRS:",
    )
    if to_CRS is None or to_CRS == from_CRS:
        return
    for crs in (from_CRS, to_CRS):
        if not CRS.from_user_input(crs).is_projected:
            self.print_terminal(
                f"Project CRS transformation aborted: {describe_crs(crs)} is not a projected CRS."
            )
            return
    transformer = Transformer.from_crs(from_CRS, to_CRS, always_xy=True)

    try:
        changes = _plan_crs_transform(self, transformer)  # nothing is modified here
    except Exception as error:
        self.print_terminal(f"Project CRS transformation aborted, project unchanged: {error}")
        return
    try:
        _apply_changes(self, changes)
    except CRSTransformError as error:
        self.print_terminal(f"Project CRS transformation failed: {error}")
        return
    self.project_crs_epsg = to_CRS
    self.print_terminal(
        f"Project CRS changed from {from_CRS} to {to_CRS} ({len(changes)} entities transformed)."
    )
