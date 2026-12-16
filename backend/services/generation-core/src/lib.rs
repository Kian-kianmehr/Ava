use chrono::{DateTime, Utc};
use serde::{Deserialize, Serialize};
use serde_json::Value;
use sqlx::{PgPool, Row};
use thiserror::Error;
use uuid::Uuid;

static MIGRATOR: sqlx::migrate::Migrator = sqlx::migrate!("./migrations");

#[derive(Debug, Error)]
pub enum JobError {
    #[error("database error: {0}")]
    Database(#[from] sqlx::Error),
    #[error("migration error: {0}")]
    Migration(#[from] sqlx::migrate::MigrateError),
    #[error("job not found")]
    NotFound,
    #[error("job lease is not owned by this worker")]
    LeaseLost,
    #[error("invalid job transition: {0}")]
    InvalidTransition(&'static str),
}

#[derive(Debug, Clone, Serialize, Deserialize, sqlx::FromRow)]
pub struct Job {
    pub id: Uuid,
    pub owner_id: String,
    pub guest_session_id: Option<String>,
    pub status: String,
    pub progress: i16,
    pub message: String,
    pub request: Value,
    pub script: Option<String>,
    pub audio_storage_key: Option<String>,
    pub failure_reason: Option<String>,
    pub attempt_count: i32,
    pub worker_id: Option<String>,
    pub lease_expires_at: Option<DateTime<Utc>>,
    pub heartbeat_at: Option<DateTime<Utc>>,
    pub created_at: DateTime<Utc>,
    pub updated_at: DateTime<Utc>,
}

#[derive(Debug, Clone)]
pub struct NewJob {
    pub owner_id: String,
    pub guest_session_id: Option<String>,
    pub idempotency_key: Option<String>,
    pub request: Value,
}

#[derive(Clone)]
pub struct JobRepository {
    pool: PgPool,
}

impl JobRepository {
    pub fn new(pool: PgPool) -> Self {
        Self { pool }
    }

    pub fn pool(&self) -> &PgPool {
        &self.pool
    }

    pub async fn migrate(&self) -> Result<(), JobError> {
        MIGRATOR.run(&self.pool).await?;
        Ok(())
    }

    pub async fn create(&self, input: NewJob) -> Result<Job, JobError> {
        let mut tx = self.pool.begin().await?;
        let inserted = sqlx::query(
            r#"INSERT INTO ava_jobs_v2(owner_id, guest_session_id, idempotency_key, request)
               VALUES ($1,$2,$3,$4)
               ON CONFLICT (owner_id, idempotency_key)
                 WHERE idempotency_key IS NOT NULL DO NOTHING
               RETURNING id"#,
        )
        .bind(&input.owner_id)
        .bind(&input.guest_session_id)
        .bind(&input.idempotency_key)
        .bind(&input.request)
        .fetch_optional(&mut *tx)
        .await?;
        let id: Uuid = if let Some(row) = inserted {
            let id: Uuid = row.try_get("id")?;
            sqlx::query(
                "INSERT INTO ava_job_events(job_id,event_type,progress,message) VALUES($1,'created',0,'در صف تولید')",
            )
            .bind(id)
            .execute(&mut *tx)
            .await?;
            id
        } else {
            sqlx::query_scalar("SELECT id FROM ava_jobs_v2 WHERE owner_id=$1 AND idempotency_key=$2")
                .bind(&input.owner_id)
                .bind(&input.idempotency_key)
                .fetch_one(&mut *tx)
                .await?
        };
        tx.commit().await?;
        self.get_owned(id, &input.owner_id).await
    }

    pub async fn get_owned(&self, id: Uuid, owner_id: &str) -> Result<Job, JobError> {
        sqlx::query_as::<_, Job>(
            r#"SELECT id,owner_id,guest_session_id,status,progress,message,request,script,
                      audio_storage_key,failure_reason,attempt_count,worker_id,lease_expires_at,
                      heartbeat_at,created_at,updated_at
               FROM ava_jobs_v2 WHERE id=$1 AND owner_id=$2"#,
        )
        .bind(id)
        .bind(owner_id)
        .fetch_optional(&self.pool)
        .await?
        .ok_or(JobError::NotFound)
    }

    pub async fn claim(&self, worker_id: &str, lease_seconds: i64) -> Result<Option<Job>, JobError> {
        let row = sqlx::query_as::<_, Job>(
            r#"WITH candidate AS (
                 SELECT id FROM ava_jobs_v2
                 WHERE available_at <= now()
                   AND (status='queued' OR (status='processing' AND lease_expires_at < now()))
                   AND attempt_count < max_attempts
                 ORDER BY available_at, created_at
                 FOR UPDATE SKIP LOCKED LIMIT 1
               )
               UPDATE ava_jobs_v2 j SET status='processing', worker_id=$1,
                 lease_expires_at=now() + make_interval(secs => $2),
                 heartbeat_at=now(), started_at=COALESCE(started_at,now()),
                 attempt_count=attempt_count+1, updated_at=now(),
                 message='در حال پردازش'
               FROM candidate c WHERE j.id=c.id
               RETURNING j.id,j.owner_id,j.guest_session_id,j.status,j.progress,j.message,
                 j.request,j.script,j.audio_storage_key,j.failure_reason,j.attempt_count,
                 j.worker_id,j.lease_expires_at,j.heartbeat_at,j.created_at,j.updated_at"#,
        )
        .bind(worker_id)
        .bind(lease_seconds as f64)
        .fetch_optional(&self.pool)
        .await?;
        if let Some(ref job) = row {
            sqlx::query(
                "INSERT INTO ava_job_events(job_id,event_type,progress,message) VALUES($1,'claimed',$2,$3)",
            )
            .bind(job.id)
            .bind(job.progress)
            .bind(&job.message)
            .execute(&self.pool)
            .await?;
        }
        Ok(row)
    }

    pub async fn heartbeat(
        &self,
        id: Uuid,
        worker_id: &str,
        lease_seconds: i64,
    ) -> Result<(), JobError> {
        let result = sqlx::query(
            "UPDATE ava_jobs_v2 SET heartbeat_at=now(),lease_expires_at=now()+make_interval(secs=>$3),updated_at=now() WHERE id=$1 AND worker_id=$2 AND status='processing'",
        )
        .bind(id)
        .bind(worker_id)
        .bind(lease_seconds as f64)
        .execute(&self.pool)
        .await?;
        if result.rows_affected() != 1 {
            return Err(JobError::LeaseLost);
        }
        Ok(())
    }

    pub async fn update_progress(
        &self,
        id: Uuid,
        worker_id: &str,
        progress: i16,
        message: &str,
    ) -> Result<(), JobError> {
        if !(0..=99).contains(&progress) {
            return Err(JobError::InvalidTransition(
                "progress must be 0..99 before completion",
            ));
        }
        let mut tx = self.pool.begin().await?;
        let result = sqlx::query(
            "UPDATE ava_jobs_v2 SET progress=GREATEST(progress,$3),message=$4,heartbeat_at=now(),updated_at=now() WHERE id=$1 AND worker_id=$2 AND status='processing'",
        )
        .bind(id)
        .bind(worker_id)
        .bind(progress)
        .bind(message)
        .execute(&mut *tx)
        .await?;
        if result.rows_affected() != 1 {
            return Err(JobError::LeaseLost);
        }
        sqlx::query(
            "INSERT INTO ava_job_events(job_id,event_type,progress,message) VALUES($1,'progress',$2,$3)",
        )
        .bind(id)
        .bind(progress)
        .bind(message)
        .execute(&mut *tx)
        .await?;
        tx.commit().await?;
        Ok(())
    }

    pub async fn save_section(
        &self,
        id: Uuid,
        worker_id: &str,
        section_no: i32,
        kind: &str,
        text: Option<&str>,
        storage_key: Option<&str>,
    ) -> Result<(), JobError> {
        if !matches!(kind, "script" | "audio") {
            return Err(JobError::InvalidTransition("unknown section kind"));
        }
        let mut tx = self.pool.begin().await?;
        let lease = sqlx::query(
            "SELECT 1 FROM ava_jobs_v2 WHERE id=$1 AND worker_id=$2 AND status='processing' AND lease_expires_at>now() FOR UPDATE",
        )
        .bind(id)
        .bind(worker_id)
        .fetch_optional(&mut *tx)
        .await?;
        if lease.is_none() {
            return Err(JobError::LeaseLost);
        }
        sqlx::query(
            r#"INSERT INTO ava_job_sections(job_id,section_no,section_kind,status,text_content,storage_key)
               VALUES($1,$2,$3,'completed',$4,$5)
               ON CONFLICT(job_id,section_no,section_kind) DO UPDATE SET
                 status='completed',text_content=COALESCE(EXCLUDED.text_content,ava_job_sections.text_content),
                 storage_key=COALESCE(EXCLUDED.storage_key,ava_job_sections.storage_key),updated_at=now()"#,
        )
        .bind(id)
        .bind(section_no)
        .bind(kind)
        .bind(text)
        .bind(storage_key)
        .execute(&mut *tx)
        .await?;
        tx.commit().await?;
        Ok(())
    }

    pub async fn complete(
        &self,
        id: Uuid,
        worker_id: &str,
        audio_storage_key: &str,
    ) -> Result<(), JobError> {
        if audio_storage_key.is_empty() {
            return Err(JobError::InvalidTransition("audio storage key is required"));
        }
        let mut tx = self.pool.begin().await?;
        let result = sqlx::query(
            "UPDATE ava_jobs_v2 SET status='completed',progress=100,message='پادکست آماده است',audio_storage_key=$3,completed_at=now(),lease_expires_at=NULL,worker_id=NULL,updated_at=now() WHERE id=$1 AND worker_id=$2 AND status='processing' AND lease_expires_at>now()",
        )
        .bind(id)
        .bind(worker_id)
        .bind(audio_storage_key)
        .execute(&mut *tx)
        .await?;
        if result.rows_affected() != 1 {
            return Err(JobError::LeaseLost);
        }
        sqlx::query(
            "INSERT INTO ava_job_events(job_id,event_type,progress,message) VALUES($1,'completed',100,'پادکست آماده است')",
        )
        .bind(id)
        .execute(&mut *tx)
        .await?;
        tx.commit().await?;
        Ok(())
    }

    pub async fn fail(
        &self,
        id: Uuid,
        worker_id: &str,
        reason: &str,
        retryable: bool,
        backoff_seconds: i64,
    ) -> Result<(), JobError> {
        let result = sqlx::query(
            r#"UPDATE ava_jobs_v2 SET
                 status=CASE WHEN $4 AND attempt_count<max_attempts THEN 'queued' ELSE 'failed' END,
                 failure_reason=left($3,1200),
                 available_at=CASE WHEN $4 AND attempt_count<max_attempts THEN now()+make_interval(secs=>$5) ELSE available_at END,
                 worker_id=NULL,lease_expires_at=NULL,heartbeat_at=NULL,
                 message=CASE WHEN $4 AND attempt_count<max_attempts THEN 'تلاش مجدد در صف' ELSE 'تولید ناموفق بود' END,
                 updated_at=now()
               WHERE id=$1 AND worker_id=$2 AND status='processing'"#,
        )
        .bind(id)
        .bind(worker_id)
        .bind(reason)
        .bind(retryable)
        .bind(backoff_seconds as f64)
        .execute(&self.pool)
        .await?;
        if result.rows_affected() != 1 {
            return Err(JobError::LeaseLost);
        }
        Ok(())
    }

    pub async fn cancel(&self, id: Uuid, owner_id: &str) -> Result<Job, JobError> {
        let result = sqlx::query(
            "UPDATE ava_jobs_v2 SET status='cancelled',message='درخواست لغو شد',worker_id=NULL,lease_expires_at=NULL,updated_at=now() WHERE id=$1 AND owner_id=$2 AND status IN ('queued','processing')",
        )
        .bind(id)
        .bind(owner_id)
        .execute(&self.pool)
        .await?;
        if result.rows_affected() != 1 {
            return self.get_owned(id, owner_id).await;
        }
        sqlx::query("INSERT INTO ava_job_events(job_id,event_type,message) VALUES($1,'cancelled','درخواست لغو شد')")
            .bind(id)
            .execute(&self.pool)
            .await?;
        self.get_owned(id, owner_id).await
    }
}
