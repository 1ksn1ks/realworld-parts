# materials/

Tileable PBR material sets, one folder per material, grouped by type: `roof_tiles/`, `walls/`, `plaster/`.

Each material folder holds:

| File | Content |
|---|---|
| `albedo.png` | base colour, sRGB, no baked lighting or shadows |
| `normal.png` | tangent-space normal map, OpenGL convention (+Y up) |
| `height.png` | 16-bit greyscale displacement |
| `roughness.png` | linear greyscale |
| `material.json` | real-world tile size in metres (`"tile_m": [w, h]`), source building, capture notes |

Rules: the maps must tile seamlessly; use 2048² or less and a power of two; and every material comes from a real surface,
photographed or baked, never generated from scratch.
