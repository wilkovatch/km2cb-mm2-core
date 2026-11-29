using System.Collections.Generic;
using System.Linq;
using System.Threading.Tasks;
using Godot;
using Newtonsoft.Json.Linq;
using GO = GameEngine.GameObject;
using GS = GameEngine.Scriptable;

namespace Api {
    public partial class ApiSelfTest {
        //Copy and paste (Operations.Prefabs): what a prefab captures and cuts, its elements placed with their links between
        //them (road ends, anchors, shared points, references), moved and rotated, with the numbered names continued; then
        //elements.duplicate, the errors, and the copy and paste of the editor
        async Task Prefabs() {
            T Element<T>(int id) where T : class => History.UndoManager.GetAliveElement(id) as T;
            bool NearXZ(Vector3 a, Vector3 b) => Mathf.Abs(a.X - b.X) < 0.05f && Mathf.Abs(a.Z - b.Z) < 0.05f;
            Vector3 Vec(JToken t) => t.ToObject<States.SerializableVector3>().GetVector();

            // The fixture: a junction of three roads (one going on to a road left out), a patch on an anchor of a road,
            // a building line, and a rail on the patch (its room references the patch)
            var a = (await Call("roads.create", new { points = new[] { Pos(300, 600), Pos(400, 600) } })).Value<int>();
            var b = (await Call("roads.create", new { points = new object[] { new { roadEnd = new { road = a, end = "end" } }, Pos(500, 600) } })).Value<int>();
            var junction = CityApi.IdOf(Element<Road>(a).endIntersection);
            var c = (await Call("roads.create", new { points = new object[] { Pos(400, 700), new { intersection = junction } } })).Value<int>();
            var outside = (await Call("roads.create", new { points = new object[] { new { roadEnd = new { road = b, end = "end" } }, Pos(600, 650) } })).Value<int>();
            var created = await Call("patches.create", new {
                perimeter = new object[] { new { anchor = new { of = a, index = 0 } }, Pos(380, 540), Pos(320, 540), Pos(310, 570) }, details = true
            });
            var patch = created["id"].Value<int>();
            var patchPoints = created["points"].Select(x => x.Value<int>()).ToList();
            var line = (await Call("lines.create", new { points = new[] { Pos(300, 660), Pos(340, 660), Pos(370, 660) } })).Value<int>();
            var rail = (await Call("customElement.create", new { type = "rail", name = "Prefab rail",
                points = new { spline = new object[] { new { terrainPoint = patchPoints[1] }, new { terrainPoint = patchPoints[3] } } } })).Value<int>();
            await Call("city.flush");
            int RoomOf(int element) => Element<CustomElement>(element)?.state.State("room")?.Int("id", -1) ?? -1;
            Check("prefab fixture: the patch point is on an anchor of road A, the rail room is the patch",
                Element<TerrainPoint>(patchPoints[0])?.anchor is TerrainAnchor && RoomOf(rail) == patch);

            // Capture
            var prefab = (JObject)await Call("prefab.capture", new { elements = new[] { a, b, c, patch, line, rail } });
            var city = prefab["city"];
            Check("the prefab has the three roads, the junction whose roads are all in it, the patch, the line and the rail ("
                + Len(city["roads"]) + ", " + Len(city["intersections"]) + ", " + Len(city["terrainPatches"]) + ", " + Len(city["buildingLines"]) + ", " + Len(city["customElements"]) + ")",
                Len(city["roads"]) == 3 && Len(city["intersections"]) == 1 && Len(city["terrainPatches"]) == 1 && Len(city["buildingLines"]) == 1 && Len(city["customElements"]) == 1);
            Check("the intersection with a road left out is left out, the end of road B on it is the only link cut (" + prefab["cutLinks"] + ")",
                prefab["cutLinks"].Value<int>() == 1 && city["roads"][1]["endIntersectionId"].Value<int>() == -1);
            Check("the references are indices in the arrays of the prefab: the junction ends road A, a patch point is on an anchor of road A",
                city["roads"][0]["endIntersectionId"].Value<int>() == 0
                && city["terrainPoints"].Any(p => (p["elementType"].Type == JTokenType.Integer ? p["elementType"].Value<int>() == (int)IO.SavedCity.LinkElementType.Road
                    : p["elementType"].Value<string>() == "Road") && p["elementId"].Value<int>() == 0));
            Check("the prefab is for this core, with its footprint", prefab["core"].Value<string>() == "MidtownMadness2" && Len(prefab["outlines"]) >= 5
                && Vec(prefab["size"]).X > 190);
            var single = (JObject)await Call("prefab.capture", new { elements = new[] { a } });
            Check("a road alone: no intersection, its end on the junction is cut", Len(single["city"]["roads"]) == 1 && Len(single["city"]["intersections"]) == 0
                && single["cutLinks"].Value<int>() == 1);
            var railOnly = (JObject)await Call("prefab.capture", new { elements = new[] { rail } });
            Check("a rail alone keeps its points, its room reference is cut", Len(railOnly["city"]["customElements"]) == 1 && Len(railOnly["city"]["terrainPoints"]) == 2
                && railOnly["cutLinks"].Value<int>() == 1);
            await Expect("a terrain point is not an element to capture", "invalid_operation", "prefab.capture", new { elements = new[] { patchPoints[1] } });

            // Placing
            var pivot = Vec(prefab["pivot"]);
            var target = pivot + new Vector3(0, 0, -400);
            var originalA = Element<Road>(a).points.Select(p => GO.GetPosition(p)).ToList();
            var originalNames = new[] { a, b, c }.Select(r => GO.GetName(Element<Road>(r))).ToList();
            List<int> placed = null;
            await CheckUndo("prefab placed", async () => placed = (await Call("prefab.place", new { prefab, position = V(target.X, target.Y, target.Z), rotation = 90 })).ToObject<List<int>>());
            Check("the placed elements are returned in the order of the prefab (" + string.Join(", ", placed) + ")", placed.Count == 7
                && Element<Road>(placed[0]) != null && Element<Intersection>(placed[3]) != null && Element<TerrainPatch>(placed[4]) != null
                && Element<BuildingLine>(placed[5]) != null && Element<CustomElement>(placed[6]) != null);
            if (placed.Count == 7) {
                var newA = Element<Road>(placed[0]);
                var newB = Element<Road>(placed[1]);
                var newJunction = Element<Intersection>(placed[3]);
                var newPatch = Element<TerrainPatch>(placed[4]);
                var newRail = Element<CustomElement>(placed[6]);
                Check("the copies of the roads end on the copy of the junction", newA.endIntersection == newJunction && newJunction.roads.Count == 3
                    && newJunction.roads.TrueForAll(r => placed.Contains(CityApi.IdOf(r))));
                Check("the end cut is free", newB.endIntersection == null);
                var anchored = newPatch.GetPerimeterPointsComponents()[0];
                var anchorRoad = anchored.anchor is TerrainAnchor ta ? GS.Cast<Road>(GO.GetParent(ta.GetObject())) : null;
                Check("the patch point is on an anchor of the copy of road A", anchorRoad == newA);
                Check("the rail room is the copy of the patch, its points are the points of the copy", RoomOf(placed[6]) == placed[4]
                    && newRail.GetAllPoints().TrueForAll(p => newPatch.GetPerimeterPointsComponents().Contains(p)));
                var rotation = Operations.GroupTransform.Yaw(90);
                Check("the copy is rotated around the pivot and moved to the position", newA.points.Count == originalA.Count
                    && Enumerable.Range(0, originalA.Count).All(i => NearXZ(GO.GetPosition(newA.points[i]), target + rotation * (originalA[i] - pivot))));
                Check("the numbered names continue the numbers of the city", new[] { placed[0], placed[1], placed[2] }.All(id => !originalNames.Contains(GO.GetName(Element<Road>(id))))
                    && new[] { placed[0], placed[1], placed[2] }.Select(id => GO.GetName(Element<Road>(id))).Distinct().Count() == 3);
                Check("the originals are left as they were", Element<Road>(a).endIntersection == Element<Intersection>(junction) && Element<Road>(b).endIntersection != null
                    && Enumerable.Range(0, originalA.Count).All(i => NearXZ(GO.GetPosition(Element<Road>(a).points[i]), originalA[i])) && RoomOf(rail) == patch);
            }

            // Duplicate
            var linePoints = Element<BuildingLine>(line).GetPointsComponents().Select(p => p.GetPoint()).ToList();
            List<int> copies = null;
            await CheckUndo("elements duplicated", async () => copies = (await Call("elements.duplicate", new { elements = new[] { line }, offset = V(0, 0, 50) })).ToObject<List<int>>());
            var copyPoints = copies.Count == 1 ? Element<BuildingLine>(copies[0])?.GetPointsComponents() : null;
            Check("the duplicate is moved by the offset, with points of its own", copyPoints != null && copyPoints.Count == linePoints.Count
                && Enumerable.Range(0, linePoints.Count).All(i => NearXZ(copyPoints[i].GetPoint(), linePoints[i] + new Vector3(0, 0, 50)))
                && !copyPoints.Any(p => Element<BuildingLine>(line).GetPointsComponents().Contains(p)));

            // Errors
            var other = (JObject)prefab.DeepClone();
            other["core"] = "Atlantis";
            await Expect("a prefab of another core", "invalid_operation", "prefab.place", new { prefab = other, position = V(0, 0, 0) });
            var newer = (JObject)prefab.DeepClone();
            newer["coreFeatureVersion"] = prefab["coreFeatureVersion"].Value<int>() + 1;
            await Expect("a prefab of a newer core", "invalid_operation", "prefab.place", new { prefab = newer, position = V(0, 0, 0) });
            var empty = (JObject)prefab.DeepClone();
            empty["city"] = new JObject();
            await Expect("an empty prefab", "invalid_operation", "prefab.place", new { prefab = empty, position = V(0, 0, 0) });

            // The editor: Copy with the multiple selection, Paste with the placer
            var flags = System.Reflection.BindingFlags.NonPublic | System.Reflection.BindingFlags.Instance;
            History.UndoManager.Record("select multiple", () => CallBuilder<object>("OpenMultiSelection"));
            await Frames(2);
            builder.multiSelector.SetSelection(new object[] { Element<BuildingLine>(line), Element<TerrainPatch>(patch) });
            builder.CopySelection();
            Check("Edit->Copy copies the multiple selection", builder.clipboard != null && builder.clipboard.ElementCount == 2);
            History.UndoManager.Record("paste", builder.Paste);
            await Frames(2);
            Check("Edit->Paste starts the placement, closing the multiple selection", builder.prefabPlacer.IsActive() && !builder.multiSelector.IsActive());
            typeof(ElementPlacer.PrefabPlacer).GetMethod("UpdateFootprint", flags).Invoke(builder.prefabPlacer, new object[] { pivot + new Vector3(0, 0, 300) });
            var footprintLines = (List<GameEngine.LineRenderer>)typeof(ElementPlacer.PrefabPlacer).GetField("lines", flags).GetValue(builder.prefabPlacer);
            Check("the footprint shows the bounds, the front arrow and the outlines of the patch and the line (" + footprintLines.Count(l => l.enabled) + " lines)",
                footprintLines.Count(l => l.enabled) == 3 + builder.clipboard.outlines.Count && builder.clipboard.outlines.Count == 2);
            History.UndoManager.Record("escape", builder.prefabPlacer.Stop);
            Check("Escape ends the placement", !builder.prefabPlacer.IsActive());
            History.UndoManager.Record("paste", builder.Paste);
            await Frames(2);
            await Call("city.flush");
            var linesBefore = (await Call("elements.list", new { kind = "buildingLine" })).Count();
            History.UndoManager.Record("PrefabPlacer", () => typeof(ElementPlacer.PrefabPlacer).GetMethod("Place", flags).Invoke(builder.prefabPlacer, new object[] { pivot + new Vector3(0, 0, 300) }));
            await Frames(2);
            await Call("city.flush");
            Check("a placement adds the copies, which become the multiple selection", (await Call("elements.list", new { kind = "buildingLine" })).Count() == linesBefore + 1
                && builder.multiSelector.IsActive() && builder.multiSelector.Selection.Count == 2 && !builder.prefabPlacer.IsActive());
            await Call("history.undo");
            Check("the placement is one undo step", (await Call("elements.list", new { kind = "buildingLine" })).Count() == linesBefore);
            History.UndoManager.Record("close", () => CallBuilder<object>("DeselectAndCloseCurrentPanel"));
            await Frames(2);
        }
    }
}
