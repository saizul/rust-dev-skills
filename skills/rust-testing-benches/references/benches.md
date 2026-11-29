# Benchmarks

## criterion setup

```toml
# Cargo.toml
[dev-dependencies]
criterion = { version = "0.5", features = ["html_reports"] }

[[bench]]
name = "parse"          # benches/parse.rs
harness = false         # criterion provides main(); without this cargo bench fails
```

```rust
// benches/parse.rs
use criterion::{criterion_group, criterion_main, BenchmarkId, Criterion, Throughput};
use std::hint::black_box;

fn bench_parse(c: &mut Criterion) {
    let input = std::fs::read_to_string("benches/data/sample.toml").unwrap();
    let mut group = c.benchmark_group("parse");
    group.throughput(Throughput::Bytes(input.len() as u64));
    group.bench_function("sample", |b| b.iter(|| mylib::parse(black_box(&input))));
    for n in [10, 100, 1000] {
        let data = generate(n);
        group.bench_with_input(BenchmarkId::from_parameter(n), &data, |b, d| {
            b.iter(|| mylib::parse(black_box(d)))
        });
    }
    group.finish();
}

criterion_group!(benches, bench_parse);
criterion_main!(benches);
```

Check the current criterion major version on crates.io before adding it.

## divan (alternative)

```toml
[dev-dependencies]
divan = "0.1"

[[bench]]
name = "parse"
harness = false
```

```rust
fn main() { divan::main(); }

#[divan::bench(args = [10, 100, 1000])]
fn parse(bencher: divan::Bencher, n: usize) {
    let data = generate(n);
    bencher.bench(|| mylib::parse(divan::black_box(&data)));
}
```

## Comparing before and after

```bash
git stash            # or check out the base commit
cargo bench --bench parse -- --save-baseline main
git stash pop
cargo bench --bench parse -- --baseline main
```

Read criterion's verdict ("Performance has improved", "No change in performance
detected", "regressed") and the confidence interval. Changes below ~2-3% are usually noise.

## Rules for meaningful numbers

- Build in release mode (cargo bench does) and close other heavy programs.
- `black_box` inputs and outputs so the optimiser cannot remove the work.
- Benchmark realistic sizes; include setup in `iter_batched` only when it must be per-iteration.
- Shared CI runners vary by 10% or more: in CI, use benchmarks to catch huge
  regressions or use instruction counts (`iai-callgrind`), not wall-clock thresholds.
- Profile before optimising: `cargo flamegraph --bench parse -- --bench` (cargo-flamegraph)
  or `samply record`.

## Nightly #[bench]

`#[bench]` with `test::Bencher` needs nightly and `#![feature(test)]`. On stable use
criterion or divan.
