# Error handling patterns

## Library error enum with thiserror

```rust
use std::path::PathBuf;

#[derive(Debug, thiserror::Error)]
#[non_exhaustive]
pub enum ConfigError {
    #[error("cannot read config file {path}")]
    Read {
        path: PathBuf,
        #[source]
        source: std::io::Error,
    },
    #[error("syntax error on line {line}")]
    Syntax { line: usize },
    #[error("invalid port")]
    Port(#[from] std::num::ParseIntError),
    #[error("missing required key `{0}`")]
    Missing(&'static str),
}

pub fn load(path: &std::path::Path) -> Result<Config, ConfigError> {
    let text = std::fs::read_to_string(path).map_err(|source| ConfigError::Read {
        path: path.to_owned(),
        source,
    })?;
    parse(&text)
}
```

Rules:

- The `#[error]` message describes **this** layer; the cause is reachable through
  `source()`. Writing `#[error("read failed: {0}")]` *and* `#[from]` prints the cause twice
  in reporters that walk the chain (anyhow, eyre, tracing).
- `#[from]` generates `From<io::Error>`, so `?` converts automatically. Use it only when
  one source type maps to exactly one variant; otherwise use `map_err` with context fields
  (path, id, line) as above.
- `#[non_exhaustive]` lets you add variants without a breaking release. Callers must use
  a `_ =>` arm.
- Keep a crate-level alias: `pub type Result<T, E = ConfigError> = std::result::Result<T, E>;`
- Variants should carry data callers need (line, key), not pre-formatted strings.

### Opaque error with a kind

For large libraries that want to change internals freely:

```rust
#[derive(Debug, thiserror::Error)]
#[error(transparent)]
pub struct Error(#[from] Inner);

#[derive(Debug, thiserror::Error)]
enum Inner { /* private variants */ }

#[derive(Debug, Clone, Copy, PartialEq, Eq)]
#[non_exhaustive]
pub enum ErrorKind { NotFound, Invalid, Io }

impl Error {
    pub fn kind(&self) -> ErrorKind { /* match self.0 */ }
}
```

## Applications with anyhow

```rust
use anyhow::{bail, Context, Result};

fn main() -> Result<()> {
    let path = std::env::args().nth(1).context("usage: app <config>")?;
    let cfg = mylib::load(path.as_ref())
        .with_context(|| format!("loading configuration from {path}"))?;
    if cfg.workers == 0 {
        bail!("workers must be at least 1");
    }
    run(cfg).context("server stopped with an error")
}
```

- Returning `Result<()>` from `main` prints `Error: <msg>` plus `Caused by:` lines.
- For custom output use `eprintln!("error: {err:#}")` (one line, chain joined by `: `)
  or `{err:?}` (multi-line with causes and a backtrace when `RUST_BACKTRACE=1`).
- `anyhow::Error::downcast_ref::<mylib::ConfigError>()` lets a binary react to a specific
  library error while still using anyhow everywhere else.
- `ensure!(cond, "msg")` replaces `if !cond { bail!(..) }`.

## Choosing between `?`, expect and unwrap

| Site | Use |
| --- | --- |
| I/O, network, parsing, user input | `?` with context |
| Lock poisoning (`mutex.lock()`) | `expect("lock poisoned")` is accepted practice, or recover with `into_inner()` |
| Regex/static data known at compile time | `expect("valid regex")`, or `LazyLock` + `expect` |
| Index known in range by construction | `expect` or restructure (iterators) |
| Tests, examples, build scripts | `unwrap()` is fine |

Document panics in public functions under a `# Panics` doc section.

## Converting Option

```rust
let user = users.get(id).ok_or(Error::UnknownUser(id))?;
let Some(header) = req.headers().get("x-id") else {
    return Err(Error::MissingHeader("x-id"));
};
let port = env::var("PORT").ok().and_then(|p| p.parse().ok()).unwrap_or(8080);
```

## Swallowed errors

- `.ok();` and `let _ = fallible();` hide failures. If ignoring is right (best-effort
  cleanup), write `let _ = std::fs::remove_file(tmp); // best effort, may not exist`.
- `map_err(|_| Error::Bad)` loses the cause; use `map_err(Error::Bad)` with a source field,
  or `.context("...")` in applications.
- Logging and returning the same error causes duplicate log lines; do one of the two.

## Migration from failure / error-chain / Box<dyn Error>

1. Add `thiserror = "2"` (libraries) and/or `anyhow = "1"` (binaries).
2. Replace `#[derive(Fail)]` with `#[derive(thiserror::Error)]`, `#[fail(display = "..")]`
   with `#[error("..")]`, `#[cause]` with `#[source]`.
3. Replace `failure::Error` / `Box<dyn Error + Send + Sync>` in binaries with `anyhow::Error`.
4. `ResultExt::context` from failure maps to `anyhow::Context`.
