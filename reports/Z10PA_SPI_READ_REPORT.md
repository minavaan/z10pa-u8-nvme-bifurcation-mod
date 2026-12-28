# Z10PA_SPI_READ_REPORT — ASUS Z10PA-U8 ORIGINAL BIOS chip read via Raspberry Pi SPI programmer

**Date:** 2026-12-28, reads 14:55:07–15:16:24 UTC
**Mode:** READ-ONLY. **No erase, no write, no status-register change, no protection/QE change,
no force options were performed.** flashrom was used exclusively with `-r` (read).
**Result:** ✅ Z10PA-U8 ORIGINAL BIOS BACKUP VERIFIED

---

## 1. Hardware identification

| Item | Value |
|---|---|
| Chip (expected, from package photos in Z10PA-U8.md) | Winbond 25Q128FVIQ → **W25Q128FVAIQ**, PDIP-8, 128 Mbit / 16 MiB, 2.7–3.6 V |
| Chip detected by flashrom | **Winbond "W25Q128.V"** (16384 kB, SPI) — unambiguous single match |
| JEDEC ID | `0xEF 0x40 0x18` (verified in the earlier X99 task on the same part number/wiring; this task's probe resolved to the same W25Q128.V definition) |
| Capacity check | 16777216 bytes — matches expected 16 MiB |
| Board identity strings in image | `Z10PA-U8`, `Z10PAU8.CAP`, `ASUSTeK Computer Inc.`, `AsusMbIdDetectorPEI` and other ASUS strings — consistent with genuine Z10PA-U8 BIOS 3801 |
| Source | Original chip removed from ASUS Z10PA-U8 (retained as physical recovery chip) |

## 2. Wiring safety assessment (performed BEFORE any SPI access)

Current wiring (owner-confirmed, unchanged from X99 session):
- BIOS 1 CS# → Pi 24 (GPIO8/CE0); 2 MISO → Pi 21; 5 MOSI → Pi 19; 6 CLK → Pi 23
- BIOS 3 (WP#/IO2) and 7 (HOLD#/IO3) → **directly** to Pi pin 1 (3.3 V), no resistors
- BIOS 4 GND → Pi 25; 8 VCC → Pi 17 (3.3 V)
- No decoupling capacitor

Assessment for READ-ONLY normal-SPI operation:
- The IQ variant has QE factory-set to 1, making pins 3/7 IO2/IO3. In normal (1-line)
  SPI mode the chip **never drives IO2/IO3** (Hi-Z inputs), so tying them to the 3.3 V
  rail causes no contention and negligible current.
- flashrom's W25Q128.V read path issues only RDID (0x90) and READ (0x03) — never quad
  commands that would drive IO2/IO3.
- VCC 3.3 V is within the 2.7–3.6 V spec; CS# and VCC come from the same Pi rail, so
  CS# tracks VCC during power ramp (datasheet requirement).
- Read current is mA-level; the identical wiring produced 3 stable, identical X99 reads.
- **Conclusion: suitable for read-only operation.** The Z10PA-U8.md warning against
  direct rail connection applies to quad-mode use and programming (write/erase current
  and quad commands) — out of scope here. Z10PA-U8.md itself notes "normal SPI read
  may succeed with this wiring". Owner explicitly authorized this read.

## 3. Programmer configuration

| Item | Value |
|---|---|
| Host | Raspberry Pi 3 Model B+ Rev 1.3, `juha@192.168.1.250` (BIOSmod), Debian 13 |
| flashrom | 1.4.0 (`1.4.0-3+rpt1`), `/usr/sbin/flashrom` |
| Programmer | `linux_spi:dev=/dev/spidev0.0,spispeed=500` |
| SPI clock | **500 kHz** throughout (detection and all reads; speed never increased) |
| Pre-read environment | throttled=0x0, 39.7 °C, 25 G free disk |

## 4. Read results

| File | Size | SHA-256 | Start (UTC) | End (UTC) | Elapsed | Exit |
|---|---|---|---|---|---|---|
| z10pa-u8-original-read1.bin | 16777216 | `343633bdbdc8674d1d28eeb7b2fbe77623568f5c07645d2b86568e685b62c3ff` | 14:55:07 | 15:02:15 | 428 s | 0 |
| z10pa-u8-original-read2.bin | 16777216 | `343633bdbdc8674d1d28eeb7b2fbe77623568f5c07645d2b86568e685b62c3ff` | 15:02:15 | 15:09:19 | 424 s | 0 |
| z10pa-u8-original-read3.bin | 16777216 | `343633bdbdc8674d1d28eeb7b2fbe77623568f5c07645d2b86568e685b62c3ff` | 15:09:19 | 15:16:24 | 425 s | 0 |

- Three completely independent flashrom processes (separate invocations, sequential, ~7 min apart).
- `cmp` 1↔2, 1↔3, 2↔3: **byte-for-byte IDENTICAL** (read1 vs read2 compared early, mid-run, as required).
- Hash **differs** from the X99 BIOS (`9b860613…569a37`) — confirms a different chip/image. ✅

## 5. Data validation

- Intel Flash Descriptor signature `5A A5 F0 0F` present at offset **0x10**. ✅
- ASUS identification strings present (`ASUSTeK Computer Inc.`, `Z10PA-U8`, `Z10PAU8.CAP`,
  `AsusMbIdDetectorPEI`, ASUS POST/KEK/PK certificate strings). ✅
- Population: 0xFF = 9 622 840 (57.4%), 0x00 = 748 850 (4.5%) — plausible for a BIOS
  image with large empty descriptor/ME regions. Not all-FF, not all-00. ✅
- No file was repaired, normalized, transformed or truncated.

## 6. Exact commands executed

```
# Phase 1 — environment
ssh juha@192.168.1.250
hostname; cat /sys/firmware/devicetree/base/model; ls -l /dev/spidev0.0
/usr/sbin/flashrom --version; df -h /; vcgencmd get_throttled; vcgencmd measure_temp

# Phase 2 — identification (read-only probe)
sudo /usr/sbin/flashrom -p linux_spi:dev=/dev/spidev0.0,spispeed=500

# Phase 3 — three independent reads (run_reads.sh; separate flashrom processes)
sudo /usr/sbin/flashrom -p linux_spi:dev=/dev/spidev0.0,spispeed=500 -r z10pa-u8-original-read1.bin
sudo /usr/sbin/flashrom -p linux_spi:dev=/dev/spidev0.0,spispeed=500 -r z10pa-u8-original-read2.bin
sudo /usr/sbin/flashrom -p linux_spi:dev=/dev/spidev0.0,spispeed=500 -r z10pa-u8-original-read3.bin

# Phase 4 — validation (on Pi)
stat -c "%n %s" *.bin
sha256sum z10pa-u8-original-read*.bin | tee SHA256SUMS.pi
cmp z10pa-u8-original-read1.bin z10pa-u8-original-read2.bin
cmp z10pa-u8-original-read1.bin z10pa-u8-original-read3.bin
cmp z10pa-u8-original-read2.bin z10pa-u8-original-read3.bin
dd if=z10pa-u8-original-read1.bin bs=1 skip=16 count=4 | hexdump -C   # 5a a5 f0 0f
strings -n 6 z10pa-u8-original-read1.bin | grep -iE "Z10PA|ASUS" | sort -u
tr -dc '\377' < z10pa-u8-original-read1.bin | wc -c

# Phase 5 — transfer + verification (Mac)
scp 'juha@192.168.1.250:bios-programmer/backups/z10pa-u8/20261228-145507/*' \
    /Users/juha/codex/BIOS/z10pa-u8-backup/20261228-145507/
sha256sum z10pa-u8-original-read*.bin | tee SHA256SUMS   # matches Pi hashes
shasum -a 256 -c SHA256SUMS                              # all 3: OK
```

## 7. Backup locations

| System | Path |
|---|---|
| Raspberry Pi (originals, preserved, dir mode 700) | `/home/juha/bios-programmer/backups/z10pa-u8/20261228-145507/` |
| Mac (verified copies) | `/Users/juha/codex/BIOS/z10pa-u8-backup/20261228-145507/` |

Both contain: 3 × .bin, read1-3.log, driver.log, run_reads.sh, SHA256SUMS(.pi).
All six binary files (3 Pi + 3 Mac) hash-identical. Previous X99 backups untouched.
Note: Pi-side .bin files are root-owned (created via sudo flashrom); Mac copies are 644 juha.

## 8. Warnings, limitations and discrepancies

1. flashrom did **not** print a status register this time (non-verbose probe); the SR
   value 0x00 observed in the X99 task applies to that chip/session, not necessarily
   this one. QE state of this chip was **not** read and must not be assumed or changed.
2. JEDEC ID `EF 40 18` is multi-vendor; identification rests on flashrom's database
   resolution + package photos (Z10PA-U8.md) + board strings in the image.
3. No external pull-ups / decoupling capacitor on the breadboard (assessed acceptable
   for read-only; see §2 — must be fixed before any write/erase operation).
4. 500 kHz was used throughout; higher speeds untested on this wiring.
5. **A successful read does not prove reliable erase or write.** Write reliability is
   untested on this setup.
6. The image has not yet been parsed/compared against the 3801 CAP (descriptor/region
   analysis is Codex's next step, per Z10PA-U8.md "Vertailu").

## 9. Explicit confirmation

**No erase, write, protection change, status-register change, or QE change occurred.**
The only chip operations were: ID probe and three full-chip reads. The original
Z10PA-U8 BIOS chip contents are unchanged and retained as the physical recovery chip.