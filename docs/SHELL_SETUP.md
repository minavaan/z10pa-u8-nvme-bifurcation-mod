[Home](../README.md) / UEFI Shell

# Enable four x4 links per adapter

> [!WARNING]
> **I tested only PCIE4 on hardware.** PCIE6 and BOTH are experimental. Check the [slot mapping](THE_MOD.md#slot-mapping) and [offline test results](THE_MOD.md#offline-test-results) before writing.

Start with the [verified spare installed](INSTALL_RASPBI.md#3-read-back-before-first-boot). All builds show **3801** in the BIOS. Use the target recorded during read-back. Leave the target slots and their paired slots empty until both reboot checks pass.

| Patch target | Keep empty during setup | Keep empty after installing adapters |
|---|---|---|
| PCIE4 | PCIE3 and PCIE4 | PCIE3 |
| PCIE6 | PCIE5 and PCIE6 | PCIE5 |
| BOTH | PCIE3 through PCIE6 | PCIE3 and PCIE5 |

## 1. Prepare a USB stick

Use an empty FAT32 stick. Formatting erases its contents. Download the two x64 files and verify them before copying.

| Download | Destination on USB |
|---|---|
| [shellx64.efi](https://github.com/pbatard/UEFI-Shell/releases/download/26H2/shellx64.efi) · [UEFI Shell 26H2](https://github.com/pbatard/UEFI-Shell/releases/tag/26H2) | `\EFI\BOOT\BOOTX64.EFI` |
| [setup_var.efi](https://github.com/datasone/setup_var.efi/releases/download/0.3.1/setup_var.efi) · [datasone 0.3.1](https://github.com/datasone/setup_var.efi/releases/tag/0.3.1) | `\setup_var.efi` |

Run `sha256sum shellx64.efi setup_var.efi` on Linux or `shasum -a 256 shellx64.efi setup_var.efi` on macOS. Stop if either SHA-256 differs.

```text
4922d9885ac92d8ab58e5da4eb8ad6cbfbe651ea9cdc03a1ba67355e5ede83b1  shellx64.efi
cbe5777b61276d3f3506a28b34845326e92f6c171bff59177e3912fe20f49840  setup_var.efi
```

Create the folders and rename only the Shell to use the [standard x64 boot path](https://uefi.org/sites/default/files/resources/UEFI_Spec_2_10_A_July_16.pdf#page=169). Leave out BIOS images and startup scripts.

## 2. Boot the USB drive

Insert the stick before powering on. Press **Delete** during startup. Under [Exit → Boot Override](https://dlcdnet.asus.com/pub/ASUS/mb/Socket2011-R3/Z10PA-U8/Manual/E13693_Z10PA-U8_Series_UM_V3_WEB.pdf#page=115), select the USB drive's **UEFI** entry. If a startup countdown appears, press **Esc**. If boot policy blocks either executable, stop. Leave Secure Boot keys and CSM settings unchanged.

At `Shell>`, enter one line at a time.

```text
map -r
fs0:
ls
```

Identify the stick by its `EFI` directory and `setup_var.efi`. If needed, try `fs1:` and `ls`, then the other mapped filesystems. Check the mapping again after each reboot.

## 3. Read the current settings

Run the [read command](https://github.com/datasone/setup_var.efi/tree/0.3.1) for the slot you selected. For **BOTH**, run both commands and record both values **before making any changes**.

| Slot | Read current value |
|---|---|
| PCIE4 | `setup_var.efi IntelSetup:0x54D` |
| PCIE6 (experimental) | `setup_var.efi IntelSetup:0x549` |

Record each result by slot. If any selected slot returns an unexpected value, multiple matching variables or an error, stop before writing to either slot.

| Current value | Action |
|---|---|
| `0x04` (x16) | Change this slot in step 4. |
| `0x00` (four x4 links) | Skip the write for this slot. Include it in both reboot checks. |
| `0x03` (x8/x8) or anything else | Stop. Check the paired slot and confirm the firmware and routing before writing. |

## 4. Select four-way bifurcation

> [!WARNING]
> Each command containing `=` writes one byte to NVRAM. A wrong offset can prevent startup. Write only to a selected slot that read `0x04` in step 3.

For **BOTH**, work one row at a time. Read back each change immediately and stop unless it returns `0x00`. If all selected slots already read `0x00`, go straight to step 5.

| Slot | Write once if currently x16 | Read back |
|---|---|---|
| PCIE4 | `setup_var.efi IntelSetup:0x54D=0x00` | `setup_var.efi IntelSetup:0x54D` |
| PCIE6 (experimental) | `setup_var.efi IntelSetup:0x549=0x00` | `setup_var.efi IntelSetup:0x549` |

## 5. Check persistence without writing again

1. **Warm boot.** Run `reset -w`. Boot the USB stick again, identify its filesystem and repeat the **Read back** command for each selected slot. Expect `0x00` for each.
2. **Cold boot.** Run `reset -s`. After shutdown, disconnect AC power for 30 seconds. Reconnect, boot the stick and repeat the same reads. Expect `0x00` again.

If either check fails, stop. A return to `0x04` means the setting did not persist. If you see `0x03`, check the paired slot. See the [UEFI Shell reset commands](https://uefi.org/sites/default/files/resources/UEFI_Shell_2_2.pdf#page=209).

## 6. Install the adapters and verify the drives

Shut down, disconnect AC power and install each populated adapter in its selected slot. Keep the paired slots empty. Remove the USB stick and check the boot target.

On TrueNAS SCALE, run these read-only checks in Bash (`bash` from the Linux shell). No pool import or disk initialization is needed.

```sh
lspci -t
lsblk -d -o NAME,MODEL,SIZE
for n in /sys/class/nvme/nvme*; do
    [ -r "$n/device/current_link_width" ] || continue
    width=$(cat "$n/device/current_link_width")
    speed=$(cat "$n/device/current_link_speed")
    printf '%s  %s  x%s  %s\n' "${n##*/}" "$(cat "$n/address")" "$width" "$speed"
done
```

Check for **four controllers per fully populated card**, each with its own root port and negotiated **x4** link. For BOTH with two full cards, expect eight controllers across the two cards. Exclude unrelated NVMe devices. I measured 8.0 GT/s per lane on all four PCIE4 links. Bus numbers can vary. If drives are missing, check the slot, seating and saved setting before changing anything on disk.

## Return to x16

Check boot and storage dependencies first. Returning to x16 can make drives on that card inaccessible. Use the same USB Shell. Restore only a slot you changed from `0x04`. For BOTH, use the values recorded in step 3 to decide which rows apply.

| Slot | Restore x16 |
|---|---|
| PCIE4 | `setup_var.efi IntelSetup:0x54D=0x04` |
| PCIE6 (experimental) | `setup_var.efi IntelSetup:0x549=0x04` |

Use the read-back command from step 4 to confirm `0x04` for each restored slot, then run `reset -w` and check again. The patch remains installed. To return to stock firmware, [reinstall the original chip](INSTALL_RASPBI.md#recovery).
