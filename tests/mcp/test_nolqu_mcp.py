import asyncio
import ast
import functools
import hashlib
import importlib.util
import json
import os
import pathlib
import re
import shutil
import struct
import subprocess
import sys
import tempfile
import unittest
from unittest import mock


REPO_ROOT = pathlib.Path(__file__).resolve().parents[2]
MCP_SOURCE = REPO_ROOT / "tools" / "nolqu_mcp.py"
C040_GENERATION_SELECTORS = (
    "test_c0_never.NeverTests.test_generation_never_and_bang_contract",
    "test_c0_never_frontend.NeverFrontendTests.test_bang_token_boundaries",
)
C041_SIGNATURE_SELECTOR = "test_c0_signatures.SignatureTests.test_generation_signature_contract"
C042_ACCESS_SELECTOR = "test_c0_byte_access.ByteAccessTests.test_generation_byte_access_contract"
C041_GENERATION_ADDITIONS = (*C040_GENERATION_SELECTORS, C041_SIGNATURE_SELECTOR)
IR_PROJECTION_SELECTOR = "test_c0_lowering.CanonicalIrTests.test_generation_lowering_contract"
C042_GENERATION_ADDITIONS = (*C041_GENERATION_ADDITIONS, C042_ACCESS_SELECTOR)
LOCAL_BUFFER_SELECTOR = "test_c0_local_buffers.LocalBufferTests.test_generation_local_buffer_contract"
CORE_GENERATION_ADDITIONS = (*C042_GENERATION_ADDITIONS, IR_PROJECTION_SELECTOR, LOCAL_BUFFER_SELECTOR)
LOCAL_BUFFER_METHODS = (
    "test_generation_local_buffer_contract",
    "test_owner_cannot_escape_or_be_forged",
    "test_bound_must_be_a_literal_and_fit_the_frame",
    "test_recursion_iteration_and_value_isolation",
    "test_resolution_shapes_and_diverging_operands",
    "test_access_traps_and_short_circuit",
    "test_reject_untrusted_rows_before_emission",
    "test_frame_offsets_helpers_and_arena_cleanup",
)
LOWERING_METHODS = (
    "test_generation_lowering_contract",
    "test_versions_batches_and_unsafe_boundaries",
    "test_failures_still_require_backend_validation",
    "test_reader_rejects_malformed_views",
)
ACCESS_METHODS = (
    "test_generation_byte_access_contract",
    "test_shadowing_is_independent_and_preserves_older_calls",
    "test_arity_types_and_divergent_arguments",
    "test_length_only_and_explicit_permissions",
    "test_reject_stale_wire_and_malformed_prefixes",
    "test_faults_and_skipped_paths",
    "test_binary_payload_and_copy",
    "test_runtime_slots_and_resource_cleanup",
)
SIGNATURE_METHODS = (
    "test_independent_wire_and_runtime",
    "test_contextual_names_and_legacy_bytes",
    "test_header_trivia_flags_and_wide_offsets",
    "test_reject_malformed_types_at_source",
    "test_corrupted_signature_records_and_spellings",
    "test_all_six_positions_and_single_evaluation",
    "test_returns_aliasing_shadowing_and_recursion",
    "test_inhabited_results_and_divergent_paths",
    "test_unsafe_does_not_change_signature_types",
    "test_inert_i64_annotations_preserve_machine_bytes",
    "test_seeded_mixed_parameters",
    "test_descriptor_register_abi_and_rx_lifetime",
    "test_same_width_wire_value_substitutions_fail_closed",
    "test_generation_signature_contract",
)


def unittest_transcript(selectors):
    """Synthetic command-boundary output; never compiler qualification."""
    return ("".join(f"{selector.rsplit('.', 1)[1]} ({selector}) ... ok\n"
                    for selector in selectors)
            + "\n" + "-" * 70 + f"\nRan {len(selectors)} test{'' if len(selectors) == 1 else 's'} in 1.000s\n\nOK\n")


@functools.cache
def fixture_selectors(suffix, standalone=True):
    """Model the loader from the original files, never a mutated test tree."""
    name = "test_c0_" + suffix
    module = ast.parse((REPO_ROOT / "tests/bootstrap" / (name + ".py")).read_bytes())
    prefix = "__main__" if standalone else name
    return tuple(sorted(f"{prefix}.{cls.name}.{node.name}"
                        for cls in module.body if isinstance(cls, ast.ClassDef)
                        for node in cls.body if isinstance(node, ast.FunctionDef)
                        and node.name.startswith("test_")))


@functools.cache
def gate_transcript(gate):
    def quiet(count):
        return "." * count + "\n" + "-" * 70 + f"\nRan {count} tests in 1.000s\n\nOK\n"
    if gate == "c0_frontend":
        return "".join(map(quiet, (14, 18, 2, 2, 4)))
    if gate == "c0_backend":
        native = [s for part in ("frontend", "backend", "runtime", "program")
                  for s in fixture_selectors("native_" + part, False)]
        return ("".join(map(quiet, (16, 13, 17, 9, 11, 12)))
                + unittest_transcript(fixture_selectors("short_circuit"))
                + quiet(13) + quiet(len(fixture_selectors("capacity_backend")))
                + unittest_transcript(native))
    assert gate == "c0_capacity"
    return "".join(unittest_transcript(fixture_selectors(part)) for part in (
        "capacity_frontend", "capacity_backend", "compiler_profile", "shifts", "remainder",
        "static_bytes_frontend", "static_bytes", "never_frontend", "never", "signatures", "byte_access", "lowering",
        "local_buffers",
        "component_generations"))


def write_generation_fixture(path, selectors):
    """Keep all six genuine method definitions even when replacing the selector set."""
    source = (REPO_ROOT / "tests/bootstrap" / path.name).read_text()
    assignment, = (node for node in ast.parse(source).body if isinstance(node, ast.Assign)
                   and any(isinstance(t, ast.Name) and t.id == "GENERATION_ORACLES" for t in node.targets))
    lines = source.splitlines(keepends=True)
    lines[assignment.lineno - 1:assignment.end_lineno] = ["GENERATION_ORACLES = " + repr(tuple(selectors)) + "\n"]
    path.write_text("".join(lines))


def gate_fixture_proof(mcp, directory, work, receipt):
    """Supply a distinct, explicitly synthetic receipt at the validator seam."""
    path = directory / "test_actual_sources_build_and_rebuild-synthetic" / "receipt.json"
    path.parent.mkdir()
    path.write_text(json.dumps({"unit_only": True, "machine": receipt}, default=str))
    return {"unit_only_validation_control": True, "generation_receipt_sha256": mcp._sha256(path),
            "native_machine_artifacts": mcp._c031_native_evidence(receipt, work)}


def record_gate_files(directory, result):
    """Bind simulated lifecycle records to the actual fixture streams."""
    lifecycle = directory / "lifecycle.json"
    if not lifecycle.exists():
        keys = ("exit_code", "timed_out", "cleanup_complete", "interrupted", "leaked_descendants")
        lifecycle.write_text(json.dumps({key: result[key] for key in keys}))
        (directory / "supervisor.stderr").write_bytes(b"")
    for name in ("stdout", "stderr", "lifecycle.json", "supervisor.stderr"):
        path = directory / name
        data = path.read_bytes()
        result[name + "_file"] = dict(path=str(path), bytes=len(data),
                                      sha256=hashlib.sha256(data).hexdigest())
    return result


def signature_transcript():
    return unittest_transcript(tuple(f"__main__.SignatureTests.{m}" for m in sorted(SIGNATURE_METHODS)))


def never_suite_transcripts():
    return [unittest_transcript(tuple(f"__main__.{cls}.{method}" for method in sorted(methods)))
            for cls, methods in (("NeverFrontendTests", NeverProofTests.FRONTEND_METHODS),
                                 ("NeverTests", NeverProofTests.BACKEND_METHODS))]


def load_mcp(root: pathlib.Path):
    previous_root = os.environ.get("NOLQU_ROOT")
    os.environ["NOLQU_ROOT"] = str(root)
    try:
        spec = importlib.util.spec_from_file_location(
            f"nolqu_mcp_test_{id(root)}", MCP_SOURCE
        )
        module = importlib.util.module_from_spec(spec)
        assert spec.loader is not None
        spec.loader.exec_module(module)
        # Test roots have no Git provenance; keep audit fields without invoking Git.
        module._git_head = lambda: None
        return module
    finally:
        if previous_root is None:
            os.environ.pop("NOLQU_ROOT", None)
        else:
            os.environ["NOLQU_ROOT"] = previous_root


class NolQuMcpCoreTests(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory(prefix="nolqu-mcp-test-")
        self.root = pathlib.Path(self.temp_dir.name).resolve(strict=True)
        (self.root / "VERSION").write_text("1.2.3\n", encoding="utf-8")
        for name in ("nql", "nqlc"):
            path = self.root / name
            path.write_text("#!/bin/sh\nexit 0\n", encoding="utf-8")
            path.chmod(0o755)
        self.mcp = load_mcp(self.root)

    def tearDown(self):
        self.temp_dir.cleanup()

    def test_canonical_tool_names_do_not_fall_back_to_removed_names(self):
        self.assertEqual(self.mcp.NQL.name, "nql")
        self.assertEqual(self.mcp.NQLC.name, "nqlc")
        self.assertFalse(hasattr(self.mcp, "NQ"))
        self.assertEqual(self.mcp.FORMAL_NOLQUL.name, "nolqul")
        self.assertEqual(self.mcp.FORMAL_NOLQULC.name, "nolqulc")
        health = self.mcp.ping()
        self.assertIn("nqlc", health)
        self.assertIn("nql", health)

    def test_structured_run_result_has_bounded_stdout(self):
        self.mcp.MAX_STDOUT_BYTES = 96
        result = self.mcp._run_result(
            ["sh", "-c", "i=0; while [ $i -lt 80 ]; do echo line-$i; i=$((i+1)); done"]
        )
        self.assertTrue(result["ok"])
        self.assertEqual(result["exit_code"], 0)
        self.assertGreaterEqual(result["duration_ms"], 0)
        self.assertTrue(result["stdout_truncated"])
        self.assertIn("line-0", result["stdout"])
        self.assertIn("line-79", result["stdout"])
        self.assertIn("[truncated", result["stdout"])
        self.assertEqual(result["changed_files"], [])
        self.assertEqual(result["artifacts"], [])

    def test_structured_run_result_converts_os_errors_to_diagnostics(self):
        blocked = self.root / "not-executable"
        blocked.write_text("data\n", encoding="utf-8")
        blocked.chmod(0o644)
        result = self.mcp._run_result([str(blocked)])
        self.assertFalse(result["ok"])
        self.assertIsNone(result["exit_code"])
        self.assertIn("permission denied", result["stderr"].lower())

    def test_atomic_write_rejects_stale_expected_hash(self):
        target = self.root / "sample.nql"
        target.write_text("old\n", encoding="utf-8")
        old_hash = hashlib.sha256(target.read_bytes()).hexdigest()

        ok = self.mcp.write_file(
            "sample.nql", "new\n", expected_sha256=old_hash
        )
        self.assertIn("OK:", ok)
        self.assertEqual(target.read_text(encoding="utf-8"), "new\n")

        stale = self.mcp.patch_file(
            "sample.nql", "new", "changed", expected_sha256=old_hash
        )
        self.assertIn("source changed since read", stale)
        self.assertEqual(target.read_text(encoding="utf-8"), "new\n")
        self.assertEqual(list(self.root.glob(".nolqu-mcp-write-*")), [])

    def test_unsafe_shell_requires_capability_and_confirmation(self):
        os.environ.pop("NOLQU_MCP_ALLOW_UNSAFE_SHELL", None)
        denied = self.mcp.exec_shell("printf ok", confirm=True)
        self.assertFalse(denied["ok"])
        self.assertEqual(denied["capability"], "UNSAFE_SHELL")

        os.environ["NOLQU_MCP_ALLOW_UNSAFE_SHELL"] = "1"
        try:
            unconfirmed = self.mcp.exec_shell("printf ok")
            self.assertFalse(unconfirmed["ok"])
            allowed = self.mcp.exec_shell("printf ok", confirm=True)
            self.assertTrue(allowed["ok"])
            self.assertEqual(allowed["stdout"], "ok")
        finally:
            os.environ.pop("NOLQU_MCP_ALLOW_UNSAFE_SHELL", None)

    def test_tool_manifest_exposes_only_canonical_command_interfaces(self):
        manifest = {item["name"]: item for item in self.mcp.tool_manifest()}
        self.assertEqual(manifest["nql_init"]["stability"], "stable")
        self.assertEqual(manifest["nql_init"]["capability"], "WRITE")
        for removed_name in (
            "nq_init", "nq_build", "nq_run", "nq_test", "nq_check",
            "nq_clean", "nq_version", "nq_fmt", "nq_lint", "nq_doc",
        ):
            self.assertNotIn(removed_name, manifest)
        self.assertEqual(manifest["exec_shell"]["capability"], "UNSAFE_SHELL")
        self.assertEqual(manifest["nql_fmt"]["stability"], "experimental")

    def test_bootstrap_status_is_structured_and_does_not_claim_missing_stages(self):
        status = self.mcp.canonical_bootstrap_status()
        self.assertEqual(status["architecture"], "x86_64-linux")
        self.assertEqual(status["stages"]["machine"]["status"], "NOT_IMPLEMENTED")
        self.assertEqual(status["stages"]["full_compiler"]["status"], "NOT_IMPLEMENTED")
        self.assertEqual(status["stages"]["self_hosting"]["status"], "NOT_IMPLEMENTED")

    def test_c0_frontend_tools_are_experimental_build_tools(self):
        manifest = {item["name"]: item for item in self.mcp.tool_manifest()}
        for name in ("build_c0_frontend", "run_c0_frontend_probe"):
            self.assertIn(name, manifest)
            self.assertEqual(manifest[name]["capability"], "BUILD")
            self.assertEqual(manifest[name]["stability"], "experimental")

    def test_c0_backend_tools_are_experimental_build_tools(self):
        manifest = {item["name"]: item for item in self.mcp.tool_manifest()}
        for name in ("build_c0_backend", "run_c0_backend_probe"):
            self.assertIn(name, manifest)
            self.assertEqual(manifest[name]["capability"], "BUILD")
            self.assertEqual(manifest[name]["stability"], "experimental")

    def test_c0_backend_probe_rejects_missing_artifacts(self):
        self.assertTrue(hasattr(self.mcp, "run_c0_backend_probe"))
        result = self.mcp.run_c0_backend_probe()
        self.assertFalse(result["ok"])
        self.assertEqual(result["probe_status"], "NOT_IMPLEMENTED")
        self.assertFalse(result["full_compiler_verified"])
        self.assertFalse(result["self_hosting_verified"])
        self.assertFalse(result["function_calls_verified"])
        self.assertFalse(result["parameter_scope_verified"])
        self.assertFalse(result["call_statements_verified"])
        self.assertIn("unary_negation_verified", result)
        self.assertFalse(result["unary_negation_verified"])
        self.assertIn("bitwise_verified", result)
        self.assertFalse(result["bitwise_verified"])
        self.assertIn("short_circuit_verified", result)
        self.assertFalse(result["short_circuit_verified"])
        self.assertIn("return_flow_verified", result)
        self.assertFalse(result["return_flow_verified"])
        self.assertFalse(result["byte_memory_verified"])
        self.assertFalse(result["stream_io_verified"])

    def test_c0_backend_probe_requires_both_pins_and_gate(self):
        self.assertTrue(hasattr(self.mcp, "run_c0_backend_probe"))
        directory = self.root / "bootstrap/compiler/c0"
        (directory / "x86_64-linux").mkdir(parents=True)
        for name in ("frontend", "backend"):
            (directory / f"{name}.nql").write_text(f"# C0 {name}\n")
            seed = directory / "x86_64-linux" / f"c0-{name}.seed"
            seed.write_bytes(name.encode())
            seed.chmod(0o755)
            seed.with_suffix(".sha256").write_text(hashlib.sha256(seed.read_bytes()).hexdigest() + f"  c0-{name}.seed\n")
        wrapper = directory / "x86_64-linux/compile-source.sh"
        wrapper.write_text("#!/bin/sh\nexit 0\n")
        gate = self.root / "tests/bootstrap/c0_backend.sh"
        gate.parent.mkdir(parents=True)
        gate.write_text("#!/bin/sh\nexit 0\n")
        for passed in (True, False):
            with self.subTest(passed=passed), mock.patch.object(self.mcp, "_run_result", return_value={
                "ok": passed, "exit_code": 0 if passed else 1, "stdout": "", "stderr": "",
            }):
                result = self.mcp.run_c0_backend_probe()
            self.assertFalse(result["ok"])
            self.assertFalse(result["semantic_resolution_verified"])
            self.assertFalse(result["codegen_verified"])
            self.assertEqual(result["backend_version"], "C0.43")
            self.assertEqual(result["source_capacity"], 262144)
            self.assertEqual(result["token_capacity"], 65536)
            self.assertEqual(result["node_capacity"], 65536)
            self.assertIn("NQAF/5", result["input_format"])
            self.assertIn("NQAF/8", result["input_format"])
            self.assertIn("NQAF/9", result["input_format"])
            self.assertIn("bitwise", result["semantics"])
            self.assertEqual(result["compiler_profile_byte_capacity"], 16777216)
            self.assertFalse(result["control_flow_verified"])
            self.assertFalse(result["lexical_scope_verified"])
            self.assertFalse(result["function_calls_verified"])
            self.assertFalse(result["parameter_scope_verified"])
            self.assertFalse(result["call_statements_verified"])
            self.assertFalse(result["byte_memory_verified"])
            self.assertFalse(result["stream_io_verified"])
            self.assert_c031_unverified(result)
            self.assertEqual(result["byte_memory_capacity"], 65536)
            self.assertEqual(result["call_depth_capacity"], 64)
            self.assertEqual(result["parameter_capacity"], 6)
            self.assertEqual(result["built_by"], "B0")
            self.assertFalse(result["full_compiler_verified"])
            self.assertFalse(result["self_hosting_verified"])
        (directory / "x86_64-linux/c0-frontend.seed").write_bytes(b"changed")
        with mock.patch.object(self.mcp, "_run_result") as run:
            result = self.mcp.run_c0_backend_probe()
        self.assertFalse(result["ok"])
        run.assert_not_called()

    def test_c0_frontend_probe_does_not_verify_missing_artifacts(self):
        self.assertTrue(hasattr(self.mcp, "run_c0_frontend_probe"))
        result = self.mcp.run_c0_frontend_probe()
        self.assertFalse(result["ok"])
        self.assertEqual(result["probe_status"], "NOT_IMPLEMENTED")
        self.assertFalse(result["full_compiler_verified"])

    def test_c0_frontend_probe_requires_pinned_artifact_and_successful_gate(self):
        self.assertTrue(hasattr(self.mcp, "run_c0_frontend_probe"))
        directory = self.root / "bootstrap/compiler/c0"
        (directory / "x86_64-linux").mkdir(parents=True)
        (directory / "frontend.nql").write_text("# C0.26 source-to-AST frontend\n")
        seed = directory / "x86_64-linux/c0-frontend.seed"
        seed.write_bytes(b"test-frontend-artifact")
        seed.chmod(0o755)
        (seed.with_suffix(".sha256")).write_text(hashlib.sha256(seed.read_bytes()).hexdigest() + "  c0-frontend.seed\n")
        gate = self.root / "tests/bootstrap/c0_frontend.sh"
        gate.parent.mkdir(parents=True)
        gate.write_text("#!/bin/sh\nexit 0\n")
        with mock.patch.object(self.mcp, "_run_result", return_value={
            "ok": True, "exit_code": 0, "timed_out": False, "stdout": "PASS c0-frontend\n", "stderr": "",
        }) as run:
            result = self.mcp.run_c0_frontend_probe()
        self.assertFalse(result["ok"])
        self.assertEqual(result["probe_status"], "UNEXPECTED_RESULT")
        self.assertEqual(result["frontend_version"], "C0.43")
        self.assertIn("NQAF/5", result["format"])
        self.assertIn("NQAF/8", result["format"])
        self.assertIn("NQAF/9", result["format"])
        self.assertEqual(result["source_capacity"], 262144)
        self.assertEqual(result["token_capacity"], 65536)
        self.assertEqual(result["node_capacity"], 65536)
        self.assertEqual(result["byte_memory_capacity"], 65536)
        self.assertEqual(result["compiler_profile_byte_capacity"], 16777216)
        self.assertFalse(result["call_statements_verified"])
        self.assertEqual(result["block_depth_capacity"], 64)
        self.assertEqual(result["parameter_capacity"], 6)
        self.assertEqual(result["built_by"], "B0")
        self.assertFalse(result["full_compiler_verified"])
        self.assert_c031_unverified(result)
        run.assert_not_called()
        with mock.patch.object(self.mcp, "_run_result", return_value={
            "ok": False, "exit_code": 1, "timed_out": False, "stdout": "", "stderr": "FAIL tree",
        }):
            self.assertFalse(self.mcp.run_c0_frontend_probe()["ok"])
        seed.write_bytes(b"changed")
        with mock.patch.object(self.mcp, "_run_result") as run:
            result = self.mcp.run_c0_frontend_probe()
        self.assertFalse(result["ok"])
        self.assertEqual(result["probe_status"], "HASH_MISMATCH")
        run.assert_not_called()

    def test_frontend_presence_is_not_full_compiler_promotion(self):
        status = self.mcp.canonical_bootstrap_status()
        self.assertIn("c0_frontend", status["stages"])
        self.assertEqual(status["stages"]["c0_frontend"]["built_by"], "B0")
        self.assertEqual(status["stages"]["full_compiler"]["status"], "NOT_IMPLEMENTED")
        self.assertEqual(status["stages"]["self_hosting"]["status"], "NOT_IMPLEMENTED")

    def c031_probe_fixture(self):
        shutil.copytree(REPO_ROOT / "bootstrap", self.root / "bootstrap")
        shutil.copytree(REPO_ROOT / "tests/bootstrap", self.root / "tests/bootstrap",
                        ignore=shutil.ignore_patterns("__pycache__"))
        shutil.copytree(REPO_ROOT / "tests/shared", self.root / "tests/shared")
        shutil.copytree(REPO_ROOT / "examples/canonical", self.root / "examples/canonical")
        (self.root / "tools").mkdir()
        shutil.copy2(MCP_SOURCE, self.root / "tools/nolqu_mcp.py")

    def assert_c031_unverified(self, result):
        for field in ("capacity_verified", "compiler_profile_verified",
                      "component_generation_verified", "unsafe_blocks_verified", "process_arguments_verified",
                      "syscall_abi_verified", "return_flow_verified", "unary_negation_verified", "bitwise_verified", "short_circuit_verified", "shifts_verified", "remainder_verified", "full_compiler_verified",
                      "self_hosting_verified"):
            self.assertIn(field, result, field)
            self.assertIs(result[field], False, field)

    def c031_gate_result(self, command, directory, timeout, env=None):
        # A command-boundary double only; it supplies no generation proof.
        markers = {
            "c0_frontend": "PASS c0-frontend\n",
            "c0_backend": ("PASS c0-control-flow\nPASS c0-functions\nPASS c0-return-flow\nPASS c0-unary-negation\nPASS c0-bitwise\nPASS c0-short-circuit\nPASS c0-runtime-io\n"
                           "PASS c0-capacity-backend\nPASS c0-native-os\nPASS c0-backend\n"),
            "c0_capacity": "PASS c0-shifts\nPASS c0-remainder\nPASS c0-static-bytes\nPASS c0-never-bang\nPASS c0-signatures\nPASS c0-byte-access\nPASS c0-lowering\nPASS c0-local-buffers\nPASS c0-capacity\nPASS c0-component-generations\n",
        }
        name = pathlib.Path(command[-1]).stem
        directory.mkdir()
        stdout = markers[name]
        stderr = gate_transcript(name)
        (directory / "stdout").write_text(stdout)
        (directory / "stderr").write_text(stderr)
        return record_gate_files(directory, dict(
            ok=True, exit_code=0, timed_out=False, cleanup_complete=True,
            interrupted=False, leaked_descendants=False, command=command,
            stdout=stdout, stderr=stderr, duration_ms=0))

    def test_c031_valid_fixture_reaches_generation_validation(self):
        self.c031_probe_fixture()
        gate = self.root / "tests/bootstrap/c0_capacity.sh"
        self.assertEqual(self.mcp._sha256(gate), self.mcp._C031_GATE_SHA256)
        self.assertTrue(self.mcp._c031_inputs())
        def unit_validate(directory, before):
            # Handmade trace bytes, not a run of the compiler/generation gates.
            work, receipt = NativeProofTests.machine_fixture(self, directory)
            return gate_fixture_proof(self.mcp, directory, work, receipt)

        for probe in (self.mcp.run_c0_frontend_probe, self.mcp.run_c0_backend_probe):
            # Unit-only positive control of the command/validator seam, not real proof.
            with self.subTest(probe=probe.__name__), mock.patch.object(
                    self.mcp, "_c031_command", side_effect=self.c031_gate_result) as command, mock.patch.object(
                    self.mcp, "_c031_validate", side_effect=unit_validate) as validate:
                path = "relative-bin" + os.pathsep + os.environ.get("PATH", "")
                with mock.patch.dict(os.environ, PATH=path):
                    result = probe()
                self.assertEqual([pathlib.Path(call.args[0][-1]).stem for call in command.call_args_list],
                                 ["c0_frontend", "c0_backend", "c0_capacity"])
                for call in command.call_args_list:
                    self.assertEqual(call.args[3]["PATH"].split(os.pathsep)[0], str(self.mcp.ROOT / "relative-bin"))
                validate.assert_called_once()
                self.assertTrue(result["ok"])
                self.assertTrue(result["evidence"]["unit_only_validation_control"])
                for field in self.mcp._C031_FLAGS:
                    self.assertIs(result[field], True)
                self.assertFalse(result["full_compiler_verified"])
                self.assertFalse(result["self_hosting_verified"])
                self.assertIsNone(self.mcp._C031_SCOPE.get())

    def test_c031_capacity_evidence_fails_closed(self):
        self.c031_probe_fixture()
        gate = self.root / "tests/bootstrap/c0_capacity.sh"
        source = self.root / "bootstrap/compiler/c0/frontend.nql"
        seed = self.root / "bootstrap/compiler/c0/x86_64-linux/c0-backend.seed"
        original = {path: path.read_bytes() for path in (gate, source, seed)}
        self.assertTrue(self.mcp._c031_inputs())
        for failure in ("missing-gate", "corrupt-seed", "changed-source",
                        "nonzero", "timeout", "markers-only"):
            for probe in (self.mcp.run_c0_frontend_probe, self.mcp.run_c0_backend_probe):
                for path, data in original.items():
                    path.write_bytes(data)
                if failure == "missing-gate":
                    gate.unlink()
                elif failure == "corrupt-seed":
                    seed.write_bytes(b"changed")

                def run(*args, **kwargs):
                    observed = self.c031_gate_result(*args, **kwargs)
                    if failure == "changed-source":
                        source.write_bytes(original[source] + b"\n")
                    elif failure == "nonzero":
                        observed.update(ok=False, exit_code=1)
                    elif failure == "timeout":
                        observed.update(ok=False, exit_code=None, timed_out=True)
                    return observed

                with self.subTest(failure=failure, probe=probe.__name__), mock.patch.object(
                        self.mcp, "_c031_command", side_effect=run) as command, mock.patch.object(
                        self.mcp, "_c031_validate", wraps=self.mcp._c031_validate) as validate, mock.patch.object(
                        self.mcp, "_run_result", side_effect=AssertionError("unused legacy command path")):
                    result = probe()
                    self.assert_c031_unverified(result)
                    reason = result.get("blocker", result.get("error", ""))
                    expected_calls = {"missing-gate": 0, "corrupt-seed": 0, "changed-source": 1,
                                      "nonzero": 1, "timeout": 1, "markers-only": 3}[failure]
                    self.assertEqual(command.call_count, expected_calls)
                    if failure == "missing-gate":
                        self.assertIn("c0_capacity.sh", reason)
                    elif failure == "corrupt-seed":
                        self.assertRegex(reason, r"pinned executable is unavailable or invalid: c0_backend|component artifact is missing or does not match")
                    elif failure == "changed-source":
                        self.assertEqual(reason, "input identity changed during c0_frontend")
                    elif failure in ("nonzero", "timeout"):
                        self.assertEqual(reason, "c0_frontend failed or did not reap its owned children")
                        self.assertEqual(result["timed_out"], failure == "timeout")
                        self.assertEqual(result["exit_code"], None if failure == "timeout" else 1)
                        self.assertEqual(result["probe_status"], "TIMED_OUT" if failure == "timeout" else "UNEXPECTED_RESULT")
                    else:
                        self.assertEqual(reason, "missing or duplicate actual-source generation receipt")
                    if failure == "markers-only":
                        validate.assert_called_once()
                    else:
                        validate.assert_not_called()
                    expected_changes = {"missing-gate": {gate}, "corrupt-seed": {seed},
                                        "changed-source": {source}}.get(failure, set())
                    self.assertEqual({path for path, data in original.items()
                                      if not path.exists() or path.read_bytes() != data}, expected_changes)
                    self.assertIsNone(self.mcp._C031_SCOPE.get())
        self.assertEqual(self.mcp._sha256(gate), self.mcp._C031_GATE_SHA256)

    def test_c031_generation_evidence_does_not_promote_full_compiler(self):
        self.c031_probe_fixture()
        before = self.mcp._c031_inputs()
        inputs = {
            "bootstrap/compiler/c0/frontend.nql", "bootstrap/compiler/c0/backend.nql", "bootstrap/compiler/c0/inspect_ir.nql",
            "tests/bootstrap/test_c0_component_generations.py", "tests/bootstrap/c031_support.py",
            "tests/bootstrap/c031_debugger.py", "tests/bootstrap/c0_capacity.sh",
            "tests/bootstrap/c032_support.py", "examples/canonical/native_cat.nql", "examples/canonical/ready.nql", "examples/canonical/hex_byte.nql",
            "tests/bootstrap/c0_native_os.sh", "tests/bootstrap/fixtures/c032/predecessor/hashes.json",
            "bootstrap/compiler/b0/compiler.nql0", "bootstrap/stage0/x86_64-linux/stage0.seed",
            "tests/bootstrap/fixtures/c031/predecessor/hashes.json",
        }
        for pattern in ("bootstrap/**/x86_64-linux/*.seed", "bootstrap/**/x86_64-linux/*.sha256",
                        "tests/bootstrap/test_c0_*.py", "tests/bootstrap/fixtures/c031/predecessor/*.nql*",
                        "tests/bootstrap/fixtures/c032/predecessor/*.nql"):
            inputs.update(str(path.relative_to(self.root)) for path in self.root.glob(pattern))
        fabricated = dict(component_generations_verified=True, identities={}, stages=[],
                          artifacts={}, comparisons=[], checks=[], rejections=[], oracles=[], cwd=str(self.root),
                          argv=[str(self.root / "tests/bootstrap/test_c0_component_generations.py"), "-v"])
        fabricated["identities"] = {str((self.root / name).resolve()): {key: before[name][key]
                                    for key in ("bytes", "sha256")} for name in inputs}

        def run(command, directory, timeout, env=None):
            observed = self.c031_gate_result(command, directory, timeout, env)
            if pathlib.Path(command[-1]).name == "c0_capacity.sh":
                receipt = pathlib.Path(env["C031_WORK"]) / "test_actual_sources_build_and_rebuild-fabricated"
                receipt.mkdir()
                (receipt / "receipt.json").write_text(json.dumps(fabricated))
            return observed

        for probe in (self.mcp.run_c0_frontend_probe, self.mcp.run_c0_backend_probe):
            with self.subTest(probe=probe.__name__), mock.patch.object(
                    self.mcp, "_c031_command", side_effect=run) as command, mock.patch.object(
                    self.mcp, "_c031_validate", wraps=self.mcp._c031_validate) as validate, mock.patch.object(
                    self.mcp, "_c031_records", wraps=self.mcp._c031_records) as records:
                result = probe()
                self.assert_c031_unverified(result)
                self.assertEqual(command.call_count, 3)
                validate.assert_called_once()
                records.assert_called_once()
                self.assertEqual(records.call_args.args[0], [])
                self.assertEqual(len(records.call_args.args[1]), 275)
                self.assertEqual(result["blocker"], "incomplete or duplicate label set")
                self.assertEqual(validate.call_args.args[1], before)
                self.assertIsNone(self.mcp._C031_SCOPE.get())
        for stage in ("full_compiler", "self_hosting", "verified"):
            self.assertEqual(self.mcp.canonical_bootstrap_status()["stages"][stage]["status"],
                             "NOT_IMPLEMENTED")

    def test_c031_lifecycle_reader_requires_a_complete_bounded_record(self):
        base = dict(exit_code=0, timed_out=False, cleanup_complete=True,
                    interrupted=False, leaked_descendants=False)
        wire = json.dumps(base).encode()
        for index, data in enumerate((
                wire, wire.ljust(4096), wire.ljust(4097), wire[:-1], wire + b"\xff", b"[]",
                b'{"exit_code":0,' + wire[1:], b"[" * 1600 + b"]" * 1600,
                json.dumps({**base, "exit_code": False}).encode(),
                json.dumps({**base, "leaked_descendants": 0}).encode(),
                json.dumps({**base, "command": []}).encode())):
            with self.subTest(index=index):
                directory = self.root / f"command-{index}"
                script = ("from pathlib import Path\nimport sys\nroot = Path(sys.argv[1])\n"
                          "(root / 'stdout').touch()\n(root / 'stderr').touch()\n"
                          f"(root / 'lifecycle.json').write_bytes({data!r})\n")
                with mock.patch.object(self.mcp, "_C031_SUPERVISOR", script):
                    result = self.mcp._c031_command(["unit"], directory, 5)
                self.assertIs(result["ok"], index < 2)
                self.assertEqual(result["command"], ["unit"])
                self.assertEqual((directory / "lifecycle.json").read_bytes(), data)
                if index >= 2:
                    self.assertFalse(result["cleanup_complete"])
                    self.assertIn("error", result)
        for code in (0, 23):
            with self.subTest(missing="stdout", code=code):
                data = json.dumps({**base, "exit_code": code}).encode()
                script = ("from pathlib import Path\nimport sys\nroot = Path(sys.argv[1])\n"
                          "(root / 'stderr').write_bytes(b'partial diagnostics')\n"
                          f"(root / 'lifecycle.json').write_bytes({data!r})\n")
                with mock.patch.object(self.mcp, "_C031_SUPERVISOR", script):
                    result = self.mcp._c031_command(["unit"], self.root / f"missing-{code}", 5)
                self.assertFalse(result["ok"])
                self.assertEqual(result["exit_code"], code)
                self.assertEqual(result["stderr"], "partial diagnostics")
                self.assertIn("stdout", result["error"])
                self.assertIn("supervisor.stderr_file", result)
        path = self.root / "lifecycle.json"
        path.symlink_to(self.root / "command-0/lifecycle.json")
        with self.assertRaises((ValueError, OSError)):
            self.mcp._c031_gate_data(path)
        path.unlink()
        os.mkfifo(path)
        real_open = os.open

        def nonblocking_open(path, flags):
            self.assertTrue(flags & os.O_NONBLOCK)
            return real_open(path, flags)

        with mock.patch.object(self.mcp.os, "open", side_effect=nonblocking_open):
            with self.assertRaises((ValueError, OSError)):
                self.mcp._c031_gate_data(path)

    def test_c031_scoped_runner_preserves_raw_output_before_display_truncation(self):
        interpreter = os.path.abspath(sys.executable)
        # This relative executable exists only in the server's startup
        # directory. Both supervisors run from the distinct project root.
        launch = self.mcp.ROOT / "launch"
        launch.mkdir()
        alias = launch / "server-python"
        alias.symlink_to(interpreter)
        previous = pathlib.Path.cwd()
        with mock.patch.object(sys, "executable", "./server-python"):
            try:
                os.chdir(launch)
                server = load_mcp(self.root)
            finally:
                os.chdir(previous)
            server.MAX_STDOUT_BYTES = 96
            result = server._c031_command(
                [interpreter, "-c", "print('x' * 512)"], self.root / "command", 5)
            plain = server._run_process([interpreter, "-c", "print(42)"], cwd=self.root,
                                        timeout=5, env=None, stdin=None)
        self.assertEqual(server._SUPERVISOR_PYTHON, str(alias))
        self.assertEqual((plain.returncode, plain.stdout, plain.stderr), (0, b"42\n", b""))
        self.assertTrue(result["ok"], result)
        self.assertTrue(result["cleanup_complete"])
        self.assertTrue(result["stdout_truncated"])
        raw = pathlib.Path(result["stdout_file"]["path"]).read_bytes()
        self.assertEqual(raw, b"x" * 512 + b"\n")
        self.assertEqual(result["stdout_file"]["sha256"], hashlib.sha256(raw).hexdigest())

    def test_c031_scoped_timeout_reaps_descendant_in_another_session(self):
        pid_file = self.root / "child.pid"
        script = ("import pathlib,subprocess,sys,time\n"
                  "child=subprocess.Popen([sys.executable,'-c','import time; time.sleep(60)'],start_new_session=True)\n"
                  "pathlib.Path(sys.argv[1]).write_text(str(child.pid))\n"
                  "time.sleep(60)\n")
        result = self.mcp._c031_command([sys.executable, "-c", script, str(pid_file)],
                                        self.root / "timeout", 5)
        self.assertFalse(result["ok"])
        self.assertTrue(result["timed_out"])
        self.assertTrue(result["cleanup_complete"], result)
        self.assertTrue(pid_file.is_file(), result)
        with self.assertRaises(ProcessLookupError):
            os.kill(int(pid_file.read_text()), 0)

    def test_c031_metadata_resource_does_not_execute_verification(self):
        with mock.patch.object(self.mcp.subprocess, "Popen", side_effect=AssertionError("metadata launched a compiler")):
            text = self.mcp.current_development_resource()
            metadata = self.mcp.canonical_bootstrap_status()
        self.assertIn("fresh_probe_required", text)
        self.assert_c031_unverified(metadata)

    def test_c031_b0_build_stages_do_not_consume_nqaf(self):
        # A private parser fixture, not executable generation/capability evidence.
        directory = self.root / "test_actual_sources_build_and_rebuild-parser"
        directory.mkdir()
        fingerprints = lambda data: dict(bytes=len(data), sha256=hashlib.sha256(data).hexdigest())
        inputs = {
            "bootstrap/compiler/c0/frontend.nql", "bootstrap/compiler/c0/backend.nql", "bootstrap/compiler/c0/inspect_ir.nql",
            "tests/bootstrap/test_c0_component_generations.py", "tests/bootstrap/c031_support.py",
            "tests/bootstrap/c031_debugger.py", "tests/bootstrap/c0_capacity.sh",
            "tests/bootstrap/test_c0_never_frontend.py", "tests/bootstrap/test_c0_never.py",
            "tests/bootstrap/test_c0_signatures.py", "tests/bootstrap/test_c0_byte_access.py",
            "tests/bootstrap/test_c0_lowering.py", "tests/bootstrap/test_c0_local_buffers.py",
            "tests/bootstrap/c032_support.py", "examples/canonical/native_cat.nql", "examples/canonical/ready.nql", "examples/canonical/hex_byte.nql",
            "tests/bootstrap/c0_native_os.sh", "tests/bootstrap/fixtures/c032/predecessor/hashes.json",
            "bootstrap/compiler/b0/compiler.nql0", "bootstrap/stage0/x86_64-linux/stage0.seed",
            "tests/bootstrap/fixtures/c031/predecessor/hashes.json",
        }
        definition = ast.parse((REPO_ROOT / "tests/bootstrap/test_c0_component_generations.py").read_text())
        selectors = next(ast.literal_eval(n.value) for n in definition.body if isinstance(n, ast.Assign)
            and any(isinstance(t, ast.Name) and t.id == "GENERATION_ORACLES" for t in n.targets))
        predecessors = {name: fingerprints(name.encode())["sha256"]
                        for name in ("b0.seed", "c0-frontend.seed", "c0-backend.seed")}
        for name in inputs:
            path = self.root / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(b"")
        (self.root / "tests/bootstrap/test_c0_component_generations.py").write_text(
            "GENERATION_ORACLES = " + repr(selectors) + "\n")
        (self.root / "tests/bootstrap/fixtures/c031/predecessor/hashes.json").write_text(
            json.dumps(dict(artifacts=predecessors)))
        # The reduced parser fixture still checks each named oracle against real source.
        for module in {s.split(".")[0] for s in selectors}:
            name = f"tests/bootstrap/{module}.py"
            shutil.copyfile(REPO_ROOT / name, self.root / name)
            inputs.add(name)
        before = {name: self.mcp._c031_fingerprint(self.root / name) for name in inputs}
        artifacts = {}
        for generation in ("A1", "A2", "B", "C", "predecessor"):
            for component in (("b0", "frontend", "backend") if generation == "predecessor"
                              else ("frontend", "backend")):
                label = generation + "-" + component
                data = ("b0.seed" if component == "b0" else f"c0-{component}.seed").encode()
                path = directory / (label + ".artifact")
                path.write_bytes(data)
                artifacts[label] = dict(path=str(path), **fingerprints(data))
                if generation == "A1":
                    before[f"bootstrap/compiler/c0/x86_64-linux/c0-{component}.seed"] = fingerprints(data)
        identity = lambda label: {key: artifacts[label][key] for key in ("bytes", "sha256")}
        pairs = {**{f"A1-A2-{c}": (f"A1-{c}", f"A2-{c}") for c in ("frontend", "backend")},
                 **{f"selected-A1-{c}": (f"A1-{c}", f"A1-{c}") for c in ("frontend", "backend")},
                 **{f"B-C-{c}": (f"B-{c}", f"C-{c}") for c in ("frontend", "backend")}}
        stages = []
        for generation in ("A1", "A2"):
            for component in ("frontend", "backend"):
                label = generation + "-" + component
                prefix = directory / f"{len(stages):03d}-{label}"
                for suffix in ("stdin", "stdout", "stderr"):
                    pathlib.Path(str(prefix) + "." + suffix).write_bytes(b"")
                stages.append(dict(label=label, prefix=str(prefix), returncode=0, timed_out=False,
                                   binary=str(self.root / "bootstrap/compiler/b0/x86_64-linux/b0.seed"),
                                   command=["b0.seed", "--compiler-profile"],
                                   input=fingerprints(b""), stdout=fingerprints(b""), stderr=fingerprints(b"")))
        oracles = []
        for generation in ("B", "C"):
            components = {c: dict(path=str(directory / (generation + "-" + c)),
                                  **identity(generation + "-" + c)) for c in ("frontend", "backend")}
            oracles.append(dict(generation=generation, components=components, selectors=selectors,
                                returncode=0, timed_out=False, child_reaped=True, temporary_removed=True,
                                environment={"C0_FRONTEND": components["frontend"]["path"],
                                             "C0_BACKEND": components["backend"]["path"],
                                             "PYTHONPATH": str(self.root / "tests/bootstrap"),
                                             "TMPDIR": "/tmp/c031-oracle-" + generation,
                                             "C032_NATIVE_EVIDENCE_DIR": str(directory / (generation + "-native-machine"))}))
        receipt = dict(component_generations_verified=True, rejections=[], cwd=str(self.root),
                       argv=[str(self.root / "tests/bootstrap/test_c0_component_generations.py"), "-v"],
                       identities={str((self.root / name).resolve()): before[name] for name in inputs},
                       checks=[dict(label="parser", passed=True)], stages=stages, artifacts=artifacts,
                       comparisons=[dict(label=k, left=identity(a), right=identity(b), first_difference_offset=None)
                                    for k, (a, b) in pairs.items()], oracles=oracles,
                       predecessor_builder="c031_support.build_predecessors",
                       machine_evidence={g: dict(directory=str(directory / (g + "-native-machine"))) for g in ("B", "C")})
        (directory / "receipt.json").write_text(json.dumps(receipt))
        with mock.patch.object(self.mcp, "_c031_native_evidence", return_value={}), mock.patch.object(
                self.mcp, "_c031_inputs", return_value=before), mock.patch.object(
                self.mcp, "_c031_contract", return_value=(
                    {s["label"]: (0, b"") for s in stages}, {"parser"}, set(artifacts))):
            parsed = self.mcp._c031_validate(self.root, before)
        self.assertEqual(parsed["stages"], 4)
        self.assertNotIn("capacity_verified", parsed)

    def test_c031_combined_late_invalidation_clears_success_status(self):
        def components():
            self.mcp._C031_SCOPE.get()["proof"] = dict(
                ok=True, input_identities={}, gates=[], timed_out=False, exit_code=0)
            component = dict(ok=True, parse_complete=True, probe_status="SOURCE_AST_TO_ELF_VERIFIED",
                             exit_code=0, timed_out=False, stderr="", blocker="next workload",
                             evidence=self.mcp._C031_SCOPE.get()["proof"],
                             **dict.fromkeys(self.mcp._C031_FLAGS, True))
            return dict(ok=True, parse_complete=True, probe_status="SOURCE_AST_TO_ELF_AND_BOUNDED_GENERATION_VERIFIED",
                        exit_code=0, timed_out=False, stderr="", blocker="next workload",
                        bounded_generation_verified=True, emitter_parse_complete=True,
                        generation_c_identical=True, generation_d_identical=True,
                        diagnostic_identical=True, source_expectation_matches=True,
                        frontend=dict(component), backend=dict(component))

        with mock.patch.object(self.mcp, "_run_c0_probe", side_effect=components), mock.patch.object(
                self.mcp, "_c031_inputs", return_value={"changed-input": {}}):
            result = self.mcp.run_c0_probe()
        self.assertFalse(result["ok"])
        self.assertEqual(result["probe_status"], "UNEXPECTED_RESULT")
        self.assertFalse(result["parse_complete"])
        self.assertIsNone(result["exit_code"])
        self.assertFalse(result["timed_out"])
        self.assertFalse(result["bounded_generation_verified"])
        for item in (result, result["frontend"], result["backend"]):
            self.assertFalse(item["ok"])
            self.assertEqual(item["probe_status"], "UNEXPECTED_RESULT")
            self.assertIn("input identity changed", item["error"])
            self.assertEqual(item["blocker"], item["error"])
            self.assertEqual(item["stderr"], item["error"])
            self.assertIsNone(item["exit_code"])
            self.assertFalse(item["parse_complete"])
            for field, value in item.items():
                if field.endswith(("_verified", "_complete", "_identical")) or field == "source_expectation_matches":
                    self.assertIs(value, False, field)
        for item in (result["frontend"], result["backend"]):
            self.assertFalse(item["evidence"]["ok"])
            self.assertEqual(item["evidence"]["error"], item["error"])
        self.assert_c031_unverified(result)
        self.assertIsNone(self.mcp._C031_SCOPE.get())

    def test_c031_scope_shares_only_within_one_invocation(self):
        marker = object()
        with self.mcp._c031_scope() as first:
            first["proof"] = marker
            with self.mcp._c031_scope() as nested:
                self.assertIs(nested, first)
                self.assertIs(nested["proof"], marker)
        self.assertIsNone(self.mcp._C031_SCOPE.get())
        with self.assertRaisesRegex(RuntimeError, "interrupted invocation"):
            with self.mcp._c031_scope() as second:
                self.assertIsNot(second, first)
                self.assertIsNone(second["proof"])
                raise RuntimeError("interrupted invocation")
        self.assertIsNone(self.mcp._C031_SCOPE.get())

    def test_x86_bootstrap_runner_uses_qemu_on_aarch64(self):
        executable = self.root / "c0.seed"
        with mock.patch.object(
            self.mcp.shutil, "which", return_value="/usr/bin/qemu-x86_64"
        ):
            command = self.mcp._x86_runner(executable, machine="aarch64")
        self.assertEqual(command, ["/usr/bin/qemu-x86_64", str(executable)])

    def test_mcp_self_test_checks_path_escape_and_temp_cleanup(self):
        result = self.mcp.mcp_self_test()
        self.assertTrue(result["ok"])
        checks = {item["name"]: item for item in result["checks"]}
        self.assertTrue(checks["root"]["ok"])
        self.assertTrue(checks["safe_path_escape"]["ok"])
        self.assertTrue(checks["atomic_temp_cleanup"]["ok"])

    def test_migration_verifier_uses_nql_source_and_cleans_unique_temp_dir(self):
        tools_dir = self.root / "tools"
        tools_dir.mkdir()
        (tools_dir / "nql_ir_dump_parser.py").write_text(
            "import pathlib, sys\n"
            "pathlib.Path(sys.argv[2]).write_bytes(pathlib.Path(sys.argv[1]).read_bytes())\n"
            "print(f'OK: {sys.argv[2]}')\n",
            encoding="utf-8",
        )
        nql_source = tools_dir / "nql_ir_dump_parser.nql"
        nql_source.write_text(
            "#!/bin/sh\ncp \"$1\" \"$2\"\nprintf 'OK: %s\\n' \"$2\"\n",
            encoding="utf-8",
        )
        nql_source.chmod(0o755)
        self.mcp.NQLC.write_text(
            "#!/bin/sh\n"
            "src=$1\n"
            "shift\n"
            "test \"$1\" = -o || exit 2\n"
            "cp \"$src\" \"$2\"\n"
            "chmod +x \"$2\"\n",
            encoding="utf-8",
        )
        self.mcp.NQLC.chmod(0o755)

        result = self.mcp.verify_migration(
            "nql_ir_dump_parser", test_input="hello\n"
        )
        self.assertTrue(result["ok"])
        self.assertTrue(result["exit_codes_identical"])
        self.assertTrue(result["stdout_identical"])
        self.assertTrue(result["stderr_identical"])
        self.assertTrue(result["deterministic_artifact"])
        self.assertEqual(
            result["artifact_sha256_first"],
            result["artifact_sha256_second"],
        )
        migration = self.mcp.migration_status()
        self.assertEqual(
            migration["tools"]["nql_ir_dump_parser"]["source"],
            "tools/nql_ir_dump_parser.nql",
        )
        temp_root = self.root / ".nolqu-mcp" / "tmp"
        self.assertEqual(list(temp_root.iterdir()) if temp_root.exists() else [], [])

    def test_destructive_and_remote_tools_require_explicit_boundaries(self):
        victim = self.root / "victim.nql"
        victim.write_text("data\n", encoding="utf-8")
        denied = self.mcp.delete_file("victim.nql")
        self.assertIn("confirm=true", denied)
        self.assertTrue(victim.exists())
        allowed = self.mcp.delete_file("victim.nql", confirm=True)
        self.assertIn("OK:", allowed)
        self.assertFalse(victim.exists())

        os.environ.pop("NOLQU_MCP_ALLOW_REMOTE", None)
        remote = self.mcp.git_push(confirm=True)
        self.assertIsInstance(remote, dict)
        self.assertFalse(remote["ok"])
        self.assertEqual(remote["capability"], "REMOTE")

    def test_resources_and_prompts_expose_canonical_architecture(self):
        architecture = self.mcp.architecture_resource()
        self.assertIn("Machine-Level Foundation", architecture)
        self.assertIn("Full NolQu-L Compiler", architecture)
        self.assertNotIn("LLVM\n        ↓", architecture)
        workflow = self.mcp.develop_c0_milestone()
        self.assertIn("first measured blocker", workflow)
        self.assertIn("Do not generalize", workflow)
        self.assertIn("NOLQU_MAJOR_DEVELOPMENT_UPD_REVISED.md", workflow)
        self.assertIn("docs/project/CHANGELOG.md", workflow)
        self.assertIn("out of public pushes", workflow)

    def test_authority_resources_read_exact_headings_from_revised_document(self):
        # Original headings below are exact legacy input fixtures. Generated
        # messages use English; reading a source section preserves its bytes.
        sections = (
            ("1. NINE PILLARS OF NOLQU-L", "Revised compatibility policy."),
            ("7. LEXER", "Lexer contract."),
            ("8. PARSER", "Parser contract."),
            ("12. NOLQU IR", "IR contract."),
            ("33. FFI DAN ABI", "ABI contract."),
            ("39. DIAGNOSTIC SYSTEM", "Diagnostic contract."),
        )
        document = "See `# 1. NINE PILLARS OF NOLQU-L` below.\n"
        document += "# 1. NINE PILLARS OF NOLQU-L INDEX\nNot the policy.\n"
        rendered = []
        for title, body in sections:
            section = f"# {title}\n\n{body}\n## Details\nKeep subsections.\n"
            document += section + "\n"
            rendered.append(section)
        (self.root / "NOLQU_MAJOR_DEVELOPMENT_UPD_REVISED.md").write_text(
            document, encoding="utf-8"
        )
        (self.root / "NOLQU_MAJOR_DEVELOPMENT.md").write_text(
            "# 1. NINE PILLARS OF NOLQU-L\nObsolete policy.\n", encoding="utf-8"
        )
        for resource, expected in (
            (self.mcp.nine_pillars_resource, rendered[0]),
            (self.mcp.grammar_resource, rendered[1] + "\n" + rendered[2]),
            (self.mcp.ir_resource, rendered[3]),
            (self.mcp.abi_resource, rendered[4]),
            (self.mcp.diagnostics_resource, rendered[5]),
        ):
            with self.subTest(resource=resource.__name__):
                self.assertEqual(resource(), expected)

    def test_abi_resource_prefers_english_heading_and_keeps_legacy_input(self):
        authority = self.root / "NOLQU_MAJOR_DEVELOPMENT_UPD_REVISED.md"
        english = "# 33. FFI AND ABI\n\nEnglish ABI contract.\n"
        legacy = "# 33. FFI DAN ABI\n\nLegacy ABI contract.\n"
        authority.write_text(legacy + english, encoding="utf-8")
        self.assertEqual(self.mcp.abi_resource(), english)
        authority.write_text(legacy, encoding="utf-8")
        self.assertEqual(self.mcp.abi_resource(), legacy)

    def test_c0_version_reads_english_authority_without_overriding_source(self):
        authority = self.root / "NOLQU_MAJOR_DEVELOPMENT_UPD_REVISED.md"
        authority.write_text(
            "Core Compiler through subphase C0.18\n"
            "Core Compiler emitter through subphase C0.25\n", encoding="utf-8"
        )
        self.assertEqual(self.mcp._current_c0_version(), "C0.25")
        c0_dir = self.root / "bootstrap/compiler/c0"
        c0_dir.mkdir(parents=True)
        (c0_dir / "compiler.nql").write_text("# C0.19 emitter\n", encoding="utf-8")
        self.assertEqual(self.mcp._current_c0_version(), "C0.19")

    def test_authority_resources_do_not_fall_back_to_obsolete_document(self):
        (self.root / "NOLQU_MAJOR_DEVELOPMENT.md").write_text(
            "# 1. NINE PILLARS OF NOLQU-L\nObsolete policy.\n", encoding="utf-8"
        )
        self.assertEqual(
            self.mcp.nine_pillars_resource(),
            "ERROR: NOLQU_MAJOR_DEVELOPMENT_UPD_REVISED.md is missing",
        )
        (self.root / "NOLQU_MAJOR_DEVELOPMENT_UPD_REVISED.md").write_text(
            "See `# 1. NINE PILLARS OF NOLQU-L` in the missing section.\n",
            encoding="utf-8",
        )
        self.assertEqual(
            self.mcp.nine_pillars_resource(),
            "ERROR: section not found: 1. NINE PILLARS OF NOLQU-L",
        )

    def test_c0_version_fallback_uses_revised_authority_but_source_wins(self):
        # Preserve the original wording to test historical input compatibility.
        (self.root / "NOLQU_MAJOR_DEVELOPMENT.md").write_text(
            "Core Compiler sampai subfase C0.99\n", encoding="utf-8"
        )
        self.assertEqual(self.mcp._current_c0_version(), "unknown")
        (self.root / "NOLQU_MAJOR_DEVELOPMENT_UPD_REVISED.md").write_text(
            "Core Compiler sampai subfase C0.18\n"
            "Core Compiler emitter sampai subfase C0.25\n",
            encoding="utf-8",
        )
        self.assertEqual(self.mcp._current_c0_version(), "C0.25")
        c0_dir = self.root / "bootstrap/compiler/c0"
        c0_dir.mkdir(parents=True)
        (c0_dir / "compiler.nql").write_text("# C0.19 emitter\n", encoding="utf-8")
        self.assertEqual(self.mcp._current_c0_version(), "C0.19")

    def test_c0_probe_reports_complete_parse_before_full_emission(self):
        (self.root / "NOLQU_MAJOR_DEVELOPMENT.md").write_text(
            "Core Compiler sampai subfase C0.18 sekarang PASS.\n",
            encoding="utf-8",
        )
        c0_dir = self.root / "bootstrap" / "compiler" / "c0"
        seed_dir = c0_dir / "x86_64-linux"
        seed_dir.mkdir(parents=True)
        (c0_dir / "compiler.nq").write_text(
            "# C0.18 stream compiler.\n", encoding="utf-8"
        )
        (seed_dir / "c0.seed").write_bytes(b"c0")
        (seed_dir / "c0-successor.seed").write_bytes(b"seed")
        (c0_dir / "successor.nq").write_text("complete successor\n", encoding="utf-8")
        fixture = self.root / "tests" / "bootstrap" / "fixtures" / "c0"
        fixture.mkdir(parents=True)
        (fixture / "successor_parse_stmts.nq").write_text(
            "parser fixture\n", encoding="utf-8"
        )
        parser_build = subprocess.CompletedProcess(
            args=["c0"], returncode=0, stdout=b"parser", stderr=b"",
        )
        parsed = subprocess.CompletedProcess(
            args=["parser"], returncode=0, stdout=b"", stderr=b"",
        )
        with mock.patch.object(
            self.mcp, "_x86_runner", side_effect=(["c0"], ["parser"])
        ), mock.patch.object(
            self.mcp.subprocess, "run", side_effect=(parser_build, parsed)
        ):
            result = self.mcp.run_c0_probe()

        self.assertTrue(result["ok"])
        self.assertEqual(result["c0_version"], "C0.18")
        self.assertEqual(result["probe_status"], "PARSED")
        self.assertIsNone(result["source_line"])
        self.assertEqual(result["blocker"], "full compiler emission")
        self.assertTrue(result["parse_complete"])
        self.assertIn(
            {"milestone": "C0.18", "blocker": "full compiler emission", "line": None},
            self.mcp.c0_probe_history(),
        )

    def test_c0_probe_verifies_c019_bounded_generations(self):
        c0_dir = self.root / "bootstrap" / "compiler" / "c0"
        seed_dir = c0_dir / "x86_64-linux"
        seed_dir.mkdir(parents=True)
        (c0_dir / "compiler.nq").write_text(
            "# C0.19 stream compiler.\n", encoding="utf-8"
        )
        (seed_dir / "c0.seed").write_bytes(b"c0")
        (seed_dir / "c0-successor.seed").write_bytes(b"successor")
        (c0_dir / "successor.nq").write_text(
            "bounded successor\n", encoding="utf-8"
        )
        fixture = self.root / "tests" / "bootstrap" / "fixtures" / "c0"
        fixture.mkdir(parents=True)
        (fixture / "successor_self_emit.nq").write_text(
            "self emitter fixture\n", encoding="utf-8"
        )
        compiler_output = b"\x7fELFbounded-generation"
        compile_result = subprocess.CompletedProcess(
            args=["c0"], returncode=0, stdout=compiler_output, stderr=b"",
        )
        generation_c = subprocess.CompletedProcess(
            args=["generation-b"], returncode=0,
            stdout=compiler_output, stderr=b"",
        )
        generation_d = subprocess.CompletedProcess(
            args=["generation-c"], returncode=0,
            stdout=compiler_output, stderr=b"",
        )
        with mock.patch.object(
            self.mcp, "_x86_runner",
            side_effect=(["c0"], ["generation-b"], ["generation-c"]),
        ), mock.patch.object(
            self.mcp.subprocess, "run",
            side_effect=(compile_result, generation_c, generation_d),
        ):
            result = self.mcp.run_c0_probe()

        self.assertTrue(result["ok"])
        self.assertEqual(result["c0_version"], "C0.19")
        self.assertEqual(result["probe_status"], "BOUNDED_GENERATION_VERIFIED")
        self.assertEqual(result["blocker"], "general full compiler implementation")
        self.assertTrue(result["parse_complete"])
        self.assertTrue(result["bounded_generation_verified"])
        self.assertTrue(result["generation_c_identical"])
        self.assertTrue(result["generation_d_identical"])
        self.assertIn(
            {
                "milestone": "C0.19",
                "blocker": "general full compiler implementation",
                "line": None,
            },
            self.mcp.c0_probe_history(),
        )

    def test_c0_probe_verifies_c020_indirect_source_scan(self):
        c0_dir = self.root / "bootstrap" / "compiler" / "c0"
        seed_dir = c0_dir / "x86_64-linux"
        seed_dir.mkdir(parents=True)
        (c0_dir / "compiler.nq").write_text(
            "# C0.20 stream compiler.\n", encoding="utf-8"
        )
        (seed_dir / "c0.seed").write_bytes(b"c0")
        (seed_dir / "c0-successor.seed").write_bytes(b"successor")
        (c0_dir / "successor.nq").write_text(
            "bounded successor\n", encoding="utf-8"
        )
        fixture = self.root / "tests" / "bootstrap" / "fixtures" / "c0"
        fixture.mkdir(parents=True)
        (fixture / "runtime_byte_load_at.nq").write_text(
            "indirect load fixture\n", encoding="utf-8"
        )
        (fixture / "runtime_byte_load_at_scan.nq").write_text(
            "source scan fixture\n", encoding="utf-8"
        )
        (fixture / "successor_self_emit.nq").write_text(
            "self emitter fixture\n", encoding="utf-8"
        )

        scan_input = b"fn main(){\nreturn 42}\n"
        compiler_output = b"\x7fELFbounded-generation"
        results = (
            subprocess.CompletedProcess(
                args=["c0"], returncode=0,
                stdout=b"\x7fELFindirect-load", stderr=b"",
            ),
            subprocess.CompletedProcess(
                args=["indirect-load"], returncode=90,
                stdout=b"", stderr=b"",
            ),
            subprocess.CompletedProcess(
                args=["c0"], returncode=0,
                stdout=b"\x7fELFsource-scan", stderr=b"",
            ),
            subprocess.CompletedProcess(
                args=["source-scan"], returncode=0,
                stdout=scan_input, stderr=b"",
            ),
            subprocess.CompletedProcess(
                args=["c0"], returncode=0,
                stdout=compiler_output, stderr=b"",
            ),
            subprocess.CompletedProcess(
                args=["generation-b"], returncode=0,
                stdout=compiler_output, stderr=b"",
            ),
            subprocess.CompletedProcess(
                args=["generation-c"], returncode=0,
                stdout=compiler_output, stderr=b"",
            ),
        )
        with mock.patch.object(
            self.mcp, "_x86_runner",
            side_effect=(
                ["c0"], ["indirect-load"], ["c0"], ["source-scan"],
                ["c0"], ["generation-b"], ["generation-c"],
            ),
        ), mock.patch.object(self.mcp.subprocess, "run", side_effect=results):
            result = self.mcp.run_c0_probe()

        self.assertTrue(result["ok"])
        self.assertEqual(result["c0_version"], "C0.20")
        self.assertEqual(
            result["probe_status"],
            "INDIRECT_LOAD_AND_BOUNDED_GENERATION_VERIFIED",
        )
        self.assertTrue(result["indirect_load_verified"])
        self.assertTrue(result["source_scan_verified"])
        self.assertTrue(result["bounded_generation_verified"])
        self.assertEqual(
            result["blocker"],
            "indirect byte store for source-driven token tables",
        )
        self.assertIn(
            {
                "milestone": "C0.20",
                "blocker": "indirect byte store for source-driven token tables",
                "line": None,
            },
            self.mcp.c0_probe_history(),
        )

    def test_c0_probe_verifies_c021_indirect_store(self):
        c0_dir = self.root / "bootstrap" / "compiler" / "c0"
        seed_dir = c0_dir / "x86_64-linux"
        seed_dir.mkdir(parents=True)
        (c0_dir / "compiler.nq").write_text(
            "# C0.21 stream compiler.\n", encoding="utf-8"
        )
        (seed_dir / "c0.seed").write_bytes(b"c0")
        (seed_dir / "c0-successor.seed").write_bytes(b"successor")
        (c0_dir / "successor.nq").write_text(
            "bounded successor\n", encoding="utf-8"
        )
        fixture = self.root / "tests" / "bootstrap" / "fixtures" / "c0"
        fixture.mkdir(parents=True)
        for name in (
            "runtime_byte_load_at.nq",
            "runtime_byte_load_at_scan.nq",
            "runtime_byte_store_at.nq",
            "runtime_byte_store_at_copy.nq",
            "successor_self_emit.nq",
        ):
            (fixture / name).write_text(f"{name}\n", encoding="utf-8")

        scan_input = b"fn main(){\nreturn 42}\n"
        copy_input = b"NQL!"
        compiler_output = b"\x7fELFbounded-generation"
        results = (
            subprocess.CompletedProcess(
                args=["c0"], returncode=0,
                stdout=b"\x7fELFindirect-load", stderr=b"",
            ),
            subprocess.CompletedProcess(
                args=["indirect-load"], returncode=90,
                stdout=b"", stderr=b"",
            ),
            subprocess.CompletedProcess(
                args=["c0"], returncode=0,
                stdout=b"\x7fELFsource-scan", stderr=b"",
            ),
            subprocess.CompletedProcess(
                args=["source-scan"], returncode=0,
                stdout=scan_input, stderr=b"",
            ),
            subprocess.CompletedProcess(
                args=["c0"], returncode=0,
                stdout=b"\x7fELFindirect-store", stderr=b"",
            ),
            subprocess.CompletedProcess(
                args=["indirect-store"], returncode=91,
                stdout=b"", stderr=b"",
            ),
            subprocess.CompletedProcess(
                args=["c0"], returncode=0,
                stdout=b"\x7fELFtable-copy", stderr=b"",
            ),
            subprocess.CompletedProcess(
                args=["table-copy"], returncode=0,
                stdout=copy_input, stderr=b"",
            ),
            subprocess.CompletedProcess(
                args=["c0"], returncode=0,
                stdout=compiler_output, stderr=b"",
            ),
            subprocess.CompletedProcess(
                args=["generation-b"], returncode=0,
                stdout=compiler_output, stderr=b"",
            ),
            subprocess.CompletedProcess(
                args=["generation-c"], returncode=0,
                stdout=compiler_output, stderr=b"",
            ),
        )
        with mock.patch.object(
            self.mcp, "_x86_runner",
            side_effect=(
                ["c0"], ["indirect-load"], ["c0"], ["source-scan"],
                ["c0"], ["indirect-store"], ["c0"], ["table-copy"],
                ["c0"], ["generation-b"], ["generation-c"],
            ),
        ), mock.patch.object(self.mcp.subprocess, "run", side_effect=results):
            result = self.mcp.run_c0_probe()

        self.assertTrue(result["ok"])
        self.assertEqual(result["c0_version"], "C0.21")
        self.assertEqual(
            result["probe_status"],
            "INDIRECT_STORE_AND_BOUNDED_GENERATION_VERIFIED",
        )
        self.assertTrue(result["indirect_load_verified"])
        self.assertTrue(result["source_scan_verified"])
        self.assertTrue(result["indirect_store_verified"])
        self.assertTrue(result["source_table_copy_verified"])
        self.assertTrue(result["bounded_generation_verified"])
        self.assertEqual(result["blocker"], "source-driven tokenization")
        self.assertIn(
            {
                "milestone": "C0.21",
                "blocker": "source-driven tokenization",
                "line": None,
            },
            self.mcp.c0_probe_history(),
        )

    def test_c0_probe_verifies_c022_source_byte_tokens(self):
        c0_dir = self.root / "bootstrap" / "compiler" / "c0"
        seed_dir = c0_dir / "x86_64-linux"
        seed_dir.mkdir(parents=True)
        (c0_dir / "compiler.nq").write_text(
            "# C0.22 stream compiler.\n", encoding="utf-8"
        )
        (seed_dir / "c0.seed").write_bytes(b"c0")
        (seed_dir / "c0-successor.seed").write_bytes(b"successor")
        (c0_dir / "successor.nq").write_text(
            "bounded successor\n", encoding="utf-8"
        )
        (c0_dir / "source_byte_tokenizer.nql").write_text(
            "fn main() { return 0 }\n", encoding="utf-8"
        )
        fixture = self.root / "tests" / "bootstrap" / "fixtures" / "c0"
        fixture.mkdir(parents=True)
        for name in (
            "runtime_byte_load_at.nq",
            "runtime_byte_load_at_scan.nq",
            "runtime_byte_store_at.nq",
            "runtime_byte_store_at_copy.nq",
            "successor_self_emit.nq",
        ):
            (fixture / name).write_text(f"{name}\n", encoding="utf-8")

        scan_input = b"fn main(){\nreturn 42}\n"
        copy_input = b"NQL!"
        token_input = b"fn 42+\n"
        token_output = bytes((len(token_input),)) + b"".join(
            bytes((value, offset, 1))
            for offset, value in enumerate(token_input)
        ) + bytes((16 - len(token_input)) * 3)
        compiler_output = b"\x7fELFbounded-generation"
        results = (
            subprocess.CompletedProcess(
                args=["c0"], returncode=0,
                stdout=b"\x7fELFindirect-load", stderr=b"",
            ),
            subprocess.CompletedProcess(
                args=["indirect-load"], returncode=90,
                stdout=b"", stderr=b"",
            ),
            subprocess.CompletedProcess(
                args=["c0"], returncode=0,
                stdout=b"\x7fELFsource-scan", stderr=b"",
            ),
            subprocess.CompletedProcess(
                args=["source-scan"], returncode=0,
                stdout=scan_input, stderr=b"",
            ),
            subprocess.CompletedProcess(
                args=["c0"], returncode=0,
                stdout=b"\x7fELFindirect-store", stderr=b"",
            ),
            subprocess.CompletedProcess(
                args=["indirect-store"], returncode=91,
                stdout=b"", stderr=b"",
            ),
            subprocess.CompletedProcess(
                args=["c0"], returncode=0,
                stdout=b"\x7fELFtable-copy", stderr=b"",
            ),
            subprocess.CompletedProcess(
                args=["table-copy"], returncode=0,
                stdout=copy_input, stderr=b"",
            ),
            subprocess.CompletedProcess(
                args=["c0"], returncode=0,
                stdout=b"\x7fELFsource-byte-tokenizer", stderr=b"",
            ),
            subprocess.CompletedProcess(
                args=["source-byte-tokenizer"], returncode=0,
                stdout=token_output, stderr=b"",
            ),
            subprocess.CompletedProcess(
                args=["source-byte-tokenizer"], returncode=1,
                stdout=b"", stderr=b"runtime: invalid source\n",
            ),
            subprocess.CompletedProcess(
                args=["c0"], returncode=0,
                stdout=compiler_output, stderr=b"",
            ),
            subprocess.CompletedProcess(
                args=["generation-b"], returncode=0,
                stdout=compiler_output, stderr=b"",
            ),
            subprocess.CompletedProcess(
                args=["generation-c"], returncode=0,
                stdout=compiler_output, stderr=b"",
            ),
        )
        with mock.patch.object(
            self.mcp, "_x86_runner",
            side_effect=(
                ["c0"], ["indirect-load"], ["c0"], ["source-scan"],
                ["c0"], ["indirect-store"], ["c0"], ["table-copy"],
                ["c0"], ["source-byte-tokenizer"],
                ["source-byte-tokenizer"], ["c0"],
                ["generation-b"], ["generation-c"],
            ),
        ), mock.patch.object(self.mcp.subprocess, "run", side_effect=results):
            result = self.mcp.run_c0_probe()

        self.assertTrue(result["ok"])
        self.assertEqual(result["c0_version"], "C0.22")
        self.assertEqual(
            result["probe_status"],
            "SOURCE_BYTE_TOKENS_AND_BOUNDED_GENERATION_VERIFIED",
        )
        self.assertTrue(result["indirect_load_verified"])
        self.assertTrue(result["source_scan_verified"])
        self.assertTrue(result["indirect_store_verified"])
        self.assertTrue(result["source_table_copy_verified"])
        self.assertTrue(result["source_byte_tokenizer_verified"])
        self.assertTrue(result["source_byte_tokenizer_overflow_verified"])
        self.assertTrue(result["bounded_generation_verified"])
        self.assertEqual(
            result["blocker"],
            "lexical token classification and coalescing",
        )
        self.assertIn(
            {
                "milestone": "C0.22",
                "blocker": "lexical token classification and coalescing",
                "line": None,
            },
            self.mcp.c0_probe_history(),
        )

    def test_c0_probe_verifies_c023_ascii_classification(self):
        c0_dir = self.root / "bootstrap" / "compiler" / "c0"
        seed_dir = c0_dir / "x86_64-linux"
        seed_dir.mkdir(parents=True)
        (c0_dir / "compiler.nq").write_text(
            "# C0.23 stream compiler.\n", encoding="utf-8"
        )
        (seed_dir / "c0.seed").write_bytes(b"c0")
        (seed_dir / "c0-successor.seed").write_bytes(b"successor")
        (c0_dir / "successor.nq").write_text(
            "bounded successor\n", encoding="utf-8"
        )
        (c0_dir / "source_byte_tokenizer.nql").write_text(
            "fn main() { return 0 }\n", encoding="utf-8"
        )
        fixture = self.root / "tests" / "bootstrap" / "fixtures" / "c0"
        fixture.mkdir(parents=True)
        for name in (
            "runtime_byte_load_at.nq",
            "runtime_byte_load_at_scan.nq",
            "runtime_byte_store_at.nq",
            "runtime_byte_store_at_copy.nq",
            "successor_self_emit.nq",
        ):
            (fixture / name).write_text(f"{name}\n", encoding="utf-8")

        scan_input = b"fn main(){\nreturn 42}\n"
        copy_input = b"NQL!"
        token_input = b"fn 42+\n"
        token_kinds = (4, 4, 1, 5, 5, 15, 1)
        token_output = bytes((len(token_input),)) + b"".join(
            bytes((token_kinds[offset], offset, 1))
            for offset in range(len(token_input))
        ) + bytes((16 - len(token_input)) * 3)
        compiler_output = b"\x7fELFbounded-generation"
        results = (
            subprocess.CompletedProcess(
                args=["c0"], returncode=0,
                stdout=b"\x7fELFindirect-load", stderr=b"",
            ),
            subprocess.CompletedProcess(
                args=["indirect-load"], returncode=90,
                stdout=b"", stderr=b"",
            ),
            subprocess.CompletedProcess(
                args=["c0"], returncode=0,
                stdout=b"\x7fELFsource-scan", stderr=b"",
            ),
            subprocess.CompletedProcess(
                args=["source-scan"], returncode=0,
                stdout=scan_input, stderr=b"",
            ),
            subprocess.CompletedProcess(
                args=["c0"], returncode=0,
                stdout=b"\x7fELFindirect-store", stderr=b"",
            ),
            subprocess.CompletedProcess(
                args=["indirect-store"], returncode=91,
                stdout=b"", stderr=b"",
            ),
            subprocess.CompletedProcess(
                args=["c0"], returncode=0,
                stdout=b"\x7fELFtable-copy", stderr=b"",
            ),
            subprocess.CompletedProcess(
                args=["table-copy"], returncode=0,
                stdout=copy_input, stderr=b"",
            ),
            subprocess.CompletedProcess(
                args=["c0"], returncode=0,
                stdout=b"\x7fELFsource-byte-tokenizer", stderr=b"",
            ),
            subprocess.CompletedProcess(
                args=["source-byte-tokenizer"], returncode=0,
                stdout=token_output, stderr=b"",
            ),
            subprocess.CompletedProcess(
                args=["source-byte-tokenizer"], returncode=1,
                stdout=b"", stderr=b"runtime: invalid source\n",
            ),
            subprocess.CompletedProcess(
                args=["source-byte-tokenizer"], returncode=1,
                stdout=b"", stderr=b"runtime: invalid source\n",
            ),
            subprocess.CompletedProcess(
                args=["c0"], returncode=0,
                stdout=compiler_output, stderr=b"",
            ),
            subprocess.CompletedProcess(
                args=["generation-b"], returncode=0,
                stdout=compiler_output, stderr=b"",
            ),
            subprocess.CompletedProcess(
                args=["generation-c"], returncode=0,
                stdout=compiler_output, stderr=b"",
            ),
        )
        with mock.patch.object(
            self.mcp, "_x86_runner",
            side_effect=(
                ["c0"], ["indirect-load"], ["c0"], ["source-scan"],
                ["c0"], ["indirect-store"], ["c0"], ["table-copy"],
                ["c0"], ["source-byte-tokenizer"],
                ["source-byte-tokenizer"], ["source-byte-tokenizer"],
                ["c0"], ["generation-b"], ["generation-c"],
            ),
        ), mock.patch.object(self.mcp.subprocess, "run", side_effect=results):
            result = self.mcp.run_c0_probe()

        self.assertTrue(result["ok"])
        self.assertEqual(result["c0_version"], "C0.23")
        self.assertEqual(
            result["probe_status"],
            "SOURCE_ASCII_CLASSIFICATION_AND_BOUNDED_GENERATION_VERIFIED",
        )
        self.assertTrue(result["indirect_load_verified"])
        self.assertTrue(result["source_scan_verified"])
        self.assertTrue(result["indirect_store_verified"])
        self.assertTrue(result["source_table_copy_verified"])
        self.assertTrue(result["source_byte_tokenizer_verified"])
        self.assertTrue(result["source_byte_tokenizer_overflow_verified"])
        self.assertTrue(result["source_ascii_classification_verified"])
        self.assertTrue(result["bounded_generation_verified"])
        self.assertEqual(
            result["blocker"],
            "lexical token coalescing and whitespace elision",
        )
        self.assertIn(
            {
                "milestone": "C0.23",
                "blocker": "lexical token coalescing and whitespace elision",
                "line": None,
            },
            self.mcp.c0_probe_history(),
        )

    def test_c0_probe_verifies_c024_token_coalescing(self):
        c0_dir = self.root / "bootstrap" / "compiler" / "c0"
        seed_dir = c0_dir / "x86_64-linux"
        seed_dir.mkdir(parents=True)
        (c0_dir / "compiler.nq").write_text(
            "# C0.24 stream compiler.\n", encoding="utf-8"
        )
        (seed_dir / "c0.seed").write_bytes(b"c0")
        (seed_dir / "c0-successor.seed").write_bytes(b"successor")
        (c0_dir / "successor.nq").write_text(
            "bounded successor\n", encoding="utf-8"
        )
        (c0_dir / "source_byte_tokenizer.nql").write_text(
            "fn main() { return 0 }\n", encoding="utf-8"
        )
        fixture = self.root / "tests" / "bootstrap" / "fixtures" / "c0"
        fixture.mkdir(parents=True)
        for name in (
            "runtime_byte_load_at.nq",
            "runtime_byte_load_at_scan.nq",
            "runtime_byte_store_at.nq",
            "runtime_byte_store_at_copy.nq",
            "successor_self_emit.nq",
        ):
            (fixture / name).write_text(f"{name}\n", encoding="utf-8")

        scan_input = b"fn main(){\nreturn 42}\n"
        copy_input = b"NQL!"
        token_output = bytes((
            3,
            4, 0, 2,
            5, 3, 2,
            15, 5, 1,
        )) + bytes(39)
        coalescing_output = bytes((
            3,
            5, 0, 2,
            4, 2, 1,
            4, 4, 3,
        )) + bytes(39)
        compiler_output = b"\x7fELFbounded-generation"
        results = (
            subprocess.CompletedProcess(
                args=["c0"], returncode=0,
                stdout=b"\x7fELFindirect-load", stderr=b"",
            ),
            subprocess.CompletedProcess(
                args=["indirect-load"], returncode=90,
                stdout=b"", stderr=b"",
            ),
            subprocess.CompletedProcess(
                args=["c0"], returncode=0,
                stdout=b"\x7fELFsource-scan", stderr=b"",
            ),
            subprocess.CompletedProcess(
                args=["source-scan"], returncode=0,
                stdout=scan_input, stderr=b"",
            ),
            subprocess.CompletedProcess(
                args=["c0"], returncode=0,
                stdout=b"\x7fELFindirect-store", stderr=b"",
            ),
            subprocess.CompletedProcess(
                args=["indirect-store"], returncode=91,
                stdout=b"", stderr=b"",
            ),
            subprocess.CompletedProcess(
                args=["c0"], returncode=0,
                stdout=b"\x7fELFtable-copy", stderr=b"",
            ),
            subprocess.CompletedProcess(
                args=["table-copy"], returncode=0,
                stdout=copy_input, stderr=b"",
            ),
            subprocess.CompletedProcess(
                args=["c0"], returncode=0,
                stdout=b"\x7fELFsource-byte-tokenizer", stderr=b"",
            ),
            subprocess.CompletedProcess(
                args=["source-byte-tokenizer"], returncode=0,
                stdout=token_output, stderr=b"",
            ),
            subprocess.CompletedProcess(
                args=["source-byte-tokenizer"], returncode=1,
                stdout=b"", stderr=b"runtime: invalid source\n",
            ),
            subprocess.CompletedProcess(
                args=["source-byte-tokenizer"], returncode=0,
                stdout=coalescing_output, stderr=b"",
            ),
            subprocess.CompletedProcess(
                args=["source-byte-tokenizer"], returncode=1,
                stdout=b"", stderr=b"runtime: invalid source\n",
            ),
            subprocess.CompletedProcess(
                args=["c0"], returncode=0,
                stdout=compiler_output, stderr=b"",
            ),
            subprocess.CompletedProcess(
                args=["generation-b"], returncode=0,
                stdout=compiler_output, stderr=b"",
            ),
            subprocess.CompletedProcess(
                args=["generation-c"], returncode=0,
                stdout=compiler_output, stderr=b"",
            ),
        )
        with mock.patch.object(
            self.mcp, "_x86_runner",
            side_effect=(
                ["c0"], ["indirect-load"], ["c0"], ["source-scan"],
                ["c0"], ["indirect-store"], ["c0"], ["table-copy"],
                ["c0"], ["source-byte-tokenizer"],
                ["source-byte-tokenizer"], ["source-byte-tokenizer"],
                ["source-byte-tokenizer"], ["c0"],
                ["generation-b"], ["generation-c"],
            ),
        ), mock.patch.object(self.mcp.subprocess, "run", side_effect=results):
            result = self.mcp.run_c0_probe()

        self.assertTrue(result["ok"])
        self.assertEqual(result["c0_version"], "C0.24")
        self.assertEqual(
            result["probe_status"],
            "SOURCE_TOKEN_COALESCING_AND_BOUNDED_GENERATION_VERIFIED",
        )
        self.assertTrue(result["source_ascii_classification_verified"])
        self.assertTrue(result["source_token_coalescing_verified"])
        self.assertTrue(result["source_byte_tokenizer_overflow_verified"])
        self.assertTrue(result["bounded_generation_verified"])
        self.assertEqual(
            result["blocker"],
            "source-driven parser over coalesced tokens",
        )
        self.assertIn(
            {
                "milestone": "C0.24",
                "blocker": "source-driven parser over coalesced tokens",
                "line": None,
            },
            self.mcp.c0_probe_history(),
        )

    def test_c0_probe_verifies_c025_expression_parser(self):
        c0_dir = self.root / "bootstrap" / "compiler" / "c0"
        seed_dir = c0_dir / "x86_64-linux"
        seed_dir.mkdir(parents=True)
        (c0_dir / "compiler.nq").write_text(
            "# C0.25 stream compiler.\n", encoding="utf-8"
        )
        (seed_dir / "c0.seed").write_bytes(b"c0")
        (seed_dir / "c0-successor.seed").write_bytes(b"successor")
        (c0_dir / "successor.nq").write_text(
            "bounded successor\n", encoding="utf-8"
        )
        (c0_dir / "source_byte_tokenizer.nql").write_text(
            "fn main() { return 0 }\n", encoding="utf-8"
        )
        (c0_dir / "source_token_parser.nql").write_text(
            "fn main() { return 0 }\n", encoding="utf-8"
        )
        fixture = self.root / "tests" / "bootstrap" / "fixtures" / "c0"
        fixture.mkdir(parents=True)
        for name in (
            "runtime_byte_load_at.nq",
            "runtime_byte_load_at_scan.nq",
            "runtime_byte_store_at.nq",
            "runtime_byte_store_at_copy.nq",
            "successor_self_emit.nq",
        ):
            (fixture / name).write_text(f"{name}\n", encoding="utf-8")

        scan_input = b"fn main(){\nreturn 42}\n"
        copy_input = b"NQL!"
        token_output = bytes((
            3,
            4, 0, 2,
            5, 3, 2,
            15, 5, 1,
        )) + bytes(39)
        coalescing_output = bytes((
            3,
            5, 0, 2,
            4, 2, 1,
            4, 4, 3,
        )) + bytes(39)
        expression_tokens = bytes((
            9,
            4, 0, 1,
            15, 1, 1,
            5, 2, 1,
            16, 3, 1,
            4, 4, 1,
            17, 5, 1,
            5, 6, 1,
            18, 7, 1,
            4, 8, 1,
        )) + bytes(21)
        expression_output = expression_tokens + bytes((1, 1, 0, 9))
        invalid_expression = bytes((
            2,
            4, 0, 1,
            15, 1, 1,
        )) + bytes(42)
        compiler_output = b"\x7fELFbounded-generation"
        parser_output = b"\x7fELFsource-token-parser"
        results = (
            subprocess.CompletedProcess(
                args=["c0"], returncode=0,
                stdout=b"\x7fELFindirect-load", stderr=b"",
            ),
            subprocess.CompletedProcess(
                args=["indirect-load"], returncode=90,
                stdout=b"", stderr=b"",
            ),
            subprocess.CompletedProcess(
                args=["c0"], returncode=0,
                stdout=b"\x7fELFsource-scan", stderr=b"",
            ),
            subprocess.CompletedProcess(
                args=["source-scan"], returncode=0,
                stdout=scan_input, stderr=b"",
            ),
            subprocess.CompletedProcess(
                args=["c0"], returncode=0,
                stdout=b"\x7fELFindirect-store", stderr=b"",
            ),
            subprocess.CompletedProcess(
                args=["indirect-store"], returncode=91,
                stdout=b"", stderr=b"",
            ),
            subprocess.CompletedProcess(
                args=["c0"], returncode=0,
                stdout=b"\x7fELFtable-copy", stderr=b"",
            ),
            subprocess.CompletedProcess(
                args=["table-copy"], returncode=0,
                stdout=copy_input, stderr=b"",
            ),
            subprocess.CompletedProcess(
                args=["c0"], returncode=0,
                stdout=b"\x7fELFsource-byte-tokenizer", stderr=b"",
            ),
            subprocess.CompletedProcess(
                args=["source-byte-tokenizer"], returncode=0,
                stdout=token_output, stderr=b"",
            ),
            subprocess.CompletedProcess(
                args=["source-byte-tokenizer"], returncode=1,
                stdout=b"", stderr=b"runtime: invalid source\n",
            ),
            subprocess.CompletedProcess(
                args=["source-byte-tokenizer"], returncode=0,
                stdout=coalescing_output, stderr=b"",
            ),
            subprocess.CompletedProcess(
                args=["source-byte-tokenizer"], returncode=1,
                stdout=b"", stderr=b"runtime: invalid source\n",
            ),
            subprocess.CompletedProcess(
                args=["c0"], returncode=0,
                stdout=b"\x7fELFtoken-capacity", stderr=b"",
            ),
            subprocess.CompletedProcess(
                args=["c0"], returncode=1,
                stdout=b"",
                stderr=b"input:1:524: error[C0-001]: invalid C0 program\n",
            ),
            subprocess.CompletedProcess(
                args=["c0"], returncode=0,
                stdout=parser_output, stderr=b"",
            ),
            subprocess.CompletedProcess(
                args=["c0"], returncode=0,
                stdout=parser_output, stderr=b"",
            ),
            subprocess.CompletedProcess(
                args=["source-token-parser"], returncode=0,
                stdout=expression_output, stderr=b"",
            ),
            subprocess.CompletedProcess(
                args=["source-token-parser"], returncode=1,
                stdout=b"", stderr=b"runtime: invalid source\n",
            ),
            subprocess.CompletedProcess(
                args=["c0"], returncode=0,
                stdout=compiler_output, stderr=b"",
            ),
            subprocess.CompletedProcess(
                args=["generation-b"], returncode=0,
                stdout=compiler_output, stderr=b"",
            ),
            subprocess.CompletedProcess(
                args=["generation-c"], returncode=0,
                stdout=compiler_output, stderr=b"",
            ),
        )
        with mock.patch.object(
            self.mcp, "_x86_runner",
            side_effect=(
                ["c0"], ["indirect-load"], ["c0"], ["source-scan"],
                ["c0"], ["indirect-store"], ["c0"], ["table-copy"],
                ["c0"], ["source-byte-tokenizer"],
                ["source-byte-tokenizer"], ["source-byte-tokenizer"],
                ["source-byte-tokenizer"], ["c0"], ["c0"], ["c0"], ["c0"],
                ["source-token-parser"], ["source-token-parser"], ["c0"],
                ["generation-b"], ["generation-c"],
            ),
        ), mock.patch.object(self.mcp.subprocess, "run", side_effect=results):
            result = self.mcp.run_c0_probe()

        self.assertTrue(result["ok"])
        self.assertEqual(result["c0_version"], "C0.25")
        self.assertEqual(
            result["probe_status"],
            "SOURCE_EXPRESSION_PARSER_AND_BOUNDED_GENERATION_VERIFIED",
        )
        self.assertTrue(result["source_token_parser_verified"])
        self.assertTrue(result["source_token_parser_invalid_verified"])
        self.assertTrue(result["source_token_capacity_verified"])
        self.assertEqual(
            result["blocker"],
            "source-driven statement grammar and precedence tree construction",
        )
        self.assertIn(
            {
                "milestone": "C0.25",
                "blocker": (
                    "source-driven statement grammar and precedence tree "
                    "construction"
                ),
                "line": None,
            },
            self.mcp.c0_probe_history(),
        )

        (c0_dir / "frontend.nql").write_text("# C0.26 source-to-AST frontend\n")
        for frontend_ok in (True, False):
            frontend_result = {
                "ok": frontend_ok,
                "frontend_version": "C0.26",
                "probe_status": "SOURCE_AST_FRONTEND_VERIFIED" if frontend_ok else "UNEXPECTED_RESULT",
                "blocker": "AST semantic resolution and codegen" if frontend_ok else "frontend failed",
                "evidence": {"exit_code": 0 if frontend_ok else 1, "stderr": "" if frontend_ok else "FAIL tree"},
            }
            with self.subTest(frontend_ok=frontend_ok), mock.patch.object(
                self.mcp, "_x86_runner", return_value=["seed"]
            ), mock.patch.object(self.mcp.subprocess, "run", side_effect=results), mock.patch.object(
                self.mcp, "run_c0_frontend_probe", return_value=frontend_result
            ):
                combined = self.mcp.run_c0_probe()
            self.assertEqual(combined["ok"], frontend_ok)
            self.assertEqual(combined["parse_complete"], frontend_ok)
            self.assertEqual(combined["exit_code"], 0 if frontend_ok else 1)
            self.assertEqual(combined["blocker"], frontend_result["blocker"])
            self.assertTrue(combined["bounded_generation_verified"])
            self.assertEqual(combined["frontend_version"], "C0.26")
            if frontend_ok:
                self.assertEqual(combined["probe_status"], "SOURCE_AST_AND_BOUNDED_GENERATION_VERIFIED")

        self.assertTrue(hasattr(self.mcp, "run_c0_backend_probe"))
        (c0_dir / "backend.nql").write_text("# C0.27 AST backend\n")
        for frontend_ok, backend_ok in ((True, True), (True, False), (False, True), (False, False)):
            frontend_result = {
                "ok": frontend_ok, "frontend_version": "C0.26",
                "probe_status": "SOURCE_AST_FRONTEND_VERIFIED" if frontend_ok else "UNEXPECTED_RESULT",
                "blocker": "semantics" if frontend_ok else "frontend failed",
                "evidence": {"exit_code": 0 if frontend_ok else 1, "stderr": ""},
            }
            backend_result = {
                "ok": backend_ok, "backend_version": "C0.27",
                "probe_status": "SOURCE_AST_TO_ELF_VERIFIED" if backend_ok else "UNEXPECTED_RESULT",
                "blocker": "calls and control flow" if backend_ok else "backend failed",
                "evidence": {"exit_code": 0 if backend_ok else 1, "stderr": ""},
            }
            with self.subTest(frontend_ok=frontend_ok, backend_ok=backend_ok), mock.patch.object(
                self.mcp, "_x86_runner", return_value=["seed"]
            ), mock.patch.object(self.mcp.subprocess, "run", side_effect=results), mock.patch.object(
                self.mcp, "run_c0_frontend_probe", return_value=frontend_result
            ), mock.patch.object(self.mcp, "run_c0_backend_probe", return_value=backend_result):
                combined = self.mcp.run_c0_probe()
            self.assertEqual(combined["ok"], frontend_ok and backend_ok)
            self.assertEqual(combined["parse_complete"], frontend_ok and backend_ok)
            self.assertEqual(combined["exit_code"], 0 if frontend_ok and backend_ok else 1)
            self.assertEqual(combined["backend_version"], "C0.27")
            self.assertEqual(combined["blocker"], "frontend failed" if not frontend_ok else backend_result["blocker"])
            if frontend_ok and backend_ok:
                self.assertEqual(combined["probe_status"], "SOURCE_AST_TO_ELF_AND_BOUNDED_GENERATION_VERIFIED")

    def test_project_status_reports_canonical_and_reference_components_separately(self):
        status = self.mcp.project_status()
        self.assertEqual(status["name"], "NolQu-L")
        self.assertIn("nql", status["toolchain"])
        self.assertIn("nqlc", status["toolchain"])
        self.assertIn("reference_r0", status)
        self.assertEqual(
            status["bootstrap"]["stages"]["full_compiler"]["status"],
            "NOT_IMPLEMENTED",
        )

    def test_audit_log_records_commands_and_atomic_edits(self):
        write_result = self.mcp.write_file("audit.nql", "print 1\n")
        self.assertIn("OK:", write_result)
        command_result = self.mcp.nql_check()
        self.assertTrue(command_result["ok"])

        audit = self.mcp.mcp_audit_log(limit=20)
        self.assertTrue(audit["ok"])
        self.assertLessEqual(len(audit["entries"]), 20)
        events = {entry["tool"]: entry for entry in audit["entries"]}
        self.assertIn("write_file", events)
        self.assertIn("nql_check", events)
        self.assertEqual(events["write_file"]["changed_files"], ["audit.nql"])
        self.assertEqual(events["nql_check"]["exit_code"], 0)
        self.assertIn("duration_ms", events["nql_check"])
        self.assertIn("git_head_before", events["nql_check"])
        self.assertIn("git_head_after", events["nql_check"])


class McpProtocolTests(unittest.TestCase):
    def test_revised_resources_from_unrelated_working_directory(self):
        from mcp import ClientSession, StdioServerParameters
        from mcp.client.stdio import stdio_client
        from pydantic import AnyUrl

        async def inspect_server(directory, authority_root=None):
            environment = {"NOLQU_MCP_AUDIT": "0"}
            if authority_root is not None:
                environment["NOLQU_ROOT"] = str(authority_root)
            server = StdioServerParameters(
                command=sys.executable, args=[str(MCP_SOURCE)], cwd=directory,
                env=environment,
            )
            async with asyncio.timeout(60):
                async with stdio_client(server) as (read, write):
                    async with ClientSession(read, write) as session:
                        initialized = await session.initialize()
                        self.assertEqual(initialized.serverInfo.name, "nolqu-l-compiler-tools")
                        resources = await session.list_resources()
                        self.assertEqual({str(item.uri) for item in resources.resources}, {
                            "nolqu://architecture", "nolqu://nine-pillars", "nolqu://bootstrap",
                            "nolqu://grammar", "nolqu://ir", "nolqu://abi",
                            "nolqu://diagnostics", "nolqu://current-development",
                        })
                        for uri, heading in (
                            ("nine-pillars", "1. NINE PILLARS OF NOLQU-L"),
                            ("grammar", "7. LEXER"), ("ir", "12. NOLQU IR"),
                            ("abi", "33. FFI DAN ABI"), ("diagnostics", "39. DIAGNOSTIC SYSTEM"),
                        ):
                            response = await session.read_resource(AnyUrl(f"nolqu://{uri}"))
                            text = response.contents[0].text
                            # Design attachments are optional in the public tree.
                            # Missing authority must stay an explicit error; the
                            # fixture tests above exercise present/obsolete input.
                            selected_root = authority_root or REPO_ROOT
                            if not (selected_root / "NOLQU_MAJOR_DEVELOPMENT_UPD_REVISED.md").is_file():
                                error = "ERROR: NOLQU_MAJOR_DEVELOPMENT_UPD_REVISED.md is missing"
                                self.assertEqual(text, error + "\n" + error if uri == "grammar" else error)
                                continue
                            self.assertTrue(text.startswith(f"# {heading}\n"), text[:200])
                            self.assertNotIn("ERROR:", text)
                            if uri == "nine-pillars":
                                self.assertIn("backward compatibility bukan tujuan absolut", text)
                                self.assertNotIn("# 2. ATURAN FUNDAMENTAL", text)
                        workflow = await session.get_prompt("develop_c0_milestone")
                        self.assertIn("NOLQU_MAJOR_DEVELOPMENT_UPD_REVISED.md",
                                      workflow.messages[0].content.text)
                        tools = await session.list_tools()
                        names = {item.name for item in tools.tools}
                        self.assertEqual(len(names), len(tools.tools))
                        self.assertTrue({"nql_build", "compile_nql", "canonical_bootstrap_status",
                                         "run_c0_probe", "current_c0_blocker"} <= names)
                        self.assertFalse({"nq_build", "nqc", "nolquc"} & names)

        with tempfile.TemporaryDirectory(prefix="nolqu-mcp-cwd-") as directory:
            asyncio.run(inspect_server(directory))
            missing = pathlib.Path(directory) / "without-design"
            missing.mkdir()
            (missing / "NOLQU_MAJOR_DEVELOPMENT.md").write_text(
                "# 1. NINE PILLARS OF NOLQU-L\nObsolete policy.\n", encoding="utf-8")
            asyncio.run(inspect_server(directory, missing))


class ElfQualificationTests(unittest.TestCase):
    """Inspect non-executed ELF copies and controlled complete/incomplete reports."""

    setUp = NolQuMcpCoreTests.setUp
    tearDown = NolQuMcpCoreTests.tearDown

    def artifact(self, name="artifact.elf", flags=6, machine=62):
        data = bytearray((REPO_ROOT / "bootstrap/machine/x86_64-linux/hex0.seed").read_bytes())
        self.assertEqual(data[:7], b"\x7fELF\x02\x01\x01")
        phoff = struct.unpack_from("<Q", data, 32)[0]
        phsize, phcount = struct.unpack_from("<HH", data, 54)
        stacks = [phoff + i * phsize for i in range(phcount)
                  if struct.unpack_from("<I", data, phoff + i * phsize)[0] == 0x6474e551]
        self.assertEqual(len(stacks), 1)
        struct.pack_into("<I", data, stacks[0] + 4, flags)
        struct.pack_into("<H", data, 18, machine)
        path = self.root / name
        path.write_bytes(data)
        return path

    @staticmethod
    def report(stdout, **changes):
        return {"ok": True, "exit_code": 0, "timed_out": False,
                "stdout_truncated": False, "stderr_truncated": False,
                "stdout": stdout, "stderr": "", **changes}

    def test_ELF01_real_permission_flags_are_checked(self):
        for flags in range(8):
            with self.subTest(flags=flags):
                path = self.artifact(flags=flags)
                result = self.mcp.verify_elf_properties(path.name)
                self.assertEqual(result["non_executable_stack"], not bool(flags & 1), result)
                self.assertEqual(result["ok"], not bool(flags & 1), result)

    def test_ELF02_filename_cannot_spoof_machine(self):
        path = self.artifact(name="ELF 64-bit x86-64.aarch64", machine=183)
        result = self.mcp.verify_elf_properties(path.name)
        self.assertFalse(result["elf64_x86_64"], result)
        self.assertFalse(result["ok"], result)

    def test_ELF03_incomplete_reports_do_not_qualify(self):
        path = self.artifact()
        for command_index in (0, 1):
            for changes in ({"stdout_truncated": True}, {"stderr_truncated": True},
                            {"timed_out": True}, {"cancelled": True},
                            {"exit_code": 2}, {"ok": False}):
                reports = [self.report("ELF 64-bit x86-64"),
                           self.report("GNU_STACK 0 0 0 0 0 RW 0x10\n")]
                reports[command_index].update(changes)
                with self.subTest(command=command_index, changes=changes), \
                        mock.patch.object(self.mcp, "_run_result", side_effect=reports):
                    result = self.mcp.verify_elf_properties(path.name)
                    self.assertFalse(result["ok"], result)

    def test_ELF04_stack_report_fields_and_duplicate_rows(self):
        path = self.artifact()
        cases = (("RW", True), ("R W", True), ("", True), ("RWE", False),
                 ("R E", False), ("RW E", False), ("E", False),
                 ("RW garbage", False))
        reports = [(f"GNU_STACK 0 0xEE 0 0 0 {flags} 0x1E\n", valid)
                   for flags, valid in cases]
        reports += [("", False), ("filename-GNU_STACK RW\n", False),
                    ("GNU_STACK 0 0 0 0 0 RW\n", False),
                    ("GNU_STACK bad 0 0 0 0 RW 0x10\n", False),
                    ("GNU_STACK 0 0 0 0 0 RW bad-alignment\n", False),
                    ("GNU_STACK 0 0 0 0 0 R E 0x10\nGNU_STACK 0 0 0 0 0 RW 0x10\n", False),
                    ("GNU_STACK 0 0 0 0 0 RW 0x10\nGNU_STACK 0 0 0 0 0 RW 0x10\n", True)]
        for report, expected in reports:
            with self.subTest(report=report), mock.patch.object(
                    self.mcp, "_run_result", side_effect=[
                        self.report("ELF 64-bit x86-64"), self.report(report)]):
                result = self.mcp.verify_elf_properties(path.name)
                self.assertEqual(result["non_executable_stack"], expected, result)
                self.assertEqual(result["ok"], expected, result)

    def test_ELF05_linkage_report_must_be_complete(self):
        path = self.artifact()
        for changes in ({"stdout_truncated": True}, {"stderr_truncated": True},
                        {"timed_out": True}, {"cancelled": True}, {"exit_code": 2}):
            with self.subTest(changes=changes), mock.patch.object(
                    self.mcp, "_run_result", side_effect=[
                        self.report("ELF 64-bit x86-64"),
                        self.report("GNU_STACK 0 0 0 0 0 RW 0x10\n"),
                        self.report("There is no dynamic section in this file.", **changes)]):
                result = self.mcp.verify_no_host_dependency(path.name)
                self.assertFalse(result["ok"], result)
                self.assertFalse(result["runtime_host_independent"], result)

    def test_ELF06_interpreter_and_dynamic_headers_cannot_qualify(self):
        path = self.artifact()
        for header in ("INTERP", "DYNAMIC"):
            with self.subTest(header=header), mock.patch.object(
                    self.mcp, "_run_result", side_effect=[self.report("ELF 64-bit x86-64"),
                        self.report(f"{header} 0 0 0 0 0 R 0x10\nGNU_STACK 0 0 0 0 0 RW 0x10\n")]):
                result = self.mcp.verify_elf_properties(path.name)
                self.assertFalse(result["ok"], result)


class CanonicalCliMigrationTests(unittest.TestCase):
    def run_cli(self, *args: str, cwd: pathlib.Path | None = None):
        return subprocess.run(
            [str(REPO_ROOT / args[0]), *args[1:]],
            cwd=cwd or REPO_ROOT,
            text=True,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            timeout=60,
            check=False,
        )

    def test_canonical_compiler_layout_has_only_new_command_names(self):
        self.assertTrue((REPO_ROOT / "nqlc").is_file())
        self.assertFalse((REPO_ROOT / "nqlc").is_symlink())
        self.assertTrue((REPO_ROOT / "nql").is_file())
        self.assertFalse((REPO_ROOT / "nql").is_symlink())
        self.assertEqual(os.readlink(REPO_ROOT / "nolqul"), "nql")
        self.assertEqual(os.readlink(REPO_ROOT / "nolqulc"), "nqlc")
        for removed_command in ("nq", "nqc", "nolqu", "nolquc"):
            self.assertFalse((REPO_ROOT / removed_command).exists())
        self.assertTrue((REPO_ROOT / "src" / "nqlc.asm").is_file())
        self.assertFalse((REPO_ROOT / "src" / "nolquc.asm").exists())
        self.assertTrue((REPO_ROOT / "tools" / "nql_r0_adapter.sh").is_file())
        self.assertFalse((REPO_ROOT / "tools" / "nq_legacy.sh").exists())
        canonical_tools = (
            "nql_ir_dump_parser.nql",
            "nql_ir_json_to_llvm.nql",
        )
        for name in canonical_tools:
            path = REPO_ROOT / "tools" / name
            self.assertTrue(path.is_file(), name)
            self.assertFalse(path.is_symlink(), name)
        legacy_source_aliases = {
            "nq_ir_dump_parser.nq": "nql_ir_dump_parser.nql",
            "nq_ir_json_to_llvm.nq": "nql_ir_json_to_llvm.nql",
        }
        for alias, target in legacy_source_aliases.items():
            path = REPO_ROOT / "tools" / alias
            self.assertTrue(path.is_symlink(), alias)
            self.assertEqual(os.readlink(path), target)

        canonical_version = self.run_cli("nqlc", "--version")
        self.assertEqual(canonical_version.returncode, 0, canonical_version.stderr)
        self.assertTrue(canonical_version.stdout.startswith("nqlc "))

        formal_version = self.run_cli("nolqulc", "--version")
        self.assertEqual(formal_version.returncode, 0, formal_version.stderr)
        self.assertTrue(formal_version.stdout.startswith("nolqulc "))

        with tempfile.TemporaryDirectory(prefix="nolqu-naming-") as temp:
            source = pathlib.Path(temp) / "hello.nql"
            shutil.copyfile(REPO_ROOT / "examples" / "core" / "hello.nq", source)
            checked = self.run_cli("nqlc", "--check", str(source))
            self.assertEqual(checked.returncode, 0, checked.stderr)

            formal_checked = self.run_cli("nolqulc", "--check", str(source))
            self.assertEqual(formal_checked.returncode, 0, formal_checked.stderr)

    def test_canonical_project_lifecycle_uses_nql_names(self):
        with tempfile.TemporaryDirectory(prefix="nolqu-project-") as temp:
            root = pathlib.Path(temp)
            initialized = self.run_cli("nql", "init", "app", cwd=root)
            self.assertEqual(initialized.returncode, 0, initialized.stderr)

            project = root / "app"
            self.assertTrue((project / "nql.toml").is_file())
            self.assertTrue((project / "src" / "main.nql").is_file())
            self.assertEqual(
                (project / ".gitignore").read_text(encoding="utf-8"),
                ".nql/\n",
            )

            checked = self.run_cli("nql", "check", cwd=project)
            self.assertEqual(checked.returncode, 0, checked.stderr)
            built = self.run_cli("nql", "build", cwd=project)
            self.assertEqual(built.returncode, 0, built.stderr)
            self.assertTrue((project / ".nql" / "build" / "app").is_file())

    def test_default_migration_fixtures_match_python_oracles(self):
        mcp = load_mcp(REPO_ROOT)
        for tool_name in (
            "nql_ir_dump_parser",
            "nql_ir_json_to_llvm",
        ):
            with self.subTest(tool=tool_name):
                result = mcp.verify_migration(tool_name)
                self.assertTrue(result["ok"], result)
                self.assertTrue(result["exit_codes_identical"])
                self.assertTrue(result["stdout_identical"])
                self.assertTrue(result["stderr_identical"])
                self.assertTrue(result["output_identical"])
                self.assertTrue(result["deterministic_artifact"])

    def test_canonical_c0_has_no_dynamic_host_dependency(self):
        mcp = load_mcp(REPO_ROOT)
        result = mcp.verify_no_host_dependency("c0")
        self.assertTrue(result["ok"], result)
        self.assertFalse(result["interpreter"])
        self.assertEqual(result["needed_libraries"], [])
        self.assertTrue(result["canonical_hash_verified"])


class ShortCircuitProofTests(unittest.TestCase):
    """C0.36 proof-consumer controls; synthetic streams are not compiler proof."""

    # Reviewed independently of the production constant: deletion/rename in the
    # bound suite must not define a smaller or different proof contract.
    REVIEWED_METHODS = (
        "test_independent_wire_and_profiles",
        "test_full_i64_truth_normalization",
        "test_precedence_prefixes_and_left_associativity",
        "test_exact_keywords_and_identifier_boundaries",
        "test_left_to_right_selected_effects_once",
        "test_skipped_streams_and_syscalls",
        "test_nested_calls_preserve_pending_guards",
        "test_loop_rechecks_lhs_and_selected_rhs",
        "test_skipped_faults_and_selected_error_locations",
        "test_skipped_static_semantic_safety_and_minimum_rejection",
        "test_wire_versions_anchors_and_ownership_reject",
        "test_high_u32_ids_offsets_and_guard_map",
        "test_legacy_c035_bytes_unchanged",
        "test_exact_machine_bytes_and_branch_destinations",
        "test_finite_malformed_input_and_prefix_chains",
        "test_generation_short_circuit_contract",
    )

    setUp = NolQuMcpCoreTests.setUp
    tearDown = NolQuMcpCoreTests.tearDown
    c031_probe_fixture = NolQuMcpCoreTests.c031_probe_fixture

    def machine_fixture(self, parent=None):
        return NativeProofTests.machine_fixture(self, parent)

    def test_short_circuit_metadata_stays_unverified(self):
        directory = self.root / "bootstrap/compiler/c0"
        directory.mkdir(parents=True)
        for component in ("frontend", "backend"):
            (directory / (component + ".nql")).write_text("# source presence only\n")
        with mock.patch.object(self.mcp, "_c031_proof", side_effect=AssertionError("metadata ran proof")):
            status = self.mcp.canonical_bootstrap_status()
            self.assertEqual((status["current_frontend"], status["current_backend"]), ("C0.43", "C0.43"))
            for result in (status, self.mcp.run_c0_frontend_probe(), self.mcp.run_c0_backend_probe()):
                self.assertIs(result.get("short_circuit_verified"), False)
                self.assertFalse(result["full_compiler_verified"])
                self.assertFalse(result["self_hosting_verified"])
            frontend = self.mcp.run_c0_frontend_probe()
            backend = self.mcp.run_c0_backend_probe()
            self.assertEqual(frontend["frontend_version"], "C0.43")
            self.assertEqual(backend["backend_version"], "C0.43")
            self.assertIn("NQAF/9", frontend["format"])
            self.assertIn("NQAF/9", backend["input_format"])
            for meaning in ("short-circuit", "and evaluates right iff left is nonzero",
                            "or evaluates right iff left is zero", "logical not", "0/1", "once", "statically checked"):
                self.assertIn(meaning, backend["semantics"])

    def short_circuit_gate_fixture(self):
        self.c031_probe_fixture()
        # Synthetic bodies only; the positive seam must still carry the complete
        # reviewed inventory rather than invent a shortened three-method suite.
        suite = self.root / "tests/bootstrap/test_c0_short_circuit.py"
        suite.write_text("class ShortCircuitTests:\n" + "".join(
            f"    def {name}(self): pass\n" for name in self.REVIEWED_METHODS))

    def short_circuit_gate_result(self, argv, directory, timeout, env=None, *, suite=True, marker=True,
                                  suite_count=None):
        result = NolQuMcpCoreTests.c031_gate_result(self, argv, directory, timeout, env)
        if pathlib.Path(argv[-1]).stem == "c0_backend":
            if not marker:
                result["stdout"] = result["stdout"].replace(
                    "PASS c0-short-circuit\n", "")
            if not suite or suite_count is not None:
                # The new suite follows the six legacy suites. Change only its
                # summary; the old backend suite also has sixteen methods.
                summaries = list(re.finditer(r"\nRan [0-9]+ tests in 1\.000s\n\nOK\n", result["stderr"]))
                start, end = summaries[6].span()
                summary = f"\nRan {suite_count} tests in 1.000s\n\nOK\n" if suite else ""
                result["stderr"] = result["stderr"][:start] + summary + result["stderr"][end:]
            (directory / "stdout").write_text(result["stdout"])
            (directory / "stderr").write_text(result["stderr"])
        return record_gate_files(directory, result)

    def short_circuit_unit_validation(self, directory, before):
        # A complete unit-only seam ensures an unrelated archival failure cannot
        # make missing-marker/missing-suite negatives appear to pass.
        work, receipt = NativeProofTests.machine_fixture(self, directory)
        return gate_fixture_proof(self.mcp, directory, work, receipt)

    def test_short_circuit_gate_rejects_missing_marker(self):
        self.short_circuit_gate_fixture()
        def command(*args, **kwargs):
            return self.short_circuit_gate_result(*args, **kwargs, marker=False)
        with mock.patch.object(self.mcp, "_c031_command", side_effect=command), mock.patch.object(
                self.mcp, "_c031_validate", side_effect=self.short_circuit_unit_validation) as validate:
            result = self.mcp.run_c0_backend_probe()
        self.assertFalse(result["ok"], "old backend evidence qualified without the short-circuit marker")
        self.assertIn("missing required gate markers", result["blocker"])
        validate.assert_not_called()

    def test_short_circuit_gate_rejects_missing_suite(self):
        self.short_circuit_gate_fixture()
        def command(*args, **kwargs):
            return self.short_circuit_gate_result(*args, **kwargs, suite=False)
        with mock.patch.object(self.mcp, "_c031_command", side_effect=command), mock.patch.object(
                self.mcp, "_c031_validate", side_effect=self.short_circuit_unit_validation) as validate:
            result = self.mcp.run_c0_backend_probe()
        self.assertFalse(result["ok"], "the marker alone qualified without the complete new suite")
        self.assertIn("complete required unittest suites", result["blocker"])
        validate.assert_not_called()

    def test_short_circuit_gate_requires_all_class_methods(self):
        self.short_circuit_gate_fixture()
        with mock.patch.object(self.mcp, "_c031_command", side_effect=self.short_circuit_gate_result), mock.patch.object(
                self.mcp, "_c031_validate", side_effect=self.short_circuit_unit_validation):
            accepted = self.mcp.run_c0_backend_probe()
        self.assertTrue(accepted["ok"], accepted.get("blocker"))
        self.assertTrue(accepted["short_circuit_verified"])
        self.assertTrue(accepted["evidence"]["unit_only_validation_control"])
        def truncated(*args, **kwargs):
            return self.short_circuit_gate_result(*args, **kwargs, suite_count=15)
        with mock.patch.object(self.mcp, "_c031_command", side_effect=truncated), mock.patch.object(
                self.mcp, "_c031_validate", side_effect=self.short_circuit_unit_validation) as validate:
            rejected = self.mcp.run_c0_backend_probe()
        self.assertFalse(rejected["ok"])
        self.assertIs(rejected["short_circuit_verified"], False)
        self.assertIn("complete required unittest suites", rejected["blocker"])
        validate.assert_not_called()

    def assert_short_circuit_source_rejected(self, source, *, reported_methods=None):
        # Mutation precedes _c031_inputs(), so the real outer fingerprint gate
        # binds this source normally. Only the command/generation seams are fake.
        (self.root / "tests/bootstrap/test_c0_short_circuit.py").write_text(source)
        def command(argv, directory, *args, **kwargs):
            result = self.short_circuit_gate_result(argv, directory, *args, **kwargs)
            if reported_methods is not None and pathlib.Path(argv[-1]).stem == "c0_backend":
                full = unittest_transcript(fixture_selectors("short_circuit"))
                short = unittest_transcript(tuple(f"__main__.ShortCircuitTests.{name}"
                                                  for name in sorted(reported_methods)))
                self.assertIn(full, result["stderr"])
                self.assertNotEqual(full, short)
                result["stderr"] = result["stderr"].replace(full, short)
                (directory / "stderr").write_text(result["stderr"])
                record_gate_files(directory, result)
            return result
        with mock.patch.object(self.mcp, "_c031_command", side_effect=command), mock.patch.object(
                self.mcp, "_c031_validate", side_effect=self.short_circuit_unit_validation) as validate:
            result = self.mcp.run_c0_backend_probe()
        self.assertFalse(result["ok"], "changed source inventory qualified with internally consistent evidence")
        self.assertIs(result["short_circuit_verified"], False)
        for flag in self.mcp._C031_FLAGS:
            self.assertIs(result[flag], False, flag)
        self.assertFalse(result["full_compiler_verified"])
        self.assertFalse(result["self_hosting_verified"])
        self.assertIn("short-circuit", result["blocker"])
        validate.assert_not_called()

    def test_short_circuit_gate_rejects_source_deleted_before_probe(self):
        self.short_circuit_gate_fixture()
        for failure in ("machine-bytes", "generation-only"):
            methods = ([name for name in self.REVIEWED_METHODS
                        if name != "test_exact_machine_bytes_and_branch_destinations"]
                       if failure == "machine-bytes" else ["test_generation_short_circuit_contract"])
            source = "class ShortCircuitTests:\n" + "".join(
                f"    def {name}(self): pass\n" for name in methods)
            # Both an honestly truncated log (15 or 1) and a claimed full log
            # must be rejected, without reaching generation validation.
            for report in (methods, None):
                with self.subTest(failure=failure, log="matching source" if report else "claimed full"):
                    self.assert_short_circuit_source_rejected(source, reported_methods=report)

    def test_short_circuit_gate_rejects_source_renamed_before_probe(self):
        self.short_circuit_gate_fixture()
        suite = self.root / "tests/bootstrap/test_c0_short_circuit.py"
        source = suite.read_text().replace("test_exact_machine_bytes_and_branch_destinations",
                                           "test_machine_bytes_renamed")
        self.assert_short_circuit_source_rejected(source)

    def test_short_circuit_gate_rejects_duplicate_async_or_injected_methods(self):
        self.short_circuit_gate_fixture()
        original = (self.root / "tests/bootstrap/test_c0_short_circuit.py").read_text()
        mutations = {
            "duplicate": original + "    def test_exact_machine_bytes_and_branch_destinations(self): pass\n",
            "async-required": original.replace("def test_exact_machine_bytes_and_branch_destinations",
                                                "async def test_exact_machine_bytes_and_branch_destinations"),
            "injected": original + "    def test_injected(self): pass\n",
            "async-injected": original + "    async def test_injected(self): pass\n",
            "assigned-injected": original + "    test_injected = lambda self: None\n",
        }
        for failure, source in mutations.items():
            with self.subTest(failure=failure):
                self.assert_short_circuit_source_rejected(source)

    def test_short_circuit_generation_requires_named_oracle(self):
        import copy
        receipt = NativeProofTests.generation_fixture(self)
        accepted = self.mcp._c031_validate(self.receipt_path.parent.parent, self.before)
        self.assertEqual(accepted["oracles"], 2)
        selector = "test_c0_short_circuit.ShortCircuitTests.test_generation_short_circuit_contract"
        source = self.root / "tests/bootstrap/test_c0_component_generations.py"
        definition = ast.parse(source.read_text())
        inventory = list(next(ast.literal_eval(node.value) for node in definition.body
            if isinstance(node, ast.Assign) and any(isinstance(target, ast.Name)
            and target.id == "GENERATION_ORACLES" for target in node.targets)))
        self.assertIn(selector, inventory)
        for failure in ("missing", "replacement"):
            with self.subTest(failure=failure):
                changed = copy.deepcopy(receipt)
                selectors = [item for item in inventory if item != selector]
                if failure == "replacement":
                    selectors.append("test_c0_short_circuit.ShortCircuitTests.test_full_i64_truth_normalization")
                source.write_text("GENERATION_ORACLES = " + repr(tuple(selectors)) + "\n")
                relative = "tests/bootstrap/test_c0_component_generations.py"
                self.before[relative].update(self.mcp._c031_fingerprint(source))
                changed["identities"][str(source.resolve())] = self.mcp._c031_fingerprint(source)
                for oracle in changed["oracles"]:
                    oracle["selectors"] = list(selectors)
                for stage in changed["stages"]:
                    if stage["label"].endswith("-named-oracles"):
                        stage["command"] = stage["command"][:7] + selectors
                        stream = pathlib.Path(stage["prefix"] + ".stderr")
                        stream.write_text(f"\nRan {len(selectors)} tests in 1.000s\n\nOK\n")
                        stage["stderr"] = self.mcp._c031_fingerprint(stream)
                self.receipt_path.write_text(json.dumps(changed))
                # Isolate the named-oracle contract from the outer source hash
                # gate: even a consistent 45-selector replacement must fail.
                with mock.patch.object(self.mcp, "_c031_inputs", return_value=self.before):
                    with self.assertRaisesRegex(ValueError, "oracle"):
                        self.mcp._c031_validate(self.receipt_path.parent.parent, self.before)


class ShiftProofTests(unittest.TestCase):
    """C0.37 consumer controls; synthetic receipts never qualify compilers."""

    REVIEWED_METHODS = (
        "test_independent_wire_and_version",
        "test_precedence_and_associativity",
        "test_all_bits_against_independent_integer_oracle",
        "test_eager_left_to_right_effects_once",
        "test_loop_condition_and_nested_calls",
        "test_invalid_counts_full_i64_and_diagnostic",
        "test_fault_order_and_unselected_paths",
        "test_static_validation_in_skipped_shifts",
        "test_minimum_literal_permission_is_negate_only",
        "test_malformed_source_and_maximal_munch",
        "test_malformed_wire_anchors_and_fields",
        "test_malformed_wire_topology_and_truncation",
        "test_version_dialect_profile_and_logical_compatibility",
        "test_legacy_c036_bytes",
        "test_exact_machine_bytes_and_sensitivity",
        "test_generation_shift_contract",
        "test_generation_wrongcode_sensitivity",
        "test_located_diagnostic_and_write_failure",
    )
    SHIFT_SELECTOR = "test_c0_shifts.ShiftTests.test_generation_shift_contract"
    # Independently frozen old45, not inferred from the producer's current AST.
    OLD_SELECTORS = (
        "test_c0_return_flow.ReturnFlowTests.test_generation_return_flow_contract",
        "test_c0_unary_negation.UnaryNegationTests.test_generation_unary_contract",
        "test_c0_bitwise.BitwiseTests.test_generation_bitwise_contract",
        "test_c0_short_circuit.ShortCircuitTests.test_generation_short_circuit_contract",
        "test_c0_capacity_backend.CapacityBackendTests.test_wide_header_and_graph_mutations",
        "test_c0_capacity_backend.CapacityBackendTests.test_legacy_byte_parity_and_limits",
        "test_c0_capacity_backend.CapacityBackendTests.test_high_global_ids_use_local_frames",
        "test_c0_capacity_backend.CapacityBackendTests.test_intrinsic_ids_do_not_alias_user_nodes",
        "test_c0_capacity_backend.CapacityBackendTests.test_wide_name_resolution_and_scope",
        "test_c0_capacity_backend.CapacityBackendTests.test_fragmented_stream_waits_for_eof",
        "test_c0_capacity_frontend.CapacityFrontendTests.test_frozen_predecessor_limits_and_legacy_bytes",
        "test_c0_capacity_frontend.CapacityFrontendTests.test_long_binding_and_callee_lengths",
        "test_c0_capacity_frontend.CapacityFrontendTests.test_fragmented_profile_header_keeps_source_offsets",
        "test_c0_capacity_frontend.CapacityFrontendTests.test_waits_for_eof_after_valid_prefix",
        "test_c0_backend.BackendTests.test_invalid_headers_and_framing",
        "test_c0_backend.BackendTests.test_invalid_nodes_and_graphs",
        "test_c0_backend.BackendTests.test_statement_local_postorder_is_required",
        "test_c0_runtime_io.RuntimeTests.test_stdio_and_eof",
        "test_c0_runtime_io.RuntimeTests.test_descriptor_errors",
        "test_c0_compiler_profile.CompilerProfileTests.test_live_pipe_read_preserves_short_count_without_eof",
        "test_c0_compiler_profile.CompilerProfileTests.test_real_closed_descriptors",
        "test_c0_compiler_profile.CompilerProfileTests.test_empty_end_ranges_do_not_touch_descriptors",
        "test_c0_native_frontend.NativeFrontendTests.test_unsafe_scope_and_header",
        "test_c0_native_frontend.NativeFrontendTests.test_native_transport_and_shadows",
        "test_c0_native_frontend.NativeFrontendTests.test_raw_calls_need_owning_unsafe_scope",
        "test_c0_native_frontend.NativeFrontendTests.test_nested_scope_limits",
        "test_c0_native_frontend.NativeFrontendTests.test_legacy_output_unchanged",
        "test_c0_native_frontend.NativeFrontendTests.test_frontend_errors_and_offsets",
        "test_c0_native_backend.NativeBackendTests.test_frozen_c031_baseline_is_independent",
        "test_c0_native_backend.NativeBackendTests.test_frozen_c031_byte_parity",
        "test_c0_native_backend.NativeBackendTests.test_wire_scope_ownership_mutations",
        "test_c0_native_backend.NativeBackendTests.test_legacy_versions_cannot_enable_native_ops",
        "test_c0_native_backend.NativeBackendTests.test_source_header_is_independently_validated",
        "test_c0_native_backend.NativeBackendTests.test_shadow_resolution_and_arity",
        "test_c0_native_runtime.NativeRuntimeTests.test_argv_exact_bytes_and_bounds",
        "test_c0_native_runtime.NativeRuntimeTests.test_raw_errors_and_frame_range",
        "test_c0_native_runtime.NativeRuntimeTests.test_six_register_file_mmap",
        "test_c0_native_runtime.NativeRuntimeTests.test_callee_saved_and_alignment",
        "test_c0_native_runtime.NativeRuntimeTests.test_arena_profiles_and_cleanup",
        "test_c0_native_runtime.NativeRuntimeTests.test_raw_io_progress",
        "test_c0_native_program.NativeProgramTests.test_stdin_and_literal_binary_files",
        "test_c0_native_program.NativeProgramTests.test_missing_read_and_write_errors_stop",
        "test_c0_native_program.NativeProgramTests.test_acquired_descriptor_zero_is_closed",
        "test_c0_native_program.NativeProgramTests.test_caller_retries_io_but_never_retries_close",
        "test_c0_native_program.NativeProgramTests.test_argument_copy_limit_is_explicit",
    )

    setUp = NolQuMcpCoreTests.setUp
    tearDown = NolQuMcpCoreTests.tearDown
    c031_probe_fixture = NolQuMcpCoreTests.c031_probe_fixture
    machine_fixture = ShortCircuitProofTests.machine_fixture
    unit_validation = ShortCircuitProofTests.short_circuit_unit_validation

    def shift_fixture(self):
        self.c031_probe_fixture()
        (self.root / "tests/bootstrap/test_c0_shifts.py").write_text(
            "class ShiftTests:\n" + "".join(
                f"    def {name}(self): pass\n" for name in self.REVIEWED_METHODS))

    def shift_gate_result(self, argv, directory, timeout, env=None, *, marker=True,
                          suite=True, reported_methods=None, skip=False):
        result = NolQuMcpCoreTests.c031_gate_result(self, argv, directory, timeout, env)
        if pathlib.Path(argv[-1]).stem == "c0_capacity":
            result["stdout"] = "PASS c0-remainder\nPASS c0-static-bytes\nPASS c0-never-bang\nPASS c0-signatures\nPASS c0-byte-access\nPASS c0-lowering\nPASS c0-local-buffers\nPASS c0-capacity\nPASS c0-component-generations\n"
            if marker:
                result["stdout"] = "PASS c0-shifts\n" + result["stdout"]
            selected = fixture_selectors("shifts")
            block = unittest_transcript(selected)
            if reported_methods is not None:
                selected = tuple(f"__main__.ShiftTests.{name}" for name in sorted(reported_methods))
            changed = unittest_transcript(selected) if suite else ""
            result["stderr"] = result["stderr"].replace(block, changed)
            if skip:
                result["stderr"] += "test_hidden (test_c0_shifts.ShiftTests.test_hidden) ... skipped 'synthetic'\n"
            (directory / "stdout").write_text(result["stdout"])
            (directory / "stderr").write_text(result["stderr"])
        return record_gate_files(directory, result)

    def probe_synthetic(self, command=None):
        with mock.patch.object(self.mcp, "_c031_command", side_effect=command or self.shift_gate_result), mock.patch.object(
                self.mcp, "_c031_validate", side_effect=self.unit_validation) as validate:
            result = self.mcp.run_c0_backend_probe()
        return result, validate

    def assert_unverified(self, result):
        self.assertFalse(result["ok"])
        for field in (*self.mcp._C031_FLAGS, "shifts_verified", "full_compiler_verified", "self_hosting_verified"):
            self.assertIs(result.get(field), False, field)

    def test_shift_metadata_does_not_execute_or_claim_proof(self):
        directory = self.root / "bootstrap/compiler/c0"
        directory.mkdir(parents=True)
        for component in ("frontend", "backend"):
            (directory / (component + ".nql")).write_text("# source presence only\n")
        with mock.patch.object(self.mcp, "_c031_proof", side_effect=AssertionError("metadata ran proof")):
            metadata = self.mcp.canonical_bootstrap_status()
            frontend = self.mcp.run_c0_frontend_probe()
            backend = self.mcp.run_c0_backend_probe()
        for result in (metadata, frontend, backend):
            self.assertIs(result.get("shifts_verified"), False)
            self.assertFalse(result["full_compiler_verified"])
            self.assertFalse(result["self_hosting_verified"])
        self.assertEqual((metadata["current_frontend"], metadata["current_backend"]), ("C0.43", "C0.43"))
        self.assertEqual(frontend["frontend_version"], "C0.43")
        self.assertEqual(backend["backend_version"], "C0.43")
        self.assertIn("NQAF/10", frontend["format"])
        self.assertIn("NQAF/10", backend["input_format"])
        for meaning in ("checked i64 shifts", "0..63", "C0R-010", "sign-extends", "left-to-right"):
            self.assertIn(meaning, backend["semantics"])

    def test_shift_gate_rejects_legacy_capacity_evidence(self):
        self.shift_fixture()
        def legacy(*args, **kwargs):
            return self.shift_gate_result(*args, **kwargs, marker=False, suite=False)
        result, validate = self.probe_synthetic(legacy)
        self.assertFalse(result["ok"], "C036 evidence qualified checked shifts without executing their gate")
        self.assertIn("missing required gate markers", result["blocker"])
        validate.assert_not_called()

    def test_shift_gate_complete_synthetic_control_reaches_validator(self):
        self.shift_fixture()
        result, validate = self.probe_synthetic()
        self.assertTrue(result["ok"], result.get("blocker"))
        self.assertTrue(result["shifts_verified"])
        self.assertTrue(result["evidence"]["unit_only_validation_control"])
        self.assertFalse(result["full_compiler_verified"])
        self.assertFalse(result["self_hosting_verified"])
        validate.assert_called_once()

    def test_shift_capacity_script_executes_suite_and_propagates_failure(self):
        # Execute the real shell gate with a controlled interpreter boundary.
        # These command logs test orchestration, never compiler correctness.
        binary_dir = self.root / "gate-bin"
        binary_dir.mkdir()
        runner = binary_dir / "python3"
        runner.write_text("#!/bin/sh\nfor arg do\n"
                          "  case \"$arg\" in *.py)\n"
                          "    printf '%s\\n' \"$arg\" >> \"$MCP_GATE_COMMANDS\"\n"
                          "    case \"$arg\" in */test_c0_shifts.py)\n"
                          "      [ \"$MCP_GATE_SHIFT_STATUS\" = 0 ] || exit \"$MCP_GATE_SHIFT_STATUS\";;\n"
                          "    esac;;\n  esac\ndone\n")
        runner.chmod(0o755)
        commands = self.root / "gate-commands"
        expected = ["test_c0_capacity_frontend.py", "test_c0_capacity_backend.py",
                    "test_c0_compiler_profile.py", "test_c0_shifts.py", "test_c0_remainder.py", "test_c0_static_bytes_frontend.py", "test_c0_static_bytes.py", "test_c0_never_frontend.py", "test_c0_never.py", "test_c0_signatures.py", "test_c0_byte_access.py", "test_c0_lowering.py", "test_c0_local_buffers.py", "test_c0_component_generations.py"]
        for status in (0, 73):
            commands.write_text("")
            env = {**os.environ, "ROOT_DIR": str(REPO_ROOT),
                   "PATH": str(binary_dir) + os.pathsep + os.environ.get("PATH", ""),
                   "MCP_GATE_COMMANDS": str(commands), "MCP_GATE_SHIFT_STATUS": str(status)}
            env.pop("TMP_DIR", None)
            with self.subTest(shift_status=status):
                result = subprocess.run(["bash", str(REPO_ROOT / "tests/bootstrap/c0_capacity.sh")],
                                        cwd=self.root, env=env, stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=10)
                self.assertEqual(result.returncode, status, result.stderr)
                self.assertEqual([pathlib.Path(line).name for line in commands.read_text().splitlines()],
                                 expected if status == 0 else expected[:4])
                self.assertEqual(result.stdout.count(b"PASS c0-shifts\n"), int(status == 0))
                self.assertEqual(result.stdout.count(b"PASS c0-component-generations\n"), int(status == 0))

    def test_shift_gate_requires_marker_complete_suite_and_no_skips(self):
        self.shift_fixture()
        for failure, options in (("marker", {"marker": False}), ("suite", {"suite": False}),
                                 ("truncated", {"reported_methods": self.REVIEWED_METHODS[:-1]}),
                                 ("skip", {"skip": True})):
            def command(*args, **kwargs):
                return self.shift_gate_result(*args, **kwargs, **options)
            with self.subTest(failure=failure):
                result, validate = self.probe_synthetic(command)
                self.assert_unverified(result)
                self.assertIn("missing required gate markers" if failure == "marker" else
                              "skipped required tests" if failure == "skip" else
                              "complete required unittest suites", result["blocker"])
                validate.assert_not_called()

    def test_shift_gate_rejects_missing_source(self):
        self.shift_fixture()
        (self.root / "tests/bootstrap/test_c0_shifts.py").unlink()
        result, validate = self.probe_synthetic()
        self.assert_unverified(result)
        self.assertIn("test_c0_shifts.py", result["blocker"])
        validate.assert_not_called()

    def test_shift_gate_rejects_missing_renamed_extra_async_and_duplicate_methods(self):
        self.shift_fixture()
        suite = self.root / "tests/bootstrap/test_c0_shifts.py"
        original = suite.read_text()
        machine = "test_exact_machine_bytes_and_sensitivity"
        mutations = {
            "missing": original.replace(f"    def {machine}(self): pass\n", ""),
            "renamed": original.replace(machine, "test_machine_renamed"),
            "extra": original + "    def test_extra(self): pass\n",
            "async": original.replace(f"def {machine}", f"async def {machine}"),
            "duplicate": original + f"    def {machine}(self): pass\n",
            "assigned": original + "    test_extra = lambda self: None\n",
            "duplicate-class": original + "class ShiftTests: pass\n",
        }
        for failure, source in mutations.items():
            with self.subTest(failure=failure):
                suite.write_text(source)
                result, validate = self.probe_synthetic()
                self.assert_unverified(result)
                self.assertIn("shift", result["blocker"])
                validate.assert_not_called()

    def test_shift_gate_rejects_consistent_source_and_log_truncation(self):
        self.shift_fixture()
        suite = self.root / "tests/bootstrap/test_c0_shifts.py"
        methods = [name for name in self.REVIEWED_METHODS if name != "test_exact_machine_bytes_and_sensitivity"]
        for names, count in ((methods, 17), (["test_generation_shift_contract"], 1)):
            suite.write_text("class ShiftTests:\n" + "".join(f"    def {name}(self): pass\n" for name in names))
            for claimed in (count, 18):
                def command(*args, **kwargs):
                    reported = names if claimed == count else None
                    return self.shift_gate_result(*args, **kwargs, reported_methods=reported)
                with self.subTest(source_count=count, log_count=claimed):
                    result, validate = self.probe_synthetic(command)
                    self.assert_unverified(result)
                    self.assertIn("reviewed inventory of 18 synchronous methods", result["blocker"])
                    validate.assert_not_called()

    def test_shift_cached_proof_invalidates_changed_suite_decoder_source_or_pair(self):
        self.shift_fixture()
        paths = ("tests/bootstrap/test_c0_shifts.py", "tests/bootstrap/c031_support.py",
                 "bootstrap/compiler/c0/frontend.nql", "bootstrap/compiler/c0/backend.nql", "bootstrap/compiler/c0/inspect_ir.nql",
                 "bootstrap/compiler/c0/x86_64-linux/c0-backend.seed")
        for relative in paths:
            path = self.root / relative
            original = path.read_bytes()
            with self.subTest(path=relative), mock.patch.object(
                    self.mcp, "_c031_command", side_effect=self.shift_gate_result) as command, mock.patch.object(
                    self.mcp, "_c031_validate", side_effect=self.unit_validation):
                with self.mcp._c031_scope():
                    first = self.mcp.run_c0_frontend_probe()
                    self.assertTrue(first["ok"], first.get("blocker"))
                    path.write_bytes(original + b"\n")
                    changed = self.mcp.run_c0_frontend_probe()
                    self.assert_unverified(changed)
                    self.assertIn("identity changed" if not relative.endswith(".seed") else "pinned executable", changed["blocker"])
                    self.assertEqual(command.call_count, 3)
                path.write_bytes(original)

    def rewrite_generation_inventory(self, receipt, selectors):
        source = self.root / "tests/bootstrap/test_c0_component_generations.py"
        write_generation_fixture(source, selectors)
        self.before["tests/bootstrap/test_c0_component_generations.py"].update(self.mcp._c031_fingerprint(source))
        receipt["identities"][str(source.resolve())] = self.mcp._c031_fingerprint(source)
        for oracle in receipt["oracles"]:
            oracle["selectors"] = list(selectors)
        for stage in receipt["stages"]:
            if stage["label"].endswith("-named-oracles"):
                stage["command"] = stage["command"][:7] + list(selectors)
                stream = pathlib.Path(stage["prefix"] + ".stderr")
                stream.write_text(unittest_transcript(selectors))
                stage["stderr"] = self.mcp._c031_fingerprint(stream)
        self.receipt_path.write_text(json.dumps(receipt))

    def test_shift_generation_rejects_absent_named_oracle(self):
        receipt = NativeProofTests.generation_fixture(self)
        # Consistent source, receipt selectors, commands and raw summary. Only
        # the reviewed named shift oracle is missing; hash checks are isolated.
        self.assertEqual(self.mcp._c037_generation_oracles(), NeverProofTests.SELECTORS)
        self.rewrite_generation_inventory(receipt, [s for s in NeverProofTests.SELECTORS
                                                    if s != self.SHIFT_SELECTOR])
        with mock.patch.object(self.mcp, "_c031_inputs", return_value=self.before):
            with self.assertRaisesRegex(ValueError, "oracle"):
                self.mcp._c031_validate(self.receipt_path.parent.parent, self.before)

    def test_shift_generation_rejects_same_size_replacements_of_shift_and_old_oracles(self):
        import copy
        receipt = NativeProofTests.generation_fixture(self)
        reviewed = NeverProofTests.SELECTORS
        self.assertEqual(self.mcp._c037_generation_oracles(), reviewed)
        for removed in (self.SHIFT_SELECTOR, self.OLD_SELECTORS[4]):
            changed = copy.deepcopy(receipt)
            selectors = list(reviewed)
            selectors[selectors.index(removed)] = (
                "test_c0_shifts.ShiftTests.test_all_bits_against_independent_integer_oracle")
            self.rewrite_generation_inventory(changed, selectors)
            with self.subTest(removed=removed), mock.patch.object(self.mcp, "_c031_inputs", return_value=self.before):
                with self.assertRaisesRegex(ValueError, "oracle"):
                    self.mcp._c031_validate(self.receipt_path.parent.parent, self.before)

    def test_shift_generation_rejects_stale_oracle_component_pair(self):
        import copy
        receipt = NativeProofTests.generation_fixture(self)
        # Positive control consumes the real validator, not a validation stub.
        accepted = self.mcp._c031_validate(self.receipt_path.parent.parent, self.before)
        self.assertEqual(accepted["oracles"], 2)
        for failure in ("wrong-generation", "selected-seed", "stale-hash"):
            changed = copy.deepcopy(receipt)
            oracle = changed["oracles"][0]
            item = oracle["components"]["backend"]
            if failure == "stale-hash":
                item["sha256"] = "0" * 64
            else:
                item["path"] = (changed["oracles"][1]["components"]["backend"]["path"] if failure == "wrong-generation"
                                else str(self.root / "bootstrap/compiler/c0/x86_64-linux/c0-backend.seed"))
                oracle["environment"]["C0_BACKEND"] = item["path"]
            with self.subTest(failure=failure):
                self.receipt_path.write_text(json.dumps(changed))
                with self.assertRaisesRegex(ValueError, "oracle"):
                    self.mcp._c031_validate(self.receipt_path.parent.parent, self.before)


class NativeProofTests(unittest.TestCase):
    """Synthetic receipt mutations test the consumer, never compiler capability."""

    setUp = NolQuMcpCoreTests.setUp
    tearDown = NolQuMcpCoreTests.tearDown
    c031_probe_fixture = NolQuMcpCoreTests.c031_probe_fixture

    def test_native_metadata_is_additive_and_unverified(self):
        metadata = self.mcp.canonical_bootstrap_status()
        for field in ("unsafe_blocks_verified", "process_arguments_verified", "syscall_abi_verified", "return_flow_verified", "unary_negation_verified", "bitwise_verified", "short_circuit_verified"):
            self.assertIs(metadata.get(field), False, field)
        for probe in (self.mcp.run_c0_frontend_probe, self.mcp.run_c0_backend_probe):
            result = probe()
            for field in self.mcp._C031_FLAGS:
                self.assertIs(result[field], False, field)
        for stage in ("full_compiler", "self_hosting", "verified"):
            self.assertEqual(metadata["stages"][stage]["status"], "NOT_IMPLEMENTED")

    def test_native_contract_keeps_every_legacy_expectation(self):
        stages, checks, artifacts = self.mcp._c031_contract()
        legacy = {
            "stages": {k: dict(status=v[0], stdout_hex=v[1].hex()) for k, v in stages.items()
                       if "-native-" not in k},
            "checks": sorted(k for k in checks if "-native-" not in k),
            "artifacts": sorted(k for k in artifacts if "-native-" not in k),
        }
        expected = {
            "stages": (554, "6339a9a703ed859f4f7fabbc18be13b6dbc236159e91761465281c480a00093e"),
            "checks": (215, "7e62e3952b9c2487c53066f449580906d57b5d16ee2b227e7e18dcde0934d7d4"),
            "artifacts": (351, "6eab07be7f5aaae3c3919e0576057fd8f0f9e8eca80576e0badb1ac798e6e3fa"),
        }
        for name, value in legacy.items():
            self.assertEqual((len(value), hashlib.sha256(json.dumps(
                value, sort_keys=True, separators=(",", ":")).encode()).hexdigest()), expected[name])
        for generation in ("A1", "B", "C"):
            for profile in (0, 1):
                for case, status in (("argc", 1), ("copy-empty", 0), ("address", 1),
                                     ("enosys", 1), ("index", 70), ("copy-bound", 74),
                                     ("frame-bound", 70), ("negative-span", 70), ("cat-stdin", 0)):
                    label = f"{generation}-native-{case}-{profile}"
                    self.assertIn(label, checks)
                    self.assertEqual(stages[label + "-execute"],
                                     (status, b"native\x00stdin\xff\n" if case == "cat-stdin" else b""))
                    self.assertTrue({label, label + "-nqaf"} <= artifacts)
            for case in ("permission", "invariant"):
                self.assertIn(generation + "-native-" + case, checks)
                self.assertEqual(stages[generation + "-native-" + case], (1, b""))

    def test_native_inputs_bind_support_example_and_frozen_predecessor(self):
        self.c031_probe_fixture()
        before = self.mcp._c031_inputs()
        required = {"tests/bootstrap/c032_support.py", "examples/canonical/native_cat.nql", "examples/canonical/ready.nql", "examples/canonical/hex_byte.nql",
                    "tests/bootstrap/c0_native_os.sh",
                    "tests/bootstrap/fixtures/c032/predecessor/hashes.json",
                    "tests/bootstrap/fixtures/c032/predecessor/frontend.nql",
                    "tests/bootstrap/fixtures/c032/predecessor/backend.nql"}
        self.assertTrue(required <= set(before), required - set(before))

    def generation_fixture(self):
        # Synthetic streams exercise validation. No subprocess ran these stages.
        # The independent legacy hashes and native table above guard the builder's contract.
        import ast
        self.c031_probe_fixture()
        for component in ("frontend", "backend"):
            (self.root / f"bootstrap/compiler/c0/{component}.nql").write_bytes(b"fn main(){return 0}")
        predecessor = {"b0.seed": b"unit predecessor b0", "c0-frontend.seed": b"unit predecessor frontend",
                       "c0-backend.seed": b"unit predecessor backend"}
        fingerprint = lambda data: dict(bytes=len(data), sha256=hashlib.sha256(data).hexdigest())
        (self.root / "tests/bootstrap/fixtures/c031/predecessor/hashes.json").write_text(json.dumps(
            dict(artifacts={name: fingerprint(data)["sha256"] for name, data in predecessor.items()})))
        self.before = self.mcp._c031_inputs()
        directory = self.root / "generations/test_actual_sources_build_and_rebuild-synthetic"
        directory.mkdir(parents=True)
        _, machine = self.machine_fixture(directory)
        required, checks, names = self.mcp._c031_contract()
        self.assertEqual((len(required), len(checks), len(names)), (722, 275, 475))
        data = {label: ("synthetic:" + label).encode() for label in names}
        for generation in ("A1", "A2", "B", "C"):
            for component in ("frontend", "backend"):
                data[generation + "-" + component] = (self.root / f"bootstrap/compiler/c0/x86_64-linux/c0-{component}.seed").read_bytes()
        for component, name in (("b0", "b0.seed"), ("frontend", "c0-frontend.seed"), ("backend", "c0-backend.seed")):
            data["predecessor-" + component] = predecessor[name]
        for label, identity in machine["artifacts"].items():
            data[label] = pathlib.Path(identity["path"]).read_bytes()
        source = b"fn main(){return 0}"
        for label in names:
            if label.endswith("-nqaf") and "-native-mmap-" not in label:
                native = "-native-" in label
                profile = 1 if label.startswith(("B-frontend-", "B-backend-", "C-frontend-", "C-backend-")) else int(native and label.endswith("-1-nqaf"))
                data[label] = (struct.pack("<4sBBHIIII4BI", b"NQAF", 6 if native else 5, 32, 0,
                    len(source), 1, 1, 1, 5 if native else 4, profile, 0, 0, 0) + source + bytes(32))
        artifacts = dict(machine["artifacts"])
        for label in names - set(artifacts):
            path = directory / (label + ".artifact")
            path.write_bytes(data[label])
            artifacts[label] = dict(path=str(path), **fingerprint(data[label]))
        definition = ast.parse((REPO_ROOT / "tests/bootstrap/test_c0_component_generations.py").read_text())
        selectors = next(ast.literal_eval(n.value) for n in definition.body if isinstance(n, ast.Assign)
            and any(isinstance(t, ast.Name) and t.id == "GENERATION_ORACLES" for t in n.targets))
        streams = []
        work = directory / "work-synthetic"
        # Both named suites follow all ordinary and native corpus stages.
        for label in sorted(required, key=lambda name: name.endswith("-named-oracles")):
            status, output = required[label]
            error, payload = b"", b""
            if label in {f"{g}-{c}" for g in ("A1", "A2") for c in ("frontend", "backend")}:
                binary = self.root / "bootstrap/compiler/b0/x86_64-linux/b0.seed"
                command = [str(binary), "--compiler-profile"]
            elif label.endswith("-named-oracles"):
                binary = pathlib.Path(shutil.which("python3", path=self.mcp._c031_gate_path()))
                command = [str(binary), "-B", "-W", "error::ResourceWarning", "-m", "unittest", "-v", *selectors]
                error = unittest_transcript(selectors).encode()
            else:
                generation = label.split("-", 1)[0]
                if label.endswith("-frontend"):
                    emitted = label[:-9] + "-nqaf"
                    output = data[emitted]
                    profile = output[25]
                    payload = (b"NQSC\x01\x01" + bytes(10) if profile else b"") + source
                    parent = "A1" if generation == "B" else "B"
                    producer = parent if label in {f"{g}-{c}-frontend" for g in ("B", "C") for c in ("frontend", "backend")} else generation
                    binary = work / (producer + "-frontend")
                elif label.endswith("-backend"):
                    emitted = label[:-8]
                    output, payload = data[emitted], data[emitted + "-nqaf"]
                    parent = "A1" if generation == "B" else "B"
                    producer = parent if label in {f"{g}-{c}-backend" for g in ("B", "C") for c in ("frontend", "backend")} else generation
                    binary = work / (producer + "-backend")
                elif label.endswith("-execute"):
                    binary = work / label[:-8]
                    if "-native-cat-stdin-" in label:
                        payload = b"native\x00stdin\xff\n"
                    if status in (70, 74):
                        code = b"C0R-008" if "-native-index-" in label else b"C0R-009" if "-native-copy-bound-" in label else b"C0R-001" if "overflow" in label else b"C0R-004"
                        error = b"input:1:1: error[" + code + b"]: synthetic diagnostic\n"
                    elif label.endswith("-streams-execute"):
                        error = b"ABCD"
                else:
                    binary = work / (generation + "-frontend" if label.endswith(("-syntax", "-envelope", "-permission", "-invariant")) else generation + "-backend")
                    code = (b"C0S-001" if label.endswith("-permission") else b"C0P-014" if label.endswith("-invariant")
                            else b"C0P-013" if label.endswith("-envelope") else b"C0P-001" if label.endswith("-syntax")
                            else b"C0B-005" if label.endswith("-reject") else b"C0B-006" if label.endswith("-anchor") else b"C0B-001")
                    error = b"input:1:1: error[" + code + b"]: synthetic diagnostic\n"
                command = [str(binary)]
                if "-native-copy-empty-" in label and label.endswith("-execute"):
                    command.append("")
            prefix = directory / f"{len(streams):03d}-{label}"
            for suffix, content in (("stdin", payload), ("stdout", output), ("stderr", error)):
                pathlib.Path(str(prefix) + "." + suffix).write_bytes(content)
            streams.append(dict(label=label, prefix=str(prefix), binary=str(binary), command=command,
                returncode=status, timed_out=False, input=fingerprint(payload), stdout=fingerprint(output), stderr=fingerprint(error)))
            if label.endswith("-named-oracles"):
                streams[-1].update(timeout_seconds=1200, elapsed_seconds=1.5)
        identity = lambda label: {key: artifacts[label][key] for key in ("bytes", "sha256")}
        pairs = {**{f"A1-A2-{c}": (f"A1-{c}", f"A2-{c}") for c in ("frontend", "backend")},
                 **{f"selected-A1-{c}": (f"A1-{c}", f"A1-{c}") for c in ("frontend", "backend")},
                 **{f"B-C-{c}": (f"B-{c}", f"C-{c}") for c in ("frontend", "backend")}}
        oracles = []
        for generation in ("B", "C"):
            components = {c: dict(path=str(work / (generation + "-" + c)), **identity(generation + "-" + c)) for c in ("frontend", "backend")}
            oracles.append(dict(generation=generation, selectors=list(selectors), components=components,
                returncode=0, timed_out=False, child_reaped=True, temporary_removed=True,
                environment=dict(C0_FRONTEND=components["frontend"]["path"], C0_BACKEND=components["backend"]["path"],
                                 PYTHONPATH=str(self.root / "tests/bootstrap"), TMPDIR="/tmp/c031-oracle-" + generation,
                                 C032_NATIVE_EVIDENCE_DIR=machine["machine_evidence"][generation]["directory"])))
        inputs = {"bootstrap/compiler/c0/frontend.nql", "bootstrap/compiler/c0/backend.nql", "bootstrap/compiler/c0/inspect_ir.nql",
                  "tests/bootstrap/test_c0_component_generations.py", "tests/bootstrap/c031_support.py", "tests/bootstrap/c031_debugger.py",
                  "tests/bootstrap/c032_support.py", "examples/canonical/native_cat.nql", "examples/canonical/ready.nql", "examples/canonical/hex_byte.nql", "tests/bootstrap/c0_native_os.sh",
                  "tests/bootstrap/fixtures/c032/predecessor/hashes.json", "tests/bootstrap/c0_capacity.sh",
                  "bootstrap/compiler/b0/compiler.nql0", "bootstrap/stage0/x86_64-linux/stage0.seed",
                  "tests/bootstrap/fixtures/c031/predecessor/hashes.json"}
        for pattern in ("bootstrap/**/x86_64-linux/*.seed", "bootstrap/**/x86_64-linux/*.sha256", "tests/bootstrap/test_c0_*.py",
                        "tests/bootstrap/fixtures/c031/predecessor/*.nql*", "tests/bootstrap/fixtures/c032/predecessor/*.nql"):
            inputs.update(str(p.relative_to(self.root)) for p in self.root.glob(pattern))
        receipt = dict(component_generations_verified=True, rejections=[], cwd=str(self.root),
            argv=[str(self.root / "tests/bootstrap/test_c0_component_generations.py"), "-v"],
            identities={str((self.root / name).resolve()): {key: self.before[name][key] for key in ("bytes", "sha256")} for name in inputs},
            stages=streams, checks=[dict(label=label, passed=True) for label in sorted(checks)], artifacts=artifacts,
            comparisons=[dict(label=label, left=identity(a), right=identity(b), first_difference_offset=None) for label, (a, b) in pairs.items()],
            oracles=oracles, predecessor_builder="c031_support.build_predecessors", machine_evidence=machine["machine_evidence"])
        self.receipt_path = directory / "receipt.json"
        self.receipt_path.write_text(json.dumps(receipt))
        return receipt

    def validate_synthetic(self, receipt):
        self.receipt_path.write_text(json.dumps(receipt))
        return self.mcp._c031_validate(self.receipt_path.parent.parent, self.before)

    def test_native_generation_requires_every_check_artifact_selector_and_identity(self):
        import copy
        receipt = self.generation_fixture()
        accepted = self.validate_synthetic(receipt)
        self.assertEqual((accepted["stages"], accepted["checks"]), (722, 275))
        self.assertEqual(len(accepted["native_machine_artifacts"]), 16)
        for failure in ("check", "artifact", "selector", "return-selector", "unary-selector", "bitwise-selector", "short-circuit-selector", "identity", "duplicate-stage", "missing-stage", "trace",
                        "oracle-binary", "oracle-infrastructure", "oracle-cleanup", "oracle-order", "oracle-before-corpus",
                        "workspace-missing", "workspace-shared", "workspace-alias", "workspace-relative",
                        "budget", "elapsed", "deadline", "duration-type", "negative-duration", "duration-missing"):
            with self.subTest(failure=failure):
                changed = copy.deepcopy(receipt)
                if failure == "check":
                    changed["checks"] = [x for x in changed["checks"] if x["label"] != "B-native-index-1"]
                elif failure == "artifact":
                    del changed["artifacts"]["C-native-copy-empty-0"]
                elif failure == "selector":
                    changed["oracles"][0]["selectors"][-1] = changed["oracles"][0]["selectors"][0]
                elif failure == "return-selector":
                    changed["oracles"][0]["selectors"].remove(
                        "test_c0_return_flow.ReturnFlowTests.test_generation_return_flow_contract")
                elif failure == "unary-selector":
                    changed["oracles"][0]["selectors"].remove(
                        "test_c0_unary_negation.UnaryNegationTests.test_generation_unary_contract")
                elif failure == "bitwise-selector":
                    changed["oracles"][0]["selectors"].remove(
                        "test_c0_bitwise.BitwiseTests.test_generation_bitwise_contract")
                elif failure == "short-circuit-selector":
                    changed["oracles"][0]["selectors"].remove(
                        "test_c0_short_circuit.ShortCircuitTests.test_generation_short_circuit_contract")
                elif failure == "identity":
                    name = str((self.root / "examples/canonical/native_cat.nql").resolve())
                    changed["identities"][name]["sha256"] = "0" * 64
                elif failure == "duplicate-stage":
                    changed["stages"].append(changed["stages"][-1])
                elif failure == "missing-stage":
                    changed["stages"] = [x for x in changed["stages"] if x["label"] != "C-native-address-0-execute"]
                elif failure == "trace":
                    del changed["machine_evidence"]["B"]["profiles"]["1"]
                elif failure == "oracle-before-corpus":
                    changed["stages"].insert(0, changed["stages"].pop(-2))
                elif failure == "oracle-order":
                    changed["oracles"].reverse()
                elif failure.startswith("workspace-"):
                    env = changed["oracles"][1]["environment"]
                    if failure == "workspace-missing":
                        del env["TMPDIR"]
                    elif failure == "workspace-shared":
                        env["TMPDIR"] = changed["oracles"][0]["environment"]["TMPDIR"]
                    elif failure == "workspace-alias":
                        env["TMPDIR"] = "/tmp/../tmp/c031-oracle-B"
                    else:
                        env["TMPDIR"] = "c031-oracle-C"
                elif failure in ("budget", "elapsed", "deadline", "duration-type", "negative-duration", "duration-missing"):
                    stage = next(s for s in changed["stages"] if s["label"] == "B-named-oracles")
                    if failure == "budget":
                        stage["timeout_seconds"] = 2000
                    elif failure == "duration-missing":
                        del stage["elapsed_seconds"]
                    else:
                        stage["elapsed_seconds"] = {"elapsed": 1201, "deadline": 1200, "duration-type": True,
                                                    "negative-duration": -1}[failure]
                elif failure == "oracle-infrastructure":
                    changed["oracle_errors"] = {"C-workspace": "workspace cleanup failed"}
                elif failure == "oracle-cleanup":
                    changed["oracles"][1]["cleanup_error"] = "oracle reap failed"
                elif failure == "oracle-binary":
                    changed["oracles"][0]["components"]["backend"]["sha256"] = "0" * 64
                if failure == "oracle-before-corpus":
                    with self.assertRaisesRegex(ValueError, "oracle stage order mismatch"):
                        self.validate_synthetic(changed)
                else:
                    with self.assertRaises((ValueError, KeyError)):
                        self.validate_synthetic(changed)

    def test_native_generation_binds_raw_diagnostics_and_streams(self):
        receipt = self.generation_fixture()
        self.validate_synthetic(receipt)
        for label, code in (("B-native-index-0-execute", b"C0R-008"),
                            ("C-native-copy-bound-1-execute", b"C0R-009"),
                            ("A1-native-permission", b"C0S-001"), ("C-native-invariant", b"C0P-014")):
            stage = next(x for x in receipt["stages"] if x["label"] == label)
            path = pathlib.Path(stage["prefix"] + ".stderr")
            original = path.read_bytes()
            for rehash in (False, True):
                with self.subTest(label=label, rehash=rehash):
                    changed = original.replace(code, b"C0R-004")
                    path.write_bytes(changed)
                    if rehash:
                        stage["stderr"] = dict(bytes=len(changed), sha256=hashlib.sha256(changed).hexdigest())
                    with self.assertRaises(ValueError):
                        self.validate_synthetic(receipt)
                    path.write_bytes(original)
                    stage["stderr"] = dict(bytes=len(original), sha256=hashlib.sha256(original).hexdigest())

    def test_native_generation_relative_script_uses_recorded_root(self):
        receipt = self.generation_fixture()
        receipt["argv"][0] = "tests/bootstrap/test_c0_component_generations.py"
        self.assertEqual(self.validate_synthetic(receipt)["checks"], 275)
        receipt["argv"][0] = "../outside/test_c0_component_generations.py"
        with self.assertRaisesRegex(ValueError, "command mismatch"):
            self.validate_synthetic(receipt)

    def test_native_archive_retains_consumed_bytes_after_temporary_cleanup(self):
        temporary = self.root / "disposable"
        temporary.mkdir()
        directory, receipt = self.machine_fixture(temporary)
        self.assertTrue(hasattr(self.mcp, "_c031_archive_native"), "proof must retain machine artifacts")
        consumed = self.mcp._c031_native_evidence(receipt, directory)
        archive = self.root / "archive"
        archive.mkdir()
        retained = self.mcp._c031_archive_native(consumed, archive)
        shutil.rmtree(temporary)
        self.assertEqual(set(retained), set(consumed))
        for label, record in retained.items():
            path = pathlib.Path(record["path"])
            self.assertTrue(path.is_relative_to(archive))
            self.assertEqual(self.mcp._c031_fingerprint(path), {k: consumed[label][k] for k in ("bytes", "sha256")})
            self.assertEqual(path.stat().st_mode & 0o777, consumed[label]["mode"])
        self.mcp._c031_check_retained_native(retained, archive)
        pathlib.Path(retained["C-native-mmap-profile1-elf"]["path"]).write_bytes(b"changed after copy")
        with self.assertRaises(ValueError):
            self.mcp._c031_check_retained_native(retained, archive)

    def test_native_probe_retains_evidence_and_invalidates_changed_archive(self):
        self.c031_probe_fixture()
        gate = NolQuMcpCoreTests.c031_gate_result.__get__(self)
        def validate(directory, before):
            work, receipt = self.machine_fixture(directory)
            return gate_fixture_proof(self.mcp, directory, work, receipt)
        with mock.patch.object(self.mcp, "_c031_command", side_effect=gate) as command, mock.patch.object(
                self.mcp, "_c031_validate", side_effect=validate), self.mcp._c031_scope():
            first = self.mcp._c031_proof()
            self.assertTrue(first["ok"], first)
            self.assertTrue(first["temporary_removed"])
            retained = first["native_machine_artifacts"]
            self.assertEqual(len(retained), 16)
            for record in retained.values():
                path = pathlib.Path(record["path"])
                self.assertTrue(path.is_file(), path)
                self.assertTrue(path.is_relative_to(pathlib.Path(first["evidence_directory"])))
            second = self.mcp._c031_proof()
            self.assertIs(second, first)
            self.assertEqual(command.call_count, 3)
            pathlib.Path(retained["B-native-mmap-profile1-json"]["path"]).write_text("{}")
            third = self.mcp._c031_proof()
            self.assertFalse(third["ok"])
            self.assertEqual(command.call_count, 3)
            for flag in ("capacity_verified", "compiler_profile_verified", "component_generation_verified",
                         "unsafe_blocks_verified", "process_arguments_verified", "syscall_abi_verified"):
                self.assertIs(third.get(flag), False, flag)

    def test_native_gate_requires_marker_and_complete_skip_free_suite(self):
        self.c031_probe_fixture()
        capacity = fixture_selectors("capacity_backend")
        self.assertEqual(len(capacity), 30)
        for name in ("c0_backend", "c0_capacity"):
            with self.subTest(transcript=name):
                transcript = gate_transcript(name).encode()
                self.assertIn(b"Ran 30 tests", transcript)
                self.mcp._c031_gate_reports(name, transcript)
                # Reject both a false summary and the consistent old report.
                summary = transcript.replace(b"Ran 30 tests", b"Ran 29 tests", 1)
                if name == "c0_backend":
                    previous = summary.replace(b"." * 30 + b"\n", b"." * 29 + b"\n", 1)
                else:
                    old = [s for s in capacity if not s.endswith(
                        ".test_legacy_record_fields_and_reserved_bytes")]
                    self.assertEqual(len(old), 29)
                    previous = transcript.replace(unittest_transcript(capacity).encode(),
                                                  unittest_transcript(old).encode(), 1)
                self.assertNotEqual(summary, previous)
                for stale in (summary, previous):
                    with self.assertRaises(ValueError):
                        self.mcp._c031_gate_reports(name, stale)
        gate = NolQuMcpCoreTests.c031_gate_result.__get__(self)
        def unit_validate(directory, before):
            # Complete synthetic archival data prevents an unrelated missing-key
            # failure from making these command-boundary negative controls pass.
            work, receipt = self.machine_fixture(directory)
            return gate_fixture_proof(self.mcp, directory, work, receipt)
        with mock.patch.object(self.mcp, "_c031_command", side_effect=gate), mock.patch.object(
                self.mcp, "_c031_validate", side_effect=unit_validate):
            self.assertTrue(self.mcp.run_c0_backend_probe()["ok"])
        for failure in ("marker", "return-marker", "unary-marker", "unary-suite", "bitwise-marker", "bitwise-suite", "suite", "capacity-suite", "skip", "timeout", "validation"):
            def command(argv, directory, timeout, env=None):
                result = gate(argv, directory, timeout, env)
                if pathlib.Path(argv[-1]).stem == "c0_backend":
                    if failure == "marker":
                        (directory / "stdout").write_text(result["stdout"].replace("PASS c0-native-os\n", ""))
                    elif failure == "return-marker":
                        (directory / "stdout").write_text(result["stdout"].replace("PASS c0-return-flow\n", ""))
                    elif failure == "unary-marker":
                        (directory / "stdout").write_text(result["stdout"].replace("PASS c0-unary-negation\n", ""))
                    elif failure == "bitwise-marker":
                        (directory / "stdout").write_text(result["stdout"].replace("PASS c0-bitwise\n", ""))
                    elif failure == "bitwise-suite":
                        (directory / "stderr").write_text(result["stderr"].replace("Ran 12 tests", "Ran 11 tests"))
                    elif failure == "unary-suite":
                        (directory / "stderr").write_text(result["stderr"].replace("Ran 11 tests", "Ran 10 tests"))
                    elif failure == "suite":
                        (directory / "stderr").write_bytes(b"\nRan 22 tests in 1.000s\n\nOK\n")
                    elif failure == "skip":
                        (directory / "stderr").write_bytes(b"\nRan 23 tests in 1.000s\n\nOK (skipped=1)\n")
                    elif failure == "timeout":
                        result.update(ok=False, timed_out=True, exit_code=None)
                if failure == "capacity-suite" and pathlib.Path(argv[-1]).stem == "c0_capacity":
                    # Reject a capacity summary from before the legacy slot regression.
                    (directory / "stderr").write_text(result["stderr"].replace("Ran 30 tests", "Ran 29 tests"))
                return record_gate_files(directory, result)
            with self.subTest(failure=failure), mock.patch.object(self.mcp, "_c031_command", side_effect=command), mock.patch.object(
                    self.mcp, "_c031_validate", side_effect=ValueError("synthetic invalid receipt") if failure == "validation" else unit_validate):
                result = self.mcp.run_c0_backend_probe()
                self.assertFalse(result["ok"], failure)
                for flag in self.mcp._C031_FLAGS:
                    self.assertIs(result[flag], False, flag)
                self.assertFalse(result["full_compiler_verified"])
                self.assertFalse(result["self_hosting_verified"])

    def machine_fixture(self, parent=None):
        """Handmade transport/ELF/register fixture, explicitly no execution proof."""
        directory = (parent or self.root) / "machine"
        directory.mkdir()
        artifacts, machine = {}, {}
        payload = b"actual file mmap offset 65536\x00\xff\n"
        file_hash = hashlib.sha256(b"P" * 65536 + payload + bytes(4096 - len(payload))).hexdigest()
        for generation in ("B", "C"):
            original = directory / (generation + "-native-machine")
            original.mkdir()
            profiles = {}
            for profile in (0, 1):
                source = b"fn main(){unsafe{# safety: synthetic consumer fixture\nsyscall6(39,0)}return 0}"
                wire = (struct.pack("<4sBBHIIII4BI", b"NQAF", 6, 32, 0,
                                    len(source), 1, 1, 1, 5, profile, 0, 0, 0)
                        + source + bytes(32))
                binary = bytearray(1024)
                struct.pack_into("<16sHHIQQQIHHHHHH", binary, 0,
                                 b"\x7fELF\x02\x01\x01" + bytes(9), 2, 62, 1,
                                 0x400200, 64, 0, 0, 64, 56, 2, 0, 0, 0)
                struct.pack_into("<IIQQQQQQ", binary, 64, 1, 5, 0, 0x400000,
                                 0x400000, len(binary), len(binary), 4096)
                struct.pack_into("<IIQQQQQQ", binary, 120, 0x6474e551, 6, 0, 0, 0, 0, 0, 16)
                binary[512:514] = b"\x0f\x05"
                raw = {"nql": source, "nqaf": wire, "elf": bytes(binary)}
                trace = dict(profile=profile,
                    execution="actual x86_64 Linux syscall execution via QEMU debugger",
                    synthetic_fault_injection=False, syscall_rip=0x400200,
                    file_offset=65536, file_before_hex=payload.hex(), file_after_hex=payload.hex(),
                    expected_hex=payload.hex(), file_before_sha256=file_hash, file_after_sha256=file_hash,
                    outcome=dict(status=0, stdout_hex=payload.hex(), stderr_hex=""), artifacts={}, observations=[])
                registers = dict.fromkeys(("rax", "rbx", "rcx", "rdx", "rsi", "rdi", "rbp", "rsp",
                                           "r8", "r9", "r10", "r11", "r12", "r13", "r14", "r15", "rip"), 0)
                registers.update(rbx=0x200000, rbp=0x300000, rsp=0x400008, r15=1)
                for index, (number, args, result) in enumerate((
                        (257, ((1 << 64) - 100, 0x200200, 2, 0, 0, 0), 5),
                        (9, (0, 4096, 3, 1, 5, 65536), 0x500000),
                        (1, (1, 0x500000, 32, 0, 0, 0), 32),
                        (11, (0x500000, 4096, 0, 0, 0, 0), 0),
                        (3, (5, 0, 0, 0, 0, 0), 0))):
                    pre = dict(registers, rax=number, rip=0x400200, r11=0x200000 + index * 48)
                    pre.update(zip(("rdi", "rsi", "rdx", "r10", "r8", "r9"), args))
                    trace["observations"].append(dict(number=number, pre=pre,
                                                        post=dict(pre, rax=result, rip=0x400202)))
                for suffix, data in raw.items():
                    name = f"mmap-profile{profile}.{suffix}"
                    trace["artifacts"][suffix] = dict(path=name, bytes=len(data),
                        sha256=hashlib.sha256(data).hexdigest(), mode=0o755 if suffix == "elf" else 0o644)
                raw["json"] = json.dumps(trace).encode()
                labels = {}
                for suffix, data in raw.items():
                    name = f"mmap-profile{profile}.{suffix}"
                    (original / name).write_bytes(data)
                    (original / name).chmod(0o755 if suffix == "elf" else 0o644)
                    label = f"{generation}-native-mmap-profile{profile}-{suffix}"
                    path = directory / (label + ".artifact")
                    path.write_bytes(data)
                    path.chmod(0o755 if suffix == "elf" else 0o644)
                    artifacts[label] = dict(path=str(path), bytes=len(data), sha256=hashlib.sha256(data).hexdigest())
                    labels[suffix] = label
                profiles[str(profile)] = labels
            machine[generation] = dict(directory=str(original), profiles=profiles)
        return directory, dict(machine_evidence=machine, artifacts=artifacts)

    def test_native_machine_consumer_rejects_forged_registers_and_missing_trace(self):
        directory, receipt = self.machine_fixture()
        self.assertTrue(hasattr(self.mcp, "_c031_native_evidence"), "native machine proof consumer is required")
        accepted = self.mcp._c031_native_evidence(receipt, directory)
        self.assertEqual(len(accepted), 16)
        label = "B-native-mmap-profile0-json"
        path = pathlib.Path(receipt["artifacts"][label]["path"])
        original = path.read_bytes()
        for failure in ("r9", "r10", "raw-return", "callee", "instruction", "profile", "file-change",
                        "output", "synthetic", "mode", "missing-trace"):
            with self.subTest(failure=failure):
                trace = json.loads(original)
                if failure in ("r9", "r10"):
                    trace["observations"][1]["pre"][failure] = 0
                elif failure == "raw-return":
                    trace["observations"][2]["post"]["rax"] = 31
                elif failure == "callee":
                    trace["observations"][1]["post"]["rbx"] = 1
                elif failure == "instruction":
                    trace["syscall_rip"] += 8
                elif failure == "profile":
                    trace["profile"] = 1
                elif failure == "file-change":
                    trace["file_after_sha256"] = "0" * 64
                elif failure == "output":
                    trace["outcome"]["stdout_hex"] = "00"
                elif failure == "synthetic":
                    trace["synthetic_fault_injection"] = True
                elif failure == "mode":
                    path.chmod(0o755)
                if failure == "missing-trace":
                    path.unlink()
                else:
                    data = json.dumps(trace).encode()
                    path.write_bytes(data)
                    receipt["artifacts"][label].update(bytes=len(data), sha256=hashlib.sha256(data).hexdigest())
                    (directory / "B-native-machine/mmap-profile0.json").write_bytes(data)
                with self.assertRaises((ValueError, FileNotFoundError)):
                    self.mcp._c031_native_evidence(receipt, directory)
                path.write_bytes(original)
                path.chmod(0o644)
                (directory / "B-native-machine/mmap-profile0.json").write_bytes(original)
                receipt["artifacts"][label].update(bytes=len(original), sha256=hashlib.sha256(original).hexdigest())



class RemainderProofTests(unittest.TestCase):
    """C0.38 consumer controls; synthetic fixtures never qualify compilers."""

    # Literal independent inventory, never inferred from the bound producer.
    REVIEWED_METHODS = (
        "test_signed_full_width_values",
        "test_precedence_and_left_associativity",
        "test_eager_effects_and_fault_order",
        "test_loop_conditions_nested_calls_and_live_arguments",
        "test_checked_fault_locations_and_failed_stderr",
        "test_skipped_runtime_and_static_validation",
        "test_minimum_literal_ownership_and_native_ranges",
        "test_percent_lexer_and_format_selection",
        "test_handwritten_wire_versions_profiles_and_mixed_ops",
        "test_wire_framing_anchors_fields_and_ownership",
        "test_high_u32_spans_and_nested_ownership",
        "test_legacy_c037_ast_and_elf_bytes",
        "test_exact_machine_bytes_and_wrongcode_sensitivity",
        "test_generation_remainder_contract",
    )
    REMAINDER_SELECTOR = "test_c0_remainder.RemainderTests.test_generation_remainder_contract"
    # These are the independently frozen old test constants, not production AST.
    OLD_SELECTORS = (*ShiftProofTests.OLD_SELECTORS[:4], ShiftProofTests.SHIFT_SELECTOR,
                     *ShiftProofTests.OLD_SELECTORS[4:])
    REVIEWED_SELECTORS = (*OLD_SELECTORS[:5], REMAINDER_SELECTOR, *OLD_SELECTORS[5:])
    STATIC_SELECTOR = "test_c0_static_bytes.StaticBytesTests.test_generation_static_bytes_contract"
    CURRENT_SELECTORS = (*REVIEWED_SELECTORS[:6], STATIC_SELECTOR,
                         *CORE_GENERATION_ADDITIONS, *REVIEWED_SELECTORS[6:])

    setUp = NolQuMcpCoreTests.setUp
    tearDown = NolQuMcpCoreTests.tearDown
    machine_fixture = ShortCircuitProofTests.machine_fixture
    unit_validation = ShortCircuitProofTests.short_circuit_unit_validation
    rewrite_generation_inventory = ShiftProofTests.rewrite_generation_inventory

    def remainder_fixture(self):
        if not (self.root / "bootstrap").exists():
            NolQuMcpCoreTests.c031_probe_fixture(self)
        (self.root / "tests/bootstrap/test_c0_remainder.py").write_text(
            "class RemainderTests:\n" + "".join(
                f"    def {name}(self): pass\n" for name in self.REVIEWED_METHODS))
        generation = self.root / "tests/bootstrap/test_c0_component_generations.py"
        write_generation_fixture(generation, self.CURRENT_SELECTORS)
        # Our independently specified synthetic source differs from the real
        # generation suite. Rebind only this fixture's outer digest; leave all
        # method/selector/receipt validators real. No production file changes.
        self.mcp._C031_TEST_SHA256 = self.mcp._sha256(
            self.root / "tests/bootstrap/test_c0_component_generations.py")

    # generation_fixture calls this hook itself. Enrich only our fresh root,
    # and leave its existing builder and every older fixture/class untouched.
    c031_probe_fixture = remainder_fixture

    def observe(self, label, value, **streams):
        evidence = os.environ.get("C038_MCP_EVIDENCE_DIR")
        if evidence is None:
            return
        parent = pathlib.Path(evidence)
        parent.mkdir(parents=True, exist_ok=True)
        directory = pathlib.Path(tempfile.mkdtemp(
            prefix=self._testMethodName + "-" + label + "-", dir=parent))
        (directory / "observation.json").write_text(json.dumps(value, indent=2, default=str) + "\n")
        for name, payload in streams.items():
            (directory / name).write_bytes(payload if isinstance(payload, bytes) else str(payload).encode())

    def remainder_gate_result(self, argv, directory, timeout, env=None, *, marker=True,
                              suite=True, suite_count=14, skip=False, truncate=False):
        result = NolQuMcpCoreTests.c031_gate_result(self, argv, directory, timeout, env)
        if pathlib.Path(argv[-1]).stem == "c0_capacity":
            result["stdout"] = "PASS c0-shifts\n"
            if marker:
                result["stdout"] += "PASS c0-remainder\n"
            result["stdout"] += "PASS c0-static-bytes\nPASS c0-never-bang\nPASS c0-signatures\nPASS c0-byte-access\nPASS c0-lowering\nPASS c0-local-buffers\nPASS c0-capacity\nPASS c0-component-generations\n"
            block = unittest_transcript(fixture_selectors("remainder"))
            changed = block.replace("Ran 14 tests", f"Ran {suite_count} tests") if suite else ""
            if truncate and suite:
                changed = changed[:-2]
            result["stderr"] = result["stderr"].replace(block, changed)
            if skip:
                result["stderr"] += "test_hidden (test_c0_remainder.RemainderTests.test_hidden) ... skipped 'synthetic'\n"
            for name in ("stdout", "stderr"):
                (directory / name).write_text(result[name])
        return record_gate_files(directory, result)

    def remainder_probe(self, command=None):
        with mock.patch.object(self.mcp, "_c031_command", side_effect=command or self.remainder_gate_result), \
                mock.patch.object(self.mcp, "_c031_validate", side_effect=self.unit_validation) as validate:
            result = self.mcp.run_c0_backend_probe()
        self.observe("probe", result)
        return result, validate

    def assert_remainder_unverified(self, result):
        self.assertFalse(result["ok"], result)
        for field in (*self.mcp._C031_FLAGS, "remainder_verified",
                      "full_compiler_verified", "self_hosting_verified"):
            self.assertIs(result.get(field), False, field)

    def test_remainder_metadata_and_incomplete_gates_stay_unverified(self):
        # Missing feature metadata or acceptance of old/partial logs must fail.
        metadata_root = self.root / "metadata-only"
        source = metadata_root / "bootstrap/compiler/c0"
        source.mkdir(parents=True)
        for component in ("frontend", "backend"):
            (source / (component + ".nql")).write_text("# source presence only\n")
        metadata_mcp = load_mcp(metadata_root)
        with mock.patch.object(metadata_mcp, "_c031_proof", side_effect=AssertionError("metadata ran proof")):
            metadata = metadata_mcp.canonical_bootstrap_status()
            frontend = metadata_mcp.run_c0_frontend_probe()
            backend = metadata_mcp.run_c0_backend_probe()
        self.observe("metadata", dict(status=metadata, frontend=frontend, backend=backend))
        for name, result in (("status", metadata), ("frontend", frontend), ("backend", backend)):
            with self.subTest(metadata=name):
                self.assertIs(result.get("remainder_verified"), False)
                self.assertFalse(result["full_compiler_verified"])
                self.assertFalse(result["self_hosting_verified"])
        for name, actual, want in (
                ("component-status", (metadata["current_frontend"], metadata["current_backend"]), ("C0.43", "C0.43")),
                ("frontend-version", frontend["frontend_version"], "C0.43"),
                ("backend-version", backend["backend_version"], "C0.43")):
            with self.subTest(contract=name):
                self.assertEqual(actual, want)
        with self.subTest(contract="wire-reporting"):
            self.assertIn("NQAF/11", frontend["format"])
            self.assertIn("NQAF/11", backend["input_format"])

        self.remainder_fixture()
        with self.subTest(contract="complete-unit-positive-control"):
            accepted, validate = self.remainder_probe()
            self.assertTrue(accepted["ok"], accepted.get("blocker"))
            self.assertIs(accepted.get("remainder_verified"), True)
            self.assertTrue(accepted["evidence"]["unit_only_validation_control"])
            self.assertFalse(accepted["full_compiler_verified"])
            self.assertFalse(accepted["self_hosting_verified"])
            validate.assert_called_once()
        variants = (("legacy-C037", dict(marker=False, suite=False)),
                    ("missing-marker", dict(marker=False)),
                    ("missing-suite", dict(suite=False)),
                    ("short-suite", dict(suite_count=13)),
                    ("long-suite", dict(suite_count=15)),
                    ("skipped-suite", dict(skip=True)),
                    ("truncated-summary", dict(truncate=True)))
        for name, options in variants:
            with self.subTest(incomplete=name):
                def command(*args, **kwargs):
                    return self.remainder_gate_result(*args, **kwargs, **options)
                rejected, validate = self.remainder_probe(command)
                self.assert_remainder_unverified(rejected)
                validate.assert_not_called()
        suite = self.root / "tests/bootstrap/test_c0_remainder.py"
        original = suite.read_bytes()
        with self.subTest(incomplete="missing-source"):
            suite.unlink()
            rejected, validate = self.remainder_probe()
            self.assert_remainder_unverified(rejected)
            self.assertIn("test_c0_remainder.py", rejected["blocker"])
            validate.assert_not_called()
        suite.write_bytes(original)
        # Same source path with changed bytes invalidates an otherwise complete
        # in-flight proof even when its synthetic output still claims success.
        with self.subTest(incomplete="stale-source-during-gate"):
            def stale(*args, **kwargs):
                result = self.remainder_gate_result(*args, **kwargs)
                suite.write_bytes(original + b"\n# changed during proof\n")
                return result
            rejected, validate = self.remainder_probe(stale)
            self.assert_remainder_unverified(rejected)
            self.assertIn("identity changed", rejected["blocker"])
            validate.assert_not_called()
        suite.write_bytes(original)

    def test_remainder_inventory_and_generation_selector_are_fixed(self):
        # A shortened/renamed suite or consistent selector substitution must
        # never redefine the proof contract through its own source or receipt.
        import copy
        self.remainder_fixture()
        suite = self.root / "tests/bootstrap/test_c0_remainder.py"
        original = suite.read_text()
        consumer = getattr(self.mcp, "_c038_remainder_methods", None)
        with self.subTest(contract="reviewed-method-consumer"):
            self.assertTrue(callable(consumer), "the consumer must validate the literal 14-method remainder inventory")
        if callable(consumer):
            with self.subTest(contract="complete-inventory"):
                self.assertEqual(consumer(), self.REVIEWED_METHODS)
                self.assertIsInstance(consumer(), tuple)
            machine = "test_exact_machine_bytes_and_wrongcode_sensitivity"
            mutations = {
                "deleted-method": original.replace(f"    def {machine}(self): pass\n", ""),
                "renamed-method": original.replace(machine, "test_machine_renamed"),
                "extra-method": original + "    def test_extra(self): pass\n",
                "async-required": original.replace(f"def {machine}", f"async def {machine}"),
                "duplicate-method": original + f"    def {machine}(self): pass\n",
                "assignment": original + "    test_extra = lambda self: None\n",
                "annotated-assignment": original + "    test_extra: object = None\n",
                "augmented-assignment": original + "    test_signed_full_width_values += ()\n",
                "rebound-required": original + f"    {machine} = lambda self: None\n",
                "duplicate-class": original + "class RemainderTests: pass\n",
                "renamed-class": original.replace("class RemainderTests:", "class OtherTests:"),
            }
            for name, text in mutations.items():
                with self.subTest(inventory=name):
                    suite.write_text(text)
                    with self.assertRaises(ValueError):
                        consumer()
                    rejected, validate = self.remainder_probe()
                    self.assert_remainder_unverified(rejected)
                    self.assertIn("remainder", rejected["blocker"].lower())
                    validate.assert_not_called()
            with self.subTest(inventory="deleted-source"):
                suite.unlink()
                with self.assertRaises((OSError, ValueError)):
                    consumer()
            suite.write_text(original)

        generation = self.root / "tests/bootstrap/test_c0_component_generations.py"
        with self.subTest(contract="complete-54-ordered-selectors"):
            actual = self.mcp._c037_generation_oracles()
            self.assertEqual(actual, self.CURRENT_SELECTORS)
            self.assertEqual(len(actual), 54)
            self.assertEqual(actual[5], self.REMAINDER_SELECTOR)
            additions = (self.REMAINDER_SELECTOR, self.STATIC_SELECTOR, *CORE_GENERATION_ADDITIONS)
            self.assertEqual(tuple(x for x in actual if x not in additions), self.OLD_SELECTORS)
        wrong_order = list(self.CURRENT_SELECTORS)
        wrong_order[4], wrong_order[5] = wrong_order[5], wrong_order[4]
        old_victim = self.CURRENT_SELECTORS.index(
            "test_c0_capacity_backend.CapacityBackendTests.test_wide_header_and_graph_mutations")
        old_order = list(self.CURRENT_SELECTORS)
        old_order[old_victim], old_order[old_victim+1] = old_order[old_victim+1], old_order[old_victim]
        replacement = list(self.CURRENT_SELECTORS)
        replacement[5] = "test_c0_remainder.RemainderTests.test_signed_full_width_values"
        lost_old = list(self.CURRENT_SELECTORS)
        lost_old[old_victim] = "test_c0_remainder.RemainderTests.test_signed_full_width_values"
        duplicate = list(self.CURRENT_SELECTORS)
        duplicate[old_victim] = self.REMAINDER_SELECTOR
        variants = {"missing-remainder": tuple(x for x in self.CURRENT_SELECTORS if x != self.REMAINDER_SELECTOR),
                    "remainder-before-shift": tuple(wrong_order),
                    "reordered-old": tuple(old_order),
                    "same-size-remainder-replacement": tuple(replacement),
                    "same-size-old-replacement": tuple(lost_old),
                    "duplicate-remainder": tuple(duplicate)}
        for name, selectors in variants.items():
            with self.subTest(selectors=name):
                generation.write_text("GENERATION_ORACLES = " + repr(selectors) + "\n")
                with self.assertRaises(ValueError):
                    self.mcp._c037_generation_oracles()
        generation.write_text("GENERATION_ORACLES = " + repr(self.CURRENT_SELECTORS) + "\n")

        # Reuse the old synthetic builder, then enrich only this class's local
        # source/receipt/raw streams. No compiler or Native process runs here.
        receipt = NativeProofTests.generation_fixture(self)
        self.rewrite_generation_inventory(receipt, self.CURRENT_SELECTORS)
        with self.subTest(contract="complete-synthetic-receipt-positive-control"):
            try:
                accepted = self.mcp._c031_validate(self.receipt_path.parent.parent, self.before)
            except ValueError as error:
                self.fail("complete synthetic remainder receipt was rejected: " + str(error))
            self.assertEqual(accepted["oracles"], 2)
        self.observe("complete-synthetic-receipt", receipt)
        for name, selectors in variants.items():
            with self.subTest(receipt=name):
                changed = copy.deepcopy(receipt)
                self.rewrite_generation_inventory(changed, selectors)
                self.observe("mutated-synthetic-receipt-" + name, changed)
                # Source, stream summary, receipt and input fingerprints agree;
                # only the independently reviewed selector contract is wrong.
                with mock.patch.object(self.mcp, "_c031_inputs", return_value=self.before):
                    with self.assertRaisesRegex(ValueError, "oracle"):
                        self.mcp._c031_validate(self.receipt_path.parent.parent, self.before)

    def test_remainder_gate_executes_suite_and_propagates_failure(self):
        # The actual shell must run remainder before generation and preserve73.
        # This controlled interpreter tests orchestration, never compiler proof.
        binary_dir = self.root / "remainder-gate-bin"
        binary_dir.mkdir()
        runner = binary_dir / "python3"
        runner.write_text("#!/bin/sh\nfor arg do\n"
                          "  case \"$arg\" in *.py)\n"
                          "    printf '%s\\n' \"$arg\" >> \"$MCP_GATE_COMMANDS\"\n"
                          "    case \"$arg\" in */test_c0_remainder.py)\n"
                          "      [ \"$MCP_GATE_REMAINDER_STATUS\" = 0 ] || exit \"$MCP_GATE_REMAINDER_STATUS\";;\n"
                          "    esac;;\n  esac\ndone\n")
        runner.chmod(0o755)
        commands = self.root / "remainder-gate-commands"
        expected = ["test_c0_capacity_frontend.py", "test_c0_capacity_backend.py",
                    "test_c0_compiler_profile.py", "test_c0_shifts.py",
                    "test_c0_remainder.py", "test_c0_static_bytes_frontend.py", "test_c0_static_bytes.py", "test_c0_never_frontend.py", "test_c0_never.py", "test_c0_signatures.py", "test_c0_byte_access.py", "test_c0_lowering.py", "test_c0_local_buffers.py", "test_c0_component_generations.py"]
        for status in (0, 73):
            commands.write_text("")
            environment = {**os.environ, "ROOT_DIR": str(REPO_ROOT),
                           "PATH": str(binary_dir) + os.pathsep + os.environ.get("PATH", ""),
                           "MCP_GATE_COMMANDS": str(commands), "MCP_GATE_REMAINDER_STATUS": str(status)}
            environment.pop("TMP_DIR", None)
            with self.subTest(remainder_status=status):
                result = subprocess.run(["bash", str(REPO_ROOT / "tests/bootstrap/c0_capacity.sh")],
                                        cwd=self.root, env=environment, stdout=subprocess.PIPE,
                                        stderr=subprocess.PIPE, timeout=10)
                observed = [pathlib.Path(line).name for line in commands.read_text().splitlines()]
                self.observe("actual-shell-" + str(status),
                             dict(status=result.returncode, expected_status=status,
                                  commands=observed, expected_commands=expected if status == 0 else expected[:5]),
                             stdout=result.stdout, stderr=result.stderr, commands=commands.read_bytes())
                self.assertEqual(result.returncode, status, result.stderr)
                self.assertEqual(observed, expected if status == 0 else expected[:5])
                self.assertEqual(result.stdout.count(b"PASS c0-remainder\n"), int(status == 0))
                self.assertEqual(result.stdout.count(b"PASS c0-capacity\n"), int(status == 0))
                self.assertEqual(result.stdout.count(b"PASS c0-component-generations\n"), int(status == 0))



class StaticBytesProofTests(unittest.TestCase):
    """C0.39 consumer controls; synthetic logs never qualify a compiler."""
    setUp = NolQuMcpCoreTests.setUp
    tearDown = NolQuMcpCoreTests.tearDown
    SELECTOR = "test_c0_static_bytes.StaticBytesTests.test_generation_static_bytes_contract"
    FRONTEND_METHODS = (
        "test_minimal_literal_is_full_span_leaf_and_v12",
        "test_empty_printable_and_supported_escapes",
        "test_all_256_bytes_in_both_hex_cases",
        "test_invalid_raw_controls_and_nonascii_locate_opening_quote",
        "test_invalid_escape_introducers",
        "test_hex_requires_two_ascii_digits_and_terminated_quote",
        "test_quoted_comment_brace_keyword_and_native_text_is_opaque",
        "test_comments_and_unsafe_header_quotes_do_not_open_literals",
        "test_literals_do_not_grant_native_permission",
        "test_unshadowed_write_selects_v12_without_literal_or_arity_check",
        "test_exact_global_write_shadow_in_both_orders_even_wrong_arity",
        "test_grouping_calls_operators_and_statement_boundaries",
        "test_wide_literal_span_offset_and_high_node_ids",
        "test_source_boundaries_and_eof_failure_publish_no_prefix",
        "test_literal_truncations_and_bounded_deterministic_mutations",
        "test_frozen_old_source_transport_bytes",
        "test_short_reads_and_waiting_for_real_eof",
    )
    BACKEND_METHODS = (
        "test_independent_static_binding_and_write",
        "test_all_bytes_and_both_hex_cases",
        "test_empty_large_and_escaped_literals",
        "test_inferred_alias_assignment_scope_and_loop",
        "test_scalar_contexts_reject_strings_even_when_skipped",
        "test_intrinsic_argument_types_and_write_shadowing",
        "test_literal_contents_do_not_change_native_permission",
        "test_wire_versions_and_leaf_validation",
        "test_independent_type_validation_before_output",
        "test_literal_spans_cannot_alias_or_run_backwards",
        "test_high_spans_and_high_node_ids",
        "test_maximum_source_literal_keeps_full_byte_count",
        "test_exact_machine_descriptor_and_rx_layout",
        "test_output_and_diagnostic_failures",
        "test_static_handle_survives_calls_and_mapped_arena_io",
        "test_bounded_wire_mutation_is_controlled",
        "test_generation_static_bytes_contract",
    )
    SELECTORS = (*RemainderProofTests.REVIEWED_SELECTORS[:6], SELECTOR,
                 *RemainderProofTests.REVIEWED_SELECTORS[6:])

    def test_static_bytes_metadata_never_implies_verification(self):
        source = self.root / "bootstrap/compiler/c0"
        source.mkdir(parents=True)
        for part in ("frontend", "backend"):
            (source / (part + ".nql")).write_text("# source presence only\n")
        with mock.patch.object(self.mcp, "_c031_proof", side_effect=AssertionError("metadata executed proof")):
            status = self.mcp.canonical_bootstrap_status()
            front = self.mcp.run_c0_frontend_probe()
            back = self.mcp.run_c0_backend_probe()
        for result in (status, front, back):
            for field in ("static_bytes_verified", "core_value_types_verified",
                          "full_compiler_verified", "self_hosting_verified"):
                self.assertIs(result.get(field), False, field)
        self.assertEqual((status["current_frontend"], status["current_backend"]), ("C0.43", "C0.43"))
        self.assertIn("NQAF/12", front["format"])
        self.assertIn("NQAF/12", back["input_format"])

    def test_incomplete_static_gate_cannot_set_feature_flags(self):
        NolQuMcpCoreTests.c031_probe_fixture(self)
        def invoke(variant=None):
            def command(argv, directory, timeout, env=None):
                result = NolQuMcpCoreTests.c031_gate_result(self, argv, directory, timeout, env)
                if pathlib.Path(argv[-1]).stem == "c0_capacity":
                    if variant == "marker":
                        result["stdout"] = result["stdout"].replace("PASS c0-static-bytes\n", "")
                    if variant in ("missing-front", "missing-back", "short-front", "short-back", "truncated"):
                        summaries = list(re.finditer(r"\nRan [0-9]+ tests in 1\.000s\n\nOK\n", result["stderr"]))
                        index = 5 if variant in ("missing-front", "short-front") else 6
                        start, end = summaries[index].span()
                        replacement = "" if variant.startswith("missing") else "\nRan 16 tests in 1.000s\n\nOK\n"
                        if variant == "truncated":
                            replacement = "\nRan 17 tests in 1.000s\n\nO"
                        result["stderr"] = result["stderr"][:start] + replacement + result["stderr"][end:]
                    if variant == "skip":
                        result["stderr"] += "test_hidden ... skipped 'synthetic'\n"
                    for name in ("stdout", "stderr"):
                        (directory / name).write_text(result[name])
                return record_gate_files(directory, result)
            with mock.patch.object(self.mcp, "_c031_command", side_effect=command), mock.patch.object(
                    self.mcp, "_c031_validate", side_effect=lambda d, before:
                    ShortCircuitProofTests.short_circuit_unit_validation(self, d, before)) as validation:
                result = self.mcp.run_c0_backend_probe()
            return result, validation
        accepted, validation = invoke()
        self.assertTrue(accepted["ok"], accepted.get("blocker"))
        self.assertIs(accepted["static_bytes_verified"], True)
        self.assertIs(accepted["core_value_types_verified"], True)
        self.assertTrue(accepted["evidence"]["unit_only_validation_control"])
        validation.assert_called_once()
        for variant in ("marker", "missing-front", "missing-back", "short-front", "short-back", "truncated", "skip"):
            with self.subTest(incomplete=variant):
                rejected, validation = invoke(variant)
                self.assertFalse(rejected["ok"])
                for field in ("static_bytes_verified", "core_value_types_verified",
                              "full_compiler_verified", "self_hosting_verified"):
                    self.assertIs(rejected.get(field), False, field)
                validation.assert_not_called()


    def test_static_suite_inventory_rejects_loss_rebinding_and_async(self):
        NolQuMcpCoreTests.c031_probe_fixture(self)
        consumer = getattr(self.mcp, "_c039_static_bytes_methods", None)
        self.assertTrue(callable(consumer), "static byte suites need independent reviewed inventories")
        want = {"frontend": self.FRONTEND_METHODS, "backend": self.BACKEND_METHODS}
        self.assertEqual(consumer(), want)
        for part, class_name, methods in (
                ("frontend", "StaticBytesFrontendTests", self.FRONTEND_METHODS),
                ("backend", "StaticBytesTests", self.BACKEND_METHODS)):
            file = self.root / "tests/bootstrap" / ("test_c0_static_bytes_frontend.py" if part == "frontend" else "test_c0_static_bytes.py")
            original = file.read_text()
            victim = methods[0]
            variants = {
                "rename": original.replace("def " + victim, "def test_unreviewed"),
                "async": original.replace("def " + victim, "async def " + victim),
                "duplicate-class": original + "\nclass " + class_name + ": pass\n",
                "rebind": original.replace("    def " + victim, "    test_extra = lambda self: None\n\n    def " + victim),
            }
            for label, changed in variants.items():
                with self.subTest(part=part, mutation=label):
                    file.write_text(changed)
                    with self.assertRaises(ValueError):
                        consumer()
            file.write_text(original)
            file.unlink()
            with self.assertRaises((OSError, ValueError)):
                consumer()
            file.write_text(original)

    def test_generation_requires_new_named_static_oracle_and_all_old_ones(self):
        NolQuMcpCoreTests.c031_probe_fixture(self)
        consumer = self.mcp._c037_generation_oracles
        current = (*self.SELECTORS[:7], *CORE_GENERATION_ADDITIONS, *self.SELECTORS[7:])
        self.assertEqual(consumer(), current)
        self.assertEqual(len(current), 54)
        self.assertEqual(tuple(s for s in current if s not in CORE_GENERATION_ADDITIONS), self.SELECTORS)
        file = self.root / "tests/bootstrap/test_c0_component_generations.py"
        original = file.read_text()
        replacement = list(current)
        replacement[6] = "test_c0_static_bytes.StaticBytesTests.test_all_bytes_and_both_hex_cases"
        reordered = list(current)
        reordered[5], reordered[6] = reordered[6], reordered[5]
        lost_old = list(current)
        lost_old[-1] = self.SELECTOR
        for selectors in (tuple(s for s in current if s != self.SELECTOR), tuple(replacement),
                          tuple(reordered), tuple(lost_old)):
            file.write_text("GENERATION_ORACLES = " + repr(selectors) + "\n")
            with self.assertRaises(ValueError):
                consumer()
        file.write_text(original)

    def test_actual_gate_runs_both_static_suites_and_preserves_failure(self):
        directory = self.root / "static-gate-bin"
        directory.mkdir()
        interpreter = directory / "python3"
        interpreter.write_text("#!/bin/sh\nfor arg do\n"
                               " case \"$arg\" in *.py)\n"
                               "  printf '%s\\n' \"$arg\" >> \"$MCP_STATIC_COMMANDS\"\n"
                               "  case \"$arg\" in */test_c0_static_bytes_frontend.py)\n"
                               "   [ \"$MCP_STATIC_STATUS\" = 0 ] || exit \"$MCP_STATIC_STATUS\";;\n"
                               "  esac;;\n esac\ndone\n")
        interpreter.chmod(0o755)
        commands = self.root / "static-gate-commands"
        expected = ["test_c0_capacity_frontend.py", "test_c0_capacity_backend.py",
                    "test_c0_compiler_profile.py", "test_c0_shifts.py",
                    "test_c0_remainder.py", "test_c0_static_bytes_frontend.py",
                    "test_c0_static_bytes.py", "test_c0_never_frontend.py", "test_c0_never.py", "test_c0_signatures.py", "test_c0_byte_access.py", "test_c0_lowering.py", "test_c0_local_buffers.py", "test_c0_component_generations.py"]
        for status in (0, 73):
            commands.write_text("")
            env = dict(os.environ, ROOT_DIR=str(REPO_ROOT),
                       PATH=str(directory)+os.pathsep+os.environ.get("PATH",""),
                       MCP_STATIC_COMMANDS=str(commands), MCP_STATIC_STATUS=str(status))
            env.pop("TMP_DIR", None)
            run = subprocess.run(["bash", str(REPO_ROOT/"tests/bootstrap/c0_capacity.sh")],
                                 cwd=self.root, env=env, stdout=subprocess.PIPE,
                                 stderr=subprocess.PIPE, timeout=10)
            self.assertEqual(run.returncode, status, run.stderr)
            self.assertEqual([pathlib.Path(p).name for p in commands.read_text().splitlines()],
                             expected if status == 0 else expected[:6])
            self.assertEqual(run.stdout.count(b"PASS c0-static-bytes\n"), int(status == 0))


class NeverProofTests(unittest.TestCase):
    """Bounded C040 proof controls; synthetic evidence cannot qualify a compiler."""

    setUp = NolQuMcpCoreTests.setUp
    tearDown = NolQuMcpCoreTests.tearDown
    c031_probe_fixture = NolQuMcpCoreTests.c031_probe_fixture
    machine_fixture = NativeProofTests.machine_fixture
    OLD_SELECTORS = StaticBytesProofTests.SELECTORS
    SELECTORS = (*OLD_SELECTORS[:7], *CORE_GENERATION_ADDITIONS, *OLD_SELECTORS[7:])
    FLAGS = ("never_verified", "logical_bang_verified", "typed_signatures_verified", "byte_access_verified",
             "ir_projection_verified", "local_buffers_verified")
    FRONTEND_METHODS = (
        "test_bang_and_never_signature_wire",
        "test_prefix_precedence_and_right_associative_chains",
        "test_bang_token_boundaries",
        "test_signature_legal_trivia_and_six_parameters",
        "test_bad_return_annotations",
        "test_annotation_only_in_result_position_and_no_new_statements",
        "test_comment_and_string_markers_are_opaque",
        "test_frontend_defers_new_return_semantics_to_backend",
        "test_old_return_gate_remains",
        "test_new_syntax_keeps_native_permission_and_arity_checks",
        "test_wide_annotation_spans_names_and_current_function_id",
        "test_source_token_and_block_bounds_in_both_profiles",
        "test_bounded_truncations_and_deterministic_mutations",
        "test_frozen_source1_through12_output_byte_parity",
    )
    BACKEND_METHODS = (
        "test_independent_recursive_bottom_has_no_normal_result",
        "test_logical_bang_truth_precedence_and_inequality",
        "test_forward_mutual_calls_and_mixed_return_branch",
        "test_bang_not_metamorphic_defined_i64",
        "test_reject_returning_and_fallthrough_bodies",
        "test_strict_bottom_composition",
        "test_short_circuit_bottom_rhs",
        "test_flow_summaries_include_conditional_divergence",
        "test_argument_effect_order",
        "test_bottom_local_inference_and_assignment",
        "test_unreachable_type_name_arity_and_permission_checks",
        "test_literal_loop_proof_and_ordinary_never_identifier",
        "test_wire_flags_spans_and_stale_versions",
        "test_comment_and_quoted_headers_cannot_supply_a_contract",
        "test_returning_target_faults_before_reading_a_result",
        "test_bottom_main_fallthrough_guard",
        "test_high_name_and_span_callee_contracts",
        "test_generation_never_and_bang_contract",
    )

    def observe(self, label, value):
        destination = os.environ.get("C040_MCP_EVIDENCE_DIR")
        if destination:
            parent = pathlib.Path(destination)
            parent.mkdir(parents=True, exist_ok=True)
            path = pathlib.Path(tempfile.mkdtemp(prefix=self._testMethodName + "-" + label + "-", dir=parent))
            (path / "observation.json").write_text(json.dumps(value, indent=2, default=str) + "\n")

    def never_transcripts(self):
        return [unittest_transcript(tuple(f"{module}.{cls}.{name}" for name in sorted(methods)))
                for module, cls, methods in (
                    ("__main__", "NeverFrontendTests", self.FRONTEND_METHODS),
                    ("__main__", "NeverTests", self.BACKEND_METHODS))]

    def never_gate_result(self, argv, directory, timeout, env=None):
        result = NolQuMcpCoreTests.c031_gate_result(self, argv, directory, timeout, env)
        if pathlib.Path(argv[-1]).stem == "c0_capacity" and "PASS c0-never-bang\n" not in result["stdout"]:
            result["stdout"] = result["stdout"].replace("PASS c0-capacity\n", "PASS c0-never-bang\nPASS c0-signatures\nPASS c0-byte-access\nPASS c0-lowering\nPASS c0-local-buffers\nPASS c0-capacity\n")
            final = "\nRan 6 tests in 1.000s\n\nOK\n"
            result["stderr"] = result["stderr"].removesuffix(final) + "".join(self.never_transcripts()) + final
            for name in ("stdout", "stderr"):
                (directory / name).write_text(result[name])
        return record_gate_files(directory, result)

    def probe(self, variant=None):
        def command(argv, directory, timeout, env=None):
            result = self.never_gate_result(argv, directory, timeout, env)
            if variant in ("c0_frontend", "c0_backend") and pathlib.Path(argv[-1]).stem == variant:
                result["stderr"] += signature_transcript().splitlines(True)[0]
                (directory / "stderr").write_text(result["stderr"])
                record_gate_files(directory, result)
            if pathlib.Path(argv[-1]).stem == "c0_capacity":
                front, back = self.never_transcripts()
                access = unittest_transcript(tuple(
                    f"__main__.ByteAccessTests.{m}" for m in sorted(ACCESS_METHODS)))
                lowering = unittest_transcript(tuple(
                    f"__main__.CanonicalIrTests.{m}" for m in sorted(LOWERING_METHODS)))
                buffers = unittest_transcript(tuple(
                    f"__main__.LocalBufferTests.{m}" for m in sorted(LOCAL_BUFFER_METHODS)))
                if variant == "buffers-marker":
                    result["stdout"] = result["stdout"].replace("PASS c0-local-buffers\n", "")
                elif variant == "buffers-summary-only":
                    result["stderr"] = result["stderr"].replace(buffers, "\nRan 8 tests in 1.000s\n\nOK\n")
                elif variant == "buffers-replacement":
                    result["stderr"] = result["stderr"].replace(LOCAL_BUFFER_METHODS[0], "test_unreviewed")
                if variant == "lowering-marker":
                    result["stdout"] = result["stdout"].replace("PASS c0-lowering\n", "")
                elif variant == "lowering-summary-only":
                    result["stderr"] = result["stderr"].replace(lowering, "\nRan 4 tests in 1.000s\n\nOK\n")
                elif variant == "lowering-replacement":
                    result["stderr"] = result["stderr"].replace(LOWERING_METHODS[0], "test_unreviewed")
                if variant == "access-marker":
                    result["stdout"] = result["stdout"].replace("PASS c0-byte-access\n", "")
                elif variant == "access-summary-only":
                    result["stderr"] = result["stderr"].replace(access, "\nRan 8 tests in 1.000s\n\nOK\n")
                elif variant == "access-replacement":
                    result["stderr"] = result["stderr"].replace(ACCESS_METHODS[0], "test_unreviewed")
                if variant == "marker":
                    result["stdout"] = result["stdout"].replace("PASS c0-never-bang\n", "")
                elif variant == "signature-marker":
                    result["stdout"] = result["stdout"].replace("PASS c0-signatures\n", "")
                elif variant == "signature-missing":
                    result["stderr"] = result["stderr"].replace(signature_transcript(), "")
                elif variant == "signature-summary-only":
                    result["stderr"] = result["stderr"].replace(signature_transcript(), "\nRan 14 tests in 1.000s\n\nOK\n")
                elif variant == "signature-replacement":
                    result["stderr"] = result["stderr"].replace(SIGNATURE_METHODS[0], "test_unreviewed")
                elif variant == "fakePASS":
                    result["stderr"] = result["stderr"].replace(front + back, "")
                elif variant in ("missing-front", "missing-back"):
                    result["stderr"] = result["stderr"].replace(front if variant.endswith("front") else back, "")
                elif variant == "partialresults":
                    result["stderr"] = result["stderr"].replace(front.splitlines(keepends=True)[0], "")
                elif variant == "same-size-replacement":
                    result["stderr"] = result["stderr"].replace(self.FRONTEND_METHODS[0], "test_unreviewed")
                elif variant == "duplicate":
                    result["stderr"] = result["stderr"].replace(front, front + front.splitlines(keepends=True)[0])
                elif variant == "failed-method":
                    result["stderr"] = result["stderr"].replace("... ok", "... FAIL", 1)
                elif variant == "malformed-metadata":
                    result.update(ok="true", exit_code=False, timed_out=0)
                elif variant == "trailing-signature":
                    result["stderr"] += signature_transcript().splitlines(True)[0].replace("... ok", "... FAIL")
                elif variant == "extra-signature":
                    result["stderr"] += signature_transcript().splitlines(True)[0]
                elif variant == "extra-failed-suite":
                    result["stderr"] += "\nRan 1 test in 1.000s\n\nFAILED (failures=1)\n"
                elif variant == "summary-on-stdout":
                    result["stdout"] += "\nRan 1 test in 1.000s\n\nFAILED (failures=1)\n"
                elif variant == "failure-on-stdout":
                    result["stdout"] += "FAIL c0-signatures\n"
                elif variant == "result-on-stdout":
                    result["stdout"] += signature_transcript().splitlines(True)[0]
                elif variant == "substitute-shift":
                    result["stderr"] = result["stderr"].replace("ShiftTests.", "OtherTests.", 1)
                elif variant == "no-generation-rows":
                    block = unittest_transcript(fixture_selectors("component_generations"))
                    result["stderr"] = result["stderr"].replace(block, "\nRan 6 tests in 1.000s\n\nOK\n")
                elif variant == "wrong-command":
                    result["command"] = ["bash", "other.sh"]
                for name in ("stdout", "stderr"):
                    (directory / name).write_text(result[name])
                record_gate_files(directory, result)
                if variant == "no-stdout-hash":
                    del result["stdout_file"]
                elif variant == "false-stderr-size":
                    result["stderr_file"]["bytes"] = True
                elif variant == "bad-hash":
                    result["stderr_file"]["sha256"] = "0" * 64
                elif variant == "wrong-stream-path":
                    result["stdout_file"]["path"] = str(directory / "stderr")
            return result
        with mock.patch.object(self.mcp, "_c031_command", side_effect=command), mock.patch.object(
                self.mcp, "_c031_validate", side_effect=lambda d, before:
                ShortCircuitProofTests.short_circuit_unit_validation(self, d, before)) as validation:
            result = self.mcp.run_c0_backend_probe()
        self.observe(variant or "complete-unit-seam", result)
        return result, validation

    def test_never_metadata_is_unverified_and_keeps_emitter_separate(self):
        source = self.root / "bootstrap/compiler/c0"
        source.mkdir(parents=True)
        for part in ("frontend", "backend"):
            (source / (part + ".nql")).write_text("# source presence only\n")
        with mock.patch.object(self.mcp, "_c031_proof", side_effect=AssertionError("metadata ran proof")):
            status = self.mcp.canonical_bootstrap_status()
            front = self.mcp.run_c0_frontend_probe()
            back = self.mcp.run_c0_backend_probe()
        for result in (status, front, back):
            for field in (*self.FLAGS, "full_compiler_verified", "self_hosting_verified"):
                self.assertIs(result.get(field), False, field)
        self.assertEqual((status["current_frontend"], status["current_backend"]), ("C0.43", "C0.43"))
        self.assertEqual(front["frontend_version"], "C0.43")
        self.assertEqual(back["backend_version"], "C0.43")
        self.assertIn("checked local buffers", back["semantics"])
        self.assertIn("C0R-013", back["semantics"])
        for version in range(1, 17):
            self.assertRegex(front["format"], rf"NQAF/{version}(?![0-9])")
            self.assertRegex(back["input_format"], rf"NQAF/{version}(?![0-9])")
        shutil.copytree(REPO_ROOT / "bootstrap", self.root / "bootstrap", dirs_exist_ok=True)
        self.assertEqual(self.mcp.canonical_bootstrap_status()["current_c0"], "C0.25")

    def test_never_gate_rejects_fakePASS_partialresults_and_malformed_metadata(self):
        self.c031_probe_fixture()
        for variant in ("marker", "fakePASS", "missing-front", "missing-back", "partialresults",
                        "access-marker", "access-summary-only", "access-replacement",
                        "lowering-marker", "lowering-summary-only", "lowering-replacement",
                        "buffers-marker", "buffers-summary-only", "buffers-replacement",
                        "signature-marker", "signature-missing", "signature-summary-only", "signature-replacement",
                        "same-size-replacement", "duplicate", "failed-method", "malformed-metadata",
                        "trailing-signature", "extra-signature", "extra-failed-suite", "no-stdout-hash",
                        "false-stderr-size", "bad-hash", "wrong-stream-path"):
            with self.subTest(variant=variant):
                rejected, validation = self.probe(variant)
                self.assertFalse(rejected["ok"], rejected)
                for field in (*self.FLAGS, "full_compiler_verified", "self_hosting_verified"):
                    self.assertIs(rejected.get(field), False, field)
                validation.assert_not_called()

    def test_never_complete_unit_seam_reaches_validator_without_full_promotion(self):
        self.c031_probe_fixture()
        result, validation = self.probe()
        self.assertTrue(result["ok"], result.get("blocker"))
        validation.assert_called_once()
        self.assertTrue(result["evidence"]["unit_only_validation_control"])
        for field in self.FLAGS:
            self.assertIs(result.get(field), True, field)
        self.assertFalse(result["full_compiler_verified"])
        self.assertFalse(result["self_hosting_verified"])

    def test_all_gate_streams_and_commands_must_agree(self):
        self.c031_probe_fixture()
        for variant in ("c0_frontend", "c0_backend", "summary-on-stdout",
                        "failure-on-stdout", "result-on-stdout", "substitute-shift",
                        "no-generation-rows", "wrong-command"):
            with self.subTest(variant=variant):
                rejected, validation = self.probe(variant)
                self.assertFalse(rejected["ok"])
                self.assertTrue(all(rejected[flag] is False for flag in self.FLAGS))
                validation.assert_not_called()

    def test_cached_generation_receipt_must_match(self):
        self.c031_probe_fixture()
        for operation in ("delete", "edit"):
            with self.subTest(operation=operation), self.mcp._c031_scope():
                accepted, _ = self.probe()
                self.assertTrue(accepted["ok"], accepted.get("blocker"))
                path = pathlib.Path(accepted["evidence"]["evidence_directory"]) / "generation-receipt.json"
                if operation == "delete":
                    path.unlink()
                else:
                    path.write_bytes(b"{}")
                result = self.mcp.run_c0_backend_probe()
                self.assertFalse(result["ok"])
                self.assertTrue(all(result[flag] is False for flag in self.FLAGS))

    def test_reviewed_methods_reject_generators_but_allow_local_iterators(self):
        self.c031_probe_fixture()
        suite = self.root / "tests/bootstrap/test_c0_shifts.py"
        methods = self.mcp._c037_shift_methods()
        oracle = "test_generation_shift_contract"
        self.assertIn(oracle, methods)
        prefix = ("raise AssertionError('inventory must not import the test file')\n"
                  + "class ShiftTests:\n"
                  + "".join(f"    def {m}(self): pass\n" for m in methods if m != oracle)
                  + f"    def {oracle}(self):\n")
        for body in ("        self.fail()\n        yield None\n",
                     "        yield from ()\n",
                     "        if False:\n            yield 1\n"):
            with self.subTest(body=body):
                suite.write_text(prefix + body)
                with self.assertRaisesRegex(ValueError, "synchronous"):
                    self.mcp._c037_shift_methods()
        suite.write_text(prefix + "        def values():\n            yield 7\n"
                         + "        self.assertEqual(next(values()), 7)\n")
        self.assertEqual(self.mcp._c037_shift_methods(), methods)

        if sys.version_info >= (3, 12):
            generic = prefix.replace(oracle + "(self)", oracle + "[T](self)")
            suite.write_text(generic + "        def values():\n            yield 7\n")
            self.assertEqual(self.mcp._c037_shift_methods(), methods)
            suite.write_text(generic + "        yield 7\n")
            with self.assertRaisesRegex(ValueError, "synchronous"):
                self.mcp._c037_shift_methods()

    def test_named_oracles_reject_generators_outside_verbose_suites(self):
        self.c031_probe_fixture()
        self.assertEqual(self.mcp._c037_generation_oracles(), self.SELECTORS)
        quiet = {"test_c0_return_flow", "test_c0_unary_negation", "test_c0_bitwise",
                 "test_c0_backend", "test_c0_runtime_io"}
        selectors = [s for s in self.SELECTORS if s.split(".")[0] in quiet]
        self.assertEqual(len(selectors), 8)
        for selector in selectors:
            module, cls, method = selector.split(".")
            path = self.root / "tests/bootstrap" / (module + ".py")
            original = path.read_text()
            signature = f"    def {method}(self):\n"
            self.assertEqual(original.count(signature), 1)
            with self.subTest(selector=selector):
                try:
                    path.write_text(original.replace(signature, signature + "        yield from ()\n"))
                    with self.assertRaisesRegex(ValueError, "synchronous"):
                        self.mcp._c037_generation_oracles()
                finally:
                    path.write_text(original)

    def test_method_inventory_checks_only_effective_class_bindings(self):
        self.c031_probe_fixture()
        suite = self.root / "tests/bootstrap/test_c0_return_flow.py"
        oracle = "test_generation_return_flow_contract"
        prefix = ("class ReturnFlowTests:\n"
                  f"    def {oracle}(self):\n"
                  f"        def {oracle}():\n"
                  "            yield 1\n"
                  f"        self.assertEqual(next({oracle}()), 1)\n")
        for body in ("    test_data = (1, 2)\n", "    test_extra = None\n",
                     "ReturnFlowTests.test_data = (1, 2)\n",
                     "values = [ReturnFlowTests for ReturnFlowTests in []]\n",
                     "def helper(ReturnFlowTests=None):\n    ReturnFlowTests = None\n",
                     "class Helper:\n    ReturnFlowTests = None\n",
                     "f = lambda: (ReturnFlowTests := None)\n",
                     f"    class Local:\n        def {oracle}(self): yield 0\n",
                     f"    def ordinary(self):\n        {oracle} = 1\n"):
            with self.subTest(allowed=body):
                suite.write_text(prefix + body)
                self.assertEqual(self.mcp._c037_generation_oracles(), self.SELECTORS)
        for body in (f"        def {oracle}(self): yield 1\n",
                     f"        {oracle} = lambda self: None\n",
                     f"        del {oracle}\n",
                     f"        for {oracle} in ():\n            pass\n"):
            with self.subTest(rebound=body):
                suite.write_text(prefix + "    if active:\n" + body)
                with self.assertRaisesRegex(ValueError, "test method"):
                    self.mcp._c037_generation_oracles()
        suite.write_text(prefix.replace("            yield 1", "            nonlocal __class__\n"
                                                              "            yield 1"))
        self.assertEqual(self.mcp._c037_generation_oracles(), self.SELECTORS)

        for body in (f"class ReturnFlowTests(ReturnFlowTests):\n        def {oracle}(self): pass",
                     "ReturnFlowTests = Replacement", "del ReturnFlowTests",
                     "from other import *", "from other import ReturnFlowTests",
                     "[(ReturnFlowTests := cls) for cls in [Replacement]]",
                     "def helper(x=(ReturnFlowTests := Replacement)): pass",
                     "f = lambda x=(ReturnFlowTests := Replacement): x",
                     "class Helper((ReturnFlowTests := Replacement)): pass",
                     f"class Helper:\n        ReturnFlowTests.{oracle} = replacement",
                     f"class Helper:\n        class Nested:\n            del ReturnFlowTests.{oracle}",
                     f"[0 for ReturnFlowTests.{oracle} in replacements]",
                     f"ReturnFlowTests.{oracle} = replacement", f"del ReturnFlowTests.{oracle}"):
            with self.subTest(module_binding=body):
                suite.write_text(prefix + "\nif active:\n    " + body + "\n")
                with self.assertRaisesRegex(ValueError, "test class|test method"):
                    self.mcp._c037_generation_oracles()
        suite.write_text("@replace\n" + prefix)
        with self.assertRaisesRegex(ValueError, "test class"):
            self.mcp._c037_generation_oracles()

        shift = self.root / "tests/bootstrap/test_c0_shifts.py"
        reviewed = self.mcp._c037_shift_methods()
        shift.write_text("class ShiftTests:\n    test_config.verbose = True\n"
                         + "".join(f"    def {name}(self): pass\n" for name in reviewed))
        self.assertEqual(self.mcp._c037_shift_methods(), reviewed)

    def test_class_and_iteration_names_in_all_inventory_modes(self):
        suite = self.root / "tests/bootstrap/test_c0_return_flow.py"
        suite.parent.mkdir(parents=True)
        # A method declared global compiles into the module, even if the
        # actual class then inherits another test of the same name.
        base = "class B:\n    def test_a(self): pass\n"
        target = "class C(B):\n    def test_a(self): self.fail()\n"
        for named, expected in ((False, 1), (False, ("test_a",)), (True, ("test_a",))):
            inventory = (("part", suite.name, "C", expected),)
            for trailer in ("class Helper:\n    global C\n    other = C\n",
                            "class Helper:\n    class C: pass\n    C.test_a = None\n",
                            "class Helper:\n    C = Other\n    C.test_a = None\n",
                            "class Helper:\n    from example import Other as C\n    del C.test_a\n",
                            "class Helper:\n    C: object = Other\n    C.test_a = None\n",
                            "class Helper:\n    C, n = B, 0\n    C.test_a = None\n",
                            "class Helper:\n    C, C.test_a = B, None\n",
                            "class Helper:\n    C, name = B, C.__name__\n    C.test_a = None\n",
                            "class Helper:\n    C = C.test_a = B\n",
                            "class Helper:\n    cache = {}\n    cache[(C := B)] = 0\n    C.test_a = None\n",
                            "class Helper:\n    C, C = C, B\n    C.test_a = None\n",
                            "class Helper:\n    class C: pass\n    cache = {}\n"
                            "    cache[(C := C)] = 0\n    C.test_a = None\n",
                            "class Helper:\n    class C: pass\n    cache = {}\n"
                            "    cache[(C := C)]: int\n    C.test_a = None\n",
                            "class Helper:\n    class C: pass\n    for i in (0,):\n"
                            "        def fun(): C = 0\n        C.test_a = None\n",
                            "class Helper:\n    class C: pass\n    for i in (0,):\n"
                            "        values = [C for C in (0,)]\n        C.test_a = None\n",
                            "class Helper:\n    class C: pass\n    C = C\n    C.test_a = None\n",
                            "class Helper:\n    n, (C, *_) = pair\n    C.test_a = None\n",
                            "[[0 for C.test_a in [None]] for C in [B]]\n",
                            "[0 for C in [B] if [1 for C.test_a in [None]]]\n",
                            "C.test_a: object\n",
                            "[0 for C in [Other] for C.test_a in [1]]\n",
                            "[0 for (i, C) in pairs for C.test_a in values]\n"):
                with self.subTest(allowed=trailer, named=named, expected=expected):
                    suite.write_text(base + target + trailer)
                    self.assertEqual(self.mcp._reviewed_core_methods(inventory, named_only=named),
                                     {"part": ("test_a",)})
            for edit in (target.replace("    def", "    global test_a\n    def"),
                         target + "class Helper:\n    global C\n    C = B\n",
                         target + "class Helper:\n    C = C\n    C.test_a = None\n",
                         target + "class Helper:\n    C, C.test_a = C, None\n",
                         target + "class Helper:\n    C, C = B, C\n    C.test_a = B.test_a\n",
                         target + "class Helper:\n    class C: pass\n    if flag:\n"
                                  "        C.test_a = (C := [C for _ in (0,)][0]) and B.test_a\n",
                         target + "class Helper:\n    class C: pass\n    if flag:\n"
                                  "        C.test_a: object = (C := [C for _ in (0,)][0]) and B.test_a\n",
                         target + "class Helper:\n    *rest, (C, x) = 0, (C, 1)\n    C.test_a = B.test_a\n",
                         target + "class Helper:\n    class C: pass\n    C, = [C for _ in (0,)]\n"
                                  "    C.test_a = B.test_a\n",
                         target + "class Helper:\n    class C: pass\n    for i in range(2):\n"
                                  "        C.test_a = B.test_a\n        if not i: del C\n",
                         target + "class Helper:\n    class C: pass\n    if flag: C = [C for _ in (0,)][0]\n"
                                  "    C.test_a = B.test_a\n",
                         target + "class Helper:\n    C.test_a, C = None, B\n",
                         target + "class Helper:\n    cache = {}\n    cache[sum(C for C in (1, 2))] = 0\n"
                                  "    C.test_a = B.test_a\n",
                         target + "class Helper:\n    cache = {}\n    cache[sum(C for C in (1, 2))]: int = 0\n"
                                  "    C.test_a = B.test_a\n",
                         target + "class Helper:\n    C: object\n    C.test_a = None\n",
                         target + "class Helper:\n    if flag: C = Other\n    C.test_a = None\n",
                         target + "class Helper:\n    class C: pass\n    [0 for C.test_a in values]\n",
                         target + "class Helper:\n    C.test_a = None\n    class C: pass\n",
                         target + "class Helper:\n    class C: pass\n    del C\n    C.test_a = None\n",
                         target + "class Helper:\n    class C: pass\n    class D:\n        C.test_a = None\n",
                         target + "[0 for C.test_a in values for C in [Other]]\n",
                         target + "class Helper:\n    class C: pass\n    try: 1 / 0\n"
                                  "    except ZeroDivisionError as C: pass\n    C.test_a = B.test_a\n",
                         target + "a = {}\na[(C := B)]: int\n",
                         target + "    a = {}\n    a[(test_a := B.test_a)]: int\n",
                         target + "[0 for [0 for C.test_a in [B.test_a]][0] in [1]]\n",
                         target + "[[0 for C.test_a in [None]] for item in [B]]\n",
                         target + "C.test_a: object = None\n"):
                with self.subTest(replaced=edit, named=named, expected=expected):
                    suite.write_text(base + edit)
                    with self.assertRaisesRegex(ValueError, "test class|test method"):
                        self.mcp._reviewed_core_methods(inventory, named_only=named)

    def test_named_oracle_command_matches_runner_and_empty_input(self):
        import copy
        receipt = NativeProofTests.generation_fixture(self)
        NativeProofTests.validate_synthetic(self, receipt)
        # Actually ask Bash and CPython for the name the gate will record.
        env_bin = self.mcp.ROOT / "oracle-bin"
        env_bin.mkdir()
        interpreter = env_bin / "python3"
        interpreter.symlink_to(os.path.abspath(sys.executable))
        (env_bin / "child").mkdir()
        (self.root / "redirect").symlink_to(env_bin / "child")
        with mock.patch.dict(os.environ, PATH="redirect/.."):
            self.assertEqual(self.mcp._c031_gate_path(), str(env_bin))
        split = self.root / ("two" + os.pathsep + "entries") / "child"
        split.mkdir(parents=True)
        (self.root / "unrepresentable").symlink_to(split)
        with mock.patch.dict(os.environ, PATH="unrepresentable/.."):
            with self.assertRaisesRegex(ValueError, "gate search path"):
                self.mcp._c031_gate_path()
        unreachable = self.root / "not-created" / ".." / "other-bin"
        (self.root / "other-bin").mkdir()
        (self.root / "other-bin" / "python3").symlink_to(os.path.abspath(sys.executable))
        search = os.pathsep.join((str(unreachable), "oracle-bin/../oracle-bin", os.environ.get("PATH", "")))
        with mock.patch.dict(os.environ, PATH=search):
            observed = subprocess.check_output(
                ["bash", "-c", 'python3 -B -W error::ResourceWarning -c "import sys; print(sys.executable)"'],
                cwd=self.root, env=dict(os.environ, PATH=self.mcp._c031_gate_path()),
                text=True, timeout=15).strip()
            self.assertEqual(observed, str(interpreter))
            changed = copy.deepcopy(receipt)
            for item in changed["stages"]:
                if item["label"].endswith("-named-oracles"):
                    item["binary"] = item["command"][0] = observed
            NativeProofTests.validate_synthetic(self, changed)
        for variant in ("no-binary", "different-program", "missing-program", "changed-b", "changed-c", "changed-all", "input"):
            changed = copy.deepcopy(receipt)
            named = {item["label"][0]: item for item in changed["stages"]
                     if item["label"].endswith("-named-oracles")}
            stage = named["B"]
            stdin = pathlib.Path(stage["prefix"] + ".stdin")
            self.assertEqual(stdin.read_bytes(), b"")
            with self.subTest(variant=variant):
                try:
                    if variant == "no-binary":
                        del stage["binary"]
                    elif variant == "different-program":
                        stage["command"][0] = "/wrong"
                    elif variant == "missing-program":
                        stage["binary"] = stage["command"][0] = ""
                    elif variant.startswith("changed-"):
                        for generation, item in named.items():
                            if variant in ("changed-all", "changed-" + generation.lower()):
                                item["binary"] = item["command"][0] = "/bin/false"
                    else:
                        stdin.write_bytes(b"ignored")
                        stage["input"] = self.mcp._c031_fingerprint(stdin)
                    with self.assertRaisesRegex(ValueError, "oracle (command|stdin)"):
                        NativeProofTests.validate_synthetic(self, changed)
                finally:
                    stdin.write_bytes(b"")
                    self.receipt_path.write_text(json.dumps(receipt))

    def test_inventories_reject_extra_optional_parameters(self):
        self.c031_probe_fixture()
        for part, load in (("short_circuit", self.mcp._c036_short_circuit_methods),
                           ("shifts", self.mcp._c037_shift_methods),
                           ("remainder", self.mcp._c038_remainder_methods),
                           ("static_bytes_frontend", self.mcp._c039_static_bytes_methods),
                           ("static_bytes", self.mcp._c039_static_bytes_methods)):
            path = self.root / f"tests/bootstrap/test_c0_{part}.py"
            original = path.read_text()
            with self.subTest(part=part):
                load()
                bad = re.sub(r"(def test_\w+\(self)\)", r"\1, profiles=())", original, count=1)
                self.assertNotEqual(original, bad)
                path.write_text(bad)
                with self.assertRaises(ValueError):
                    load()
            path.write_text(original)

    def test_gate_lifecycle_must_match_archived_bytes_and_values(self):
        self.c031_probe_fixture()
        for variant in ("missing", "changed", "false-exit", "wrong-cleanup", "new-key", "oversize"):
            with self.subTest(variant=variant), self.mcp._c031_scope():
                def command(argv, directory, timeout, env=None):
                    r = self.never_gate_result(argv, directory, timeout, env)
                    if directory.name == "c0_frontend":
                        path = directory / "lifecycle.json"
                        if variant == "missing":
                            path.unlink()
                        elif variant == "oversize":
                            path.write_bytes(b" " * 4097)
                            (directory / "supervisor.stderr").write_bytes(b"supervisor failed\n")
                        elif variant == "changed":
                            path.write_bytes(path.read_bytes() + b" ")
                        else:
                            values = {"false-exit": {"exit_code": False},
                                      "wrong-cleanup": {"cleanup_complete": False},
                                      "new-key": {"artifacts": ["unexpected"]}}
                            path.write_text(json.dumps({**json.loads(path.read_text()), **values[variant]}))
                            record_gate_files(directory, r)
                    return r

                with mock.patch.object(self.mcp, "_c031_command", side_effect=command) as launch:
                    result = self.mcp._c031_proof()
                self.assertFalse(result["ok"])
                self.assertEqual(launch.call_count, 1)
                self.assertTrue(result["temporary_removed"])
                self.assertTrue(all(result[flag] is False for flag in self.FLAGS))
                evidence = pathlib.Path(result["evidence_directory"])
                self.assertTrue((evidence / "probe-receipt.json").is_file())
                if variant == "oversize":
                    self.assertEqual((evidence / "c0_frontend.supervisor.stderr").read_bytes(),
                                     b"supervisor failed\n")
                    self.assertFalse((evidence / "c0_frontend.lifecycle.json").exists())
                    self.assertIn("c0_frontend.lifecycle.json", result["gate_archive_errors"])

    def test_probe_budget_covers_pending_snapshot_and_last_gate(self):
        self.c031_probe_fixture()
        save = self.mcp._c031_save_probe
        for phase in ("writing", "running"):
            with self.subTest(phase=phase), self.mcp._c031_scope() as scope:
                def save_probe(archive, proof, **options):
                    digest = save(archive, proof, **options)
                    if phase == "writing" and proof.get("pending_gate") == "c0_capacity":
                        scope["deadline"] = 0
                    return digest

                def run(argv, directory, timeout, env):
                    result = self.never_gate_result(argv, directory, timeout, env)
                    if phase == "running" and directory.name == "c0_capacity":
                        scope["deadline"] = 0
                    return result

                with mock.patch.object(self.mcp, "_c031_save_probe", side_effect=save_probe), \
                        mock.patch.object(self.mcp, "_c031_command", side_effect=run) as launch:
                    proof = self.mcp._c031_proof()
                self.assertEqual(launch.call_count, 2 if phase == "writing" else 3)
                self.assertFalse(proof["ok"])
                self.assertTrue(proof["timed_out"])
                self.assertTrue(proof["temporary_removed"])
                self.assertTrue(all(proof[flag] is False for flag in self.FLAGS))
                retained = pathlib.Path(proof["evidence_directory"])
                self.assertEqual(json.loads((retained / "probe-receipt.json").read_bytes()), proof)
                self.assertEqual((retained / "c0_capacity.stderr").exists(), phase == "running")

        removed = self.mcp._c031_removed
        with self.mcp._c031_scope() as scope:
            def expire_after_cleanup(directory):
                scope["deadline"] = 0
                return removed(directory)

            with mock.patch.object(self.mcp, "_c031_removed", side_effect=expire_after_cleanup):
                result, validation = self.probe()
            validation.assert_called_once()
            self.assertFalse(result["ok"])
            self.assertTrue(result["timed_out"])
            self.assertTrue(scope["proof"]["temporary_removed"])
            self.assertTrue(all(scope["proof"][flag] is False for flag in self.FLAGS))

        temporary = tempfile.NamedTemporaryFile
        with self.mcp._c031_scope() as scope:
            class StagedReceipt:
                def __init__(stage, *args, **kwargs):
                    stage.file = temporary(*args, **kwargs)
                    stage.name = stage.file.name
                    stage.write = stage.file.write

                def __enter__(stage):
                    return stage.file.__enter__()

                def __exit__(stage, *args):
                    stage.file.__exit__(*args)
                    if json.loads(pathlib.Path(stage.name).read_bytes())["ok"]:
                        scope["deadline"] = 0

            committed = []
            replace = os.replace

            def observe_commit(source, destination):
                if pathlib.Path(destination).name == "probe-receipt.json":
                    committed.append(json.loads(pathlib.Path(source).read_bytes())["ok"])
                replace(source, destination)

            with mock.patch.object(self.mcp.tempfile, "NamedTemporaryFile", StagedReceipt), \
                    mock.patch.object(self.mcp.os, "replace", side_effect=observe_commit):
                result, validation = self.probe()
            validation.assert_called_once()
            self.assertTrue(committed)
            self.assertTrue(all(ok is False for ok in committed))
            self.assertFalse(result["ok"])
            self.assertTrue(result["timed_out"])
            retained = pathlib.Path(scope["proof"]["evidence_directory"])
            record = json.loads((retained / "probe-receipt.json").read_bytes())
            self.assertFalse(record["ok"])
            self.assertTrue(record["timed_out"])
            self.assertNotIn("probe_sha256", scope)
            self.assertFalse(list(retained.glob("tmp*")))

    def test_interruption_cannot_publish_a_passing_probe(self):
        self.c031_probe_fixture()
        seen = []

        def stop_in_gate(argv, directory, timeout, env):
            archive = self.root / ".nolqu-mcp/evidence" / directory.parent.name
            pending = json.loads((archive / "probe-receipt.json").read_bytes())
            self.assertFalse(pending["ok"])
            self.assertFalse(pending["temporary_removed"])
            self.assertEqual(pending["pending_gate"], directory.name)
            self.assertEqual(len(pending["gates"]), len(seen))
            self.assertTrue(all(pending[flag] is False for flag in self.FLAGS))
            seen.append(directory.name)
            if directory.name == "c0_capacity":
                directory.mkdir()
                (directory / "supervisor.stderr").write_bytes(b"stopped\n")
                (directory / "stdout").write_bytes(b"partial")
                raise KeyboardInterrupt()
            return self.never_gate_result(argv, directory, timeout, env)

        with self.mcp._c031_scope() as scope:
            with mock.patch.object(self.mcp, "_c031_command", side_effect=stop_in_gate):
                with self.assertRaises(KeyboardInterrupt):
                    self.mcp._c031_proof()
            self.assertEqual(seen, ["c0_frontend", "c0_backend", "c0_capacity"])
            self.assertFalse(scope["proof"]["ok"])
            path = pathlib.Path(scope["proof"]["evidence_directory"]) / "probe-receipt.json"
            failed = json.loads(path.read_bytes())
            self.assertFalse(failed["ok"])
            self.assertEqual(failed["pending_gate"], "c0_capacity")
            self.assertEqual(len(failed["gates"]), 2)
            self.assertEqual((path.parent / "c0_capacity.supervisor.stderr").read_bytes(), b"stopped\n")
            self.assertEqual((path.parent / "c0_capacity.stdout").read_bytes(), b"partial")

        replace = os.replace

        for published in (False, True):
            with self.subTest(published=published), self.mcp._c031_scope() as scope:
                def interrupt_publication(source, destination):
                    final = (pathlib.Path(destination).name == "probe-receipt.json"
                             and json.loads(pathlib.Path(source).read_bytes())["ok"])
                    if not final or published:
                        replace(source, destination)
                    if final:
                        raise KeyboardInterrupt()

                with mock.patch.object(self.mcp.os, "replace", side_effect=interrupt_publication):
                    with self.assertRaises(KeyboardInterrupt):
                        self.probe()
                self.assertFalse(scope["proof"]["ok"])
                directory = pathlib.Path(scope["proof"]["evidence_directory"])
                committed = json.loads((directory / "probe-receipt.json").read_bytes())
                self.assertIs(committed["ok"], published)
                self.assertIs(committed["temporary_removed"], published)
                self.assertNotIn("pending_gate", committed)
                self.assertFalse(list(directory.glob("tmp*")))

    def test_aggregate_proof_stays_unverified_until_temporary_cleanup(self):
        self.c031_probe_fixture()
        temporary = tempfile.TemporaryDirectory
        observed = []

        class ObservedDirectory(temporary):
            def __exit__(directory, *args):
                path = pathlib.Path(directory.name)
                try:
                    if path.name.startswith("c031-"):
                        archive = self.root / ".nolqu-mcp/evidence" / path.name
                        observed.append(json.loads((archive / "probe-receipt.json").read_bytes()))
                finally:
                    super().__exit__(*args)

        with mock.patch.object(self.mcp.tempfile, "TemporaryDirectory", ObservedDirectory):
            result, _ = self.probe()
        self.assertTrue(result["ok"], result.get("blocker"))
        self.assertEqual(len(observed), 1)
        pending = observed[0]
        self.assertIs(pending["ok"], False)
        self.assertIs(pending["temporary_removed"], False)
        self.assertTrue(all(pending[flag] is False for flag in self.FLAGS))
        record = pathlib.Path(result["evidence"]["evidence_directory"]) / "probe-receipt.json"
        final = json.loads(record.read_bytes())
        self.assertIs(final["ok"], True)
        self.assertIs(final["temporary_removed"], True)
        self.assertFalse(self.mcp._c031_removed(self.root))
        with mock.patch.object(pathlib.Path, "lstat", side_effect=PermissionError()):
            self.assertFalse(self.mcp._c031_removed(self.root))

    def test_gate_archive_bytes_are_rechecked_before_reusing_proof(self):
        self.c031_probe_fixture()
        for name in ("c0_capacity.stderr", "c0_frontend.stdout", "c0_backend.lifecycle.json",
                     "c0_frontend.supervisor.stderr", "probe-receipt.json"):
            with self.subTest(name=name), self.mcp._c031_scope():
                accepted, _ = self.probe()
                self.assertTrue(accepted["ok"], accepted.get("blocker"))
                path = pathlib.Path(accepted["evidence"]["evidence_directory"]) / name
                path.write_bytes(path.read_bytes() + b"late output\n")
                rejected = self.mcp.run_c0_backend_probe()
                self.assertFalse(rejected["ok"])
                self.assertIn("stream", rejected["blocker"])
                for flag in self.FLAGS:
                    self.assertIs(rejected[flag], False)

    def test_never_suite_inventory_rejects_loss_async_rebinding_and_duplicates(self):
        self.c031_probe_fixture()
        consumer = getattr(self.mcp, "_c040_never_methods", None)
        self.assertTrue(callable(consumer), "Never suites need fixed independent method inventories")
        self.assertEqual(consumer(), {"frontend": self.FRONTEND_METHODS, "backend": self.BACKEND_METHODS})
        for filename, cls, methods in (("test_c0_never_frontend.py", "NeverFrontendTests", self.FRONTEND_METHODS),
                                       ("test_c0_never.py", "NeverTests", self.BACKEND_METHODS)):
            file = self.root / "tests/bootstrap" / filename
            original = file.read_text()
            variants = (
                original.replace("def " + methods[0], "def test_unreviewed", 1),
                original.replace("def " + methods[0], "async def " + methods[0], 1),
                original + "\nclass " + cls + ": pass\n",
                original.replace("    def " + methods[0], "    test_extra = lambda self: None\n    def " + methods[0], 1),
                original.replace("    def " + methods[0], "    def " + methods[-1] + "(self): pass\n    def " + methods[0], 1),
            )
            for index, changed in enumerate(variants):
                with self.subTest(file=filename, variant=index):
                    file.write_text(changed)
                    with self.assertRaises(ValueError):
                        consumer()
            file.write_text(original)

    def test_signatures_require_every_synchronous_method_in_the_reviewed_class(self):
        self.c031_probe_fixture()
        self.assertEqual(self.mcp._c041_signature_methods(), SIGNATURE_METHODS)
        file = self.root / "tests/bootstrap/test_c0_signatures.py"
        original = file.read_text()
        method = "    def " + SIGNATURE_METHODS[-1]
        for damage in ("    def test_other", "    async def " + SIGNATURE_METHODS[-1],
                       "    test_hidden = lambda self: None\n" + method,
                       method + "(self): pass\n" + method):
            with self.subTest(replacement=damage):
                file.write_text(original.replace(method, damage, 1))
                with self.assertRaises(ValueError):
                    self.mcp._c041_signature_methods()
        file.write_text(original.replace(method + "(self)", method + "(self, profiles=())"))
        with self.assertRaises(ValueError):
            self.mcp._c041_signature_methods()
        file.write_text(original.replace(method + "(self):", method + "(self):\n        return"))
        with self.assertRaisesRegex(ValueError, "identity changed"):
            self.mcp._c031_inputs()
        file.write_text(original)

    def test_ir_projection_requires_reviewed_suite_and_reader(self):
        self.c031_probe_fixture()
        self.assertEqual(self.mcp._c042_lowering_methods(), LOWERING_METHODS)
        for relative in ("tests/bootstrap/test_c0_lowering.py", "bootstrap/compiler/c0/inspect_ir.nql"):
            path = self.root / relative
            original = path.read_bytes()
            with self.subTest(changed=relative):
                path.write_bytes(original + b"\n")
                with self.assertRaisesRegex(ValueError, "identity changed"):
                    self.mcp._c031_inputs()
                path.write_bytes(original)
        suite = self.root / "tests/bootstrap/test_c0_lowering.py"
        original = suite.read_text()
        method = "    def " + LOWERING_METHODS[0] + "(self):"
        for replacement in ("    def test_other(self):", method + "\n        yield from ()",
                            method + " pass\n" + method):
            with self.subTest(replacement=replacement):
                suite.write_text(original.replace(method, replacement, 1))
                with self.assertRaises(ValueError):
                    self.mcp._c042_lowering_methods()

    def test_local_buffers_requires_reviewed_suite_and_source(self):
        self.c031_probe_fixture()
        self.assertEqual(self.mcp._c043_buffer_methods(), LOCAL_BUFFER_METHODS)
        file = self.root / "tests/bootstrap/test_c0_local_buffers.py"
        original = file.read_text()
        method = "    def " + LOCAL_BUFFER_METHODS[0] + "(self):"
        self.assertIn(method, original)
        for damage in ("    def test_other(self):", method + "\n        yield from ()",
                       method + " pass\n" + method):
            with self.subTest(replacement=damage):
                file.write_text(original.replace(method, damage, 1))
                with self.assertRaises(ValueError):
                    self.mcp._c043_buffer_methods()
        file.write_text(original.replace(method, method + "\n        return", 1))
        with self.assertRaisesRegex(ValueError, "identity changed"):
            self.mcp._c031_inputs()
        file.write_text(original)

    def test_byte_access_requires_reviewed_suite_and_source(self):
        self.c031_probe_fixture()
        self.assertEqual(self.mcp._c042_access_methods(), ACCESS_METHODS)
        file = self.root / "tests/bootstrap/test_c0_byte_access.py"
        original = file.read_text()
        method = "    def " + ACCESS_METHODS[0] + "(self):"
        self.assertIn(method, original)
        for damage in ("    def test_other(self):", method + "\n        yield from ()",
                       method + " pass\n" + method):
            with self.subTest(replacement=damage):
                file.write_text(original.replace(method, damage, 1))
                with self.assertRaises(ValueError):
                    self.mcp._c042_access_methods()
        file.write_text(original.replace(method, method + "\n        return", 1))
        with self.assertRaisesRegex(ValueError, "identity changed"):
            self.mcp._c031_inputs()
        file.write_text(original)

    def test_named_generation_output_is_exactly_one_transcript(self):
        self.c031_probe_fixture()
        selectors = self.mcp._c037_generation_oracles()
        output = unittest_transcript(selectors).encode()
        self.mcp._c040_unittest_output(output, selectors)
        summary = output[output.rindex(b"\nRan "):]
        for addition in (summary, summary.replace(b"OK", b"FAILED (failures=1)"), b"ERROR\n"):
            with self.subTest(extra=addition), self.assertRaises(ValueError):
                self.mcp._c040_unittest_output(addition + output, selectors)

    def test_signature_selector_extends_exact_previous_fifty(self):
        receipt = NativeProofTests.generation_fixture(self)
        old = (*self.OLD_SELECTORS[:7], *C040_GENERATION_SELECTORS, *self.OLD_SELECTORS[7:])
        self.assertEqual(len(old), 50)
        self.assertEqual(tuple(s for s in self.mcp._c037_generation_oracles()
                               if s not in (C041_SIGNATURE_SELECTOR, C042_ACCESS_SELECTOR, IR_PROJECTION_SELECTOR, LOCAL_BUFFER_SELECTOR)), old)
        previous = (*self.OLD_SELECTORS[:7], *C041_GENERATION_ADDITIONS, *self.OLD_SELECTORS[7:])
        self.assertEqual(len(previous), 51)
        access = (*self.OLD_SELECTORS[:7], *C042_GENERATION_ADDITIONS, *self.OLD_SELECTORS[7:])
        self.assertEqual(len(access), 52)
        self.assertEqual(tuple(s for s in access if s != C042_ACCESS_SELECTOR), previous)
        lowering = (*self.OLD_SELECTORS[:7], *C042_GENERATION_ADDITIONS,
                    IR_PROJECTION_SELECTOR, *self.OLD_SELECTORS[7:])
        self.assertEqual(len(lowering), 53)
        self.assertEqual(tuple(s for s in lowering if s != IR_PROJECTION_SELECTOR), access)
        self.assertEqual(tuple(s for s in self.SELECTORS if s != LOCAL_BUFFER_SELECTOR), lowering)
        without_signature = tuple(s for s in self.SELECTORS if s != C041_SIGNATURE_SELECTOR)
        for selectors in (old, (*old, C041_SIGNATURE_SELECTOR), without_signature,
                          (*without_signature, C041_SIGNATURE_SELECTOR),
                          (*self.SELECTORS, C041_SIGNATURE_SELECTOR), previous,
                          (*previous, C042_ACCESS_SELECTOR), (*self.SELECTORS, C042_ACCESS_SELECTOR),
                          access, (*access, IR_PROJECTION_SELECTOR), (*self.SELECTORS, IR_PROJECTION_SELECTOR),
                          lowering, (*lowering, LOCAL_BUFFER_SELECTOR), (*self.SELECTORS, LOCAL_BUFFER_SELECTOR),
                          tuple(s for s in self.SELECTORS if s != C042_ACCESS_SELECTOR)):
            ShiftProofTests.rewrite_generation_inventory(self, receipt, selectors)
            with mock.patch.object(self.mcp, "_c031_inputs", return_value=self.before):
                with self.assertRaisesRegex(ValueError, "invalid reviewed oracle set"):
                    self.mcp._c031_validate(self.receipt_path.parent.parent, self.before)

    def test_never_named_selector_retains_exact_old48(self):
        self.c031_probe_fixture()
        actual = self.mcp._c037_generation_oracles()
        self.assertEqual(actual, self.SELECTORS)
        self.assertEqual(len(actual), 54)
        self.assertEqual(tuple(s for s in actual if s not in CORE_GENERATION_ADDITIONS), self.OLD_SELECTORS)

    def test_never_missing_selector_cannot_validate_consistent_old_receipt(self):
        receipt = NativeProofTests.generation_fixture(self)
        never, bang = C040_GENERATION_SELECTORS
        variants = {
            "missing-both": (),
            "missing-never": (bang,),
            "missing-bang": (never,),
            "reordered": (bang, never),
            "duplicate": (never, never),
            "replacement": (never, "test_c0_never_frontend.NeverFrontendTests.test_bad_return_annotations"),
        }
        for label, pair in variants.items():
            selectors = (*self.OLD_SELECTORS[:7], *pair, C041_SIGNATURE_SELECTOR, C042_ACCESS_SELECTOR, IR_PROJECTION_SELECTOR,
                         LOCAL_BUFFER_SELECTOR,
                         *self.OLD_SELECTORS[7:])
            ShiftProofTests.rewrite_generation_inventory(self, receipt, selectors)
            self.observe(label, receipt)
            # Isolate the reviewed names even when the source and both transcripts agree.
            with self.subTest(variant=label), mock.patch.object(self.mcp, "_c031_inputs", return_value=self.before):
                with self.assertRaisesRegex(ValueError, "invalid reviewed oracle set"):
                    self.mcp._c031_validate(self.receipt_path.parent.parent, self.before)

    def test_never_required_input_cannot_disappear_from_dynamic_catalog(self):
        self.c031_probe_fixture()
        before = self.mcp._c031_inputs()
        for relative in ("tests/bootstrap/test_c0_never_frontend.py", "tests/bootstrap/test_c0_never.py",
                         "tests/bootstrap/test_c0_signatures.py", "tests/bootstrap/test_c0_byte_access.py",
                         "tests/bootstrap/test_c0_lowering.py", "bootstrap/compiler/c0/inspect_ir.nql",
                         "tests/bootstrap/test_c0_local_buffers.py",
                         "examples/canonical/ready.nql", "examples/canonical/hex_byte.nql"):
            self.assertIn(relative, before)
            file = self.root / relative
            original = file.read_bytes()
            file.unlink()
            with self.subTest(missing=relative), self.assertRaises((OSError, ValueError)):
                self.mcp._c031_inputs()
            file.write_bytes(original)

    def test_never_cached_proof_invalidates_changed_suite_identities(self):
        self.c031_probe_fixture()
        for relative in ("tests/bootstrap/test_c0_never_frontend.py", "tests/bootstrap/test_c0_never.py",
                         "tests/bootstrap/test_c0_signatures.py", "tests/bootstrap/test_c0_byte_access.py",
                         "tests/bootstrap/test_c0_lowering.py", "bootstrap/compiler/c0/inspect_ir.nql",
                         "tests/bootstrap/test_c0_local_buffers.py",
                         "examples/canonical/ready.nql", "examples/canonical/hex_byte.nql"):
            path = self.root / relative
            original = path.read_bytes()
            with self.subTest(changed=relative), self.mcp._c031_scope():
                accepted, _ = self.probe()
                self.assertTrue(accepted["ok"], accepted.get("blocker"))
                path.write_bytes(original + b"\n")
                rejected = self.mcp.run_c0_backend_probe()
                self.assertFalse(rejected["ok"])
                for flag in self.FLAGS:
                    self.assertIs(rejected.get(flag), False)
                self.assertIn("identity changed", rejected["blocker"])
            path.write_bytes(original)

    def test_never_generation_rejects_summary_only_partial_or_forged_metadata(self):
        import copy
        receipt = NativeProofTests.generation_fixture(self)
        self.mcp._c031_validate(self.receipt_path.parent.parent, self.before)
        stage = next(s for s in receipt["stages"] if s["label"] == "B-named-oracles")
        stream = pathlib.Path(stage["prefix"] + ".stderr")
        original = stream.read_bytes()
        for forged in (b"0001.000", b"1.00", b"1.0001"):
            with self.subTest(duration=forged), self.assertRaises(ValueError):
                self.mcp._c040_unittest_output(original.replace(b"1.000s", forged + b"s"), self.SELECTORS)
        self.mcp._c040_unittest_output(original, self.SELECTORS, elapsed=0.9995)
        with self.assertRaises(ValueError):
            self.mcp._c040_unittest_output(original, self.SELECTORS, elapsed=0.9994)
        for variant in ("duration", "duplicate-summary", "fakePASS", "partialresults", "staleidentity",
                        "A-substitute", "wrong-generation",
                        "false-int-status", "false-int-timeout", "missing-C", "extra-component"):
            changed = copy.deepcopy(receipt)
            if variant in ("duration", "duplicate-summary", "fakePASS", "partialresults"):
                if variant == "duplicate-summary":
                    payload = original + original[original.index(b"\n" + b"-" * 70):]
                elif variant == "duration":
                    payload = original.replace(b" in 1.000s", b" in 1201.000s")
                    self.assertNotEqual(payload, original)
                elif variant == "fakePASS":
                    payload = f"\nRan {len(self.SELECTORS)} tests in 1.000s\n\nOK\n".encode()
                else:
                    payload = original.split(b"\n", 1)[1]
                stream.write_bytes(payload)
                next(s for s in changed["stages"] if s["label"] == "B-named-oracles")["stderr"] = self.mcp._c031_fingerprint(stream)
            elif variant == "staleidentity":
                changed["oracles"][0]["components"]["backend"]["sha256"] = "0" * 64
            elif variant in ("A-substitute", "wrong-generation"):
                component = changed["oracles"][0]["components"]["backend"]
                component["path"] = str(pathlib.Path(component["path"]).with_name(
                    "A1-backend" if variant == "A-substitute" else "C-backend"))
                changed["oracles"][0]["environment"]["C0_BACKEND"] = component["path"]
            elif variant == "false-int-status":
                changed["oracles"][0]["returncode"] = False
            elif variant == "false-int-timeout":
                changed["oracles"][0]["timed_out"] = 0
            elif variant == "missing-C":
                changed["oracles"].pop()
            elif variant == "extra-component":
                changed["oracles"][0]["components"]["emitter"] = {}
            self.receipt_path.write_text(json.dumps(changed))
            self.observe(variant, changed)
            with self.subTest(variant=variant), self.assertRaises(ValueError):
                self.mcp._c031_validate(self.receipt_path.parent.parent, self.before)
            stream.write_bytes(original)

    def test_never_shell_runs_both_suites_and_preserves_each_failure(self):
        directory = self.root / "never-gate-bin"
        directory.mkdir()
        interpreter = directory / "python3"
        interpreter.write_text("#!/bin/sh\nfor arg do\n case \"$arg\" in *.py)\n"
                               "  printf '%s\\n' \"$arg\" >> \"$MCP_NEVER_COMMANDS\"\n"
                               "  [ \"${arg##*/}\" != \"$MCP_NEVER_FAILURE\" ] || exit 73;;\n esac\ndone\n")
        interpreter.chmod(0o755)
        commands = self.root / "never-gate-commands"
        expected = ["test_c0_capacity_frontend.py", "test_c0_capacity_backend.py", "test_c0_compiler_profile.py",
                    "test_c0_shifts.py", "test_c0_remainder.py", "test_c0_static_bytes_frontend.py",
                    "test_c0_static_bytes.py", "test_c0_never_frontend.py", "test_c0_never.py",
                    "test_c0_signatures.py", "test_c0_byte_access.py", "test_c0_lowering.py", "test_c0_local_buffers.py", "test_c0_component_generations.py"]
        for failure in ("none", "test_c0_never_frontend.py", "test_c0_never.py",
                        "test_c0_signatures.py", "test_c0_byte_access.py", "test_c0_lowering.py", "test_c0_local_buffers.py"):
            commands.write_text("")
            env = dict(os.environ, ROOT_DIR=str(REPO_ROOT), PATH=str(directory) + os.pathsep + os.environ.get("PATH", ""),
                       MCP_NEVER_COMMANDS=str(commands), MCP_NEVER_FAILURE=failure)
            env.pop("TMP_DIR", None)
            result = subprocess.run(["bash", str(REPO_ROOT / "tests/bootstrap/c0_capacity.sh")], cwd=self.root,
                                    env=env, capture_output=True, timeout=10)
            self.assertEqual(result.returncode, 0 if failure == "none" else 73, result.stderr)
            self.assertEqual([pathlib.Path(p).name for p in commands.read_text().splitlines()],
                             expected if failure == "none" else expected[:expected.index(failure) + 1])
            self.assertEqual(result.stdout.count(b"PASS c0-never-bang\n"), int(failure in (
                "none", "test_c0_signatures.py", "test_c0_byte_access.py", "test_c0_lowering.py", "test_c0_local_buffers.py")))
            self.assertEqual(result.stdout.count(b"PASS c0-signatures\n"),
                             int(failure in ("none", "test_c0_byte_access.py", "test_c0_lowering.py", "test_c0_local_buffers.py")))
            self.assertEqual(result.stdout.count(b"PASS c0-byte-access\n"),
                             int(failure in ("none", "test_c0_lowering.py", "test_c0_local_buffers.py")))
            self.assertEqual(result.stdout.count(b"PASS c0-lowering\n"),
                             int(failure in ("none", "test_c0_local_buffers.py")))
            self.assertEqual(result.stdout.count(b"PASS c0-local-buffers\n"), int(failure == "none"))
            self.assertEqual(result.stdout.count(b"PASS c0-component-generations\n"), int(failure == "none"))


if __name__ == "__main__":
    unittest.main()
