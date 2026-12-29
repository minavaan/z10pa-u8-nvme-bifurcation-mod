[Home](../README.md) / Technical notes

# How the patch works and how I tested it

## Why the setting reverted

With PCIE3 empty, I set `IntelSetup:0x54D` to `0x00` and read it back successfully. After the next reset, I found it back at `0x04` (x16). The stock ProjectDXE driver had restored the x16 setting.

## Slot mapping

**I tested only PCIE4 on hardware.** [ASUS documents the two slot pairs on page 2-17](https://dlcdnet.asus.com/pub/ASUS/mb/Socket2011-R3/Z10PA-U8/Manual/E13693_Z10PA-U8_Series_UM_V3_WEB.pdf#page=37). I found the four PCIE4 controllers under CPU port 3 and the GPU and SAS controller sharing port 2 at x8 each. The BIOS has separate checks for those two port groups. This points to port 2 for PCIE6, but I have not confirmed that mapping with an NVMe adapter in PCIE6.

| Slot | Paired slot to leave empty | CPU port group | IntelSetup | Changed bytes in decompressed ProjectDXE executable |
|---|---|---|---|---|
| PCIE4 | PCIE3 | IOU1 (port 3) | `0x54D` | `0x3248–0x3249` |
| PCIE6 | PCIE5 | IOU0 (port 2) | `0x549` | `0x328D–0x328E` |

For each selected slot the patch changes `83 F8 04 74 0D` to `83 E0 FB 74 0D`. This lets the full-width branch keep either `0x00` (four x4 links) or `0x04` (x16). The shared x8/x8 branches stay unchanged. BOTH applies the two edits together. [Select the split in the UEFI Shell](SHELL_SETUP.md) after installing the spare.

## What the tools check

The [patcher](../tools/apply_patch.py) checks the flash layout, DXE volume, board marker and SHA-256 fingerprints of four firmware files. It locates ProjectDXE by GUID. The ASUS 3801 update capsule contains a different ProjectDXE file from the one I read from my chip.

The patcher checks both instruction sequences and recompresses the module using the selected variant's settings. All three variants preserve the 3,875-byte stream length, its header and every byte outside the stream, including NVRAM. Each variant has a distinct expected module hash in the [patch specification](../patch/projectdxe-patch.json).

The [verifier](../tools/verify_image.py) identifies the variant by hash and checks both instruction sequences. Use `--slot` to require the intended variant, `--compare` to compare with the original and `--identical` for exact chip read-back.

## Offline test results

The [emulator](../tools/emulate.py) tested the original BIOS and all three patches from the same dump.

| Test | Original | PCIE4 | PCIE6 | BOTH |
|---|---|---|---|---|
| Changed bytes in the decompressed executable | 0 | 2 in IOU1 | 2 in IOU0 | 4 across both |
| Simulated settings and reset cases passed | 196/196 | 196/196 | 196/196 | 196/196 |
| Lane configurations checked in IioInit | 4/4 | 6/6 | 6/6 | 9/9 |

**Image checks.** The [Python tests](../tests/test_patch.py) verified the exact edits, unchanged data outside the compressed stream and the expected module hash for each build. They also checked that the verifier rejects a different target and that the patcher rejects a second patch.

**Firmware emulation.** Unicorn runs the ProjectDXE and IioInit code extracted from the verified dump. Settings, devices and UEFI services are simulated. The test uses seven starting values per port group and four slot-sharing combinations, giving 196 cases per build. Each case checks the saved settings, whether the firmware requested a reset and whether a second pass leaves the settings stable.

On full-width routes, selected groups kept both x16 and four x4 links. Unselected groups followed the stock x16 policy. Shared routes returned to x8/x8. The BIOS lane initialization code (IioInit) also produced the expected widths and register writes, including four x4 links on **both** simulated groups at once.

These results cover firmware logic. Booting PCIE6 or BOTH, detecting drives and negotiating physical links on those builds still need hardware tests.

## Run the emulation

Use your [verified, unmodified 16 MiB chip dump](INSTALL_RASPBI.md#1-read-the-original). The test builds the patches in memory. It uses fixed test settings so the same cases run regardless of your saved BIOS settings. It never writes an image or accesses the programmer.

From the repository root on Linux or macOS, install [Unicorn 2.1.4](https://pypi.org/project/unicorn/2.1.4/) once in a separate Python environment. Only this installation needs a package download.

```sh
python3 -m venv "$HOME/z10pa-emu"
"$HOME/z10pa-emu/bin/python" -m pip install --only-binary=:all: unicorn==2.1.4
```

Run the test locally. Adjust the dump path if needed.

```sh
"$HOME/z10pa-emu/bin/python" -B tools/emulate.py "$HOME/z10pa-work/read1.bin"
```

Expect four `PASS` lines matching the [results above](#offline-test-results) and a final `OK`. The original passes when it reproduces the stock reset behavior. Warnings for PCIE6 and BOTH are expected. If any check fails, stop before programming.

To compare just one patch with the original, append `--slot PCIE4`, `--slot PCIE6` or `--slot BOTH`. BOTH tests the combined patch. Omitting `--slot` tests all three. Compare the printed image SHA-256 for the selected target with the [patcher's output](PATCHING.md#build-and-verify) from the same dump.

## PCIE4 results on my Z10PA-U8

| Check | What I observed |
|---|---|
| Original chip, BIOS 3801 S20051301 | I read the full 16 MiB three times. All three files matched byte for byte. |
| Spare chip | After flashrom 1.4.0 verified the write, I read the entire chip back once and confirmed it matched the patched file. |
| Boot | I booted from the spare and confirmed that `0x54D` stayed at `0x00` after both a warm reboot and a power cycle. |
| TrueNAS SCALE | I found four NVMe controllers under ports `00:03.0` through `00:03.3`. All four drives negotiated PCIe 3.0 x4. The GPU and SAS controller each retained x8. |

I checked link widths and speeds. I did not benchmark drive throughput. The [recommended wiring](HARDWARE.md) differs from the wiring I used for this test.

## Run the image tests

With Python 3.14.7 and liblzma 5.8.5, the PCIE4 output matched the image I programmed byte for byte. Run the following command from the repository root with your own verified original.

```sh
Z10PA_DUMP="$HOME/z10pa-work/read1.bin" python3 -B tests/test_patch.py -v
```

This separate suite checks all three variants without Unicorn. Without `Z10PA_DUMP`, it skips tests that need firmware. The reference whole-image hashes apply only to my saved dump and its PCIE4 output.
