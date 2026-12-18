# C0.40 Bottom Contracts And Logical Bang

For historical ELF comparisons below, the
[native diagnostic correction](NATIVE_OS.md#native-diagnostic-overlap-correction)
supersedes byte equality only at the repaired runtime locations.

These /13 rules carry forward to [typed signatures](SIGNATURES.md) in
/14. An inhabited annotation selects /14 even alongside `!`. A bottom
argument never supplies a descriptor. Later arguments still undergo all
static checks. The /14 qualification adds a 51st named generation test.

Maturity: EXPERIMENTAL. This unnumbered design record is PROPOSED; it does
not imply formal RFC acceptance or a stable language promise. Qualification
requires the matched component pair, independent review and the gates below.
The C0.40 pair is included in the 1.0.0-alpha.2 source on channel dev. Full Compiler, formal
full-language self-hosting, Verified nqlc and complete NolQu-L Safety remain
unimplemented.

## Design Rationale

The result contract uses a real bottom type so expression composition cannot
invent an i64 result. A function-only unchecked noreturn attribute would leave
that gap. Return-position syntax is deliberately bounded by the existing Core
type system; it does not imply general typed parameters or generic containers.
Logical bang follows NolQu-L's existing `not` operation, while `~` keeps bitwise
complement. Nullable assertions, error unions and macro/mutation spellings need
their own value, failure and effect contracts before receiving a bang role.
The defined return guard preserves machine behavior if a target violates its
contract, rather than granting an unchecked optimizer assumption.

## Source Contract

Select this experimental component pair with the existing compiler driver:

```sh
./nqlc --backend canonical program.nql -o program
```

```text
fn forever() -> ! { while 1 {} }
fn recurse() -> ! { recurse() }
fn main() { if !0 { return 7 } else { return 9 } }
```

`!expression` has exactly the logical meaning and prefix precedence of
`not expression`: i64 zero produces 1; every nonzero i64 produces 0. Prefixes
associate right. `!!x` therefore normalizes truth. `~` retains its existing
bitwise meaning. Maximal token recognition preserves the existing `!=` token.
When an expression expects an operator and encounters a standalone `!`,
`C0P-007` points to that token and suggests `!x` or `a != b`. This also
covers `x ! = y` and the first bang of `x!!=y`. A misplaced `not` keeps
the ordinary operator diagnostic. Result annotations use their own parser
state and diagnostic.

`-> !`, after a function's parameter list, declares that an invocation cannot
return normally. The arrow is contiguous; legal whitespace and line comments
may separate the arrow, bang and body. An unannotated function retains its i64
result contract. `Never` remains a valid ordinary identifier. Parameters retain
the existing i64 syntax, with at most six arguments. General type annotations,
optional assertions, error unions, mutation suffixes and macros are outside
this extension.

A bottom type has no value, payload, default zero or conversion from an
inhabited value. It is distinct from unit/void, null and an empty byte string.
A declared-bottom body must have no normal continuation and no inhabited
return, including explicit inhabited returns in unreachable source. A return
whose operand diverges has no normal return edge. `main` may declare `-> !`;
startup then expects no return value or exit-status conversion.

The analysis recognizes nonreturning declared calls after exact global name
and arity resolution. In NQAF/13 the compiler knows the truth of an `if` or
`while` guard formed from a decimal literal, grouping, and any number of
logical `!` or `not` prefixes. Every nonzero i64 is true. For example, `while !0 {}` and
`while not (!256) {}` satisfy the loop rule. `while !256 {}`, `while !x {}`
and `while !(1-1) {}` retain a possible exit. Unary arithmetic minus, bitwise
complement, comparisons and calls are outside this literal proof. The compiler
still checks each body and every explicit return. A return inside an entered
loop can return normally from an ordinary function. Core has no break/continue
or exception model. Future loop-exit syntax must revise the rule explicitly.
Recursive and mutually recursive declarations are checked as one compilation
unit; every body must satisfy its own result contract. The existing depth limit
may still cause a controlled fault: Never promises absence of normal return,
not unlimited execution time or a particular exit status.

## Type And Flow Rules

The internal finite type tags are i64=1, static bytes=2 and bottom=3. A bottom
expression satisfies an existing concrete context without producing or
converting bits. `let x = recurse()` retains bottom; it does not infer i64.
Assignment may diverge before supplying the binding's existing type. An
inhabited assignment to a bottom binding is rejected. Such a binding has no
generated value load/store; the unchanged fixed frame budget is still reserved.

Strict expressions evaluate children left to right, then propagate bottom.
All names, argument counts, operand types and native permission boundaries
are checked, including later or unreachable source. A bottom argument prevents
the enclosing call from executing and cannot hide a bad type in another
argument. A bottom left operand of `and`/`or` prevents both continuations.
With an i64 on the left and bottom on the right, the checker assigns the
logical expression type i64. At runtime, a short-circuit produces 0 for
`and` or 1 for `or`. Taking the right operand diverges before the operator
can produce a value. Generated code must never load a result from that
operand on the diverging path. For example, `!0 and stop()` always calls a
bottom-returning `stop`, even though the logical expression has type i64.

The backend independently tracks normal continuation, inhabited return and
divergence. Sequences propagate later edges only from normal predecessors.
For a known `if` guard, only the selected arm contributes to those three
outcomes. An omitted else can fall through when the guard may be false.
When a dynamic guard produces an i64, both arms contribute. A diverging
guard reaches neither arm. A selected arm may also diverge before producing
a result. Every arm undergoes name, type,
arity and permission checks, and a function declared `-> !` rejects an
inhabited return even in an unselected arm. Unsafe blocks preserve the same
type and result obligations. A producer's
annotation is not itself a proof of nonreturning behavior.

A `while` tests its guard before entering the body. When the literal proof
establishes zero, control continues after the loop. A return, a diverging
call, or another iteration inside that body contributes no outcome to the
function. For example, `while !256 { halt() } return 7` has a single return
outcome. The body still undergoes the usual semantic and permission checks.
A dynamic guard retains both possible paths when it can produce an i64.

Possible expression divergence is tracked separately from its value type.
Thus an inhabited `x and recurse()` has both a normal short-circuit edge and
a recognized diverging edge. Strict parents, argument prefixes, initializers,
assignments and conditions retain that fact. The summaries conservatively
approximate recognized divergence; they do not enumerate every runtime fault
or prove the behavior of an ordinary unannotated callee.

Both Systems Programming and Assembly-Level Systems Programming use these
same types and compiler rules. They remain separate from Balanced, Safe and
Unsafe. Balanced is the design default. Never does not grant raw syscall or
pointer authority, establish an OS sandbox, or promise resource cleanup.

## NQAF/13 And Validation Boundary

The prefix operator `!` or a `-> !` result annotation selects NQAF/13
(dialect12, runtime profile0/1) for the entire compilation unit. The tokens
`not` and `!=` and the contents of comments and byte literals do not select
/13. The [language guide](../../../docs/language/LANGUAGE.md#using--in-canonical-core)
shows how this affects return checking. The header and each record occupy
32 bytes. Spans and IDs use u32.
Source using neither retains its earlier format choice and compatibility
behavior. A stream at version13 may also contain the existing static-byte and
operator nodes. Earlier version rules remain unchanged.

| Record field | NQAF/13 rule |
| --- | --- |
| Kind54 logical NOT anchor | Exact one-byte `!` or existing three-byte `not` |
| Kind39 function flag bit0 | Declared bottom result |
| Kind39 flags other bits | Zero |
| Kind39 u32 at +24/+28, flag set | Return-annotation offset/length, from `->` through `!` |
| Kind39 u32 at +24/+28, flag clear | Zero |
| Other record flags/reserved fields | Existing rules; no new permission bits |

The backend validates complete framing, topology, ownership, source spans,
function signature order, parameter anchors, exact arrow/bang and legal trivia.
Consumed header bytes, including comments, obey the frontend's nonzero ASCII
domain and CRLF rule. Comment contents remain opaque to token recognition.
Backward trivia must stop with rejection at byte zero if no real `fn` precedes
the name; a negative cursor must never be serialized and reloaded as an index.
Quoted or commented apparent headers cannot supply a contract. Name, arity,
finite types and structured flow validate before any ELF prefix is emitted.
This is bounded correspondence validation, not general AST authentication.
Untrusted source should enter through the frontend.

For /13, the frontend parses syntax and preserves anchors; the backend owns
complete return semantics, including forward calls. A frontend-produced AST
can therefore still fail semantic validation. Old-format return checks remain
unchanged. Malformed source annotations use located C0P-016/exit1; an invalid
bottom return contract uses C0B-013/exit1. Type errors retain C0B-012/exit1.
Malformed framing/topology retains its established diagnostic family. Compile
failure produces no AST or ELF at the failing stage.

For an unannotated function in /13, a possible path to the closing brace
produces `C0B-013` at that brace with the message
`function may reach its end without returning an i64`. In a function
declared `-> !`, an i64 return expression receives `C0B-013` at the
`return` keyword. A possible fallthrough receives the same code at the
closing brace, with a message identifying that path. Signature
correspondence failures retain the general bottom-contract diagnostic.
For example, `fn main(){if !0{return 1}}`
returns 1. With `if !1`, the same body may reach the closing brace and
receives `C0B-013`. A parameter in `if !x` also leaves a possible false edge.
Using only `not` in `fn main(){if not 0{return 1}}` selects the older format
and its frontend return check reports `C0P-004`.

## Machine Contract And Resources

Bottom has no RAX result, return-slot store or strict-parent value operation.
Reached argument/operand effects retain their ordering, caller liveness,
alignment and depth accounting. Short-circuit joins retain a real value on
each reachable value-producing edge. Ordinary successful call code remains
unchanged on the compatibility corpus.

A17-byte guard follows each declared-bottom call and each bottom function's
physical fallthrough. At a call it replaces the ordinary7-byte result store,
giving a10-byte site delta with unchanged argument setup and native call.
If reached, it reloads the source diagnostic prefix and jumps to the defined
located C0R-011/exit70 failure. Failed diagnostic output remains74. Main's
bottom startup likewise guards a returning callee without reading its RAX.
The guard is defensive; invalid returning source bodies are still rejected.
No unchecked optimizer `unreachable` promise is introduced.

Relative to the image base, the bottom handler is at `0x600c00`, its suffix
at `0x600c80` and the main guard stub at `0x600d00`. Mapped-arena
paths preserve the R14 arena base and existing controlled cleanup. In NQAF/13
a chain of logical prefixes on an i64 needs at most one 23-byte sequence.
A comparison can supply the bit directly. An enclosing condition or logical
operator can use its own truth test instead.
Bottom input emits only its reached child effects. The
[compact ELF layout](ELF_LAYOUT.md) omits unused whole blocks between
the code and runtime on disk. The same machine addresses work for both
layouts. Use the program headers to locate bytes in the file.

These regions are disjoint half-open intervals relative to `0x400000`.
Shift diagnostic storage remains intact when /13 selects both features.

| Region | Relative virtual interval |
| --- | --- |
| Static byte write adapter | `[0x600b00,0x600b1a)` |
| Shift fault adapter | `[0x600b80,0x600b91)` |
| Bottom fault adapter | `[0x600c00,0x600c11)` |
| Existing shift diagnostic suffix | `[0x600c40,0x600c74)` |
| Bottom diagnostic suffix | `[0x600c80,0x600cc6)` |
| Bottom-main guard stub | `[0x600d00,0x600d11)` |

The u8 per-node result/call-mode table uses existing arena
`[0x7e0000,0x7f0000)`, after the existing type table. After complete wire,
topology and type validation, a /13-only postorder pass reuses each input
record's reserved byte at+2 in compiler memory for its possible-divergence bit.
The same pass uses byte +3 for a comparison's inversion bit or a NOT node's
flag indicating that the comparison supplies its result. The two flags
apply to disjoint node kinds. Both bytes must be zero on input.
Reserved fields remain zero at the wire boundary; no modified AST is published.
This internal reuse adds neither an arena nor a transport field.
In the existing /13 flow pass, a scalar tracks whether the preceding node
is known zero, known nonzero, or unknown. A literal sets it from all eight
validated immediate bytes, logical NOT flips a known value, and every other
node clears it. NOT, IF and WHILE each own the immediately preceding
expression root in validated postorder. The guard's existing frame byte
holds its truth across nested blocks and the transition to an else arm.
This takes constant work per node and one existing
local. Branch emission and runtime evaluation follow the original tree.
Older NQAF versions keep their existing return checks.
Source correspondence
reuses spare high bytes of its existing table only for non-brace bytes; actual
brace offsets retain their old representation. Compiler diagnostic constants
are initialized by a bounded seven-byte-word loop with the same message bytes
and zero gaps. This avoids a predecessor capacity change; it is not a runtime
performance claim.

Limits remain source262144, token/node65536, compiler16MiB, output8MiB,
frame4096/512slots, arity6, active-call/block depth64 and the existing runtime
arena profiles. B0, the C0.25 emitter, bounded successor and bootstrap topology
are unchanged. Python/QEMU/shell remain host test/orchestration tools.

### Cost of testing and normalizing an i64

The following two-function program targets x86_64 Linux. To reproduce each
row, replace the return expression in `norm` and compile with
`./nqlc --backend canonical probe.nql -o probe`.

```text
fn norm(x) { return !!x }
fn main() { return norm(256) }
```

The identity function occupies 47 bytes and 11 instructions from entry through
`ret`. The two delta columns measure the additional code inside `norm`.
The last two columns describe the entire program with the default profile.

| Expression | Extra bytes | Extra instructions | NQAF version | ELF bytes |
| --- | ---: | ---: | ---: | ---: |
| `x` | 0 | 0 | 3 | 24,588 |
| `!x` | 23 | 5 | 13 | 83,532 |
| `not x` | 23 | 5 | 9 | 6,309,452 |
| `!!x` | 23 | 5 | 13 | 83,532 |
| `not not x` | 46 | 10 | 9 | 6,309,452 |
| `x != 0` | 48 | 8 | 3 | 24,588 |

The previous `!!x` sequence cost 46 bytes and 10 instructions. In NQAF/13
the backend loads the operand once, tests all 64 bits, uses SETE for an odd
number of negations or SETNE for an even number, zero-extends AL and stores
the normalized result. An even chain still needs a test, since `!!256` is 1.
`x != 0` loads a literal zero and compares it with the argument.

Adding `fn idle() -> ! { while 1 {} }` on a third line selects NQAF/13
throughout. In that unit `not not x` also costs 23 bytes and 5 instructions.
The other function deltas stay the same. All six executables then occupy
83,543 bytes with either runtime profile. The 64 KiB block alignment
absorbs the savings in function size as padding in these examples. Execution
time requires a separate benchmark.

### Why a chain can share one test

After type and flow checks, a kind 54 node owns the immediately preceding
expression root and uses its frame slot. Consecutive kind 54 records therefore
form one unary chain even with grouping or mixed `!` and `not` spellings.
For a general i64 operand, one existing scalar tracks parity. When the
caller needs the integer result, the outermost node emits the value
operation. A guard can consume that parity directly.
The final record must be kind 33, so looking one record ahead from a
kind 54 node stays in bounds.

Each node keeps its original subtree start for loop back-edges. The outer
root still supplies any short-circuit guard. Operand evaluation, faults and
bottom transfers retain their original order. Wire records and type checks
remain intact. Earlier formats keep their original per-node code. Rebuild
the backend seed and its digest together with the backend source. To restore
the previous emission, revert this change with its tests and cost table.

### Negating a comparison

In NQAF/13 a comparison of two signed integers already produces 0 or 1.
An odd number of logical prefixes selects the opposite condition. An even
number leaves the condition intact. Neither case needs a second test.

| Original condition | Opposite condition | x86_64 SETcc pair |
| --- | --- | --- |
| `a == b` | `a != b` | SETE / SETNE |
| `a < b` | `a >= b` | SETL / SETGE |
| `a <= b` | `a > b` | SETLE / SETG |

All three pairs work in either direction. Each pair differs in the low bit
of the opcode. The backend keeps the original operand order, 64-bit CMP,
zero extension and frame slot. During the /13 postorder pass it remembers
the location of byte +3 only for an i64 comparison followed by consecutive
NOT nodes. Each such NOT toggles the comparison's bit and suppresses just
its own value operation. A new comparison starts a new chain. Other
operations end the chain. A bottom comparison supplies no value to invert.
The emission pass still records loop targets and short-circuit guards.

```text
fn norm(a,b){return !(a<b)}
fn main(){return norm(1,2)}
fn idle()->!{while 1{}}
```

The last function keeps the entire example in /13 even when comparing
against `return a>=b`. Measured from the first instruction through RET,
`norm` shrank from 122 bytes and 25 instructions to 99 bytes and 20
instructions, the same as the direct comparison. The complete example
occupies 83,543 bytes with the default profile and the three
lines shown. Padding keeps the second load aligned. Reformatting
the source can change the length of embedded diagnostic locations.
These are static sizes.

### Negation in conditions and logical expressions

In NQAF/13 the following functions test their arguments at full width.
When `busy` is nonzero, `ready` skips testing its `failed` parameter.
The caller has already evaluated both arguments. For example,
`ready(1, write("T"))` writes `T` and returns 0. The expression
`!1 and !write("T")` returns 0 without writing anything.

```text
fn choose(x){if !x{return 7}return 9}
fn main(){return choose(0)}
```

```text
fn ready(busy,failed){return !busy and !failed}
fn main(){return ready(0,0)}
```

Compile each block separately. From entry through the last RET, `choose`
went from 132 bytes and 27 instructions to 109 bytes and 22 instructions.
`ready` went from 166 bytes and 35 instructions to 120 bytes and 25
instructions. Each complete ELF occupies 83,532 bytes with these
line breaks. The instruction savings are inside the function.

| Consumer | No prefix or even parity | Odd parity |
| --- | --- | --- |
| `if` or `while` | Exit on zero | Exit on nonzero |
| Left of `and` | SETNE, skip right on zero | SETE, skip right on nonzero |
| Left of `or` | SETNE, skip right on nonzero | SETE, skip right on zero |
| Reached right of `and` or `or` | SETNE | SETE |

The left guard must save the value for the skipped path and branch using
the same test. SETcc, MOVZX and MOV preserve its flags. The skip target
remains after the right result store. An evaluated right operand supplies
its own normalized value or diverges. Loop back-edges still reach the
first instruction of the operand, including any call.

Validated postorder puts a condition or a right operand immediately before
its consumer. A left operand instead has a nonzero entry in the existing
32-bit logical parent table. Only a /13 NOT can pass pending parity on.
A comparison that has already handled the prefixes clears that parity.
A completed logical expression also clears it before serving as a left
operand itself. A value used in arithmetic or returned to the caller still
needs its own 0 or 1. These decisions change neither the wire format nor
which subexpressions are type checked.

## Threat Model And Required Evidence

Untrusted source and NQAF cross into compiler memory and executable output
with the invoking user's privileges. Risks include malformed-input exhaustion,
forged contracts, wrong-code control flow, missing-value disclosure, unchecked
native authority and false artifact/proof promotion.

| Invariant | Permanent tests |
| --- | --- |
| NB01 bounded syntax/progress and exact rejection | frontend `test_bang_token_boundaries`, `test_bad_return_annotations`, `test_bounded_truncations_and_deterministic_mutations` |
| NB02 bodies and source-owned contracts validate independently | `test_reject_returning_and_fallthrough_bodies`, `test_wire_flags_spans_and_stale_versions`, `test_comment_and_quoted_headers_cannot_supply_a_contract` |
| NB03 no invented value or reordered effects | `test_strict_bottom_composition`, `test_short_circuit_bottom_rhs`, `test_argument_effect_order`, `test_bottom_local_inference_and_assignment` |
| NB04 dead code retains types/names/arity/permissions | `test_unreachable_type_name_arity_and_permission_checks` |
| NB05 wide spans/IDs and capacities remain bounded | frontend `test_wide_annotation_spans_names_and_current_function_id`, `test_source_token_and_block_bounds_in_both_profiles`; backend `test_high_name_and_span_callee_contracts` |
| NB06 returning target reaches a defined guard | `test_returning_target_faults_before_reading_a_result`, `test_bottom_main_fallthrough_guard` |
| NB07 complete actual B/C evidence is required | `test_generation_never_and_bang_contract`, `test_bang_token_boundaries` and producer/consumer missing-input, selector and false-success controls |
| NB08 literal loop guards select their reachable edge and skipped bodies remain checked | `test_literal_loop_proof_and_ordinary_never_identifier`, `test_flow_summaries_include_conditional_divergence` and `test_generation_never_and_bang_contract` in both profiles |
| NB09 a literal IF contributes only reachable outcomes while both arms retain their semantic obligations | `test_flow_summaries_include_conditional_divergence`, `test_unreachable_type_name_arity_and_permission_checks` and `test_generation_never_and_bang_contract`, in both profiles |
| NB10 a logical chain evaluates its operand once and preserves all 64 input bits for the truth test | `check_logical_prefix_chains` in `test_generation_never_and_bang_contract` checks exact machine bytes, legacy /9, loop visits, short-circuit effects and a skipped type error. `test_strict_bottom_composition` covers `!!halt()`. |
| NB11 only validated i64 comparisons supply a negated result | `check_negated_comparisons` in the generation contract checks all six predicates, both parities, signed extremes, ELF equality with direct predicates, evaluation order, bottom, skipped type errors and rejection of nonzero input at +3. |
| NB12 guard polarity agrees with the saved short-circuit value | `check_logical_guards` in the generation contract checks both parities, all truth pairs, exact branches and stores, nested joins, a parent ID of 256, loop effects, eager arguments, skipped faults, a selected bottom path and rejection of a nonadjacent NOT operand. |

Finite recursive tests expect the actual depth fault. Literal endless loops
are inspected, not executed indefinitely and called successful after timeout.
Guard tests deliberately modify generated machine code, then require exact
fault behavior, including mapped arenas and failed stderr. Defined-semantics
bang/not comparisons and old AST/ELF byte parity supply additional oracles.

Required qualification includes deterministic B0 builds, targeted and old
subsystem suites, malformed-input/mutation bounds, whole-source component
generations with 50 named tests on each actual B/C pair, MCP fail-closed
controls, independent HIGH-risk review and separate
Native/Linux receipts. Native evidence requires TracerPid0 before/after.
MCP checks the generation script's SHA-256 and the exact order of all results.
The frontend token test follows the Never contract test and checks the location
and message for a misplaced `!` under both runtime profiles.
The named Never oracle on each actual B/C pair also executes the complete
header correspondence/progress regression, including invalid raw-byte comments.
The deterministic `test_bang_not_metamorphic_defined_i64` compares32 independent
defined integer wants under both spellings/profiles and checks single operand
evaluation. Its fixed seed and finite cases supply regression evidence, not
coverage-guided fuzzing or a cross-language semantic equivalence claim.
Coverage-guided fuzzing and NolQu-L ASan/MSan/TSan instrumentation are unavailable;
finite tests do not establish exhaustive correctness or general memory safety.

## Compatibility And Rollback

Source syntax is additive, without a new reserved identifier. CLI, project
format, existing static-byte APIs and ordinary i64 ABI remain. New /13 and
bottom contracts require a matched frontend/backend upgrade. Restore the
matched C0.39 source/seed/pin/test/proof set to roll back, preserving unrelated
work, originals and failed evidence.

Completing this component milestone does not publish a release or qualify
Stable. Historical C032-SIGNAL-01 remains OPEN; full Native MCP/real-hardlink
qualification and evidence-retention limitations remain separately documented.
