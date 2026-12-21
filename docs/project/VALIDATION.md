# Development validation status

Current development version is `1.0.0-alpha.2` on channel `dev`.
[Alpha 2 release scope](../releases/1.0.0-alpha.2.md).
[The first Alpha prerelease](https://github.com/NolQuDev/NolQu-L/releases/tag/v1.0.0-alpha.1)
was published on 2026-10-29 from
`26ad9b80b5a3164a20854ce3e3798642fba3f15e`. This does not promote Stable,
Full Compiler, formal self-hosting or whole-language security qualification.

## Stream helpers and code cursors

For each fresh component pair run the stream and EOF selector. It
locates the helpers through the ELF program headers, checks the three
active instruction templates and verifies that static byte access
alone leaves the region zero. Require all sixteen relative targets,
the three fault stubs and the existing descriptor and range behavior.
Also check both cursor ceilings in the lowering suite and the suppressed
load after a non-returning initializer in both generated pairs.

To reproduce a change in source capacity, compile both component sources
with the explicit compiler profile. Read source length, row count,
root ID and token count as four little-endian u32 values at NQAF/5
offset 8. Check that the source length matches the input without the
profile header and that the root equals the row count. Rebuild the
backend seed from B0 and compare emitted programs on both layouts.

Run the extra host suites separately from the generation selectors
and the smaller transport subset in the bootstrap gate.

```sh
python3 -B tests/bootstrap/test_c0_runtime_io.py RuntimeTests -v
python3 -B tests/bootstrap/test_c0_capacity_pipeline.py -v
```

Require `test_bad_ranges` in the first command. In the second, run
each signal and stage combination with its own installation, processes
and temporary paths. Check child termination, output identity and absence
of residue before teardown. Verify cleanup before marker publication
and after wrapper exit, including a worker in a separate process group.
Check Linux procfs and operational Python pidfd support before starting
an intentional orphan. Never use a marker PID to select a signal target.
Wait for direct children. Check observed session workers for termination
before moving on. The adopting parent reaps orphaned grandchildren.
Report unverified cleanup of identified workers even if other workers
exit normally. Keep failed transcripts separate from successful runs.

## Internal AST layout check

Run `test_legacy_record_fields_and_reserved_bytes` in the
[capacity backend suite](../../tests/bootstrap/test_c0_capacity_backend.py).
Expect 25 capacity and five storage tests. Check the quiet summary in
`c0_backend` and the ordered identities in `c0_capacity`. A 29-test
transcript predates this check and cannot qualify this revision.
Compare the five fields of every projected IR row against the original
16-byte records for versions 1 through 4. Include a direct packet at both
legacy storage limits. For each reserved byte in the first, middle and
last rows, require a located C0B-002 error and empty output on both paths.
The legacy parity test also compares executables to the frozen predecessor.
Repeat the wide boundary, component and CLI checks with the same inputs.

## C0.43 local buffer qualification

Run the [local buffer suite](../../tests/bootstrap/test_c0_local_buffers.py)
directly and through `tests/bootstrap/c0_capacity.sh`. Require all eight
named methods, then `PASS c0-local-buffers` between `PASS c0-lowering`
and `PASS c0-capacity`. Check the source identities of the test, gate,
generation runner and [hex formatter](../../examples/canonical/hex_byte.nql).
Keep all 53 previous selectors in order. Insert the buffer contract after
lowering and run all 54 with each fresh B and C pair. Each must run
the formatter and the owner, size, full-width load and index tests in
both profiles. A missing or changed input invalidates the cached result.
Metadata alone leaves `local_buffers_verified` false.

Check nested bindings, disjoint recursion, loop reinitialization,
side-effect order, bounds faults and failed diagnostics, including
mapped arena cleanup. Reject truncated digit runs and invalid owner links
before emitting either ELF or IR. Check the current compiler sources
against the limits below. Verify the CLI with both inspections and
retain older user-defined functions with the four names.

## Core IR projection qualification

Run the four [lowering tests](../../tests/bootstrap/test_c0_lowering.py)
after the byte access suite. Require the complete verbose transcript
and one `PASS c0-lowering` before reporting capacity success. Check the
identities of the suite, reader source, generation runner, gate and
both example inputs (`native_cat.nql` and `ready.nql`). Changing or
removing either example invalidates a cached result. Keep
all 52 previous selectors in order and insert the lowering contract after
byte access. Require this 53-selector subsequence in both fresh pairs. Each pair
rebuilds the reader and checks the image digest, both profiles, shadowed
calls, bottom, fused negation and actual x86_64 load offsets.

The `ir_projection_verified` flag covers this bounded probe. Metadata
alone leaves it false. Run the independent CLI and fresh SDK tests for
driver behavior, output protection and reader failures. The view does
not qualify a public IR format, a general optimizer or self-hosting.

## C0.42 byte access qualification

Run the eight [byte access tests](../../tests/bootstrap/test_c0_byte_access.py)
after the signature suite and before the capacity success marker. Require
one `PASS c0-byte-access` after the suite succeeds. Check the source
digest of the suite as well as the producer and shell gate. Both B and C
must retain the 52-selector byte access sequence within the current
inventory, with the access contract immediately after the signature
contract. Preserve all lifecycle requirements below. Metadata leaves `byte_access_verified` false.

Check both profiles of the [option parser](../../examples/canonical/ready.nql).
Exercise no arguments, a match, an empty argument, prefix and case mismatches,
extra arguments and the 4095/4096 boundary. Cover zero and high bytes, wrong
types even in dead code, shadowing, malformed /15 records, older wire versions,
the bounds trap and failure to write that diagnostic. Verify machine slots,
the unsigned comparison, zero extension and mapped-arena cleanup. Locate
syscalls through the executable ELF segments for either file layout.
Observe a single release after a bounds fault and after a failed diagnostic.
Test unannotated return flow, divergent arguments, stale identifier spans
and a shadowed /14 call relabeled as /15. Test stale call offsets in
quoted bytes and both line comment forms. The fresh indexed call must
still report C0R-012 on the empty input.

## C0.41 typed signature qualification

Run the [signature suite](../../tests/bootstrap/test_c0_signatures.py) for
both memory profiles. Its 14 methods include an independently assembled
wire, malformed declarations, six argument positions, shadowing, recursion,
observable divergence, static descriptor lifetime and lexical permissions.
Run the [label program](../../examples/canonical/label.nql) with the public
driver and check rejection of an integer passed as the second argument.

Require all previous gates plus the new suite. Each actual B and C pair
must pass 51 named tests in order. Insert the signature contract after
the bang boundary test. Each verbose report must contain all selected
successes and one final summary. Verify the identities of producer, shell
gate and signature suite. Bind stdout, stderr, the supervisor's own stderr
and lifecycle JSON to their archived bytes. Read the five lifecycle fields
from one regular file of at most 4 KiB. Require a genuine integer exit code,
four booleans, exact field names and agreement with the command result.
Reject missing files, symlinks, duplicate fields and incomplete records.

The host writes a pending probe receipt before each gate. A `pending_gate`
names the gate about to run. Recalculate the remaining budget after writing
it, and reject expiry on return from each gate and before final publication.
If a gate is interrupted before returning a result, keep its pending name
and attempt to archive each available stream independently. A missing or
oversized lifecycle file blocks acceptance even when sibling diagnostics
survive. The receipt lists failures under `gate_archive_errors`.

Neither a pending snapshot nor the one before temporary cleanup grants
verification. After cleanup recheck inputs, retained output and machine
artifacts. After writing, closing and hashing the staged receipt, sample
the monotonic clock again immediately before atomic replacement. Expiry
prevents the commit. The replacement itself commits the result on disk.
The budget cannot bound scheduling or filesystem latency inside that call.
An interruption just after replacement may leave the caller without
a successful in-memory result. When sharing proof in a request, check the final receipt
against the in-memory result and its original digest, then recheck the
archived bytes. An interruption can still prevent the host from recording
the exit status. The snapshots cannot identify a signal sender or guarantee
persistence across power loss.

Metadata alone leaves `typed_signatures_verified` false. Synthetic producer
and consumer controls cannot qualify a compiler. The 3,000-second aggregate
limit and the distinction between native and traced execution remain.

## C0.40 Bottom And Bang Qualification Contract

The [Core invariants](../../bootstrap/compiler/c0/NEVER.md#threat-model-and-required-evidence)
cover syntax, wire validation, source ownership, types, flow, result payloads,
permissions, the returning-target fault, generation evidence and literal
conditions (NB01–NB09). NB10–NB12 require full-width truth tests, correct
comparison predicates and agreement between the value saved on a short
circuit and the branch that skips the right operand.

The [ELF layout invariant E13](../../bootstrap/compiler/c0/ELF_LAYOUT.md)
also runs inside the named Never contract. Check the actual load addresses,
stack flags, positions of the last return and first runtime byte, static
output, all startup routes and error handling. The three boundary cases end
at offsets 65,367, 65,368 and 65,369 in each profile. The static payload
exceeds 64 KiB. The failed-output tests cover a read-only descriptor and a
file capped at one block. Check the public driver separately with
`test_compact_tail_write_failure_preserves_published_executable`.
Qualify both regenerated pairs.

The C0.40 baseline requires all 14 frontend and 18 backend tests and all earlier
gates. Each actual B and C pair must pass 50 named tests in order. These
include the previous 48 tests, the Never contract and the frontend bang
token boundary test. Missing or stale inputs, substituted pairs, omitted
selectors or partial success must leave the Never and bang flags false.
A previous qualified pair cannot qualify changed bytes.
The bootstrap runner also checks actual pair selection, complete named
transcripts, stable input identities, overlapping execution, independent
failure and timeout reporting, and cleanup after a failed second launch.

### Shared generation execution rules

Apply the full selector inventory of the candidate under test, including
every new generation contract. The counts above describe the C0.40 baseline.

Build A, B and C in sequence. Compare B with C and run the ordinary and
native corpora for A1, B and C before starting the two independent named
suites. Each suite uses its own process group, temporary workspace, machine
artifacts and exact generated pair. Both keep the same selector order and
1,200-second deadline measured from launch. One worker owns each session
from launch to final wait. A stalled launch does not block the other timer.
The worker checks for cancellation while draining the child's pipes. The
deadline cannot interrupt a blocked system call inside process creation.

The two named stages close the stage list in B then C order on success.
Workers use `DEVNULL` for standard input. The receipt must record empty
input. Both the recorded binary and the command must name the absolute
path to `python3` selected by the capacity gate from its working directory
and inherited `PATH`. The MCP gate anchors relative entries at the project
root. It skips unreachable paths containing `..` and normalizes reachable
ones to the same directory. It rejects a resolved directory that would
split into multiple search entries. Both supervisors retain the server's
interpreter path relative to its original working directory, including
the final symlink. The check establishes local launch consistency. It
does not authenticate the interpreter or the host.
Only the parent records results, in B then C order when both are available.
It validates completed runs even if the other launch or a workspace cleanup
failed. Cancellation prevents pending launches once observed. If termination
is required, the worker allows up to five seconds to drain pipes and another
five to reap the leader if needed. The receipt identifies incomplete cleanup.
The producer and consumer reject these failures, nonzero exits and timeouts.
The consumer also requires the recorded B and C workspaces to be distinct
siblings. A successful suite must report its 1,200-second limit and a positive
elapsed time below that limit. Every expected method must pass in order,
followed by a single successful summary. The suite duration may exceed the
parent's measurement by at most 0.5 ms for rounding to milliseconds. These
fields describe the run. Verifying a receipt is separate from observing live
processes.

The worker keeps the longest cumulative reading of each pipe, even if the
last attempt reports no data. After reaping a child with both pipes closed,
a nonblocking read recovers output buffered before a wait timeout. A cleanup
error still disqualifies the run. Each launched suite's available output goes
to the generation directory if storage permits. To retain
these files after a standalone run set `C031_WORK` to a private directory.
The managed probe keeps the generation receipt and outer gate streams after
cleanup. Individual raw transcripts in the temporary workspace disappear.
Hosts need room for both temporary workspaces while the suites overlap.
The aggregate component probe has a 3,000-second budget. The retained
Native C0.39 run took 2,178 seconds. The new suites and expanded B/C
header/oracle matrices require additional execution time. This host budget
retains every required check and existing per-command resource limit;
reaching the deadline still fails qualification.

### Capturing large generation images

Keep each executable, transcript and artifact independent. When a capture
starts with the ELF magic and occupies at least 4 MiB, the generation test
skips complete 64 KiB zero blocks. It sets the exact logical length and
reads the file back before recording the stage or artifact. A readback
failure disqualifies the run. Generation A checks that the output from
B0 is a regular file with one link and a size of 64 through 8388608
bytes before reading it. An independently saved artifact records the
same bytes.

On a stream error, try the other streams and retain the producer status,
expected hashes and failed stream names in `rejections` when space allows.
An incomplete capture cannot count as a stage. A timeout remains a timeout
if recording its output also fails. This also applies to the named B and C
suites. A launch error takes precedence over a subsequent identity error
or a sibling cancellation or timeout. A rejected transcript or unpublished
check cannot count as a passing check, even when its child exited
successfully. If a deadline coincides with a changed input or a failed
check publication, report the timeout. Include each failed check and its
publication error in the aggregate diagnostics. A failed receipt write
clears the in-memory verification flag before a retry. Receipt updates
replace the previous snapshot only after a complete write and close.
Ignore `.pending` files when judging a run. These workspaces have the
lifetimes described above.
An exclusive capture preserves any existing partial file until cleanup.
Temporary executables are removed even when `C031_WORK` retains transcripts.

Run `python3 -B -W error::ResourceWarning tests/bootstrap/test_c0_proof_integration.py -v`
to check byte equality, trailing holes, independent files, partial failures
and the generation producer controls. Allocated blocks depend on the
filesystem. Compare lengths and SHA-256 over the complete logical contents.
Budget for full sizes on filesystems without sparse allocation.

### Native Termux bundle history

Both snapshots below passed 15 checks on native ARM64 Termux using QEMU
for the x86_64 Linux target. Each run matched 48 defined programs per
runtime profile and detected both incorrect-result controls. These results
apply only to the listed bundle manifests. See the [verification steps](../releases/1.0.0-alpha.2.md#downloads-and-verification)
for a downloaded bundle.

| Source revision | SHA-256 of `manifest.json` |
| --- | --- |
| `6070b931ad5a759adbcc156d79236cb9a088a92a` | `586c6a271c317b14d506ade30a745c6a72cb913d6fe70063af9f45ed3487b9a3` |
| `4160219568561c36cb4d4150ada873cc03026fc4` | `206c81eb113226131e27200fd40a443a59d27db42cc7582eba1c8510fcf9b2ef` |

### Earlier C0.40 compile-time measurements

Six balanced Native/QEMU samples per version, after two warmups, retain identical
AST/ELF bytes on three unchanged C0.39 workloads. For the91,370-byte frontend
source, median supervised pipeline time changes2.545 ->2.676 seconds and waited
CPU2.248 ->2.378 seconds; median peak QEMU RSS changes17,192 ->17,010 KiB.
This is a measured compile-time cost, about5.8% CPU on that workload, with no
runtime speedup claim or invented release threshold. An earlier three-sample
run showed much wider wall-time variation and remains retained; its cause
has not been established. These finite measurements do not characterize every
workload or device.

## C0.39 Static Byte Qualification Contract

[STATIC_BYTES.md](../../bootstrap/compiler/c0/STATIC_BYTES.md) defines SB01..SB06:
independent literal/type/source validation, immutable RX payloads, exact output,
old-source byte parity and fail-closed generation evidence. The 17-method source
suite and 17-method backend suite are required alongside all older gates. Each
actual B/C pair must execute the complete ordered 48-method oracle inventory.
Missing, skipped, stale or substituted evidence leaves both static-byte and
finite-Core-type flags false. Metadata cannot qualify the feature.

The scoped genuine Native component proof passes 722 stages, 275 checks, 475
artifacts and six equal comparisons, with 52 generation inputs and 48 named
methods on each B/C pair. TracerPid is 0 before/after. Independent audits verify
2,641 raw artifact/stream files; their preserved bytes remain private. These
counts overlap scoped suites and are not a total of unique tests. The separate
host MCP suite passes 163 methods. Full Linux integration qualification remains
required through the existing eleven-gate workflow; these Native/Core results
do not substitute for it or qualify full Native MCP/real-hardlink support.

Three balanced measured samples per version, after warmup, retain identical
AST/ELF bytes on three unchanged C0.38 workloads. On the 86,212-byte frontend
source, Native/QEMU median supervised pipeline time changes 2.724 -> 2.820 s;
waited CPU changes 2.367 -> 2.501 s and peak QEMU RSS 16,916 -> 17,052 KiB. The added
verification has a measured cost; no speedup or release threshold is claimed.
Wall time includes the existing supervisor startup. The shared stream-runtime
size limitation is recorded in the static-byte contract.

Full Compiler, formal full-language self-hosting and Verified nqlc remain
unimplemented. Historical C032-SIGNAL-01 stays OPEN, with full Safety and broader
platform/security qualification incomplete. This experimental milestone changes
neither the public version/channel nor release/tag/Stable status.

## C0.38 Checked Signed Remainder Qualification Contract

[REMAINDER.md](../../bootstrap/compiler/c0/REMAINDER.md) defines RM01..RM06:
full-width dividend-signed results, checked quotient faults, eager effects,
independent NQAF/11 validation, unchanged successful earlier source bytes and
exact-pair proof binding. The fourteen-method scoped suite and named remainder
oracle on both actual B/C component pairs are required in addition to every
earlier gate. Wrong-result and missing-guard variants must be detected.

Metadata alone leaves `remainder_verified=false`. Missing, skipped, shortened
or renamed suites, stale source/seed/mode identities and changed ordered oracle
inventories cannot qualify this capability. Independent HIGH-risk review,
actual untraced Native evidence and full Linux gates remain required. This
section states requirements; qualification results must be recorded separately.
It does not close C032-SIGNAL-01 or promote Stable, full Safety, Full Compiler,
formal self-hosting or Verified `nqlc`.

## Host Runner Limit Contract

The host-only `BoundedRunner` validates its policy before creating an evidence
directory. `timeout` and `budget` must be finite positive builtin integers or
floats; booleans, NaN, infinities and unrepresentable time integers are rejected.
`output_limit` must be a positive builtin integer and `max_input` a nonnegative
builtin integer. Invalid policies raise a domain-specific `ValueError`; they
are not coerced, clamped or replaced with defaults. Zero permitted input and
fractional positive seconds remain supported.

The runner controls exercise invalid policy rejection without filesystem
effects, actual binary/status behavior under valid limits, and the existing
timeout, signal, cancellation, cleanup and retained-evidence paths. These are
host reliability checks, not a memory sandbox, canonical compiler change or
attribution of the historical `C032-SIGNAL-01`, which remains OPEN.

## C0.37 Checked Shift Qualification Contract

[SHIFTS.md](../../bootstrap/compiler/c0/SHIFTS.md) defines SH01..SH06: eager
full64-bit values, checked count0..63, signed right shift, independent /10
validation and prior-source byte compatibility. The18-method scoped shift
suite, actual B/C named shift oracle and exact source/permission inventories
are required on the matched pair. Deliberately incorrect shift/count variants
must fail independent assertions. Metadata alone cannot qualify shifts.
Fresh Native receipts, full Linux gates and independent HIGH-risk review are
required; earlier C0.36 counts below remain historical. This contract records
requirements, not unexecuted test results or a stable/security qualification.

## C0.36 Short-Circuit Qualification Contract

[SHORT_CIRCUIT.md](../../bootstrap/compiler/c0/SHORT_CIRCUIT.md) defines
normalized i64 truth, conditional RHS effects, static validation of both
operands, exact keyword migration, NQAF/9 dialect8, machine cost and
SC01..SC06. All earlier checks remain required. The new scoped logical suite,
its complete marker and an additional named actual B/C oracle are required
proof inputs; metadata-only reads retain `short_circuit_verified=false`.
Review, exact-source Linux CI and actual untraced Native proof must be reported
separately. Absent/skipped/truncated tests or stale identities fail closed.
No full-language Safety, Stable, Full Compiler or formal self-hosting promotion
is implied. Current capacity, ABI, version and historical open incidents remain.

An earlier C0.36 cohort passed all eleven Linux gates: 1,090 main PASS markers
retained all 1,089 baseline markers; 140 MCP methods passed. Its separate Native
probe completed in 1,681.0 seconds with TracerPid 0 at both ends. Review then
identified two proof gaps: a shortened test source could define its own suite
count, and logical assertions could themselves skip oracle checks. Those
successful runs remain execution evidence, not closure of the discovered gaps.
The corrected gate requires the exact sixteen-method inventory. The named B/C
oracle now uses independent checks, including selected output and `1 and 0`;
a deliberate always-skip AND mutation must fail in both profiles. The changed
proof inputs require fresh Linux and Native qualification before integration.

The component receipt records 722 stages, 275 checks, 475 artifacts and six
comparisons, with 45 ordered named methods on each B/C pair. Each qualification
must check all 2,641 recorded artifact/stream files and 48 source identities.
These parent counts do not count every inner temporary oracle image separately.

Five alternating samples on the retained 83,849-byte C0.35 frontend source show
Native backend median 1.443719 to 1.589191 seconds (+10.08%); its AST and ELF
remain byte-identical. Independent compiler review accepted this explicit
compile-time cost for the bounded validation/emission work. This is one measured
workload, with no runtime speedup or peak-memory claim.

A separate deterministic seed0xC036 campaign compares72 truth/effect cases
across two profiles and logical/explicit-if forms:72 raw streams and6 ELF
pairs match across PRoot and Native. Coverage is not measured; no exhaustive
fuzzing, applicable NolQu-L sanitizer or whole-language Safety claim is made.
The current scope stays experimental; historical C032-SIGNAL-01 remains OPEN.

## C0.35 Bitwise Qualification Contract

The experimental pair adds signed i64 `&`, `^`, `|` and unary `~` through
independent NQAF/8 validation. [BITWISE.md](../../bootstrap/compiler/c0/BITWISE.md)
defines precedence, eager effects, NEGATE-only minimum permission, machine cost,
threat boundaries and BW01..BW06 test mapping. Existing Alpha metadata, ABI,
bootstrap topology and capacity bounds remain unchanged.

Qualification requires all nine backend suites, including twelve bitwise
methods, and 44 ordered named oracles on each actual B/C pair. Missing bitwise
markers, truncated/skipped suites, omitted oracles or changed inputs fail
closed; metadata-only reads keep `bitwise_verified=false`. The finite integer
oracle uses seed `0xC035` and compares 82 full-width values per profile inside
generated programs. Independent raw-call packets and exact instruction
sequences supplement malformed-wire tests. Sixteen retained C0.34 unary
AST/ELF comparisons cover both profiles separately from older corpus hashes.

Complete exact-source Linux CI and actual untraced Native proof must be
reported separately. A passing compiler gate does not qualify the whole
language's Safety, Full Compiler, self-hosting or Stable. The historical
C032-SIGNAL-01 remains OPEN; historical retention is PARTIAL and denied Native
real-hardlink creation still limits the full Native MCP suite. This contract
adds no release or replacement of previously published artifacts.

## C0.34 Validation Scope

The experimental component pair adds checked prefix negation and NQAF/7. Its
semantics, independent literal ownership, threat boundaries, test mapping and
paired upgrade are in [UNARY_NEGATION.md](../../bootstrap/compiler/c0/UNARY_NEGATION.md).
All eleven scoped unary methods passed in PRoot and actual Native Termux; the
Native receipt reports TracerPid 0 at both ends. Independent review added 72
finite checks, including malformed wire, a 65536-node packet and slot limits,
without a concrete correctness finding. Separate B0 rebuilds in both execution
modes produced identical component bytes. These scoped results are complemented by the complete proof below.

The complete proof requires all eight backend suites, including eleven unary
methods, and 43 named oracles for each actual B/C component pair. Missing unary
markers, stale counts or omitted oracles fail closed. The old invalid `return -1`
fixture is now a positive unary case in both profiles; malformed `return -` stays
negative. Candidate wrong-code caused by confusing call arity with literal tags
was reproduced, repaired and covered before publication. Failed candidates and
streams remain private evidence. C0.33 is the retained baseline, not evidence
for the new source/pins. No release/version change or Stable promotion occurs;
C032-SIGNAL-01 remains OPEN and historical retention remains PARTIAL.

### Complete C0.34 Compiler Qualification

Compiler-bearing revision `cb47007b45e18aa477a33bff3671eb708abde853` passed
all eleven exact-source Linux gates on
[push](https://github.com/NolQuDev/NolQu-L/actions/runs/41355788389) and
[PR](https://github.com/NolQuDev/NolQu-L/actions/runs/41355794471). Each archive
records 1,088 main PASS markers, retaining all 1,087 C0.33 baseline markers,
135 MCP methods, 26 runner controls, 20 Android controls on Linux, 19 release
controls and six real-hardlink methods. The existing finite Linux assurance
profile also passes 15 checks, 326 invocations and 96 oracle comparisons.
These overlapping counts are not summed as unique tests.

The original actual Native job completed exit 0 in 1,304 seconds with all three
component gates passing. The original validator accepted 722 stages, 275 checks,
475 artifacts, six equal comparisons and 43 named oracle methods per B/C pair.
All 2,641 raw files and 46 bound input identities were checked; TracerPid was 0
at both ends. An MCP transport error near 1,200 seconds did not stop that job;
its actual final bridge receipt and streams were recovered without rerunning
gates. Full Compiler and formal self-hosting flags remain false.

A separate deterministic unary campaign (seed `0xC034`, 300-second overall
run budget, 20-second individual invocation timeout) passes 180 checks and
396 invocations in each of PRoot and actual Native Termux. It covers 54 defined
programs in both runtime profiles and source/wire rejection controls. All 1,188
streams and 108 generated ELF pairs match byte-for-byte across modes. The six
component comparison identities also match Linux and Native. This is finite
mutation/differential evidence without coverage instrumentation. Installed CLI
checks pass in both modes with an identical output ELF.

Independent scoped reviews found no concrete remaining issue: compiler core
72 checks; host proof consumer nine methods, 51 boundary probes and three
negative-test sensitivity mutations. Their scope does not establish formal
absence of bugs or diagnose the historical signal incident. Documentation-only
follow-up qualification is tracked on [Testing](https://github.com/NolQuDev/NolQu-L/tree/Testing);
its compiler/proof input bytes remain those of the revision above.

## Retained C0.33 Validation Scope

The preceding experimental component pair adds structural return analysis; its
contract, required gates, compatibility boundary and test mapping are in
[RETURN_FLOW.md](../../bootstrap/compiler/c0/RETURN_FLOW.md). Nine scoped
return-flow methods have passed in PRoot and untraced Native Termux, with
legacy AST/ELF corpus parity. Exact-revision qualification is tracked in
[PR #8](https://github.com/NolQuDev/NolQu-L/pull/8); the retained C0.32 baseline
below does not qualify changed C0.33 component bytes.

The original Native negative fixture requiring a redundant outer return after
an unsafe body's direct return is migrated to positive tests in both profiles;
an incomplete unsafe-body path remains rejected. The MCP capacity consumer also
requires the actual 29-method suite, with a negative control for the stale
28-method count. Failed first-candidate logs remain evidence. These repairs do
not close the historical signal incident or reconstruct missing old artifacts.

The complete Native component run subsequently passed its executable tests but
failed proof consumption because four original machine-trace JSON files had
mode 0600 under the host's private umask. The exporter now sets 0644 explicitly;
an actual two-profile mmap test fails before this repair and passes afterward
in Native Termux and PRoot. The regression creates traces under umask 077 and
restores the enclosing mask. The consumer's mode/identity contract is unchanged;
the failed proof remains evidence. PR #8 tracks qualification of the repaired
exporter alongside the component pair.

## Retained C0.32 Baseline — 2026-11-01

Source revision `75b2309f570530adfd9e62ddb6b33431581a4a3c` on `Testing`
completed exact-source Linux qualification on both
[push](https://github.com/NolQuDev/NolQu-L/actions/runs/41276651835) and
[PR](https://github.com/NolQuDev/NolQu-L/actions/runs/41276654513).
All eleven gates passed: 1,086 main PASS markers, 135 MCP methods, twenty-six
runner controls, twenty Android host controls on Linux, nineteen release
controls and six real hard-link methods. Actual component generations retained
722 stages, 275 checks, 475 artifact records and six equality comparisons.
Counts overlap and are not a unique-test sum. The retained push artifact ZIP
SHA-256 is `614a3de304755df8c3da15631731eb0ba9b0d82c492d2c8b6693e9098f468930`.

Before this documentation update, all 410 selected public paths, executable
modes and symlink target bytes matched that revision. A freshly prepared
schema-2 bundle matching the Linux profile then ran sequentially in both local
execution modes:

| Execution environment | Actual finite-profile result | Native Termux status |
| --- | --- | --- |
| Fedora Python/QEMU in PRoot, Android aarch64 | 15 checks, 326 invocations, 96 oracle matches, both sensitivity detections; exit 0 | Traced; separate PRoot evidence |
| Native Termux Python/QEMU, Android aarch64 | 15 checks, 326 invocations, 96 oracle matches, both sensitivity detections; exit 0 | Untraced at both snapshots; finite profile PASS |

The Native profile and its terminal-bridge receipt each record `TracerPid 0`
before and after execution. The PRoot caller remains traced at both snapshots.
The two profiles' 326 corresponding exit codes, 978 input/stdout/stderr streams
and 107 generated ELF files matched byte-for-byte, using identity audits and
direct 128 KiB chunk comparison. All retained streams and completed supervisor
controls were checked; waited-child CPU/RSS observations were available for
every invocation in each profile. These are host observations, not guest memory
bounds, leak proof, signal attribution or a controlled performance comparison.

The bundle manifest SHA-256 is
`5e00d53841b63644d97a3c1875a474a0c0ba7fc894683e9edcfdd4b226a7523a`;
the 48-case corpus SHA-256 is
`8fd66ecef1738a31044b39ed03926271a68cabfd49e9008294c81906608def9d`.
Only the bounded host runner differs from the earlier copied bundle below;
its compiler seed pins are unchanged. Each run retained the existing 600-second
profile budget, 15-second invocation bound, 8 MiB per stream and 3 MiB input bound.

This closes the earlier NOT RUN gap for this finite Native profile. Full Native
qualification remains blocked: the complete MCP run has 134 passing methods
out of 135, with four error subcases in one method because Android denies real
hard-link creation. Linux's passing real-hardlink gate does not remove that
host limit. Historical C032-SIGNAL-01 remains OPEN and C032-RETENTION-01 remains
PARTIAL; later passing runs do not reconstruct missing evidence or identify
the original signal's sender/cause. No compiler source/seed/pin, VERSION,
CHANNEL, published release asset or bootstrap stage is changed by this update.

## Earlier verification checkpoint — 2026-10-30

Source revision `78aa35b693e97aa4d3524d8900473eb93d2edc26` completed exact-source
Linux qualification on both
[Main](https://github.com/NolQuDev/NolQu-L/actions/runs/40891390906) and
[Dev](https://github.com/NolQuDev/NolQu-L/actions/runs/40891457841) after the
supervisor metadata repair and resource-accounting addition. Each run passed
all eleven gates: 1,084 main PASS markers, 129 MCP methods, nineteen runner
controls, twenty Android host controls on Linux and seventeen release controls.
Actual component generations retained 722 stages, 275 checks, 475 artifact
records and six equality comparisons. Counts overlap and are not a unique-test
sum. The retained Main artifact ZIP SHA-256 is
`930ea850ec5fd3ce8cb5ef50e6d89b824b08e70290448b8ccba9ebb14222fec6`.
Earlier incomplete-integration statements below describe those earlier steps;
they do not mean that the current full Linux suite was left unrun.

Before this documentation repair, all 404 selected public paths, executable
modes and symlink target bytes matched that revision. The same independently
copied offline bundle then ran once through each local runtime:

| Execution environment | Actual finite-profile result | Native Termux status |
| --- | --- | --- |
| Fedora Python/QEMU in PRoot, Android aarch64 | 15 checks, 326 invocations, 96 oracle matches, both sensitivity detections; exit 0 | Traced; not native-qualified |
| Termux Python/QEMU binaries, Android aarch64 | 15 checks, 326 invocations, 96 oracle matches, both sensitivity detections; exit 0 | Traced; not native-qualified |
| Untraced native Termux | NOT RUN for this profile | Qualification remains open |

Both runtime contexts were traced at their initial and final snapshots. Their
326 corresponding exit codes, 978 exact input/stdout/stderr streams and 107
generated ELF files matched byte-for-byte. All captured streams and supervisor
controls were checked against their retained identities. Waited-child CPU/RSS
observations were available for every invocation on each runtime; these are
host observations, not guest memory bounds, leak proof, signal attribution or
a controlled performance comparison.

The bundle manifest SHA-256 is
`8c472809444d2acc06d9cedf11c749bd4784460b122c5fbad2bf6ed4d11c4eec`;
the shared 48-case corpus SHA-256 remains
`8fd66ecef1738a31044b39ed03926271a68cabfd49e9008294c81906608def9d`.
These finite runs do not replace the full native suite or its filesystem
qualification. C032-SIGNAL-01 remains OPEN; no sender or cause was identified.
No compiler source/seed/pin, VERSION, CHANNEL or published Alpha 1 artifact
changes in this documentation repair. Alpha 2 and Stable are not promoted.

## Alpha 2 readiness investigation — 2026-10-29

Fresh baseline run
[40849891154](https://github.com/NolQuDev/NolQu-L/actions/runs/40849891154)
tested that exact Alpha 1 revision before the supervisor metadata repair.
All eleven gates passed: 1,084 main PASS markers, 129 MCP methods, twenty
Android host controls on Linux, seventeen release controls, real hard-link
tests, finite assurance and release checks. The offline profile retained
326 invocations, 96 differential matches and two sensitivity detections.
Canonical input identities were unchanged. Counts overlap and are not a
unique-test sum. The retained artifact ZIP SHA-256 is
`d301da0aceb5ef4eebd2e4a9f279f656de979ee499132bb548c9ab7b966108f6`.

The new host repair addresses a separate reproducible defect: malformed
supervisor metadata escaped before the invocation manifest was written.
Nonregular metadata could also block outside the execution deadline. Three
regression methods fail on the old reader (thirteen rejecting subcases), then
pass after bounded, regular-file ingestion and controlled failure retention.
All fifteen runner control methods pass locally. This is host evidence handling,
not a compiler semantic or canonical-artifact change. Any repair commit still
requires its own exact-source full qualification before integration.

Actual untraced native Termux execution of the new smoke+differential profile
is still **NOT RUN** in this investigation. Earlier thirteen-check native
smoke receipts do not qualify that newer profile or the full native suite.
Native Alpha 2 qualification is **NOT READY**; no Alpha 2 version, tag or release
is created by these checks. Historical C032-SIGNAL-01 remains OPEN and still
blocks stronger stable/security claims. The published Alpha 1 tag/assets stay
unchanged; a later release needs new versioned artifacts and its own gates.

## Supervisor resource accounting continuation — 2026-10-29

The next internal addition starts from exact revision
`397d18e7726b9a75712eba36e6da07c424b24dde`, whose full eleven-gate
[Main](https://github.com/NolQuDev/NolQu-L/actions/runs/40882914399) and
[Dev](https://github.com/NolQuDev/NolQu-L/actions/runs/40882931172) receipts
were audited before further edits. Its 1,084 main markers, 129 MCP methods
and fifteen runner controls are the unchanged-source baseline for this work.

The private supervisor now collects optional waited-child CPU/RSS observations
after cleanup. Four added methods first produced six missing-field assertion
failures, then passed; all nineteen runner methods pass locally with
ResourceWarning treated as error. They cover real allocation, ordinary/signal
exit, waited grandchildren, isolation, interrupted cleanup and explicit accounting
failure. This is experimental host evidence, not a compiler semantic, memory
limit, native qualification or retrospective diagnosis. Exact-source full CI
is still required before integrating any addition; successful Linux observations
cannot stand in for the unrun native profile. The
[resource contract](../../tests/security/README.md#waited-child-resource-accounting)
defines units, scope and unavailable states. Canonical source/seed identities,
Alpha 1 release assets, VERSION and CHANNEL are preserved.

## Compiler and bootstrap

Machine Foundation, Stage 0, B0 and the bounded Core components have real
predecessor builds, artifacts and SHA-256 pins in
[`bootstrap/manifest.tsv`](../../bootstrap/manifest.tsv). The active source
frontend/backend are C0.32; the separate bounded emitter remains C0.25.
Full Compiler, formal self-hosting `nqlc`, and Verified `nqlc` remain
`NOT_IMPLEMENTED`. Component-generation equality is limited to its recorded
inputs and is not formal verified self-hosting.

The historical comparison-backend SIGKILL (`C032-SIGNAL-01`) remains OPEN:
later successful runs did not identify its sender or cause. Two older missing
metadata records (`C032-RETENTION-01`) remain PARTIAL. Preserved private logs
are not reconstructed or relabeled as new evidence.

## Linux qualification on 2026-10-27

Run [40496383463](https://github.com/NolQuDev/NolQu-L/actions/runs/40496383463)
tested commit `3a5d1e23c62ce02d1fee00ccdda2b8693ef8149d` on Ubuntu x86_64.

| Gate | Actual result |
| --- | --- |
| CI controls | PASS |
| Five real hard-link methods | PASS |
| `make -j1 test` | FAIL; 289 PASS markers before the CLI stopped |
| Complete MCP discovery | FAIL; 127 methods, 1 failure and 8 error records |
| Bounded runner controls | PASS |
| Android host controls | PASS on Linux; not an Android qualification |
| Finite assurance | PASS |
| Release metadata/files | FAIL |

The first executed run is FAILED. Its artifact retained the exact commands,
streams, generation receipts and dependency versions. Canonical input identity
was unchanged. Main stopped because a bare executable name was searched on
`PATH`; MCP rejected a changed host fixture pin and an absent optional design
document; the file gate also expected that removed document. Follow-up fixes
require their own exact-commit run. Passing targeted checks does not turn this
failed run into PASS.

Run [40499493109](https://github.com/NolQuDev/NolQu-L/actions/runs/40499493109)
tested the cleaned 397-file snapshot at
`f0c680251b2a25623444a43b371bfdaecdbff247`. Nine of ten command gates passed,
including publication controls/path checks, real hardlinks, all 127 MCP methods
and the nine release checks. Main still failed on three signal-cleanup subcases:
the outer host supervisor retained adopted zombies until the entire suite
finished. A real orphan-while-target-live reproducer failed before its wait-loop
repair, then all 12 runner controls passed. Full main still requires a new run
with that repair; neither failed run is reclassified.

Run [40502246740](https://github.com/NolQuDev/NolQu-L/actions/runs/40502246740)
subsequently qualified the Alpha source on `Dev` at
`13450398d8edb6fef081dad56d78eeb725d0f856`: all ten command gates exited zero.
The full main suite printed 1,083 PASS markers; complete MCP discovery ran
127 methods successfully. CI controls (11), publication controls (4), real
hard-link methods (5), runner controls (12), Android host controls on Linux (12),
finite assurance and nine release checks passed. Counts overlap and are not
a sum of unique tests. Canonical input identities were unchanged throughout.
The retained ZIP SHA-256 is
`ea207f3c6ffc0571fe0a9bb9e764a0eb3de73ec75fd9933cc65a29df1c2be009`.

This closes the current Linux host/CLI qualification failures for that source
tree. It does not qualify every Android filesystem capability, attribute the
historical SIGKILL, or promote Full Compiler/self-hosting/security maturity.

The same source tree was integrated into `Main` at
`f2562b6bd6ec4b29687bb5572e24fd59ecf9ab05`. Run
[40502990465](https://github.com/NolQuDev/NolQu-L/actions/runs/40502990465)
also passed all ten gates, with 1,083 main PASS markers and all 127 MCP methods.
Its canonical inputs were unchanged; retained streams match their recorded
lengths and SHA-256 identities. The ZIP SHA-256 is
`28dcf8e8769234ea9ef0e2ec38b7b69e129612c85a86baa72b2880834d47c88c`.

## Native Termux scope

Development uses Termux private storage. Actual hard-link creation is denied
on the tested Android host; Linux hard-link results do not erase that limit.
The 2026-11-01 Native smoke+differential profile completed 15 checks/326
invocations and 96 oracle matches. Earlier Native smoke completed 13 checks/32
invocations, and finite assurance completed 594 invocations at its recorded
checkpoint. The evidence, smoke, descriptor, decoder and cleanup controls cover
their documented finite cases. The full native suite is not qualified.
No unsupported sanitizer, coverage percentage or exhaustive fuzz claim is made.

## Publication and release boundaries

Public changes belong in [CHANGELOG.md](CHANGELOG.md), implementation contracts
and this concise status record. Internal prompts, concept attachments, plans,
session reports, credentials and raw work evidence follow
[PUBLICATION.md](PUBLICATION.md). Removing them from a branch does not erase
earlier Git history. SBOM, artifact signing and formal provenance are
NOT IMPLEMENTED. Required full qualification and open signal attribution still
block stable/security-qualified promotion.
