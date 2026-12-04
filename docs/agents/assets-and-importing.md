# Game assets (and the removed city importer)

Read the [repository instructions](../../AGENTS.md) first. Paths and command examples below are relative to this repository root unless another working directory is specified. Builder CLI and self-test commands run from the builder root.

For reading stock PSDL and BAI data, also read [PSDL and BAI](psdl-and-bai.md).

## Stock game asset importer

The Scripts menu's **Import MM2 game assets** (`scripts/importGameAssets`) imports from the user's `MM2CORE.AR` and `MM2TEX.AR`. These are **DAVE**, not the ZIP archives written by `exporters/psdl/ar_packer.py`. The reader uses the index at `0x800`, padded index/name blocks and raw DEFLATE (`wbits=-15`) when stored and original sizes differ. It supports ASCII DAVE filenames only; `Dave` compressed filenames and ZIP mods are intentionally rejected. Format reference: https://github.com/EdnessP/scripts/blob/main/midnight-club/dave.py.

The importer selects only PKG/MTX geometry, TEX/TGA textures, banger tuning and `city/materials.csv`; no mods, loose overrides, bounds, city/race files or JPG/map frame. New paths are lowercase; existing paths are resolved case-insensitively. Destination is derived from the installed core, never the script's working directory. It skips existing files unless overwrite is checked, validates both archive indexes before writing, then publishes validated payloads through temporary sibling files and `os.replace`. Filesystem writes cannot be undone (`transaction: false`); cancellation kills Python and leaves completed files, possibly with a harmless `.km2-mm2-import-*.tmp` file. Reruns skip completed files. Save and reopen the city after importing to refresh asset caches.

Run the short synthetic tests with `python scripts/importGameAssets/_test_import_assets.py` from the core folder (standard library only). Test fixtures and outputs live in a temporary directory; use a writable `TMP`/`TEMP` if the sandbox's default temp directory is restricted. Stock checks should sample about ten entries with a fixed seed and compare them to the extracted data configured in the builder's local instructions; do not extract the entire game for a test. Helper/test filenames start with `_` so they cannot appear as separate Scripts-menu entries. Menu and runtime strings are in the script's `strings/en-US.json`.

## City importer (removed)

The core had a **Scripts → Import MM2 city** script (`scripts/importCity`: PSDL, BAI, INST, `props.pathset` and city settings into custom elements, mesh instances and prop rules, with its own synthetic, builder CLI, round-trip and stock checks). It was removed on 2026-10-31 (core commit 135f35e, "Removed temporary test scripts"); the git history before that commit has it. The exporter tests that used its helpers were updated on 2026-12-04 (`_test_trains.py`, `_test_decals.py`). Facts it established that still hold for any reader of the stock files:

- PSDL type 1 (sidewalk strip) stores regular sidewalk pairs as **inner, outer**. Exactly four references beginning with `0,0` or `1,1` describe an end cap: the first pair is a marker (start/end), not city vertices, and the last pair is the cap edge (start 1, end 2). Reading them as regular strips pulls the geometry toward vertices 0/1.
- BAI can't be rebuilt exactly from the stock files: multi-room route membership, arbitrary train splines, distances, frames, sidewalk centres, lights and culling are lost or regenerated. Close lane geometry (lane positions within 0.03 mm on ten fixed-seed SF/London routes) didn't mean equivalent pedestrian paths: on two curved London routes the sidewalk samples of corresponding sections moved by 10-14 m. Don't claim stock round-trip equivalence without an in-game check.
