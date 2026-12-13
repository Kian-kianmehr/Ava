-- Ava MVP core schema for Supabase Postgres.
-- RLS is enabled on all app tables; the API roles have no direct table grants.
-- Backend services should access these tables only through a trusted server-side DB credential.

create extension if not exists pgcrypto;

create table if not exists public.ava_users (
  id uuid primary key,
  email text not null unique,
  password_hash text,
  full_name text not null default '',
  email_verified boolean not null default false,
  created_at timestamptz not null default now()
);

create table if not exists public.ava_email_verifications (
  token_hash text primary key,
  user_id uuid not null references public.ava_users(id) on delete cascade,
  expires_at timestamptz not null
);

create table if not exists public.ava_password_resets (
  token_hash text primary key,
  user_id uuid not null references public.ava_users(id) on delete cascade,
  expires_at timestamptz not null
);

create table if not exists public.ava_auth_rate_limits (
  bucket text not null,
  identity text not null,
  created_at timestamptz not null default now()
);
create index if not exists ava_auth_rate_limits_lookup on public.ava_auth_rate_limits(bucket, identity, created_at);

create table if not exists public.ava_podcasts (
  id uuid primary key default gen_random_uuid(),
  user_id uuid not null references public.ava_users(id) on delete cascade,
  topic text not null,
  title text not null,
  duration_minutes integer not null check (duration_minutes between 20 and 60),
  format text not null default 'گفت‌وگو',
  tone text not null default 'هوشمند و خودمانی',
  audience text not null default 'علاقه‌مندان کنجکاو',
  speakers integer not null default 2 check (speakers between 1 and 3),
  voice_id text not null default 'fa-default',
  sources jsonb not null default '[]'::jsonb,
  status text not null default 'draft',
  script text,
  audio_url text,
  visibility text not null default 'private' check (visibility in ('private','public')),
  created_at timestamptz not null default now(),
  updated_at timestamptz not null default now()
);
create index if not exists ava_podcasts_owner_created on public.ava_podcasts(user_id, created_at desc);
create index if not exists ava_podcasts_public_feed on public.ava_podcasts(visibility, status, created_at desc);

create table if not exists public.ava_generation_jobs (
  id uuid primary key default gen_random_uuid(),
  user_id uuid not null references public.ava_users(id) on delete cascade,
  podcast_id uuid references public.ava_podcasts(id) on delete set null,
  status text not null default 'queued',
  progress integer not null default 0 check (progress between 0 and 100),
  message text not null default '',
  request jsonb not null default '{}'::jsonb,
  script text,
  audio_storage_key text,
  error text,
  created_at timestamptz not null default now(),
  updated_at timestamptz not null default now()
);
create index if not exists ava_generation_jobs_owner_created on public.ava_generation_jobs(user_id, created_at desc);

alter table public.ava_users enable row level security;
alter table public.ava_email_verifications enable row level security;
alter table public.ava_password_resets enable row level security;
alter table public.ava_auth_rate_limits enable row level security;
alter table public.ava_podcasts enable row level security;
alter table public.ava_generation_jobs enable row level security;

revoke all on public.ava_users, public.ava_email_verifications, public.ava_password_resets, public.ava_auth_rate_limits, public.ava_podcasts, public.ava_generation_jobs from anon, authenticated;
