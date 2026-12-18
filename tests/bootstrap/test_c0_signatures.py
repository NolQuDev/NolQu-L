"""Source, wire and executable oracles for inhabited Core signatures."""
import hashlib
from pathlib import Path
import random
import struct
import tempfile
import unittest

from c031_support import candidate_binary, decode_nqaf, encode_profile_source, run_native


ROOT = Path(__file__).resolve().parents[2]
STAGE = ROOT / "bootstrap/compiler/c0/x86_64-linux"
SOURCE = b'fn pick(x:bytes)->bytes{return x}fn main(){return write(pick("Y"))}'


def independent_wire(profile):
    # No frontend or production decoder supplies this graph.
    rows = [
        (39, 2, 3, 4, 0, 0, 2, 16, 7),
        (40, 2, 8, 1, 0, 0, 4, 0, 0),
        (4, 0, 31, 1, 0, 0, 0, 0, 0),
        (32, 0, 24, 6, 3, 0, 5, 0, 0),
        (41, 0, 32, 1, 0, 0, 6, 0, 0),
        (39, 0, 36, 4, 0, 0, 12, 0, 0),
        (58, 0, 61, 3, 0, 0, 0, 0, 0),
        (43, 0, 64, 1, 0, 7, 0, 0, 0),
        (42, 0, 56, 4, 8, 0, 0, 0, 0),
        (43, 0, 65, 1, 0, 9, 0, 0, 0),
        (42, 0, 50, 5, 10, 0, 0, 0, 0),
        (32, 0, 43, 6, 11, 0, 13, 0, 0),
        (41, 0, 66, 1, 0, 0, 0, 0, 0),
        (33, 0, 0, 2, 1, 0, 0, 0, 0),
    ]
    header = struct.pack("<4sBBHIIIIBBHI", b"NQAF", 14, 32, 0, 67, 14, 14, 27,
                         13, profile, 0, 0)
    return header + SOURCE + b"".join(
        struct.pack("<BBHIIIIIII", k, f, 0, *fields) for k, f, *fields in rows)


def changed(data, start, replacement):
    return data[:start] + replacement + data[start + len(replacement):]


class SignatureTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.frontend = candidate_binary("C0_FRONTEND", STAGE / "c0-frontend.seed")
        cls.backend = candidate_binary("C0_BACKEND", STAGE / "c0-backend.seed")

    def wire(self, source, profile=0):
        result = run_native(self.frontend, encode_profile_source(source) if profile else source)
        self.assertEqual((result.returncode, result.stderr), (0, b""))
        self.assertEqual(result.stdout[:6], b"NQAF\x0e\x20")
        self.assertEqual(result.stdout[24:26], bytes([13, profile]))
        return result.stdout

    def image(self, wire):
        result = run_native(self.backend, wire)
        self.assertEqual((result.returncode, result.stderr), (0, b""))
        self.assertEqual(result.stdout[:4], b"\x7fELF")
        return result.stdout

    def execute(self, image, status, stdout=b"", error=b""):
        with tempfile.TemporaryDirectory(prefix="nql-signature-") as directory:
            program = Path(directory) / "program"
            program.write_bytes(image)
            program.chmod(0o700)
            run = run_native(program)
        self.assertEqual((run.returncode, run.stdout), (status, stdout), run.stderr)
        if error:
            self.assertIn(error, run.stderr)
        else:
            self.assertEqual(run.stderr, b"")

    def reject(self, wire, code=b""):
        result = run_native(self.backend, wire)
        self.assertEqual((result.returncode, len(result.stdout)), (1, 0))
        self.assertRegex(result.stderr, rb"^input:[0-9]+:[0-9]+: error\[C0B-[0-9]{3}\]:")
        if code:
            self.assertIn(b"error[" + code + b"]:", result.stderr)
        return result.stderr

    def test_independent_wire_and_runtime(self):
        for profile in (0, 1):
            wire = independent_wire(profile)
            self.execute(self.image(wire), 1, b"Y")
            self.assertEqual(self.wire(SOURCE, profile), wire)
            header, nodes = decode_nqaf(wire)
            self.assertEqual(header["return_annotations"], {1: (16, 7)})
            self.assertEqual(nodes[1][:4], (40, 2, 8, 1))

    def test_contextual_names_and_legacy_bytes(self):
        legacy = b'fn bytes(i64){return i64} fn main(){return !!bytes(7)}'
        # Unannotated /13 outputs from the last pre-signature pair.
        result = run_native(self.frontend, legacy)
        self.assertEqual((result.returncode, result.stderr), (0, b""))
        self.assertEqual(hashlib.sha256(result.stdout).hexdigest(),
                         "82a833acffba2855a6b852ead39da8d5e5564abcded51288065128701eec6a19")
        self.assertEqual(hashlib.sha256(self.image(result.stdout)).hexdigest(),
                         "69eb34eebba21ea925828b920d9583409ba6a68c731fdcd9829b532c99024267")
        for profile in (0, 1):
            source = (b'fn bytes(i64: bytes) -> bytes {return i64}'
                      b'fn main()-> i64 {let bytes=bytes("Hi")return write(bytes)}')
            self.execute(self.image(self.wire(source, profile)), 2, b"Hi")
            explicit = b'fn main()-> i64{return 0}'
            self.execute(self.image(self.wire(explicit, profile)), 0)
            opaque = b'fn main(){# f(x: bytes) -> i64\nreturn write("x: bytes -> i64")}'
            result = run_native(self.frontend, encode_profile_source(opaque) if profile else opaque)
            self.assertEqual(result.stdout[:5], b"NQAF\x0c")

            # /12 and /13 blame the aggregate call. Resolve the callee first.
            for version, code, anchor, expected in (
                (12, b'fn main(){return write(1)}', b'write', b'expected bytes, got i64'),
                (12, b'fn main(){let x=1 x="" return x}', b'x=', b'expected i64, got bytes'),
                (12, b'fn write(n){return n}fn main(){return write("")}',
                 b'write', b'expected i64, got bytes'),
                (13, b'fn halt()->!{halt()}fn f(a,b){return a+b}fn main(){return f(halt(),"bad")}',
                 b'f(halt()', b'expected i64, got bytes'),
                (13, b'fn main(){return !""}', b'!', b'expected i64, got bytes'),
                (13, b'fn main(){return write(!!7)}', b'write', b'expected bytes, got i64'),
                (13, b'fn f()->!{return ""}fn main(){return 1}', b'return ""', b'expected !, got bytes'),
            ):
                with self.subTest(version=version, source=code, profile=profile):
                    packet = encode_profile_source(code) if profile else code
                    result = run_native(self.frontend, packet)
                    self.assertEqual((result.returncode, result.stderr), (0, b""))
                    self.assertEqual(result.stdout[4], version)
                    error = self.reject(result.stdout, b"C0B-012")
                    location = f"input:1:{code.rindex(anchor) + 1}: error[C0B-012]: ".encode()
                    self.assertTrue(error.startswith(location + expected + b"; "), error)

    def check_legacy_brace_limit(self, profile):
        # Count the function as the first of 65 real opens. Neither kind
        # of line comment can add a brace or introduce a pre-/12 string.
        prefix = b'fn main(){' + b'if 1{' * 64
        trivia = b'  # }"{\n// { " }\n'
        forms = (b'arg_count()', b'-1', b'1&2', b'not 0', b'4>>1', b'3%2')
        for version, value in enumerate(forms, 6):
            with self.subTest(version=version, profile=profile):
                code = prefix + trivia + b'}' * 64 + b'return ' + value + b'}'
                packet = encode_profile_source(code) if profile else code
                result = run_native(self.frontend, packet)
                self.assertEqual((result.returncode, result.stderr), (0, b""))
                self.assertEqual(result.stdout[4], version)
                self.assertEqual(result.stdout[25], profile)
                self.image(result.stdout)
                for extra in (b'{}', b'""'):
                    edited = changed(result.stdout, 32 + len(prefix), extra)
                    error = self.reject(edited, b"C0B-006")
                    self.assertTrue(error.startswith(f"input:1:{len(prefix)+1}: ".encode()), error)

    def test_header_trivia_flags_and_wide_offsets(self):
        for profile in (0, 1):
            self.check_legacy_brace_limit(profile)
            trivia = b' // :i64 ) ->! {\r\n\t# bytes\n '
            arrow = b'->' + trivia + b'bytes'
            # Force both a high declaration ID and high source offsets.
            pad = b'fn pad(){' + b'byte_load(0)' * 80 + b'return 0}'
            source = (pad + b' ' * 65536 + b'fn f(u' + trivia + b':' + trivia + b'bytes'
                      + trivia + b',v:i64,w)' + arrow + trivia +
                      b'{return u}fn main()->i64{return write(f("",1,2))}')
            wire = self.wire(source, profile)
            header, nodes = decode_nqaf(wire)
            self.assertEqual([row[1] for row in nodes if row[0] == 40], [2, 3, 0])
            function = next(idx for idx, row in enumerate(nodes, 1) if row[:2] == (39, 2))
            self.assertGreater(function, 255)
            self.assertEqual(header["return_annotations"][function], (source.index(arrow), len(arrow)))
            self.execute(self.image(wire), 0)
            # A real opening above 65535, a close at exclusive end 262144
            # and a quoted escape must all survive the packed brace table.
            end = (b'fn main(){return probe(0)}fn probe(unsafe:i64)->i64{'
                   b'let s="\\\"}#//{"   unsafe\n{# safety: empty span } {\n'
                   b'byte_address(0,0)}return 0}')
            wide = end.rjust(262144, b' ')
            high = self.wire(wide, profile)
            self.execute(self.image(high), 0)
            offset = wide.index(b'unsafe\n')
            self.assertGreater(offset, 65535)
            error = self.reject(changed(high, 32 + offset - 3, b'if '), b"C0B-006")
            self.assertTrue(error.startswith(f"input:1:{offset+1}: ".encode()), error)
            # A comment never supplies a type. Bare CR and NUL cannot hide in trivia.
            for invalid in (b"\x00", b"\r", b"\x80"):
                self.reject(changed(wire, 32 + source.index(b"//") + 2, invalid), b"C0B-014")

    def test_reject_malformed_types_at_source(self):
        for prefix, bad, code in (
                (b"fn f(x:", b"!){return 0}", b"017"),
                (b"fn f(x:", b"bytes2){return 0}", b"017"),
                (b"fn f(x:", b"i640){return 0}", b"017"),
                (b"fn f(x:", b"){return 0}", b"017"),
                (b"fn f(x:bytes", b":i64){return 0}", b"017"),
                (b"fn f(x: // bytes\n", b"){return 0}", b"017"),
                (b"fn f(x)->", b"Bytes{return x}", b"016"),
                (b"fn f(x)->", b"i64x{return x}", b"016"),
                (b"fn f(x)->bytes", b"->{return x}", b"016")):
            source = prefix + bad + b"fn main(){return 0}"
            result = run_native(self.frontend, source)
            self.assertEqual((result.returncode, result.stdout), (1, b""), source)
            location = b"input:%d:%d: " % (prefix.count(b"\n") + 1, len(prefix) - prefix.rfind(b"\n"))
            self.assertTrue(result.stderr.startswith(location + b"error[C0P-" + code + b"]:"), result.stderr)
        for bad in (b"fn main(){return 5:i64}", b"fn main(){let x:bytes=1 return x}",
                    b"fn f(a,b,c,d,e,f,g:bytes){return 0}fn main(){return 1}",
                    b"fn f(:bytes){return 1}", b"fn f(x:bytes,){return 1}"):
            result = run_native(self.frontend, bad)
            self.assertEqual((result.returncode, result.stdout), (1, b""), bad)

    def test_corrupted_signature_records_and_spellings(self):
        wire = independent_wire(0)
        records = 32 + len(SOURCE)
        for node, offset, value in ((1, 1, 4), (2, 1, 1), (2, 1, 255), (2, 2, 1), (2, 3, 1),
                                    (2, 24, 1), (2, 28, 1), (3, 1, 2), (8, 1, 2), (9, 1, 3)):
            forged = changed(wire, records + (node - 1) * 32 + offset, bytes([value]))
            with self.assertRaises(ValueError):
                decode_nqaf(forged)
            self.reject(forged)
        for offset, replacement in ((1, b"\x03"), (33, b"\0"), (33, b"\x03"),
                                    (24, b"\xff" * 4), (28, b"\xff" * 4), (28, b"\x06")):
            self.reject(changed(wire, records + offset, replacement), b"C0B-014")
        for offset, bad in ((9, b","), (10, b"byteX"), (10, b"i64  "),
                            (15, b":"), (18, b" byte"), (18, b"i64  "), (18, b"bytesX")):
            self.reject(changed(wire, 32 + offset, bad))
        for version in (12, 13, 15):
            stale = changed(changed(wire, 4, bytes([version])), 24, bytes([version - 1]))
            self.reject(stale)
            with self.assertRaises(ValueError):
                decode_nqaf(stale)
        for damaged in (wire[:-1], wire + b"\0", changed(wire, 24, b"\x0c")):
            self.reject(damaged)

    def test_all_six_positions_and_single_evaluation(self):
        # Left-to-right effects expose both dropped and repeated evaluation.
        definitions = (b'fn show(s:bytes)->bytes{write(s)return s}'
                       b'fn number(s:bytes)->i64{return write(s)}'
                       b'fn join(a:bytes,b,c:bytes,d:i64,e:bytes,f)->bytes{'
                       b'write(a)write(c)if b+d+f==3{return e}return "?"}')
        args = [b'show("A")', b'number("B")', b'show("C")',
                b'number("D")', b'show("E")', b'number("F")']

        def program(values):
            return definitions + b'fn main(){return write(join(' + b','.join(values) + b'))}'

        for profile in (0, 1):
            self.execute(self.image(self.wire(program(args), profile)), 1, b"ABCDEFACE")
            for index in range(6):
                bad = args.copy()
                bad[index] = b'""' if index % 2 else b"0"
                bad[index] = b"\n  " + bad[index] + b"\n"
                error = self.reject(self.wire(program(bad), profile), b"C0B-012")
                expected = b"expected i64, got bytes" if index % 2 else b"expected bytes, got i64"
                self.assertTrue(error.startswith(b"input:2:3: error[C0B-012]: " + expected + b"; "), error)

    def test_returns_aliasing_shadowing_and_recursion(self):
        # The literal remains live after each recursive frame has returned.
        forward = (b'fn main(){let data=odd(5,"a\\0\\xFF")let saved=data '
                   b'data=even(0,"")write(data)return write(saved)}'
                   b'fn even(n:i64,v:bytes)->bytes{if n{return odd(n-1,v)}return v}'
                   b'fn odd(n,v:bytes)->bytes{return even(n-1,v)}')
        shadow = (b'fn main(){write("discard")return inspect(write("name"))}'
                  b'fn inspect(x:bytes){x="changed" return 7}'
                  b'fn write(x:bytes)->bytes{return x}')
        for profile in (0, 1):
            self.execute(self.image(self.wire(forward, profile)), 3, b"a\x00\xff")
            self.execute(self.image(self.wire(shadow, profile)), 7)
            # A different parameter and return type distinguish both directions
            # of user resolution from the intrinsic's bytes-to-i64 contract.
            custom = (b'fn main(){return take(write(7))}fn take(x:bytes){return 9}'
                      b'fn write(x:i64)->bytes{return "value"}')
            self.execute(self.image(self.wire(custom, profile)), 9)
            wrong = custom.replace(b'write(7)', b'write("7")')
            self.check_bad_argument(wrong, b'"7"', b"expected i64, got bytes", profile)
            bad = shadow.replace(b"write(x:bytes)", b"write(x:bytes,y:i64)")
            self.reject(self.wire(bad, profile), b"C0B-008")
            self.reject(self.wire(shadow.replace(b'x="changed"', b'x=1'), profile), b"C0B-012")
            self.reject(self.wire(b'fn f(s:bytes)->bytes{let s="" return s}fn main(){return 0}',
                                  profile))

    def check_bad_argument(self, source, operand, mismatch, profile):
        self.assertEqual(source.count(operand), 1)
        error = self.reject(self.wire(source, profile), b"C0B-012")
        location = b"input:1:%d: " % (source.index(operand) + 1)
        self.assertTrue(error.startswith(location + b"error[C0B-012]: " + mismatch + b"; "), error)

    def check_type_messages(self, profile):
        # A bottom local still has no assignable value. A byte-valued
        # return in a bottom function fails in type checking, before flow.
        stop = b'fn stop()->!{stop()}'
        invalid = self.reject(self.wire(b'fn main()->bytes{while 1{}}', profile), b"C0B-012")
        self.assertEqual(invalid, b"input:1:4: error[C0B-012]: expected i64 or ! for main, "
                                  b"got bytes; declare -> i64 or -> !\n")
        for source, expected in (
            (b'fn main()->bytes{return ""}', b"expected i64 or ! for main, got bytes"),
            (b'fn main()->i64{return "bad"}', b"expected i64, got bytes"),
            (b'fn main()->i64{return !""}', b"expected i64, got bytes"),
            (b'fn main()->i64{return 1+""}', b"expected i64, got bytes"),
            (b'fn main()->i64{if ""{return 1}return 0}', b"expected i64, got bytes"),
            (b'fn main()->i64{return write(1)}', b"expected bytes, got i64"),
            (b'fn main()->i64{let x=1 x="" return x}', b"expected i64, got bytes"),
            (b'fn main()->i64{let x="" x=1 return 0}', b"expected bytes, got i64"),
            (b'fn f()->bytes{return 1}fn main(){return 0}', b"expected bytes, got i64"),
            (b'fn f(b:bytes)->!{return b}fn main(){return 0}', b"expected !, got bytes"),
            (stop + b'fn main()->i64{let x=stop()x=1 return 0}', b"expected !, got i64"),
            (stop + b'fn main()->i64{let x=stop()x="" return 0}', b"expected !, got bytes"),
        ):
            with self.subTest(source=source, profile=profile):
                message = self.reject(self.wire(source, profile), b"C0B-012")
                self.assertIn(b"error[C0B-012]: " + expected + b"; ", message)
                self.assertRegex(message, rb"; [^\n]+\n\Z")

    def test_inhabited_results_and_divergent_paths(self):
        for profile in (0, 1):
            self.check_type_messages(profile)
        halt = b'fn halt()->!{halt()}'
        for code in (b'fn main()->bytes{return ""}',
                     b'fn f(x:bytes){return x}fn main(){return 0}',
                     b'fn f()->bytes{if 0{return 0}return ""}fn main(){return 1}',
                     b'fn y()->bytes{return "y"}fn main(){return !y()}',
                     b'fn y()->bytes{return "y"}fn main(){if y(){return 1}return 2}',
                     b'fn f(x:bytes)->!{return x}fn main(){return 1}',
                     b'fn f(x:bytes)->bytes{if 0{x=1}return x}fn main(){return 1}'):
            self.reject(self.wire(code), b"C0B-012")
        failure = self.reject(self.wire(b'fn f(x)->bytes{\nif x{return ""}\n}fn main(){return 0}'))
        self.assertEqual(failure, b'input:3:1: error[C0B-013]: function may reach its end '
                         b'without returning bytes\n')
        for profile in (0, 1):
            source = (halt + b'fn f(s:bytes,x)->bytes{if x{return halt()}return s}'
                      b'fn main(){return write(f("S",0))}')
            self.execute(self.image(self.wire(source, profile)), 1, b"S")
            before = (halt + b'fn f(s:bytes,n,v:bytes)->bytes{return v}'
                      b'fn main()->!{f("a",halt(),"b")}')
            self.execute(self.image(self.wire(before, profile)), 70, error=b"C0R-003")
            effects = (b'fn mark(x:bytes)->bytes{write(x)return x}' +
                       before.replace(b'"a",halt(),"b"', b'mark("A"),halt(),mark("B")'))
            self.execute(self.image(self.wire(effects, profile)), 70, b"A", b"C0R-003")
            self.check_bad_argument(before.replace(b'"b"', b"2"), b"2",
                                    b"expected bytes, got i64", profile)
            after = before.replace(b'"a",halt(),"b"', b'"a",1,halt()')
            self.execute(self.image(self.wire(after, profile)), 70, error=b"C0R-003")

    def test_unsafe_does_not_change_signature_types(self):
        header = b'fn f(data:bytes){unsafe {# safety: caller owns the byte arena\n'
        for operation in (b'byte_address(data,1)', b'byte_address(0,data)',
                          b'byte_store(0,data)', b'byte_load(data)', b'data=0'):
            source = header + operation + b'}return 0}fn main(){return 0}'
            self.reject(self.wire(source), b"C0B-012")
        outside = (b'fn f(data:bytes){byte_address(0,1)return write(data)}'
                   b'fn main(){return f("a")}')
        bad = run_native(self.frontend, outside)
        self.assertEqual((bad.returncode, bad.stdout), (1, b""))
        self.assertTrue(bad.stderr.startswith(b"input:1:18: error[C0S-001]:"))
        invalid = header.replace(b"# safety: caller owns the byte arena", b"# opaque")
        bad = run_native(self.frontend, invalid + b'byte_address(0,1)}return 0}fn main(){return 0}')
        self.assertEqual((bad.returncode, bad.stdout), (1, b""))
        self.assertIn(b"C0P-014", bad.stderr)

        # A typed name can spell 'unsafe'. It cannot authorize the body
        # of a condition, nor can a word in a line comment.
        head = b'fn f(unsafe:i64){' + b' ' * 32
        source = (head + b'unsafe\n{# safety: empty span\nbyte_address(0,0)}'
                  b'return 0}fn main(){return f(0)}')
        for profile in (0, 1):
            wire = self.wire(source, profile)
            self.image(wire)
            for before in (b'if ', b'while ', b'if 0#', b'while 0//'):
                with self.subTest(profile=profile, before=before):
                    at = len(head) - len(before)
                    edited = changed(source, at, before)
                    packet = encode_profile_source(edited) if profile else edited
                    parsed = run_native(self.frontend, packet)
                    self.assertEqual((parsed.returncode, parsed.stdout), (1, b""))
                    self.assertIn(b"error[C0S-001]", parsed.stderr)
                    error = self.reject(changed(wire, 32 + at, before), b"C0B-006")
                    self.assertTrue(error.startswith(f"input:1:{len(head)+1}: ".encode()), error)

    def test_inert_i64_annotations_preserve_machine_bytes(self):
        for profile in (0, 1):
            source = (b'fn gate(x:i64)->i64{return !!x}'
                      b'fn main()->i64{return gate(256)}')
            # Same source locations and /13 layout, only signature text changes.
            legacy = source.replace(b":i64", b" " * 4).replace(b"->i64", b" " * 5)
            result = run_native(self.frontend, encode_profile_source(legacy) if profile else legacy)
            self.assertEqual(result.stdout[:5], b"NQAF\x0d")
            image = self.image(self.wire(source, profile))
            self.assertEqual(hashlib.sha256(image).digest(), hashlib.sha256(self.image(result.stdout)).digest())
            self.execute(image, 1)

    def test_seeded_mixed_parameters(self):
        generator = random.Random(0x140B17)
        for case in range(12):
            # Each byte argument is distinguishable. Every i64 contributes to the exit status.
            mask = generator.randrange(1, 64)
            names = [bytes([97 + j]) for j in range(6)]
            params, payload, actions, integers = [], [], [], []
            output = b""
            total = 0
            for j, name in enumerate(names):
                if mask & (1 << j):
                    value = generator.randrange(256)
                    params.append(name + b":bytes")
                    payload.append(b'"\\x%02x"' % value)
                    actions.append(b"write(" + name + b")")
                    output += bytes([value])
                else:
                    value = generator.randrange(1, 31)
                    params.append(name + (b":i64" if case % 3 else b""))
                    payload.append(str(value).encode())
                    integers.append(name)
                    total += value
            source = (b'fn test(' + b','.join(params) + b')->i64{' + b' '.join(actions)
                      + b' return ' + b'+'.join([b'0', *integers]) + b'}fn main(){return test('
                      + b','.join(payload) + b')}')
            with self.subTest(source=source):
                self.execute(self.image(self.wire(source, case % 2)), total, output)

    def test_descriptor_register_abi_and_rx_lifetime(self):
        for profile in (0, 1):
            image = self.image(independent_wire(profile))
            # pick saves RDI, copies its parameter once, returns that handle in RAX.
            self.assertEqual(image[252:285], bytes.fromhex(
                "4889bd f8ffffff 488b85 f8ffffff 488985 f0ffffff "
                "488b85 f0ffffff 41ffcf c9 c3"))
            self.assertEqual(image[299:301], b"\x48\xb8")
            pointer = struct.unpack_from("<Q", image, 301)[0]
            self.assertEqual(pointer % 8, 0)
            phoff = struct.unpack_from("<Q", image, 32)[0]
            kind, flags, offset, address, _, size, mapped, _ = struct.unpack_from(
                "<II6Q", image, phoff + 56)
            self.assertEqual((kind, flags, offset, address, size), (1, 5, 65536, 0xa00000, mapped))
            self.assertGreaterEqual(pointer, address)
            self.assertLessEqual(pointer + 17, address + size)
            at = offset + pointer - address
            self.assertEqual(struct.unpack_from("<QQc", image, at), (pointer + 16, 1, b"Y"))
            # The caller reloads RDI, calls pick and saves the returned handle.
            self.assertEqual(image[339:347], bytes.fromhex("488bbd f8ffffff e8"))
            self.assertEqual(351 + struct.unpack_from("<i", image, 347)[0], 238)
            self.assertEqual(image[351:358], bytes.fromhex("488985 f8ffffff"))

    def test_same_width_wire_value_substitutions_fail_closed(self):
        # Keep graph shape, reachability, arity, source span width and header.
        # Replacing bytes with a decimal must not create an RX descriptor.
        for profile in (0, 1):
            wire = independent_wire(profile)
            forged = changed(changed(wire, 32 + 61, b"123"), 32 + len(SOURCE) + 6 * 32, b"\x05")
            self.reject(forged, b"C0B-012")
            # Two well-formed but incompatible signatures for the same body.
            altered = changed(changed(wire, 32 + 18, b"  i64"), 32 + len(SOURCE) + 1, b"\x03")
            self.reject(altered, b"C0B-012")
            # A name of equal width cannot inherit write's intrinsic resolution.
            self.reject(changed(wire, 32 + 50, b"other"), b"C0B-008")

    def check_bottom_guards(self, profile):
        prologue = bytes.fromhex("55 48 89 e5 48 81 ec 00 10 00 00 41 ff c7")
        caller = b'fn halt(s:bytes)->!{halt(s)}fn main(){byte_store(0,7)halt("label")}'
        startup = b'fn main()->!{byte_store(0,7)while 1{}}fn typed(s:bytes){return 0}'
        for source, column in ((caller, caller.rindex(b"halt") + 1), (startup, 4)):
            image = bytearray(self.image(self.wire(source, profile)))
            entry = image.index(prologue) + len(prologue)
            # Deliberately return from a declared bottom function in a test
            # image. Both a typed call and process startup must trap first.
            image[entry:entry + 5] = bytes.fromhex("41 ff cf c9 c3")
            self.execute(image, 70, error=f"input:1:{column}: error[C0R-011]:".encode())

    def check_runtime_messages(self, profile):
        # Frozen before packing runtime messages in the compiler source.
        # This program selects the argument, byte, call and shift handlers.
        source = (b'fn copy(x:i64,name:bytes)->i64{write(name)return x}'
                  b'fn main(){return copy(arg_copy(0,0,100),"Hi")<<2}')
        image = self.image(self.wire(source, profile))
        messages = {
            0x0C40: b'error[C0R-010]: shift count out of range; use 0..63\n',
            0x4100: b'error[C0R-001]: integer overflow or division by zero; check operands\n',
            0x41A0: b'input:1:1: error[C0R-002]: cannot ignore SIGPIPE; check kernel signal support\n',
            0x41F0: b'error[C0R-003]: function depth exceeds 64; reduce recursion\n',
            0x4300: b': error[C0R-008]: argument index out of bounds; check arg_count and index\n',
            0x4380: b': error[C0R-009]: argument exceeds destination capacity; provide room for NUL\n',
            0x4480: b'error[C0R-004]: byte range out of bounds; check offset and count\n',
            0x44D0: b'error[C0R-005]: input_read failed; check input descriptor\n',
            0x4520: b'error[C0R-006]: output_write failed; check output descriptor\n',
        }
        if profile:
            messages[0x4000] = b'input:1:1: error[C0R-007]: mmap failed; free memory and retry\n'
            messages[0x4080] = b'input:1:1: error[C0R-007]: munmap failed; check kernel mapping support\n'
        else:
            self.assertNotIn(b'error[C0R-007]', image)
        for offset, expected in messages.items():
            start = 65536 + offset
            self.assertEqual(image[start:start + len(expected)], expected)
        frozen = ("6b756f75e1ca3d628a219f9a6afee9af1c7607c15eb631cb8e6cb775f9a315ab",
                  "1bfd88ef85ad99625c6678d3f13538ca0a05a495eb5631be8749a82108c217dc")
        self.assertEqual(hashlib.sha256(image).hexdigest(), frozen[profile])

    def test_generation_signature_contract(self):
        for profile in (0, 1):
            self.check_runtime_messages(profile)
            self.check_bottom_guards(profile)
            self.assertEqual(self.wire(SOURCE, profile), independent_wire(profile))
            source = (b'fn main()->i64{byte_store(0,1) unsafe {# safety: owns byte zero\n'
                      b'byte_address(0,1)}return write(choose("A",2,"C",4,"E",byte_load(0)))}'
                      b'fn choose(a:bytes,b,c:bytes,d:i64,e:bytes,f:i64)->bytes{'
                      b'if f{a=e return a}return c}')
            self.execute(self.image(self.wire(source, profile)), 1, b"E")
            bad = self.reject(self.wire(source.replace(b',4,"E"', b',4,5'), profile), b"C0B-012")
            self.assertIn(b"expected bytes, got i64; ", bad)
            self.reject(self.wire(b'fn f()->bytes{return 1}fn main(){return 0}', profile),
                        b"C0B-012")
            self.reject(changed(independent_wire(profile), 32 + len(SOURCE) + 33, b"\x03"))
            prefix = b'fn stop()->!{stop()}fn pair(x:bytes,y:i64)->bytes{return x}'
            program = prefix + b'fn main()->!{pair(stop(),1)}'
            self.execute(self.image(self.wire(program, profile)), 70, error=b"C0R-003")
            wrong = program.replace(b'stop(),1', b'stop(),"x"')
            self.check_bad_argument(wrong, b'"x"', b"expected i64, got bytes", profile)


if __name__ == "__main__":
    unittest.main()
