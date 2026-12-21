# NolQu-L Reference 1.0.2a1

This document describes the Reference Compiler R0 surface. Current project
metadata is `1.0.0-alpha.2`, channel `dev`; historical `1.0.2a1` descriptions
do not define the active version.

It does not treat every parser feature as equally stable. For the official status split, see [CORE_LANGUAGE.md](CORE_LANGUAGE.md) and [FEATURE_STATUS.md](FEATURE_STATUS.md).

The inherited `1.0.2a1` reference label identifies the historical R0 manual.
The broad syntax below describes the R0
reference surface. Canonical C0 is a smaller experimental subset; its C0.35
bitwise extension has independent review and exact-pair qualification gates. See [BITWISE.md](../../bootstrap/compiler/c0/BITWISE.md).

## Status Guide

- `core`: intended to stay stable and readable
- `experimental`: implemented, but still allowed to change
- `syntax-only`: recognized by the compiler, but not yet a complete language contract

## Core Syntax

### Comments

NolQu-L supports line comments with `#` or `//`, and non-nesting block comments with `/* ... */`. Comments have no runtime cost.

```txt
// file comment
print 1 // trailing comment
# shell-style comment
/* block comment
   over multiple lines */
```

### Values

Core value kinds:

- integers, written in decimal, hexadecimal (`0x...`), or binary (`0b...`); `_` may separate digits
- strings

### Variables

Declaration:

```txt
var x = 10
var y = x + 3
```

Assignment:

```txt
x = 20
x += 1
x -= 1
```

Compound assignment operators (`+=`, `-=`, `*=`, `/=`, `%=`) are integer
arithmetic only. String concatenation stays explicit with `x = x + "text"`.

### Print

```txt
print 123
print x
print "hello"
print 1, x, "hello"
println
println "hello"
```

`print` may contain multiple comma-separated items. Each item is emitted in source order using the existing integer or string print path.
At least one print item is required.

`println` uses the same item rules as `print`, but also appends one extra newline after all items. A bare `println` prints only that newline.

### Expressions

Supported arithmetic:

- `+`
- `-`
- `*`
- `/`
- `%`

Supported integer bitwise operators:

- `&`
- `|`
- `^`
- `<<`
- `>>`
- unary `~`

Shift counts follow x86-64 integer shift behavior: only the low 6 bits of the
count are used, equivalent to `count & 63`.

That masked-count rule belongs to R0. Canonical C0.37 instead checks the full
i64 count in0..63 and diagnoses an executed invalid count with C0R-010/70.
`<<` discards high bits; `>>` sign-extends. Both operands evaluate eagerly,
left to right exactly once. See [SHIFTS.md](../../bootstrap/compiler/c0/SHIFTS.md)
for NQAF/10 and qualification.

 The C0.35 extension adds only `&`, `^`, `|` and
prefix `~`, acting on all 64 bits with signed i64 results and no bitwise
overflow fault. Binary operands evaluate eagerly, left to right, once each;
NOT evaluates once. Checked arithmetic inside operands retains its fault order.
Only a directly owning NEGATE permits the INT64_MIN literal magnitude; NOT
does not enlarge the literal range.

Canonical C0.38 adds eager signed `%`: the nonzero result has the dividend's
sign, and zero divisors or INT64_MIN%-1 fault with located C0R-001/70. This
checked-quotient policy and independent /11 validation are defined in
[REMAINDER.md](../../bootstrap/compiler/c0/REMAINDER.md); it does not change R0.

Experimental C0.43 precedence, highest first, is calls/grouping, right-associative
prefix `-`/`~`/`not`/`!`, `*`/`/`/`%`, `+`/`-`, `<<`/`>>`, relational, equality,
`&`, `^`, `|`, `and`, `or`. Binary operators associate left.
Thus `6&3==2` means `6&(3==2)`. R0 keeps its shared
bitwise/additive level. Mixed unparenthesized expressions are not a valid
differential oracle; overlap comparisons require fully parenthesized expressions
within common defined semantics. The [C0.35 contract](../../bootstrap/compiler/c0/BITWISE.md)
defines NQAF/8, compatibility and qualification; it adds no R0 behavior change.

Example:

```txt
var x = (2 + 3) * 4
var mask = 0xff
var flags = 0b1010_0101
```

Boolean literals are integer values, not a separate runtime type:

- `true` lowers to `1`
- `false` lowers to `0`

### Conditions

Supported comparison operators:

- `>`
- `<`
- `==`
- `!=`
- `>=`
- `<=`

Canonical experimental C0.36 accepts logical expressions in all expression
positions. Zero is false, any other i64 value true; `and`, `or` and prefix
`not` produce exactly 0/1. `and` binds below bitwise OR and above `or`; `not`
shares the right-associative prefix level with `-`/`~`. Both operands are
statically checked, and runtime evaluation skips the unneeded RHS. The exact
logical words are newly reserved in Core source. R0 condition grammar below
retains its historical scope; see the
[Core contract](../../bootstrap/compiler/c0/SHORT_CIRCUIT.md).

Condition clauses may be combined with `and` and `or`. They short-circuit from
left to right, so skipped clauses do not run their expressions. A leading `not`
inverts the condition result.

Example:

```txt
if x == 10 {
print 1
}
```

### Passing static bytes in canonical Core

The experimental [C0.41 compiler](../../bootstrap/compiler/c0/SIGNATURES.md)
accepts `i64` and `bytes` on parameters and results. An omitted type is
`i64`. An explicit inhabited annotation selects NQAF/14 unless the unit
also needs the byte operations below.

```text
fn main() -> i64 {
    let count = write(label(!0, "go\n"))
    return count != 3
}

fn label(ready: i64, name: bytes) -> bytes {
    if ready { return name }
    return "wait\n"
}
```

Run `./nqlc --backend canonical --run examples/canonical/label.nql`.
The caller passes the value `1` and an immutable three-byte label. The
descriptor remains valid when the helper returns. The program prints `go`
followed by a newline and exits with status 0. Substituting `3` for the
label produces `C0B-012` at the second argument with `expected bytes, got i64`.
Use `!count` to test a zero count. Negating the label itself produces
`expected i64, got bytes` because the operator tests an integer.

The same rule applies inside a lexical `unsafe` block. A call to
`byte_address(0, count)` still needs explicit authority and a checked span.
Substituting `label(1, "go")` for `count` fails the integer requirement even
there. Static descriptors cannot be passed as addresses. Use `-> !` only
for a result that never returns to its caller.

### Reading static bytes

```text
fn main() -> i64 {
    let header = "NQ\x00\xff"
    if bytes_len(header) != 4 { return 1 }
    return bytes_at(header, 3) != 255
}
```

The program returns zero. The zero byte is part of the payload. Indices
start at zero and each read returns a value in 0 through 255. A negative
index, an index at the length or any index into `""` faults with
`C0R-012`. For example, `bytes_len(s) and bytes_at(s, 0)` skips the
load on an empty value. Use `and` to guard a load, since `&` evaluates
both sides. The [two calls](../../bootstrap/compiler/c0/BYTE_ACCESS.md) need no
`unsafe` block. A user function with either name takes precedence.

### Local byte buffers

Use `let b = buffer(3)` for a mutable sequence of three zeroed bytes.
The size is an integer literal from 1 to 4072. The combined reservations,
locals and temporaries must also fit the function's 4096-byte frame.

```nql
fn main() {
    let b = buffer(3)
    buffer_set(b, 2, 511)
    if buffer_len(b) != 3 { return 1 }
    return buffer_get(b, 2) != 255
}
```

The example exits with zero. A store writes the low eight bits and
returns zero. A load returns an i64 from 0 to 255. Indexing starts at
zero. An invalid index faults with `C0R-013`, even in an unsafe block.
A loop initializes a fresh zeroed value whenever it reaches the declaration.

Only `buffer_len`, `buffer_get` and `buffer_set` may consume the owner,
in their first argument. Keep the binding local. Copying, reassigning,
returning or passing it to another function gives a compile error.
To send a byte across a function boundary, pass the result of
`buffer_get`. A user function of the same name overrides an intrinsic.
See the [hex formatter](../../examples/canonical/hex_byte.nql) and the
[representation and lifetime rules](../../bootstrap/compiler/c0/LOCAL_BUFFERS.md).

### Using `!` in canonical Core

Select the experimental C0.43 frontend and backend with `nqlc --backend canonical`.

| Form | Meaning | Example |
| --- | --- | --- |
| `!x` or `not x` | Evaluate an `i64` once. Zero gives `1` and every other value gives `0`. | `!2` gives `0`. Use `~2` for the bitwise complement, `-3`. |
| `!!x` | Apply two prefix negations to normalize an `i64` to `0` or `1`. | `!!128` gives `1`. |
| `a != b` | Compare two `i64` values for inequality. `!=` is one token. | `1!=!0` means `1 != (!0)` and gives `0`. |
| `fn f() -> !` | Declare a function with no normal return. The compiler checks the body, including forward calls. | `fn idle() -> ! { while 1 {} }` |

The built-in `write` returns an `i64` byte count. `!write("")` gives `1`.
`!!write("\0")` writes one NUL byte and gives `1`. Applying `!` directly to
`""` produces the type diagnostic `C0B-012`. For `x!` and `x!!`, the
parser points to the first misplaced `!` with `C0P-007`. Write `!x` for
negation or `!!x` to normalize an integer. To compare two values, write
`x != y` with adjacent punctuation. In `x!==y`, the lexer consumes `!=`
first, so the extra `=` receives the missing-operand diagnostic `C0P-006`.

In NQAF/13, a chain such as `!!x` or `!not x` uses one full-width truth
test. The operand still runs once. For example, `!!write("ok")` writes
two bytes once and returns 1 on success. Earlier formats keep their
original code for `not not x`.

Use parentheses to negate a comparison. With `a = 2` and `b = 1`,
`!(a != b)` gives 0, while `!a != b` compares 0 with 1 and gives 1.
In NQAF/13 the compiler emits `!(a < b)` as `a >= b` and `!!(a < b)` as
`a < b`. Both operands still run once, left to right, when both return.

In `if !busy and !failed { return 1 }`, a nonzero `busy` skips the test of
`failed`. A zero `busy` lets the second test decide. Prefixes on either
side of `and` or `or`, or directly in an `if` or `while` condition, can use
the existing truth test. The compiler still checks the types and permissions
of skipped code.

[Logical guards](../../bootstrap/compiler/c0/NEVER.md#negation-in-conditions-and-logical-expressions) ·
[Negating a comparison](../../bootstrap/compiler/c0/NEVER.md#negating-a-comparison) ·
[Machine costs](../../bootstrap/compiler/c0/NEVER.md#cost-of-testing-and-normalizing-an-i64)

A call to `idle()` produces no value. In `1 or idle()`, short-circuit evaluation
returns `1` without making the call. A body declared `-> !` that can fall through
or explicitly returns an `i64` receives `C0B-013`. In the same NQAF/13 unit,
`fn idle() -> ! { while !0 {} }` is valid. The compiler can prove a guard
from a decimal literal and repeated `!` or `not`. For `while !x {}` a parameter
can change the outcome, so a function ending there still needs to account
for a possible exit. Recursive calls remain subject to the runtime depth limit.

In NQAF/13 the same literal rule applies to `if`. A function ending with
`if !0 { return 23 }` returns 23. With `if !256 { return 23 }` the condition
is false, so the function needs a result on the path past the conditional.
Both branches still undergo type, name and permission checks. A call in a
guard runs with its usual effects.

When `stop()` is declared `-> !`, the expression `!0 and stop()` always
calls it. C0.40 still gives the `and` expression type `i64`, so writing
`return !0 and stop()` inside another `-> !` function reports `C0B-013`
at `return`. Write `stop()` directly when the call is unconditional.
For a conditional call, account for every path where the condition is
false. The diagnostic at a closing brace means execution could reach
the end of the function.

The choice between `!` and `not` can matter when a function ends at an
`if`. A prefix `!` or a result declaration `-> !` selects at least NQAF/13
for the whole source file. Inhabited annotations select at least /14.
An unshadowed static byte access call selects at least /15. For example,
`fn main(){return !bytes_len("")}` selects /15. A buffer intrinsic brings
the file to /16. Versions /13 through /16 share
the flow rules. Compare these three files independently.

| Complete source | Canonical compiler result |
| --- | --- |
| `fn main() { if !0 { return 23 } }` | The C0.40 return checker proves the guard is true. The program exits with status 23. |
| `fn main() { if not 0 { return 23 } }` | The earlier format applies its existing return rule. Compilation stops at the closing brace with `C0P-004`. |
| `fn main() { if not 0 { return 23 } return 0 }` | The explicit fallback supplies a return on both paths. The program exits with status 23. |

In a file that already uses `-> !`, the C0.40 checker also proves the
`not 0` guard. The existing `!=` operator and exclamation marks in
comments or byte literals do not select NQAF/13.
[Core type and machine contract](../../bootstrap/compiler/c0/NEVER.md)

The status-byte example reads one byte and compares bits 0 and 7. Normalization
lets it recognize that both bits are set in `0x81`. It exits `0` for agreement,
`1` for disagreement, or `2` at EOF. [Runnable source](../../examples/canonical/status_bits.nql)

```sh
printf '\201' | ./nqlc --backend canonical --run examples/canonical/status_bits.nql
```

### Blocks

Blocks use braces:

```txt
if x > 0 {
print x
}
```

### Control Flow

#### If / Else

```txt
if x == 1 {
print 7
} else if x == 2 {
print 8
} else {
print 9
}

if x == 1 {
print 7
} elif x == 2 {
print 8
}
```

#### While

```txt
var i = 0
while i < 3 {
print i
i = i + 1
}
```

### Functions

Core function support:

- positional arguments
- return values
- local variables
- recursion
- module-qualified calls still require `()` after the function name
- module-qualified calls must name a declared module

Declaration:

```txt
func add(a, b) {
return a + b
}
```

Call:

```txt
print add(2, 3)
add(2, 3)
```

Local variables:

```txt
func foo(a) {
var x = a + 2
return x
}
```

Current scope rule:
- locals are function-scoped
- blocks like `if`, `else`, `while`, and `for` do not create a new nested lexical scope yet

Recursion:

```txt
func fact(n) {
if n == 0 {
return 1
}
return n * fact(n - 1)
}
```

## Current Semantic Rules

These are the current language semantics that matter most when writing real NolQu-L programs.

### Local Scope

- local variables are function-scoped
- `if`, `else`, `while`, and `for` do not create a new lexical local scope yet
- redeclaring the same local name later in the same function is a compile error

Example:

```txt
func scope_demo() {
if 1 == 1 {
var y = 7
}
return y
}
```

### Loop Control

- `break` exits the current loop
- `continue` skips to the next loop iteration
- for `for` loops, `continue` still performs the loop increment before the next iteration starts
- `for` ranges require both a start expression and an end expression
- `if` and `while` conditions require explicit comparison expressions
- non-empty `return` statements require an explicit expression
- `error` currently accepts either no payload or a string literal payload
- `func`, `module`, and `import` declarations require explicit names
- `func`, `module`, `try`, and `catch` bodies require explicit `{ ... }` blocks
- function parameter items require identifier names
- module-qualified function calls require an identifier name after `.`
- chained call/index/member access after an expression factor is not supported yet

### Function Calls

- arguments are positional
- return values come back as normal expression values
- recursion is supported and treated as part of the core function model
- the current parameter limit is `16`
- arrays can be passed as ordinary function values
- nested function calls inside an argument list are supported
- arguments are currently evaluated from left to right
- left-to-right evaluation also applies when argument expressions recurse or mutate array/global state
- zero-argument functions and calls are supported
- array arguments currently behave as shared values: mutating the array inside a function is visible to the caller
- both call arguments and function parameter lists require explicit comma separators
- malformed argument lists with missing items or trailing commas are compile errors

Current argument-model boundaries:

- no default arguments
- no named arguments
- no variadic arguments
- wrong argument count is a compile error

## Experimental Features

These features exist in the current compiler, but should not be treated as fully frozen language surface yet.

### Arrays

Array literal:

```txt
var a = [1,2,3]
```

Array access:

```txt
print a[1]
```

Append and remove from the end of an array:

```txt
push(a, 4)
var last = pop(a)
```

Status:

- implemented
- useful
- not yet treated as the smallest protected core surface

### For

Current syntax:

```txt
for i in 0..3 {
print i
}
```

Status:

- parser/compiler support exists
- not yet promoted to core language

### Try / Catch

Current syntax:

```txt
try {
error "boom"
} catch {
print 7
}
```

Status:

- implemented in the compiler
- not yet promoted to core language
- `catch` is currently required after `try`
- `error` is only valid inside an active `try`

## Syntax-Only Or Incomplete Features

### Modules / Imports

Basic syntax exists:

```txt
module math {
func add(a, b) {
return a + b
}
}
```

Status:

- module/import syntax exists
- imports are not yet a complete stabilized module system
- duplicate module names are rejected

## Errors

Parse and undefined-variable errors are reported with line and column numbers. On parser error, the compiler exits non-zero.

Experimental backends and bridge tooling may have narrower feature support and their own diagnostics while they are still converging on the core compiler path.

## Calling Convention

The current NolQu-L ABI is intentionally simple:

- arguments are pushed on the stack by the caller
- the callee creates an `rbp` stack frame
- parameters are read from positive `rbp` offsets
- locals are stored at negative `rbp` offsets
- return value is placed in `rax`

This ABI remains intentionally minimal because that fits NolQu-L's "simple and close to the machine" philosophy.
