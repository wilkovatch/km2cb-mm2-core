using System;
using System.Collections.Generic;
using System.IO;
using System.Linq;
using System.Threading.Tasks;
using Godot;
using Newtonsoft.Json.Linq;
using GO = GameEngine.GameObject;

namespace Api {
    public partial class ApiSelfTest {
        //the roundabout intersections (the intersection type with the roundabout generation algorithm of the core,
        //lua/roundabout.lua): the roads pushed out to the ring, one sector of parts per road, the anchor lines joined to
        //the ones of the roads, the type changed back and forth (with undo), the export data and the exporter (a room and
        //a BAI intersection per sector, a one-way ring)
        async Task Roundabouts() {
            Log("roundabouts");
            object End(int road, string end = "end") => new { roadEnd = new { road, end } };
            //a two-lane road with sidewalks (16 m, the road 11 m)
            async Task<int> NewRoad(object[] points) {
                var road = (await Call("roads.create", new { type = "psdl", points })).Value<int>();
                await Call("state.setParam", new { @ref = road, name = "totalWidth", value = 16.0 });
                await Call("state.setParam", new { @ref = road, name = "roadWidth", value = 11.0 });
                return road;
            }
            //how high the island curb of the first sector rises
            float? IslandRise(Intersection i) {
                var k = i.generator.partsInfo.IndexOf("sector0.islandCurb");
                if (k < 0) return null;
                //the submeshes share the vertices: those of its triangles
                var arrays = i.generator.m.SurfaceGetArrays(k);
                var all = (Vector3[])arrays[(int)Mesh.ArrayType.Vertex];
                var ys = ((int[])arrays[(int)Mesh.ArrayType.Index]).Select(j => all[j].Y).ToList();
                return ys.Max() - ys.Min();
            }
            int Count(Intersection i, string piece) => i.generator.partsInfo.Count(p => p.StartsWith("sector") && p.EndsWith("." + piece));
            //the arrays of the n-th submesh of a part
            Godot.Collections.Array Part(Intersection i, string part, int n = 0) {
                var k = Enumerable.Range(0, i.generator.partsInfo.Count).Where(j => i.generator.partsInfo[j] == part).Skip(n).DefaultIfEmpty(-1).First();
                return k < 0 ? null : i.generator.m.SurfaceGetArrays(k);
            }
            //the sector k of the export data of the script (its sidewalks and island curb have 4 vertices per section, in
            //order, unlike the submeshes)
            JToken Sector(Intersection i, int k) => JToken.FromObject(i.generator.algorithmExport)["sectors"][k];
            List<Vector3> Vecs(JToken list) => list.Select(p => new Vector3(p[0].Value<float>(), p[1].Value<float>(), p[2].Value<float>())).ToList();
            //the outer radius of the ring sized as the default intersections (the corners where the edges of the roads meet,
            //16 m wide, at least the ring, 8 m, plus 2 m), plus the size increase
            float Ro(Intersection i) => Mathf.Max(10, i.baseSizes.Max(b => Mathf.Sqrt(b * b + 64))) + i.state.Float("sizeIncrease");
            //the inner edge of each crosswalk is where the curbs leave the road: sqrt((ro + rf)^2 - (hw + rf)^2), entry
            //radius 8 m (the size increase is not added to the road ends)
            bool SizesOk(Intersection i) => i.roads.Select((road, k) => {
                var hw = road.GetStandardFloat("roadWidth") / 2;
                var xc = Mathf.Sqrt(Mathf.Pow(Ro(i) + 8, 2) - Mathf.Pow(hw + 8, 2));
                return Mathf.Abs(i.sizes[k] - road.GetCrosswalkSize(i) - Mathf.Max(xc, i.baseSizes[k])) < 0.01f;
            }).All(b => b);

            //four roads meeting at a cross, then the roundabout type
            const float cx = 300, cz = -300;
            var r1 = await NewRoad(new[] { Pos(cx - 120, cz), Pos(cx, cz) });
            var r2 = await NewRoad(new object[] { End(r1), Pos(cx + 120, cz) });
            var id = (await Derived(r1))["endIntersection"].Value<int>();
            var r3 = await NewRoad(new object[] { new { intersection = id }, Pos(cx + 10, cz + 120) });
            var r4 = await NewRoad(new object[] { new { intersection = id }, Pos(cx - 10, cz - 120) });
            //the far ends joined (the BAI has only the roads with an intersection at both ends)
            var c1 = await NewRoad(new object[] { End(r1, "start"), Pos(cx - 120, cz - 120), End(r4) });
            var c2 = await NewRoad(new object[] { End(r2), Pos(cx + 120, cz + 120), End(r3) });
            await Call("city.flush");
            var intersection = (Intersection)History.UndoManager.GetAliveElement(id);
            var defaultParts = intersection.generator.partsInfo.ToList();
            var defaultSizes = intersection.sizes.ToList();
            await Call("city.flush");
            Check("the cross has the parts of the default algorithm", defaultParts.Contains("terrain") && (string)(await Derived(id))["algorithm"] == "default");

            await CheckUndo("intersection type changed to roundabout", () => Call("state.setType", new { @ref = id, type = "roundabout" }));
            await Call("city.flush");
            Check("its algorithm is the roundabout one", intersection.generator.curType?.algorithm?.name == "roundabout" && (string)(await Derived(id))["algorithm"] == "roundabout");
            Check("a sector per road (surface, two sidewalk halves, crosswalk, island curb and top): " + string.Join(", ", intersection.generator.partsInfo.Distinct()),
                Count(intersection, "surface") == 4 && Count(intersection, "sidewalk") == 8 && Count(intersection, "crosswalk") == 4
                && Count(intersection, "islandCurb") == 4 && Count(intersection, "islandTop") == 4 && !intersection.generator.partsInfo.Contains("terrain"));
            Check("the mesh has a submesh per part", intersection.generator.m.GetSurfaceCount() == intersection.generator.partsInfo.Count);
            Check("the ring is sized from the roads, which end out of it (radius " + Ro(intersection).ToString("0.0") + ", sizes "
                + string.Join(", ", intersection.sizes.Select(s => s.ToString("0.0"))) + ", before " + string.Join(", ", defaultSizes.Select(s => s.ToString("0.0"))) + ")",
                SizesOk(intersection) && intersection.sizes.Zip(defaultSizes).All(p => p.First > p.Second));
            Check("the roads were rebuilt with their new ends", intersection.roads.All(road => road.generator.m.GetSurfaceCount() > 0));
            var anchors = intersection.anchorManager;
            Check("a corner anchor line per sidewalk, joined to the anchors of the roads at both ends",
                intersection.generator.sidewalks.Count == 4 && Enumerable.Range(0, 4).All(i => anchors.startAnchors[i].prev != null && anchors.endAnchors[i].next != null));
            Check("the sidewalks are listed with their outlines", intersection.generator.sidewalks.All(s => s.outline.Count >= 6));
            Check("an intersection of the roundabout can be picked on its ring",
                GameEngine.Raycast.DoPickRaycast(intersection.geo, new Vector3(cx + 12, 30, cz), Vector3.Down, out var hit, 60, 1 << 7)
                && ElementPlacer.ReferencePicker.ElementOf(hit.collider) == intersection);

            //the parameters rebuild it
            var roundSizes = intersection.sizes.ToList();
            await Call("state.setBuiltin", new { @ref = id, name = "sizeIncrease", value = 4.0 });
            await Call("city.flush");
            Check("the size increase enlarges the ring, the roads only as far as the curbs need (" + string.Join(", ", intersection.sizes.Select(s => s.ToString("0.0"))) + ")",
                SizesOk(intersection) && intersection.sizes.Zip(roundSizes).All(p => p.First > p.Second));
            await Call("state.setBuiltin", new { @ref = id, name = "sizeIncrease", value = 0.0 });
            await Call("state.setParam", new { @ref = id, name = "islandSegments", value = 8 });
            await Call("city.flush");
            Check("the island has its segments, split between the sectors (2 each of 8)",
                Enumerable.Range(0, 4).All(k => Sector(intersection, k)["island"]["curb"].Count() == 3 * 4));
            await Call("state.setParam", new { @ref = id, name = "islandSegments", value = 32 });
            await Call("state.setParam", new { @ref = id, name = "islandRimWidth", value = 0.0 });
            await Call("city.flush");
            Check("an island without rim has no top part", Count(intersection, "islandTop") == 0 && Count(intersection, "islandCurb") == 4);
            await Call("state.setParam", new { @ref = id, name = "islandRimWidth", value = 1.0 });
            await Call("city.flush");
            Check("the island is as high as the sidewalks of the game (15 cm above the ring)", IslandRise(intersection) is float rise && Mathf.Abs(rise - 0.15f) < 0.01f);

            //the segments of the sidewalks: those of the intersection, or the overrides of the sidewalks
            string Segments(Intersection i) => string.Join(", ", i.generator.sidewalks.Select(s => s.innerSegments + "/" + s.outerSegments + (s.outerSkipsCrosswalks ? " skip" : "") + (s.overridden ? " *" : "")));
            await Call("state.setBuiltin", new { @ref = id, name = "sidewalkSegments", value = 6 });
            await Call("state.setBuiltin", new { @ref = id, name = "sidewalkOuterSegments", value = 0 });
            await Call("city.flush");
            var sidewalkSections = intersection.generator.sidewalks.Select(s => s.sections).ToList();
            Check("the sidewalks have the segments of the intersection (" + Segments(intersection) + ")",
                intersection.generator.sidewalks.All(s => s.innerSegments == 6 && s.outerSegments == 6 && s.sidesMatch));
            await Call("state.setBuiltin", new { @ref = id, name = "sidewalkSegments", value = 12 });
            await Call("city.flush");
            Check("more segments make more sections (" + Segments(intersection) + ")",
                intersection.generator.sidewalks.Select(s => s.sections).Zip(sidewalkSections).All(p => p.First > p.Second));
            await Call("state.setBuiltin", new { @ref = id, name = "sidewalkOuterSegments", value = 3 });
            await Call("city.flush");
            Check("the outer side has its own segments (" + Segments(intersection) + ")",
                intersection.generator.sidewalks.All(s => s.innerSegments == 12 && s.outerSegments == 3 && !s.sidesMatch) && Count(intersection, "sidewalk") == 8);
            //a single outer segment: a straight line (skipping the crosswalks, from road end to road end), with the vertex of
            //the cut on it
            await Call("state.setBuiltin", new { @ref = id, name = "sidewalkOuterSegments", value = 1 });
            await Call("state.setBuiltin", new { @ref = id, name = "sidewalkOuterSkipsCrosswalks", value = true });
            await Call("city.flush");
            List<Vector3> Outers(JToken sidewalk) {
                var res = new List<Vector3>();
                var vs = Vecs(sidewalk);
                for (int k = 3; k < vs.Count; k += 4) {
                    if (res.Count == 0 || (res[^1] - vs[k]).Length() > 0.01f) res.Add(vs[k]);
                }
                return res;
            }
            //the first corner: its first half in sector 0, its second one in sector 1
            var chord = Outers(Sector(intersection, 0)["sidewalks"][1]).Concat(Outers(Sector(intersection, 1)["sidewalks"][0])).ToList();
            chord = chord.Where((p, k) => k == 0 || (p - chord[k - 1]).Length() > 0.01f).ToList();
            float OffChord(Vector3 p, Vector3 a, Vector3 b) {
                var d = new Vector2(b.X - a.X, b.Z - a.Z).Normalized();
                var e = new Vector2(p.X - a.X, p.Z - a.Z);
                return Mathf.Abs(d.X * e.Y - d.Y * e.X);
            }
            Check("a single outer segment is straight, with the vertex of the cut on it (" + Segments(intersection) + ", " + chord.Count + " outer points)",
                intersection.generator.sidewalks.All(s => s.outerSegments == 1 && s.outerSkipsCrosswalks) && chord.Count == 3 && OffChord(chord[1], chord[0], chord[2]) < 0.02f);
            await Call("state.setBuiltin", new { @ref = id, name = "sidewalkOuterSkipsCrosswalks", value = false });
            await Call("city.flush");
            Check("also without skipping the crosswalks (" + Segments(intersection) + ")", intersection.generator.sidewalks.All(s => s.outerSegments == 1 && !s.outerSkipsCrosswalks));
            await Call("state.setBuiltin", new { @ref = id, name = "sidewalkOuterSegments", value = 3 });
            await Call("city.flush");
            //the road-style UVs: V 1 on the curb, 0 on the outer edge, U along the sidewalk
            bool RoadStyle(Godot.Collections.Array arrays) {
                //the submeshes share the vertices: those of its triangles
                var all = (Vector2[])arrays[(int)Mesh.ArrayType.TexUV];
                var uvs = ((int[])arrays[(int)Mesh.ArrayType.Index]).Select(k => all[k]).ToList();
                return uvs.All(uv => uv.Y == 0 || uv.Y == 1) && uvs.Max(uv => uv.X) > 0.5f;
            }
            Check("the sidewalks have the UVs of the surfaces", !RoadStyle(Part(intersection, "sector0.sidewalk")));
            await Call("state.setParam", new { @ref = id, name = "fixSidewalksUV", value = true });
            await Call("city.flush");
            Check("and road-style UVs with Road-style sidewalks UV", RoadStyle(Part(intersection, "sector0.sidewalk")) && RoadStyle(Part(intersection, "sector1.sidewalk", 1))
                && RoadStyle(Part(intersection, "sector0.islandCurb")));
            await Call("state.setParam", new { @ref = id, name = "fixSidewalksUV", value = false });
            await Call("city.flush");
            var firstRoadElement = intersection.roads[intersection.generator.sidewalks[0].road];
            var firstRoad = new[] { r1, r2, r3, r4 }.First(r => History.UndoManager.GetAliveElement(r) == firstRoadElement);
            await CheckUndo("a sidewalk with its own segments", () => Call("intersections.setSidewalkOverride", new { intersection = id, road = firstRoad, innerSegments = 4, outerSegments = 0, outerSkipsCrosswalks = true }));
            await Call("city.flush");
            var overridden = intersection.generator.sidewalks[0];
            Check("the overridden sidewalk has its own segments, the others those of the intersection (" + Segments(intersection) + ")",
                overridden.overridden && overridden.innerSegments == 4 && overridden.outerSegments == 4 && overridden.outerSkipsCrosswalks
                && intersection.generator.sidewalks.Skip(1).All(s => !s.overridden && s.innerSegments == 12 && s.outerSegments == 3));
            await Call("intersections.setSidewalkOverride", new { intersection = id, road = firstRoad, clear = true });
            await Call("state.setBuiltin", new { @ref = id, name = "sidewalkSegments", value = 1 });
            await Call("state.setBuiltin", new { @ref = id, name = "sidewalkOuterSegments", value = 0 });
            await Call("city.flush");
            Check("a curve has at least 2 segments, one on each side of its cut (" + Segments(intersection) + ")",
                intersection.generator.sidewalks.All(s => s.innerSegments == 2 && !s.overridden) && Count(intersection, "sidewalk") == 8);
            await Call("state.setBuiltin", new { @ref = id, name = "sidewalkSegments", value = 10 });
            await Call("city.flush");

            //back to the default type
            await Call("state.setType", new { @ref = id, type = "psdl" });
            await Call("city.flush");
            Check("changed back to psdl it has the parts and sizes of the default algorithm again", intersection.generator.partsInfo.SequenceEqual(defaultParts)
                && intersection.sizes.Zip(defaultSizes).All(p => Mathf.Abs(p.First - p.Second) < 0.001f));
            await Call("state.setType", new { @ref = id, type = "roundabout" });
            await Call("city.flush");

            //three roads, two of them close: the fillets of their corner shrink, nothing breaks
            const float tx = 300, tz = -700;
            var t1 = await NewRoad(new[] { Pos(tx - 120, tz), Pos(tx, tz) });
            var t2 = await NewRoad(new object[] { End(t1), Pos(tx + 120, tz + 30) });
            var tid = (await Derived(t1))["endIntersection"].Value<int>();
            var t3 = await NewRoad(new object[] { new { intersection = tid }, Pos(tx + 120, tz - 30) });
            var c3 = await NewRoad(new object[] { End(t2), Pos(tx + 200, tz), End(t3) });
            var c4 = await NewRoad(new object[] { End(t1, "start"), Pos(tx - 120, tz + 100), Pos(tx + 220, tz + 100), End(c3, "start") });
            await Call("state.setType", new { @ref = tid, type = "roundabout" });
            await Call("city.flush");
            var three = (Intersection)History.UndoManager.GetAliveElement(tid);
            Check("a roundabout of three roads, two of them 28 degrees apart, has three sectors", Count(three, "surface") == 3 && Count(three, "islandCurb") == 3);
            //two roads: still a roundabout (two sectors)
            var u1 = await NewRoad(new[] { Pos(700, -300), Pos(800, -300) });
            var u2 = await NewRoad(new object[] { End(u1), Pos(800, -200) });
            var uid = (await Derived(u1))["endIntersection"].Value<int>();
            var c5 = await NewRoad(new object[] { End(u2), Pos(700, -200), End(u1, "start") });
            await Call("state.setType", new { @ref = uid, type = "roundabout" });
            await Call("city.flush");
            var two = (Intersection)History.UndoManager.GetAliveElement(uid);
            Check("a roundabout of two roads has two sectors", Count(two, "surface") == 2);

            if (DisplayServer.GetName() != "headless") {
                await Call("view.render", new { camera = "top", bounds = new[] { cx - 45, cz - 45, cx + 45, cz + 45 }, width = 800, height = 800,
                    layers = new[] { "terrain", "geometry", "helpers" }, path = Path.Combine(folder, "..", "roundabout.png") });
                await Call("view.render", new { camera = "top", bounds = new[] { cx - 45, cz - 45, cx + 45, cz + 45 }, width = 800, height = 800,
                    wireframe = true, path = Path.Combine(folder, "..", "roundabout_wireframe.png") });
                await Call("view.render", new { camera = "custom", position = V(cx + 30, 14, cz - 34), target = V(cx, 0, cz), width = 800, height = 600,
                    path = Path.Combine(folder, "..", "roundabout_orbit.png") });
                await Call("view.render", new { camera = "top", bounds = new[] { tx - 45, tz - 45, tx + 45, tz + 45 }, width = 800, height = 800,
                    layers = new[] { "terrain", "geometry", "helpers" }, path = Path.Combine(folder, "..", "roundabout_three.png") });
                await Call("view.render", new { camera = "top", bounds = new[] { 755f, -345f, 845f, -255f }, width = 800, height = 800,
                    layers = new[] { "terrain", "geometry", "helpers" }, path = Path.Combine(folder, "..", "roundabout_two.png") });
            }

            //the export: the algorithm and its data
            var jsonPath = Path.Combine(folder, "..", "roundabout_export.json");
            await Call("city.exportJson", new { path = jsonPath });
            var json = JObject.Parse(File.ReadAllText(jsonPath));
            var fields = json["intersections"].First(i => i["data"]["name"].Value<string>() == GO.GetName(intersection.geo))["data"]["fields"];
            Check("the export has the algorithm of the intersection and its data, a sector per road", fields["algorithm"]?.Value<string>() == "roundabout"
                && (fields["algorithmData"]?["sectors"] as JArray)?.Count == 4);
            var other = json["intersections"].Where(i => i["data"]["fields"]["algorithm"]?.Value<string>() == "default").ToList();
            Check("and the default one for the others", other.All(i => i["data"]["fields"]["algorithmData"] == null));

            //the exporter (dry export): no errors from the roundabouts
            var res = await Call("city.validate");
            var items = ((JArray)res["items"]).OfType<JObject>().ToList();
            var names = new HashSet<string>(new[] { intersection, three, two }.Select(i => GO.GetName(i.geo)));
            foreach (var item in items) Log("     " + item["level"] + ": " + item["element"]?["name"] + ": " + item["message"]);
            Check("the export has no errors on the roundabouts", !items.Any(i => i["level"]?.Value<string>() == "error" && names.Contains(i["element"]?["name"]?.Value<string>() ?? "")));

            //the exporter itself: a room and a BAI intersection per sector, the one-way ring
            var python = Path.Combine(PathHelper.BasePath(), "python", "python.exe");
            var tool = Path.Combine(PathHelper.BasePath(), "Files", "cores", "MidtownMadness2", "exporters", "psdl", "tools", "_test_roundabout.py");
            if (!File.Exists(python)) {
                Log("     no bundled Python: the exporter check is skipped");
            } else {
                var info = new System.Diagnostics.ProcessStartInfo(python, "-I \"" + tool + "\"") {
                    RedirectStandardOutput = true, RedirectStandardError = true, UseShellExecute = false, CreateNoWindow = true
                };
                info.Environment["KM2_ROUNDABOUT_JSON"] = Path.GetFullPath(jsonPath);
                using var process = System.Diagnostics.Process.Start(info);
                var output = process.StandardOutput.ReadToEndAsync();
                var errors = process.StandardError.ReadToEndAsync();
                await Task.Run(() => process.WaitForExit());
                Log("     " + (await output).Trim() + (await errors).Trim());
                Check("the exporter writes a room and a BAI intersection per sector, joined by a one-way ring", process.ExitCode == 0);
            }

            foreach (var road in new[] { r1, r2, r3, r4, t1, t2, t3, u1, u2, c1, c2, c3, c4, c5 }) {
                if (History.UndoManager.GetAliveElement(road) != null) await Call("roads.delete", new { road });
            }
        }
    }
}
