"""fault_cut.py
PZero© Andrea Bistacchi

Cut horizons at faults: remove the fault "ramp" inside a user-controlled box and extend the horizon
straight through the fault.

Interpretation grids (e.g. Petrel horizons) are continuous across faults: near the fault the horizon
drapes down the fault plane as an interpolated ramp, almost parallel to the fault and to the other
horizons, and that geometry cannot be meshed.

1. Box: one box per fault, with vertical walls parallel to the fault trace (the centre line of the
   fault's map footprint, smoothed) and a flat top and bottom. Its six faces are set in the dialog
   (footwall wall, hanging-wall wall, along-strike start and end, top, bottom), live in the view;
   "Auto-fit" sets them from the ramps found on the selected horizons. Only horizon parts INSIDE
   the box are removed; everything outside keeps its original vertices.
2. Extension: from the two long walls only, each block is grown back as a planar strip (following
   the idea of TriSurf.boundary_dilation, A. Bistacchi: the cut edge moves outwards in the plane of
   the horizon). Each edge vertex gets one fixed direction - straight across the box, with the
   slope of a plane fitted to the intact horizon behind it (max 30 degrees). Its length is
   automatic: through the fault plus the overshoot, and the strip never leaves the box (far wall,
   top, bottom).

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
MAX_EXTENSION = 3000.0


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
    return fd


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
    return a, c, P[ramp, 2]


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
            X[:, j, k] = base[:, 0] + cc * nrm[:, 0] + origin[0]
            Y[:, j, k] = base[:, 1] + cc * nrm[:, 1] + origin[1]
            Z[:, j, k] = z + origin[2]
    new = pv.StructuredGrid(X, Y, Z)
    if grid is None:
        return new
    grid.deep_copy(new)
    return grid


def box_field(a, c, z, box):
    """< 0 inside the box. Returns (g, on_long_wall, side) with side = sign of c from the box middle."""
    g_c = np.maximum(box["lo"] - c, c - box["hi"])
    g_o = np.maximum.reduce([box["a0"] - a, a - box["a1"], box["z0"] - z, z - box["z1"]])
    side = np.sign(c - 0.5 * (box["lo"] + box["hi"]))
    side[side == 0] = 1.0
    return np.maximum(g_c, g_o), g_c >= g_o, side


def _components(n_points: int, tris: np.ndarray) -> np.ndarray:
    """Connected-component label per triangle."""
    from scipy.sparse import coo_matrix
    from scipy.sparse.csgraph import connected_components

    i = np.r_[tris[:, 0], tris[:, 1], tris[:, 2]]
    j = np.r_[tris[:, 1], tris[:, 2], tris[:, 0]]
    A = coo_matrix((np.ones(len(i)), (i, j)), shape=(n_points, n_points))
    _, lab = connected_components(A, directed=False)
    return lab[tris[:, 0]]


def _front_edges(tris: np.ndarray, cut: np.ndarray) -> np.ndarray:
    """Directed boundary edges (a, b, opposite vertex) whose two ends are on the cut."""
    d = np.vstack([tris[:, [0, 1, 2]], tris[:, [1, 2, 0]], tris[:, [2, 0, 1]]])
    key = np.sort(d[:, :2], axis=1)
    _, inv, cnt = np.unique(key, axis=0, return_inverse=True, return_counts=True)
    bnd = d[cnt[inv.ravel()] == 1]
    return bnd[cut[bnd[:, 0]] & cut[bnd[:, 1]]]



def extend_front(points: np.ndarray, tris: np.ndarray, front: np.ndarray, dmap: np.ndarray,
                 room: np.ndarray, zlo: np.ndarray, zhi: np.ndarray, length_fn, h: float, radius: float = 500.0, max_dip: float = 30.0,
                 smooth_iter: int = 5, min_chain: int = 6):
    """
    Planar extension of the cut edge (boundary dilation with one fixed direction per vertex).
    front: directed boundary edges (a, b, c). dmap: unit map direction per point (across the box,
    towards the fault). room: horizontal distance to the far wall of the box per point; zlo/zhi: box
    bottom/top per point (the strip never leaves the box). The dip of each direction is the
    slope of a plane fitted to the intact horizon within `radius` of the vertex (capped at max_dip),
    so the new strip continues the horizon straight. length_fn(points, dirs) gives the length.
    Rows of triangles are added from the edge out to that length, all with the same direction, so
    the extension is a straight ruled strip: it cannot curl or make fins.
    Returns (points, tris, is_new_point, end_points).
    """
    n0 = len(points)
    empty = (points, tris, np.zeros(n0, dtype=bool), np.zeros((0, 3)))
    if len(front) == 0:
        return empty
    from scipy.sparse import coo_matrix
    from scipy.sparse.csgraph import connected_components

    front_all = front
    # an edge whose two ends would extend in different directions (corner of the cut) is skipped
    front = front[np.sum(dmap[front[:, 0]] * dmap[front[:, 1]], axis=1) > 0.9]
    # and an edge whose surface lies on the extension side (it would fold back over the horizon)
    out_xy = 0.5 * (points[front[:, 0], :2] + points[front[:, 1], :2]) - points[front[:, 2], :2]
    front = front[np.sum(out_xy * dmap[front[:, 0]], axis=1) > 0]
    if len(front) == 0:
        return empty
    v = np.unique(front[:, :2])
    loc = np.searchsorted(v, front[:, :2])
    _, lab = connected_components(coo_matrix((np.ones(len(front)), (loc[:, 0], loc[:, 1])),
                                             shape=(len(v), len(v))), directed=False)
    front = front[np.bincount(lab)[lab[loc[:, 0]]] >= min_chain]
    if len(front) == 0:
        return empty
    # put back skipped edges whose two ends are extended anyway (otherwise the strip has holes)
    keep = np.unique(front[:, :2])
    back = front_all[np.isin(front_all[:, 0], keep) & np.isin(front_all[:, 1], keep)]
    front = np.unique(np.vstack([front, back]), axis=0)
    verts = np.unique(front[:, :2])
    ia = np.searchsorted(verts, front[:, 0])
    ib = np.searchsorted(verts, front[:, 1])
    Pv = points[verts]

    def smooth(x):
        for _ in range(smooth_iter):
            acc, cnt = x.copy(), np.ones(len(x))
            np.add.at(acc, ia, x[ib]); np.add.at(cnt, ia, 1)
            np.add.at(acc, ib, x[ia]); np.add.at(cnt, ib, 1)
            x = acc / (cnt if x.ndim == 1 else cnt[:, None])
        return x

    dm = smooth(np.asarray(dmap[verts], dtype=np.float64))
    dm /= np.maximum(np.linalg.norm(dm, axis=1, keepdims=True), 1e-12)
    # local slope of the intact horizon along the extension direction
    tree = cKDTree(points[:, :2])
    slope = np.zeros(len(verts))
    for i, ix in enumerate(tree.query_ball_point(Pv[:, :2], r=radius)):
        if len(ix) >= 6:
            Q = points[ix]
            A = np.c_[Q[:, 0] - Pv[i, 0], Q[:, 1] - Pv[i, 1], np.ones(len(Q))]
            g = np.linalg.lstsq(A, Q[:, 2], rcond=None)[0]
            slope[i] = g[0] * dm[i, 0] + g[1] * dm[i, 1]
    tmax = np.tan(np.radians(max_dip))
    slope = np.clip(smooth(slope), -tmax, tmax)
    d3 = np.c_[dm, slope]
    d3 /= np.linalg.norm(d3, axis=1, keepdims=True)
    # room inside the box along each direction: far wall, top, bottom
    cap = np.maximum(room[verts], 0.0) * np.sqrt(1.0 + slope ** 2)
    dz = d3[:, 2]
    zc = np.where(dz < -1e-9, (Pv[:, 2] - zlo[verts]) / np.maximum(-dz, 1e-9),
                  np.where(dz > 1e-9, (zhi[verts] - Pv[:, 2]) / np.maximum(dz, 1e-9), np.inf))
    cap = np.minimum(cap, np.maximum(zc, 0.0))
    L = np.asarray(length_fn(Pv, d3), dtype=np.float64)
    L = np.minimum(smooth(np.minimum(L, cap)), cap)
    if not np.any(L > 0.25 * h):
        return empty
    L = np.maximum(L, np.minimum(0.5 * h, cap))
    # neighbouring lengths may differ by at most the edge length between them (no skewed slivers)
    elen = np.linalg.norm(Pv[ia] - Pv[ib], axis=1)
    for _ in range(100):
        L0 = L.copy()
        np.minimum.at(L, ia, L[ib] + elen)
        np.minimum.at(L, ib, L[ia] + elen)
        if np.allclose(L, L0):
            break
    nsteps = max(1, int(np.ceil(L.max() / max(h, 1e-9))))
    allP = [points]
    T = [tris]
    a, b = front[:, 0], front[:, 1]
    for k in range(1, nsteps + 1):
        base = n0 + (k - 1) * len(verts)
        allP.append(Pv + (k / nsteps) * L[:, None] * d3)
        a2, b2 = base + ia, base + ib
        T.append(np.c_[b, a, a2])
        T.append(np.c_[b, a2, b2])
        a, b = a2, b2
    allP = np.vstack(allP)
    is_new = np.zeros(len(allP), dtype=bool)
    is_new[n0:] = True
    return allP, np.vstack(T), is_new, allP[-len(verts):]


def _fault_crossing(points, dirs, fault_meshes, past, max_len=MAX_EXTENSION, ds=25.0):
    """Distance along each ray (point + t * dir) to the first fault it crosses, plus `past`.
    0 where no fault is crossed within max_len."""
    t = np.arange(0.0, max_len + ds, ds)
    best = np.full(len(points), np.inf)
    Q = points[:, None, :] + t[None, :, None] * dirs[:, None, :]
    for fm in fault_meshes:
        sd = np.asarray(pv.PolyData(Q.reshape(-1, 3)).compute_implicit_distance(fm)["implicit_distance"])
        sd = sd.reshape(len(points), len(t))
        flip = np.sign(sd) != np.sign(sd[:, :1])
        hit = flip.any(axis=1)
        j = np.argmax(flip, axis=1)
        # linear interpolation of the crossing between samples j-1 and j
        s0 = sd[np.arange(len(points)), np.maximum(j - 1, 0)]
        s1 = sd[np.arange(len(points)), j]
        tc = t[np.maximum(j - 1, 0)] + ds * np.abs(s0) / np.maximum(np.abs(s0) + np.abs(s1), 1e-9)
        best = np.where(hit, np.minimum(best, tc), best)
    ok = np.isfinite(best)
    if not ok.any():
        return np.zeros(len(points))
    if not ok.all():  # rays that miss (e.g. at a fault tip) take the length of the nearest ray that hits
        _, i = cKDTree(points[ok]).query(points[~ok])
        best[~ok] = best[ok][i]
    return best + past



def cut_and_extend(hp: dict, faults: List[dict], boxes: List[Optional[dict]],
                   overshoot: float = 100.0, max_dip: float = 30.0, fit_radius: float = 500.0) -> dict:
    """
    Remove what is inside the boxes and extend each block from the long walls through the fault
    (+ overshoot), never out of the box. faults[k] from prepare_fault, boxes[k] its box (or None).
    Returns dict(pieces=[{label, mesh}], removed, report=[...]). Meshes in world coordinates, with
    point data 'ext' (1 = new).
    """
    P, h, origin = hp["P"], hp["h"], hp["origin"]
    act = [k for k, b in enumerate(boxes) if b is not None and b["hi"] - b["lo"] > 1.0
           and b["a1"] > b["a0"] and b["z1"] > b["z0"]]
    out = {"pieces": [], "removed": pv.PolyData(), "report": []}
    if not act:
        out["report"].append("no box")
        return out
    Hp = pv.PolyData(P, hp["faces"])
    g = np.full(len(P), np.inf)
    for k in act:
        a, c = along_across(P, faults[k])
        Hp.point_data[f"a{k}"] = a
        Hp.point_data[f"c{k}"] = c
        g = np.minimum(g, box_field(a, c, P[:, 2], boxes[k])[0])
    removed = g < 0
    if not removed.any():
        out["report"].append("not inside the box (left unchanged)")
        return out
    Hp.point_data["g"] = g
    K = Hp.clip_scalar(scalars="g", value=0.0, invert=False)
    K = K.extract_surface().triangulate().clean(tolerance=0.05 * h, absolute=True)
    if K.n_cells == 0:
        out["report"].append("the box removes the whole horizon")
        return out
    KP = np.asarray(K.points, dtype=np.float64)
    KF = _faces(K)
    fields = {}
    for k in act:
        fields[k] = box_field(np.asarray(K.point_data[f"a{k}"]), np.asarray(K.point_data[f"c{k}"]),
                              KP[:, 2], boxes[k])
    allg = np.array([fields[k][0] for k in act])
    near = np.argmin(allg, axis=0)
    Kg = allg[near, np.arange(len(KP))]
    on_cut = np.abs(Kg) < 0.5 * h
    on_wall = np.array([fields[act[j]][1][i] for i, j in enumerate(near)])
    grow = on_cut & on_wall
    # per point: extension direction (across the box, inwards), room to the far wall, box top/bottom
    dmap = np.zeros((len(KP), 2))
    room = np.zeros(len(KP))
    zlo = np.zeros(len(KP))
    zhi = np.zeros(len(KP))
    for j, k in enumerate(act):
        sel = near == j
        if not sel.any():
            continue
        fd, bx = faults[k], boxes[k]
        _, ii = fd["tree"].query(KP[sel, :2])
        side = fields[k][2][sel]
        dmap[sel] = -side[:, None] * fd["nrm"][ii]
        ck = np.asarray(K.point_data[f"c{k}"])[sel]
        room[sel] = np.where(side > 0, ck - bx["lo"], bx["hi"] - ck)
        zlo[sel], zhi[sel] = bx["z0"], bx["z1"]

    # pieces: connected components, split by the box side of every fault whose box cuts them
    lab = _components(len(KP), KF)
    groups = []
    for cc in np.unique(lab):
        tm = lab == cc
        if tm.sum() < 10:
            continue
        parts = [("", tm)]
        for k in act:
            gk, _, side = fields[k]
            cutk = np.abs(gk) < 0.5 * h
            hw_c = faults[k]["hw_c"]
            new_parts = []
            for name, m in parts:
                vm = np.zeros(len(KP), dtype=bool)
                vm[KF[m].ravel()] = True
                if not (vm & cutk).any():
                    new_parts.append((name, m))
                    continue
                tside = np.sign(np.sum(side[KF], axis=1))
                tside[tside == 0] = 1.0
                for S in (1.0, -1.0):
                    mm = m & (tside == S)
                    if mm.sum() >= 10:
                        lb = "HW" if S == hw_c else "FW"
                        new_parts.append(((name + "_" if name else "") + lb, mm))
            parts = new_parts
        groups.extend(parts)

    groups.sort(key=lambda g_: -int(g_[1].sum()))  # biggest piece of each side gets the plain name
    fms = [faults[k]["mesh"] for k in act]
    seen: Dict[str, int] = {}
    reach = []
    for name, m in groups:
        name = name or "part"
        seen[name] = seen.get(name, 0) + 1
        if seen[name] > 1:
            name = f"{name}{seen[name]}"
        tris = KF[m]
        used = np.unique(tris)
        remap = -np.ones(len(KP), dtype=int)
        remap[used] = np.arange(len(used))
        pts, tl = KP[used], remap[tris]
        front = _front_edges(tl, grow[used])
        if len(front):
            ev = pts[front[:, 1]] - pts[front[:, 0]]
            front = front[np.abs(ev[:, 2]) < 0.7 * np.linalg.norm(ev[:, :2], axis=1)]
        pts2, tl2, is_new, ends = extend_front(
            pts, tl, front, dmap[used], room[used], zlo[used], zhi[used],
            lambda q, d: _fault_crossing(q, d, fms, overshoot), h, radius=fit_radius, max_dip=max_dip)
        mesh = pv.PolyData(pts2 + origin, np.c_[np.full(len(tl2), 3), tl2].ravel())
        mesh.point_data["ext"] = is_new.astype(float)
        out["pieces"].append({"label": name, "mesh": mesh})
        if len(ends):
            best = None
            for k in act:
                s_end = np.asarray(pv.PolyData(ends).compute_implicit_distance(
                    faults[k]["mesh"])["implicit_distance"])
                if best is None or np.median(np.abs(s_end)) < np.median(np.abs(best)):
                    best = s_end
                    kk = k
            # the block's own side of the fault = where its intact part is; ends should be beyond
            sub = pts[::max(1, len(pts) // 500)]
            own = np.sign(np.median(np.asarray(pv.PolyData(sub).compute_implicit_distance(
                faults[kk]["mesh"])["implicit_distance"])))
            crossed = -own * best
            reach.append((name, float(np.mean(crossed > 0) * 100), float(np.median(crossed))))

    rem_tris = _faces(hp["H"])[np.any(removed[_faces(hp["H"])], axis=1)]
    out["removed"] = pv.PolyData(P + origin, np.c_[np.full(len(rem_tris), 3), rem_tris].ravel())
    rem_area = float(out["removed"].compute_cell_sizes(length=False, volume=False).cell_data["Area"].sum())
    out["report"].append(f"removed {rem_area / 1e6:.2f} km2; pieces: "
                         + ", ".join(p["label"] for p in out["pieces"]))
    for name, pct, med in reach:
        if med >= 0:
            out["report"].append(f"   {name}: extension reaches through the fault on {pct:.0f}% of the "
                                 f"edge, median {med:.0f} m past it")
        else:
            out["report"].append(f"   {name}: extension reaches through the fault on {pct:.0f}% of the "
                                 f"edge, median {-med:.0f} m SHORT (box too narrow, top/bottom too close, "
                                 f"or fault outside the box)")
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
        self.s_fw.setToolTip("Distance of the footwall-side wall from the fault trace")
        f.addRow("Footwall wall", self.s_fw)
        self.s_hw = _SliderSpin(-3000, 5000, 500)
        self.s_hw.setToolTip("Distance of the hanging-wall-side wall from the fault trace")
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

        g2 = QGroupBox("Extension (planar, from the two long walls, stays inside the box)")
        f2 = QFormLayout(g2)
        self.s_over = _SliderSpin(0, 1000, 100)
        self.s_over.setToolTip("How far each block reaches past the fault")
        f2.addRow("Overshoot past fault", self.s_over)
        self.s_dip = _SliderSpin(0, 60, 30, step=1)
        self.s_dip.spin.setSuffix(" deg")
        self.s_dip.setToolTip("The extension follows the dip of the horizon behind the wall, but never "
                              "steeper than this (0 = horizontal)")
        f2.addRow("Max extension dip", self.s_dip)
        self.s_fit = _SliderSpin(100, 3000, 500, step=50)
        self.s_fit.setToolTip("How much intact horizon behind the wall is used to measure its dip: "
                              "larger = ignores local drag near the fault")
        f2.addRow("Dip measured over", self.s_fit)
        lay.addWidget(g2)
        for sl in (self.s_over, self.s_dip, self.s_fit):
            sl.spin.valueChanged.connect(self._invalidate)
        lay.addWidget(QLabel("Preview: orange = hanging wall, blue = footwall, green = extension."))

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
                                   float(self.s_fit.value()))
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
        self.report.setPlainText("\n".join(out))
        for ln in out:
            try:
                self.view.print_terminal(ln)
            except Exception:
                pass
        self.apply_btn.setEnabled(bool(self.results))
        self.view.plotter.render()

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
