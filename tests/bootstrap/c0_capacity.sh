#!/usr/bin/env bash
set -euo pipefail

source "${ROOT_DIR:-$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)}/tests/shared/lib.sh"
export PYTHONDONTWRITEBYTECODE=1

python3 -B -W error::ResourceWarning "$ROOT_DIR/tests/bootstrap/test_c0_capacity_frontend.py" -v
python3 -B -W error::ResourceWarning "$ROOT_DIR/tests/bootstrap/test_c0_capacity_backend.py" -v
python3 -B -W error::ResourceWarning "$ROOT_DIR/tests/bootstrap/test_c0_compiler_profile.py" -v
python3 -B -W error::ResourceWarning "$ROOT_DIR/tests/bootstrap/test_c0_shifts.py" -v
printf 'PASS c0-shifts\n'
python3 -B -W error::ResourceWarning "$ROOT_DIR/tests/bootstrap/test_c0_remainder.py" -v
printf 'PASS c0-remainder\n'
python3 -B -W error::ResourceWarning "$ROOT_DIR/tests/bootstrap/test_c0_static_bytes_frontend.py" -v
python3 -B -W error::ResourceWarning "$ROOT_DIR/tests/bootstrap/test_c0_static_bytes.py" -v
printf 'PASS c0-static-bytes\n'
python3 -B -W error::ResourceWarning "$ROOT_DIR/tests/bootstrap/test_c0_never_frontend.py" -v
python3 -B -W error::ResourceWarning "$ROOT_DIR/tests/bootstrap/test_c0_never.py" -v
printf 'PASS c0-never-bang\n'
python3 -B -W error::ResourceWarning "$ROOT_DIR/tests/bootstrap/test_c0_signatures.py" -v
printf 'PASS c0-signatures\n'
python3 -B -W error::ResourceWarning "$ROOT_DIR/tests/bootstrap/test_c0_byte_access.py" -v
printf 'PASS c0-byte-access\n'
python3 -B -W error::ResourceWarning "$ROOT_DIR/tests/bootstrap/test_c0_lowering.py" -v
printf 'PASS c0-lowering\n'
python3 -B -W error::ResourceWarning "$ROOT_DIR/tests/bootstrap/test_c0_local_buffers.py" -v
printf 'PASS c0-local-buffers\n'
printf 'PASS c0-capacity\n'

python3 -B -W error::ResourceWarning "$ROOT_DIR/tests/bootstrap/test_c0_component_generations.py" -v
printf 'PASS c0-component-generations\n'
