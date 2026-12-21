# Inspect the Core lowering decisions

**PROPOSED · Experimental.** Compiler maintainers review the request,
lowering, reader, matched components and driver together. This internal
view has no stable interchange or import contract.

## Scope and decision

A syntax tree shows where a name occurs. To diagnose a wrong load or
unexpected branch we need to see which declaration the compiler chose,
the type it proved, which temporary it reused, and where evaluation begins.
A second name resolver in a host tool could disagree with the component
being debugged. The existing R0 bridge has different instructions, scopes
and owners. The canonical view therefore comes from the validated tables
that the x86_64 Linux Core backend actually uses.

Preserve normal compilation and use an explicit inspection request.
Perform the same checks and lowering, including code size, frame limits
and control fixups. On success reuse the completed ELF buffer for the
view. A small Core reader renders bounded fields. No inspected executable
runs. The output describes structured operations with resolved operands.
The frontend, target, public ABI and maturity of Core remain unchanged.

## Reading a dump

```sh
printf '%s' 'fn main(){let x=0 return !(x!=0) and x}' > sample.nql
./nqlc --backend canonical --dump-ir sample.nql
```

These rows from the same dump explain how the comparison controls the
right operand. The source has no trailing newline.

```text
NQIL/1 nqaf=13 profile=0 source=39 ops=13
2 bind type=i64 slot=1 binding=2 span=14+1
5 load type=i64 slot=2 binding=2 entry=283 span=27+1
7 ne type=i64 slot=2 left=5 right=6 inverted entry=283 span=28+2
8 not type=i64 slot=2 left=7 guard=10 folded entry=283 span=25+1
9 load type=i64 slot=3 binding=2 entry=374 span=37+1
10 and.then type=i64 slot=2 left=8 right=9 entry=283 span=33+3
```

Rows 5 and 9 load the same declaration from frame slot 1. Their
destinations differ. Row 7 incorporates the negation from row 8. No
additional logical inversion runs at row 8. Its guard belongs to row 10,
so the second load only runs on the path where the left side is true.
`entry` is the code cursor at the start of the subtree, measured in
bytes from the start of the ordinary ELF. Several enclosing expressions
can share the cursor of the first load. The cursor can also refer to a
point where no instruction was emitted. For example, in
`fn stop()->!{while 1{}}fn main(){let x=stop() return x}` the call
never returns. The checked load of `x` retains a cursor even though it
generates no machine load. Use the matched ELF to inspect instructions.

The reader checks the cursor against the envelope of the selected
format. The code starts at 220 for /1 and /2, or 238 for /3 and /4
and /6 through /16. Version /5 can carry either stub, so its lower
bound is 220. The last possible cursor is 24,000 through /4 and
6,291,456 from /5 onward. These limits allow a zero-length operation
at the end of the code region. Only the backend has the full layout.

`guard` identifies the enclosing short-circuit operation, even when
the left operand cannot return. In
`fn stop()->!{while 1{}}fn main(){return stop() and 2}` the call at
row 7 owns a link to row 9. No conditional branch follows the call.
`folded` records a negation absorbed into a comparison. A guard can
also consume a negation directly. That second optimization alone
does not set `folded`.

A call may resolve to a local function or a built-in operation.
`fn main(){return !!bytes_at("Q",0)}` contains an intrinsic and two
logical negations. A visible declaration of `bytes_at` selects a user
call with a function ID even if that number coincides with an intrinsic
code. `fn stop()->!{while 1{}}` declares a function with result `never`.
A call to it carries the `noreturn` bit. These distinctions require the
semantic tables. The reader does not infer a type from punctuation.

## Protocol and ownership

An internal request begins with the four ASCII bytes `NQIV` followed by
one complete NQAF stream, including its magic and exact length. The marker
can be split across reads. Recognize it once at byte zero. The same NQAF
validator owns both routes. Nested markers, an empty payload, trailing
bytes and malformed records must fail without producing an image or view.
Existing NQAF/1–16 input still requests an ELF. The source interface never
accepts a transport header as authority to skip a check.

After validation the component writes a 16-byte little-endian header
containing `NQIL`, one-byte view version 1, row size 40, NQAF version,
effective profile, then the u32 operation count and u32 source length in
bytes. Each 40-byte row corresponds to one postorder ID starting at 1.
This is a private projection of C0's intermediate representation. Constant
payloads are identified by source span. No source text, path, pointer,
uninitialized padding or raw executable bytes are copied into the view.

### Row fields

Every reserved or unused field is zero. Zero links mean absent. The
label always identifies the operation. Text omits unused fields, prints
source offsets in bytes and ends each row with a newline.

| Byte | Encoding | Meaning |
| --- | --- | --- |
| 0 | u8 | Operation. Keep the NQAF kind except for the splits below. |
| 1 | u8 | No value (0), i64 (1), static bytes (2), never (3) or local buffer (4). A function records its result type. |
| 2 | u8 | Calls only. Bit 0 marks a non-returning target. Bit 1 records divergent arguments. |
| 3 | u8 | Function or call arity, or the parameter's position. |
| 4 | u16 | One-based frame slot in the current function, at `rbp - 8 * slot`. A place uses its binding. |
| 6 | u8 | The checked subtree carries bottom (0 or 1). |
| 7 | u8 | A comparison is inverted or its logical negation folded (0 or 1). |
| 8, 12 | u32 each | Start and length of the original byte span. |
| 16, 20, 24 | u32 each | NQAF left, right and next links as one-based IDs. |
| 28 | u32 | Binding ID, user function ID or intrinsic code as selected by the operation. |
| 32 | u32 | Enclosing short-circuit operation guarded by this left operand. |
| 36 | u32 | Subtree code cursor for an expression or argument, otherwise zero. |

Kind 4 splits into `load` (4), `bind` (6) and assignment `place` (7).
Kind 42 splits into `call` (42) and `intrinsic` (8). The resolved tag
selects the interpretation before any numeric comparison. The intrinsic
codes 513 through 528 identify `byte_load`, `byte_store`, `input_read`,
`output_write`, `error_write`, `arg_count`, `arg_copy`, `byte_address`,
`syscall6`, `write`, `bytes_len`, `bytes_at`, `buffer`, `buffer_len`,
`buffer_get` and `buffer_set`, in order. In [NQAF/16](LOCAL_BUFFERS.md)
type 4 names a frame-local value. Its binding slot does not expose the
payload address or permit aliasing.
[The reader](inspect_ir.nql) enumerates the other operations. They
include the existing argument and statement links, checked arithmetic,
bitwise operations, control delimiters, unsafe regions and unit root.
Branch and frame decisions remain owned by the backend. This view grants
no permission to use an unsafe intrinsic.

### Resource and trust boundaries

The first read retains the full NQAF receive capacity. A four-byte
read could discard the rest of a packet. Only an inspection request
moves the received payload down by four bytes, once, before filling
the remaining input space. Plain NQAF skips this copy and serialization. The request flag occupies byte 6820184 of the compiler
arena. On inspection the backend reuses the completed ELF buffer starting
at byte 8388608. A maximum of 65,536 records requires 2,621,456 bytes
including the header. Every output byte is assigned, including the high
zeros of narrow fields. Serialization takes one pass over the nodes.
Generated user programs gain no extra runtime instructions for inspection.

The driver keeps a private source snapshot and a framed module. After
semantic checks the projection replaces the snapshot. The reader build
reuses the module file. Only a regular, non-symlinked reader source with
the pinned digest is compiled, and the resulting ELF must match a second
digest before execution. As for [AST inspection](AST_INSPECTION.md),
the trust boundary assumes an intact compiler installation and private
workspace. The host tools and directories are trusted. The digest checks
detect drift and do not isolate a malicious process running as the user.

The reader uses the default 64 KiB arena. Batches of at most 819 rows
occupy 32,760 bytes. A separate line buffer begins at byte 32,768.
The reader checks framing, operation availability, child and statement
links, field ranges, unused fields, intrinsic arity and trailing data.
NQAF/5 carries dialects 1–4. Its version alone cannot determine
whether the penultimate row is a function delimiter.
It relies on the backend for graph ownership, correspondence to source,
typing and control flow. Partial text may precede a late stream failure.
Discard the output on nonzero status. Inspecting a program that would
trap on indexing does not execute the failing access. Invalid input to
the source compiler still fails before the reader runs.

Use one dump option at a time without `-o`, `--run` or `--check`.
The optional `--compiler-profile` applies to the inspected source.
Terminal delivery, cancellation and temporary files follow the same
contract as the AST driver. A reader I/O failure returns 74. The raw
reader rejects malformed or incomplete NQIL with status 1. For MCP use
`compile_nql` with `backend="canonical"`, `flags="--dump-ir"` and no
`output_file`. Check `ok` and `stdout_truncated`. R0 export and its LLVM
bridge keep their separate formats.

## Qualification and rollback

Check stale consumers, corruption, all input versions, slot reuse,
a user function at ID 513, branches, bottom, bang fusion, unsafe
boundaries, packet input and frame exhaustion. Mutate valid rows
within numeric bounds as well as outside them.
Compare ordinary executable bytes and failures with the previous pair.
Build using B0, reproduce the reader on actual B and C, and test the CLI,
SDK, terminal handling, I/O errors and cancellation. Record source,
arena and output bounds. Each release gate remains mandatory.
Roll out or restore the backend source, seeds, identities, tools and
checks together. An old backend receiving the new request rejects its
magic. Existing source, user ABI, R0 exports, safety policy and public
version require no migration.
