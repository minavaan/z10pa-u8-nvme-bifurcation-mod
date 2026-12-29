#!/usr/bin/env python3
"""Replay Z10PA-U8 lane selection in Unicorn using a verified original SPI dump."""
import argparse
import itertools
import lzma
import sys
import uuid
from pathlib import Path

if __package__:
    from . import apply_patch as patch
    from .verify_image import compare
else:
    import apply_patch as patch
    from verify_image import compare

require = patch.require
MODES = (0, 1, 2, 3, 4, 5, 255)
WIDTHS = {0: bytes([4, 4, 4, 4]), 3: bytes([8, 0, 8, 0]), 4: bytes([16, 0, 0, 0])}
INTEL = uuid.UUID("ec87d643-eba4-4bb5-a1e5-3f3e36b20da9").bytes_le
SIO = uuid.UUID("6903637d-edb3-4b98-a0c3-d4ac7e878bc3").bytes_le
HOBS = {
    uuid.UUID("1e2acc41-e26a-483d-afc7-a056c34e087b").bytes_le: 0x240000,
    uuid.UUID("7ff396a1-ee7d-431e-ba53-8fca127c44c0").bytes_le: 0x250000,
}
# All addresses are inside a private two-MiB guest address space.
BASE, POLICY, SYSTEM, STACK = 0x100000, 0x200000, 0x220000, 0x2F0008
RUNTIME, BOOT, IO, END, STUBS = 0x221000, 0x222000, 0x223000, 0x224000, 0x225000


def iio_executable(image):
    """Use only the known IioInit FFS layout and executable from this build."""
    guid, digest = patch.BUILD_FILES["IioInit"]
    for file_id, start, size in patch.dxe_files(image):
        if file_id != guid:
            continue
        ffs = image[start:start + size]
        require(patch.sha256(ffs) == digest, "unexpected IioInit module")
        section = ffs[100:]  # 24-byte FFS header followed by 76-byte DEPEX
        require(patch.num(section, 0, 3) == len(section) and section[3] == 2
                and section[4:20] == patch.LZMA_GUID.bytes_le and patch.num(section, 20) == 24,
                "unexpected IioInit section")
        dec = lzma.LZMADecompressor(format=lzma.FORMAT_ALONE, memlimit=32 << 20)
        raw = dec.decompress(section[24:], max_length=175527)
        require(dec.eof and not dec.unused_data and len(raw) == 175526
                and raw[:4] == bytes.fromhex("84ad0210"), "invalid IioInit payload")
        pe = raw[4:0x2AD84]
        require(patch.sha256(pe) == "81aff03ea5148d6e37f332ff62cd88f957b2fc53d1e9e9d8aa85b8ddf75be230",
                "unexpected IioInit executable")
        return pe
    raise ValueError("missing IioInit")


def le(value, size=8):
    return value.to_bytes(size, "little")


class Guest:
    """Run only the selected driver functions. All service calls are simulated."""

    def __init__(self, pe):
        from unicorn import Uc, UC_ARCH_X86, UC_MODE_64, UC_HOOK_CODE
        from unicorn import x86_const as x86

        self.reg = x86
        self.cpu = cpu = Uc(UC_ARCH_X86, UC_MODE_64)
        cpu.mem_map(BASE, 0x200000)
        cpu.mem_write(BASE, pe)
        self.calls = {}
        self.write = cpu.mem_write
        self.write(SYSTEM + 0x58, le(RUNTIME) + le(BOOT))
        services = {
            RUNTIME: {0x48: "get", 0x58: "set", 0x68: "reset"},
            BOOT: {0x140: "locate", 0x160: "copy", 0x50: "event", 0xA8: "notify"},
            IO: {0: "io_read", 8: "io_write"},
        }
        for table, offsets in services.items():
            for offset, name in offsets.items():
                target = STUBS + 16 * len(self.calls)
                self.calls[target] = name
                self.write(table + offset, le(target))
                self.write(target, b"\xc3")
        cpu.hook_add(UC_HOOK_CODE, self.service, begin=STUBS, end=STUBS + 0xFFF)

    def read(self, address, length):
        return bytes(self.cpu.mem_read(address, length))

    def pointer(self, address):
        return int.from_bytes(self.read(address, 8), "little")

    def variable(self, call, name, guid, attr, size, data):
        if self.read(name, 34) == "MonotonicCounter\0".encode("utf-16le"):
            require(call == "get" and self.pointer(size) == 4, "unexpected counter request")
            self.write(data, le(2, 4))  # Normal startup path
            return
        require(self.read(name, 22) == "IntelSetup\0".encode("utf-16le")
                and self.read(guid, 16) == INTEL, "unexpected UEFI variable")
        if call == "get":
            require(self.pointer(size) == len(self.nv), "wrong IntelSetup buffer size")
            self.write(data, self.nv)
            self.write(attr, le(7, 4))
            self.gets += 1
        else:
            require(attr == 7 and size == len(self.nv), "unexpected IntelSetup write")
            self.nv = self.read(data, size)
            self.puts += 1

    def service(self, cpu, address, length, user_data):
        # Microsoft x64 ABI. Argument 5 follows the return address and shadow space.
        r = self.reg
        a, b, c, d, sp = map(cpu.reg_read, (r.UC_X86_REG_RCX, r.UC_X86_REG_RDX,
                                           r.UC_X86_REG_R8, r.UC_X86_REG_R9, r.UC_X86_REG_RSP))
        call = self.calls[address]
        result = 0
        if call in ("get", "set"):
            self.variable(call, a, b, c, d, self.pointer(sp + 0x28))
        elif call == "locate":
            require(self.read(a, 16) == SIO, "unexpected protocol")
            self.write(c, le(IO))
        elif call == "copy":
            require(c == 0x1025, "unexpected settings copy length")
            self.write(a, self.read(b, c))
        elif call == "io_read":
            require(a & 255 == 8 and b & 255 in (0x30, 0xE1), "unexpected Super I/O read")
            self.write(c, le(self.routing if b & 255 == 0xE1 else 2, 1))
        elif call == "reset":
            require(a == b == c == d == 0, "unexpected reset type")
            self.reset = True
            cpu.emu_stop()
            return
        elif call == "hob":
            result = HOBS.get(self.read(a, 16))
            require(result is not None, "unexpected hand-off block")
        elif call == "pci_read":
            result = {0x10190: 3, 0x18190: 4, 0x8190: 1, 0x8000: 0x8086,
                      0x10000: 0x8086, 0x12000: 0x8086, 0x18000: 0x8086}.get(b, 0xFFFF)
        elif call == "pci_write":
            self.registers[b] = c & 0xFFFF
        elif call not in ("skip", "event", "notify"):
            raise ValueError(f"unexpected firmware call: {call}")
        cpu.reg_write(r.UC_X86_REG_RAX, result)
        cpu.reg_write(r.UC_X86_REG_RIP, self.pointer(sp))
        cpu.reg_write(r.UC_X86_REG_RSP, sp + 8)

    def run(self, entry, arg1, arg2):
        r = self.reg
        self.cpu.reg_write(r.UC_X86_REG_RCX, arg1)
        self.cpu.reg_write(r.UC_X86_REG_RDX, arg2)
        self.cpu.reg_write(r.UC_X86_REG_RSP, STACK)
        self.write(STACK, le(END))
        self.cpu.emu_start(BASE + entry, END, count=150000)
        require(self.reset or self.cpu.reg_read(r.UC_X86_REG_RIP) == END,
                f"instruction limit at entry 0x{entry:X}")

    def project(self, settings, routing):
        self.nv, self.routing = settings, routing
        self.gets = self.puts = 0
        self.reset = False
        self.run(0x33D0, 0, SYSTEM)
        require(self.gets == 2 and self.puts == int(self.reset), "unexpected settings I/O")
        return self.nv, self.reset

    def iio(self, settings):
        from unicorn import UC_HOOK_CODE

        self.nv, self.registers = settings, {}
        self.gets = self.puts = 0
        self.reset = False
        self.write(BASE + 0x28C40, le(RUNTIME))
        # Zero-filled hand-off blocks select board ID 0 and DXE lane setup.
        self.write(0x250018 + 0x1119, b"\x01")
        hooks = {0x6680: "hob", 0xDBB0: "pci_read", 0xDAE0: "pci_write"}
        # Bypass unrelated device initialization, logging and delays.
        for offset in (0x27BE0, 0x8210, 0x114C0, 0x125D0, 0x82E0, 0x8A10, 0xD570,
                       0xDA90, 0xDB80, 0x24190, 0x70F0, 0xC7E0, 0x24170, 0x63B0, 0x6360):
            hooks[offset] = "skip"
        for offset, name in hooks.items():
            address = BASE + offset
            self.calls[address] = name
            self.cpu.hook_add(UC_HOOK_CODE, self.service, begin=address, end=address)
        self.run(0x69E0, POLICY, 0)
        self.run(0x6A70, POLICY, 0)
        require(not self.reset and self.nv[0x549:0x553] == settings[0x549:0x553],
                "IioInit changed the lane settings")
        return self.read(POLICY + 0x102A, 8), self.registers


def settings(iou0, iou1):
    # Fixed inputs make results comparable across dumps with different NVRAM.
    nv = bytearray(0x1844)
    nv[0x549], nv[0x54D] = iou0, iou1
    return bytes(nv)


def expected_mode(value, full_width, selected):
    if not full_width:
        return 3
    return 0 if selected and value == 0 else 4


def replay(info, iio):
    target = info.slot or "ORIGINAL"
    pcie4 = target in ("PCIE4", "BOTH")
    pcie6 = target in ("PCIE6", "BOTH")
    machine = Guest(info.raw[4:0x3944])
    checked = set()
    count = 0
    for routing, a, b in itertools.product((0, 2, 16, 18), MODES, MODES):
        # E1 bits 4 and 1 choose the full-width routes for IOU0 and IOU1.
        first = expected_mode(a, routing & 16, pcie6)
        second = expected_mode(b, routing & 2, pcie4)
        before, expected = settings(a, b), settings(first, second)
        case = f"{target} E1=0x{routing:02X} IOU0={a} IOU1={b}"
        actual, reset = machine.project(before, routing)
        require(actual == expected, f"{case}: incorrect saved settings")
        require(reset == (before != expected), f"{case}: incorrect reset request")
        require(machine.project(actual, routing) == (expected, False),
                f"{case}: unstable second pass")
        count += 1
        if (first, second) not in checked:
            widths, writes = Guest(iio).iio(actual)
            require(widths == WIDTHS[first] + WIDTHS[second], f"{case}: incorrect lane widths")
            require(writes.get(0x10190) == (8 | first) and writes.get(0x18190) == (8 | second),
                    f"{case}: incorrect PCI register writes")
            checked.add((first, second))
    wanted = {"ORIGINAL": 4, "PCIE4": 6, "PCIE6": 6, "BOTH": 9}[target]
    require(count == 196 and len(checked) == wanted, f"{target}: incomplete coverage")
    print(f"PASS {target}: {count}/196 settings and reset cases, {wanted}/{wanted} IioInit layouts")


def main():
    parser = argparse.ArgumentParser(description=__doc__, epilog=patch.SLOT_HELP)
    parser.add_argument("input", type=Path, help="your verified, unmodified 16 MiB chip dump")
    parser.add_argument("--slot", choices=patch.VARIANTS, type=str.upper,
                        help="test only this variant after the original (default: all three)")
    args = parser.parse_args()
    original = patch.read_image(args.input)
    info = patch.inspect_image(original)
    require(info.state == "original", "use your unmodified dump, not a patched image")
    iio = iio_executable(original)
    try:
        import unicorn
    except ImportError as exc:
        raise ValueError("Unicorn is required. See docs/THE_MOD.md for installation.") from exc

    print(f"Unicorn {unicorn.__version__}, input SHA-256: {patch.sha256(original)}")
    print("Offline emulation with synthetic settings and devices. Only PCIE4 was hardware-tested.")
    try:
        replay(info, iio)
        for name in ([args.slot] if args.slot else patch.VARIANTS):
            image = patch.patch_image(original, name)
            candidate = patch.inspect_image(image)
            require(candidate.slot == name, "wrong patch target")
            compare(image, candidate, original)
            print(f"{name} image SHA-256: {patch.sha256(image)}")
            replay(candidate, iio)
    except unicorn.UcError as exc:
        raise ValueError(f"Unicorn emulation error: {exc}") from exc
    print("OK: offline checks passed. No image written. Physical links require hardware tests.")


if __name__ == "__main__":
    try:
        main()
    except (OSError, ValueError, lzma.LZMAError) as exc:
        sys.exit(f"FAIL: {exc}")
