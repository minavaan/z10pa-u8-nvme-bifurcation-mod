# Z10PA_PROGRAMMING_READINESS — Z10PA-U8 modified BIOS programming readiness assessment

**Date:** 2026-12-28
**Scope:** Assessment only. **No flash write, erase, status-register modification or
protection change has occurred at any point in this task.** The only chip interaction
was a read-only identification probe.

## Final status: READY FOR OWNER REVIEW — NOT PROGRAMMED

No concrete technical blocker was found. Residual risks are documented in §7 and are
judged acceptable-for-review but NOT eliminated. Programming requires separate explicit
authorization from the owner.

---

## 1. Environment verification (Phase 1, live on 2026-12-28)

| Check | Result |
|---|---|
| SSH | `juha@192.168.1.250`, hostname `BIOSmod` ✅ |
| Model | Raspberry Pi 3 Model B Plus Rev 1.3 ✅ |
| flashrom | `/usr/sbin/flashrom`, 1.4.0 (Debian/RP build `1.4.0-3+rpt1`) ✅ |
| SPI device | `/dev/spidev0.0` present (crw-rw---- root:spi) ✅ |
| Disk | 25 G free ✅ |
| Temperature | 40.8 °C ✅ |
| Throttling | `throttled=0x0` — no current or historical undervoltage/throttle events ✅ |
| SPI users | none (no flashrom/spidev processes, fuser clean) ✅ |
| Backups on Pi | X99 (3×) and Z10PA-U8 (3×) present; **all SHA-256 re-verified OK on disk** ✅ |

Backup hashes re-verified (disk only, no chip access):
- X99: `9b8606134a0a1efc246ebcad31cb64a73dd93109c296a23a41aa24d762569a37` ×3 OK
- Z10PA-U8 original: `343633bdbdc8674d1d28eeb7b2fbe77623568f5c07645d2b86568e685b62c3ff` ×3 OK

## 2. Spare chip identification (Phase 2, read-only probe @500 kHz)

```
Found Winbond flash chip "W25Q128.V" (16384 kB, SPI) on linux_spi.
Chip status register is 0x00.
```

- **Confirmed by flashrom:** W25Q128.V family definition, 16 MiB, single unambiguous match.
- **Owner-confirmed physical identity:** Winbond 25Q128FVIQ marking → W25Q128FVAIQ,
  PDIP-8, spare chip removed from ASUS X99 Deluxe. Both board chips are the same part.
- **JEDEC ID** `EF 40 18` (from the identical earlier X99 observation; multi-vendor ID —
  cannot distinguish spare from original, and both are the same model anyway).
- **SR1 = 0x00:** no block protection (BP0-2 clear), SRWD clear, WEL clear, WIP clear,
  SEC/TB clear. Chip idle and unwritten-protected.
- **Cannot be confirmed without reading chip contents / SR2:** the **QE bit state**
  (SR2.1). flashrom 1.4.0 reports "Chip status register 2 is NOT decoded" and provides
  no read-only SR2 query; reading it manually was out of scope. See §5.3 for why QE
  state does not block a single-line programming operation.

## 3. Modified image verification (Phase 3, independent, on Mac)

File: `offline-3801-S20051301/Z10PA-U8-3801-S20051301-IOU1-spare-only.bin`

| Check | Expected | Observed | Result |
|---|---|---|---|
| Size | 16777216 | 16777216 | ✅ |
| SHA-256 | `c00d530020932357ce4aa8ad214bc0b4e19051e5fa79df3c398d653fb9d97c6e` | identical | ✅ |
| IFD signature @0x10 | `5A A5 F0 0F` | `5a a5 f0 0f` | ✅ |
| CAP header | absent | image starts `FF FF …` (raw IFD); no CAP signature anywhere in first 0x800 | ✅ raw SPI image, not a CAP |
| Diff vs original physical backup | exactly 3819 bytes | 3819 | ✅ |
| All diffs within | [0xA13C68, 0xA14B8A] | min 0xA13C8D, max 0xA14B8A, all inside | ✅ |
| Descriptor [0,0x1000) | unchanged | unchanged | ✅ |
| ME/SPS [0x1000,0x800000) | unchanged | unchanged | ✅ |
| NVRAM stores [0x800000,0x880000) | unchanged | unchanged | ✅ |

Note: first differing byte is 0xA13C8D, not 0xA13C68 — this matches Codex's own
`comparison.json` ("stream [0xA13C68, 0xA14B8B); first diff 0xA13C8D, last 0xA14B8A"):
0xA13C68 is the LZMA stream start; the requirement "all differences restricted to the
interval" is satisfied. No discrepancy found.

## 4. Candidate transfer (Phase 4)

- Pi path: `/home/juha/bios-programmer/images/z10pa-u8-3801-S20051301/` (mode 700, new dir)
- Files: image + `comparison.json`, `SHA256SUMS`, `diff.csv`, `README.md`
- On-Pi verification: `sha256sum -c SHA256SUMS` → image, comparison.json, diff.csv **all OK**;
  full-image hash equals expected `c00d5300…97c6e`. ✅
- Kept separate from `backups/`; nothing overwritten. Filesystem copies only — no chip write.

## 5. Engineering assessment (Phase 5)

### 5.1 flashrom 1.4.0 support for this chip — CONFIRMED (source-verified)

From flashrom v1.4.0 source (`flashchips.c`, `spi25.c`, `spi.c`, `writeprotect.c`,
`spi25_statusreg.c`, `linux_spi.c`; note: the Pi runs the `-3+rpt1` rebuild of 1.4.0 —
assumed identical in these paths, minor-patch caveat noted):

- Chip definition `W25Q128.V`: `tested = TEST_OK_PREWB` — the flashrom project has
  tested **P**robe, **R**ead, **E**rase, **W**rite, **B**ypass on this definition.
- Erase support: 4 KiB sector (0x20), 32 KiB (0x52), 64 KiB block (0xD8), full chip
  (0x60 and 0xC7). Write: `SPI_CHIP_WRITE256` → page program. Read: `SPI_CHIP_READ` (0x03).
- Voltage range in definition: 2700–3600 mV — matches the physical chip.

### 5.2 Command set used by linux_spi — CONFIRMED single-line standard SPI

- `linux_spi.c` uses plain `spi_ioc_transfer` full-duplex tx/rx — **no quad/DTR/2-play
  capability exists in this driver at all**.
- Every program/erase operation goes through `spi_write_cmd()`:
  **WREN (0x06) → command (PP 0x02 / erase 0x20/0x52/0xD8/0x60/0xC7) → RDSR WIP polling**.
- Reads use READ (0x03) — already proven 6× (3× X99 + 3× Z10PA original).
- No 4-byte-address commands: chip is exactly 16 MiB and the definition has no
  FEATURE_4BA bits → no EAR (0xB7/0xC8/E9) usage.
- Conclusion: programming would use only standard single-line JEDEC commands, well
  within the chip's spec (program/erase commands rated D.C.–104 MHz; we run 0.5 MHz).

### 5.3 WP#/HOLD# tied directly to 3.3 V — assessed for both QE states

- **If QE=1 (IQ factory default):** pins 3/7 are IO2/IO3. In single-line SPI mode the
  chip never drives IO2/IO3 (Hi-Z), so the direct VCC tie causes no contention and no
  meaningful current. flashrom's single-line path never issues quad commands (5.2), so
  IO2/IO3 are never driven.
- **If QE=0:** pins are /WP and /HOLD. /HOLD#=1 = normal operation. /WP#=1 with SRWD=0
  (current SR1=0x00) = status register remains writable and no array protection results
  (per W25Q128FV datasheet SRWD/WP# table). Programming proceeds normally.
- Either way, the existing tie scheme is **electrically compatible with a future
  single-line program/erase operation**. It would only be hazardous if a quad command
  ever drove IO2/IO3 low against the rail — which this flashrom/driver combination
  cannot issue.
- CS# has no pull-up, but the Pi drives it actively during all operations; the same
  condition applied during all six successful reads.

### 5.4 Automatic status-register / protection changes by flashrom — NONE for this chip state

Source-verified behavior with SR1 = 0x00:

- Read/verify path: `unlock_flash_wp()` is skipped for reads; the fallback
  `spi_disable_blockprotect()` **reads SR1 first and returns without any write when the
  BP bits are already clear** (`spi25_statusreg.c`). → Our six historical reads issued
  **no** status-register writes.
- Future write/erase path: the WP framework's `write_wp_bits()` explicitly
  **"Skip[s] unnecessary register writes"** when actual == expected (writeprotect.c).
  With BP/TB/SEC/SRP/SRL/WPS all already 0, **no WRSR is issued**. Any WP state that
  were changed would be saved and restored (`register_chip_restore`) — a no-op here.
- **QE (SR2.1) is never touched:** QE is not part of the chip's `reg_bits` map
  (only bp/tb/sec/cmp/srp/srl/wps are), and no code path writes STATUS2 for this chip.
- The only status-bit activity during programming is **WREN (0x06)** setting the
  transient WEL latch before each page program/erase — inherent to every NOR flash
  program/erase, self-clearing after each operation. This is not a configuration change.
- If BP bits were ever set, flashrom would clear them and restore the original state
  afterwards — documented for completeness; not applicable at SR1=0x00.

### 5.5 Power stability — assessed against datasheet (W25Q128FV rev. H)

| Parameter (datasheet) | Value |
|---|---|
| Page program tPP | 0.7 ms typ / 3 ms max |
| Sector erase (4K) tSE | 100 ms typ (45 ms typ on IQ fast-erase rows) / 400 ms max |
| Chip erase tCE | 40 s typ / 200 s max |
| Active read current @1 MHz | 4 mA typ / 10 mA max |
| Program / erase current | 20 mA typ / **25 mA max** |
| Standby | 10 µA typ |
| VCC range | 2.7–3.6 V (Pi provides 3.3 V ±tolerance — in spec) |

- The Pi 3B+ 3.3 V rail supplies the chip's ≤25 mA peak trivially; sustained supply is
  not a concern (`throttled=0x0` confirms a healthy rail under Pi load).
- **Unmeasured risk:** the internal charge pump activates during program/erase (it is
  idle during reads). With no local decoupling capacitor and jumper-wire inductance,
  short VCC transients during pump switching cannot be excluded. No oscilloscope is
  available to the owner. Mitigation: none available; consequence would be a failed
  page program or verify mismatch — **detectable**, because flashrom verifies after
  writing and the chip remains identifiable/re-programmable.
- Reads exercised only the ~4 mA read mode; they are evidence of signal integrity at
  500 kHz, not of pump-transient immunity.

### 5.6 Do the successful reads prove programming readiness? — PARTIALLY

**Proven by reads:** Pi↔chip SPI signal integrity at 500 kHz; chip accepts commands and
returns correct data; identification and read paths stable across 6 reads / 2 chips /
2 sessions; wiring works for single-line transactions.

**NOT proven by reads:** chip acceptance of WREN/PP/erase commands (protocol-standard,
but unexercised on this rig); internal program/erase algorithms under this power
delivery; verify-after-write behavior; behavior across the erase→program current
transitions. The flashrom project's TEST_OK_PREWB status covers the protocol level on
reference hardware, which supports (but does not substitute for) confidence here.

### 5.7 Expected duration at 500 kHz (estimate, engineering inference)

- Pure 16 MiB transfer: ~268 s (measured read: 428 s incl. chunking overhead).
- Page programming: 65 536 pages × (≈4.2 ms transfer + 0.7–3 ms tPP + WREN/polling
  overhead) ≈ 7–12 min.
- Chip erase (0x60): ~40 s typ (max 200 s) + negligible SPI time.
- Verify read: ~7.5 min (measured).
- **Full erase + write + verify cycle: ≈ 20–30 minutes.** (Inference, not measurement.)

### 5.8 Recovery procedure if a future programming attempt fails

1. flashrom verifies after write; any mismatch is reported and the operation is not
   silently accepted. Do **not** boot the motherboard after a failed/partial write.
2. The **original Z10PA-U8 chip is untouched, unsocketed-from-nothing — it was never
   written and is stored separately** as the physical recovery chip. Worst case: power
   down, restore the original chip to the Z10PA-U8 in its original orientation, and the
   board returns to its known-good 3801 state.
3. The spare chip's current X99 content is fully backed up (`9b860613…`, 3 copies on
   Pi + Mac) — a botched spare-chip write is recoverable by re-writing the X99 backup
   or repurposing the chip.
4. No production data, TrueNAS, or Z10PA-U8 motherboard state is touched by any of
   these steps.

### 5.9 Concrete technical blockers

**None found.** Every checked dimension (chip support, command set, protection state,
voltage, QE compatibility, signal integrity evidence, recovery path) is either confirmed
suitable or a documented, detectable, recoverable risk. The residual risks in §7 are
honest limitations, not blockers.

## 6. Candidate image locations (for the authorized operation)

| Item | Value |
|---|---|
| Mac master | `/Users/juha/codex/BIOS/offline-3801-S20051301/Z10PA-U8-3801-S20051301-IOU1-spare-only.bin` |
| Pi candidate | `/home/juha/bios-programmer/images/z10pa-u8-3801-S20051301/Z10PA-U8-3801-S20051301-IOU1-spare-only.bin` |
| SHA-256 (both, verified) | `c00d530020932357ce4aa8ad214bc0b4e19051e5fa79df3c398d653fb9d97c6e` |
| Size (both) | 16777216 bytes |
| Target chip | Spare W25Q128FVAIQ (ex-X99 Deluxe), on programmer, `/dev/spidev0.0` |
| Programmer config | `linux_spi:dev=/dev/spidev0.0,spispeed=500` |

## 7. Risks and unresolved issues

1. **Write/erase never exercised on this rig.** Reads ≠ write proof (§5.6). First
   authorized write should be followed immediately by full-chip read-back + compare.
2. **No decoupling capacitor / no scope.** Charge-pump transients during program/erase
   are unmeasured (§5.5). Detectable via verify; recoverable per §5.8.
3. **QE state unknown** (SR2 not readable with flashrom 1.4.0 read-only tooling).
   Assessed harmless for single-line operation in both QE states (§5.3). Must not be
   changed by anyone.
4. **flashrom build caveat:** analysis based on upstream v1.4.0; the Pi runs
   `1.4.0-3+rpt1`. The relevant code paths (chip definition, spi25, WP framework) are
   upstream-stable; a Debian/RP-specific patch altering them is unlikely but unverified.
5. **JEDEC ID is multi-vendor**; physical identity rests on owner/marking confirmation.
6. Identical chip models mean **software cannot distinguish spare from original** —
   the operator must physically guarantee which chip is on the programmer before any
   write (owner-confirmed swap on 2026-12-28; keep the original chip stored separately
   and labeled).
7. OTP region (1 KiB) exists on this chip family; flashrom's normal `-w` does not touch
   it. No OTP operation is proposed.

## 8. Proposed verification procedure AFTER a future authorized programming

(For Codex/owner execution under separate authorization — NOT performed here.)

1. Pre-write: confirm chip identity probe (W25Q128.V, SR1=0x00), confirm candidate hash
   on Pi = `c00d5300…97c6e`, confirm Pi powered stably (`throttled=0x0`).
2. Write: `sudo /usr/sbin/flashrom -p linux_spi:dev=/dev/spidev0.0,spispeed=500 -w <candidate> -V`
   (flashrom erases, programs, and verifies internally). Record full log + exit code.
3. Independent read-back: **two** separate full reads to new files in a new timestamped
   directory; require both 16777216 bytes and SHA-256 == `c00d5300…97c6e`, and
   `cmp` equality between them and against the candidate.
4. Transfer read-backs to Mac; re-verify hashes there.
5. Only then consider the programmed spare chip fit for motherboard installation tests.
   Any mismatch: power down, do not boot, restore according to §5.8.

## 9. Sources and evidence

- Live commands on BIOSmod 2026-12-28 (Phase 1/2 outputs quoted above).
- flashrom v1.4.0 source (github.com/flashrom/flashrom, tag v1.4.0):
  `flashchips.c` (W25Q128.V definition), `spi25.c` (`spi_write_cmd`, `spi_nbyte_program`,
  erase functions), `spi.c`, `linux_spi.c` (spi_ioc_transfer single-line),
  `spi25_statusreg.c` (`spi_disable_blockprotect_generic` early-return),
  `writeprotect.c` (`write_wp_bits` skip-unnecessary-writes), `flashrom.c`
  (`unlock_flash_wp`, `prepare_flash_access`).
- Winbond W25Q128FV datasheet (rev. H, 04/29/2013, via digikey mirror linked in
  Z10PA-U8.md): timings §9.7, DC characteristics §9.4, voltage §9.2, frequencies §9.6.
- Codex artifacts: `offline-3801-S20051301/{README.md, comparison.json, diff.csv,
  emulation.txt, SHA256SUMS}`.
- Prior task reports: `X99_SPI_READ_REPORT.md`, `Z10PA_SPI_READ_REPORT.md`.

## 10. Explicit confirmation

**No flash write, no erase, no status-register modification, no protection change, and
no QE change occurred during this assessment.** The only chip operation was one
read-only identification probe (RDID + RDSR reads). The original Z10PA-U8 recovery chip
remains untouched and stored separately.