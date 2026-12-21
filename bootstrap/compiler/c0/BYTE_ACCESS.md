# Reading immutable bytes

**PROPOSED · Experimental Core C0.42.** This proposal has no assigned RFC
number or formal acceptance. It requires compiler owner review. It can be
qualified only as a matched source, seed, driver and proof set. The public
version and the default reference compiler stay unchanged.

## Problem and scope

C0.41 can pass and return [static bytes](SIGNATURES.md) but can only
observe their payload by writing it to stdout. A program comparing an
argument with a literal, reading a binary header or preparing a message for
stderr has to spell its own byte constants. The original native file reader
uses 22 stores for a 22-byte error message. Two ordinary calls cover length
and indexed access without exposing a pointer or copying the payload.

```text
fn main() {
    let magic = "NQ\x00\xff"
    if bytes_len(magic) != 4 { return 1 }
    return bytes_at(magic, 3) != 255
}
```

The result is zero. Length counts decoded bytes, including embedded zeroes.
These functions do not interpret Unicode, allocate strings, change ownership,
return an address, index the mutable arena or provide slices. This change
introduces no general overload, index syntax or operator.

## Function contract

| Intrinsic | Operands | Result |
| --- | --- | --- |
| `bytes_len(s)` | `bytes` | i64 byte length, including zero |
| `bytes_at(s, i)` | `bytes`, i64 | i64 in 0 through 255 |

Both are exact global fallbacks. A declaration anywhere in the unit shadows
its namesake, even for the wrong arity. Variables and longer names do not
declare a function. The two names resolve independently. Arguments run
once, left to right, in the same system as [all calls](FUNCTIONS.md).
Check arity, then each positional type, including unreachable arguments.
A diverging operand supplies no value and prevents the call from returning.
Bad arity gives C0B-008. An integer in the first position or bytes in the
second give C0B-012 at the offending expression. No implicit conversion.

An executed index must satisfy `0 <= i and i < bytes_len(s)`. Failure
reports C0R-012 at the call and exits 70. A diagnostic failure exits 74.
An empty value has no valid index. Use an explicit length guard before
indexing. A short-circuited expression cannot trap. Type and index checks
also apply inside a lexical `unsafe` block. Access itself grants no
permission for raw addresses or system calls. Balanced is the design
default. This is not a full implementation of the three Safety modes.

## Representation, trust and machine cost

Select wide NQAF/15, dialect 14, only for an actual unshadowed access call.
A [local buffer intrinsic](LOCAL_BUFFERS.md) takes priority and selects /16,
which retains the static access rules.
This choice applies to every function, including earlier unannotated ones.
For example, `fn main(){if 1{return bytes_len("A")}}` returns 1. The
backend checks both ends of each function name and the lexical position
of its start. Declarations start at top level and calls in body code.
Quoted bytes and either kind of line comment cannot supply a name.
Resolve declarations before fallback and require an unshadowed access call for
/15. Earlier dialects never resolve the new fallbacks. A forged header
alone cannot opt in. Keep /14 record sizes, annotation flags, source
constraints, postorder, caller arity, ownership, bottom and permission
checks. This is an internal format. The backend verifies structural and
type invariants, not a complete source reparse.

The call receives one immutable descriptor in rdi. Length reads the u64 at
+8. Indexing compares the full unsigned rsi against that length, rejecting
negative i64 values as well as one-past, before reading the payload. The
byte load zero-extends into eax. Both return in rax. Neither uses a heap,
mutates a descriptor nor acquires the arena. The static payload lives for
the life of the program. An arbitrary raw syscall can invalidate process
memory, which remains a caller obligation.

The x86_64 Linux helpers at image offsets 0x600b20 and 0x600b30 share the
existing RX runtime. The error suffix begins at 0x600ba0. Leave the write
adapter at 0x600b00, shift handler at 0x600b80 and bottom guard at
0x600c00 intact. The mapped profile preserves r14 through fault cleanup.
A caller pays normal argument and call overhead. The successful operation
has fixed work independent of payload length. An explicit loop copying n
bytes still costs n accesses and n stores. Measure sizes and execution on
the same host before drawing performance conclusions.

## Alternatives, validation and deployment

A bulk copy could simplify transfer but would require a destination,
capacity and write-failure contract even for read-only comparisons.
A raw address would lose the descriptor boundary. Index syntax would
extend the grammar before arrays and slices have an agreed design.
Ordinary calls cost more per byte than a bulk transfer and may be shadowed.

**Invariant B15.** The backend requires a bytes descriptor for each
access and emits a bounds check for every indexed access. It rejects
truncated and non-code name anchors. These checks do not prove that every
AST node corresponds to an arbitrary replacement source. Regenerate the
packet after source changes. Test an independently encoded
wire, both profiles, both helper names, shadowing, scalar substitutions,
unselected paths, integer extremes, effects and mixed raw code. Inspect
the ELF and branch targets. Compare older source, wire and output bytes,
including compiler sources. Rebuild both components with B0 and exercise
the contract on B and C, then verify the host reports and the CLI example.
Preserve all earlier tests. This does not qualify Full Compiler, formal
self-hosting or Verified nqlc.

Upgrade both components together. Older readers reject /15. Existing user
functions need no changes. To roll back, restore the preceding matched set
and retain the failing evidence. Programs using the intrinsics need the
new pair or explicit byte constants on the old pair. A bulk operation or
dynamic byte view needs its own evidence and design.
