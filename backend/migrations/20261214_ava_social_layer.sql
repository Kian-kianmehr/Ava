-- AVA Social Layer migration (Supabase / Postgres)
-- Extends core schema with profiles, follows, likes, comments, bookmarks,
-- listening history, and notifications. Private content remains owner-only.

create extension if not exists pgcrypto;

-- Profiles
create table if not exists public.ava_profiles (
  user_id uuid primary key references public.ava_users(id) on delete cascade,
  username text unique,
  display_name text not null default '',
  bio text not null default '',
  avatar_url text not null default '',
  follower_count integer not null default 0,
  following_count integer not null default 0,
  episode_count integer not null default 0,
  total_plays integer not null default 0,
  created_at timestamptz not null default now(),
  updated_at timestamptz not null default now()
);

-- Enrich podcasts
alter table public.ava_podcasts
  add column if not exists description text not null default '',
  add column if not exists cover_url text not null default '',
  add column if not exists like_count integer not null default 0,
  add column if not exists comment_count integer not null default 0,
  add column if not exists play_count integer not null default 0;

-- Follows
create table if not exists public.ava_follows (
  follower_id uuid not null references public.ava_users(id) on delete cascade,
  following_id uuid not null references public.ava_users(id) on delete cascade,
  created_at timestamptz not null default now(),
  primary key (follower_id, following_id),
  check (follower_id <> following_id)
);
create index if not exists ava_follows_following on public.ava_follows(following_id);

-- Likes
create table if not exists public.ava_episode_likes (
  user_id uuid not null references public.ava_users(id) on delete cascade,
  podcast_id uuid not null references public.ava_podcasts(id) on delete cascade,
  created_at timestamptz not null default now(),
  primary key (user_id, podcast_id)
);
create index if not exists ava_likes_podcast on public.ava_episode_likes(podcast_id);

-- Bookmarks
create table if not exists public.ava_bookmarks (
  user_id uuid not null references public.ava_users(id) on delete cascade,
  podcast_id uuid not null references public.ava_podcasts(id) on delete cascade,
  created_at timestamptz not null default now(),
  primary key (user_id, podcast_id)
);

-- Comments
create table if not exists public.ava_comments (
  id uuid primary key default gen_random_uuid(),
  podcast_id uuid not null references public.ava_podcasts(id) on delete cascade,
  user_id uuid not null references public.ava_users(id) on delete cascade,
  parent_id uuid references public.ava_comments(id) on delete set null,
  body text not null,
  created_at timestamptz not null default now(),
  updated_at timestamptz not null default now(),
  deleted boolean not null default false
);
create index if not exists ava_comments_podcast on public.ava_comments(podcast_id, created_at);

-- Listening history
create table if not exists public.ava_listening_history (
  user_id uuid not null references public.ava_users(id) on delete cascade,
  podcast_id uuid not null references public.ava_podcasts(id) on delete cascade,
  position_seconds double precision not null default 0,
  duration_seconds double precision not null default 0,
  completed boolean not null default false,
  updated_at timestamptz not null default now(),
  primary key (user_id, podcast_id)
);
create index if not exists ava_listening_user on public.ava_listening_history(user_id, updated_at desc);

-- Notifications
create table if not exists public.ava_notifications (
  id uuid primary key default gen_random_uuid(),
  user_id uuid not null references public.ava_users(id) on delete cascade,
  type text not null,
  actor_id uuid references public.ava_users(id) on delete set null,
  podcast_id uuid references public.ava_podcasts(id) on delete set null,
  comment_id uuid,
  message text,
  read boolean not null default false,
  created_at timestamptz not null default now()
);
create index if not exists ava_notifications_user on public.ava_notifications(user_id, created_at desc);

-- RLS
alter table public.ava_profiles enable row level security;
alter table public.ava_follows enable row level security;
alter table public.ava_episode_likes enable row level security;
alter table public.ava_bookmarks enable row level security;
alter table public.ava_comments enable row level security;
alter table public.ava_listening_history enable row level security;
alter table public.ava_notifications enable row level security;

revoke all on public.ava_profiles, public.ava_follows, public.ava_episode_likes,
  public.ava_bookmarks, public.ava_comments, public.ava_listening_history,
  public.ava_notifications from anon, authenticated;
