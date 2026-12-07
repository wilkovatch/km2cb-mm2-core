"""Bounded synthetic checks of the collision density estimate of the PSDL rooms (psdl_collision) and of the warning of
the writer, no stock data."""
from pathlib import Path
from types import SimpleNamespace
import math
import sys
import unittest
from unittest.mock import patch

import numpy as np

CORE = Path(__file__).resolve().parents[3]
sys.path[:0] = [str(CORE / 'exporters/psdl'), str(CORE.parents[1] / 'python')]
from writers import psdl_collision  # noqa: E402
from writers.psdl_writer import PSDLWriter, PerimeterVert  # noqa: E402


def header(typ, n, last=False):
    # an attribute with its count in the subtype, or in the next word
    return [(0x80 if last else 0) | (typ << 3) | (n if n < 8 else 0)] + ([] if n < 8 else [n])


def corner_room(segments):
    # an intersection like the one of the Lublin crash: two corners whose curb is an arc of the segments, each with a
    # fan of the road surface from a point 10 m away and a sidewalk strip 4 m wide along the arc; (2D positions, words)
    xz = [(0.0, 0.0)]  # the unused first vertex
    words = []
    for side in (-1, 1):
        far = len(xz)
        xz.append((side * 10.0, -10.0))
        curb, outer = [], []
        for k in range(segments + 1):
            a = math.pi / 2 * k / segments
            for radius, ids in ((6.0, curb), (2.0, outer)):
                ids.append(len(xz))
                xz.append((side * (8.0 - radius * math.cos(a)), 8.0 - radius * math.sin(a)))
        words += header(6, segments) + [far] + curb
        words += header(1, segments + 1, last=side == 1) + [v for pair in zip(curb, outer) for v in pair]
    return np.array(xz), words


def estimate(segments):
    xz, words = corner_room(segments)
    return psdl_collision.max_gathered(words, xz, (xz[1:].min(0), xz[1:].max(0)))


class Estimate(unittest.TestCase):
    def test_dense_corners_go_over_the_limit(self):
        n, centre = estimate(58)
        self.assertGreater(n, psdl_collision.MAX_GATHERED_POLYGONS)
        self.assertEqual(len(centre), 2)

    def test_ordinary_corners_stay_low(self):
        n, _ = estimate(8)
        self.assertLess(n, psdl_collision.WARNING_POLYGONS // 2)

    def test_a_far_query_takes_nothing(self):
        xz, words = corner_room(8)
        prims = psdl_collision.primitives(words, xz)
        self.assertEqual(int(psdl_collision.gathered(prims, np.array([[500.0, 500.0]]))[0]), 0)

    def test_road_strips_take_only_the_sections_near_the_car(self):
        # a straight road strip (2 vertices per section) 1 km long, 1 m sections: about the sections within the radius
        xz = [(0.0, 0.0)]
        ids = []
        for k in range(1001):
            for x in (-5.0, 5.0):
                ids.append(len(xz))
                xz.append((x, float(k)))
        words = header(2, 1001, last=True) + ids
        prims = psdl_collision.primitives(words, np.array(xz))
        n = int(psdl_collision.gathered(prims, np.array([[0.0, 500.0]]))[0])
        self.assertLessEqual(n, 2 * psdl_collision.QUERY_RADIUS + 2)

    def test_empty_room(self):
        self.assertEqual(psdl_collision.max_gathered([], np.zeros((1, 2)), ((0, 0), (1, 1))), (0, None))


def writer_warnings(segments):
    xz, words = corner_room(segments)
    writer = PSDLWriter(None, 'x.psdl', False, False)
    writer.vertices_xz = None
    writer.vertices = [(x, z, 1.5) for x, z in xz[1:]]  # the space of the writers: (x, z, y)
    writer.perim_points = [PerimeterVert(i, []) for i in range(1, len(xz))]
    writer.shorts_lists = [words]
    block = [SimpleNamespace(geo=SimpleNamespace(type='IS', properties={'original_name': 'Intersection 7 [surface]'}))]
    with patch('writers.psdl_writer.report.warning') as warning:
        writer.check_collision_density(block, 4)
    return warning.call_args_list


class WriterWarning(unittest.TestCase):
    def test_dense_intersection(self):
        calls = writer_warnings(58)
        self.assertEqual(len(calls), 1)
        message, kwargs = calls[0].args[0], calls[0].kwargs
        self.assertIn('block 5', message)
        self.assertIn('Invalid cmd', message)
        self.assertIn('sidewalk segments', message)
        self.assertEqual(kwargs['element'], 'Intersection 7')
        self.assertEqual(kwargs['kind'], 'intersection')
        self.assertEqual(kwargs['position'][1], 1.5)  # program coordinates: y up

    def test_ordinary_intersection(self):
        self.assertEqual(writer_warnings(8), [])


if __name__ == '__main__':
    unittest.main()
