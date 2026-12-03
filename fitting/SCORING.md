# Scoring rules

These are the rules for deciding whether a fitted building or part matches the photos. Most of them were learned on the
first building fitted this way, *brezovica W03*: a parish house with a hip roof, a west risalit gable, an east dormer,
an entrance porch and 2 chimneys, fitted against 65 frames.

## Pass bar (per frame)

| Metric | Bar | How it is measured |
|---|---|---|
| **edge** | median ≤ **4 px** | Every visible model edge is sampled about every 4 px. Each sample's distance is measured to the nearest photo Canny edge with a consistent orientation: 8 orientation bins, ±1 bin (about ±34°). Self-hidden samples are removed by ray casting against the model. |
| **IoU** | ≥ **0.9** | Model silhouette vs. the building's own splat silhouette (EWA-rendered, world z ≥ 0.3 so the ground is excluded). |

A building passes when **every** selected frame passes. Report per-part numbers as well: median px, sample count, and
the fraction ≤ 4 px.

## Which frames count

- In view ≥ 75 %, building size ≥ 380 px, sharpness ≥ 60.
- **Visibility counts scene occlusion only** (trees, other buildings: from a cloud z-buffer without the building's
  own points), measured among the samples that are *not* self-hidden. Counting self-occlusion as "not visible"
  silently drops the close, low views under the eaves, and those are exactly the frames that show fascia, gutters and
  soffits. Require ≥ 50 % scene-visible.

## Matching (fit time)

- Search along each sample's projected normal for a gradient peak. Orientation must agree within 25°, and the
  **polarity** (dark→light or light→dark) must be the majority polarity along that edge.
- The matches of one edge in one frame must lie on **one straight photo line**: RANSAC at 1.5 px, otherwise the edge is
  dropped for that frame. This removes most clutter matches.
- Robust least squares (soft-L1, scale 1.5 px) over all parameters and all frames at once, using point-to-line
  residuals. Re-match with a shrinking radius: 20, 12, 7, 5, 4 px.

## Edges that must not be scored (lessons from W03)

1. **Ground lines.** The wall-to-ground line is usually in shadow, hidden by grass or blurred. Fitting to it pulls
   the wall base down. Instead, **lock the ground to the cloud**:
   - Take points 0.3 to 2.0 m outside each wall and use the 35th percentile per 1 m bin.
   - Fit a robust line per side.
   - Leave the ground edges unweighted and unscored.
   - Model the visible base as its own **plinth** part, whose top edge *is* a real photo line.
2. **Evidence-only edges.** Hip creases on small roofs, gable pediment lines and inner corners often have no photo
   edge at all: same material on both sides, same light. Score such an edge only if the matcher finds ≥ 50 % of its
   samples at a 4 px radius. Otherwise score just the outline. Never let a missing crease fail a frame.
3. **Paint edges.** Painted trim, such as a contrasting band on a gable, is a texture, not geometry. Model it later as
   a thin painted strip or as texture, and leave its edges out of the geometry score.
4. **Tree branches.** In frames full of branches, the matcher finds strong, well-oriented, false edges. Mask them out
   of the scoring: high edge density with low orientation coherence. Do not trust the raw score of those frames.

## Parts that must be modelled before close views can pass

- **Flashing bands** (dormer front and cheeks). Without them, the dormer front's bottom edge is off in every frame.
- **Round gutters on the fascia.** In close low views, the gutter's lip and bottom are the strongest edges, not the
  fascia.
- **Plinth, porch posts, steps and railings.** Unmodelled steps and railings cost IoU (W03 frame 00820: 0.8996).
- **Windows with real recess depth.** The reveal shadow lines are real edges, and a flat opening matches the wrong one.

## Things that did not work

- **Two-view triangulated priors** for corners and heights. On W03 they were wrong by 2° of yaw and 0.6 m in dormer
  height. Use only the joint all-frame fit; the cloud is for the rough start and the ground level only.
- **Tracing outlines or matching corners one photo at a time.** Both failed on the same scene before the joint plane fit.
- **Default shapes.** Every part has to be measured or fitted; never fill a gap with an assumed size.

## Lessons from W03, round 2 (parts)

### Check that a part exists before you fit it
A part that is not there will still "fit": the optimiser shrinks it onto edges that belong to something else. On W03,
a half-round gutter hung in front of the fascia collapsed to its lower radius bound in every variant. Close low views
(eave corners) showed **one** dark sheet-metal band with a flat underside and square corners, and the downpipes left
from its underside: a box gutter, already modelled as the eave band. Rules:

- Before adding a part, look at its cross-section in the closest views (corners, ends, views from below).
- If a size parameter of the part runs to its bound in every fit, treat that as evidence the part is absent or a
  different shape, not as a measurement.

### Thin parts are measured from profiles, not fitted
Downpipes, posts and rails are only 2 to 6 px wide in most frames. Both silhouette lines fall inside one search window,
snap onto the same photo edge (often a wall corner next to them), and the radius collapses. Instead:

- **Width:** sample intensity profiles across the projected axis in the closest frames and take the dark (or light)
  band between the strongest opposite-polarity edge pair. Use r = half-width · distance / focal length. Prefer views
  where one side is against the sky; on sunlit walls the part's own shadow widens the band.
- **Fix the width** at the median of the clean profiles, then fit only the **position** (axis), using silhouettes only in
  frames where the part is at least about 2.5 px in radius.
- Pin both ends to the parts they connect (gutter or roof above, ground below).

### Repeated parts slip by one period
Stairs, railings with many balusters and window rows are periodic. With a search radius close to the period, the fit
can lock one step off, and every residual still looks small. Rules:

- **Count** the repeats by eye in the clearest frames and lock the count.
- Model the repeated part as **one** object, with the total size and spacing derived from it (rise = total height /
  count). Never give each repeat its own free parameters.
- **Anchor both ends** to something that cannot move: the top to the floor it serves, the bottom to the ground plane.
  Add the end line (the foot of the last riser) as an edge; without it, a shift of one period has no cost.

### Edges must never disappear when parameters change
If a model edge exists only for some parameter values (a part dropped when it leaves its wall, a cap removed when its
thickness reaches 0, a silhouette skipped when it gets thin), the optimiser can switch it off. A missing edge then
contributes **zero** residual, so the "best" fit is the one that deletes the evidence. On W03 this shrank pipes and
pushed windows off their walls. Rules:

- Build every edge for every parameter value. Clamp positions instead of dropping parts, and let sizes reach zero
  instead of removing the geometry.
- Decide which camera-dependent edges to use when the matches are made (per stage), never inside the residual
  function.

### Branch masks
Mask only where branches overlap the model's edges in that frame, not whole cluttered regions. A wide mask quietly
removes hard samples and makes the score look better than the fit is.
