---
name: rust-async-review
description: Review async Rust built on tokio - blocking calls on runtime threads (std thread sleep, std fs and net, reqwest blocking), std Mutex guards held across await (non-Send futures, deadlocks), block_on inside async code, futures never awaited, unbounded channels without backpressure, detached tokio spawn without JoinSet, cancellation safety in select, timeouts, graceful shutdown and runtime choice in libraries. Includes a scanner that pre-flags these patterns with file and line. Use when the user asks to review tokio code, sees "future cannot be sent between threads safely", "Cannot start a runtime from within a runtime", a stalled or slow async service, or wants to add timeouts, shutdown handling or bounded concurrency.
license: MIT
compatibility: Python 3.11+ standard library only; heuristic source scan, tokio-console optional for live diagnosis.
metadata:
  author: Saizul Amin
  version: "0.1.0"
---

# Async and tokio review

Goal: no blocking work on runtime worker threads, no lock guards across `.await`, every
spawned task is owned (joined or cancelled), and every external call has a timeout.

Paths below are relative to this skill's folder (in Claude Code: `${CLAUDE_SKILL_DIR}`).

## When to use

- "Review my tokio code", "the service stalls under load", "latency spikes"
- Errors: `future cannot be sent between threads safely`, `Cannot start a runtime from
  within a runtime`, `cannot drop a runtime in a context where blocking is not allowed`
- Designing shutdown, timeouts, retries or concurrency limits
- Choosing `tokio::sync::Mutex` vs `std::sync::Mutex`

## When not to use

- Plain borrow errors in async fns that are not about `Send`: `rust-borrow-checker`
- Unsafe code in async executors or FFI: `rust-unsafe-review`
- Benchmarking async code: `rust-testing-benches` (criterion has async support)

## Workflow

1. **Scan** (read-only, heuristic):
   ```bash
   python3 scripts/async_audit.py .
   python3 scripts/async_audit.py src/ --json --fail-on high
   ```
   A trailing `// async-audit: allow` comment silences a reviewed line. Confirm each
   finding by reading the code; the scanner does not resolve types.
2. **Fix blocking calls**: async equivalents (`tokio::time::sleep`, `tokio::fs`,
   `tokio::net`, async `reqwest::Client`) or move CPU-heavy / blocking work into
   `tokio::task::spawn_blocking`. Patterns in [references/patterns.md](references/patterns.md#blocking-work).
3. **Fix guards across await**: scope the `std::sync::Mutex` guard in a block that ends
   before the `.await`, or copy the data out. Use `tokio::sync::Mutex` only if the lock
   truly must be held across an await (it is slower).
4. **Own your tasks**: `JoinSet` for fan-out, `Semaphore` or `buffer_unordered(n)` for
   bounded concurrency, `CancellationToken` (tokio-util) or a `watch` channel for
   shutdown. See [references/patterns.md](references/patterns.md#structured-concurrency).
5. **Check `select!` branches for cancellation safety** (a branch that loses data when
   another branch wins), using the table in
   [references/patterns.md](references/patterns.md#cancellation-safety).
6. **Timeouts and backpressure**: wrap network calls in `tokio::time::timeout`, replace
   `unbounded_channel` with `channel(capacity)` unless producers are bounded.
7. **Verify**: `cargo check --all-targets`, `cargo test`, and for runtime behaviour
   `tokio-console` (needs `console-subscriber` and `--cfg tokio_unstable`) or the
   `tokio::runtime::Handle::metrics()` API. If you cannot run them, list the commands.

## Decision points

| Situation | Choice |
| --- | --- |
| Short critical section, no await inside | `std::sync::Mutex` (or `parking_lot`) |
| Must await while holding the lock | `tokio::sync::Mutex`, or redesign as an actor (task + mpsc) |
| Read-mostly config | `ArcSwap` or `tokio::sync::watch` |
| CPU-bound work (hashing, compression, parsing big files) | `spawn_blocking` or rayon |
| Library crate | expose async fns, no `#[tokio::main]`, enable only needed tokio features |
| Tests | `#[tokio::test]`, `start_paused = true` for time-based logic |

## Output

```
async_audit: 7 findings (3 high) in src/main.rs
HIGH src/main.rs:10 std Mutex guard `hits` alive across .await -> scoped block (diff)
HIGH src/main.rs:13 std::thread::sleep in async fn -> tokio::time::sleep(..).await
MED  src/main.rs:15 tokio::time::sleep(..) not awaited -> added .await
Design: tasks now in a JoinSet, shutdown via CancellationToken, HTTP calls have 10 s timeouts
```
