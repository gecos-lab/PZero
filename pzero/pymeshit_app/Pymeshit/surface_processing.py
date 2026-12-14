"""Constraint-preserving cleanup of triangulated surfaces.

Applies the repair, edge-flip and tangential-smoothing stages used by isotropic
remeshers (such as the CGAL filters wrapped by VESPA) with a hard guarantee:
PLC vertices, constraint/intersection edges and the surface boundary are never
moved or removed. Element sizes are left alone so that gradients and local well
refinement survive.

If the result would violate that guarantee the input mesh is returned unchanged.
"""

from __future__ import annotations

import heapq
import logging
import math
from dataclasses import dataclass
from typing import Dict, List, Optional, Set, Tuple

import numpy as np
import pyvista as pv
from scipy.sparse import coo_matrix
from scipy.sparse.csgraph import connected_components
from scipy.spatial import cKDTree

logger = logging.getLogger(__name__)

Edge = Tuple[int, int]

# Coincidence tolerance, as a fraction of the bounding-box diagonal.
RELATIVE_TOLERANCE = 1e-6
# PLC vertices are matched to mesh vertices within this fraction of their segment.
PLC_MATCH_RATIO = 0.1
# Edges shorter than this fraction of the local mean edge length are collapsed.
SHORT_EDGE_RATIO = 0.1
# Triangles with a smallest angle below this are candidates for removal.
SLIVER_ANGLE_DEG = 10.0
# Only flip across edges this flat, so a flip cannot reshape the surface.
MAX_FLIP_DIHEDRAL_DEG = 25.0
SMOOTHING_STEP = 0.5
# Vertices further off the source than this fraction of their edge length are restored.
RESTORE_TOLERANCE = 0.05
# The restored patch includes this many rings of free neighbours.
RESTORE_RINGS = 2
RESTORE_PASSES = 12
RESTORE_STEP = 0.6
UNTANGLE_ROUNDS = 6
MAX_FILL_LOOP = 64
MAX_PATH_SEARCH_NODES = 5000


@dataclass
class SurfaceCleanupReport:
    applied: bool = False
    reason: str = ""
    locked_vertices: int = 0
    constrained_edges: int = 0
    unresolved_constraints: int = 0
    welded_vertices: int = 0
    removed_faces: int = 0
    filled_faces: int = 0
    split_vertices: int = 0
    pinned_nonmanifold_vertices: int = 0
    remaining_nonmanifold_edges: int = 0
    collapsed_edges: int = 0
    flipped_edges: int = 0
    smoothed_moves: int = 0
    restored_vertices: int = 0
    largest_restore: float = 0.0
    untangled_folds: int = 0
    min_angle_before: float = 0.0
    min_angle_after: float = 0.0

    def summary(self) -> str:
        if not self.applied:
            return f"mesh left unchanged ({self.reason})"
        text = (
            f"min angle {self.min_angle_before:.1f}->{self.min_angle_after:.1f} deg; "
            f"{self.welded_vertices} welded, {self.removed_faces} non-manifold faces "
            f"removed, {self.filled_faces} faces filled, {self.split_vertices} "
            f"vertices split, {self.collapsed_edges} collapses, {self.flipped_edges} "
            f"flips, {self.smoothed_moves} smoothing moves; {self.locked_vertices} "
            f"vertices and {self.constrained_edges} edges locked"
        )
        if self.restored_vertices:
            text += (
                f"; {self.restored_vertices} vertices restored onto the source "
                f"surface (largest move {self.largest_restore:.2f})"
            )
        if self.untangled_folds:
            text += f"; {self.untangled_folds} inverted triangle groups repaired"
        if self.unresolved_constraints:
            text += f"; {self.unresolved_constraints} constraints not found in mesh"
        if self.pinned_nonmanifold_vertices or self.remaining_nonmanifold_edges:
            text += (
                f"; {self.remaining_nonmanifold_edges} non-manifold edges and "
                f"{self.pinned_nonmanifold_vertices} PLC pinch vertices remain"
            )
        return text


def _edge(a: int, b: int) -> Edge:
    return (a, b) if a < b else (b, a)


def _sub(a, b):
    return (a[0] - b[0], a[1] - b[1], a[2] - b[2])


def _dot(a, b) -> float:
    return a[0] * b[0] + a[1] * b[1] + a[2] * b[2]


def _unit_normal(a, b, c) -> Tuple[Tuple[float, float, float], float]:
    """Return the unit normal and the magnitude of the cross product."""
    u = _sub(b, a)
    v = _sub(c, a)
    n = (
        u[1] * v[2] - u[2] * v[1],
        u[2] * v[0] - u[0] * v[2],
        u[0] * v[1] - u[1] * v[0],
    )
    size = math.sqrt(_dot(n, n))
    if size == 0.0:
        return (0.0, 0.0, 0.0), 0.0
    return (n[0] / size, n[1] / size, n[2] / size), size


def _min_angle(a, b, c) -> float:
    """Smallest interior angle of a triangle, in radians."""
    lengths = sorted((_dot(d, d) for d in (_sub(b, c), _sub(a, c), _sub(a, b))))
    denominator = 2.0 * math.sqrt(lengths[1] * lengths[2])
    if denominator == 0.0:
        return 0.0
    cosine = (lengths[1] + lengths[2] - lengths[0]) / denominator
    return math.acos(max(-1.0, min(1.0, cosine)))


def _face_min_angles(vertices: np.ndarray, faces: np.ndarray) -> np.ndarray:
    p0, p1, p2 = (vertices[faces[:, i]] for i in range(3))
    squared = np.sort(
        np.stack(
            [
                np.sum((p1 - p2) ** 2, axis=1),
                np.sum((p0 - p2) ** 2, axis=1),
                np.sum((p0 - p1) ** 2, axis=1),
            ],
            axis=1,
        ),
        axis=1,
    )
    denominator = 2.0 * np.sqrt(squared[:, 1] * squared[:, 2])
    valid = denominator > 0.0
    cosine = np.ones(len(faces))
    cosine[valid] = (
        squared[valid, 1] + squared[valid, 2] - squared[valid, 0]
    ) / denominator[valid]
    return np.arccos(np.clip(cosine, -1.0, 1.0))


def _face_normals(vertices: np.ndarray, faces: np.ndarray) -> np.ndarray:
    """Area-weighted (not normalised) face normals."""
    return np.cross(
        vertices[faces[:, 1]] - vertices[faces[:, 0]],
        vertices[faces[:, 2]] - vertices[faces[:, 0]],
    )


def _edge_faces(faces: np.ndarray) -> Dict[Edge, List[int]]:
    table: Dict[Edge, List[int]] = {}
    for index, (a, b, c) in enumerate(faces.tolist()):
        for edge in (_edge(a, b), _edge(b, c), _edge(c, a)):
            table.setdefault(edge, []).append(index)
    return table


def _plc_match_limits(
    plc_points: np.ndarray, segments: np.ndarray, tolerance: float
) -> np.ndarray:
    """Per-point search radius for finding each PLC vertex in the mesh.

    Surface interpolation can shift PLC vertices slightly, so the radius follows
    the shortest segment at the point instead of a coincidence tolerance alone.
    """
    limits = np.full(len(plc_points), tolerance)
    in_range = np.all((segments >= 0) & (segments < len(plc_points)), axis=1)
    valid = segments[in_range]
    if len(valid) == 0:
        return limits
    lengths = np.linalg.norm(plc_points[valid[:, 0]] - plc_points[valid[:, 1]], axis=1)
    shortest = np.full(len(plc_points), np.inf)
    np.minimum.at(shortest, valid[:, 0], lengths)
    np.minimum.at(shortest, valid[:, 1], lengths)
    connected = np.isfinite(shortest)
    limits[connected] = np.maximum(tolerance, PLC_MATCH_RATIO * shortest[connected])
    return limits


def _weld(
    vertices: np.ndarray, faces: np.ndarray, plc_index: np.ndarray, tolerance: float
) -> Tuple[np.ndarray, np.ndarray, int]:
    """Merge coincident vertices, keeping PLC vertices as the representative."""
    pairs = cKDTree(vertices).query_pairs(tolerance, output_type="ndarray")
    remap = np.arange(len(vertices))
    if len(pairs) > 0:
        graph = coo_matrix(
            (np.ones(len(pairs)), (pairs[:, 0], pairs[:, 1])),
            shape=(len(vertices), len(vertices)),
        )
        _, labels = connected_components(graph, directed=False)
        plc_set = set(int(i) for i in plc_index if i >= 0)
        groups: Dict[int, List[int]] = {}
        for vertex in np.unique(pairs).tolist():
            groups.setdefault(int(labels[vertex]), []).append(vertex)
        for members in groups.values():
            pinned = [m for m in members if m in plc_set]
            if len(pinned) > 1:
                # Two distinct PLC points are never merged.
                continue
            target = pinned[0] if pinned else min(members)
            remap[members] = target

    welded = int(np.sum(remap != np.arange(len(vertices))))
    faces = remap[faces]
    keep = (
        (faces[:, 0] != faces[:, 1])
        & (faces[:, 1] != faces[:, 2])
        & (faces[:, 2] != faces[:, 0])
    )
    faces = faces[keep]
    _, unique_rows = np.unique(np.sort(faces, axis=1), axis=0, return_index=True)
    faces = faces[np.sort(unique_rows)]
    plc_index = np.where(plc_index >= 0, remap[np.maximum(plc_index, 0)], -1)
    return faces, plc_index, welded


def _distance_to_segment(point, start, end) -> float:
    direction = _sub(end, start)
    denominator = _dot(direction, direction)
    t = 0.0
    if denominator > 0.0:
        t = max(0.0, min(1.0, _dot(_sub(point, start), direction) / denominator))
    offset = _sub(point, tuple(s + t * d for s, d in zip(start, direction)))
    return math.sqrt(_dot(offset, offset))


def _segment_path(
    a: int,
    b: int,
    points: List[List[float]],
    neighbors: Dict[int, Set[int]],
    tolerance: float,
) -> Optional[List[int]]:
    """Find the mesh edge chain following a PLC segment split by Steiner points."""
    start, end = points[a], points[b]
    gap = _sub(end, start)
    radius = max(0.25 * math.sqrt(_dot(gap, gap)), tolerance)
    distances = {a: 0.0}
    previous: Dict[int, int] = {}
    queue = [(0.0, a)]
    visited = 0
    while queue and visited < MAX_PATH_SEARCH_NODES:
        distance, vertex = heapq.heappop(queue)
        if distance > distances.get(vertex, math.inf):
            continue
        if vertex == b:
            path = [b]
            while path[-1] != a:
                path.append(previous[path[-1]])
            return path[::-1]
        visited += 1
        for other in neighbors.get(vertex, ()):
            if _distance_to_segment(points[other], start, end) > radius:
                continue
            step = _sub(points[other], points[vertex])
            total = distance + math.sqrt(_dot(step, step))
            if total < distances.get(other, math.inf):
                distances[other] = total
                previous[other] = vertex
                heapq.heappush(queue, (total, other))
    return None


def _constraint_edges(
    points: List[List[float]],
    faces: np.ndarray,
    plc_index: np.ndarray,
    segments: np.ndarray,
    tolerance: float,
) -> Tuple[Set[Edge], int]:
    neighbors: Dict[int, Set[int]] = {}
    for a, b, c in faces.tolist():
        for p, q in ((a, b), (b, c), (c, a)):
            neighbors.setdefault(p, set()).add(q)
            neighbors.setdefault(q, set()).add(p)

    constrained: Set[Edge] = set()
    unresolved = 0
    for start, end in segments.tolist():
        if not (0 <= start < len(plc_index) and 0 <= end < len(plc_index)):
            unresolved += 1
            continue
        a, b = int(plc_index[start]), int(plc_index[end])
        if a < 0 or b < 0:
            unresolved += 1
        elif a == b:
            continue
        elif b in neighbors.get(a, ()):
            constrained.add(_edge(a, b))
        else:
            path = _segment_path(a, b, points, neighbors, tolerance)
            if path is None:
                unresolved += 1
            else:
                constrained.update(_edge(p, q) for p, q in zip(path, path[1:]))
    return constrained, unresolved


def _remove_nonmanifold_faces(
    vertices: np.ndarray,
    faces: np.ndarray,
    constrained: Set[Edge],
    plc_vertices: Set[int],
) -> Tuple[np.ndarray, int, int]:
    """Drop the smallest faces on edges shared by more than two triangles."""
    areas = np.linalg.norm(_face_normals(vertices, faces), axis=1)
    table = _edge_faces(faces)
    use_count = np.bincount(faces.ravel(), minlength=len(vertices))
    removed: Set[int] = set()
    stuck = 0

    def removable(face: int) -> bool:
        a, b, c = faces[face].tolist()
        for edge in (_edge(a, b), _edge(b, c), _edge(c, a)):
            if edge in constrained and (
                sum(1 for f in table[edge] if f not in removed) <= 1
            ):
                return False
        return not any(v in plc_vertices and use_count[v] <= 1 for v in (a, b, c))

    def holes_opened(face: int, edge: Edge) -> int:
        """Count the other edges of a face that removal would turn into boundary."""
        a, b, c = faces[face].tolist()
        return sum(
            1
            for other in (_edge(a, b), _edge(b, c), _edge(c, a))
            if other != edge and sum(1 for f in table[other] if f not in removed) >= 2
        )

    for edge in sorted(e for e, used in table.items() if len(used) > 2):
        incident = [f for f in table[edge] if f not in removed]
        # Dangling flaps go first, whatever their size; then the smallest faces.
        for face in sorted(incident, key=lambda f: (holes_opened(f, edge), areas[f])):
            if len(incident) <= 2:
                break
            if removable(face):
                removed.add(face)
                use_count[faces[face]] -= 1
                incident.remove(face)
        if len(incident) > 2:
            stuck += 1

    if not removed:
        return faces, 0, stuck
    keep = np.ones(len(faces), dtype=bool)
    keep[list(removed)] = False
    return faces[keep], len(removed), stuck


def _fill_new_holes(
    points: List[List[float]], faces: np.ndarray, allowed_boundary: Set[Edge]
) -> Tuple[np.ndarray, int]:
    """Close loops of boundary edges opened by face removal."""
    table = _edge_faces(faces)
    fresh = [e for e, used in table.items() if len(used) == 1 and e not in allowed_boundary]
    if not fresh:
        return faces, 0

    adjacency: Dict[int, List[int]] = {}
    for a, b in fresh:
        adjacency.setdefault(a, []).append(b)
        adjacency.setdefault(b, []).append(a)

    existing = set(table)
    new_faces: List[List[int]] = []
    seen: Set[int] = set()
    for origin in adjacency:
        if origin in seen:
            continue
        loop = [origin]
        previous, current = None, origin
        closed = False
        while len(adjacency[current]) == 2 and len(loop) <= MAX_FILL_LOOP:
            first, second = adjacency[current]
            following = second if first == previous else first
            if following == origin:
                closed = len(loop) >= 3
                break
            if following in loop:
                break
            loop.append(following)
            previous, current = current, following
        seen.update(loop)
        if not closed:
            continue

        # Give the patch the opposite direction to its neighbouring face.
        a, b = loop[0], loop[1]
        owner = faces[table[_edge(a, b)][0]].tolist()
        if (a, b) in ((owner[0], owner[1]), (owner[1], owner[2]), (owner[2], owner[0])):
            loop.reverse()

        patch: List[List[int]] = []
        added: Set[Edge] = set()
        ring = list(loop)
        failed = False
        while len(ring) > 3:
            best, best_length = -1, math.inf
            for i, vertex in enumerate(ring):
                left, right = ring[i - 1], ring[(i + 1) % len(ring)]
                edge = _edge(left, right)
                if edge in existing or edge in added:
                    continue
                gap = _sub(points[left], points[right])
                if _dot(gap, gap) < best_length:
                    best, best_length = i, _dot(gap, gap)
            if best < 0:
                failed = True
                break
            left, right = ring[best - 1], ring[(best + 1) % len(ring)]
            patch.append([left, ring[best], right])
            added.add(_edge(left, right))
            ring.pop(best)
        if failed:
            continue
        patch.append(ring)
        new_faces.extend(patch)
        existing |= added

    if not new_faces:
        return faces, 0
    return np.vstack([faces, np.asarray(new_faces, dtype=faces.dtype)]), len(new_faces)


def _split_pinch_vertices(
    points: List[List[float]], faces: np.ndarray, locked: Set[int]
) -> Tuple[np.ndarray, Dict[int, int], int]:
    """Give each fan of a non-manifold (bowtie) vertex its own vertex."""
    incident: Dict[int, List[int]] = {}
    face_list = faces.tolist()
    for index, face in enumerate(face_list):
        for vertex in face:
            incident.setdefault(vertex, []).append(index)

    origin: Dict[int, int] = {}
    pinned = 0
    for vertex, members in list(incident.items()):
        parent = {f: f for f in members}

        def find(item: int) -> int:
            while parent[item] != item:
                parent[item] = parent[parent[item]]
                item = parent[item]
            return item

        by_link: Dict[int, int] = {}
        for face in members:
            for other in face_list[face]:
                if other == vertex:
                    continue
                if other in by_link:
                    parent[find(face)] = find(by_link[other])
                else:
                    by_link[other] = face

        fans: Dict[int, List[int]] = {}
        for face in members:
            fans.setdefault(find(face), []).append(face)
        if len(fans) < 2:
            continue
        if vertex in locked:
            pinned += 1
            continue

        ordered = sorted(fans.values(), key=len, reverse=True)
        for fan in ordered[1:]:
            ring = {v for f in fan for v in face_list[f] if v != vertex}
            centre = [sum(points[v][k] for v in ring) / len(ring) for k in range(3)]
            copy = [p + 0.01 * (c - p) for p, c in zip(points[vertex], centre)]
            new_index = len(points)
            points.append(copy)
            origin[new_index] = vertex
            for face in fan:
                face_list[face] = [
                    new_index if v == vertex else v for v in face_list[face]
                ]

    return np.asarray(face_list, dtype=faces.dtype), origin, pinned


class _ReferenceSurface:
    """The surface a mesh is supposed to represent, used to undo meshing errors."""

    def __init__(self, vertices: np.ndarray, triangles: np.ndarray):
        self.poly = pv.PolyData(
            vertices, np.column_stack([np.full(len(triangles), 3), triangles]).ravel()
        )
        normals = _face_normals(vertices, triangles)
        self.normals = normals / np.maximum(
            np.linalg.norm(normals, axis=1, keepdims=True), 1e-300
        )
        rim = {v for edge, used in _edge_faces(triangles).items() if len(used) == 1 for v in edge}
        # Beyond the rim a mesh may legitimately extend past its source.
        self.rim_cells = np.isin(triangles, list(rim)).any(axis=1)

    @classmethod
    def build(cls, vertices, triangles) -> Optional["_ReferenceSurface"]:
        if vertices is None or triangles is None:
            return None
        points = np.asarray(vertices, dtype=float)
        faces = np.asarray(triangles, dtype=np.int64)
        if (
            points.ndim != 2
            or points.shape[1] != 3
            or faces.ndim != 2
            or faces.shape[1] != 3
            or len(faces) == 0
            or not np.all(np.isfinite(points))
            or faces.min() < 0
            or faces.max() >= len(points)
        ):
            return None
        return cls(points, faces)

    def closest(self, points: np.ndarray) -> Tuple[np.ndarray, np.ndarray]:
        cells, projected = self.poly.find_closest_cell(
            points, return_closest_point=True
        )
        return np.atleast_1d(cells), np.reshape(projected, (-1, 3))


class _EditableMesh:
    """Triangle mesh supporting local edits around locked entities."""

    def __init__(
        self,
        points: List[List[float]],
        faces: np.ndarray,
        locked: Set[int],
        constrained: Set[Edge],
    ):
        self.points = points
        self.faces = faces.tolist()
        self.alive = [True] * len(self.faces)
        self.locked = locked
        self.constrained = constrained
        self.vertex_faces: List[Set[int]] = [set() for _ in points]
        for index, face in enumerate(self.faces):
            for vertex in face:
                self.vertex_faces[vertex].add(index)
        self.area_epsilon = 1e-12 * max(
            1e-300, float(np.ptp(np.asarray(points), axis=0).max()) ** 2
        )

    def active_faces(self) -> np.ndarray:
        kept = [face for face, alive in zip(self.faces, self.alive) if alive]
        return np.asarray(kept, dtype=np.int64).reshape(-1, 3)

    def edges(self) -> Set[Edge]:
        found: Set[Edge] = set()
        for face, alive in zip(self.faces, self.alive):
            if alive:
                a, b, c = face
                found.update((_edge(a, b), _edge(b, c), _edge(c, a)))
        return found

    @staticmethod
    def _opposite(face: List[int], a: int, b: int) -> Optional[int]:
        """Return the third vertex if the face holds the directed edge a->b."""
        p, q, r = face
        if (p, q) == (a, b):
            return r
        if (q, r) == (a, b):
            return p
        if (r, p) == (a, b):
            return q
        return None

    def flip_pass(self) -> int:
        limit = math.cos(math.radians(MAX_FLIP_DIHEDRAL_DEG))
        flips = 0
        for a, b in self.edges():
            if (a, b) in self.constrained:
                continue
            shared = self.vertex_faces[a] & self.vertex_faces[b]
            if len(shared) != 2:
                continue
            f1, f2 = shared
            c = self._opposite(self.faces[f1], a, b)
            d = self._opposite(self.faces[f2], b, a)
            if c is None or d is None:
                f1, f2 = f2, f1
                c = self._opposite(self.faces[f1], a, b)
                d = self._opposite(self.faces[f2], b, a)
            if c is None or d is None or c == d:
                continue
            if self.vertex_faces[c] & self.vertex_faces[d]:
                continue

            pa, pb, pc, pd = (self.points[v] for v in (a, b, c, d))
            old1, old1_area = _unit_normal(pa, pb, pc)
            old2, old2_area = _unit_normal(pb, pa, pd)
            new1, new1_area = _unit_normal(pa, pd, pc)
            new2, new2_area = _unit_normal(pd, pb, pc)
            if min(new1_area, new2_area) <= self.area_epsilon:
                continue
            if old1_area > 0.0 and old2_area > 0.0 and _dot(old1, old2) < limit:
                continue
            if _dot(new1, new2) < limit:
                continue
            reference = old1 if old1_area >= old2_area else old2
            if _dot(new1, reference) <= 0.5 or _dot(new2, reference) <= 0.5:
                continue
            before = min(_min_angle(pa, pb, pc), _min_angle(pb, pa, pd))
            after = min(_min_angle(pa, pd, pc), _min_angle(pd, pb, pc))
            if after <= before + 1e-3:
                continue

            self.faces[f1] = [a, d, c]
            self.faces[f2] = [d, b, c]
            self.vertex_faces[b].discard(f1)
            self.vertex_faces[d].add(f1)
            self.vertex_faces[a].discard(f2)
            self.vertex_faces[c].add(f2)
            flips += 1
        return flips

    def collapse_short_edges(self) -> int:
        edges = self.edges()
        length_sum: Dict[int, float] = {}
        count: Dict[int, int] = {}
        lengths: Dict[Edge, float] = {}
        for a, b in edges:
            gap = _sub(self.points[a], self.points[b])
            size = math.sqrt(_dot(gap, gap))
            lengths[(a, b)] = size
            for vertex in (a, b):
                length_sum[vertex] = length_sum.get(vertex, 0.0) + size
                count[vertex] = count.get(vertex, 0) + 1

        collapses = 0
        for (a, b), size in sorted(lengths.items(), key=lambda item: item[1]):
            local = 0.5 * (length_sum[a] / count[a] + length_sum[b] / count[b])
            if size >= SHORT_EDGE_RATIO * local or (a, b) in self.constrained:
                continue
            if a not in self.locked:
                gone, kept = a, b
            elif b not in self.locked:
                gone, kept = b, a
            else:
                continue
            if self._collapse(gone, kept):
                collapses += 1
        return collapses

    def remove_slivers(self) -> int:
        """Collapse a free vertex of needle/cap triangles, e.g. beside a PLC edge."""
        limit = math.radians(SLIVER_ANGLE_DEG)
        collapses = 0
        for index in range(len(self.faces)):
            if not self.alive[index]:
                continue
            a, b, c = self.faces[index]
            pa, pb, pc = self.points[a], self.points[b], self.points[c]
            if _min_angle(pa, pb, pc) >= limit:
                continue
            by_length = sorted(
                ((a, b), (b, c), (c, a)),
                key=lambda e: _dot(
                    _sub(self.points[e[0]], self.points[e[1]]),
                    _sub(self.points[e[0]], self.points[e[1]]),
                ),
            )
            done = False
            for p, q in by_length:
                if done or _edge(p, q) in self.constrained:
                    continue
                for gone, kept in ((p, q), (q, p)):
                    if gone not in self.locked and self._collapse(
                        gone, kept, must_improve=True
                    ):
                        collapses += 1
                        done = True
                        break
        return collapses

    def _neighbors(self, vertex: int) -> Set[int]:
        found = {v for f in self.vertex_faces[vertex] for v in self.faces[f]}
        found.discard(vertex)
        return found

    def _collapse(
        self,
        gone: int,
        kept: int,
        must_improve: bool = False,
        check_normals: bool = True,
    ) -> bool:
        shared = self.vertex_faces[gone] & self.vertex_faces[kept]
        if len(shared) != 2:
            return False
        opposite = {v for f in shared for v in self.faces[f] if v not in (gone, kept)}
        if self._neighbors(gone) & self._neighbors(kept) != opposite:
            return False

        # Quality-driven collapses may be long, so they must also keep the shape.
        normal_limit = (
            math.cos(math.radians(MAX_FLIP_DIHEDRAL_DEG)) if must_improve else 0.2
        )
        worst_before = min(
            _min_angle(*(self.points[v] for v in self.faces[f]))
            for f in self.vertex_faces[gone]
        )
        worst_after = math.inf
        rewritten: List[Tuple[int, List[int]]] = []
        for face in self.vertex_faces[gone] - shared:
            old = self.faces[face]
            new = [kept if v == gone else v for v in old]
            old_normal, _ = _unit_normal(*(self.points[v] for v in old))
            new_normal, area = _unit_normal(*(self.points[v] for v in new))
            if area <= self.area_epsilon or (
                check_normals and _dot(old_normal, new_normal) <= normal_limit
            ):
                return False
            worst_after = min(
                worst_after, _min_angle(*(self.points[v] for v in new))
            )
            rewritten.append((face, new))
        if must_improve and worst_after <= worst_before:
            return False

        for face in shared:
            self.alive[face] = False
            for vertex in self.faces[face]:
                self.vertex_faces[vertex].discard(face)
        for face, new in rewritten:
            self.faces[face] = new
            self.vertex_faces[kept].add(face)
        self.vertex_faces[gone] = set()
        return True

    def restore_onto_reference(self, reference: _ReferenceSurface) -> Tuple[int, float]:
        """Pull patches that meshing pushed off the source back onto it.

        Off-surface vertices and the free vertices around them alternate between
        a relaxation step and a projection onto the source, so a whole spike moves
        together. The result is dropped if it would leave more folded triangles.
        Returns the number of vertices moved and the largest distance moved.
        """
        faces = self.active_faces()
        if len(faces) == 0:
            return 0, 0.0
        start = np.asarray(self.points, dtype=float)
        n = len(start)
        edges = np.unique(
            np.sort(np.vstack([faces[:, [0, 1]], faces[:, [1, 2]], faces[:, [2, 0]]]), 1),
            axis=0,
        )
        counts = np.bincount(edges.ravel(), minlength=n)
        lengths = np.linalg.norm(start[edges[:, 0]] - start[edges[:, 1]], axis=1)
        length_sum = np.zeros(n)
        np.add.at(length_sum, edges[:, 0], lengths)
        np.add.at(length_sum, edges[:, 1], lengths)
        local_size = length_sum / np.maximum(counts, 1)

        free = counts > 0
        if self.locked:
            free[list(self.locked)] = False

        used = np.flatnonzero(counts > 0)
        cells, projected = reference.closest(start[used])
        offset = np.full(n, 0.0)
        offset[used] = np.linalg.norm(projected - start[used], axis=1)
        movable = free.copy()
        movable[used[(cells < 0) | reference.rim_cells[np.maximum(cells, 0)]]] = False
        region = movable & (offset > RESTORE_TOLERANCE * local_size)
        if not region.any():
            return 0, 0.0
        for _ in range(RESTORE_RINGS):
            grown = region.copy()
            grown[edges[:, 0][region[edges[:, 1]]]] = True
            grown[edges[:, 1][region[edges[:, 0]]]] = True
            region = grown & movable
        indices = np.flatnonzero(region)

        current = start.copy()
        for _ in range(RESTORE_PASSES):
            sums = np.zeros((n, 3))
            np.add.at(sums, edges[:, 0], current[edges[:, 1]])
            np.add.at(sums, edges[:, 1], current[edges[:, 0]])
            relaxed = current[indices] + RESTORE_STEP * (
                sums[indices] / counts[indices, None] - current[indices]
            )
            found, target = reference.closest(relaxed)
            usable = found >= 0
            usable[usable] = ~reference.rim_cells[found[usable]]
            current[indices[usable]] = target[usable]

        if self._folded_faces(current, faces, reference) > self._folded_faces(
            start, faces, reference
        ):
            return 0, 0.0
        distances = np.linalg.norm(current - start, axis=1)
        self.points = current.tolist()
        return int(np.count_nonzero(distances)), float(distances.max())

    def _fold_flags(
        self,
        points: np.ndarray,
        faces: np.ndarray,
        reference: _ReferenceSurface,
        sign: Optional[float] = None,
    ) -> Tuple[np.ndarray, float]:
        """Flag triangles facing away from the source surface beneath them."""
        cells, _ = reference.closest(points[faces].mean(axis=1))
        valid = cells >= 0
        normals = _face_normals(points, faces)
        areas = np.linalg.norm(normals, axis=1)
        agreement = np.ones(len(faces))
        agreement[valid] = np.sum(
            normals[valid]
            / np.maximum(areas[valid, None], 1e-300)
            * reference.normals[cells[valid]],
            axis=1,
        )
        if sign is None:
            sign = 1.0 if np.sum(agreement * areas) >= 0.0 else -1.0
        return sign * agreement <= 0.1, sign

    def _folded_faces(
        self, points: np.ndarray, faces: np.ndarray, reference: _ReferenceSurface
    ) -> int:
        return int(np.sum(self._fold_flags(points, faces, reference)[0]))

    def untangle_folds(self, reference: _ReferenceSurface) -> int:
        """Repair individual inverted triangles by moving or removing a free vertex."""
        repaired = 0
        for _ in range(UNTANGLE_ROUNDS):
            faces = self.active_faces()
            if len(faces) == 0:
                break
            points = np.asarray(self.points, dtype=float)
            flags, sign = self._fold_flags(points, faces, reference)
            if not flags.any():
                break
            counts = np.bincount(faces[flags].ravel(), minlength=len(points))
            suspects = [
                int(v)
                for v in np.argsort(-counts)
                if counts[v] > 0 and int(v) not in self.locked
            ]
            changed = False
            for vertex in suspects:
                if self._untangle_vertex(vertex, reference, sign):
                    repaired += 1
                    changed = True
            if not changed:
                break
        return repaired

    def _untangle_vertex(
        self, vertex: int, reference: _ReferenceSurface, sign: float
    ) -> bool:
        incident = list(self.vertex_faces[vertex])
        if not incident:
            return False
        ring = sorted(self._neighbors(vertex))
        points = np.asarray(self.points, dtype=float)
        local = np.asarray([self.faces[f] for f in incident], dtype=np.int64)
        folded_now = int(np.sum(self._fold_flags(points, local, reference, sign)[0]))
        if folded_now == 0:
            return False

        def acceptable(trial: np.ndarray, faces: np.ndarray, limit: int) -> bool:
            if len(faces) == 0:
                return False
            areas = np.linalg.norm(_face_normals(trial, faces), axis=1)
            if areas.min() <= self.area_epsilon:
                return False
            return int(np.sum(self._fold_flags(trial, faces, reference, sign)[0])) < limit

        centre = points[ring].mean(axis=0)
        cells, snapped = reference.closest(centre[None])
        positions = [centre]
        if cells[0] >= 0 and not reference.rim_cells[cells[0]]:
            positions.insert(0, snapped[0])
        for position in positions:
            trial = points.copy()
            trial[vertex] = position
            if acceptable(trial, local, folded_now):
                self.points[vertex] = position.tolist()
                return True

        order = np.argsort(np.linalg.norm(points[ring] - points[vertex], axis=1))
        for neighbor in (ring[i] for i in order.tolist()):
            shared = self.vertex_faces[vertex] & self.vertex_faces[neighbor]
            kept_faces = [
                [neighbor if v == vertex else v for v in self.faces[f]]
                for f in incident
                if f not in shared
            ]
            if not kept_faces:
                continue
            after = np.asarray(kept_faces, dtype=np.int64)
            if acceptable(points, after, folded_now) and self._collapse(
                vertex, neighbor, check_normals=False
            ):
                return True
        return False

    def smooth(self, surface: pv.PolyData, rim_cells: Optional[np.ndarray] = None) -> int:
        """Tangential Laplacian step, reprojected onto the input surface."""
        faces = self.active_faces()
        if len(faces) == 0:
            return 0
        current = np.asarray(self.points, dtype=float)
        n = len(current)

        edges = np.unique(
            np.sort(np.vstack([faces[:, [0, 1]], faces[:, [1, 2]], faces[:, [2, 0]]]), 1),
            axis=0,
        )
        sums = np.zeros((n, 3))
        np.add.at(sums, edges[:, 0], current[edges[:, 1]])
        np.add.at(sums, edges[:, 1], current[edges[:, 0]])
        counts = np.bincount(edges.ravel(), minlength=n)

        free = counts > 0
        if self.locked:
            free[list(self.locked)] = False
        indices = np.flatnonzero(free)
        if len(indices) == 0:
            return 0

        normals = np.zeros((n, 3))
        face_normals = _face_normals(current, faces)
        for column in range(3):
            np.add.at(normals, faces[:, column], face_normals)
        size = np.linalg.norm(normals, axis=1)
        normals[size > 0] /= size[size > 0, None]

        step = sums[indices] / counts[indices, None] - current[indices]
        step -= np.sum(step * normals[indices], axis=1, keepdims=True) * normals[indices]
        target = current[indices] + SMOOTHING_STEP * step

        closest_cells, projected = surface.find_closest_cell(
            target, return_closest_point=True
        )
        closest_cells = np.atleast_1d(closest_cells)
        projected = np.reshape(projected, (-1, 3))
        lengths = np.linalg.norm(current[edges[:, 0]] - current[edges[:, 1]], axis=1)
        length_sum = np.zeros(n)
        np.add.at(length_sum, edges[:, 0], lengths)
        np.add.at(length_sum, edges[:, 1], lengths)
        local_size = length_sum[indices] / counts[indices]
        distance = np.linalg.norm(projected - target, axis=1)
        accepted = (np.asarray(closest_cells) >= 0) & (distance <= 0.5 * local_size)
        if rim_cells is not None:
            accepted[accepted] = ~rim_cells[closest_cells[accepted]]

        candidate = current.copy()
        candidate[indices[accepted]] = projected[accepted]

        old_quality = np.full(n, np.inf)
        for column in range(3):
            np.minimum.at(
                old_quality, faces[:, column], _face_min_angles(current, faces)
            )
        old_unit = face_normals / np.maximum(
            np.linalg.norm(face_normals, axis=1, keepdims=True), 1e-300
        )

        for _ in range(32):
            moved = np.any(candidate != current, axis=1)
            if not moved.any():
                break
            quality = _face_min_angles(candidate, faces)
            new_quality = np.full(n, np.inf)
            for column in range(3):
                np.minimum.at(new_quality, faces[:, column], quality)
            new_normals = _face_normals(candidate, faces)
            new_unit = new_normals / np.maximum(
                np.linalg.norm(new_normals, axis=1, keepdims=True), 1e-300
            )
            inverted = np.sum(old_unit * new_unit, axis=1) <= 0.2
            bad = new_quality < old_quality - 1e-12
            bad[faces[inverted].ravel()] = True
            bad &= counts > 0
            if not bad.any():
                break
            revert = bad & moved
            if not revert.any():
                touching = bad[faces].any(axis=1)
                revert[faces[touching].ravel()] = True
                revert &= moved
            candidate[revert] = current[revert]
        else:
            candidate = current

        changed = int(np.sum(np.any(candidate != current, axis=1)))
        self.points = candidate.tolist()
        return changed


def _worst_angle(vertices: np.ndarray, faces: np.ndarray) -> float:
    return float(np.degrees(_face_min_angles(vertices, faces).min())) if len(faces) else 0.0


def clean_surface_mesh(
    vertices,
    triangles,
    constraint_points=None,
    constraint_segments=None,
    iterations: int = 3,
    reference_vertices=None,
    reference_triangles=None,
) -> Tuple[np.ndarray, np.ndarray, SurfaceCleanupReport]:
    """Repair and improve a triangulated surface without touching its PLC.

    Args:
        vertices: (N, 3) mesh vertices.
        triangles: (M, 3) vertex indices.
        constraint_points: (P, 3) PLC vertices, which must not move.
        constraint_segments: (S, 2) indices into constraint_points.
        iterations: Number of collapse/flip/smooth rounds.
        reference_vertices: Vertices of the true source surface, if known.
        reference_triangles: Triangles of the true source surface. With a
            reference, free vertices that meshing pushed off the source are
            moved back onto it, which removes spikes without blurring geology.

    Returns:
        Cleaned vertices, triangles and a report. The inputs are returned
        untouched when the cleaned mesh could not be proven to honour the PLC.
    """
    report = SurfaceCleanupReport()
    input_vertices = np.asarray(vertices, dtype=float)
    input_triangles = np.asarray(triangles, dtype=np.int64)

    def unchanged(reason: str):
        report.applied = False
        report.reason = reason
        return input_vertices, input_triangles, report

    if input_vertices.ndim != 2 or input_vertices.shape[1] != 3 or len(input_vertices) < 3:
        return unchanged("invalid vertex array")
    if input_triangles.ndim != 2 or input_triangles.shape[1] != 3 or len(input_triangles) == 0:
        return unchanged("invalid triangle array")
    if not np.all(np.isfinite(input_vertices)):
        return unchanged("non-finite vertex coordinates")
    if input_triangles.min() < 0 or input_triangles.max() >= len(input_vertices):
        return unchanged("triangle index out of range")

    report.min_angle_before = _worst_angle(input_vertices, input_triangles)
    diagonal = float(np.linalg.norm(np.ptp(input_vertices, axis=0)))
    tolerance = max(RELATIVE_TOLERANCE * diagonal, 1e-12)

    plc_points = (
        np.empty((0, 3))
        if constraint_points is None or len(constraint_points) == 0
        else np.asarray(constraint_points, dtype=float).reshape(-1, 3)
    )
    segments = (
        np.empty((0, 2), dtype=np.int64)
        if constraint_segments is None or len(constraint_segments) == 0
        else np.asarray(constraint_segments, dtype=np.int64).reshape(-1, 2)
    )

    plc_index = np.empty(0, dtype=np.int64)
    if len(plc_points) > 0:
        distances, nearest = cKDTree(input_vertices).query(plc_points)
        limits = _plc_match_limits(plc_points, segments, tolerance)
        plc_index = np.where(distances <= limits, nearest, -1)
        report.unresolved_constraints = int(np.sum(plc_index < 0))

    faces, plc_index, report.welded_vertices = _weld(
        input_vertices, input_triangles, plc_index, tolerance
    )
    if len(faces) == 0:
        return unchanged("no valid triangles after welding")

    points = input_vertices.tolist()
    table = _edge_faces(faces)
    input_boundary = {edge for edge, used in table.items() if len(used) == 1}
    plc_vertices = {int(i) for i in plc_index if i >= 0}

    plc_edges, unresolved = _constraint_edges(
        points, faces, plc_index, segments, tolerance
    )
    report.unresolved_constraints += unresolved
    plc_vertices.update(v for edge in plc_edges for v in edge)

    faces, report.removed_faces, stuck = _remove_nonmanifold_faces(
        input_vertices, faces, plc_edges, plc_vertices
    )
    faces, report.filled_faces = _fill_new_holes(points, faces, input_boundary)

    table = _edge_faces(faces)
    boundary = {edge for edge, used in table.items() if len(used) == 1}
    constrained = plc_edges | boundary
    locked = plc_vertices | {v for edge in constrained for v in edge}

    faces, origin, report.pinned_nonmanifold_vertices = _split_pinch_vertices(
        points, faces, locked
    )
    report.split_vertices = len(origin)

    report.locked_vertices = len(locked)
    report.constrained_edges = len(constrained)

    reference = _ReferenceSurface.build(reference_vertices, reference_triangles)
    surface = (
        reference.poly
        if reference is not None
        else pv.PolyData(
            np.asarray(points, dtype=float),
            np.column_stack([np.full(len(faces), 3), faces]).ravel(),
        )
    )

    mesh = _EditableMesh(points, faces, locked, constrained)
    for _ in range(max(0, int(iterations))):
        if reference is not None:
            restored, largest = mesh.restore_onto_reference(reference)
            report.restored_vertices += restored
            report.largest_restore = max(report.largest_restore, largest)
        report.collapsed_edges += mesh.collapse_short_edges()
        report.collapsed_edges += mesh.remove_slivers()
        for _ in range(3):
            flips = mesh.flip_pass()
            report.flipped_edges += flips
            if flips == 0:
                break
        report.smoothed_moves += mesh.smooth(
            surface, reference.rim_cells if reference is not None else None
        )
    if reference is not None:
        report.untangled_folds = mesh.untangle_folds(reference)
    report.flipped_edges += mesh.flip_pass()

    result_faces = mesh.active_faces()
    result_points = np.asarray(mesh.points, dtype=float)

    keep = np.zeros(len(result_points), dtype=bool)
    keep[result_faces.ravel()] = True
    keep[list(locked)] = True
    new_index = np.cumsum(keep) - 1
    output_vertices = result_points[keep]
    output_faces = new_index[result_faces]

    # Verify the guarantee on the final arrays rather than trusting the edits.
    if not np.all(np.isfinite(output_vertices)):
        return unchanged("non-finite vertices produced")
    if locked and not np.array_equal(
        result_points[list(locked)], input_vertices[list(locked)]
    ):
        return unchanged("a locked vertex moved")
    output_table = _edge_faces(output_faces)
    mapped_plc = {_edge(int(new_index[a]), int(new_index[b])) for a, b in plc_edges}
    if not mapped_plc <= set(output_table):
        return unchanged("a constraint edge was lost")
    used_vertices = set(output_faces.ravel().tolist())
    if any(int(new_index[v]) not in used_vertices for v in plc_vertices):
        return unchanged("a PLC vertex lost its triangles")
    kept_indices = np.flatnonzero(keep)
    output_origin = [origin.get(int(i), int(i)) for i in kept_indices]
    output_boundary = {
        _edge(output_origin[a], output_origin[b])
        for (a, b), used in output_table.items()
        if len(used) == 1
    }
    if not output_boundary <= input_boundary:
        return unchanged("cleanup opened a new boundary")

    report.remaining_nonmanifold_edges = sum(
        1 for used in output_table.values() if len(used) > 2
    )
    if report.remaining_nonmanifold_edges > stuck:
        return unchanged("cleanup created non-manifold edges")

    report.applied = True
    report.min_angle_after = _worst_angle(output_vertices, output_faces)
    return output_vertices, output_faces, report
