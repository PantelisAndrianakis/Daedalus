# Game assets and levels

Restart Daedalus after installing the tools. Use absolute resolved paths. Daedalus reviews each call under the chat permission settings. Outputs require unused names and existing parents. A stopped or failed operation can leave partial output.

## Images

- `sprite_sheet` packs a folder of equal-size PNGs in sorted order into a sibling `_sheet.png`. Split takes rows and columns and writes numbered PNGs to a sibling `_frames` folder. Empty cells also become frames.
- `texture_atlas` accepts mixed PNG sizes. Its sibling `_atlas` folder contains `atlas.png` and `frames.json` with top-left pixel rectangles in x, y, width and height order.
- `image_resize` writes `_resized.png`. `remove_background` writes `_keyed.png` using a hex color and per-channel tolerance.
- `texture_inspect` reports decoded dimensions and alpha. `asset_audit` checks immediate image files for unreadable data, duplicate bytes and non-power-of-two dimensions. Supply expected filenames in `references`, one per line, to flag missing and unreferenced images. It returns up to 100 issues.

Pillow reads the first frame of PNG, JPEG, BMP, GIF and WebP files up to 32 MB and 24 megapixels. Sheets and audits accept up to 1024 images.

## Geometry

Use triangulated Wavefront OBJ files with vertices before faces. `mesh_analyze` reports counts and bounds. `navmesh_inspect` counts connected regions by shared vertex indices along edges. `generate_lod` clusters vertices by grid cell into a sibling `_lod.obj`. It discards materials, normals and texture coordinates. Check the result for holes and shape changes before use.

## Levels

`tilemap_create` takes a JSON string such as `[[0,1],[0,0]]` and an unused JSON path. `level_validate` checks rectangular grids up to 512 by 512 with IDs from 0 to 65535. Use JSON strings for `spawn` and `objectives` to check a starting tile and reachable goals, for example `[0,0]` and `[[1,2],[3,4]]`. `pathfinding_test` treats zero as open and searches four directions from zero-based top-left coordinates. It returns the full step count and up to 256 route points. `terrain_generate` writes a seeded 8-bit grayscale PNG heightmap at the requested path.
