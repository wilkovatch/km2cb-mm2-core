# The PSDL exporter

> Claude Code and other AI agents were used during the development of this project and for writing its documentation, including this page.

The exporter of the core (`exporters/psdl`) writes a city as the files of Midtown Madness 2: the PSDL (the city geometry), CPVS (the rooms visible from each room), INST (objects), BAI (the paths of the ambient traffic, the pedestrians and the cable cars), PATHSET (props, decals, parked cars, trains, boats, bridges), prop rules, PKG and bound files, CINFO and AIMAP files, the hudmap and the race maps. They're written as in the game folder (`output_layout.py`), or packed in an `.ar` archive. The flags and the files are described for users in the export guide (`guides/en-US/export`). This page describes how the exporter works, for those changing it. The facts about the game (formats, limits, crashes) are in the agent notes, [Exporter workflow and engine limits](agents/exporting.md) and the topics it links.

The program runs the exporter as described in the builder's wiki (Core Python Integration): it writes the export JSON of the city and runs `export.py` with the bundled Python.

## Pipeline

```
export JSON ──► JsonProcessor ──► parts (ExportedCityElement, program space)
                    │                   │
                    │                   ▼
                    │               Scene (writer space) ──► PSDL, CPVS, INST, PATHSET, decals, PKG/bounds
                    ▼                   │ (rooms)
             BaiNetworkBuilder ──► BaiNetwork ──────────────► BAI
                    │
                    └──► hudmap arrows
JSON only ──► prop rules, trains, boats, bridges, parked cars, CINFO/AIMAP, hudmap, race maps
```

1. `export.py` reads the arguments (`options.py`), decodes the JSON and checks the race ownership (`race_elements.validate_ownership`), then writes the generated files (`generated_export.py`: low LOD textures under `psdl`, bridge models under `pathset`) and puts their paths in the data.
2. `JsonProcessor.get_objects` turns each element of the city into **parts** (`psdl_parts.ExportedCityElement`): roads, intersections, terrain patches, building lines, polygonal buildings (`get_polygonal_building`: the roof and the facades of the walls, in the block of the center of the largest triangle of the roof, which is inside the outline also when it is concave; an outline crossing itself is reported), decals (`decals.py`), mesh instances and prop placers (`prop_placers.py`). The roads and intersections also register what the BAI needs (`exported_roads`, `traffic_intersections`), and the BAI network is built after them (see [The BAI](#the-bai)). `get_objects(traffic_only=True)` stops there, for the checks that need only the network and the room perimeters (`checks/validateOpponents`).
3. `scene.Scene` converts the parts once to the space of the writers (see [Coordinates](#coordinates)) and finds the rooms.
4. The writers (`writers/`) write the files from the scene. Each one is guarded (see [Errors](#errors)), so the others are written even if one fails.
5. The other files are written from the JSON directly (or the processor): prop rules, the PATHSETs of the city routes, CINFO and AIMAP, hudmap and race maps.
6. With `packAr`, the files are written to a temporary folder and packed (`ar_packer.py`).

## Modules

| Module | Content |
|---|---|
| `export.py` | The entry point: the steps above (`Exporter`) |
| `options.py` | The arguments: the `Files/python` folder, the input JSON, the chosen file, then a 0/1 value for each flag of `settings.json`, in its order (the program passes them so) |
| `json_processor.py` | The procedural elements as parts: the PSDL roads and their sections, intersections, terrain patches, buildings, mesh instances; the blocks (rooms) and their perimeters |
| `roundabout.py` | The roundabouts (the `roundabout` intersection type, `fields.algorithm`): a room per sector from `fields.algorithmData`, and the waypoints of the opponents on them (`expand_waypoints`) |
| `decals.py` | The decals (`decal`, `decalSingle`, and the `export.decals` of the extras of the roads and intersections: the cable car rails) as `DECAL` parts |
| `prop_placers.py` | The prop lines and polygons as `PTH` parts |
| `psdl_parts.py` | `ExportedCityElement` and the helpers for the sections of the parts |
| `scene.py` | `Scene`: the parts in the space of the writers, the rooms |
| `multiroom.py` | The rooms of the INST meshes with the Multiroom flag, next to the ones they cover (see [The room perimeters](#the-room-perimeters)) |
| `traffic/model.py` | The BAI: `BaiNetwork`, `BaiRoad`, `BaiSide`, `BaiRoadEnd`, `BaiIntersection` |
| `traffic/paths.py` | The paths of a procedural road (edges, curbs, lanes, sidewalks, rails) |
| `traffic/network.py` | `BaiNetworkBuilder`: the BAI roads and intersections from the exported roads and intersections |
| `traffic/rails.py` | The rules of the game for the cable cars through an intersection (next road, curve), as `lua/cableCars.lua` draws the rail decals; used by `tools/cable_car_rails_check.py` |
| `traffic/ambient.py` | The rules of the game for the ambient cars at an intersection (next road and lane, curve, left-hand traffic), on the BAI roads as written (`Route` of the BAI writer); used by `checks/trafficPaths`, see `docs/agents/psdl-and-bai.md` |
| `traffic/opponents.py` | The route of the race opponents as the game drives it, on the BAI network (for `checks/validateOpponents` and the warnings of the AIMAP export, see `docs/agents/races-and-state.md`) |
| `traffic/rooms.py` | `RoomFinder`: the room of a position as the game finds it (for the opponents and the roads and intersections without geometry) |
| `writers/` | The writers of the game files: `psdl_writer`, `cpvs_writer`, `inst_writer`, `bai_writer`, `pathset_writer`, `decal_writer`, `pkg_writer`, `tex_writer`, with `psdl_collision` (the collision density estimate), `file_io` (binary output) and `report` (warnings and errors) |
| `cinfo_aimap_export.py`, `race_elements.py`, `hudmap_export.py`, `prop_rules_export.py`, `train_export.py`, `boat_export.py`, `bridge_export.py`, `parked_car_export.py`, `route_pathset.py` | The files written from the JSON |
| `generated_export.py`, `generated/` | The generated files (road low LOD textures, bridge models), written in the export folder before the other files, their paths set in the data; `generated/` is shared with the editor's generators (`generators/` of the core), `.km2-generated.json` lists what the exports wrote |
| `custom_element_conversion.py` | The helpers of the converters of the core (`Converter`, `Output`, `run`) |
| `tools/` | The check tools and the developer tests (see [Checks](#checks)) |

The writers in `writers/` were first written for a Blender add-on, then kept in this repository only (their MIT license is the one of the core).

## Coordinates

- **Program** (the JSON, the parts, the BAI model): left-handed, Y up, +Z forward, +X right.
- **Writers** (`Scene`): the program space with Y and Z exchanged, `(x, z, y)`: Z up, X not mirrored. `scene.to_writer_space` converts positions (rounded to 32 bit floats, as in the game files) and `scene.to_writer_rotation` quaternions (the program's `(x, y, z, w)` becomes `(-w, x, z, y)`).
- **Game files**: `writers/file_io.BinaryFileHelper.write_vec3` writes `(-x, z, y)` from the writer space, so the game has the X of the program mirrored (`game = (-x, y, z)`). The PATHSET, PKG and decal writers do the same.

Exchanging Y and Z mirrors the geometry, so the scene reverses the triangles to keep their winding: the whole flat list for the surfaces (which also reverses the order of the triangles, followed by the perimeter tracer), each submesh for the PKG meshes.

## Parts

A part is named `<prefix,><room>_<TYPE>`: the room (block) number, 0 for the parts outside of the rooms, and the type. The optional prefix keeps parts apart in the order (see below). The textures are a comma-separated list (`mat`), which the scene turns into the properties `texture0..N` (before the own properties of the part). All the properties are strings.

| Type | What | Main properties |
|---|---|---|
| `ROADS`, `ROADSN` | Road with sidewalks (with/without the sidewalk mesh) | `prop_rule`, `original_id`, `echo`, `warp` |
| `ROADN` | Road without sidewalks | |
| `ROADD`, `ROADDN` | Divided road | `divider_type`, `divider_param`, `caps` |
| `RAIL`, `RAILC` | Road and junction tunnels (`RAILC` also from the `rail` elements, see below) | `road_name`, `is_rail`, `curved_sides`, `is_wall`, offsets and caps |
| `SW`, `CW` | Sidewalk strip, crosswalk. An intersection sidewalk is a `SW` strip (outer, inner pairs), or a `ROADS` part with `fixSidewalksUV` (road-style UV). With different inner and outer segments (`fields.sidewalksMatch` false) the sections repeat the vertices of the side that doesn't advance (degenerate quads), and both kinds take them as they are; the road-style U follows the middle of the sections, so it advances with either side. A section whose collision polygon would get a steep normal in the game (from its first three vertices, the inner one raised by the curb: on one line seen from above, e.g. an inner corner on the outer edge) is written as two triangles (`split_steep_sw_sections`, see the agent notes) | `cap` |
| `IS`, `BLOCK`, `NUL` | Road surface, terrain, invisible surface (triangle fans) | `no_coplanar_fix` |
| `ROOF`, `FAC`, `FACB`, `SLIVER` | Roof, facade, facade bound, sliver | `tiling`, `u_tiling`, `v_tiling` |
| `INST` | A mesh instance (position, rotation, scale) | `object`, `flags` |
| `PKG` | A mesh exported to a PKG (with its LODs and bound) | `pkg_name`, `lod_name` |
| `PTH` | A prop (`flags` 0, 1) or a prop line (`flags` 2) of the PATHSET | `object`, `flags`, `spacing`, `race` |
| `DECAL` | A decal strip (pairs of points across it) | `texture`, `strip_pairs` |

The `CW` parts are the `crosswalk` parts of the intersections, made by the core's `elements/intersections/psdl/crosswalk.json` (builder wiki `Core-Intersections`, "Crosswalks"): a quad with the vertices `cwOuterLeft`, `cwInnerLeft`, `cwOuterRight`, `cwInnerRight`, in the order `psdl_writer.process_part_cw` writes them (4 vertices, no other shape is accepted).

`original_name` is the name of the element a part comes from (warnings name it), and `source` its `(kind, id)`.

The `rail` custom elements (splines through perimeter points, following the perimeters between their points, see `lua/rails.lua`) become `RAILC` parts after all the rooms are known (`get_rail` in `json_processor.py`): the rail goes to the room of the element of its `room` reference (`element_blocks`, filled as the roads, intersections and patches are exported), and only its edges on that room's perimeter count (positions within 1 cm). A rail without a room (its element deleted) falls back to the room whose perimeter has each edge, an edge of two rooms going to the one on the right of the rail's direction (seen from above, a rail goes clockwise around its room, as the old patch border meshes did). Each run of consecutive edges in one room is a `RAILC` part; the edges on no room perimeter, or on a patch exported to PKG, are left out (with a warning for the first ones). The writer then flags the perimeter edges of the room the part covers. Migration 9 turned the border meshes of the patches into `rail` elements, with their patch as `room`.

**Order.** The scene sorts the parts by name, keeping their order otherwise. This sets the order of the INST objects (`<index>,<room>_INST`, in lexicographic order of the index), of the PATHSET types, of the PKG groups and of the facades in a room. Within a room, the PSDL writer orders the parts by type (`PSDLWriter.block_sorted_by_type`).

**Rooms.** The PSDL writes only the rooms that have surfaces (`scene.is_surface`), in the order of their numbers: `Scene.blocks` lists them, and `Scene.block_index` gives the index of a room number in the PSDL. The PSDL, INST and BAI writers use the same table.

## The room perimeters

`PSDLWriter.process_blocks_loop` traces the perimeter of every room first (`trace_perimeter` around the faces of its surfaces, `simplify_perimeter`, `remove_spikes`), splits the edges shared by several rooms (`split_shared_edges`), then gives each point its neighbours (`assign_neighbours`) and writes the rooms. A perimeter point is a pair (vertex, room), and the game takes the room of a pair as the neighbour across the edge to the next pair (0: out of the city, see `tools/psdl_check.py`). As in the stock files, a vertex is written once for each other room that only touches it there (a corner, lowest room first), then once with the room across the edge to the next vertex; the room across the edge from the previous vertex is left out, since it is the previous vertex's.

**Split edges:** an edge with a vertex of another room in its middle (within 10 cm seen from above, more than 10 cm from its ends) where an edge of that room goes along it is split at that vertex, so that each piece has its own room across. The game has a single room per edge, and a car near an edge gathers the collision polygons of that room only (see [the agent notes](agents/exporting.md#midtown-madness-2-reference)): with the whole edge given to the room along most of it, a car near the rest of it doesn't get the polygons of the room there. Typical cases: the side of an intersection along a terrain patch and the patch around it (Lublin's intersection 11), a patch along the end of a road, whose lanes are 15 cm lower than the patch, so that neither got the other (both edges led out of the city), and a block along several terrain patches. The inserted points have `inserted` set: the `RAILC` mask takes a railing of the traced edge (`traced_edge`) for each of its pieces.

The room across an edge is:

1. a room whose perimeter has the same two vertices one after the other: the one going the other way (a neighbour) before one going the same way (a room on top), the lowest first; the others are written before it;
2. else the room with the longest edge along it (`edge_overlap`: within 10 cm seen from above, as the game tests the rooms, and at one end of the part along it at most 2 m above or below, `MAX_SHARED_EDGE_HEIGHT`, so that terrain edges that are not straight in height or go apart count, and a bridge or a tunnel doesn't): corners of two rooms a few cm apart (farther than the 3 cm of the vertex merging), or a room whose vertices are not the same;
3. else, for an edge shorter than the spikes (10 cm), the room of its start or end vertex (a crack between two road ends): out of the city, the cars crossing it would be lost;
4. else none.

Until 2026-11-21 a vertex was written with every room it was a vertex of, in the order of the rooms, so the last one, taken as the neighbour of the next edge, was often wrong (16% of the points of the MM3 Paris conversion, 0.4% in stock SF and London), and an edge leading out of the city from a vertex shared with a room led to that room. Until 2026-12-10 the edges were not split (a whole edge went to the room along most of it), and rule 2 measured in 3D within 10 cm: an edge along a lower road end or uneven terrain led out of the city, and the projection of an edge continuing it past a shared corner gave a few cm of overlap, so edges with no room across led to that room. In Lublin, 108 edges had a vertex of another room in their middle (stock SF 19, London 10), 429 edges led out of the city (320 after), and the new rooms of 305 edge pieces are the ones beside them (2 were better before). `tools/_test_psdl_perimeters.py` checks these rules. A `RAILC` mask has a bit for each written pair, the bit of an edge being on the first pair of its end vertex (`process_part_railc`).

The trace walks along the boundary edges (`walk_perimeter`: the edges of a single face with area seen from above, against the winding of the faces), taking the widest turn where a vertex has several ways on. A face without area seen from above (`MIN_FACE_AREA`, e.g. a sidewalk section on a road end line) is not part of the boundary. Until 2026-11-21 it still counted for the direction of the walk: where the boundary goes to a vertex and back along the same line (a slit, as between an intersection surface and a sidewalk on a road end line), its edge gave the previous vertex as a second way on, both at -180 degrees, and the walk went on from vertex 0 instead ("Perimeter error: dead end", the room written empty). `tools/_test_psdl_perimeter_walk.py` checks the walk.

`trace_perimeters` gives the perimeters, with their neighbours, to the scene (`Scene.perimeters`), for the **Multiroom INST meshes** (`multiroom.place_multiroom_meshes`, between the PSDL and the CPVS; `PSDLWriter.read_perimeters` traces them when the PSDL isn't exported, and a city without such meshes skips it all). The game places these meshes in the neighbours of the room of their record that their sphere touches, not in that room (see [the agent notes](agents/props-and-parked-cars.md#native-prop-and-inst-reference)), so the room under the mesh, which the other INST meshes get, is the wrong one. `Floors.covered` finds the rooms the box of the mesh covers (the one of its `.bnd`, if the city or common folder has it, which can be larger than the model), on a grid of points: the floors between the heights of the box, else the closest one below. `best_room` takes the neighbour of these rooms that leaves the least of the mesh out, with the game's own test (`touched_rooms`), then the one reaching the most rooms. The part gets it as its `block`, and the rooms the game places the mesh in as `placed_blocks` (the targets of the CPVS). A warning names the covered rooms left out, if more than 5% of the mesh is in them. Checks: `tools/_test_multiroom.py`.

## The BAI

The BAI is built as a model (`traffic/model.py`) before being written, from the roads and intersections as the processor exports them.

**Paths of a road** (`traffic/paths.py`). A BAI road has a right side (the lanes going from its end to its start) and a left side (the ones from its start to its end), each with its outer edge, curb (the inner edge of the sidewalk, or the outer edge without sidewalks), lanes (inner first), pedestrian path and cable car rail. Every polyline goes from the start to the end, with a point per section of the road. The right side of the BAI is the left one of the road in the program (the sections of the PSDL roads go from its left to its right), so its pedestrians are the ones of `disableLeftPedestrians`. The edges and curbs are vertices of the road mesh (`bai_sections`, the vertices of `get_road_sections_layout`), or, for a road without geometry (the `bai` type, `fields.geometryless`), its section vertices (`fields.sectionVertices`, `get_geometryless_bai_sections`: `v0` to `v6` as in the `psdl` type, without the 15 cm the road of a PSDL road with sidewalks is lower than them). The other paths are the ones drawn in the editor, the traffic lanes of the road type (`trafficLanes` in the core, named `traffic_<type>_<component>_<list>_<lane>` by the program), 1 cm below where they're drawn:

| Type | Path | Fallback |
|---|---|---|
| 1, 2 | Forward and backward lanes | Spread evenly between the curbs (or the curbs and the divider), with a warning |
| 0 | Pedestrians | Midway between the curb and the outer edge, with a warning if the road has sidewalks there |
| 3, 4 | Cable car rails (with `cableCarLine`) | At `cableCarOffset` from the centre, with a warning |

A path is used only when the number of paths matches and each has a point per section; the side of the pedestrian paths and rails is found from their position across the road. The editor's pedestrian paths are on the sidewalk surface, 7.5 cm higher than the stock files, which put the sidewalk centre midway between the curb at road level and the outer edge.

**Network** (`traffic/network.py`, `BaiNetworkBuilder.build`):

- **Forced bottom walls** (`forced_bottom`): the `rail_wall_bottom` component of a road (the underside, 1 m below it, as wide as the road and its walls) is drawn by the PSDL road tunnel only with walls on both sides (`rail_type` 2, both sides): with `rail_forceBottom` the editor draws it in the other cases too (without the thickness of a missing wall), and the exporter writes it as a PKG part (`VL`, in the room of the road, one per room of a road split into several: the triangles of its sections). Its triangles are the last submesh of the road mesh: the submeshes follow the texture slots in use, and its slot (`rail_texture5`) is the last one, used only by it; the material is checked against `rail_texture5`. A terrain patch with `forceBottom` (and a `bottomTexture`) has an underside (made by the geometry script of the patch type, `terrainPatches.geometry` in `lua/terrainPatches.lua`: the last submesh of its mesh, after the PSDL surface), exported the same way. These PKG parts have the property `unlit`: `PKGWriter` writes all their normals facing up, so that the game lights them as the top of the city (with their own normals, facing down, they came out black under the elevated roads, while the PSDL bottoms aren't). Writing them without normals (vertex format 0x102, as the hudmap PKG) left them black too, and the cloud shadows of the game spread over the screen from them: world meshes need normals. Normals facing up work in game, at any time of day.
- **Sections of a road** (`road_section_count`): the cap vertices of the components of a road (divider and wall ends) come after its sections in the mesh, so the count is the one of its section vertices (`sectionVertices`, `sectionVertexCount`) when it has them (from the vertex count without the 8 divider cap vertices otherwise). Counting the wall caps as a section made the editor lanes (one point per section) not match, and the BAI lanes were spread evenly instead.
- **Long roads** (`split_long_road`, more than `MAX_ROAD_SECTIONS` sections) are exported as several rooms, but stay a single BAI road: their record lists all the rooms (`rooms`), and a two-road intersection at one of their ends goes in the room at that end.
- **Seamless intersections** (two roads joined without a surface): roads with the same layout and the same section at the joint are a single BAI road through the rooms of all of them (a *chain*, `chains`); other ones get a two-road intersection in the room of one of the roads, where the vehicles never stop (rule 3).
- A chain becomes a BAI road only if it has a BAI intersection at both ends.
- A one-way chain goes the way of its traffic (`one_way_oriented`): its lanes are on the second side of the BAI road (start to end), as in the stock cities, because the game crashes on one-way roads with their lanes on the first side (see the agent notes). The BAI road may then go against the direction the roads were drawn in.
- **Roads and intersections without geometry** (`get_geometryless_road`, and the intersections whose roads are all without geometry, `fields.geometryless`) have no parts and no room of their own. `resolve_traffic_rooms` runs just before the network (also with `traffic_only`), once every room perimeter is known. It gives a road the rooms under the centres of its sections (`traffic/rooms.py`, `RoomFinder`, as the game finds the room of a position), and an intersection the room under its centre (its surface part is `None`). One over no room is left out with a warning, and so are the chains ending on it. An intersection in the room of another BAI intersection gets a warning, because the game finds the first one of a room. In a mixed intersection, the junctions (the `junction_1.N` rails) are between the roads of `fields.geometrySortOrder`, while `fields.sortOrder` lists all the roads for the BAI.
- **Roundabouts** (`ring_intersection`): a BAI intersection per sector, in the room of the sector, on the middle of the ring at the angle of its road (`sectors[k].node` of the script), joined by one-way ring roads in the direction of the traffic (`direction`: counterclockwise in the program's coordinates, clockwise with `driveOnLeft`), with lanes on arcs at `laneRadii`, the rooms of the two sectors, rule 3 at their end. The roads entering it get the rule of `entryRule` (first in, first out or never stop: not 2, always stop, where the cars wait forever, see the agent notes). Each ring road covers the arc of the corner between its two roads where the curb follows the ring (`algorithmData.corners[].arcAngles`, between the fillets; 4 m around the middle of a degenerate corner): the cars and the pedestrians cross the mouths of the roads and their fillets through the intersections, as at the corners of the other intersections. Its outer side has the sidewalk of the corner, with pedestrians, so that the pedestrians of the roads go on around the roundabout, unless the curb follows the ring for less than `ROUNDABOUT_RING_PED_MIN_LENGTH` (10 m, the sharp corners): there the pedestrians would circle, so the ring road has none (they turn back at the ends of the roads) and the export warns. Everything is concentric (the curb and the outer edge of the sidewalk at their radii at the middle of the corner), because the writer takes the frames of the sections from the middle between the outer edges, and there is a section every 6 degrees at most, because the writer takes a turn of 10 degrees between sections for a corner and moves the sidewalk points near it (`spread_corner_points`). The road ends of each node are sorted counterclockwise. A geometry-less road goes to the sector it points to.
- **Intersections with more than 11 roads** (the game crashes on them, see the agent notes) become a ring of smaller intersections in the same room, joined by two-way ring roads (`split_intersection`). The ring roads come after the other roads.
- The roads of an intersection are listed counterclockwise (`entries`: the generator orders them clockwise), each with the end of the BAI road on it; `BaiIntersection.position_of` gives the position of a road end in the list.
- **Traffic lights** placed by hand (the `startTrafficLight`/`endTrafficLight` objects of the roads) are attached to their road end (`attach_traffic_light`), the others are placed by the writer on the opposite road, as in the game.

**Writer** (`writers/bai_writer.py`): converts each road to the space of the writer, resamples its sections (`resampled_parameters`: a section 15 m from each end, sections 2 m around the sharp corners, at least 4), moves the pedestrian points near the corners back along the sides (`spread_corner_points`, for the way the game's pedestrians aim), writes the frames, distances, offsets and lane boundaries of each section as the stock files have them, the road ends, the intersections, then the roads near each room (culling, by bounding box or, with `bai_accurateCulling`, by distance).

The hudmap arrows of the one-way roads use the chains and the paths of the builder (`hudmap_export.get_arrows`).

## The CPVS

`writers/cpvs_writer.py` writes `city/<city>.cpvs`, the rooms visible from each room (format in the agent notes), under the `cpvs` flag, with the `FAST` or (`cpvs_accurate`) `ACCURATE` parameters. `CPVSGenerator` works on plain arrays (z up), so that `tools/cpvs_check.py --stock` can feed it a stock PSDL; `CPVSWriter.inputs` makes them from the scene:

- **Rooms**: `Scene.blocks`, in the order of the PSDL. Their **floors** (the flat triangles of the road, sidewalk, crosswalk, intersection, terrain and invisible surfaces) hold the viewpoints. Their **targets** are all their surfaces, their PKG meshes and the top of the box of their INST meshes (the `bounds` property that `get_mesh_instance` takes from the mesh dictionary). A room is visible if a target is.
- **Neighbours**: the rooms sharing a vertex (within 5 cm), always visible, as in the stock files.
- **Occluders**: the facade bounds (`FACB`) and the ground surfaces, solid below them, and the roofs, solid down to the ground. The objects are not occluders, and neither are the facades (`FAC`, `SLIVER`: their bounds stand for them).

The generator rasterizes the occluders as a height field: the highest occluder of each cell (4 m). The walls are sampled densely, the other triangles at the centres of the cells and along their edges. A cell is a **passage**, with no occluder (and so are the cells around it), when a floor at its centre is lower than a ground occluder there by more than 3 m (under a bridge, an overpass, terrain over a tunnel). The floors and the occluders are compared at the same points, so the edge of a raised block next to a street isn't a passage. The targets are the highest point of each room in cells of 8 m (if a lower point of a column is visible, the higher one is too), grouped by room and 64 m tile.

For each room, the viewpoints are points of its floors, by farthest point sampling (the first near the middle; points in a cell of an occluder only if there are no others), at each eye height. From each viewpoint, rays cast around it (`cast`) keep the running maximum of the elevation `(top - eye) / distance` of the cells they cross: the horizon. The steps are one cell long up to 128 cells, then twice as long every time the distance doubles, on grids of cells twice as large where each cell is the lowest of the four below it (it hides only what they all hide). A ray stops when no target can be above its horizon, or when it leaves the city. From a viewpoint inside an occluder (under a roof), the occluders the rays start in are left out. A group of targets is skipped when its highest point, at its nearest distance, is below the lowest horizon across it (`possibly_visible`). Otherwise each target is visible if its elevation is above the lower horizon of the two rays around it, before the cell of the target and the one before it.

Everything conservative goes towards more visible rooms: missed occluders, the passages, the lower of two rays, the min-pooled far grids.

## Errors

The exporter reports the problems with `Files/python/ExportReport.py` of the program, through `writers/report.py` (which prints them, and raises the errors without `ExportReport`).

- Every `Warning:` is a warning of the report, with the element when its name is known (`original_name` of the parts, without the `[rail]`-like suffix: `report.element_name`).
- `JsonProcessor.guarded_element` exports each road, intersection, terrain patch, building line, polygonal building, mesh instance and prop placer on its own: one that fails is reported and left out, with what it had added (its parts and its BAI records).
- The PSDL writer warns about a room where a car would gather more collision polygons than the game holds (`check_collision_density`, the estimate of `writers/psdl_collision.py`, see the engine limits in the agent notes).
- The PSDL writer writes a room that fails (e.g. a perimeter error) empty, so that the other rooms keep their index, and goes on.
- Each file is written even if one before it failed (`report.guarded`), and the export fails at the end if there were errors.

## Checks

- `tools/bai_pedestrian_walk.py`: the pedestrians walking each sidewalk of a BAI after the game's rules (approximate), listing the ones that circle or stray from the path.
- `tools/psdl_check.py` (perimeter spikes and slits, prop-room texture indices, collision density with `writers/psdl_collision.py`), `tools/bai_check.py` (`--lint`: the conventions of the stock files; `--derive`: the values computed again from the splines), `tools/decal_check.py`, `tools/cpvs_check.py` (the layout against the PSDL, self and neighbours visible; `--compare`; `--stock`: the generator on a stock PSDL against its CPVS): check the game files.
- `tools/_test_*.py`: short synthetic checks of the writers and of the files written from the JSON (`python <file>` with the program's Python).
- The fast loop and the equivalence checks are in the agent notes ([Exporter workflow and engine limits](agents/exporting.md)).

## Roundabouts

The `roundabout` intersection type is generated by the core's Lua script (`lua/roundabout.lua`, the `roundabout` algorithm of `intersectionAlgorithms.json`, see the builder's wiki `Core-Intersections`, "Generation algorithms"), whose `export` table is `fields.algorithmData`: the centre, the ring (`islandRadius`, `outerRadius`, `laneRadii`, `lanes`, `direction`), `entryRule` and the `sectors`. A sector is the part of the roundabout around one road with geometry, between radial cuts at the middle of the ring arcs of its two corners (the cut vertices are computed once, so the neighbouring sectors share them exactly): `road` (index in `roads`, from 1), `angle` (atan2(z, x) of the road), `node`, `surface` (`vertices`, `triangles`), `sidewalks` (the halves of the two corners, 4 vertices per section as the `intersectionSidewalk` component), `crosswalk` (`corners`, `texture`) and `island` (`curb`, a sidewalk strip around it toward the centre, and `top`, a pie slice). `roundabout.get_roundabout_intersection` writes each sector as a room: `IS` (the surface, road texture), `SW` (the sidewalks and the island curb, through `JsonProcessor.get_intersection_sidewalk`, which the junction sidewalks use too, so they are `ROADS` with `fixSidewalksUV`), `CW` and `BLOCK` (the island top, `texture3`, or the sidewalk texture without one). The mesh of the editor (`partsInfo` `sector<k>.<piece>`) is not read. `exportToPKG` is ignored with a warning.

`JsonProcessor.is_point_inside_polygon` (the room lookups of `find_block` and `traffic/rooms.py`) counts an edge only when it spans the height of the point (one end above it, the other at or below): until 2026-11-21 a ray through a vertex counted it once also where the polygon only touched the ray, so a point level with the shared centre of the island sectors was found in the wrong room.

**Opponents:** the game follows a road only between two consecutive waypoints joined by it (see the agent notes on the races), so `expand_waypoints` replaces a waypoint on a roundabout (within its outer radius, not the finish) with the nodes of the sectors from the one of the road the opponent arrives from to the one of the road it leaves on, in the direction of the traffic (all around when they're the same). The OPP files (`race_elements.opponents`) and the check of the routes (`race_elements.check_opponents`) use the same list.

Checks: `tools/_test_roundabout.py` on the export of the `roundabouts` API focus (`KM2_ROUNDABOUT_JSON`).
