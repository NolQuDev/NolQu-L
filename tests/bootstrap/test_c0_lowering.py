"""Inspect real Core lowering, independently of the textual formatter."""
from hashlib import sha256
from pathlib import Path
import socket
import struct
import tempfile
import unittest

from c031_support import candidate_binary, run_native

ROOT = Path(__file__).resolve().parents[2]
CORE = ROOT / "bootstrap/compiler/c0"
STAGE = CORE / "x86_64-linux"
HEADER = struct.Struct("<4s4BII")
ROW = struct.Struct("<4BH2B8I")
READER = "ad155848d3130fceed1e1f909479fa617456d04d53a130d945fb7427631c7e5b"
MIXED = (b'fn main()->i64{let s=choose("X",1) let x=0 x=bytes_at(s,0) '
         b'return !(x!=0) and x}fn choose(s:bytes,x:i64)->bytes{if x{return s}return "?"}')


def invoke(binary, data):
    return run_native(binary, data, timeout=120)


def checked(binary, data):
    result = invoke(binary, data)
    if result.returncode or result.stderr:
        raise AssertionError((binary, result.returncode, result.stderr[:512]))
    return result.stdout


def profile(source, selected):
    return (b"NQSC\x01\x01" + bytes(10) if selected else b"") + source


class CanonicalIrTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        # Generation regression also runs directly against each supplied pair.
        cls.front = candidate_binary("C0_FRONTEND", STAGE / "c0-frontend.seed")
        cls.back = candidate_binary("C0_BACKEND", STAGE / "c0-backend.seed")
        work = tempfile.TemporaryDirectory(prefix="canonical-ir-")
        cls.addClassCleanup(work.cleanup)
        cls.reader = Path(work.name) / "reader"
        wire = checked(cls.front, (CORE / "inspect_ir.nql").read_bytes())
        image = checked(cls.back, wire)
        if sha256(image).hexdigest() != READER:
            raise AssertionError("unexpected IR reader image")
        cls.reader.write_bytes(image)
        cls.reader.chmod(0o700)

    def inspect(self, source, selected=0, version=None):
        wire = checked(self.front, profile(source, selected))
        raw = checked(self.back, b"NQIV" + wire)
        magic, v, size, source_version, runtime, count, length = HEADER.unpack_from(raw)
        self.assertEqual((magic, v, size), (b"NQIL", 1, ROW.size))
        self.assertEqual(source_version, wire[4])
        if version is not None:
            self.assertEqual(source_version, version)
        self.assertEqual((runtime, length), (selected, len(source)))
        self.assertEqual(len(raw), HEADER.size + ROW.size * count)
        lines = checked(self.reader, raw).splitlines()
        self.assertEqual(lines[0], (
            f"NQIL/1 nqaf={source_version} profile={selected} source={length} ops={count}").encode())
        self.assertEqual(len(lines), count + 1)
        width = wire[5]
        self.assertEqual(len(wire), width * (count + 1) + length)
        rows = {}
        for i, row in enumerate(ROW.iter_unpack(raw[HEADER.size:]), 1):
            start = length + i * width
            op = row[0]
            kind = 4 if op in (6, 7) else 42 if op == 8 else op
            self.assertEqual(kind, wire[start])
            fields = struct.unpack_from("<5H" if width == 16 else "<5I", wire, start + width // 8)
            self.assertEqual(row[7:12], fields)
            self.assertTrue(lines[i].startswith(f"{i} ".encode()))
            self.assertTrue(lines[i].endswith(f" span={fields[0]}+{fields[1]}".encode()))
            self.assertLess(len(lines[i]), 256)
            rows[i] = row
        return wire, rows, lines

    def test_generation_lowering_contract(self):
        local, rows, lines = self.inspect(
            b"fn main(){let a=buffer(17) return buffer_get(a,0)}", version=16)
        self.assertEqual((rows[2][0], rows[2][1], rows[2][12]), (6, 4, 2))
        self.assertEqual((rows[5][0], rows[5][1], rows[5][12]), (8, 4, 525))
        self.assertIn(b"name=buffer argc=1", lines[5])
        self.assertEqual((rows[7][0], rows[7][1], rows[7][12]), (4, 4, 2))
        self.assertIn(b"load type=buffer ", lines[7])
        self.assertEqual((rows[11][0], rows[11][1], rows[11][12]), (8, 1, 527))
        self.assertIn(b"name=buffer_get argc=2", lines[11])
        # The first reservation starts exactly at the frame's low end.
        self.assertIn(bytes.fromhex("4c8d9500f0ffff"), checked(self.back, local))

        for selected in (0, 1):
            formatter = (ROOT / "examples/canonical/hex_byte.nql").read_bytes()
            _, ops, formatted = self.inspect(formatter, selected, 16)
            observed = []
            for op_id, row in ops.items():
                if row[0] == 8 and 525 <= row[12] <= 528:
                    number = row[12]
                    name, arity = (("buffer", 1), ("buffer_len", 1),
                                   ("buffer_get", 2), ("buffer_set", 3))[number - 525]
                    self.assertEqual(row[1], 4 if number == 525 else 1)
                    self.assertIn(f"name={name} argc={arity}".encode(), formatted[op_id])
                    observed.append(number)
            self.assertEqual(observed, [525, 528, 528, 528, 526, 527])

            wire, rows, lines = self.inspect(MIXED, selected, 15)
            # The destination of x = ... has a binding but no temporary.
            self.assertEqual(rows[12][:5], (7, 1, 0, 0, 0))
            self.assertEqual(rows[12][12], 9)
            self.assertEqual(rows[13][:5], (4, 2, 0, 0, 3))
            self.assertEqual(rows[13][12], 2)
            self.assertIn(b"load type=bytes slot=3 binding=2", lines[13])
            self.assertEqual(rows[7][12], 27)
            self.assertEqual(rows[7][1:4], (2, 0, 2))
            self.assertIn(b"function=27 argc=2", lines[7])
            self.assertEqual((rows[17][0], rows[17][12]), (8, 524))
            self.assertIn(b"name=bytes_at argc=2", lines[17])
            self.assertIn(b" inverted ", lines[21])
            self.assertIn(b" guard=24 folded ", lines[22])
            self.assertEqual((rows[21][6], rows[22][6], rows[22][13]), (1, 1, 24))
            self.assertEqual(rows[19][14], rows[22][14])
            image = checked(self.back, wire)
            self.assertEqual(image[:4], b"\x7fELF")
            # Check actual x86-64 load/store displacements at subtree entry.
            for i in (13, 19, 23, 30, 32):
                binding, _, entry = rows[i][12:]
                src, dst = rows[binding][4], rows[i][4]
                expected = (b"\x48\x8b\x85" + struct.pack("<i", -8 * src) +
                            b"\x48\x89\x85" + struct.pack("<i", -8 * dst))
                self.assertEqual(image[entry:entry+14], expected, (i, binding, src, dst))

        _, rows, lines = self.inspect(b'fn stop()->!{while 1{}}fn main(){return stop()}')
        self.assertIn(b"function type=never", lines[1])
        self.assertIn(b"call type=never", lines[7])
        self.assertIn(b" noreturn has-bottom ", lines[7])
        self.assertEqual((rows[7][2], rows[7][5]), (1, 1))

        # A load whose binding never finishes still has an emission cursor.
        wire, rows, lines = self.inspect(b"fn stop()->!{while 1{}}fn main(){let x=stop() return x}")
        self.assertEqual((rows[10][0], rows[10][1], rows[10][12]), (4, 3, 7))
        self.assertIn(b"load type=never ", lines[10])
        cursor = rows[10][14]
        self.assertEqual(cursor, rows[8][14] + 45)
        image = checked(self.back, wire)
        # Anchor the cursor in the ELF independently of both reported rows.
        self.assertEqual(image[cursor - 5], 0xE9)
        self.assertEqual(cursor + struct.unpack_from("<i", image, cursor - 4)[0], 0x600C00)
        self.assertEqual(image[cursor:cursor + 14], bytes(14))

        # A numeric user call must not be resolved by spelling.
        _, rows, lines = self.inspect(
            b'fn bytes_len(s:bytes)->i64{return 8} fn main(){return bytes_len("x")}')
        self.assertTrue(any(b" call type=i64 " in ln and b" function=1 " in ln for ln in lines))
        self.assertFalse(any(b" intrinsic " in ln for ln in lines))

        # The first 128 four-row definitions put byte_load at ID 513,
        # the numeric intrinsic code. The resolved tag must win.
        prefix = b"".join(f"fn a{i}(){{return 0}}".encode() for i in range(128))
        _, rows, lines = self.inspect(
            prefix + b"fn byte_load(x){return x}fn main(){return byte_load(7)}")
        self.assertEqual((rows[521][0], rows[521][12]), (42, 513))
        self.assertIn(b" function=513 ", lines[521])
        self.assertFalse(any(b" intrinsic " in line for line in lines))

        for mode, callee, extra in ((2, b"fn outer(a){return a}", b""),
                                    (3, b"fn outer(a)->!{while 1{}}", b" noreturn")):
            _, rows, lines = self.inspect(
                b"fn stop()->!{while 1{}}" + callee + b"fn main(){return outer(stop())}")
            call, = [i for i, row in rows.items() if row[0] == 42 and row[3]]
            self.assertEqual(rows[call][1:4], (3, mode, 1))
            self.assertIn(b" argc=1 ", lines[call])
            self.assertIn(extra + b" divergent-args has-bottom ", lines[call])
        _, rows, lines = self.inspect(b"fn stop()->!{while 1{}}fn main(){return stop() and 2}")
        self.assertEqual((rows[7][13], rows[9][0], rows[9][1]), (9, 52, 3))
        self.assertIn(b" guard=9 noreturn has-bottom ", lines[7])

    def test_versions_batches_and_unsafe_boundaries(self):
        # Wide transport preserves old dialects without function delimiters.
        self.inspect(b"fn main(){return 7}", 1, 5)
        self.inspect(b"fn main(){return 7}".ljust(9000, b" "), 0, 5)
        self.inspect(b"fn main(){let x=0 while x{x=1}return x}".ljust(8200, b" "), 0, 5)
        samples = (
            b"fn main(){return 7}",
            b"fn main(){let x=1 while x {x=x-1}return x}",
            b"fn a(){return 0}fn main(){return a()}",
            b"fn main(){output_write(0,0) return 7}",
            b"fn main(){return 7}".ljust(262144, b" "),
            (ROOT / "examples/canonical/native_cat.nql").read_bytes(),
            b"fn main(){return -7}",
            b"fn main(){return ~1&3^4|5}",
            b"fn main(){return not 0 and 1 or 2}",
            b"fn main(){return 3<<2>>1}",
            b"fn main(){return 8%3}",
            b'fn main(){return write("SECRET")}',
            b"fn main(){return !!(0!=1)}",
            b"fn main()->i64{return 7}",
            (ROOT / "examples/canonical/ready.nql").read_bytes(),
        )
        for version, source in enumerate(samples, 1):
            with self.subTest(version=version):
                _, rows, lines = self.inspect(source, version=version)
                self.assertNotIn(b"SECRET", b"".join(lines))
                if version == 13:
                    self.assertEqual(sum(b" folded " in line for line in lines), 2)
                    self.assertFalse(any(b" inverted " in line for line in lines))
        _, rows, lines = self.inspect((CORE / "inspect_ir.nql").read_bytes(), 1, 15)
        self.assertGreater(len(rows), 819)
        _, rows, lines = self.inspect(
            b"fn main(){byte_store(0,7)unsafe {# safety: current function owns byte zero\n"
            b"byte_address(0,1)}return !byte_load(0)}")
        self.assertEqual((rows[8][0], rows[15][0]), (45, 46))
        self.assertIn(b" name=byte_address ", lines[13])
        self.assertNotIn(b"current function", b"".join(lines))

    def test_failures_still_require_backend_validation(self):
        # One packet carrying the entire input must survive the mode probe.
        short = checked(self.front, b"fn main(){return 7}")
        for packets in ((short,), (b"NQIV" + short,), (b"NQ", b"IV" + short)):
            expected = checked(self.back, b"".join(packets))
            reader, writer = socket.socketpair(type=socket.SOCK_SEQPACKET)
            with self.subTest(sizes=tuple(map(len, packets))), reader, writer:
                for part in packets:
                    self.assertEqual(writer.send(part), len(part))
                writer.shutdown(socket.SHUT_WR)
                p = run_native(self.back, stdin=reader, timeout=120)
                self.assertEqual((p.returncode, p.stderr), (0, b""))
                self.assertEqual(p.stdout, expected)

        declarations = " ".join(f"let x{i}={i}" for i in range(512))
        large = checked(self.front, ("fn main(){" + declarations + " return x510}").encode())
        for prefix in (b"", b"NQIV"):
            p = invoke(self.back, prefix + large)
            self.assertEqual((p.returncode, p.stdout), (1, b""))
            self.assertIn(b"C0B-007", p.stderr)
        valid = checked(self.front, MIXED)
        for broken in (b"", valid[:-1], valid + b"\0", b"NQIV" + valid, valid[4:]):
            p = invoke(self.back, b"NQIV" + broken)
            self.assertEqual((p.returncode, p.stdout), (1, b""))
            self.assertIn(b"C0B-001", p.stderr)
        # The frontend owns the first rejection. To reach the independent
        # backend check, change a same-width unresolved name in an otherwise
        # complete /6 frame. Neither path should publish even a header.
        p = invoke(self.front, b"fn main(){return byte_address(0,1)}")
        self.assertEqual((p.returncode, p.stdout), (1, b""))
        self.assertIn(b"C0S-001", p.stderr)
        frame = checked(self.front, b"fn main(){arg_count() return rawframe(39,0)}")
        forged = frame.replace(b"rawframe", b"syscall6")
        self.assertNotEqual(frame, forged)
        for prefix in (b"", b"NQIV"):
            p = invoke(self.back, prefix + forged)
            self.assertEqual((p.returncode, p.stdout), (1, b""))
            self.assertIn(b"C0B-010", p.stderr)
        for src in (b"fn main(){return missing}",
                    b"fn main(){return bytes_at(1,0)}",
                    b"fn main()->!{return 1}"):
            wire = checked(self.front, src)
            a = invoke(self.back, wire)
            b = invoke(self.back, b"NQIV" + wire)
            self.assertEqual((a.returncode, a.stdout), (1, b""))
            self.assertIn(b"error[C0B-", a.stderr)
            self.assertEqual((b.returncode, b.stdout, b.stderr), (1, b"", a.stderr))

    def test_reader_rejects_malformed_views(self):
        valid = checked(self.back, b"NQIV" + checked(self.front, b"fn main(){return 7}"))
        cases = [b"", valid[:15], valid[:-1], valid + b"\0"]
        for pos in (0, 4, 5, 6, 7, 10, 15, 16, 17, 18, 19, 21, 22, 23, 24, 28, 32, 36, 40, 44, 48, 55):
            damaged = bytearray(valid)
            damaged[pos] = 255
            cases.append(damaged)
        # In-range numbers can still violate a row's own shape.
        for offset, value in ((16, 15), (16, 58), (132, 1)):
            damaged = bytearray(valid)
            damaged[offset] = value
            cases.append(damaged)
        # Preserve all the other fields of each otherwise valid row.
        def mutate(view, row, field, old, new):
            damaged = bytearray(view)
            pos = HEADER.size + (row - 1) * ROW.size
            data = list(ROW.unpack_from(damaged, pos))
            self.assertEqual(data[field], old)
            data[field] = new
            ROW.pack_into(damaged, pos, *data)
            cases.append(damaged)

        for entry in (1, 219, 24001):
            mutate(valid, 1, 14, 220, entry)
        addition = checked(self.back, b"NQIV" + checked(self.front, b"fn main(){return 1+2}"))
        self.assertEqual(addition[6], 1)
        mutate(addition, 3, 0, 15, 57)  # Same binary shape, unavailable in /1.
        mixed = checked(self.back, b"NQIV" + checked(self.front, MIXED))
        mutate(mixed, 17, 3, 2, 1)  # bytes_at takes two arguments.
        mutate(mixed, 7, 2, 0, 1)   # A bytes call must return.
        mutate(mixed, 13, 12, 2, 13)  # A load cannot name itself.
        mutate(mixed, 6, 10, 5, 4)  # Argument must follow its value.
        first = ROW.unpack_from(mixed, HEADER.size + 2 * ROW.size)
        self.assertEqual(first[0], 58)
        for entry in (237, 6291457):
            mutate(mixed, 3, 14, first[14], entry)

        # The row reader checks the layout envelope, not actual code
        # placement. A suppressed subtree may retain the final cursor.
        for view, row, limit in ((valid, 1, 24000), (mixed, 3, 6291456)):
            at_limit = bytearray(view)
            pos = HEADER.size + (row - 1) * ROW.size
            struct.pack_into("<I", at_limit, pos + 36, limit)
            self.assertIn(f" entry={limit} ".encode(), checked(self.reader, at_limit))

        packet = checked(self.front, b"fn main(){let a=buffer(17) return buffer_get(a,0)}")
        buffers = checked(self.back, b"NQIV" + packet)
        mutate(buffers, 5, 1, 4, 1)
        mutate(buffers, 5, 12, 525, 526)
        mutate(buffers, 11, 1, 1, 4)
        mutate(buffers, 11, 12, 527, 528)
        mutate(buffers, 3, 1, 1, 4)
        cases.append(buffers[:6] + bytes([15]) + buffers[7:])

        for i, raw in enumerate(cases):
            with self.subTest(case=i):
                p = invoke(self.reader, raw)
                self.assertEqual((p.returncode, p.stderr),
                                 (1, b"c0-ir: invalid or incomplete NQIL stream\n"))


if __name__ == "__main__":
    unittest.main()
