# NolQu-L Compatibility

## Canonical source files and internal framing

The public canonical driver and `compile-source.sh` take source text.
A file with a binary NQSC prefix could previously select the larger arena
without a command-line request. Remove the 16-byte header and request
`--compiler-profile` for that source. Tools speaking NQSC/1 directly to
the frontend may keep doing so. Existing executables, runtime interfaces,
the reference compiler and compiler seeds are unchanged.

The wrapper requires `head -c` and a private workspace with room for up
to 262161 bytes of staged input alongside the AST. Restoring the previous
wrapper reintroduces unbounded staging and the profile-selection defect.

## C0.43 development compatibility

[Local buffers](../../bootstrap/compiler/c0/LOCAL_BUFFERS.md) add four
function names. A previously unresolved call may become valid. A global
user function of the same name still wins regardless of order or arity.
Existing local identifiers, operators and function signatures keep
their meaning. No pointer, object format or external ABI is added.

A unit using a new intrinsic selects NQAF/16, dialect 15. Install the
matched pair, readers and driver together. An older backend cannot
process this format. Retain the earlier source spelling when targeting
an older compiler. Replace mutable local storage with separately checked
arena offsets if required. Regenerate component evidence after any change.

## C0.42 development compatibility

A call to the new [byte intrinsics](../../bootstrap/compiler/c0/BYTE_ACCESS.md) selects
NQAF/15 dialect 14. Operators, user declarations and earlier wire formats
keep their meaning. A previously unresolved call with either name can now
compile. A matching user declaration, including one of the wrong arity,
still suppresses that intrinsic. Earlier readers reject /15. Rebuild both
components and update the driver and proof tools together. To roll back,
restore the preceding matched set and remove calls to the new intrinsics.
Existing executables do not require a loader or ABI change.

## C0.41 development compatibility

Use the experimental frontend and backend together. [Typed signatures](../../bootstrap/compiler/c0/SIGNATURES.md)
select NQAF/14 dialect 13, which earlier readers reject. Unannotated functions
keep i64 parameters and results. A previously invalid explicit `-> i64` is now
accepted. Existing `-> !` stays a bottom result and `!=` stays a comparison.
No new names are reserved. `C0B-012` now describes known type mismatches in
/12 through /14. Tools can match the diagnostic ID, location and exit status.
Older calls keep their aggregate location. In /14 an incompatible argument
points to the root of its expression. Require the signature oracle on both
regenerated pairs. Previous receipts still
describe their original inputs. Rebuild both components or restore both
with the matching proof scripts and pins. The release and R0 stay unchanged.

## Canonical Target

The first canonical target is x86_64 Linux ELF64. `hex0.seed` uses raw Linux
syscalls and runs directly on x86_64 Linux or under `qemu-x86_64` on another
Linux architecture.

Reconstructing the seed from its auditable text manifest uses Bash and
`sha256sum` as explicit host verification tools. They are not compiler stages.

## Reference Compiler R0

Current source programs use Reference Compiler R0 and commonly require:

- `nasm`
- `x86_64-linux-gnu-ld` or compatible `ld`
- `qemu-x86_64` on non-x86_64 hosts

This remains the best-supported user path until the canonical compiler reaches
equivalent language coverage.

## Legacy LLVM Compatibility

Some existing commands and tests additionally require Python, Clang, and LLVM.
Those paths are frozen compatibility tooling. They are not canonical NolQu-L
dependencies and are not a portability target for future bootstrap stages.

## Compatibility Rule

Valid R0 programs and tests remain protected while canonical stages are added.
Any intentional breaking change needs an explicit migration, updated tests,
and a documented architectural reason.
