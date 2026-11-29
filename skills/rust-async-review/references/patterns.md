# Async patterns for tokio

## Blocking work

```rust
// Bad: blocks a worker thread; with few workers the whole runtime stalls.
async fn hash(path: PathBuf) -> io::Result<String> {
    let data = std::fs::read(&path)?;
    Ok(blake3::hash(&data).to_string())
}

// Good: async I/O for the read, blocking pool for the CPU work.
async fn hash(path: PathBuf) -> anyhow::Result<String> {
    let data = tokio::fs::read(&path).await?;
    let digest = tokio::task::spawn_blocking(move || blake3::hash(&data).to_string()).await?;
    Ok(digest)
}
```

Rule of thumb: code between two `.await` points should finish in well under 100 microseconds.
Anything longer (big loops, compression, sync DB drivers, `std::process::Command::output`)
goes to `spawn_blocking` or a rayon pool. `block_in_place` works only on the multi-thread
runtime.

## Lock guards across await

```rust
// Bad: guard lives until the end of the function, across the await.
// Error: future cannot be sent between threads safely (MutexGuard is !Send)
let mut cache = state.cache.lock().unwrap();
cache.insert(k, fetch(k).await?);

// Good: await first, lock briefly.
let v = fetch(k).await?;
state.cache.lock().unwrap().insert(k, v);

// Good: scope the guard.
let cached = { state.cache.lock().unwrap().get(&k).cloned() };
if let Some(v) = cached { return Ok(v); }
```

An explicit `drop(guard)` before the await has not always satisfied the `Send` check on
every compiler version; a scoped block always works and is clearer.

## Structured concurrency

```rust
use tokio::task::JoinSet;

let mut set = JoinSet::new();
for url in urls {
    let client = client.clone();
    set.spawn(async move { client.get(url).send().await });
}
while let Some(res) = set.join_next().await {
    match res {
        Ok(Ok(resp)) => handle(resp).await,
        Ok(Err(e)) => tracing::warn!(error = %e, "request failed"),
        Err(join_err) => tracing::error!(error = %join_err, "task panicked"),
    }
}
```

Bounded concurrency:

```rust
use futures::stream::{self, StreamExt};
let results: Vec<_> = stream::iter(urls)
    .map(|u| fetch(u))
    .buffer_unordered(16)
    .collect()
    .await;
```

or a `tokio::sync::Semaphore` with `acquire_owned()` inside each spawned task.

## Graceful shutdown

```rust
use tokio_util::sync::CancellationToken;

let token = CancellationToken::new();
let worker = tokio::spawn(run_worker(token.child_token()));

tokio::signal::ctrl_c().await?;
token.cancel();
tokio::time::timeout(Duration::from_secs(10), worker).await??;

async fn run_worker(token: CancellationToken) -> anyhow::Result<()> {
    loop {
        tokio::select! {
            _ = token.cancelled() => break,
            job = queue.recv() => process(job).await?,
        }
    }
    Ok(())
}
```

axum: `axum::serve(listener, app).with_graceful_shutdown(shutdown_signal())`.

## Cancellation safety

In `tokio::select!`, the losing branches' futures are dropped. That is safe only if
dropping loses nothing.

| Future | Cancel-safe? |
| --- | --- |
| `mpsc::Receiver::recv`, `broadcast::Receiver::recv` | yes |
| `TcpListener::accept`, `tokio::time::sleep`, `CancellationToken::cancelled` | yes |
| `AsyncReadExt::read` (into your buffer) | yes |
| `AsyncReadExt::read_exact`, `read_to_end`, `read_line` | **no**: partial data lost |
| `AsyncWriteExt::write_all` | **no**: unknown how much was written |
| `Mutex::lock` | yes, but you lose your queue position |
| your own `async fn` doing several steps | usually **no** |

Fix: create the future once outside the loop and poll it by reference
(`let fut = op(); tokio::pin!(fut); loop { select! { r = &mut fut => ..., ... } }`), or
move the multi-step operation into its own task and select on its JoinHandle.

## Timeouts

```rust
let resp = tokio::time::timeout(Duration::from_secs(10), client.get(url).send())
    .await
    .context("request timed out")??;
```

Also set client-level timeouts (`reqwest::Client::builder().timeout(..)`,
connection pool limits) so no code path waits forever.

## Channels

| Need | Channel |
| --- | --- |
| many producers, one consumer, backpressure | `mpsc::channel(n)` |
| one response to a request | `oneshot` |
| latest value to many readers (config, shutdown) | `watch` |
| every message to many consumers | `broadcast(n)` (slow receivers lag) |

`unbounded_channel` only when producers are naturally limited (for example one message
per incoming request already limited by a semaphore).

## Runtime setup

```rust
#[tokio::main(flavor = "multi_thread", worker_threads = 4)]
async fn main() -> anyhow::Result<()> { ... }

#[tokio::test(start_paused = true)]   // time advances instantly when idle
async fn retries_after_backoff() { ... }
```

Libraries: no runtime creation, no `block_on`; if a sync API is needed, offer a separate
`blocking` module that owns a runtime (the way reqwest does), behind a feature flag.
