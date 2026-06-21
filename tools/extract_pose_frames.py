"""Extract diagnostic frames from raw videos with custom keypoint overlays from JSON.

Reads each camera's raw video and per-frame OpenPose JSON, draws keypoints with
confidence-based colour (red → yellow → green) onto each frame, and saves to
per-camera folders. Optionally highlight a subset of keypoints with name + score labels.
"""

import argparse, json
from pathlib import Path
import cv2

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
HALPE_26_NAMES = {v: k for k, v in HALPE_26.items()}


def short_name(base_name):
	for tok in base_name.split("_"):
		if tok.startswith("pi-cam-"):
			return tok
	return base_name


def conf_to_color(c):
	"""Map confidence in [0, 1] to BGR. Red at 0 → yellow at 0.5 → green at 1."""
	c = max(0.0, min(1.0, c))
	if c < 0.5:
		return (0, int(c * 2 * 255), 255)            # red → yellow
	return (0, 255, int((1 - c) * 2 * 255))          # yellow → green


def draw_overlay(img, kp_flat, highlighted, alpha=0.5):
	"""Draw HALPE_26 keypoints with translucent markers (alpha-blended) + opaque labels."""
	markers = []
	for idx in range(26):
		base = idx * 3
		if base + 2 >= len(kp_flat):
			break
		x, y, c = kp_flat[base], kp_flat[base + 1], kp_flat[base + 2]
		if c <= 0:
			continue
		markers.append((int(x), int(y), conf_to_color(c), c, idx))
	if not markers:
		return

	overlay = img.copy()
	for x, y, color, _c, idx in markers:
		highlighted_kp = idx in highlighted
		radius = 7 if highlighted_kp else 3
		cv2.circle(overlay, (x, y), radius, color, -1, lineType=cv2.LINE_AA)
		if highlighted_kp:
			cv2.circle(overlay, (x, y), radius + 2, (0, 0, 0), 1, lineType=cv2.LINE_AA)
	cv2.addWeighted(overlay, alpha, img, 1 - alpha, 0, img)

	# Labels opaque, drawn on top for readability.
	for x, y, color, c, idx in markers:
		if idx in highlighted:
			label = f"{HALPE_26_NAMES[idx]} {c:.2f}"
			cv2.putText(img, label, (x + 10, y - 8), cv2.FONT_HERSHEY_SIMPLEX, 0.5, (0, 0, 0), 3, cv2.LINE_AA)
			cv2.putText(img, label, (x + 10, y - 8), cv2.FONT_HERSHEY_SIMPLEX, 0.5, color, 1, cv2.LINE_AA)


def parse_keypoints(arg):
	if not arg:
		return set()
	names = [s.strip() for s in arg.split(",") if s.strip()]
	missing = [n for n in names if n not in HALPE_26]
	if missing:
		raise SystemExit(f"Unknown HALPE_26 keypoint(s): {missing}. Valid: {sorted(HALPE_26)}")
	return {HALPE_26[n] for n in names}


def extract_one_camera(base, raw_video, json_folder, frames, fps, cam_out, source, highlighted, alpha):
	cap = cv2.VideoCapture(str(raw_video))
	cam_out.mkdir(parents=True, exist_ok=True)
	saved_pose = saved_raw = 0
	for n in frames:
		cap.set(cv2.CAP_PROP_POS_FRAMES, n)
		ok, frame = cap.read()
		if not ok:
			print(f"  WARN: failed to read frame {n} from {raw_video.name}")
			continue
		t = n / fps
		stem = f"t{t:.3f}_n{n:05d}"
		if source in ("raw", "both"):
			cv2.imwrite(str(cam_out / f"{stem}_raw.png"), frame)
			saved_raw += 1
		if source in ("pose", "both"):
			overlaid = frame.copy()
			json_path = json_folder / f"{base}_{n:06d}.json"
			if json_path.exists():
				data = json.load(open(json_path))
				ppl = data.get("people", [])
				if ppl:
					kp_flat = ppl[0].get("pose_keypoints_2d") or []
					draw_overlay(overlaid, kp_flat, highlighted, alpha=alpha)
				else:
					cv2.putText(overlaid, "no detection", (20, 40), cv2.FONT_HERSHEY_SIMPLEX, 1.0, (0, 0, 255), 2, cv2.LINE_AA)
			else:
				cv2.putText(overlaid, "no JSON", (20, 40), cv2.FONT_HERSHEY_SIMPLEX, 1.0, (0, 0, 255), 2, cv2.LINE_AA)
			cv2.imwrite(str(cam_out / f"{stem}_pose.png"), overlaid)
			saved_pose += 1
	cap.release()
	return saved_pose, saved_raw


def main():
	ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
	ap.add_argument("--pose-dir", required=True, help="Trial's pose/ (or pose-associated/) directory")
	ap.add_argument("--start", type=float, required=True, help="Start time in seconds")
	ap.add_argument("--end", type=float, required=True, help="End time in seconds (inclusive)")
	ap.add_argument("--step", type=int, default=1, help="Take every Nth frame within the range (default: 1)")
	ap.add_argument("--cameras", default=None, help="Comma-separated camera short names (e.g. pi-cam-01,pi-cam-03). Default: all.")
	ap.add_argument("--source", choices=["pose", "raw", "both"], default="pose",
	                help="pose = raw frame + JSON overlay (default), raw = no overlay, both = both PNGs")
	ap.add_argument("--keypoints", default=None,
	                help="Comma-separated HALPE_26 names to highlight with larger marker + label (default: none highlighted)")
	ap.add_argument("--alpha", type=float, default=0.5, help="Marker opacity, 0-1 (default 0.5)")
	ap.add_argument("--out", default=None, help="Output root (default: <trial>/diagnostics/frames_<start>-<end>s/)")
	args = ap.parse_args()

	if args.end < args.start:
		raise SystemExit(f"--end ({args.end}) must be >= --start ({args.start})")
	if args.step < 1:
		raise SystemExit(f"--step must be >= 1, got {args.step}")

	pose_dir = Path(args.pose_dir)
	if not pose_dir.is_dir():
		raise SystemExit(f"pose-dir not found: {pose_dir}")
	trial_dir = pose_dir.parent
	videos_dir = trial_dir / "videos"

	json_folders = sorted(d for d in pose_dir.iterdir() if d.is_dir() and d.name.endswith("_json"))
	if not json_folders:
		raise SystemExit(f"No *_json camera subfolders found in {pose_dir}")

	cam_filter = None
	if args.cameras:
		cam_filter = {s.strip() for s in args.cameras.split(",") if s.strip()}
		available = {short_name(d.name[:-5]) for d in json_folders}
		missing = cam_filter - available
		if missing:
			print(f"WARN: requested cameras not found: {sorted(missing)}. Available: {sorted(available)}")

	highlighted = parse_keypoints(args.keypoints)
	if highlighted:
		print(f"Highlighting: {sorted(HALPE_26_NAMES[i] for i in highlighted)}")

	out_root = Path(args.out) if args.out else trial_dir / "diagnostics" / f"frames_{args.start}-{args.end}s"

	for jf in json_folders:
		base = jf.name[:-5]
		cam = short_name(base)
		if cam_filter and cam not in cam_filter:
			continue

		raw_video = videos_dir / f"{base}.mp4"
		if not raw_video.exists():
			print(f"{cam}: raw video not found ({raw_video}), skipping")
			continue

		cap = cv2.VideoCapture(str(raw_video))
		fps = cap.get(cv2.CAP_PROP_FPS)
		total = int(cap.get(cv2.CAP_PROP_FRAME_COUNT))
		cap.release()

		start_n = int(round(args.start * fps))
		end_n = int(round(args.end * fps))
		frames = [n for n in range(start_n, end_n + 1, args.step) if 0 <= n < total]
		if not frames:
			print(f"{cam}: empty frame range after clipping to video length ({total} frames)")
			continue

		cam_out = out_root / cam
		print(f"{cam}: fps={fps:g}, frames {frames[0]}..{frames[-1]} step {args.step} -> {len(frames)} frames -> {cam_out}")
		sp, sr = extract_one_camera(base, raw_video, jf, frames, fps, cam_out, args.source, highlighted, args.alpha)
		if sp:
			print(f"  saved {sp} pose-overlay frames")
		if sr:
			print(f"  saved {sr} raw frames")

	print(f"\nDone. Output: {out_root}")


if __name__ == "__main__":
	main()
