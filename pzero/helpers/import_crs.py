"""Shared project CRS checks for importers."""

from pyproj import CRS

from pzero.helpers.helper_dialogs import input_text_dialog, options_dialog


def _crs_authid(value):
    if not value or str(value).strip().lower() in {"no_epsg", "test_epsg", "nan", "none"}:
        return None
    try:
        parsed = CRS.from_user_input(value)
        authority = parsed.to_authority()
        if authority:
            return f"{authority[0]}:{authority[1]}"
        return parsed.to_wkt()
    except Exception:
        return None


def check_import_crs(project, file_crs, source_name="Imported file"):
    """Return whether an import may proceed under the project's CRS policy."""
    file_authid = _crs_authid(file_crs)
    project_authid = _crs_authid(getattr(project, "project_crs_authid", ""))
    if project_authid:
        if file_authid == project_authid:
            return True
        project.print_terminal(
            f"Import aborted: {source_name} CRS is {file_authid or file_crs or 'undefined'}; "
            f"convert the file from its observed CRS to the project CRS {project_authid} before importing."
        )
        # Temporary policy: future importers should transform incoming geometry on the fly.
        return False

    shown_crs = file_authid or (str(file_crs) if file_crs else "undefined")
    choice = options_dialog(
        title="Project CRS not set",
        message=(f"The project has no CRS. The file '{source_name}' uses {shown_crs}. "
                 "Use this CRS for the project?"),
        yes_role="Use file CRS", no_role="Choose another CRS", reject_role="Cancel import",
    )
    if choice == 0 and file_authid:
        project.project_crs_authid = file_authid
        return True
    if choice == 1:
        chosen = input_text_dialog(
            parent=project, title="Project CRS", label="Enter project CRS authid:",
            default_text=file_authid or "",
        )
        if chosen is None:
            return False
        chosen_authid = _crs_authid(chosen)
        if chosen_authid is None:
            project.print_terminal(f"Import aborted: invalid project CRS {chosen}.")
            return False
        if chosen_authid != file_authid:
            project.print_terminal(
                f"Import aborted: file CRS is {shown_crs}; convert the file to {chosen_authid} before importing."
            )
            return False
        project.project_crs_authid = chosen_authid
        return True
    # TODO: handle files and imported objects that have no CRS.
    project.print_terminal("Import aborted: a project CRS must be set before importing this file.")
    return False
