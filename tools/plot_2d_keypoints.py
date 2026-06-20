import argparse, json
from pathlib import Path
import numpy as np
import matplotlib.pyplot as plt

# HALPE_26 keypoint indices (Pose2Sim 'Body_with_feet' model)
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


def load_frames(json_dir, keypoints):
	files = sorted(Path(json_dir).glob("*.json"))
	n = len(files)
	out = {k: (np.full(n, np.nan), np.full(n, np.nan), np.full(n, np.nan)) for k in keypoints}
	for i, f in enumerate(files):
		with open(f) as fh:
			data = json.load(fh)
		people = data.get("people", [])
		if not people:
			continue
		kp = people[0].get("pose_keypoints_2d") or []
		for label, idx in keypoints.items():
			base = idx * 3
			if base + 2 >= len(kp):
				continue
			x, y, c = kp[base], kp[base + 1], kp[base + 2]
			if c <= 0:
				continue
			out[label][0][i], out[label][1][i], out[label][2][i] = x, y, c
	return out, n


def camera_short_name(folder_name):
	for tok in folder_name.split("_"):
		if tok.startswith("pi-cam-"):
			return tok
	return folder_name


def parse_keypoints(arg):
	names = [s.strip() for s in arg.split(",") if s.strip()]
	missing = [n for n in names if n not in HALPE_26]
	if missing:
		raise SystemExit(f"Unknown HALPE_26 keypoint(s): {missing}. Valid names: {sorted(HALPE_26)}")
	return {n: HALPE_26[n] for n in names}


def main():
	parser = argparse.ArgumentParser(description="Plot 2D keypoints (x, y, confidence) per camera per frame.")
	parser.add_argument("--pose-dir", default=r"C:\Users\xiaob\Documents\mocap_data\clamp1\squat_15s\pose",
	                    help="Directory containing one *_json subfolder per camera")
	parser.add_argument("--keypoints", default="LHip,RHip,Hip",
	                    help="Comma-separated HALPE_26 keypoint names (default: LHip,RHip,Hip)")
	parser.add_argument("--out", default=None,
	                    help="Output PNG (default: <trial>/diagnostics/<kp-list>_2d.png)")
	parser.add_argument("--no-show", action="store_true")
	args = parser.parse_args()

	keypoints = parse_keypoints(args.keypoints)
	kp_labels = list(keypoints)

	pose_dir = Path(args.pose_dir)
	cam_dirs = sorted(d for d in pose_dir.iterdir() if d.is_dir())
	if not cam_dirs:
		raise SystemExit(f"No camera subfolders found under {pose_dir}")

	if args.out:
		out_path = Path(args.out)
	else:
		stem = "_".join(kp_labels) + "_2d"
		out_path = pose_dir.parent / "diagnostics" / f"{stem}.png"
	out_path.parent.mkdir(parents=True, exist_ok=True)

	per_cam = {}
	for d in cam_dirs:
		series, n_frames = load_frames(d, keypoints)
		per_cam[camera_short_name(d.name)] = (series, n_frames)
		print(f"{d.name}: {n_frames} frames")

	# Color cycle: tab10 covers up to 10 distinct labels
	palette = plt.get_cmap("tab10").colors
	colors = {label: palette[i % len(palette)] for i, label in enumerate(kp_labels)}

	n_cams = len(per_cam)
	fig, axes = plt.subplots(3, n_cams, figsize=(5 * n_cams, 9), sharex=True)
	if n_cams == 1:
		axes = axes.reshape(3, 1)

	for col, (cam, (series, n)) in enumerate(per_cam.items()):
		frames = np.arange(n)
		for label in kp_labels:
			x, y, c = series[label]
			axes[0, col].plot(frames, x, color=colors[label], label=label, linewidth=1)
			axes[1, col].plot(frames, y, color=colors[label], label=label, linewidth=1)
			axes[2, col].plot(frames, c, color=colors[label], label=label, linewidth=1)
		axes[0, col].set_title(cam)
		axes[2, col].set_xlabel("frame")
		axes[2, col].set_ylim(0, 1.2)

	axes[0, 0].set_ylabel("x (px)")
	axes[1, 0].set_ylabel("y (px)")
	axes[2, 0].set_ylabel("confidence")
	axes[0, -1].legend(loc="upper right", fontsize=8)

	for ax in axes.flat:
		ax.grid(True, alpha=0.3)

	fig.suptitle(f"{', '.join(kp_labels)} — {pose_dir.parent.name}", fontsize=13)
	fig.tight_layout(rect=(0, 0, 1, 0.97))
	fig.savefig(out_path, dpi=120)
	print(f"\nSaved: {out_path}")

	if not args.no_show:
		plt.show()


if __name__ == "__main__":
	main()
