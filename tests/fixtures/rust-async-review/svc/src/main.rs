use std::sync::{Arc, Mutex};
use std::time::Duration;
use tokio::fs;

struct State {
    hits: Mutex<u64>,
}

async fn handler(state: Arc<State>) -> std::io::Result<String> {
    let mut hits = state.hits.lock().unwrap();
    *hits += 1;
    let body = fs::read_to_string("index.html").await?;
    std::thread::sleep(Duration::from_millis(10));
    let cfg = std::fs::read_to_string("config.toml")?;
    tokio::time::sleep(Duration::from_millis(5));
    Ok(format!("{body}{cfg}"))
}

async fn good(state: Arc<State>) -> u64 {
    let n = {
        let hits = state.hits.lock().unwrap();
        *hits
    };
    tokio::time::sleep(Duration::from_millis(1)).await;
    let data = tokio::task::spawn_blocking(|| std::fs::read("big.bin")).await;
    drop(data);
    n
}

fn sync_helper() {
    // blocking is fine outside async code
    std::thread::sleep(Duration::from_millis(1));
}

async fn fan_out(urls: Vec<String>) {
    let (tx, _rx) = tokio::sync::mpsc::unbounded_channel::<String>();
    for url in urls {
        tokio::spawn(async move {
            let _ = url;
        });
    }
    drop(tx);
    let rt = tokio::runtime::Handle::current();
    rt.block_on(async {});
}

#[tokio::main]
async fn main() {
    sync_helper();
    let state = Arc::new(State { hits: Mutex::new(0) });
    let _ = handler(state.clone()).await;
    let _ = good(state).await;
    fan_out(vec![]).await;
}
