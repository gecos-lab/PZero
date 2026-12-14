"""horizon_crossings.py
PZero© Andrea Bistacchi

Horizon crossing inspector and fixer.

Petrel-style horizon grids are continuous across faults and drape down the fault plane, so near a
fault several horizons converge and cut through each other. This module:

- orders a set of 2.5D horizon surfaces top -> bottom (median elevation);
- computes, for every vertex, the vertical gap to the horizon above and below
  (z_upper - z_lower, positive = correct stratigraphic order, negative = crossing);
- extracts the horizon-horizon crossing lines (zero contour of the gap);
- FIXES the crossings by enforcing stratigraphic order with a minimum separation t
  (vertical, or measured normal to the surface), moving the lower horizon down, the upper up,
  or both halfway; the correction can be tapered so it blends smoothly into the untouched surface;
- shows everything in the 3D view as non-destructive overlays, with an "explode" slider.

Vertex count and connectivity are never changed: only z moves. The fixed horizons are written as new
entities (or replace the originals on request).
"""

from __future__ import annotations

from copy import deepcopy
from typing import Dict, List, Optional

import numpy as np
import pyvista as pv
from scipy import sparse

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDialog,
    QDoubleSpinBox,
    QFormLayout,
    QGroupBox,
    QHBoxLayout,
    QLabel,
    QListWidget,
    QListWidgetItem,
    QMessageBox,
    QPlainTextEdit,
    QPushButton,
    QSlider,
    QSpinBox,
    QVBoxLayout,
)

OVERLAY_PREFIX = "hcross_"
BAR_TITLE = "Horizon inspector"
_BIG = 1.0e30


# ------------------------------------------------------------------------------------------------
# Pure geometry (no GUI): usable from scripts / metrics
# ------------------------------------------------------------------------------------------------


def _as_triangles(vtk_obj) -> pv.PolyData:
    mesh = pv.wrap(vtk_obj)
    if not isinstance(mesh, pv.PolyData):
        mesh = mesh.extract_surface()
    mesh = mesh.copy(deep=True)
    if mesh.n_cells and not mesh.is_all_triangles:
        mesh = mesh.triangulate()  # keeps point order
    return mesh


def _flat(mesh: pv.PolyData, origin: np.ndarray) -> pv.PolyData:
    """Geometry-only copy shifted to a local origin and flattened to z=0."""
    flat = pv.PolyData(np.asarray(mesh.points, dtype=np.float64) - origin, mesh.faces)
    flat.points[:, 2] = 0.0
    return flat


class _Prober:
    """Caches flattened meshes so z(source at target xy) can be re-evaluated cheaply as z changes."""

    def __init__(self, meshes: Dict[str, pv.PolyData], origin: np.ndarray):
        self.flat = {k: _flat(m, origin) for k, m in meshes.items()}

    def z_at(self, target: str, source: str, source_z: np.ndarray) -> np.ndarray:
        src = self.flat[source].copy(deep=False)
        src.point_data["_z"] = np.asarray(source_z, dtype=np.float64)
        probed = self.flat[target].sample(src)
        valid = np.asarray(probed.point_data["vtkValidPointMask"]).astype(bool)
        z = np.asarray(probed.point_data["_z"], dtype=np.float64).copy()
        z[~valid] = np.nan
        return z


def vertical_gap(lower: pv.PolyData, upper: pv.PolyData, origin: np.ndarray) -> np.ndarray:
    """For each vertex of `lower`, z(upper at same x,y) - z(lower). NaN where no map-view overlap."""
    pr = _Prober({"lo": lower, "up": upper}, origin)
    return pr.z_at("lo", "up", upper.points[:, 2]) - lower.points[:, 2]


def order_top_to_bottom(meshes: Dict[str, pv.PolyData]) -> List[str]:
    return sorted(meshes, key=lambda k: -float(np.median(meshes[k].points[:, 2])))


def _origin(meshes: Dict[str, pv.PolyData]) -> np.ndarray:
    pts = np.vstack([m.points for m in meshes.values()])
    return np.array([pts[:, 0].mean(), pts[:, 1].mean(), 0.0])


def _envelopes(pr: "_Prober", order: List[str], z: Dict[str, np.ndarray], req: Dict[str, np.ndarray] = None):
    """For every horizon i (at its own vertices):
    gap_above = min over all horizons k above i of (z_k - z_i)   (NaN where none overlaps)
    gap_below = min over all horizons k below i of (z_i - z_k)
    Comparing with ALL horizons (not only the adjacent one) matters when a horizon covers only part of
    the area: outside its coverage the horizons above and below it must still not cross."""
    n = len(order)
    zat = {}
    for i in range(n):
        for k in range(n):
            if i != k:
                zat[(k, i)] = pr.z_at(order[i], order[k], z[order[k]])
    gap_above, gap_below = {}, {}
    for i, ki in enumerate(order):
        a = np.full(z[ki].size, np.nan)
        b = np.full(z[ki].size, np.nan)
        for k in range(i):
            a = np.fmin(a, zat[(k, i)] - z[ki])
        for k in range(i + 1, n):
            b = np.fmin(b, z[ki] - zat[(k, i)])
        gap_above[ki], gap_below[ki] = a, b
    return gap_above, gap_below


def analyse_horizons(meshes: Dict[str, pv.PolyData], touch_tol: float = 0.0, order: List[str] = None) -> dict:
    """meshes: {uid: PolyData}. Returns ordered uids, per-uid gap arrays, crossing lines and stats.
    Stats are per horizon: crossings of that horizon with ANY horizon above it, measured at its vertices."""
    order = order or order_top_to_bottom(meshes)
    pr = _Prober(meshes, _origin(meshes))
    z = {k: meshes[k].points[:, 2].astype(np.float64) for k in order}
    gap_above, gap_below = _envelopes(pr, order, z)

    lines: Dict[str, pv.PolyData] = {}
    stats = []
    for i in range(1, len(order)):
        lo_k = order[i]
        lo = meshes[lo_k]
        g = gap_above[lo_k]
        tmp = lo.copy(deep=False)
        tmp.point_data["_g"] = np.where(np.isnan(g), _BIG, g)
        try:
            line = tmp.contour([0.0], scalars="_g")
        except Exception:
            line = pv.PolyData()
        lines[lo_k] = line
        ok = ~np.isnan(g)
        n_ok = int(ok.sum())
        n_cross = int((g[ok] < 0).sum())
        n_touch = int(((g[ok] >= 0) & (g[ok] < touch_tol)).sum()) if touch_tol > 0 else 0
        cell_area = 0.0
        if n_cross:
            cg = np.asarray(tmp.point_data_to_cell_data().cell_data["_g"])
            areas = tmp.compute_cell_sizes(length=False, volume=False).cell_data["Area"]
            cell_area = float(areas[cg < 0].sum())
        stats.append(
            dict(
                upper=order[i - 1],
                lower=lo_k,
                overlap_vertices=n_ok,
                crossing_vertices=n_cross,
                touching_vertices=n_touch,
                crossing_pct=100.0 * n_cross / n_ok if n_ok else 0.0,
                crossing_area=cell_area,
                min_gap=float(np.nanmin(g)) if n_ok else float("nan"),
                line_length=float(line.compute_cell_sizes(area=False, volume=False).cell_data["Length"].sum())
                if line.n_cells
                else 0.0,
            )
        )
    min_gap = {k: np.fmin(gap_above[k], gap_below[k]) for k in order}
    return dict(order=order, gap_above=gap_above, gap_below=gap_below, min_gap=min_gap, lines=lines, stats=stats)


def _neighbour_average_matrix(mesh: pv.PolyData) -> sparse.csr_matrix:
    faces = mesh.faces.reshape(-1, 4)[:, 1:]
    i = np.concatenate([faces[:, 0], faces[:, 1], faces[:, 2], faces[:, 1], faces[:, 2], faces[:, 0]])
    j = np.concatenate([faces[:, 1], faces[:, 2], faces[:, 0], faces[:, 0], faces[:, 1], faces[:, 2]])
    n = mesh.n_points
    A = sparse.coo_matrix((np.ones(len(i)), (i, j)), shape=(n, n)).tocsr()
    A.data[:] = 1.0
    deg = np.asarray(A.sum(axis=1)).ravel()
    deg[deg == 0] = 1.0
    return sparse.diags(1.0 / deg) @ A


def _taper(dz: np.ndarray, M: sparse.csr_matrix, iterations: int) -> np.ndarray:
    """Spread a one-signed displacement outward so it fades smoothly instead of a step.
    Magnitude never decreases, so the ordering constraint stays satisfied."""
    if iterations <= 0:
        return dz
    neg = np.minimum(dz, 0.0)
    pos = np.maximum(dz, 0.0)
    for _ in range(iterations):
        neg = np.minimum(neg, M @ neg)
        pos = np.maximum(pos, M @ pos)
    return neg + pos


def _required_vertical(mesh: pv.PolyData, z: np.ndarray, t: float, normal: bool) -> np.ndarray:
    """Minimum vertical separation at each vertex. With normal=True, t is a distance measured normal to
    the surface, so on steep ramps the vertical separation is t / |n_z| (capped at 10 t)."""
    if not normal or t == 0:
        return np.full(mesh.n_points, t)
    m = pv.PolyData(np.c_[np.asarray(mesh.points)[:, :2], z], mesh.faces)  # new arrays: never touch the input
    nz = np.abs(m.compute_normals(cell_normals=False, auto_orient_normals=False, split_vertices=False)
                .point_data["Normals"][:, 2])
    return t / np.clip(nz, 0.1, 1.0)


def enforce_order(
    meshes: Dict[str, pv.PolyData],
    order: List[str] = None,
    t: float = 10.0,
    mode: str = "down",
    taper: int = 0,
    normal: bool = False,
    max_passes: int = 30,
    cleanup_passes: int = 8,
) -> dict:
    """Make every horizon lie at least t below every horizon above it (where they overlap in map view).

    mode: 'down'  - keep upper horizons, push lower ones down (top-down cascade)
          'up'    - keep lower horizons, push upper ones up (bottom-up cascade)
          'split' - move both by half the deficit, iterate, then a final top-down clean-up
    taper: neighbour-smoothing iterations that spread the correction so it fades out smoothly.
    Returns dict(order, meshes (fixed copies), dz {uid: array}).
    """
    order = order or order_top_to_bottom(meshes)
    pr = _Prober(meshes, _origin(meshes))
    z0 = {k: meshes[k].points[:, 2].astype(np.float64).copy() for k in order}
    z = {k: v.copy() for k, v in z0.items()}
    M = {k: _neighbour_average_matrix(meshes[k]) for k in order} if taper > 0 else {}
    n = len(order)

    def deficit_vs_above(i):
        ki = order[i]
        req = _required_vertical(meshes[ki], z[ki], t, normal)
        d = np.full(z[ki].size, np.nan)
        for k in range(i):
            d = np.fmax(d, req - (pr.z_at(ki, order[k], z[order[k]]) - z[ki]))
        return d

    def deficit_vs_below(i):
        ki = order[i]
        req = _required_vertical(meshes[ki], z[ki], t, normal)
        d = np.full(z[ki].size, np.nan)
        for k in range(i + 1, n):
            d = np.fmax(d, req - (z[ki] - pr.z_at(ki, order[k], z[order[k]])))
        return d

    def push(i, deficit, sign, scale=1.0, do_taper=True, tol=0.0):
        k = order[i]
        d = np.where(np.isnan(deficit) | (deficit <= tol), 0.0, scale * deficit)
        if not d.any():
            return False
        inc = sign * d
        if do_taper and taper > 0:
            inc = _taper(inc, M[k], taper)  # one-signed increment: spreading keeps the constraint
        z[k] = z[k] + inc
        return True

    def top_down(tol=0.0):
        changed = False
        for i in range(1, n):
            changed |= push(i, deficit_vs_above(i), -1.0, tol=tol)
        return changed

    def cleanup():
        """Where two horizons are on different grids (or one is partial), a constraint met at the lower
        horizon's vertices can still be violated at the upper horizon's vertices. Alternate: push lower
        down at its own vertices, push upper up at its own vertices (small residual moves), until both
        directions are clean."""
        top_down()
        for _ in range(cleanup_passes):
            changed = False
            for i in range(n - 2, -1, -1):
                changed |= push(i, deficit_vs_below(i), +1.0, tol=1e-3)
            changed |= top_down(tol=1e-3)
            if not changed:
                break

    if mode == "down":
        cleanup()
    elif mode == "up":
        for i in range(n - 2, -1, -1):
            push(i, deficit_vs_below(i), +1.0)
        cleanup()
    elif mode == "split":
        for _ in range(max_passes):
            dd = [deficit_vs_above(i) if i > 0 else None for i in range(n)]
            du = [deficit_vs_below(i) if i < n - 1 else None for i in range(n)]
            changed = False
            for i in range(n):
                if dd[i] is not None:
                    changed |= push(i, dd[i], -1.0, 0.5, False, 1e-3)
                if du[i] is not None:
                    changed |= push(i, du[i], +1.0, 0.5, False, 1e-3)
            if not changed:
                break
        if taper > 0:
            for k in order:
                z[k] = z0[k] + _taper(z[k] - z0[k], M[k], taper)
        cleanup()
    else:
        raise ValueError(f"unknown mode {mode}")

    fixed = {}
    for k in order:
        m = meshes[k].copy(deep=True)
        m.points[:, 2] = z[k]
        fixed[k] = m
    return dict(order=order, meshes=fixed, dz={k: z[k] - z0[k] for k in order})


def displacement_stats(dz: np.ndarray, mesh: pv.PolyData) -> dict:
    moved = np.abs(dz) > 1e-6
    area = 0.0
    if moved.any():
        tmp = mesh.copy(deep=False)
        tmp.point_data["_m"] = moved.astype(float)
        cm = np.asarray(tmp.point_data_to_cell_data().cell_data["_m"]) > 0
        area = float(tmp.compute_cell_sizes(length=False, volume=False).cell_data["Area"][cm].sum())
    return dict(
        moved_pct=100.0 * moved.mean(),
        moved_area=area,
        max_abs=float(np.abs(dz).max()) if dz.size else 0.0,
        mean_abs_moved=float(np.abs(dz[moved]).mean()) if moved.any() else 0.0,
    )


# ------------------------------------------------------------------------------------------------
# GUI
# ------------------------------------------------------------------------------------------------


class HorizonCrossingDialog(QDialog):
    """Non-modal inspector / fixer attached to a View3D."""

    MODES = [
        ("Push lower horizon down", "down"),
        ("Push upper horizon up", "up"),
        ("Split (move both halfway)", "split"),
    ]

    def __init__(self, view):
        super().__init__(view)
        self.view = view
        self.project = view.parent
        self.coll = self.project.geol_coll
        self.setWindowTitle("Horizon crossings: inspect and fix")
        self.setWindowFlag(Qt.Tool, True)
        self.setAttribute(Qt.WA_DeleteOnClose, True)

        self.meshes: Dict[str, pv.PolyData] = {}  # originals (triangulated copies)
        self.order: List[str] = []
        self.result: Optional[dict] = None  # analysis of what is displayed
        self.fix: Optional[dict] = None  # enforce_order output (preview)
        self.overlay_names: List[str] = []
        self.offsets: Dict[str, int] = {}
        self.hidden_originals: List[str] = []

        self._build_ui()
        self._populate()

    # --- UI ---------------------------------------------------------------------------------
    def _spin(self, lo, hi, val, suffix=" m", dec=1, tip=""):
        s = QDoubleSpinBox()
        s.setRange(lo, hi)
        s.setDecimals(dec)
        s.setValue(val)
        s.setSuffix(suffix)
        s.setToolTip(tip)
        return s

    def _build_ui(self):
        lay = QVBoxLayout(self)
        lay.addWidget(QLabel("Horizons (TriSurf). Faults are unchecked by default:"))
        self.list = QListWidget()
        self.list.setMaximumHeight(150)
        lay.addWidget(self.list)

        # --- inspect
        g1 = QGroupBox("Inspect")
        f1 = QFormLayout(g1)
        self.tol = self._spin(0, 1e5, 5.0, tip="Gaps below this count as 'touching' (yellow).")
        f1.addRow("Touch tolerance", self.tol)
        self.colour_by = QComboBox()
        self.colour_by.addItems(["Gap to adjacent horizon", "Fix displacement |dz|"])
        self.colour_by.currentIndexChanged.connect(self._recolour)
        f1.addRow("Colour by", self.colour_by)
        self.crange = self._spin(0.1, 1e5, 50.0, tip="Colour scale range.")
        self.crange.valueChanged.connect(self._recolour)
        f1.addRow("Colour range", self.crange)
        self.step = self._spin(0, 1e5, 100.0, tip="Vertical separation between consecutive horizons at full explode.")
        self.step.valueChanged.connect(self._apply_explode)
        f1.addRow("Explode step", self.step)
        self.explode = QSlider(Qt.Horizontal)
        self.explode.setRange(0, 100)
        self.explode.valueChanged.connect(self._apply_explode)
        f1.addRow("Explode", self.explode)
        self.opacity = QSlider(Qt.Horizontal)
        self.opacity.setRange(5, 100)
        self.opacity.setValue(100)
        self.opacity.valueChanged.connect(self._apply_opacity)
        f1.addRow("Surface opacity", self.opacity)
        self.show_lines = QCheckBox("Show crossing lines")
        self.show_lines.setChecked(True)
        self.show_lines.toggled.connect(self._apply_line_visibility)
        f1.addRow(self.show_lines)
        self.run_btn = QPushButton("Analyse originals")
        self.run_btn.clicked.connect(self.run)
        f1.addRow(self.run_btn)
        lay.addWidget(g1)

        # --- fix
        g2 = QGroupBox("Fix: enforce stratigraphic order")
        f2 = QFormLayout(g2)
        self.min_t = self._spin(0, 1e4, 10.0, tip="Minimum separation between consecutive horizons after the fix.")
        f2.addRow("Min. separation t", self.min_t)
        self.normal_t = QCheckBox("Measure t normal to surface (larger vertical gap on steep ramps)")
        self.normal_t.setChecked(True)
        f2.addRow(self.normal_t)
        self.mode = QComboBox()
        for label, _ in self.MODES:
            self.mode.addItem(label)
        self.mode.setToolTip(
            "Which horizon moves. 'Push lower down' keeps the shallow (usually better imaged) horizon fixed."
        )
        f2.addRow("Move", self.mode)
        self.taper = QSpinBox()
        self.taper.setRange(0, 500)
        self.taper.setValue(10)
        self.taper.setToolTip("Smoothing iterations that blend the correction into the surrounding surface "
                              "(0 = sharp clamp). Roughly: taper width ~ iterations x grid spacing.")
        f2.addRow("Taper (iterations)", self.taper)
        hb = QHBoxLayout()
        self.preview_btn = QPushButton("Preview fix")
        self.preview_btn.clicked.connect(self.preview_fix)
        self.apply_btn = QPushButton("Apply")
        self.apply_btn.setEnabled(False)
        self.apply_btn.clicked.connect(self.apply_fix)
        hb.addWidget(self.preview_btn)
        hb.addWidget(self.apply_btn)
        f2.addRow(hb)
        self.replace = QCheckBox("Replace originals (otherwise create new '<name>_ordered' entities)")
        f2.addRow(self.replace)
        lay.addWidget(g2)

        hb2 = QHBoxLayout()
        self.clear_btn = QPushButton("Clear overlays")
        self.clear_btn.clicked.connect(self.clear_overlays)
        hb2.addStretch()
        hb2.addWidget(self.clear_btn)
        lay.addLayout(hb2)

        self.report = QPlainTextEdit()
        self.report.setReadOnly(True)
        self.report.setMinimumHeight(160)
        f = self.report.font()
        f.setFamily("Consolas")
        self.report.setFont(f)
        lay.addWidget(self.report)
        self.resize(480, 820)

    def _populate(self):
        for _, row in self.coll.df.iterrows():
            uid = row["uid"]
            if str(row.get("topology", "")) != "TriSurf":
                continue
            item = QListWidgetItem(str(row.get("name", uid)))
            item.setData(Qt.UserRole, uid)
            item.setFlags(item.flags() | Qt.ItemIsUserCheckable)
            role = str(row.get("role", "")).lower()
            actor = self.view.get_actor_by_uid(uid)
            shown = actor is not None and bool(actor.GetVisibility())
            item.setCheckState(Qt.Checked if (shown and "fault" not in role) else Qt.Unchecked)
            self.list.addItem(item)

    # --- data -------------------------------------------------------------------------------
    def _checked_uids(self) -> List[str]:
        return [
            self.list.item(i).data(Qt.UserRole)
            for i in range(self.list.count())
            if self.list.item(i).checkState() == Qt.Checked
        ]

    def _load(self) -> bool:
        uids = self._checked_uids()
        meshes = {}
        for uid in uids:
            obj = self.coll.get_uid_vtk_obj(uid)
            if obj is not None and obj.GetNumberOfPoints() > 0:
                meshes[uid] = _as_triangles(obj)
        if len(meshes) < 2:
            self.report.setPlainText("Check at least two valid horizons.")
            return False
        self.meshes = meshes
        self.order = order_top_to_bottom(meshes)
        return True

    def _name(self, uid):
        try:
            return self.coll.get_uid_name(uid)
        except Exception:
            return uid[:8]

    def _busy(self, msg):
        self.report.setPlainText(msg)
        self.report.repaint()

    # --- actions ----------------------------------------------------------------------------
    def run(self):
        if not self._load():
            return
        self.fix = None
        self.apply_btn.setEnabled(False)
        self._busy("Analysing...")
        try:
            self.result = analyse_horizons(self.meshes, self.tol.value(), self.order)
        except Exception as e:
            self.report.setPlainText(f"Analysis failed: {e}")
            return
        self.colour_by.setCurrentIndex(0)
        self._draw(self.meshes)
        self._write_report([("ORIGINAL", self.result)])

    def preview_fix(self):
        if not self._load():
            return
        mode = self.MODES[self.mode.currentIndex()][1]
        self._busy("Fixing...")
        try:
            before = analyse_horizons(self.meshes, self.tol.value(), self.order)
            self.fix = enforce_order(
                self.meshes, self.order, t=self.min_t.value(), mode=mode,
                taper=self.taper.value(), normal=self.normal_t.isChecked(),
            )
            self.result = analyse_horizons(self.fix["meshes"], self.tol.value(), self.order)
        except Exception as e:
            self.fix = None
            self.report.setPlainText(f"Fix failed: {e}")
            return
        self._draw(self.fix["meshes"])
        self._write_report([("ORIGINAL", before), ("FIXED (preview)", self.result)], fix=self.fix)
        self.apply_btn.setEnabled(True)

    def apply_fix(self):
        if not self.fix:
            return
        replace = self.replace.isChecked()
        if replace:
            ok = QMessageBox.question(
                self, "Apply fix",
                f"Replace the geometry of {len(self.fix['order'])} horizons in place?\n"
                "Use a saved project revision if you may want to go back.",
            )
            if ok != QMessageBox.Yes:
                return
        tag = f"ordered_t{self.min_t.value():g}_{self.MODES[self.mode.currentIndex()][1]}"
        self.clear_overlays()
        created = []
        for uid in self.fix["order"]:
            src = self.coll.get_uid_vtk_obj(uid)
            new_obj = type(src)()  # same class (TriSurf), required by replace_vtk
            new_obj.DeepCopy(src)
            pts = new_obj.GetPoints()
            dz = self.fix["dz"][uid]
            if pts.GetNumberOfPoints() != dz.size:
                self.view.print_terminal(f"Skipped {self._name(uid)}: point count changed.")
                continue
            for i in np.nonzero(np.abs(dz) > 0)[0]:
                x, y, zz = pts.GetPoint(int(i))
                pts.SetPoint(int(i), x, y, zz + float(dz[i]))
            pts.Modified()
            new_obj.Modified()
            if replace:
                self.coll.replace_vtk(uid=uid, vtk_object=new_obj)
            else:
                d = deepcopy(self.coll.entity_dict)
                d["name"] = f"{self._name(uid)}_ordered"
                d["topology"] = self.coll.get_uid_topology(uid)
                d["role"] = self.coll.get_uid_role(uid)
                d["feature"] = self.coll.get_uid_feature(uid)
                d["scenario"] = self.coll.get_uid_scenario(uid)
                d["properties_names"] = self.coll.get_uid_properties_names(uid)
                d["properties_components"] = self.coll.get_uid_properties_components(uid)
                d["parent_uid"] = self.coll.get_uid_x_section(uid)
                d["vtk_obj"] = new_obj
                created.append(self.coll.add_entity_from_dict(entity_dict=d))
                # hide the original so the result is visible
                act = self.view.get_actor_by_uid(uid)
                if act is not None:
                    act.SetVisibility(False)
        msg = (f"Fix applied in place ({tag})." if replace
               else f"Created {len(created)} new entities '<name>_ordered' ({tag}); originals hidden in this view.")
        self.view.print_terminal(msg)
        self.report.appendPlainText("\n" + msg)
        self.fix = None
        self.apply_btn.setEnabled(False)
        self.view.plotter.render()

    # --- report -----------------------------------------------------------------------------
    def _write_report(self, results, fix=None):
        out = ["Order (top -> bottom): " + " > ".join(self._name(u) for u in self.order), ""]
        for title, r in results:
            out.append(f"{title}")
            out.append(f"  {'horizon':<28}{'cross%':>7}{'km2':>8}{'min gap':>9}{'touch':>7}")
            for s in r["stats"]:
                pair = f"{self._name(s['lower'])[:18]} vs above"
                out.append(
                    f"  {pair:<28}{s['crossing_pct']:7.2f}{s['crossing_area'] / 1e6:8.2f}"
                    f"{s['min_gap']:9.1f}{s['touching_vertices']:7d}"
                )
            worst = min((np.nanmin(g) for g in r["min_gap"].values() if np.isfinite(g).any()), default=np.nan)
            out.append(f"  worst gap anywhere (checked from both horizons): {worst:.1f} m")
            out.append("")
        if fix:
            out.append("DISPLACEMENT (fidelity cost)")
            out.append(f"  {'horizon':<20}{'moved%':>8}{'km2':>8}{'max|dz|':>9}{'mean|dz|':>9}")
            for k in fix["order"]:
                d = displacement_stats(fix["dz"][k], self.meshes[k])
                out.append(
                    f"  {self._name(k)[:19]:<20}{d['moved_pct']:8.2f}{d['moved_area'] / 1e6:8.2f}"
                    f"{d['max_abs']:9.1f}{d['mean_abs_moved']:9.1f}"
                )
        self.report.setPlainText("\n".join(out))
        for ln in out:
            try:
                self.view.print_terminal(ln)
            except Exception:
                pass

    # --- overlays ---------------------------------------------------------------------------
    def _gap_lut(self):
        rng = self.crange.value()
        tol = min(self.tol.value(), rng)
        vals = np.linspace(-rng, rng, 256)
        cols = np.ones((256, 4))
        neg = vals < 0
        t = np.clip(-vals / rng, 0, 1)
        cols[neg, :3] = np.c_[0.75 + 0.25 * t[neg], 0.15 * (1 - t[neg]), 0.1 * (1 - t[neg])]
        cols[(vals >= 0) & (vals < tol), :3] = [1.0, 0.85, 0.1]
        safe = vals >= tol
        s = np.clip((vals - tol) / max(rng - tol, 1e-9), 0, 1)
        cols[safe, :3] = np.c_[0.85 - 0.65 * s[safe], 0.88 - 0.5 * s[safe], 0.9 - 0.1 * s[safe]]
        lut = pv.LookupTable()
        lut.values = (cols * 255).astype(np.uint8)
        lut.scalar_range = (-rng, rng)
        lut.nan_color = (0.55, 0.55, 0.55)
        lut.above_range_color = tuple(cols[-1, :3])
        lut.below_range_color = tuple(cols[0, :3])
        return lut

    def _dz_lut(self):
        lut = pv.LookupTable(cmap="magma_r")
        lut.scalar_range = (0.0, self.crange.value())
        lut.nan_color = (0.55, 0.55, 0.55)
        return lut

    def _scalars_for(self, uid):
        if self.colour_by.currentIndex() == 1 and self.fix is not None:
            return np.abs(self.fix["dz"][uid]), self._dz_lut()
        return self.result["min_gap"][uid], self._gap_lut()

    def _draw(self, meshes):
        self.clear_overlays(render=False)
        plotter = self.view.plotter
        for uid in self.order:
            act = self.view.get_actor_by_uid(uid)
            if act is not None and act.GetVisibility():
                act.SetVisibility(False)
                self.hidden_originals.append(uid)
        op = self.opacity.value() / 100.0
        for idx, uid in enumerate(self.order):
            mesh = meshes[uid].copy(deep=False)
            vals, lut = self._scalars_for(uid)
            mesh.point_data["value"] = vals
            name = OVERLAY_PREFIX + uid
            plotter.add_mesh(
                mesh, name=name, scalars="value", cmap=lut, clim=lut.scalar_range,
                nan_color=lut.nan_color, opacity=op, show_scalar_bar=False, pickable=False,
                reset_camera=False, render=False,
            )
            self.overlay_names.append(name)
            self.offsets[name] = idx
            line = self.result["lines"].get(uid)
            if line is not None and line.n_points:
                lname = OVERLAY_PREFIX + "line_" + uid
                plotter.add_mesh(
                    line, name=lname, color="red", line_width=5, render_lines_as_tubes=True,
                    pickable=False, reset_camera=False, render=False,
                )
                self.overlay_names.append(lname)
                self.offsets[lname] = idx
        self._add_bar()
        self._apply_explode()
        self._apply_line_visibility()

    def _add_bar(self):
        surf = [n for n in self.overlay_names if "line_" not in n]
        if not surf:
            return
        try:
            self.view.plotter.remove_scalar_bar(BAR_TITLE, render=False)
        except Exception:
            pass
        title = "Gap (m)" if self.colour_by.currentIndex() == 0 or self.fix is None else "|dz| (m)"
        bar = self.view.plotter.add_scalar_bar(
            title=BAR_TITLE, mapper=self.view.plotter.renderer.actors[surf[0]].GetMapper(),
            n_labels=5, fmt="%.0f",
        )
        bar.SetTitle(title)

    def _recolour(self):
        if not self.result or not self.overlay_names:
            return
        actors = self.view.plotter.renderer.actors
        for uid in self.order:
            act = actors.get(OVERLAY_PREFIX + uid)
            if act is None:
                continue
            vals, lut = self._scalars_for(uid)
            ds = act.GetMapper().GetInput()
            pv.wrap(ds).point_data["value"] = vals
            act.GetMapper().SetLookupTable(lut)
            act.GetMapper().SetScalarRange(*lut.scalar_range)
        self._add_bar()
        self.view.plotter.render()

    def _apply_explode(self):
        dz = self.step.value() * self.explode.value() / 100.0
        actors = self.view.plotter.renderer.actors
        for name, idx in self.offsets.items():
            act = actors.get(name)
            if act is not None:
                act.SetPosition(0.0, 0.0, -idx * dz)
        self.view.plotter.render()

    def _apply_opacity(self):
        op = self.opacity.value() / 100.0
        actors = self.view.plotter.renderer.actors
        for name in self.overlay_names:
            if "line_" not in name and name in actors:
                actors[name].GetProperty().SetOpacity(op)
        self.view.plotter.render()

    def _apply_line_visibility(self):
        vis = self.show_lines.isChecked()
        actors = self.view.plotter.renderer.actors
        for name in self.overlay_names:
            if "line_" in name and name in actors:
                actors[name].SetVisibility(vis)
        self.view.plotter.render()

    def clear_overlays(self, render=True):
        plotter = self.view.plotter
        for name in self.overlay_names:
            try:
                plotter.remove_actor(name, render=False)
            except Exception:
                pass
        try:
            plotter.remove_scalar_bar(BAR_TITLE, render=False)
        except Exception:
            pass
        self.overlay_names = []
        self.offsets = {}
        for uid in self.hidden_originals:
            act = self.view.get_actor_by_uid(uid)
            if act is not None:
                act.SetVisibility(True)
        self.hidden_originals = []
        if render:
            plotter.render()

    def closeEvent(self, event):
        self.clear_overlays()
        super().closeEvent(event)

    def reject(self):
        self.clear_overlays()
        super().reject()


def open_horizon_crossing_dialog(view) -> HorizonCrossingDialog:
    dlg = getattr(view, "horizon_crossing_dialog", None)
    try:
        if dlg is not None and dlg.isVisible():
            dlg.raise_()
            return dlg
    except RuntimeError:
        pass
    dlg = HorizonCrossingDialog(view)
    view.horizon_crossing_dialog = dlg
    dlg.show()
    return dlg
