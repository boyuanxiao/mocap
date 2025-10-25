#!/usr/bin/env python3
"""
mot_offset_tool.py

A small utility to:
1) Import a .mot file (plain-text; first 10 lines are header; line 11 is column titles)
2) Load the data into a pandas DataFrame
3) Add an offset to chosen columns
4) Write the data back in the same .mot-style format (preserves the original header block and writes tab-separated columns)

Usage (as a library):
    from mot_offset_tool import load_mot, add_offsets, save_mot

    header_lines, columns, df = load_mot("path/to/file.mot")
    df2 = add_offsets(df, {"colA": +0.5, "colB": -1.2})
    save_mot("path/to/output.mot", header_lines, columns, df2, float_format="%.8f")

CLI (simple example):
    python mot_offset_tool.py --in path/to/input.mot --out path/to/output.mot --offset "colA=0.5" --offset "colB=-1.2"
"""

import argparse
import pandas as pd
from pathlib import Path
from typing import Dict, List, Tuple
import sys

# Regex that splits on one-or-more tabs optionally followed by spaces.
# This handles “tab + variable spaces” separators.
SEP_REGEX = r"\t+\s*"

def load_mot(path: str) -> Tuple[List[str], List[str], pd.DataFrame]:
    """
    Load a .mot file.
    Returns (header_lines, columns, df)

    Assumptions:
    - First 10 lines are header (kept verbatim)
    - Line 11 contains column names, separated by tabs
    - Data rows are floating-point numbers separated by a tab and variable spaces
    """
    p = Path(path)
    if not p.exists():
        raise FileNotFoundError(f"File not found: {path}")

    # Read the header lines and the column line verbatim
    with p.open("r", encoding="utf-8", errors="replace") as f:
        lines = f.read().splitlines()

    if len(lines) < 11:
        raise ValueError("File appears too short to contain header (10 lines) + column titles (line 11).")

    header_lines = lines[:10]
    columns_line = lines[10]

    # Use pandas to parse the data starting at line 12 (0-indexed line 11)
    df = pd.read_csv(
        p,
        sep=SEP_REGEX,
        engine="python",
        skiprows=10,   # skip the first 10 lines so the next line becomes header
    )

    # Ensure columns are stripped of extra whitespace just in case
    df.columns = [c.strip() for c in df.columns]
    columns = [c.strip() for c in columns_line.split("\t")]

    # If pandas inferred weird dtypes (e.g., object due to stray whitespace), try to coerce to numeric where possible
    for c in df.columns:
        if df[c].dtype == object:
            df[c] = pd.to_numeric(df[c].astype(str).str.strip(), errors="coerce")

    return header_lines, columns, df


def add_offsets(df: pd.DataFrame, offsets: Dict[str, float]) -> pd.DataFrame:
    """
    Return a copy of df with constant offsets added to specified columns.
    Columns not present in df are ignored with a warning to stderr.
    """
    df2 = df.copy()
    for col, offset in offsets.items():
        if col in df2.columns:
            df2[col] = df2[col].astype(float) + float(offset)
        else:
            print(f"[WARN] Column '{col}' not found; skipping.", file=sys.stderr)
    return df2


def save_mot(path: str,
             header_lines: List[str],
             columns: List[str],
             df: pd.DataFrame,
             float_format: str = "%.8f") -> None:
    """
    Save the .mot file back out.
    - Writes the header lines verbatim
    - Writes the column titles separated by tabs
    - Writes data rows as tab-separated with a consistent float format

    Note: Input data may have had 'tab + variable spaces' separators. We write back tabs for clarity/consistency.
    """
    p = Path(path)

    # Reorder df columns to match the original column order, if possible
    ordered_cols = [c for c in columns if c in df.columns]
    missing_cols = [c for c in columns if c not in df.columns]
    if missing_cols:
        print(f"[WARN] These columns from the original header were not found in DataFrame and will be omitted: {missing_cols}", file=sys.stderr)

    df_out = df[ordered_cols]

    # Build the content
    with p.open("w", encoding="utf-8") as f:
        for line in header_lines:
            f.write(f"{line}\n")
        # Column line
        f.write("\t".join(columns) + "\n")
        # Data lines
        for _, row in df_out.iterrows():
            # Format each value
            cells = []
            for val in row:
                if pd.isna(val):
                    cells.append("")
                elif isinstance(val, (int,)) or (isinstance(val, float) and val.is_integer()):
                    # If it's essentially an integer, still format with float_format to preserve consistency
                    cells.append(float_format % float(val))
                else:
                    cells.append(float_format % float(val))
            f.write("\t".join(cells) + "\n")


def _parse_offsets(pairs: List[str]) -> Dict[str, float]:
    """
    Parse ["colA=0.5", "colB=-1.2"] -> {"colA": 0.5, "colB": -1.2}
    """
    out = {}
    for item in pairs:
        if "=" not in item:
            raise ValueError(f"Bad --offset '{item}'. Expected NAME=VALUE.")
        k, v = item.split("=", 1)
        out[k.strip()] = float(v.strip())
    return out


def main():
    parser = argparse.ArgumentParser(description="Apply constant offsets to selected columns in a .mot file.")
    parser.add_argument("--in", dest="in_path", required=True, help="Path to input .mot file")
    parser.add_argument("--out", dest="out_path", required=True, help="Path to output .mot file")
    parser.add_argument("--offset", dest="offsets", action="append", default=[],
                        help="Column offset in the form NAME=VALUE. Can be repeated.")
    parser.add_argument("--float-format", dest="float_format", default="%.8f",
                        help="Float format string for output (default: %.8f)")

    args = parser.parse_args()
    offsets = _parse_offsets(args.offsets) if args.offsets else {}

    header_lines, columns, df = load_mot(args.in_path)
    if offsets:
        df = add_offsets(df, offsets)
    save_mot(args.out_path, header_lines, columns, df, float_format=args.float_format)


if __name__ == "__main__":
    main()
