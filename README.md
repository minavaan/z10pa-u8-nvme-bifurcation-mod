# ASUS Z10PA-U8 PCIe bifurcation for NVMe drives

When I enabled four-way bifurcation on my Z10PA-U8, the stock BIOS reset **PCIE4** to x16 on every reboot. This patch lets the board keep **x4/x4/x4/x4** after you select it once in the UEFI Shell.

> [!IMPORTANT]
> **I tested only PCIE4 on hardware.** PCIE6 and BOTH are experimental. All three builds passed [image checks and firmware emulation](docs/THE_MOD.md#offline-test-results), including 196 simulated configurations per build. You can [run the emulation on your own dump](docs/THE_MOD.md#run-the-emulation).

With a passive ASUS Hyper M.2 x16 card in PCIE4, I confirmed in TrueNAS that all four NVMe drives negotiated PCIe 3.0 x4 links and that the GPU and SAS controller kept their x8 links.

| [Patcher option](docs/PATCHING.md) | Adapter slot | Leave empty | Hardware testing |
|---|---|---|---|
| `--slot PCIE4` (default) | PCIE4 | PCIE3 | Tested |
| `--slot PCIE6` | PCIE6 | PCIE5 | Not tested |
| `--slot BOTH` | PCIE4 and PCIE6 | PCIE3 and PCIE5 | Not tested |

With `BOTH`, build one image and configure the two slots separately in the UEFI Shell. The patch itself leaves the saved settings unchanged.

## Check compatibility first

- **ASUS Z10PA-U8, BIOS 3801, build S20051301.** The tools check the actual firmware modules. A matching version number alone is insufficient.
- **A passive four-drive PCIe x16 adapter per slot.** Check [ASUS's lane-sharing table on page 2-17](https://dlcdnet.asus.com/pub/ASUS/mb/Socket2011-R3/Z10PA-U8/Manual/E13693_Z10PA-U8_Series_UM_V3_WEB.pdf#page=37) and plan where to connect any displaced GPU or storage controller.
- **Your own full 16 MiB chip dump.** The ASUS download contains different modules. No BIOS image is included.

> [!WARNING]
> A failed flash can prevent booting. Program a compatible spare with an external programmer. Keep the original chip intact and label it. A USB stick alone cannot install this patch.

## Start where you are

For the full procedure, prepare the [Raspberry Pi and breadboard](docs/HARDWARE.md), a compatible spare chip, a FAT32 USB stick and local console access. To build the image only, use Python 3.8+ with LZMA support.

| What you have | Next step |
|---|---|
| Original board and a spare chip | [Prepare the programmer and wiring](docs/HARDWARE.md), then [read the chip](docs/INSTALL_RASPBI.md#1-read-the-original) |
| A verified original dump | [Emulate the original and all three patches in memory](docs/THE_MOD.md#run-the-emulation) (optional) |
| Three matching reads from your board | [Build and verify the image offline](docs/PATCHING.md) |
| A verified patched image | [Program and check the spare](docs/INSTALL_RASPBI.md#2-program-the-spare) |
| A board booting the verified spare | [Set the split and verify four drives per card](docs/SHELL_SETUP.md) |

## Using an AI assistant

Give an assistant with local terminal access this repository and the following request.

> Check the hardware and available files, then identify the starting step. Confirm the slot layout. Use PCIE6 or BOTH only if I explicitly request that experimental target. Run the checks and prepare the files locally. Keep all dumps private. Give brief instructions for physical work and UEFI console input. Before writing to a chip or NVRAM, show the target and proposed change and wait for confirmation. Stop on any mismatch. Leave disks and storage pools untouched. Report the patch target, image hash, read-back result, warm and cold boot values and link widths per card. Flag any checks you could not perform.

[How the patch works and how I tested it](docs/THE_MOD.md) · [Patch specification](patch/projectdxe-patch.json) · [MIT license for project code and documentation](LICENSE)
