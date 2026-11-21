-- The roundabout intersections (the "roundabout" algorithm of intersectionAlgorithms.json, used by the roundabout
-- intersection type): a ring road around a raised central island, the roads joining it through curved entries.
--
-- Around the centre C: the island (radius ri = ro - ringWidth, raised by the 15 cm of the sidewalks of the game), the
-- ring road from ri to ro, and the corners between consecutive roads (the sidewalks). The outer radius ro is sized as
-- the default intersections: the distance from the centre of the corners where the edges of consecutive roads meet
-- (their sizes of the default algorithm), at least ringWidth plus MIN_ISLAND, plus the size increase of the
-- intersection (not added to the road ends, addSizeIncrease of intersectionAlgorithms.json). The curb of each corner
-- leaves the edge of the first road,
-- turns onto the outer circle (radius ro) along a fillet of radius entryRadius, follows the circle and leaves it along
-- a fillet onto the edge of the next road. The roads are pushed out (size) so that the fillets fit. The sidewalks of the
-- corners have the segments of the intersection (sidewalkSegments, sidewalkOuterSegments, sidewalkOuterSkipsCrosswalks)
-- or their own (the sidewalk overrides, by the index of their first road), along the curve between the crosswalks.
--
-- The geometry is cut into sectors, one per road with geometry, at the middle of the ring arc of each corner (radial
-- cuts, with the same vertices on both sides): the exporter writes each sector as a PSDL room with its own BAI
-- intersection (exporters/psdl/roundabout.py), so that the game finds a single BAI intersection in each room.
--
-- All the angles are atan2(z, x) around the centre; the corners go from a road to the next one in the direction its
-- left vector points to (dirSign), the island the other way.

local M = {}

local DEFAULTS = {
    ringWidth = 8, entryRadius = 8, islandSegments = 32, islandRimWidth = 1,
    ringLanes = 1, entryRule = 0, sizeIncrease = 0
}
-- the smallest island radius of the automatic size (before the size increase)
local MIN_ISLAND = 2
-- the height of the island above the ring: the sidewalks of the game are always 15 cm high (the SW strips of the PSDL)
local CURB_HEIGHT = 0.15
-- the sampling of the curves of the corners, before their stations are taken (by their segments)
local DENSE_STEP = 0.1
local UV = -0.25 -- the UVs of the surfaces are the world X and Z times this (as uMult and vMult of the psdl type)
local TWO_PI = 2 * math.pi
local atan2 = math.atan2 or math.atan

local function param(ctx, name)
    local value = ctx.parameters[name]
    if type(value) == 'number' then return value end
    return DEFAULTS[name]
end

-- the settings, with the radii from the roads ({hg: half their width on the ground, base: their size of the default
-- algorithm})
local function settings(ctx, roads)
    local s = {}
    local ringWidth = math.max(1, param(ctx, 'ringWidth'))
    local auto = ringWidth + MIN_ISLAND
    for _, r in ipairs(roads) do
        auto = math.max(auto, math.sqrt(r.base ^ 2 + r.hg ^ 2))
    end
    s.ri = math.max(0.5, auto + param(ctx, 'sizeIncrease') - ringWidth)
    s.ro = s.ri + ringWidth
    s.rf = math.max(0, param(ctx, 'entryRadius'))
    s.islandSegments = math.max(1, math.floor(param(ctx, 'islandSegments') + 0.5))
    s.rim = math.max(0, param(ctx, 'islandRimWidth'))
    s.lanes = math.max(1, math.floor(param(ctx, 'ringLanes') + 0.5))
    return s
end

-- Plane geometry (vec3 with y = 0)

local function flat(p) return vec3(p.x, 0, p.z) end
local function flatNorm(p)
    local f = flat(p)
    local m = f:magnitude()
    return m > 1e-9 and f / m or vec3(1, 0, 0)
end
local function cross2(a, b) return a.x * b.z - a.z * b.x end
local function angleOf(p) return atan2(p.z, p.x) end
local function polar(c, a, r) return vec3(c.x + math.cos(a) * r, 0, c.z + math.sin(a) * r) end
local function positiveAngle(a) return a % TWO_PI end

-- the distance along the road (from the centre) where a fillet of radius rf leaves the curb line, at hw from the axis
-- of the road, to join the circle of radius ro from outside
local function filletStart(hw, rf, ro)
    return math.sqrt(math.max((ro + rf) ^ 2 - (hw + rf) ^ 2, 0))
end

-- the angle of the point where a fillet of radius rf joins the circle, from the axis of the road
local function filletAngle(hw, rf, ro)
    return atan2(hw + rf, filletStart(hw, rf, ro))
end

-- The roads with geometry sorted in the order of the corners, and the fillet radius of each corner (smaller where two
-- roads are too close for the full one; 0 and degenerate where even the curbs meet before the circle). road: {index,
-- u (outward), l (left vector, horizontal), hw (half the width of the road surface)}. Sets angle, rfPlus (corner on
-- its left), rfMinus (on its right) and xc (the distance from the centre where its curbs leave its edges).
local function layout(roads, s)
    local dirSign = cross2(roads[1].u, roads[1].l) > 0 and 1 or -1
    for _, r in ipairs(roads) do r.angle = angleOf(r.u) end
    table.sort(roads, function(a, b) return positiveAngle(a.angle * dirSign) < positiveAngle(b.angle * dirSign) end)
    local n = #roads
    local corners = {}
    for k = 1, n do
        local I, J = roads[k], roads[k % n + 1]
        local gap = positiveAngle((J.angle - I.angle) * dirSign)
        local function fits(rf) return filletAngle(I.hw, rf, s.ro) + filletAngle(J.hw, rf, s.ro) <= gap - 1e-3 end
        local rf, degenerate = s.rf, false
        if not fits(rf) then
            if not fits(0) then
                rf, degenerate = 0, true
            else
                local lo, hi = 0, rf
                for _ = 1, 24 do
                    local mid = (lo + hi) / 2
                    if fits(mid) then lo = mid else hi = mid end
                end
                rf = lo
            end
        end
        I.rfPlus, J.rfMinus = rf, rf
        corners[k] = { I = I, J = J, rf = rf, degenerate = degenerate, gap = gap }
    end
    for _, r in ipairs(roads) do
        r.xc = math.max(filletStart(r.hw, r.rfPlus, s.ro), filletStart(r.hw, r.rfMinus, s.ro))
    end
    return corners, dirSign
end

-- Sizing: the roads are pushed out to where their curbs leave them

function M.size(v, ctx)
    local sizes, roads = {}, {}
    for i, r in ipairs(ctx.roads) do
        sizes[i] = r.size
        if not r.geometryless then
            roads[#roads + 1] = {
                index = i, u = flatNorm(-r.dir), l = flatNorm(r.leftDir), hw = r.roadWidth * r.groundScale / 2,
                hg = r.groundWidth / 2, base = r.size
            }
        end
    end
    if #roads < 2 then return sizes end
    local s = settings(ctx, roads)
    layout(roads, s)
    for _, r in ipairs(roads) do sizes[r.index] = math.max(sizes[r.index], r.xc) end
    return sizes
end

-- Meshes

local upSign -- the sign of the y of the cross product of the triangles facing up (see the triangles of triangulate)
local function facingUpSign()
    if upSign == nil then
        local pts = { vec3(0, 0, 0), vec3(1, 0, 0), vec3(0, 0, 1) }
        local t = geometry.triangulate(pts)
        local a, b, c = pts[t[1] + 1], pts[t[2] + 1], pts[t[3] + 1]
        upSign = (b - a):cross(c - a).y > 0 and 1 or -1
    end
    return upSign
end

local function newMesh(texture, part)
    return { texture = texture, part = part, vertices = {}, uvs = {}, triangles = {} }
end

local function addVertex(mesh, p, uv)
    mesh.vertices[#mesh.vertices + 1] = p
    mesh.uvs[#mesh.uvs + 1] = uv or vec2(p.x * UV, p.z * UV)
    return #mesh.vertices - 1
end

-- a triangle (0-based indices) facing the given direction
local function addTriangle(mesh, i, j, k, facing)
    local a, b, c = mesh.vertices[i + 1], mesh.vertices[j + 1], mesh.vertices[k + 1]
    if (b - a):cross(c - a):dot(facing) * facingUpSign() < 0 then j, k = k, j end
    local t = mesh.triangles
    t[#t + 1], t[#t + 2], t[#t + 3] = i, j, k
end

local function addQuad(mesh, a, b, c, d, facing)
    addTriangle(mesh, a, b, c, facing)
    addTriangle(mesh, a, c, d, facing)
end

-- a polygon (vec3 points) triangulated, facing up
local function polygonMesh(texture, part, points)
    local mesh = newMesh(texture, part)
    for _, p in ipairs(points) do addVertex(mesh, p) end
    for _, i in ipairs(geometry.triangulate(points)) do mesh.triangles[#mesh.triangles + 1] = i end
    return mesh
end

-- a sidewalk strip from its sections (4 vertices each, as the intersectionSidewalk component of the psdl type: the curb
-- at road level, the curb at the top twice, the outer edge at the top), normals: the direction of the sidewalk from the
-- curb at each section, us: the U of the road-style UVs at each section (nil: the UVs of the surfaces)
local function sidewalkMesh(texture, part, sections, normals, us)
    local mesh = newMesh(texture, part)
    for k, section in ipairs(sections) do
        for i, p in ipairs(section) do
            addVertex(mesh, p, us and vec2(us[k], i < 4 and 1 or 0) or nil)
        end
    end
    for k = 1, #sections - 1 do
        local a, b = (k - 1) * 4, k * 4
        local towardRoad = -(normals[k] + normals[k + 1])
        if (sections[k][2] - sections[k][1]):magnitude() > 1e-4 or (sections[k + 1][2] - sections[k + 1][1]):magnitude() > 1e-4 then
            addQuad(mesh, a, b, b + 1, a + 1, towardRoad)
        end
        addQuad(mesh, a + 2, b + 2, b + 3, a + 3, vec3(0, 1, 0))
    end
    return mesh
end

-- the U of the road-style UVs (fixSidewalksUV) of the sections of a sidewalk, as the intersectionSidewalk component of
-- the psdl type: along the middle of the sections, 2 per tile of the width of the first section (or the last one)
local function roadStyleUs(sections)
    local us, z = { 0 }, { 0 }
    local function middle(section) return flat(section[2] + section[4]) / 2 end
    for k = 2, #sections do
        z[k] = z[k - 1] + (middle(sections[k]) - middle(sections[k - 1])):magnitude()
    end
    local total = z[#z]
    local function width(section) return (flat(section[4]) - flat(section[1])):magnitude() end
    local w = width(sections[1])
    if w < 0.01 then w = width(sections[#sections]) end
    if w < 0.01 then w = total end
    local tiles = total > 0 and math.max(1, math.floor(total / w + 0.5)) or 1
    for k = 1, #sections do us[k] = total > 0 and z[k] * 2 * tiles / total or 0 end
    return us
end

local function flatList(sections)
    local res = {}
    for _, section in ipairs(sections) do
        for _, p in ipairs(section) do res[#res + 1] = p end
    end
    return res
end

-- Roads

local function readVar(road, name, default)
    local ok, value = pcall(function() return road.vars[name] end)
    if ok and type(value) ~= 'nil' then return value end
    return default
end

-- the roads with geometry as the layout needs them, with their mouths
local function mouthRoads(ctx)
    local roads = {}
    for _, r in ipairs(ctx.roads) do
        if not r.geometryless then
            local m = r.mouth
            local left = flat(m.left) -- half the mouth per unit of width
            local swh = readVar(r, 'sidewalkHeight', vec3(0, 0, 0))
            local hasSidewalks = readVar(r, 'hasRealSidewalks', true)
            roads[#roads + 1] = {
                index = r.index, road = r, u = flatNorm(-m.dir), l = flatNorm(m.leftDir), hw = left:magnitude() * r.roadWidth,
                left = left, mouth = m, roadHeight = r.roadHeight or 0,
                swh = type(swh) == 'number' and swh or swh.y,
                sw = hasSidewalks and left:magnitude() * math.max(r.totalWidth - r.roadWidth, 0) or 0,
                totalWidth = r.totalWidth, roadWidth = r.roadWidth,
                hg = left:magnitude() * r.totalWidth, base = r.baseSize or 0
            }
        end
    end
    return roads
end

-- the height of the mouth of a road at a point (its curve height, banked)
local function mouthHeight(road, base, p)
    return base.y + (road.mouth.slope or 0) * (flat(p) - flat(base)):dot(road.l)
end

-- Corners

-- the points of the arc of centre c from the angle a0 by delta (signed), without its first point
local function arcPoints(c, r, a0, delta, step, out)
    local n = math.max(1, math.ceil(math.abs(delta) * r / step))
    for i = 1, n do out[#out + 1] = polar(c, a0 + delta * i / n, r) end
end

-- the points of the arc of centre c from the angle a0 by delta (signed) in n segments, without its first point
local function arcPointsN(c, r, a0, delta, n, out)
    for i = 1, n do out[#out + 1] = polar(c, a0 + delta * i / n, r) end
end

-- n segments split between parts of the given sizes, in proportion (at least one each; more if n is too small)
local function distribute(n, sizes)
    local total, counts, sum = 0, {}, 0
    for _, size in ipairs(sizes) do total = total + size end
    for k, size in ipairs(sizes) do
        counts[k] = math.max(1, math.floor(total > 0 and n * size / total or 1))
        sum = sum + counts[k]
    end
    while sum < n do
        local best, bestRest = 1, -math.huge
        for k, size in ipairs(sizes) do
            local rest = (total > 0 and n * size / total or 1) - counts[k]
            if rest > bestRest then best, bestRest = k, rest end
        end
        counts[best], sum = counts[best] + 1, sum + 1
    end
    return counts
end

-- the curb of a corner, from the end of road I (its left side) to the end of road J (its right side), as flat points
-- (densely sampled), with the index of the cut (the middle of its ring arc) and the indices of the inner ends of the
-- mouths
local function cornerCurb(C, corner, dirSign, s)
    local I, J = corner.I, corner.J
    local pts = {}
    local function push(p)
        if #pts == 0 or (p - pts[#pts]):magnitude() >= 0.01 then pts[#pts + 1] = p end
        return #pts
    end
    -- a road end: the outer and inner points of its curb, the start of its fillet, the fillet to the circle
    local function fillet(r, side, rf)
        local lh = r.l * side
        local xc = filletStart(r.hw, rf, s.ro)
        local t1 = C + r.u * xc + lh * r.hw
        if rf <= 0 then return t1, t1, {} end
        local f = C + r.u * xc + lh * (r.hw + rf)
        local t2 = C + (f - C) * (s.ro / (s.ro + rf))
        local a1, a2 = angleOf(t1 - f), angleOf(t2 - f)
        local delta = (a2 - a1 + math.pi) % TWO_PI - math.pi
        local arc = {}
        arcPoints(f, rf, a1, delta, DENSE_STEP, arc)
        return t1, t2, arc
    end
    local outerI = flat(I.mouth.outer) + I.left * I.roadWidth
    local innerI = flat(I.mouth.inner) + I.left * I.roadWidth
    local outerJ = flat(J.mouth.outer) - J.left * J.roadWidth
    local innerJ = flat(J.mouth.inner) - J.left * J.roadWidth
    local t1I, t2I, arcI = fillet(I, 1, corner.rf)
    local t1J, t2J, arcJ = fillet(J, -1, corner.rf)
    push(outerI)
    local innerIIndex = push(innerI)
    push(t1I)
    for _, p in ipairs(arcI) do push(p) end
    -- the ring arc, cut at its middle
    local aI, aJ = angleOf(t2I - C), angleOf(t2J - C)
    local delta = positiveAngle((aJ - aI) * dirSign)
    local cutAngle, cutIndex
    -- the ring arc between the fillets (none on a degenerate corner), for the exporter
    corner.arcAngles = nil
    if corner.degenerate or delta > corner.gap then
        local mid = (t2I + t2J) / 2
        cutAngle = angleOf(mid - C)
        cutIndex = push(polar(C, cutAngle, s.ro))
    else
        local half = {}
        arcPoints(C, s.ro, aI, dirSign * delta / 2, DENSE_STEP, half)
        for _, p in ipairs(half) do cutIndex = push(p) end
        cutAngle = aI + dirSign * delta / 2
        corner.arcAngles = { aI, aI + dirSign * delta }
        pts[cutIndex] = polar(C, cutAngle, s.ro) -- exactly as the neighbouring sector computes it
        half = {}
        arcPoints(C, s.ro, cutAngle, dirSign * delta / 2, DENSE_STEP, half)
        for _, p in ipairs(half) do push(p) end
    end
    for i = #arcJ, 1, -1 do push(arcJ[i]) end
    push(t1J)
    local innerJIndex = push(innerJ)
    push(outerJ)
    return pts, cutIndex, cutAngle, innerIIndex, innerJIndex
end

-- the segments asked for the sidewalk of a corner (its key is the index of its first road): inner, outer (0: as the
-- inner side) and whether the outer side skips the crosswalks; the override of the sidewalk, or those of the
-- intersection
local function cornerSegments(ctx, corner)
    local P = ctx.parameters
    local function int(value, default) return type(value) == 'number' and math.floor(value + 0.5) or default end
    local inner = int(P.sidewalkSegments, 1)
    local outer = int(P.sidewalkOuterSegments, 0)
    local skips = P.sidewalkOuterSkipsCrosswalks == true
    local o = ctx.sidewalkOverrides and ctx.sidewalkOverrides[corner.I.index]
    if type(o) == 'table' then
        inner = int(o.innerSegments, inner)
        outer = int(o.outerSegments, outer)
        if type(o.outerSkipsCrosswalks) == 'boolean' then skips = o.outerSkipsCrosswalks end
    end
    return math.max(1, inner), math.max(0, outer), skips
end

-- the cumulative horizontal lengths of a polyline
local function lengths(pts)
    local cum = { 0 }
    for i = 2, #pts do cum[i] = cum[i - 1] + (flat(pts[i]) - flat(pts[i - 1])):magnitude() end
    return cum
end

-- n segments split between two parts of the given lengths, in proportion (at least one each, if it has a length)
local function splitSegments(n, la, lb)
    if la <= 1e-6 then return 0, math.max(1, n) end
    if lb <= 1e-6 then return math.max(1, n), 0 end
    local na = math.floor(n * la / (la + lb) + 0.5)
    na = math.min(math.max(na, 1), math.max(n - 1, 1))
    return na, math.max(n - na, 1)
end

-- adds to out the stations ({index of the dense point before, fraction to the next one}) of n segments of the same
-- length along the dense points from i0 to i1 (cum: their lengths), without the one at i0
local function evenStations(cum, i0, i1, n, out)
    if i1 <= i0 or n <= 0 then return end
    local total = cum[i1] - cum[i0]
    local j = i0
    for k = 1, n - 1 do
        local target = cum[i0] + total * k / n
        while j < i1 - 1 and cum[j + 1] < target do j = j + 1 end
        local len = cum[j + 1] - cum[j]
        out[#out + 1] = { j, len > 1e-9 and math.min(math.max((target - cum[j]) / len, 0), 1) or 0 }
    end
    out[#out + 1] = { i1, 0 }
end

-- the value of a list of values of the dense points at a station
local function at(list, station)
    local j, t = station[1], station[2]
    if t <= 0 or j >= #list then return list[j] end
    return list[j] + (list[j + 1] - list[j]) * t
end

-- the pairs of stations (inner, outer) of the sections, from the first ones to the last ones, advancing on the side with
-- the closest next station (on both at the same position), as the junctions of the default algorithm (ZipStations)
local function zipStations(inner, outer)
    local res = { { 1, 1 } }
    local a, b = 1, 1
    while a < #inner or b < #outer do
        if a == #inner then b = b + 1
        elseif b == #outer then a = a + 1
        else
            local na, nb = inner[a + 1], outer[b + 1]
            if math.abs(na - nb) < 1e-4 then a, b = a + 1, b + 1
            elseif na < nb then a = a + 1
            else b = b + 1 end
        end
        res[#res + 1] = { a, b }
    end
    return res
end

-- the positions of the stations of a side with the crosswalks for zipStations, by their index as the default algorithm
-- does: 0 to 1 the crosswalk of road I, 1 to 2 and 2 to 3 the halves of the curve (the cut at 2), 3 to 4 the crosswalk
-- of road J
local function indexPositions(list, cutK)
    local res = {}
    for k = 1, #list do
        if k <= 2 then res[k] = k - 1
        elseif k <= cutK then res[k] = 1 + (k - 2) / (cutK - 2)
        elseif k < #list then res[k] = 2 + (k - cutK) / (#list - 1 - cutK)
        else res[k] = 4 end
    end
    res[cutK] = 2
    return res
end

-- the positions of the stations of a side from road end to road end, by their length along it: the halves 0 to 1 and 1
-- to 2 (the cut at 1)
local function lengthPositions(list, cum, cutK)
    local function len(station)
        local j, t = station[1], station[2]
        if t <= 0 or j >= #cum then return cum[j] end
        return cum[j] + (cum[j + 1] - cum[j]) * t
    end
    local res = {}
    local l0, lc, l1 = len(list[1]), len(list[cutK]), len(list[#list])
    for k = 1, #list do
        local l = len(list[k])
        if k <= cutK then res[k] = lc > l0 and (l - l0) / (lc - l0) or 0
        else res[k] = l1 > lc and 1 + (l - lc) / (l1 - lc) or 2 end
    end
    res[cutK] = 1
    return res
end

-- the point where the chord from a to b crosses the cut (the ray from the centre C through the curb point at the cut), nil
-- where it doesn't pass outside the curb there
local function chordCut(C, a, b, curbCut)
    local d, e = flatNorm(curbCut - C), flat(b) - flat(a)
    local den = cross2(e, d)
    if math.abs(den) < 1e-9 then return nil end
    local t, u = cross2(C - flat(a), d) / den, cross2(C - flat(a), e) / den
    if t < 0 or t > 1 or u < (flat(curbCut) - flat(C)):magnitude() + 0.05 then return nil end
    return a + (b - a) * t
end

-- the sections of the sidewalk of a corner (see sidewalkMesh) along its curb (pts, densely sampled), with the heights
-- and the widths blended from road I to road J, at the stations of its segments: the inner side (the curb) has them at
-- the road ends, at the crosswalk edges and along the curve between these; the outer side at the same ones (outer
-- segments 0, or the same as the inner side), at its own ones along the outer edge, or, skipping the crosswalks, at its
-- own ones from road end to road end. Both sides have one at the cut, where the sectors split (so a curve has at least
-- 2 segments; a single outer segment is a straight line, with the vertex of the cut on it, unless it would pass inside
-- the curb there); where only a side advances, the other repeats its vertices, as in the junctions of the default
-- algorithm. Returns the sections, their normals and curbs, the height of the curb at the cut, the indices of the
-- sections of the cut and of the crosswalk edges, and the actual segments of the two sides
local function cornerSections(C, corner, pts, cutIndex, innerIIndex, innerJIndex, innerSegments, outerSegments, skips)
    local I, J = corner.I, corner.J
    local n = #pts
    local cum = lengths(pts)
    local s0, s1 = cum[innerIIndex], cum[innerJIndex]
    local yI = mouthHeight(I, I.mouth.inner, pts[innerIIndex])
    local yJ = mouthHeight(J, J.mouth.inner, pts[innerJIndex])
    local function blend(i)
        if i < innerIIndex then return 0 end
        if i > innerJIndex then return 1 end
        return s1 > s0 and (cum[i] - s0) / (s1 - s0) or 0
    end
    local function lerp(a, b, t) return a + (b - a) * t end
    -- the normal of the curb toward the sidewalk (the left vector of road I at its start)
    local function perp(t) return flatNorm(vec3(-t.z, 0, t.x)) end
    local sign = perp(pts[2] - pts[1]):dot(I.l) < 0 and -1 or 1
    -- at the dense points: the curb at road level and at the top, the outer edge at the top, the normal
    local bottoms, tops, outers, normals = {}, {}, {}, {}
    local cutInfo
    for i = 1, n do
        local t
        if i == 1 then t = pts[2] - pts[1]
        elseif i == n then t = pts[n] - pts[n - 1]
        else t = flatNorm(pts[i] - pts[i - 1]) + flatNorm(pts[i + 1] - pts[i]) end
        local normal = perp(t) * sign
        if i == cutIndex then normal = flatNorm(pts[i] - C) end
        local f = blend(i)
        local y
        if i == 1 then y = mouthHeight(I, I.mouth.outer, pts[1])
        elseif i == n then y = mouthHeight(J, J.mouth.outer, pts[n])
        else y = lerp(yI, yJ, f) end
        local rh, swh, sw = lerp(I.roadHeight, J.roadHeight, f), lerp(I.swh, J.swh, f), lerp(I.sw, J.sw, f)
        local p = pts[i]
        local outer = p + normal * sw
        -- the outer edge of the road ends exactly as the roads have it
        if i == 1 then outer = flat(I.mouth.outer) + I.left * I.totalWidth
        elseif i == innerIIndex then outer = flat(I.mouth.inner) + I.left * I.totalWidth
        elseif i == innerJIndex then outer = flat(J.mouth.inner) - J.left * J.totalWidth
        elseif i == n then outer = flat(J.mouth.outer) - J.left * J.totalWidth end
        local top = y + swh
        bottoms[i], tops[i], outers[i], normals[i] = vec3(p.x, y - rh, p.z), vec3(p.x, top, p.z), vec3(outer.x, top, outer.z), normal
        if i == cutIndex then cutInfo = { y = y, rh = rh } end
    end

    -- the stations of the inner side
    local nA, nB = splitSegments(innerSegments, cum[cutIndex] - s0, s1 - cum[cutIndex])
    local inner = { { 1, 0 }, { innerIIndex, 0 } }
    evenStations(cum, innerIIndex, cutIndex, nA, inner)
    local innerCut = #inner
    evenStations(cum, cutIndex, innerJIndex, nB, inner)
    inner[#inner + 1] = { n, 0 }
    -- those of the outer side, and the pairs of stations of the sections
    local pairList, outer, outerCut, actualOuter = {}, inner, innerCut, nA + nB
    if not skips and (outerSegments == 0 or outerSegments == nA + nB) then
        for k = 1, #inner do pairList[k] = { k, k } end
    else
        local ocum = lengths(outers)
        local m = outerSegments > 0 and outerSegments or nA + nB
        local mA, mB
        local chord = nil
        if m == 1 then
            local a, b = skips and 1 or innerIIndex, skips and n or innerJIndex
            chord = chordCut(C, outers[a], outers[b], pts[cutIndex])
        end
        if chord then
            local straight = {}
            for i = 1, n do straight[i] = outers[i] end
            straight[cutIndex] = chord
            outers = straight
            if skips then
                outer = { { 1, 0 }, { cutIndex, 0 }, { n, 0 } }
                outerCut = 2
                pairList = zipStations(lengthPositions(inner, cum, innerCut), lengthPositions(outer, ocum, outerCut))
            else
                outer = { { 1, 0 }, { innerIIndex, 0 }, { cutIndex, 0 }, { innerJIndex, 0 }, { n, 0 } }
                outerCut = 3
                pairList = zipStations(indexPositions(inner, innerCut), indexPositions(outer, outerCut))
            end
            mA, mB = 1, 0
        elseif skips then
            mA, mB = splitSegments(m, ocum[cutIndex], ocum[n] - ocum[cutIndex])
            outer = { { 1, 0 } }
            evenStations(ocum, 1, cutIndex, mA, outer)
            outerCut = #outer
            evenStations(ocum, cutIndex, n, mB, outer)
            pairList = zipStations(lengthPositions(inner, cum, innerCut), lengthPositions(outer, ocum, outerCut))
        else
            mA, mB = splitSegments(m, ocum[cutIndex] - ocum[innerIIndex], ocum[innerJIndex] - ocum[cutIndex])
            outer = { { 1, 0 }, { innerIIndex, 0 } }
            evenStations(ocum, innerIIndex, cutIndex, mA, outer)
            outerCut = #outer
            evenStations(ocum, cutIndex, innerJIndex, mB, outer)
            outer[#outer + 1] = { n, 0 }
            pairList = zipStations(indexPositions(inner, innerCut), indexPositions(outer, outerCut))
        end
        actualOuter = mA + mB
    end

    -- the sections (without the repeated ones, e.g. at a road end without crosswalk)
    local sections, sectionNormals, curbs = {}, {}, {}
    local cutSection = 1
    for _, pair in ipairs(pairList) do
        local a, b = inner[pair[1]], outer[pair[2]]
        local bottom, top, out = at(bottoms, a), at(tops, a), at(outers, b)
        local last = sections[#sections]
        if not (last and (last[1] - bottom):magnitude() < 1e-4 and (last[4] - out):magnitude() < 1e-4) then
            sections[#sections + 1] = { bottom, top, top, out }
            sectionNormals[#sectionNormals + 1] = flatNorm(at(normals, a))
            curbs[#curbs + 1] = bottom
        end
        if pair[1] == innerCut and pair[2] == outerCut then
            cutSection = #sections
            sectionNormals[cutSection] = normals[cutIndex] -- exactly as the neighbouring sector computes it
        end
    end
    -- the sections at the crosswalk edges (the first ones with their curb points), where the road surface starts
    local function sectionOf(station)
        local p = at(bottoms, station)
        for k, section in ipairs(sections) do
            if (section[1] - p):magnitude() < 1e-4 then return k end
        end
        return 1
    end
    return sections, sectionNormals, curbs, cutInfo, cutSection, sectionOf(inner[2]), sectionOf(inner[#inner - 1]), nA + nB, actualOuter
end

local function slice(list, a, b)
    local res = {}
    for i = a, b do res[#res + 1] = list[i] end
    return res
end

-- the closest end of the anchor lines of a road to a point, if within half a metre (the anchor lines of a corner must
-- start and end on the ones of its roads)
local function snapToAnchor(road, p)
    local best, bestDistance = p, 0.5
    for _, a in ipairs(road.road.anchorEnds or {}) do
        local d = (a - p):magnitude()
        if d < bestDistance then best, bestDistance = a, d end
    end
    return best
end

-- Generation

function M.generate(v, ctx)
    local C = ctx.center
    local Cf = flat(C)
    local roads = mouthRoads(ctx)
    if #roads < 2 then return {} end
    local s = settings(ctx, roads)
    local corners, dirSign = layout(roads, s)
    local n = #roads
    local P = ctx.parameters
    -- the island top has the sidewalk texture when it has none of its own
    local islandTexture = (type(P.texture3) == 'string' and P.texture3 ~= '') and 'texture3' or 'texture0'
    local roadTexture, sidewalkTexture = 'texture1', 'texture0'
    local roadStyle = P.fixSidewalksUV == true
    local driveOnLeft = false
    for _, r in ipairs(ctx.roads) do
        if r.runtime and r.runtime.driveOnLeft then driveOnLeft = true end
    end

    -- the corners: their curbs, sections and cuts
    for k, corner in ipairs(corners) do
        local pts, cutIndex, cutAngle, innerIIndex, innerJIndex = cornerCurb(Cf, corner, dirSign, s)
        local innerSegments, outerSegments, skips = cornerSegments(ctx, corner)
        local sections, normals, curbs, cutInfo, cutSection, innerISection, innerJSection, actualInner, actualOuter =
            cornerSections(Cf, corner, pts, cutIndex, innerIIndex, innerJIndex, innerSegments, outerSegments, skips)
        corner.cutIndex, corner.cutAngle = cutSection, cutAngle
        corner.innerIIndex, corner.innerJIndex = innerISection, innerJSection
        corner.sections, corner.normals, corner.curbs, corner.cut = sections, normals, curbs, cutInfo
        corner.innerSegments, corner.outerSegments, corner.skips = actualInner, actualOuter, skips
        corner.hasSidewalk = corner.I.sw > 0 or corner.J.sw > 0
        corner.us = roadStyle and roadStyleUs(sections) or nil
    end

    -- the segments of the island arcs of the sectors (from the cut of the corner starting from their road to the cut of
    -- the one ending on it), in proportion to their angles
    local arcs = {}
    for k = 1, n do
        local prev, cur = corners[(k - 2) % n + 1], corners[k]
        arcs[k] = positiveAngle((prev.cutAngle - cur.cutAngle) * -dirSign)
    end
    local islandCounts = distribute(math.max(s.islandSegments, n), arcs)

    local meshes, anchors, sidewalks = {}, {}, {}
    local sectors = {}
    local rr = s.rim > 0 and s.ri - s.rim or 0 -- the inner radius of the rim of the island (0: no top)
    if rr < 0.3 then rr = 0 end
    local laneRadii = {}
    for i = 1, s.lanes do laneRadii[i] = s.ri + (s.ro - s.ri) * (i - 0.5) / s.lanes end

    -- the island centre: the mean height of the roads
    local yMean, rhMean = 0, 0
    for _, r in ipairs(roads) do
        yMean = yMean + r.mouth.inner.y
        rhMean = rhMean + r.roadHeight
    end
    yMean, rhMean = yMean / n, rhMean / n

    for k = 1, n do
        local road = roads[k]
        local prev, cur = corners[(k - 2) % n + 1], corners[k] -- the corner ending on this road, the one starting from it
        local sector = k - 1
        local name = 'sector' .. sector .. '.'

        -- the island arc of the sector, from the cut of its corner to the cut of the previous one (passing the road),
        -- with the heights blended from the cuts to the road
        local aStart, aEnd = cur.cutAngle, prev.cutAngle
        local delta = -dirSign * positiveAngle((aEnd - aStart) * -dirSign)
        local aRoad = road.angle
        local fRoad = delta ~= 0 and positiveAngle((aRoad - aStart) * -dirSign) / math.abs(delta) or 0.5
        fRoad = math.min(math.max(fRoad, 0.01), 0.99)
        local yRoad = road.mouth.inner.y
        local island = { polar(Cf, aStart, s.ri) }
        arcPointsN(Cf, s.ri, aStart, delta, islandCounts[k], island)
        island[#island] = polar(Cf, aEnd, s.ri)
        local islandLevel = {}
        for i = 1, #island do
            local f = (i - 1) / (#island - 1)
            local y, rh
            if i == 1 then y, rh = cur.cut.y, cur.cut.rh
            elseif i == #island then y, rh = prev.cut.y, prev.cut.rh
            elseif f <= fRoad then
                local t = f / fRoad
                y, rh = cur.cut.y + (yRoad - cur.cut.y) * t, cur.cut.rh + (road.roadHeight - cur.cut.rh) * t
            else
                local t = (f - fRoad) / (1 - fRoad)
                y, rh = yRoad + (prev.cut.y - yRoad) * t, road.roadHeight + (prev.cut.rh - road.roadHeight) * t
            end
            islandLevel[i] = { y = y, rh = rh }
        end

        -- the road surface: the island arc (from the cut of the previous corner), the cut, the second half of the
        -- previous corner, the mouth, the first half of this corner, the cut
        local outline = {}
        local function add(p) if #outline == 0 or (p - outline[#outline]):magnitude() >= 0.01 then outline[#outline + 1] = p end end
        for i = prev.cutIndex, prev.innerJIndex do add(prev.curbs[i]) end
        for i = cur.innerIIndex, cur.cutIndex do add(cur.curbs[i]) end
        for i = 1, #island do
            local p = island[i]
            add(vec3(p.x, islandLevel[i].y - islandLevel[i].rh, p.z))
        end
        if (outline[1] - outline[#outline]):magnitude() < 0.01 then outline[#outline] = nil end
        local surface = polygonMesh(roadTexture, name .. 'surface', outline)
        meshes[#meshes + 1] = surface

        -- the sidewalks: the halves of the two corners
        local sectorSidewalks = {}
        local function addSidewalk(corner, a, b)
            if not corner.hasSidewalk or b <= a then return end
            local sections = slice(corner.sections, a, b)
            meshes[#meshes + 1] = sidewalkMesh(sidewalkTexture, name .. 'sidewalk', sections, slice(corner.normals, a, b),
                corner.us and slice(corner.us, a, b))
            sectorSidewalks[#sectorSidewalks + 1] = flatList(sections)
        end
        addSidewalk(prev, prev.cutIndex, #prev.sections)
        addSidewalk(cur, 1, cur.cutIndex)

        -- the crosswalk (as the crosswalk component of the psdl type)
        local crosswalk = nil
        local cw = road.road.crosswalk
        if cw and #cw.corners == 4 then
            local c = cw.corners
            local width = (c[1] - c[3]):magnitude()
            local depth = (c[1] - c[2]):magnitude()
            local adj = depth > 1e-6 and math.max(1, math.floor(width / depth + 0.5)) or 1
            local mesh = newMesh(cw.texture, name .. 'crosswalk')
            addVertex(mesh, c[1], vec2(0, adj))
            addVertex(mesh, c[2], vec2(1, adj))
            addVertex(mesh, c[3], vec2(0, 0))
            addVertex(mesh, c[4], vec2(1, 0))
            addTriangle(mesh, 0, 1, 3, vec3(0, 1, 0))
            addTriangle(mesh, 0, 3, 2, vec3(0, 1, 0))
            meshes[#meshes + 1] = mesh
            crosswalk = { corners = c, texture = cw.texture }
        end

        -- the island: its curb (a sidewalk strip around it, toward the centre), and its top
        local curbSections, curbNormals = {}, {}
        local topPoints = { vec3(Cf.x, yMean - rhMean + CURB_HEIGHT, Cf.z) }
        for i = 1, #island do
            local p, level = island[i], islandLevel[i]
            local top = level.y - level.rh + CURB_HEIGHT
            local inner = rr > 0 and Cf + (p - Cf) * (rr / s.ri) or Cf
            local innerTop = rr > 0 and top or yMean - rhMean + CURB_HEIGHT
            curbSections[i] = { vec3(p.x, level.y - level.rh, p.z), vec3(p.x, top, p.z), vec3(p.x, top, p.z), vec3(inner.x, innerTop, inner.z) }
            curbNormals[i] = flatNorm(Cf - p)
            if rr > 0 then topPoints[#topPoints + 1] = vec3(inner.x, top, inner.z) end
        end
        meshes[#meshes + 1] = sidewalkMesh(sidewalkTexture, name .. 'islandCurb', curbSections, curbNormals,
            roadStyle and roadStyleUs(curbSections) or nil)
        local islandTop = nil
        if rr > 0 then
            local top = polygonMesh(islandTexture, name .. 'islandTop', topPoints)
            meshes[#meshes + 1] = top
            islandTop = { vertices = top.vertices, triangles = top.triangles }
        end

        -- the BAI intersection of the sector: on the middle of the ring at the angle of the road
        local node = polar(Cf, aRoad, (s.ri + s.ro) / 2)
        node = vec3(node.x, yRoad - road.roadHeight, node.z)

        sectors[k] = {
            road = road.index, angle = aRoad, startAngle = aStart, endAngle = aEnd, node = node,
            surface = { vertices = surface.vertices, triangles = surface.triangles },
            sidewalks = sectorSidewalks, crosswalk = crosswalk,
            island = { curb = flatList(curbSections), top = islandTop }
        }
    end

    -- the anchor lines along the outer edges of the corners, the sidewalks for the editor, and the corners for the
    -- exporter (the pedestrians of the ring roads of the BAI walk along them)
    local cornersExport = {}
    for _, corner in ipairs(corners) do
        local curb, outer = {}, {}
        for i, section in ipairs(corner.sections) do
            curb[i], outer[i] = section[2], section[4]
        end
        cornersExport[#cornersExport + 1] = {
            roads = { corner.I.index, corner.J.index }, cutAngle = corner.cutAngle, hasSidewalk = corner.hasSidewalk,
            -- the angles where its curb follows the ring (nil on a degenerate corner)
            arcAngles = corner.arcAngles,
            curb = curb, outer = outer
        }
    end
    for _, corner in ipairs(corners) do
        local line = {}
        for i, section in ipairs(corner.sections) do line[i] = section[4] end
        line[1] = snapToAnchor(corner.I, line[1])
        line[#line] = snapToAnchor(corner.J, line[#line])
        anchors[#anchors + 1] = { points = line, startRoad = corner.I.index, endRoad = corner.J.index }
        local outline = {}
        for i = 1, #corner.sections do outline[#outline + 1] = corner.sections[i][4] end
        for i = #corner.sections, 1, -1 do outline[#outline + 1] = corner.sections[i][2] end
        sidewalks[#sidewalks + 1] = {
            road = corner.I.index, roadJ = corner.J.index, outline = outline,
            innerSegments = corner.innerSegments, outerSegments = corner.outerSegments,
            outerSkipsCrosswalks = corner.skips
        }
    end

    return {
        meshes = meshes,
        anchors = anchors,
        sidewalks = sidewalks,
        export = {
            center = vec3(Cf.x, yMean, Cf.z),
            -- the direction of the traffic around the island (1: increasing atan2(z, x), counterclockwise in the
            -- coordinates of the program, as for right-hand traffic)
            direction = driveOnLeft and -1 or 1,
            islandRadius = s.ri, outerRadius = s.ro, laneRadii = laneRadii, lanes = s.lanes,
            entryRule = param(ctx, 'entryRule'),
            sectors = sectors,
            corners = cornersExport
        }
    }
end

return M
