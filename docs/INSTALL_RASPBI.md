[← README](../README.md)

# Installing the patched BIOS with a Raspberry Pi

This is **Stage 1**: dump your board's chip, patch your own dump, flash it, and
verify by read-back. Stage 2 (setting `0x54D=00` once the board boots) is in
[`SHELL_SETUP.md`](SHELL_SETUP.md).

Hardware, wiring and safety rules: [`HARDWARE.md`](HARDWARE.md). Read them first.

Why an external programmer: ASUS EZ Flash and USB FlashBack verify the image
signature and reject modified firmware. An SPI programmer bypasses nothing — it
simply writes the chip directly, which is the standard method for BIOS recovery
and modding.

Estimated total time: ~1.5–2 hours, dominated by the slow-but-conservative
500 kHz SPI clock (a full erase+write+verify cycle is ~20–30 minutes).

---

## 1. Prepare the Raspberry Pi

On the Pi (Raspberry Pi OS; Debian 13 used in the verified setup):

```sh
sudo apt update
sudo apt install -y flashrom
sudo raspi-config nonint do_spi 0          # enable SPI0
sudo raspi-config nonint get_spi           # expect: 0
grep dtparam=spi /boot/firmware/config.txt # expect: dtparam=spi=on
ls -l /dev/spidev0.0                       # expect the device node
```

Check power stability before programming — firmware writes are not the place for
an undervolted Pi:

```sh
vcgencmd get_throttled    # want: throttled=0x0
vcgencmd measure_temp
```

Note: on Debian/Raspberry Pi OS the binary lives at `/usr/sbin/flashrom`, which is
not always on a non-login SSH PATH — use the full path or `sudo`.

## 2. Dump YOUR chip (three independent reads)

Power the Pi **off**, unplug it, wire the chip per [`HARDWARE.md`](HARDWARE.md),
then power on. Identify the chip first (read-only probe):

```sh
sudo /usr/sbin/flashrom -p linux_spi:dev=/dev/spidev0.0,spispeed=500
# expect: Found Winbond flash chip "W25Q128.V" (16384 kB, SPI) on linux_spi.
```

Then three **separate** full reads (separate processes, never copy one file):

```sh
mkdir -p ~/bios-backup/$(date +%Y%m%d-%H%M%S) && cd ~/bios-backup/$(date +%Y%m%d-%H%M%S)
for i in 1 2 3; do
  sudo /usr/sbin/flashrom -p linux_spi:dev=/dev/spidev0.0,spispeed=500 -r read$i.bin
done
```

Each read takes ~7 minutes. Validate:

```sh
stat -c %s read1.bin read2.bin read3.bin     # each must be 16777216
sha256sum read1.bin read2.bin read3.bin      # all three identical
cmp read1.bin read2.bin && cmp read1.bin read3.bin
# from a checkout of this repository (or give the full path):
python3 tools/verify_image.py ~/bios-backup/<your-timestamp>/read1.bin --expect original
```

`verify_image.py` checks the size, the Intel Flash Descriptor signature at 0x10,
the ProjectDXE module, and that the image is **unpatched**. A dump that is all
`0xFF`/`0x00`, wrong size, or missing the signature means bad wiring or a wrong
chip — stop and fix that first.

**Keep these three reads.** They are your recovery material, together with the
physical original chip. Copy them off the Pi as well.

## 3. Patch your dump

From a copy of this repository (Python 3.8+, stdlib only — nothing to install):

```sh
python3 tools/apply_patch.py read1.bin my-z10pa-u8-patched.bin
python3 tools/verify_image.py my-z10pa-u8-patched.bin --expect patched
python3 tools/verify_image.py my-z10pa-u8-patched.bin --compare read1.bin
```

What the tools guarantee (all gates abort loudly on any mismatch):

- the ProjectDXE module is found **by GUID**, and the branch-guard pattern exactly once;
- the patched LZMA stream recompresses to **exactly the original length** with an
  identical header and re-decodes correctly (verified toolchain: Python 3.14 /
  liblzma 5.8; other toolchains fail the gate rather than guess);
- the output differs from your input **only inside the module's LZMA stream** —
  descriptor, ME region, NVRAM and everything else are untouched;
- an existing output file is never overwritten.

If `apply_patch.py` aborts with "guard pattern found 0 times" or a size gate
failure, **your BIOS version is not the verified one** — do not force anything.

## 4. Flash the patched image

> [!WARNING]
> Double-check the filename. This erases and rewrites the chip.

```sh
sudo /usr/sbin/flashrom -p linux_spi:dev=/dev/spidev0.0,spispeed=500 \
     -w my-z10pa-u8-patched.bin -V 2>&1 | tee write.log
```

flashrom erases, programs page by page and **verifies what it wrote**; expect
`Verification of flash OK` and exit code 0. Duration ~20–30 minutes at 500 kHz.
Keep `write.log`.

If anything fails or the verification step reports a mismatch: **do not boot the
board with this chip.** Power off, unplug, and go to Recovery (§7).

## 5. Read the chip back — twice

```sh
for i in 1 2; do
  sudo /usr/sbin/flashrom -p linux_spi:dev=/dev/spidev0.0,spispeed=500 -r verify$i.bin
done
sha256sum verify1.bin verify2.bin my-z10pa-u8-patched.bin
```

All three hashes must be **identical** (the SHA-256 `apply_patch.py` printed).
Only then power off the Pi.

## 6. Reinstall the chip and configure Stage 2

1. Power the Pi off and unplug it **before** removing the chip.
2. Return the chip to the Z10PA-U8 socket, orientation as noted before removal
   (notch/dot position). Double-check.
3. Boot the board. It should POST with the patched 3801 (the version string is
   unchanged — only two bytes of one module differ).
4. Continue with [`SHELL_SETUP.md`](SHELL_SETUP.md): set `IntelSetup:0x54D=00`,
   verify warm/cold-boot persistence, then install the Hyper M.2 card.

## 7. Recovery

- **Failed write / bad read-back:** power off, unplug, put the **original chip**
  (or re-flash your untouched `read1.bin` onto the spare) back in the board. The
  board returns to its known-good stock state.
- **Board won't POST after Stage 2:** restore `0x54D=04` from the USB Shell (see
  the "Restore" section of `SHELL_SETUP.md`), or reinstall the original chip.
- The patched image never touches the descriptor, ME region or NVRAM, so a
  failed Stage 2 cannot corrupt boards-level data — the risk is concentrated in
  the flash operation itself, which is why §4–5 verify before you reinstall.

## Command reference (verified session, 2026-12-28)

The exact commands used in the verified project session are recorded in
[`reports/Z10PA_SPI_READ_REPORT.md`](../reports/Z10PA_SPI_READ_REPORT.md) §6 and
[`reports/Z10PA_PROGRAMMING_READINESS.md`](../reports/Z10PA_PROGRAMMING_READINESS.md).
They match the steps above, with `spispeed=500` throughout and no force options.