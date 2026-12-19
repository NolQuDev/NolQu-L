# Inspecting the canonical syntax tree

**PROPOSED · Experimental Core tool.** The compiler owner reviews the reader,
wrapper, CLI and tests together. The output is for people debugging a program
or a compiler change. It has no stable interchange guarantee.

## Use

```sh
printf '%s' 'fn main(){return 7}' > seven.nql
./nqlc --backend canonical --dump-ast seven.nql
```

```text
NQAF/1 dialect=1 profile=0 source=19 tokens=8 nodes=3 root=3
1 Decimal kind=5 flags=0 span=17+1 left=0 right=0 next=0 result=0+0
2 Return kind=32 flags=0 span=10+6 left=1 right=0 next=0 result=0+0
3 Unit kind=33 flags=0 span=0+2 left=2 right=0 next=0 result=0+0
```

Start at the root ID. Its left link points at the return statement, whose
left link points at the decimal. The decimal's anchor is the byte at offset
17. The [frontend](FRONTEND.md) defines allocation order and anchor spans.
Links are one-based IDs. Zero denotes an absent link. The meaning of
`left`, `right` and `next` depends on the node kind. A call's left link
can lead to an [argument list](FUNCTIONS.md). Follow `next` to see successive
statements, including control delimiters.

The header reports the internal wire version, dialect, profile, byte length
of source, token count excluding EOF, node count and root ID. Each following
line contains the ID, kind name and number, flags, anchor, links and result
annotation. Offsets start at zero and lengths count bytes. The dump omits
source contents and paths. Literal contents, comments and control characters
cannot insert terminal commands into the table. Diagnostics still name the
input file.

For `fn main() -> i64 { return !bytes_at("A",0) }`, look for `NQAF/15`,
a function node with `flags=3` and `result=10+6`, and a `Not` node with
`span=26+1`. The result span covers the explicit annotation. Zero plus
zero means no result annotation. Parameter and return flags follow
[SIGNATURES.md](SIGNATURES.md). Both `!` and `not` produce kind 54.
Their spans remain distinct. The comparison `!=` has its own kind 25.

## Decision and boundaries

The reference driver's textual outline cannot expose the exact postorder
records, operator binding, source offsets or type annotations of the Core
frontend. The canonical driver retains the frontend stream and sends it
through the pinned semantic backend. It discards the executable bytes from
this check. A syntax, type or backend error prevents inspection. No user
program runs, including on a valid source with raw operations or a runtime
fault. A successful dump makes no claim about runtime behavior.

After validation the wrapper builds [inspect_ast.nql](inspect_ast.nql) with
the same two Core components. It checks the reader's source hash and the
fresh ELF hash against reviewed constants before executing the reader in
the private workspace. The reader is an ordinary Core program. No reader
binary ships in the tree. This exercises typed helpers, immutable bytes,
logical bang and checked stream I/O without another host parser, an
assembler or a change to the machine foundation. The default compiler,
ordinary builds, program ABI and Safety boundaries stay unchanged.

Alternatives included a second host parser, a new mode inside the backend
and distributing an executable. Each would introduce a second syntax model,
change a bootstrap component or require another installed binary. Rebuilding
the reader costs two additional compiler invocations and one reader process
for each dump. This tradeoff keeps the tool optional. A cached reader would
need separate invalidation and trust rules.

## Resource and failure contract

The checker and reader run sequentially. The reader consumes NQAF/1 through
/15. It reads up to 32 KiB per batch and retains a single line at arena
offset 32768, within the default 64 KiB arena even for a source checked with
`--compiler-profile`. The longest label is 13 bytes. With at most ten decimal
digits per field, a row is under 256 bytes. The reader skips the bounded
source section and walks records in wire order without recursion or an
input-sized allocation. It writes once per line. Time and dump size grow
linearly with source bytes and nodes. A large tree can produce several MiB
of text. The wrapper retains the checked stream and uses disk for reader
compilation and its private ELF. The temporary filesystem must support
execution on a native x86_64 host.

The low-level reader checks framing, caps, reserved fields, link bounds,
spans and the final root. It relies on the backend for ownership, ordering,
typing and semantic checks. Never use this formatting tool alone to attest
a wire stream. A malformed stream or I/O error can leave partial text with
a nonzero status. Check the status before consuming a dump. A pin mismatch
fails before running the reader. The pins detect drift within a trusted
installation. Replacing the wrapper or controlling its tools is outside
that guarantee.

Compiler diagnostics name the inspected source. Build or runtime errors
inside the reader name `inspect_ast.nql`. For example, a write to a
read-only descriptor reports C0R-006 at the reader's output operation and
returns 74. Files and pipes receive the reader stream directly. For terminal
stdout the outermost driver stages the text in its private directory, then
uses the host's `cat` to copy it from the invoking process group. A failed
terminal copy returns 74, including a read error in the staged file.
The shell waits interruptibly and reaps this single child on cancellation
even when stdout and stderr share a full terminal. Budget disk space for
the complete dump. TOSTOP still suspends a background job until its owner
brings it to the foreground. The driver does not change terminal settings
or assign the foreground group. A separate interruptible formatter also
delivers compiler diagnostics, including a reader pin mismatch. The
supervisor also delivers hash failures, verbose progress and timings by
interruptible writes. The parent measures elapsed time. Failure to print
optional progress or timing leaves the compiler or program status intact.
Compiler diagnostics are delivered before a terminal copy. A required
diagnostic stage must remain a readable regular file even when empty.
The formatter counts the private file's bytes with GNU `stat` in the C locale.
It emits a final unterminated line once. A read failure with bytes still
missing returns 74 without repeating the previous line. During cancellation,
the original signal status takes precedence. Each final report of residual files uses GNU
coreutils `timeout` in the foreground with a one-second write budget.
A stalled descriptor may lose that report. The driver still reaps its own
worker and attempts cleanup. Exit 74 from a failed terminal copy includes
a short diagnostic when stderr is writable.

With MCP, call `compile_nql` with `backend="canonical"` and
`flags="--dump-ast"` and omit `output_file`. This mode publishes no
artifact. Check both `ok` and `stdout_truncated` before using the text.
For large trees redirect the CLI's stdout to a file instead.

## Compatibility, qualification and rollback

Previously the canonical driver rejected `--dump-ast`. It now accepts one
source and writes to stdout. It rejects combinations with `-o`, `--run`
and `--check`. Dry run prints the wrapper command without executing it.
No migration is required for ordinary compiles. The R0 outline remains
available through the original default command.

Build the reference driver with `make compiler` before running the complete
CLI suite. Run `tests/compiler/test_canonical_ast.py` with Python 3 for independent
record checks and `tests/compiler/test_canonical_cli.py` for CLI behavior,
pin failures, cleanup and relocation. Verify the generated reader with the
matched A, B and C pairs before updating a pin. Compare both the reader ELF
and the text it emits for the same wire inputs. If a later format or emitter
changes, review the new bytes and rerun the same tests. Never refresh an
expected hash merely to make verification succeed. To roll back, restore
the preceding wrapper, canonical driver and tests as a set. No program
or compiler seed migration is necessary.
