"""Lexical lifetime, frame accounting and byte operations in the Core pair."""
from pathlib import Path
import struct
import tempfile
import unittest

from c031_support import candidate_binary, decode_nqaf, encode_profile_source, run_native


ROOT = Path(__file__).resolve().parents[2]
STAGE = ROOT / "bootstrap/compiler/c0/x86_64-linux"
PROGRAM = (b'fn main(){let b=buffer(9) buffer_set(b,8,511) '
           b'if buffer_get(b,8)!=255{return 1}'
           b'return buffer_get(b,8)-buffer_len(b)}')
FAULT = b"error[C0R-013]: buffer index out of range, check buffer_len\n"


class LocalBufferTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.frontend = candidate_binary("C0_FRONTEND", STAGE / "c0-frontend.seed")
        cls.backend = candidate_binary("C0_BACKEND", STAGE / "c0-backend.seed")

    def wire(self, source, profile=0, version=16):
        data = encode_profile_source(source) if profile else source
        p = run_native(self.frontend, data)
        self.assertEqual((p.returncode, p.stderr), (0, b""), (source, p.stderr))
        self.assertEqual(p.stdout[:5], b"NQAF" + bytes([version]))
        return p.stdout

    def image(self, wire):
        p = run_native(self.backend, wire)
        self.assertEqual((p.returncode, p.stderr), (0, b""), p.stderr)
        self.assertEqual(p.stdout[:4], b"\x7fELF")
        return p.stdout

    def execute(self, image, status, stdout=b"", stderr=b"", *, diagnostic=None):
        with tempfile.TemporaryDirectory(prefix="nql-buffer-") as name:
            exe = Path(name) / "program"
            exe.write_bytes(image)
            exe.chmod(0o700)
            p = run_native(exe) if diagnostic is None else run_native(exe, stderr=diagnostic)
        self.assertEqual((p.returncode, p.stdout, p.stderr), (status, stdout, stderr), p.stderr)

    def reject(self, wire, reason=b""):
        p = run_native(self.backend, wire)
        self.assertEqual((p.returncode, len(p.stdout)), (1, 0))
        self.assertRegex(p.stderr, rb"^input:\d+:\d+: error\[C0B-\d{3}\]:")
        self.assertIn(reason, p.stderr)

    def test_generation_local_buffer_contract(self):
        for profile in (0, 1):
            wire = self.wire(PROGRAM, profile)
            self.assertEqual(wire[24:26], bytes([15, profile]))
            header, rows = decode_nqaf(wire)
            self.assertEqual((header["source"], header["dialect"]), (PROGRAM, 15))
            self.assertEqual([PROGRAM[o:o+n] for k, _, o, n, *_ in rows if k == 42],
                             [b"buffer", b"buffer_set", b"buffer_get", b"buffer_get", b"buffer_len"])
            self.execute(self.image(wire), 246)
            example = (ROOT / "examples/canonical/hex_byte.nql").read_bytes()
            self.execute(self.image(self.wire(example, profile)), 0, b"AB\n")
            self.reject(self.wire(b"fn main(){let b=buffer(8) return b}", profile), b"buffer")
            self.reject(self.wire(b"fn main(){let b=buffer(0) return 1}", profile), b"4072")
            for access in (b"buffer_get(b,3)", b"buffer_set(b,3,7)",
                           b"buffer_set(b,4294967296,7)"):
                fault = b"fn main(){let b=buffer(3)\nreturn " + access + b"}"
                with self.subTest(profile=profile, access=access):
                    self.execute(self.image(self.wire(fault, profile)), 70, stderr=b"input:2:8: " + FAULT)

    def test_owner_cannot_escape_or_be_forged(self):
        for body in (
            b"let c=b return 0", b"let c=1 c=b return c", b"b=1 return 0", b"b=b return 0",
            b"b=stop() return 0", b"return take(b)", b"return byte_load(b)", b"return !b",
            b"return b+1", b"return b==b", b"if b{return 1}return 2", b"return bytes_len(b)",
            b"if 0{let c=b}return 0", b"return buffer_get(b,b)", b"return buffer_set(b,0,b)",
            b'return buffer_len("b")', b"return buffer_len(1)", b"buffer(4) return 0",
            b"return buffer_len(buffer(3))", b"return buffer(3)", b"return take(stop(),b)",
            b"let c=buffer(2) b=c return 1",
        ):
            with self.subTest(body=body):
                source = (b"fn main(){let b=buffer(3) " + body +
                          b"}fn take(x,y){return 1}fn stop()->!{return stop()}")
                if body == b"return take(b)":
                    source = source.replace(b"take(x,y)", b"take(x)")
                self.reject(self.wire(source), b"buffer")
        self.reject(self.wire(b"fn main(){if 1{let b=buffer(4)}return buffer_len(b)}"))
        p = run_native(self.frontend, b"fn main(){let b=buffer(3) return 0 let c=b}")
        self.assertEqual((p.returncode, p.stdout), (1, b""))
        self.assertIn(b"C0P-009", p.stderr)

    def test_bound_must_be_a_literal_and_fit_the_frame(self):
        for size in (b"0", b"-1", b"4073", b"65537", b"4294967297", b"9223372036854775807",
                     b"x", b"1+2", b'"7"', b"!!1", b"buffer_len(x)"):
            with self.subTest(size=size):
                self.reject(self.wire(b"fn main(){let x=1 let b=buffer(" + size + b")return 0}"))
        exact = (b"fn full(){let a=buffer((4072))return buffer_len(a)}"
                 b"fn main(){return full()==4072}")
        self.execute(self.image(self.wire(exact)), 1)
        # Independent callees fill their own 512-word frames. The caller
        # and sum need more than the two words left by either reservation.
        isolated = (b"fn full()->i64{let a=buffer(4072)return buffer_len(a)}"
                    b"fn other(){let b=buffer(4072)return buffer_len(b)}"
                    b"fn sum(x,y,z){return x+y+z}"
                    b"fn main(){return sum(full(),other(),4)==8148}")
        for profile in (0, 1):
            self.execute(self.image(self.wire(isolated, profile)), 1)
        for source in (b"fn main(){let a=buffer(4072)return buffer_get(a,0)}",
                       b"fn main(){if 1{let a=buffer(2048)}else{let b=buffer(2048)}return 0}"):
            for prefix in (b"", b"NQIV"):
                with self.subTest(frame=source, prefix=prefix):
                    self.reject(prefix + self.wire(source), b"C0B-007]: frame exceeds 4096 bytes")

    def test_recursion_iteration_and_value_isolation(self):
        recursive = (b"fn f(n){let a=buffer(17) buffer_set(a,16,n) "
                     b"if n{f(n-1)}return buffer_get(a,16)}"
                     b"fn main(){let b=buffer(3) buffer_set(b,2,5) "
                     b"return f(37)+buffer_get(b,2)}")
        reset = (b"fn main(){let i=0 let a=buffer(1) buffer_set(a,0,77) "
                 b"while i<5{let b=buffer(11) if buffer_get(b,10){return 1}"
                 b"buffer_set(b,10,99) i=i+1}return buffer_get(a,0)}")
        shadow = (b"fn main(){let b=buffer(3) buffer_set(b,0,71) "
                  b"if 1{let b=buffer(2) if buffer_get(b,0){return 1}"
                  b"buffer_set(b,0,12) if buffer_len(b)!=2{return 2}}"
                  b"if buffer_len(b)!=3{return 3}return buffer_get(b,0)}")
        mixed = (b'fn main(){let b=buffer(2) buffer_set(b,0,bytes_at("Z",0)) '
                 b'unsafe { # safety: one copied byte at arena offset zero\n'
                 b'byte_store(0,buffer_get(b,0))}buffer_set(b,0,0) '
                 b'return byte_load(0)+buffer_get(b,0)}')
        order = (b'fn index(){write("i")return 1}fn value(){write("v")return -1}'
                 b'fn main(){let x=buffer(2) let y=buffer(2) '
                 b'if buffer_set(x,index(),value()){return 1}'
                 b'buffer_set(y,1,buffer_get(x,1)) buffer_set(x,1,0) '
                 b'return buffer_get(y,1)}')
        for profile in (0, 1):
            for source, status, output in ((recursive, 42, b""), (reset, 77, b""),
                                          (mixed, 90, b""), (order, 255, b"iv"),
                                          (shadow, 71, b"")):
                with self.subTest(source=source, profile=profile):
                    self.execute(self.image(self.wire(source, profile)), status, output)

    def test_resolution_shapes_and_diverging_operands(self):
        user = (b"fn main(){return buffer(1)+buffer_len(2)+buffer_get(3)+buffer_set(4)}"
                b"fn buffer(n){return n}fn buffer_len(n){return n}"
                b"fn buffer_get(n){return n}fn buffer_set(n){return n}")
        self.execute(self.image(self.wire(user, version=3)), 10)
        source = (b'fn main(){let buffer=buffer(1) buffer_set(buffer,0,8) '
                  b'return buffer_get(buffer,0)+buffer_len(7)}fn buffer_len(n){return n}')
        self.execute(self.image(self.wire(source)), 15)
        wrong = (b"fn main(){let b=buffer(1) return buffer_len(b)}"
                 b"fn buffer_len(x,y){return x+y}")
        self.reject(self.wire(wrong), b"C0B-008")
        # The first user function after the prefix has row ID 525,
        # also the constructor's internal code. The call must stay user-typed.
        prefix = b"".join(f"fn a{i}(){{return 0}}".encode() for i in range(131))
        colliding = prefix + (b"fn buffer_set(x){return x}"
                              b"fn main(){let a=buffer(2) return buffer_set(71)+buffer_len(a)}")
        packet = self.wire(colliding)
        _, rows = decode_nqaf(packet)
        self.assertEqual(rows[524][0], 39)
        self.execute(self.image(packet), 73)
        for call in (b"buffer()", b"buffer(2,3)", b"buffer_len()", b"buffer_len(1,2)",
                     b"buffer_get(1)", b"buffer_set(1,2)", b"buffer_set(1,2,3,4)"):
            with self.subTest(call=call):
                self.reject(self.wire(b"fn main(){return " + call + b"}"), b"C0B-008")
        source = (b"fn stop()->!{stop()}fn unreachable()->!{return buffer_get(stop(),1)}"
                  b"fn main(){let a=buffer(2) if 0{return buffer_set(a,stop(),2)}"
                  b"return !!buffer_len(a)}")
        self.execute(self.image(self.wire(source)), 1)
        self.reject(self.wire(source.replace(b"stop(),2", b'stop(),"a"')), b"expected i64")
        self.reject(self.wire(source.replace(b"buffer(2)", b"buffer(stop())")), b"4072")

    def test_access_traps_and_short_circuit(self):
        for profile in (0, 1):
            guarded = (b"fn main(){let a=buffer(2) "
                       b"if 0 and buffer_get(a,-1){return 1}"
                       b"if 1 or buffer_set(a,2,0){return 23}return 2}")
            self.execute(self.image(self.wire(guarded, profile)), 23)
            for call in (b"buffer_get(a,-1)", b"buffer_get(a,9223372036854775807)",
                         b"buffer_set(a,2,0)", b"buffer_set(a,-1,0)"):
                with self.subTest(profile=profile, call=call):
                    source = (b"fn main(){let a=buffer(2) "
                              b"unsafe { # safety: buffer remains checked\n"
                              b"return " + call + b"}return 9}")
                    self.execute(self.image(self.wire(source, profile)), 70,
                                 stderr=b"input:2:8: " + FAULT)

    def test_reject_untrusted_rows_before_emission(self):
        old = bytearray(self.wire(b'fn main(){return bytes_len("x")}', version=15))
        old[4], old[24] = 16, 15
        with self.assertRaisesRegex(ValueError, "unshadowed buffer"):
            decode_nqaf(old)
        self.reject(old)
        grouped = (b'fn main(){let b=buffer # (999)\r\n'
                   b'( // )\n ( ( 17 # 1 )\n ) ) ) return buffer_len(b)}')
        self.execute(self.image(self.wire(grouped)), 17)
        source = b'fn main(){let a=buffer( 1 )return 2}'
        original = self.wire(source)
        for replacement in (b'"1"', b'#1\n', b'+1 ', b' 1+', b'(1 ', b'x1 ', b' 1x'):
            with self.subTest(argument=replacement):
                stale = original.replace(b'( 1 )', b'(' + replacement + b')')
                self.assertNotEqual(stale, original)
                self.reject(stale)
                self.reject(b'NQIV' + stale)
        # Distinguish the call delimiter from an inner grouping parenthesis.
        nested = b"fn main(){let a=buffer((17)) let b=buffer((19)) return buffer_len(b)}"
        pair = self.wire(nested)
        self.execute(self.image(pair), 19)
        rows = 32 + len(nested)
        head = rows + 2 * 32 + 4
        tail = rows + 7 * 32 + 4
        self.assertEqual(nested[struct.unpack_from("<I", pair, head + 32)[0]:][:2], b") ")
        misplaced = bytearray(pair)
        struct.pack_into("<I", misplaced, head + 32, nested.index(b"))"))
        # Each call still points at a complete decimal in a separate valid
        # constructor. Swapped or repeated spans violate source order.
        reverse, overlap = bytearray(pair), bytearray(pair)
        for field in (0, 32, 64):
            first, second = head + field, tail + field
            reverse[first:first+4] = pair[second:second+4]
            reverse[second:second+4] = overlap[second:second+4] = pair[first:first+4]
        for label, altered in (("inner", misplaced), ("reversed", reverse), ("overlap", overlap)):
            for prefix in (b"", b"NQIV"):
                with self.subTest(anchor=label, prefix=prefix):
                    self.reject(prefix + altered, b"4072")
        # A genuine literal elsewhere in code is not this argument.
        wrong = bytearray(original)
        struct.pack_into('<I', wrong, 32 + len(source) + 2 * 32 + 4, source.index(b'2'))
        self.reject(wrong)
        self.reject(b'NQIV' + wrong)
        # A partial decimal token could turn a rejected 4073 into 407 or 073.
        source = b"fn main(){let a=buffer(4073)return 0}"
        literal = 32 + len(source) + 2 * 32
        for skip in (0, 1):
            damaged = bytearray(self.wire(source))
            start = source.index(b"4073")
            self.assertEqual(struct.unpack_from("<II", damaged, literal + 4), (start, 4))
            struct.pack_into("<II", damaged, literal + 4, start + skip, 3)
            with self.subTest(skipped_digits=skip):
                self.reject(damaged, b"4072")
                self.reject(b"NQIV" + damaged, b"4072")
        wire = self.wire(PROGRAM)
        downgraded = bytearray(wire)
        downgraded[4], downgraded[24] = 15, 14
        self.reject(downgraded)
        # On the validated source the constructor's leaf, prefix, call
        # and let are rows 3 through 6. Untrusted wire cannot initialize
        # a type, use a different child or redirect the owner.
        for row, field, value in ((3, 1, 4), (4, 16, 2), (4, 12, 1), (5, 12, 3),
                                  (5, 8, 5), (5, 24, 8), (6, 16, 3), (6, 12, 5)):
            with self.subTest(row=row, field=field):
                damaged = bytearray(wire)
                damaged[32 + len(PROGRAM) + (row - 1) * 32 + field] = value
                self.assertNotEqual(damaged, wire)
                self.reject(damaged)
                self.reject(b"NQIV" + damaged)

    def test_frame_offsets_helpers_and_arena_cleanup(self):
        from test_c0_byte_access import at_image_offset

        # 257 words are live before the second constructor.
        large = (b"fn main(){let x=buffer(2048) let y=buffer(9) "
                 b"buffer_set(x,2047,41) buffer_set(y,8,7) "
                 b"return buffer_get(x,2047)+buffer_get(y,8)}")
        image = self.image(self.wire(large))
        self.assertEqual(image.count(b"\x4c\x8d\x95" + struct.pack("<i", -2040)), 1)
        self.execute(image, 48)

        for profile in (0, 1):
            for arena in (False, True):
                prefix = b"byte_store(0,7) " if arena else b""
                source = (b"fn main(){" + prefix + b"let a=buffer(1) let b=buffer(23) "
                          b"buffer_set(a,0,9) buffer_set(b,22,21) "
                          b"if buffer_get(a,0)+buffer_get(b,22)!=30{return 1}\n"
                          b"return buffer_get(b,buffer_len(b))}")
                with self.subTest(profile=profile, arena=arena):
                    image = self.image(self.wire(source, profile))
                    self.execute(image, 70, stderr=b"input:2:8: " + FAULT)
                    with open(__file__, "rb") as readonly:
                        self.execute(image, 74, stderr=None, diagnostic=readonly)
                    # Payloads are rounded to words, plus a separate length
                    # word. The two constructor sites own disjoint regions.
                    for displacement in (-4096, -4080):
                        lea = b"\x4c\x8d\x95" + struct.pack("<i", displacement)
                        self.assertEqual(image.count(lea), 1)
                    runtime = at_image_offset(image, 0x600d20, 0x80 + len(FAULT))
                    self.assertEqual(runtime[:19], bytes.fromhex(
                        "49893a 4889f9 498d7a08 31c0 fc f3aa 4c89d0 c3"))
                    self.assertEqual(runtime[32:36], bytes.fromhex("488b07c3"))
                    self.assertEqual(runtime[48:59], bytes.fromhex("483b37 731b 0fb6443708 c3"))
                    self.assertEqual(runtime[64:76], bytes.fromhex("483b37 730b 88543708 31c0 c3"))
                    self.assertEqual(runtime[80:86], b"\x41\xbd" + struct.pack("<I", 0xa00da0))
                    reg = b"\x41\xba" if arena and profile else b"\x41\xbe"
                    self.assertEqual(runtime[86:92], reg + struct.pack("<I", len(FAULT)))
                    self.assertEqual(runtime[92:97], b"\xe9" + struct.pack("<i", -0xd81))
                    self.assertEqual(runtime[128:], FAULT)


if __name__ == "__main__":
    unittest.main()
