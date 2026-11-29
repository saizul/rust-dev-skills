mod error;

use anyhow::{Context, Result};

fn main() -> Result<()> {
    let path = std::env::args().nth(1).context("usage: cli <config>")?;
    let text = std::fs::read_to_string(&path).with_context(|| format!("reading {path}"))?;
    let port: u16 = text.trim().parse().map_err(error::ConfigError::Port)?;
    println!("{port}");
    Ok(())
}
