[Home](../README.md) / Raspberry Pi

# Read the original and program a spare

Follow the [wiring checks](HARDWARE.md) first. Use Bash on the Pi. Keep the system powered throughout each operation. Run each block separately and **stop on any error**.

At 500 kHz, I timed each full read at about 7 minutes. Programming the spare took about 26 minutes including verification.

Use a fresh `~/z10pa-work` directory outside the repository. If it already exists, preserve it and choose a different directory throughout. Extract the repository and name its top-level folder `~/z10pa` so that `~/z10pa/tools/verify_image.py` exists.

## 1. Read the original

With the original chip on the breadboard, power up the Pi and probe the chip.

```bash
sudo /usr/sbin/flashrom -p linux_spi:dev=/dev/spidev0.0,spispeed=500
```

Expect one Winbond `W25Q128.V` device, 16384 kB. A probe identifies the chip family. It cannot tell the original from the spare. If detection fails or is ambiguous, power down, unplug and check the wiring. Never force detection.

Take three separate reads. The block stops if the work directory already exists or any read or comparison fails.

```bash
(
  set -eu
  umask 077
  mkdir "$HOME/z10pa-work"
  cd "$HOME/z10pa-work"
  for i in 1 2 3; do
    sudo /usr/sbin/flashrom -p linux_spi:dev=/dev/spidev0.0,spispeed=500 -r "read$i.bin"
  done
  sudo chown "$(id -u):$(id -g)" read1.bin read2.bin read3.bin
  cmp read1.bin read2.bin
  cmp read1.bin read3.bin
  sha256sum read1.bin read2.bin read3.bin
)
```

All three hashes must match. Save copies on another trusted device and verify the hashes there. Shut down and unplug the Pi. Remove the original chip from the breadboard and store it safely.

**[Build and verify your image](PATCHING.md)** before continuing.

## 2. Program the spare

With the Pi unplugged, insert the compatible spare into the same breadboard holes in the same orientation. Power up and repeat the probe from step 1. If the spare contains firmware you need, back it up separately first.

On the Pi, run **one** Bash assignment matching the target recorded at build time. Use `slot=PCIE4`, `slot=PCIE6` or `slot=BOTH`. Keep this shell open through step 3. Repeat the assignment if you reconnect. **Only PCIE4 has been tested on hardware.** PCIE6 and BOTH print an [experimental warning](THE_MOD.md#offline-test-results).

Recheck the files on the Pi. Stop if the target or SHA-256 differs from your record.

```bash
(
  set -eu
  cd "$HOME/z10pa-work"
  cmp read1.bin read3.bin
  python3 "$HOME/z10pa/tools/verify_image.py" read1.bin --expect original --identical read2.bin
  python3 "$HOME/z10pa/tools/verify_image.py" patched.bin --slot "${slot:?Choose a target first}" --compare read1.bin
)
```

> [!WARNING]
> **The next block rechecks the target, then erases and writes the chip in the programmer.** Have the person at the hardware confirm the original is stored separately and the spare is fitted. Confirm the target and image hash before running it. Keep power connected until flashrom finishes.

```bash
(
  set -eu
  cd "$HOME/z10pa-work"
  python3 "$HOME/z10pa/tools/verify_image.py" patched.bin --slot "${slot:?Choose a target first}" --compare read1.bin
  sudo /usr/sbin/flashrom -p linux_spi:dev=/dev/spidev0.0,spispeed=500 -w patched.bin -V
)
```

Require exit status 0 and successful [flashrom verification](https://manpages.debian.org/trixie/flashrom/flashrom.8.en.html). With flashrom 1.4.0, I saw `VERIFIED.` on the last line. If either check fails, go to [Recovery](#recovery).

## 3. Read back before first boot

Read the entire spare in a separate process. Compare it byte for byte with the image you just wrote.

```bash
(
  set -eu
  cd "$HOME/z10pa-work"
  umask 077
  : "${slot:?Choose a target first}"
  if [ -e readback.bin ] || [ -L readback.bin ]; then
    echo "Stop. Choose a fresh read-back filename." >&2
    exit 1
  fi
  sudo /usr/sbin/flashrom -p linux_spi:dev=/dev/spidev0.0,spispeed=500 -r readback.bin
  sudo chown "$(id -u):$(id -g)" readback.bin
  python3 "$HOME/z10pa/tools/verify_image.py" readback.bin --slot "$slot" --identical patched.bin
)
```

Require `images identical`, `OK` and the recorded target and SHA-256. Label the spare with that target. Compare before booting because the firmware can update NVRAM during startup.

Shut down and unplug the Pi. Remove the spare from the breadboard. With the motherboard unplugged, install the spare in the motherboard's BIOS socket in the original orientation. Leave each [target slot and its paired slot](../README.md) empty, boot the board and [configure the split from USB](SHELL_SETUP.md).

## Recovery

If a write or comparison fails, leave the spare out of the motherboard. If the board fails to start, disconnect power and reinstall the untouched original chip. Check the boot target and storage dependencies before starting with the original x16 configuration.
