"""
WDH to Excel/CSV Converter
Converts DATAQ Instruments WinDaq .WDH files to Excel (.xlsx) or CSV format.
Supports both standard WDQ (14-bit) and HiRes WDH (16-bit) files.

Usage:
    python wdh_converter.py <input_path> [options]

Examples:
    python wdh_converter.py "path/to/file.WDH"
    python wdh_converter.py "path/to/folder" --format csv
    python wdh_converter.py "path/to/folder" --recursive --format excel
"""

import argparse
import struct
import sys
from pathlib import Path

import pandas as pd


def parse_wdh(filepath):
    """Parse a WinDaq .WDH/.WDQ file and return metadata + a DataFrame of engineering-unit data."""
    with open(filepath, "rb") as f:
        buf = f.read()

    # --- Global header ---
    byte0 = buf[0]
    byte1 = buf[1]
    if byte1 >= 144:
        n_channels = byte0
    else:
        n_channels = byte0 & 0x1F

    ch_info_offset = buf[4]
    ch_info_size = buf[5]
    head_size = struct.unpack_from("<H", buf, 6)[0]
    data_size = struct.unpack_from("<L", buf, 8)[0]
    time_step = struct.unpack_from("<d", buf, 28)[0]  # seconds between samples per channel
    status_flags = struct.unpack_from("<H", buf, 100)[0]

    trailer_size = struct.unpack_from("<L", buf, 12)[0]
    anno_size = struct.unpack_from("<H", buf, 16)[0]

    is_hires = bool(status_flags & 0x02)

    if n_channels == 0:
        raise ValueError(f"No channels found in {filepath}")
    if data_size == 0:
        raise ValueError(f"No data found in {filepath}")

    samples_per_channel = data_size // (2 * n_channels)

    # --- Channel info ---
    channels = []
    for ch in range(n_channels):
        offset = ch_info_offset + ch * ch_info_size
        cal_slope = struct.unpack_from("<d", buf, offset + 8)[0]
        cal_intercept = struct.unpack_from("<d", buf, offset + 16)[0]
        unit_bytes = buf[offset + 24 : offset + 30].rstrip(b"\x00").strip()
        # Handle special characters (e.g. degree symbol 0xF8 in cp1252)
        try:
            units = unit_bytes.decode("cp1252")
        except Exception:
            units = unit_bytes.decode("ascii", errors="replace")
        channels.append({
            "index": ch,
            "slope": cal_slope,
            "intercept": cal_intercept,
            "units": units,
        })

    # --- Read user annotations from trailer (channel labels) ---
    annotations = []
    if anno_size > 0:
        anno_start = head_size + data_size + trailer_size
        anno_bytes = buf[anno_start : anno_start + anno_size]
        try:
            annotations = [a.decode("cp1252") for a in anno_bytes.split(b"\x00") if a]
        except Exception:
            annotations = []

    # --- Read ADC data and convert to engineering units ---
    data_start = head_size
    data_end = data_start + data_size

    # Unpack all samples at once as signed 16-bit little-endian
    n_total_samples = data_size // 2
    raw_data = struct.unpack_from(f"<{n_total_samples}h", buf, data_start)

    # Build columns
    column_data = {}
    # Time column
    time_col = [i * time_step for i in range(samples_per_channel)]
    column_data["Time (s)"] = time_col

    for ch_info in channels:
        ch = ch_info["index"]
        slope = ch_info["slope"]
        intercept = ch_info["intercept"]
        units = ch_info["units"]

        # Extract interleaved samples for this channel
        raw_ch = raw_data[ch::n_channels]

        if is_hires:
            # HiRes: all 16 bits are ADC data, multiply by 0.25 for calibration scale
            eng_values = [val * 0.25 * slope + intercept for val in raw_ch]
        else:
            # Standard: bits D15-D2 are ADC, D1-D0 are event markers
            eng_values = [(val >> 2) * slope + intercept for val in raw_ch]

        # Use annotation as column name if available, fall back to Ch# (units)
        if ch < len(annotations) and annotations[ch]:
            col_name = annotations[ch]
        elif units:
            col_name = f"Ch{ch} ({units})"
        else:
            col_name = f"Ch{ch}"
        column_data[col_name] = eng_values[:samples_per_channel]

    df = pd.DataFrame(column_data)

    metadata = {
        "n_channels": n_channels,
        "samples_per_channel": samples_per_channel,
        "time_step": time_step,
        "sample_rate_per_channel": 1.0 / time_step if time_step else 0,
        "is_hires": is_hires,
        "channels": channels,
    }

    return df, metadata


def convert_file(input_path, output_path, fmt="excel"):
    """Convert a single WDH file to Excel or CSV."""
    df, meta = parse_wdh(input_path)

    if fmt == "csv":
        df.to_csv(output_path, index=False)
    else:
        df.to_excel(output_path, index=False, engine="openpyxl")

    return meta


def find_wdh_files(input_path, recursive=False):
    """Find all .WDH/.WDQ files in a directory."""
    p = Path(input_path)
    if p.is_file():
        return [p]

    pattern = "**/*" if recursive else "*"
    files = []
    for ext in (".WDH", ".wdh", ".WDQ", ".wdq"):
        files.extend(p.glob(pattern + ext))
    return sorted(set(files))


def main():
    parser = argparse.ArgumentParser(
        description="Convert WinDaq .WDH/.WDQ files to Excel or CSV"
    )
    parser.add_argument(
        "input",
        help="Input .WDH file or directory containing .WDH files",
    )
    parser.add_argument(
        "--format", "-f",
        choices=["excel", "csv"],
        default="excel",
        help="Output format (default: excel)",
    )
    parser.add_argument(
        "--output", "-o",
        help="Output directory (default: same directory as input)",
    )
    parser.add_argument(
        "--recursive", "-r",
        action="store_true",
        help="Recursively search for .WDH files in subdirectories",
    )
    args = parser.parse_args()

    input_path = Path(args.input)
    if not input_path.exists():
        print(f"Error: {input_path} does not exist")
        sys.exit(1)

    files = find_wdh_files(input_path, args.recursive)
    if not files:
        print(f"No .WDH/.WDQ files found in {input_path}")
        sys.exit(1)

    ext = ".csv" if args.format == "csv" else ".xlsx"
    output_dir = Path(args.output) if args.output else None

    success = 0
    errors = 0

    for filepath in files:
        if output_dir:
            # Preserve relative directory structure
            try:
                rel = filepath.relative_to(input_path)
            except ValueError:
                rel = Path(filepath.name)
            if str(rel) == ".":
                rel = Path(filepath.name)
            out_path = output_dir / rel.with_suffix(ext)
            out_path.parent.mkdir(parents=True, exist_ok=True)
        else:
            out_path = filepath.with_suffix(ext)

        try:
            meta = convert_file(filepath, out_path, args.format)
            print(
                f"  {filepath.name} -> {out_path.name}  "
                f"({meta['n_channels']} ch, {meta['samples_per_channel']} samples, "
                f"{meta['sample_rate_per_channel']:.1f} Hz)"
            )
            success += 1
        except Exception as e:
            print(f"  ERROR: {filepath.name}: {e}")
            errors += 1

    print(f"\nDone: {success} converted, {errors} errors")


if __name__ == "__main__":
    main()
