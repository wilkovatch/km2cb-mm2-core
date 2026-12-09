local M = {}

-- Single decal: a quad as the strips of the spline decals (the first pair of vertices at the start), as wide as the scale
-- X of the point and as long as its scale Z, rotated by the point (the euler angles are applied as Z, X, Y in program
-- coordinates), 0.01 m above it. The game gives each pair U 0 then 1 and V the distance from the first pair in tiles
-- (rounded), with its V going down the texture: program V = 1 - game V (as the PKG writer writes them).
local function rotateEuler(p, e)
    local x, y, z = p.x, p.y, p.z
    local c, s = math.cos(math.rad(e.z)), math.sin(math.rad(e.z))
    x, y = c * x - s * y, s * x + c * y
    c, s = math.cos(math.rad(e.x)), math.sin(math.rad(e.x))
    y, z = c * y - s * z, s * y + c * z
    c, s = math.cos(math.rad(e.y)), math.sin(math.rad(e.y))
    x, z = c * x + s * z, -s * x + c * z
    return vec3(x, y, z)
end

function M.single(_, ctx)
    local center = ctx.points.center
    local rotation = ctx.rotations.center or vec3(0, 0, 0)
    local scale = ctx.scales.center or vec3(1, 1, 1)
    local lift = vec3(0, 0.01, 0)
    local width, length = math.abs(scale.x), math.abs(scale.z)
    local tiles = math.floor(length / math.max(width, 0.0001) + 0.5)
    -- fileWrap: the game clamps the decal textures whose file says so (flag 0x10000): one tile, then the edge row
    local mesh = { texture = "texture", vertices = {}, uvs = {}, triangles = { 0, 2, 1, 1, 2, 3 }, fileWrap = true }
    local corners = {}
    for i, c in ipairs({ { -0.5, -0.5, 0, 1 }, { 0.5, -0.5, 1, 1 }, { -0.5, 0.5, 0, 1 - tiles }, { 0.5, 0.5, 1, 1 - tiles } }) do
        local p = center + rotateEuler(vec3(c[1] * scale.x, 0, c[2] * scale.z), rotation)
        corners[i] = p
        mesh.vertices[i] = p + lift
        mesh.uvs[i] = vec2(c[3], c[4])
    end
    return {
        meshes = { mesh },
        lines = { { points = { corners[1], corners[2], corners[4], corners[3] }, closed = true, color = "yellow", heightOffset = 0.05 } }
    }
end

return M
