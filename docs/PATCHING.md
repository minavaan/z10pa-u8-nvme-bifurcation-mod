[Home](../README.md) / Offline patching

# Build a patched image from your own dump

Use three independent [reads of your Z10PA-U8 chip](INSTALL_RASPBI.md#1-read-the-original), each exactly **16,777,216 bytes**. Keep the originals private and backed up. The ASUS 3801 download contains different modules, even with its capsule header removed.

Run the block below in Bash from the extracted repository root, where `tools/` is located. On the Pi, use `cd "$HOME/z10pa"` first. The scripts use Python 3.8+ with the standard `lzma` module. No administrator access, network connection or programmer is needed.

## Choose the target

Check the [slot layout](../README.md). Run **one** of these assignments in Bash. Keep the same terminal open for the commands below. If you open a new shell, repeat the assignment.

| Bash command | Target | Validation |
|---|---|---|
| `slot=PCIE4` | PCIE4 only | Tested on hardware |
| `slot=PCIE6` | PCIE6 only | Experimental, [offline tests only](THE_MOD.md#offline-test-results) |
| `slot=BOTH` | PCIE4 and PCIE6 | Experimental, [offline tests only](THE_MOD.md#offline-test-results) |

The patcher defaults to PCIE4 when invoked without `--slot`. The examples pass the target explicitly. Always start with the original dump. For BOTH, run the patcher once and [configure each slot in the UEFI Shell](SHELL_SETUP.md) after installation.

You can also [run the firmware emulation](THE_MOD.md#run-the-emulation) on the verified original. Compare the SHA-256 for your target with the output below. Only the emulator needs Unicorn.

## Build and verify

Use the three files in `~/z10pa-work` or change the `work` line to your backup directory. The block stops at the first error. It creates a new `patched.bin` and refuses to overwrite an existing file.

```bash
(
  set -eu
  work="$HOME/z10pa-work"
  : "${slot:?Choose a target first}"
  python3 tools/verify_image.py "$work/read1.bin" --expect original --identical "$work/read2.bin"
  python3 tools/verify_image.py "$work/read1.bin" --expect original --identical "$work/read3.bin"
  python3 tools/apply_patch.py "$work/read1.bin" "$work/patched.bin" --slot "$slot"
  python3 tools/verify_image.py "$work/patched.bin" --slot "$slot" --compare "$work/read1.bin"
)
```

Expect two `images identical` results. Check that the verifier reports the chosen target, **2 changed PE bytes** for one slot or **4** for both, and `OK`. Record the **target and output SHA-256** together. Board-specific settings can change this hash. Compare all later copies and chip reads with **your** output.

To preview the selected target without creating a file, run this command on a verified original. Adjust the input path if you changed the work directory.

```sh
python3 tools/apply_patch.py "$HOME/z10pa-work/read1.bin" --slot "${slot:?Choose a target first}" --dry-run
```

## If a check fails

| Result | Action |
|---|---|
| Different reads or wrong size | Check the wiring and chip. Take three fresh full reads in a new directory. |
| Layout, build, module or guard mismatch | Stop. The tools only support the [tested firmware](THE_MOD.md). |
| Already patched or wrong slot | Run `python3 tools/verify_image.py "$HOME/z10pa-work/patched.bin"` to identify the target. Rebuild from the original in a fresh directory if needed. |
| Recompression mismatch | Stop. The encoder must reproduce the selected module exactly. Try the [reference environment](THE_MOD.md) without weakening the checks. |
| Output exists or writing failed | Keep the verified reads. Use a fresh destination and disregard any partial file. |

If you built the image elsewhere, transfer the three reads and `patched.bin` privately to the Pi's work directory. [Program the spare](INSTALL_RASPBI.md#2-program-the-spare) only after verifying the transferred files.
