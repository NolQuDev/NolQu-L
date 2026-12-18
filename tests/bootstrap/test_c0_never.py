"""Bottom contracts must not create an inhabited result or bypass validation.

The minimal wire is packed independently. Its expected finite runtime result
is the existing recursion-depth diagnostic, not an infinite-loop timeout.
"""
from pathlib import Path
import random
import resource
import signal
import struct
import tempfile
import unittest

from c031_support import candidate_binary, run_native, encode_profile_source, decode_nqaf

ROOT = Path(__file__).resolve().parents[2]
STAGE = ROOT / 'bootstrap/compiler/c0/x86_64-linux'


def recursive_bottom_wire(profile=0):
    source = b'fn halt()->!{halt()}fn main(){halt()}'
    main = source.index(b'main')
    second_call = source.index(b'halt()', main)
    # kind, flags, anchor, length, left, right, next, return span, return length
    rows = [
        (39, 1, 3, 4, 0, 0, 3, 9, 3),
        (42, 0, 13, 4, 0, 0, 0, 0, 0),
        (44, 0, 13, 4, 2, 0, 4, 0, 0),
        (41, 0, 19, 1, 0, 0, 5, 0, 0),
        (39, 0, main, 4, 0, 0, 7, 0, 0),
        (42, 0, second_call, 4, 0, 0, 0, 0, 0),
        (44, 0, second_call, 4, 6, 0, 8, 0, 0),
        (41, 0, len(source)-1, 1, 0, 0, 0, 0, 0),
        (33, 0, 0, 2, 1, 0, 0, 0, 0),
    ]
    header = struct.pack('<4sBBHIIIIBBHI', b'NQAF', 13, 32, 0,
                         len(source), 9, 9, 23, 12, profile, 0, 0)
    return header + source + b''.join(
        struct.pack('<BBHIIIIIII', k, f, 0, off, size, l, r, n, a, z)
        for k, f, off, size, l, r, n, a, z in rows)


class NeverTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.backend = candidate_binary('C0_BACKEND', STAGE/'c0-backend.seed')
        cls.frontend = candidate_binary('C0_FRONTEND', STAGE/'c0-frontend.seed')

    def source_wire(self, source, profile=0):
        result=run_native(self.frontend,source if profile==0 else encode_profile_source(source))
        self.assertEqual((result.returncode,result.stderr),(0,b''))
        self.assertEqual(result.stdout[:5],b'NQAF\x0d')
        return result.stdout

    def compile(self,source,profile=0):
        result=run_native(self.backend,self.source_wire(source,profile))
        self.assertEqual((result.returncode,result.stderr),(0,b''))
        self.assertTrue(result.stdout.startswith(b'\x7fELF'))
        return result.stdout

    def execute(self,binary,**kwargs):
        with tempfile.TemporaryDirectory(prefix='nb-guest-') as name:
            elf=Path(name)/'program';elf.write_bytes(binary);elf.chmod(0o700)
            return run_native(elf,**kwargs)

    def reject(self,source,code=b'C0B-013',profile=0):
        result=run_native(self.backend,self.source_wire(source,profile))
        self.assertEqual((result.returncode,result.stdout),(1,b''))
        self.assertIn(b'error['+code+b']:',result.stderr)
        self.assertRegex(result.stderr,rb'^input:[0-9]+:[0-9]+: error\[C0B-')
        return result

    def depth_fault(self,source,profile=0,stdout=b''):
        result=self.execute(self.compile(source,profile))
        self.assertEqual((result.returncode,result.stdout),(70,stdout))
        self.assertIn(b'error[C0R-003]:',result.stderr)
        return result

    def check_loads(self, image, split, entry):
        # ELF offsets differ from virtual addresses above the omitted gap.
        self.assertEqual(image[:7], b'\x7fELF\x02\x01\x01')
        self.assertEqual(struct.unpack_from('<HHIQQ', image, 16),
                         (2, 62, 1, entry, split - 168))
        self.assertEqual(struct.unpack_from('<HHH', image, 52), (64, 56, 3))
        self.assertEqual(image[64:176], bytes(112))
        tail = len(image) - split
        self.assertTrue(0x4000 <= tail <= 0x200000)
        headers = list(struct.iter_unpack('<II6Q', image[split-168:split]))
        self.assertEqual(headers, [
            (1, 5, 0, 0x400000, 0x400000, split, split, 4096),
            (1, 5, split, 0xa00000, 0xa00000, tail, tail, 4096),
            (0x6474e551, 6, 0, 0, 0, 0, 0, 16)])
        return image[split:]

    def check_compact_elf(self, profile):
        source = b'fn main(){return !0}'
        small = self.compile(source, profile)
        self.check_loads(small, 65536, 0x4000b0)
        self.assertEqual(len(small), 83520)
        wire = self.source_wire(source, profile)
        with Path(__file__).open('rb') as readonly:
            failed = run_native(self.backend, wire, stdout=readonly)
        self.assertEqual(failed.returncode, 74)
        self.assertTrue(failed.stderr)

        def limit_output():
            signal.signal(signal.SIGXFSZ, signal.SIG_IGN)
            resource.setrlimit(resource.RLIMIT_FSIZE, (65536, 65536))

        # Only the child is capped. A complete prefix must not mask a
        # failed second write, even when stdout is a regular file.
        with tempfile.TemporaryFile() as output:
            failed = run_native(self.backend, wire, stdout=output, preexec_fn=limit_output)
            self.assertEqual(failed.returncode, 74)
            self.assertTrue(failed.stderr)
            output.seek(0)
            self.assertEqual(output.read(), small[:65536])
        # Both p_filesz and p_memsz of the second load need their high byte.
        payload = b'0123456789abcdef' * 4096 + b'Z'
        large = self.compile(b'fn main(){return !write("' + payload + b'")}', profile)
        tail = self.check_loads(large, 65536, 0x4000b0)
        self.assertTrue(tail.endswith(payload))
        run = self.execute(large)
        self.assertEqual((run.returncode, run.stdout, run.stderr), (0, payload, b''))
        argv = self.compile(b'fn main(){return !arg_count()}', profile)
        self.check_loads(argv, 65536, 0xa00800)
        run = self.execute(argv)
        self.assertEqual((run.returncode, run.stdout, run.stderr), (0, b'', b''))
        # A mapped arena enters the second segment. Read static bytes from
        # that segment after explicit machine access and an ordinary call.
        app = (b'fn flag(x){return !x}fn main(){byte_store(0,7)'
               b'unsafe {# safety: this function owns byte zero\n'
               b'byte_address(0,1)}write("Z")return flag(byte_load(0))}')
        mixed = self.compile(app, profile)
        self.check_loads(mixed, 65536, 0xa00240)
        run = self.execute(mixed)
        self.assertEqual((run.returncode, run.stdout, run.stderr), (0, b'Z', b''))

    def check_header_boundary(self, profile):
        # Fixed prologue/body/return = 332. The three assignments below
        # cost 87, 31 and 28 bytes. The final RET must survive an exact fit.
        for end, adds, ones, copies, split in (
                (65367, 744, 9, 1, 65536), (65368, 744, 0, 11, 65536),
                (65369, 739, 24, 0, 131072)):
            with self.subTest(code_end=end, profile=profile):
                source = (b'fn main(){let x=0 ' + b'x=x+1 ' * adds +
                          b'x=1 ' * ones + b'x=x ' * copies + b'return !x}')
                image = self.compile(source, profile)
                self.check_loads(image, split, 0x4000b0)
                self.assertEqual(image[end-5:end], bytes.fromhex('41ffcfc9c3'))
                self.assertFalse(any(image[end:split-168]))
                run = self.execute(image)
                self.assertEqual((run.returncode, run.stdout, run.stderr), (0, b'', b''))

    def check_shift_faults_with_bang(self,profile):
        suffix=b'error[C0R-010]: shift count out of range; use 0..63\n'
        sources=[b'fn main(){return !(1<<64)}',
                 b'fn idle()->!{idle()}fn main(){return !(1>>(-1))}',
                 b'fn main(){byte_store(0,7)return !(1<<64)}']
        for source in sources:
            with self.subTest(shift_fault_source=source,profile=profile):
                image=self.compile(source,profile)
                operator=b'<<' if b'<<' in source else b'>>'
                prefix=b'input:1:'+str(source.index(operator)+1).encode()+b': '
                result=self.execute(image)
                self.assertEqual((result.returncode,result.stdout,result.stderr),
                                 (70,b'',prefix+suffix))
                entry = 0xa00240 if b'byte_store' in source else 0x4000b0
                runtime = self.check_loads(image, 65536, entry)
                self.assertEqual(runtime[0xc40:0xc40+len(suffix)],suffix)
                with Path(__file__).open('rb') as readonly:
                    failed=self.execute(image,stderr=readonly)
                self.assertEqual((failed.returncode,failed.stdout),(74,b''))

    def test_independent_recursive_bottom_has_no_normal_result(self):
        for profile in (0, 1):
            with self.subTest(profile=profile):
                wire=recursive_bottom_wire(profile)
                decoded,nodes=decode_nqaf(wire)
                self.assertEqual((decoded['version'],decoded['runtime_profile']),(13,profile))
                self.assertEqual(decoded['return_annotations'],{1:(9,3)})
                self.assertEqual(nodes[0][1],1)
                compiled = run_native(self.backend, wire)
                self.assertEqual((compiled.returncode, compiled.stderr), (0, b''))
                self.assertTrue(compiled.stdout.startswith(b'\x7fELF'))
                with tempfile.TemporaryDirectory(prefix='nb-guest-') as name:
                    elf=Path(name)/'program';elf.write_bytes(compiled.stdout);elf.chmod(0o700)
                    outcome=run_native(elf)
                self.assertEqual((outcome.returncode,outcome.stdout),(70,b''))
                self.assertRegex(outcome.stderr,rb'^input:1:14: error\[C0R-003\]:')

    def test_logical_bang_truth_precedence_and_inequality(self):
        for expression,want in [(b'!0',1),(b'!2',0),(b'!!7',1),(b'!!0',0),
                                (b'!2==1',0),(b'!(2==1)',1),(b'!(-1)',0),
                                (b'!(-9223372036854775807-1)',0),
                                (b'!0!=0',1),(b'~!0',254)]:
            for profile in (0,1):
                with self.subTest(expression=expression,profile=profile):
                    run=self.execute(self.compile(b'fn main(){return '+expression+b'}',profile))
                    self.assertEqual((run.returncode,run.stdout,run.stderr),(want,b'',b''))
        for profile in (0,1):self.check_shift_faults_with_bang(profile)

    def test_forward_mutual_calls_and_mixed_return_branch(self):
        for profile in (0,1):
            self.depth_fault(b'fn main(){first()}fn first()->!{second()}fn second()->!{first()}',profile)
            source=(b'fn halt()->!{halt()}fn choose(x){if x{return 7}else{halt()}}'
                    b'fn main(){return choose(1)}')
            result=self.execute(self.compile(source,profile))
            self.assertEqual((result.returncode,result.stdout,result.stderr),(7,b'',b''))

    def test_bang_not_metamorphic_defined_i64(self):
        # Independent integer wants; shifts use explicit two's-complement
        # wrapping and division truncates toward zero. No overflow/UB oracle.
        minimum,maximum=-(1<<63),(1<<63)-1
        cases=[(b'0',0),(b'1',1),(b'-1',-1),
               (str(minimum).encode(),minimum),(str(maximum).encode(),maximum),
               (b'2<<63',0),(b'(-1)>>63',-1),
               (b'7^7',0),(b'0 and 7',0),(b'0 or -1',1),
               (b'(-9223372036854775807-1)&9223372036854775807',0),
               (b'(-9223372036854775807-1)%2',0)]
        generator=random.Random(0x4e5140)
        leaves=[minimum,maximum,-257,-2,-1,0,1,2,257]
        for index in range(20):
            a,b=generator.choice(leaves),generator.choice(leaves)
            operation=index%9
            if operation==0:expression=f'({a})-({a})';value=0
            elif operation==1:expression=f'({a})==({b})';value=int(a==b)
            elif operation==2:expression=f'({a})!=({b})';value=int(a!=b)
            elif operation==3:expression=f'({a})&({b})';value=a&b
            elif operation==4:expression=f'({a})|({b})';value=a|b
            elif operation==5:expression=f'({a})^({b})';value=a^b
            elif operation in (6,7):
                count=generator.choice((0,1,31,32,63))
                if operation==6:expression=f'({a})>>{count}';value=a>>count
                else:
                    expression=f'({a})<<{count}'
                    value=((a<<count)+(1<<63))%(1<<64)-(1<<63)
            else:
                if b==0 or (a==minimum and b==-1):b=2
                expression=f'({a})/({b})'
                value=(abs(a)//abs(b))*(-1 if (a<0)!=(b<0) else 1)
            cases.append((expression.encode(),value))
        for expression,value in cases:
            want=int(value==0)
            for operator in (b'!',b'not '):
                source=(b'fn halt()->!{halt()}'
                        b'fn tap(v){byte_store(7,byte_load(7)+1)return v}'
                        b'fn main(){let got='+operator+b'(tap('+expression+b'))'
                        b' if got!='+str(want).encode()+b'{return 91}'
                        b' if byte_load(7)!=1{return 92}return got}')
                for profile in (0,1):
                    with self.subTest(expression=expression,operator=operator,profile=profile):
                        result=self.execute(self.compile(source,profile))
                        self.assertEqual((result.returncode,result.stdout,result.stderr),
                                         (want,b'',b''))

    def test_reject_returning_and_fallthrough_bodies(self):
        bodies=[b'',b'return 1',b'let n=1',b'while 0{}',b'while x{}',
                b'if x{halt()}',b'if x{halt()}else{return 7}',
                b'halt()return 1',b'back()',b'if x{back()}else{halt()}']
        for body in bodies:
            for profile in (0,1):
                with self.subTest(body=body,profile=profile):
                    source=(b'fn back(){return 3}fn halt()->!{halt()}'
                            b'fn wrong(x)->!{'+body+b'}fn main(){return 0}')
                    self.reject(source,profile=profile)
        self.reject(b'fn main()->!{}')
        for profile in (0, 1):
            self.check_return_diagnostic_for_signature(profile)

    def check_return_diagnostic_for_signature(self, profile):
        ordinary = (b"fn choose(x) {\n    if !x { return 7 }\n}\n"
                    b"fn main() { return choose(0) }\n")
        result = self.reject(ordinary, profile=profile)
        self.assertEqual(result.stderr,
                         b"input:3:1: error[C0B-013]: function may reach its end "
                         b"without returning an i64\n")

        bottom = b"fn stop() -> ! {\n    return 7\n}\nfn main() { return 0 }\n"
        result = self.reject(bottom, profile=profile)
        self.assertEqual(result.stderr,
                         b"input:2:5: error[C0B-013]: return expression has type i64 "
                         b"in a -> ! function\n")

        fallthrough = (b"fn stop(x) -> ! {\n    if !x { stop(0) }\n}\n"
                       b"fn main() { return 0 }\n")
        result = self.reject(fallthrough, profile=profile)
        self.assertEqual(result.stderr,
                         b"input:3:1: error[C0B-013]: a -> ! function may reach "
                         b"its closing brace\n")

    def test_strict_bottom_composition(self):
        for expression in [b'halt()+1',b'1+halt()',b'-halt()',b'~halt()',
                           b'not halt()',b'!!halt()',b'write(halt())',b'f(1,halt())']:
            for profile in (0,1):
                self.depth_fault(b'fn halt()->!{halt()}fn f(a,b){return a+b}'
                                 b'fn main(){return '+expression+b'}',profile)

    def test_short_circuit_bottom_rhs(self):
        for expression,want in [(b'0 and halt()',0),(b'1 or halt()',1),
                                (b'1 and halt()',None),(b'0 or halt()',None)]:
            for profile in (0,1):
                source=b'fn halt()->!{halt()}fn main(){return '+expression+b'}'
                if want is None:self.depth_fault(source,profile)
                else:
                    run=self.execute(self.compile(source,profile))
                    self.assertEqual((run.returncode,run.stdout,run.stderr),(want,b'',b''))

    def test_flow_summaries_include_conditional_divergence(self):
        # Compile the actual validation/flow prefix as a test-only observer.
        # It prints N/R/D after each function and never enters codegen. No
        # modified analyzer is installed or used as a canonical compiler stage.
        source=(ROOT/'bootstrap/compiler/c0/backend.nql').read_text()
        marker='    # /13 post-type flow:'
        end='    # Postorder live-value stack:'
        self.assertEqual(source.count(marker),1)
        self.assertEqual(source.count(end),1)
        first=source.index(marker);last=source.index(end,first)
        flow=source[first:last]
        tail='        pos = pos + 1\n    }\n\n'
        self.assertTrue(flow.endswith(tail))
        flow=flow[:-len(tail)]+('        output_write(6815744, 3 * (kind == 41))\n'+tail)
        observed_source=source[:first]+flow+'    return ok == 0\n}\n'
        b0=candidate_binary('B0_COMPILER',ROOT/'bootstrap/compiler/b0/x86_64-linux/b0.seed')
        returns = (0, 1, 0)
        diverges = (0, 0, 1)
        returns_or_diverges = (0, 1, 1)
        cases = [
            (b'return x and halt()', returns_or_diverges),
            (b'return x or halt()', returns_or_diverges),
            (b'return 1+(x and halt())', returns_or_diverges),
            (b'return f(x or halt())', returns_or_diverges),
            (b'let v=x and halt() return 0', returns_or_diverges),
            (b'let v=1 v=x or halt() return v', returns_or_diverges),
            (b'if x and halt(){return 1}else{return 2}', returns_or_diverges),
            (b'if !0{return 1}else{halt()}', returns),
            (b'if !1{halt()}return 7', returns),
            (b'if !1{return 7}else{halt()}', diverges),
            (b'if !0{halt()}else{return 7}', diverges),
            (b'if halt(){return 7}else{return 9}', diverges),
            (b'if x{halt()}return 7', returns_or_diverges),
            (b'while !1{halt()}return 7', returns),
            (b'while not (256){return 7}halt()', diverges),
            (b'while !!0{}return 7', returns),
            (b'while !1{if x{halt()}else{return 3}}return 7', returns),
            (b'while !0{while !256{halt()}return 7}', returns),
            (b'while x{halt()}return 7', returns_or_diverges),
            (b'while x and halt(){return 1}return 7', returns_or_diverges),
            (b'while halt(){return 7}return 9', diverges),
            (b'return x and 1', returns),
            (b'return f(x)', returns),
        ]
        with tempfile.TemporaryDirectory(prefix='nb-flow-audit-') as directory:
            text=Path(directory)/'observer.nql';text.write_text(observed_source)
            observer=Path(directory)/'observer'
            built=run_native(b0,args=('--compiler-profile',str(text),'-o',str(observer)))
            self.assertEqual((built.returncode,built.stdout,built.stderr),(0,b'',b''))
            for body, choose_flow in cases:
                program=(b'fn halt()->!{halt()}fn f(v){return v}'
                         b'fn choose(x){'+body+b'}fn main(){return 0}')
                want = bytes((*diverges, *returns, *choose_flow, *returns))
                for profile in (0,1):
                    with self.subTest(body=body,profile=profile):
                        result=run_native(observer,self.source_wire(program,profile))
                        self.assertEqual((result.returncode,result.stdout,result.stderr),(0,want,b''))

    def test_argument_effect_order(self):
        source=(b'fn halt()->!{halt()}fn f(a,b,c){write("C")return 0}'
                b'fn main(){return f(write("A"),halt(),write("B"))}')
        for profile in (0,1):self.depth_fault(source,profile,stdout=b'A')

    def test_bottom_local_inference_and_assignment(self):
        bodies=[b'let n=halt()return n',b'let n=halt()let copy=n return copy',
                b'let n=1 n=halt()return n',b'let n="x" n=halt()return 0']
        for body in bodies:
            for profile in (0,1):self.depth_fault(b'fn halt()->!{halt()}fn main(){'+body+b'}',profile)
        self.reject(b'fn halt()->!{halt()}fn main(){let n=halt()n=1 return 0}',b'C0B-012')

    def test_unreachable_type_name_arity_and_permission_checks(self):
        bodies=[b'return halt()+"bad"',b'return f(halt(),"bad")',
                b'let n=1 n="bad" return halt()',b'return !"bad"']
        for body in bodies:
            for profile in (0,1):
                self.reject(b'fn halt()->!{halt()}fn f(a,b){return a+b}fn main(){'+body+b'}',b'C0B-012',profile)
        self.reject(b'fn halt()->!{halt()}fn main(){halt()return missing}',b'C0B-003')
        self.reject(b'fn halt()->!{halt()}fn f(a){return a}fn main(){return f(halt(),1)}',b'C0B-008')
        for profile in (0, 1):
            self.reject(b'fn main(){if !0{return 7}else{return missing}}', b'C0B-003', profile)
            self.reject(b'fn main(){if !1{return !"bad"}else{return 7}}', b'C0B-012', profile)
            self.reject(b'fn f(x){return x}fn main(){if !1{return f()}else{return 7}}',
                        b'C0B-008', profile)
            source = b'fn main(){if !1{return syscall6(39,0)}else{return 7}}'
            result = run_native(self.frontend, encode_profile_source(source) if profile else source)
            self.assertEqual((result.returncode, result.stdout), (1, b''))
            self.assertIn(b'error[C0S-001]:', result.stderr)
            self.reject(b'fn bad()->!{if !0{bad()}else{return 3}}fn main(){return 0}',
                        b'C0B-013', profile)
        self.reject(b'fn halt()->!{halt()}fn main(){halt()return syscall0(39)}',b'C0B-008')
        # syscall6 is the implemented raw API; syscall0 is just an unknown name.
        source=b'fn halt()->!{halt()}fn main(){halt()return syscall6(39,0)}'
        result=run_native(self.frontend,source)
        self.assertEqual((result.returncode,result.stdout),(1,b''))
        self.assertIn(b'error[C0S-001]:',result.stderr)

    def test_literal_loop_proof_and_ordinary_never_identifier(self):
        # Inspect successful literal-loop compilation without running forever.
        for profile in (0,1):
            for condition in [b'1',b'256',b'9223372036854775807']:
                elf=self.compile(b'fn idle()->!{while '+condition+b'{}}fn main(){return 0}',profile)
                self.assertTrue(elf.startswith(b'\x7fELF'))
            source=b'fn Never(){return 7}fn idle()->!{while 1{}}fn main(){return Never()}'
            run=self.execute(self.compile(source,profile))
            self.assertEqual((run.returncode,run.stdout,run.stderr),(7,b'',b''))
            # A high byte alone must count as nonzero, even under repeated NOT.
            for condition in (b'!' * 257 + b'(0)', b'!' * 256 + b'9223372036854775807',
                              b'!!72057594037927936'):
                with self.subTest(condition=condition, profile=profile):
                    self.compile(b'fn idle()->!{while ' + condition + b'{}}fn main(){return 7}', profile)
            for condition in (b'!!0', b'not 256', b'!x', b'!value()', b'!(1-1)',
                              b'!(1!=1)', b'!(1-0)', b'!(1 or 0)'):
                with self.subTest(condition=condition, profile=profile):
                    source = (b'fn value(){return 0}\nfn idle(x)->!{while ' + condition +
                              b'{}\n}\nfn main(){return 7}')
                    rejected = self.reject(source, profile=profile)
                    self.assertTrue(rejected.stderr.startswith(b'input:3:1: error[C0B-013]:'))
            siblings = (b'fn idle(x)->!{\nif x{while !0{}}else{while !1{}}\n}\n'
                        b'fn main(){return 7}')
            rejected = self.reject(siblings, profile=profile)
            self.assertTrue(rejected.stderr.startswith(b'input:3:1: error[C0B-013]:'))
            self.reject(b'fn idle()->!{while !0{return 7}}fn main(){return 0}', profile=profile)
            self.reject(b'fn idle()->!{while !0{}return missing}fn main(){return 0}',
                        b'C0B-003', profile)

    def check_negated_literal_loop(self, profile):
        # A finite body witnesses the true edge and its effect exactly once.
        source = (b'fn idle()->!{while !0{}}'
                  b'fn main(){while not (!256){write("Y")return 23}}')
        result = self.execute(self.compile(source, profile))
        self.assertEqual((result.returncode, result.stdout, result.stderr), (23, b'Y', b''))
        false_loop = b'fn main(){while !256{write("N")return 23}return 7}'
        result = self.execute(self.compile(false_loop, profile))
        self.assertEqual((result.returncode, result.stdout, result.stderr), (7, b'', b''))
        # The later call is reached. A return in the skipped loop cannot mask it.
        source = (b'fn halt()->!{halt()}fn main(){while !256{write("N")return 19}'
                  b'write("D")halt()}')
        self.depth_fault(source, profile, stdout=b'D')
        # Return annotations and name resolution still cover skipped source.
        self.reject(b'fn bad()->!{while !1{return 7}bad()}fn main(){return 0}',
                    b'C0B-013', profile)
        self.reject(b'fn main(){while !1{return missing}return 7}', b'C0B-003', profile)
        self.reject(b'fn idle()->!{while !256{}}fn main(){return 0}', profile=profile)
        # A binary node must clear the zero tag left by its right operand.
        compound = b'fn idle()->!{\nwhile !(1-0){}\n}\nfn main(){return 7}'
        rejected = self.reject(compound, profile=profile)
        self.assertTrue(rejected.stderr.startswith(b'input:3:1: error[C0B-013]:'))

    def test_wire_flags_spans_and_stale_versions(self):
        original=recursive_bottom_wire()
        first=32+struct.unpack_from('<I',original,8)[0]
        changes=[(first+1,1,2),(first+24,4,0),(first+28,4,0),
                 (first+24,4,0xffffffff),(first+28,4,0xffffffff),
                 (first+32+24,4,9),(first+2,1,1)]
        for offset,width,value in changes:
            wire=bytearray(original);wire[offset:offset+width]=value.to_bytes(width,'little')
            result=run_native(self.backend,wire)
            self.assertEqual((result.returncode,result.stdout),(1,b''))
            self.assertRegex(result.stderr,rb'^input:[0-9]+:[0-9]+: error\[C0B-(002|013)\]:')
        wire=bytearray(original);wire[4]=12;wire[24]=11
        result=run_native(self.backend,wire)
        self.assertEqual((result.returncode,result.stdout),(1,b''))
        self.assertIn(b'[C0B-002]',result.stderr)

    def test_comment_and_quoted_headers_cannot_supply_a_contract(self):
        # Independently supplied graph must not split the identifier fnmain
        # into a nonexistent fn keyword plus a main declaration.
        source=b'fnmain()->!{main()}'
        records=[(39,1,2,4,0,0,3,8,3),(42,0,12,4,0,0,0,0,0),
                 (44,0,12,4,2,0,4,0,0),(41,0,18,1,0,0,0,0,0),
                 (33,0,0,2,1,0,0,0,0)]
        for profile in (0,1):
            header=struct.pack('<4sBBHIIIIBBHI',b'NQAF',13,32,0,len(source),5,5,12,12,profile,0,0)
            wire=header+source+b''.join(struct.pack('<BBHIIIIIII',k,f,0,o,z,l,r,n,a,b)
                for k,f,o,z,l,r,n,a,b in records)
            rejected=run_native(self.backend,wire)
            self.assertEqual(rejected.returncode,1,rejected.stderr)
            self.assertEqual(rejected.stdout,b'')
            self.assertIn(b'error[C0B-013]:',rejected.stderr)
            # A source-owned header follows the lexer's CRLF rule too. Keep
            # offsets unchanged while replacing its valid separator with CR.
            wire=bytearray(self.source_wire(b'fn main()->!{main()}',profile))
            wire[32+2]=13
            rejected=run_native(self.backend,wire)
            self.assertEqual(rejected.returncode,1,rejected.stderr)
            self.assertEqual(rejected.stdout,b'')
            self.assertIn(b'error[C0B-013]: invalid bottom contract; '
                          b'verify signature and nonreturning paths\n', rejected.stderr)
            for comment in (b'#',b'//'):
                for comment_source in (b'fn'+comment+b' bad X\nmain()->!{main()}',
                                       b'fn main()->'+comment+b' bad X\n!{main()}'):
                    # CRLF is a lexical rule even inside a consumed comment.
                    bad=comment_source.replace(b' X',b'\rX',1)
                    front=run_native(self.frontend,bad if profile==0 else encode_profile_source(bad))
                    self.assertEqual((front.returncode,front.stdout),(1,b''))
                    self.assertIn(b'error[C0P-001]:',front.stderr)
                    wire=bytearray(self.source_wire(comment_source,profile))
                    wire[32+comment_source.index(b' X')]=13
                    rejected=run_native(self.backend,wire)
                    with self.subTest(comment_source=comment_source,profile=profile):
                        self.assertEqual(rejected.returncode,1,rejected.stderr)
                        self.assertEqual(rejected.stdout,b'')
                        self.assertIn(b'error[C0B-013]:',rejected.stderr)
                    self.depth_fault(comment_source.replace(b'\n',b'\r\n'),profile)
                    for value in (0,128,255):
                        bad=comment_source.replace(b' X',bytes([value])+b'X',1)
                        front=run_native(self.frontend,bad if profile==0 else encode_profile_source(bad))
                        self.assertEqual((front.returncode,front.stdout),(1,b''))
                        self.assertIn(b'error[C0P-001]:',front.stderr)
                        wire=bytearray(self.source_wire(comment_source,profile))
                        wire[32+comment_source.index(b' X')]=value
                        rejected=run_native(self.backend,wire)
                        with self.subTest(comment_byte=value,comment_source=comment_source,profile=profile):
                            self.assertEqual(rejected.returncode,1,rejected.stderr)
                            self.assertEqual(rejected.stdout,b'')
                            self.assertRegex(rejected.stderr,rb'^input:[0-9]+:[0-9]+: error\[C0B-013\]:')
                    # Existing comment rules allow nonzero ASCII control/DEL
                    # bytes; the new check must not invent a printable-only rule.
                    for value in (1,127):
                        self.depth_fault(comment_source.replace(b' X',bytes([value])+b'X',1),profile)
            for separator in (b' ',b'\t',b'\r\n',b'# comment\n',b'// comment\n'):
                self.depth_fault(b'fn'+separator+b'main()->!{main()}',profile)
        # Missing real fn after a comment must reject before the backward
        # cursor crosses zero. Long prefixes expose split-u32 cursor wrapping.
        for comment in (b'#',b'//'):
            for padding in (0,297,1021):
                for newline in (b'\n',b'\r\n'):
                    prefix=comment+b'fn'+b' '*padding+newline
                    source=prefix+b'main()->!{main()}'
                    off=len(prefix)
                    rows=[(39,1,off,4,0,0,3,off+6,3),
                          (42,0,off+10,4,0,0,0,0,0),
                          (44,0,off+10,4,2,0,4,0,0),
                          (41,0,off+16,1,0,0,0,0,0),
                          (33,0,len(comment),2,1,0,0,0,0)]
                    for profile in (0,1):
                        header=struct.pack('<4sBBHIIIIBBHI',b'NQAF',13,32,0,len(source),5,5,12,12,profile,0,0)
                        wire=header+source+b''.join(struct.pack('<BBHIIIIIII',k,f,0,o,z,l,r,n,a,b)
                            for k,f,o,z,l,r,n,a,b in rows)
                        with self.subTest(missing_fn_prefix=len(prefix),comment=comment,newline=newline,profile=profile):
                            rejected=run_native(self.backend,wire,timeout=2)
                            self.assertEqual(rejected.returncode,1,rejected.stderr)
                            self.assertEqual(rejected.stdout,b'')
                            self.assertRegex(rejected.stderr,rb'^input:2:1: error\[C0B-013\]:')
                        if padding==1021:
                            self.depth_fault(prefix+b'fn main()->!{main()}',profile)
        original=recursive_bottom_wire();size=struct.unpack_from('<I',original,8)[0]
        src=original[32:32+size];records=original[32+size:]
        for prefix,name,annotation in [(b'#fn halt()->!{halt()}\n',4,10),
                                       (b'"fn halt()->!{halt()}"\n',4,10)]:
            self.assertEqual(prefix[name:name+4],b'halt')
            self.assertEqual(prefix[annotation:annotation+3],b'->!')
            wire=bytearray(original[:32]+prefix+src+records)
            struct.pack_into('<I',wire,8,size+len(prefix))
            base=32+size+len(prefix)
            for node in range(9):
                offset=base+node*32
                struct.pack_into('<I',wire,offset+4,struct.unpack_from('<I',wire,offset+4)[0]+len(prefix))
            struct.pack_into('<I',wire,base+4,name)
            struct.pack_into('<I',wire,base+24,annotation)
            result=run_native(self.backend,wire)
            self.assertEqual((result.returncode,result.stdout),(1,b''))
            self.assertIn(b'[C0B-013]',result.stderr)

    def test_returning_target_faults_before_reading_a_result(self):
        prologue=b'\x55\x48\x89\xe5\x48\x81\xec\x00\x10\x00\x00\x41\xff\xc7'
        for profile in (0,1):
            compiled=run_native(self.backend,recursive_bottom_wire(profile))
            self.assertEqual((compiled.returncode,compiled.stderr),(0,b''))
            mapped=self.compile(b'fn halt()->!{halt()}fn main(){byte_store(0,7)halt()}',profile)
            for image,column in [(compiled.stdout,31),(mapped,46)]:
                binary=bytearray(image);entry=binary.index(prologue)
                # Deliberate binary fault injection, outside source semantics:
                # the target restores its frame/depth then illegally returns.
                binary[entry+len(prologue):entry+len(prologue)+5]=b'\x41\xff\xcf\xc9\xc3'
                result=self.execute(binary)
                self.assertEqual((result.returncode,result.stdout),(70,b''))
                self.assertTrue(result.stderr.startswith(b'input:1:'+str(column).encode()+b': error[C0R-011]:'))
                with Path(__file__).open('rb') as readonly:
                    failed=self.execute(binary,stderr=readonly)
                self.assertEqual((failed.returncode,failed.stdout),(74,b''))

    def test_bottom_main_fallthrough_guard(self):
        prologue=b'\x55\x48\x89\xe5\x48\x81\xec\x00\x10\x00\x00\x41\xff\xc7'
        for profile in (0,1):
            for arena in (b'',b'byte_store(0,7)'):
                image=self.compile(b'fn main()->!{'+arena+b'while 1{}}',profile)
                # The mapped normal-return relocation must never overlap this
                # bottom-main jump. Check its full rel32 before running a probe.
                self.assertEqual(image[228],0xe9)
                self.assertEqual(233+struct.unpack_from('<i',image,229)[0],0x600d00)
                entry=image.index(prologue)
                for route in ('fallthrough','startup-return'):
                    binary=bytearray(image)
                    if route=='fallthrough':
                        literal=binary.index(b'\x48\xb8\x01'+b'\0'*7,entry+len(prologue))
                        binary[literal+2]=0
                    else:
                        # Controlled result-contract violation in our own test
                        # image: restore frame/depth, then exercise startup.
                        binary[entry+len(prologue):entry+len(prologue)+5]=b'\x41\xff\xcf\xc9\xc3'
                    with self.subTest(profile=profile,arena=bool(arena),route=route):
                        result=self.execute(binary)
                        self.assertEqual((result.returncode,result.stdout),(70,b''))
                        self.assertRegex(result.stderr,rb'^input:1:4: error\[C0R-011\]:')
                        with Path(__file__).open('rb') as readonly:
                            failed=self.execute(binary,stderr=readonly)
                        self.assertEqual((failed.returncode,failed.stdout),(74,b''))

    def test_high_name_and_span_callee_contracts(self):
        name=b'N'*257
        source=b' '*65540+b'fn '+name+b'()->!{'+name+b'()}fn main(){'+name+b'()}'
        for profile in (0,1):self.depth_fault(source,profile)

    def test_generation_never_and_bang_contract(self):
        for profile in (0,1):
            self.check_header_boundary(profile)
            self.check_compact_elf(profile)
            self.check_logical_prefix_chains(profile)
            self.check_negated_comparisons(profile)
            self.check_logical_guards(profile)
            self.check_literal_if_flow(profile)
            self.check_negated_literal_loop(profile)
            self.check_return_diagnostic_for_signature(profile)
            source=b'fn halt()->!{halt()}fn main(){if !0{return 7}else{halt()}}'
            result=self.execute(self.compile(source,profile))
            self.assertEqual((result.returncode,result.stdout,result.stderr),(7,b'',b''))
            self.reject(b'fn wrong()->!{return 7}fn main(){return 0}',profile=profile)
            self.depth_fault(b'fn halt()->!{halt()}fn main(){halt()}',profile)
            for value,want in [(b'0',11),(b'7',13),
                               (b'-9223372036854775807-1',13)]:
                source=(b'fn halt()->!{halt()}fn main(){if !('+value+
                        b'){return 11}else{return 13}}')
                result=self.execute(self.compile(source,profile))
                self.assertEqual((result.returncode,result.stdout,result.stderr),(want,b'',b''))
            for expression,want in [(b'0 and halt()',0),(b'1 or halt()',1)]:
                result=self.execute(self.compile(b'fn halt()->!{halt()}fn main(){return '+expression+b'}',profile))
                self.assertEqual((result.returncode,result.stdout,result.stderr),(want,b'',b''))
            self.depth_fault(b'fn halt()->!{halt()}fn f(a,b,c){write("C")return 0}'
                             b'fn main(){return f(write("A"),halt(),write("B"))}',profile,stdout=b'A')
            self.check_shift_faults_with_bang(profile)
        self.test_bottom_main_fallthrough_guard()
        self.test_comment_and_quoted_headers_cannot_supply_a_contract()

    def check_logical_prefix_chains(self, profile):
        # Derive main from the entry CALL. Check through RET so an extra test
        # or a truncated operand cannot hide behind a correct exit status.
        load = bytes.fromhex('488b85f8ffffff')
        store = bytes.fromhex('488985f8ffffff')
        zero = load + bytes.fromhex('4885c0 0f94c0 0fb6c0') + store
        nonzero = load + bytes.fromhex('4885c0 0f95c0 0fb6c0') + store
        prologue = bytes.fromhex('554889e54881ec0010000041ffc7')
        literal = bytes.fromhex('48b8') + struct.pack('<q', 1 << 32) + store
        tail = load + bytes.fromhex('41ffcfc9c3')
        for prefix, version, code, want in (
                (b'!!', 13, nonzero, 1), (b'!not !', 13, zero, 0),
                (b'!' * 256, 13, nonzero, 1), (b'not not ', 9, zero + zero, 1)):
            with self.subTest(prefix=prefix, profile=profile):
                source = b'fn main(){return ' + prefix + b'4294967296}'
                wire = run_native(self.frontend, encode_profile_source(source) if profile else source)
                self.assertEqual((wire.returncode, wire.stderr, wire.stdout[4]), (0, b'', version))
                image = run_native(self.backend, wire.stdout)
                self.assertEqual((image.returncode, image.stderr), (0, b''))
                entry = struct.unpack_from('<Q', image.stdout, 24)[0] - 0x400000
                call = image.stdout.index(bytes.fromhex('4531ffe8'), entry, entry + 62) + 3
                main = call + 5 + struct.unpack_from('<i', image.stdout, call + 1)[0]
                body = prologue + literal + code + tail
                self.assertEqual(image.stdout[main:main + len(body)], body)
                result = self.execute(image.stdout)
                self.assertEqual((result.returncode, result.stdout, result.stderr), (want, b'', b''))

        # Re-evaluate the loop operand once per visit, preserve both branch
        # directions and keep the skipped bottom call out of the result path.
        source = (b'fn tap(x){write("T")return x}fn halt()->!{halt()}'
                  b'fn main(){let n=2 while !!tap(n){n=n-1}'
                  b' return !!(!!tap(0) or !!!tap(0)) or !!halt()}')
        result = self.execute(self.compile(source, profile))
        self.assertEqual((result.returncode, result.stdout, result.stderr), (1, b'TTTTT', b''))
        self.reject(b'fn main(){return 1 or !!"bad"}', b'C0B-012', profile)

    def check_negated_comparisons(self, profile):
        # Compare all six signed predicates and both prefix parities with
        # their direct spellings. Keep the same /13 unit and fault locations.
        pairs = [(-2**63, 2**63 - 1), (2**32, 2**32), (2**63 - 1, -2**63)]
        expected = bytes(bit for a, b in pairs
                         for value in (a < b, a <= b, a > b, a >= b, a == b, a != b)
                         for bit in (not value, value))
        calls = ' '.join(f'record({a},{b})' for a, b in pairs)
        source = 'fn idle()->!{idle()}fn record(a,b){'
        direct = source
        for i, (op, inverse) in enumerate((('<', '>='), ('<=', '>'), ('>', '<='),
                                            ('>=', '<'), ('==', '!='), ('!=', '=='))):
            for j, (prefix, want) in enumerate((('!', inverse), ('!not ', op))):
                expression = f'{prefix}(a{op}b)'
                predicate = f'a{want}b'.ljust(len(expression))
                source += f'byte_store({2*i+j},{expression})'
                direct += f'byte_store({2*i+j},{predicate})'
        tail = 'return output_write(0,12)}fn main(){' + calls + 'return 0}'
        image = self.compile((source + tail).encode(), profile)
        result = self.execute(image)
        self.assertEqual((result.returncode, result.stdout, result.stderr), (0, expected, b''))
        self.assertTrue(image == self.compile((direct + tail).encode(), profile),
                        'negated comparison differs from its direct predicate')

        # Loop back-edges must include both operands. The outer NOT owns
        # the short-circuit exit even when it emits no instructions.
        loop = (b'fn left(x){write("L")return x}fn right(){write("R")return 0}'
                b'fn halt()->!{halt()}fn main(){let n=2 '
                b'while !(left(n)<=right()){n=n-1}'
                b'return !!!(left(n)!=right()) or halt()}')
        result = self.execute(self.compile(loop, profile))
        self.assertEqual((result.returncode, result.stdout, result.stderr), (1, b'LR'*4, b''))
        # A bitwise operation breaks the chain. The NOT in !a!=b belongs to a.
        reset = b'fn main(){let a=2 let b=1 return 2*!(~(a==b)) + (!a!=b)}'
        result = self.execute(self.compile(reset, profile))
        self.assertEqual((result.returncode, result.stdout, result.stderr), (1, b'', b''))
        self.depth_fault(b'fn halt()->!{halt()}fn main(){return !(halt()==write("X"))}', profile)
        self.reject(b'fn main(){return 1 or !("X"==0)}', b'C0B-012', profile)

        # Neither inversion nor suppression may be supplied on the wire.
        sample = b'fn main(){return !(1==2)}'
        wire = self.source_wire(sample, profile)
        _, nodes = decode_nqaf(wire)
        for kind in (24, 54):
            position = next(i for i, node in enumerate(nodes) if node[0] == kind)
            forged = bytearray(wire)
            forged[32 + len(sample) + 32 * position + 3] = 1
            rejected = run_native(self.backend, bytes(forged))
            self.assertEqual((rejected.returncode, rejected.stdout), (1, b''))
            self.assertIn(b'error[C0B-002]', rejected.stderr)

    def check_logical_guards(self, profile):
        # Keep source locations fixed. The final declaration selects /13
        # even for the unprefixed control. Exercise all four truth pairs.
        source = (b'fn gate(x,y){if @x{return @x and @y}while @y{return @x or @y}return 7}'
                  b'fn main(){return gate(0,0)+2*gate(0,4294967296)'
                  b'+4*gate(4294967296,0)+8*gate(4294967296,4294967296)}'
                  b'fn idle()->!{while 1{}}')
        plain = self.compile(source.replace(b'@', b'     '), profile)
        entry = struct.unpack_from('<Q', plain, 24)[0] - 0x400000
        call = plain.index(bytes.fromhex('4531ffe8'), entry, entry + 62) + 3
        main = call + 5 + struct.unpack_from('<i', plain, call + 1)[0]
        gate = plain.index(bytes.fromhex('554889e54881ec0010000041ffc7'), entry, main)
        # Odd prefixes invert IF/WHILE and the two skip branches, plus
        # the SETNE on each of the four value-producing logical edges.
        inverted = bytearray(plain)
        for pattern, count in (('0f84', 3), ('0f85', 1), ('0f95c0', 4)):
            op = bytes.fromhex(pattern)
            self.assertEqual(plain.count(op, gate, main), count)
            pos = gate
            for _ in range(count):
                pos = plain.index(op, pos, main)
                inverted[pos + 1] ^= 1
                pos += len(op)
        for prefix, expected, status in ((b'!    ', inverted, 61), (b'!not ', plain, 17)):
            image = self.compile(source.replace(b'@', prefix), profile)
            result = self.execute(image)
            self.assertEqual((result.returncode, result.stdout, result.stderr), (status, b'', b''))
            self.assertTrue(image == expected, 'logical guard emitted a redundant or wrong test')

        # Parent ID 256 has a zero low byte. Missing that guard negates
        # the left value twice and skips the right operand.
        wide = b'fn main(){return ' + b'!' * 251 + b'0 and !0}'
        _, nodes = decode_nqaf(self.source_wire(wide, profile))
        self.assertEqual(nodes[255][0], 52)
        result = self.execute(self.compile(wide, profile))
        self.assertEqual((result.returncode, result.stdout, result.stderr), (1, b'', b''))

        # Re-enter at the call and keep skipped effects and faults skipped.
        loop = (b'fn tap(x){write("T")return x}fn halt()->!{halt()}'
                b'fn main(){let n=0 while !tap(n){n=n+1}'
                b'if !tap(n) and !(1/0){return 9}return !tap(0) or !halt()}')
        result = self.execute(self.compile(loop, profile))
        self.assertEqual((result.returncode, result.stdout, result.stderr), (1, b'TTTT', b''))

        # A completed join is a new LHS. Its RHS parity must not invert
        # the next guard, even when that RHS was skipped at runtime.
        nested = (b'fn tap(x){write("T")return x}fn halt()->!{halt()}'
                  b'fn main(){let a=(!0 and !tap(0)) or halt() '
                  b'let b=(!1 or !tap(1)) and halt() '
                  b'let c=(!0 or !tap(1)) or halt() return a+2*b+4*c}')
        result = self.execute(self.compile(nested, profile))
        self.assertEqual((result.returncode, result.stdout, result.stderr), (5, b'TT', b''))

        # Arguments run before the call. Only the RHS inside a logical
        # expression can be skipped by its left operand.
        eager = (b'fn ready(busy,failed){return !busy and !failed}'
                 b'fn main(){return ready(1,write("T")) + (!1 and !write("X"))}')
        result = self.execute(self.compile(eager, profile))
        self.assertEqual((result.returncode, result.stdout, result.stderr), (0, b'T', b''))
        self.depth_fault(b'fn h()->!{h()}fn main(){return !0 and !h()}', profile)
        self.reject(b'fn main(){return !0 or !"bad"}', b'C0B-012', profile)

        # Swap the two literal owners. Both references still point back
        # and every child has one owner, but NOT now skips its operand.
        source = b'fn main(){return 1 and !0}'
        wire = bytearray(self.source_wire(source, profile))
        _, nodes = decode_nqaf(wire)
        self.assertEqual([(n[0], n[4], n[5]) for n in nodes[3:5]],
                         [(54, 3, 0), (52, 2, 4)])
        first = 32 + len(source)
        struct.pack_into('<I', wire, first + 3*32 + 12, 2)
        struct.pack_into('<I', wire, first + 4*32 + 12, 3)
        rejected = run_native(self.backend, bytes(wire))
        self.assertEqual((rejected.returncode, rejected.stdout), (1, b''))
        self.assertTrue(rejected.stderr.startswith(b'input:1:24: error[C0B-002]:'))

    def check_literal_if_flow(self, profile):
        programs = (
            (b'fn idle()->!{if !0{idle()}}fn main(){if !0{write("T")return 23}}', 23, b'T'),
            (b'fn main(){if not (!!256){write("F")}else{write("E")return 7}}', 7, b'E'),
            (b'fn main(){if !!72057594037927936{if !1{}else{return 19}}}', 19, b''),
            (b'fn guard(){write("G")return 0}fn main(){if !guard(){write("T")return 1}'
             b'else{write("F")return 2}}', 1, b'GT'),
        )
        for source, expected_status, expected_output in programs:
            with self.subTest(source=source, profile=profile):
                result = self.execute(self.compile(source, profile))
                self.assertEqual((result.returncode, result.stdout, result.stderr),
                                 (expected_status, expected_output, b''))
        bodies = (
            b'if !1{return 7}', b'if !0{}else{return 7}', b'if !x{return 7}',
            b'if !(1-0){return 7}', b'if !(1-1){return 7}',
            b'if x{if !0{return 1}}else{if !1{return 2}}',
        )
        for body in bodies:
            with self.subTest(body=body, profile=profile):
                source = b'fn pick(x){\n' + body + b'\n}\nfn main(){return pick(0)}'
                result = self.reject(source, profile=profile)
                self.assertEqual(result.stderr, b'input:3:1: error[C0B-013]: function may '
                                 b'reach its end without returning an i64\n')


if __name__ == '__main__':
    unittest.main()
