"""Shared project CRS helpers: parsing, prompting and import checks.

A CRS is stored as an "AUTHORITY:CODE" string (e.g. "EPSG:26912"), or as WKT
when the CRS has no authority code. "no_epsg" means that no CRS is set.
"""

from pathlib import Path

from pyproj import CRS

from pzero.helpers.helper_dialogs import input_text_dialog, options_dialog

NO_CRS = "no_epsg"
_UNSET_VALUES = {"", NO_CRS, "test_epsg", "nan", "none"}


def _crs_authid(value):
    """Normalize any CRS definition to "AUTHORITY:CODE" (or WKT), None if unset or invalid."""
    if value is None or str(value).strip().lower() in _UNSET_VALUES:
        return None
    if isinstance(value, str):
        value = value.strip()
        if value.isdigit():  # bare code: assume EPSG
            value = f"EPSG:{value}"
    try:
        parsed = CRS.from_user_input(value)
        authority = parsed.to_authority()
        if authority:
            return f"{authority[0]}:{authority[1]}"
        return parsed.to_wkt()
    except Exception:
        return None


def describe_crs(value):
    """Return a one-line human readable description of a CRS, or 'not set'."""
    authid = _crs_authid(value)
    if authid is None:
        return "not set"
    parsed = CRS.from_user_input(authid)
    units = ", ".join(sorted({axis.unit_name for axis in parsed.axis_info})) or "unknown units"
    return f"{authid} - {parsed.name} ({units})"


CRS_INPUT_HINT = (
    "Enter the CRS as:\n"
    "  •  EPSG:26912   (authority:code)\n"
    "  •  26912   (code only, EPSG assumed)\n"
    "  •  NAD83 / UTM zone 12N   (name)"
)


def ask_crs(parent=None, title="Project CRS", message="", default_text=""):
    """Ask for a CRS as free text until it is valid. message is an optional context
    line shown above the standard input hint. Returns the normalized
    "AUTHORITY:CODE" string, or None if the dialog is cancelled or left empty."""
    base = f"{message}\n\n{CRS_INPUT_HINT}" if message else CRS_INPUT_HINT
    text, prompt = default_text or "", base
    while True:
        entered = input_text_dialog(parent=parent, title=title, label=prompt, default_text=text)
        if entered is None:
            return None
        authid = _crs_authid(entered)
        if authid is not None:
            return authid
        text = entered
        prompt = f"'{entered}' is not a valid CRS.\n\n{base}"


# ---------------------------------------------------------------------------
# Reading the CRS declared by an input file
# ---------------------------------------------------------------------------

def _crs_from_prj(path):
    """Shapefile: CRS from the .prj sidecar."""
    prj = Path(path).with_suffix(".prj")
    if not prj.is_file():
        prj = Path(path).with_suffix(".PRJ")
    return prj.read_text(encoding="utf-8", errors="ignore") if prj.is_file() else None


def _crs_from_raster(path):
    """GDAL rasters (GeoTIFF, georeferenced images): CRS via rasterio."""
    from warnings import catch_warnings, simplefilter
    from rasterio import open as rio_open

    with catch_warnings():
        simplefilter("ignore")  # NotGeoreferencedWarning for plain images
        with rio_open(path) as raster:
            return raster.crs.to_wkt() if raster.crs else None


def _crs_from_las(path):
    """LAS/LAZ point clouds: CRS from the header VLRs via laspy."""
    from laspy import open as las_open

    with las_open(path) as las:
        return las.header.parse_crs()


# Formats not listed here (text tables, xlsx, VTK, PLY, GOCAD, ...) carry no CRS.
_CRS_READERS = {
    ".shp": _crs_from_prj,
    ".tif": _crs_from_raster, ".tiff": _crs_from_raster,
    ".jpg": _crs_from_raster, ".jpeg": _crs_from_raster, ".png": _crs_from_raster,
    ".las": _crs_from_las, ".laz": _crs_from_las,
}


def read_file_crs(path):
    """Return the normalized CRS declared by a file, or None if it has none."""
    reader = _CRS_READERS.get(Path(path).suffix.lower())
    if reader is None:
        return None
    try:
        return _crs_authid(reader(path))
    except Exception:
        return None


# ---------------------------------------------------------------------------
# Import policy: every importer calls check_import_crs before adding entities
# ---------------------------------------------------------------------------

READ_FROM_FILE = object()


class ImportCRSGuard:
    """Returned by check_import_crs when an import may proceed. Use it as a context
    manager around the import: if reprojection was chosen, the entities added inside
    the block are reprojected from the file CRS to the project CRS on exit."""

    def __init__(self, project, source_crs=None):
        self.project, self.source_crs, self.before = project, source_crs, None

    def __enter__(self):
        if self.source_crs:
            from pzero.processing.CRS import entity_uids_snapshot

            self.before = entity_uids_snapshot(self.project)
        return self

    def __exit__(self, exc_type, exc_value, traceback):
        # Also on errors: whatever was imported must not stay in the wrong CRS.
        if self.before is not None:
            from pzero.processing.CRS import reproject_imported_entities

            reproject_imported_entities(
                self.project, self.source_crs, self.project.project_crs_epsg, self.before
            )
        return False


def _short_list(names, limit=5):
    names = [Path(name).name for name in names]
    extra = f" (+{len(names) - limit} more)" if len(names) > limit else ""
    return ", ".join(names[:limit]) + extra


def _details(crs_by_file):
    return "; ".join(f"{Path(name).name}: {crs}" for name, crs in crs_by_file.items())


def check_import_crs(project, file_names, file_crs=READ_FROM_FILE):
    """Check the CRS of the files about to be imported (a path or a list of paths).

    Returns None if the import must not proceed (nothing selected, cancelled, or
    incompatible CRS), otherwise an ImportCRSGuard to wrap the import with:

        crs_guard = check_import_crs(self, in_file_name)
        if not crs_guard:
            return
        with crs_guard:
            importer(...)

    By default the CRS is read from each file (read_file_crs); pass file_crs to give
    it explicitly (e.g. when chosen in an import dialog). Files without CRS are asked
    once for the whole batch. If the project has no CRS, the files' common CRS becomes
    the project CRS; if it differs from the project CRS, the user chooses between
    reprojecting the imported entities and cancelling the import.
    """
    if not file_names:
        return None
    file_names = [file_names] if isinstance(file_names, (str, Path)) else list(file_names)
    if file_crs is READ_FROM_FILE:
        crs_by_file = {name: read_file_crs(name) for name in file_names}
    else:
        crs_by_file = dict.fromkeys(file_names, _crs_authid(file_crs))
    project_crs = _crs_authid(getattr(project, "project_crs_epsg", NO_CRS))

    # 1. Files without CRS: ask once which CRS their coordinates are in.
    undefined = [name for name, crs in crs_by_file.items() if crs is None]
    declared = None
    if undefined:
        defined = [crs for crs in crs_by_file.values() if crs]
        declared = ask_crs(
            parent=project, title="Input CRS",
            message=f"No CRS found in: {_short_list(undefined)}.\nCRS of their coordinates:",
            default_text=project_crs or (defined[0] if defined else ""),
        )
        if declared is None:
            project.print_terminal("Import cancelled: the CRS of the input file(s) is unknown.")
            return None
        crs_by_file.update(dict.fromkeys(undefined, declared))

    # Imported entities cannot be traced back to their file: one CRS per import.
    distinct = set(crs_by_file.values())
    if len(distinct) > 1:
        project.print_terminal(
            f"Import aborted: input files have different CRSs ({_details(crs_by_file)}). "
            "Import files with different CRSs separately."
        )
        return None
    file_crs = distinct.pop()

    # 2. Project with CRS: same CRS, or reproject, or cancel.
    if project_crs:
        if file_crs == project_crs:
            return ImportCRSGuard(project)
        choice = options_dialog(
            title="CRS mismatch",
            message=(f"{_short_list(file_names)}:\n  {describe_crs(file_crs)}\n"
                     f"Project:\n  {describe_crs(project_crs)}\n\n"
                     "Reproject the imported data to the project CRS?"),
            yes_role="Reproject", no_role="Cancel import", reject_role=None,
        )
        if choice != 0:
            project.print_terminal("Import cancelled: CRS differs from the project CRS.")
            return None
        return ImportCRSGuard(project, source_crs=file_crs)

    # 3. Project without CRS: adopt the files' CRS (confirm if read from the files).
    if file_crs != declared:
        choice = options_dialog(
            title="Project CRS not set",
            message=(f"The project has no CRS. {_short_list(file_names)} uses\n"
                     f"{describe_crs(file_crs)}.\nUse it as project CRS?"),
            yes_role="Use as project CRS", no_role="Cancel import", reject_role=None,
        )
        if choice != 0:
            project.print_terminal("Import cancelled: project CRS not set.")
            return None
    project.project_crs_epsg = file_crs
    project.print_terminal(f"Project CRS set to {describe_crs(file_crs)}.")
    return ImportCRSGuard(project)
