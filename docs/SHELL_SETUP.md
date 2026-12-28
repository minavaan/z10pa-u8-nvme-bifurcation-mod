[← Repository README](../README.md) · Stage 2 of the install: configuring a board that **already runs the patched BIOS**. For Stage 1 (dump → patch → flash with a Raspberry Pi) see [`INSTALL_RASPBI.md`](INSTALL_RASPBI.md).

# ASUS Z10PA-U8 — enabling PCIe x4/x4/x4/x4 from a USB UEFI Shell

On an ASUS Z10PA-U8 running **modified BIOS 3801 x64, build S20051301**, we used a USB UEFI Shell to split the 16 CPU lanes feeding **PCIE4** into four independent x4 links. TrueNAS detected all four NVMe drives on a passive ASUS Hyper M.2 x16 card. Each link negotiated PCIe 3.0 x4 at 8.0 GT/s per lane.

> [!IMPORTANT]
> This procedure assumes the board already runs the **ProjectDXE modification** that allows the four-way setting to persist. On stock 3801, the write succeeded and read back correctly, but the firmware restored x16 on reset. The USB procedure changes a firmware setting. It does not install the BIOS patch.

## 1. Check the board and slot layout

- Confirm the exact board model and firmware build above. The displayed version **3801** alone cannot identify the patch. A wrong offset can prevent POST. Keep a verified recovery option available. We kept the original BIOS chip intact and tested on a spare.
- Use the **PCIE4** connector marked on the PCB. Leave **PCIE3 empty** so all 16 lanes can reach PCIE4. The [ASUS slot table, page 2-17](https://dlcdnet.asus.com/pub/ASUS/mb/Socket2011-R3/Z10PA-U8/Manual/E13693_Z10PA-U8_Series_UM_V3_WEB.pdf#page=37) explains the lane sharing.
- We left the Hyper card out until the warm and cold boot checks passed. The GPU and SAS HBA remained in the separate x8/x8 group. Leave CSM unchanged. Disabling it caused POST and display problems on our board.

## 2. Prepare the USB drive

Use a blank FAT32 USB drive. Formatting erases its contents. Download the two **x64** EFI applications below. The release files matched our archived copies byte for byte.

| Download | Purpose | Destination on USB |
|---|---|---|
| [shellx64.efi](https://github.com/pbatard/UEFI-Shell/releases/download/26H2/shellx64.efi) · [UEFI-Shell 26H2](https://github.com/pbatard/UEFI-Shell/releases/tag/26H2) | Starts the EDK II UEFI Shell | `\EFI\BOOT\BOOTX64.EFI` |
| [setup_var.efi](https://github.com/datasone/setup_var.efi/releases/download/0.3.1/setup_var.efi) · [datasone 0.3.1](https://github.com/datasone/setup_var.efi/releases/tag/0.3.1) | Reads and writes UEFI variables | `\setup_var.efi` |

Create the folders and rename **only the Shell** to `BOOTX64.EFI`. This is the [standard x64 removable-media boot path](https://uefi.org/sites/default/files/resources/UEFI%20Spec%202_6%20Errata%20A%20final.pdf#page=142). The USB drive needs only these two files.

```text
USB/
├── EFI/
│   └── BOOT/
│       └── BOOTX64.EFI
└── setup_var.efi
```

The original stick also contained diagnostic tools (`Inspect.efi`, `Inspect2.efi`, `Inspect3.efi`), a capture script and old logs. None are required here. Leave out BIOS images and automatic startup scripts.

<details>
<summary>Verify the downloaded files with SHA-256</summary>

On macOS, run this in the download directory before renaming the Shell.

```sh
shasum -a 256 shellx64.efi setup_var.efi
```

Expected hashes

```text
4922d9885ac92d8ab58e5da4eb8ad6cbfbe651ea9cdc03a1ba67355e5ede83b1  shellx64.efi
cbe5777b61276d3f3506a28b34845326e92f6c171bff59177e3912fe20f49840  setup_var.efi
```

(These hashes were independently re-verified against the live release downloads on 2026-12-29.)

</details>

## 3. Boot the Shell directly from USB

1. Shut down the operating system cleanly. Insert the USB drive and power on.
2. Press **Delete** during POST to enter ASUS Setup.
3. Open **Exit → Boot Override** and select the **UEFI** entry for the USB drive. This boots it once without changing the normal boot order.
4. If a startup countdown appears, press **Esc**. Wait for the `Shell>` prompt.

**If you see a Secure Boot warning**, check which entry you selected. On our board, **Launch EFI Shell from filesystem device** displayed a warning even though **Security → Secure Boot Menu** showed `Disabled` and `Not Active`. Booting the USB drive directly worked. We did not clear any keys. If your boot policy blocks either executable, stop.

At `Shell>`, enter these commands one line at a time.

```text
map -r
fs0:
ls
```

Our USB drive was `FS0:`. Look for `setup_var.efi` and the `EFI` directory. If they are missing, try `fs1:` followed by `ls`, then the other mapped filesystems. Use the USB drive you identified each time you boot.

## 4. Read the original settings

At the USB drive prompt, run these **read-only** commands.

```text
setup_var.efi IntelSetup:0x549
setup_var.efi IntelSetup:0x54D
setup_var.efi IntelSetup:0x551
```

Our baseline was

```text
IntelSetup:0x549=0x03
IntelSetup:0x54D=0x04
IntelSetup:0x551=0x01
```

Record your results. If the values differ, the tool reports an error, or it finds multiple variables with the same name, stop and investigate before writing. If the target already reads `0x00` and both other values match, skip the write and verify the current configuration.

## 5. Set four-way bifurcation

> [!WARNING]
> The next command writes one byte to NVRAM. Check the variable name and offset carefully. The target is **IntelSetup at 0x54D**. Leave `0x549` and `0x551` unchanged.

```text
setup_var.efi IntelSetup:0x54D=0x00
```

Read it back separately.

```text
setup_var.efi IntelSetup:0x54D
```

Expect `IntelSetup:0x54D=0x00`. Stop on any error or unexpected result. This first read confirms only the current session.

## 6. Verify warm and cold boots

**Warm reboot.** From the Shell, run

```text
reset -w
```

Boot the USB drive again. Select its filesystem and run the following checks **without writing the value again**.

```text
fs0:
setup_var.efi IntelSetup:0x54D
pci 00 03 00 -i -b
```

The `setup_var.efi` read should still return `0x00`. In the paged PCI output for `00:03.0`, locate row `00000190`. We observed the following change in its first four bytes.

| Mode | Bytes at offset 0x190 | Low three bits |
|---|---|---|
| Original x16 | `04 00 00 00` | `100` |
| Four x4 ports | `00 00 00 00` | `000` |

If `0x54D` returns to `0x04`, the setting did not persist. If it becomes `0x03`, check the shared-slot configuration. Stop before moving the card if the checks disagree.

**Cold boot.** Return to the Shell prompt and shut down.

```text
reset -s
```

Once the machine is off, disconnect AC power for 30 seconds. Reconnect power, boot the USB drive and repeat the read-only checks above. We confirmed the cold-boot variable in the Shell and the register in TrueNAS. Both were still zero.

## 7. Verify all four drives in TrueNAS SCALE

Shut down and disconnect AC power before installing the populated Hyper card in **PCIE4**. Leave **PCIE3 empty**. Check the boot target if any NVMe drive already contains an operating system.

Run the following in a **Linux shell** on TrueNAS SCALE. These checks do not require importing a pool.

```sh
lspci -t
lsblk -d -o NAME,MODEL,SIZE
for n in /sys/class/nvme/nvme*; do
    [ -r "$n/device/current_link_width" ] || continue
    printf '%s  %s  x%s  %s\n' "$(basename "$n")" "$(cat "$n/address")" \
        "$(cat "$n/device/current_link_width")" "$(cat "$n/device/current_link_speed")"
done
```

Our four controllers appeared under four separate CPU root ports.

| Root port | NVMe controller | Negotiated link |
|---|---|---|
| `00:03.0` | `04:00.0` | x4, 8.0 GT/s |
| `00:03.1` | `05:00.0` | x4, 8.0 GT/s |
| `00:03.2` | `06:00.0` | x4, 8.0 GT/s |
| `00:03.3` | `07:00.0` | x4, 8.0 GT/s |

Bus numbers can vary. The decisive result is four separate NVMe controllers, each with a negotiated x4 link. The GPU and HBA both retained x8 links.

## Restore the original x16 setting

> [!WARNING]
> Switching back to x16 can make drives on a passive adapter inaccessible. Check boot and storage dependencies before proceeding.

Use this only if the original value was `0x04`. Boot the USB Shell, select the correct filesystem and run

```text
setup_var.efi IntelSetup:0x54D=0x04
setup_var.efi IntelSetup:0x54D
```

If the readback is `0x04`, run `reset -w` and verify again. This restores the lane setting only. The modified firmware remains installed.

### References

- [ASUS Z10PA-U8 manual, Exit menu and Boot Override](https://dlcdnet.asus.com/pub/ASUS/mb/Socket2011-R3/Z10PA-U8/Manual/E13693_Z10PA-U8_Series_UM_V3_WEB.pdf#page=115)
- [UEFI Shell specification, reset command](https://uefi.org/sites/default/files/resources/UEFI_Shell_Spec_2_0.pdf#page=193)
- [setup_var.efi syntax and examples](https://github.com/datasone/setup_var.efi)