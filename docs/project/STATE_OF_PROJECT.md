# State Of Project

Current development version is `1.0.0-alpha.2` on channel `dev`.
[Alpha 2 scope and known limits](../releases/1.0.0-alpha.2.md).
[Alpha 1 was published](https://github.com/NolQuDev/NolQu-L/releases/tag/v1.0.0-alpha.1)
on 2026-10-29. Older version strings and test counts below describe their
historical checkpoints.

## NolQu-L Today

Systems Programming and Assembly-Level Systems Programming share a language,
type system and compiler architecture. A program can combine ordinary control
flow with explicit machine operations. Balanced, Safe and Unsafe describe the
separate [NolQu-L Safety model](../language/DESIGN_PRINCIPLES.md#three-safety-modes).

The repository maintains two compiler implementations.

- a canonical machine bootstrap beginning at raw x86_64 Linux ELF bytes
- Reference Compiler R0, the existing NASM implementation used for current
  programs and semantic regression coverage

LLVM/Python language-backend compatibility paths remain frozen reference
tooling. Active Python test/MCP orchestration is an explicit host dependency,
outside the canonical compiler stages.

## Canonical Bootstrap Status

- Machine-Level Foundation: `PASS`
- Stage 0: `PASS`
- Bootstrap Compiler B0: `PASS`
- Core Compiler C0.25 source-driven bounded expression parser: `PASS`
- C0.31 capacity/access foundation: completed and verified within its original scope
- Experimental [Core IR inspection](../../bootstrap/compiler/c0/IR_INSPECTION.md)
  exposes the checked lowering tables through `--dump-ir`. It keeps the
  two existing profiles and NQAF/1–16 inputs.
- C0.43 [local byte buffers](../../bootstrap/compiler/c0/LOCAL_BUFFERS.md) in NQAF/16.
  A lexical binding owns a fixed block of the current frame. The backend
  rejects escape and checks every read and write.
- C0.42 [checked byte access](../../bootstrap/compiler/c0/BYTE_ACCESS.md) in NQAF/15.
  The experimental pair reads static bytes and diagnoses invalid indices.
- C0.41 [typed function signatures](../../bootstrap/compiler/c0/SIGNATURES.md) in NQAF/14. The matched pair checks static-byte and i64 parameters, calls and results before emitting ELF. This extension remains experimental.
- C0.40 source frontend (B0-built, NQAF/1..13): logical bang and explicit bottom result syntax, preserving the preceding static-byte and integer subset, experimental
- C0.40 AST backend: independently validated i64/static-byte/bottom types, normal/return/diverge flow and defined returning-target guards; exact-pair scoped/generation qualification required, experimental
- Static values support local alias/assignment and program lifetime. Unannotated
  parameters and results remain i64. See
  [STATIC_BYTES.md](../../bootstrap/compiler/c0/STATIC_BYTES.md) and
  [NEVER.md](../../bootstrap/compiler/c0/NEVER.md).
- C0.38 signed remainder, checked quotient faults, wire ownership, 68-byte
  emission and required paired qualification are defined in
  [REMAINDER.md](../../bootstrap/compiler/c0/REMAINDER.md).
- C0.35 bitwise source, wire ownership, exact machine cost and the matched-pair
  upgrade are specified in [BITWISE.md](../../bootstrap/compiler/c0/BITWISE.md).
  The required gate adds twelve methods and one named oracle on each actual B/C pair.
- Historical C0.34 compiler-bearing revision `cb47007b` passes eleven Linux gates on
  [push](https://github.com/NolQuDev/NolQu-L/actions/runs/41355788389) and
  [PR](https://github.com/NolQuDev/NolQu-L/actions/runs/41355794471): 1,088 main
  PASS markers retain all 1,087 C0.33 baseline markers; 135 MCP methods pass.
  Actual Native component proof passes 722 stages, 275 checks, 475 artifacts,
  six equal comparisons and 43 named methods on each B/C pair, with
  `TracerPid 0` at both ends. A separate unary campaign passes 180 checks and
  396 invocations in each of PRoot and Native; all 1,188 streams and 108 ELF
  pairs match. Current documentation-only follow-up checks are tracked in
  [Testing](https://github.com/NolQuDev/NolQu-L/tree/Testing).
- Historical C0.32 post-formatter baseline: `PASS`, 1079 markers; observed host-helper revision: `PASS`, 1080 markers, every baseline label retained
- Earlier C0.32 canonical/MCP/public/assurance checkpoint: `PASS` within its
  [recorded reliability scope](VALIDATION.md); MCP 124, fresh proof 722/275,
  17 host evidence controls, 16 actual adapter comparisons, unchanged runner 11 baseline,
  and 594 assurance invocations; host retention is experimental
- Retained C0.32 exact-source Linux qualification on `Testing` at `75b2309f`: eleven
  gates `PASS`, 1,086 main markers, 135 MCP methods, twenty-six runner controls,
  twenty Android host controls on Linux, nineteen release controls and six real
  hard-link methods. Counts overlap. See the
  [current validation checkpoint](VALIDATION.md#current-verification-checkpoint--2026-11-01).
- The retained C0.32 PRoot and Native results each pass fifteen finite smoke/differential
  checks, 326 invocations and 96 oracle comparisons on the same pinned bundle.
  Native receipts show `TracerPid 0` at both ends; the PRoot caller stays traced.
  Their 978 streams and 107 generated ELF files match byte-for-byte. Full Native
  qualification remains blocked by denied real-hardlink creation.
- Stable/security readiness: `PARTIAL / NOT READY`; earlier comparison-backend
  SIGKILL remains `OPEN`, not explained by later passing runs
- Full canonical compiler: `NOT_IMPLEMENTED`
- Self-Hosting `nqlc`: `NOT_IMPLEMENTED`
- Verified `nqlc`: `NOT_IMPLEMENTED`

The machine seed, Stage 0, B0, and C0 artifacts are deterministic,
hash-verified, static x86_64 ELF artifacts. C0.19 proves byte-identical bounded
generations B, C, and D; C0.20 adds reusable indirect byte loading and a
terminating byte-exact source scan; C0.21 adds indirect byte storage and
byte-exact source-table copying; C0.22 composes both into a deterministic
count plus sixteen `[kind, offset, length]` byte records; C0.23 maps those
records to stable whitespace, identifier, decimal, and punctuation kinds;
C0.24 elides whitespace and coalesces contiguous identifier/integer runs while
preserving punctuation and a strict token bound; C0.25 consumes those records,
validates bounded infix expression structure with guaranteed progress, retains
source locations, and emits one flat CST root. C0.25 also raises the internal
compiler token capacity from 248 to an exact, tested 512-token bound.
These remain bounded foundation proofs and do not yet emit a replacement full
compiler from canonical compiler source.

C0.26 adds a separate `frontend.nql` component built by the existing B0. It
reads complete source streams and constructs real precedence/associativity
trees for `+ - * /`, nested groups, arbitrary-length ASCII identifiers, `let`,
assignment and a final `return` inside `fn main()`. The NQAF/1 output includes
exact source bytes and a flat 16-byte node table with lexical anchors and
statement links. Bounds are 8192 source bytes, 512 tokens and 512 nodes. This
does not change the C0.25 emitter artifact or expand its runtime intrinsics.

C0.27 connects that AST to a separate B0-built `backend.nql`: complete-stream
and graph validation, exact local resolution, signed i64 literals, mutable
bindings and runtime checked arithmetic. It emits deterministic x86_64 ELF
directly, without a host assembler/linker/LLVM, and identifies failing source
operations. The experimental source wrapper atomically publishes only after
both components succeed. At that milestone neither component could compile its
own source; C0.31's component generations below supersede that limitation.

C0.28 extends both components with signed comparisons, nested `if/else` and
`while`, lexical scopes/shadowing, and block-final returns. NQAF/2 records
explicit block delimiters; the backend checks a bounded nesting stack before
resolution and direct branch fixups. Bounds remain 8192 source bytes and 512
tokens/nodes, with at most 64 nested control bodies. The existing scalar
NQAF/1 path is retained. See `bootstrap/compiler/c0/CONTROL_FLOW.md`.

C0.29 adds named i64 functions with zero through six mutable parameters,
forward/nested/recursive calls, separate function-local scopes, and left-to-right
argument evaluation. NQAF/3 validates envelopes and argument ownership before
direct rel32 call emission. Each function reserves a 4096-byte aligned frame;
more than 64 active functions produces a source-located depth diagnostic.
NQAF/1 and NQAF/2 bytes are preserved. See `bootstrap/compiler/c0/FUNCTIONS.md`.

C0.30 adds call statements (NQAF/4) and five runtime intrinsics: `byte_load`,
`byte_store`, `input_read`, `output_write` and `error_write`. Intrinsics share a
zero-initialized 65536-byte stack arena, disjoint from function frames, and check
all indices and ranges before accessing memory. Read returns a short count or
EOF; writes complete the requested range. User functions still shadow intrinsic
names. Bounds faults exit 70 with a source location; I/O faults exit 74. No heap,
opened descriptors, libc or host linker is introduced. See
`bootstrap/compiler/c0/RUNTIME_IO.md` for the ABI, diagnostics and regression gates.

At the C0.31 checkpoint, capacity rose to 262,144 source bytes, 65,536 tokens
and 65,536 nodes. NQAF/5 introduced checked u32 storage and an explicit
compiler profile with 16 MiB RW/NX. The backend separated native frame slots
from global node IDs. Default programs retained 64 KiB.
Both C0.31 sources (63,904 and 165,737 bytes) compiled through B0 → A → B → C.
For each component, B and C were byte-identical. The preinstallation checks
passed, including 1,076 main gates, 46 MCP tests, the 215-check generation
proof and predecessor behavior. After installation of the reviewed B0,
frontend and backend seeds and pins, the same eight commands passed without
timeout or skip. See
[`CAPACITY.md`](../../bootstrap/compiler/c0/CAPACITY.md). This is component
generation, not Full Compiler or full self-hosting. The additive toolchain access
implementation now exposes these same components through public `nqlc`, project
`nql`, installation and MCP with explicit `--backend canonical`. The default
remains `nasm`/R0. This access work has its own final integration gates; the
historical capacity results above are not a claim that those gates have run.

## Native Capability Introduced In C0.32

C0.32 adds lexical `unsafe` blocks with a required nonempty invariant, native
`arg_count`/`arg_copy`, unsafe checked `byte_address` and raw `syscall6` to the
source frontend/direct-ELF backend. NQAF/6 dialect5 adds matching scope markers;
the backend independently validates both AST ownership and actual source
containment. Old successful /1..5 bytes remain covered. Checked pointer exposure
is not a syscall-specific lifetime/ownership proof or full NolQu-L Safety.

The actual [native file reader](../../examples/canonical/README.md) obtains
argv, opens literal filenames, streams binary bytes and handles interrupted/
partial read/write and single-close fd ownership in NolQu-L source. It removes
a concrete prerequisite for native tooling. It does not replace CLI/MCP/testing
or supply general types, modules, FFI or the Full Compiler.

Scoped evidence: native frontend 6 plus old 40 methods, runtime 6 plus backend/
legacy 123, native-program 5 plus old Guest 30. These groups overlap, so their
counts are not added as unique tests. Independent Task1 fix/Task2 reviews
approved their own implementation scope. The actual generation module passed
six methods in 648.759s, with 722 stages/275 checks/475 artifacts, six comparisons
and 41 named oracle methods per B/C pair. Public compilation of both complete
sources matches the new B/C bytes; four new public methods and canonical-only
relocation passed. See [CAPACITY.md](../../bootstrap/compiler/c0/CAPACITY.md)
for measured C0.32 identities and retained separate C0.31 hashes.

Combined relocated installation also passed its scoped rerun after the normal
legacy compiler build prerequisite; its precondition failure remains recorded
in the toolchain guide. The original native checkpoint passed 1079 main markers;
all 1078 earlier labels remained. The reliability continuation now passes 1080
markers, retaining all 1079 baseline labels; MCP 124, fresh installed combined proof,
594 assurance invocations and nine release checks pass on the host-helper revision.
Exact public protocol schemas are unchanged. An earlier comparison-backend
SIGKILL is unresolved; no stable/security promotion is justified by the later
pass. See the [session report](VALIDATION.md) and
[assurance profile](../../tests/security/README.md). Target execution uses QEMU
on this aarch64 host. This is an experimental engineering checkpoint, not a new release or
claim of hardware-native/full-language verification. VERSION1.0.2a1/CHANNELdev
are unchanged. [NATIVE_OS.md](../../bootstrap/compiler/c0/NATIVE_OS.md) defines
the exact current contract and its safety/verification limits.

## What Is Strong Now

- Reference Compiler R0 has broad regression coverage
- the canonical trust root is small and auditable
- bootstrap status is explicit and machine-verifiable
- C0 can consume source, mutate source-driven tables, emit bounded byte-token
  records, and parse a bounded expression stream through explicit runtime
  memory
- the old compiler remains usable while the new chain is built

## Main Architectural Debt

- The active AST backend checks i64, immutable static bytes and
  [bottom](../../bootstrap/compiler/c0/NEVER.md#type-and-flow-rules) within one
  compilation unit. Bottom carries no value. The CLI, project tools and MCP
  expose the experimental C0.43 subset with the bounds above. Modules and
  the Full Compiler remain unimplemented.
- C0.25's older 49-byte token-table helper assumes complete tokenizer output;
  it does not validate short input framing and is not the new source frontend
- C0 does not yet emit a Full Compiler from canonical compiler source
- bounded self-image generations are not formal `nqlc` self-hosting

## Current Direction

Use the tested [canonical toolchain access](../compiler/CANONICAL_TOOLCHAIN.md)
as the foundation for full NolQu-L toolchain migration. Preserve each qualified
matched source/seed/pin/proof set and failed evidence while resolving the
historical comparison-backend SIGKILL and remaining stable/security gaps.
The former 8,192-byte/u16 limit was resolved by C0.31. With the compiler
profile, the [C0.40 sources at `41602195`](https://github.com/NolQuDev/NolQu-L/tree/4160219568561c36cb4d4150ada873cc03026fc4/bootstrap/compiler/c0)
produce NQAF/5 with 32-bit fields. The same frontend selects NQAF/13 for
programs using prefix `!` or a `-> !` result.

| Compiler input | Source bytes | Tokens | Nodes |
| --- | ---: | ---: | ---: |
| `frontend.nql` | 98,320 | 21,664 | 18,865 |
| `backend.nql` | 253,041 | 59,617 | 49,986 |
| Limit per input | 262,144 | 65,536 | 65,536 |

The [compact /13 backend](../../bootstrap/compiler/c0/ELF_LAYOUT.md)
with [opener validation](../../bootstrap/compiler/c0/NATIVE_OS.md#contextual-opener-validation)
uses 249,077 source bytes, 58,400 tokens and 49,460 nodes in the same
compiler profile, leaving 13,067 source bytes. The frontend is unchanged.
A small `return !0` program
now occupies 83,520 bytes on disk. The 8 MiB output buffer stays fixed.

Changes to the component pair require fresh [generation and host checks](VALIDATION.md#c043-local-buffer-qualification).
Use `bytes` annotations for static byte values. Implicit conversions across
integer and byte boundaries are rejected. The C0.41 backend uses 241,404
source bytes, 55,808 tokens and 46,139 nodes, leaving 20,740 source bytes.
The experimental C0.43 pair still processes both compiler sources as
NQAF/5. The frontend consumes 102,414 source bytes, 22,575 tokens and
19,471 nodes. With local storage, IR inspection,
[packed stream helpers](../../bootstrap/compiler/c0/BACKEND.md#stream-helper-encoding)
and a [single internal row layout](../../bootstrap/compiler/c0/BACKEND.md#internal-record-layout),
the backend consumes 249,260 source bytes, 56,792 tokens and 46,720
nodes. This leaves 12,884 source bytes, 8,744 tokens and 18,816 nodes
within the current limits. Larger features need to account for all three.
Default programs keep 64 KiB of byte storage. The explicit compiler profile
maps 16 MiB RW/NX. Preserve the B0-built boundary and the C0.25 emitter gates.
R0 remains the compatibility oracle. LLVM parity growth is no longer a project
objective. A general type and module system, the Full Compiler, formal
self-hosting and Verified `nqlc` remain unimplemented.

## Completed C0.31 Access Checkpoint — 2026-10-24

This is retained verification of the preceding source/pin set, not a complete
regression result for changed C0.32 inputs.

The access implementation kept the C0.31 subset experimental and opt-in.
Project build supplies a validated cache; canonical run recompiles via
`nqlc --run` even after a cache hit. Completed technical verification covers all 1076 original main markers plus
both new suite markers (1078 total), 33 CLI and 30 project methods including
relocated installation, 112 current MCP methods, nine release checks and seven
bootstrap hashes. A fresh combined C0 probe passes capacity/profile/component
generation and cleanup checks. Public CLI builds of both complete compiler
sources match the retained C0.31 artifacts byte for byte; the stream example
passes independent binary-input oracles. The guide records the exact scope of
main evidence retained across the isolated MCP audit repair.

LLVM remains legacy compatibility infrastructure. Python MCP/testing and shell
orchestration are explicit remaining dependencies, not a completed migration.
The long-term target remains a full NolQu-L toolchain without Python or LLVM;
replace those components with real verified NolQu-L implementations as compiler
capabilities permit. The canonical compiler already emits ELF directly without
host compiler/source-transformation semantics.
