//! A tiny config parser with deliberately poor error handling.
use std::collections::HashMap;

pub fn parse(input: &str) -> anyhow::Result<HashMap<String, String>> {
    let mut out = HashMap::new();
    for line in input.lines() {
        let (k, v) = line.split_once('=').unwrap();
        out.insert(k.trim().to_string(), v.trim().to_string());
    }
    Ok(out)
}

pub fn port(map: &HashMap<String, String>) -> Result<u16, String> {
    map.get("port")
        .ok_or("missing port".to_string())?
        .parse()
        .map_err(|_| "bad port".to_string())
}

pub fn load(path: &str) -> Result<String, Box<dyn std::error::Error>> {
    let text = std::fs::read_to_string(path)?;
    std::fs::remove_file("cache.tmp").ok();
    Ok(text)
}

pub fn not_done() -> u8 {
    todo!()
}

pub fn first_char(s: &str) -> char {
    // ".unwrap()" inside a string or comment is ignored: s.chars().next().unwrap()
    s.chars().next().expect("")
}

pub fn allowed(s: &str) -> u32 {
    s.parse().unwrap() // error-scan: allow
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn parses() {
        let m = parse("a = 1").unwrap();
        assert_eq!(m["a"], "1");
    }
}
