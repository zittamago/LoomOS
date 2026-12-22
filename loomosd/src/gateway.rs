//! Local-only (`127.0.0.1`) Axum HTTP gateway exposing:
//! - `GET /health`
//! - `GET /status`
//! - `GET /v1/models`
//! - `POST /v1/chat/completions` (OpenAI-compatible JSON & SSE streaming proxy to 16GB SwapSlot)
//! - `POST /mcp` (Streamable HTTP MCP JSON-RPC 2.0 endpoint)

use crate::mcp::McpServer;
use crate::os_root::read_host_memory;
use crate::swap_slot::SwapSupervisor;
use axum::body::Body;
use axum::extract::State;
use axum::http::{header, StatusCode};
use axum::response::{IntoResponse, Response};
use axum::routing::{get, post};
use axum::{Json, Router};
use serde_json::{json, Value};
use std::sync::Arc;

#[derive(Clone)]
pub struct GatewayState {
    pub supervisor: Arc<SwapSupervisor>,
    pub mcp: Arc<McpServer>,
}

pub fn build_router(state: GatewayState) -> Router {
    Router::new()
        .route("/health", get(health))
        .route("/status", get(status))
        .route("/v1/models", get(list_models))
        .route("/v1/chat/completions", post(chat_completions))
        .route("/mcp", post(mcp_http))
        .with_state(state)
}

async fn health() -> Json<Value> {
    Json(json!({"ok": true, "service": "loomosd", "version": "0.3.0"}))
}

async fn status(State(st): State<GatewayState>) -> Json<Value> {
    let mem = read_host_memory();
    let slot = st.supervisor.status().await;
    Json(json!({
        "ok": true,
        "service": "loomosd",
        "version": "0.3.0",
        "local_only": true,
        "host_memory": mem,
        "swap_slot": slot,
        "env_profile": st.supervisor.env_profile,
    }))
}

async fn list_models() -> Json<Value> {
    Json(json!({
        "object": "list",
        "data": [
            {"id": "loomos-auto", "object": "model", "owned_by": "loomos-local"},
            {"id": "loomos-9b-fast", "object": "model", "owned_by": "loomos-local"},
            {"id": "loomos-9b-think", "object": "model", "owned_by": "loomos-local"},
            {"id": "loomos-3b-gui", "object": "model", "owned_by": "loomos-local"}
        ]
    }))
}

async fn chat_completions(
    State(st): State<GatewayState>,
    Json(body): Json<Value>,
) -> Response {
    match st.supervisor.dispatch_chat_9b(body).await {
        Ok((resp, want_stream, model_alias, use_think, forced_non_think)) => {
            let status = resp.status();
            if !status.is_success() {
                let text = resp.text().await.unwrap_or_default();
                return (
                    StatusCode::BAD_GATEWAY,
                    Json(json!({
                        "error": {
                            "message": format!("9b upstream HTTP {status}: {}", &text[..text.len().min(400)]),
                            "type": "loomos_local_error"
                        }
                    })),
                )
                    .into_response();
            }
            if want_stream {
                // Transparent SSE token streaming for deepseek-harness (`dsh-llm-pi-ai`)!
                let stream = resp.bytes_stream();
                return Response::builder()
                    .status(StatusCode::OK)
                    .header(header::CONTENT_TYPE, "text/event-stream; charset=utf-8")
                    .header(header::CACHE_CONTROL, "no-cache")
                    .header("x-loomos-slot", "9b")
                    .header("x-loomos-thinking", if use_think { "true" } else { "false" })
                    .body(Body::from_stream(stream))
                    .unwrap()
                    .into_response();
            }
            let text = resp.text().await.unwrap_or_default();
            match serde_json::from_str::<Value>(&text) {
                Ok(mut data) => {
                    data["loomos_meta"] = json!({
                        "model_alias": model_alias,
                        "slot": "9b",
                        "thinking_used": use_think,
                        "forced_non_thinking_for_tools_or_grammar": forced_non_think,
                    });
                    (StatusCode::OK, Json(data)).into_response()
                }
                Err(e) => (
                    StatusCode::BAD_GATEWAY,
                    Json(json!({"error": {"message": format!("9b invalid JSON: {e}")}})),
                )
                    .into_response(),
            }
        }
        Err(e) => (
            StatusCode::BAD_GATEWAY,
            Json(json!({"error": {"message": e, "type": "loomos_local_error"}})),
        )
            .into_response(),
    }
}

async fn mcp_http(State(st): State<GatewayState>, Json(body): Json<Value>) -> Json<Value> {
    Json(st.mcp.handle_jsonrpc(body).await)
}
