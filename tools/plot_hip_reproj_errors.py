import argparse, json, tomllib
from pathlib import Path
import numpy as np
import cv2
import matplotlib.pyplot as plt

KEYPOINTS_HALPE = {"LHip": 11, "RHip": 12, "Hip": 19}
HIPS = ["LHip", "RHip", "Hip"]


def load_calib(path):
	data = tomllib.loads(Path(path).read_text())
	cams = sorted(k for k in data if k != "metadata")
	out = []
	for cam in cams:
		c = data[cam]
		out.append({
			"name": cam,
			"K": np.array(c["matrix"], dtype=float),
			"dist": np.array(c["distortions"], dtype=float),
			"rvec": np.array(c["rotation"], dtype=float),
			"tvec": np.array(c["translation"], dtype=float),
		})
	return out


def load_trc(path, markers_wanted):
	lines = Path(path).read_text().splitlines()
	header = lines[3].split("\t")
	marker_names = [m for m in header[2:] if m.strip()]
	data_lines = [l for l in lines[6:] if l.strip()]
	n_frames = len(data_lines)
	arr = np.full((n_frames, len(marker_names), 3), np.nan)
	for i, line in enumerate(data_lines):
		vals = line.split("\t")[2:]
		for j in range(len(marker_names)):
			try:
				arr[i, j, 0] = float(vals[3 * j])
				arr[i, j, 1] = float(vals[3 * j + 1])
				arr[i, j, 2] = float(vals[3 * j + 2])
			except (ValueError, IndexError):
				pass
	# TRC stores Y-up: (X_trc, Y_trc, Z_trc) = (Y_world, Z_world, X_world). Undo to get world Z-up.
	arr_world = arr[..., [2, 0, 1]]
	return {name: arr_world[:, marker_names.index(name), :] for name in markers_wanted}, n_frames


def load_detections_2d(json_dir):
	files = sorted(Path(json_dir).glob("*.json"))
	n = len(files)
	out = {k: np.full((n, 3), np.nan) for k in KEYPOINTS_HALPE}
	for i, f in enumerate(files):
		data = json.load(open(f))
		ppl = data.get("people", [])
		if not ppl:
			continue
		kp = ppl[0].get("pose_keypoints_2d") or []
		for label, idx in KEYPOINTS_HALPE.items():
			base = idx * 3
			if base + 2 < len(kp) and kp[base + 2] > 0:
				out[label][i] = [kp[base], kp[base + 1], kp[base + 2]]
	return out, n


def reproject(P_world, K, dist, rvec, tvec):
	out = np.full((P_world.shape[0], 2), np.nan)
	valid = ~np.isnan(P_world).any(axis=1)
	if valid.any():
		pts = P_world[valid].reshape(-1, 1, 3).astype(float)
		proj, _ = cv2.projectPoints(pts, rvec.astype(float), tvec.astype(float), K, dist)
		out[valid] = proj.reshape(-1, 2)
	return out


def main():
	parser = argparse.ArgumentParser(description="Plot per-camera reprojection error for hip keypoints.")
	parser.add_argument("--pose-dir", default=r"C:\Users\xiaob\Documents\mocap_data\clamp1\squat_15s\pose")
	parser.add_argument("--calib", default=None, help="Calib_*.toml (auto from <session>/calibration/ if omitted)")
	parser.add_argument("--trc", default=None, help=".trc file (auto from <trial>/pose-3d/ if omitted)")
	parser.add_argument("--threshold", type=float, default=15.0, help="reproj_error_threshold_triangulation overlay (px)")
	parser.add_argument("--ylim", type=float, default=None, help="Cap y-axis at this many px (default auto)")
	parser.add_argument("--out", default=None)
	parser.add_argument("--no-show", action="store_true")
	args = parser.parse_args()

	pose_dir = Path(args.pose_dir)
	trial_dir = pose_dir.parent
	session_dir = trial_dir.parent

	if args.calib is None:
		calibs = list((session_dir / "calibration").glob("Calib_*.toml"))
		if not calibs:
			raise SystemExit(f"No Calib_*.toml under {session_dir/'calibration'}")
		args.calib = max(calibs, key=lambda p: p.stat().st_ctime)
	if args.trc is None:
		trcs = list((trial_dir / "pose-3d").glob("*.trc"))
		trcs = [t for t in trcs if "_filt" not in t.name] or trcs
		if not trcs:
			raise SystemExit(f"No .trc under {trial_dir/'pose-3d'}")
		args.trc = trcs[0]

	print(f"calib: {args.calib}")
	print(f"trc:   {args.trc}")

	cams_calib = load_calib(args.calib)
	cam_dirs = sorted(d for d in pose_dir.iterdir() if d.is_dir())
	if len(cam_dirs) != len(cams_calib):
		raise SystemExit(f"Mismatch: {len(cam_dirs)} pose dirs vs {len(cams_calib)} calib cams")

	trc_3d, n_trc = load_trc(args.trc, HIPS)
	print(f"trc frames: {n_trc}")

	results = {}
	for cam_dir, calib in zip(cam_dirs, cams_calib):
		cam_label = cam_dir.name.split("_")[0]
		det, n_det = load_detections_2d(cam_dir)
		n = min(n_det, n_trc)
		errs = {}
		for kp in HIPS:
			proj = reproject(trc_3d[kp][:n], calib["K"], calib["dist"], calib["rvec"], calib["tvec"])
			diff = proj - det[kp][:n, :2]
			errs[kp] = np.sqrt((diff ** 2).sum(axis=1))
		results[cam_label] = errs

	# Stats table
	print(f"\n{'camera':<12}{'keypoint':<8}{'median':>8}{'p75':>8}{'p95':>8}{'max':>8}{'>thresh':>10}")
	print("-" * 62)
	for cam, errs in results.items():
		for kp in HIPS:
			e = errs[kp]
			ev = e[~np.isnan(e)]
			med = np.median(ev); p75, p95 = np.percentile(ev, [75, 95]); mx = np.max(ev)
			pct_over = 100 * np.mean(ev > args.threshold)
			print(f"{cam:<12}{kp:<8}{med:>8.1f}{p75:>8.1f}{p95:>8.1f}{mx:>8.1f}{pct_over:>9.1f}%")
		print()

	# Plot
	n_cams = len(results)
	fig, axes = plt.subplots(3, n_cams, figsize=(5 * n_cams, 9), sharex=True, sharey=True)
	colors = {"LHip": "tab:blue", "RHip": "tab:orange", "Hip": "tab:green"}
	for col, (cam, errs) in enumerate(results.items()):
		for row, kp in enumerate(HIPS):
			ax = axes[row, col]
			ax.plot(errs[kp], color=colors[kp], linewidth=1, label=kp)
			ax.axhline(args.threshold, color="red", linestyle="--", alpha=0.6,
			           label=f"thresh {args.threshold:g}px" if row == 0 and col == n_cams - 1 else None)
			ax.grid(True, alpha=0.3)
			if col == 0:
				ax.set_ylabel(f"{kp} err (px)")
			if row == 0:
				ax.set_title(cam)
			if args.ylim is not None:
				ax.set_ylim(0, args.ylim)
		axes[-1, col].set_xlabel("frame")
	axes[0, -1].legend(loc="upper right", fontsize=8)
	fig.suptitle(f"Per-camera reprojection error (hip keypoints) — {trial_dir.name}", fontsize=13)
	fig.tight_layout(rect=(0, 0, 1, 0.97))

	out_path = Path(args.out) if args.out else trial_dir / "diagnostics" / "hip_reproj_errors.png"
	out_path.parent.mkdir(parents=True, exist_ok=True)
	fig.savefig(out_path, dpi=120)
	print(f"Saved: {out_path}")

	if not args.no_show:
		plt.show()


if __name__ == "__main__":
	main()
