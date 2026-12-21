"""Check the Core AST reader directly against independent wire unpacking."""

import os
from pathlib import Path
import platform
import re
import struct
import subprocess
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[2]
CORE = ROOT / "bootstrap/compiler/c0"
STAGE = CORE / "x86_64-linux"
RUN = [] if platform.machine() == "x86_64" else ["qemu-x86_64"]
# Public labels indexed by the frontend's wire kind, independently of the
# formatter. A label swap must fail even if the numeric fields still match.
LABELS = {
    4: "Identifier", 5: "Decimal", 15: "Add", 16: "Multiply", 17: "Subtract",
    18: "Divide", 20: "Less", 21: "LessEqual", 22: "Greater", 23: "GreaterEqual",
    24: "Equal", 25: "NotEqual", 30: "Let", 31: "Assign", 32: "Return",
    33: "Unit", 34: "While", 35: "EndWhile", 36: "If", 37: "Else", 38: "EndIf",
    39: "Function", 40: "Parameter", 41: "EndFunction", 42: "Call", 43: "Argument",
    44: "CallStatement", 45: "Unsafe", 46: "EndUnsafe", 47: "Negate",
    48: "BitAnd", 49: "BitXor", 50: "BitOr", 51: "BitNot", 52: "And",
    53: "Or", 54: "Not", 55: "ShiftLeft", 56: "ShiftRight", 57: "Remainder",
    58: "Bytes",
}
ROW = re.compile(
    rb"(\d+) [A-Za-z]+ kind=(\d+) flags=(\d+) span=(\d+)\+(\d+) "
    rb"left=(\d+) right=(\d+) next=(\d+) result=(\d+)\+(\d+)")


class CanonicalAstTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        tmp = tempfile.TemporaryDirectory(prefix="ast-reader-")
        cls.addClassCleanup(tmp.cleanup)
        cls.reader = Path(tmp.name) / "inspect"
        subprocess.run([STAGE / "compile-source.sh", CORE / "inspect_ast.nql", cls.reader],
                       cwd=tmp.name, env=dict(os.environ, TMPDIR=tmp.name),
                       check=True, timeout=60)

    def frontend(self, source):
        return subprocess.run([*RUN, STAGE / "c0-frontend.seed"], input=source,
                              capture_output=True, check=True, timeout=60).stdout

    def inspect(self, wire):
        return subprocess.run([*RUN, self.reader], input=wire,
                              capture_output=True, timeout=60)

    def compare(self, wire, version):
        result = self.inspect(wire)
        self.assertEqual((result.returncode, result.stderr), (0, b""))
        self.assertEqual(wire[:5], b"NQAF" + bytes([version]))
        width = wire[5]
        if version < 5:
            length, count, root, tokens = struct.unpack_from("<4H", wire, 8)
            dialect, profile = version, 0
        else:
            length, count, root, tokens, dialect, profile = struct.unpack_from("<4IBB", wire, 8)
        lines = result.stdout.splitlines()
        self.assertEqual(len(lines), count + 1)
        self.assertEqual(lines[0], (
            f"NQAF/{version} dialect={dialect} profile={profile} source={length} "
            f"tokens={tokens} nodes={count} root={root}").encode())
        observed = set()
        for i, line in enumerate(lines[1:]):
            offset = width + length + i * width
            node = (struct.unpack_from("<BB5H", wire, offset) + (0, 0) if width == 16
                    else struct.unpack_from("<BB2x7I", wire, offset))
            parsed = ROW.fullmatch(line)
            self.assertIsNotNone(parsed, line)
            self.assertEqual(tuple(map(int, parsed.groups())), (i + 1, *node))
            self.assertEqual(line.split()[1], LABELS[node[0]].encode())
            observed.add(node[0])
        return observed

    def test_all_wire_versions_and_source_limit(self):
        samples = (
            b"fn main(){return 7}",
            b"fn main(){if 1 < 2 {return 8} return 2}",
            b"fn a(){return 0}fn main(){return a()}",
            b"fn main(){output_write(0,0) return 7}",
            b"fn main(){return 7}".ljust(262144, b" "),
            (ROOT / "examples/canonical/native_cat.nql").read_bytes(),
            b"fn main(){return -1}",
            b"fn main(){return ~1&3^4|5}",
            b"fn main(){return not 0 and 1 or 2}",
            b"fn main(){return 3<<2>>1}",
            b"fn main(){return 8%3}",
            b'fn main(){return write("A")}',
            b"fn main(){return !!0!=1}",
            b"fn main()->i64{return 7}",
            (ROOT / "examples/canonical/ready.nql").read_bytes(),
            (ROOT / "examples/canonical/hex_byte.nql").read_bytes(),
        )
        seen = set()
        for version, source in enumerate(samples, 1):
            with self.subTest(version=version):
                seen.update(self.compare(self.frontend(source), version))
        seen.update(self.compare(self.frontend(b"fn main()->!{while 1{}}"), 13))
        comparisons = (b"fn main(){let n=1 if n==2{n=3}else{n=4}"
                       b"return (n<=7)+(n>=2)+(n>3)}")
        seen.update(self.compare(self.frontend(comparisons), 2))
        self.assertEqual(seen, set(LABELS))

    def test_record_batches_annotation_flags_and_explicit_profile(self):
        source = (b"fn main()->i64{return !bytes_at(label(\"a\"),0)}"
                  b"fn label(s: bytes)->bytes{return s}")
        self.compare(self.frontend(b"NQSC\x01\x01" + bytes(10) + source), 15)
        # Over 1024 wide records. At least one ID crosses the 32 KiB batch.
        wire = self.frontend((CORE / "inspect_ast.nql").read_bytes())
        self.assertGreater(struct.unpack_from("<I", wire, 12)[0], 1024)
        self.compare(wire, 15)

    def test_incomplete_invalid_and_trailing_wire(self):
        wire = self.frontend(b"fn main()->i64{return !0}")
        length = struct.unpack_from("<I", wire, 8)[0]
        node = 32 + length
        cases = [wire[:n] for n in (0, 15, 16, 31, node - 1, len(wire) - 1)]
        cases.append(wire + b"\x00")
        for offset, replacement in ((0, b"X"), (4, b"\xff"), (5, b"\x10"),
                                    (6, b"\x01"), (8, b"\xff" * 4), (12, b"\xff" * 4),
                                    (16, bytes(4)), (20, bytes(4)), (24, b"\x01"),
                                    (25, b"\x02"), (31, b"\x01"), (node, b"\xff"),
                                    (node + 1, b"\x04"), (node + 2, b"\x01"),
                                    (node + 4, b"\xff" * 4), (node + 8, bytes(4)),
                                    (node + 20, b"\xff" * 4), (node + 28, b"\xff" * 4)):
            cases.append(wire[:offset] + replacement + wire[offset + len(replacement):])
        for index, data in enumerate(cases):
            with self.subTest(index=index):
                result = self.inspect(data)
                self.assertEqual((result.returncode, result.stderr),
                                 (1, b"c0-ast: invalid or incomplete NQAF stream\n"))


if __name__ == "__main__":
    unittest.main()
