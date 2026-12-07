# An estimate of how many collision polygons MM2 gathers from a PSDL room around a car (CollidePolyToLevel, 0x45b060,
# see the engine limits of docs/agents/exporting.md in the core). The game gathers the polygons of the rooms around a
# mover into one buffer of 256 and its overflow makes it read the next rooms from a wrong offset: mm2.log "CollidePoly
# ToLevel - buffer overflow, polys lost (room N)", then "Fatal Error: Invalid cmd". Used by the PSDL writer (warning)
# and tools/psdl_check.py (lint).
#
# What the room gatherer (0x455830) takes, in 2D (x, z), for a query circle of radius r around the centre c:
# - a triangle of a fan (attributes 5, 6) or of a roof (12): when c is within sqrt(2 (L^2 + r^2)) of the first vertex
#   of its longest edge L, so long thin triangles are taken from far away;
# - a section of a sidewalk (1): 2 polygons (curb face and top), the same test with its diagonal;
# - the sections of a road strip (0, 2, 8): only those whose cross-section lines are within r of c along the strip
#   (binary search, 0x45ab40), then the same test as the sidewalks. The polygons per section (1, 5, 7) are an estimate.
# The others (crosswalks, slivers, facade bounds, tunnels) add a few polygons and are left out.

import numpy as np

MAX_GATHERED_POLYGONS = 256  # the buffer of the game
WARNING_POLYGONS = 200  # the estimate of one room above which the writer warns (the buffer is shared by the rooms
                        # around the car; stock SF/London rooms stay below 125)
QUERY_RADIUS = 3.0  # m, about the bound of a car
GRID_STEPS = 40  # query centres per side of the room's bounds (at least 1 m apart)

STRIP_POLYGONS = {0: 5, 2: 1, 8: 7}  # per section of the road strips


def attributes(words):
    # (type, subtype, count, the words of its data) of each attribute (word: bit 7 = last attribute, bits 3-6 = type,
    # bits 0-2 = subtype; count = subtype, or the next word if 0)
    res = []
    i = 0
    while i < len(words):
        word = words[i]
        i += 1
        typ = (word >> 3) & 15
        sub = word & 7
        if typ == 10:  # texture reference
            size, n = 1, 0
        elif typ in (3, 7):  # sliver, facade bound
            size, n = 4, 0
        elif typ == 11:  # facade
            size, n = 6, 0
        elif typ in (0, 1, 2, 4, 5, 6, 8, 9, 12):
            n = sub
            if sub == 0:
                n = words[i]
                i += 1
            size = {0: 4 * n, 1: 2 * n, 2: 2 * n, 5: n + 2, 6: n + 2, 8: 2 + 6 * n, 12: n + 2}.get(typ, n)
        else:
            break
        res.append((typ, sub, n, words[i:i + size]))
        i += size
        if word & 0x80:
            break
    return res


def primitives(words, xz):
    # the tests of the polygons of a room: (point, squared length, polygons, strip) arrays; xz: the 2D position of
    # each vertex index; strip: (point, unit direction of the strip) of the cross-section lines before and after a
    # section of a road strip (NaN for the others)
    points, lengths, polys, strips = [], [], [], []

    def add(p, l2, n, strip=None):
        points.append(p)
        lengths.append(l2)
        polys.append(n)
        strips.append(strip if strip is not None else np.full(6, np.nan))

    for typ, _, n, data in attributes(words):
        data = list(data)
        if typ in (5, 6, 12):
            ids = data[1:] if typ == 12 else data  # a roof starts with its height
            for k in range(len(ids) - 2):
                tri = xz[[ids[0], ids[k + 1], ids[k + 2]]]
                edges = [(float(np.sum((tri[a] - tri[b]) ** 2)), a) for a, b in ((0, 1), (1, 2), (2, 0))]
                l2, a = max(edges)
                add(tri[a], l2, 1)
        elif typ == 1:
            if n == 2 and data[0] == data[1]:  # a cap (references 0 and 1)
                continue
            for k in range(n - 1):
                a, d = xz[data[2 * k]], xz[data[2 * k + 3]]
                add(a, float(np.sum((a - d) ** 2)), 2)
        elif typ in STRIP_POLYGONS:
            per = {0: 4, 2: 2, 8: 6}[typ]
            ids = data[2:] if typ == 8 else data
            sections = [(xz[ids[per * k]], xz[ids[per * k + per - 1]]) for k in range(n)]
            centres = [(s[0] + s[1]) / 2 for s in sections]
            for k in range(n - 1):
                a, d = sections[k][0], sections[k + 1][1]
                along = centres[k + 1] - centres[k]
                length = float(np.linalg.norm(along))
                u = along / length if length > 1e-6 else np.zeros(2)
                add(a, float(np.sum((a - d) ** 2)), STRIP_POLYGONS[typ],
                    np.concatenate((centres[k], centres[k + 1], u)))
    if not points:
        return None
    return np.array(points), np.array(lengths), np.array(polys), np.array(strips)


def gathered(prims, centres, radius=QUERY_RADIUS):
    # the polygons gathered for each query centre (array of 2D points)
    points, lengths, polys, strips = prims
    d2 = np.sum((centres[:, None, :] - points[None, :, :]) ** 2, axis=2)
    taken = d2 <= 2 * (lengths[None, :] + radius * radius)
    is_strip = ~np.isnan(strips[:, 0])
    if is_strip.any():
        s = strips[is_strip]
        u = s[:, 4:6]
        before = np.sum((centres[:, None, :] - s[None, :, 0:2]) * u[None], axis=2)  # along the strip from the lines
        after = np.sum((centres[:, None, :] - s[None, :, 2:4]) * u[None], axis=2)
        near = (before >= -radius) & (after <= radius)
        taken[:, is_strip] &= near
    return taken.astype(int) @ polys


def max_gathered(words, xz, bounds, radius=QUERY_RADIUS):
    # the most polygons a query of the radius gathers from the room and where (2D), on a grid over its bounds
    # ((min x, min z), (max x, max z)); (0, None) without polygons
    prims = primitives(words, xz)
    if prims is None:
        return 0, None
    lo, hi = np.asarray(bounds[0], float), np.asarray(bounds[1], float)
    steps = [max(2, min(GRID_STEPS, int(np.ceil(hi[k] - lo[k])) + 1)) for k in range(2)]
    gx, gz = np.meshgrid(np.linspace(lo[0], hi[0], steps[0]), np.linspace(lo[1], hi[1], steps[1]))
    centres = np.column_stack((gx.ravel(), gz.ravel()))
    counts = gathered(prims, centres, radius)
    best = int(np.argmax(counts))
    return int(counts[best]), centres[best]
