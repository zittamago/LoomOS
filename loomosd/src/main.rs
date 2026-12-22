//! `loomosd` — LoomOS OS-Root Native Rust Daemon & CLI.
//!
//! Subcommands:
//! - `loomosd serve`            Start local-only (127.0.0.1:8088) OpenAI + MCP + SwapSlot daemon
//! - `loomosd mcp`              Run stdio MCP JSON-RPC 2.0 server (for deepseek-harness / dsh)
//! - `loomosd snapshot`         Capture native Rust AT-SPI2 line-DSL UI snapshot (benchmarkable!)
//! - `loomosd diag <tool_id>`   Run a whitelisted read-only OS diagnostic
//! - `loomosd status`           Print instant `/proc/meminfo` + OS environment profile JSON
//! - `loomosd install-systemd`  Write `~/.config/systemd/user/loomosd.service`

mod atspi_native;
mod gateway;
mod mcp;
mod os_root;
mod swap_slot;

use crate::atspi_native::capture_native_snapshot;
use crate::gateway::{build_router, GatewayState};
use crate::mcp::McpServer;
use crate::os_root::{collect_env_profile, read_host_memory, run_readonly_diag, ConfirmStore};
use crate::swap_slot::{SwapConfig, SwapSupervisor};
use clap::{Parser, Subcommand};
use serde_json::{json, Value};
use std::fs;
use std::net::SocketAddr;
use std::path::PathBuf;
use std::sync::Arc;
use tokio::io::{AsyncBufReadExt, AsyncWriteExt, BufReader};

#[derive(Parser)]
#[command(name = "loomosd", version = "0.3.0", about = "LoomOS OS-Root Native Rust Daemon")]
struct Cli {
    #[arg(long, default_value = "/home/akua/LoomOS")]
    repo_dir: String,
    #[arg(long, default_value = "/run/user/1000/loomos-ai-desktop")]
    isolated_state_dir: String,
    #[command(subcommand)]
    command: Commands,
}

#[derive(Subcommand)]
enum Commands {
    /// Start local-only 127.0.0.1 OpenAI + MCP + 16GB SwapSlot daemon
    Serve {
        #[arg(long, default_value_t = 8088)]
        port: u16,
        #[arg(long, default_value_t = 8192)]
        ctx_size: u32,
        #[arg(long, default_value_t = 512)]
        reasoning_budget: u32,
    },
    /// Run stdio MCP JSON-RPC 2.0 server (for deepseek-harness / MCP clients)
    Mcp,
    /// Native Rust AT-SPI2 tree walk -> LoomOS line-DSL snapshot
    Snapshot {
        #[arg(long)]
        bus: Option<String>,
        #[arg(long, default_value_t = 120)]
        max_nodes: usize,
        #[arg(long, default_value_t = 7)]
        max_depth: usize,
        #[arg(long)]
        json: bool,
    },
    /// Run one whitelisted read-only OS diagnostic tool
    Diag {
        tool_id: String,
        #[arg(long, default_value = "")]
        symptom: String,
    },
    /// Print instant host memory, RSS, and OS environment profile
    Status,
    /// Write ~/.config/systemd/user/loomosd.service
    InstallSystemd {
        #[arg(long, default_value_t = 8088)]
        port: u16,
    },
}

fn make_mcp(repo_dir: String, isolated_state_dir: String, ctx_size: u32, budget: u32) -> (Arc<SwapSupervisor>, Arc<McpServer>) {
    let env = collect_env_profile();
    let cfg = SwapConfig {
        ctx_size,
        reasoning_budget_9b: budget,
        ..SwapConfig::default()
    };
    let supervisor = Arc::new(SwapSupervisor::new(cfg, env));
    let mcp = Arc::new(McpServer {
        supervisor: supervisor.clone(),
        confirms: Arc::new(ConfirmStore::default()),
        isolated_state_dir,
        repo_dir,
    });
    (supervisor, mcp)
}

#[tokio::main]
async fn main() {
    let cli = Cli::parse();
    match cli.command {
        Commands::Status => {
            let mem = read_host_memory();
            let env = collect_env_profile();
            println!(
                "{}",
                serde_json::to_string_pretty(&json!({
                    "service": "loomosd",
                    "version": "0.3.0",
                    "local_only": true,
                    "host_memory": mem,
                    "env_profile": env,
                }))
                .unwrap()
            );
        }
        Commands::Diag { tool_id, symptom } => match run_readonly_diag(&tool_id, &symptom) {
            Ok(res) => println!("{}", serde_json::to_string_pretty(&res).unwrap()),
            Err(e) => {
                eprintln!("diag error: {e}");
                std::process::exit(1);
            }
        },
        Commands::Snapshot {
            bus,
            max_nodes,
            max_depth,
            json: as_json,
        } => {
            match capture_native_snapshot(
                bus.as_deref(),
                Some(&cli.isolated_state_dir),
                max_nodes,
                max_depth,
            )
            .await
            {
                Ok(snap) => {
                    if as_json {
                        println!("{}", serde_json::to_string_pretty(&snap).unwrap());
                    } else {
                        println!(
                            "# loomosd native AT-SPI2 snapshot: apps={} nodes={} walk_ms={:.2}ms rss={:.2}MB",
                            snap.app_count,
                            snap.node_count,
                            snap.walk_ms,
                            read_host_memory().process_rss_mb
                        );
                        println!("{}", snap.lines);
                    }
                }
                Err(e) => {
                    eprintln!("snapshot error: {e}");
                    std::process::exit(1);
                }
            }
        }
        Commands::Mcp => {
            let (_sup, mcp) = make_mcp(cli.repo_dir, cli.isolated_state_dir, 8192, 512);
            let stdin = BufReader::new(tokio::io::stdin());
            let mut stdout = tokio::io::stdout();
            let mut lines = stdin.lines();
            while let Ok(Some(line)) = lines.next_line().await {
                let trimmed = line.trim();
                if trimmed.is_empty() {
                    continue;
                }
                if let Ok(req) = serde_json::from_str::<Value>(trimmed) {
                    let is_notif = req.get("id").is_none();
                    let resp = mcp.handle_jsonrpc(req).await;
                    if !is_notif {
                        let out = serde_json::to_string(&resp).unwrap_or_default() + "\n";
                        let _ = stdout.write_all(out.as_bytes()).await;
                        let _ = stdout.flush().await;
                    }
                }
            }
        }
        Commands::Serve {
            port,
            ctx_size,
            reasoning_budget,
        } => {
            let (supervisor, mcp) = make_mcp(cli.repo_dir, cli.isolated_state_dir, ctx_size, reasoning_budget);
            let st = GatewayState { supervisor, mcp };
            let app = build_router(st);
            let addr = SocketAddr::from(([127, 0, 0, 1], port));
            eprintln!(
                "[loomosd] listening on http://{addr} (local_only, rss={:.2} MB)",
                read_host_memory().process_rss_mb
            );
            let listener = tokio::net::TcpListener::bind(addr)
                .await
                .expect("bind 127.0.0.1");
            axum::serve(listener, app).await.expect("axum serve");
        }
        Commands::InstallSystemd { port } => {
            let exe = std::env::current_exe()
                .unwrap_or_else(|_| PathBuf::from("/home/akua/LoomOS/loomosd/target/release/loomosd"));
            let home = std::env::var("HOME").unwrap_or_else(|_| "/home/akua".into());
            let unit_dir = PathBuf::from(home).join(".config/systemd/user");
            let _ = fs::create_dir_all(&unit_dir);
            let unit_path = unit_dir.join("loomosd.service");
            let unit = format!(
                "[Unit]\n\
Description=LoomOS OS-Root Native Rust Daemon (SwapSlot + AT-SPI2 + MCP)\n\
After=graphical-session.target\n\n\
[Service]\n\
Type=simple\n\
ExecStart={} --repo-dir {} serve --port {}\n\
Restart=on-failure\n\
RestartSec=2\n\n\
[Install]\n\
WantedBy=default.target\n",
                exe.display(),
                cli.repo_dir,
                port
            );
            fs::write(&unit_path, unit).expect("write systemd unit");
            println!("Wrote {}", unit_path.display());
        }
    }
}
