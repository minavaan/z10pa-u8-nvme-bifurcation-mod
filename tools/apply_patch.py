#!/usr/bin/env python3
"""Patch a personal ASUS Z10PA-U8 3801 S20051301 raw SPI dump offline.

Select PCIE4 (default), PCIE6 or BOTH. Only PCIE4 has been tested on hardware.
The patch leaves IntelSetup untouched. See docs/PATCHING.md for usage.
"""
import argparse
import hashlib
import lzma
import os
import struct
import sys
import uuid
from pathlib import Path
from typing import NamedTuple, Optional

EXPECTED_SIZE = 16 * 1024 * 1024
DXE_START, DXE_END = 0x920000, 0xD70000
PROJECT_GUID = uuid.UUID("b6c1c466-e78a-4202-801a-b7950e956e0b")
LZMA_GUID = uuid.UUID("ee4e5898-3914-4259-9d6e-dc7bd79403cf")
BOARD_GUID = uuid.UUID("2fab50b8-ae15-4219-baa0-e8ca23e57a1e")

# Fingerprint individual FFS files. Personal data elsewhere may vary by board.
BUILD_FILES = {
    "IioInit": (uuid.UUID("63809859-f029-41c3-9f34-eeeb9ea787a5"),
                "38d2bf67a1352f1f87992ad74e7a66f27a004a9975a33dc3bc85be72ffe2e4d2"),
    "BIOS 3801": (uuid.UUID("177b2c74-9674-45f4-aaeb-43f5506ae0fe"),
                  "90ae43cff841a54fc188be4dbe925fea84679afc8e7486ce0240825521171689"),
    "S20051301": (uuid.UUID("8a58229d-0c78-42dc-bf23-a9b4ffa86f78"),
                  "b3317aec1fafbad310afe663b13dab87c2b9885b4d2ae3506f57732fbbcbb5be"),
}
ORIGINAL_HASH = "adb5fe15fc8cdd2d5d9c0d06fb47339711bbfa6bbb79e02bb7bcc016e23bddb3"
PATCH_NEW_BYTES = bytes.fromhex("e0fb")
# PE offsets of the two-byte edits and the surrounding original instructions.
GUARDS = {
    "PCIE4": (0x3248, bytes.fromhex("0fb68424fd1a000083f804740dc644243001c68424fd1a000004eb1a")),
    "PCIE6": (0x328D, bytes.fromhex("0fb68424f91a000083f804740dc644243001c68424f91a000004eb1a")),
}


class Variant(NamedTuple):
    slots: tuple
    nice_len: int
    ffs_sha256: str


VARIANTS = {
    "PCIE4": Variant(("PCIE4",), 64, "ea88b56301db9ce123bd5efec984e53f78016ab2b03233009983d51a687212ed"),
    "PCIE6": Variant(("PCIE6",), 63, "f7f0d0c09f360ab6afa4b1e8618f355fd4c44db826a1ac60f2f37436a12311cd"),
    "BOTH": Variant(("PCIE4", "PCIE6"), 51, "03a4d754b32cc85c321936398ec34dbad0b0836092c1d5e8c89a3cc45092cbce"),
}
SLOT_HELP = "Only PCIE4 has been tested on hardware. PCIE6 and BOTH are experimental."


def report_slot(slot):
    print(f"Patch target: {slot}", flush=True)
    if slot != "PCIE4":
        print(f"WARNING: {slot} is experimental. Only PCIE4 has been tested on hardware.",
              file=sys.stderr)


class ImageInfo(NamedTuple):
    state: str
    ffs: int
    lo: int
    hi: int
    raw: bytes
    slot: Optional[str]


def require(condition, message):
    if not condition:
        raise ValueError(message)


def sha256(data):
    return hashlib.sha256(data).hexdigest()


def num(data, offset, length=2):
    return int.from_bytes(data[offset:offset + length], "little")


def read_image(path):
    require(path.is_file(), f"expected a regular file: {path}")
    with path.open("rb") as fp:
        data = fp.read(EXPECTED_SIZE + 1)
    require(len(data) == EXPECTED_SIZE, f"{path}: expected a raw 16 MiB SPI dump")
    return data


def check_descriptor(data):
    require(len(data) == EXPECTED_SIZE, "expected exactly 16,777,216 bytes")
    require(data[16:20] == bytes.fromhex("5aa5f00f"), "missing Intel Flash Descriptor")
    table = data[22] * 16
    require(table + 20 <= 4096, "invalid descriptor region table")
    regions = {}
    for i, name in enumerate(("descriptor", "BIOS", "ME/SPS", "GbE", "PDR")):
        entry = num(data, table + 4 * i, 4)
        start = (entry & 0x7fff) << 12
        end = (((entry >> 16) & 0x7fff) + 1) << 12
        if start < end:
            regions[name] = (start, end)
    require(regions == {"descriptor": (0, 4096), "ME/SPS": (4096, 0x800000),
                        "BIOS": (0x800000, EXPECTED_SIZE)}, "unexpected SPI region layout")


def dxe_files(data):
    """Walk the verified DXE firmware volume using its aligned FFS records."""
    v = data[DXE_START:DXE_END]
    require(v[40:44] == b"_FVH" and num(v, 32, 8) == len(v)
            and num(v, 48) == 72 and sum(struct.unpack_from("<36H", v)) % 65536 == 0,
            "invalid DXE volume header or checksum")
    ext = num(v, 52)
    require(ext == 96 and num(v, ext + 16, 4) == 20, "unexpected DXE extended header")
    i = (ext + 20 + 7) & ~7
    while i < len(v):
        h = v[i:i + 24]
        if h == b"\xff" * 24:
            require(v[i:].count(255) == len(v) - i, "unexpected data after DXE files")
            break
        size = num(h, 20, 3)
        require(24 <= size <= len(v) - i and not h[19] & 1
                and (sum(h) - h[17] - h[23]) % 256 == 0,
                f"invalid FFS header at 0x{DXE_START + i:X}")
        body = v[i + 24:i + size]
        valid = (sum(body) + h[17]) % 256 == 0 if h[19] & 64 else h[17] == 0xaa
        require(valid, f"invalid FFS checksum at 0x{DXE_START + i:X}")
        yield uuid.UUID(bytes_le=h[:16]), DXE_START + i, size
        i = (i + size + 7) & ~7


def decompress_alone(stream):
    dec = lzma.LZMADecompressor(format=lzma.FORMAT_ALONE, memlimit=32 << 20)
    raw = dec.decompress(stream, max_length=14703)
    require(dec.eof and not dec.unused_data and len(raw) == 14702,
            "invalid ProjectDXE LZMA stream")
    return raw


def inspect_image(data):
    check_descriptor(data)
    targets = {BOARD_GUID, PROJECT_GUID} | {g for g, _ in BUILD_FILES.values()}
    files = {}
    for guid, start, size in dxe_files(data):
        if guid in targets:
            require(guid not in files, f"duplicate DXE file {guid}")
            files[guid] = (start, data[start:start + size])
    require(b"Z10PA-U8\0" in files.get(BOARD_GUID, (0, b""))[1], "missing Z10PA-U8 marker")
    for name, (guid, digest) in BUILD_FILES.items():
        require(guid in files and sha256(files[guid][1]) == digest,
                f"{name} module does not match the tested physical BIOS build")
    require(PROJECT_GUID in files and data.count(PROJECT_GUID.bytes_le) == 1,
            "expected one ProjectDXE GUID in the image")
    p, ffs = files[PROJECT_GUID]
    digest = sha256(ffs)
    slot = next((name for name, v in VARIANTS.items() if v.ffs_sha256 == digest), None)
    require(digest == ORIGINAL_HASH or slot is not None,
            "unknown ProjectDXE module or compression, refusing this image")

    # A DXE dependency expression precedes one GUID-defined section.
    require(ffs[17:20] == bytes.fromhex("aa0700") and ffs[24:28] == bytes.fromhex("5e000013"),
            "unexpected ProjectDXE file type, checksum mode or DEPEX")
    section = 24 + ((num(ffs, 24, 3) + 3) & ~3)
    end = section + num(ffs, section, 3)
    require(ffs[section + 3] == 2 and ffs[section + 4:section + 20] == LZMA_GUID.bytes_le
            and num(ffs, section + 20) == 24 and end == len(ffs),
            "unexpected LZMA section framing")
    lo, hi = p + section + 24, p + end
    require(hi - lo == 3875, "unexpected LZMA stream length")
    raw = decompress_alone(data[lo:hi])
    require(raw[:4] == bytes.fromhex("44390010"), "unexpected ProjectDXE PE header")
    for name, (offset, guard) in GUARDS.items():
        if slot and name in VARIANTS[slot].slots:
            guard = guard[:9] + PATCH_NEW_BYTES + guard[11:]
        # The PE begins four bytes into the decoded payload. Each edit starts
        # nine bytes into its guard. Check the unselected branch as well.
        require(raw.count(guard) == 1 and raw.index(guard) == 4 + offset - 9,
                f"unexpected {name} ProjectDXE branch guard")
    return ImageInfo("patched" if slot else "original", p, lo, hi, raw, slot)


def compress_alone(payload, nice_len):
    filters = [dict(id=lzma.FILTER_LZMA1, dict_size=1 << 24, lc=3, lp=0, pb=2,
                    mode=lzma.MODE_NORMAL, mf=lzma.MF_BT4, nice_len=nice_len, depth=0)]
    packed = lzma.compress(payload, format=lzma.FORMAT_ALONE, filters=filters)
    # Replace the encoder's unknown size with the firmware's explicit length.
    return packed[:5] + len(payload).to_bytes(8, "little") + packed[13:]


def patch_image(data, slot="PCIE4"):
    require(slot in VARIANTS, f"unknown patch target: {slot}")
    variant = VARIANTS[slot]
    report_slot(slot)
    info = inspect_image(data)
    require(info.state == "original", "image already patched")
    new_raw, lo, hi = info.raw, info.lo, info.hi
    for name in variant.slots:
        offset, _ = GUARDS[name]
        ci = 4 + offset
        require(new_raw[ci:ci + 2] == b"\xf8\x04", f"unexpected {name} instruction")
        print(f"{name} PE offsets 0x{offset:X}..0x{offset + 1:X}: F8 04 -> E0 FB")
        new_raw = new_raw[:ci] + PATCH_NEW_BYTES + new_raw[ci + 2:]
    packed = compress_alone(new_raw, variant.nice_len)
    require(len(packed) == hi - lo and packed[:13] == data[lo:lo + 13],
            "recompressed size or header differs, check Python/liblzma")
    require(decompress_alone(packed) == new_raw, "recompressed payload failed verification")
    result = data[:lo] + packed + data[hi:]
    require(sha256(result[info.ffs:hi]) == variant.ffs_sha256,
            f"recompressed ProjectDXE differs from {slot} reference, check Python/liblzma")
    require(len(result) == len(data) and result[:lo] == data[:lo] and result[hi:] == data[hi:],
            "unexpected change outside the LZMA stream")
    print(f"ProjectDXE at 0x{info.ffs:X}, LZMA stream [0x{lo:X}, 0x{hi:X})")
    print("changed bytes in stream:", sum(a != b for a, b in zip(data[lo:hi], packed)))
    return result


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("input", type=Path, help="your own verified 16 MiB chip dump")
    ap.add_argument("output", type=Path, nargs="?", help="new output file")
    ap.add_argument("--slot", type=str.upper, choices=VARIANTS, default="PCIE4",
                    help="Target slot (default PCIE4). " + SLOT_HELP)
    ap.add_argument("--dry-run", action="store_true", help="test the full patch in memory")
    args = ap.parse_args()
    if args.dry_run == (args.output is not None):
        ap.error("supply either a new output filename or --dry-run")
    data = read_image(args.input)
    print("input SHA-256: ", sha256(data))
    result = patch_image(data, args.slot)
    print("output SHA-256:", sha256(result))
    if args.dry_run:
        print("OK: dry run, no image written")
        return
    # Exclusive creation protects the input even through aliases and symlinks.
    with open(args.output, "xb", opener=lambda path, flags: os.open(path, flags, 0o600)) as fp:
        fp.write(result)
    require(read_image(args.output) == result, "output read-back failed, discard the file")
    print(f"OK: created and verified {args.output}")


if __name__ == "__main__":
    try:
        main()
    except (OSError, ValueError, lzma.LZMAError) as exc:
        sys.exit(f"ABORT: {exc}")
