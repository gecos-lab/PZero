"""fault_cut.py
PZero© Andrea Bistacchi

Cut horizons at faults: remove the fault "ramp" inside a user-controlled box and extend the horizon
straight through the fault.

Interpretation grids (e.g. Petrel horizons) are continuous across faults: near the fault the horizon
drapes down the fault plane as an interpolated ramp, almost parallel to the fault and to the other
horizons, and that geometry cannot be meshed.

1. Box: one box per fault. Its two long walls are parallel to the fault: at every station along
   strike the fault is approximated by a straight line in depth (smoothed along strike) and the walls
   are offset horizontally from it, so in section the box is a parallelogram that follows the fault
   dip and does not cut the horizons more than needed. Flat top and bottom, ends across strike. Its six faces are set in the dialog
   (footwall wall, hanging-wall wall, along-strike start and end, top, bottom), live in the view;
   "Auto-fit" sets them from the ramps found on the selected horizons. Only horizon parts INSIDE
   the box are removed; everything outside keeps its original vertices.
2. Rebuild: the horizon is not torn apart and re-meshed. For each block (hanging wall, footwall)
   the horizon vertices inside the box keep their map position and get the z of the straight
   continuation of that block: a plane anchored on the block's own edge at the box wall, with the
   dip of the intact horizon behind it (max 30 degrees). Each block is then trimmed just past the
   fault (overshoot). So every block stays joined to its original surface, follows its original dip
   up to the fault, and the change fades out at the two box ends (blend), where the fault dies out.

New <name>_HW / <name>_FW entities are created; the original entities are never changed.
"""

from __future__ import annotations

from copy import deepcopy
from typing import Dict, List, Optional

import numpy as np
import pyvista as pv
from scipy.spatial import cKDTree

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QComboBox,
    QDialog,
    QFormLayout,
    QGroupBox,
    QHBoxLayout,
    QLabel,
    QListWidget,
    QListWidgetItem,
    QPlainTextEdit,
    QPushButton,
    QSlider,
    QSpinBox,
    QVBoxLayout,
    QWidget,
)

OVERLAY_PREFIX = "fcut_"
COL_FW = (0.25, 0.55, 0.95)
COL_HW = (0.95, 0.55, 0.15)
COL_BUF = (0.90, 0.10, 0.10)
COL_EXT = (0.20, 0.85, 0.35)
RAMP_DIST = 400.0  # auto-fit: horizon points closer than this to the fault and steeper than RAMP_DIP
RAMP_DIP = 15.0
CONTACT_DIST = 25.0  # auto-fit: horizon points this close to the fault always count
MIN_RAMP_LENGTH = 1000.0  # auto-fit: shorter contacts along strike are ignored
LINE_EXT = 4000.0  # the fault guide line is extended straight by this much past each tip


# ------------------------------------------------------------------------------------------------
# Geometry (no GUI)
# ------------------------------------------------------------------------------------------------


def _tri(vtk_obj) -> pv.PolyData:
    m = pv.wrap(vtk_obj)
    if not isinstance(m, pv.PolyData):
        m = m.extract_surface()
    m = pv.PolyData(np.asarray(m.points, dtype=np.float64), m.faces).triangulate()
    return m


def _faces(m: pv.PolyData) -> np.ndarray:
    return m.faces.reshape(-1, 4)[:, 1:]


def _edge_length(m: pv.PolyData) -> float:
    F = _faces(m)
    if len(F) == 0:
        return 1.0
    e = np.linalg.norm(np.diff(m.points[F][:, [0, 1, 2, 0]], axis=1), axis=2)
    return float(np.median(e))


def prepare_fault(fault, origin: np.ndarray) -> dict:
    """Shifted fault, its guide line (centre of the map footprint along strike, smoothed and extended
    straight past the tips) and which side of the line (sign of c) is the hanging wall."""
    f = _tri(fault)
    f = pv.PolyData(np.asarray(f.points) - origin, f.faces).clean(tolerance=0.0, absolute=True)
    f = f.compute_normals(cell_normals=True, point_normals=False, consistent_normals=True,
                          auto_orient_normals=False, split_vertices=False)
    areas = f.compute_cell_sizes(length=False, volume=False).cell_data["Area"]
    nc = np.asarray(f.cell_data["Normals"])
    n_up = nc * np.sign(nc[:, 2:3] + 1e-12)  # normals turned upwards: horizontal part = dip direction
    xy = np.asarray(f.points[:, :2])
    ctr = xy.mean(axis=0)
    nh = np.sum(n_up[:, :2] * areas[:, None], axis=0)
    if np.linalg.norm(nh) > 0.1 * float(np.sum(areas)):
        t0 = np.array([-nh[1], nh[0]]) / np.linalg.norm(nh)
    else:  # sub-horizontal fault: map PCA
        _, _, vt = np.linalg.svd(xy - ctr, full_matrices=False)
        t0 = vt[0]
    u = (xy - ctr) @ t0
    nb = max(4, int(np.ptp(u) / 250.0))
    edges = np.linspace(u.min(), u.max(), nb + 1)
    idx = np.clip(np.searchsorted(edges, u) - 1, 0, nb - 1)
    cen = np.array([xy[idx == i].mean(axis=0) for i in range(nb) if np.any(idx == i)])
    # strong smoothing (about 3 km): walls and extension directions bend gently, so the strips grown
    # perpendicular to the line do not converge and cross on the inside of a bend
    k = max(2, min(6, (len(cen) - 1) // 2))
    for _ in range(3):
        pad = np.r_[2 * cen[:1] - cen[k:0:-1], cen, 2 * cen[-1:] - cen[-2:-k - 2:-1]]
        cen = np.array([pad[i:i + 2 * k + 1].mean(axis=0) for i in range(len(cen))])
    d0 = (cen[1] - cen[0]) / np.linalg.norm(cen[1] - cen[0])
    d1 = (cen[-1] - cen[-2]) / np.linalg.norm(cen[-1] - cen[-2])
    cen = np.vstack([cen[0] - d0 * LINE_EXT, cen, cen[-1] + d1 * LINE_EXT])
    s = np.r_[0.0, np.cumsum(np.linalg.norm(np.diff(cen, axis=0), axis=1))]
    sd = np.arange(0.0, s[-1], 20.0)
    line = np.c_[np.interp(sd, s, cen[:, 0]), np.interp(sd, s, cen[:, 1])]
    tan = np.gradient(line, axis=0)
    tan /= np.maximum(np.linalg.norm(tan, axis=1, keepdims=True), 1e-12)
    nrm = np.c_[-tan[:, 1], tan[:, 0]]
    fd = {"mesh": f, "line": line, "arc": sd, "tan": tan, "nrm": nrm, "tree": cKDTree(line),
          "a_start": float(s[1]), "length": float(s[-2] - s[1]),
          "z": (float(f.points[:, 2].min()), float(f.points[:, 2].max())),
          "bounds": np.asarray(f.bounds)}
    # hanging wall = the side the fault dips towards
    _, i = fd["tree"].query(np.asarray(f.cell_centers().points)[:, :2])
    fd["hw_c"] = 1.0 if np.sum(np.sum(n_up[:, :2] * nrm[i], axis=1) * areas) >= 0 else -1.0
    # fault profile: per station along strike, the fault's across position as a straight line in
    # depth, c = c0 + k * z (smoothed along strike). The box walls are parallel to it, so in section
    # the box is a parallelogram that follows the fault dip.
    fa_, fc_ = along_across(np.asarray(f.points), fd)
    fz_ = np.asarray(f.points[:, 2])
    st = np.arange(fd["a_start"], fd["a_start"] + fd["length"] + 1.0, 250.0)
    c0 = np.full(len(st), np.nan)
    kk = np.zeros(len(st))
    for j, a in enumerate(st):
        m = np.abs(fa_ - a) < 400.0
        if m.sum() < 3:
            continue
        if np.ptp(fz_[m]) > 50.0:
            kk[j], c0[j] = np.polyfit(fz_[m], fc_[m], 1)
        else:
            c0[j] = fc_[m].mean()
    ok = ~np.isnan(c0)
    if ok.any():
        c0 = np.interp(st, st[ok], c0[ok])
        kk = np.interp(st, st[ok], kk[ok])
        kz = np.median(fz_)  # smooth the position at mid depth and the slope separately
        cm = c0 + kk * kz
        for _ in range(3):
            cm = _running_mean(cm, 3)
            kk = _running_mean(kk, 3)
        c0 = cm - kk * kz
    else:
        c0 = np.zeros(len(st))
    fd["prof_a"], fd["prof_c0"], fd["prof_k"] = st, c0, kk
    return fd


def _running_mean(x, k):
    if len(x) < 2 * k + 1:
        return np.full_like(x, x.mean())
    pad = np.r_[np.repeat(x[:1], k), x, np.repeat(x[-1:], k)]
    return np.convolve(pad, np.ones(2 * k + 1) / (2 * k + 1), mode="valid")


def fault_c(fd: dict, a, z):
    """Across-strike position of the fault (straight-in-depth profile) at along-strike a and depth z."""
    return np.interp(a, fd["prof_a"], fd["prof_c0"]) + np.interp(a, fd["prof_a"], fd["prof_k"]) * z


def along_across(points: np.ndarray, fd: dict):
    """Map coordinates along the fault guide line: a (along strike), c (across, + = left)."""
    _, i = fd["tree"].query(points[:, :2])
    d = points[:, :2] - fd["line"][i]
    return fd["arc"][i] + np.sum(d * fd["tan"][i], axis=1), np.sum(d * fd["nrm"][i], axis=1)


def prepare_horizon(horizon, origin: np.ndarray) -> dict:
    H = _tri(horizon)
    P = np.asarray(H.points, dtype=np.float64) - origin
    Hp = pv.PolyData(P, H.faces)
    return {"H": H, "P": P, "faces": H.faces, "h": _edge_length(Hp), "origin": origin}


def ramp_points(hp: dict, fd: dict):
    """Auto-fit helper: (a, c, z) of the horizon points lying on the fault (the ramp), or None."""
    P = hp["P"]
    b = fd["bounds"]
    near = ((P[:, 0] > b[0] - RAMP_DIST) & (P[:, 0] < b[1] + RAMP_DIST)
            & (P[:, 1] > b[2] - RAMP_DIST) & (P[:, 1] < b[3] + RAMP_DIST))
    if not near.any():
        return None
    s = np.full(len(P), np.inf)
    s[near] = pv.PolyData(P[near]).compute_implicit_distance(fd["mesh"])["implicit_distance"]
    Hn = pv.PolyData(P, hp["faces"]).compute_normals(point_normals=True, cell_normals=False,
                                                     split_vertices=False)
    dip = np.degrees(np.arccos(np.clip(np.abs(Hn.point_data["Normals"][:, 2]), 0, 1)))
    ramp = ((np.abs(s) < RAMP_DIST) & (dip > RAMP_DIP)) | (np.abs(s) < CONTACT_DIST)
    if ramp.sum() < 5:
        return None
    a, c = along_across(P[ramp], fd)
    if np.ptp(a) < MIN_RAMP_LENGTH:
        return None
    return a, c - fault_c(fd, a, P[ramp, 2]), P[ramp, 2]


def auto_box(fd: dict, horizons: List[dict], margin: float = 100.0) -> Optional[dict]:
    """Box around the ramps of all given horizons (+ margin); None if no horizon has a ramp."""
    pts = [r for r in (ramp_points(hp, fd) for hp in horizons) if r is not None]
    if not pts:
        return None
    a = np.concatenate([p[0] for p in pts])
    c = np.concatenate([p[1] for p in pts])
    z = np.concatenate([p[2] for p in pts])
    return {"lo": float(np.percentile(c, 1)) - margin, "hi": float(np.percentile(c, 99)) + margin,
            "a0": float(a.min()) - margin, "a1": float(a.max()) + margin,
            "z0": float(z.min()) - 50.0, "z1": float(z.max()) + 50.0}


def default_box(fd: dict) -> dict:
    return {"lo": -500.0, "hi": 500.0, "a0": fd["a_start"], "a1": fd["a_start"] + fd["length"],
            "z0": fd["z"][0], "z1": fd["z"][1]}


def box_grid(fd: dict, box: dict, origin: np.ndarray, grid: Optional[pv.StructuredGrid] = None):
    """The box as a pyvista StructuredGrid (updated in place if given)."""
    n = max(2, int(np.ceil((box["a1"] - box["a0"]) / 100.0)) + 1)
    a = np.linspace(box["a0"], box["a1"], n)
    base = np.c_[np.interp(a, fd["arc"], fd["line"][:, 0]), np.interp(a, fd["arc"], fd["line"][:, 1])]
    i = np.clip(np.searchsorted(fd["arc"], a), 0, len(fd["arc"]) - 1)
    nrm = fd["nrm"][i]
    X = np.empty((n, 2, 2))
    Y = np.empty((n, 2, 2))
    Z = np.empty((n, 2, 2))
    for j, cc in enumerate((box["lo"], box["hi"])):
        for k, z in enumerate((box["z0"], box["z1"])):
            cw = cc + fault_c(fd, a, z)  # walls parallel to the fault profile
            X[:, j, k] = base[:, 0] + cw * nrm[:, 0] + origin[0]
            Y[:, j, k] = base[:, 1] + cw * nrm[:, 1] + origin[1]
            Z[:, j, k] = z + origin[2]
    new = pv.StructuredGrid(X, Y, Z)
    if grid is None:
        return new
    grid.deep_copy(new)
    return grid


def box_field(a, c, z, box):
    """c: across distance from the fault (at the same depth). < 0 inside the box. Returns (g, on_long_wall, side) with side = sign of c from the box middle."""
    g_c = np.maximum(box["lo"] - c, c - box["hi"])
    g_o = np.maximum.reduce([box["a0"] - a, a - box["a1"], box["z0"] - z, z - box["z1"]])
    side = np.sign(c - 0.5 * (box["lo"] + box["hi"]))
    side[side == 0] = 1.0
    return np.maximum(g_c, g_o), g_c >= g_o, side


def _fault_side_distance(fd, points, a, c):
    """Signed distance of points from the fault: the real fault surface where the closest fault point
    is inside the surface, the fault's dip profile (horizontal distance) past its edges and tips,
    where the distance to an open surface has no reliable side. Sign: + on the side of +c."""
    fm = fd["mesh"]
    if "edge_tree" not in fd:
        e = fm.extract_feature_edges(boundary_edges=True, feature_edges=False, manifold_edges=False,
                                     non_manifold_edges=False)
        ep = [np.asarray(e.points)]
        if e.n_cells:  # densify the edge so the distance to it is exact enough
            L = e.lines.reshape(-1, 3)[:, 1:]
            for f in np.linspace(0.1, 0.9, 9):
                ep.append(e.points[L[:, 0]] * (1 - f) + e.points[L[:, 1]] * f)
        fd["edge_tree"] = cKDTree(np.vstack(ep))
        # orientation of the surface normal relative to +c
        n = fm.cell_data["Normals"] if "Normals" in fm.cell_data else fm.compute_normals(
            cell_normals=True, point_normals=False)["Normals"]
        _, i = fd["tree"].query(np.asarray(fm.cell_centers().points)[:, :2])
        fd["mesh_sign"] = 1.0 if np.sum(np.sum(n[:, :2] * fd["nrm"][i], axis=1)) >= 0 else -1.0
    prof = c - fault_c(fd, a, points[:, 2])
    sd = np.asarray(pv.PolyData(points).compute_implicit_distance(fm)["implicit_distance"]) * fd["mesh_sign"]
    _, cp = fm.find_closest_cell(points, return_closest_point=True)
    d_edge, _ = fd["edge_tree"].query(cp)
    return np.where(d_edge > 60.0, sd, prof)


def vertical_gap(lower: pv.PolyData, upper: pv.PolyData, origin: np.ndarray) -> np.ndarray:
    """For each vertex of `lower`: z of `upper` at the same x, y minus z of `lower` (NaN where they
    do not overlap in map view). Negative = the two surfaces cross there."""
    flat_lo = pv.PolyData(np.asarray(lower.points, dtype=np.float64) - origin, lower.faces)
    flat_up = pv.PolyData(np.asarray(upper.points, dtype=np.float64) - origin, upper.faces)
    flat_lo.points[:, 2] = 0.0
    flat_up.points[:, 2] = 0.0
    flat_up.point_data["_z"] = np.asarray(upper.points[:, 2], dtype=np.float64)
    probed = flat_lo.sample(flat_up)
    z = np.asarray(probed.point_data["_z"], dtype=np.float64).copy()
    z[~np.asarray(probed.point_data["vtkValidPointMask"]).astype(bool)] = np.nan
    return z - np.asarray(lower.points[:, 2], dtype=np.float64)


def _fill_smooth(st, x, k=2, passes=3):
    """Fill NaN stations by interpolation, then smooth along strike."""
    ok = ~np.isnan(x)
    if not ok.any():
        return None
    x = np.interp(st, st[ok], x[ok])
    for _ in range(passes):
        x = _running_mean(x, k)
    return x


def _block(P, F, ext, fd, box, fmesh, S, overshoot, max_dip, fit_radius, taper, h):
    """
    One block (side S of the box middle) of a horizon cut by one box.
    The horizon is NOT re-triangulated: its vertices inside the box keep their map position and get a
    new z from the plane that continues the intact block straight from the box wall (anchored on the
    wall, slope measured on the intact horizon behind it). The block is then trimmed where it has
    crossed the fault by `overshoot`. Near the box ends the change is tapered to zero, so the block
    joins the original horizon there without a step.
    Returns (points, tris, ext, info) or None.
    """
    a, c = along_across(P, fd)
    cr = c - fault_c(fd, a, P[:, 2])
    g, on_long, side = box_field(a, cr, P[:, 2], box)
    free = g < 0
    fixed = (~free) & (side == S)
    tri = F[np.all((free | fixed)[F], axis=1)]
    if len(tri) < 10 or not fixed[np.unique(tri)].any():
        return None
    mid = 0.5 * (box["lo"] + box["hi"])
    wc = box["hi"] if S > 0 else box["lo"]
    # vertices of this block on its long wall (the cut edge the plane starts from)
    e = np.r_[tri[:, [0, 1]], tri[:, [1, 2]], tri[:, [2, 0]]]
    adj = np.zeros(len(P), dtype=bool)
    adj[e[free[e[:, 0]] & fixed[e[:, 1]], 1]] = True
    adj[e[free[e[:, 1]] & fixed[e[:, 0]], 0]] = True
    wall = adj & on_long & (a >= box["a0"]) & (a <= box["a1"])

    step = max(2.0 * h, 100.0)
    st = np.arange(box["a0"], box["a1"] + step, step)
    w = np.ones(len(P))
    if taper > 0:
        w = np.clip(np.minimum(a - box["a0"], box["a1"] - a) / taper, 0.0, 1.0)
    # past the fault tips there is no fault: the change fades out there too (the throw dies out)
    beyond = np.maximum(fd["a_start"] - a, a - (fd["a_start"] + fd["length"]))
    w = np.minimum(w, np.clip(1.0 - beyond / max(taper, step), 0.0, 1.0))
    z_new = P[:, 2].copy()
    info = {"moved": 0.0, "short": 0.0}
    if wall.sum() >= 3:
        # wall line (map across position and z along strike)
        cw = np.full(len(st), np.nan)
        zw = np.full(len(st), np.nan)
        for j, s in enumerate(st):
            m = wall & (np.abs(a - s) <= step)
            if m.any():
                cw[j], zw[j] = c[m].mean(), P[m, 2].mean()
        cw = _fill_smooth(st, cw, k=1, passes=2)
        zw = _fill_smooth(st, zw, k=1, passes=2)
        # slope dz/dc of the intact block behind the wall
        behind = fixed & (S * (cr - wc) > 0) & (S * (cr - wc) <= fit_radius)
        half = max(0.5 * fit_radius, step)
        pc = np.full(len(st), np.nan)
        for j, s in enumerate(st):
            m = behind & (np.abs(a - s) <= half)
            if m.sum() >= 6:
                A = np.c_[np.ones(m.sum()), c[m] - c[m].mean(), a[m] - s]
                pc[j] = np.linalg.lstsq(A, P[m, 2], rcond=None)[0][1]
        pc = _fill_smooth(st, pc)
        if pc is None:
            pc = np.zeros(len(st))
        tmax = np.tan(np.radians(max_dip))
        pc = np.clip(pc, -tmax, tmax)
        fa = a[free]
        z_ext = np.interp(fa, st, zw) + np.interp(fa, st, pc) * (c[free] - np.interp(fa, st, cw))
        # the block's own side of the fault, and the horizontal distance from the fault (its dip
        # profile, which also continues past the fault tips, where the fault surface itself ends)
        own = float(np.sign(np.median(cr[wall]))) or S
        sd_e = _fault_side_distance(fd, np.c_[P[free, :2], z_ext], fa, c[free])
        # where the straight continuation does not reach the fault inside the box (box too narrow)
        # the horizon is not split: keep the original there, tapered along strike
        js = np.clip(np.round((fa - box["a0"]) / step).astype(int), 0, len(st) - 1)
        crossed = np.zeros(len(st), dtype=bool)
        crossed[js[own * sd_e < 0]] = True
        cnt = np.bincount(js, minlength=len(st))
        has = cnt > 0
        # stations with only a few points (edge of the horizon data) do not count
        bad_st = (cnt >= max(3, 0.25 * np.median(cnt[has]))) & ~crossed
        info["short"] = float(bad_st.sum()) / max(1, has.sum()) * 100.0
        if bad_st.any():
            d_bad = np.min(np.abs(a[:, None] - st[bad_st][None, :]), axis=1) - 0.5 * step
            w = np.minimum(w, np.clip(d_bad / max(taper, step), 0.0, 1.0))
        z_new[free] = P[free, 2] + w[free] * (z_ext - P[free, 2])
    else:
        w[:] = 0.0
        own = 1.0
    Q = P.copy()
    Q[:, 2] = z_new
    # trimming: through the fault by `overshoot` (tapered to the box middle where w < 1)
    t = np.maximum(S * (cr - mid), h)
    if free.any():
        fa = a[free]
        sd = _fault_side_distance(fd, Q[free], fa, c[free])
        wf = w[free]
        t[free] = wf * (own * sd + overshoot) + (1.0 - wf) * S * (cr[free] - mid)
    used = np.unique(tri)
    remap = -np.ones(len(P), dtype=int)
    remap[used] = np.arange(len(used))
    M = pv.PolyData(Q[used], np.c_[np.full(len(tri), 3), remap[tri]].ravel())
    moved = np.abs(z_new - P[:, 2]) > 0.5
    # keep the trim line off the vertices (no slivers): |t| below a fraction of the edge is pushed out
    t = np.where(np.abs(t) < 0.2 * h, np.where(t < 0, -0.2 * h, 0.2 * h), t)
    M.point_data["t"] = t[used]
    M.point_data["ext"] = np.maximum(ext[used], moved[used].astype(float))
    M.point_data["fixed"] = fixed[used].astype(float)
    K = M.clip_scalar(scalars="t", value=0.0, invert=False)
    K = K.extract_surface().triangulate().clean(tolerance=0.05 * h, absolute=True)
    if K.n_cells == 0:
        return None
    K = K.connectivity(extraction_mode="all")
    reg = np.asarray(K.point_data["RegionId"])
    keep_r = np.unique(reg[np.asarray(K.point_data["fixed"]) > 0.99])
    K = K.extract_points(np.isin(reg, keep_r), adjacent_cells=False).extract_surface().triangulate()
    if K.n_cells == 0:
        return None
    kp = np.asarray(K.points, dtype=np.float64)
    kf = _faces(K)
    kext = np.asarray(K.point_data["ext"])
    area = pv.PolyData(kp, np.c_[np.full(len(kf), 3), kf].ravel()).compute_cell_sizes(
        length=False, volume=False).cell_data["Area"]
    info["moved"] = float(np.sum(area[np.all(kext[kf] > 0.5, axis=1)])) / 1e6
    return kp, kf, kext, info


def cut_and_extend(hp: dict, faults: List[dict], boxes: List[Optional[dict]],
                   overshoot: float = 100.0, max_dip: float = 30.0, fit_radius: float = 1500.0,
                   taper: float = 500.0) -> dict:
    """
    For every fault with a box: split the horizon into its hanging-wall and footwall blocks, replace
    what is inside the box by the straight continuation of each block (same vertices, new z), and
    trim each block just past the fault. Outside the box nothing changes and the blocks stay
    connected to the original geometry (no gap). faults[k] from prepare_fault, boxes[k] its box.
    Returns dict(pieces=[{label, mesh}], removed, report=[...]); meshes in world coordinates with
    point data 'ext' (1 = moved).
    """
    P, h, origin = hp["P"], hp["h"], hp["origin"]
    act = [k for k, b in enumerate(boxes) if b is not None and b["hi"] - b["lo"] > 1.0
           and b["a1"] > b["a0"] and b["z1"] > b["z0"]]
    out = {"pieces": [], "removed": pv.PolyData(), "report": []}
    if not act:
        out["report"].append("no box")
        return out
    F0 = _faces(hp["H"])
    removed = np.zeros(len(P), dtype=bool)
    for k in act:
        a, c = along_across(P, faults[k])
        removed |= box_field(a, c - fault_c(faults[k], a, P[:, 2]), P[:, 2], boxes[k])[0] < 0
    if not removed.any():
        out["report"].append("not inside the box (left unchanged)")
        return out
    pieces = [("", P, F0, np.zeros(len(P)))]
    lines = []
    for k in act:
        fd, bx = faults[k], boxes[k]
        new = []
        for name, Pp, Fp, ep in pieces:
            a, c = along_across(Pp, fd)
            if not (box_field(a, c - fault_c(fd, a, Pp[:, 2]), Pp[:, 2], bx)[0] < 0).any():
                new.append((name, Pp, Fp, ep))
                continue
            for S in (1.0, -1.0):
                r = _block(Pp, Fp, ep, fd, bx, fd["mesh"], S, overshoot, max_dip, fit_radius, taper, h)
                if r is None:
                    continue
                lb = (name + "_" if name else "") + ("HW" if S == fd["hw_c"] else "FW")
                new.append((lb, r[0], r[1], r[2]))
                txt = f"   {lb}: {r[3]['moved']:.2f} km2 rebuilt"
                if r[3]["short"] > 0:
                    txt += (f"; does not reach the fault inside the box on {r[3]['short']:.0f}% of the "
                            f"strike: kept as the original there (widen the box if the fault cuts it)")
                else:
                    txt += f"; reaches {overshoot:.0f} m past the fault everywhere"
                lines.append(txt)
        pieces = new
    for name, Pp, Fp, ep in pieces:
        mesh = pv.PolyData(Pp + origin, np.c_[np.full(len(Fp), 3), Fp].ravel())
        mesh.point_data["ext"] = ep
        out["pieces"].append({"label": name or "part", "mesh": mesh})
    rem_tris = F0[np.any(removed[F0], axis=1)]
    out["removed"] = pv.PolyData(P + origin, np.c_[np.full(len(rem_tris), 3), rem_tris].ravel())
    rem_area = float(out["removed"].compute_cell_sizes(length=False, volume=False).cell_data["Area"].sum())
    out["report"].append(f"{rem_area / 1e6:.2f} km2 inside the box; pieces: "
                         + ", ".join(p["label"] for p in out["pieces"]))
    out["report"].extend(lines)
    return out


# ------------------------------------------------------------------------------------------------
# GUI
# ------------------------------------------------------------------------------------------------


def _lut(colors):
    lut = pv.LookupTable()
    lut.values = np.array([[*(np.array(c) * 255), 255] for c in colors], dtype=np.uint8)
    lut.scalar_range = (0, len(colors) - 1)
    return lut


class _SliderSpin(QWidget):
    """Slider + spin box (metres) kept in sync."""

    def __init__(self, lo, hi, val, step=10, parent=None):
        super().__init__(parent)
        hb = QHBoxLayout(self)
        hb.setContentsMargins(0, 0, 0, 0)
        self.slider = QSlider(Qt.Horizontal)
        self.slider.setRange(lo, hi)
        self.slider.setSingleStep(step)
        self.slider.setPageStep(step * 5)
        self.slider.setValue(val)
        self.spin = QSpinBox()
        self.spin.setRange(lo, hi)
        self.spin.setSingleStep(step)
        self.spin.setSuffix(" m")
        self.spin.setValue(val)
        self.slider.valueChanged.connect(self.spin.setValue)
        self.spin.valueChanged.connect(self.slider.setValue)
        hb.addWidget(self.slider, 1)
        hb.addWidget(self.spin)

    def value(self):
        return self.spin.value()

    def set(self, v):
        v = int(v)
        if v < self.spin.minimum() or v > self.spin.maximum():
            lo, hi = min(v, self.spin.minimum()), max(v, self.spin.maximum())
            self.spin.setRange(lo, hi)
            self.slider.setRange(lo, hi)
        self.spin.setValue(v)



class FaultCutDialog(QDialog):
    def __init__(self, view):
        super().__init__(view)
        self.view = view
        self.coll = view.parent.geol_coll
        self.setWindowTitle("Cut horizons at faults (box + planar extension)")
        self.setWindowFlag(Qt.Tool, True)
        self.setAttribute(Qt.WA_DeleteOnClose, True)
        self.origin = None
        self.fd: Dict[str, dict] = {}  # prepared faults
        self.hp: Dict[str, dict] = {}  # prepared horizons
        self.boxes: Dict[str, dict] = {}  # box per fault uid
        self.grids: Dict[str, pv.StructuredGrid] = {}
        self.results: Dict[str, dict] = {}
        self.overlay_names: List[str] = []
        self.hidden: List[str] = []
        self._loading = False
        self._build_ui()
        self._populate()
        self.fault_list.itemChanged.connect(self._faults_changed)
        self.hor_list.itemChanged.connect(self._horizons_changed)
        self._faults_changed()

    # --- UI ------------------------------------------------------------------------------------
    def _build_ui(self):
        lay = QVBoxLayout(self)
        lay.addWidget(QLabel("Faults:"))
        self.fault_list = QListWidget()
        self.fault_list.setMaximumHeight(100)
        lay.addWidget(self.fault_list)
        lay.addWidget(QLabel("Horizons to cut:"))
        self.hor_list = QListWidget()
        self.hor_list.setMaximumHeight(130)
        lay.addWidget(self.hor_list)

        g = QGroupBox("Box (red, live) - everything of the horizons inside it is removed")
        f = QFormLayout(g)
        self.fault_combo = QComboBox()
        self.fault_combo.currentIndexChanged.connect(self._load_box)
        f.addRow("Box of fault", self.fault_combo)
        self.s_fw = _SliderSpin(-3000, 5000, 500)
        self.s_fw.setToolTip("Horizontal distance of the footwall-side wall from the fault, at every depth "
                             "(the wall is parallel to the fault dip)")
        f.addRow("Footwall wall", self.s_fw)
        self.s_hw = _SliderSpin(-3000, 5000, 500)
        self.s_hw.setToolTip("Horizontal distance of the hanging-wall-side wall from the fault, at every "
                             "depth (the wall is parallel to the fault dip)")
        f.addRow("Hanging-wall wall", self.s_hw)
        self.s_a0 = _SliderSpin(-5000, 60000, 0, step=50)
        self.s_a0.setToolTip("Start of the box along the fault (0 = first fault tip)")
        f.addRow("Start along strike", self.s_a0)
        self.s_a1 = _SliderSpin(-5000, 60000, 10000, step=50)
        self.s_a1.setToolTip("End of the box along the fault")
        f.addRow("End along strike", self.s_a1)
        self.s_z1 = _SliderSpin(-15000, 3000, -500)
        f.addRow("Top (z)", self.s_z1)
        self.s_z0 = _SliderSpin(-15000, 3000, -3000)
        f.addRow("Bottom (z)", self.s_z0)
        self.auto_btn = QPushButton("Auto-fit box to the ramps of the checked horizons")
        self.auto_btn.clicked.connect(self._auto_fit)
        f.addRow(self.auto_btn)
        lay.addWidget(g)
        for sl in (self.s_fw, self.s_hw, self.s_a0, self.s_a1, self.s_z1, self.s_z0):
            sl.spin.valueChanged.connect(self._box_changed)

        g2 = QGroupBox("Rebuild inside the box (each block continues straight to the fault)")
        f2 = QFormLayout(g2)
        self.s_over = _SliderSpin(0, 1000, 100)
        self.s_over.setToolTip("How far each block reaches past the fault")
        f2.addRow("Overshoot past fault", self.s_over)
        self.s_dip = _SliderSpin(0, 60, 30, step=1)
        self.s_dip.spin.setSuffix(" deg")
        self.s_dip.setToolTip("The extension follows the dip of the horizon behind the wall, but never "
                              "steeper than this (0 = horizontal)")
        f2.addRow("Max extension dip", self.s_dip)
        self.s_fit = _SliderSpin(100, 5000, 1500, step=50)
        self.s_fit.setToolTip("How much intact horizon behind the wall is used to measure its dip: "
                              "larger = ignores local drag near the fault")
        f2.addRow("Dip measured over", self.s_fit)
        self.s_taper = _SliderSpin(0, 3000, 500, step=50)
        self.s_taper.setToolTip("Along strike, the change fades out over this distance at the two box "
                                "ends, so the blocks join the original horizon there without a step")
        f2.addRow("Blend at box ends", self.s_taper)
        lay.addWidget(g2)
        for sl in (self.s_over, self.s_dip, self.s_fit, self.s_taper):
            sl.spin.valueChanged.connect(self._invalidate)
        lay.addWidget(QLabel("Preview: orange = hanging wall, blue = footwall, green = rebuilt part."))

        hb = QHBoxLayout()
        self.preview_btn = QPushButton("Preview cut")
        self.preview_btn.clicked.connect(self.preview)
        self.apply_btn = QPushButton("Apply")
        self.apply_btn.setEnabled(False)
        self.apply_btn.clicked.connect(self.apply)
        self.clear_btn = QPushButton("Clear")
        self.clear_btn.clicked.connect(self.clear)
        hb.addWidget(self.preview_btn)
        hb.addWidget(self.apply_btn)
        hb.addWidget(self.clear_btn)
        lay.addLayout(hb)

        self.report = QPlainTextEdit()
        self.report.setReadOnly(True)
        self.report.setMinimumHeight(140)
        fnt = self.report.font()
        fnt.setFamily("Consolas")
        self.report.setFont(fnt)
        lay.addWidget(self.report)
        self.resize(520, 780)

    def _populate(self):
        fault_pts = []
        for _, row in self.coll.df.iterrows():
            if str(row.get("topology", "")) != "TriSurf":
                continue
            uid = row["uid"]
            name = str(row.get("name", uid))
            is_fault = "fault" in str(row.get("role", "")).lower() or "fault" in name.lower()
            act = self.view.get_actor_by_uid(uid)
            shown = act is not None and bool(act.GetVisibility())
            for lst, check in ((self.fault_list, is_fault and shown), (self.hor_list, (not is_fault) and shown)):
                it = QListWidgetItem(name)
                it.setData(Qt.UserRole, uid)
                it.setFlags(it.flags() | Qt.ItemIsUserCheckable)
                it.setCheckState(Qt.Checked if check else Qt.Unchecked)
                lst.addItem(it)
            if is_fault:
                try:
                    b = pv.wrap(self.coll.get_uid_vtk_obj(uid)).bounds
                    fault_pts.append([(b[0] + b[1]) / 2, (b[2] + b[3]) / 2])
                except Exception:
                    pass
        if not fault_pts:  # any surface will do
            for i in range(self.hor_list.count()):
                try:
                    b = pv.wrap(self.coll.get_uid_vtk_obj(self.hor_list.item(i).data(Qt.UserRole))).bounds
                    fault_pts.append([(b[0] + b[1]) / 2, (b[2] + b[3]) / 2])
                    break
                except Exception:
                    pass
        c = np.mean(fault_pts, axis=0) if fault_pts else np.zeros(2)
        self.origin = np.r_[c, 0.0]

    @staticmethod
    def _checked(lst):
        return [lst.item(i).data(Qt.UserRole) for i in range(lst.count())
                if lst.item(i).checkState() == Qt.Checked]

    def _selection(self):
        fu = self._checked(self.fault_list)
        hu = [u for u in self._checked(self.hor_list) if u not in fu]
        return fu, hu

    def _horizon(self, u):
        if u not in self.hp:
            self.hp[u] = prepare_horizon(self.coll.get_uid_vtk_obj(u), self.origin)
        return self.hp[u]

    # --- boxes -----------------------------------------------------------------------------------
    def _grid_name(self, u):
        return f"{OVERLAY_PREFIX}box_{u}"

    def _faults_changed(self, *_):
        self._invalidate()
        fu, hu = self._selection()
        for u in list(self.grids):
            if u not in fu:
                try:
                    self.view.plotter.remove_actor(self._grid_name(u), render=False)
                except Exception:
                    pass
                del self.grids[u]
        msgs = []
        for u in fu:
            if u not in self.fd:
                try:
                    self.fd[u] = prepare_fault(self.coll.get_uid_vtk_obj(u), self.origin)
                except Exception as e:
                    msgs.append(f"{self.coll.get_uid_name(u)}: cannot use as fault ({e})")
                    continue
            if u not in self.boxes:
                self.boxes[u] = self._fit(u, hu) or default_box(self.fd[u])
            if u not in self.grids:
                self.grids[u] = box_grid(self.fd[u], self.boxes[u], self.origin)
                self.view.plotter.add_mesh(self.grids[u], name=self._grid_name(u), color=COL_BUF,
                                           opacity=0.25, pickable=False, reset_camera=False, render=False,
                                           show_edges=True, edge_color=COL_BUF, line_width=1)
        self._loading = True
        cur = self.fault_combo.currentData()
        self.fault_combo.clear()
        for u in fu:
            if u in self.fd:
                self.fault_combo.addItem(self.coll.get_uid_name(u), u)
        if cur is not None and self.fault_combo.findData(cur) >= 0:
            self.fault_combo.setCurrentIndex(self.fault_combo.findData(cur))
        self._loading = False
        self._load_box()
        if msgs:
            self.report.setPlainText("\n".join(msgs))
        self.view.plotter.render()

    def _horizons_changed(self, *_):
        self._invalidate()

    def _fit(self, u, hu):
        hs = []
        for h in hu:
            try:
                hs.append(self._horizon(h))
            except Exception:
                pass
        return auto_box(self.fd[u], hs) if hs else None

    def _auto_fit(self):
        u = self.fault_combo.currentData()
        if u is None:
            self.report.setPlainText("Check a fault first.")
            return
        self.report.setPlainText("Finding the ramps...")
        self.report.repaint()
        b = self._fit(u, self._selection()[1])
        if b is None:
            self.report.setPlainText("No ramp found on the checked horizons along this fault: "
                                     "set the box by hand.")
            return
        self.boxes[u] = b
        self._load_box()
        self._update_grid(u)
        self._invalidate()
        self.report.setPlainText("Box fitted to the ramps (+100 m on each side). Adjust it if needed.")
        self.view.plotter.render()

    def _load_box(self, *_):
        """Current fault's box -> sliders."""
        if self._loading:
            return
        u = self.fault_combo.currentData()
        if u is None or u not in self.boxes:
            return
        b, fd = self.boxes[u], self.fd[u]
        hw = fd["hw_c"]
        c_hw, c_fw = (b["hi"], b["lo"]) if hw > 0 else (b["lo"], b["hi"])
        self._loading = True
        self.s_hw.set(int(round(hw * c_hw)))
        self.s_fw.set(int(round(-hw * c_fw)))
        self.s_a0.set(int(round(b["a0"] - fd["a_start"])))
        self.s_a1.set(int(round(b["a1"] - fd["a_start"])))
        self.s_z1.set(int(round(b["z1"] + self.origin[2])))
        self.s_z0.set(int(round(b["z0"] + self.origin[2])))
        self._loading = False

    def _box_changed(self, *_):
        """Sliders -> current fault's box (live)."""
        if self._loading:
            return
        u = self.fault_combo.currentData()
        if u is None:
            return
        fd = self.fd[u]
        hw = fd["hw_c"]
        c_hw = hw * self.s_hw.value()
        c_fw = -hw * self.s_fw.value()
        self.boxes[u] = {"lo": float(min(c_hw, c_fw)), "hi": float(max(c_hw, c_fw)),
                         "a0": fd["a_start"] + self.s_a0.value(), "a1": fd["a_start"] + self.s_a1.value(),
                         "z0": float(self.s_z0.value()) - self.origin[2],
                         "z1": float(self.s_z1.value()) - self.origin[2]}
        self._update_grid(u)
        self._invalidate()
        self.view.plotter.render()

    def _update_grid(self, u):
        if u in self.grids:
            box_grid(self.fd[u], self.boxes[u], self.origin, self.grids[u])

    def _invalidate(self, *_):
        if self.results or self.overlay_names:
            self.clear(render=False)
            self.report.appendPlainText("Settings changed: press Preview cut again.")

    def _remove_boxes(self):
        for u in list(self.grids):
            try:
                self.view.plotter.remove_actor(self._grid_name(u), render=False)
            except Exception:
                pass
        self.grids = {}

    # --- preview / apply ---------------------------------------------------------------------
    def preview(self):
        fu, hu = self._selection()
        fu = [u for u in fu if u in self.fd]
        if not fu or not hu:
            self.report.setPlainText("Check at least one fault and one horizon.")
            return
        self.clear(render=False)
        self.report.setPlainText("Cutting...")
        self.report.repaint()
        ov = float(self.s_over.value())
        out = [f"Overshoot {ov:.0f} m, max dip {self.s_dip.value()} deg, dip over {self.s_fit.value()} m", ""]
        lut = _lut([COL_FW, COL_HW, COL_EXT])
        faults = [self.fd[u] for u in fu]
        boxes = [self.boxes.get(u) for u in fu]
        for u in hu:
            name = self.coll.get_uid_name(u)
            try:
                r = cut_and_extend(self._horizon(u), faults, boxes, ov, float(self.s_dip.value()),
                                   float(self.s_fit.value()), float(self.s_taper.value()))
            except Exception as ex:
                out.append(f"{name}: FAILED ({ex})")
                continue
            out.append(f"{name}: " + "\n".join(r["report"]))
            if not r["pieces"]:
                continue
            self.results[u] = r
            self._hide_original(u)
            for k, p in enumerate(r["pieces"]):
                m = p["mesh"].copy()
                side = 1.0 if p["label"].split("_")[-1].startswith("HW") else 0.0
                m.point_data["cls"] = np.where(m.point_data["ext"] > 0.5, 2.0, side)
                self._add(f"{OVERLAY_PREFIX}{u}_{k}", m, scalars="cls", cmap=lut, clim=(0, 2),
                          show_scalar_bar=False, interpolate_before_map=False)
        out.extend(self._crossing_check(faults))
        self.report.setPlainText("\n".join(out))
        for ln in out:
            try:
                self.view.print_terminal(ln)
            except Exception:
                pass
        self.apply_btn.setEnabled(bool(self.results))
        self.view.plotter.render()

    def _crossing_check(self, faults):
        """Report where two rebuilt blocks of the same side cross each other (bad for TetGen)."""
        out = []
        if len(self.results) < 2 or not faults:
            return out
        origin, fd = self.origin, faults[0]
        labels = sorted({p["label"] for r in self.results.values() for p in r["pieces"]})
        for lb in labels:
            ms = []
            for u, r in self.results.items():
                for p in r["pieces"]:
                    if p["label"] == lb:
                        ms.append((float(np.median(p["mesh"].points[:, 2])), self.coll.get_uid_name(u), p["mesh"]))
            ms.sort(key=lambda x: -x[0])
            for (_, nu, mu), (_, nl, ml) in zip(ms[:-1], ms[1:]):
                gap = vertical_gap(ml, mu, origin)
                bad = np.isfinite(gap) & (gap < 0)
                if not bad.any():
                    continue
                a, _ = along_across(np.asarray(ml.points[bad]) - origin, fd)
                a = np.sort(a - fd["a_start"])
                br = np.r_[0, np.nonzero(np.diff(a) > 500.0)[0] + 1, len(a)]
                where = ", ".join(f"{a[i]:.0f}-{a[j - 1]:.0f} m" for i, j in zip(br[:-1], br[1:]))
                out.append(f"WARNING {lb}: {nl} crosses above {nu} at {bad.sum()} points "
                           f"(down to {-gap[bad].min():.0f} m), along strike at {where}. "
                           f"Raise 'Dip measured over' or lower 'Max extension dip' (local drag next to the wall), or move the box there.")
        if not out:
            out.append("No crossings between the rebuilt blocks.")
        return [""] + out

    def apply(self):
        from ..entities_factory import TriSurf

        created = 0
        for u, r in self.results.items():
            for p in r["pieces"]:
                obj = TriSurf()
                obj.DeepCopy(pv.PolyData(np.asarray(p["mesh"].points, dtype=np.float64), p["mesh"].faces))
                d = deepcopy(self.coll.entity_dict)
                d["name"] = f"{self.coll.get_uid_name(u)}_{p['label']}"
                d["topology"] = "TriSurf"
                d["role"] = self.coll.get_uid_role(u)
                d["feature"] = self.coll.get_uid_feature(u)
                d["scenario"] = self.coll.get_uid_scenario(u)
                d["properties_names"] = []
                d["properties_components"] = []
                d["vtk_obj"] = obj
                self.coll.add_entity_from_dict(entity_dict=d)
                created += 1
        orig = list(self.results)
        self.clear()
        for u in orig:
            act = self.view.get_actor_by_uid(u)
            if act is not None:
                act.SetVisibility(False)
        msg = f"Created {created} piece(s) (<name>_HW / <name>_FW). Originals hidden in this view."
        self.report.appendPlainText("\n" + msg)
        try:
            self.view.print_terminal(msg)
        except Exception:
            pass
        self.view.plotter.render()

    # --- overlays ----------------------------------------------------------------------------
    def _hide_original(self, u):
        act = self.view.get_actor_by_uid(u)
        if act is not None and act.GetVisibility():
            act.SetVisibility(False)
            self.hidden.append(u)

    def _add(self, name, mesh, **kw):
        self.view.plotter.add_mesh(mesh, name=name, pickable=False, reset_camera=False, render=False, **kw)
        self.overlay_names.append(name)

    def clear(self, render=True):
        for n in self.overlay_names:
            try:
                self.view.plotter.remove_actor(n, render=False)
            except Exception:
                pass
        self.overlay_names = []
        for u in self.hidden:
            act = self.view.get_actor_by_uid(u)
            if act is not None:
                act.SetVisibility(True)
        self.hidden = []
        self.results = {}
        self.apply_btn.setEnabled(False)
        if render:
            self.view.plotter.render()

    def closeEvent(self, event):
        self._remove_boxes()
        self.clear()
        super().closeEvent(event)

    def reject(self):
        self._remove_boxes()
        self.clear()
        super().reject()


def open_fault_cut_dialog(view) -> FaultCutDialog:
    dlg = getattr(view, "fault_cut_dialog", None)
    try:
        if dlg is not None and dlg.isVisible():
            dlg.raise_()
            return dlg
    except RuntimeError:
        pass
    dlg = FaultCutDialog(view)
    view.fault_cut_dialog = dlg
    dlg.show()
    return dlg
