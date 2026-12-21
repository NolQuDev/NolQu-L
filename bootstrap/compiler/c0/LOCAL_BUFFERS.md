# Fixed local byte buffers

**PROPOSED · Experimental Core C0.43.** This design and its internal
representation decision require compiler owner review. No formal RFC
number, language stabilization, release or new safety mode is implied.

## Problem, goals and limits

Two functions using the same scratch offset in the global byte arena can
overwrite one another. Even a routine called recursively needs separate
scratch space. A local byte sequence should have a visible bound, a single
owner and automatic end of life. An immutable bytes literal remains a
different type. Existing arena offsets, system calls, type annotations,
calling conventions and user-defined functions keep their meanings.

This experiment covers fixed-size storage inside a single function. It
does not introduce a heap, general borrowing, slices, user-defined cleanup,
new ABI arguments, a pointer conversion or a way to pass a buffer to a
system call. It does not implement the full language memory model.

## Source contract

```text
fn main() {
    let digits = buffer(2)
    buffer_set(digits, 0, 48)
    buffer_set(digits, 1, buffer_get(digits, 0) + 1)
    return buffer_get(digits, buffer_len(digits) - 1)
}
```

This returns 49. A value copied out as an integer can be used in either
programming path. For example, `byte_store(0, buffer_get(digits, 0))`
copies one byte into the explicit arena. It gives no address to that arena
or to a function expecting an integer. Existing permission checks still
apply to the destination.

| Form | Contract |
| --- | --- |
| `let name = buffer(N)` | The initializer is a direct call with one positive integer literal, 1 through 4072 inclusive. Grouping parentheses are transparent. Each execution initializes exactly N zero bytes. |
| `buffer_len(name)` | Return N as i64. |
| `buffer_get(name, i)` | Require i64 index. Return the unsigned byte as i64. |
| `buffer_set(name, i, v)` | Require i64 index and value. Store the low eight bits of v and return integer zero. |

Global user functions, even later declarations and wrong arities, shadow
each of the four intrinsic names independently. A binding name is not a
function definition. No new keyword or type spelling is reserved.

A local buffer is a distinct, inferred, noncopyable type. The only way to
produce one is that initializer. Only the first argument of the last three
intrinsics can consume a read of the binding. No assignment to the owner,
copy, return, scalar operation, discarded buffer expression, use after
lexical scope or passage to a user function is permitted. This includes
unreachable code. A diverging expression still produces no value, even
in an argument. All arguments must be well typed. An owner cannot be
reassigned even by a diverging expression.

Calls evaluate arguments once in normal order before entry. A diverging
argument stops the call. Skipped branches do not touch storage. An index
outside `[0, N)`, including a negative integer, fails before the read or
write. C0R-013 reports the call site and suggests `buffer_len`. The shared
fatal path exits 70, or 74 if writing the diagnostic fails. All checks
remain active inside `unsafe`. The Core profiles do not implement three
independently selectable Balanced, Safe and Unsafe policies.

## Internal representation decision

Keep the validated wide 32-byte header and rows. Select NQAF/16, dialect
15, only when a call survives the global shadow check. Retain shorter
forms for older sources. Earlier transports cannot select these intrinsics.
A /16 packet must resolve at least one. Validate name anchors, arity, call
prefix ownership and lexical bindings before using internal metadata.
Never take a pointer, size or frame position from a wire flag. Verify the
complete run of decimal digits and the immediate declaring row before
calculating a reservation. Check the argument against source bytes
starting at the end of the constructor name. Allow only grouping,
whitespace and comments around the literal. Reject digits in quoted
text or comments and references to another expression. The argument
row must point to the closing parenthesis of the call, including when
the decimal has its own grouping parentheses. A monotone
cursor visits disjoint constructor arguments in source order, so this
pass takes linear time in the row count plus source length. The
read-only NQIL/1 projection labels type 4 as `buffer` and identifies tags
525 through 528 in the table order. A numeric user ID is never a tag.

Reserve one eight-byte length word and `ceil(N / 8)` payload words per
declaration, starting at rbp minus 4096 and growing upward. Keep locals
and postorder temporaries at the high end. The sum of all reservations in
one function, its fixed slots and its peak temporary count must fit 512
words. The frame does not grow. Branches count separately. A function
can run out of space before reaching the individual limit. The smallest
useful owner can hold at most 4072 bytes when only one local and one
temporary are needed. Nested calls use different frames. When buffer
reservations exceed the remaining budget, C0B-007 reports the 4096-byte
frame limit and suggests reducing buffer sizes or local values.

Use a private LEA at the constructor site and an internal helper to write
the length and clear N bytes. Construction is linear in N. Length is one
load. Access checks use one unsigned comparison and a conditional branch.
There is no allocation or cleanup call at scope exit. The binding becomes
inaccessible at block exit and the stack releases the frame on return.
This is lifetime enforcement, not secret erasure. Loop iterations re-use
the same reservation after clearing its payload. A fault terminates the
process. No checked operation permits a reference to outlive the frame.
Arbitrary machine operations remain subject to their existing obligations.

## Alternatives, validation, rollout and rollback

A shared bump allocator requires an exhaustion policy and restoration at
all exits. A dynamic stack adjustment would change alignment and the
bounded recursion calculation. Fixed reservations simplify both proofs
at the cost of rejecting some disjoint scopes. Full borrowing, cleanup
of external resources and wider sizes need separate decisions.

Qualify both source profiles with direct wire rejection, scalar and
immutable bytes regressions, lexical shadowing, recursion, loop reuse,
side effects, out-of-range diagnostics and instruction checks. Compare
older outputs, including user functions with the new names. Check
generation agreement, resource ceilings, tooling and proof identities
with the same pair. Keep the current public version. To roll back,
withdraw the matched sources, seeds, readers, driver and proofs together.
Replace buffer uses with explicit, disjoint arena ranges or immutable
input as appropriate before using an older compiler. Existing well-formed
programs require no migration.
