# QWEN_SETUP.md - developer step, run ONCE by the repo maintainer
# Builds and self-tests the generic judge. Users never run this: they clone the repo with qa/ ready.

You are a local agent on Ubuntu. Work only with bash, Python and headless Blender (`blender -b --python ...`).
Repo: ~/realworld-parts. Read fitting/MODELLING_RULES.txt and materials/STANDARD_PALETTE.txt first; they win over this file.
Never overwrite files. Commit to branch `qwen-harness` (do not push).

## Build realworld-parts/qa/ (generic: nothing building-specific, all paths as arguments)
- qa_check.py <blend> <project_dir> -> qa_report.json + qa_sheet.jpg, exit 0 only if ALL hard gates pass:
  manifold (0 non-manifold edges), floating (downward ray from lowest verts hits ground/part within 2 cm),
  intersection (BVH, except pairs whitelisted in project ELEMENTS.md), silhouette vs solved photo cameras
  (outlines from camera-solve depth/edges, occluders by depth test; no SAM), siblings identical, registry
  (every object in ELEMENTS.md), colour/shine vs palette, roof spikes/zigzags, city heights when available.
- render_sheets.py <blend> <part> <project_dir>: PHOTO | MODEL | OVERLAY per labelled camera + close-ups.
- orbit_review.py <blend> <project_dir> [object]: every 15 deg azimuth (24 views) at ground eye level 1.6 m,
  every 6-8 m up the facade, eave level, roof level, 45 deg aerial, top-down, worm's-eye 0.3 m; at whole-building
  and 2-3 m distance along every facade and roof edge. Contact-sheet grids labelled with azimuth/height; views near a
  solved photo camera also get an OVERLAY tile. Lighting QA_LIGHT: sun az 248 el 16, Nishita sky.
- label_check.py <project_dir>: rejects LABELS.md with <3 photos per part type, blurry/overcast/backlit colour
  frames, or occluded parts.
- compare_to_reference.py <candidate.blend> <reference.blend>: per-part diff + silhouette IoU -> grade.json + sheet.
- qa_config.json: thresholds.

## Self-test with generated defects (works anywhere, no real building needed)
Build qa/tests/:
- make_test_scenes.py: generates a known-GOOD test building purely from parts_lib (walls, tiled roof, hood,
  gutter + downpipes, door with closed gate, windows, tower with cross) plus synthetic photo cameras rendered from it,
  then makes one BROKEN copy per defect, each with one injected error:
  floating part (gate 1 m off its door), open gate in swung position, roof zigzag/spike, intersecting parts,
  non-manifold hole, one sibling downpipe different, wrong colour, wrong shine, window shifted 10% on the face,
  missing element (one window gone), part placed on a shadow.
- run_tests.sh: runs qa_check.py + orbit_review.py on all test scenes. GOOD must PASS; every BROKEN one must FAIL on
  the matching gate. Tune qa_config.json until true; results to qa/tests/RESULTS.md (scene | expected | got | gate).
  If a defect is not caught, improve the check, never loosen it to pass.
These tests ship in the repo, so any user anywhere can run `qa/tests/run_tests.sh` to verify the judge.
(Optional, owner only: extra real-world test blends may be placed in ~/calibration/; never required.)

## parts_lib
Make sure generators/ has generic, parameter-driven functions for: walls/shell, roofs with stepped tile rows,
hoods, gutters, downpipes (no-twist tube), towers/belfries, domes/onion tops, crosses + ridge mounts, gable verges,
gates (closed, hinged), doors, windows, cornices. Add missing ones.

When done: write SETUP_DONE.txt in ~/realworld-parts with the test results table, commit, stop.
Write/refresh HANDOFF.md after every major step; keep it short.
