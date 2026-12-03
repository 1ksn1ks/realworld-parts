# generators/

Blender Python scripts that build one part from measured parameters. Each part type has its own folder:
`windows/`, `gutters/`, `downpipes/`, `chimney_caps/`, `railings/`, `dormers/`, `porches/`.

Conventions:

- **One script = one part type.** It has a `PARAMS` dict at the top, with every value in metres or degrees.
- It can also take `params=<file.json>` after `--` on the command line, using the format in [`../data/README.md`](../data/README.md).
- It creates **one object** named after the part, at the 3D cursor or at the `origin` given in the parameters.
- **Real geometry.** Recesses, reveals and overhangs have real depth. Nothing is drawn only into the texture, except
  painted trim, which really is paint.
- Only `bpy` and `bmesh`, so it runs in any Blender 4.x or newer.
- Assign the materials by name from `../materials/`. If a material is missing, fall back to a flat colour.
- Every parameter gets a short comment that says what it is and how it was measured.
