"""Option C plane fit: fit a parametric plane model (work/planefit/<id>/model.py) jointly to photo edges in ALL frames.
    .venv python tools/pf_fit.py <id> [--init] [--max-frames N] [--resume]
--init    only select frames and write overlays of the initial model (no fit).
--resume  start from work/planefit/<id>/params.json.
Method: model edges (plane intersections) are sampled every ~4 px in every frame; self-occlusion by ray casting against
the model faces, scene occlusion from the cloud z-buffer (own-building points removed). Each sample searches along its
projected normal for a gradient peak (aligned orientation, edge polarity consistent along the edge), the matches of one
edge in one frame must lie on one straight photo line (RANSAC, 1.5 px). Then robust least squares over all parameters on
point-to-line residuals in all frames at once; re-match with a shrinking search radius (coarse to fine).
Evaluation per frame: edge = median distance of visible model edge samples to the nearest photo Canny edge with
consistent orientation (+-34 deg); IoU = model silhouette vs the building's splat silhouette (world z >= 0.3).
Out: work/planefit/<id>/{frames,params,corners,metrics}.json, table.md, renders/brezovica/planefit/<id>/<frame>.jpg.
"""
import importlib.util, json, os, sys, time
import cv2
import numpy as np
from scipy import ndimage
from scipy.optimize import least_squares

SC = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
REPO = os.path.dirname(os.path.dirname(SC))
BID = sys.argv[1]
WD = os.path.join(SC, "work", "planefit", BID)
RD = os.path.join(REPO, "renders", "brezovica", "planefit", BID); os.makedirs(RD, exist_ok=True)
spec = importlib.util.spec_from_file_location("model", os.path.join(WD, "model.py")); M = importlib.util.module_from_spec(spec); spec.loader.exec_module(M)
TJ = json.load(open(os.path.join(SC, "data", "transforms.json")))
FR = {os.path.basename(f["file_path"]): np.array(f["transform_matrix"], float) for f in TJ["frames"]}
W, H = TJ["w"], TJ["h"]; FX, FY, CX, CY = TJ["fl_x"], TJ["fl_y"], TJ["cx"], TJ["cy"]
ARG = sys.argv[2:]
INIT_ONLY = "--init" in ARG
MAXF = int(ARG[ARG.index("--max-frames") + 1]) if "--max-frames" in ARG else 90
EDGE_OK, IOU_OK = 4.0, 0.9


def opt(name, default=None):
    return ARG[ARG.index(name) + 1] if name in ARG else default


ACTIVE = opt("--active")            # comma list of param names / prefixes to fit (others fixed)
PARTS_FIT = opt("--parts")          # comma list of parts whose edges are matched (default all)
RADII_OPT = opt("--radii")


def log(*a):
    print(*a, flush=True)
    with open(os.path.join(WD, "fit.log"), "a") as f:
        print(*a, file=f)


# ------------------------------------------------------------------ geometry
def geom(x):
    P = M.todict(x); F, E = M.build(P); R, T = M.pose(P)
    Fw = [(nm, v @ R.T + T) for nm, v in F]
    Ew = {nm: (g, A @ R.T + T, B @ R.T + T) for nm, g, A, B in E}
    return Fw, Ew


def tris(Fw):
    out = []
    for nm, v in Fw:
        for i in range(1, len(v) - 1):
            out.append((v[0], v[i], v[i + 1]))
    return np.array(out)


def proj(w2c, X):
    pc = X @ w2c[:3, :3].T + w2c[:3, 3]; z = -pc[..., 2]
    return np.stack([FX * pc[..., 0] / np.maximum(z, 1e-6) + CX, -FY * pc[..., 1] / np.maximum(z, 1e-6) + CY], -1), z


def self_occluded(C, S, Tr):
    """ray C->S hits a model triangle closer than |S-C| - 0.05."""
    d = S - C; Ld = np.linalg.norm(d, axis=1); d = d / Ld[:, None]
    occ = np.zeros(len(S), bool)
    v0, e1, e2 = Tr[:, 0], Tr[:, 1] - Tr[:, 0], Tr[:, 2] - Tr[:, 0]
    for s0 in range(0, len(S), 1500):
        dd = d[s0:s0 + 1500, None, :]
        pv = np.cross(dd, e2[None]); det = np.einsum("mtk,tk->mt", pv, e1)
        ok = np.abs(det) > 1e-9; inv = np.where(ok, 1 / np.where(ok, det, 1), 0)
        tv = C - v0
        uu = np.einsum("mtk,tk->mt", pv, tv) * inv
        qv = np.cross(tv, e1)
        vv = np.einsum("mk,tk->mt", d[s0:s0 + 1500], qv) * inv
        tt = (qv * e2).sum(1)[None] * inv
        hit = ok & (uu >= 0) & (vv >= 0) & (uu + vv <= 1) & (tt > 0.05) & (tt < Ld[s0:s0 + 1500, None] - 0.05)
        occ[s0:s0 + 1500] = hit.any(1)
    return occ


# ------------------------------------------------------------------ frames + per-frame data
x0 = M.X0.copy()
if "--resume" in ARG:
    _pp = json.load(open(os.path.join(WD, "params.json")))["P"]
    x0 = np.array([_pp.get(n, v) for n, v in zip(M.NAMES, M.X0)], float)
    for n in M.NAMES:
        if n not in _pp:
            print("resume: new param", n, "init", M.todict(x0)[n])
Fw0, Ew0 = geom(x0)
allv = np.vstack([v for _, v in Fw0]); CEN = allv.mean(0)
R0, T0 = M.pose(M.todict(x0))
A = np.load(os.path.join(SC, "work", "world_xyz_op.npy"), mmap_mode="r")
sel = (np.abs(A[:, 0] - CEN[0]) < 90) & (np.abs(A[:, 1] - CEN[1]) < 90)
CL = np.asarray(A[sel]); CL = CL[CL[:, 3] > 0.3][:, :3].astype(np.float64)
loc = (CL - T0) @ R0                                   # local coords (initial pose) to drop own-building points
uvmax = np.abs(allv - T0) @ np.abs(R0)
own = (loc[:, 0] > -7.2) & (loc[:, 0] < 7.4) & (np.abs(loc[:, 1]) < 7.6) & (loc[:, 2] > 0.3) & (loc[:, 2] < 15.5)
own |= (loc[:, 0] >= 7.4) & (loc[:, 0] < 9.3) & (np.abs(loc[:, 1]) < 2.6) & (loc[:, 2] > 2.8) & (loc[:, 2] < 5.6)   # porch roof
CL = CL[~own]
log(f"== {BID} {time.strftime('%H:%M:%S')} occluder cloud {len(CL)} (own removed {int(own.sum())})")
ZS = 4


def occ_zbuf(c2w, w2c):
    uv, z = proj(w2c, CL); ok = (z > 0.5) & (uv[:, 0] >= 0) & (uv[:, 0] < W) & (uv[:, 1] >= 0) & (uv[:, 1] < H)
    d = np.linalg.norm(CL[ok] - c2w[:3, 3], axis=1)
    zb = np.full((H // ZS + 1, W // ZS + 1), np.inf, np.float32)
    np.minimum.at(zb, ((uv[ok, 1] // ZS).astype(int), (uv[ok, 0] // ZS).astype(int)), d.astype(np.float32))
    return ndimage.minimum_filter(zb, size=3)


def select_frames():
    cands = []
    for nm, c2w in FR.items():
        C = c2w[:3, 3]
        if np.linalg.norm(C[:2] - CEN[:2]) > 75:
            continue
        w2c = np.linalg.inv(c2w); uv, z = proj(w2c, allv)
        if (z < 1.5).any():
            continue
        ins = (uv[:, 0] > 3) & (uv[:, 0] < W - 3) & (uv[:, 1] > 3) & (uv[:, 1] < H - 3)
        if ins.mean() < 0.75:
            continue
        size = float(np.linalg.norm(uv.max(0) - uv.min(0)))
        if size < 380:
            continue
        cands.append((size, nm))
    log("candidate frames (in view, size>=380 px):", len(cands))
    out = []
    for size, nm in cands:
        c2w = FR[nm]; w2c = np.linalg.inv(c2w)
        zb = occ_zbuf(c2w, w2c)
        S = []
        for g, Aw, Bw in Ew0.values():
            for t in np.linspace(0.05, 0.95, 6):
                S.append(Aw + t * (Bw - Aw))
        S = np.array(S); uv, z = proj(w2c, S); d = np.linalg.norm(S - c2w[:3, 3], axis=1)
        ii = np.clip((uv[:, 1] // ZS).astype(int), 0, zb.shape[0] - 1); jj = np.clip((uv[:, 0] // ZS).astype(int), 0, zb.shape[1] - 1)
        selfv = ~self_occluded(c2w[:3, 3], S, tris(Fw0))
        vis = (zb[ii, jj] >= d - (0.3 + 0.01 * d))[selfv]          # scene occlusion only, among self-visible samples
        im = cv2.imread(os.path.join(SC, "data", "images", nm), cv2.IMREAD_GRAYSCALE)
        u0, v0 = np.maximum(uv.min(0).astype(int), 0); u1, v1 = np.minimum(uv.max(0).astype(int), [W, H])
        g = im[v0:v1, u0:u1]; f = 500.0 / max(g.shape); g = cv2.resize(g, None, fx=f, fy=f, interpolation=cv2.INTER_AREA)
        sharp = float(cv2.Laplacian(g, cv2.CV_64F).var())
        dv = c2w[:3, 3] - CEN
        out.append(dict(frame=nm, size=round(size), vis=round(float(vis.mean()), 3), sharp=round(sharp, 1),
                        az=round(float(np.degrees(np.arctan2(dv[1], dv[0]))), 1), el=round(float(np.degrees(np.arctan2(dv[2], np.linalg.norm(dv[:2])))), 1),
                        dist=round(float(np.linalg.norm(dv)), 1)))
    for o in out:
        if o["vis"] < 0.5 or o["sharp"] < 60:
            log("   drop", o)
    ok = [o for o in out if o["vis"] >= 0.5 and o["sharp"] >= 60]
    log("unoccluded (scene) >= 0.50 and sharp >= 60:", len(ok), "of", len(out))
    ok.sort(key=lambda o: -o["sharp"] * o["vis"] * min(o["size"] / 900, 1))
    pick = []
    for o in ok:                                       # keep all, but thin near-duplicates (< 4 deg az & el, same distance)
        pick.append(o)
        if len(pick) >= MAXF:
            break
    return pick


fj = os.path.join(WD, "frames.json")
if os.path.exists(fj) and "--reselect" not in ARG:
    FRAMES = json.load(open(fj))
else:
    FRAMES = select_frames(); json.dump(FRAMES, open(fj, "w"), indent=1)
log("frames used:", len(FRAMES))
for o in FRAMES:
    log(f"  {o['frame']} size {o['size']} vis {o['vis']} sharp {o['sharp']} az {o['az']} el {o['el']} dist {o['dist']}")

FD = []
for o in FRAMES:
    nm = o["frame"]; c2w = FR[nm]; w2c = np.linalg.inv(c2w)
    uv, z = proj(w2c, allv); u0, v0 = np.maximum(uv.min(0).astype(int) - 80, 0); u1, v1 = np.minimum(uv.max(0).astype(int) + 80, [W, H])
    im = cv2.imread(os.path.join(SC, "data", "images", nm))
    g = cv2.GaussianBlur(cv2.cvtColor(im[v0:v1, u0:u1], cv2.COLOR_BGR2GRAY).astype(np.float32), (0, 0), 1.0)
    gx, gy = cv2.Sobel(g, cv2.CV_32F, 1, 0, ksize=3) / 8, cv2.Sobel(g, cv2.CV_32F, 0, 1, ksize=3) / 8
    FD.append(dict(nm=nm, c2w=c2w, w2c=w2c, off=np.array([u0, v0]), gx=gx, gy=gy, zb=occ_zbuf(c2w, w2c)))
log("frame data loaded", time.strftime('%H:%M:%S'))


def bilin(a, x, y):
    h, w = a.shape; x = np.clip(x, 0, w - 1.001); y = np.clip(y, 0, h - 1.001)
    x0, y0 = x.astype(int), y.astype(int); fx, fy = x - x0, y - y0
    return a[y0, x0] * (1 - fx) * (1 - fy) + a[y0, x0 + 1] * fx * (1 - fy) + a[y0 + 1, x0] * (1 - fx) * fy + a[y0 + 1, x0 + 1] * fx * fy


def samples(fd, Fw, Ew, Tr, step=4.0):
    """visible samples of all model edges in one frame: list of (edge, t, uv, normal)."""
    C = fd["c2w"][:3, 3]; names, ts, Ss, nrms = [], [], [], []
    for nm, (g, Aw, Bw) in Ew.items():
        uv, z = proj(fd["w2c"], np.array([Aw, Bw]))
        if (z < 0.5).any():
            continue
        Lp = np.linalg.norm(uv[1] - uv[0])
        if Lp < 6:
            continue
        n = max(2, int(Lp / step)); t = np.linspace(0.03, 0.97, n) if Lp > 30 else np.linspace(0.15, 0.85, n)
        dd = (uv[1] - uv[0]) / Lp; nr = np.array([-dd[1], dd[0]])
        names += [nm] * n; ts.append(t); Ss.append(Aw[None] + t[:, None] * (Bw - Aw)[None]); nrms.append(np.repeat(nr[None], n, 0))
    if not names:
        return None
    t = np.concatenate(ts); S = np.vstack(Ss); nr = np.vstack(nrms); names = np.array(names)
    uv, z = proj(fd["w2c"], S); d = np.linalg.norm(S - C, axis=1)
    ins = (uv[:, 0] > 2) & (uv[:, 0] < W - 2) & (uv[:, 1] > 2) & (uv[:, 1] < H - 2)
    zb = fd["zb"]; ii = np.clip((uv[:, 1] // ZS).astype(int), 0, zb.shape[0] - 1); jj = np.clip((uv[:, 0] // ZS).astype(int), 0, zb.shape[1] - 1)
    vis_scene = zb[ii, jj] >= d - (0.3 + 0.01 * d)
    vis_self = ~self_occluded(C, S, Tr)
    return dict(names=names, t=t, S=S, uv=uv, nr=nr, ins=ins, vis=ins & vis_scene & vis_self, occ_scene=ins & ~vis_scene & vis_self)


def match(fd, sm, R):
    """gradient peak search along normals; polarity + straight-line consistency per edge. returns targets (nan = none)."""
    m = sm["vis"]; uv = sm["uv"][m]; nr = sm["nr"][m]; names = sm["names"][m]
    s = np.arange(-R, R + 0.01, 0.5); P = uv[:, None, :] + s[None, :, None] * nr[:, None, :] - fd["off"]
    gx = bilin(fd["gx"], P[..., 0], P[..., 1]); gy = bilin(fd["gy"], P[..., 0], P[..., 1])
    gn = gx * nr[:, None, 0] + gy * nr[:, None, 1]; mag = np.hypot(gx, gy) + 1e-6
    al = np.abs(gn) / mag > np.cos(np.radians(25))
    e = np.abs(gn) * al
    thr = max(4.0, 0.15 * np.percentile(e.max(1), 90)) if len(e) else 4.0
    pk = np.zeros_like(e, bool); pk[:, 1:-1] = (e[:, 1:-1] >= e[:, :-2]) & (e[:, 1:-1] > e[:, 2:]) & (e[:, 1:-1] > thr)
    sig = R / 2.0
    score = np.where(pk, e * np.exp(-0.5 * (s[None] / sig) ** 2), 0)
    tgt = np.full((len(uv), 2), np.nan); sign = np.zeros(len(uv))
    best = score.argmax(1); has = score[np.arange(len(uv)), best] > 0
    sign[has] = np.sign(gn[np.arange(len(uv)), best][has])
    # polarity per edge: keep the majority sign, re-pick among peaks of that sign
    for nm in np.unique(names):
        k = np.flatnonzero((names == nm) & has)
        if len(k) == 0:
            continue
        sg = 1 if (sign[k] > 0).sum() >= (sign[k] < 0).sum() else -1
        kk = np.flatnonzero(names == nm)
        sc2 = np.where(np.sign(gn[kk]) == sg, score[kk], 0); b2 = sc2.argmax(1); ok = sc2[np.arange(len(kk)), b2] > 0
        best[kk] = b2; has[kk] = ok
    # subpixel
    i = np.arange(len(uv)); b = np.clip(best, 1, len(s) - 2)
    y0, y1, y2 = e[i, b - 1], e[i, b], e[i, b + 1]; den = y0 - 2 * y1 + y2
    off = np.where(np.abs(den) > 1e-9, 0.5 * (y0 - y2) / np.where(np.abs(den) > 1e-9, den, 1), 0) * 0.5
    sb = s[b] + np.clip(off, -0.5, 0.5)
    tgt[has] = uv[has] + sb[has, None] * nr[has]
    # straight-line consistency (RANSAC per edge)
    for nm in np.unique(names):
        kk = np.flatnonzero((names == nm) & has)
        if len(kk) < 3:
            tgt[kk] = np.nan; continue
        p = tgt[kk]; best_in = None
        rng = np.random.default_rng(len(kk))
        for _ in range(40):
            a, c = rng.choice(len(kk), 2, replace=False)
            dv = p[c] - p[a]; Ln = np.linalg.norm(dv)
            if Ln < 4:
                continue
            nn = np.array([-dv[1], dv[0]]) / Ln; dist = np.abs((p - p[a]) @ nn)
            inl = dist < 1.5
            if best_in is None or inl.sum() > best_in.sum():
                best_in = inl
        if best_in is None or best_in.sum() < max(3, 0.4 * len(kk)):
            tgt[kk] = np.nan; continue
        tgt[kk[~best_in]] = np.nan
    out = np.full((len(sm["uv"]), 2), np.nan); out[np.flatnonzero(m)] = tgt
    return out


def build_matches(x, R):
    Fw, Ew = geom(x); Tr = tris(Fw); rows = []
    keep_parts = set(PARTS_FIT.split(",")) if PARTS_FIT else None
    for fi, fd in enumerate(FD):
        sm = samples(fd, Fw, Ew, Tr)
        if sm is None:
            continue
        use = np.array([M.GROUP_W.get(Ew[n][0], 1.0) > 0 and (keep_parts is None or M.part_of(n) in keep_parts) for n in sm["names"]])
        sm["vis"] = sm["vis"] & use
        tg = match(fd, sm, R); ok = np.isfinite(tg[:, 0])
        for nm, t, tt, nr in zip(sm["names"][ok], sm["t"][ok], tg[ok], sm["nr"][ok]):
            rows.append((fi, nm, t, tt[0], tt[1], nr[0], nr[1], Ew[nm][0]))
    return rows


def residual_fn(rows):
    fi = np.array([r[0] for r in rows]); en = [r[1] for r in rows]; t = np.array([r[2] for r in rows])
    tg = np.array([[r[3], r[4]] for r in rows]); nr = np.array([[r[5], r[6]] for r in rows])
    w = np.array([M.GROUP_W.get(r[7], 1.0) for r in rows])
    Rm = np.array([FD[i]["w2c"][:3, :3] for i in range(len(FD))])[fi]; tm = np.array([FD[i]["w2c"][:3, 3] for i in range(len(FD))])[fi]
    names = sorted(set(en)); idx = {n: i for i, n in enumerate(names)}; ei = np.array([idx[n] for n in en])

    def f(x):
        P = M.todict(x); F, E = M.build(P); R, T = M.pose(P)
        d = {nm: (A, B) for nm, g, A, B in E}
        AB = np.array([[d[n][0], d[n][1]] if n in d else [[np.nan] * 3] * 2 for n in names])
        Aw = AB[:, 0] @ R.T + T; Bw = AB[:, 1] @ R.T + T
        X = Aw[ei] + t[:, None] * (Bw[ei] - Aw[ei])
        pc = np.einsum("mij,mj->mi", Rm, X) + tm; z = -pc[:, 2]
        uv = np.stack([FX * pc[:, 0] / z + CX, -FY * pc[:, 1] / z + CY], 1)
        r = ((uv - tg) * nr).sum(1) * w
        r = np.nan_to_num(r, nan=0.0)
        pr = [(fn(P) - tv) / sg * 2.0 for fn, tv, sg in M.PRIORS]
        return np.concatenate([r, pr])
    return f


# ------------------------------------------------------------------ evaluation + overlays
def canny_dt(fd):
    im = cv2.imread(os.path.join(SC, "data", "images", fd["nm"]))
    u0, v0 = fd["off"]; h, w = fd["gx"].shape
    g = cv2.cvtColor(im[v0:v0 + h, u0:u0 + w], cv2.COLOR_BGR2GRAY)
    ce = cv2.Canny(cv2.GaussianBlur(g, (0, 0), 1.2), 30, 80) > 0
    ang = (np.degrees(np.arctan2(fd["gy"], fd["gx"])) + 180) % 180         # gradient direction (= edge normal)
    b = (ang // 22.5).astype(int) % 8
    dts = []
    for k in range(8):
        mk = ce & ((b == k) | (b == (k + 1) % 8) | (b == (k - 1) % 8))
        dts.append(ndimage.distance_transform_edt(~mk).astype(np.float32))
    return im, ce, np.array(dts), ndimage.distance_transform_edt(~ce).astype(np.float32)


_SPLAT = {}
BRANCH = None                       # {frame: bool mask (crop coords)} set when --branch-mask is given


def splat_sil(fd, Fw):
    sys.path.insert(0, os.path.join(SC, "tools")); import align_eval as AE
    if "sp" not in _SPLAT:
        foot = np.vstack([v[:, :2] for _, v in Fw]); from scipy.spatial import ConvexHull
        hv = foot[ConvexHull(foot).vertices]; c = hv.mean(0); hv = hv + (hv - c) / np.linalg.norm(hv - c, axis=1, keepdims=True) * 0.3
        zmax = max(v[:, 2].max() for _, v in Fw) + 0.5
        _SPLAT["sp"] = AE.splat_subset(f"{BID}_planefit", hv, zmax)
    return AE.splat_mask(_SPLAT["sp"], fd["w2c"])


def clip_z(v, z0):
    out = []; m = len(v)
    for i in range(m):
        a, b = v[i], v[(i + 1) % m]; fa, fb = a[2] - z0, b[2] - z0
        if fa >= 0:
            out.append(a)
        if fa * fb < 0:
            out.append(a + (b - a) * (fa / (fa - fb)))
    return np.array(out)


def model_sil(fd, Fw, z0=0.3):
    mk = np.zeros((H, W), np.uint8)
    for nm, v in Fw:
        vv = clip_z(v, z0)
        if len(vv) < 3:
            continue
        uv, z = proj(fd["w2c"], vv)
        if (z < 0.3).any():
            continue
        cv2.fillPoly(mk, [np.round(uv * 16).astype(np.int32)], 1, shift=4)
    return mk > 0


GROUPS = ["eave", "fascia", "fascia_v", "ridge", "hip", "valley", "wall_corner", "wall_top", "roof_wall", "ground", "chimney"]


def evaluate(x, tag, overlays=True):
    Fw, Ew = geom(x); Tr = tris(Fw); res = {}
    for fd in FD:
        sm = samples(fd, Fw, Ew, Tr, step=2.0)
        im, ce, dts, dtu = canny_dt(fd)
        m = sm["vis"]; uvl = sm["uv"] - fd["off"]
        h, w = dtu.shape; xi = np.clip(np.round(uvl[:, 0]).astype(int), 0, w - 1); yi = np.clip(np.round(uvl[:, 1]).astype(int), 0, h - 1)
        ang = (np.degrees(np.arctan2(sm["nr"][:, 1], sm["nr"][:, 0])) + 180) % 180; b = (ang // 22.5).astype(int) % 8
        dor = dts[b, yi, xi]; dun = dtu[yi, xi]
        inside = (uvl[:, 0] >= 0) & (uvl[:, 0] < w) & (uvl[:, 1] >= 0) & (uvl[:, 1] < h)
        m &= inside
        groups = np.array([Ew[n][0] for n in sm["names"]])
        m &= ~np.isin(groups, list(M.NO_SCORE_GROUPS))
        # evidence-only edges: scored only where the photo shows a consistent line along them (matcher, R=4)
        ev = np.array([n.startswith(M.EVIDENCE_ONLY) for n in sm["names"]])
        if ev.any():
            tg = match(fd, dict(sm, vis=sm["vis"] & ev), 4.0)
            for n in np.unique(sm["names"][ev & m]):
                k = sm["names"] == n
                if np.isfinite(tg[k, 0]).mean() < 0.5:
                    m &= ~k
        if BRANCH is not None:
            bm = BRANCH.get(fd["nm"])
            if bm is not None:
                m &= ~bm[yi, xi]
        msil = model_sil(fd, Fw); ssil = splat_sil(fd, Fw)
        iou = float((msil & ssil).sum() / max((msil | ssil).sum(), 1))
        r = dict(edge_med=round(float(np.median(dor[m])), 2) if m.any() else None,
                 edge_med_unoriented=round(float(np.median(dun[m])), 2) if m.any() else None,
                 support4=round(float((dor[m] <= 4).mean()), 3) if m.any() else None, n_vis=int(m.sum()), n_all=int(len(m)),
                 iou=round(iou, 3), groups={})
        for gname in GROUPS:
            k = m & (groups == gname)
            if k.sum() >= 10:
                r["groups"][gname] = [round(float(np.median(dor[k])), 2), int(k.sum())]
        parts = np.array([M.part_of(n) for n in sm["names"]]); r["parts"] = {}
        for pn in np.unique(parts[m]):
            k = m & (parts == pn)
            if k.sum() >= 10:
                r["parts"][pn] = [round(float(np.median(dor[k])), 2), int(k.sum()), round(float((dor[k] <= 4).mean()), 3)]
        r["pass"] = bool(r["edge_med"] is not None and r["edge_med"] <= EDGE_OK and iou >= IOU_OK)
        # per-edge medians (for the list of bad edges)
        pe = {}
        for nm in np.unique(sm["names"][m]):
            k = m & (sm["names"] == nm)
            if k.sum() >= 5:
                pe[nm] = round(float(np.median(dor[k])), 2)
        r["edges"] = pe
        res[fd["nm"]] = r
        if overlays:
            ov = im[fd["off"][1]:fd["off"][1] + h, fd["off"][0]:fd["off"][0] + w].copy()
            ov = (ov * 0.75).astype(np.uint8)
            for sil, col in ((ssil, (255, 0, 255)), (msil, (255, 255, 0))):
                cs, _ = cv2.findContours(sil[fd["off"][1]:fd["off"][1] + h, fd["off"][0]:fd["off"][0] + w].astype(np.uint8), cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_NONE)
                cv2.drawContours(ov, cs, -1, col, 1)
            for i in range(len(uvl)):
                if not inside[i]:
                    continue
                p = (min(int(round(uvl[i, 0])), w - 1), min(int(round(uvl[i, 1])), h - 1))
                if m[i]:
                    d = dor[i]; col = (0, 220, 0) if d <= 2 else (0, 220, 255) if d <= 4 else (0, 0, 255)
                    cv2.circle(ov, p, 1, col, -1)
                else:
                    ov[p[1], p[0]] = (150, 150, 150)
            hdr = f"{BID} {fd['nm']} edge {r['edge_med']} px (unor {r['edge_med_unoriented']}) sup4 {r['support4']} IoU {r['iou']} {'PASS' if r['pass'] else 'FAIL'} [{tag}]"
            cv2.rectangle(ov, (0, 0), (ov.shape[1], 22), (0, 0, 0), -1); cv2.putText(ov, hdr, (4, 16), cv2.FONT_HERSHEY_SIMPLEX, 0.5, (255, 255, 255), 1)
            cv2.imwrite(os.path.join(RD, f"{fd['nm'][:-4]}_{tag}.jpg"), ov, [cv2.IMWRITE_JPEG_QUALITY, 90])
    return res


def summary(res, tag):
    em = [r["edge_med"] for r in res.values() if r["edge_med"] is not None]; io = [r["iou"] for r in res.values()]
    npass = sum(r["pass"] for r in res.values())
    log(f"[{tag}] frames {len(res)} PASS {npass} | edge med-of-med {np.median(em):.2f} max {max(em):.2f} | IoU min {min(io):.3f} med {np.median(io):.3f}")
    allp = sorted({p for r in res.values() for p in r.get("parts", {})})
    for pn in allp:
        v = [r["parts"][pn] for r in res.values() if pn in r.get("parts", {})]
        med = [a[0] for a in v]
        log(f"   part {pn:16s} frames {len(v):2d} | median {np.median(med):.2f} px | worst frame {max(med):.2f} | frames <=4px {sum(m <= 4 for m in med)}/{len(v)}")
    return npass


ZONE = {"W03": "W03_parish_house"}.get(BID, BID)


def push_blender(frame_view=False):
    """show the current model in the open Blender session (W03_planes); never fatal."""
    import subprocess
    bl = os.path.join(SC, "tools", "bl.py")
    try:
        r = subprocess.run([sys.executable, bl, os.path.join(SC, "tools", "live_planefit.py"), "--", f"ID={BID}", f"ZONE={ZONE}"],
                           capture_output=True, text=True, timeout=120)
        msg = (r.stdout.strip().splitlines() or ["?"])[0]
        if frame_view:
            subprocess.run([sys.executable, bl, os.path.join(SC, "tools", "live_view_obj.py"), "--", f"OBJ={BID}_planes"], capture_output=True, timeout=60)
        log("   blender:", msg)
    except Exception as ex:
        log("   blender push failed:", ex)


def save(x, tag):
    P = M.todict(x)
    json.dump({"x": list(map(float, x)), "P": {k: round(float(v), 4) for k, v in P.items()}, "tag": tag}, open(os.path.join(WD, "params.json"), "w"), indent=1)
    Fw, Ew = geom(x)
    json.dump({nm: {"group": g, "a": [round(float(c), 3) for c in A], "b": [round(float(c), 3) for c in B]} for nm, (g, A, B) in Ew.items()},
              open(os.path.join(WD, "corners.json"), "w"), indent=1)
    json.dump({nm: np.round(v, 4).tolist() for nm, v in Fw}, open(os.path.join(WD, "faces.json"), "w"))


if INIT_ONLY:
    res = evaluate(x0, "init"); summary(res, "init")
    json.dump(res, open(os.path.join(WD, "metrics_init.json"), "w"), indent=1)
    sys.exit(0)

x = x0.copy()
save(x, "start"); push_blender(frame_view=True)
RADII = [float(r) for r in RADII_OPT.split(",")] if RADII_OPT else ([8, 6, 4, 4] if "--resume" in ARG else [24, 16, 10, 7, 5, 4, 4])
act = np.ones(len(x0), bool) if not ACTIVE else np.array([any(n == a or n.startswith(a) for a in ACTIVE.split(",")) for n in M.NAMES])
log("active params:", [n for n, a in zip(M.NAMES, act) if a])
for it, R in enumerate(RADII):
    t0 = time.time(); rows = build_matches(x, R)
    f_full = residual_fn(rows); xf = x.copy()

    def f(xa):
        xx = xf.copy(); xx[act] = xa; return f_full(xx)
    r0 = f(x[act])
    lo, hi = M.LO[act], M.HI[act]; xa0 = np.clip(x[act], lo + 1e-9, hi - 1e-9)
    sol = least_squares(f, xa0, bounds=(lo, hi), loss="soft_l1", f_scale=1.5, x_scale="jac", max_nfev=60, diff_step=1e-6)
    x = xf.copy(); x[act] = sol.x
    r1 = f(x[act])
    log(f"it {it} R {R} matches {len(rows)} | med|r| {np.median(np.abs(r0[:len(rows)])):.2f} -> {np.median(np.abs(r1[:len(rows)])):.2f} | nfev {sol.nfev} {time.time() - t0:.0f}s")
    dx = {n: round(float(v), 3) for n, v in zip(M.NAMES, x)}
    log("   ", dx)
    save(x, f"it{it}"); push_blender()
TAG = opt("--tag", "fit")
if "--no-eval" in ARG:
    log(f"[{TAG}] done (no evaluation)"); sys.exit(0)
res = evaluate(x, TAG); npass = summary(res, TAG)
json.dump(res, open(os.path.join(WD, "metrics.json"), "w"), indent=1)
json.dump(res, open(os.path.join(WD, f"metrics_{TAG}.json"), "w"), indent=1)
