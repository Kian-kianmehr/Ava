import base64
import hashlib
import hmac
import json
import os
import sqlite3
import time
import uuid
import urllib.request
import urllib.error
from pathlib import Path

from fastapi import FastAPI, Header, HTTPException, Query
from pydantic import BaseModel, Field

DB = os.getenv("PODCAST_DB_PATH", "/data/ava-podcasts.sqlite3")
SECRET = os.getenv("JWT_SECRET", "")
AUTH_URL = os.getenv("AUTH_SERVICE_URL", "https://ava-auth-service-4vux.onrender.com").rstrip("/")


def db():
    Path(DB).parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(DB, check_same_thread=False)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    conn.execute(
        "CREATE TABLE IF NOT EXISTS podcasts ("
        "id TEXT PRIMARY KEY, user_id TEXT, topic TEXT, title TEXT, duration INTEGER, "
        "format TEXT, tone TEXT, audience TEXT, speakers INTEGER, voice_id TEXT, "
        "sources TEXT, status TEXT, script TEXT, tts_script TEXT, audio_url TEXT, created_at INTEGER, "
        "visibility TEXT NOT NULL DEFAULT 'private', description TEXT NOT NULL DEFAULT '', "
        "cover_url TEXT NOT NULL DEFAULT '', like_count INTEGER NOT NULL DEFAULT 0, "
        "comment_count INTEGER NOT NULL DEFAULT 0, play_count INTEGER NOT NULL DEFAULT 0)"
    )
    columns = {row["name"] for row in conn.execute("PRAGMA table_info(podcasts)")}
    for col, ddl in [
        ("visibility", "ALTER TABLE podcasts ADD COLUMN visibility TEXT NOT NULL DEFAULT 'private'"),
        ("tts_script", "ALTER TABLE podcasts ADD COLUMN tts_script TEXT"),
        ("description", "ALTER TABLE podcasts ADD COLUMN description TEXT NOT NULL DEFAULT ''"),
        ("cover_url", "ALTER TABLE podcasts ADD COLUMN cover_url TEXT NOT NULL DEFAULT ''"),
        ("like_count", "ALTER TABLE podcasts ADD COLUMN like_count INTEGER NOT NULL DEFAULT 0"),
        ("comment_count", "ALTER TABLE podcasts ADD COLUMN comment_count INTEGER NOT NULL DEFAULT 0"),
        ("play_count", "ALTER TABLE podcasts ADD COLUMN play_count INTEGER NOT NULL DEFAULT 0"),
    ]:
        if col not in columns:
            try:
                conn.execute(ddl)
            except Exception:
                pass
    conn.executescript(
        """
        CREATE TABLE IF NOT EXISTS profiles (
            user_id TEXT PRIMARY KEY, username TEXT UNIQUE, display_name TEXT NOT NULL DEFAULT '',
            bio TEXT NOT NULL DEFAULT '', avatar_url TEXT NOT NULL DEFAULT '',
            follower_count INTEGER NOT NULL DEFAULT 0, following_count INTEGER NOT NULL DEFAULT 0,
            episode_count INTEGER NOT NULL DEFAULT 0, total_plays INTEGER NOT NULL DEFAULT 0,
            created_at INTEGER NOT NULL, updated_at INTEGER NOT NULL
        );
        CREATE TABLE IF NOT EXISTS follows (
            follower_id TEXT NOT NULL, following_id TEXT NOT NULL, created_at INTEGER NOT NULL,
            PRIMARY KEY (follower_id, following_id), CHECK (follower_id <> following_id)
        );
        CREATE INDEX IF NOT EXISTS idx_follows_following ON follows(following_id);
        CREATE TABLE IF NOT EXISTS episode_likes (
            user_id TEXT NOT NULL, podcast_id TEXT NOT NULL, created_at INTEGER NOT NULL,
            PRIMARY KEY (user_id, podcast_id)
        );
        CREATE TABLE IF NOT EXISTS bookmarks (
            user_id TEXT NOT NULL, podcast_id TEXT NOT NULL, created_at INTEGER NOT NULL,
            PRIMARY KEY (user_id, podcast_id)
        );
        CREATE TABLE IF NOT EXISTS comments (
            id TEXT PRIMARY KEY, podcast_id TEXT NOT NULL, user_id TEXT NOT NULL, parent_id TEXT,
            body TEXT NOT NULL, created_at INTEGER NOT NULL, updated_at INTEGER NOT NULL,
            deleted INTEGER NOT NULL DEFAULT 0
        );
        CREATE TABLE IF NOT EXISTS listening_history (
            user_id TEXT NOT NULL, podcast_id TEXT NOT NULL, position_seconds REAL NOT NULL DEFAULT 0,
            duration_seconds REAL NOT NULL DEFAULT 0, completed INTEGER NOT NULL DEFAULT 0,
            updated_at INTEGER NOT NULL, PRIMARY KEY (user_id, podcast_id)
        );
        CREATE TABLE IF NOT EXISTS notifications (
            id TEXT PRIMARY KEY, user_id TEXT NOT NULL, type TEXT NOT NULL, actor_id TEXT,
            podcast_id TEXT, comment_id TEXT, message TEXT, read INTEGER NOT NULL DEFAULT 0,
            created_at INTEGER NOT NULL
        );
        """
    )
    conn.commit()
    return conn


def owner(auth):
    if not auth or not auth.startswith("Bearer "):
        raise HTTPException(401, "توکن ورود ارسال نشده است")
    if SECRET:
        try:
            token = auth.removeprefix("Bearer ")
            header, payload, signature = token.split(".")
            expected = base64.urlsafe_b64encode(
                hmac.new(SECRET.encode(), (header + "." + payload).encode(), hashlib.sha256).digest()
            ).rstrip(b"=").decode()
            data = json.loads(base64.urlsafe_b64decode(payload + "=" * ((4 - len(payload) % 4) % 4)))
            if not hmac.compare_digest(signature, expected) or data.get("exp", 0) <= time.time() or not data.get("sub"):
                raise ValueError
            return str(data["sub"])
        except Exception:
            raise HTTPException(401, "توکن نامعتبر یا منقضی شده است")
    if not auth.startswith("Bearer "):
        raise HTTPException(401, "توکن ورود ارسال نشده است")
    request = urllib.request.Request(AUTH_URL + "/me", headers={"Authorization": auth})
    try:
        with urllib.request.urlopen(request, timeout=12) as response:
            result = json.loads(response.read().decode("utf-8"))
        if not result.get("id"):
            raise HTTPException(401, "توکن نامعتبر یا منقضی شده است")
        return str(result["id"])
    except urllib.error.HTTPError:
        raise HTTPException(401, "توکن نامعتبر یا منقضی شده است")
    except Exception:
        raise HTTPException(503, "سرویس احراز هویت در دسترس نیست")


def optional_owner(auth):
    try:
        return owner(auth)
    except Exception:
        return None


def ensure_profile(conn, user_id, display_name=""):
    row = conn.execute("SELECT * FROM profiles WHERE user_id=?", (user_id,)).fetchone()
    if row:
        return dict(row)
    now = int(time.time())
    username = f"user_{user_id[:8]}"
    conn.execute(
        "INSERT OR IGNORE INTO profiles (user_id, username, display_name, bio, avatar_url, follower_count, following_count, episode_count, total_plays, created_at, updated_at) VALUES (?,?,?,?,?,?,?,?,?,?,?)",
        (user_id, username, display_name or username, "", "", 0, 0, 0, 0, now, now),
    )
    conn.commit()
    row = conn.execute("SELECT * FROM profiles WHERE user_id=?", (user_id,)).fetchone()
    return dict(row) if row else {"user_id": user_id, "username": username, "display_name": display_name or username}


def row_to_podcast(row):
    item = dict(row)
    item["duration_minutes"] = item.pop("duration", item.get("duration_minutes"))
    # Keep the synthesis source private; the public transcript remains script.
    item.pop("tts_script", None)
    return item


def can_view(row, viewer_id):
    if row.get("visibility") == "public":
        return True
    return bool(viewer_id and viewer_id == row.get("user_id"))


def notify(conn, user_id, ntype, actor_id=None, podcast_id=None, comment_id=None, message=""):
    if actor_id and actor_id == user_id:
        return
    conn.execute(
        "INSERT INTO notifications (id, user_id, type, actor_id, podcast_id, comment_id, message, read, created_at) VALUES (?,?,?,?,?,?,?,0,?)",
        (str(uuid.uuid4()), user_id, ntype, actor_id, podcast_id, comment_id, message, int(time.time())),
    )


app = FastAPI(title="Ava Podcast Service", version="2.0-social")


class Project(BaseModel):
    topic: str = Field(min_length=2, max_length=500)
    duration_minutes: int = Field(ge=20, le=60)
    format: str = "گفت‌وگو"
    tone: str = "هوشمند و خودمانی"
    audience: str = "علاقه‌مندان کنجکاو"
    speakers: int = Field(default=2, ge=1, le=3)
    voice_id: str = "fa-default"
    sources: list = Field(default_factory=list)
    visibility: str = Field(default="private", pattern="^(private|public)$")
    description: str = ""
    title: str | None = None


class ProfileUpdate(BaseModel):
    username: str | None = Field(default=None, min_length=3, max_length=32)
    display_name: str | None = Field(default=None, max_length=80)
    bio: str | None = Field(default=None, max_length=500)
    avatar_url: str | None = Field(default=None, max_length=500)


class CommentCreate(BaseModel):
    body: str = Field(min_length=1, max_length=2000)
    parent_id: str | None = None


class ListeningUpdate(BaseModel):
    position_seconds: float = Field(ge=0)
    duration_seconds: float = Field(ge=0, default=0)
    completed: bool = False


@app.get("/health")
def health():
    return {"service": "podcast-service", "status": "ok", "version": "2.0-social", "duration_minutes": {"min": 20, "max": 60}, "social": ["profiles", "follows", "likes", "bookmarks", "comments", "notifications", "listening"]}


@app.get("/contract")
def contract():
    return {"service": "podcasts", "version": "2.0-social", "implemented": ["POST /projects", "GET /projects", "GET /projects/{id}", "PATCH /projects/{id}", "DELETE /projects/{id}", "GET /public", "GET /public/{id}", "GET /search", "GET /home", "GET /feed/following", "GET /profiles/me", "PATCH /profiles/me", "GET /profiles/{user_id}", "POST /follows/{user_id}", "DELETE /follows/{user_id}", "GET /follows/{user_id}/followers", "GET /follows/{user_id}/following", "POST /likes/{podcast_id}", "DELETE /likes/{podcast_id}", "GET /likes", "POST /bookmarks/{podcast_id}", "DELETE /bookmarks/{podcast_id}", "GET /bookmarks", "GET /comments/{podcast_id}", "POST /comments/{podcast_id}", "DELETE /comments/{comment_id}", "GET /notifications", "POST /notifications/read", "PUT /listening/{podcast_id}", "GET /listening"], "duration_minutes": {"min": 20, "max": 60}, "status": "implemented"}


@app.post("/projects", status_code=201)
def create(project: Project, authorization: str = Header(default="")):
    user = owner(authorization)
    podcast_id = str(uuid.uuid4())
    created_at = int(time.time())
    title = (project.title or project.topic).strip()[:200]
    with db() as conn:
        ensure_profile(conn, user)
        conn.execute(
            "INSERT INTO podcasts (id,user_id,topic,title,duration,format,tone,audience,speakers,voice_id,sources,status,script,audio_url,created_at,visibility,description) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
            (podcast_id, user, project.topic, title, project.duration_minutes, project.format, project.tone, project.audience, project.speakers, project.voice_id, json.dumps(project.sources, ensure_ascii=False), "draft", None, None, created_at, project.visibility, project.description or ""),
        )
        conn.execute("UPDATE profiles SET episode_count = episode_count + 1, updated_at=? WHERE user_id=?", (created_at, user))
        conn.commit()
    return get_project(podcast_id, authorization)


@app.get("/projects")
def list_projects(authorization: str = Header(default="")):
    user = owner(authorization)
    with db() as conn:
        rows = conn.execute("SELECT * FROM podcasts WHERE user_id=? ORDER BY created_at DESC", (user,)).fetchall()
    return {"podcasts": [row_to_podcast(r) for r in rows]}


@app.get("/projects/{podcast_id}")
def get_project(podcast_id: str, authorization: str = Header(default="")):
    user = owner(authorization)
    with db() as conn:
        row = conn.execute("SELECT * FROM podcasts WHERE id=? AND user_id=?", (podcast_id, user)).fetchone()
    if not row:
        raise HTTPException(404, "پادکست پیدا نشد")
    return row_to_podcast(row)


@app.patch("/projects/{podcast_id}")
def patch_project(podcast_id: str, body: dict, authorization: str = Header(default="")):
    user = owner(authorization)
    allowed = {"title", "status", "script", "tts_script", "audio_url", "visibility", "description", "cover_url"}
    values = {k: v for k, v in body.items() if k in allowed}
    if "visibility" in values and values["visibility"] not in {"private", "public"}:
        raise HTTPException(400, "visibility must be private or public")
    if not values:
        raise HTTPException(400, "فیلد قابل ویرایشی ارسال نشده")
    with db() as conn:
        result = conn.execute("UPDATE podcasts SET " + ",".join(f"{k}=?" for k in values) + " WHERE id=? AND user_id=?", (*values.values(), podcast_id, user))
        conn.commit()
        if not result.rowcount:
            raise HTTPException(404, "پادکست پیدا نشد")
        if values.get("visibility") == "public" or values.get("status") == "completed":
            row = conn.execute("SELECT * FROM podcasts WHERE id=?", (podcast_id,)).fetchone()
            if row and row["visibility"] == "public" and row["status"] == "completed":
                for f in conn.execute("SELECT follower_id FROM follows WHERE following_id=?", (user,)).fetchall():
                    notify(conn, f["follower_id"], "new_episode", actor_id=user, podcast_id=podcast_id, message="اپیزود جدید از سازنده‌ای که دنبال می‌کنید")
                conn.commit()
    return get_project(podcast_id, authorization)


@app.delete("/projects/{podcast_id}", status_code=204)
def delete_project(podcast_id: str, authorization: str = Header(default="")):
    user = owner(authorization)
    with db() as conn:
        result = conn.execute("DELETE FROM podcasts WHERE id=? AND user_id=?", (podcast_id, user))
        if result.rowcount:
            conn.execute("UPDATE profiles SET episode_count = MAX(0, episode_count - 1), updated_at=? WHERE user_id=?", (int(time.time()), user))
        conn.commit()
    if not result.rowcount:
        raise HTTPException(404, "پادکست پیدا نشد")


@app.get("/public")
def list_public(limit: int = Query(default=40, ge=1, le=100), offset: int = Query(default=0, ge=0)):
    with db() as conn:
        rows = conn.execute("SELECT * FROM podcasts WHERE visibility='public' AND status='completed' ORDER BY created_at DESC LIMIT ? OFFSET ?", (limit, offset)).fetchall()
    return {"podcasts": [row_to_podcast(r) for r in rows]}


@app.get("/public/{podcast_id}")
def get_public(podcast_id: str, authorization: str = Header(default="")):
    viewer = optional_owner(authorization)
    with db() as conn:
        row = conn.execute("SELECT * FROM podcasts WHERE id=?", (podcast_id,)).fetchone()
        if not row:
            raise HTTPException(404, "پادکست پیدا نشد")
        item = row_to_podcast(row)
        if not can_view(item, viewer):
            raise HTTPException(404, "پادکست پیدا نشد")
        liked = bookmarked = False
        if viewer:
            liked = bool(conn.execute("SELECT 1 FROM episode_likes WHERE user_id=? AND podcast_id=?", (viewer, podcast_id)).fetchone())
            bookmarked = bool(conn.execute("SELECT 1 FROM bookmarks WHERE user_id=? AND podcast_id=?", (viewer, podcast_id)).fetchone())
        item["liked"] = liked
        item["bookmarked"] = bookmarked
        profile = conn.execute("SELECT * FROM profiles WHERE user_id=?", (item["user_id"],)).fetchone()
        if profile:
            item["creator"] = {"user_id": profile["user_id"], "username": profile["username"], "display_name": profile["display_name"], "avatar_url": profile["avatar_url"]}
    return item


@app.get("/search")
def search(q: str = Query(min_length=1, max_length=120), limit: int = Query(default=30, ge=1, le=50), authorization: str = Header(default="")):
    term = f"%{q.strip()}%"
    with db() as conn:
        episodes = conn.execute("SELECT * FROM podcasts WHERE visibility='public' AND status='completed' AND (title LIKE ? OR topic LIKE ? OR description LIKE ?) ORDER BY created_at DESC LIMIT ?", (term, term, term, limit)).fetchall()
        creators = conn.execute("SELECT * FROM profiles WHERE username LIKE ? OR display_name LIKE ? OR bio LIKE ? LIMIT ?", (term, term, term, min(20, limit))).fetchall()
    return {"query": q, "episodes": [row_to_podcast(r) for r in episodes], "creators": [dict(r) for r in creators]}


@app.get("/home")
def home_feed(authorization: str = Header(default="")):
    viewer = optional_owner(authorization)
    with db() as conn:
        trending = conn.execute("SELECT * FROM podcasts WHERE visibility='public' AND status='completed' ORDER BY like_count DESC, play_count DESC, created_at DESC LIMIT 12").fetchall()
        recent = conn.execute("SELECT * FROM podcasts WHERE visibility='public' AND status='completed' ORDER BY created_at DESC LIMIT 12").fetchall()
        following_eps, continue_listening = [], []
        if viewer:
            following_eps = conn.execute("SELECT p.* FROM podcasts p JOIN follows f ON f.following_id = p.user_id WHERE f.follower_id=? AND p.visibility='public' AND p.status='completed' ORDER BY p.created_at DESC LIMIT 20", (viewer,)).fetchall()
            continue_listening = conn.execute("SELECT p.*, h.position_seconds, h.duration_seconds FROM listening_history h JOIN podcasts p ON p.id = h.podcast_id WHERE h.user_id=? AND h.completed=0 AND (p.visibility='public' OR p.user_id=?) ORDER BY h.updated_at DESC LIMIT 10", (viewer, viewer)).fetchall()
        new_creators = conn.execute("SELECT * FROM profiles ORDER BY created_at DESC LIMIT 8").fetchall()
    return {"trending": [row_to_podcast(r) for r in trending], "recent": [row_to_podcast(r) for r in recent], "from_following": [row_to_podcast(r) for r in following_eps], "continue_listening": [row_to_podcast(r) for r in continue_listening], "new_creators": [dict(r) for r in new_creators]}


@app.get("/feed/following")
def following_feed(authorization: str = Header(default=""), limit: int = Query(default=30, ge=1, le=50)):
    user = owner(authorization)
    with db() as conn:
        rows = conn.execute("SELECT p.* FROM podcasts p JOIN follows f ON f.following_id = p.user_id WHERE f.follower_id=? AND p.visibility='public' AND p.status='completed' ORDER BY p.created_at DESC LIMIT ?", (user, limit)).fetchall()
    return {"podcasts": [row_to_podcast(r) for r in rows]}


@app.get("/profiles/me")
def my_profile(authorization: str = Header(default="")):
    user = owner(authorization)
    with db() as conn:
        return ensure_profile(conn, user)


@app.patch("/profiles/me")
def update_profile(body: ProfileUpdate, authorization: str = Header(default="")):
    user = owner(authorization)
    with db() as conn:
        ensure_profile(conn, user)
        updates = {}
        if body.username is not None:
            uname = body.username.strip().lower().replace(" ", "_")
            if len(uname) < 3:
                raise HTTPException(400, "نام کاربری نامعتبر است")
            if conn.execute("SELECT user_id FROM profiles WHERE username=? AND user_id<>?", (uname, user)).fetchone():
                raise HTTPException(409, "این نام کاربری قبلاً گرفته شده")
            updates["username"] = uname
        if body.display_name is not None:
            updates["display_name"] = body.display_name.strip()[:80]
        if body.bio is not None:
            updates["bio"] = body.bio.strip()[:500]
        if body.avatar_url is not None:
            updates["avatar_url"] = body.avatar_url.strip()[:500]
        if not updates:
            raise HTTPException(400, "فیلدی برای به‌روزرسانی ارسال نشده")
        updates["updated_at"] = int(time.time())
        conn.execute("UPDATE profiles SET " + ",".join(f"{k}=?" for k in updates) + " WHERE user_id=?", (*updates.values(), user))
        conn.commit()
        return dict(conn.execute("SELECT * FROM profiles WHERE user_id=?", (user,)).fetchone())


@app.get("/profiles/{user_id}")
def get_profile(user_id: str, authorization: str = Header(default="")):
    viewer = optional_owner(authorization)
    with db() as conn:
        row = conn.execute("SELECT * FROM profiles WHERE user_id=?", (user_id,)).fetchone()
        if not row:
            if not conn.execute("SELECT 1 FROM podcasts WHERE user_id=? AND visibility='public' LIMIT 1", (user_id,)).fetchone():
                raise HTTPException(404, "پروفایل پیدا نشد")
            row = ensure_profile(conn, user_id)
        profile = dict(row)
        profile["is_following"] = False
        if viewer and viewer != user_id:
            profile["is_following"] = bool(conn.execute("SELECT 1 FROM follows WHERE follower_id=? AND following_id=?", (viewer, user_id)).fetchone())
        eps = conn.execute("SELECT * FROM podcasts WHERE user_id=? AND visibility='public' AND status='completed' ORDER BY created_at DESC LIMIT 50", (user_id,)).fetchall()
        profile["podcasts"] = [row_to_podcast(r) for r in eps]
    return profile


@app.post("/follows/{target_id}", status_code=201)
def follow(target_id: str, authorization: str = Header(default="")):
    user = owner(authorization)
    if user == target_id:
        raise HTTPException(400, "نمی‌توانید خودتان را دنبال کنید")
    with db() as conn:
        ensure_profile(conn, user)
        ensure_profile(conn, target_id)
        try:
            conn.execute("INSERT INTO follows (follower_id, following_id, created_at) VALUES (?,?,?)", (user, target_id, int(time.time())))
        except sqlite3.IntegrityError:
            return {"ok": True, "following": True}
        conn.execute("UPDATE profiles SET following_count = following_count + 1, updated_at=? WHERE user_id=?", (int(time.time()), user))
        conn.execute("UPDATE profiles SET follower_count = follower_count + 1, updated_at=? WHERE user_id=?", (int(time.time()), target_id))
        notify(conn, target_id, "new_follower", actor_id=user, message="دنبال‌کننده جدید")
        conn.commit()
    return {"ok": True, "following": True}


@app.delete("/follows/{target_id}", status_code=204)
def unfollow(target_id: str, authorization: str = Header(default="")):
    user = owner(authorization)
    with db() as conn:
        result = conn.execute("DELETE FROM follows WHERE follower_id=? AND following_id=?", (user, target_id))
        if result.rowcount:
            conn.execute("UPDATE profiles SET following_count = MAX(0, following_count - 1), updated_at=? WHERE user_id=?", (int(time.time()), user))
            conn.execute("UPDATE profiles SET follower_count = MAX(0, follower_count - 1), updated_at=? WHERE user_id=?", (int(time.time()), target_id))
        conn.commit()


@app.get("/follows/{user_id}/followers")
def list_followers(user_id: str, limit: int = Query(default=50, ge=1, le=100)):
    with db() as conn:
        rows = conn.execute("SELECT p.* FROM profiles p JOIN follows f ON f.follower_id = p.user_id WHERE f.following_id=? ORDER BY f.created_at DESC LIMIT ?", (user_id, limit)).fetchall()
    return {"followers": [dict(r) for r in rows]}


@app.get("/follows/{user_id}/following")
def list_following(user_id: str, limit: int = Query(default=50, ge=1, le=100)):
    with db() as conn:
        rows = conn.execute("SELECT p.* FROM profiles p JOIN follows f ON f.following_id = p.user_id WHERE f.follower_id=? ORDER BY f.created_at DESC LIMIT ?", (user_id, limit)).fetchall()
    return {"following": [dict(r) for r in rows]}


@app.post("/likes/{podcast_id}", status_code=201)
def like(podcast_id: str, authorization: str = Header(default="")):
    user = owner(authorization)
    with db() as conn:
        row = conn.execute("SELECT * FROM podcasts WHERE id=?", (podcast_id,)).fetchone()
        if not row or not can_view(dict(row), user):
            raise HTTPException(404, "پادکست پیدا نشد")
        try:
            conn.execute("INSERT INTO episode_likes (user_id, podcast_id, created_at) VALUES (?,?,?)", (user, podcast_id, int(time.time())))
        except sqlite3.IntegrityError:
            return {"ok": True, "liked": True}
        conn.execute("UPDATE podcasts SET like_count = like_count + 1 WHERE id=?", (podcast_id,))
        notify(conn, dict(row)["user_id"], "like", actor_id=user, podcast_id=podcast_id, message="لایک جدید")
        conn.commit()
    return {"ok": True, "liked": True}


@app.delete("/likes/{podcast_id}", status_code=204)
def unlike(podcast_id: str, authorization: str = Header(default="")):
    user = owner(authorization)
    with db() as conn:
        result = conn.execute("DELETE FROM episode_likes WHERE user_id=? AND podcast_id=?", (user, podcast_id))
        if result.rowcount:
            conn.execute("UPDATE podcasts SET like_count = MAX(0, like_count - 1) WHERE id=?", (podcast_id,))
        conn.commit()


@app.get("/likes")
def my_likes(authorization: str = Header(default="")):
    user = owner(authorization)
    with db() as conn:
        rows = conn.execute("SELECT p.* FROM podcasts p JOIN episode_likes l ON l.podcast_id = p.id WHERE l.user_id=? AND (p.visibility='public' OR p.user_id=?) ORDER BY l.created_at DESC", (user, user)).fetchall()
    return {"podcasts": [row_to_podcast(r) for r in rows]}


@app.post("/bookmarks/{podcast_id}", status_code=201)
def bookmark(podcast_id: str, authorization: str = Header(default="")):
    user = owner(authorization)
    with db() as conn:
        row = conn.execute("SELECT * FROM podcasts WHERE id=?", (podcast_id,)).fetchone()
        if not row or not can_view(dict(row), user):
            raise HTTPException(404, "پادکست پیدا نشد")
        try:
            conn.execute("INSERT INTO bookmarks (user_id, podcast_id, created_at) VALUES (?,?,?)", (user, podcast_id, int(time.time())))
        except sqlite3.IntegrityError:
            return {"ok": True, "bookmarked": True}
        conn.commit()
    return {"ok": True, "bookmarked": True}


@app.delete("/bookmarks/{podcast_id}", status_code=204)
def unbookmark(podcast_id: str, authorization: str = Header(default="")):
    user = owner(authorization)
    with db() as conn:
        conn.execute("DELETE FROM bookmarks WHERE user_id=? AND podcast_id=?", (user, podcast_id))
        conn.commit()


@app.get("/bookmarks")
def my_bookmarks(authorization: str = Header(default="")):
    user = owner(authorization)
    with db() as conn:
        rows = conn.execute("SELECT p.* FROM podcasts p JOIN bookmarks b ON b.podcast_id = p.id WHERE b.user_id=? AND (p.visibility='public' OR p.user_id=?) ORDER BY b.created_at DESC", (user, user)).fetchall()
    return {"podcasts": [row_to_podcast(r) for r in rows]}


@app.get("/comments/{podcast_id}")
def list_comments(podcast_id: str, authorization: str = Header(default=""), limit: int = Query(default=50, ge=1, le=100)):
    viewer = optional_owner(authorization)
    with db() as conn:
        row = conn.execute("SELECT * FROM podcasts WHERE id=?", (podcast_id,)).fetchone()
        if not row or not can_view(dict(row), viewer):
            raise HTTPException(404, "پادکست پیدا نشد")
        rows = conn.execute("SELECT c.*, p.username, p.display_name, p.avatar_url FROM comments c LEFT JOIN profiles p ON p.user_id = c.user_id WHERE c.podcast_id=? AND c.deleted=0 ORDER BY c.created_at ASC LIMIT ?", (podcast_id, limit)).fetchall()
    return {"comments": [dict(r) for r in rows]}


@app.post("/comments/{podcast_id}", status_code=201)
def create_comment(podcast_id: str, body: CommentCreate, authorization: str = Header(default="")):
    user = owner(authorization)
    text = body.body.strip()
    if not text:
        raise HTTPException(400, "متن کامنت خالی است")
    with db() as conn:
        row = conn.execute("SELECT * FROM podcasts WHERE id=?", (podcast_id,)).fetchone()
        if not row or not can_view(dict(row), user):
            raise HTTPException(404, "پادکست پیدا نشد")
        item = dict(row)
        parent = body.parent_id
        if parent and not conn.execute("SELECT id FROM comments WHERE id=? AND podcast_id=? AND deleted=0", (parent, podcast_id)).fetchone():
            raise HTTPException(400, "کامنت والد پیدا نشد")
        cid = str(uuid.uuid4())
        now = int(time.time())
        ensure_profile(conn, user)
        conn.execute("INSERT INTO comments (id, podcast_id, user_id, parent_id, body, created_at, updated_at, deleted) VALUES (?,?,?,?,?,?,?,0)", (cid, podcast_id, user, parent, text, now, now))
        conn.execute("UPDATE podcasts SET comment_count = comment_count + 1 WHERE id=?", (podcast_id,))
        notify(conn, item["user_id"], "comment", actor_id=user, podcast_id=podcast_id, comment_id=cid, message="کامنت جدید")
        if parent:
            prow = conn.execute("SELECT user_id FROM comments WHERE id=?", (parent,)).fetchone()
            if prow:
                notify(conn, prow["user_id"], "comment_reply", actor_id=user, podcast_id=podcast_id, comment_id=cid, message="پاسخ به کامنت شما")
        conn.commit()
        full = conn.execute("SELECT c.*, p.username, p.display_name, p.avatar_url FROM comments c LEFT JOIN profiles p ON p.user_id = c.user_id WHERE c.id=?", (cid,)).fetchone()
    return dict(full)


@app.delete("/comments/{comment_id}", status_code=204)
def delete_comment(comment_id: str, authorization: str = Header(default="")):
    user = owner(authorization)
    with db() as conn:
        row = conn.execute("SELECT * FROM comments WHERE id=?", (comment_id,)).fetchone()
        if not row:
            raise HTTPException(404, "کامنت پیدا نشد")
        if row["user_id"] != user:
            raise HTTPException(403, "فقط نویسنده می‌تواند کامنت را حذف کند")
        conn.execute("UPDATE comments SET deleted=1, body='', updated_at=? WHERE id=?", (int(time.time()), comment_id))
        conn.execute("UPDATE podcasts SET comment_count = MAX(0, comment_count - 1) WHERE id=?", (row["podcast_id"],))
        conn.commit()


@app.get("/notifications")
def list_notifications(authorization: str = Header(default=""), limit: int = Query(default=40, ge=1, le=100), unread_only: bool = False):
    user = owner(authorization)
    with db() as conn:
        if unread_only:
            rows = conn.execute("SELECT * FROM notifications WHERE user_id=? AND read=0 ORDER BY created_at DESC LIMIT ?", (user, limit)).fetchall()
        else:
            rows = conn.execute("SELECT * FROM notifications WHERE user_id=? ORDER BY created_at DESC LIMIT ?", (user, limit)).fetchall()
        unread = conn.execute("SELECT COUNT(*) AS c FROM notifications WHERE user_id=? AND read=0", (user,)).fetchone()["c"]
    return {"notifications": [dict(r) for r in rows], "unread_count": unread}


@app.post("/notifications/read")
def mark_notifications_read(body: dict | None = None, authorization: str = Header(default="")):
    user = owner(authorization)
    ids = (body or {}).get("ids")
    with db() as conn:
        if ids and isinstance(ids, list):
            for nid in ids[:100]:
                conn.execute("UPDATE notifications SET read=1 WHERE id=? AND user_id=?", (nid, user))
        else:
            conn.execute("UPDATE notifications SET read=1 WHERE user_id=?", (user,))
        conn.commit()
    return {"ok": True}


@app.put("/listening/{podcast_id}")
def upsert_listening(podcast_id: str, body: ListeningUpdate, authorization: str = Header(default="")):
    user = owner(authorization)
    with db() as conn:
        row = conn.execute("SELECT * FROM podcasts WHERE id=?", (podcast_id,)).fetchone()
        if not row or not can_view(dict(row), user):
            raise HTTPException(404, "پادکست پیدا نشد")
        now = int(time.time())
        conn.execute(
            "INSERT INTO listening_history (user_id, podcast_id, position_seconds, duration_seconds, completed, updated_at) VALUES (?,?,?,?,?,?) ON CONFLICT(user_id, podcast_id) DO UPDATE SET position_seconds=excluded.position_seconds, duration_seconds=excluded.duration_seconds, completed=excluded.completed, updated_at=excluded.updated_at",
            (user, podcast_id, body.position_seconds, body.duration_seconds, 1 if body.completed else 0, now),
        )
        if body.completed:
            conn.execute("UPDATE podcasts SET play_count = play_count + 1 WHERE id=?", (podcast_id,))
        conn.commit()
    return {"ok": True}


@app.get("/listening")
def my_listening(authorization: str = Header(default="")):
    user = owner(authorization)
    with db() as conn:
        rows = conn.execute("SELECT p.*, h.position_seconds, h.duration_seconds, h.completed, h.updated_at AS listened_at FROM listening_history h JOIN podcasts p ON p.id = h.podcast_id WHERE h.user_id=? AND (p.visibility='public' OR p.user_id=?) ORDER BY h.updated_at DESC LIMIT 50", (user, user)).fetchall()
    return {"history": [row_to_podcast(r) for r in rows]}
