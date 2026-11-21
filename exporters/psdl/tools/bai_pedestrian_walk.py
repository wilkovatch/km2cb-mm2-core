"""Usage: python bai_pedestrian_walk.py <file.bai>

A pedestrian walk on the sidewalks of a BAI file, after the reverse-engineered rules of midtown2.exe (see
docs/agents/psdl-and-bai.md and the notes of bai_writer.py): the pedestrian aims at the point 6 m ahead on the Hermite curve of its sidewalk
segment (from sw[i] to sw[j], tangents T[i] * L and T[j] * L, L the segment length), evaluated unclamped past the
segment, and a sidewalk point counts as passed when (pos - sw[k]) . Z[k] <= 0 (Z points to the start of the road).
Approximate: the distance along the segment is the projection on its chord. Reports the walks that don't reach the
end of the road in a reasonable time (circling)."""
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
from bai_check import read_bai

AHEAD = 6.0
SPEED = 1.4
DT = 0.05


def xz(v):
    return np.array([v[0], v[2]], dtype=float)


def hermite(p0, p1, t0, t1, u):
    h00, h10, h01, h11 = 2 * u ** 3 - 3 * u ** 2 + 1, u ** 3 - 2 * u ** 2 + u, -2 * u ** 3 + 3 * u ** 2, u ** 3 - u ** 2
    return p0 * h00 + t0 * h10 + p1 * h01 + t1 * h11


def walk(sw, z, tangents, forward):
    # sw, z, tangents: 2D, per section; returns (reached the end, time, max distance from the path)
    idx = list(range(len(sw))) if forward else list(range(len(sw) - 1, -1, -1))
    pts = [sw[k] for k in idx]
    zs = [z[k] * (1 if forward else -1) for k in idx]
    ts = [tangents[k] * (1 if forward else -1) for k in idx]  # the tangents point to the end, -Z
    lengths = [float(np.linalg.norm(pts[k + 1] - pts[k])) for k in range(len(pts) - 1)]
    total = sum(lengths)
    pos = pts[0].copy()
    i = 0
    t = 0.0
    worst = 0.0
    limit = 3 * total / SPEED + 20
    while t < limit:
        # passed points
        while i < len(pts) - 1 and np.dot(pos - pts[i + 1], zs[i + 1]) <= 0:
            i += 1
        if i >= len(pts) - 1:
            return True, t, worst
        a, b = pts[i], pts[i + 1]
        L = lengths[i]
        if L < 1e-6:
            i += 1
            continue
        chord = (b - a) / L
        d = float(np.dot(pos - a, chord))
        u = (d + AHEAD) / L
        tgt = hermite(a, b, ts[i] * L, ts[i + 1] * L, u)
        step = tgt - pos
        n = np.linalg.norm(step)
        if n > 1e-6:
            pos = pos + step / n * min(SPEED * DT, n)
        # distance from the sidewalk polyline
        dist = min(float(np.linalg.norm(pos - (pts[k] + (pts[k + 1] - pts[k]) * max(0.0, min(1.0, np.dot(pos - pts[k], pts[k + 1] - pts[k]) / max(lengths[k] ** 2, 1e-9))))))
                   for k in range(len(pts) - 1))
        worst = max(worst, dist)
        t += DT
    return False, t, worst


def main(path):
    roads, _ = read_bai(path)
    bad = 0
    for rd in roads:
        z = [xz(v) for v in rd['z']]
        tangents = []
        for v in rd['tangents']:
            v = xz(v)
            n = np.linalg.norm(v)
            tangents.append(v / n if n > 1e-9 else v)
        for side in ('right', 'left'):
            sd = rd[side]
            if sd['ambient'] & 2 or sd['sidewalks'] == 0:
                continue
            sw = [xz(v) for v in sd['sw_c']]
            for forward in (True, False):
                ok, t, worst = walk(sw, z, tangents, forward)
                if not ok or worst > 3.0:
                    bad += 1
                print('road %d %s %s: %s in %.1f s, %.1f m off the path at most' % (rd['id'], side, 'forward' if forward else 'backward',
                      'reached the end' if ok else 'STUCK', t, worst))
    print('problems:', bad)


if __name__ == '__main__':
    main(sys.argv[1])
