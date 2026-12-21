# Typed Core function boundaries

**PROPOSED** · Experimental matched-pair extension to C0.40. This unnumbered
proposal has no formal acceptance or release status. Changes to the design
require review by the compiler owner. Qualification of a particular pair
requires the independent review and executed checks below.

## Motivation and scope

The C0.39 [static bytes](STATIC_BYTES.md) implementation can store an immutable
literal in a local and write it. A helper cannot select a label and return it
to the caller. All ordinary C0.40 parameters and inhabited results are i64.
Passing a descriptor as an integer would make both accidental arithmetic and
forgery possible. Inference from calls would make a declaration depend on
its callers and complicate forward and mutually recursive calls.

Keep the existing representation and give each function a closed, visible
signature. Use the same declarations for ordinary code and low-level code.
No general strings, allocation, implicit conversions, parameter polymorphism,
overloads, new pointer authority, new Safety mode or external ABI are proposed.

```text
fn main() -> i64 {
    return write(label(!0, "go\n"))
}

fn label(ready: i64, name: bytes) -> bytes {
    if ready { return name }
    return "wait\n"
}
```

Successful output is the three bytes `go\n` and the exit status is 3.
Use `./nqlc --backend canonical program.nql -o program` with a matched pair.
The default reference compiler keeps its own documented subset.

## Source and type rules

```text
parameter = identifier (":" ("i64" | "bytes"))?
result    = "->" ("i64" | "bytes" | "!")
```

The result is optional after the closing parenthesis. Omission at either
boundary means i64. The arrow stays contiguous. Existing whitespace and
line comments may separate tokens. `i64` and `bytes` remain ordinary names
outside type positions, including parameter, variable and function names.
The colon applies only immediately after a parameter name, once. Parameter
types are inhabited. [Bottom](NEVER.md) remains a result contract only.
The entry point takes no parameters and returns i64 or bottom. Even an
unreachable bytes result declaration on `main` is invalid.

1. Resolve declarations by exact name before intrinsic fallback. Check
   arity before positional types. Each of the zero to six arguments must
   match the corresponding declared parameter or diverge. A user function
   called `write` shadows the intrinsic even with a different signature.
2. Parameter bindings are mutable with fixed type. Infer a call's result
   from the declaration. If any argument has bottom type, the whole call
   diverges. Evaluate arguments left to right, once. Check every argument
   even after a divergent one. A statement can discard an inhabited result.
3. Check every explicit return against the enclosing result, including
   unselected arms. A divergent expression supplies no value and is valid
   in either inhabited context. Apply the /13 flow and bottom proof to
   /14, including its guard on an unexpected normal return. An inhabited
   function may diverge but cannot reach its closing brace normally.
4. Conditions, numeric operations and native address/length inputs still
   require i64 or bottom. In /14, `write` is the only built-in that takes
   bytes. [NQAF/15](BYTE_ACCESS.md) adds checked byte access.
   Lexical `unsafe` changes none of these rules.

For example, `label(0, 7)` fails at the second argument, `!label(1, "")`
cannot normalize a byte handle, and `fn f(s: bytes) { return s }` lacks
`-> bytes`. A body `return stop()` for a verified `stop() -> !` supplies
no payload even in a bytes function. `fn f(x: !)` is rejected.

## Transport and validation

One explicit inhabited annotation selects NQAF/14, dialect 13, for the
unit, even when there is also `!` syntax. A resolved [byte access](BYTE_ACCESS.md)
selects /15 unless a [local buffer intrinsic](LOCAL_BUFFERS.md) selects /16.
Both retain these signature rules. Runtime profiles 0 and 1 use the
same rules. The 32-byte header and record widths, counts, source, postorder
expressions, statement links, arity bound and node kinds do not change.
Only two record kinds use new values of the byte at +1.

| Kind | 0 | 1 | 2 | 3 | +24 and +28 |
| --- | --- | --- | --- | --- | --- |
| 39 function | implicit i64 | bottom | bytes | explicit i64 | u32 offset and byte length from the arrow through the result token, zero for implicit |
| 40 parameter | implicit i64 | invalid | bytes | explicit i64 | both zero |

All other flags, high bits, +2 and +3 are zero on input. The parameter
anchor still identifies the name. Its colon and type are checked by
walking the actual header between that name and its separator. No
untrusted type text pointer is added. The frontend emits no type nodes.
A /14 reader may validate a unit containing only earlier signature forms.

The backend independently checks version, flags, source domain, names,
spans, parameter order, exact type spelling, separators, matching body and
result endpoint. No quoting or comment can substitute for a real token.
Each header consumes bounded input. The /13 reverse-trivia progress check
still applies. Permission derives from verified statement and source
boundaries. This checks correspondence of specific anchors, with the
existing limits on full AST authentication. Submit untrusted source through
the frontend.

After topology, unique ownership and arity validation, walk each /14 call's
argument chain from right to left to associate the exact parameter type
with each prefix in compiler memory. At most six prefixes belong to any
call. The type pass checks their values in source order. A prefix conveys
divergence separately from the expected type. Result lookup uses the
resolved declaration ID, including for forward calls. Neither a signature
flag nor an intrinsic number by itself authorizes native access. A positional
type mismatch reports `C0B-012` at the root of the offending argument
expression. For example, `label(0, 7)` reports `expected bytes, got i64`
at `7`. Use a byte literal such as `"7"` when the caller means text.
A byte value passed to `!` reports `expected i64, got bytes` at the
operator. Compare or negate an integer such as a count instead.
Returning bytes from a bottom function reports `expected !, got bytes`
at the return statement. A bottom result has no value. An integer return
there still fails flow validation with `C0B-013`. A byte result on
`main` is rejected at its declaration because the entry point requires
an integer exit code or a nonreturning path.

A malformed parameter annotation yields `C0P-017`. An invalid
result annotation yields `C0P-016`. Invalid wire signature fields and
source mismatches can produce `C0B-014`. On input or semantic rejection
with functioning diagnostics, the stage exits 1 without publishing an
AST or ELF prefix. A stream failure can exit 74 after a partial write.
The [compact image](ELF_LAYOUT.md) uses two writes. The public driver
checks completion before replacing an existing file.

## Machine and resource cost

A `bytes` value is a single 64-bit handle to the program-lifetime RX
descriptor, including for empty and embedded-NUL values. The payload stays
in place through a call, reassignment or return. Use the existing internal
x86_64 Linux argument registers `rdi, rsi, rdx, rcx, r8, r9` and `rax` for
inhabited returns. The indexed frame, calls, depth limit, short-circuit
rules, alignment and [compact ELF layout](ELF_LAYOUT.md) are retained.
There is no new allocator, payload copy, drop action or runtime type tag.
An explicit i64 signature may select the compact layout where an older
format used a flat file. Include that distinction when comparing sizes.

Extra tokens and source bytes consume the existing 262144-byte, 65536-token
and 65536-node budgets. Header processing is linear in consumed bytes and
argument checking in validated prefixes, in addition to prior name lookup.
Measure compiler source headroom, deterministic builds and actual output
under both profiles. This extension cannot solve dynamic lifetimes or
guarantee safety against arbitrary raw syscalls.

## Compatibility, alternatives and rollout

| Input or consumer | Expected behavior |
| --- | --- |
| Existing valid source without new annotations | Keep /1 through /13 selection, wire and executable bytes |
| Formerly invalid explicit `-> i64` | Valid in this pair, exactly the default result type |
| Older backend | Reject /14, upgrade both components together |
| Applications and tooling | Existing command, project layout and public version stay in place |
| Reference compiler, B0 and earlier trust roots | No changes required |

Explicit i64 is useful in mixed signatures and avoids making one of the two
inhabited types impossible to spell. A dedicated bytes calling convention
would complicate recursion and register allocation. A generic signature
system needs its own resource and instantiation bounds. Both remain out
of scope. Open questions include naming for future dynamic byte buffers,
lifetimes for borrowed values and wider ABI commitments.

Test a separately constructed wire, malformed headers and reserved fields,
all argument positions, hidden type errors, recursion and bottom, shadowing,
high offsets, machine output, actual mixed native operations, prior frozen
bytes and CLI failure atomicity. For example, the typed program
`fn main()->i64{let n=arg_count()+arg_copy(0,0,1024) return !(1/0)}`
must report `C0R-001` before negation. Check the linked
[native diagnostic slots](NATIVE_OS.md#native-diagnostic-overlap-correction)
in both /14 arena profiles. Run deterministic B0 builds, the original
generation oracles plus the signature oracle on each complete B/C pair,
MCP receipt rejection controls and independent Linux and native checks.
C0.41 requires 51 ordered named results per pair and one exact summary.
C0.42 inserts the byte access contract immediately after the signature
contract and keeps all 51 prior results. The host
checks the selected class definitions in source without importing the
suites. Each method must be a synchronous test taking only `self`.
A generator can return an iterator before its assertions execute, so
reject generator tests and conditional redefinitions. Local iterators in
a normal test are permitted. Reject decorated test classes, wildcard imports,
other module bindings of the class name and direct replacement of a selected
method in module or class scope. Check defaults, decorators, class bases,
assignments in comprehensions and class bodies executed on import. Function
locals and unrelated attribute writes do not replace reviewed bindings.
A method declared global belongs to the module. Reading a global and
annotating an attribute without a value are allowed. Direct local definitions
in a class and earlier iteration targets can shadow the reviewed class name.
For tuple stores, evaluate the entire right side before considering the
targets from left to right. Only unambiguous, unconditional bindings can
establish a local shadow. Treat conditional stores, possible changes across
loop iterations and uncertain unpacking involving the reviewed name
conservatively. The check can reject a harmless write in those cases.
It does not resolve aliases or authenticate arbitrary code run by the test
process.
The recorded interpreter must be an absolute path identical to the first
command argument, with empty stdin and stdout. Verbose reports use one line
per method. Put explanations in comments because method docstrings add
description lines to the report.

At the aggregate boundary, check each command, exact ordered stdout markers and
all stderr reports. Verbose suites must list every expected method once
in order. Legacy quiet suites must have one dot per test and the expected
count. Reject extra rows, failures and skips. Recheck the reviewed signature
suite, generation script, archived streams and the raw generation receipt
digest before acceptance and reuse. Check the supervisor's diagnostic stream
and the exit status, timeout, interruption, cleanup and descendant fields in
each lifecycle record. A changed input, final receipt or mismatched archive
invalidates the cached proof.
Retain failed evidence. Equality of these component generations cannot
establish full-language self-hosting or Verified nqlc.

There is no required migration for old programs. To roll back, restore
the previous matched sources, seeds, pins, proof inventory and tests as
one unit. Programs passing bytes across calls need to keep the value local
on the earlier pair. When removing explicit i64 annotations, recheck flow.
For example, `fn main()->i64{if 1{return 7}}` selects /14 and proves the
literal guard is true. Removing `->i64` alone selects an older format with
stricter structural return rules. Use `fn main(){return 7}` or supply an
explicit fallback return.
