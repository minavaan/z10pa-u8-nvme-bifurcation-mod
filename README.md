# ASUS Z10PA-U8 — 4× NVMe PCIe x4 bifurcation BIOS mod

A verified, minimal **two-byte firmware patch** for the ASUS Z10PA-U8 motherboard
that makes the four-way PCIe bifurcation setting (`IntelSetup 0x54D = 00`) persist
across reboots, so a passive **ASUS Hyper M.2 x16 card** works with **four separate
NVMe drives, each on its own x4 link**.

**Result, verified on real hardware 2026-12-28:** four NVMe controllers appeared
under four separate CPU root ports, each negotiating PCIe 3.0 x4 @ 8.0 GT/s, with
the GPU and SAS HBA keeping their x8/x8 links (see [`docs/SHELL_SETUP.md`](docs/SHELL_SETUP.md)
§7 for the verification commands and observed output).

> [!IMPORTANT]
> **This repository intentionally contains NO firmware image.** It ships the patch
> specification, the tools that apply and verify it, and the full documentation.
> You apply the patch to **your own** chip dump, so your board's MAC address,
> serial number and NVRAM/Setup history never leave your hands. (Full reasoning
> in [Why no binary?](#why-no-binary)).

---

## The problem

On stock ASUS Z10PA-U8 BIOS **3801**, the four-way bifurcation value can be written
(e.g. from a UEFI Shell: `IntelSetup:0x54D=0x00`) and reads back correctly in the
current session — but the firmware's **ProjectDXE** driver overwrites it back to
`04` (x16 mode) on reset. The setting never persists, and the Hyper card is unusable.

## The fix

The ProjectDXE driver module (FFS GUID
`b6c1c466-e78a-4202-801a-b7950e956e0b`) contains the writer logic that restores
`0x54D=04`. One instruction inside it is changed:

| | PE offset 0x3247 | meaning |
|---|---|---|
| Stock | `83 F8 04 74 0D` | `cmp eax, 4` → restore path taken |
| Patched | `83 E0 FB 74 0D` | `and eax, 0FB` → restore path skipped |

Only two bytes change (`0x3248: F8→E0`, `0x3249: 04→FB`). With the patch:

| Situation (0x549 initially 03) | 0x54D before → after | Result |
|---|---|---|
| Original, full route | `00 → 04` | x16, reset requested |
| **Patched, full route** | **`00 → 00`** | **4 × x4, no reset request** |
| Patched, full route | `04 → 04` | x16 (preset value preserved) |
| Patched, shared route | `00 → 03` | x8/x8, reset requested (unchanged) |

Everything else in the image — descriptor, ME/SPS region, both NVRAM stores, all
other 326 modules — is preserved byte-for-byte. Full technical detail, including
the LZMA packaging used to keep the image size identical: [`docs/THE_MOD.md`](docs/THE_MOD.md).

## Quick start

Two stages are involved. **Stage 1** installs the patched BIOS (the chip must be
programmed with an external SPI programmer — ASUS EZ Flash and USB FlashBack reject
modified images because of signature checks). **Stage 2** sets the persisting
bifurcation value once the board boots the patched BIOS.

1. **Read your board's BIOS chip** with a Raspberry Pi + flashrom and keep three
   verified copies → [`docs/INSTALL_RASPBI.md`](docs/INSTALL_RASPBI.md) §1–2
2. **Apply the patch to your dump** and verify it →
   [`docs/INSTALL_RASPBI.md`](docs/INSTALL_RASPBI.md) §3
   ```sh
   python3 tools/apply_patch.py my-z10pa-u8-dump.bin my-z10pa-u8-patched.bin
   python3 tools/verify_image.py my-z10pa-u8-patched.bin --expect patched
   ```
3. **Flash the patched image** to the chip (flashrom erases, writes and verifies) →
   [`docs/INSTALL_RASPBI.md`](docs/INSTALL_RASPBI.md) §4–5
4. **Read the chip back twice** and compare hashes before reinstalling it →
   [`docs/INSTALL_RASPBI.md`](docs/INSTALL_RASPBI.md) §6
5. **Boot, then set `IntelSetup:0x54D=00`** from a USB UEFI Shell and verify warm
   and cold boot persistence → [`docs/SHELL_SETUP.md`](docs/SHELL_SETUP.md)
6. **Install the populated Hyper M.2 card** in PCIE4 (PCIE3 empty) and verify four
   x4 links → [`docs/SHELL_SETUP.md`](docs/SHELL_SETUP.md) §7

Hardware requirements (chip, programmer, wiring, safety): [`docs/HARDWARE.md`](docs/HARDWARE.md).

## Repository layout

```
├── README.md                  this file
├── LICENSE                    MIT for code & docs (see firmware note inside)
├── patch/
│   └── projectdxe-patch.json  machine-readable patch specification
├── tools/
│   ├── apply_patch.py         apply the 2-byte patch to your own dump (stdlib only)
│   └── verify_image.py        verify original/patched state, compare images
├── docs/
│   ├── THE_MOD.md             technical description + verification evidence
│   ├── HARDWARE.md            chip, Raspberry Pi programmer, wiring, safety
│   ├── INSTALL_RASPBI.md      step-by-step dump → patch → flash → read-back
│   └── SHELL_SETUP.md         post-install: set 0x54D=00 from USB UEFI Shell
└── reports/                   read-out and readiness reports from the verified project
    ├── X99_SPI_READ_REPORT.md
    ├── Z10PA_SPI_READ_REPORT.md
    └── Z10PA_PROGRAMMING_READINESS.md
```

## Why no binary?

Two reasons, both deliberate:

1. **Privacy.** A full modified image contains board-specific data — MAC address,
   serial number, and the NVRAM/Setup value history of the one board it was made
   from. The tools let you patch *your own* dump instead, so nothing personal is
   ever published.
2. **Respect for the firmware.** The BIOS is ASUS's copyrighted work. This repo
   documents a two-byte modification to code on a chip you own and distributes
   only the patch logic, verification tooling and writeups.

## Verification evidence

The patch and tooling were verified end-to-end on one physical board in December 2026:

- Original chip read three times, identical: SHA-256
  `343633bdbdc8674d1d28eeb7b2fbe77623568f5c07645d2b86568e685b62c3ff` (16 MiB,
  Winbond W25Q128FVAIQ, BIOS 3801 / build S20051301)
- Patched image, 3 819 differing bytes, all inside the ProjectDXE LZMA stream:
  SHA-256 `c00d530020932357ce4aa8ad214bc0b4e19051e5fa79df3c398d653fb9d97c6e`
- `tools/apply_patch.py` (this repo) reproduces that patched image **byte-for-byte**
  from the original dump (tested 2026-12-29, Python 3.14 / liblzma 5.8)
- Programmed to a spare chip, board booted, `0x54D=00` persisted across warm and
  cold boots, **four NVMe drives at x4 each** confirmed in the OS

Details: [`docs/THE_MOD.md`](docs/THE_MOD.md) and [`reports/`](reports/).

## Scope and limitations

- **Verified for ASUS Z10PA-U8 BIOS 3801 (build S20051301) only.** Other BIOS
  versions have different module layouts; `apply_patch.py` locates the module by
  GUID and refuses to run when the expected machine-code guard is not found
  exactly once, so wrong-version application fails loudly instead of corrupting
  an image.
- The patch changes only the persistence behaviour of `0x54D`. It does **not**
  set the value for you — that is Stage 2 (`docs/SHELL_SETUP.md`).
- Programming happens at 500 kHz SPI on a Raspberry Pi; a full erase+write+verify
  cycle takes roughly 20–30 minutes. This is slow but conservative.

## Safety warnings

> [!WARNING]
> - Flashing firmware can **brick** your motherboard. You do this at your own risk.
> - **Keep your original BIOS chip and a verified dump of it.** They are your recovery path.
> - Always **power off and unplug** before connecting or removing the chip.
> - The chip is **3.3 V only — never apply 5 V.**
> - Program the chip **outside the motherboard** (desoldered or in a socket adapter).
> - After any write, **read the chip back and compare hashes before booting.**
>   If verification fails, do not boot — restore the original chip.

## Disclaimer & license

This project is **not affiliated with, endorsed by, or supported by ASUSTeK
Computer Inc.** ASUS, ASUS and the ASUS logo are trademarks of their respective
owner. The repository's own code and documentation are licensed under the MIT
License (see [LICENSE](LICENSE)); that license explicitly grants no rights to any
ASUS firmware. No firmware images are distributed here.