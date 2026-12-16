CREATE TABLE IF NOT EXISTS ava_jobs_v2 (
  id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
  owner_id TEXT NOT NULL,
  guest_session_id TEXT,
  idempotency_key TEXT,
  request JSONB NOT NULL,
  status TEXT NOT NULL DEFAULT 'queued'
    CHECK (status IN ('queued','processing','completed','failed','cancelled')),
  progress SMALLINT NOT NULL DEFAULT 0 CHECK (progress BETWEEN 0 AND 100),
  message TEXT NOT NULL DEFAULT 'Queued',
  script TEXT,
  audio_storage_key TEXT,
  failure_reason TEXT,
  attempt_count INTEGER NOT NULL DEFAULT 0 CHECK (attempt_count >= 0),
  max_attempts INTEGER NOT NULL DEFAULT 3 CHECK (max_attempts BETWEEN 1 AND 10),
  worker_id TEXT,
  lease_expires_at TIMESTAMPTZ,
  heartbeat_at TIMESTAMPTZ,
  available_at TIMESTAMPTZ NOT NULL DEFAULT now(),
  started_at TIMESTAMPTZ,
  completed_at TIMESTAMPTZ,
  expires_at TIMESTAMPTZ NOT NULL DEFAULT now() + interval '7 days',
  created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
  updated_at TIMESTAMPTZ NOT NULL DEFAULT now(),
  CHECK (status <> 'completed' OR (audio_storage_key IS NOT NULL AND progress = 100))
);
CREATE UNIQUE INDEX IF NOT EXISTS ava_jobs_v2_idempotency
  ON ava_jobs_v2(owner_id, idempotency_key) WHERE idempotency_key IS NOT NULL;
CREATE INDEX IF NOT EXISTS ava_jobs_v2_claim
  ON ava_jobs_v2(status, available_at, lease_expires_at, created_at);
CREATE INDEX IF NOT EXISTS ava_jobs_v2_owner
  ON ava_jobs_v2(owner_id, created_at DESC);
CREATE TABLE IF NOT EXISTS ava_job_sections (
  job_id UUID NOT NULL REFERENCES ava_jobs_v2(id) ON DELETE CASCADE,
  section_no INTEGER NOT NULL CHECK (section_no >= 0),
  section_kind TEXT NOT NULL CHECK (section_kind IN ('script','audio')),
  status TEXT NOT NULL DEFAULT 'pending'
    CHECK (status IN ('pending','processing','completed','failed')),
  text_content TEXT,
  storage_key TEXT,
  attempt_count INTEGER NOT NULL DEFAULT 0,
  failure_reason TEXT,
  updated_at TIMESTAMPTZ NOT NULL DEFAULT now(),
  PRIMARY KEY (job_id, section_no, section_kind)
);
CREATE TABLE IF NOT EXISTS ava_job_events (
  id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  job_id UUID NOT NULL REFERENCES ava_jobs_v2(id) ON DELETE CASCADE,
  event_type TEXT NOT NULL,
  progress SMALLINT CHECK (progress BETWEEN 0 AND 100),
  message TEXT,
  payload JSONB NOT NULL DEFAULT '{}'::jsonb,
  created_at TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS ava_job_events_timeline ON ava_job_events(job_id, id);
