//! AVA durable generation API + claim worker (experimental cutover path).
//! Orchestration in Rust/PostgreSQL; script+TTS remain in Python generation-service.

use ava_generation_core::{JobError, JobRepository, NewJob};
use axum::{
    extract::{Path, State},
    http::{HeaderMap, StatusCode},
    response::IntoResponse,
    routing::{get, post},
    Json, Router,
};
use serde::Deserialize;
use serde_json::{json, Value};
use sqlx::postgres::PgPoolOptions;
use std::{net::SocketAddr, sync::Arc, time::Duration};
use tower_http::cors::{Any, CorsLayer};
use uuid::Uuid;

#[derive(Clone)]
struct AppState {
    repo: JobRepository,
    worker_id: String,
    python_tts_url: String,
    service_token: String,
}

#[derive(Debug, Deserialize)]
struct CreateJobBody {
    topic: String,
    duration_minutes: i32,
    format: Option<String>,
    tone: Option<String>,
    audience: Option<String>,
    speakers: Option<i32>,
    voice_id: Option<String>,
    sources: Option<Vec<String>>,
}

#[derive(Debug, serde::Serialize)]
struct JobView {
    id: String,
    status: String,
    progress: i16,
    message: String,
    script: Option<String>,
    audio_ready: bool,
    error: Option<String>,
}

fn job_view(job: &ava_generation_core::Job) -> JobView {
    JobView {
        id: job.id.to_string(),
        status: job.status.clone(),
        progress: job.progress,
        message: job.message.clone(),
        script: job.script.clone(),
        audio_ready: job.audio_storage_key.is_some() && job.status == "completed",
        error: job.failure_reason.clone(),
    }
}

struct ApiError(StatusCode, String);

impl IntoResponse for ApiError {
    fn into_response(self) -> axum::response::Response {
        (self.0, Json(json!({ "detail": self.1 }))).into_response()
    }
}

fn owner_from_headers(headers: &HeaderMap) -> Result<String, ApiError> {
    let auth = headers
        .get(axum::http::header::AUTHORIZATION)
        .and_then(|v| v.to_str().ok())
        .ok_or_else(|| ApiError(StatusCode::UNAUTHORIZED, "توکن ورود ارسال نشده است".into()))?;
    if let Some(uid) = headers.get("x-user-id").and_then(|v| v.to_str().ok()) {
        if !uid.is_empty() {
            return Ok(uid.to_string());
        }
    }
    if auth.starts_with("Bearer ") {
        use std::collections::hash_map::DefaultHasher;
        use std::hash::{Hash, Hasher};
        let mut h = DefaultHasher::new();
        auth.hash(&mut h);
        return Ok(format!("bearer-{:x}", h.finish()));
    }
    Err(ApiError(StatusCode::UNAUTHORIZED, "توکن نامعتبر است".into()))
}

async fn health(State(state): State<Arc<AppState>>) -> impl IntoResponse {
    let db_ok = sqlx::query_scalar::<_, i32>("SELECT 1")
        .fetch_one(state.repo.pool())
        .await
        .is_ok();
    let status = if db_ok {
        StatusCode::OK
    } else {
        StatusCode::SERVICE_UNAVAILABLE
    };
    (
        status,
        Json(json!({
            "service": "ava-generation-core",
            "version": env!("CARGO_PKG_VERSION"),
            "mode": "experimental-durable",
            "database": if db_ok { "ok" } else { "down" },
            "worker_id": state.worker_id,
        })),
    )
}

async fn create_job(
    State(state): State<Arc<AppState>>,
    headers: HeaderMap,
    Json(body): Json<CreateJobBody>,
) -> Result<impl IntoResponse, ApiError> {
    let owner = owner_from_headers(&headers)?;
    let guest = headers
        .get("x-guest-session-id")
        .and_then(|v| v.to_str().ok())
        .map(|s| s.to_string());
    let idempotency = headers
        .get("idempotency-key")
        .and_then(|v| v.to_str().ok())
        .map(|s| s.to_string());

    if body.topic.trim().chars().count() < 2 {
        return Err(ApiError(
            StatusCode::BAD_REQUEST,
            "موضوع خیلی کوتاه است".into(),
        ));
    }
    if !(20..=60).contains(&body.duration_minutes) {
        return Err(ApiError(
            StatusCode::BAD_REQUEST,
            "مدت زمان باید بین ۲۰ تا ۶۰ دقیقه باشد".into(),
        ));
    }

    let request = json!({
        "topic": body.topic,
        "duration_minutes": body.duration_minutes,
        "format": body.format.unwrap_or_else(|| "مستند".into()),
        "tone": body.tone.unwrap_or_else(|| "هوشمند و خودمانی".into()),
        "audience": body.audience.unwrap_or_else(|| "علاقه‌مندان کنجکاو".into()),
        "speakers": body.speakers.unwrap_or(1),
        "voice_id": body.voice_id.unwrap_or_else(|| "fa-default".into()),
        "sources": body.sources.unwrap_or_default(),
    });

    let job = state
        .repo
        .create(NewJob {
            owner_id: owner,
            guest_session_id: guest,
            idempotency_key: idempotency,
            request,
        })
        .await
        .map_err(|e| match e {
            JobError::NotFound => ApiError(StatusCode::NOT_FOUND, "یافت نشد".into()),
            other => ApiError(StatusCode::INTERNAL_SERVER_ERROR, other.to_string()),
        })?;

    Ok((StatusCode::CREATED, Json(job_view(&job))))
}

async fn get_job(
    State(state): State<Arc<AppState>>,
    headers: HeaderMap,
    Path(id): Path<Uuid>,
) -> Result<impl IntoResponse, ApiError> {
    let owner = owner_from_headers(&headers)?;
    let job = state.repo.get_owned(id, &owner).await.map_err(|e| match e {
        JobError::NotFound => ApiError(StatusCode::NOT_FOUND, "کار یافت نشد".into()),
        other => ApiError(StatusCode::INTERNAL_SERVER_ERROR, other.to_string()),
    })?;
    Ok(Json(job_view(&job)))
}

async fn cancel_job(
    State(state): State<Arc<AppState>>,
    headers: HeaderMap,
    Path(id): Path<Uuid>,
) -> Result<impl IntoResponse, ApiError> {
    let owner = owner_from_headers(&headers)?;
    let job = state.repo.cancel(id, &owner).await.map_err(|e| match e {
        JobError::NotFound => ApiError(StatusCode::NOT_FOUND, "کار یافت نشد".into()),
        other => ApiError(StatusCode::INTERNAL_SERVER_ERROR, other.to_string()),
    })?;
    Ok(Json(job_view(&job)))
}

async fn worker_loop(state: Arc<AppState>) {
    let client = reqwest::Client::builder()
        .timeout(Duration::from_secs(900))
        .build()
        .expect("http client");
    loop {
        match state.repo.claim(&state.worker_id, 120).await {
            Ok(Some(job)) => {
                let _ = state
                    .repo
                    .update_progress(job.id, &state.worker_id, 5, "شروع تولید")
                    .await;
                let payload = json!({
                    "job_id": job.id.to_string(),
                    "request": job.request,
                });
                let result = client
                    .post(format!(
                        "{}/internal/generate",
                        state.python_tts_url.trim_end_matches('/')
                    ))
                    .header("X-Service-Token", &state.service_token)
                    .json(&payload)
                    .send()
                    .await;

                match result {
                    Ok(resp) if resp.status().is_success() => match resp.json::<Value>().await {
                        Ok(body) => {
                            let audio_key = body
                                .get("audio_storage_key")
                                .and_then(|v| v.as_str())
                                .unwrap_or("");
                            if let Some(script) = body.get("script").and_then(|v| v.as_str()) {
                                let _ = state
                                    .repo
                                    .save_section(
                                        job.id,
                                        &state.worker_id,
                                        0,
                                        "script",
                                        Some(script),
                                        None,
                                    )
                                    .await;
                            }
                            if audio_key.is_empty() {
                                let _ = state
                                    .repo
                                    .fail(
                                        job.id,
                                        &state.worker_id,
                                        "adapter returned empty audio key",
                                        true,
                                        30,
                                    )
                                    .await;
                            } else {
                                let _ = state
                                    .repo
                                    .complete(job.id, &state.worker_id, audio_key)
                                    .await;
                            }
                        }
                        Err(e) => {
                            let _ = state
                                .repo
                                .fail(
                                    job.id,
                                    &state.worker_id,
                                    &format!("bad adapter json: {e}"),
                                    true,
                                    30,
                                )
                                .await;
                        }
                    },
                    Ok(resp) => {
                        let status = resp.status();
                        let text = resp.text().await.unwrap_or_default();
                        let msg: String = text.chars().take(400).collect();
                        let _ = state
                            .repo
                            .fail(
                                job.id,
                                &state.worker_id,
                                &format!("adapter http {status}: {msg}"),
                                status.is_server_error(),
                                45,
                            )
                            .await;
                    }
                    Err(e) => {
                        let _ = state
                            .repo
                            .fail(
                                job.id,
                                &state.worker_id,
                                &format!("adapter transport: {e}"),
                                true,
                                60,
                            )
                            .await;
                    }
                }
            }
            Ok(None) => {
                tokio::time::sleep(Duration::from_secs(2)).await;
            }
            Err(e) => {
                eprintln!("claim error: {e}");
                tokio::time::sleep(Duration::from_secs(5)).await;
            }
        }
    }
}

#[tokio::main]
async fn main() -> Result<(), Box<dyn std::error::Error>> {
    let database_url = std::env::var("DATABASE_URL").expect("DATABASE_URL is required");
    let listen = std::env::var("LISTEN_ADDR").unwrap_or_else(|_| "0.0.0.0:8080".into());
    let python_tts_url =
        std::env::var("PYTHON_GENERATION_URL").unwrap_or_else(|_| "http://127.0.0.1:8000".into());
    let service_token = std::env::var("INTERNAL_SERVICE_TOKEN").unwrap_or_default();
    let worker_id =
        std::env::var("WORKER_ID").unwrap_or_else(|_| format!("worker-{}", Uuid::new_v4()));

    let pool = PgPoolOptions::new()
        .max_connections(10)
        .acquire_timeout(Duration::from_secs(10))
        .connect(&database_url)
        .await?;

    let repo = JobRepository::new(pool);
    repo.migrate().await?;

    let state = Arc::new(AppState {
        repo,
        worker_id: worker_id.clone(),
        python_tts_url,
        service_token,
    });

    let workers = std::env::var("WORKER_CONCURRENCY")
        .ok()
        .and_then(|s| s.parse().ok())
        .unwrap_or(2usize);
    for _ in 0..workers {
        let s = state.clone();
        tokio::spawn(async move {
            worker_loop(s).await;
        });
    }

    let cors = CorsLayer::new()
        .allow_origin(Any)
        .allow_methods(Any)
        .allow_headers(Any);

    let app = Router::new()
        .route("/health", get(health))
        .route("/ready", get(health))
        .route("/generation/jobs", post(create_job))
        .route("/generation/jobs/{id}", get(get_job))
        .route("/generation/jobs/{id}/cancel", post(cancel_job))
        .layer(cors)
        .with_state(state);

    let addr: SocketAddr = listen.parse()?;
    println!("ava-generation-api listening on {addr} worker={worker_id}");
    let listener = tokio::net::TcpListener::bind(addr).await?;
    axum::serve(listener, app)
        .with_graceful_shutdown(async {
            let _ = tokio::signal::ctrl_c().await;
        })
        .await?;
    Ok(())
}
