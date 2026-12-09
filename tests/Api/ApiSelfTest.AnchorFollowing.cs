using System.Collections.Generic;
using System.Linq;
using System.Threading.Tasks;
using Godot;
using Newtonsoft.Json.Linq;
using GO = GameEngine.GameObject;

namespace Api {
    public partial class ApiSelfTest {
        //The terrain patches, building lines and polygonal buildings along the edges of the roads keep following them when
        //the anchors of a road or intersection are made again (another number of sections, a new connection, a new road
        //on the intersection, a drag changing the length of a road): the points stay on the anchors, and the points along
        //an edge stay next to each other (the new anchors between them get points, the ones on the same anchor are merged)
        async Task AnchorFollowing() {
            T Element<T>(int id) where T : class => History.UndoManager.GetAliveElement(id) as T;
            Road R(int id) => Element<Road>(id);
            int Index(TerrainAnchor a) => Operations.Anchors.GetOwner(a).index;
            object Anchor(int owner, TerrainAnchor a) => new { anchor = new { of = owner, index = Index(a) } };
            Vector3 Out(TerrainAnchor a) {
                var dir = -a.insideDirection;
                dir.Y = 0;
                return dir.Normalized();
            }
            object Away(TerrainAnchor a, float distance) {
                var p = a.GetPoint() + Out(a) * distance;
                return Pos(p.X, p.Z);
            }
            //the points on anchors: all on existing anchors, at their positions, and two points next to each other on
            //anchors next to each other (closed: also the last and the first one)
            (int count, string error) Run(List<TerrainPoint> points, bool closed) {
                var count = 0;
                foreach (var p in points) {
                    if (p.anchor is not TerrainAnchor a) continue;
                    count++;
                    if (GO.IsNull(a) || a.IsDeleted()) return (count, "a point on a deleted anchor");
                    if (p.GetPoint().DistanceTo(a.GetPoint()) > 0.01f) return (count, "a point away from its anchor");
                }
                for (int i = 0; i < points.Count - (closed ? 0 : 1); i++) {
                    if (points[i].anchor is not TerrainAnchor a || points[(i + 1) % points.Count].anchor is not TerrainAnchor b) continue;
                    if (a.next != b && a.prev != b) return (count, "a gap from " + a.line + ":" + a.slot + " to " + b.line + ":" + b.slot);
                }
                return (count, null);
            }
            void CheckRun(string what, List<TerrainPoint> points, bool closed, int expected = -1) {
                var (count, error) = Run(points, closed);
                Check(what + " (" + count + " points on anchors" + (error != null ? ", " + error : "") + ")", error == null && count >= 2 && (expected < 0 || count == expected));
            }
            List<TerrainPoint> PatchPoints(int id) => Element<TerrainPatch>(id).GetPerimeterPointsComponents();
            List<TerrainPoint> LinePoints(int id) => Element<BuildingLine>(id).GetPointsComponents();
            List<TerrainPoint> BuildingPoints(int id) => Element<PolygonalBuilding>(id).GetPointsComponents();
            //the anchors of the run from the first point on an anchor to the last one
            int RunLength(List<TerrainPoint> points) {
                var anchors = points.Select(p => p.anchor as TerrainAnchor).Where(a => a != null).ToList();
                return anchors.Count == 0 ? 0 : System.Math.Abs(anchors[^1].slot - anchors[0].slot) + 1;
            }

            //1. Another number of sections: the patch, the line and the building keep the same stretch of the edges
            var road = (await Call("roads.create", new { points = new[] { Pos(-500, 400), Pos(-330, 440), Pos(-160, 400) } })).Value<int>();
            await Call("elements.rename", new { @ref = road, name = "Anchor following road" });
            var left = R(road).anchorManager.GetLine(0);
            var right = R(road).anchorManager.GetLine(R(road).anchorManager.GetTerrainAnchors().Max(a => a.line));
            Check("the road has anchor lines with sections (" + left.Count + ", " + right.Count + ")", left.Count >= 8 && right.Count >= 8 && left != right);
            var patch = (await Call("patches.create", new {
                perimeter = new object[] { Anchor(road, left[2]), Anchor(road, left[6]), Away(left[6], 30), Away(left[2], 30) }, followAnchors = true
            })).Value<int>();
            var line = (await Call("lines.create", new { points = new object[] { Anchor(road, right[1]), Anchor(road, right[4]) }, followAnchors = true })).Value<int>();
            var building = (await Call("polygonalBuildings.create", new {
                points = new object[] { Anchor(road, right[5]), Anchor(road, right[7]), Away(right[7], 25), Away(right[5], 25) }, followAnchors = true
            })).Value<int>();
            CheckRun("a patch along the edge", PatchPoints(patch), true, 5);
            CheckRun("a building line along the edge", LinePoints(line), false, 4);
            CheckRun("a polygonal building along the edge", BuildingPoints(building), true, 3);
            var patchEnds = PatchPoints(patch).Where(p => p.anchor is TerrainAnchor).Select(p => p.GetPoint()).ToList();
            var spacing = left[3].GetPoint().DistanceTo(left[2].GetPoint());

            var segments = R(road).state.Int("segments", 10);
            await CheckUndo("more sections under anchored elements", () => Call("state.setBuiltin", new { @ref = road, name = "segments", value = segments * 2 + 1 }));
            Check("the road has more anchors (" + R(road).anchorManager.GetLine(0).Count + ")", R(road).anchorManager.GetLine(0).Count > left.Count);
            CheckRun("the patch follows more sections", PatchPoints(patch), true, RunLength(PatchPoints(patch)));
            CheckRun("the building line follows more sections", LinePoints(line), false, RunLength(LinePoints(line)));
            CheckRun("the polygonal building follows more sections", BuildingPoints(building), true, RunLength(BuildingPoints(building)));
            var after = PatchPoints(patch).Where(p => p.anchor is TerrainAnchor).Select(p => p.GetPoint()).ToList();
            Check("the patch keeps its stretch of the edge", after.Count > 5 && after[0].DistanceTo(patchEnds[0]) < spacing && after[^1].DistanceTo(patchEnds[^1]) < spacing);

            await CheckUndo("fewer sections under anchored elements", () => Call("state.setBuiltin", new { @ref = road, name = "segments", value = System.Math.Max(3, segments / 2) }));
            CheckRun("the patch follows fewer sections", PatchPoints(patch), true, RunLength(PatchPoints(patch)));
            CheckRun("the building line follows fewer sections", LinePoints(line), false, RunLength(LinePoints(line)));
            CheckRun("the polygonal building follows fewer sections", BuildingPoints(building), true, RunLength(BuildingPoints(building)));
            Check("no two patch points on the same anchor", PatchPoints(patch).Where(p => p.anchor is TerrainAnchor).Select(p => p.anchor).Distinct().Count()
                == PatchPoints(patch).Count(p => p.anchor is TerrainAnchor));
            await Call("history.undo");
            CheckRun("undo restores the patch on the sections before", PatchPoints(patch), true, RunLength(PatchPoints(patch)));

            //2. A new connection at the end of the road: its anchors are made again with the intersection
            var endLine = R(road).anchorManager.GetLine(0);
            var endPatch = (await Call("patches.create", new {
                perimeter = new object[] { Anchor(road, endLine[^4]), Anchor(road, endLine[^1]), Away(endLine[^1], 25), Away(endLine[^4], 25) }, followAnchors = true
            })).Value<int>();
            CheckRun("a patch to the end of the road", PatchPoints(endPatch), true, 4);
            var branch = 0;
            await CheckUndo("connecting a road under anchored elements", async () => {
                branch = (await Call("roads.create", new { points = new object[] { Pos(-60, 300), Pos(-100, 360), new { roadEnd = new { road, end = "end" } } } })).Value<int>();
            });
            Check("the road ends on an intersection", R(road).endIntersection != null);
            CheckRun("the patch follows the new connection", PatchPoints(endPatch), true, RunLength(PatchPoints(endPatch)));
            CheckRun("the building line follows the new connection", LinePoints(line), false, RunLength(LinePoints(line)));
            CheckRun("the polygonal building follows the new connection", BuildingPoints(building), true, RunLength(BuildingPoints(building)));
            var last = PatchPoints(endPatch).Where(p => p.anchor is TerrainAnchor).Select(p => (TerrainAnchor)p.anchor).ToList();
            var lastLine = R(road).anchorManager.GetLine(last[0].line);
            Check("the patch still reaches the end of the edge", last.Any(a => a == lastLine[^1]));

            //3. A new road on the intersection: its anchor lines are made again, the corner between the two roads stays
            var intersection = R(road).endIntersection;
            var corner = intersection.anchorManager.GetTerrainAnchors().Where(a => !a.customElementsOnly).ToList();
            //a patch from the edge of the road around the corner to the edge of the branch (on the side towards the corner)
            var roadEdge = R(road).anchorManager.GetTerrainAnchors().Where(a => !a.customElementsOnly && a.slot >= 0)
                .GroupBy(a => a.line).Select(g => g.OrderBy(a => a.slot).ToList()).ToList();
            var branchEdge = R(branch).anchorManager.GetTerrainAnchors().Where(a => !a.customElementsOnly && a.slot >= 0)
                .GroupBy(a => a.line).Select(g => g.OrderBy(a => a.slot).ToList()).ToList();
            //the edges whose ends at the intersection are closest
            var best = float.MaxValue;
            TerrainAnchor fromAnchor = null, toAnchor = null;
            foreach (var e1 in roadEdge) {
                foreach (var e2 in branchEdge) {
                    var d = e1[^1].GetPoint().DistanceTo(e2[^1].GetPoint());
                    if (d < best) {
                        best = d;
                        fromAnchor = e1[^3];
                        toAnchor = e2[^3];
                    }
                }
            }
            var middle = (fromAnchor.GetPoint() + toAnchor.GetPoint()) * 0.5f;
            var inside = middle + (middle - GO.GetPosition(intersection.point)).Normalized() * 20;
            var cornerPatch = (await Call("patches.create", new {
                perimeter = new object[] { Anchor(road, fromAnchor), Anchor(branch, toAnchor), Pos(inside.X, inside.Z) }, followAnchors = true
            })).Value<int>();
            var cornerCount = PatchPoints(cornerPatch).Count(p => p.anchor is TerrainAnchor);
            CheckRun("a patch around the corner of the intersection", PatchPoints(cornerPatch), true);
            Check("the corner patch passes on the intersection", PatchPoints(cornerPatch).Any(p => p.anchor is TerrainAnchor a && corner.Contains(a)));
            //the new road on the other side of the intersection
            var center = GO.GetPosition(intersection.point);
            var away = center - (middle - center).Normalized() * 150;
            await CheckUndo("a new road on the intersection under anchored elements", () =>
                Call("roads.create", new { points = new object[] { Pos(away.X, away.Z), Pos((away.X + center.X) / 2 + 5, (away.Z + center.Z) / 2), new { intersection = History.ElementRegistry.GetId(intersection) } } }));
            Check("the intersection has three roads", intersection.roads.Count == 3);
            CheckRun("the corner patch follows the new road", PatchPoints(cornerPatch), true);
            Check("the corner patch still passes on the intersection", PatchPoints(cornerPatch).Any(p => p.anchor is TerrainAnchor a && a.manager == intersection.anchorManager));
            CheckRun("the end patch follows the new road", PatchPoints(endPatch), true);

            //4. Dragging a road whose sections depend on its length: the points follow during the preview too
            var dragged = (await Call("roads.create", new { points = new[] { Pos(-500, 650), Pos(-350, 690), Pos(-200, 650) } })).Value<int>();
            R(dragged).instanceState.SetBool("segmentsPer100m", true);
            M.FlagAsChanged();
            M.ProcessUpdate();
            var dragLine = R(dragged).anchorManager.GetLine(0);
            var dragPatch = (await Call("patches.create", new {
                perimeter = new object[] { Anchor(dragged, dragLine[1]), Anchor(dragged, dragLine[^2]), Away(dragLine[^2], 30), Away(dragLine[1], 30) }, followAnchors = true
            })).Value<int>();
            var countBefore = R(dragged).anchorManager.GetLine(0).Count;
            M.BeginInteractiveRoadEdit(new[] { R(dragged).points[2] });
            var previewOk = true;
            string previewError = null;
            for (int i = 0; i < 40; i++) {
                GO.SetPosition(R(dragged).points[2], GO.GetPosition(R(dragged).points[2]) + new Vector3(3, 0, 0));
                M.FlagAsChanged();
                if (!M.ProcessInteractiveRoadEdit()) {
                    previewOk = false;
                    previewError = "the preview fell back to a full update";
                    break;
                }
                var (_, error) = Run(PatchPoints(dragPatch), true);
                if (error != null) {
                    previewOk = false;
                    previewError = error + " at step " + i;
                    break;
                }
            }
            M.EndInteractiveRoadEdit();
            M.ProcessUpdate();
            var countAfter = R(dragged).anchorManager.GetLine(0).Count;
            Check("the drag changes the number of sections (" + countBefore + " to " + countAfter + ")", countAfter > countBefore);
            Check("the patch follows the sections during the drag" + (previewError != null ? " (" + previewError + ")" : ""), previewOk);
            CheckRun("the patch follows the sections after the drag", PatchPoints(dragPatch), true, RunLength(PatchPoints(dragPatch)));

            //5. Splitting a road under a patch, then merging it back: the patch goes on both parts and the intersection, then
            //on the merged road
            var split = (await Call("roads.create", new { points = new[] { Pos(-500, 900), Pos(-330, 940), Pos(-160, 900) } })).Value<int>();
            var splitLine = R(split).anchorManager.GetLine(0);
            var splitPatch = (await Call("patches.create", new {
                perimeter = new object[] { Anchor(split, splitLine[2]), Anchor(split, splitLine[^3]), Away(splitLine[^3], 30), Away(splitLine[2], 30) }, followAnchors = true
            })).Value<int>();
            var splitStart = PatchPoints(splitPatch).First(p => p.anchor is TerrainAnchor).GetPoint();
            var splitEnd = PatchPoints(splitPatch).Last(p => p.anchor is TerrainAnchor).GetPoint();
            var splitSpacing = splitLine[3].GetPoint().DistanceTo(splitLine[2].GetPoint());
            JToken splitResult = null;
            await CheckUndo("splitting a road under a patch", async () => {
                splitResult = await Call("roads.split", new { road = split, near = V(-330, 0, 940) });
            });
            var secondPart = splitResult["newRoad"].Value<int>();
            CheckRun("the patch follows the split road", PatchPoints(splitPatch), true);
            var owners = PatchPoints(splitPatch).Select(p => (p.anchor as TerrainAnchor)?.manager?.parentObj).Where(o => o != null).Distinct().ToList();
            Check("the patch is on both parts (" + owners.Count + " elements)", owners.Contains(R(split)) && owners.Contains(R(secondPart)));
            //each part has the sections of the whole road: the closest anchors are less than a section of the road before away
            Check("the patch keeps its ends on the split road", PatchPoints(splitPatch).First(p => p.anchor is TerrainAnchor).GetPoint().DistanceTo(splitStart) < splitSpacing
                && PatchPoints(splitPatch).Last(p => p.anchor is TerrainAnchor).GetPoint().DistanceTo(splitEnd) < splitSpacing);
            await CheckUndo("merging the parts under a patch", () => Call("intersections.mergeRoads", new { intersection = splitResult["intersection"].Value<int>(), keep = split }));
            CheckRun("the patch follows the merged road", PatchPoints(splitPatch), true);
            Check("the patch is on the merged road only", PatchPoints(splitPatch).Where(p => p.anchor is TerrainAnchor).All(p => ((TerrainAnchor)p.anchor).manager == R(split).anchorManager));

            //6. Merging a road that goes the other way: its left edge is on the right of the merged road
            var first = (await Call("roads.create", new { points = new[] { Pos(-500, 1150), Pos(-420, 1170), Pos(-330, 1160) } })).Value<int>();
            var reversed = (await Call("roads.create", new { points = new object[] { Pos(-160, 1150), Pos(-250, 1170), new { roadEnd = new { road = first, end = "end" } } } })).Value<int>();
            var joint = R(first).endIntersection;
            var reversedLine = R(reversed).anchorManager.GetLine(0);
            var reversedPatch = (await Call("patches.create", new {
                perimeter = new object[] { Anchor(reversed, reversedLine[1]), Anchor(reversed, reversedLine[^3]), Away(reversedLine[^3], 30), Away(reversedLine[1], 30) }, followAnchors = true
            })).Value<int>();
            var reversedCount = PatchPoints(reversedPatch).Count(p => p.anchor is TerrainAnchor);
            await CheckUndo("merging a reversed road under a patch", () => Call("intersections.mergeRoads", new { intersection = History.ElementRegistry.GetId(joint), keep = first }));
            CheckRun("the patch follows the merged reversed road", PatchPoints(reversedPatch), true);
            Check("the patch is on the merged road (" + PatchPoints(reversedPatch).Count(p => p.anchor is TerrainAnchor) + " of " + reversedCount + " points before)",
                PatchPoints(reversedPatch).Count(p => p.anchor is TerrainAnchor a && a.manager == R(first).anchorManager) >= 2);

            //7. Saved and loaded: the points stay on their anchors
            await Call("city.save");
            await Call("city.load", new { folder });
            Check("after loading the patches are on their anchors", M.patches.All(p => p.IsDeleted() || Run(p.GetPerimeterPointsComponents(), true).error == null));
        }
    }
}
