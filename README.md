# realworld-parts

An open library of **building parts measured from real buildings**: windows, gutters, downpipes, chimney caps,
railings, dormers, porches. Each part comes with:

- a **generator** (Blender Python) that builds it from a handful of measured parameters,
- **materials** (tileable PBR sets),
- a small **preview** `.glb`,
- the **measured parameters** of every real instance (JSON), usable as training data.

It is meant for two uses:

1. **Scan-to-mesh.** Turn a photogrammetry or Gaussian-splat capture into a clean, low-poly, editable model. Fit planes
   and parts to the photos (see [`fitting/`](fitting/)), then rebuild each part with its generator.
2. **Games and real-time scenes.** Drop in believable parts whose proportions come from real buildings, not guesses.

## License

Everything here is **CC0 1.0** (public domain dedication, see [`LICENSE`](LICENSE)). You can use it for anything,
including commercial work, without attribution. By contributing, you agree to release your contribution under CC0.

## Layout

| Folder | What goes in it |
|---|---|
| [`generators/`](generators/) | Blender Python scripts, one folder per part type, that build a part from measured parameters |
| [`materials/`](materials/) | Tileable PBR sets (albedo, normal, height, roughness) for roof tiles, walls and plaster |
| [`previews/`](previews/) | One small `.glb` example per part |
| [`fitting/`](fitting/) | The photo-edge plane fitter and the scoring rules used to measure parts |
| [`data/`](data/) | Measured per-part parameters from real buildings (JSON) |

## Using a generator in Blender

1. Open Blender (4.x or newer) and go to the **Scripting** workspace.
2. Open the generator, for example `generators/gutters/gutter.py`, in the text editor.
3. Edit the `PARAMS` block at the top, or load the values from a JSON file in [`data/`](data/).
4. Press **Run Script**. The part appears at the 3D cursor as one new object, with its materials assigned.

From the command line, the same thing:

```
blender --background --python generators/gutters/gutter.py -- params=data/<building>/<part>.json out=gutter.glb
```

Generators only use `bpy` and `bmesh`; they need no add-ons and no pip packages.

## Contributing a part

1. **Measure it on a real building.** Fit it to photos with [`fitting/`](fitting/) or measure it by hand. Do not invent
   dimensions: every number has to come from a real building.
2. **Write or extend a generator** in `generators/<type>/`. Follow the conventions in
   [`generators/README.md`](generators/README.md): parameters in metres, a `PARAMS` dict at the top, one object out,
   and real depth for recesses (no painted-on openings).
3. **Add the measured parameters** as `data/<building_id>/<part>.json`, using the format in [`data/README.md`](data/README.md).
4. **Export a preview** to `previews/<type>/<name>.glb`. Keep it under 1 MB.
5. If the part needs new materials, add a tileable PBR set under `materials/` (see [`materials/README.md`](materials/README.md)).
6. Open a pull request. Only submit photos you are allowed to release under CC0, and no personal data (people, car plates).
