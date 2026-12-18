"""Checks for read-only byte access through the matched Core pair."""
from pathlib import Path
import struct
import tempfile
import unittest

from c031_support import candidate_binary, decode_nqaf, encode_profile_source, run_native


STAGE = Path(__file__).resolve().parents[2] / "bootstrap/compiler/c0/x86_64-linux"
SOURCE = b'fn main(){return bytes_at("Q",0)}'
FAULT = b"error[C0R-012]: byte index out of range, check bytes_len\n"


def packet(profile):
    # Independent source offsets, ownership and argument order.
    rows = [
        (39, 3, 4, 0, 0, 7),
        (58, 26, 3, 0, 0, 0),
        (43, 29, 1, 0, 2, 0),
        (5, 30, 1, 0, 0, 0),
        (43, 31, 1, 3, 4, 0),
        (42, 17, 8, 5, 0, 0),
        (32, 10, 6, 6, 0, 8),
        (41, 32, 1, 0, 0, 0),
        (33, 0, 2, 1, 0, 0),
    ]
    head = struct.pack("<4sBBHIIIIBBHI", b"NQAF", 15, 32, 0, 33, 9, 9, 13,
                       14, profile, 0, 0)
    return head + SOURCE + b"".join(
        struct.pack("<B3xIIIII8x", *row) for row in rows)


def at_image_offset(image, offset, count):
    table = struct.unpack_from("<Q", image, 32)[0]
    size, entries = struct.unpack_from("<HH", image, 54)
    for i in range(entries):
        kind, flags, start, base, _, length = struct.unpack_from("<IIQQQQ", image, table + size * i)
        where = 0x400000 + offset - base
        if kind == 1 and flags == 5 and 0 <= where <= length - count:
            return image[start + where:start + where + count]
    raise AssertionError("missing RX bytes")


class ByteAccessTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.frontend = candidate_binary("C0_FRONTEND", STAGE / "c0-frontend.seed")
        cls.backend = candidate_binary("C0_BACKEND", STAGE / "c0-backend.seed")

    def wire(self, source, profile=0, version=15):
        p = run_native(self.frontend, encode_profile_source(source) if profile else source)
        self.assertEqual((p.returncode, p.stderr), (0, b""))
        self.assertEqual(p.stdout[:5], b"NQAF" + bytes([version]))
        if version >= 6:
            self.assertEqual(p.stdout[24:26], bytes([version - 1, profile]))
        return p.stdout

    def image(self, wire):
        p = run_native(self.backend, wire)
        self.assertEqual((p.returncode, p.stderr), (0, b""))
        self.assertEqual(p.stdout[:4], b"\x7fELF")
        return p.stdout

    def run_image(self, image, status, stdout=b"", stderr=b"", *, diagnostic=None):
        with tempfile.TemporaryDirectory(prefix="nql-access-") as name:
            exe = Path(name) / "program"
            exe.write_bytes(image)
            exe.chmod(0o700)
            p = run_native(exe) if diagnostic is None else run_native(exe, stderr=diagnostic)
        self.assertEqual((p.returncode, p.stdout, p.stderr), (status, stdout, stderr), p.stderr)

    def reject(self, wire, code=b""):
        p = run_native(self.backend, wire)
        self.assertEqual((p.returncode, len(p.stdout)), (1, 0))
        self.assertRegex(p.stderr, rb"^input:\d+:\d+: error\[C0B-\d{3}\]:")
        if code:
            self.assertIn(code, p.stderr)
        return p.stderr

    def test_generation_byte_access_contract(self):
        for profile in (0, 1):
            raw = packet(profile)
            self.assertEqual(self.wire(SOURCE, profile), raw)
            self.run_image(self.image(raw), 81)
            # Unannotated first function, including a later global call, uses
            # the same backend flow proof as an explicitly typed function.
            flow = b'fn main(){if 1{return bytes_len("A")}}'
            self.run_image(self.image(self.wire(flow, profile)), 1)
            later = b'fn main(){if 1{return f()}}fn f(){return bytes_at("A",0)}'
            self.run_image(self.image(self.wire(later, profile)), 65)
            self.reject(self.wire(b'fn main(){if 0{return bytes_len("A")}}', profile), b"C0B-013")
            header, _ = decode_nqaf(raw)
            self.assertEqual((header["version"], header["runtime_profile"]), (15, profile))
            source = (b'fn once(s:bytes)->bytes{write("a")return s}'
                      b'fn index()->i64{write("b")return 2}'
                      b'fn main(){let s="A\\x00\\xff" '
                      b'if bytes_len(s)!=3 or bytes_at(s,1)!=0{return 1} '
                      b'if !bytes_len("") and !bytes_at(s,0){return 2} '
                      b'return bytes_at(once(s),index())}')
            self.run_image(self.image(self.wire(source, profile)), 255, b"ab")
            # An exit status alone loses high bits and cannot prove zero extension.
            unsigned = b'fn main(){return bytes_at("\\xff",0)!=255}'
            self.run_image(self.image(self.wire(unsigned, profile)), 0)
            local = b'fn main(){let bytes_len="AB" return bytes_len(bytes_len)}'
            self.run_image(self.image(self.wire(local, profile)), 2)
            bad = b'fn main(){byte_store(0,1)\n return bytes_at("",0)}'
            self.run_image(self.image(self.wire(bad, profile)), 70, stderr=b"input:2:9: " + FAULT)
            self.reject(self.wire(b'fn main(){return bytes_at(12,0)}', profile), b"C0B-012")

    def test_shadowing_is_independent_and_preserves_older_calls(self):
        shadow = b'fn main(){return bytes_at(40,2)}fn bytes_at(a,b){return a+b}'
        self.run_image(self.image(self.wire(shadow, version=3)), 42)
        for name in (b"bytes_len", b"bytes_at"):
            source = b'fn main(){return ' + name + b'("hi")}fn ' + name + b'(x:bytes){return 7}'
            self.run_image(self.image(self.wire(source, version=14)), 7)
        mixed = (b'fn main(){return bytes_at("A",0)+bytes_len(6)}'
                 b'fn bytes_len(x){return x}')
        self.run_image(self.image(self.wire(mixed)), 71)
        bad = b'fn main(){return bytes_at("A",0)} fn bytes_at(x){return x}'
        self.reject(self.wire(bad, version=12), b"C0B-008")
        opaque = b'fn main(){# bytes_len("A")\n let bytes_at=7 return write("bytes_at")}'
        self.run_image(self.image(self.wire(opaque, version=12)), 8, b"bytes_at")
        self.reject(self.wire(b'fn main(){return bytes_lenx("")}', version=12), b"C0B-008")
        for profile in (0, 1):
            # Neither a shadowed call nor a declaration alone lifts the old gate.
            for source in (b'fn main(){if 1{return bytes_len(1)}}fn bytes_len(x){return x}',
                           b'fn main(){if 1{return 2}}fn bytes_at(a,b){return a}'):
                result = run_native(self.frontend, encode_profile_source(source) if profile else source)
                self.assertEqual((result.returncode, result.stdout), (1, b""))
                self.assertIn(b"C0P-004", result.stderr)

    def test_arity_types_and_divergent_arguments(self):
        for call in (b'bytes_at()', b'bytes_at("A")', b'bytes_at("A",0,0)',
                     b'bytes_len()', b'bytes_len("",0)'):
            self.reject(self.wire(b'fn main(){return ' + call + b'}'), b"C0B-008")
        for call, expected in ((b'bytes_len(3)', b"expected bytes, got i64"),
                               (b'bytes_at(1,0)', b"expected bytes, got i64"),
                               (b'bytes_at("A","s")', b"expected i64, got bytes"),
                               (b'bytes_at(stop(),"")', b"expected i64, got bytes"),
                               (b'bytes_at(0,stop())', b"expected bytes, got i64")):
            source = (b'fn stop()->!{stop()} fn main(){unsafe{# safety: no raw operations\n'
                      b'if 0{return ' + call + b'}}return 2}')
            self.assertIn(expected, self.reject(self.wire(source), b"C0B-012"))
        for call in (b'bytes_at(stop(),0)', b'bytes_at("",stop())', b'bytes_len(stop())'):
            source = (b'fn stop()->!{stop()}fn unreachable()->!{return ' + call +
                      b'}fn main(){return 0}')
            self.run_image(self.image(self.wire(source)), 0)

        for profile in (0, 1):
            source = b'fn stop()->!{stop()}fn main(){return bytes_at(stop(),write("x"))}'
            self.run_image(self.image(self.wire(source, profile)), 70, stderr=(
                b"input:1:14: error[C0R-003]: function depth exceeds 64; reduce recursion\n"))

    def test_length_only_and_explicit_permissions(self):
        raw = self.wire(b'fn main(){return bytes_len("z\\x00\\xff")}')
        image = self.image(raw)
        self.run_image(image, 3)
        self.assertEqual(at_image_offset(image, 0x600b30, 31), bytes(31))
        self.assertEqual(at_image_offset(image, 0x600ba0, len(FAULT)), bytes(len(FAULT)))
        for profile in (0, 1):
            call = b'byte_address(0,bytes_len("A"))'
            # Deriving a length does not grant native address authority.
            source = b'fn main(){return ' + call + b'}'
            denied = run_native(self.frontend, encode_profile_source(source) if profile else source)
            self.assertEqual((denied.returncode, denied.stdout), (1, b""))
            self.assertIn(b"C0S-001", denied.stderr)
            allowed = (b'fn main(){let s="A" byte_store(0,bytes_at(s,0)) '
                       b'unsafe { # safety: byte zero belongs to this program\n'
                       b'if !' + call + b'{return 1} } return byte_load(0)}')
            self.run_image(self.image(self.wire(allowed, profile)), 65)

    def test_reject_stale_wire_and_malformed_prefixes(self):
        raw = packet(0)
        start = 32 + len(SOURCE)
        for offset, data in (
                (4, b"\x10"), (24, b"\x0d"), (25, b"\x02"), (32 + 17, b"bytes_ax"),
                (start + 32, b"\x05"), (start + 3 * 32, b"\x3a"),
                (start + 2 * 32 + 1, b"\x02"), (start + 4 * 32 + 12, struct.pack("<I", 5)),
                (start + 4 * 32 + 16, struct.pack("<I", 2)),
                (start + 5 * 32 + 12, struct.pack("<I", 3))):
            with self.subTest(offset=offset, data=data):
                self.reject(raw[:offset] + data + raw[offset + len(data):])
        for version in (12, 13, 14):
            damaged = bytearray(raw)
            damaged[4], damaged[24] = version, version - 1
            self.reject(bytes(damaged), b"C0B-008")
        self.reject(raw + b"\x00")
        self.reject(raw[:-1])
        shadow = b'fn main()->i64{return bytes_len(1)}fn bytes_len(x){return x}'
        for profile in (0, 1):
            forged = bytearray(self.wire(shadow, profile, version=14))
            forged[4], forged[24] = 15, 14
            with self.assertRaises(ValueError):
                decode_nqaf(bytes(forged))
            self.reject(bytes(forged), b"C0B-008")

            # A stale span can turn a user call into an intrinsic. Bind both
            # ends of each /15 name independently of the resolution result.
            source = (b'fn main(){return bytes_at ("Q",0)+bytes_len ("")}'
                      b'fn bytes_atx(s:bytes,i){return 7}')
            original = self.wire(source, profile)
            honest = source.replace(b"bytes_at ", b"bytes_atx")
            self.run_image(self.image(self.wire(honest, profile)), 7)
            for name in (b"bytes_at", b"bytes_len", b"bytes_atx"):
                at = source.index(name)
                for offset in (at - 1, at + len(name)):
                    for char in b"x0_":
                        damaged = bytearray(original)
                        damaged[32 + offset] = char
                        with self.subTest(name=name, offset=offset, char=char, profile=profile):
                            with self.assertRaises(ValueError):
                                decode_nqaf(bytes(damaged))
                            self.reject(bytes(damaged), b"C0B-006")

            # The length, token count and all spans remain in bounds even
            # when a prior user call now falls inside a line comment.
            for marker in (b"#", b"//"):
                gap = b" " * (8 + len(marker))
                suffix = b'shortcut\n("",0)+bytes_len("")}fn shortcut(s:bytes,i){return 9}'
                prior = b'fn main(){return ' + gap + suffix
                current = b'fn main(){return bytes_at' + marker + suffix
                old = self.wire(prior, profile)
                fresh = self.wire(current, profile)
                self.assertEqual(old[:32], fresh[:32])
                self.run_image(self.image(old), 9)
                self.run_image(self.image(fresh), 70, stderr=b"input:1:18: " + FAULT)
                stale = old[:32] + current + old[32 + len(prior):]
                with self.assertRaises(ValueError):
                    decode_nqaf(stale)
                self.assertIn(b"input:1:" + str(prior.index(b"shortcut") + 1).encode() + b":",
                              self.reject(stale, b"C0B-006"))

            # A quoted identifier also has legitimate word boundaries.
            source = (b'fn main(){return shortcut("",0)+bytes_len("shortcut")}'
                      b'fn shortcut(s:bytes,i){return 9}')
            raw = self.wire(source, profile)
            _, nodes = decode_nqaf(raw)
            call = next(i for i, node in enumerate(nodes)
                        if node[0] == 42 and node[2] == source.index(b"shortcut"))
            damaged = bytearray(raw)
            struct.pack_into("<I", damaged, 32 + len(source) + 32 * call + 4,
                             source.index(b'"shortcut"') + 1)
            with self.assertRaises(ValueError):
                decode_nqaf(bytes(damaged))
            self.reject(bytes(damaged), b"C0B-006")

            # A matching top-level declaration is not a call site.
            source = b'fn main(){return f()+bytes_len("")}fn f(){return 7}'
            raw = self.wire(source, profile)
            self.run_image(self.image(raw), 7)
            _, nodes = decode_nqaf(raw)
            call = next(i for i, node in enumerate(nodes) if node[0] == 42 and node[2] == 17)
            damaged = bytearray(raw)
            struct.pack_into("<I", damaged, 32 + len(source) + 32 * call + 4, source.rindex(b"f()"))
            with self.assertRaises(ValueError):
                decode_nqaf(bytes(damaged))
            self.assertIn(b"input:1:39:", self.reject(bytes(damaged), b"C0B-006"))

    def test_faults_and_skipped_paths(self):
        for profile in (0, 1):
            local = b'fn main(){let bytes_at=""\nreturn bytes_at(bytes_at,0)}'
            self.run_image(self.image(self.wire(local, profile)), 70, stderr=b"input:2:8: " + FAULT)
            for value in (b"-1", b"2", b"9223372036854775807", b"(-9223372036854775807-1)"):
                source = (b'fn main(){\n    unsafe { # safety: immutable value, no raw calls\n'
                          b'        return bytes_at("AB",' + value + b') }}')
                image = self.image(self.wire(source, profile))
                self.run_image(image, 70, stderr=b"input:3:16: " + FAULT)
            source = (b'fn main(){ if 0 and bytes_at("",0){return 2} '
                      b'if 1 or bytes_at("A",-1){return 9} return 3}')
            self.run_image(self.image(self.wire(source, profile)), 9)

    def test_binary_payload_and_copy(self):
        data = bytes(range(256))
        text = b"".join(b"\\x%02x" % n for n in data)
        source = (b'fn copy(s:bytes){let i=0 while i<bytes_len(s){'
                  b'byte_store(i,bytes_at(s,i)) i=i+1} return i}'
                  b'fn main(){let s="' + text + b'" let n=copy(s) '
                  b'if n!=256 or bytes_len("")!=0{return 1} output_write(0,n) return 0}')
        for profile in (0, 1):
            self.run_image(self.image(self.wire(source, profile)), 0, data)

    def test_runtime_slots_and_resource_cleanup(self):
        for profile in (0, 1):
            for arena in (False, True):
                prelude = b'byte_store(0,7) ' if arena else b''
                source = (b'fn main(){' + prelude +
                          b'let s="A" write(s) if bytes_len(s)!=1{return 1} '
                          b'let n=1<<2\nreturn bytes_at(s,n)}')
                image = self.image(self.wire(source, profile))
                self.run_image(image, 70, b"A", b"input:2:8: " + FAULT)
                with open(__file__, "rb") as readonly:
                    self.run_image(image, 74, b"A", None, diagnostic=readonly)
                self.assertEqual(at_image_offset(image, 0x600b20, 5), bytes.fromhex("488b4708c3"))
                helper = at_image_offset(image, 0x600b30, 31)
                self.assertEqual(helper[:14], bytes.fromhex("483b77087308488b070fb60430c3"))
                self.assertEqual(helper[14:20], b"\x41\xbd" + struct.pack("<I", 0xa00ba0))
                self.assertEqual(helper[20:26], (b"\x41\xba" if arena and profile else b"\x41\xbe")
                                 + struct.pack("<I", len(FAULT)))
                self.assertEqual(helper[26:], b"\xe9" + struct.pack("<i", -0xb4f))
                self.assertEqual(at_image_offset(image, 0x600ba0, len(FAULT)), FAULT)
                self.assertEqual(at_image_offset(image, 0x600b80, 2), b"\x41\xbd")
                self.assertEqual(at_image_offset(image, 0x600c00, 2), b"\x41\xbd")


if __name__ == "__main__":
    unittest.main()
