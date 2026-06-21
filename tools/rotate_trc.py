"""Apply a 90° rotation or X/Y swap to every marker in a Pose2Sim .trc.

Default: +90° rotation about Z (X' = -Y, Y' = X, Z unchanged). This takes a head
that was along +X to +Y while preserving chirality, which is what you want when
the subject appears 90° off-yaw in OpenSim.

Alternative modes:
  --rotate90-neg   X' =  Y, Y' = -X  (the other 90° direction about Z)
  --swap-xy        X' =  Y, Y' =  X  (literal swap — reflection, flips chirality)
"""

import argparse
from pathlib import Path


def parse_args():
	p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
	p.add_argument("--in", dest="src", required=True, help="Input .trc path")
	p.add_argument("--out", default=None, help="Output .trc (default: <in>_rotZpos.trc / <in>_rotZneg.trc / <in>_xyswap.trc)")
	g = p.add_mutually_exclusive_group()
	g.add_argument("--rotate90-pos", action="store_true", help="(default) X' = -Y, Y' = X, +90° about Z")
	g.add_argument("--rotate90-neg", action="store_true", help="X' = Y, Y' = -X, -90° about Z")
	g.add_argument("--swap-xy", action="store_true", help="X' = Y, Y' = X — reflection, flips chirality")
	return p.parse_args()


def transform(x, y, args):
	if args.rotate90_neg:
		return y, -x
	if args.swap_xy:
		return y, x
	return -y, x  # default: rotate90-pos


def main():
	args = parse_args()
	src = Path(args.src)

	suffix = "rotZneg" if args.rotate90_neg else "xyswap" if args.swap_xy else "rotZpos"
	out = Path(args.out) if args.out else src.with_name(src.stem + "_" + suffix + src.suffix)
	if out.resolve() == src.resolve():
		raise SystemExit("Refusing to overwrite the input file. Pass a different --out.")

	lines = src.read_text().splitlines()
	num_markers = int(lines[2].split("\t")[3])  # row 2, column 3 of TRC header

	header_end = 5
	while header_end < len(lines) and not lines[header_end].strip():
		header_end += 1

	new_lines = lines[:header_end]
	for raw in lines[header_end:]:
		if not raw.strip():
			new_lines.append(raw)
			continue
		toks = raw.split("\t")
		for i in range(num_markers):
			x_idx = 2 + 3 * i
			y_idx = x_idx + 1
			if y_idx >= len(toks):
				break
			try:
				x = float(toks[x_idx])
				y = float(toks[y_idx])
			except ValueError:
				continue
			new_x, new_y = transform(x, y, args)
			toks[x_idx] = repr(new_x)
			toks[y_idx] = repr(new_y)
		new_lines.append("\t".join(toks))

	out.write_text("\n".join(new_lines) + "\n")

	mode = ("-90° rotation about Z" if args.rotate90_neg
	        else "X/Y swap (reflection)" if args.swap_xy
	        else "+90° rotation about Z")
	print(f"Mode:    {mode}")
	print(f"Markers: {num_markers}")
	print(f"In:      {src}")
	print(f"Out:     {out}")


if __name__ == "__main__":
	main()
