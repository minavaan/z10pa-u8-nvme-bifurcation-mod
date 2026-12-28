[← README](../README.md)

# The modification — technical description

## Board and firmware

| Item | Value |
|---|---|
| Board | ASUS Z10PA-U8 (LGA2011-3 workstation board, see ASUS manual links in SHELL_SETUP.md) |
| BIOS version | 3801, physical dump dated 2020-05-13; build string `S20051301` present inside modules |
| Flash chip | Winbond W25Q128FVAIQ (marking `25Q128FVIQ`), PDIP-8, 128 Mbit / 16 MiB, 2.7–3.6 V |
| JEDEC ID | `EF 40 18` |
| Reference image | SHA-256 `343633bdbdc8674d1d28eeb7b2fbe77623568f5c07645d2b86568e685b62c3ff` (three identical physical reads, 2026-12-28) |

## Why stock 3801 cannot persist four-way bifurcation

The board's PCIe topology for the PCIE4 slot is controlled at boot by the **ProjectDXE**
driver module (FFS GUID `b6c1c466-e78a-4202-801a-b7950e956e0b`). During DXE it evaluates
the `IntelSetup` variable triple `0x549 / 0x54D / 0x551` (IOU policy) and writes the
resulting lane configuration. With the stock module, a user-set `0x54D=00` (four x4
ports) is overwritten back to `04` (x16) by this writer logic, and a reset is requested —
so the setting never survives a reboot, even though it reads back correctly in the
session where it was written.

The observed NVAR history in the reference chip's NVRAM (17 IntelSetup records, including
four `0x54D` reversions `04 → 00 → 04`) is consistent with this behaviour.

## The two-byte patch

Inside the ProjectDXE module, the writer logic is guarded by the following machine code
(found in the decompressed PE image at offset `0x323f`; the decisive instruction starts
at PE offset `0x3247`):

```text
stock:    0F B6 84 24 FD 1A 00 00   movzx eax, byte [rsp+0x1afd]
          83 F8 04                   cmp   eax, 4          ; <-- F8 04 at 0x3248/0x3249
          74 0D                      je    +0x0d
          C6 44 24 30 01             mov   byte [rsp+0x30], 1
          C6 84 24 FD 1A 00 00 04    mov   byte [rsp+0x1afd], 4
          EB 1A                      jmp   +0x1a

patched:  ...                        (unchanged prefix)
          83 E0 FB                   and   eax, 0FB        ; <-- F8→E0, 04→FB
          74 0D                      je    +0x0d
          ...                        (remainder unchanged)
```

Changing `cmp eax, 4` to `and eax, 0FB` changes when the writer is skipped: stock
overwrites any value other than `04` with `04` (so a user-set `00` is reverted);
patched, the skip branch is also taken for `00`, so `00` survives (and a preset
`04` still stays x16). Measured/emulated behaviour matrix (0x549 initially `03`):

| Route | 0x54D before → after (stock) | 0x54D before → after (patched) | Outcome (patched) |
|---|---|---|---|
| Full 16 lanes to PCIE4 | `00 → 04` (x16, reset) | `00 → 00` | **4 × x4, no reset request** |
| Full 16 lanes to PCIE4 | `04 → 04` (x16) | `04 → 04` | x16 preserved |
| Shared slots | `00 → 03` (x8/x8, reset) | `00 → 03` | x8/x8, reset (unchanged) |

Only bytes `0x3248` (`F8→E0`) and `0x3249` (`04→FB`) of the PE image change.

## Where the patch lives in the raw image

The ProjectDXE FFS file stores its payload LZMA-compressed. In the reference image:

| Item | Value |
|---|---|
| ProjectDXE FFS header | offset `0xA13BD8` (GUID-first 24-byte header, size field `4019`) |
| LZMA section GUID | `ee4e5898-3914-4259-9d6e-dc7bd79403cf` |
| Compressed stream | `[0xA13C68, 0xA14B8B)` — 3 875 bytes |
| Decompressed payload | 14 702 bytes (PE image at payload offset 4) |

The patch is applied to the **decompressed** payload, which is then recompressed with
the exact parameters below so that the compressed stream keeps **exactly the same
length** — the image size and every other offset stay untouched:

```text
format   = LZMA_ALONE
filters  = FILTER_LZMA1, dict_size=16 MiB, lc=3, lp=0, pb=2,
           mode=NORMAL, mf=MF_BT4, nice_len=64, depth=0
```

`nice_len=64` was chosen specifically because it preserves the 3 875-byte stream
length for this payload. The recompressed stream does **not** need to equal the
factory stream byte-for-byte — the firmware decompresses it — what matters is
identical length, identical 13-byte LZMA_ALONE header, and correct decoding.
`tools/apply_patch.py` enforces all three (its "size-preservation gate").

Resulting image difference vs the original: **3 819 bytes, all inside the stream
interval** (first at `0xA13C8D`, last at `0xA14B8A`). Descriptor, ME/SPS region and
both NVRAM stores are unchanged.

Patched reference image: SHA-256
`c00d530020932357ce4aa8ad214bc0b4e19051e5fa79df3c398d653fb9d97c6e`.
`tools/apply_patch.py` in this repository reproduces it **byte-for-byte** from the
original dump (tested 2026-12-29 with Python 3.14.7 / liblzma 5.8.5; the
size-preservation gate makes any other toolchain fail loudly instead of producing
a differently-sized image).

## Version caveat

Only BIOS **3801 / S20051301** was analysed. Older or newer Z10PA-U8 builds have
different module layouts and offsets (the research notes explicitly record that
offsets differ from 3801). `tools/apply_patch.py` therefore:

1. locates the module **by GUID**, never by fixed offset;
2. requires the branch-guard pattern to occur **exactly once**;
3. refuses to write unless the size-preservation gate passes;
4. verifies that the output differs from the input **only inside the stream**.

On any other image these gates abort with a clear error. Nothing is guessed.

## Verification history (abridged)

- 2026-12-28: original chip read 3× (identical, `343633bd…`); patched image derived,
  byte-level diffed (3 819 bytes in-stream), module-by-module compared (327 PEs,
  exactly one changed); emulated writer tests (4 096 cases), counter tests and
  IioInit replays passed; image programmed to a spare chip and verified by read-back.
- 2026-12-28: board with programmed chip booted; `0x54D=00` persisted across warm and
  cold boots; **four NVMe drives at PCIe 3.0 x4 each** confirmed (see
  [`SHELL_SETUP.md`](SHELL_SETUP.md) §7); GPU and HBA kept x8/x8.
- 2026-12-29: this repository's standalone `apply_patch.py` re-verified to reproduce
  the reference patched image byte-for-byte.

Full read-out and readiness evidence: [`reports/`](../reports/).