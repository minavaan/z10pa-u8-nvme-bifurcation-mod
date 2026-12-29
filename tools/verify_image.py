#!/usr/bin/env python3
"""Check a Z10PA-U8 3801 S20051301 dump or compare it with a local reference."""
import argparse
import lzma
import sys
from pathlib import Path

if __package__:
    from .apply_patch import (GUARDS, SLOT_HELP, VARIANTS, inspect_image, read_image,
                              report_slot, require, sha256)
else:
    from apply_patch import (GUARDS, SLOT_HELP, VARIANTS, inspect_image, read_image,
                             report_slot, require, sha256)


def compare(image, info, reference):
    if image == reference:
        print("images identical")
        return
    before = inspect_image(reference)
    require(before.state == "original" and info.state == "patched",
            "different images, expected a patched image and its original")
    lo, hi = info.lo, info.hi
    require((lo, hi) == (before.lo, before.hi) and image[:lo] == reference[:lo]
            and image[hi:] == reference[hi:], "differences outside the ProjectDXE stream")
    changes = [i - 4 for i, (a, b) in enumerate(zip(before.raw, info.raw)) if a != b]
    expected = [GUARDS[name][0] + i for name in VARIANTS[info.slot].slots for i in (0, 1)]
    require(changes == expected, "unexpected changes in decoded ProjectDXE")
    print(f"only the expected {len(changes)} PE bytes changed after decompression")


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("image", type=Path)
    ap.add_argument("--expect", choices=["auto", "original", "patched"], default="auto")
    ap.add_argument("--slot", type=str.upper, choices=VARIANTS,
                    help="Require this exact patch target. " + SLOT_HELP)
    group = ap.add_mutually_exclusive_group()
    group.add_argument("--compare", type=Path, help="accept identical files or the verified patch")
    group.add_argument("--identical", type=Path, help="require an exact match, e.g. for chip read-back")
    args = ap.parse_args()
    image = read_image(args.image)
    info = inspect_image(image)
    print(f"{args.image}: {len(image)} bytes, SHA-256 {sha256(image)}")
    print(f"Z10PA-U8 3801 S20051301, ProjectDXE at 0x{info.ffs:X}: {info.state}")
    if info.slot:
        report_slot(info.slot)
    if args.slot:
        require(info.slot == args.slot, f"expected {args.slot}, found {info.slot or 'original'}")
    print(f"LZMA stream [0x{info.lo:X}, 0x{info.hi:X})")
    require(args.expect in ("auto", info.state), f"expected {args.expect}, found {info.state}")
    if args.identical:
        require(image == read_image(args.identical), f"image differs from {args.identical}")
        print("images identical")
    if args.compare:
        compare(image, info, read_image(args.compare))
    print("OK")


if __name__ == "__main__":
    try:
        main()
    except (OSError, ValueError, lzma.LZMAError) as exc:
        sys.exit(f"FAIL: {exc}")
