[← README](../README.md)

# Hardware — chip, programmer and wiring

## BIOS flash chip

| Item | Value |
|---|---|
| Part | Winbond **W25Q128FVAIQ** (package marking `25Q128FVIQ`) |
| Package | PDIP-8 |
| Capacity | 128 Mbit = 16 MiB = 16 777 216 bytes |
| Supply | 2.7–3.6 V (**3.3 V only — never 5 V**) |
| JEDEC ID | `EF 40 18` (note: this ID is shared by several vendors' 128 Mbit parts) |
| Interface | Standard single-line SPI (flashrom uses RDID `0x90`/`0x9F` and READ `0x03`; program/erase use WREN `0x06` + page-program `0x02` / sector-erase `0x20` / chip-erase `0x60`) |

Pinout (top view, notch up, pin 1 top-left; pins number counter-clockwise):

```
        ┌──U──┐
 CS#  1 │    │ 8  VCC (3.3 V)
 DO   2 │    │ 7  HOLD# / IO3
 WP#  3 │    │ 6  CLK
 GND  4 │    │ 5  DI / MOSI
        └────┘
```

**IQ-variant note:** on the `…FVIQ` suffix the Quad-Enable (QE) bit is factory-set to
1, which repurposes pins 3 and 7 as IO2/IO3. In normal single-line SPI mode the chip
never drives IO2/IO3, so tying them to 3.3 V (as in the wiring below) is safe for all
operations flashrom performs on this chip. Do not change the QE bit.

## Programmer: Raspberry Pi + flashrom

Any Raspberry Pi with SPI0 works; the verified setup was a **Raspberry Pi 3 Model B+**
running Raspberry Pi OS Lite (Debian 13) with **flashrom 1.4.0** and
`/dev/spidev0.0`. The Pi's SPI logic is 3.3 V — correct for this chip, no level
shifter needed.

Enable SPI once:

```sh
sudo raspi-config nonint do_spi 0        # returns 0 when enabled
grep dtparam=spi /boot/firmware/config.txt   # expect: dtparam=spi=on
ls -l /dev/spidev0.0                     # expect the device node
```

## Wiring (Raspberry Pi PHYSICAL pin numbers)

Verified working wiring from the project (chip on a breadboard, short wires):

| BIOS chip pin | Signal | Raspberry Pi physical pin |
|---|---|---|
| 1 | CS# | 24 (GPIO8 / CE0) |
| 2 | DO / MISO | 21 (GPIO9) |
| 3 | WP# / IO2 | 1 (3.3 V) |
| 4 | GND | 25 |
| 5 | DI / MOSI | 19 (GPIO10) |
| 6 | CLK | 23 (GPIO11) |
| 7 | HOLD# / IO3 | 1 (3.3 V) |
| 8 | VCC | 17 (3.3 V) |

Notes on this exact configuration, stated honestly:

- Pi physical pins 1 and 17 are the same 3.3 V rail. Pins 3 and 7 share one wire to
  pin 1; for single-line SPI that is irrelevant (see the IQ note above).
- The verified setup had **no external pull-up resistors and no decoupling
  capacitor**, and it performed reliably: six full-chip reads across two chips and
  one programmed write+verify cycle, all at 500 kHz with zero errors. If you happen
  to have a 100 nF ceramic capacitor, placing it between chip pins 8 and 4 is good
  practice, but it is not required for this wiring to work.
- CS# has no pull-up; the Pi drives it actively during every transaction, which is
  what matters.
- Keep wires short. Breadboard jumpers of a few centimetres worked fine at 500 kHz.

## Safety rules

> [!WARNING]
> - **Power the Pi off and unplug it before connecting, removing or replacing the chip.**
> - **3.3 V only.** Applying 5 V to this chip destroys it.
> - **Program the chip outside the motherboard** (desoldered, or in a DIP-8 socket
>   adapter wired to the Pi). In-circuit "clip" flashing of a server board is not
>   covered by this guide and carries back-powering risks.
> - Confirm chip orientation (notch/dot toward pin 1) **before** powering on. A
>   reversed chip can be damaged.
> - Verify 3.3 V between chip pins 8 and 4 with a meter before first power-on if you
>   assembled the wiring yourself.
> - Handle the chip with anti-static precautions.

## Identifying the chip before you trust a dump

flashrom auto-detection on this wiring resolves the chip as
`Winbond "W25Q128.V" (16384 kB, SPI)` at 500 kHz. Because the JEDEC ID is
multi-vendor and both boards in this project carried the identical part, always
add the image-level checks from [`INSTALL_RASPBI.md`](INSTALL_RASPBI.md) (size,
IFD signature, board strings) before treating a dump as genuine.