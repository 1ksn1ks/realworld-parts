# Recipe: one building, from scan to tagged parts

This is the procedure used on **brezovica W03**, a two-storey parish house. It has a hip roof, a west risalit with a
gable, an east dormer, an entrance porch with steps, 2 chimneys, downpipes, 26 window and door openings and 4 skylights.
It was fitted against 65 photos. [`SCORING.md`](SCORING.md) has the pass bar and the reasons behind each rule; this file
gives the order of work.

Inputs:

- undistorted photos with camera poses (NeRF-style `transforms.json`)
- a Gaussian-splat or point cloud of the scene, used **only** for rough position, ground levels and occlusion
- [`pf_fit.py`](pf_fit.py) and a per-building `model.py` (see [`README.md`](README.md))

---

## 1. Write the structure in words first

Before writing any code, describe the building from the photos:

- its footprint and walls
- the roof type and every plane
- its projections (risalit, dormer, porch)
- each part you can see, and on which face it sits

Every later parameter must map to something in this description. Nothing is added "by default".

## 2. Model = planes + parameters

- **Local frame:** u east, v north, z up. A pose (yaw plus two small tilts) maps it to the scene.
- **Walls** are 2D lines `n·p = d`.
- **Roof planes** are `z = a + b·p`, built from an eave line and a slope.
- **Corners, ridges, hips and valleys** are plane intersections, never free points. A hip roof is the lower envelope of
  its planes, clipped to the eave polygon.
- **Each part is its own group of edges and faces** with a name prefix (`win_`, `dp_`, `pl_`, ...), mapped to a part
  name for reporting.
- `build(P)` returns `faces` and `edges(name, group, A, B)`. Cylinders and other view-dependent outlines come from
  `view_edges(P, camera)`.
- **Never let an edge disappear** for some parameter values (see SCORING.md). Clamp instead of dropping.

## 3. Initialise from measurements, not guesses

- **Rough walls and heights:** from the cloud (footprint extents, eave height).
- **Openings, skylights and other surface parts:** rectify the plane in a frontal photo (`pf_ortho.py`, a metric grid
  on the wall or roof plane) and read off `s0, s1, t0, t1` per opening.
- **Free-standing parts** (posts): triangulate their centre from 2 photos, using the photo column of the part's centre
  in each, which gives one vertical plane per photo.
- **Two-view triangulated corners are not used as priors.** On W03 they were wrong by 2° of yaw and 0.6 m of height.

## 4. Joint fit, coarse to fine

`pf_fit.py <id> --init` selects frames and draws the initial model:

- in view ≥ 75 %, size ≥ 380 px, sharpness ≥ 60
- **scene** occlusion only (the cloud z-buffer without the building's own points); self-occlusion does not exclude a frame

Then run `--resume --radii 20,12,7,5,4`. At each stage:

- **Sampling:** model edges are sampled every 4 px. Self-hidden samples are removed by ray casting against the model's
  own faces, and walls have real holes for the openings.
- **Matching:** each sample searches along its projected normal for a gradient peak. Orientation must agree within 25°
  and polarity must follow the majority for that edge. One edge's matches in one frame must lie on one straight photo
  line (RANSAC).
- **Solve:** robust least squares (soft-L1) over all frames at once.
- **Push the model to Blender** after every stage, to watch it converge.

Fit in passes, by part, with `--active <params> --parts <parts>`: shell and roof first, then each part group.
`--frames` restricts a pass to the frames that see a part well. `--eval-only` scores without fitting.

## 5. Lock the ground; do not fit it

Wall bases are shadowed, grassy or blurred. For each side, take the cloud points 0.3 to 2 m outside the wall and use
the 35th percentile per 1 m bin. Fit a line, lock it, and leave ground edges unscored. The visible base becomes a
**plinth** part with its own top height per side. Test whether it follows the ground slope: on W03 it is level.
Parts further out (a stair foot about 4 m from the wall) get their own local ground patch from the cloud.

## 6. Thin parts: profile, then fit the position only

For downpipes, posts and rails:

1. Sample intensity profiles across the part in its closest frames.
2. Better still: compare the photo width with the model's projected width at a known size. The ratio gives the size
   without needing the distance or the view angle.
3. Fix the size at the median of clean measurements.
4. Fit only the axis, using silhouettes only where the part is at least about 2.5 px in radius.
5. Pin the ends (gutter or soffit above, floor or ground below).

On W03: pipe radius 0.055, post size 0.13.

## 7. Repeated parts: count, lock, fit as one

For stairs, baluster rows and similar:

1. **Count by eye** in the 2 clearest frames and lock the count.
2. Build **one** object. The top is pinned to the floor it serves (the door threshold), the bottom to the local ground
   plane.
3. Derive the per-step rise from the total height and the count. Only the overall run, width, position and, if the
   photos demand it, one deviating step (the bottom riser) are free.
4. Add the anchored end line (the foot), so that a shift of one period costs something.
5. Faint grey-on-grey nosings: fit by maximising the intensity step averaged **along** each projected line, not by edge
   matching.
6. **Check** against cloud heights per tread (35th percentile; skip posts and rails) and against the intensity step
   offset per line.

## 8. Check that a part exists before you fit it

Look at its cross-section in the closest views first. If a size parameter runs to its bound in every variant, the part
is absent or has a different shape:

- **W03 gutter:** the round gutter collapsed; the eave band is a box gutter.
- **W03 cornice:** N/E/W came out with zero height, so the white band there is paint.

Paint edges are texture, not geometry: leave them out of the score.

## 9. Score: numbers judge accuracy

Per frame, the pass bar is:

- **edge:** median distance ≤ 4 px from the model edge samples to oriented Canny edges
- **IoU:** ≥ 0.9 between the model and splat silhouettes

Report per-part medians as well. Special cases:

- **Evidence-only edges** (creases, paint, inner corners) are scored only where the photo shows them.
- **Branch mask:** remove a sample only where tree branches cross that model edge: dense edges, low coherence, and
  more than 30 % of the strong gradients within 9 px running across the edge. A frame is flagged when 3 % or more of its
  samples are removed. Roof tiles are never masked.

## 10. Critic pass: a person judges completeness

After the numbers pass, take the 5 worst frames plus 3 random ones and view photo and overlay side by side. List:

- **(a)** parts visible in the photo but missing from the model
- **(b)** parts that look wrong even though they score well

Fix them, re-score, and repeat until nothing new is found or 3 rounds have passed.

## 11. Split into tagged parts

Build one Blender object per part: `<id>_<part>` (for example `W03_roof_main`, `W03_downpipes`, `W03_win_E_u1_glass`).

- **Material:** one per object, named after its finish.
- **Custom properties:** `type`, `finish`, `zone`, plus `opening` for window and door pieces.
- **Organisation:** all objects go in the zone collection, parented to an empty named after the zone.
- **Welding:** weld shared edges within each part (merge by distance, 2 mm).
- **Railings** exist only as fitted lines, so give them a thin bar section.

Keep the single-mesh fit object hidden, not deleted. Every measured part then becomes a `data/` sample for the
generators.
