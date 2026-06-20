import argparse, json
from pathlib import Path
import numpy as np
import matplotlib.pyplot as plt

HALPE_26 = {
	"Nose": 0, "LEye": 1, "REye": 2, "LEar": 3, "REar": 4,
	"LShoulder": 5, "RShoulder": 6, "LElbow": 7, "RElbow": 8,
	"LWrist": 9, "RWrist": 10,
	"LHip": 11, "RHip": 12, "LKnee": 13, "RKnee": 14,
	"LAnkle": 15, "RAnkle": 16,
	"Head": 17, "Neck": 18, "Hip": 19,
	"LBigToe": 20, "RBigToe": 21, "LSmallToe": 22, "RSmallToe": 23,
	"LHeel": 24, "RHeel": 25,
}


def load_xy(json_dir, indices):
	files = sorted(Path(json_dir).glob("*.json"))
	n = len(files)
	out = {k: np.full((n, 2), np.nan) for k in indices}
	for i, f in enumerate(files):
		data = json.load(open(f))
		ppl = data.get("people", [])
		if not ppl:
			continue
		kp = ppl[0].get("pose_keypoints_2d") or []
		for label, idx in indices.items():
			base = idx * 3
			if base + 2 < len(kp) and kp[base + 2] > 0:
				out[label][i] = [kp[base], kp[base + 1]]
	return out, n


def camera_short_name(folder_name):
	for tok in folder_name.split("_"):
		if tok.startswith("pi-cam-"):
			return tok
	return folder_name


def main():
	parser = argparse.ArgumentParser(description="Plot L/R keypoint separation per camera per frame.")
	parser.add_argument("--pose-dir", default=r"C:\Users\xiaob\Documents\mocap_data\clamp1\squat_15s\pose")
	parser.add_argument("--pair", default="LAnkle,RAnkle",
	                    help="Comma-separated L,R HALPE_26 names (default: LAnkle,RAnkle)")
	parser.add_argument("--collapse-threshold", type=float, default=20.0,
	                    help="Below this many px between L and R, flag as suspicious L/R collapse")
	parser.add_argument("--out", default=None)
	parser.add_argument("--no-show", action="store_true")
	args = parser.parse_args()

	pair = [s.strip() for s in args.pair.split(",")]
	if len(pair) != 2 or any(p not in HALPE_26 for p in pair):
		raise SystemExit(f"--pair must be two valid HALPE_26 names, got {pair}")
	L_name, R_name = pair
	indices = {L_name: HALPE_26[L_name], R_name: HALPE_26[R_name]}

	pose_dir = Path(args.pose_dir)
	cam_dirs = sorted(d for d in pose_dir.iterdir() if d.is_dir())

	if args.out:
		out_path = Path(args.out)
	else:
		out_path = pose_dir.parent / "diagnostics" / f"{L_name}_{R_name}_consistency.png"
	out_path.parent.mkdir(parents=True, exist_ok=True)

	results = {}
	for d in cam_dirs:
		xy, n = load_xy(d, indices)
		L = xy[L_name]; R = xy[R_name]
		dx = np.abs(L[:, 0] - R[:, 0])
		dy = np.abs(L[:, 1] - R[:, 1])
		dist = np.sqrt(dx**2 + dy**2)
		results[camera_short_name(d.name)] = {"dx": dx, "dy": dy, "dist": dist, "n": n}

	print(f"{'camera':<12}{'metric':<8}{'median':>8}{'p10':>8}{'min':>8}{'<thresh':>10}")
	print("-" * 54)
	for cam, r in results.items():
		d = r["dist"]; dv = d[~np.isnan(d)]
		med = np.median(dv); p10 = np.percentile(dv, 10); mn = np.min(dv)
		below = 100 * np.mean(dv < args.collapse_threshold)
		print(f"{cam:<12}{'dist':<8}{med:>8.1f}{p10:>8.1f}{mn:>8.1f}{below:>9.1f}%")
		dx = r["dx"]; dxv = dx[~np.isnan(dx)]
		print(f"{cam:<12}{'|dx|':<8}{np.median(dxv):>8.1f}{np.percentile(dxv, 10):>8.1f}{np.min(dxv):>8.1f}")
		print()

	n_cams = len(results)
	fig, axes = plt.subplots(2, n_cams, figsize=(5 * n_cams, 6), sharex=True, sharey="row")
	if n_cams == 1:
		axes = axes.reshape(2, 1)
	for col, (cam, r) in enumerate(results.items()):
		frames = np.arange(r["n"])
		axes[0, col].plot(frames, r["dist"], color="tab:purple", linewidth=1, label="‖L−R‖")
		axes[0, col].axhline(args.collapse_threshold, color="red", linestyle="--", alpha=0.6,
		                      label=f"collapse < {args.collapse_threshold:g}px")
		axes[1, col].plot(frames, r["dx"], color="tab:cyan", linewidth=1, label="|Lx−Rx|")
		axes[1, col].axhline(args.collapse_threshold, color="red", linestyle="--", alpha=0.6)
		axes[0, col].set_title(cam)
		axes[1, col].set_xlabel("frame")
		for ax in axes[:, col]:
			ax.grid(True, alpha=0.3)
	axes[0, 0].set_ylabel("L–R distance (px)")
	axes[1, 0].set_ylabel("|Lx − Rx| (px)")
	axes[0, -1].legend(loc="upper right", fontsize=8)
	axes[1, -1].legend(loc="upper right", fontsize=8)

	fig.suptitle(f"{L_name} ↔ {R_name} separation — {pose_dir.parent.name}", fontsize=13)
	fig.tight_layout(rect=(0, 0, 1, 0.96))
	fig.savefig(out_path, dpi=120)
	print(f"Saved: {out_path}")

	if not args.no_show:
		plt.show()


if __name__ == "__main__":
	main()
