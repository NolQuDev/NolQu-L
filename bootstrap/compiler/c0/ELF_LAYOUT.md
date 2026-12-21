# ADR · Compact x86_64 Linux images for NQAF/13 through /16

**Experimental Core backend.** Small programs reserve up to 6 MiB for
instructions before the shared runtime. Copying all that padding into each
executable makes even a single logical expression expensive to store and
transfer. Keep the virtual addresses used by instructions and descriptors.
Omit whole unused blocks from the file.

## Layout

Let `end` be the exclusive end of emitted instructions relative to
`0x400000`, captured before the relocation pass reuses the cursor. Round
`end + 3 × 56` up to a multiple of 65,536 to obtain `split`. The backend
keeps the block count in arena byte 6819924. With `end ≤ 0x600000`, it fits
in 97 blocks. Only validated /13 through /16 programs with `split < 0x600000` use the
following layout. Let `tail` be the original image extent minus `0x600000`.

| Program header | File range | Virtual address | Permissions |
| --- | --- | --- | --- |
| First PT_LOAD | `[0, split)` | `0x400000` | RX |
| Second PT_LOAD | `[split, split + tail)` | `0xa00000` | RX |
| PT_GNU_STACK | Empty | None | RW, non-executable |

The [ELF header](https://gabi.xinuos.com/elf/02-eheader.html) points to
the three 56-byte program headers at `split - 168`. This address is aligned
to eight bytes and the table fits in the first load, even at an exact fit.
The old header area at file offsets 64 through 175 stays zero. Executable
code still begins at 176. The kernel can also enter the second load for
arena or process argument setup.

Both loads have equal file and memory sizes, ascending virtual addresses and
`p_align = 4096`. Their offsets and addresses agree modulo 64 KiB, including
4 KiB and 16 KiB boundaries. This satisfies the
[ELF segment rules](https://gabi.xinuos.com/elf/07-pheader.html). The
omitted interval has no load segment. No program may rely on reading it.
Keeping the original addresses avoids moving calls, signed displacements,
handler entries or static bytes. The cost is a second load and up to 65,535
bytes of rounding. A single shifted runtime would require new relocations.

The backend writes the prefix and suffix through the existing checked
`output_write` operations. It uses its original 8 MiB output buffer and
does no extra copy of the runtime. Invalid input produces no executable
bytes. A stream error can leave a partial file on a raw descriptor. Check
the process status before using the output. The public wrapper continues
to stage and validate success before publication.

## Impact and verification

Tools should translate an address inside a file-backed load with
`p_offset + (address - p_vaddr)`. The second load starts at file offset
`split`. Offsets reported relative to the image base, such as `0x600c40`
for the shift suffix, are still valid in memory. NQAF/1 through /12 and
/13 through /16 programs without a whole block to omit keep the contiguous layout,
two headers at byte 64 and the original image size. Existing executables
remain usable. Rebuilding a compact /13 program changes its file hash.

| Source | Contiguous bytes | Compact bytes |
| --- | ---: | ---: |
| `fn main(){return !0}` | 6,309,440 | 83,520 |
| `fn main()->!{main()}` | 6,309,463 | 83,543 |
| `fn main(){write("Z")return !0}` | 6,309,473 | 83,553 |

These are deterministic file sizes for the sources shown in both arena
profiles. Inspect the output of `./nqlc --backend canonical app.nql -o app`
with `readelf -lW app`. Repeat with `--compiler-profile`. No inference
about execution time or resident memory follows from file size alone.

**Invariant E13.** Program headers must never overwrite instructions,
expose a writable executable load, hide an invalid entry point or shift a
runtime address. The named `test_generation_never_and_bang_contract` runs
on both rebuilt component pairs. It exercises three code ends around
65,368, all three startup routes, mixed checked and raw-address operations,
65,537 bytes of static output, diagnostics and both failed writes in
each profile. The CLI test also caps file size at one block and checks
that the previously installed output survives a failed second write.
The oracle retains the returning bottom guard checks. Arithmetic, type rules, lexical unsafe permissions,
arena bounds and the x86_64 calling convention are unchanged.

Rollback restores the matching backend source, B0-built seed, SHA-256 pin,
tests and contracts together. Rebuild and requalify the component pairs
after any change to these inputs. The target, bootstrap roots, source
language, wire version and release version stay unchanged.
