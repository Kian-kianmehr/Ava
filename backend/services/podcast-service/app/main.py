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

from fastapi import FastAPI, Header, HTTPException
from pydantic import BaseModel, Field

DB = os.getenv("PODCAST_DB_PATH", "/data/ava-podcasts.sqlite3")
SECRET = os.getenv("JWT_SECRET", "")


def db():
    Path(DB).parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(DB)
    conn.row_factory = sqlite3.Row
    conn.execute(
        "CREATE TABLE IF NOT EXISTS podcasts ("
        "id TEXT PRIMARY KEY, user_id TEXT, topic TEXT, title TEXT, duration INTEGER, "
        "format TEXT, tone TEXT, audience TEXT, speakers INTEGER, voice_id TEXT, "
        "sources TEXT, status TEXT, script TEXT, audio_url TEXT, created_at INTEGER, "
        "visibility TEXT NOT NULL DEFAULT 'private')"
    )
    columns = {row["name"] for row in conn.execute("PRAGMA table_info(podcasts)")}
    if "visibility" not in columns:
        conn.execute("ALTER TABLE podcasts ADD COLUMN visibility TEXT NOT NULL DEFAULT 'private'")
    return conn


def owner(auth):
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
            return data["sub"]
        except Exception:
            raise HTTPException(401, "توکن نامعتبر یا منقضی شده است")
    return auth_service_user_id(auth)

def auth_service_user_id(auth):
    if not auth.startswith("Bearer "):
        raise HTTPException(401, "توکن ورود ارسال نشده است")
    auth_url = os.getenv("AUTH_SERVICE_URL", "https://ava-auth-service-4vux.onrender.com").rstrip("/")
    request = urllib.request.Request(auth_url + "/me", headers={"Authorization": auth})
    try:
        with urllib.request.urlopen(request, timeout=12) as response:
            result = json.loads(response.read().decode("utf-8"))
        if not result.get("id"):
            raise HTTPException(401, "توکن نامعتبر یا منقضی شده است")
        return result["id"]
    except urllib.error.HTTPError as error:
        if error.code in (401, 403):
            raise HTTPException(401, "توکن نامعتبر یا منقضی شده است")
        raise HTTPException(503, "سرویس احراز هویت موقتاً در دسترس نیست")
    except urllib.error.URLError:
        raise HTTPException(503, "ارتباط با سرویس احراز هویت برقرار نشد")


class Project(BaseModel):
    topic: str = Field(min_length=2, max_length=1000)
    duration_minutes: int = Field(ge=20, le=60)
    format: str = "مستند"
    tone: str = "هوشمند و خودمانی"
    audience: str = "علاقه‌مندان کنجکاو"
    speakers: int = Field(default=1, ge=1, le=3)
    voice_id: str = "fa-default"
    sources: list[str] = []
    visibility: str = Field(default="private", pattern="^(private|public)$")


app = FastAPI(title="Ava Podcast Service", version="1.3")


@app.get("/health")
def health():
    return {"service": "podcast-service", "status": "ok", "duration_minutes": {"min": 20, "max": 60}}


@app.post("/projects", status_code=201)
def create(project: Project, authorization: str = Header(default="")):
    podcast_id = str(uuid.uuid4())
    created_at = int(time.time())
    values = (
        podcast_id, owner(authorization), project.topic, project.topic,
        project.duration_minutes, project.format, project.tone, project.audience,
        project.speakers, project.voice_id, json.dumps(project.sources, ensure_ascii=False),
        "draft", None, None, created_at, project.visibility,
    )
    with db() as conn:
        conn.execute("INSERT INTO podcasts VALUES (" + ",".join("?" for _ in values) + ")", values)
    return {
        "id": podcast_id, "title": project.topic, "topic": project.topic,
        "duration_minutes": project.duration_minutes, "format": project.format,
        "tone": project.tone, "audience": project.audience, "speakers": project.speakers,
        "voice_id": project.voice_id, "sources": project.sources, "status": "draft",
        "created_at": created_at, "visibility": project.visibility,
    }


@app.get("/projects")
def listing(authorization: str = Header(default="")):
    user = owner(authorization)
    with db() as conn:
        rows = conn.execute(
            "SELECT id,title,topic,duration,status,created_at,audio_url,script,visibility "
            "FROM podcasts WHERE user_id=? ORDER BY created_at DESC", (user,)
        ).fetchall()
    return {"podcasts": [dict(row) | {"duration_minutes": row["duration"]} for row in rows]}


@app.get("/public")
def public_listing():
    with db() as conn:
        rows = conn.execute(
            "SELECT id,title,topic,duration,status,created_at,audio_url,script,visibility "
            "FROM podcasts WHERE visibility='public' AND status='completed' ORDER BY created_at DESC"
        ).fetchall()
    podcasts = []
    for row in rows:
        item = dict(row)
        item["duration_minutes"] = item.pop("duration")
        if item["audio_url"]:
            item["audio_url"] = item["audio_url"].replace("/audio", "/audio/public")
        podcasts.append(item)
    return {"podcasts": podcasts}


@app.get("/public/{podcast_id}")
def public_get(podcast_id: str):
    with db() as conn:
        row = conn.execute(
            "SELECT id,title,topic,duration,status,created_at,audio_url,script,visibility "
            "FROM podcasts WHERE id=? AND visibility='public' AND status='completed'",
            (podcast_id,),
        ).fetchone()
    if not row:
        raise HTTPException(404, "پادکست عمومی پیدا نشد")
    item = dict(row)
    item["duration_minutes"] = item.pop("duration")
    if item["audio_url"]:
        item["audio_url"] = item["audio_url"].replace("/audio", "/audio/public")
    return item


@app.get("/projects/{podcast_id}")
def get(podcast_id: str, authorization: str = Header(default="")):
    user = owner(authorization)
    with db() as conn:
        row = conn.execute(
            "SELECT * FROM podcasts WHERE id=? AND user_id=?", (podcast_id, user)
        ).fetchone()
    if not row:
        raise HTTPException(404, "پادکست پیدا نشد")
    item = dict(row)
    item["duration_minutes"] = item.pop("duration")
    return item


@app.patch("/projects/{podcast_id}")
def patch(podcast_id: str, body: dict, authorization: str = Header(default="")):
    user = owner(authorization)
    allowed = {"title", "status", "script", "audio_url", "visibility"}
    values = {key: value for key, value in body.items() if key in allowed}
    if "visibility" in values and values["visibility"] not in {"private", "public"}:
        raise HTTPException(400, "visibility must be private or public")
    if not values:
        raise HTTPException(400, "فیلد قابل ویرایشی ارسال نشده")
    with db() as conn:
        result = conn.execute(
            "UPDATE podcasts SET " + ",".join(key + "=?" for key in values) + " WHERE id=? AND user_id=?",
            (*values.values(), podcast_id, user),
        )
    if not result.rowcount:
        raise HTTPException(404, "پادکست پیدا نشد")
    return get(podcast_id, authorization)


@app.delete("/projects/{podcast_id}", status_code=204)
def delete(podcast_id: str, authorization: str = Header(default="")):
    user = owner(authorization)
    with db() as conn:
        result = conn.execute("DELETE FROM podcasts WHERE id=? AND user_id=?", (podcast_id, user))
    if not result.rowcount:
        raise HTTPException(404, "پادکست پیدا نشد")


@app.get("/contract")
def contract():
    return {
        "service": "podcasts",
        "implemented": [
            "POST /projects", "GET /projects", "GET /projects/{id}",
            "PATCH /projects/{id}", "DELETE /projects/{id}", "GET /public",
            "GET /public/{id}", "PATCH visibility",
        ],
        "duration_minutes": {"min": 20, "max": 60},
        "status": "implemented",
    }
