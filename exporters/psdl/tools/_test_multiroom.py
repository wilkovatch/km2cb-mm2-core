"""Synthetic checks of the rooms of the Multiroom INST meshes (multiroom.py), through the scene and the PSDL, INST and
CPVS writers, no stock data.

The game places a Multiroom mesh in the direct neighbours of the room of its record that its sphere touches, not in that
room: its record must be in a room next to the ones the mesh covers."""
from pathlib import Path
import struct
import sys
import tempfile
import unittest
from unittest.mock import patch

CORE = Path(__file__).resolve().parents[3]
sys.path[:0] = [str(CORE / 'exporters/psdl'), str(CORE.parents[1] / 'python')]
import multiroom
from psdl_parts import ExportedCityElement
from scene import Scene
from writers.cpvs_writer import CPVSWriter
from writers.inst_writer import INSTWriter
from writers.psdl_writer import PSDLWriter

LANDMARK, MULTIROOM = 0x0100, 0x2000


def floor(room, x0, z0, x1, z1, y=0.0):
    e = ExportedCityElement()
    e.name = str(room) + '_BLOCK'
    e.vertices = [(x0, y, z0), (x0, y, z1), (x1, y, z1), (x1, y, z0)]
    e.indices = [0, 1, 2, 0, 2, 3]
    e.mat = 'grass'
    e.properties['original_name'] = 'Patch ' + str(room)
    return e


def mesh(room, position, lo, hi, flags=MULTIROOM, name='ramp', scale=(1, 1, 1)):
    e = ExportedCityElement()
    e.name = '0,' + str(room) + '_INST'
    e.vertices, e.indices, e.mat = [], [], 'NONE'
    e.translation, e.rotation, e.scale = position, (0, 0, 0, 1), scale
    e.properties.update(original_name='Mesh 1', object=name, flags=str(flags), bounds=','.join(map(str, (*lo, *hi))))
    return e


def row(n, size=10.0):
    # n square rooms along x, and a long one (n + 1) beside all of them
    return [floor(i + 1, i * size, 0, (i + 1) * size, size) for i in range(n)] + [floor(n + 1, 0, size, n * size, 2 * size)]


class Rooms(unittest.TestCase):
    def setUp(self):
        self.folder = tempfile.TemporaryDirectory()
        self.addCleanup(self.folder.cleanup)
        self.root = Path(self.folder.name)
        self.psdl = str(self.root / 'test.psdl')

    def export(self, elements, write_psdl=True):
        # the INST part, the rooms of the INST records and the warnings
        scene = Scene(elements)
        writer = PSDLWriter(scene, self.psdl, False, False)
        if write_psdl:
            writer.write()
        with patch.object(multiroom.report, 'warning') as warning:
            multiroom.place_multiroom_meshes(scene, [str(self.root)], writer.read_perimeters)
        INSTWriter(scene, self.psdl).write()
        room, flags = struct.unpack_from('<HH', (self.root / 'test.inst').read_bytes())
        self.scene = scene
        return scene.of_type('INST')[0], room, flags, [c.args[0] for c in warning.call_args_list]

    def test_record_in_the_room_beside_the_covered_ones(self):
        # a mesh over the first two rooms of the row, its origin in the first: only the long one is next to both
        part, room, flags, warnings = self.export(row(3) + [mesh(1, (5, 0, 5), (-3, 0, -3), (13, 2, 3))])
        self.assertEqual((room, flags), (4, MULTIROOM))
        self.assertLessEqual({1, 2}, set(part.placed_blocks))
        self.assertNotIn(4, part.placed_blocks)
        self.assertEqual(warnings, [])

    def test_same_rooms_without_writing_the_psdl(self):
        part, room, _, _ = self.export(row(3) + [mesh(1, (5, 0, 5), (-3, 0, -3), (13, 2, 3))], write_psdl=False)
        self.assertEqual(room, 4)
        self.assertFalse(Path(self.psdl).exists())

    def test_other_meshes_keep_their_room(self):
        for flags in (LANDMARK, 0, MULTIROOM | LANDMARK):
            part, room, written, warnings = self.export(row(3) + [mesh(1, (5, 0, 5), (-3, 0, -3), (13, 2, 3), flags)])
            self.assertEqual((room, written, part.placed_blocks, warnings), (1, flags, None, []))

    def test_no_room_beside_all_the_covered_ones(self):
        # over two rooms that are the whole city: the wheels go through it in one of them
        rooms = [floor(1, 0, 0, 10, 10), floor(2, 10, 0, 20, 10)]
        part, room, _, warnings = self.export(rooms + [mesh(1, (8, 0, 5), (-3, 0, -3), (9, 2, 3))])
        self.assertEqual(room, 1)
        self.assertEqual(part.placed_blocks, [2])
        self.assertEqual(len(warnings), 1)
        self.assertIn('Patch 1', warnings[0])
        self.assertNotIn('Patch 2', warnings[0])

    def test_far_from_the_edges_of_its_room(self):
        # the game would place it nowhere
        rooms = [floor(1, 0, 0, 100, 100), floor(2, 100, 0, 200, 100)]
        part, room, _, warnings = self.export(rooms + [mesh(1, (50, 0, 50), (-1, 0, -1), (1, 1, 1))])
        self.assertEqual((room, part.placed_blocks), (1, []))
        self.assertEqual(len(warnings), 1)
        self.assertIn('Use Landmark', warnings[0])

    def test_rooms_at_another_height(self):
        # a deck is over the road below it, and a tunnel is not in the hill over it
        low, high = floor(1, 0, 0, 10, 10), floor(2, 0, 0, 10, 10, y=30.0)
        floors = multiroom.Floors(Scene([low, high]))
        points = multiroom.np.array([(5.0, 5.0)])
        self.assertEqual(floors.covered(points, 5, 8), {1: 1})
        self.assertEqual(floors.covered(points, 0, 8), {1: 1})
        self.assertEqual(floors.covered(points, 28, 35), {2: 1})

    def test_bound_larger_than_the_model(self):
        # the model is in the first room, its bound goes over the second one too (the x of the file is mirrored)
        small = mesh(1, (5, 0, 5), (-3, 0, -3), (3, 2, 3))
        floors = multiroom.Floors(Scene(row(3)))
        covered = []
        (self.root / 'bound').mkdir()
        (self.root / 'bound/RAMP_BOUND.bnd').write_text('version: 1.01\nverts: 2\n\nv 3 0 -3\nv -13 2 3\n')
        with patch.object(multiroom, 'best_room', side_effect=lambda p, rooms, *_: covered.append(set(rooms))):
            for folders in ([], [str(self.root)]):
                scene = Scene(row(3) + [small])
                multiroom.MultiroomPlacer(scene, folders).place(scene.of_type('INST')[0], floors)
        self.assertEqual(covered, [{1}, {1, 2}])
        placer = multiroom.MultiroomPlacer(None, [str(self.root)])
        self.assertEqual(placer.collision_box('ramp', None), ([-3, 0, -3], [13, 2, 3]))
        self.assertEqual(placer.collision_box('other', 'model'), 'model')
        (self.root / 'bound/empty_bound.bnd').write_text('version: 1.01\nverts: 0\n')
        with patch.object(multiroom.report, 'warning') as warning:
            self.assertEqual(placer.collision_box('empty', 'model'), 'model')
        warning.assert_called_once()

    def test_visible_from_the_rooms_it_is_placed_in(self):
        part = self.export(row(3) + [mesh(1, (5, 0, 5), (-3, 0, -3), (13, 2, 3))])[0]
        targets = CPVSWriter(self.scene, self.psdl, False).inputs()[1]
        self.assertEqual([len(t) for t in targets], [2 + 2 * (b in part.placed_blocks) for b in (1, 2, 3, 4)])


class Touched(unittest.TestCase):
    SQUARE = [(0, 0, 1), (10, 0, 2), (10, 10, 3), (0, 10, 0)]

    def test_edges_within_the_radius(self):
        self.assertEqual(multiroom.touched_rooms(self.SQUARE, (5, 2), 3), [1])
        self.assertEqual(multiroom.touched_rooms(self.SQUARE, (5, 5), 6), [1, 2, 3])
        self.assertEqual(multiroom.touched_rooms(self.SQUARE, (5, 5), 4), [])

    def test_room_at_a_corner(self):
        corner = [(0, 0, 7), *self.SQUARE]
        self.assertEqual(multiroom.touched_rooms(corner, (1, 1), 2), [7, 1])
        self.assertEqual(multiroom.touched_rooms(corner, (5, 1), 2), [1])

    def test_rooms_the_game_takes_at_most(self):
        many = [(i, 0, i + 1) for i in range(40)] + [(40, 1, 0)]
        self.assertEqual(len(multiroom.touched_rooms(many, (20, 0), 100)), multiroom.MAX_TOUCHED_ROOMS)


if __name__ == '__main__':
    unittest.main()
