#!/usr/bin/env bash
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
python3 -B -W error::ResourceWarning "$ROOT_DIR/tests/bootstrap/test_c0_proof_integration.py" -v
printf 'PASS bootstrap-generation-proof\n'
python3 -B -W error::ResourceWarning "$ROOT_DIR/tests/bootstrap/test_run_native_evidence.py" -v
python3 -B -W error::ResourceWarning "$ROOT_DIR/tests/bootstrap/test_materializer_outputs.py" MaterializerOutputTests -v
printf 'PASS bootstrap-output-protection\n'
python3 -B -W error::ResourceWarning "$ROOT_DIR/tests/bootstrap/test_elf_inspection.py" -v
printf 'PASS bootstrap-elf-inspection\n'
printf 'PASS native-invocation-evidence\n'
ROOT_DIR="$ROOT_DIR" "$ROOT_DIR/tests/shared/run_suite.sh" \
    "$ROOT_DIR/tests/bootstrap/machine_foundation.sh"
ROOT_DIR="$ROOT_DIR" "$ROOT_DIR/tests/shared/run_suite.sh" \
    "$ROOT_DIR/tests/bootstrap/stage0.sh"
ROOT_DIR="$ROOT_DIR" "$ROOT_DIR/tests/shared/run_suite.sh" \
    "$ROOT_DIR/tests/bootstrap/bootstrap_compiler_b0.sh"
ROOT_DIR="$ROOT_DIR" "$ROOT_DIR/tests/shared/run_suite.sh" \
    "$ROOT_DIR/tests/bootstrap/core_compiler_c0.sh"
ROOT_DIR="$ROOT_DIR" "$ROOT_DIR/tests/shared/run_suite.sh" \
    "$ROOT_DIR/tests/bootstrap/c0_source_byte_tokenizer.sh"
ROOT_DIR="$ROOT_DIR" "$ROOT_DIR/tests/shared/run_suite.sh" \
    "$ROOT_DIR/tests/bootstrap/c0_source_token_parser.sh"
ROOT_DIR="$ROOT_DIR" "$ROOT_DIR/tests/shared/run_suite.sh" \
    "$ROOT_DIR/tests/bootstrap/c0_frontend.sh"
ROOT_DIR="$ROOT_DIR" "$ROOT_DIR/tests/shared/run_suite.sh" \
    "$ROOT_DIR/tests/bootstrap/c0_backend.sh"
ROOT_DIR="$ROOT_DIR" "$ROOT_DIR/tests/shared/run_suite.sh" \
    "$ROOT_DIR/tests/bootstrap/c0_capacity.sh"
python3 -B -W error::ResourceWarning "$ROOT_DIR/tests/bootstrap/test_c0_capacity_pipeline.py" \
    CapacityPipelineTests.test_transport_is_bounded_before_frontend_for_both_profiles \
    CapacityPipelineTests.test_short_sources_retain_frontend_diagnostics \
    CapacityPipelineTests.test_copy_failure_after_all_bytes_does_not_run_frontend \
    CapacityPipelineTests.test_raw_source_cannot_select_an_internal_profile -v
printf 'PASS c0-source-transport\n'
python3 -B -W error::ResourceWarning "$ROOT_DIR/tests/security/test_compiler_differential.py" -v
printf 'PASS c0-differential\n'
