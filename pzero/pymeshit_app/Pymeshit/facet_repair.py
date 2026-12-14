"""Repair self-intersecting TetGen input by moving facets to valid positions.

Only vertex positions change. Triangles are never split or removed, so a repair
cannot open cracks. Vertices shared between surfaces (the PLC), open surface
boundaries and planar surfaces such as model walls are never moved.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass, field
from typing import Dict, Hashable, List, Mapping, Sequence, Set, Tuple

import numpy as np
from scipy.sparse import coo_matrix
from scipy.sparse.csgraph import connected_components
from scipy.spatial import cKDTree

logger = logging.getLogger(__name__)

# Coincidence tolerance as a fraction of the model diagonal.
SHARED_TOLERANCE = 1e-7
# Plane distances below this fraction of the model diagonal count as touching.
CONTACT_TOLERANCE = 1e-9
PLANAR_TOLERANCE = 1e-6
# Vertices pushed back from a wall stop this fraction of an edge length inside it.
WALL_MARGIN_RATIO = 0.1
SEED_MATCH_DISTANCE = 1.0
RELAX_STEP = 0.6
RELAX_PASSES = 15
MAX_ATTEMPTS = 40
MAX_RINGS = 6


@dataclass
class FacetRepairReport:
    initial_crossings: int = 0
    remaining_crossings: int = 0
    moved_vertices: int = 0
    largest_move: float = 0.0
    moved_by_surface: Dict[Hashable, int] = field(default_factory=dict)

    @property
    def resolved(self) -> bool:
        return self.remaining_crossings == 0

    def summary(self) -> str:
        return (
            f"crossing triangle pairs {self.initial_crossings} -> "
            f"{self.remaining_crossings}; {self.moved_vertices} vertices moved "
            f"(largest move {self.largest_move:.2f})"
        )


def _crossing_length(t1: np.ndarray, t2: np.ndarray, eps: float) -> float:
    """Length of the transversal intersection of two triangles, 0.0 if none."""
    n1 = np.cross(t1[1] - t1[0], t1[2] - t1[0])
    n2 = np.cross(t2[1] - t2[0], t2[2] - t2[0])
    s1, s2 = np.linalg.norm(n1), np.linalg.norm(n2)
    if s1 == 0.0 or s2 == 0.0:
        return 0.0
    n1, n2 = n1 / s1, n2 / s2
    d2 = (t2 - t1[0]) @ n1
    d1 = (t1 - t2[0]) @ n2
    d2 = np.where(np.abs(d2) < eps, 0.0, d2)
    d1 = np.where(np.abs(d1) < eps, 0.0, d1)
    if np.all(d2 == 0.0) or np.all(d1 == 0.0):
        return 0.0
    if np.all(d2 > 0) or np.all(d2 < 0) or np.all(d1 > 0) or np.all(d1 < 0):
        return 0.0
    direction = np.cross(n1, n2)
    size = np.linalg.norm(direction)
    if size < 1e-12:
        return 0.0
    direction = direction / size

    def interval(triangle: np.ndarray, distance: np.ndarray) -> List[float]:
        values = []
        for i in range(3):
            j = (i + 1) % 3
            if distance[i] == 0.0:
                values.append(float(triangle[i] @ direction))
            elif distance[i] * distance[j] < 0.0:
                point = triangle[i] + (triangle[j] - triangle[i]) * distance[i] / (
                    distance[i] - distance[j]
                )
                values.append(float(point @ direction))
        return values

    a, b = interval(t1, d1), interval(t2, d2)
    if len(a) < 2 or len(b) < 2:
        return 0.0
    return max(0.0, min(max(a), max(b)) - max(min(a), min(b)))


class _Model:
    """All surfaces in one vertex array, with what may and may not move."""

    def __init__(self, surfaces: Mapping[Hashable, dict]):
        self.keys = list(surfaces)
        chunks, faces, vertex_surface, face_surface = [], [], [], []
        self.offsets: Dict[Hashable, Tuple[int, int]] = {}
        offset = 0
        for number, key in enumerate(self.keys):
            points = np.asarray(surfaces[key]["vertices"], dtype=float)[:, :3]
            triangles = np.asarray(surfaces[key]["triangles"], dtype=np.int64)[:, :3]
            chunks.append(points)
            faces.append(triangles + offset)
            vertex_surface.append(np.full(len(points), number))
            face_surface.append(np.full(len(triangles), number))
            self.offsets[key] = (offset, offset + len(points))
            offset += len(points)

        self.points = np.vstack(chunks)
        self.faces = np.vstack(faces)
        self.vertex_surface = np.concatenate(vertex_surface)
        self.face_surface = np.concatenate(face_surface)
        extent = np.ptp(self.points, axis=0)
        self.diagonal = float(np.linalg.norm(extent))
        self.contact = CONTACT_TOLERANCE * self.diagonal

        tree = cKDTree(self.points)
        pairs = tree.query_pairs(SHARED_TOLERANCE * self.diagonal, output_type="ndarray")
        size = len(self.points)
        if len(pairs):
            graph = coo_matrix(
                (np.ones(len(pairs)), (pairs[:, 0], pairs[:, 1])), shape=(size, size)
            )
            _, self.position_id = connected_components(graph, directed=False)
        else:
            self.position_id = np.arange(size)

        self.edges = np.unique(
            np.sort(
                np.vstack(
                    [self.faces[:, [0, 1]], self.faces[:, [1, 2]], self.faces[:, [2, 0]]]
                ),
                axis=1,
            ),
            axis=0,
        )

        self.planes: Dict[int, Tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray]] = {}
        for number in range(len(self.keys)):
            self._detect_plane(number)

        self.movable = self._movable_vertices(pairs)
        lengths = np.linalg.norm(
            self.points[self.edges[:, 0]] - self.points[self.edges[:, 1]], axis=1
        )
        self.edge_size = np.array(
            [
                float(np.median(lengths[self.vertex_surface[self.edges[:, 0]] == number]))
                if np.any(self.vertex_surface[self.edges[:, 0]] == number)
                else 0.0
                for number in range(len(self.keys))
            ]
        )
        self.start = self.points.copy()
        self._sides: Dict[Tuple[int, int], float] = {}

    def _detect_plane(self, number: int) -> None:
        points = self.points[self.vertex_surface == number]
        if len(points) < 3:
            return
        centre = points.mean(axis=0)
        _, values, vectors = np.linalg.svd(points - centre, full_matrices=False)
        if values[-1] / np.sqrt(len(points)) > PLANAR_TOLERANCE * self.diagonal:
            return
        normal, u, v = vectors[2], vectors[0], vectors[1]
        relative = points - centre
        limits = np.array(
            [
                [(relative @ u).min(), (relative @ u).max()],
                [(relative @ v).min(), (relative @ v).max()],
            ]
        )
        self.planes[number] = (centre, normal, np.vstack([u, v]), limits)

    def _movable_vertices(self, shared_pairs: np.ndarray) -> np.ndarray:
        counts = np.zeros(len(self.points), dtype=np.int64)
        edge_table: Dict[Tuple[int, int], int] = {}
        for a, b, c in self.faces.tolist():
            for edge in ((a, b), (b, c), (c, a)):
                key = (min(edge), max(edge))
                edge_table[key] = edge_table.get(key, 0) + 1
        for (a, b), used in edge_table.items():
            if used != 2:
                counts[a] += 1
                counts[b] += 1

        movable = np.bincount(self.faces.ravel(), minlength=len(self.points)) > 0
        movable[counts > 0] = False
        if len(shared_pairs):
            different = (
                self.vertex_surface[shared_pairs[:, 0]]
                != self.vertex_surface[shared_pairs[:, 1]]
            )
            movable[shared_pairs[different].ravel()] = False
        for number in self.planes:
            movable[self.vertex_surface == number] = False
        return movable

    def crossings(self, points: np.ndarray) -> List[Tuple[int, int]]:
        triangles = points[self.faces]
        lows, highs = triangles.min(axis=1), triangles.max(axis=1)
        order = np.argsort(lows[:, 0])
        sorted_low_x = lows[order, 0]
        position = self.position_id[self.faces]
        found: List[Tuple[int, int]] = []
        for rank, face in enumerate(order.tolist()):
            stop = np.searchsorted(sorted_low_x, highs[face, 0], side="right")
            if stop <= rank + 1:
                continue
            candidates = order[rank + 1 : stop]
            candidates = candidates[
                (lows[candidates, 1] <= highs[face, 1])
                & (highs[candidates, 1] >= lows[face, 1])
                & (lows[candidates, 2] <= highs[face, 2])
                & (highs[candidates, 2] >= lows[face, 2])
            ]
            surface = int(self.face_surface[face])
            for other in candidates.tolist():
                other_surface = int(self.face_surface[other])
                if surface in self.planes and other_surface in self.planes:
                    continue
                if len(set(position[face].tolist()) & set(position[other].tolist())) >= 2:
                    continue
                if _crossing_length(triangles[face], triangles[other], self.contact) > max(
                    self.contact, 1e-9
                ):
                    found.append((face, other))
        return found

    def wall_pairs(self, crossings: Sequence[Tuple[int, int]]) -> Set[Tuple[int, int]]:
        """Return (moving surface, wall surface) for every wall that is pierced."""
        pairs: Set[Tuple[int, int]] = set()
        for a, b in crossings:
            first, second = int(self.face_surface[a]), int(self.face_surface[b])
            if first in self.planes and second not in self.planes:
                pairs.add((second, first))
            elif second in self.planes and first not in self.planes:
                pairs.add((first, second))
        return pairs

    def _inner_side(self, surface: int, wall: int) -> float:
        key = (surface, wall)
        if key not in self._sides:
            centre, normal, _, _ = self.planes[wall]
            distance = (self.start[self.vertex_surface == surface] - centre) @ normal
            self._sides[key] = 1.0 if np.median(distance) >= 0.0 else -1.0
        return self._sides[key]

    def clamp_to_walls(
        self, points: np.ndarray, pairs: Set[Tuple[int, int]]
    ) -> np.ndarray:
        """Bring free vertices that went through a wall back inside it."""
        clamped = np.zeros(len(points), dtype=bool)
        for surface, wall in pairs:
            centre, normal, axes, limits = self.planes[wall]
            side = self._inner_side(surface, wall)
            margin = WALL_MARGIN_RATIO * float(self.edge_size[surface])
            indices = np.flatnonzero(
                (self.vertex_surface == surface) & self.movable
            )
            relative = points[indices] - centre
            distance = side * (relative @ normal)
            in_plane = relative @ axes.T
            within = np.all(
                (in_plane >= limits[:, 0] - margin) & (in_plane <= limits[:, 1] + margin),
                axis=1,
            )
            wrong = (distance < margin) & within
            if wrong.any():
                moved = indices[wrong]
                points[moved] += ((margin - distance[wrong]) * side)[:, None] * normal
                clamped[moved] = True
        return clamped

    def relax(self, points: np.ndarray, patch: np.ndarray) -> None:
        """One Laplacian relaxation step over a patch of free vertices."""
        edges = self.edges
        sums = np.zeros_like(points)
        np.add.at(sums, edges[:, 0], points[edges[:, 1]])
        np.add.at(sums, edges[:, 1], points[edges[:, 0]])
        counts = np.bincount(edges.ravel(), minlength=len(points))
        indices = np.flatnonzero(patch & (counts > 0))
        points[indices] += RELAX_STEP * (
            sums[indices] / counts[indices, None] - points[indices]
        )

    def patch_for(
        self, crossings: Sequence[Tuple[int, int]], seeds: np.ndarray, rings: int
    ) -> np.ndarray:
        region = seeds.copy()
        if crossings:
            region[self.faces[np.asarray(crossings).ravel()].ravel()] = True
        for _ in range(rings):
            grown = region.copy()
            grown[self.edges[:, 0][region[self.edges[:, 1]]]] = True
            grown[self.edges[:, 1][region[self.edges[:, 0]]]] = True
            region = grown
        return region & self.movable

    def degenerate_faces(self, points: np.ndarray) -> int:
        normals = np.cross(
            points[self.faces[:, 1]] - points[self.faces[:, 0]],
            points[self.faces[:, 2]] - points[self.faces[:, 0]],
        )
        limit = 1e-12 * self.diagonal * self.diagonal
        return int(np.sum(np.linalg.norm(normals, axis=1) <= limit))


def repair_facet_positions(
    surfaces: Mapping[Hashable, dict],
    seed_triangles: Sequence[np.ndarray] = (),
) -> Tuple[Dict[Hashable, np.ndarray], FacetRepairReport]:
    """Move free vertices so that surfaces stop crossing themselves and each other.

    Args:
        surfaces: Mapping of surface key to a dict with "vertices" and "triangles".
        seed_triangles: (3, 3) coordinate arrays of facets TetGen rejected. These
            are repaired even when no transversal crossing is found through them.

    Returns:
        New vertex arrays by surface key, in the original vertex order, and a report.
        A step is kept only if it reduces the number of crossings.
    """
    model = _Model(surfaces)
    report = FacetRepairReport()

    seeds = np.zeros(len(model.points), dtype=bool)
    if len(seed_triangles):
        corners = np.vstack([np.asarray(t, dtype=float)[:, :3] for t in seed_triangles])
        distances, nearest = cKDTree(model.points).query(corners)
        seeds[nearest[distances <= SEED_MATCH_DISTANCE]] = True

    current = model.points.copy()
    crossings = model.crossings(current)
    report.initial_crossings = len(crossings)
    logger.info("Facet repair: %d crossing triangle pairs found", len(crossings))

    rings = 1
    seeded_pass_pending = bool(seeds.any())
    for _ in range(MAX_ATTEMPTS):
        if not crossings and not seeded_pass_pending:
            break
        trial = current.copy()
        walls = model.wall_pairs(crossings)
        patch = model.patch_for(crossings, seeds, rings)
        clamped = model.clamp_to_walls(trial, walls)
        patch = patch | clamped
        for _ in range(RELAX_PASSES):
            model.relax(trial, patch)
            model.clamp_to_walls(trial, walls)

        remaining = model.crossings(trial)
        better = len(remaining) < len(crossings) or (
            seeded_pass_pending and len(remaining) <= len(crossings)
        )
        seeded_pass_pending = False
        if better and model.degenerate_faces(trial) <= model.degenerate_faces(current):
            current, crossings = trial, remaining
        else:
            rings += 1
            if rings > MAX_RINGS:
                break

    report.remaining_crossings = len(crossings)
    moves = np.linalg.norm(current - model.start, axis=1)
    report.moved_vertices = int(np.count_nonzero(moves))
    report.largest_move = float(moves.max()) if len(moves) else 0.0

    output: Dict[Hashable, np.ndarray] = {}
    for key, (begin, end) in model.offsets.items():
        output[key] = current[begin:end].copy()
        moved = int(np.count_nonzero(moves[begin:end]))
        if moved:
            report.moved_by_surface[key] = moved
    return output, report
