"""Bounded proof-producer controls. No compiler generation is built here."""

from contextlib import ExitStack, contextmanager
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
)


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

    def run_case(self, **environment):
        # Keep the bounded evidence fixture, but use the real subtest runner.
        result = unittest.TestResult()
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
