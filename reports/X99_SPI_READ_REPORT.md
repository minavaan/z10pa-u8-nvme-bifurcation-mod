# X99_SPI_READ_REPORT — ASUS X99 Deluxe BIOS chip read via Raspberry Pi SPI programmer

**Date:** 2026-12-28
**Mode:** READ-ONLY. No erase, no write, no protection/status-register changes, no force options.
**Result:** ✅ SPI READ VALIDATED — X99 BIOS BACKUP VERIFIED

---

## 1. Chip identification

| Item | Value |
|---|---|
| Detected chip (flashrom) | **Winbond "W25Q128.V"** (16384 kB = 16 MiB, SPI) |
| JEDEC ID | `0xEF 0x40 0x18` (Winbond, 128 Mbit) |
| Capacity | 16777216 bytes — matches expected W25Q128FV family |
| Ambiguity | None — single match; `flashrom -V` probed the full table and resolved to W25Q128.V |
| Status register (read during probe) | `0x00` — SRWD/BP0-2 clear, WEL clear, WIP clear (chip unproTECTED, idle) |
| Family warning | flashrom: "This chip may contain one-time programmable memory" (standard for W25Q128 family; informational) |

Note: JEDEC ID `EF 40 18` is shared by several vendors' 128 Mbit parts; flashrom's
database resolution picked Winbond W25Q128.V. The physical chip came from an ASUS
X99 Deluxe spare board and matches the expected Winbond W25Q128FV family.

## 2. Programmer configuration

| Item | Value |
|---|---|
| Host | Raspberry Pi 3 Model B+ Rev 1.3, `juha@192.168.1.250` (BIOSmod) |
| flashrom | 1.4.0 (`1.4.0-3+rpt1`), `/usr/sbin/flashrom` |
| Programmer | `linux_spi:dev=/dev/spidev0.0,spispeed=500` |
| SPI clock | **500 kHz** — used for detection AND all three reads (detection succeeded at 500 kHz; no fallback to 250 kHz needed) |
| Hardware | Breadboard wiring, visually inspected; **no external pull-ups, no decoupling capacitor** |

## 3. Read results

Backup directory (Pi): `~/bios-programmer/backups/x99-deluxe/20261228-053048/`
Backup directory (Mac): `~/codex/BIOS/x99-deluxe-backup/20261228-053048/`

| File | Size | SHA-256 | Read duration | Exit code |
|---|---|---|---|---|
| x99-original-read1.bin | 16777216 | `9b8606134a0a1efc246ebcad31cb64a73dd93109c296a23a41aa24d762569a37` | 428 s | 0 |
| x99-original-read2.bin | 16777216 | `9b8606134a0a1efc246ebcad31cb64a73dd93109c296a23a41aa24d762569a37` | 424 s | 0 |
| x99-original-read3.bin | 16777216 | `9b8606134a0a1efc246ebcad31cb64a73dd93109c296a23a41aa24d762569a37` | 428 s | 0 |

- Three **completely independent** flashrom processes (separate invocations, ~7 min apart;
  no file copying).
- `cmp` 1↔2, 1↔3, 2↔3: **byte-for-byte IDENTICAL**.
- SHA-256 identical on Raspberry Pi and Mac after transfer (SHA256SUMS vs SHA256SUMS.pi).

## 4. Data plausibility

- 0xFF bytes: 6 356 177 / 16 777 216 (37.9%) — typical for BIOS with unused/empty regions.
- 0x00 bytes: 926 648 (5.5%).
- Offset 0x10: `5a a5 f0 0f ...` — ASUS flash-layout descriptor signature,
  consistent with a genuine ASUS motherboard BIOS.
- Structured data (MAC-address-like tables, code regions) visible throughout.
- Not all-0xFF, not all-0x00. ✅ Plausible firmware.

## 5. Warnings and errors encountered

1. First driver-script attempt exited 127 immediately (`/usr/bin/time` not installed on
   the Pi). **No flashrom ran, no chip access occurred.** Script fixed (bash date
   arithmetic) and re-run; logs of the failed attempt were replaced (no .bin files existed).
2. flashrom informational: OTP-memory note for the W25Q128 family (see §1).
3. dmesg on the Pi shows a benign `OF: overlay: WARNING: memory leak ... /soc/spi@7e204000/status`
   (known Raspberry Pi firmware/overlay quirk, pre-existing).
4. No SPI errors, retries, or verification failures during any read.

## 6. Exact commands executed

```
# Phase 1 — environment
hostname; ls -l /dev/spidev0.0; /usr/sbin/flashrom --version; vcgencmd get_throttled

# Phase 2 — identification (read-only probe)
sudo /usr/sbin/flashrom -p linux_spi:dev=/dev/spidev0.0,spispeed=500
sudo /usr/sbin/flashrom -V -p linux_spi:dev=/dev/spidev0.0,spispeed=500

# Phase 3 — three independent reads (run_reads.sh, separate flashrom processes)
sudo /usr/sbin/flashrom -p linux_spi:dev=/dev/spidev0.0,spispeed=500 -r x99-original-read1.bin
sudo /usr/sbin/flashrom -p linux_spi:dev=/dev/spidev0.0,spispeed=500 -r x99-original-read2.bin
sudo /usr/sbin/flashrom -p linux_spi:dev=/dev/spidev0.0,spispeed=500 -r x99-original-read3.bin

# Phase 4 — validation
stat -c "%n %s" x99-original-read*.bin
sha256sum x99-original-read*.bin
cmp x99-original-read1.bin x99-original-read2.bin
cmp x99-original-read1.bin x99-original-read3.bin
cmp x99-original-read2.bin x99-original-read3.bin
tr -dc '\377' < x99-original-read1.bin | wc -c      # 0xFF population
tr -dc '\000' < x99-original-read1.bin | wc -c      # 0x00 population
hexdump -C x99-original-read1.bin | head

# Phase 5 — transfer + verification
scp 'juha@192.168.1.250:bios-programmer/backups/x99-deluxe/20261228-053048/*' \
    ~/codex/BIOS/x99-deluxe-backup/20261228-053048/
sha256sum x99-original-read*.bin                     # on Mac, compared to Pi hashes
```

## 7. Backup locations

| System | Path |
|---|---|
| Raspberry Pi (originals, preserved) | `/home/juha/bios-programmer/backups/x99-deluxe/20261228-053048/` |
| Mac (copies, verified) | `/Users/juha/codex/BIOS/x99-deluxe-backup/20261228-053048/` |

Both contain: 3 × .bin, read1-3.log, driver.log, run_reads.sh, SHA256SUMS(.pi).
No pre-existing BIOS backups were overwritten (target directory was new/empty).
Note: the .bin files on the Pi are owned by root (created via sudo flashrom); Mac copies are 644 juha.

## 8. Remaining risks and limitations

- **A successful READ does not prove reliable ERASE or WRITE.** Write/erase paths were
  not exercised at all in this task. Verify write reliability (write-verify loop,
  compare-after-write) before trusting any programming operation on the Z10PA-U8.
- Wiring has **no pull-ups (WP#/HOLD#/CS#) and no decoupling capacitor**. Reads at
  500 kHz were stable, but marginal signal integrity could appear at higher clocks
  or during write/erase current spikes. Add the documented pull-ups and 100 nF cap
  before any write operations.
- JEDEC ID `EF 40 18` is multi-vendor; identification rests on flashrom's database
  resolution plus provenance (X99 Deluxe spare board). Exact part number on the chip
  package should be visually confirmed by Codex if absolute certainty is required.
- 500 kHz reads took ~7 min each; higher speeds are untested on this wiring.
- Chip status register showed 0x00 (unprotected). If the original BIOS had any
  lock bits they were already clear; no lock state was changed by this task.