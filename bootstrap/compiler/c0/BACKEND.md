# C0 AST Backend

## Inspect lowering

Ordinary NQAF/1–16 input emits an executable. The private four-byte
`NQIV` request selects a [projection of the lowering tables](IR_INSPECTION.md)
after the same validation and code generation. Byte 6820184 records
the request. The output buffer holds either ELF or NQIL. The request
changes neither compiler profile selection nor the source grammar.

## Internal record layout

The backend keeps the original version, dialect and code layout. Only
after the complete header, count, token and packet bounds have passed
does it widen NQAF/1–4 input in place. Each pair of bytes becomes four
bytes with a zero high half. In a row the first pair carries kind and
flags, the next five carry spans and IDs. The last two preserve the
reserved bytes at offsets 24–25 and 28–29. The common row validator
checks both tails for every legacy row, so invalid padding still fails
at the original source position. Source text and graph data remain
untrusted until validation finishes.

For source length `s`, pair `i` moves from `16 + s + 2*i` to
`32 + s + 4*i`. The backend processes pairs in descending order. Every
write is above all unread pairs. It then shifts the source from offset
16 to 32 in descending byte order. The final source byte precedes row
one. At most 4,096 pairs and 8,192 source bytes move, with an exclusive
end of 24,608 in the existing input arena. NQAF/5–16 need no copy for
this step. The private NQIV prefix still uses its own input framing.

This trades a bounded copy on older inputs for a single field layout
in the compiler. Keeping both layouts in every pass would preserve the
repeated width checks in validation, lowering and emission. The internal
rows never become a new wire version. Legacy frame slots, target code,
public AST, IR and ABI stay unchanged. Roll back the backend source,
its B0-built seed and checksum together, then refresh component proofs.

## Stream helper encoding

The backend writes the same x86_64 helpers in the default and wide
layouts. It unpacks fixed instructions from positive seven-byte words
during compilation. Each loop writes the low byte first. Its comments
give the corresponding bytes in machine order. Empty words cover zero
padding. Seven bytes keep every literal within checked signed i64.

For the narrow layout, add 0x400000 to each offset below. Add another
6,267,456 for wide code. Locate bytes through the executable `PT_LOAD`
segment in a compact file.

| Offset | Operation |
| --- | --- |
| 24608, 24640 | Check the byte index, then load or store one byte |
| 24672, 24688, 24704 | Select stdin, stdout or stderr |
| 24736 | Check both ends of the range and dispatch the transfer |
| 24928, 24960, 24992 | Set the fault text, length and exit status |
| 25024 | Report the common diagnostic prefix |

The sixteen relative branches in the helper block shift with their
targets. A separate loop writes the three fault stubs. Their text
starts at 25152, 25232 and 25312, shifted by 6,283,840 in wide data.
The bounds checks and the compiler profile still use their respective
arena sizes. No unpacking runs in the emitted user program.

When changing these instructions, update the machine-order comments,
check the destinations of the relative branches and validate the
fault stubs against the declared runtime errors. Review the full
416-byte region before accepting a new fixture digest.

## C0.43 local buffers

For [NQAF/16](LOCAL_BUFFERS.md) require a resolved buffer intrinsic.
Validate the literal, argument prefix and owner before reserving storage.
Use the high byte of the brace table to distinguish code, comments
and quoted text. Advance from each constructor name through the final
argument delimiter, checking the exact decimal span and group balance.
Each step advances a source cursor or the record number. Reject
overlapping anchors and partial or unrelated decimal runs. Every function accounts for all declaration sites
and the peak temporary depth within its existing 512 words.
The internal constructor receives the payload header address in `r10`.
It stores the length and zeroes the payload. The access helpers compare
the full unsigned index before touching a byte. Both arena profiles use
the same guards, including inside an unsafe block. A failed index uses
`C0R-013` and preserves the existing fault and cleanup protocol.

## C0.42 byte access

For [NQAF/15](BYTE_ACCESS.md) require complete identifiers on both
function declarations and calls. An adjacent ASCII letter, digit or
underscore makes the span invalid (`C0B-006`). A call must start in code
at positive brace depth. Reuse the high byte of the source table to reject
comment text, quoted bytes and top-level call anchors before resolution.
Resolve user functions first. Only
unresolved calls can select intrinsic 523 (length) or 524 (index).
The working flags at bytes 6820182 and 6820183 record those selections.
Reject /15 when both are absent. Reuse /14 positional type validation,
including dead arguments. Length takes one descriptor. Index takes a
descriptor and an i64. Both results have type i64.

Emit only the selected routines at image offsets `0x600b20` and
`0x600b30`. A single unsigned comparison before the byte load covers
negative and high indices. Failure uses the existing located diagnostic
path with a separate 57-byte suffix at `[0x600ba0, 0x600bd9)`.
See the [layout](ELF_LAYOUT.md) for the distinction between file offsets
and addresses in memory.

## C0.41 function boundaries

For [NQAF/14](SIGNATURES.md), verify parameter and result spellings in the
actual function header. Byte 6820180 holds the current parameter flag.
After name and arity resolution, walk the uniquely owned prefix chain
of each call. Each kind 43 record's input flag must be zero before reuse.
In the working copy, this byte records 1 for an integer parameter or
2 for static bytes. The type pass keeps the raw enclosing function flag
at byte 6820181 so that a byte value returned from a bottom function can
be diagnosed accurately. It checks i64 returns in bottom functions during
flow validation. The existing tables track values and divergence.
A mismatch at a /14 call reports `C0B-012` at the argument expression root.
On a type failure the row still holds its operand types and resolved
callee. Use these to select the expected and actual types. Keep the generic
message if either type is unknown. This never changes which rows pass.
A well-typed static descriptor stays one word in registers and frame slots.
The entry declaration admits only i64 (also implicit) or `!`. Diverging
in the body cannot make `main()->bytes` valid.

The /6+ source scan stores an exclusive end of at most 262144 in the
low three bytes of each opening brace's four-byte entry. The fourth
byte is always zero at a real brace. For /13+ at other positions this
byte can mark code depth plus one, or 255 for a line comment. Quotes
and escapes in /12+ keep apparent braces and comment markers inside a
literal out of the structural scan. The extra byte read for slash
lookahead is inside the validated packet. At end of source that byte
cannot start a /12+ comment.

### Runtime diagnostic storage

The eleven packed messages from `C0R-001` through `C0R-010` occupy 728
bytes when all corresponding handlers are active. Two mapping failures
share `C0R-007`. The bottom guard message `C0R-011` is encoded separately.
In the compiler source each group of up to eight ASCII bytes
is a positive little-endian integer. Emit one low byte per step and
divide by 256 before adding the next word at each multiple of eight.
The last group stops at the exact length, without writing any padding.
The compiler skips inactive handlers and only constructs its own error
table on failure. These loops run during compilation. Generated code,
message pointers, exit codes and stack use are unchanged.

The [signature tests](../../../tests/bootstrap/test_c0_signatures.py)
check both compact images against their hashes before the storage change,
including the exact offsets of all active packed messages. Mapping errors only
appear in the explicit compiler profile. Changing the representation
requires rebuilding the backend and pin together.

## C0.40: Independently Checked Bottom Contracts

NQAF/13 dialect12 extends the finite type table with bottom=3. Source-owned
function annotations, all operand/argument types and structured normal/return/
diverge edges validate before ELF output. Strict bottom composition emits no
invented value; short-circuit value-producing paths remain live. Dead source
retains name, arity and native-permission checks. Older /1..12 rules remain.
Declared-bottom calls and physical fallthrough have a defined C0R-011/70 guard;
failed diagnostics retain74. Main has no bottom-to-exit-status conversion.
[NEVER.md](NEVER.md) defines fields, flow, exact costs, bounds and qualification.
The [ELF layout decision](ELF_LAYOUT.md) describes when versions /13 through /16 omit unused
padding and how to locate the same runtime addresses in each layout.

The compiler selects the output addresses of the shared write handler
and its data separately. A wide record moves the handler by 6,267,456
bytes and the data by 6,283,840. The 129 handler stores cover offsets
0–128. The 148 data stores cover 0–68, 128 and 160–237. A single base
per range removes 275 redundant reads of the record-width flag. No
store reaches the flag or overlaps the other range.

With compact ELF support, this change reduces the backend source from
254,700 to 246,709 bytes, its NQAF/5 token count from 59,846 to 57,917
and its node count from 50,207 to 49,107. The B0-built backend shrinks
from 389,956 to 376,718 bytes. The 262,144-byte source bound, 65,536
token and node bounds, and 16-local B0 subset stay fixed. These figures
measure compiler capacity, independently of the size of user programs.

## C0.39: Independently Typed Static Byte Values

NQAF/12 dialect11 adds kind58 with independently checked quoted syntax and
ascending disjoint source spans, bounding total decoding by source size.
A finite type pass distinguishes i64 from immutable program-lifetime byte
handles; let infers and assignment preserves type. Parameters, returns,
conditions and integer operators require i64, including skipped/unsafe paths.
An unshadowed write fallback accepts one string and returns its byte length.
Exact user functions named write resolve first.

A17-byte literal node loads an RX descriptor handle; each aligned descriptor
stores an address/length pair followed by payload bytes. A26-byte adapter
tail-calls existing complete-write machinery without acquiring an arena.
C0B-011/012 reject invalid literals/types before ELF output. Old /1..11
successful bytes remain preserved. [STATIC_BYTES.md](STATIC_BYTES.md) defines
representation, diagnostics, machine cost, bounds, tests and qualification.


## C0.38: Checked Signed Remainder Emission

NQAF/11 dialect10 independently validates binary kind57 with an exact `%`
anchor and contiguous, uniquely owned left/right subtrees. It accepts /1..10;
earlier formats reject the new kind. Evaluation is eager left to right, once.
The checked IDIV path rejects zero divisors and INT64_MIN/-1 through the
existing located C0R-001 handler, then transfers full RDX to the result slot.
Each remainder node emits68bytes excluding operands. Division remains65bytes.
Slot liveness, whole-subtree loop restart, minimum-literal ownership and raw
call containment remain required. See [REMAINDER.md](REMAINDER.md).

## C0.37: Checked Shift Emission

NQAF/10 dialect9 adds independently validated kinds55/56 and accepts /1..9.
Eager full-width operands pass unsigned `cmp rcx,63; ja fault` before SHL/SAR.
Each node emits46bytes excluding operands and retains indexed slots, loop
code-start, checked literal ownership and native unsafe containment. Invalid
counts produce located C0R-010/70; diagnostic failure remains74.
[SHIFTS.md](SHIFTS.md) defines exact bytes, spare helper offsets and tests.

## C0.36: Conditional Logical Emission

NQAF/9 dialect8 adds logical kinds52/53/54 while accepting /1..8.
Independent topology, keyword/identifier boundary, source unsafe containment
and semantic checks precede ELF output. A bounded LHS-to-parent map in existing
spare arena `[0x790000,0x7d0000)` schedules each guard before the entire RHS.
The normalized parent slot and resolved rel32 join preserve conditional effects,
liveness and complete loop-condition reevaluation. New exact keyword names
are reserved in Core source and /9 identifier anchors; old wire keeps its rules.
[SHORT_CIRCUIT.md](SHORT_CIRCUIT.md) defines machine bytes/cost, migration,
SC01..SC06 and paired qualification/rollback. No capacity or ABI change.

## C0.35: Independent Bitwise Validation And Codegen

The experimental backend accepts NQAF/8, wide32/dialect7, profile0/1 with zero
reserved fields. Independent review and complete exact-pair qualification gates
are required. Kinds48/49/50 add AND/XOR/OR with existing contiguous left/right
postorder ownership; kind51 NOT requires a unique immediately preceding left
root and zero right/next. All four kinds require exact one-byte source anchors
and zero flags/next. Kind47 NEGATE remains valid in both /7 and /8; the C0.34
section below retains its checkpoint meaning. Old source retains exact
NQAF/1..7 and successful ELF bytes.

Version, topology, anchors and native unsafe source containment are checked
before ELF output. NOT cannot confer minimum-literal permission; the backend
still requires an integer leaf directly owned by NEGATE with derived metadata.
All 64 result bits have signed i64 interpretation. Eager binary evaluation is
left to right, once per operand; existing operand arithmetic faults remain.

Each binary operation emits 24 bytes (two slot loads, instruction, store);
NOT emits 17 bytes (one load, instruction, store), with no overflow branch.
Slot reductions and inherited subtree code-starts preserve liveness and full
loop-condition reevaluation. Existing arena/frame/call bounds, B0 and canonical
dependencies remain unchanged. [BITWISE.md](BITWISE.md) defines exact opcodes,
BW01..BW06, paired upgrade/rollback and required qualification gates.

## C0.34: Checked Unary Ownership And Codegen

NQAF/7 dialect6 adds kind47 NEGATE with one contiguous, immediately preceding
operand and an exact one-byte minus anchor. Older wire versions reject it.
Unique ownership and statement order remain independently verified, as does
unsafe source containment for native calls beneath unary nodes.

Only an integer leaf directly owned by NEGATE can carry magnitude 2^63; the
compiler forms its minimum immediate without overflowing its own i64 arithmetic.
The exception checks both integer kind and derived metadata, so call arity can
never authorize the literal path. Ordinary unary code is a 35-byte checked
load/prefix/NEG/JO/store sequence; a minimum-literal parent uses a 14-byte copy.
Loop code-start inherits the operand, preserving reevaluation and effects.
[UNARY_NEGATION.md](UNARY_NEGATION.md) defines diagnostics, invariants, paired
upgrade/rollback and finite testing limits. No arena or frame bound increases.

## C0.33: Independent Return-Path Validation

The backend independently proves a return from every function using the existing
validated statement delimiters. Both if/else arms must return; unsafe blocks
propagate their body summary; while contributes no new guarantee. Direct returns
retain the existing block-final syntax rule. Missing paths fail with C0B-002
before ELF output. NQAF/1..6 layouts, code-emission sequences and ABI are
unchanged. [RETURN_FLOW.md](RETURN_FLOW.md) defines the state, invariants, tests
and paired component compatibility boundary.

## C0.32: Independent Native Permission And ABI

The current candidate source adds NQAF/6 dialect5 while retaining /1..5.
Kind45/46 unsafe statements pass the existing graph, unique-owner, physical
chain, function, lexical-binding and combined-depth checks. Independent source
brace/header scanning binds the close to its real source brace and each raw
call to an owning unsafe source interval. An AST relink alone cannot authorize
a source-outside call. A [false opener](NATIVE_OS.md#contextual-opener-validation)
fails anchor validation with C0B-006. Structural scope mismatches can fail
with C0B-002. Permission or source containment failures for a resolved raw
call use C0B-010. This is bounded permission correspondence. Whole-source
authentication and full Safety remain outside this check.

Exact global user functions resolve before all four native intrinsic names,
including wrong-arity shadows. Resolved calls lower to argv count/copy, checked
arena address or one raw six-word Linux syscall. The helper loads
rax/rdi/rsi/rdx/r10/r8/r9, returns raw rax, preserves returning callee-saved
state/alignment and does not retry or elide zero-length calls. Arg-count alone
allocates no arena. Copy/address/frame operations use the selected existing
64 KiB default or explicit 16 MiB RW/NX arena. New emitted helper/data bytes
are conditional so tested successful legacy AST/ELF bytes remain unchanged.

[NATIVE_OS.md](NATIVE_OS.md) defines the 48-byte frame, startup register roles,
actual helper offsets, diagnostics and caller responsibilities. Six runtime
and 123 backend/legacy methods passed, with independent Task2 approval and
both-profile actual mmap/register traces. Actual complete-source generations
also pass, as do final public/main/MCP/combined-proof execution gates. An
earlier frozen comparison-backend SIGKILL is unexplained; stable/security
readiness remains PARTIAL, as recorded in [NATIVE_OS.md](NATIVE_OS.md).
Full Compiler/self-hosting remain false.

## C0.31: Wide Input And Native Slots

At the completed capacity checkpoint, Task 7 labeled the source/probe contract C0.31 in metadata, without
changing reviewed compiler bytes. Backend capacity/profile/component-generation
flags require the complete fresh frontend/backend/capacity gates and validated
raw receipts. Their success remains separate from Full Compiler/self-hosting;
see [CAPACITY.md](CAPACITY.md). All final postinstallation checks passed.

The historical C0.31 seed and source implement the capacity design in
[the binding specification](CAPACITY.md).
Prevalidation, installed identities and remaining final gates are recorded in
CAPACITY.md and the C0.31 execution ledger, not implied by source presence. No Full
Compiler or self-hosting claim is made.

B0 builds `backend.nql` with explicit `--compiler-profile`. That profile gives
the compiler process a bounded 16 MiB RW/non-executable arena. It does not change
the runtime profile of a program being compiled. The explicit runtime
path consumes validated NQAF/5 or /6 profile 1 and maps 16 MiB RW/non-executable only
when an arena-using intrinsic resolves. Profile 0 retains exactly 65,536 bytes,
including wide inputs. Exact user shadows allocate no intrinsic arena. Normal
and controlled error exits attempt one release per acquired mapping, including
failed diagnostic writes; resource failures use C0R-007/74. Runtime details and
publication ordering are recorded in [RUNTIME_IO.md](RUNTIME_IO.md).

The input header selects the external stride and integer width. Legacy
NQAF/1..4 retain 16-byte records, u16 fields, their 8,192/512/512 source/token/node
bounds, node-ID frame slots and successful executable bytes. NQAF/5 has 32-byte
headers/records, u32 spans and IDs, at most 262,144 source bytes and 65,536
tokens/nodes. Its independent dialect byte controls grammar features; storage
version 5 is not a new grammar dialect. Both forms consume input through EOF and
reject truncation, reserved fields, unsupported profiles, trailing bytes,
invalid spans, non-postorder trees, duplicate ownership, broken physical
statement chains and invalid lexemes before producing an executable prefix.

Decimal accumulation guards both operands before eager checked arithmetic,
including inactive iterations and rejected digits. This preserves valid signed
i64 maximum literals when the backend itself is compiled by C0. Oversized
decimals retain C0B-005 and malformed literal anchors C0B-006, exit 1 without
ELF output. The flat sixteen-local source and generated runtime contracts remain
unchanged; component-generation evidence is recorded in [CAPACITY.md](CAPACITY.md).

### Candidate Storage

Addresses are offsets in the compiler process's mapped arena, not pointers in
the generated program. Intervals are half-open.

| Region | Purpose |
| --- | --- |
| `[0,0x241000)` | Complete maximum wire stream and overflow byte |
| `[0x241000,0x251000)` | Per-node identifier roles |
| `[0x251000,0x261000)` | Graph ownership marks |
| `[0x261000,0x2a1000)` | u32 subtree starts, then resolved binding IDs |
| `[0x2a1000,0x3a1000)` | 16-byte, kind-tagged literal/callee/function data |
| `[0x3a1000,0x3b1000)` | Per-node arity/parameter index |
| `[0x3b1000,0x3b3000)` | Bounded active bindings |
| `[0x3b3000,0x3f3000)` | u32 function-entry index |
| `[0x3f3000,0x473000)` | Per-node u32 prefix offset/length |
| `[0x473000,0x573004)` | 262,145 u32 source line starts |
| `[0x580000,0x5c0000)` | u32 expression/code offsets |
| `[0x5c0000,0x5e0000)` | u16 native frame slots |
| `[0x5e0000,0x600000)` | u16 permanent counts, indexed by function node |
| `[0x600000,0x680000)` | C0.32 eight-byte per-node native ownership/source metadata |
| `[0x680000,0x690000)` | Control stack, state and compiler diagnostics |
| `[0x690000,0x790000)` | Source-brace pairs, contextual opener marks and header classification |
| `[0x790000,0x7d0000)` | C0.36 u32 logical parent by unique LHS root |
| `[0x7d0000,0x7e0000)` | C0.39 u8 inferred value type by node |
| `[0x7e0000,0x7f0000)` | C0.40 u8 function-result/call mode by node |
| `[0x7ff000,0x7ff100)` | Inactive stores, never semantic state |
| `[0x800000,0x1000000)` | ELF buffer, at most 8 MiB |

Optional ID zero selects read-only zero scratch `[0x7ff080,0x7ff100)` before
dereferencing. B0 evaluates arithmetic masks eagerly, so multiplying a loaded
value by zero is not a guard for the read. Inactive stores stay below 0x7ff080;
neither adjacent tables nor reserved gaps serve as accidental zero sentinels.
The native protected-page regression makes these boundaries observable.

Graph validation finishes before subtree starts become resolved binding IDs.
Kind-data bytes 0..7 hold a parsed i64 for integer nodes or an RX descriptor
address for static-byte leaves; those leaves retain decoded length at8..11.
Callee tag stores apply only to function/call kinds. Function entries
later use bytes 0..3 for code offsets. Calls use bytes 0..3 for displacement
locations, 4..7 for callee IDs and byte 8 for the user/intrinsic tag. Those node
kinds are disjoint: no live literal is overwritten by a fixup. User node IDs
513..521 are therefore distinct from the historical and native intrinsic numbers.
Arity bytes hold prefix counts, declaration parameter counts or parameter
positions only on their corresponding node kinds. Control records are reused
between completed validation, lexical resolution and code-emission phases.

### Candidate Lifetime And Codegen Rules

A declaration index avoids scanning all records for every call; names are
matched by exact length and source bytes. Each parameter/let in a wide function
receives a permanent slot, retained after lexical scope exit. Assignment uses
the resolved binding's slot. Slots are counted before temporaries, but a let
becomes visible only after its initializer. The symbol stack enforces lexical
visibility independently of slot lifetime.

A postorder live-value stack allocates temporaries after all permanent slots.
Binary expressions and calls consume operands only after evaluation; argument
prefixes keep all preceding arguments live. Completed statements and conditions
release their temporaries. Permanent slots plus peak live temporaries must fit
512 i64 slots in the unchanged 4,096-byte frame or fail as C0B-007 before output.
A buffer reservation that exceeds that budget gets a frame-specific message.
Six SysV arguments, 16-byte call alignment and depth 64 including main remain
unchanged. Intrinsic helpers do not consume the user call-depth budget.

One source scan builds line starts; bounded binary searches produce full decimal
locations through line/column 262,145. Prefix spans, code locations and fixups
use u32 state. Relative to the image base, wide code ends by `0x600000`, helpers
occupy `[0x600000,0x604000)`, and runtime diagnostic data occupies
`[0x604000,0x800000)`. Bounds precede native writes and signed rel32 patches.
Runtime arithmetic/range errors remain exit 70; descriptor/resource failures
remain exit 74, including broken stderr without recursive diagnostics.

## Historical C0.27 Scalar Contract

The sections below record the original scalar/NQAF/1 contract. At **C0.30**,
[RUNTIME_IO.md](RUNTIME_IO.md) added NQAF/4 call
statements, checked byte/stream intrinsics and their separate runtime arena.
[FUNCTIONS.md](FUNCTIONS.md) defines function-local
parameters, native calls and bounded recursion. [CONTROL_FLOW.md](CONTROL_FLOW.md)
defines structured delimiters, lexical scopes, comparisons and branch fixups.
Previously accepted NQAF/1..3 runtime bytes remain identical for the predecessor
regression corpus. Both component seeds are upgraded; B0/C0.25 are unchanged.
The historical scalar contract below does not limit the current subset.

## Decision And Plan

Requested mode: continue NOLQU_MAJOR_DEVELOPMENT_UPD.md.
Actual update class: Minor Development; risk high (new machine emitter).
Stages affected: AST validation, local resolution, scalar semantics, codegen.
Public contract impact: none; this remains an experimental Core-0 component.
Bootstrap impact: B0 builds backend.nql directly, as it builds frontend.nql.
Compatibility: retain C0.25 and C0.26 source/artifacts unchanged.
Version impact: no VERSION/CHANNEL change or Full Compiler promotion.
ADR: this document defines the new component boundary and checked arithmetic.
Release blocking: runtime, malformed-IR, bootstrap/hash and existing test gates.

The missing stage is NQAF-to-executable, not another parser intrinsic.
Add a separate backend using B0's existing arithmetic, flat loops and byte I/O.
Extending the old bounded emitter or routing through R0/LLVM would not close
this architectural gap. No assembler, linker, Python or host compiler builds
either component. Python is only a test oracle; QEMU adapts x86_64 execution.

Implementation sequence:

- [x] Add failing source-to-runtime and malformed-NQAF tests.
- [x] Validate complete NQAF/1 streams, graph ownership, node shapes and spans.
- [x] Resolve local declarations/references in statement order; validate i64.
- [x] Emit deterministic x86_64 ELF, with checked arithmetic and runtime errors.
- [x] Add atomic source pipeline, pinned materializer, test gate and MCP probe.
- [x] Run regression/release gates, review, and update the development record.

## Contract

Input on fd 0 is one complete NQAF/1 stream from FRONTEND.md, through EOF.
The backend checks lengths, reserved bytes, node kinds, postorder children,
single ownership, contiguous left-to-right postorder within each statement,
reachability and anchor lexemes. Expression nodes cannot cross a statement
boundary or swap evaluation order by moving their records. It does
not authenticate that an arbitrary IR represents all text in its source
payload: compile untrusted source through the frontend, not a supplied AST.

The supported grammar is exactly C0.26's scalar fn main() grammar. One flat
scope, case-sensitive ASCII names and one expression type (signed i64).
Let introduces a mutable local only after its initializer; duplicate names,
forward references, self-initialization and undeclared assignment are errors.
There is no implicit zero initialization of language locals. Decimal literals
are 0..9223372036854775807; leading zeros are allowed. Negative values are
formed by subtraction. No strings, booleans, general type inference, calls,
control flow or modules are introduced by this backend.

Arithmetic is evaluated at runtime, not folded by the compiler. Add, subtract
and multiply check signed overflow. Division truncates toward zero and checks
zero and INT64_MIN / -1 before idiv. Failures identify the source operation,
write a diagnostic to fd 2 and exit 70. This checked policy belongs to this
experimental scalar subset, not a retroactive change to B0 or the old C0.

Success emits one ELF64 ET_EXEC for x86_64 Linux and exits 0. The executable
has a fixed entry, one RX PT_LOAD, an RW/non-executable GNU_STACK, no loader,
no dynamic libraries and no libc. Its main return follows Linux exit's low
eight bits. Values use indexed 8-byte slots in a fixed 4096-byte stack frame;
there is no heap, recursion, register allocator or optimizer.

Syntax/semantic/IR errors exit 1 with empty stdout and
input:line:col: error[C0B-NNN]: cause; hint. Compiler I/O errors use B0's status
74. An output I/O failure after emission begins may leave a partial stream;
the source wrapper publishes the executable only after both stages succeed.

## Storage

All addresses refer to the B0 runtime's zero-initialized 65536-byte arena.

| Region | Purpose |
| --- | --- |
| 0..16400 | NQAF header, 8192 source bytes, 512 nodes, overflow byte |
| 16512..17023 | Identifier roles |
| 17152..17663 | Node ownership marks |
| 18000..19023 | Subtree-start IDs during validation, then resolved local slots |
| 19456..20479 | Declared binding IDs |
| 21000..25095 | Parsed literal immediates |
| 26000..26999 | State, source location and numeric scratch |
| 27000..29047 | Per-node runtime diagnostic prefix spans |
| 29800..29927 | Inactive writes |
| 30000..62767 | ELF buffer; code below file offset 24000, data at 24576 |
| 63000..64511 | Compiler diagnostic text and numeric buffers |

No file descriptor or heap allocation is owned by the backend. Every loop
consumes an input byte, advances a node/name comparison, or terminates.
Header/node bounds are checked before derived addresses are dereferenced.

## Reproduce

```sh
bootstrap/compiler/c0/x86_64-linux/materialize-backend.sh
bootstrap/compiler/c0/x86_64-linux/compile-source.sh program.nql program
bash tests/bootstrap/c0_backend.sh
```

The wrapper is experimental and does not replace nqlc. Neither component can
yet compile its own source. Full Compiler and self-hosting remain unverified.
