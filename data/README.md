# data/

Measured parameters of real parts on real buildings, as JSON. Each file is one generator input and one training sample.

Layout: `data/<building_id>/<part>.json`, for example `data/brezovica_W03/gutters.json`.

```json
{
  "part": "gutter",
  "generator": "generators/gutters/gutter.py",
  "building": "brezovica_W03",
  "units": "m",
  "scale_known": true,
  "params": { "radius": 0.075, "lip_dz": -0.02, "offset": 0.03, "length": 13.4 },
  "fit": { "method": "fitting/pf_fit.py", "frames": 65, "edge_median_px": 2.1, "frac_le_4px": 0.93 },
  "notes": "free text: what was hard to see, what was assumed"
}
```

- `scale_known: false` means the capture has no metric scale yet. The values are then in capture units and only the
  ratios are usable.
- `fit` records how well the part matched the photos. Leave it out for parts measured by hand, and add `"method": "manual"`.
- Do not include photos, GPS coordinates or addresses of private buildings.
