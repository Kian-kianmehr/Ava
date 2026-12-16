-- Durable generation orchestration. Existing SQLite-backed endpoints remain untouched
-- until the Rust service passes contract and production recovery tests.
create table if not exists public.ava_jobs_v2 (
  id uuid primary key default gen_random_uuid(),
  owner_id text not null,
  guest_session_id text,
  idempotency_key text,
  request jsonb not null,
  status text not null default 'queued'
    check (status in ('queued','processing','completed','failed','cancelled')),
  progress smallint not null default 0 check (progress between 0 and 100),
  message text not null default 'در صف تولید',
  script text,
  audio_storage_key text,
  failure_reason text,
  attempt_count integer not null default 0 check (attempt_count >= 0),
  max_attempts integer not null default 3 check (max_attempts between 1 and 10),
  worker_id text,
  lease_expires_at timestamptz,
  heartbeat_at timestamptz,
  available_at timestamptz not null default now(),
  started_at timestamptz,
  completed_at timestamptz,
  expires_at timestamptz not null default now() + interval '7 days',
  created_at timestamptz not null default now(),
  updated_at timestamptz not null default now(),
  constraint ava_jobs_v2_audio_completed check (
    status <> 'completed' or (audio_storage_key is not null and progress = 100)
  )
);
create unique index if not exists ava_jobs_v2_idempotency
  on public.ava_jobs_v2(owner_id, idempotency_key)
  where idempotency_key is not null;
create index if not exists ava_jobs_v2_claim
  on public.ava_jobs_v2(status, available_at, lease_expires_at, created_at);
create index if not exists ava_jobs_v2_owner
  on public.ava_jobs_v2(owner_id, created_at desc);

create table if not exists public.ava_job_sections (
  job_id uuid not null references public.ava_jobs_v2(id) on delete cascade,
  section_no integer not null check (section_no >= 0),
  section_kind text not null check (section_kind in ('script','audio')),
  status text not null default 'pending'
    check (status in ('pending','processing','completed','failed')),
  text_content text,
  storage_key text,
  attempt_count integer not null default 0,
  failure_reason text,
  updated_at timestamptz not null default now(),
  primary key (job_id, section_no, section_kind)
);
create index if not exists ava_job_sections_recovery
  on public.ava_job_sections(job_id, status, section_no);

create table if not exists public.ava_job_events (
  id bigint generated always as identity primary key,
  job_id uuid not null references public.ava_jobs_v2(id) on delete cascade,
  event_type text not null,
  progress smallint check (progress between 0 and 100),
  message text,
  payload jsonb not null default '{}'::jsonb,
  created_at timestamptz not null default now()
);
create index if not exists ava_job_events_timeline
  on public.ava_job_events(job_id, id);

alter table public.ava_jobs_v2 enable row level security;
alter table public.ava_job_sections enable row level security;
alter table public.ava_job_events enable row level security;
revoke all on public.ava_jobs_v2, public.ava_job_sections, public.ava_job_events
  from anon, authenticated;

-- Private bucket: only trusted backend credentials may read/write objects.
insert into storage.buckets(id, name, public, file_size_limit, allowed_mime_types)
values ('ava-podcast-audio', 'ava-podcast-audio', false, 157286400, array['audio/mpeg'])
on conflict (id) do update set
  public = false,
  file_size_limit = excluded.file_size_limit,
  allowed_mime_types = excluded.allowed_mime_types;
