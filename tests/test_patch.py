"""Offline tests. Set Z10PA_DUMP to a verified original for the integration tests."""
import json
import os
import re
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))
import apply_patch as tool
import emulate
import verify_image

SPEC = json.loads((ROOT / "patch" / "projectdxe-patch.json").read_text())


def flip(data, offset):
    return data[:offset] + bytes([data[offset] ^ 1]) + data[offset + 1:]


class BasicTests(unittest.TestCase):
    def test_emulation_policy(self):
        for value in range(256):
            self.assertEqual(emulate.expected_mode(value, True, True), 0 if value == 0 else 4)
            self.assertEqual(emulate.expected_mode(value, True, False), 4)
            for selected in (False, True):
                self.assertEqual(emulate.expected_mode(value, False, selected), 3)

    def test_shell_guide_matches_slots(self):
        guide = (ROOT / "docs/SHELL_SETUP.md").read_text()
        pattern = r"`setup_var\.efi (IntelSetup:[^`]+)`"
        commands = re.findall(pattern, guide)
        expected = []
        for name, offset, paired in (("PCIE4", "0x54D", "PCIE3"), ("PCIE6", "0x549", "PCIE5")):
            slot = SPEC["patch"]["slots"][name]
            self.assertEqual((slot["intel_setup"], slot["empty_slot"]), (offset, paired))
            read = "IntelSetup:" + offset
            rows = [line for line in guide.splitlines()
                    if line.startswith("| " + name) and "setup_var.efi " in line]
            values = [read, read + "=0x00", read, read + "=0x04"]
            self.assertEqual(re.findall(pattern, "\n".join(rows)), values)
            expected.extend(values)
        self.assertCountEqual(commands, expected)

    def test_patch_spec(self):
        self.assertEqual(str(tool.PROJECT_GUID), SPEC["module"]["ffs_guid"])
        self.assertEqual(tool.ORIGINAL_HASH, SPEC["module"]["original_ffs_sha256"])
        spec = SPEC["patch"]
        self.assertEqual(spec["default"], "PCIE4")
        self.assertEqual(set(tool.VARIANTS), {"PCIE4", "PCIE6", "BOTH"})
        for name, variant in tool.VARIANTS.items():
            ref = spec["variants"][name]
            self.assertEqual(variant.ffs_sha256, ref["patched_ffs_sha256"])
            self.assertEqual(variant.nice_len, ref["nice_len"])
            self.assertEqual(list(variant.slots), ref["slots"])
            self.assertEqual(ref["hardware_tested"], name == "PCIE4")
        for name, (offset, guard) in tool.GUARDS.items():
            ref = spec["slots"][name]
            self.assertEqual(offset, int(ref["pe_offset"], 16) + 1)
            self.assertEqual([offset, offset + 1], [int(i, 16) for i in ref["changed_pe_offsets"]])
            self.assertEqual(guard, bytes.fromhex(ref["guard_pattern_hex"]))
            self.assertEqual(guard[8:13], bytes.fromhex(spec["original_bytes"]))
            self.assertEqual(guard[8:9] + tool.PATCH_NEW_BYTES + guard[11:13],
                             bytes.fromhex(spec["patched_bytes"]))

    def test_reject_truncated_or_blank(self):
        for data in (b"", bytes(tool.EXPECTED_SIZE), b"\xff" * tool.EXPECTED_SIZE):
            with self.assertRaises(ValueError):
                tool.patch_image(data)

    def test_refuse_non_image_without_creating_output(self):
        with tempfile.TemporaryDirectory() as tmp:
            src, dst = Path(tmp) / "bad.bin", Path(tmp) / "out.bin"
            src.write_bytes(b"bad")
            run = subprocess.run([sys.executable, "-B", str(ROOT / "tools/apply_patch.py"),
                                  str(src), str(dst)], capture_output=True)
            self.assertNotEqual(run.returncode, 0)
            self.assertIn(b"ABORT", run.stderr)
            self.assertFalse(dst.exists())


@unittest.skipUnless(os.environ.get("Z10PA_DUMP"), "set Z10PA_DUMP to your original dump")
class DumpTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.original = tool.read_image(Path(os.environ["Z10PA_DUMP"]))
        cls.info = tool.inspect_image(cls.original)
        cls.result = tool.patch_image(cls.original)

    def test_verified_changes(self):
        after = tool.inspect_image(self.result)
        self.assertEqual(after.state, "patched")
        verify_image.compare(self.result, after, self.original)
        ref = SPEC["verified_reference"]
        if tool.sha256(self.original) == ref["input_sha256"]:
            self.assertEqual(tool.sha256(self.result), ref["output_sha256"])

    def test_emulation_input(self):
        self.assertEqual(emulate.iio_executable(self.original), emulate.iio_executable(self.result))
        guid = tool.BUILD_FILES["IioInit"][0]
        start = next(pos for g, pos, size in tool.dxe_files(self.original) if g == guid)
        with self.assertRaises(ValueError):
            emulate.iio_executable(flip(self.original, start + 140))

    def test_exact_slot_changes(self):
        edits = {"PCIE4": (0x3248,), "PCIE6": (0x328D,), "BOTH": (0x3248, 0x328D)}
        for name, offsets in edits.items():
            with self.subTest(slot=name):
                result = tool.patch_image(self.original, name)
                after = tool.inspect_image(result)
                self.assertEqual(after.slot, name)
                if name == "PCIE4":
                    self.assertEqual(result, self.result)
                expected = bytearray(self.info.raw)
                for off in offsets:
                    self.assertEqual(expected[off+3:off+8], bytes.fromhex("83 f8 04 74 0d"))
                    expected[off+4:off+6] = bytes.fromhex("e0 fb")
                self.assertEqual(after.raw, expected)
                self.assertEqual(result[after.lo:after.lo+13], self.original[after.lo:after.lo+13])
                verify_image.compare(result, after, self.original)
                with self.assertRaisesRegex(ValueError, "already patched"):
                    tool.patch_image(result, "BOTH")
                with self.assertRaises(ValueError):
                    tool.inspect_image(flip(result, after.hi - 1))

    def test_personal_data_preserved(self):
        # In-memory fixture only. Never write a synthetic image to a chip.
        changed = flip(self.original, 0x810000)
        self.assertEqual(tool.patch_image(changed), flip(self.result, 0x810000))
        with self.assertRaises(ValueError):
            verify_image.compare(self.result, tool.inspect_image(self.result), changed)

    def test_bad_images(self):
        x = self.original
        for offset in (16, x[22] * 16 + 4, tool.DXE_START + 50, self.info.ffs + 16,
                       self.info.lo - 4, self.info.lo + 20):
            with self.subTest(offset=offset), self.assertRaises(ValueError):
                tool.patch_image(flip(x, offset))
        with self.assertRaises(ValueError):
            tool.patch_image(tool.PROJECT_GUID.bytes_le + x[16:])
        with self.assertRaises(ValueError):
            tool.patch_image(self.result)
        with self.assertRaises(ValueError):
            tool.inspect_image(flip(self.result, self.info.hi - 1))

    def test_reject_encoder_mismatch(self):
        with patch.object(tool, "compress_alone", return_value=b"short"):
            with self.assertRaisesRegex(ValueError, "recompressed size"):
                tool.patch_image(self.original)
        with patch.object(tool, "compress_alone", return_value=self.result[self.info.lo:self.info.hi]):
            with self.assertRaisesRegex(ValueError, "payload failed"):
                tool.patch_image(self.original, "PCIE6")

    def test_cli(self):
        def run(script, *args, ok=True):
            result = subprocess.run([sys.executable, "-B", str(ROOT / "tools" / script),
                                     *map(str, args)], capture_output=True, text=True)
            self.assertEqual(result.returncode == 0, ok, result.stderr + result.stdout)
            return result

        with tempfile.TemporaryDirectory() as tmp:
            src, dst = Path(tmp) / "in.bin", Path(tmp) / "out.bin"
            src.write_bytes(self.original)
            run("apply_patch.py", src, "--dry-run")
            run("apply_patch.py", src, dst, "--slot", "PCIE5", ok=False)
            run("verify_image.py", src, "--slot", "PCIE4", ok=False)
            self.assertEqual(list(Path(tmp).iterdir()), [src])
            run("apply_patch.py", src, src, ok=False)
            run("apply_patch.py", src, dst)
            run("emulate.py", src, "--slot", "PCIE5", ok=False)
            self.assertIn("unmodified dump", run("emulate.py", dst, ok=False).stderr)
            run("apply_patch.py", src, dst, ok=False)
            run("verify_image.py", dst, "--expect", "patched", "--compare", src)
            run("verify_image.py", dst, "--identical", src, ok=False)
            run("verify_image.py", dst, "--expect", "original", ok=False)
            self.assertEqual(src.read_bytes(), self.original)
            self.assertEqual(dst.read_bytes(), self.result)
            for name in ("PCIE4", "PCIE6", "BOTH"):
                out = Path(tmp) / (name + ".bin")
                dry = run("apply_patch.py", src, "--slot", name, "--dry-run")
                self.assertFalse(out.exists())
                built = run("apply_patch.py", src, out, "--slot", name.lower())
                checked = run("verify_image.py", out, "--slot", name, "--compare", src)
                for invocation in (dry, built, checked):
                    self.assertIn("Patch target: " + name, invocation.stdout)
                    self.assertEqual("WARNING" in invocation.stderr, name != "PCIE4")
                self.assertIn(tool.sha256(out.read_bytes()), dry.stdout)
                for other in set(tool.VARIANTS) - {name}:
                    run("verify_image.py", out, "--slot", other, ok=False)


if __name__ == "__main__":
    unittest.main()
