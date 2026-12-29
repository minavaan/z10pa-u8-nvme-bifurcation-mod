[Home](../README.md) / Hardware

# Prepare the SPI programmer - Raspberry Pi in this case.

You can use any BIOS programming tool you want. I used a Raspberry Pi 3 Model B+ with flashrom 1.4.0. I plugged the BIOS chip directly into a solderless breadboard, straddling the center gap, and connected it to the Pi with short jumper wires. After reading the original chip, I swapped in the spare and programmed it the same way.

Both chips were Winbond **W25Q128FVAIQ** (16 MiB, DIP-8), marked **25Q128FVIQ**. I took the spare chip from a broken Asus X99 motherboard.

Check the package markings and orientation on both chips. Label the original and the spare before removing either one.

> [!WARNING]
> Use **3.3 V** power and logic. Never connect 5 V. Work with the chip removed from the motherboard. Shut down and unplug the motherboard and programmer before handling a chip or changing wires. Photograph the original orientation first.

## Set up the Pi with no chip connected

On Raspberry Pi OS, install the tools and enable [SPI0](https://www.raspberrypi.com/documentation/computers/raspberry-pi.html).

```sh
sudo apt update
sudo apt install flashrom python3
sudo raspi-config nonint do_spi 0
```

Reboot if needed. Confirm that the device exists and Python can load LZMA.

```sh
ls -l /dev/spidev0.0
/usr/sbin/flashrom --version
python3 -c "import lzma"
```

Shut down the Pi and unplug it.

## Wire the breadboard

> [!IMPORTANT]
> **Do as I say, not as I do.** Follow the **Recommended** column for both reading and programming. The last column documents how I successfully programmed the spare. I have not bench-tested the recommended layout.
>
> **You must verify the wiring yourself before applying power, even if you follow the Recommended column.** Check each connection against the manufacturer's datasheet for your exact chip and the [official Raspberry Pi documentation](https://www.raspberrypi.com/documentation/computers/raspberry-pi.html) for your board. For the chip shown here, see the [Winbond W25Q128FV datasheet, Rev. M, PDIP pinout on page 9](https://www.winbond.com/resource-files/w25q128fv%20rev.m%2005132016%20kms.pdf#page=10) and [Winbond's pull-up guidance](https://www.winbond.com/hq/support/faq/technical/?__locale=en). If anything is unclear, leave the power disconnected.

Leave the chip out while wiring. Viewed from above with the notch up, pins 1–4 run down the left side and pins 5–8 run up the right. Pi numbers are **physical header pins**.

| Chip pin | Signal | Recommended | What I used to program the spare |
|---|---|---|---|
| 1 | CS# | Pi 24 (CE0) plus 10 kΩ to chip pin 8 | Pi 24 (CE0) only |
| 2 | DO | Pi 21 (MISO) | Pi 21 (MISO) |
| 3 | WP# / IO2 | 10 kΩ to chip pin 8 | Pi 3 (GPIO2, input high) |
| 4 | GND | Pi 25 (ground) | Pi 25 (ground) |
| 5 | DI | Pi 19 (MOSI) | Pi 19 (MOSI) |
| 6 | CLK | Pi 23 (SCLK) | Pi 23 (SCLK) |
| 7 | HOLD# / IO3 | 10 kΩ to chip pin 8 | Pi 5 (GPIO3, input high) |
| 8 | VCC | Pi 17 (3.3 V) | Pi 17 (3.3 V) |
| 8 and 4 | Supply bypass | 100 nF ceramic capacitor | No capacitor |

1. Connect the six jumpers shown in the **Recommended** column. Leave Pi pins 3 and 5 disconnected.
2. Use three separate 10 kΩ resistors. Connect one end of each to chip pin 8 (3.3 V). Connect the other ends to chip pins 1, 3 and 7 respectively. Keep the jumper from chip pin 1 to Pi pin 24 in place.
3. Fit the capacitor between the contacts for chip pins 8 and 4, as close to the chip as possible.

The separate resistors hold the lines high when idle without relying on the Pi's GPIO configuration. **Never connect chip pins 3 or 7 directly to power or ground.** The IQ part can use both as data lines. Leave Quad Enable unchanged. See [Winbond's Quad Enable warning in section 7.1.10](https://www.winbond.com/resource-files/w25q128fv%20rev.m%2005132016%20kms.pdf#page=19).

I changed the wiring after reading the original chip. With the GPIO connections shown above, I verified the spare against its backup, programmed it and confirmed that a separate full read matched the patched image byte for byte.

Use the [Pi header diagram](https://pinout.xyz/) to locate the physical pins.

## Check before inserting a chip

1. Check for wiring errors and shorts with power disconnected.
2. With the chip **still out**, power the Pi. Place the black meter probe on the breadboard contact for pin 4 and the red probe on the contact for pin 8. Expect about +3.3 V. Stop if voltage or polarity is wrong.
3. Shut down and unplug the Pi. Align pin 1 with the CS# jumper. Place the BIOS chip across the breadboard’s center gap, with four pins on each side.
4. [Read the original chip three times](INSTALL_RASPBI.md#1-read-the-original).
