use ava_generation_core::{JobRepository, NewJob};
use serde_json::json;
use sqlx::postgres::PgPoolOptions;
use uuid::Uuid;

#[tokio::test]
async fn durable_jobs_idempotency_leases_sections_and_completion() {
    let database_url = std::env::var("DATABASE_URL").expect("DATABASE_URL must be set by CI");
    let pool = PgPoolOptions::new().max_connections(8).connect(&database_url).await.unwrap();
    let repo = JobRepository::new(pool.clone());
    repo.migrate().await.unwrap();

    let owner = format!("integration-test-{}", Uuid::new_v4());
    let input = NewJob {
        owner_id: owner.clone(),
        guest_session_id: Some(format!("guest-{}", Uuid::new_v4())),
        idempotency_key: Some(Uuid::new_v4().to_string()),
        request: json!({"topic":"آزمایش پایداری تولید فارسی","duration_minutes":20,"speakers":1}),
    };

    let first = repo.create(input.clone()).await.unwrap();
    let duplicate = repo.create(input.clone()).await.unwrap();
    assert_eq!(first.id, duplicate.id, "same idempotency key must return the original job");

    let claimed = repo.claim("worker-a", 30).await.unwrap().unwrap();
    assert_eq!(claimed.id, first.id);
    assert!(repo.claim("worker-b", 30).await.unwrap().is_none(), "a live lease must prevent a second worker claim");

    repo.update_progress(first.id, "worker-a", 42, "در حال تولید بخش‌های صوتی").await.unwrap();
    repo.save_section(first.id, "worker-a", 0, "audio", None, Some("jobs/test/section-0.mp3")).await.unwrap();
    repo.complete(first.id, "worker-a", "jobs/test/final.mp3").await.unwrap();

    let completed = repo.get_owned(first.id, &owner).await.unwrap();
    assert_eq!(completed.status, "completed");
    assert_eq!(completed.progress, 100);
    assert_eq!(completed.audio_storage_key.as_deref(), Some("jobs/test/final.mp3"));
    assert!(repo.get_owned(first.id, "another-owner").await.is_err());

    sqlx::query("DELETE FROM ava_jobs_v2 WHERE owner_id=$1").bind(owner).execute(&pool).await.unwrap();
    pool.close().await;
}

#[tokio::test]
async fn concurrent_workers_claim_distinct_jobs() {
    let database_url = std::env::var("DATABASE_URL").expect("DATABASE_URL must be set by CI");
    let pool = PgPoolOptions::new().max_connections(8).connect(&database_url).await.unwrap();
    let repo = JobRepository::new(pool.clone());
    repo.migrate().await.unwrap();
    let owner = format!("parallel-test-{}", Uuid::new_v4());

    for _ in 0..2 {
        repo.create(NewJob {
            owner_id: owner.clone(),
            guest_session_id: None,
            idempotency_key: Some(Uuid::new_v4().to_string()),
            request: json!({"topic":"parallel claim","duration_minutes":20}),
        }).await.unwrap();
    }

    let (a, b) = tokio::join!(repo.claim("parallel-a", 30), repo.claim("parallel-b", 30));
    let a = a.unwrap().unwrap();
    let b = b.unwrap().unwrap();
    assert_ne!(a.id, b.id, "SKIP LOCKED claims must not hand one job to two workers");

    sqlx::query("DELETE FROM ava_jobs_v2 WHERE owner_id=$1").bind(owner).execute(&pool).await.unwrap();
    pool.close().await;
}
