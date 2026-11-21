"""Checks of the roundabouts (the roundabout intersection type, roundabout.py) on the export JSON written by the
roundabouts API self-test of the core (its path in KM2_ROUNDABOUT_JSON, skipped without it): a room and a BAI
intersection per sector, the intersection inside its room, the one-way ring roads going around in the direction of the
traffic, the roads entering with the entry rule, and the waypoints of the opponents on a roundabout replaced by the
intersections of the sectors they drive through."""
import math
import os
from pathlib import Path
import sys
import unittest

import numpy as np

CORE = Path(__file__).resolve().parents[3]
sys.path[:0] = [str(CORE / 'exporters/psdl'), str(CORE.parents[1] / 'python')]
from DecodeExportedJson import DecodeExportedJson
from json_processor import JsonProcessor
from roundabout import expand_waypoints, sectors
from traffic.network import ROUNDABOUT_RING_PED_MIN_LENGTH
from writers import report

EXPORT_JSON = os.environ.get('KM2_ROUNDABOUT_JSON')


@unittest.skipUnless(EXPORT_JSON, 'KM2_ROUNDABOUT_JSON is not set')
class RoundaboutTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.data = DecodeExportedJson().decode_json(EXPORT_JSON)
        cls.warnings = []
        old = report.warning, report.collecting
        report.warning = lambda message, **kwargs: cls.warnings.append((message, kwargs))
        report.collecting = lambda: False
        try:
            cls.jp = JsonProcessor(cls.data, False)
            cls.jp.get_objects(traffic_only=True)
        finally:
            report.warning, report.collecting = old
        cls.roundabouts = [i for i in cls.data['intersections'] if len(sectors(i)) > 0]

    def nodes(self, intersection):
        prefix = intersection['data']['name'] + ' [BAI '
        return [n for n in self.jp.network.intersections if n.name.startswith(prefix)]

    def ring(self, intersection):
        prefix = intersection['data']['name'] + ' [BAI ring '
        return [r for r in self.jp.network.roads if str(r.name).startswith(prefix)]

    def test_roundabouts_exported(self):
        self.assertGreaterEqual(len(self.roundabouts), 3)
        for message, kwargs in self.warnings:
            print('warning:', message, kwargs.get('element'))

    def test_a_room_and_an_intersection_per_sector(self):
        for intersection in self.roundabouts:
            n = len(sectors(intersection))
            rooms = self.jp.traffic.roundabouts[intersection['id']]
            self.assertEqual(len(rooms), n)
            self.assertEqual(len(set(rooms)), n)
            nodes = self.nodes(intersection)
            self.assertEqual(len(nodes), n)
            self.assertEqual(sorted(node.room for node in nodes), sorted(rooms))
            for node in nodes:
                # the game finds it from its position: it is in its own room, and the only intersection there
                self.assertEqual(self.jp.find_block(node.centre) + 1, node.room, node.name)
                self.assertEqual(sum(1 for other in self.jp.network.intersections if other.room == node.room), 1)

    def test_one_way_ring_in_the_direction_of_the_traffic(self):
        for intersection in self.roundabouts:
            data = intersection['data']['fields']['algorithmData']
            centre = np.array(data['center'], dtype=float)
            direction = data['direction']
            ring = self.ring(intersection)
            nodes = self.nodes(intersection)
            self.assertEqual(len(ring), len(nodes))
            for road in ring:
                self.assertEqual(len(road.paths.right.lanes), 0)
                self.assertEqual(len(road.paths.left.lanes), int(data['lanes']))
                self.assertIn(road.start.intersection, nodes)
                self.assertIn(road.end.intersection, nodes)
                lane = road.paths.left.lanes[0]
                a0 = math.atan2(lane[0][2] - centre[2], lane[0][0] - centre[0])
                a1 = math.atan2(lane[1][2] - centre[2], lane[1][0] - centre[0])
                self.assertGreater(((a1 - a0 + math.pi) % (2 * math.pi) - math.pi) * direction, 0, road.name)
                for p in lane:
                    self.assertAlmostEqual(math.hypot(p[0] - centre[0], p[2] - centre[2]), data['laneRadii'][0], places=2)
                # no "corners" for the BAI writer (a turn of 10 degrees between sections, see
                # bai_writer.spread_corner_points): their sidewalk points would be moved, and the pedestrians circle
                for p, q, r in zip(lane, lane[1:], lane[2:]):
                    a = math.atan2(q[2] - p[2], q[0] - p[0])
                    b = math.atan2(r[2] - q[2], r[0] - q[0])
                    self.assertLess(abs((b - a + math.pi) % (2 * math.pi) - math.pi), math.radians(10), road.name)
                self.assertEqual(road.end.rule, 3)
            # the pedestrians on the outer side, along the corner sidewalk, none on the island side; none on the ring roads
            # of the sharp corners (a short arc along the ring), where they would circle
            ro = float(data['outerRadius'])
            for road in ring:
                outer_left = math.hypot(road.paths.left.curb[0][0] - centre[0], road.paths.left.curb[0][2] - centre[2]) > \
                    math.hypot(road.paths.right.curb[0][0] - centre[0], road.paths.right.curb[0][2] - centre[2])
                lane = road.paths.left.lanes[0]
                middle = lane[len(lane) // 2]
                a = math.atan2(middle[2] - centre[2], middle[0] - centre[0])
                corner = min(data['corners'], key=lambda c: abs((c['cutAngle'] - a + math.pi) % (2 * math.pi) - math.pi))
                arc = corner.get('arcAngles')
                arc_length = ro * abs((arc[1] - arc[0] + math.pi) % (2 * math.pi) - math.pi) if arc else 0.0
                if arc_length < ROUNDABOUT_RING_PED_MIN_LENGTH:
                    self.assertEqual(road.pedestrians, (False, False), road.name)
                    continue
                self.assertEqual(road.pedestrians, (not outer_left, outer_left), road.name)
                outer = road.paths.left if outer_left else road.paths.right
                for curb, edge in zip(outer.curb, outer.outer):
                    r_curb = math.hypot(curb[0] - centre[0], curb[2] - centre[2])
                    self.assertGreaterEqual(r_curb, data['outerRadius'] - 0.05, road.name)
                    self.assertGreater(math.hypot(edge[0] - centre[0], edge[2] - centre[2]), r_curb, road.name)
            # each intersection: the ring road leaving it and the one arriving, and its road
            for node in nodes:
                self.assertEqual(sum(1 for r, at_start in node.roads if r in ring and at_start), 1)
                self.assertEqual(sum(1 for r, at_start in node.roads if r in ring and not at_start), 1)
                self.assertGreaterEqual(len(node.roads), 3, node.name)

    def test_entering_roads_have_the_entry_rule(self):
        for intersection in self.roundabouts:
            nodes = self.nodes(intersection)
            ring = self.ring(intersection)
            for node in nodes:
                for road, at_start in node.roads:
                    if road in ring:
                        continue
                    end = road.start if at_start else road.end
                    lanes = road.paths.right.lanes if at_start else road.paths.left.lanes
                    if len(lanes) > 0:
                        # first in, first out by default: never 2 (always stop), where the cars wait forever
                        self.assertEqual(end.rule, 0, road.name)

    def test_waypoints_through_the_sectors(self):
        intersection = max(self.roundabouts, key=lambda i: len(sectors(i)))
        data = intersection['data']['fields']['algorithmData']
        centre = data['center']
        secs = data['sectors']
        # from the road of one sector to the road of the opposite one
        a = secs[0]['angle']
        start = [centre[0] + 80 * math.cos(a), centre[1], centre[2] + 80 * math.sin(a)]
        far = max(secs, key=lambda s: abs((s['angle'] - a + math.pi) % (2 * math.pi) - math.pi))
        finish = [centre[0] + 80 * math.cos(far['angle']), centre[1], centre[2] + 80 * math.sin(far['angle'])]
        res = expand_waypoints(self.data, start, [list(centre), finish])
        self.assertEqual(res[-1], finish)
        nodes = res[:-1]
        self.assertGreaterEqual(len(nodes), 3)  # the first sector, at least one on the way, the opposite one
        self.assertEqual(list(nodes[0]), list(secs[0]['node']))
        self.assertEqual(list(nodes[-1]), list(far['node']))
        # around in the direction of the traffic
        angles = [math.atan2(p[2] - centre[2], p[0] - centre[0]) for p in nodes]
        for x, y in zip(angles, angles[1:]):
            self.assertGreater(((y - x + math.pi) % (2 * math.pi) - math.pi) * data['direction'], 0)


if __name__ == '__main__':
    unittest.main()
