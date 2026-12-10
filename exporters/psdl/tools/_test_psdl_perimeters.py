"""Bounded synthetic checks of the neighbours of the PSDL perimeter points (PSDLWriter.split_shared_edges and
assign_neighbours) and of the sidewalk sections split for their collision normal (split_steep_sw_sections), no stock data.

As in the stock cities, a point is written once for each other room that only touches it, then once with the room across
the edge to the next point (0 for none): the game takes the last one as the neighbour of that edge. An edge with vertices
of other rooms along it is split there first, so that each piece has its own room across."""
from pathlib import Path
import sys
import unittest

CORE = Path(__file__).resolve().parents[3]
sys.path[:0] = [str(CORE / 'exporters/psdl'), str(CORE.parents[1] / 'python')]
from writers.psdl_writer import PSDLWriter, PerimeterVert


def split_perimeters(vertices, rooms):
    # vertices: (x, y) or (x, y, z) positions (z up, 0 if left out); rooms: their perimeters as vertex indices (from 1,
    # counterclockwise); the writer and the perimeters with their neighbours
    writer = PSDLWriter(None, 'x.psdl', False, False)
    writer.initialize_variables()
    writer.vertices = [tuple(v) + (0.0,) * (3 - len(v)) for v in vertices]
    perimeters = [[PerimeterVert(v, []) for v in room] for room in rooms]
    writer.split_shared_edges(perimeters)
    writer.assign_neighbours(perimeters)
    return writer, perimeters


def neighbours(vertices, rooms):
    # the room numbers written with each point of each room
    _, perimeters = split_perimeters(vertices, rooms)
    return [[pv.neighbours for pv in perimeter] for perimeter in perimeters]


def points(vertices, rooms):
    # the vertex of each point of each room, after the splits
    _, perimeters = split_perimeters(vertices, rooms)
    return [[pv.ID for pv in perimeter] for perimeter in perimeters]


class Neighbours(unittest.TestCase):
    def test_four_rooms_at_a_corner(self):
        # 2 x 2 rooms: 1 bottom left, 2 bottom right, 3 top left, 4 top right, all meeting at vertex 5 (1, 1)
        grid = [(x, y) for y in range(3) for x in range(3)]
        rooms = [[1, 2, 5, 4], [2, 3, 6, 5], [4, 5, 8, 7], [5, 6, 9, 8]]
        res = neighbours(grid, rooms)
        # room 1: out of the city to 2, room 2 to 5, then room 4 only touches 5 (its corner) and room 3 is across 5-4
        self.assertEqual(res[0], [[0], [2], [4, 3], [0]])
        # room 4: 5 is a corner of room 1 (room 2 is across the edge to 5, room 3 across the edge from 5)
        self.assertEqual(res[3], [[1, 2], [0], [0], [3]])

    def test_the_edge_from_the_previous_point_is_not_repeated(self):
        # room 1 shares its whole right side (2-3) with room 2, then goes out of the city from 3
        rooms = [[1, 2, 3, 4], [2, 5, 6, 3]]
        res = neighbours([(0, 0), (1, 0), (1, 1), (0, 1), (2, 0), (2, 1)], rooms)
        self.assertEqual(res[0], [[0], [2], [0], [0]])

    def test_vertex_in_the_middle_of_an_edge(self):
        # room 1 is two metres long, rooms 2 and 3 above it meet at (1, 1), which is not a vertex of room 1: its top
        # edge is split there, room 3 across the piece from 3 and room 2 across the one to 4 (as Lublin's intersection
        # 11, PSDL room 158, along a patch and the patch around it: the whole edge led to the larger one)
        vertices = [(0, 0), (2, 0), (2, 1), (0, 1), (1, 1), (0, 2), (1, 2), (2, 2)]
        rooms = [[1, 2, 3, 4], [4, 5, 7, 6], [5, 3, 8, 7]]
        self.assertEqual(points(vertices, rooms)[0], [1, 2, 3, 5, 4])
        res = neighbours(vertices, rooms)
        self.assertEqual(res[0][2], [3])
        self.assertEqual(res[0][3], [2])
        self.assertEqual(res[1][0], [1])
        self.assertEqual(res[2][0], [1])

    def test_road_end_lower_than_the_patch(self):
        # a road (room 1) ends on a patch (room 2) with its lanes 15 cm below its sidewalks (vertices 5 and 6): the
        # patch's edge is split at them and leads to the road, and so do the road's edges (with a single patch edge,
        # 15 cm above the lanes, both sides led out of the city)
        vertices = [(0, 0, 0), (3, 0, 0), (3, 2, 0), (0, 2, 0), (1, 2, -0.15), (2, 2, -0.15), (0, 4, 0), (3, 4, 0)]
        rooms = [[1, 2, 3, 6, 5, 4], [4, 3, 8, 7]]
        self.assertEqual(points(vertices, rooms)[1], [4, 5, 6, 3, 8, 7])
        res = neighbours(vertices, rooms)
        self.assertEqual([res[0][k][-1] for k in (2, 3, 4)], [2, 2, 2])
        self.assertEqual([res[1][k][-1] for k in (0, 1, 2)], [1, 1, 1])

    def test_terrain_edge_not_straight_in_height(self):
        # room 2 goes along the top edge of room 1 with a vertex 0.6 m below its straight line (a hump of the terrain
        # between the corners): room 1's edge is split there and both pieces lead to room 2 (seen from above, as the
        # game; within 10 cm in 3D they led out of the city)
        vertices = [(0, 0, 0), (4, 0, 0), (4, 1, 0), (0, 1, 0), (2, 1, -0.6), (4, 3, 0), (0, 3, 0)]
        rooms = [[1, 2, 3, 4], [4, 5, 3, 6, 7]]
        self.assertEqual(points(vertices, rooms)[0], [1, 2, 3, 5, 4])
        res = neighbours(vertices, rooms)
        self.assertEqual([res[0][k][-1] for k in (2, 3)], [2, 2])
        self.assertEqual([res[1][k][-1] for k in (0, 1)], [1, 1])

    def test_room_far_above_an_edge(self):
        # room 2 (on a bridge) goes along the top edge of room 1 3 m above it, more than MAX_SHARED_EDGE_HEIGHT: it
        # doesn't split the edge and isn't across it
        vertices = [(0, 0, 0), (2, 0, 0), (2, 1, 0), (0, 1, 0), (0.5, 1, 3), (1.5, 1, 3), (1.5, 2, 3), (0.5, 2, 3)]
        rooms = [[1, 2, 3, 4], [5, 6, 7, 8]]
        self.assertEqual(points(vertices, rooms)[0], [1, 2, 3, 4])
        res = neighbours(vertices, rooms)
        self.assertEqual(res[0][2], [0])
        self.assertEqual(res[1][0], [0])

    def test_room_going_away_in_height(self):
        # room 2 goes along the top edge of room 1 from its level at one end to 2.5 m below at the other (a slope next
        # to a flat block): it is across the edge
        vertices = [(0, 0, 0), (4, 0, 0), (4, 1, 0), (0, 1, 0), (4, 1, -2.5), (4, 3, -2.5), (0, 3, 0)]
        res = neighbours(vertices, [[1, 2, 3, 4], [4, 5, 6, 7]])
        self.assertEqual(res[0][2][-1], 2)

    def test_vertices_near_the_ends_are_left_out(self):
        # a vertex closer than the spikes to an end of the edge doesn't split it (a corner a few cm away)
        vertices = [(0, 0), (2, 0), (2, 1), (0, 1), (1.95, 1), (2, 2), (1.95, 2)]
        self.assertEqual(points(vertices, [[1, 2, 3, 4], [5, 3, 6, 7]])[0], [1, 2, 3, 4])

    def test_railing_follows_the_split_edge(self):
        # the edge of a railing is found on the traced edge, so both pieces of a split edge keep it
        vertices = [(0, 0), (2, 0), (2, 1), (0, 1), (1, 1), (0, 2), (1, 2), (2, 2)]
        writer, perimeters = split_perimeters(vertices, [[1, 2, 3, 4], [4, 5, 7, 6], [5, 3, 8, 7]])
        writer.perim_points = perimeters[0]
        self.assertEqual([writer.traced_edge(ip) for ip in range(5)], [(4, 1), (1, 2), (2, 3), (3, 4), (3, 4)])

    def test_corners_a_few_cm_apart(self):
        # the corners of the two rooms are 6 cm apart, farther than the vertices merged when deduplicating
        vertices = [(0, 0), (1, 0), (1, 1), (0, 1), (1.06, 0), (2, 0), (2, 1), (1.06, 1)]
        res = neighbours(vertices, [[1, 2, 3, 4], [5, 6, 7, 8]])
        self.assertEqual(res[0][1], [2])
        self.assertEqual(res[1][3], [1])

    def test_crack_thinner_than_the_spikes(self):
        # room 3 goes along the ends of rooms 1 and 2, with a 9 cm crack between them that leads to no room: it is
        # given to the room of its start, so that a car crossing it isn't lost
        vertices = [(0, 0), (1, 0), (1, 1), (0, 1), (1.09, 0), (2, 0), (2, 1), (1.09, 1), (0, -1), (2, -1)]
        res = neighbours(vertices, [[1, 2, 3, 4], [5, 6, 7, 8], [9, 10, 6, 5, 2, 1]])
        self.assertEqual(res[2][3], [2])  # 5 to 2, the crack
        self.assertEqual(res[2][2], [2])  # 6 to 5, along room 2
        self.assertEqual(res[2][4], [1])  # 2 to 1, along room 1
        self.assertEqual(res[2][0], [0])  # 9 to 10, out of the city

    def test_long_edge_out_of_the_city(self):
        # an edge longer than the cracks whose start touches another room still leads out of the city
        rooms = [[1, 2, 5, 4], [2, 3, 6, 5]]
        res = neighbours([(x, y) for y in range(2) for x in range(3)], rooms)
        self.assertEqual(res[0][2], [0])  # 5 to 4 (5 is a vertex of room 2)
        self.assertEqual(res[1][3], [1])  # 5 to 2 is room 1's edge 2-5


class SidewalkNormals(unittest.TestCase):
    def split(self, vertices, pairs):
        writer = PSDLWriter(None, 'x.psdl', False, False)
        writer.initialize_variables()
        writer.vertices = vertices
        return writer.split_steep_sw_sections(pairs)

    def test_inner_corner_on_the_outer_edge(self):
        # Lublin room 158: inner 1 on the line of outer 2 and 3, heights a few micrometres apart; the game's normal
        # would be horizontal (an invisible wall), so the section becomes two triangles
        vertices = [(396, -30, 4.8490844), (390, -30, 4.9990845), (384, -30, 4.9990892), (396, -24, 4.85)]
        self.assertEqual(self.split(vertices, [(1, 2), (4, 3)]), [(1, 2), (4, 2), (4, 3)])

    def test_same_heights_are_left_as_they_are(self):
        # the game gives the section an up normal when the first three heights are exactly the same
        vertices = [(396, -30, 4.85), (390, -30, 5.0), (384, -30, 5.0), (396, -24, 4.85)]
        self.assertEqual(self.split(vertices, [(1, 2), (4, 3)]), [(1, 2), (4, 3)])

    def test_ordinary_sections_are_left_as_they_are(self):
        vertices = [(0, 0, 4.85), (0, -3, 5.0), (4, -3, 5.1), (4, 0, 4.95), (8, -3, 5.2), (8, 0, 5.05)]
        self.assertEqual(self.split(vertices, [(1, 2), (4, 3), (6, 5)]), [(1, 2), (4, 3), (6, 5)])


if __name__ == '__main__':
    unittest.main()
