# QWEN_RUN.md - set and forget, one project

Input: a project folder that is already cut from video and aligned:
  <project>/images/   (frames)    <project>/sparse/ (COLMAP/GLOMAP camera solve)
Tools and rules: ~/realworld-parts (first run qa/tests/run_tests.sh; if it fails, stop and report) (READ-ONLY for you: never edit anything in it).
Read first: fitting/MODELLING_RULES.txt, materials/STANDARD_PALETTE.txt. They win over this file.
Work only with bash, Python and headless Blender. Everything you make goes inside <project>/work/.

## Every session starts the same
Read <project>/work/HANDOFF.md (if it exists) and continue exactly where it stops. You may be restarted at any
time; HANDOFF.md must always say: current building, current part, review count, open fails.

## Order
1. Location: get coordinates from the camera solve / image metadata; download the best free city + terrain data for that location
   (national LoD2 / LiDAR / DEM if the country publishes it, else OpenStreetMap building footprints + heights and a
   global DEM) into work/citydata/; log the source and accuracy. If none exists, derive the shell from the camera
   solve and mark heights as UNVERIFIED in REPORT.md.
2. BUILDINGS.md: every building visible in the images, footprint from city data, build order (main building first).
3. For each building, ONE at a time, in work/<building>/:
   a) LABELS.md: 3-5 sunlit, sharp, unoccluded photo IDs per part type -> must pass qa/label_check.py.
   b) Shell from city/terrain data (fixed dimensions).
   c) Parts one by one: placed only as % of the rectified parent face (x%, y%, w%, h%, median of 2-3 photos),
      built only with parts_lib functions, logged in ELEMENTS.md (type, function, instances, %, photo IDs,
      how fixed / where water goes / how it opens). Movable parts closed. Symmetric/basic parts identical.
      Shadows never become geometry. Colours snap to STANDARD_PALETTE within deltaE 8, else log a candidate.
   d) After EVERY part: render_sheets.py + fill the visual table (shape, position, count, physics, water,
      function, siblings, artefacts; every row cites a sheet/photo ID) + qa_check.py. Both must pass.
      Save <building>_qN.blend after each part (never overwrite).
   e) Building DONE only when: all parts pass, orbit_review.py passes (every sheet reviewed, a defect from any
      single angle = FAIL), AND 3 consecutive clean "nothing to change" reviews with fresh renders, different
      photos where possible, the 3rd in a fresh session (end your session and let the launcher restart you).
      Any change resets the count to 0.
   f) Same item fails 3 times = building BLOCKED: write FAIL_<building>_<part>.md with sheets + table, go to the
      next building. Never call a BLOCKED building done.
4. All buildings done/blocked: merge into work/scene.blend, run qa_check.py + orbit_review.py on the scene
   (no buildings intersecting, same terrain, consistent palette).
5. Write work/REPORT.md (per building: DONE/BLOCKED, review counts, fails) and create work/ALL_DONE.flag.

No image-read cap: you are local, so never skip sheets to save time.
Write/refresh HANDOFF.md after every major step; keep it short.
