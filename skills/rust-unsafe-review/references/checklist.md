# Unsafe review checklist

## Per-site checklist

For each unsafe block, answer every question that applies, in the SAFETY comment:

**Pointers**
- [ ] Non-null and pointing to a live allocation for the whole access?
- [ ] Properly aligned for `T` (or `read_unaligned`/`write_unaligned` used)?
- [ ] Points to an initialised, valid `T` (no invalid enum discriminant, `bool` is 0/1,
      `char` is a scalar value, references are non-null and aligned)?
- [ ] Aliasing: while a `&mut T` exists, no other reference or pointer access to that
      memory; while `&T` exists, no writes (unless inside `UnsafeCell`)?
- [ ] Provenance: the pointer was derived from the allocation it accesses (no int-to-ptr
      round trips without `with_exposed_provenance`)?

**Slices and Vec**
- [ ] `from_raw_parts(ptr, len)`: `len * size_of::<T>() <= isize::MAX`, all `len` elements
      initialised, memory not mutated for the slice's lifetime?
- [ ] `Vec::from_raw_parts`: pointer came from a `Vec<T>` with the same `T`, capacity and allocator?
- [ ] `set_len(n)`: elements `0..n` initialised and `n <= capacity`?
- [ ] `get_unchecked(i)`: `i < len` proven by a check the optimiser cannot remove?

**Initialisation**
- [ ] `MaybeUninit::assume_init`: every byte the type needs is written?
- [ ] `mem::zeroed::<T>()`: all-zero is valid for `T` (not for references, `NonNull`,
      `Box`, function pointers, most enums)?
- [ ] No `mem::uninitialized` (deprecated; UB for almost every type)?

**Transmute**
- [ ] Same size (compiler checks) and the bit pattern is valid for the target type?
- [ ] Not transmuting between references with different lifetimes or mutability?
- [ ] Could `from_bits`/`to_bits`, `from_ne_bytes`, `as` casts, `bytemuck::cast` do it safely?

**Traits**
- [ ] `unsafe impl Send`: moving the value to another thread cannot create unsynchronised
      shared access (no `Rc`, no raw pointer into thread-local or shared non-Sync data)?
- [ ] `unsafe impl Sync`: `&T` from several threads is fine (interior mutability is
      synchronised)?
- [ ] Generic bounds: `unsafe impl<T: Send> Send for Wrapper<T>` with the right bounds?

**FFI**
- [ ] Signature matches the C header exactly (`c_int` vs `i32`, `*const c_char`, struct `#[repr(C)]`)?
- [ ] Who owns and frees returned memory; is the matching free function used?
- [ ] Strings: `CString::new` checked for interior NUL, `CStr::from_ptr` only on NUL-terminated data?
- [ ] Callbacks: no panic unwinds into C (`catch_unwind` or `extern "C-unwind"`)?
- [ ] Thread safety of the C library documented and respected?

**Panics and drop**
- [ ] If code inside the unsafe region panics halfway, is every invariant still upheld
      (no double drop, no exposed uninitialised memory)? Use guard structs with `Drop`.

**Unsafe fns**
- [ ] `/// # Safety` lists every precondition the caller must uphold?
- [ ] Body uses explicit `unsafe {}` blocks (`unsafe_op_in_unsafe_fn`)?

## SAFETY comment format

```rust
// SAFETY: `idx < self.len` was checked above, and slots `0..len` are initialised by
// `push`, which is the only writer. No `&mut` to the buffer exists while `&self` is held.
let value = unsafe { self.buf.get_unchecked(idx).assume_init_ref() };
```

A good comment names each precondition and the line or invariant that guarantees it.
"SAFETY: this is safe" is not a justification.

## Safe replacements

| Unsafe pattern | Safe alternative |
| --- | --- |
| `transmute::<f32, u32>` | `f32::to_bits` / `from_bits` |
| `transmute::<[u8; 4], u32>` | `u32::from_le_bytes` / `from_ne_bytes` |
| cast `&[u8]` to `&[T]` | `bytemuck::cast_slice`, `zerocopy` |
| `set_len` after `with_capacity` | `vec![x; n]`, `resize`, `resize_with`, `extend` |
| `get_unchecked` in loops | iterators, `chunks_exact`, `zip`, or `assert!(i < len)` before the loop |
| `static mut COUNTER` | `AtomicUsize`, `Mutex<T>`, `OnceLock`, `LazyLock` |
| `&mut STATIC_MUT` | `&raw mut STATIC_MUT` (`addr_of_mut!`) if it must stay |
| `mem::zeroed` for C structs | `#[derive(Default)]`, `MaybeUninit::zeroed` + documented validity |
| manual linked lists / graphs | `Vec` + indices, `slotmap`, arenas |
| `String::from_utf8_unchecked` | `String::from_utf8(..)?` (fast already) |

## Tools

| Tool | Finds | Command |
| --- | --- | --- |
| Miri | aliasing violations, UB, leaks, data races in tests | `cargo +nightly miri test` |
| ASan / TSan | memory errors / races in native runs, FFI too | `RUSTFLAGS=-Zsanitizer=address cargo +nightly test --target <triple>` |
| cargo-geiger | unsafe counts in the dependency tree | `cargo geiger` |
| clippy | `undocumented_unsafe_blocks`, `missing_safety_doc`, `multiple_unsafe_ops_per_block` | `cargo clippy -- -W clippy::undocumented_unsafe_blocks` |
| cargo-careful | std debug assertions | `cargo +nightly careful test` |
