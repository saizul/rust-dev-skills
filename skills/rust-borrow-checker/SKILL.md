---
name: rust-borrow-checker
description: Explain and fix Rust borrow-checker and lifetime errors step by step - E0382 use after move, E0499 and E0502 conflicting borrows, E0505 move while borrowed, E0507 move out of a reference, E0515 returning a reference to a local, E0597 and E0716 values that do not live long enough, E0373 closures that may outlive their environment, E0106 missing lifetimes. Includes a summariser for cargo --message-format=json output that merges duplicate diagnostics, groups by code and file, shows span labels and compiler suggestions and adds a fix hint per error code. Use when the user pastes a borrow or lifetime error, says "fighting the borrow checker", "cannot borrow as mutable", "does not live long enough", "value moved here", or has many compile errors to triage after a refactor.
license: MIT
compatibility: Python 3.11+ standard library only. Needs cargo output (run cargo where the project builds).
metadata:
  author: Saizul Amin
  version: "0.1.0"
---

# Borrow checker explainer

Goal: understand *which two uses conflict and why*, then pick the smallest fix that
keeps the code idiomatic. Never "fix" a borrow error by adding `unsafe`, and do not
reach for `clone()`, `Rc<RefCell<_>>` or `'static` until a structural fix is ruled out.

Paths below are relative to this skill's folder (in Claude Code: `${CLAUDE_SKILL_DIR}`).

## When to use

- A pasted error with `E0382`, `E0499`, `E0502`, `E0505`, `E0506`, `E0507`, `E0515`,
  `E0597`, `E0716`, `E0373`, `E0106`, or "lifetime may not live long enough"
- Dozens of errors after a refactor: triage them by code and file
- "Why does this need a lifetime?", "how do I return a reference from this function?"

## When not to use

- Errors inside `unsafe` code or about raw pointers: `rust-unsafe-review`
- `future cannot be sent between threads safely` from a lock guard: `rust-async-review`
- Error *type* design (`?` conversions, thiserror): `rust-error-handling`

## Workflow

1. **Get structured diagnostics** (if you can run cargo; otherwise use the pasted text):
   ```bash
   cargo check --all-targets --message-format=json > /tmp/diag.jsonl 2>/dev/null
   python3 scripts/diag_summary.py /tmp/diag.jsonl
   python3 scripts/diag_summary.py /tmp/diag.jsonl --code E0502 --json
   cargo clippy --all-targets --message-format=json | python3 scripts/diag_summary.py --level warning
   ```
   Fix errors in the order of the summary: the first error in a file often causes later ones.
2. **Read the three spans** the compiler gives: where the first borrow/move happens,
   where the conflicting use is, and where the first borrow is used later. The labels
   printed by the script are exactly these. State them to the user in one sentence:
   "`v` is borrowed immutably on line 4 (`first`), mutated on line 5, and `first` is still used on line 6."
3. **Look up the pattern** in [references/errors.md](references/errors.md) (one section per
   code, each with a minimal failing example and fixes in order of preference). For codes
   not listed run `python3 scripts/diag_summary.py --explain E0xxx` or `rustc --explain E0xxx`.
4. **Choose the fix** using this order:
   1. shorten the borrow (end it before the conflicting use; copy small values out)
   2. restructure (split borrows of different fields, `split_at_mut`, iterate by index,
      two-phase "collect then mutate", entry API for maps)
   3. change ownership (`&T` parameters instead of `T`, return owned values, `mem::take`)
   4. clone, if the value is small or the clone is not on a hot path
   5. shared ownership or interior mutability (`Rc`/`Arc`, `RefCell`/`Mutex`) when the
      data really has several owners
   Explain why the chosen fix is safe; mention the cost of clones in hot loops.
5. **Apply and re-check**: `cargo check --all-targets` and re-run the summary until clean.
   Show the diff; if a public signature changes, say so.

## Hard cases

- **Self-referential structs** (a struct holding data and a reference into it): store
  indices/ranges instead, or own the data elsewhere; crates like `ouroboros` or
  `yoke` are a last resort.
- **Returning a reference to something created inside the function**: impossible;
  return the owned value.
- **Mutating a collection while iterating it**: collect keys/indices first, use
  `retain`, `drain`, `iter_mut`, or build a new collection.
- **Closures in threads/tasks** (E0373): `move` plus `Arc` for shared data, or
  `std::thread::scope` to borrow from the stack.
- **NLL limitations** (conditional return of a borrow from `get` then `insert`, known as
  problem case 3): use the entry API or look up twice.

## Output

```
3 errors (E0502 x1, E0382 x1, E0597 x1) in src/lib.rs, src/parse.rs
E0502 src/lib.rs:5 - `first` (shared borrow of v, line 4) is used on line 6 after v.push().
  Fix: copy the value out: `let first = v[0];` (i32 is Copy). Diff below.
E0382 ... 
After fixes: cargo check --all-targets is clean.
```
