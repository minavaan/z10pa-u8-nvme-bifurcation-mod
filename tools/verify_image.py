#!/usr/bin/env python3
"""Verify a raw Z10PA-U8 SPI BIOS image (original or ProjectDXE-patched).

Read-only. Reports SHA-256, size, Intel Flash Descriptor sanity, ProjectDXE
module location, LZMA payload decode, and whether the two-byte patch is
present (patched) or absent (original).

Examples:
  verify_image.py my-dump.bin --expect original
  verify_image.py my-dump.bin --expect patched
  verify_image.py readback.bin --compare my-dump.bin

Exit code is non-zero when the image does not match the expectation or a
comparison finds differences outside the expected LZMA stream interval.
"""
import argparse
import hashlib
import lzma
import sys
import uuid
from pathlib import Path

PROJECT_GUID = uuid.UUID("b6c1c466-e78a-4202-801a-b7950e956e0b")
LZMA_GUID = uuid.UUID("ee4e5898-3914-4259-9d6e-dc7bd79403cf")
EXPECTED_SIZE = 16 * 1024 * 1024

GUARD_ORIGINAL = bytes.fromhex(
    "0fb68424fd1a000083f804740dc644243001c68424fd1a000004eb1a"
)
GUARD_PATCHED = bytes.fromhex(
    "0fb68424fd1a000083e0fb740dc644243001c68424fd1a000004eb1a"
)


def num(x, p, n=2):
    return int.from_bytes(x[p : p + n], "little")


def fail(msg):
    print(f"FAIL: {msg}", file=sys.stderr)
    sys.exit(1)


def locate(x: bytes):
    """Return (ffs_offset, stream_lo, stream_hi, raw_payload). Aborts on any anomaly."""
    if len(x) != EXPECTED_SIZE:
        fail(f"expected {EXPECTED_SIZE} bytes, got {len(x)}")
    if x[0x10:0x14] != bytes.fromhex("5aa5f00f"):
        fail("IFD signature 5A A5 F0 0F missing at 0x10 — not a raw SPI image")
    pat = PROJECT_GUID.bytes_le
    pos, i = [], x.find(pat)
    while i != -1:
        pos.append(i)
        i = x.find(pat, i + 1)
    if len(pos) != 1:
        fail(f"ProjectDXE GUID found {len(pos)} times (need exactly 1)")
    p = pos[0]
    h = x[p : p + 24]
    if h[17] != 0xAA:
        fail("ProjectDXE FFS header sanity check failed")
    size = num(h, 20, 3)
    d = x[p + 24 : p + size]
    r = d.find(LZMA_GUID.bytes_le)
    if r < 4:
        fail("LZMA-guided section not found in ProjectDXE FFS")
    s = r - 4
    data_off = num(d, s + 20)
    lo, hi = p + 24 + s + data_off, p + size
    stream = x[lo:hi]
    dec = lzma.LZMADecompressor(format=lzma.FORMAT_ALONE)
    raw = dec.decompress(stream)
    if not dec.eof or dec.unused_data:
        fail("LZMA stream did not decode cleanly")
    return p, lo, hi, raw


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[1])
    ap.add_argument("image", type=Path)
    ap.add_argument("--expect", choices=["auto", "original", "patched"], default="auto")
    ap.add_argument("--compare", type=Path, help="optional second image to byte-compare against")
    args = ap.parse_args()

    x = args.image.read_bytes()
    sha = hashlib.sha256(x).hexdigest()
    print(f"image:   {args.image}")
    print(f"size:    {len(x)}")
    print(f"sha256:  {sha}")

    p, lo, hi, raw = locate(x)
    print(f"IFD:     signature OK at 0x10")
    print(f"module:  ProjectDXE {PROJECT_GUID} at 0x{p:X}")
    print(f"stream:  LZMA payload [0x{lo:X}, 0x{hi:X}) — {hi - lo} compressed, {len(raw)} decoded bytes")

    n_o, n_p = raw.count(GUARD_ORIGINAL), raw.count(GUARD_PATCHED)
    if n_o == 1 and n_p == 0:
        state = "original (unpatched)"
    elif n_p == 1 and n_o == 0:
        state = "PATCHED (ProjectDXE four-way-bifurcation persistence patch present)"
    else:
        fail(f"guard pattern states ambiguous: original×{n_o}, patched×{n_p}")
    print(f"patch:   {state}")

    if args.expect != "auto":
        want_patched = args.expect == "patched"
        got_patched = n_p == 1
        if want_patched != got_patched:
            fail(f"expected '{args.expect}' image, guard says otherwise")
        print(f"expect:  '{args.expect}' — OK")

    if args.compare:
        y = args.compare.read_bytes()
        if len(y) != len(x):
            fail(f"size differs from comparison image ({len(y)} vs {len(x)})")
        diffs = [i for i in range(len(x)) if x[i] != y[i]]
        print(f"compare: {args.compare}")
        print(f"         differing bytes: {len(diffs)}")
        if diffs:
            print(f"         range: [0x{min(diffs):X}, 0x{max(diffs):X}]")
            outside = [i for i in diffs if not (lo <= i < hi)]
            if outside:
                fail(f"{len(outside)} differences OUTSIDE the LZMA stream interval")
            print("         all differences inside the LZMA stream interval — OK")
        else:
            print("         images identical")

    print("OK")


if __name__ == "__main__":
    main()