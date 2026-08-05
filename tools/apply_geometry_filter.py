"""Apply geometry-based per-camera keypoint filtering to a trial's pose JSONs.

Idea: some markers are unreliable from certain viewpoints (the far/self-occluded
side of the body). We know the rig geometry, so we can pre-emptively drop those
camera->keypoint contributions before triangulation, rather than relying on the
per-frame reprojection-error rejection to catch them.

Mechanism: Pose2Sim triangulation reads the flat [x, y, conf] * 26 arrays from each
camera's pose JSON and discards any camera whose keypoint confidence is below
likelihood_threshold_triangulation (default 0.3). So to "exclude keypoint K on
camera C" we simply force conf=0.0 for K in every JSON of C.

Idempotent: the pristine (unfiltered) association output is preserved once in
`pose-associated-raw`; every run regenerates `pose-associated` from that backup and
re-applies the current filter. So you can edit geometry_filter.json and re-run freely.

Usage:
    python apply_geometry_filter.py <trial_dir>
"""

import json
import shutil
import sys
from pathlib import Path

# Full HALPE_26 JSON layout (index -> name), including eyes/ears (1-4) which
# Pose2Sim does not triangulate but which still occupy JSON slots.
HALPE_26 = [
    "Nose", "LEye", "REye", "LEar", "REar",
    "LShoulder", "RShoulder", "LElbow", "RElbow", "LWrist", "RWrist",
    "LHip", "RHip", "LKnee", "RKnee", "LAnkle", "RAnkle",
    "Head", "Neck", "Hip",
    "LBigToe", "RBigToe", "LSmallToe", "RSmallToe", "LHeel", "RHeel",
]
NAME_TO_IDX = {n: i for i, n in enumerate(HALPE_26)}


def resolve_patterns(patterns):
    """Turn ['R*', 'RHip', ...] into a set of keypoint indices."""
    idxs = set()
    for pat in patterns:
        if pat.endswith("*"):
            prefix = pat[:-1]
            matched = [i for n, i in NAME_TO_IDX.items() if n.startswith(prefix)]
            if not matched:
                raise SystemExit(f"Pattern '{pat}' matched no HALPE_26 keypoints")
            idxs.update(matched)
        else:
            if pat not in NAME_TO_IDX:
                raise SystemExit(f"'{pat}' is not a HALPE_26 keypoint name")
            idxs.add(NAME_TO_IDX[pat])
    return idxs


def cam_of(folder_name, cameras):
    """Match a json folder like 'pi-cam-02_..._json' to a config camera key."""
    return next((c for c in cameras if c in folder_name), None)


def zero_keypoints(json_path, idxs):
    """Force conf=0.0 for the given keypoint indices in one pose JSON. Returns #people touched."""
    data = json.loads(json_path.read_text())
    touched = 0
    for person in data.get("people", []):
        kp = person.get("pose_keypoints_2d", [])
        for i in idxs:
            c = i * 3 + 2
            if c < len(kp):
                kp[c] = 0.0
        touched += 1
    json_path.write_text(json.dumps(data))
    return touched


def main():
    if len(sys.argv) != 2:
        raise SystemExit("usage: python apply_geometry_filter.py <trial_dir>")
    trial = Path(sys.argv[1])
    # The filter encodes camera geometry, which is fixed for the whole session, so it
    # lives at the session root (trial.parent). A trial-level copy, if present, wins.
    cfg_path = trial / "geometry_filter.json"
    if not cfg_path.exists():
        cfg_path = trial.parent / "geometry_filter.json"
    if not cfg_path.exists():
        raise SystemExit(f"No geometry_filter.json in {trial} or {trial.parent}")
    print(f"Using filter config: {cfg_path}")
    cfg = json.loads(cfg_path.read_text())
    rules = cfg["cameras"]

    raw = trial / "pose-associated-raw"
    assoc = trial / "pose-associated"

    # Preserve the pristine association output once; thereafter always start from it.
    if not raw.exists():
        shutil.copytree(assoc, raw)
        print(f"Backed up pristine association -> {raw.name}")
    if assoc.exists():
        shutil.rmtree(assoc)
    shutil.copytree(raw, assoc)
    print(f"Regenerated {assoc.name} from {raw.name}")

    # Resolve exclusion indices per camera
    excl = {cam: resolve_patterns(r.get("exclude", [])) for cam, r in rules.items()}

    for folder in sorted(assoc.iterdir()):
        if not folder.is_dir():
            continue
        cam = cam_of(folder.name, rules)
        if cam is None:
            print(f"  SKIP {folder.name} (no camera rule matched)")
            continue
        idxs = excl[cam]
        if not idxs:
            print(f"  {cam}: no exclusions")
            continue
        names = sorted(HALPE_26[i] for i in idxs)
        n_files = 0
        for jf in folder.glob("*.json"):
            zero_keypoints(jf, idxs)
            n_files += 1
        print(f"  {cam}: zeroed {len(idxs)} kpts in {n_files} frames -> {', '.join(names)}")

    print("Done.")


if __name__ == "__main__":
    main()
