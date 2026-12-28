#!/usr/bin/env python3
"""Apply the Z10PA-U8 ProjectDXE four-way-bifurcation persistence patch
to a raw 16 MiB SPI BIOS dump.

The patch changes two bytes inside the LZMA-compressed payload of the
ProjectDXE driver module (FFS GUID b6c1c466-e78a-4202-801a-b7950e956e0b):

    PE offset 0x3247:  83 F8 04 74 0D   (cmp eax, 4 ; je ...)
                   ->  83 E0 FB 74 0D   (and eax, 0FB ; je ...)

so that a user-set IntelSetup 0x54D=00 (four x4 ports) is honoured and
persisted instead of being overwritten back to 04 (x16) by the firmware.

SAFETY DESIGN (all gates abort with a non-zero exit code on any mismatch):
  * input file is only ever read; output is created exclusively ('xb')
  * the ProjectDXE FFS must be found by GUID, exactly once
  * the branch-guard machine-code pattern must occur exactly once
  * SIZE-PRESERVATION GATE: the patched payload must recompress, with the
    verified LZMA parameters, to exactly the original stream length and an
    identical 13-byte LZMA_ALONE header, and must re-decode to the patched
    payload. (nice_len=64 was chosen precisely so the length is preserved.)
    If your liblzma produces a different length, the tool refuses.
  * the final image must differ from the input ONLY inside the stream
    interval; every other byte is preserved.

Note: the recompressed stream does not have to equal the factory stream
byte-for-byte — any valid recompression of the same payload is functionally
equivalent (the firmware decompresses it). What must hold is identical
length, identical header and correct decoding.

Verified against: ASUS Z10PA-U8 BIOS 3801 (build S20051301) physical dump
  input  SHA-256 343633bdbdc8674d1d28eeb7b2fbe77623568f5c07645d2b86568e685b62c3ff
  output SHA-256 c00d530020932357ce4aa8ad214bc0b4e19051e5fa79df3c398d653fb9d97c6e
Re-running this tool on that input reproduces that output byte-for-byte
(tested with Python 3.14 / liblzma 5.8; the size-preservation gate makes
other toolchains fail loudly rather than produce a wrong image).

Other BIOS versions of this board are NOT covered: their modules and offsets
differ. The gates above make wrong-version application fail loudly instead
of silently producing a corrupt image.

Requires: Python 3.8+ (stdlib only: lzma, hashlib, uuid, struct).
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

# Branch guard around the writer logic inside the decompressed PE image.
# Bytes: movzx eax,[rsp+0x1afd] ; cmp eax,4 ; je +0d ; mov [rsp+0x30],1 ;
#        mov [rsp+0x1afd],4 ; jmp +1a
GUARD_ORIGINAL = bytes.fromhex(
    "0fb68424fd1a0000"  # movzx eax, byte [rsp+0x1afd]
    "83f804"            # cmp eax, 4
    "740d"              # je  +0x0d
    "c644243001"        # mov byte [rsp+0x30], 1
    "c68424fd1a000004"  # mov byte [rsp+0x1afd], 4
    "eb1a"              # jmp +0x1a
)
# The two bytes to change are at GUARD_ORIGINAL[9:11] (f8 04 -> e0 fb),
# i.e. PE offset 0x3248/0x3249 for the verified 3801/S20051301 image.
PATCH_OFFSET_IN_GUARD = 9
PATCH_NEW_BYTES = bytes.fromhex("e0fb")

# LZMA parameters verified to reproduce the original stream byte-for-byte
# (Python lzma / liblzma; see docs/THE_MOD.md).
LZMA_FILTERS = [
    dict(
        id=lzma.FILTER_LZMA1,
        dict_size=1 << 24,
        lc=3,
        lp=0,
        pb=2,
        mode=lzma.MODE_NORMAL,
        mf=lzma.MF_BT4,
        nice_len=64,
        depth=0,
    )
]


def fail(msg):
    print(f"ABORT: {msg}", file=sys.stderr)
    sys.exit(1)


def sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def num(x: bytes, p: int, n: int = 2) -> int:
    return int.from_bytes(x[p : p + n], "little")


def compress_alone(payload: bytes) -> bytes:
    packed = lzma.compress(payload, format=lzma.FORMAT_ALONE, filters=LZMA_FILTERS)
    # LZMA_ALONE header: 1 byte version + 4 bytes properties + 8 bytes
    # uncompressed size (little endian) at offset 5..13.
    return packed[:5] + len(payload).to_bytes(8, "little") + packed[13:]


def decompress_alone(stream: bytes) -> bytes:
    dec = lzma.LZMADecompressor(format=lzma.FORMAT_ALONE)
    raw = dec.decompress(stream)
    if not dec.eof or dec.unused_data:
        fail("LZMA stream did not decode cleanly (trailing/short data)")
    return raw


def find_project_ffs(x: bytes):
    """Locate the ProjectDXE FFS file. Returns (hdr_start, header, data).

    This firmware family uses a 24-byte file header with the GUID first:
      [0:16] GUID (little endian) | [16] cksum | [17] 0xAA | [18] type/state
      | [19] flags | [20:23] total size (3 bytes LE) | [23] cksum2
    Data starts at offset 24.
    """
    pat = PROJECT_GUID.bytes_le
    positions = []
    i = x.find(pat)
    while i != -1:
        positions.append(i)
        i = x.find(pat, i + 1)
    if len(positions) != 1:
        fail(
            f"expected exactly 1 occurrence of ProjectDXE GUID "
            f"{PROJECT_GUID} in the image, found {len(positions)} — "
            "this does not look like a supported Z10PA-U8 dump"
        )
    p = positions[0]
    h = x[p : p + 24]
    if len(h) < 24 or h[17] != 0xAA:
        fail("ProjectDXE FFS header sanity check failed (byte 17 != 0xAA)")
    size = num(h, 20, 3)
    if not (24 <= size <= len(x) - p):
        fail(f"ProjectDXE FFS size field implausible: {size}")
    d = x[p + 24 : p + size]
    if len(d) != size - 24:
        fail("ProjectDXE FFS extends past end of image")
    return p, h, d


def find_lzma_stream(d: bytes):
    """Locate the LZMA-guided section inside FFS data.

    Section layout (as found in verified images):
      [0:3] section size (3 bytes LE) | [3] type == 0x02 |
      [4:20] section GUID (little endian) == LZMA GUID |
      [20:22] data offset from section start (== 24 in verified images)
    The compressed stream runs from the data offset to the end of the FFS.
    """
    pat = LZMA_GUID.bytes_le
    candidates = []
    i = d.find(pat)
    while i != -1:
        candidates.append(i)
        i = d.find(pat, i + 1)
    if not candidates:
        fail("no LZMA-guided section found inside the ProjectDXE FFS")
    for r in candidates:
        s = r - 4  # section start
        if s < 0:
            continue
        if d[s + 3] != 2:
            continue
        data_off = num(d, s + 20)
        if data_off < 24 or data_off >= len(d):
            continue
        lo, hi = s + data_off, len(d)
        if hi > lo:
            return s, lo, hi
    fail("LZMA-guided section found but with unusable framing")


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[1])
    ap.add_argument("input", type=Path, help="raw 16 MiB SPI BIOS dump (read-only)")
    ap.add_argument("output", type=Path, help="NEW file for the patched image (must not exist)")
    args = ap.parse_args()

    if args.output.exists():
        fail(f"refusing to overwrite existing file: {args.output}")

    x = args.input.read_bytes()
    in_sha = sha256(x)
    print(f"input:  {args.input}")
    print(f"  size      {len(x)}")
    print(f"  sha256    {in_sha}")
    if len(x) != EXPECTED_SIZE:
        fail(f"expected a {EXPECTED_SIZE}-byte image, got {len(x)}")
    if x[0x10:0x14] != bytes.fromhex("5aa5f00f"):
        fail("Intel Flash Descriptor signature 5A A5 F0 0F not found at 0x10 — not a raw SPI image")

    p, h, d = find_project_ffs(x)
    print(f"ProjectDXE FFS at 0x{p:X} (GUID {PROJECT_GUID}), size field {num(h, 20, 3)}")

    s, lo_ffs, hi_ffs = find_lzma_stream(d)
    lo, hi = p + 24 + lo_ffs, p + 24 + hi_ffs  # absolute image offsets
    stream = x[lo:hi]
    print(f"LZMA stream at [0x{lo:X}, 0x{hi:X}) — {len(stream)} bytes")

    raw = decompress_alone(stream)
    print(f"decoded payload: {len(raw)} bytes")

    n = raw.count(GUARD_ORIGINAL)
    if n != 1:
        fail(
            f"branch-guard pattern found {n} times (need exactly 1) — "
            "wrong BIOS version or corrupted input; refusing to patch"
        )
    gidx = raw.index(GUARD_ORIGINAL)
    ci = gidx + PATCH_OFFSET_IN_GUARD
    if raw[ci : ci + 2] != bytes.fromhex("f804"):
        fail("internal error: bytes at patch position are not 'f8 04'")
    pe_off = ci - 4  # PE image starts at decoded offset 4 in verified images
    print(f"guard at decoded offset 0x{gidx:X} (PE offset ~0x{pe_off:X}); "
          f"patching bytes 0x{ci:X}..0x{ci + 1:X}: f8 04 -> e0 fb")

    new_raw = raw[:ci] + PATCH_NEW_BYTES + raw[ci + 2 :]

    # SIZE-PRESERVATION GATE (the verified packaging requirement): the
    # patched payload must recompress to exactly the original stream length
    # and header, and must re-decode correctly.
    packed = compress_alone(new_raw)
    if len(packed) != len(stream):
        fail(
            f"SIZE-PRESERVATION GATE FAILED: patched stream length changed "
            f"({len(stream)} -> {len(packed)}). Your liblzma/Python combination "
            "differs from the verified toolchain (Python 3.14 / liblzma 5.8 "
            "reproduced the reference image byte-for-byte). Nothing was written."
        )
    if packed[:13] != stream[:13]:
        fail("SIZE-PRESERVATION GATE FAILED: LZMA header differs. Nothing was written.")
    if decompress_alone(packed) != new_raw:
        fail("patched stream failed re-decode verification. Nothing was written.")
    print("size-preservation gate: PASSED "
          "(same length, same header, re-decode verified)")

    y = x[:lo] + packed + x[hi:]
    if len(y) != len(x):
        fail("internal error: output size changed. Nothing was written.")
    diffs = [i for i in range(len(x)) if x[i] != y[i]]
    if not diffs or not all(lo <= i < hi for i in diffs):
        fail("differences fall outside the LZMA stream interval. Nothing was written.")

    out_sha = sha256(y)
    print(f"output: {args.output}")
    print(f"  size      {len(y)}")
    print(f"  sha256    {out_sha}")
    print(f"  differing bytes vs input: {len(diffs)} "
          f"(all inside [0x{lo:X}, 0x{hi:X}))")

    with args.output.open("xb") as fp:
        fp.write(y)
    print("OK — patched image written. Verify with tools/verify_image.py --expect patched")


if __name__ == "__main__":
    main()