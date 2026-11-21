# Intersections

Intersections appear when you connect roads, as in the Basic guide. Each one becomes a room of the city.

Click on an intersection to set its **Sidewalk texture**, **Road texture** and **Default crosswalk texture**.

## Not too many roads

> The game crashes when ambient traffic reaches an intersection with **more than 11 roads**.

The exporter splits such an intersection into a ring of smaller ones for the traffic, and warns you. It is still better to avoid them, so don't bring too many roads to the same point.

## Traffic rules

Each end of a road has its own rule, in the **Traffic** tab of the road:

| Option | What vehicles do |
|---|---|
| **First in, first out (default)** | Stop, then take turns (the one waiting longest goes first) |
| **Traffic lights** | Wait for the lights |
| **Always stop** | Stop and never go on: a closed road end |
| **Never stop** | Drive through |

The stock San Francisco uses **First in, first out** only at ends with 3 roads. If `mm2.log` in the game folder reports vehicles without permission to cross an intersection, try another rule there.

## Traffic lights

For the **Traffic lights** rule, the models are set in the **AIMAP** tab of the city properties, and each road can adjust its own lights in the **Traffic** tab:

- **Edit start traffic light** and **Edit end traffic light** adjust the placement of a light.
- **Place traffic lights on the opposite road** puts each light across the intersection, as in the United States.
- **Swap traffic lights sides** is for cities with left-hand traffic.

## Crosswalks

The **Inters.** tab of a road sets the crosswalk texture at each of its ends. An intersection also has a **Default crosswalk texture** for the roads that don't set one.

## Roundabouts

Choose the **Roundabout** type (or preset) of an intersection to turn it into a roundabout: a raised island in the middle, a ring road around it, and curbs curving from each road onto the ring. The roads are pushed back so that the curbs fit.

The roundabout is sized as the other intersections: it grows with the width of its roads and when two of them are close. **Size increase** in the Main tab makes it larger, and the island takes what the ring leaves.

The **Roundabout** tab sets its shape:

| Option | What it does |
|---|---|
| **Ring width** | The width of the road around the island |
| **Entry radius** | How round the curbs between the roads and the ring are (smaller between roads close to each other) |
| **Island rim width** | The sidewalk around the island (the rest has the **Island texture**). The island is as high as the sidewalks, which are always 15 cm high in the game |
| **Island segments** | How many segments the edge of the island has, all around it |
| **Ring lanes** | The lanes of the traffic around the island (keep it at 1, see below) |
| **Entering cars** | Whether the cars stop and take turns to enter (**First in, first out**) or drive in without stopping (**Never stop**); the cars on the ring never stop |

The **Sidewalks** tab works as for the other intersections: the segments set how finely the curb of each corner follows the curves from the road onto the ring and back (at least 2, as each corner is split in the middle between two rooms), and each sidewalk can have its own.

The traffic goes around counterclockwise, or clockwise with **Drive on left** in the city properties, and the pedestrians walk around along the sidewalks of the corners. Where the curb of a corner follows the ring for less than 10 m (the sharp corners between close roads, or a small roundabout with a large **Entry radius**), the pedestrians would circle at its tip, so they turn back at the ends of its roads instead, and the export warns about it: a smaller **Entry radius**, a larger **Size increase** or roads farther apart make that part of the curb longer. **Show traffic paths** in the Main tab draws where the cars go at each road and around the ring, and where the pedestrians walk. The exporter makes a room and a traffic intersection for each road of the roundabout, so the opponents of the races follow the ring: put a waypoint on the roundabout as on any intersection.

> Keep **Ring lanes** at 1. With more lanes, the game never lets the cars in the inner lane of the ring leave it: they go round the island forever.

Roads can't go through a roundabout (their **through** options are ignored), and its roads should be at least about 30° apart. A roundabout always exports as PSDL rooms, also with **Export to PKG**.
