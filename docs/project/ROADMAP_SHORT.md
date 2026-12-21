# NolQu-L Roadmap Short

Current development version is `1.0.0-alpha.2` on channel `dev`.
[Alpha 1 is published](https://github.com/NolQuDev/NolQu-L/releases/tag/v1.0.0-alpha.1).
Older version strings/counts below describe historical checkpoints. The finite
offline smoke+differential profile now passes in both PRoot and untraced Native
Termux, with 96 oracle matches in each. The real-hardlink host limit and the
open historical signal incident still block full Native qualification for
Alpha 2. The [Alpha 2 notes](../releases/1.0.0-alpha.2.md) specify the
x86_64 Linux release target and the scope of the optional Termux bundle.

## Completed Foundation

- auditable x86_64 Linux machine-code trust root and deterministic reconstruction
- symbolic Stage0, hash-verified B0 and the retained C0.25 bounded emitter
- separate B0-built source frontend/direct-ELF backend with lexical scopes,
  control flow, i64 functions, parameters, recursion and checked byte/stream I/O
- C0.31 source/token/node capacity 262144/65536/65536, wide32 NQAF/5 and explicit
  16 MiB RW/NX profile with unchanged default 64 KiB arena
- actual complete-source A -> B -> C component generations and coherent C0.31
  installation, distinct from Full Compiler/full-language self-hosting
- explicit canonical public CLI/project/install/MCP access; R0/NASM stays default
- LLVM/Python legacy language tooling frozen outside canonical source semantics

Historical C0.29 8 KiB source failures and C0.30 capacity blockers were resolved
by the completed capacity milestone; do not restart that work. See
[CAPACITY.md](../../bootstrap/compiler/c0/CAPACITY.md) for preserved evidence.

## Current experimental Core

[C0.43 local buffers](../../bootstrap/compiler/c0/LOCAL_BUFFERS.md) give
one binding a fixed, checked byte sequence. The [hex formatter](../../examples/canonical/hex_byte.nql)
combines local storage with an explicit output arena.

[C0.42 byte access](../../bootstrap/compiler/c0/BYTE_ACCESS.md) lets a function
read the length of a static value and load a byte after checking its index.
Use [ready.nql](../../examples/canonical/ready.nql) to compare an argument
with a literal. Dynamic storage, general ownership and modules remain separate.

[C0.41 signatures](../../bootstrap/compiler/c0/SIGNATURES.md) give functions
optional i64 and static-byte annotations. The /14 pair keeps bottom as a
result contract and checks the type of every argument, including arguments
following a divergent one. The internal version does not change the release.

C0.40 adds logical bang and explicit nonreturning function results through
NQAF/13. The [bottom contract](../../bootstrap/compiler/c0/NEVER.md) defines
independent type/flow checks, absence of a value payload, defined return guards
and fresh qualification with every prior oracle plus the named Never check.
Capacities, B0, public version and explicit Safety boundaries remain unchanged.

C0.39 adds immutable quoted bytes, inferred local i64/static-byte types and
complete stdout writing through NQAF/12. Descriptors/payloads reside in RX for
program lifetime. In /12, parameters and results remain i64. The shared
stream-runtime layout still costs roughly 6 MiB for a small /12 write program.
[NQAF/13 through /16](../../bootstrap/compiler/c0/ELF_LAYOUT.md) can omit unused blocks.
The [contract](../../bootstrap/compiler/c0/STATIC_BYTES.md) requires fresh
matched-pair generations, both48-method B/C oracles and platform qualification.
Earlier receipts do not qualify changed bytes. General string/typed-signature
semantics and full Safety remain incomplete.

## Retained Native OS Checkpoint

Experimental C0.32 implements contextual unsafe blocks with invariant comments,
native argc/argv copying, checked raw arena addresses and a 48-byte six-argument
syscall frame. Independent source/AST permission checks accompany direct ELF.
The actual native file-reader program handles binary/literal argv, stdin/files,
explicit I/O progress and descriptor ownership in NolQu-L source.

Scoped tests and actual complete-source generations pass; public full-source
builds match B/C artifacts. The reviewed coherent set is installed in the
isolated worktree; final main/MCP/release/protocol/combined-proof execution
gates pass. An earlier unexplained comparison-backend SIGKILL remains OPEN,
so stable/security readiness remains PARTIAL. Preserve all prior bounds, compatibility tests and
rollback state. [NATIVE_OS.md](../../bootstrap/compiler/c0/NATIVE_OS.md) defines
the capability and limits; [STATE_OF_PROJECT.md](STATE_OF_PROJECT.md) separates
measured results from open assurance limits.
The 1079 full-main checkpoint predates the diagnostic formatter repair. Current
post-repair component/proof/MCP/public/assurance evidence is recorded separately
in [VALIDATION.md](VALIDATION.md). Full main was not rerun at that historical
checkpoint. The 2026-10-29 Alpha 2 investigation subsequently reran the exact
published Alpha 1 source and passed eleven gates with 1,084 main markers and
129 MCP methods; it does not relabel the older checkpoint.

## Following Engineering Objectives

1. Resolve the unexplained comparison-backend SIGKILL with process/resource
   attribution before stable/security promotion; preserve failed-run evidence.
   Keep malformed supervisor metadata bounded and retain its failed invocation;
   that repair is not attribution of the historical signal. The offline
   smoke+differential profile now passes on actual Native Termux; close the
   remaining full-suite/filesystem qualification gap before claiming broader
   target assurance. Keep the real-hardlink host limit explicit.
   Then select a complete type/module/toolchain prerequisite from measured gaps.
2. Grow the canonical Full Compiler while preserving R0 compatibility or
   documenting intentional experimental-subset differences.
3. Replace shell/Python/legacy toolchain components with actual verified
   NolQu-L implementations as required language capabilities become available.
4. Build the full `nqlc` with a previous NolQu-L generation and verify repeated
   generations by byte equality or documented deterministic equivalence.

Native pointer/syscall access does not establish full Safety or wrapper
preconditions. Full Compiler, full-language self-hosting and later Verified
status remain unimplemented. The historical native checkpoint used
VERSION1.0.2a1/CHANNELdev; current metadata is listed above. Experimental
progress does not automatically justify another release.

## Deferred

- additional target architectures and broad FFI/inline assembly/atomics support
- deleting R0 or legacy LLVM/Python before verified replacements meet obligations
- optimizer expansion before canonical correctness and reproducibility
