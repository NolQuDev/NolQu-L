#!/usr/bin/env bash
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
ROOT_DIR="$(cd "$SCRIPT_DIR/../../../.." && pwd)"
supervised=0
fail() {
    if [[ "$supervised" == 1 ]]; then
        deliver printf 'c0-source: error: %s\n' "$1" >&2 || exit 74
    else
        printf 'c0-source: error: %s\n' "$1" >&2
    fi
    exit 1
}
profile=0
if [[ "${1:-}" == --compiler-profile ]]; then
    profile=1
    shift
fi
inspect=0
label=""
case "${1:-}" in
    --dump-ast)
        label=AST
        reader_name=inspect_ast.nql
        reader_source=9bf3b3eb4a6d14e8a6033822c70068bea31861c48d2d05091d48ecd1b62ff92c
        reader_image=1f0baaa0d228f4955bb6931cbb7fa492b5197ef368c0f9744494181b7c6f97d7
        ;;
    --dump-ir)
        label=IR
        reader_name=inspect_ir.nql
        reader_source=45d686c0c866cf06c214ebd25c2c295343ddb178e4c9bad74b2a1f8f1c06607f
        reader_image=ad155848d3130fceed1e1f909479fa617456d04d53a130d945fb7427631c7e5b
        ;;
esac
if [[ -n "$label" ]]; then
    inspect=1
    inspector="$SCRIPT_DIR/../$reader_name"
    shift
fi
[[ $# == "$((2 - inspect))" && "$1" != --* && "${2:-}" != --* ]] || \
    fail 'usage: compile-source.sh [--compiler-profile] <input.nql> <output> | [--compiler-profile] (--dump-ast|--dump-ir) <input.nql>'
input="$1"
output="${2:-}"
[[ "$input" == *.nql ]] || fail "input '$input' is not a NolQu-L .nql file"
[[ -f "$input" && -r "$input" ]] || fail "cannot read source '$input'"
protected_paths=("$input" "$0" "$SCRIPT_DIR/compile-source.sh" "$ROOT_DIR/bootstrap/manifest.tsv"
                 "$SCRIPT_DIR"/c0-{frontend,backend}.{seed,sha256}
                 "$SCRIPT_DIR"/../{frontend,backend,inspect_ast,inspect_ir}.nql)
check_output() {
    local protected resolved protected_resolved
    [[ ! -d "$output" ]] || fail "output '$output' is a directory"
    resolved="$(readlink -m -- "$output")" || fail "cannot resolve '$output'"
    for protected in "${protected_paths[@]}"; do
        protected_resolved="$(readlink -m -- "$protected")" || fail "cannot resolve '$protected'"
        [[ ! "$output" -ef "$protected" && "$resolved" != "$protected_resolved" ]] || \
            fail "output would replace '$protected'"
    done
}
if [[ "$inspect" == 0 ]]; then
    output_dir="$(dirname -- "$output")"
    [[ -d "$output_dir" ]] || fail "output directory '$output_dir' does not exist"
    check_output
fi

for component in frontend backend; do
    seed="$SCRIPT_DIR/c0-$component.seed"
    manifest="$SCRIPT_DIR/c0-$component.sha256"
    [[ -x "$seed" && -f "$manifest" ]] || fail "missing $component seed or manifest"
    read -r expected name < "$manifest" || fail "cannot read '$manifest'"
    [[ "$expected" =~ ^[0-9a-f]{64}$ && "$name" == "c0-$component.seed" ]] || fail "invalid manifest '$manifest'"
    actual="$(sha256sum < "$seed")" || fail "cannot hash '$seed'"
    [[ "${actual%% *}" == "$expected" ]] || fail "$component seed hash mismatch"
done
runner=()
if [[ "$(uname -m)" != x86_64 ]]; then
    command -v qemu-x86_64 >/dev/null 2>&1 || fail 'install qemu-x86_64 on this host'
    runner=(qemu-x86_64)
fi

work=""
temp=""
active=""
relay=""
copy_failed=0
registering=0
signal_status=0
# Each asynchronous command owns its process group, including runner children.
set -m
on_signal() {
    [[ "$signal_status" != 0 ]] || signal_status="$1"
    [[ "$registering" == 1 ]] || exit "$signal_status"
}
cleanup() {
    local status=$? IFS=$'\n'
    local -a notes=()
    trap - EXIT
    trap '' HUP INT TERM
    set +e
    set +m
    if [[ -n "$relay" ]]; then
        # The terminal relay shares our group. Never target that group.
        kill -KILL "$relay" 2>/dev/null
        wait "$relay" 2>/dev/null
    fi
    if [[ -n "$active" ]]; then
        kill -KILL -- "-$active" 2>/dev/null
        wait "$active" 2>/dev/null
    fi
    if [[ "$copy_failed" == 1 ]]; then
        notes+=("c0-source: error: cannot copy inspection output")
    fi
    if [[ -n "$temp" ]] && ! rm -f -- "$temp" 2>/dev/null; then
        notes+=("c0-source: error: cannot remove candidate '$temp'")
    fi
    if [[ -n "$work" && -d "$work" ]]; then
        if ! rm -f -- "$work/module.nqaf" "$work/source.nqsc" 2>/dev/null; then
            notes+=("c0-source: error: cannot remove '$work/module.nqaf' or '$work/source.nqsc'")
        fi
        if [[ "$inspect" == 1 ]] && ! rm -f -- "$work/reader.err" 2>/dev/null; then
            notes+=("c0-source: error: cannot remove '$work/reader.err'")
        fi
        if ! rmdir -- "$work" 2>/dev/null; then
            notes+=("c0-source: error: cannot remove workspace '$work'")
        fi
    fi
    if ((${#notes[@]})); then
        # Cancellation must finish even with no reader on stderr.
        timeout --foreground -s KILL 1 cat >&2 2>/dev/null <<< "${notes[*]}" || :
        [[ "$status" != 0 ]] || status=1
    fi
    exit "$status"
}
deliver() {
    local status=0
    # Keep one interruptible wait in the invoking process group. The
    # formatter is a shell function. The file copy execs a single tool.
    set +m
    trap - TTOU
    registering=1
    if [[ "$1" == copy ]]; then
        command cat -- "$scratch" 2>/dev/null &
    else
        "$@" &
    fi
    relay=$!
    registering=0
    [[ "$signal_status" == 0 ]] || exit "$signal_status"
    wait "$relay" || status=74
    relay=""
    set -m
    return "$status"
}
run_owned() { run_stage 0 "$@"; }
run_reader_stage() { run_stage 1 "$@"; }
run_stage() {
    local reader_stage="$1" status=0 capture=0
    shift
    registering=1
    # Redirect only the child. Cancellation can run cleanup from wait,
    # and any cleanup failure must still reach the original caller.
    if [[ "$reader_stage" == 1 || ( "$inspect" == 1 && -t 2 ) ]]; then
        capture=1
        "$@" <&0 2> "$work/reader.err" &
    else
        "$@" <&0 &
    fi
    active=$!
    registering=0
    [[ "$signal_status" == 0 ]] || exit "$signal_status"
    wait "$active" || status=$?
    # A failed runner may leave descendants after its direct child has exited.
    kill -KILL -- "-$active" 2>/dev/null || :
    registering=1
    active=""
    registering=0
    [[ "$signal_status" == 0 ]] || exit "$signal_status"
    if [[ "$capture" == 1 ]]; then
        [[ -f "$work/reader.err" && -r "$work/reader.err" && ! -L "$work/reader.err" ]] || return 74
        if [[ -s "$work/reader.err" ]]; then
            deliver reader_diagnostics "$reader_stage" || return 74
        fi
    fi
    return "$status"
}
reader_diagnostics() {
    local reader_stage="$1"
    local LC_ALL=C line left
    # Bash read returns 1 for both EOF and I/O errors and can retain a
    # stale line. Only accept a short final line that exhausts the file.
    [[ -f "$work/reader.err" ]] || return 74
    left="$(stat -Lc %s -- "$work/reader.err" 2>/dev/null)" || return 74
    while ((left > 0)); do
        line=""
        if IFS= read -r line; then
            left=$((left - 1))
        elif [[ ${#line} -ne "$left" ]]; then
            return 74
        fi
        left=$((left - ${#line}))
        ((left >= 0)) || return 74
        if [[ "$reader_stage" == 1 && "$line" == input:* ]]; then
            line="$reader_name:${line#input:}"
        fi
        printf '%s\n' "$line" >&2 || return 74
    done < "$work/reader.err" || return 74
}
trap cleanup EXIT
trap 'on_signal 129' HUP
trap 'on_signal 130' INT
trap 'on_signal 143' TERM
supervised=1
# Defer signals until newly allocated paths have been registered for cleanup.
registering=1
work="$(mktemp -d -- "${TMPDIR:-/tmp}/c0-source.XXXXXX")" || fail 'cannot create temporary workspace'
if [[ "$inspect" == 1 ]]; then
    temp="$work/inspect"
else
    temp="$(mktemp -- "$output_dir/.c0-source.XXXXXX")" || fail 'cannot create temporary executable'
fi
registering=0
[[ "$signal_status" == 0 ]] || exit "$signal_status"
# Snapshot a single bounded prefix. Keep one extra source byte so the
# frontend still reports C0P-002 instead of accepting truncated input.
source_path="$work/source.nqsc"
if [[ "$profile" == 1 ]]; then
    printf 'NQSC\001\001\000\000\000\000\000\000\000\000\000\000' > "$source_path" || exit $?
else
    : > "$source_path" || exit 74
fi
run_owned head -c 262145 -- "$input" >> "$source_path" || {
    copy_status=$?
    # A plain input previously went directly to the frontend, which reports
    # I/O faults as 74. Explicit framing already used a host copy (exit 1).
    if [[ "$profile" == 0 && "$copy_status" == 1 ]]; then exit 74; fi
    exit "$copy_status"
}
if [[ "$label" == IR ]]; then
    # Only the driver selects the private projection. The source remains
    # subject to the same frontend, profile limits and framing checks.
    printf 'NQIV' > "$work/module.nqaf" || exit 74
    run_owned "${runner[@]}" "$SCRIPT_DIR/c0-frontend.seed" < "$source_path" >> "$work/module.nqaf" || exit $?
else
    run_owned "${runner[@]}" "$SCRIPT_DIR/c0-frontend.seed" < "$source_path" > "$work/module.nqaf" || exit $?
fi
# A valid source has at least four bytes. Check the same private bytes
# consumed by the frontend, after it has diagnosed short or malformed input.
# Its internal NQSC framing must never select a profile for a plain .nql.
if [[ "$profile" == 0 ]]; then
    IFS= LC_ALL=C read -r -n 4 -d '' prefix < "$source_path" || fail 'cannot read source prefix'
    [[ "$prefix" != NQSC ]] || fail 'remove the internal NQSC header and use --compiler-profile'
fi
if [[ "$inspect" == 1 ]]; then
    # AST retains the checked frontend stream. IR retains only the
    # validated backend projection. Neither path saves the user's ELF.
    if [[ "$label" == IR ]]; then
        view="$source_path"
        scratch="$work/module.nqaf"
        run_owned "${runner[@]}" "$SCRIPT_DIR/c0-backend.seed" < "$scratch" > "$view" || exit $?
    else
        view="$work/module.nqaf"
        scratch="$source_path"
        run_owned "${runner[@]}" "$SCRIPT_DIR/c0-backend.seed" < "$view" > /dev/null || exit $?
    fi

    # Build the selected reader with this same pair. Updating either pin
    # requires review and reproduction with the matching Core generations.
    [[ -f "$inspector" && ! -L "$inspector" ]] || fail "missing $label reader source"
    actual="$(sha256sum 2>/dev/null < "$inspector")" || fail "cannot hash $label reader source"
    [[ "${actual%% *}" == "$reader_source" ]] || fail "$label reader source hash mismatch"
    run_reader_stage "${runner[@]}" "$SCRIPT_DIR/c0-frontend.seed" < "$inspector" > "$scratch" || exit $?
    run_reader_stage "${runner[@]}" "$SCRIPT_DIR/c0-backend.seed" < "$scratch" > "$temp" || exit $?
    actual="$(sha256sum 2>/dev/null < "$temp")" || fail "cannot hash $label reader executable"
    [[ "${actual%% *}" == "$reader_image" ]] || fail "$label reader executable hash mismatch"
    run_owned chmod 0700 "$temp" || fail "cannot mark $label reader executable"
    if [[ -t 1 ]]; then
        # The reader has a separate process group for cancellation. Relay
        # terminal output from the original job and respect its TOSTOP policy.
        run_reader_stage "${runner[@]}" "$temp" < "$view" > "$scratch" || exit $?
        if ! deliver copy; then
            copy_failed=1
            exit 74
        fi
    else
        run_reader_stage "${runner[@]}" "$temp" < "$view" || exit $?
    fi
    exit 0
fi
run_owned "${runner[@]}" "$SCRIPT_DIR/c0-backend.seed" < "$work/module.nqaf" > "$temp" || exit $?
run_owned chmod 0755 "$temp" || fail 'cannot mark output executable'
run_owned rm -f -- "$work/module.nqaf" "$work/source.nqsc" || fail "cannot remove intermediates in '$work'"
run_owned rmdir -- "$work" || fail "cannot remove workspace '$work'"
work=""
check_output
run_owned mv -fT -- "$temp" "$output" || fail "cannot publish '$output'"
temp=""
