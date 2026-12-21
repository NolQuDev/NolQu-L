"""Bounded proof-producer controls. No compiler generation is built here."""

from contextlib import ExitStack, contextmanager
import errno
import json
import os
from pathlib import Path
import select
import signal
import subprocess
import threading
import sys
import tempfile
import textwrap
import unittest
from unittest import mock

import test_c0_component_generations as generations


REQUIRED_SELECTORS = (
    "test_c0_never.NeverTests.test_generation_never_and_bang_contract",
    "test_c0_never_frontend.NeverFrontendTests.test_bang_token_boundaries",
    "test_c0_signatures.SignatureTests.test_generation_signature_contract",
    "test_c0_byte_access.ByteAccessTests.test_generation_byte_access_contract",
    "test_c0_lowering.CanonicalIrTests.test_generation_lowering_contract",
    "test_c0_local_buffers.LocalBufferTests.test_generation_local_buffer_contract",
)


class CaptureStorageTests(unittest.TestCase):
    """Exercise the three real record paths without running a compiler."""

    def setUp(self):
        folder = tempfile.TemporaryDirectory(prefix="capture-")
        self.addCleanup(folder.cleanup)
        self.case = generations.GenerationCase(methodName="runTest")
        self.case.work = Path(folder.name)
        with mock.patch.dict(os.environ, C031_WORK=folder.name):
            self.evidence = generations.Evidence("records", {})
        self.case.evidence = self.evidence
        self.addCleanup(self.evidence.close)
        self.image = (generations.STAGE / "c0-backend.seed").read_bytes().ljust(4 << 20, b"\0")

    def test_zero_blocks_do_not_require_duplicate_writes(self):
        # Count requested writes, not allocated blocks. Some filesystems
        # materialize a hole even when the producer skips the entire range.
        original = Path.open
        counts = {}

        def measured(path, mode="r", *args, **kwargs):
            stream = original(path, mode, *args, **kwargs)
            if "b" in mode and ("w" in mode or "x" in mode):
                write = stream.write

                def counted(data):
                    counts[path] = counts.get(path, 0) + len(data)
                    return write(data)

                stream.write = counted
            return stream

        with mock.patch.object(Path, "open", measured):
            run = subprocess.CompletedProcess(["builder"], 0, self.image, b"")
            self.evidence.observed("built", "builder", b"", run, 0.01, 2)
            exe = self.case.executable("generated", self.image)
        raw = self.evidence.path / "000-built.stdout"
        saved = self.evidence.path / "generated.artifact"
        for path in (raw, saved, exe):
            self.assertEqual(path.read_bytes(), self.image)
            self.assertLess(counts[path], len(self.image) // 2)
        self.assertEqual(self.evidence.receipt["stages"][0]["stdout"],
                         generations.fingerprint(self.image))
        self.assertEqual(self.evidence.seals[exe], generations.fingerprint(self.image))
        exe.write_bytes(b"changed")
        with self.assertRaisesRegex(AssertionError, "artifact identity"):
            self.evidence.read_artifact(exe)
        self.assertEqual(raw.read_bytes(), self.image)
        self.assertEqual(saved.read_bytes(), self.image)

    def test_partial_tail_and_interior_bytes(self):
        for index, data in enumerate((self.image + b"tail\0", self.image[:-1] + b"x",
                                      b"\x7fELF" + b"\xff" * (4 << 20),
                                      b"wire" + self.image, b"", b"\x7fELF\0")):
            with self.subTest(index=index):
                path = self.evidence.artifact(f"binary-{index}", data)
                self.assertEqual(path.read_bytes(), data)

    def test_builder_output_is_checked_in_place(self):
        output = self.case.work / "A1-backend"
        output.write_bytes(self.image)
        with mock.patch.object(Path, "read_bytes", side_effect=(self.image, self.image + b"x")):
            with self.assertRaisesRegex(AssertionError, "builder output changed"):
                self.case.executable(output.name, from_builder=True)
        self.assertEqual(output.read_bytes(), self.image)
        self.assertNotIn(output, self.evidence.seals)
        self.assertNotIn(output.name, self.evidence.receipt["artifacts"])
        self.assertEqual(self.case.executable(output.name, from_builder=True), output)
        self.assertEqual(self.evidence.seals[output], generations.fingerprint(self.image))

        linked = self.case.work / "A2-backend"
        linked.symlink_to(output.name)
        with mock.patch.object(Path, "read_bytes") as read:
            with self.assertRaisesRegex(AssertionError, "invalid builder output"):
                self.case.executable(linked.name, from_builder=True)
            read.assert_not_called()
        self.assertNotIn(linked, self.evidence.seals)
        self.assertNotIn(linked.name, self.evidence.receipt["artifacts"])
        self.assertEqual(self.evidence.read_artifact(output), self.image)

    def test_builder_rejects_multiple_links_and_invalid_size_before_read(self):
        # Native Termux may not expose os.link. Use the same metadata
        # boundary on every host, without creating a second filesystem link.
        name = "A1-frontend"
        for links, size in ((2, len(self.image)), (1, 0), (1, 63), (1, 8388609)):
            with self.subTest(links=links, size=size):
                metadata = mock.Mock(st_mode=0o100700, st_size=size, st_nlink=links)
                with (mock.patch.object(Path, "lstat", return_value=metadata),
                      mock.patch.object(Path, "read_bytes") as read):
                    with self.assertRaises(AssertionError):
                        self.case.executable(name, from_builder=True)
                    read.assert_not_called()
        self.assertEqual(self.evidence.seals, {})
        self.assertEqual(self.evidence.receipt["artifacts"], {})

    def test_failed_capture_leaves_partial_evidence_unsealed(self):
        # Simulate an interrupted readback after the output has been closed.
        run = subprocess.CompletedProcess(["builder"], 74, self.image, b"write failed")
        with mock.patch.object(Path, "read_bytes", side_effect=OSError("readback failed")):
            with self.assertRaisesRegex(OSError, "readback failed"):
                self.evidence.observed("partial", "builder", b"src", run, 0.01, 2)
        self.assertEqual(self.evidence.receipt["stages"], [])
        prefix = self.evidence.path / "000-partial"
        self.assertEqual(prefix.with_suffix(".stdin").read_bytes(), b"src")
        self.assertEqual(prefix.with_suffix(".stdout").read_bytes(), self.image)
        self.assertEqual(prefix.with_suffix(".stderr").read_bytes(), b"write failed")
        record = self.rejected("partial", "stdout")
        self.assertEqual(record["returncode"], 74)
        self.assertIs(record["timed_out"], False)
        self.assertEqual(record["stderr"], generations.fingerprint(b"write failed"))
        with self.assertRaises(FileExistsError):
            self.evidence.observed("partial", "builder", b"new", run, 0.01, 2)
        self.assertEqual(prefix.with_suffix(".stdin").read_bytes(), b"src")
        self.assertEqual(self.evidence.receipt["stages"], [])

    def rejected(self, label, stream):
        receipt = json.loads((self.evidence.path / "receipt.json").read_bytes())
        self.assertEqual(receipt["stages"], [])
        self.assertIs(receipt["component_generations_verified"], False)
        rejection, = receipt["rejections"]
        self.assertEqual(list(rejection["capture_errors"]), [stream])
        self.assertEqual(rejection["stage"]["label"], label)
        return rejection["stage"]

    def test_receipt_failure_keeps_the_original_capture_error(self):
        run = subprocess.CompletedProcess(["builder"], 74, b"", b"failed")
        with (mock.patch.object(generations, "store_capture",
                                side_effect=OSError(errno.EIO, "capture")),
              mock.patch.object(os, "replace", side_effect=OSError(errno.ENOSPC, "receipt"))):
            with self.assertRaises(OSError) as caught:
                self.evidence.observed("partial", "builder", b"src", run, 0.01, 2)
        self.assertEqual(caught.exception.errno, errno.EIO)
        self.assertEqual(caught.exception.__cause__.errno, errno.ENOSPC)
        rejection, = self.evidence.receipt["rejections"]
        self.assertEqual(set(rejection["capture_errors"]), {"stdin", "stdout", "stderr"})
        self.assertEqual(self.evidence.receipt["stages"], [])

    def test_timeout_remains_primary_when_a_stream_fails(self):
        program = generations.STAGE / "c0-backend.seed"
        timeout = subprocess.TimeoutExpired([str(program)], 3, output=self.image,
                                            stderr=b"partial error")
        original = Path.read_bytes

        def read(path):
            if path.suffix == ".stdout":
                raise OSError("readback failed")
            return original(path)

        with (mock.patch.object(generations, "run_native", side_effect=timeout),
              mock.patch.object(Path, "read_bytes", read)):
            with self.assertRaises(subprocess.TimeoutExpired) as caught:
                self.evidence.run("slow", program, b"src", timeout=3)
        self.assertIs(caught.exception, timeout)
        self.assertIsInstance(timeout.__cause__, OSError)
        record = self.rejected("slow", "stdout")
        self.assertIsNone(record["returncode"])
        self.assertIs(record["timed_out"], True)
        self.assertEqual(record["timeout_seconds"], 3)
        self.assertEqual(record["stdout"], generations.fingerprint(self.image))
        self.assertEqual(Path(record["prefix"] + ".stderr").read_bytes(), b"partial error")

    def test_launch_error_stays_primary_when_a_sealed_input_changes(self):
        program = self.case.work / "fixture"
        program.write_bytes(b"original")
        self.evidence.seals[program] = generations.fingerprint(program.read_bytes())
        denied = PermissionError(errno.EACCES, "failed launch")

        def deny(*args, **kwargs):
            program.write_bytes(b"changed")
            raise denied

        with mock.patch.object(generations, "run_native", side_effect=deny):
            with self.assertRaises(PermissionError) as caught:
                self.evidence.run("cannot-launch", program)
        self.assertIs(caught.exception, denied)
        self.assertIsInstance(denied.__cause__, AssertionError)
        self.assertIn("artifact identity changed", str(denied.__cause__))
        self.assertEqual(self.evidence.receipt["stages"], [])
        self.assertEqual(self.evidence.receipt["rejections"][0]["path"], str(program))
        self.assertIs(self.evidence.receipt["component_generations_verified"], False)

    def test_post_run_identity_error_cannot_hide_timeout_or_capture_failure(self):
        program = self.case.work / "fixture"
        program.write_bytes(b"original")
        self.evidence.seals[program] = generations.fingerprint(program.read_bytes())
        timeout = subprocess.TimeoutExpired([str(program)], 3, output=self.image)

        def expire(*args, **kwargs):
            program.write_bytes(b"changed")
            raise timeout

        with (mock.patch.object(generations, "run_native", side_effect=expire),
              mock.patch.object(generations, "store_capture", side_effect=OSError(errno.EIO, "capture"))):
            with self.assertRaises(subprocess.TimeoutExpired) as caught:
                self.evidence.run("late", program, timeout=3)
        self.assertIs(caught.exception, timeout)
        errors = self.evidence.receipt["rejections"]
        self.assertTrue(errors[0]["stage"]["timed_out"])
        self.assertEqual(errors[0]["capture_errors"]["stdout"]["errno"], errno.EIO)
        self.assertEqual(errors[1]["path"], str(program))
        self.assertNotEqual(errors[1]["expected"], errors[1]["actual"])
        self.assertIsInstance(timeout.__cause__, AssertionError)
        self.assertIn("artifact identity changed", str(timeout.__cause__))
        self.assertEqual(timeout.__cause__.__context__.errno, errno.EIO)

    def test_failed_publish_cannot_leave_success_for_a_later_save(self):
        receipt = self.evidence.path / "receipt.json"
        original = receipt.read_bytes()
        self.evidence.receipt["component_generations_verified"] = True
        with mock.patch.object(os, "replace", side_effect=OSError(errno.ENOSPC, "full")):
            with self.assertRaisesRegex(OSError, "full"):
                self.evidence.save()
        self.assertEqual(receipt.read_bytes(), original)
        self.assertIs(self.evidence.receipt["component_generations_verified"], False)
        self.evidence.save()
        self.assertIs(json.loads(receipt.read_bytes())["component_generations_verified"], False)

    def test_full_disk_during_checked_timeout_preserves_producer_failure(self):
        program = generations.STAGE / "c0-backend.seed"
        receipt = self.evidence.path / "receipt.json"
        previous = receipt.read_bytes()
        timeout = subprocess.TimeoutExpired([str(program)], 5, output=b"old", stderr=b"error")
        with (mock.patch.object(generations, "run_native", side_effect=timeout),
              mock.patch.object(os, "replace", side_effect=OSError(errno.ENOSPC, "full")) as failed):
            with self.assertRaises(subprocess.TimeoutExpired) as caught:
                with self.evidence.checked("interrupted"):
                    self.evidence.run("slow", program, b"src", timeout=5)
        self.assertEqual(failed.call_count, 2)
        self.assertIs(caught.exception, timeout)
        self.assertEqual(timeout.__cause__.errno, errno.ENOSPC)
        self.assertEqual(receipt.read_bytes(), previous)
        self.assertIs(self.evidence.receipt["checks"][0]["passed"], False)
        self.assertIs(self.evidence.receipt["stages"][0]["timed_out"], True)
        self.assertIs(self.evidence.receipt["component_generations_verified"], False)

    def test_unpublished_check_cannot_count_as_passed(self):
        with mock.patch.object(os, "replace", side_effect=OSError(errno.ENOSPC, "full")):
            with self.assertRaisesRegex(OSError, "full"):
                with self.evidence.checked("unpublished"):
                    pass
        check, = self.evidence.receipt["checks"]
        self.assertIs(check["passed"], False)
        self.assertIs(self.evidence.receipt["component_generations_verified"], False)

    def test_failed_receipt_publication_preserves_previous_contents(self):
        path = self.evidence.path / "receipt.json"
        previous = path.read_bytes()
        self.evidence.receipt["blocker"] = "recording failed"
        with mock.patch.object(os, "replace", side_effect=OSError("no space")):
            with self.assertRaisesRegex(OSError, "no space"):
                self.evidence.save()
        self.assertEqual(path.read_bytes(), previous)
        self.evidence.save()
        self.assertEqual(json.loads(path.read_bytes())["blocker"], "recording failed")

    def test_short_write_cannot_be_sealed(self):
        stream = mock.MagicMock()
        stream.__enter__.return_value = stream
        stream.write.return_value = 1
        with mock.patch.object(Path, "open", return_value=stream):
            for data in (b"small", self.image):
                with self.assertRaisesRegex(OSError, "short .* write"):
                    self.evidence.artifact("short", data)
        self.assertEqual(self.evidence.receipt["artifacts"], {})

    def test_existing_record_and_failed_readback_cannot_be_sealed(self):
        retained = self.evidence.path / "retained.artifact"
        retained.write_bytes(b"keep")
        with self.assertRaises(FileExistsError):
            self.evidence.artifact("retained", self.image)
        self.assertEqual(retained.read_bytes(), b"keep")
        with mock.patch.object(Path, "read_bytes", return_value=self.image[:-1] + b"x"):
            with self.assertRaisesRegex(OSError, "readback"):
                self.evidence.artifact("unverified", self.image)
        self.assertEqual(self.evidence.receipt["artifacts"], {})


class GenerationProofIntegrationTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory(prefix="bounded-proof-")
        self.addCleanup(temporary.cleanup)
        self.work = Path(temporary.name)
        self.pair = {name: self.work / ("B-" + name) for name in ("frontend", "backend")}
        for name, path in self.pair.items():
            path.write_bytes(("synthetic generated B " + name).encode())
        self.other = {name: self.work / ("C-" + name) for name in self.pair}
        for name, path in self.other.items():
            path.write_bytes(self.pair[name].read_bytes())
        self.case = generations.GenerationCase(methodName="runTest")
        self.new_evidence("initial")
        self.runner = self.work / "oracle-boundary"
        self.runner.write_text("#!" + sys.executable + "\n" + textwrap.dedent('''
            import os, pathlib, sys, tempfile, time
            selectors = sys.argv[sys.argv.index('-v') + 1:]
            for required in os.environ.get('PROOF_REQUIRED_SELECTORS', '').split():
                if selectors.count(required) != 1:
                    print('expected one occurrence of', required, file=sys.stderr)
                    sys.exit(73)
            native = pathlib.Path(os.environ['C032_NATIVE_EVIDENCE_DIR'])
            native.mkdir()
            generation = pathlib.Path(os.environ['C0_BACKEND']).name.split('-')[0]
            if pathlib.Path(os.environ['C0_FRONTEND']).name != generation + '-frontend':
                sys.exit('frontend generation mismatch')
            workspace = pathlib.Path(tempfile.gettempdir())
            if str(workspace) != os.environ['TMPDIR'] or not workspace.name.startswith('c031-oracle-'):
                sys.exit('temporary root mismatch')
            if os.environ.get('PROOF_BARRIER'):
                here = pathlib.Path(os.environ['PROOF_BARRIER'])
                (here / (generation + '-root')).write_text(str(workspace))
                (here / generation).write_text(str(os.getpid()))
                other = here / ('B' if generation == 'C' else 'C')
                deadline = time.monotonic() + 5
                while not other.is_file():
                    if time.monotonic() > deadline:
                        sys.exit('sequential oracle launch')
                    time.sleep(0.01)
            if generation == os.environ.get('PROOF_HANG'):
                print('stalled', file=sys.stderr, flush=True)
                time.sleep(20)
            if generation == os.environ.get('PROOF_FAIL'):
                sys.exit('named oracle failed')
            for profile in (0, 1):
                for suffix in ('json', 'nql', 'nqaf', 'elf'):
                    (native / f'mmap-profile{profile}.{suffix}').write_bytes(generation.encode() + b' synthetic artifact')
            lines = [f"{s.rsplit('.', 1)[1]} ({s}) ... ok\\n" for s in selectors]
            damage = os.environ.get('PROOF_OUTPUT_DAMAGE')
            if damage == 'summary-only': lines = []
            if damage == 'partial': lines.pop()
            if damage == 'replacement': lines[-1] = 'test_other (test_other.Other.test_other) ... ok\\n'
            if damage == 'duplicate': lines.append(lines[-1])
            duration = {'duration': '1201.000', 'precision': '0.0001',
                        'leading-zero': '00.000'}.get(damage, '0.000')
            summary = '\\n' + '-' * 70 + f'\\nRan {len(selectors)} tests in {duration}s\\n\\nOK\\n'
            if damage == 'two-summaries': lines.append(summary)
            if damage == 'contradiction': lines.append(summary.replace('OK', 'FAILED (failures=1)'))
            sys.stderr.write(''.join(lines) + summary)
        '''))
        self.runner.chmod(0o755)

    def new_evidence(self, label):
        evidence = os.environ.get("C040_PRODUCER_EVIDENCE_DIR")
        with ExitStack() as stack:
            if evidence:
                Path(evidence).mkdir(parents=True, exist_ok=True)
                stack.enter_context(mock.patch.dict(os.environ, C031_WORK=evidence))
            self.case.evidence = generations.Evidence(self._testMethodName + "-" + label, self.pair)
        self.addCleanup(self.case.evidence.close)

    def invoke(self, *, pair=None, **environment):
        # The real subprocess boundary runs a tiny controlled program; only
        # the slow compiler/oracle subprocess is replaced, not the producer.
        with mock.patch.dict(os.environ, {"C0_FRONTEND": "A-substitute-frontend",
                                          "C0_BACKEND": "A-substitute-backend", **environment}), \
                mock.patch.object(generations.sys, "executable", str(self.runner)):
            pairs = {"B": self.pair if pair is None else pair, "C": self.other}
            self.pair_passed = self.case.run_generation_oracles(pairs)

    def run_case(self, *, failfast=False, **environment):
        # Keep the bounded evidence fixture, but use the real subtest runner.
        result = unittest.TestResult()
        result.failfast = failfast
        with mock.patch.object(self.case, "setUp", return_value=None), \
                mock.patch.object(self.case, "runTest", lambda: self.invoke(**environment), create=True):
            self.case.run(result)
        return result

    def test_cancelled_before_launch_cannot_spawn(self):
        for interrupted in (False, True):
            with self.subTest(interrupted=interrupted), mock.patch.object(subprocess, "Popen") as create:
                cancelled = threading.Event()
                if not interrupted:
                    cancelled.set()
                with self.assertRaisesRegex(Exception, "cancelled"):
                    generations.execute_oracle([], {}, cancelled, [signal.SIGTERM] if interrupted else [])
                create.assert_not_called()

    def test_last_reap_recovers_output_buffered_before_wait(self):
        child = mock.MagicMock(args=["fixture"], returncode=None)
        child.stdout.closed = child.stderr.closed = True
        child.communicate.side_effect = [subprocess.TimeoutExpired(child.args, 1),
                                         (b"waited-out", b"waited-err")]

        clock = mock.Mock()
        clock.monotonic.return_value = 0

        def wait(timeout):
            self.assertGreater(timeout, 0)
            clock.monotonic.return_value = timeout
            child.returncode = 0
            return 0

        child.wait.side_effect = wait
        with mock.patch.object(generations, "time", clock), \
                mock.patch.object(subprocess, "Popen", return_value=child) as create, \
                mock.patch.object(os, "killpg", side_effect=PermissionError("group")), \
                mock.patch.object(generations, "ORACLE_SECONDS", 0):
            result, _, late, problem = generations.execute_oracle(child.args, {}, threading.Event(), [])
        self.assertEqual((result.stdout, result.stderr), (b"waited-out", b"waited-err"))
        self.assertTrue(late)
        self.assertIn("pipe drain", problem)
        self.assertEqual(result.returncode, 0)
        self.assertEqual(create.call_args.kwargs["stdin"], subprocess.DEVNULL)
        self.assertEqual([call.kwargs["timeout"] for call in child.communicate.call_args_list],
                         [generations.ORACLE_DRAIN_SECONDS, 0])

    def test_earlier_pipe_bytes_survive_empty_final_drain(self):
        for final in (subprocess.TimeoutExpired(["fixture"], 1), OSError("closed pipe")):
            with self.subTest(final=type(final).__name__):
                cancelled = threading.Event()
                child = mock.MagicMock(args=["fixture"], returncode=None)
                reads = iter([subprocess.TimeoutExpired(child.args, 1, output=b"first"),
                              subprocess.TimeoutExpired(child.args, 1, stderr=b"second"), final])

                def communicate(timeout):
                    error = next(reads)
                    if getattr(error, "stderr", None):
                        cancelled.set()
                    raise error

                child.communicate.side_effect = communicate
                with mock.patch.object(subprocess, "Popen", return_value=child), \
                        mock.patch.object(os, "killpg", side_effect=PermissionError("group")):
                    result, _, late, problem = generations.execute_oracle(child.args, {}, cancelled, [])
                self.assertEqual((result.stdout, result.stderr), (b"first", b"second"))
                self.assertFalse(late)
                self.assertIn("group", problem)
                self.assertIn("pipe", problem)

    def test_bounded_cleanup_keeps_partial_output_after_reap_or_signal_failure(self):
        for denied in (False, True):
            child = mock.MagicMock(args=["fixture"], returncode=None)
            child.__enter__.return_value = child
            child.__exit__.side_effect = lambda *_: child.wait()
            child.wait.side_effect = subprocess.TimeoutExpired(child.args, 1)
            child.communicate.side_effect = subprocess.TimeoutExpired(
                child.args, 1, output=b"before", stderr=b"failure")
            with self.subTest(denied=denied), mock.patch.object(subprocess, "Popen", return_value=child), \
                    mock.patch.object(os, "killpg", side_effect=PermissionError("group") if denied else None), \
                    mock.patch.object(generations, "ORACLE_SECONDS", 0):
                result, _, late, problem = generations.execute_oracle(child.args, {}, threading.Event(), [])
                self.assertTrue(late)
                self.assertIsNone(result.returncode)
                self.assertEqual((result.stdout, result.stderr), (b"before", b"failure"))
                self.assertIn("reap", problem)
                self.assertIn("pipe", problem)
                if denied:
                    self.assertIn("group", problem)
                    child.kill.assert_called_once()
                self.assertTrue(child.wait.call_args_list)
                for call in child.wait.call_args_list:
                    self.assertEqual(call.kwargs["timeout"], generations.ORACLE_DRAIN_SECONDS)
                child.stdout.close.assert_called_once()
                child.stderr.close.assert_called_once()

    def test_launch_exception_preserves_validation_of_finished_sibling(self):
        create = subprocess.Popen
        collect = generations.collect_oracle
        done = threading.Event()

        def finish(*args, **kwargs):
            result = collect(*args, **kwargs)
            done.set()
            return result

        def spawn(*args, **kwargs):
            if Path(kwargs["env"]["C0_BACKEND"]).name == "C-backend":
                self.assertTrue(done.wait(8))
                raise OSError("late failure launching C")
            return create(*args, **kwargs)

        with mock.patch.object(subprocess, "Popen", side_effect=spawn), \
                mock.patch.object(generations, "collect_oracle", side_effect=finish):
            result = self.run_case()
        self.assertEqual(len(result.errors), 1)
        self.assertIn("late failure launching C", result.errors[0][1])
        if hasattr(OSError, "add_note"):
            self.assertIn("generation evidence: C", result.errors[0][1])
        receipt = self.case.evidence.receipt
        self.assertEqual([s["label"] for s in receipt["stages"]], ["B-named-oracles"])
        self.assertEqual(set(receipt["machine_evidence"]), {"B"})
        self.assertTrue(receipt["checks"][-1]["passed"])
        self.assertFalse(receipt["component_generations_verified"])

    def test_workspace_cleanup_failure_keeps_both_completed_transcripts(self):
        cleanup = tempfile.TemporaryDirectory.cleanup

        def fail_once(directory):
            cleanup(directory)
            if Path(directory.name).name.startswith("c031-oracle-") and not failed:
                failed.append(directory.name)
                raise OSError("workspace cleanup failed")

        failed = []
        with mock.patch.object(tempfile.TemporaryDirectory, "cleanup", fail_once):
            result = self.run_case()
        self.assertEqual(len(result.errors), 1)
        self.assertIn("workspace cleanup failed", result.errors[0][1])
        receipt = self.case.evidence.receipt
        self.assertEqual([s["label"] for s in receipt["stages"]], ["B-named-oracles", "C-named-oracles"])
        self.assertEqual(set(receipt["machine_evidence"]), {"B", "C"})
        self.assertFalse(receipt["component_generations_verified"])
        self.assertIn("workspace cleanup failed", str(receipt.get("oracle_errors")))
        if hasattr(OSError, "add_note"):
            self.assertIn("generation evidence: C-workspace", result.errors[0][1])

    def test_producer_runs_named_never_and_signature_oracles_with_generated_pair(self):
        self.invoke(PROOF_REQUIRED_SELECTORS=" ".join(REQUIRED_SELECTORS))
        self.assertIs(self.pair_passed, True)
        receipt = self.case.evidence.receipt
        self.assertEqual([o["generation"] for o in receipt["oracles"]], ["B", "C"])
        for oracle, pair in zip(receipt["oracles"], (self.pair, self.other)):
            for selector in REQUIRED_SELECTORS:
                self.assertEqual(oracle["selectors"].count(selector), 1)
            for component, path in pair.items():
                self.assertEqual(oracle["environment"]["C0_" + component.upper()], str(path))
                self.assertEqual(oracle["components"][component],
                                 dict(path=str(path), **generations.fingerprint(path.read_bytes())))
            self.assertEqual(oracle["returncode"], 0)
        self.assertIs(receipt["component_generations_verified"], False)

    def test_producer_rejects_fakePASS_and_partial_named_results(self):
        for damage in ("summary-only", "partial", "replacement", "duplicate",
                       "two-summaries", "contradiction", "duration", "precision", "leading-zero"):
            with self.subTest(damage=damage):
                self.new_evidence(damage)
                with self.assertRaisesRegex(AssertionError, "oracle"):
                    self.invoke(PROOF_OUTPUT_DAMAGE=damage)

    def test_both_live_oracles_overlap_and_keep_isolated_paths(self):
        self.invoke(PROOF_BARRIER=str(self.work))
        receipt = self.case.evidence.receipt
        self.assertEqual([s["label"] for s in receipt["stages"]], ["B-named-oracles", "C-named-oracles"])
        self.assertEqual([o["generation"] for o in receipt["oracles"]], ["B", "C"])
        self.assertEqual(set(receipt["machine_evidence"]), {"B", "C"})
        for o, generation, pair in zip(receipt["oracles"], ("B", "C"), (self.pair, self.other)):
            self.assertEqual(o["selectors"], list(generations.GENERATION_ORACLES))
            self.assertTrue(o["child_reaped"] and o["temporary_removed"])
            env = o["environment"]
            self.assertEqual((self.work / (generation + "-root")).read_text(), env["TMPDIR"])
            self.assertFalse(Path(env["TMPDIR"]).exists())
            for component in pair:
                self.assertEqual(env["C0_" + component.upper()], str(pair[component]))
                self.assertEqual(o["components"][component]["path"], str(pair[component]))
            self.assertEqual(Path(env["C032_NATIVE_EVIDENCE_DIR"]).name, generation + "-native-machine")
            for profile in (0, 1):
                label = receipt["machine_evidence"][generation]["profiles"][str(profile)]["json"]
                data = Path(receipt["artifacts"][label]["path"]).read_bytes()
                self.assertEqual(data, generation.encode() + b" synthetic artifact")
        for key in ("TMPDIR", "C032_NATIVE_EVIDENCE_DIR"):
            self.assertEqual(len({o["environment"][key] for o in receipt["oracles"]}), 2)
        self.assertIs(receipt["component_generations_verified"], False)

    def test_retain_both_transcripts_when_one_child_fails(self):
        for failed in ("B", "C"):
            with self.subTest(failed=failed):
                self.new_evidence(failed)
                result = self.run_case(PROOF_FAIL=failed)
                self.assertEqual(result.errors, [])
                self.assertEqual(len(result.failures), 1)
                self.assertIn("named oracle failed", result.failures[0][1])
                receipt = self.case.evidence.receipt
                self.assertEqual(set(receipt["machine_evidence"]), {"B", "C"} - {failed})
                self.assertEqual([c["passed"] for c in receipt["checks"]],
                                 [gen != failed for gen in ("B", "C")])
                self.assertEqual([s["returncode"] for s in receipt["stages"]],
                                 [int(failed == gen) for gen in ("B", "C")])
                self.assertTrue(all(o["child_reaped"] and o["temporary_removed"]
                                    for o in receipt["oracles"]))
                self.assertIs(receipt["component_generations_verified"], False)

    @contextmanager
    def expire_after_ready(self, generation, prepare):
        """Exercise the real timeout path after the target child is observable."""
        create, collect = subprocess.Popen, generations.collect_oracle
        target = None

        def spawn(*args, **kwargs):
            nonlocal target
            child = create(*args, **kwargs)
            if Path(kwargs["env"]["C0_BACKEND"]).name == generation + "-backend":
                target = child
            return child

        def collect_at_deadline(child, started, *args):
            if child is target:
                prepare(child)
                started -= generations.ORACLE_SECONDS
            return collect(child, started, *args)

        with mock.patch.object(subprocess, "Popen", side_effect=spawn), \
                mock.patch.object(generations, "collect_oracle", side_effect=collect_at_deadline):
            yield

    def test_oracle_timeout_survives_failed_capture_and_receipt(self):
        capture = generations.store_capture
        replace = os.replace
        cleanup = tempfile.TemporaryDirectory.cleanup
        cases = [(g, d, full, False) for g in "BC" for d in "BC" for full in (False, True)]
        cases.append(("C", "C", True, True))
        for stalled, damaged, full, denied in cases:
            with self.subTest(generation=stalled, damaged=damaged, full=full, denied=denied):
                self.new_evidence(f"{stalled}-{damaged}-{full}-{denied}")
                cleaned = []

                def clean(directory):
                    cleanup(directory)
                    if denied and Path(directory.name).name.startswith("c031-oracle-"):
                        cleaned.append(directory.name)
                        if len(cleaned) == 2:  # ExitStack closes C, then B
                            raise OSError(errno.EACCES, "failed workspace cleanup")

                evidence = self.case.evidence
                label = damaged + "-named-oracles"
                failed = False

                def ready(child):
                    self.assertTrue(select.select([child.stderr], [], [], 10)[0], "missing stall marker")

                def store(path, data):
                    nonlocal failed
                    if path.name.endswith("-" + label + ".stderr"):
                        failed = True
                        raise OSError(errno.EIO, "failed stderr")
                    capture(path, data)

                def publish(src, dst):
                    # Also simulate persistent disk exhaustion after a stream error.
                    if full and failed:
                        raise OSError(errno.ENOSPC, "full")
                    replace(src, dst)

                with (mock.patch.object(generations, "store_capture", store),
                      mock.patch.object(os, "replace", publish),
                      mock.patch.object(tempfile.TemporaryDirectory, "cleanup", clean),
                      self.expire_after_ready(stalled, ready)):
                    deadline = "generation oracle timed out: " + stalled
                    with self.assertRaisesRegex(AssertionError, deadline) as caught:
                        self.invoke(PROOF_HANG=stalled)
                self.assertTrue(failed)
                cause = caught.exception.__cause__
                self.assertEqual(cause.errno, errno.EIO)
                if full:
                    self.assertEqual(cause.__cause__.errno, errno.ENOSPC)
                    self.assertIn("receipt:", str(caught.exception))
                    if damaged == "B":
                        self.assertIn("C-record:", str(caught.exception))
                if denied:
                    self.assertIn("B-workspace", str(caught.exception))
                    self.assertIn("failed workspace cleanup", str(caught.exception))
                receipt = evidence.receipt
                rejection, = receipt["rejections"]
                self.assertEqual(rejection["stage"]["label"], label)
                self.assertIs(rejection["stage"]["timed_out"], stalled == damaged)
                self.assertEqual(list(rejection["capture_errors"]), ["stderr"])
                self.assertEqual([s["label"] for s in receipt["stages"]],
                                 [g + "-named-oracles" for g in ("B", "C") if g != damaged])
                self.assertEqual([c["label"] for c in receipt["checks"]],
                                 ["B-named-oracles", "C-named-oracles"])
                self.assertEqual([c["passed"] for c in receipt["checks"]],
                                 [not full and g not in (stalled, damaged) for g in ("B", "C")])
                if not full:
                    saved = json.loads((evidence.path / "receipt.json").read_bytes())
                    self.assertEqual(saved["checks"], receipt["checks"])
                self.assertIs(receipt["component_generations_verified"], False)

    def test_sibling_publication_failure_cannot_hide_deadline(self):
        def ready(child):
            self.assertTrue(select.select([child.stderr], [], [], 10)[0], "missing stall marker")

        replace = os.replace
        for mode in ("direct", "ordinary", "failfast"):
            with self.subTest(mode=mode):
                self.new_evidence("publish-" + mode)
                receipt = self.case.evidence.receipt

                def publish(src, dst):
                    checks = receipt["checks"]
                    if len(checks) == 1 and checks[0]["passed"]:
                        raise OSError(errno.ENOSPC, "No space left on device")
                    if len(checks) == 2 and "error" in checks[1] and "save_error" not in checks[1]:
                        raise OSError(errno.EIO, "Input/output error")
                    if "oracle_errors" in receipt and mode != "ordinary":
                        raise OSError(errno.EROFS, "Read-only file system")
                    replace(src, dst)

                with mock.patch.object(os, "replace", publish), self.expire_after_ready("C", ready):
                    if mode == "direct":
                        with self.assertRaisesRegex(AssertionError, "generation oracle timed out: C") as caught:
                            self.invoke(PROOF_HANG="C")
                        self.assertEqual(caught.exception.__cause__.errno, errno.ENOSPC)
                        self.assertIn("B-check: ", str(caught.exception))
                        self.assertIn("C-check-cause: ", str(caught.exception))
                        self.assertIn("Input/output error", str(caught.exception))
                        self.assertIn("Read-only file system", str(caught.exception))
                    else:
                        result = self.run_case(failfast=mode == "failfast", PROOF_HANG="C")
                        self.assertEqual(result.errors, [])
                        self.assertEqual(len(result.failures), 1)
                        report = result.failures[0][1]
                        for message in ("generation oracle timed out: C", "No space left on device",
                                        "Input/output error", "B-check: ", "C-check-cause: "):
                            self.assertIn(message, report)
                        if mode == "failfast":
                            self.assertIn("Read-only file system", report)
                        else:
                            path = self.case.evidence.path / "receipt.json"
                            saved = json.loads(path.read_bytes())
                            self.assertEqual(saved["oracle_errors"], receipt["oracle_errors"])
                            self.assertIn("Input/output error", str(saved["oracle_errors"]))
                self.assertEqual([s["timed_out"] for s in receipt["stages"]], [False, True])
                self.assertEqual([c["passed"] for c in receipt["checks"]], [False, False])
                self.assertIn("Input/output error", receipt["checks"][1]["save_error"])
                self.assertIs(receipt["component_generations_verified"], False)

    def test_stalled_child_times_out_independently_and_is_reaped(self):
        for stalled in ("B", "C"):
            with self.subTest(generation=stalled):
                self.new_evidence(stalled)
                evidence = self.case.evidence
                saved = []
                save = evidence.save

                def record():
                    saved.extend((s["label"], s["timed_out"]) for s in evidence.receipt["stages"])
                    save()

                def ready(child):
                    self.assertTrue(select.select([child.stderr], [], [], 10)[0], "missing stall marker")

                with mock.patch.object(evidence, "save", side_effect=record), \
                        self.expire_after_ready(stalled, ready):
                    with self.assertRaisesRegex(AssertionError, "timed out"):
                        self.invoke(PROOF_HANG=stalled)
                receipt = evidence.receipt
                self.assertEqual([s["timed_out"] for s in receipt["stages"]],
                                 [stalled == gen for gen in ("B", "C")])
                for stage, gen in zip(receipt["stages"], ("B", "C")):
                    if gen == stalled:
                        self.assertIn(b"stalled", Path(stage["prefix"] + ".stderr").read_bytes())
                        self.assertNotIn((stage["label"], False), saved)
                    else:
                        self.assertEqual(stage["returncode"], 0)
                for oracle in receipt["oracles"]:
                    self.assertTrue(oracle["child_reaped"] and oracle["temporary_removed"])
                self.assertIs(receipt["component_generations_verified"], False)

    def test_second_spawn_failure_reaps_first_and_removes_both_workspaces(self):
        create = subprocess.Popen
        workspaces = []
        launched = threading.Event()
        children = []

        def spawn(*args, **kwargs):
            workspaces.append(Path(kwargs["env"]["TMPDIR"]))
            if Path(kwargs["env"]["C0_BACKEND"]).name == "C-backend":
                self.assertTrue(launched.wait(5))
                raise OSError("failed to launch C")
            child = create(*args, **kwargs)
            children.append(child)
            launched.set()
            return child

        with mock.patch.object(subprocess, "Popen", side_effect=spawn):
            with self.assertRaisesRegex(OSError, "failed to launch C"):
                self.invoke(PROOF_HANG="B")
        self.assertEqual(len(workspaces), 2)
        self.assertTrue(all(not path.exists() for path in workspaces))
        self.assertIsNotNone(children[0].returncode)
        self.assertIs(self.case.evidence.receipt["component_generations_verified"], False)

    def test_first_child_deadline_during_second_launch_and_single_owner(self):
        create, killpg = subprocess.Popen, os.killpg
        stopped = threading.Event()
        owners = {}
        attempts = []
        delayed = []

        def spawn(*args, **kwargs):
            if Path(kwargs["env"]["C0_BACKEND"]).name == "C-backend":
                delayed.append(stopped.wait(4))
                raise OSError("delayed second launch")
            process = create(*args, **kwargs)
            owners[process.pid] = (threading.get_ident(), process)
            return process

        def stop(pid, signum):
            owner, child = owners[pid]
            attempts.append((threading.get_ident() == owner, child.returncode))
            killpg(pid, signum)
            stopped.set()

        with mock.patch.object(subprocess, "Popen", side_effect=spawn), \
                mock.patch.object(os, "killpg", side_effect=stop), \
                mock.patch.object(generations, "ORACLE_SECONDS", 1):
            with self.assertRaisesRegex(OSError, "delayed second launch"):
                self.invoke(PROOF_HANG="B")
        self.assertEqual(delayed, [True])
        self.assertEqual(attempts, [(True, None)])
        self.assertTrue(all(p.returncode is not None for _, p in owners.values()))

    def test_pipe_held_after_child_exit_preserves_both_results(self):
        reader, writer = os.pipe()
        self.addCleanup(os.close, writer)
        stream = os.fdopen(reader, "rb")
        self.addCleanup(stream.close)
        os.write(writer, b"partial")

        def held_pipe(child):
            # The short failure message fits in the pipe. Reap the leader,
            # then hold a real descriptor open without leaving an orphan.
            self.assertEqual(child.wait(timeout=10), 1)
            child.stdout.close()
            child.stdout = stream

        with self.expire_after_ready("C", held_pipe), \
                mock.patch.object(generations, "ORACLE_DRAIN_SECONDS", 0.2):
            with self.assertRaisesRegex(AssertionError, "timed out"):
                self.invoke(PROOF_FAIL="C")
        b, c = self.case.evidence.receipt["stages"]
        self.assertEqual((b["returncode"], b["timed_out"], c["timed_out"]), (0, False, True))
        self.assertEqual(Path(c["prefix"] + ".stdout").read_bytes(), b"partial")
        self.assertIn("pipe", self.case.evidence.receipt["oracles"][1]["cleanup_error"])
        self.assertTrue(stream.closed)

    def test_interrupt_during_launch_cancels_and_reaps_each_owner(self):
        create = subprocess.Popen
        for signum in (signal.SIGINT, signal.SIGTERM, signal.SIGHUP):
            with self.subTest(signal=signum):
                self.new_evidence(str(signum))
                previous = signal.getsignal(signum)
                children = []
                spaces = []

                def spawn(*args, **kwargs):
                    child = create(*args, **kwargs)
                    children.append(child)
                    spaces.append(Path(kwargs["env"]["TMPDIR"]))
                    handler = signal.getsignal(signum)
                    if callable(handler) and handler != previous:
                        # Invoke exactly the registered handler in the launch gap.
                        handler(signum, None)
                    return child

                with mock.patch.object(subprocess, "Popen", side_effect=spawn), \
                        mock.patch.object(generations, "ORACLE_SECONDS", 2):
                    with self.assertRaisesRegex(KeyboardInterrupt, "generation oracle interrupted"):
                        self.invoke(PROOF_HANG="C")
                self.assertIs(signal.getsignal(signum), previous)
                self.assertTrue(children)
                self.assertTrue(all(child.returncode is not None for child in children))
                self.assertTrue(all(not p.exists() for p in spaces))
                self.assertIs(self.case.evidence.receipt["component_generations_verified"], False)

    def test_producer_rejects_A_pair_under_B_generation_label(self):
        pair = {name: self.work / ("A1-" + name) for name in self.pair}
        for name, path in pair.items():
            path.write_bytes(self.pair[name].read_bytes())
        with self.assertRaisesRegex(AssertionError, "generation"):
            self.invoke(pair=pair)

    def test_producer_rejects_stale_input_identity_before_subprocess(self):
        file = self.work / "required-test.py"
        file.write_bytes(b"original\n")
        self.case.evidence.identities[str(file)] = generations.fingerprint(file.read_bytes())
        file.write_bytes(b"changed\n")
        with self.assertRaisesRegex(AssertionError, "input identity changed"):
            self.invoke()
        self.assertEqual(self.case.evidence.receipt["stages"], [])


if __name__ == "__main__":
    unittest.main()
