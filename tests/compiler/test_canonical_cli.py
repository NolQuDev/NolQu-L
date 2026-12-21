"""Public canonical CLI integration tests using the pinned C0 components."""

import errno
import fcntl
import hashlib
import json
import os
from pathlib import Path
import platform
import pty
import re
import resource
import select
import shutil
import signal
import stat
import struct
import subprocess
import tempfile
import termios
import time
import unittest
import uuid


ROOT = Path(__file__).resolve().parents[2]
WRAPPER = ROOT / "bootstrap/compiler/c0/x86_64-linux/compile-source.sh"
PRINT_CANONICAL = ("byte_store(0,99) byte_store(1,97) byte_store(2,110) "
                   "byte_store(3,111) byte_store(4,110) byte_store(5,105) "
                   "byte_store(6,99) byte_store(7,97) byte_store(8,108) "
                   "byte_store(9,10) output_write(0,10)")
READY_SOURCE = ("fn main(){byte_store(0,114) byte_store(1,101) byte_store(2,97) "
                "byte_store(3,100) byte_store(4,121) byte_store(5,10) "
                "output_write(0,6) return input_read(0,1)}\n")
TTY_SOURCE = ("fn main(){byte_store(0,114) byte_store(1,101) byte_store(2,97) "
              "byte_store(3,100) byte_store(4,121) byte_store(5,10) "
              "output_write(0,6) let n=input_read(100,2) "
              "output_write(100,n) return 23}\n")


class CanonicalCliTests(unittest.TestCase):
    def setUp(self):
        self.directory = tempfile.TemporaryDirectory(prefix="canonical-cli-")
        self.addCleanup(self.directory.cleanup)
        self.work = Path(self.directory.name)
        self.source = self.work / "main.nql"
        self.source.write_text("fn main(){" + PRINT_CANONICAL + " return 23}\n")
        self.output = self.work / "program"
        self.temps = self.work / "temps"
        self.temps.mkdir()
        self.env = os.environ.copy()
        for name in ("NOLQU_ROOT", "NOLQUC_MAX_ERRORS"):
            self.env.pop(name, None)
        self.env.update(TMPDIR=str(self.temps), NO_COLOR="1", NOLQUC_COLOR="never")

    def command(self, *argv, input=b"", cwd=None, env=None, preexec_fn=None):
        argv = [str(arg) for arg in argv]
        directory = cwd or self.work
        result = subprocess.run(argv, input=input, cwd=directory, env=env or self.env,
                                stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                                timeout=60, check=False, preexec_fn=preexec_fn)
        self.record(argv, directory, result, input)
        return result

    def record(self, argv, directory, result, input=b"", **extra):
        receipts = os.environ.get("NQL_CANONICAL_RECEIPTS")
        if receipts:
            receipt = Path(receipts) / (self._testMethodName + "-" + uuid.uuid4().hex)
            receipt.mkdir(parents=True)
            (receipt / "command.json").write_text(json.dumps({
                "argv": argv, "cwd": str(directory), "returncode": result.returncode,
                **extra,
            }, indent=2) + "\n")
            for name, data in (("stdin", input), ("stdout", result.stdout),
                               ("stderr", result.stderr)):
                (receipt / name).write_bytes(data)

    def preserve(self, name, path):
        receipts = os.environ.get("NQL_CANONICAL_RECEIPTS")
        if receipts:
            directory = Path(receipts) / "artifacts"
            directory.mkdir(parents=True, exist_ok=True)
            shutil.copy2(path, directory / name)

    def cli(self, *args, **kwargs):
        return self.command(ROOT / "nqlc", "--backend", "canonical", *args, **kwargs)

    def execute(self, path, **kwargs):
        runner = [] if platform.machine() == "x86_64" else ["qemu-x86_64"]
        return self.command(*runner, path, **kwargs)

    def test_real_compile_and_run(self):
        compiled = self.cli(self.source, "-o", self.output)
        self.assertEqual(compiled.returncode, 0, compiled.stderr)
        self.assertEqual(compiled.stdout, b"")
        self.assertEqual(self.output.read_bytes()[:4], b"\x7fELF")
        executed = self.execute(self.output)
        self.assertEqual(executed.returncode, 23, executed.stderr)
        self.assertEqual(executed.stdout, b"canonical\n")
        self.assertEqual(executed.stderr, b"")
        self.preserve("real-program.elf", self.output)
        self.preserve("real-source.nql", self.source)
        self.assertEqual(list(self.temps.iterdir()), [])

    def test_status_bits_example(self):
        source = ROOT / "examples/canonical/status_bits.nql"
        compiled = self.cli(source, "-o", self.output)
        self.assertEqual((compiled.returncode, compiled.stdout, compiled.stderr), (0, b"", b""))
        for data, status in ((b"", 2), (b"\x00", 0), (b"\x01", 1), (b"\x80", 1),
                             (b"\x81", 0), (b"\x7e", 0), (b"\xff\x80", 0)):
            with self.subTest(data=data):
                result = self.execute(self.output, input=data)
                self.assertEqual((result.returncode, result.stdout, result.stderr), (status, b"", b""))

    def test_static_label_example_and_bad_argument_location(self):
        source = ROOT / "examples/canonical/label.nql"
        for profile in ((), ("--compiler-profile",)):
            with self.subTest(profile=profile):
                checked = self.cli(*profile, "--check", source)
                self.assertEqual(checked.returncode, 0, checked.stderr)
                run = self.cli(*profile, "--run", source, "-o", self.output)
                self.assertEqual((run.returncode, run.stdout, run.stderr), (0, b"go\n", b""))
                previous = self.output.read_bytes()
                self.source.write_text(source.read_text().replace('"go\\n"', '\n  3\n'))
                failed = self.cli(*profile, self.source, "-o", self.output)
                self.assertEqual((failed.returncode, failed.stdout), (1, b""))
                self.assertTrue(failed.stderr.startswith(
                    f"{self.source}:4:3: error[C0B-012]: expected bytes, got i64; ".encode()),
                    failed.stderr)
                self.assertEqual(self.output.read_bytes(), previous)
                self.assertEqual(list(self.temps.iterdir()), [])

    def test_byte_access_cli_preserves_fault_and_rejects_invalid_index_type(self):
        example = ROOT / "examples/canonical/ready.nql"
        for profile in ((), ("--compiler-profile",)):
            with self.subTest(profile=profile):
                option = self.cli(*profile, "--run", example, "-o", self.output, "--", "--quiet")
                self.assertEqual((option.returncode, option.stdout, option.stderr), (0, b"", b""))
                previous = self.output.read_bytes()
                self.source.write_text('fn main(){return bytes_at("ab",\n    "0")}\n')
                rejected = self.cli(*profile, "--run", self.source, "-o", self.output)
                self.assertEqual((rejected.returncode, rejected.stdout), (1, b""))
                self.assertTrue(rejected.stderr.startswith(
                    f"{self.source}:2:5: error[C0B-012]: expected i64, got bytes".encode()), rejected.stderr)
                self.assertEqual(self.output.read_bytes(), previous)
                self.source.write_text('fn main(){\n  return bytes_at("ab",2)}\n')
                failed = self.cli(*profile, "--run", self.source, "-o", self.output)
                self.assertEqual((failed.returncode, failed.stdout), (70, b""), failed.stderr)
                self.assertTrue(failed.stderr.endswith(
                    b":2:10: error[C0R-012]: byte index out of range, check bytes_len\n"), failed.stderr)
                self.assertEqual(list(self.temps.iterdir()), [])

    def test_local_buffer_access_lifetime_and_inspection(self):
        example = ROOT / "examples/canonical/hex_byte.nql"
        for selected in (0, 1):
            options = ["--compiler-profile"] if selected else []
            with self.subTest(profile=selected):
                ran = self.cli(*options, "--run", example, "-o", self.output)
                self.assertEqual((ran.returncode, ran.stdout, ran.stderr), (0, b"AB\n", b""))
                before = self.output.read_bytes()
                self.source.write_text(
                    'fn main(){let local=buffer(2) write("skip me")\n'
                    '  return buffer_get(local,2)}\n')
                for flag, prefix in (("--dump-ast", b"NQAF/16 dialect=15"),
                                     ("--dump-ir", b"NQIL/1 nqaf=16")):
                    parsed = self.cli(*options, flag, self.source)
                    self.assertEqual((parsed.returncode, parsed.stderr), (0, b""))
                    self.assertTrue(parsed.stdout.startswith(
                        prefix + f" profile={selected} ".encode()), parsed.stdout)
                    self.assertNotIn(b"skip me", parsed.stdout)
                    if flag == "--dump-ir":
                        self.assertIn(b"bind type=buffer", parsed.stdout)
                        self.assertIn(b"name=buffer_get argc=2", parsed.stdout)
                self.assertEqual(self.output.read_bytes(), before)
                failed = self.cli(*options, "--run", self.source, "-o", self.output)
                self.assertEqual((failed.returncode, failed.stdout), (70, b"skip me"))
                self.assertTrue(failed.stderr.endswith(
                    b":2:10: error[C0R-013]: buffer index out of range, check buffer_len\n"),
                    failed.stderr)
                retained = self.output.read_bytes()
                self.source.write_text('fn main(){let a=buffer(3)\n  let b=a return 0}\n')
                for flag in ("--run", "--dump-ir"):
                    output = ["-o", self.output] if flag == "--run" else []
                    bad = self.cli(*options, flag, self.source, *output)
                    self.assertEqual((bad.returncode, bad.stdout), (1, b""))
                    self.assertIn(f"{self.source}:2:".encode(), bad.stderr)
                    self.assertIn(b"error[C0B-012]: buffer", bad.stderr)
                    self.assertEqual(self.output.read_bytes(), retained)
                    self.assertEqual(list(self.temps.iterdir()), [])

    def test_bang_on_write_counts_and_short_circuit_bottom(self):
        self.source.write_text(
            "fn stop() -> ! { stop() }\n"
            'fn main() { return !write("") and (!!write("\\0") or stop()) }\n'
        )
        result = self.cli("--run", self.source, "-o", self.output)
        self.assertEqual((result.returncode, result.stdout, result.stderr), (1, b"\x00", b""))

    def test_source_staging_keeps_io_status_for_each_profile(self):
        def limit_file_size():
            signal.signal(signal.SIGXFSZ, signal.SIG_IGN)
            resource.setrlimit(resource.RLIMIT_FSIZE, (65536, 65536))

        self.source.write_bytes(b"fn main(){return 0}#".ljust(65537, b"a"))
        self.output.write_bytes(b"published")
        self.output.chmod(0o751)
        for flags, status in (((), 74), (("--compiler-profile",), 1)):
            with self.subTest(flags=flags):
                result = self.cli(*flags, self.source, "-o", self.output,
                                  preexec_fn=limit_file_size)
                self.assertEqual((result.returncode, result.stdout), (status, b""))
                self.assertTrue(result.stderr)
                self.assertEqual(self.output.read_bytes(), b"published")
                self.assertEqual(stat.S_IMODE(self.output.stat().st_mode), 0o751)
                self.assertEqual(list(self.temps.iterdir()), [])
                self.assertEqual(set(self.work.iterdir()), {self.source, self.output, self.temps})

    def test_compact_tail_write_failure_preserves_published_executable(self):
        def limit_output():
            signal.signal(signal.SIGXFSZ, signal.SIG_IGN)
            resource.setrlimit(resource.RLIMIT_FSIZE, (65536, 65536))

        self.source.write_text("fn main(){return !0}\n")
        built = self.cli(self.source, "-o", self.output)
        self.assertEqual(built.returncode, 0, built.stderr)
        original = self.output.read_bytes()
        mode = stat.S_IMODE(self.output.stat().st_mode)
        self.assertEqual(len(original), 83520)
        self.source.write_text('fn main(){write("changed")return !1}\n')
        for flags in ((), ("--compiler-profile", "--run")):
            with self.subTest(flags=flags):
                failed = self.cli(*flags, self.source, "-o", self.output,
                                  preexec_fn=limit_output)
                self.assertEqual((failed.returncode, failed.stdout), (74, b""))
                self.assertIn(b"output_write failed", failed.stderr)
                self.assertEqual(self.output.read_bytes(), original)
                self.assertEqual(stat.S_IMODE(self.output.stat().st_mode), mode)
                self.assertEqual(list(self.temps.iterdir()), [])
                # Neither the driver nor compile-source.sh may leave a
                # partially written executable next to the published one.
                self.assertEqual(set(self.work.iterdir()), {self.source, self.output, self.temps})
        self.assertEqual(self.execute(self.output).returncode, 1)

    def test_native_utility_check_compile_and_literal_arguments(self):
        self.source.write_bytes((ROOT / "examples/canonical/native_cat.nql").read_bytes())
        first, second = self.work / "binary input", self.work / "--backend=llvm"
        first.write_bytes(b"first\x00\xff\n")
        second.write_bytes(b"second\x80\n")
        expected = first.read_bytes() + b"stdin\x00" + second.read_bytes()
        for profile in ((), ("--compiler-profile",)):
            with self.subTest(profile=profile):
                self.assertEqual(self.cli(*profile, "--check", self.source).returncode, 0)
                compiled = self.cli(*profile, self.source, "-o", self.output)
                self.assertEqual((compiled.returncode, compiled.stdout, compiled.stderr), (0, b"", b""))
                result = self.cli(*profile, "--run", self.source, "--", "--",
                                  first.name, "-", second.name, input=b"stdin\x00")
                self.assertEqual((result.returncode, result.stdout, result.stderr), (0, expected, b""))
                runner = [] if platform.machine() == "x86_64" else ["qemu-x86_64"]
                executed = self.command(*runner, self.output, first.name)
                self.assertEqual((executed.returncode, executed.stdout, executed.stderr),
                                 (0, first.read_bytes(), b""))
                self.preserve("native-cat-profile" + str(bool(profile)) + ".elf", self.output)
                self.assertEqual(list(self.temps.iterdir()), [])

    def test_native_permission_diagnostic_preserves_output(self):
        self.source.write_text("fn main(){\nreturn byte_address(0,0)\n}\n")
        for flags in ((), ("--check",), ("--run",), ("--compiler-profile",)):
            with self.subTest(flags=flags):
                self.output.write_bytes(b"previous executable\x00")
                self.output.chmod(0o751)
                outputs = () if "--check" in flags else ("-o", self.output)
                rejected = self.cli(*flags, self.source, *outputs)
                self.assertEqual((rejected.returncode, rejected.stdout), (1, b""))
                self.assertIn(b"error[C0S-001]", rejected.stderr)
                self.assertIn(str(self.source).encode() + b":2:", rejected.stderr)
                self.assertEqual(self.output.read_bytes(), b"previous executable\x00")
                self.assertEqual(stat.S_IMODE(self.output.stat().st_mode), 0o751)
                self.assertEqual(list(self.temps.iterdir()), [])
                self.assertFalse(list(self.work.glob(".nqlc-canonical.*")))

    def test_matches_direct_wrapper_and_static_nx_elf(self):
        compiled = self.cli("-O0", "--no-std", self.source, "-o", self.output)
        self.assertEqual(compiled.returncode, 0, compiled.stderr)
        direct = self.work / "direct"
        result = self.command(WRAPPER, self.source, direct)
        self.assertEqual(result.returncode, 0, result.stderr)
        image = self.output.read_bytes()
        self.assertEqual(image, direct.read_bytes())
        self.assertEqual(image[:7], b"\x7fELF\x02\x01\x01")
        header = struct.unpack_from("<HHIQQQIHHHHHH", image, 16)
        self.assertEqual(header[:3], (2, 62, 1))
        segments = [struct.unpack_from("<IIQQQQQQ", image, header[4] + i * header[8])
                    for i in range(header[9])]
        self.assertFalse(any(p[0] in (2, 3) for p in segments), "dynamic ELF")
        self.assertTrue(any(p[:2] == (1, 5) for p in segments), "missing RX load")
        self.assertTrue(any(p[:2] == (0x6474E551, 6) for p in segments), "executable stack")
        self.assertFalse(any(p[1] & 3 == 3 for p in segments), "RWX segment")
        self.preserve("direct-program.elf", direct)

    def test_check_compiles_semantics_without_running_or_leaving_output(self):
        checked = self.cli("--check", self.source)
        self.assertEqual((checked.returncode, checked.stdout, checked.stderr), (0, b"", b""))
        self.assertEqual(set(self.work.iterdir()), {self.source, self.temps})
        self.assertEqual(list(self.temps.iterdir()), [])
        self.source.write_text("fn main(){return missing}\n")
        rejected = self.cli("--check", self.source)
        self.assertEqual(rejected.returncode, 1, rejected.stderr)
        self.assertIn(b"[C0B-003]", rejected.stderr)
        self.assertEqual(list(self.temps.iterdir()), [])

    def test_syntax_and_semantic_errors_keep_locations_and_prior_output(self):
        cases = (
            ("fn main(){\n return (\n}\n", 3, 1, "C0P-006"),
            ("fn main(){\n return missing\n}\n", 2, 9, "C0B-003"),
            ('fn main() {\n    return !""\n}\n', 2, 12, "C0B-012"),
            ("fn main() {\n    if !1 { return 1 }\n}\n", 3, 1, "C0B-013"),
            ("fn main() {\n    if not 0 { return 1 }\n}\n", 3, 1, "C0P-004"),
            ("fn bad() -> ! {\n    return 0\n}\nfn main() { return 0 }\n", 2, 5, "C0B-013"),
            ("fn main() {\n    return 1!!\n}\n", 2, 13, "C0P-007"),
        )
        for source, line, column, code in cases:
            with self.subTest(code=code):
                self.source.write_text(source)
                self.output.write_bytes(b"previous output\x00")
                self.output.chmod(0o751)
                result = self.cli(self.source, "-o", self.output)
                self.assertEqual(result.returncode, 1, result.stderr)
                self.assertEqual(result.stdout, b"")
                diagnostic = f"{self.source}:{line}:{column}: error[{code}]: ".encode()
                self.assertTrue(result.stderr.startswith(diagnostic), result.stderr)
                self.assertEqual(self.output.read_bytes(), b"previous output\x00")
                self.assertEqual(stat.S_IMODE(self.output.stat().st_mode), 0o751)
                self.assertFalse(list(self.work.glob(".c0-source.*")))
                self.assertEqual(list(self.temps.iterdir()), [])

    def test_return_diagnostic_uses_the_current_function_signature(self):
        self.source.write_text("fn main() {\n    if !0 { return 1 }\n}\n")
        for flags in ((), ("--compiler-profile",)):
            result = self.cli(*flags, "--check", self.source)
            self.assertEqual((result.returncode, result.stdout, result.stderr), (0, b"", b""))
        cases = (
            ("fn first() { return !0 }\nfn stop() -> ! {\n}\nfn main() { return 0 }\n",
             1, b"a -> ! function may reach its closing brace"),
            ("fn stop() -> ! { stop() }\nfn value() {\n}\nfn main() { return 0 }\n",
             1, b"function may reach its end without returning an i64"),
            ("fn stop() -> ! { stop() }\nfn route() -> ! {\n"
             "    return !0 and stop()\n}\nfn main() { return 0 }\n",
             5, b"return expression has type i64 in a -> ! function"),
        )
        for source, column, message in cases:
            self.source.write_text(source)
            for flags in ((), ("--compiler-profile",)):
                with self.subTest(source=source, flags=flags):
                    checked = self.cli(*flags, "--check", self.source)
                    location = f"{self.source}:3:{column}: error[C0B-013]: ".encode()
                    self.assertEqual((checked.returncode, checked.stdout, checked.stderr),
                                     (1, b"", location + message + b"\n"))

    def test_outer_cleanup_failure_preserves_existing_output_and_mode(self):
        public, _ = self.installation(installed=True)
        self.source.write_text("fn main(){return 0}\n")
        original = b"previous executable bytes"
        self.output.write_bytes(original)
        self.output.chmod(0o751)
        stubs = self.work / "cleanup-failure"
        stubs.mkdir()
        marker = self.work / "blocked-cleanup"
        shim = stubs / "rm"
        shim.write_text('#!/bin/bash\n'
                        'if [[ "$#" == 3 && "$1" == -rf && "$2" == -- '
                        '&& "$3" == "$TMPDIR"/nqlc-canonical.* ]]; then\n'
                        '  printf "%s\\n" "$3" >> "$BLOCKED_CLEANUP"\n'
                        '  exit 19\nfi\nexec "$REAL_RM" "$@"\n')
        shim.chmod(0o755)
        env = dict(self.env, PATH=str(stubs) + os.pathsep + self.env["PATH"],
                   REAL_RM=shutil.which("rm"), BLOCKED_CLEANUP=str(marker))
        def identity():
            return {"sha256": hashlib.sha256(self.output.read_bytes()).hexdigest(),
                    "size": self.output.stat().st_size,
                    "mode": oct(stat.S_IMODE(self.output.stat().st_mode))}
        for run_flags in ((), ("--run",)):
            with self.subTest(flags=run_flags):
                self.output.write_bytes(original)
                self.output.chmod(0o751)
                marker.unlink(missing_ok=True)
                before = identity()
                argv = [str(public / "nqlc"), "--backend", "canonical", *run_flags,
                        str(self.source), "-o", str(self.output)]
                result = subprocess.run(argv, input=b"", cwd=self.work, env=env,
                                        capture_output=True, timeout=60)
                self.record(argv, self.work, result, output_before=before, output_after=identity(),
                            cleanup_injection=shim.read_text(),
                            blocked_cleanup=marker.read_text() if marker.exists() else "")
                self.assertTrue(marker.exists(), result.stderr)
                self.assertEqual(result.returncode, 1, result.stderr)
                self.assertIn(b"cannot remove temporary directory", result.stderr)
                self.assertEqual(self.output.read_bytes(), original)
                self.assertEqual(stat.S_IMODE(self.output.stat().st_mode), 0o751)
                self.assertFalse(list(self.work.glob(".nqlc-canonical.*")))

    def test_explicit_run_inherits_binary_streams_and_status(self):
        self.source.write_text("fn main(){let n=input_read(0,100) output_write(0,n) "
                               "error_write(0,n) return n}\n")
        payload = b"NolQu-L\x00\xff\n"
        result = self.cli("--run", self.source, input=payload)
        self.assertEqual((result.returncode, result.stdout, result.stderr),
                         (len(payload), payload, payload))
        self.assertEqual(set(self.work.iterdir()), {self.source, self.temps})
        self.assertEqual(list(self.temps.iterdir()), [])

    def test_run_with_output_keeps_executable_and_alias_works(self):
        result = self.command(ROOT / "nolqulc", "--backend=canonical", "--run",
                              self.source, "-o", self.output)
        self.assertEqual((result.returncode, result.stdout, result.stderr),
                         (23, b"canonical\n", b""))
        self.assertTrue(os.access(self.output, os.X_OK))
        self.assertEqual(list(self.temps.iterdir()), [])

    def test_implicit_run_matches_existing_default_output_behavior(self):
        result = self.cli(self.source)
        self.assertEqual((result.returncode, result.stdout, result.stderr),
                         (23, b"canonical\n", b""))
        self.assertTrue((self.work / "main").is_file())
        self.assertEqual(list(self.temps.iterdir()), [])

    def test_runtime_fault_statuses_are_preserved(self):
        for source, status, code in (("fn main(){return 1/0}", 70, b"[C0R-001]"),
                                     ("fn main(){return input_read(0,1)}", 74, b"[C0R-005]")):
            with self.subTest(status=status):
                self.source.write_text(source)
                if status == 74:
                    # An unreadable stdin deterministically exercises the real EBADF path.
                    with open(os.devnull, "wb") as unreadable:
                        argv = [str(ROOT / "nqlc"), "--backend", "canonical", "--run", str(self.source)]
                        result = subprocess.run(argv, stdin=unreadable, capture_output=True,
                                                cwd=self.work, env=self.env, timeout=60)
                    self.record(argv, self.work, result, stdin_mode="unreadable fd")
                else:
                    result = self.cli("--run", self.source)
                self.assertEqual(result.returncode, status, result.stderr)
                self.assertIn(code, result.stderr)
                self.assertEqual(result.stdout, b"")
                self.assertEqual(list(self.temps.iterdir()), [])

    def test_compiler_profile_is_explicit_and_default_remains_64k(self):
        # A large source must not silently opt into the 16 MiB profile.
        self.source.write_text("fn main(){byte_store(65536,42) return byte_load(65536)}" + " " * 9000)
        ordinary = self.cli("--run", self.source)
        self.assertEqual(ordinary.returncode, 70, ordinary.stderr)
        self.assertIn(b"[C0R-004]", ordinary.stderr)
        selected = self.cli("--compiler-profile", self.source, "-o", self.output)
        self.assertEqual(selected.returncode, 0, selected.stderr)
        direct = self.work / "direct-profile"
        direct_result = self.command(WRAPPER, "--compiler-profile", self.source, direct)
        self.assertEqual(direct_result.returncode, 0, direct_result.stderr)
        self.assertEqual(self.output.read_bytes(), direct.read_bytes())
        result = self.execute(self.output)
        self.assertEqual((result.returncode, result.stdout, result.stderr), (42, b"", b""))
        self.assertEqual(self.cli("--compiler-profile", "--check", self.source).returncode, 0)

    def test_binary_envelope_cannot_select_compiler_profile_in_source(self):
        source = b"fn main(){byte_store(65536,42) return byte_load(65536)}"
        self.source.write_bytes(b"NQSC\x01\x01" + bytes(10) + source)
        self.output.write_bytes(b"existing")
        for flags in (("--check",), ("--run",), ("-o", self.output)):
            with self.subTest(flags=flags):
                result = self.cli(*flags, self.source)
                self.assertEqual((result.returncode, result.stdout), (1, b""), result.stderr)
                self.assertIn(b"--compiler-profile", result.stderr)
                self.assertEqual(self.output.read_bytes(), b"existing")
                self.assertEqual(list(self.temps.iterdir()), [])

    def test_compiler_profile_is_rejected_by_default_backend(self):
        for backend in ([], ["--backend", "nasm"]):
            with self.subTest(backend=backend):
                result = self.command(ROOT / "nqlc", *backend, "--compiler-profile",
                                      self.source, "-o", self.output)
                self.assertNotEqual(result.returncode, 0)
                self.assertIn(b"canonical", result.stderr)
                self.assertFalse(self.output.exists())

    def test_default_backend_keeps_runtime_response_file_expansion(self):
        self.source.write_text("print argc\n")
        arguments = self.work / "runtime-arguments.txt"
        arguments.write_text("one\ntwo\nthree\n")
        result = self.command(ROOT / "nqlc", "--run", self.source, "--", "@" + str(arguments))
        self.assertEqual((result.returncode, result.stdout, result.stderr), (0, b"3\n", b""))

    def test_response_file_and_paths_with_spaces(self):
        source = self.work / "source with spaces.nql"
        self.source.rename(source)
        output = self.work / "output with spaces"
        flags = self.work / "flags with spaces.txt"
        flags.write_text(f"# flags\n--backend\ncanonical\n--run\n-o\n{output}\n{source}\n")
        result = self.command(ROOT / "nqlc", "@" + str(flags))
        self.assertEqual((result.returncode, result.stdout, result.stderr),
                         (23, b"canonical\n", b""))
        self.assertTrue(output.is_file())

    def test_verbose_time_quiet_and_dry_run(self):
        result = self.cli("-v", "--time", self.source, "-o", self.output)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn(b"canonical", result.stderr)
        self.assertRegex(result.stderr, rb"total: [0-9]+ms")
        quiet = self.cli("-q", "--time", self.source, "-o", self.output)
        self.assertEqual((quiet.returncode, quiet.stdout, quiet.stderr), (0, b"", b""))
        self.output.unlink()
        dry = self.cli("--compiler-profile", "--run", "--dry-run", self.source,
                       "-o", self.output, "--", "space arg")
        self.assertEqual(dry.returncode, 0, dry.stderr)
        self.assertIn(b"compile-source.sh", dry.stderr)
        self.assertIn(b"--compiler-profile", dry.stderr)
        self.assertIn(b"space", dry.stderr)
        self.assertEqual(dry.stdout, b"")
        self.assertFalse(self.output.exists())
        self.assertEqual(list(self.temps.iterdir()), [])

    def test_dump_ast_shows_actual_core_records_and_has_no_output_path(self):
        self.source.write_bytes(b"fn main(){return 7}")
        plain = self.cli("--dump-ast", self.source)
        self.assertEqual((plain.returncode, plain.stderr), (0, b""))
        self.assertEqual(plain.stdout, (
            b"NQAF/1 dialect=1 profile=0 source=19 tokens=8 nodes=3 root=3\n"
            b"1 Decimal kind=5 flags=0 span=17+1 left=0 right=0 next=0 result=0+0\n"
            b"2 Return kind=32 flags=0 span=10+6 left=1 right=0 next=0 result=0+0\n"
            b"3 Unit kind=33 flags=0 span=0+2 left=2 right=0 next=0 result=0+0\n"))
        wide = self.cli("--dump-ast", "--compiler-profile", self.source)
        self.assertEqual((wide.returncode, wide.stderr), (0, b""))
        self.assertEqual(wide.stdout, plain.stdout.replace(b"NQAF/1", b"NQAF/5").replace(
            b"profile=0", b"profile=1"))
        self.assertEqual(set(self.work.iterdir()), {self.source, self.temps})
        self.assertEqual(list(self.temps.iterdir()), [])

    def test_dump_ast_never_executes_input_or_prints_a_rejected_tree(self):
        self.source.write_bytes(b'fn main() -> i64 { write("USER-PAYLOAD\\n") return !bytes_at("A",2) }')
        result = self.cli("--dump-ast", self.source)
        self.assertEqual((result.returncode, result.stderr), (0, b""))
        self.assertTrue(result.stdout.startswith(b"NQAF/15 dialect=14 profile=0 "))
        self.assertIn(b"1 Function kind=39 flags=3 span=3+4 ", result.stdout)
        self.assertIn(b" result=10+6\n", result.stdout)
        self.assertIn(b" Not kind=54 flags=0 ", result.stdout)
        self.assertNotIn(b"USER-PAYLOAD", result.stdout)
        for source, expected in ((b"fn main(){", b"C0P-"),
                                 (b"fn main(){return missing}", b"C0B-003")):
            self.source.write_bytes(source)
            failed = self.cli("--dump-ast", self.source)
            self.assertEqual((failed.returncode, failed.stdout), (1, b""))
            self.assertIn(expected, failed.stderr)
            self.assertIn(os.fsencode(self.source), failed.stderr)
        self.assertEqual(list(self.temps.iterdir()), [])
        self.assertEqual(set(self.work.iterdir()), {self.source, self.temps})

    def test_dump_ir_uses_checked_core_tables_without_running_input(self):
        source = b'fn main()->i64{write("side effect") return !bytes_at("X",3)}'
        self.source.write_bytes(source)
        prior = self.work / self.source.stem
        prior.write_bytes(b"previous image")
        identity = prior.stat().st_ino
        for profile in (0, 1):
            options = ["--compiler-profile"] if profile else []
            for direct in (True, False):
                with self.subTest(direct=direct, profile=profile):
                    invoke = self.command if direct else self.cli
                    prefix = [WRAPPER] if direct else []
                    r = invoke(*prefix, *options, "--dump-ir", self.source)
                    self.assertEqual((r.returncode, r.stderr), (0, b""))
                    self.assertTrue(r.stdout.startswith(
                        f"NQIL/1 nqaf=15 profile={profile} source={len(source)} ops=".encode()))
                    self.assertIn(b"name=bytes_at argc=2", r.stdout)
                    self.assertNotIn(b"side effect", r.stdout)
                    self.assertEqual((prior.stat().st_ino, prior.read_bytes()),
                                     (identity, b"previous image"))
                    self.assertEqual(list(self.temps.iterdir()), [])
        self.assertEqual(set(self.work.iterdir()), {self.source, self.temps, prior})

    def test_dump_ir_diagnostics_and_conflicts_preserve_output(self):
        for args in [("--check",), ("--run",), ("--dump-ast",), ("--emit-ir",)]:
            failure = self.cli("--dump-ir", *args, self.source)
            self.assertEqual((failure.returncode, failure.stdout), (1, b""))
            self.assertIn(args[0].encode(), failure.stderr)
        dry = self.cli("--dry-run", "--compiler-profile", "--dump-ir", self.source)
        self.assertEqual(dry.returncode, 0, dry.stderr)
        self.assertIn(b"--compiler-profile --dump-ir", dry.stderr)
        self.assertNotIn(b"/program", dry.stderr)
        self.source.write_bytes(b"fn main(){return !byte_load(0)}")
        safe = self.cli("--dump-ir", self.source)
        self.assertEqual((safe.returncode, safe.stderr), (0, b""))
        self.assertIn(b"name=byte_load ", safe.stdout)
        for source in (b"fn main(){", b"fn main(){return missing}",
                       b"fn main(){return bytes_at(0,0)}", b"fn main(){return !byte_address(0,1)}"):
            with self.subTest(source=source):
                self.source.write_bytes(source)
                checked = self.cli("--check", self.source)
                self.assertNotEqual(checked.returncode, 0)
                failure = self.cli("--dump-ir", self.source)
                self.assertEqual((failure.returncode, failure.stdout, failure.stderr),
                                 (checked.returncode, b"", checked.stderr))
                self.assertIn(os.fsencode(self.source), failure.stderr)
        self.assertEqual(list(self.temps.iterdir()), [])
        self.assertEqual(set(self.work.iterdir()), {self.source, self.temps})

    def test_dump_ir_relocated_reader_pins_and_output_guard(self):
        public, assets = self.installation(installed=True)
        wrapper = assets / WRAPPER.relative_to(ROOT)
        reader = wrapper.parent.parent / "inspect_ir.nql"
        source = reader.read_bytes()
        args = (public / "nolqulc", "--backend", "canonical", "--dump-ir", self.source)
        result = self.command(*args)
        self.assertEqual((result.returncode, result.stderr), (0, b""))
        self.assertTrue(result.stdout.startswith(b"NQIL/1 "))
        self.assertNotEqual(self.command(wrapper, self.source, reader).returncode, 0)
        self.assertEqual(reader.read_bytes(), source)
        reader.write_bytes(source + b"\n")
        changed = self.command(*args)
        self.assertEqual((changed.returncode, changed.stdout), (1, b""))
        self.assertIn(b"IR reader source hash mismatch", changed.stderr)
        reader.write_bytes(source)
        sha = self.work / "sha256sum"
        sha.write_text('#!/bin/sh\ncase "$(readlink /proc/$$/fd/0)" in\n'
                       '  */inspect) printf "%064d  -\\n" 0; exit 0;;\n'
                       'esac\nexec "$REAL_SHA" "$@"\n')
        sha.chmod(0o755)
        env = dict(self.env, REAL_SHA=shutil.which("sha256sum"),
                   PATH=str(self.work) + os.pathsep + self.env["PATH"])
        bad = self.command(*args, env=env)
        self.assertEqual((bad.returncode, bad.stdout), (1, b""))
        self.assertIn(b"IR reader executable hash mismatch", bad.stderr)
        self.assertEqual(list(self.temps.iterdir()), [])

    def test_dump_ir_terminal_cancellation_and_io_failure(self):
        for direct in (False, True):
            with self.subTest(direct=direct):
                self.source.write_bytes(b"fn main(){return 7}")
                result, _, _, finish, _ = self.controlling_terminal(
                    inspection="--dump-ir", tostop=True, direct=direct, background=True)
                self.assertEqual((result.returncode, result.stderr), (0, b""))
                self.assertTrue(result.stdout.startswith(b"NQIL/1 nqaf=1 "))
                self.assertEqual(len(result.stdout.splitlines()), 4)
                self.assertEqual(finish["stopped"], signal.SIGTTOU)
                self.assertEqual(finish["pending"], 0)
                self.cancel_blocked_reader(direct=direct, inspection="--dump-ir")
                self.assertEqual(list(self.temps.iterdir()), [])

        def redirect():
            descriptor = os.open(self.source, os.O_RDONLY)
            os.dup2(descriptor, 1)
            os.close(descriptor)

        failed = self.cli("--dump-ir", self.source, preexec_fn=redirect)
        self.assertEqual((failed.returncode, failed.stdout), (74, b""))
        self.assertRegex(failed.stderr, rb"^inspect_ir\.nql:[0-9]+:[0-9]+: error\[C0R-006\]")
        self.assertEqual(list(self.temps.iterdir()), [])

    def test_dump_ast_keeps_source_and_reader_private_after_relocation(self):
        public, assets = self.installation(installed=True)
        reader = assets / "bootstrap/compiler/c0/inspect_ast.nql"
        source = reader.read_bytes()
        args = (public / "nolqulc", "--backend", "canonical", "--dump-ast", self.source)
        ok = self.command(*args)
        self.assertEqual((ok.returncode, ok.stderr), (0, b""))
        self.assertTrue(ok.stdout.startswith(b"NQAF/4 "))
        reader.write_bytes(source + b"\n")
        changed = self.command(*args)
        self.assertEqual((changed.returncode, changed.stdout), (1, b""))
        self.assertIn(b"AST reader source hash mismatch", changed.stderr)
        reader.write_bytes(source)
        # A valid source cannot authorize a different generated reader.
        stubs = self.work / "commands"
        stubs.mkdir()
        sha = stubs / "sha256sum"
        sha.write_text('#!/bin/sh\ncase "$(readlink /proc/$$/fd/0)" in\n'
                       '  */inspect) printf "%064d  -\\n" 0; exit 0;;\n'
                       'esac\nexec "$REAL_SHA" "$@"\n')
        sha.chmod(0o755)
        env = dict(self.env, REAL_SHA=shutil.which("sha256sum"),
                   PATH=str(stubs) + os.pathsep + self.env["PATH"])
        wrong = self.command(*args, env=env)
        self.assertEqual((wrong.returncode, wrong.stdout), (1, b""))
        self.assertIn(b"AST reader executable hash mismatch", wrong.stderr)
        self.assertEqual(list(self.temps.iterdir()), [])

    def test_dump_ast_failure_and_conflicting_modes_leave_no_artifact(self):
        for flag in ("--check", "--run", "--dump-ir"):
            with self.subTest(flag=flag):
                failure = self.cli("--dump-ast", flag, self.source)
                self.assertEqual((failure.returncode, failure.stdout), (1, b""))
                self.assertIn(flag.encode(), failure.stderr)
        self.assertEqual(set(self.work.iterdir()), {self.source, self.temps})
        self.assertEqual(list(self.temps.iterdir()), [])

        def redirect():
            descriptor = os.open(self.source, os.O_RDONLY)
            os.dup2(descriptor, 1)
            os.close(descriptor)

        failure = self.cli("--dump-ast", self.source, preexec_fn=redirect)
        self.assertEqual((failure.returncode, failure.stdout), (74, b""))
        self.assertRegex(failure.stderr, rb"^inspect_ast\.nql:[0-9]+:[0-9]+: error\[C0R-006\]")
        self.assertNotIn(os.fsencode(self.source), failure.stderr)
        self.assertEqual(list(self.temps.iterdir()), [])

    def test_dump_ast_handles_escaped_workspace_name(self):
        for name in ("inspect\\here", "inspect\nhere"):
            with self.subTest(name=name):
                tmp = self.temps / name
                tmp.mkdir()
                result = self.cli("--dump-ast", self.source, env=dict(self.env, TMPDIR=str(tmp)))
                self.assertEqual((result.returncode, result.stderr), (0, b""))
                self.assertTrue(result.stdout.startswith(b"NQAF/4 "))
                self.assertEqual(list(tmp.iterdir()), [])

    def refuse_reader_cleanup(self):
        stub = self.work / "rm"
        stub.write_text('#!/bin/sh\nfor path in "$@"; do\n'
                        '  case "$path" in */reader.err) exit 73;; esac\n'
                        'done\nexec "$REAL_RM" "$@"\n')
        stub.chmod(0o755)
        return dict(self.env, REAL_RM=shutil.which("rm"),
                    PATH=str(self.work) + os.pathsep + self.env["PATH"])

    def test_dump_ast_reader_cleanup_refusal_names_remaining_file(self):
        result = self.command(WRAPPER, "--dump-ast", self.source, env=self.refuse_reader_cleanup())
        self.assertEqual(result.returncode, 1, result.stderr)
        self.assertTrue(result.stdout.startswith(b"NQAF/4 "))
        remaining, = self.temps.glob("c0-source.*/reader.err")
        self.assertIn(os.fsencode(remaining), result.stderr)
        self.assertEqual(list(remaining.parent.iterdir()), [remaining])

    def cancel_blocked_reader(self, *, direct=False, env=None, stderr=subprocess.PIPE,
                              inspection="--dump-ast"):
        self.source.write_bytes((WRAPPER.parent.parent / "inspect_ast.nql").read_bytes())
        argv, child = self.start_cli(inspection, self.source, direct=direct, env=env,
                                     pipesize=4096, stderr=stderr)
        # The reader writes a row at a time. One page fits many rows, but
        # the next whole row cannot fit once the free tail is too short.
        capacity = fcntl.fcntl(child.stdout, fcntl.F_GETPIPE_SZ)

        def queued():
            return struct.unpack("i", fcntl.ioctl(child.stdout, termios.FIONREAD, bytes(4)))[0]

        self.assertTrue(select.select([child.stdout], [], [], 30)[0], "no reader output")
        self.await_condition(lambda: queued() > capacity - 256, "reader pipe did not fill")
        owned = self.descendants(child.pid)
        self.assertGreaterEqual(len(owned), 1 if direct else 2, owned)
        started = time.monotonic()
        child.terminate()
        self.assertEqual(child.wait(timeout=15), 143)
        if stderr != subprocess.PIPE:
            # One residual-file report can block on this terminal. Allow
            # one second for it and three for scheduling and teardown.
            self.assertLess(time.monotonic() - started, 4)
        out, err = child.communicate(timeout=15)
        err = err or b""
        prefix = b"NQAF/15" if inspection == "--dump-ast" else b"NQIL/1 nqaf=15"
        self.assertTrue(out.startswith(prefix))
        self.assertGreater(len(out), capacity - 256)
        result = subprocess.CompletedProcess(argv, child.returncode, out, err)
        self.record(argv, self.work, result, signal=int(signal.SIGTERM), owned_pids=owned)
        self.await_condition(lambda: all(not Path(f"/proc/{pid}").exists() for pid in owned),
                             f"reader descendants remain: {owned}")
        return err

    def test_dump_ast_cancellation_reaps_reader_blocked_on_stdout(self):
        self.cancel_blocked_reader()
        self.assertEqual(list(self.temps.iterdir()), [])

    def test_dump_ast_cancellation_keeps_cleanup_diagnostics(self):
        err = self.cancel_blocked_reader(direct=True, env=self.refuse_reader_cleanup())
        remaining, = self.temps.glob("c0-source.*/reader.err")
        self.assertIn(os.fsencode(remaining), err)

    def test_dump_ast_cli_cancellation_keeps_cleanup_diagnostics(self):
        err = self.cancel_blocked_reader(env=self.refuse_reader_cleanup())
        remaining, = self.temps.glob("c0-source.*/reader.err")
        self.assertIn(os.fsencode(remaining), err)

    def test_dump_ast_tostop_respects_background_and_direct_diagnostics(self):
        self.source.write_bytes(b"fn main(){return 7}")
        for direct in (False, True):
            with self.subTest(direct=direct):
                result, start, _, finish, _ = self.controlling_terminal(
                    inspection="--dump-ast", tostop=True, direct=direct, background=True)
                self.assertEqual(start["foreground"], start["supervisor"])
                self.assertEqual(finish["stopped"], signal.SIGTTOU)
                self.assertEqual(finish["pending"], 0)
                self.assertEqual((result.returncode, result.stderr), (0, b""))
                self.assertTrue(result.stdout.startswith(b"NQAF/1 "))
                self.assertEqual(list(self.temps.iterdir()), [])
        for source, code in ((b"fn main(){", b"C0P-"),
                             (b"fn main(){return missing}", b"C0B-003")):
            self.source.write_bytes(source)
            result, start, _, finish, _ = self.controlling_terminal(
                inspection="--dump-ast", tostop=True, direct=True)
            self.assertEqual((result.returncode, result.stderr), (1, b""))
            self.assertIn(code, result.stdout)
            self.assertEqual(finish["foreground_before_reclaim"], start["driver"])
            self.assertEqual(list(self.temps.iterdir()), [])

    def test_dump_ast_cancels_without_draining_a_saturated_terminal(self):
        self.source.write_bytes((WRAPPER.parent.parent / "inspect_ast.nql").read_bytes())
        for direct in (False, True):
            for sig in (signal.SIGTERM, signal.SIGINT):
                with self.subTest(direct=direct, sig=sig):
                    prefix = [str(WRAPPER)] if direct else [str(ROOT / "nqlc"), "--backend", "canonical"]
                    argv = [*prefix, "--dump-ast", str(self.source)]
                    master, slave = pty.openpty()
                    try:
                        with subprocess.Popen(argv, cwd=self.work, env=self.env,
                                              stdin=subprocess.DEVNULL, stdout=slave, stderr=slave,
                                              start_new_session=True) as child:
                            try:
                                def pending():
                                    queued = fcntl.ioctl(master, termios.FIONREAD, bytes(4))
                                    return struct.unpack("i", queued)[0]
                                self.await_condition(lambda: pending() >= 2048,
                                                     "terminal queue did not fill")
                                with self.assertRaises(subprocess.TimeoutExpired):
                                    child.wait(timeout=0.25)
                                owned = self.descendants(child.pid)
                                child.send_signal(sig)
                                self.assertEqual(child.wait(timeout=5), 128 + sig)
                                self.assertGreater(pending(), 0)
                                out = os.read(master, 1024)
                                result = subprocess.CompletedProcess(argv, child.returncode, out, b"")
                                self.record(argv, self.work, result, signal=int(sig), owned_pids=owned)
                                self.assertTrue(out.startswith(b"NQAF/15"))
                                self.await_condition(
                                    lambda: all(not Path(f"/proc/{pid}").exists() for pid in owned),
                                    f"terminal relay remains: {owned}")
                            finally:
                                if child.poll() is None:
                                    for pid in self.descendants(child.pid):
                                        try:
                                            os.kill(pid, signal.SIGKILL)
                                        except ProcessLookupError:
                                            pass
                                    child.kill()
                    finally:
                        os.close(master)
                        os.close(slave)
                    self.assertEqual(list(self.temps.iterdir()), [])

    def test_optional_progress_preserves_published_and_runtime_status(self):
        def readonly():
            descriptor = os.open(self.source, os.O_RDONLY)
            os.dup2(descriptor, 2)
            os.close(descriptor)

        for flags in (("--time",), ("-v",), ("-v", "--time")):
            with self.subTest(flags=flags):
                self.output.write_bytes(b"prior")
                compiled = self.cli(*flags, self.source, "-o", self.output, preexec_fn=readonly)
                self.assertEqual((compiled.returncode, compiled.stdout), (0, b""))
                self.assertEqual(self.output.read_bytes()[:4], b"\x7fELF")
                run = self.cli(*flags, "--run", self.source, preexec_fn=readonly)
                self.assertEqual((run.returncode, run.stdout), (23, b"canonical\n"))
                self.assertEqual(list(self.temps.iterdir()), [])

    def test_dump_ast_consumes_diagnostics_before_terminal_copy(self):
        public, assets = self.installation(installed=True)
        wrapper = assets / WRAPPER.relative_to(ROOT)
        # Keep a successful compiler warning separate from the dump.
        wrapper.write_text("#!/bin/sh\nprintf 'input:warning\\n' >&2\nprintf 'sample\\n'\n")
        master, slave = pty.openpty()
        try:
            self.stop_terminal(master, slave)
            argv = [str(public / "nqlc"), "--backend", "canonical", "--dump-ast", str(self.source)]
            with subprocess.Popen(argv, env=self.env, cwd=self.work, start_new_session=True,
                                  stderr=subprocess.PIPE, stdout=slave) as child:
                try:
                    def copying():
                        for pid in self.descendants(child.pid):
                            try:
                                args = Path(f"/proc/{pid}/cmdline").read_bytes().split(b"\0")
                            except (FileNotFoundError, ProcessLookupError):
                                continue
                            if (os.path.basename(args[0]) == b"cat"
                                    and any(os.fsencode(self.temps) in a for a in args)):
                                return True
                        return False

                    self.await_condition(copying, "terminal relay did not start")
                    self.assertTrue(select.select([child.stderr], [], [], 0)[0],
                                    "warning must reach stderr before the stopped terminal")
                    diagnostics, = self.temps.glob("*/diagnostics")
                    self.assertEqual(diagnostics.read_bytes(), b"input:warning\n")
                    diagnostics.unlink()
                finally:
                    os.write(master, b"\x11")
                    _, err = child.communicate(timeout=15)
                self.assertEqual(child.returncode, 0, err)
                self.assertEqual(err, os.fsencode(self.source) + b":warning\n")
                self.assertTrue(select.select([master], [], [], 5)[0], "no terminal output")
                self.assertEqual(os.read(master, 128).rstrip(b"\r\n"), b"sample")
                self.assertEqual(list(self.temps.iterdir()), [])
        finally:
            os.close(master)
            os.close(slave)

    def test_dump_ast_terminal_read_failure_returns_io_error(self):
        # At the start of terminal replay substitute a directory. Opening it
        # succeeds on Linux, but the first read fails with EISDIR.
        harness = self.work / "terminal-fault.bash"
        harness.write_text(
            'set -T\n'
            'replace_stage() {\n'
            '    [[ "$1" == copy && -t 1 && ! -e "$MARKER" ]] || return 0\n'
            '    case "${FUNCNAME[1]:-}" in deliver|canonical_deliver) ;; *) return 0;; esac\n'
            '    local stage=""\n'
            '    case "$0" in\n'
            '        */compile-source.sh) stage="$source_path" ;;\n'
            '        */nqlc) stage="$TMP_DIR/inspection" ;;\n'
            '    esac\n'
            '    [[ -f "$stage" && "$stage" == "$TMPDIR/"* ]] || return 0\n'
            '    rm -- "$stage" && ln -s . "$stage" && echo injected > "$MARKER"\n'
            '}\n'
            'trap \'replace_stage "${1:-}"\' DEBUG\n'
        )
        marker = self.work / "injected"
        for direct in (False, True):
            with self.subTest(direct=direct):
                marker.unlink(missing_ok=True)
                env = dict(self.env, BASH_ENV=str(harness), MARKER=str(marker))
                master, slave = pty.openpty()
                try:
                    prefix = [str(WRAPPER)] if direct else [str(ROOT / "nqlc"), "--backend", "canonical"]
                    argv = [*prefix, "--dump-ast", str(self.source)]
                    r = subprocess.run(argv, env=env, cwd=self.work, stdout=slave,
                                       stderr=subprocess.PIPE, timeout=30)
                    self.assertTrue(marker.is_file(), r.stderr)
                    self.assertEqual(r.returncode, 74, r.stderr)
                    self.assertIn(b"cannot copy inspection output", r.stderr)
                    self.assertEqual(list(self.temps.iterdir()), [])
                finally:
                    os.close(master)
                    os.close(slave)

    def stop_terminal(self, master, slave):
        # Send XOFF through the master. A queue filled with dummy bytes can
        # regain room as the line discipline processes input asynchronously.
        mode = termios.tcgetattr(slave)
        mode[0] |= termios.IXON
        mode[6][termios.VSTOP] = b"\x13"
        mode[6][termios.VSTART] = b"\x11"
        termios.tcsetattr(slave, termios.TCSANOW, mode)
        os.write(master, b"\x13")
        self.await_condition(lambda: not select.select([], [slave], [], 0.05)[1],
                             "XOFF did not suspend output")

    def test_dump_ast_cancels_with_stopped_diagnostic_terminal(self):
        # Cancellation must not require a drain to reap the compiler.
        self.source.write_bytes(b"fn main(){return missing}")
        for direct in (False, True):
            for sig in (signal.SIGTERM, signal.SIGINT):
                with self.subTest(direct=direct, sig=sig):
                    master, slave = pty.openpty()
                    try:
                        self.stop_terminal(master, slave)
                        argv, child = self.start_cli("--dump-ast", self.source, direct=direct,
                                                     stderr=slave)
                        name = "reader.err" if direct else "diagnostics"
                        def captured():
                            return any(b"C0B-003" in f.read_bytes()
                                       for f in self.temps.glob("*/" + name))
                        self.await_condition(captured, "compiler did not reach diagnostic replay")
                        # The wrapper has its own group. Wait until it has
                        # yielded to the formatter in the calling group.
                        def relaying():
                            try:
                                return any(os.getpgid(pid) == child.pid
                                           for pid in self.descendants(child.pid))
                            except ProcessLookupError:
                                return False
                        self.await_condition(relaying, "diagnostic writer was not active")
                        with self.assertRaises(subprocess.TimeoutExpired):
                            child.wait(timeout=0.25)
                        owned = self.descendants(child.pid)
                        child.send_signal(sig)
                        self.assertEqual(child.wait(timeout=5), 128 + sig)
                        out, _ = child.communicate(timeout=5)
                        self.assertEqual(out, b"")
                        result = subprocess.CompletedProcess(argv, child.returncode, out, b"")
                        self.record(argv, self.work, result, signal=int(sig), owned_pids=owned)
                        self.await_condition(
                            lambda: all(not Path(f"/proc/{pid}").exists() for pid in owned),
                            f"diagnostic workers remain: {owned}")
                        self.assertEqual(list(self.temps.iterdir()), [])
                    finally:
                        os.write(master, b"\x11")
                        os.close(master)
                        os.close(slave)

    def test_dump_ast_cancels_pin_diagnostic_on_stopped_stderr(self):
        _, assets = self.installation(installed=True)
        wrapper = assets / WRAPPER.relative_to(ROOT)
        reader = wrapper.parent.parent / "inspect_ast.nql"
        reader.write_bytes(reader.read_bytes() + b"\n")
        marker = self.work / "pin-failure"
        harness = self.work / "pin-failure.bash"
        harness.write_text('set -T\ntrap \'case "$BASH_COMMAND" in '
                           'fail*"reader source hash mismatch"*) : > "$MARKER";; esac\' DEBUG\n')
        env = dict(self.env, BASH_ENV=str(harness), MARKER=str(marker))
        self.cancel_stopped_report(marker, env, direct=True, wrapper=wrapper)

    def cancel_stopped_report(self, marker, env, *, direct=False, wrapper=WRAPPER, flags=()):
        for sig in (signal.SIGTERM, signal.SIGINT):
            with self.subTest(sig=sig):
                marker.unlink(missing_ok=True)
                master, slave = pty.openpty()
                try:
                    self.stop_terminal(master, slave)
                    argv, child = self.start_cli(*flags, "--dump-ast", self.source, direct=direct,
                                                 wrapper=wrapper, env=env, stderr=slave)
                    self.await_condition(marker.exists, "expected terminal write not reached")
                    with self.assertRaises(subprocess.TimeoutExpired):
                        child.wait(timeout=0.3)
                    owned = self.descendants(child.pid)
                    child.send_signal(sig)
                    self.assertEqual(child.wait(timeout=5), 128 + sig)
                    out, _ = child.communicate(timeout=5)
                    if "--time" in flags:
                        self.assertTrue(out.startswith(b"NQAF/"))
                    else:
                        self.assertEqual(out, b"")
                    self.assertEqual(list(self.temps.iterdir()), [])
                    self.await_condition(lambda: all(not Path(f"/proc/{pid}").exists()
                                                     for pid in owned),
                                         f"diagnostic workers remain: {owned}")
                    self.record(argv, self.work, subprocess.CompletedProcess(
                        argv, child.returncode, out, b""), signal=int(sig), owned_pids=owned)
                finally:
                    os.write(master, b"\x11")
                    os.close(master)
                    os.close(slave)

    def test_dump_ast_cancels_hash_io_error_on_stopped_stderr(self):
        marker = self.work / "hash-error"
        harness = self.work / "hash-error.bash"
        harness.write_text(
            'sha256sum() {\n'
            '    if [[ /proc/$BASHPID/fd/0 -ef "$READER" ]]; then\n'
            '        : > "$MARKER"\n'
            '        command sha256sum < "$TMPDIR"\n'
            '    else\n'
            '        command sha256sum "$@"\n'
            '    fi\n'
            '}\n')
        env = dict(self.env, BASH_ENV=str(harness), MARKER=str(marker),
                   READER=str(WRAPPER.parent.parent / "inspect_ast.nql"))
        self.cancel_stopped_report(marker, env, direct=True)
        failed = self.command(WRAPPER, "--dump-ast", self.source, env=env)
        self.assertEqual((failed.returncode, failed.stdout), (1, b""))
        self.assertIn(b"cannot hash AST reader source", failed.stderr)

    def test_dump_ast_cancels_verbose_and_timing_on_stopped_stderr(self):
        marker = self.work / "progress"
        harness = self.work / "progress.bash"
        harness.write_text(
            'printf() {\n'
            '    if [[ -t 2 && "$*" == *"$MESSAGE"* ]]; then : > "$MARKER"; fi\n'
            '    builtin printf "$@"\n'
            '}\n')
        for flags, message in ((("-v",), "canonical compilation"),
                               (("--time",), "total:"),
                               (("-v", "--time"), "canonical compilation")):
            with self.subTest(flags=flags):
                env = dict(self.env, BASH_ENV=str(harness), MARKER=str(marker), MESSAGE=message)
                self.cancel_stopped_report(marker, env, flags=flags)

    def test_dump_ast_missing_diagnostics_are_io_errors(self):
        marker = self.work / "removed"
        harness = self.work / "remove-stage.bash"
        harness.write_text(
            'wait() {\n'
            '    local rc=0 stage=""\n'
            '    builtin wait "$@" || rc=$?\n'
            '    case "$DIRECT:$0" in\n'
            '        1:*/compile-source.sh) stage="$work/reader.err";;\n'
            '        0:*/nqlc) stage="$TMP_DIR/diagnostics";;\n'
            '    esac\n'
            '    if [[ -f "$stage" && ! -e "$MARKER" ]]; then\n'
            '        rm -- "$stage" && : > "$MARKER"\n'
            '    fi\n'
            '    return "$rc"\n'
            '}\n')
        for direct in (False, True):
            with self.subTest(direct=direct):
                marker.unlink(missing_ok=True)
                env = dict(self.env, BASH_ENV=str(harness), DIRECT=str(int(direct)), MARKER=str(marker))
                result = (self.command(WRAPPER, "--dump-ast", self.source, env=env)
                          if direct else self.cli("--dump-ast", self.source, env=env))
                self.assertTrue(marker.exists(), result.stderr)
                self.assertEqual(result.returncode, 74, result.stderr)
                self.assertEqual(list(self.temps.iterdir()), [])

    def test_dump_ast_diagnostic_partial_line_and_read_fault(self):
        # Replay a complete line followed by a partial one. On the fault
        # path redirect the second read to a PTY whose slave has closed.
        # Linux returns EIO. A third read would mean stale-line replay.
        self.source.write_bytes(b"fn main(){")
        harness = self.work / "diagnostic-read.bash"
        harness.write_text(
            'set -T\n'
            'inject() {\n'
            '    [[ "$1" == *_diagnostics && -t 2 && ! -v reads ]] || return 0\n'
            '    case "${FUNCNAME[1]:-}" in deliver|canonical_deliver) ;; *) return 0;; esac\n'
            '    local stage=""\n'
            '    case "$0" in\n'
            '        */compile-source.sh) stage="$work/reader.err";;\n'
            '        */nqlc) stage="$TMP_DIR/diagnostics";;\n'
            '        *) return 0;;\n'
            '    esac\n'
            '    printf "input:first\\nlast" > "$stage"\n'
            '    reads=0\n'
            '}\n'
            'read() {\n'
            '    if [[ -v reads && "$FAULT" == 1 ]]; then\n'
            '        reads=$((reads+1))\n'
            '        if ((reads == 2)); then\n'
            '            : > "$MARKER"\n'
            '            builtin read "$@" <&"$BROKEN" 2>/dev/null\n'
            '            return $?\n'
            '        fi\n'
            '        if ((reads > 2)); then exit 89; fi\n'
            '    fi\n'
            '    builtin read "$@"\n'
            '}\n'
            'trap \'inject "${1:-}"\' DEBUG\n')
        marker = self.work / "read-failed"
        for direct in (False, True):
            for fault in (False, True):
                with self.subTest(direct=direct, fault=fault):
                    master, slave = pty.openpty()
                    broken, other = pty.openpty()
                    os.close(other)
                    try:
                        marker.unlink(missing_ok=True)
                        env = dict(self.env, BASH_ENV=str(harness), BROKEN=str(broken),
                                   MARKER=str(marker), FAULT=str(int(fault)))
                        prefix = [WRAPPER] if direct else [ROOT / "nqlc", "--backend", "canonical"]
                        result = subprocess.run([*prefix, "--dump-ast", self.source], cwd=self.work,
                                                env=env, pass_fds=(broken,), stderr=slave,
                                                stdout=subprocess.PIPE, timeout=30)
                        # Release the last slave. A short pause between
                        # packets does not mean the terminal has drained.
                        os.close(slave)
                        slave = None
                        os.set_blocking(master, False)
                        chunks = bytearray()
                        deadline = time.monotonic() + 3
                        while len(chunks) < 4096:
                            remaining = deadline - time.monotonic()
                            if remaining <= 0 or not select.select([master], [], [], remaining)[0]:
                                self.fail("diagnostic terminal did not close")
                            try:
                                packet = os.read(master, min(16, 4096 - len(chunks)))
                            except BlockingIOError:
                                continue
                            except OSError as exc:
                                if exc.errno == errno.EIO:
                                    break
                                raise
                            if not packet:
                                break
                            chunks.extend(packet)
                        err = bytes(chunks).replace(b"\r\n", b"\n")
                        label = b"input" if direct else os.fsencode(self.source)
                        self.assertEqual(marker.exists(), fault, err)
                        self.assertEqual(err, label + b":first\n" + (b"" if fault else b"last\n"))
                        self.assertEqual(result.returncode, 74 if fault else 1)
                        self.assertEqual(result.stdout, b"")
                        self.assertEqual(list(self.temps.iterdir()), [])
                    finally:
                        os.close(broken)
                        os.close(master)
                        if slave is not None:
                            os.close(slave)

    def test_dump_ast_cancellation_bounds_cleanup_with_stopped_stderr(self):
        for direct in (False, True):
            with self.subTest(direct=direct):
                master, slave = pty.openpty()
                try:
                    self.stop_terminal(master, slave)
                    self.cancel_blocked_reader(direct=direct, env=self.refuse_reader_cleanup(),
                                               stderr=slave)
                    remaining, = self.temps.glob("c0-source.*/reader.err")
                    self.assertEqual(list(remaining.parent.iterdir()), [remaining])
                    remaining.unlink()
                    remaining.parent.rmdir()
                    self.assertEqual(list(self.temps.iterdir()), [])
                finally:
                    os.write(master, b"\x11")
                    os.close(master)
                    os.close(slave)

    def test_dump_ast_in_foreground_with_tostop(self):
        self.source.write_bytes(b"fn main(){return 7}")
        result, start, _, finish, _ = self.controlling_terminal(inspection="--dump-ast", tostop=True)
        self.assertEqual((result.returncode, result.stderr), (0, b""))
        self.assertTrue(result.stdout.startswith(b"NQAF/1 "))
        self.assertEqual(len(result.stdout.splitlines()), 4)
        self.assertEqual(finish["foreground_before_reclaim"], start["driver"])
        self.assertEqual(list(self.temps.iterdir()), [])

    def test_unsupported_options_fail_before_publication(self):
        options = [("-S",), ("-c",), ("--emit-ir",), ("--dump-ir",), ("--dump-ast",),
                   ("-g",), ("-O1",), ("-w",), ("-Werror",), ("-Wall",),
                   ("-Wno-todo",), ("--pedantic",), ("--save-temps",),
                   ("--error-format=json",), ("--max-errors=1",), ("-j", "2"),
                   ("-M",), ("--emit-ccdb",)]
        self.output.write_bytes(b"prior")
        self.output.chmod(0o750)
        for flags in options:
            with self.subTest(flags=flags):
                result = self.cli(*flags, self.source, "-o", self.output)
                self.assertNotEqual(result.returncode, 0)
                self.assertIn(flags[0].split("=")[0].encode(), result.stderr)
                self.assertEqual(self.output.read_bytes(), b"prior")
                self.assertEqual(stat.S_IMODE(self.output.stat().st_mode), 0o750)
                self.assertEqual(list(self.temps.iterdir()), [])

    def test_dry_run_invokes_no_compiler_runtime_or_temporary_allocation(self):
        stubs = self.work / "dry-run-tools"
        stubs.mkdir()
        marker = self.work / "dry-run-called-tool"
        for name in ("sha256sum", "qemu-x86_64", "mktemp"):
            path = stubs / name
            path.write_text('#!/bin/sh\nprintf "%s\\n" "$0" >> "$DRY_RUN_CALLED"\nexit 99\n')
            path.chmod(0o755)
        env = dict(self.env, PATH=str(stubs) + os.pathsep + self.env["PATH"],
                   DRY_RUN_CALLED=str(marker))
        result = self.cli("--dry-run", "--compiler-profile", "--run", self.source, env=env)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn(b"compile-source.sh", result.stderr)
        dry = self.cli("--dry-run", "--compiler-profile", "--dump-ast", self.source, env=env)
        self.assertEqual((dry.returncode, dry.stdout), (0, b""))
        self.assertIn(b"--compiler-profile --dump-ast", dry.stderr)
        self.assertNotIn(b"/program", dry.stderr)
        self.assertFalse(marker.exists(), marker.read_text() if marker.exists() else "")
        self.assertEqual(list(self.temps.iterdir()), [])

    def test_rejects_invalid_inputs_targets_and_multiple_units(self):
        legacy = self.work / "legacy.nq"
        legacy.write_text("fn main(){return 0}\n")
        for args in ((legacy,), (self.work / "missing.nql",), ("-",),
                     (self.source, legacy), ("--target=arm64", self.source),
                     ("--check", self.source, "-o", self.output)):
            with self.subTest(args=args):
                result = self.cli(*args)
                self.assertNotEqual(result.returncode, 0)
                self.assertFalse(self.output.exists())
                self.assertEqual(list(self.temps.iterdir()), [])

    def installation(self, *, installed=False):
        base = self.work / ("installed prefix" if installed else "repository copy")
        public = base / "bin" if installed else base
        assets = base / "lib/nolqu" if installed else base
        public.mkdir(parents=True, exist_ok=True)
        (assets / "tools").mkdir(parents=True, exist_ok=True)
        for name in ("nql", "nqlc"):
            shutil.copy2(ROOT / name, public / name)
        for name in ("VERSION", "CHANNEL"):
            shutil.copy2(ROOT / name, assets / name)
        for alias, target in (("nolqul", "nql"), ("nolqulc", "nqlc")):
            (public / alias).symlink_to(target)
        shutil.copytree(ROOT / "bootstrap", assets / "bootstrap")
        helper = ROOT / "tools/nql_c0_driver.sh"
        if helper.exists():
            shutil.copy2(helper, assets / "tools/nql_c0_driver.sh")
        return public, assets

    def test_relocated_install_uses_only_script_relative_canonical_assets(self):
        public, _ = self.installation(installed=True)
        env = dict(self.env, NOLQU_ROOT=str(ROOT))
        result = self.command(public / "nolqulc", "--backend", "canonical", self.source,
                              "-o", self.output, env=env)
        self.assertEqual(result.returncode, 0, result.stderr)
        executed = self.execute(self.output)
        self.assertEqual((executed.returncode, executed.stdout), (23, b"canonical\n"))

    def test_repeated_hardlinks_keep_public_installation_discoverable(self):
        public, _ = self.installation(installed=True)
        for original, alias in ((public / "nqlc", self.work / "first-driver-link"),
                                ((public / "nolqulc").resolve(), self.work / "second-driver-link")):
            subprocess.run(["ln", "--", str(original), str(alias)],
                           check=True, capture_output=True, timeout=5)
        result = self.command(public / "nolqulc", "--backend", "canonical", self.source,
                              "-o", self.output)
        self.assertEqual(result.returncode, 0, result.stderr)
        executed = self.execute(self.output)
        self.assertEqual((executed.returncode, executed.stdout), (23, b"canonical\n"))

    def test_pin_tampering_is_rejected_in_isolated_install(self):
        public, assets = self.installation(installed=True)
        stage = assets / "bootstrap/compiler/c0/x86_64-linux"
        self.output.write_bytes(b"prior")
        self.output.chmod(0o751)
        for name in ("c0-frontend.seed", "c0-backend.seed", "c0-frontend.sha256", "c0-backend.sha256"):
            with self.subTest(name=name):
                path = stage / name
                original = path.read_bytes()
                try:
                    path.write_bytes(original + b"tampered" if name.endswith("seed") else b"bad pin\n")
                    result = self.command(public / "nqlc", "--backend", "canonical",
                                          self.source, "-o", self.output)
                    self.assertEqual(result.returncode, 1, result.stderr)
                    self.assertRegex(result.stderr, rb"hash mismatch|invalid manifest")
                    self.assertEqual(self.output.read_bytes(), b"prior")
                    self.assertEqual(stat.S_IMODE(self.output.stat().st_mode), 0o751)
                finally:
                    path.write_bytes(original)

    def test_output_aliases_of_sources_components_and_public_tools_are_rejected(self):
        for installed in (False, True):
            public, assets = self.installation(installed=installed)
            compiled = self.command(public / "nqlc", "--backend", "canonical",
                                    self.source, "-o", self.output)
            self.assertEqual(compiled.returncode, 0, compiled.stderr)
            stage = assets / "bootstrap/compiler/c0/x86_64-linux"
            protected = [self.source, public / "nqlc", public / "nql", public / "nolqulc",
                         public / "nolqul", assets / "tools/nql_c0_driver.sh",
                         stage / "compile-source.sh", assets / "bootstrap/manifest.tsv",
                         assets / "bootstrap/compiler/c0/frontend.nql",
                         assets / "bootstrap/compiler/c0/backend.nql",
                         assets / "bootstrap/compiler/c0/inspect_ast.nql",
                         assets / "bootstrap/compiler/c0/inspect_ir.nql"]
            protected += [stage / ("c0-" + component + suffix)
                          for component in ("frontend", "backend") for suffix in (".seed", ".sha256")]
            for index, path in enumerate(protected):
                before = (path.read_bytes(), stat.S_IMODE(path.stat().st_mode))
                for kind in ("direct", "symlink", "hardlink"):
                    with self.subTest(installed=installed, path=path, kind=kind):
                        alias = self.work / f"alias-{installed}-{index}-{kind}"
                        if kind == "symlink":
                            alias.symlink_to(path)
                        elif kind == "hardlink":
                            subprocess.run(["ln", "--", str(path.resolve()), str(alias)],
                                           check=True, capture_output=True, timeout=5)
                        else:
                            alias = path
                        result = self.command(public / "nqlc", "--backend", "canonical",
                                              self.source, "-o", alias)
                        self.assertNotEqual(result.returncode, 0, result.stderr)
                        self.assertIn(b"output would replace", result.stderr)
                        self.assertEqual((path.read_bytes(), stat.S_IMODE(path.stat().st_mode)), before)
                        if kind == "symlink":
                            self.assertTrue(alias.is_symlink())
                        if kind == "hardlink":
                            self.assertTrue(os.path.samefile(path, alias))

    def test_missing_canonical_components_do_not_fall_back(self):
        public, assets = self.installation(installed=True)
        for path in (assets / "bootstrap/compiler/c0/x86_64-linux/c0-frontend.seed",
                     assets / "bootstrap/compiler/c0/x86_64-linux/compile-source.sh",
                     assets / "tools/nql_c0_driver.sh"):
            with self.subTest(path=path):
                hidden = path.with_name(path.name + ".hidden")
                path.rename(hidden)
                try:
                    result = self.command(public / "nqlc", "--backend", "canonical",
                                          self.source, "-o", self.output)
                    self.assertNotEqual(result.returncode, 0, result.stderr)
                    self.assertFalse(self.output.exists())
                    self.assertNotIn(b"R0", result.stderr)
                finally:
                    hidden.rename(path)

    def test_returned_canonical_status_never_selects_r0(self):
        public, assets = self.installation(installed=True)
        # Negative dispatch test only: a broken helper must not select R0.
        (assets / "tools/nql_c0_driver.sh").write_text(
            "run_canonical_pipeline() { return 37; }\n")
        result = self.command(public / "nqlc", "--backend", "canonical",
                              self.source, "-o", self.output)
        self.assertEqual(result.returncode, 37, result.stderr)
        self.assertEqual((result.stdout, result.stderr), (b"", b""))
        self.assertFalse(self.output.exists())

    def test_compile_check_run_and_errors_with_forbidden_host_tools(self):
        stubs = self.work / "forbidden"
        stubs.mkdir()
        marker = self.work / "forbidden-called"
        for name in ("nasm", "ld", "x86_64-linux-gnu-ld", "clang", "clang++", "llc",
                     "llvm-as", "llvm-link", "gcc", "cc", "python", "python3", "nqlc-r0"):
            path = stubs / name
            path.write_text('#!/bin/sh\nprintf "%s\\n" "$0" >> "$FORBIDDEN_CALLED"\nexit 99\n')
            path.chmod(0o755)
        env = dict(self.env, PATH=str(stubs) + os.pathsep + self.env["PATH"],
                   FORBIDDEN_CALLED=str(marker))
        for flags in (("-o", self.output), ("--check",), ("--run",)):
            with self.subTest(flags=flags):
                result = self.cli(self.source, *flags, env=env)
                expected = (23, b"canonical\n", b"") if "--run" in flags else (0, b"", b"")
                self.assertEqual((result.returncode, result.stdout, result.stderr), expected)
                self.assertFalse(marker.exists(), marker.read_text() if marker.exists() else "")
        # Rejection of JSON itself must not invoke Python's generic diagnostic path.
        rejected = self.cli("--error-format=json", self.source, "-o", self.output, env=env)
        self.assertNotEqual(rejected.returncode, 0)
        self.assertFalse(marker.exists())

    def descendants(self, pid):
        # Some Linux/proot installations expose stat but no task/children.
        # Derive the same real parent relationships without skipping checks.
        parents = {}
        for path in Path("/proc").glob("[0-9]*/stat"):
            try:
                text = path.read_text()
                fields = text[text.rfind(")") + 2:].split()
                parents.setdefault(int(fields[1]), []).append(int(path.parent.name))
            except (FileNotFoundError, ProcessLookupError):
                continue
        found = []
        pending = list(parents.get(pid, []))
        while pending:
            child = pending.pop()
            found.append(child)
            pending.extend(parents.get(child, []))
        return found

    def start_cli(self, *args, env=None, direct=False, pipesize=-1, stderr=subprocess.PIPE,
                  wrapper=WRAPPER):
        prefix = [str(wrapper)] if direct else [str(ROOT / "nqlc"), "--backend", "canonical"]
        argv = [*prefix, *map(str, args)]
        child = subprocess.Popen(argv, cwd=self.work, env=env or self.env,
                                 stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                 stderr=stderr, start_new_session=True, pipesize=pipesize)
        def emergency_cleanup():
            if child.poll() is None:
                child.send_signal(signal.SIGTERM)
                try:
                    child.communicate(timeout=10)
                except subprocess.TimeoutExpired:
                    child.kill()
                    child.communicate(timeout=10)
            else:
                child.communicate(timeout=10)
        self.addCleanup(emergency_cleanup)
        return argv, child

    def controlling_terminal(self, action=None, *, wait_for_foreground=False, ready_path=None,
                             inspection=None, tostop=False, direct=False, background=False):
        """An outer session owner observes the real CLI's controlling PTY."""
        mode = inspection or "--run"
        argv = [str(ROOT / "nqlc"), "--backend", "canonical", mode, str(self.source)]
        if direct:
            argv = [str(WRAPPER), mode, str(self.source)]
        bound_paths = [ROOT / "nqlc", ROOT / "tools/nql_c0_driver.sh", WRAPPER,
                       self.source, WRAPPER.parent / "c0-frontend.seed",
                       WRAPPER.parent / "c0-backend.seed"]
        if inspection:
            reader = "inspect_ast.nql" if inspection == "--dump-ast" else "inspect_ir.nql"
            bound_paths.append(WRAPPER.parent.parent / reader)
        session_utility = shutil.which("setsid", path=self.env["PATH"])
        if session_utility:
            bound_paths.append(Path(session_utility))
        bindings = {str(path): {"sha256": hashlib.sha256(path.read_bytes()).hexdigest(),
                               "size": path.stat().st_size,
                               "mode": oct(stat.S_IMODE(path.stat().st_mode))}
                    for path in bound_paths}
        source_text = self.source.read_text()
        def snapshot(pid):
            directory = Path(f"/proc/{pid}")
            text = (directory / "stat").read_text()
            fields = text[text.rfind(")") + 2:].split()
            return {"pid": pid, "state": fields[0], "parent": int(fields[1]),
                    "pgrp": int(fields[2]), "session": int(fields[3]),
                    "tty": int(fields[4]), "foreground": int(fields[5]),
                    "argv": [p.decode(errors="replace") for p in
                             (directory / "cmdline").read_bytes().split(b"\0")[:-1]],
                    "stdin": os.readlink(directory / "fd/0"),
                    "signals": [line for line in (directory / "status").read_text().splitlines()
                                if line.startswith(("SigBlk:", "SigIgn:", "SigCgt:"))]}
        master, slave = pty.openpty()
        attributes = termios.tcgetattr(slave)
        attributes[1] &= ~termios.ONLCR
        attributes[3] &= ~termios.ECHO
        if tostop:
            attributes[3] |= termios.TOSTOP
        termios.tcsetattr(slave, termios.TCSANOW, attributes)
        meta_r, meta_w = os.pipe()
        error_r, error_w = os.pipe()
        control_r, control_w = os.pipe()
        gate_r, gate_w = os.pipe()
        supervisor = os.fork()
        if supervisor == 0:
            driver = None
            try:
                for fd in (meta_r, error_r, control_w):
                    os.close(fd)
                if not background:
                    os.close(master)
                os.setsid()
                fcntl.ioctl(slave, termios.TIOCSCTTY, 0)
                signal.signal(signal.SIGTTOU, signal.SIG_IGN)
                owner = os.getpgrp()
                os.tcsetpgrp(slave, owner)
                def event(kind, **data):
                    os.write(meta_w, (json.dumps(dict(kind=kind, **data)) + "\n").encode())
                driver = os.fork()
                if driver == 0:
                    os.close(meta_w)
                    os.close(control_r)
                    os.close(gate_w)
                    if background:
                        os.close(master)
                    os.setpgid(0, 0)
                    for sig in (signal.SIGHUP, signal.SIGINT, signal.SIGTERM,
                                signal.SIGTTIN, signal.SIGTTOU, signal.SIGTSTP):
                        signal.signal(sig, signal.SIG_DFL)
                    os.dup2(slave, 0)
                    os.dup2(slave, 1)
                    os.dup2(slave if direct else error_w, 2)
                    if os.read(gate_r, 1) != b"g":
                        os._exit(125)
                    os.chdir(self.work)
                    os.execve(argv[0], argv, self.env)
                os.close(gate_r)
                os.setpgid(driver, driver)
                if not background:
                    os.tcsetpgrp(slave, driver)
                stopped = pending = None
                event("start", supervisor=owner, driver=driver, session=os.getsid(0),
                      tty=os.ttyname(slave), stdin_isatty=os.isatty(slave),
                      foreground=os.tcgetpgrp(slave))
                os.write(gate_w, b"g")
                os.close(gate_w)
                observe_requested = False
                last_foreground = driver
                while True:
                    if select.select([control_r], [], [], 0.01)[0]:
                        if os.read(control_r, 1) == b"O":
                            observe_requested = True
                    if observe_requested and (not wait_for_foreground or os.tcgetpgrp(slave) != driver):
                        mode = termios.tcgetattr(slave)
                        event("observed", foreground=os.tcgetpgrp(slave),
                              local_flags=mode[3], intr=mode[6][termios.VINTR].hex())
                        observe_requested = False
                    foreground = os.tcgetpgrp(slave)
                    if foreground != last_foreground:
                        event("foreground", foreground=foreground)
                        last_foreground = foreground
                    done, status = os.waitpid(driver, os.WNOHANG | os.WUNTRACED)
                    if done and os.WIFSTOPPED(status):
                        event("stopped", signal=os.WSTOPSIG(status), foreground=os.tcgetpgrp(slave))
                        if background and stopped is None:
                            stopped = os.WSTOPSIG(status)
                            pending = struct.unpack("i", fcntl.ioctl(master, termios.FIONREAD, bytes(4)))[0]
                            os.tcsetpgrp(slave, driver)
                            os.killpg(driver, signal.SIGCONT)
                        continue
                    if done:
                        break
                before = os.tcgetpgrp(slave)
                os.tcsetpgrp(slave, owner)
                event("finish", returncode=os.waitstatus_to_exitcode(status),
                      stopped=stopped, pending=pending,
                      foreground_before_reclaim=before,
                      foreground_after_reclaim=os.tcgetpgrp(slave))
                os._exit(0)
            except BaseException as exc:
                try:
                    os.write(meta_w, (json.dumps({"kind": "error", "error": repr(exc)}) + "\n").encode())
                    if driver:
                        os.killpg(driver, signal.SIGKILL)
                        os.waitpid(driver, 0)
                finally:
                    os._exit(125)
        for fd in (slave, meta_w, error_w, control_r, gate_r, gate_w):
            os.close(fd)
        events, processes = [], []
        out, err, metadata = bytearray(), bytearray(), bytearray()
        opened = {master, meta_r, error_r}
        requested = acted = timed_out = False
        start = finish = observed = None
        payload = b"Z\n" if action is None and not inspection else b"\x03" if action == "terminal-int" else b""
        deadline = time.monotonic() + 30
        try:
            while opened and time.monotonic() < deadline:
                # Leave the short background fixture queued until the
                # supervisor has measured any output preceding SIGTTOU.
                watched = opened - {master} if background and not finish and meta_r in opened else opened
                for fd in select.select(list(watched), [], [], 0.05)[0]:
                    try:
                        data = os.read(fd, 65536)
                    except OSError as exc:
                        if exc.errno != errno.EIO:
                            raise
                        data = b""
                    if not data:
                        opened.remove(fd)
                    elif fd == master:
                        out.extend(data)
                    elif fd == error_r:
                        err.extend(data)
                    else:
                        metadata.extend(data)
                        while b"\n" in metadata:
                            line, _, rest = metadata.partition(b"\n")
                            metadata = bytearray(rest)
                            entry = json.loads(line)
                            events.append(entry)
                            if entry["kind"] == "start":
                                start = entry
                            elif entry["kind"] == "observed":
                                observed = entry
                            elif entry["kind"] == "finish":
                                finish = entry
                if (b"ready\n" in out or ready_path and ready_path.exists()) and not requested:
                    requested = True
                    try:
                        os.write(control_w, b"O")
                    except BrokenPipeError:
                        pass
                if requested and (observed or finish) and not acted:
                    acted = True
                    if start:
                        for pid in self.descendants(start["driver"]):
                            try:
                                processes.append(snapshot(pid))
                            except (ProcessLookupError, FileNotFoundError):
                                pass
                    if payload:
                        os.write(master, payload)
                    elif start:
                        try:
                            os.kill(start["driver"], action)
                        except ProcessLookupError:
                            pass
                    deadline = time.monotonic() + 8
            timed_out = bool(opened)
            if timed_out:
                state = []
                for pid in self.descendants(supervisor):
                    try:
                        state.append(snapshot(pid))
                    except (ProcessLookupError, FileNotFoundError):
                        pass
                events.append({"kind": "timeout", "processes": state})
        finally:
            # On a failing regression, terminate only this test's descendants.
            groups = set()
            for pid in self.descendants(supervisor):
                try:
                    groups.add(os.getpgid(pid))
                except ProcessLookupError:
                    pass
            if timed_out:
                groups.add(supervisor)
            for group in groups:
                if group != os.getpgrp():
                    try:
                        os.killpg(group, signal.SIGKILL)
                    except ProcessLookupError:
                        pass
            os.waitpid(supervisor, 0)
            for fd in (master, meta_r, error_r, control_w):
                os.close(fd)
        code = finish["returncode"] if finish and not timed_out else 124
        result = subprocess.CompletedProcess(argv, code, bytes(out), bytes(err))
        self.record(argv, self.work, result, input=payload, controlling_pty=True,
                    events=events, runtime_processes=processes, timed_out=timed_out,
                    executed_file_identities=bindings, source_text=source_text,
                    session_utility=session_utility,
                    remaining_owned_pids=[p["pid"] for p in processes if Path(f"/proc/{p['pid']}").exists()],
                    remaining_temporary_paths=[str(p) for p in self.temps.iterdir()],
                    driver_signal=int(action) if isinstance(action, signal.Signals) else action)
        return result, start, observed, finish, processes

    def test_controlling_terminal_input_and_foreground_restored(self):
        self.source.write_text(TTY_SOURCE)
        result, start, observed, finish, processes = self.controlling_terminal()
        self.assertEqual((result.returncode, result.stdout, result.stderr),
                         (23, b"ready\nZ\n", b""))
        self.assertTrue(start["stdin_isatty"])
        self.assertEqual(observed["foreground"], start["driver"])
        self.assertEqual(len(processes), 1, processes)
        native = processes[0]
        self.assertEqual((native["parent"], native["stdin"], native["tty"]),
                         (start["driver"], start["tty"], 0))
        self.assertEqual((native["session"], native["pgrp"]), (native["pid"], native["pid"]))
        self.assertEqual(finish["foreground_before_reclaim"], start["driver"])
        self.assertEqual(finish["foreground_after_reclaim"], start["supervisor"])
        self.assertEqual(list(self.temps.iterdir()), [])

    def test_controlling_terminal_ownership_and_cleanup_on_signals(self):
        self.source.write_text(TTY_SOURCE)
        for action, status in ((signal.SIGHUP, 129), (signal.SIGINT, 130),
                               (signal.SIGTERM, 143), ("terminal-int", 130)):
            with self.subTest(action=action):
                result, start, observed, finish, processes = self.controlling_terminal(action)
                self.assertEqual(result.returncode, status, result.stderr)
                self.assertEqual((result.stdout, result.stderr), (b"ready\n", b""))
                self.assertEqual(observed["foreground"], start["driver"])
                self.assertEqual(len(processes), 1, processes)
                self.assertEqual(processes[0]["parent"], start["driver"])
                self.assertEqual((processes[0]["session"], processes[0]["pgrp"]),
                                 (processes[0]["pid"], processes[0]["pid"]))
                self.assertEqual(finish["foreground_before_reclaim"], start["driver"])
                self.assertEqual(finish["foreground_after_reclaim"], start["supervisor"])
                self.assertTrue(all(not Path(f"/proc/{p['pid']}").exists() for p in processes))
                self.assertEqual(list(self.temps.iterdir()), [])

    def test_fast_terminal_program_keeps_status_and_foreground(self):
        self.source.write_text("fn main(){return 23}\n")
        result, start, _, finish, _ = self.controlling_terminal()
        self.assertEqual((result.returncode, result.stdout, result.stderr), (23, b"", b""))
        self.assertEqual(finish["foreground_before_reclaim"], start["driver"])
        self.assertEqual(finish["foreground_after_reclaim"], start["supervisor"])
        self.assertEqual(list(self.temps.iterdir()), [])

    def path_without_setsid(self):
        directory = self.work / "without-setsid"
        directory.mkdir()
        for name in ("bash", "readlink", "dirname", "head", "tr", "date", "uname", "mktemp",
                     "sha256sum", "cat", "chmod", "rm", "rmdir", "mv", "qemu-x86_64"):
            target = shutil.which(name)
            if target:
                (directory / name).symlink_to(target)
        self.assertIsNone(shutil.which("setsid", path=str(directory)))
        return dict(self.env, PATH=str(directory))

    def test_missing_setsid_rejects_terminal_run_without_fallback(self):
        self.env = self.path_without_setsid()
        self.source.write_text(TTY_SOURCE)
        result, start, _, finish, processes = self.controlling_terminal()
        self.assertEqual(result.returncode, 1, result.stderr)
        self.assertIn(b"setsid (util-linux) is required", result.stderr)
        self.assertNotIn(b"R0", result.stderr)
        self.assertEqual((result.stdout, processes), (b"", []))
        self.assertEqual(finish["foreground_before_reclaim"], start["driver"])
        self.assertEqual(list(self.temps.iterdir()), [])

    def test_setsid_not_required_for_compile_check_or_piped_run(self):
        env = self.path_without_setsid()
        for flags, status, out in ((("-o", self.output), 0, b""),
                                  (("--check",), 0, b""),
                                  (("--run",), 23, b"canonical\n")):
            with self.subTest(flags=flags):
                result = self.cli(self.source, *flags, env=env)
                self.assertEqual((result.returncode, result.stdout, result.stderr), (status, out, b""))

    def test_terminal_signal_before_setsid_establishes_its_group(self):
        self.source.write_text(TTY_SOURCE)
        directory = self.work / "delayed-setsid"
        directory.mkdir()
        marker = self.work / "setsid-started"
        gate = self.work / "setsid-gate"
        os.mkfifo(gate)
        shim = directory / "setsid"
        shim.write_text('#!/bin/bash\nprintf "%s\\n" "$BASHPID" > "$SETSID_STARTED"\n'
                        'IFS= read -r token < "$SETSID_GATE"\nexec "$REAL_SETSID" "$@"\n')
        shim.chmod(0o755)
        self.env.update(REAL_SETSID=shutil.which("setsid"), SETSID_STARTED=str(marker),
                        SETSID_GATE=str(gate),
                        PATH=str(directory) + os.pathsep + self.env["PATH"])
        for sig, status in ((signal.SIGHUP, 129), (signal.SIGINT, 130), (signal.SIGTERM, 143)):
            with self.subTest(signal=sig):
                marker.unlink(missing_ok=True)
                result, start, observed, finish, processes = self.controlling_terminal(sig, ready_path=marker)
                self.assertEqual(result.returncode, status, result.stderr)
                self.assertTrue(all(not Path(f"/proc/{p['pid']}").exists() for p in processes))
                self.assertEqual(list(self.temps.iterdir()), [])
                self.assertEqual(observed["foreground"], start["driver"])
                self.assertEqual(len(processes), 1, processes)
                self.assertEqual(processes[0]["pid"], int(marker.read_text()))
                self.assertEqual(processes[0]["pgrp"], start["driver"])
                self.assertEqual(processes[0]["session"], start["session"])
                self.assertIn(str(shim), processes[0]["argv"])
                self.assertEqual(finish["foreground_before_reclaim"], start["driver"])

    def await_condition(self, predicate, message):
        deadline = time.monotonic() + 15
        while time.monotonic() < deadline:
            value = predicate()
            if value:
                return value
            time.sleep(0.02)
        self.fail(message)

    def test_runtime_arguments_after_double_dash_are_verbatim(self):
        self.source.write_text(READY_SOURCE)
        arguments = ["space arg", "", "@literal-response", "--flag"]
        argv, child = self.start_cli("--run", self.source, "--", *arguments)
        self.assertTrue(select.select([child.stdout], [], [], 15)[0], "program did not start")
        ready = child.stdout.read(6)
        self.assertEqual(ready, b"ready\n")
        processes = [Path(f"/proc/{pid}/cmdline").read_bytes().split(b"\0")[:-1]
                     for pid in self.descendants(child.pid)]
        self.assertTrue(any(cmd[-4:] == [arg.encode() for arg in arguments] for cmd in processes), processes)
        out, err = child.communicate(b"x", timeout=15)
        result = subprocess.CompletedProcess(argv, child.returncode, ready + out, err)
        self.record(argv, self.work, result, input=b"x", observed_process_arguments=[
            [part.decode(errors="replace") for part in cmd] for cmd in processes])
        self.assertEqual((child.returncode, ready + out, err), (1, b"ready\n", b""))
        self.assertEqual(list(self.temps.iterdir()), [])

    def test_signals_reap_real_runtime_and_remove_temporary_output(self):
        self.source.write_text(READY_SOURCE)
        for sig, expected in ((signal.SIGHUP, 129), (signal.SIGINT, 130), (signal.SIGTERM, 143)):
            with self.subTest(signal=sig):
                argv, child = self.start_cli("--run", self.source)
                self.assertTrue(select.select([child.stdout], [], [], 15)[0], "program did not start")
                ready = child.stdout.read(6)
                self.assertEqual(ready, b"ready\n")
                owned = self.descendants(child.pid)
                self.assertTrue(owned)
                child.send_signal(sig)
                out, err = child.communicate(timeout=15)
                result = subprocess.CompletedProcess(argv, child.returncode, ready + out, err)
                self.record(argv, self.work, result, signal=int(sig), owned_pids=owned)
                self.assertEqual(child.returncode, expected, err)
                self.assertTrue(all(not Path(f"/proc/{pid}").exists() for pid in owned), owned)
                self.assertEqual(list(self.temps.iterdir()), [])

    def test_signals_reap_compiler_wrapper_descendants_and_candidates(self):
        # Delay chmod after actual pinned compilation, so wrapper workspace,
        # candidate and an owned grandchild all exist when interrupted.
        stubs = self.work / "delay"
        stubs.mkdir()
        marker = self.work / "chmod-active"
        delay = stubs / "chmod"
        delay.write_text('#!/bin/bash\nprintf "%s\\n" "$$" > "$CHMOD_ACTIVE"\nsleep 30 &\nwait\n')
        delay.chmod(0o755)
        env = dict(self.env, PATH=str(stubs) + os.pathsep + self.env["PATH"], CHMOD_ACTIVE=str(marker))
        for sig, expected in ((signal.SIGHUP, 129), (signal.SIGINT, 130), (signal.SIGTERM, 143)):
            with self.subTest(signal=sig):
                marker.unlink(missing_ok=True)
                argv, child = self.start_cli("--check", self.source, env=env)
                self.await_condition(marker.exists, "wrapper did not reach chmod")
                owned = self.descendants(child.pid)
                self.assertGreaterEqual(len(owned), 3)
                child.send_signal(sig)
                out, err = child.communicate(timeout=15)
                result = subprocess.CompletedProcess(argv, child.returncode, out, err)
                self.record(argv, self.work, result, signal=int(sig), owned_pids=owned)
                self.assertEqual(child.returncode, expected, err)
                self.await_condition(lambda: all(not Path(f"/proc/{pid}").exists() for pid in owned),
                                     f"owned descendants remain: {owned}")
                self.assertEqual(list(self.temps.iterdir()), [])


if __name__ == "__main__":
    unittest.main()
