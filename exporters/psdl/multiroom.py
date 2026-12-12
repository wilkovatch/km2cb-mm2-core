# The rooms of the INST meshes with the Multiroom flag. The game places a copy of them in each direct neighbour of the
# room of their record that their sphere touches, but not in that room itself (see "INST modifiers" in
# docs/agents/props-and-parked-cars.md of the core): in the room under the mesh, as for the other meshes, the wheels
# would go through it there. So the record gets a room next to the ones the mesh covers, as in the original cities.

import math
from pathlib import Path

import numpy as np

from bridge_export import find_file, pkg_vertices
from writers import report
from writers.cpvs_writer import FLOOR_TYPES, flat_triangles, part_triangles
from writers.inst_writer import INST_LANDMARK, INST_MULTIROOM
from scene import to_writer_space

MAX_TOUCHED_ROOMS = 32  # the rooms the game takes at most for a mesh
SAMPLES = 21  # along each side of the box of the mesh
HEIGHT_TOLERANCE = 1.0  # m, the floors this far from the box of the mesh are still at its height
MAX_MISSED = 0.05  # the part of the mesh outside of the rooms the game places it in, without a warning


def is_multiroom(part):
    # whether the game places the part room by room (it doesn't with the landmark flag)
    flags = int(part.properties.get('flags', 0)) >> 8 if part.type == 'INST' else 0
    return bool(flags & INST_MULTIROOM) and not flags & INST_LANDMARK


def touched_rooms(perimeter, centre, radius):
    # the neighbours of a room touched by a sphere, as the game finds them (cityLevel::GetTouchedNeighbors, 0x446cd0:
    # seen from above, one step from the room, which is not one of them). perimeter: the points (x, y, room across the
    # edge to the next point, 0 for none), as written in the PSDL
    res = []
    r2 = radius * radius
    for k, (x, y, room) in enumerate(perimeter):
        if room == 0 or room in res:
            continue
        x1, y1, _ = perimeter[(k + 1) % len(perimeter)]
        ax, ay, bx, by = x - centre[0], y - centre[1], x1 - centre[0], y1 - centre[1]
        if x == x1 and y == y1:  # a room that only touches the perimeter there
            touched = ax * ax + ay * ay < r2
        else:
            length2 = (x1 - x) ** 2 + (y1 - y) ** 2
            reach = 2 * (length2 + r2)
            touched = ax * ax + ay * ay < reach and bx * bx + by * by < reach and length2 * r2 > (ax * by - ay * bx) ** 2
        if touched:
            res.append(room)
            if len(res) == MAX_TOUCHED_ROOMS:
                break
    return res


def best_room(perimeters, covered, centre, radius):
    # the room (its number in the PSDL, from 1) to write for a mesh covering some rooms (room -> how much of it), the
    # rooms the game places it in and how much of the mesh is in the other ones: the room missing the least, then the
    # one reaching the most rooms (as the original cities mostly have it), then the one with the longest border with the
    # covered rooms. None if none reaches a covered room
    candidates = {across for room in covered for _, _, across in perimeters[room - 1] if across > 0}
    best = None
    for room in sorted(candidates):
        touched = touched_rooms(perimeters[room - 1], centre, radius)
        if not any(r in covered for r in touched):
            continue
        missed = sum(n for r, n in covered.items() if r not in touched)
        perimeter = perimeters[room - 1]
        border = sum(math.dist(perimeter[k][:2], perimeter[(k + 1) % len(perimeter)][:2])
                     for k in range(len(perimeter)) if perimeter[k][2] in covered)
        key = (missed, -len(touched), -border)
        if best is None or key < best[0]:
            best = (key, room, touched)
    return None if best is None else (best[1], best[2], best[0][0])


def bound_box(path):
    # the box of the vertices of a .bnd file, in the space of the program (x mirrored)
    vertices = []
    with open(path, 'r', encoding='latin-1') as f:
        for line in f:
            words = line.split()
            if len(words) >= 4 and words[0] == 'v':
                vertices.append((-float(words[1]), float(words[2]), float(words[3])))
    if not vertices:
        raise ValueError('the bound has no vertices')
    return [min(c) for c in zip(*vertices)], [max(c) for c in zip(*vertices)]


class Floors:
    # the floors of the rooms, to find the ones a mesh covers
    def __init__(self, scene):
        triangles, rooms = [], []
        for part in scene.parts:
            if part.type not in FLOOR_TYPES:
                continue
            room = scene.block_index(part.block) + 1
            tris = flat_triangles(part_triangles(part))
            if room > 0 and len(tris) > 0:
                triangles.append(tris)
                rooms.append(np.full(len(tris), room))
        self.triangles = np.concatenate(triangles) if triangles else np.zeros((0, 3, 3))
        self.rooms = np.concatenate(rooms) if rooms else np.zeros(0, dtype=int)
        self.lows = self.triangles.min(axis=1)
        self.highs = self.triangles.max(axis=1)

    def covered(self, points, low, high):
        # for each room, the points (n, 2) it is under: the floors between the heights of the mesh, else the closest
        # one below it (the road under a deck: a car on the deck is in its room)
        near = np.flatnonzero(np.all(self.lows[:, :2] <= points.max(axis=0), axis=1)
                              & np.all(self.highs[:, :2] >= points.min(axis=0), axis=1)
                              & (self.lows[:, 2] <= high + HEIGHT_TOLERANCE))
        at_height = [set() for _ in points]
        below = [None] * len(points)
        for t in near:
            a, b, c = self.triangles[t]
            area = (b[0] - a[0]) * (c[1] - a[1]) - (b[1] - a[1]) * (c[0] - a[0])
            if abs(area) < 1e-9:
                continue
            d = points - a[:2]
            u = (d[:, 0] * (c[1] - a[1]) - d[:, 1] * (c[0] - a[0])) / area
            v = ((b[0] - a[0]) * d[:, 1] - (b[1] - a[1]) * d[:, 0]) / area
            heights = a[2] + u * (b[2] - a[2]) + v * (c[2] - a[2])
            for i in np.flatnonzero((u >= -1e-9) & (v >= -1e-9) & (u + v <= 1 + 1e-9)):
                if low - HEIGHT_TOLERANCE <= heights[i] <= high + HEIGHT_TOLERANCE:
                    at_height[i].add(int(self.rooms[t]))
                elif heights[i] < low and (below[i] is None or heights[i] > below[i][0]):
                    below[i] = (heights[i], int(self.rooms[t]))
        res = {}
        for i in range(len(points)):
            for room in at_height[i] or ({below[i][1]} if below[i] else ()):
                res[room] = res.get(room, 0) + 1
        return res


class MultiroomPlacer:
    # folders: where the models are looked for (the city and common folders)
    def __init__(self, scene, folders):
        self.scene = scene
        self.folders = folders
        self.radii = {}
        self.boxes = {}

    def find(self, folder, name):
        # a file of the city or common folders, None if there isn't one
        return next(filter(None, (find_file(Path(root) / folder, name) for root in self.folders)), None)

    def model_radius(self, name, box):
        # the distance of the farthest vertex of the model from its origin: the game takes it without the scale of the
        # instance. The one of its box if the model can't be read
        if name not in self.radii:
            self.radii[name] = None
            path = self.find('geometry', name + '.pkg')
            if path:
                try:
                    self.radii[name] = max(math.sqrt(sum(c * c for c in v)) for v in pkg_vertices(path))
                except Exception as e:
                    report.warning('the model ' + name + ' could not be read, the rooms of its Multiroom meshes are '
                                   'found from its box: ' + str(e))
        if self.radii[name] is not None:
            return self.radii[name]
        return math.sqrt(sum(max(abs(lo), abs(hi)) ** 2 for lo, hi in zip(*box)))

    def collision_box(self, name, box):
        # the box of the bound of the model, which can be larger (the tunnels of San Francisco have a model only of
        # their ends), or the one of the model if the city doesn't have the bound
        if name not in self.boxes:
            self.boxes[name] = None
            path = self.find('bound', name + '_bound.bnd')
            if path:
                try:
                    self.boxes[name] = bound_box(path)
                except (OSError, ValueError) as e:
                    report.warning('the bound ' + path.name + ' could not be read, the rooms of its Multiroom meshes '
                                   'are found from the model: ' + str(e))
        return self.boxes[name] or box

    def place(self, part, floors):
        # gives the part the room of its record (block) and the rooms the game places it in (placed_blocks)
        bounds = part.properties.get('bounds')
        if not bounds:
            return
        values = [float(v) for v in str(bounds).split(',')]
        name = part.properties['object']
        model_box = values[:3], values[3:6]
        box = self.collision_box(name, model_box)
        matrix = part.transform_matrix()

        def placed(x, y, z):
            return np.dot(matrix, (*to_writer_space((x, y, z)), 1))[:3]

        lo, hi = box
        heights = [placed(x, y, z)[2] for x in (lo[0], hi[0]) for y in (lo[1], hi[1]) for z in (lo[2], hi[2])]
        steps = [(i + 0.5) / SAMPLES for i in range(SAMPLES)]
        points = np.array([placed(lo[0] + (hi[0] - lo[0]) * i, (lo[1] + hi[1]) / 2, lo[2] + (hi[2] - lo[2]) * j)[:2]
                           for i in steps for j in steps])
        covered = floors.covered(points, min(heights), max(heights))
        blocks = self.scene.blocks
        found = best_room(self.scene.perimeters, covered, part.position, self.model_radius(name, model_box))
        if found is None:
            self.warn(part, "can't be Multiroom here: the game places it only in the blocks next to the one of its "
                      "record, and it doesn't reach the edge of its own. Use Landmark instead")
            part.placed_blocks = []
            return
        room, touched, missed = found
        part.block = blocks[room - 1][0]
        part.placed_blocks = [blocks[r - 1][0] for r in touched]
        if missed > MAX_MISSED * sum(covered.values()):
            names = sorted({self.block_name(blocks[r - 1][0]) for r in covered if r not in touched})
            self.warn(part, "is Multiroom, but no block is next to all the ones it covers: the wheels go through it in "
                      + ', '.join(names) + ". Split the mesh, or use Landmark if it is in a single block")

    def block_name(self, block):
        # the name of an element of the block, as the warnings name them
        for part in self.scene.parts:
            if part.block == block and part.type in FLOOR_TYPES and part.properties.get('original_name'):
                return report.element_name(part.properties['original_name'])
        return 'block ' + str(block)

    def warn(self, part, text):
        name = part.properties.get('original_name') or part.properties['object']
        x, y, height = part.position
        report.warning('the INST mesh ' + name + ' ' + text, element=name, kind='meshInstance', position=[x, height, y])


def place_multiroom_meshes(scene, folders, trace_perimeters):
    # trace_perimeters: sets the perimeters of the scene, if the PSDL wasn't written
    parts = [p for p in scene.parts if is_multiroom(p)]
    if not parts:
        return
    if scene.perimeters is None:
        trace_perimeters()
    floors = Floors(scene)
    placer = MultiroomPlacer(scene, folders)
    for part in parts:
        placer.place(part, floors)
