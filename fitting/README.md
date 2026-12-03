# fitting/

Tools for measuring parts from photos. **`pf_fit.py`** fits a whole parametric building model (walls, roof planes, and
parts such as the dormer, porch, chimneys and plinth) jointly to the photo edges in every frame where the building is
visible. Corners and edges are not traced; they come out as plane intersections. The splat or point cloud only gives the
rough starting position.

[`SCORING.md`](SCORING.md) has the scoring rules and the pass bar, including the lessons from the first building (W03).

## Inputs

`pf_fit.py` is copied as-is from the scan project and still uses that project's folder layout:

- `data/transforms.json`: cameras in NeRF convention (`fl_x`, `fl_y`, `cx`, `cy`, `w`, `h`, `frames[].transform_matrix`)
- `data/images/`: the undistorted photos
- `work/planefit/<id>/model.py`: the parametric model of one building, with:
  - `PARAMS`: a list of `(name, init, lo, hi)`; `X0`, `todict(x)`, `pose(P) -> (R, T)`
  - `build(P) -> (faces, edges)`:
    - faces: `[(name, Nx3 local)]`
    - edges: `[(name, group, A, B)]`
  - `GROUP_W`: weight per edge group; 0 means not fitted
  - `NO_SCORE_GROUPS` and `EVIDENCE_ONLY`: see SCORING.md
  - `PARTS`, `part_of(name)`: maps edge-name prefixes to parts
  - `PRIORS`: soft priors
- a cloud (`world_xyz_op`) for scene occlusion, with the building's own points removed

## Run

```
python pf_fit.py <id> --init                          # select frames, overlay the initial model, no fit
python pf_fit.py <id> --resume --radii 20,12,7,5,4    # coarse-to-fine fit from params.json
python pf_fit.py <id> --resume --active a,b --parts dormer,dormer_flashing --tag step2   # refit one part only
```

Needs Python 3.10+, `numpy`, `scipy` and `opencv-python`. After each stage it tries to push the model live to an open Blender
(blender-mcp socket, via the project's `tools/bl.py`); if that is missing, it logs the failure and carries on.

Outputs: `params.json`, `corners.json`, `faces.json`, `metrics.json` (per frame and per part) and overlay images.

Making the script independent of the project layout (paths as arguments) is a welcome contribution.
