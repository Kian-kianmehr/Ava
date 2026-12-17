import { createClient } from "npm:@supabase/supabase-js@2";

const supabaseUrl = Deno.env.get("SUPABASE_URL");
const serviceRoleKey = Deno.env.get("SUPABASE_SERVICE_ROLE_KEY");
if (!supabaseUrl || !serviceRoleKey) {
  throw new Error("Supabase server credentials are unavailable in this Edge Function");
}
const supabase = createClient(supabaseUrl, serviceRoleKey, {
  auth: { persistSession: false, autoRefreshToken: false },
});
const authServiceUrl = "https://ava-auth-service-4vux.onrender.com";

const json = (body: unknown, status = 200) =>
  new Response(JSON.stringify(body), {
    status,
    headers: { "Content-Type": "application/json; charset=utf-8", "Cache-Control": "no-store" },
  });

async function ownerFromRequest(req: Request): Promise<string> {
  const authorization = req.headers.get("authorization") || "";
  if (!authorization.startsWith("Bearer ")) throw new Error("unauthorized");
  const response = await fetch(authServiceUrl + "/me", {
    headers: { Authorization: authorization, Accept: "application/json" },
  });
  if (!response.ok) throw new Error("unauthorized");
  const identity = await response.json();
  if (!identity || typeof identity.id !== "string" || !identity.id) throw new Error("unauthorized");
  return identity.id;
}

function validId(id: unknown): id is string {
  return typeof id === "string" && /^[0-9a-f]{8}-[0-9a-f]{4}-[1-8][0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$/i.test(id);
}

async function cleanupExpiredJobs(): Promise<void> {
  const now = new Date().toISOString();
  const { data: expired, error: lookupError } = await supabase
    .from("ava_generation_jobs")
    .select("audio_storage_key")
    .lt("expires_at", now);
  if (lookupError) throw lookupError;
  const keys = (expired || []).map((row) => row.audio_storage_key).filter((key): key is string => !!key);
  if (keys.length) {
    const { error: storageError } = await supabase.storage.from("ava-audio").remove(keys);
    if (storageError) console.error("expired AVA audio cleanup warning", storageError.message);
  }
  const { error: deleteError } = await supabase
    .from("ava_generation_jobs")
    .delete()
    .lt("expires_at", now);
  if (deleteError) throw deleteError;
}

Deno.serve(async (req: Request) => {
  try {
    const ownerId = await ownerFromRequest(req);
    const url = new URL(req.url);

    if (req.method === "GET") {
      const id = url.searchParams.get("id");
      if (!validId(id)) return json({ detail: "شناسه درخواست نامعتبر است" }, 400);
      const { data: job, error } = await supabase
        .from("ava_generation_jobs")
        .select("id,owner_id,status,progress,message,request,script,display_script,tts_script,audio_storage_key,error,created_at,updated_at,expires_at")
        .eq("id", id)
        .eq("owner_id", ownerId)
        .maybeSingle();
      if (error) throw error;
      if (!job) return json({ detail: "جاب پیدا نشد" }, 404);
      if (job.expires_at && Date.parse(job.expires_at) <= Date.now()) {
        if (job.audio_storage_key) {
          await supabase.storage.from("ava-audio").remove([job.audio_storage_key]);
        }
        await supabase.from("ava_generation_jobs").delete().eq("id", id).eq("owner_id", ownerId);
        return json({ detail: "درخواست منقضی شده است" }, 404);
      }

      if (url.searchParams.get("signed") === "1") {
        if (!job.audio_storage_key) return json({ detail: "فایل صوتی پیدا نشد" }, 404);
        const asDownload = url.searchParams.get("download") === "1";
        const { data, error: signedError } = await supabase.storage
          .from("ava-audio")
          .createSignedUrl(
            job.audio_storage_key,
            60 * 60,
            asDownload ? { download: `ava-${id}.mp3` } : undefined,
          );
        if (signedError || !data?.signedUrl) {
          console.error("AVA signed audio URL error", signedError?.message || "missing signed URL");
          return json({ detail: "ساخت لینک امن فایل صوتی ناموفق بود" }, 502);
        }
        return json({ signed_url: data.signedUrl, expires_in: 3600 });
      }

      // Legacy direct-download mode remains available for compatibility.
      if (url.searchParams.get("audio") === "1") {
        if (!job.audio_storage_key) return json({ detail: "فایل صوتی پیدا نشد" }, 404);
        const { data, error: downloadError } = await supabase.storage
          .from("ava-audio")
          .download(job.audio_storage_key);
        if (downloadError || !data) return json({ detail: "فایل صوتی پیدا نشد" }, 404);
        return new Response(data, {
          headers: {
            "Content-Type": "audio/mpeg",
            "Content-Disposition": `inline; filename="ava-${id}.mp3"`,
            "Cache-Control": "private, no-store",
          },
        });
      }
      return json(job);
    }

    if (req.method !== "POST") return json({ detail: "Method not allowed" }, 405);

    if (req.headers.get("content-type")?.toLowerCase().includes("audio/mpeg")) {
      const id = req.headers.get("x-ava-job-id");
      if (!validId(id)) return json({ detail: "شناسه درخواست نامعتبر است" }, 400);
      const { data: existing, error: lookupError } = await supabase
        .from("ava_generation_jobs")
        .select("id")
        .eq("id", id)
        .eq("owner_id", ownerId)
        .gt("expires_at", new Date().toISOString())
        .maybeSingle();
      if (lookupError) throw lookupError;
      if (!existing) return json({ detail: "جاب پیدا نشد" }, 404);
      const bytes = new Uint8Array(await req.arrayBuffer());
      if (bytes.length < 2048 || bytes.length > 50 * 1024 * 1024) {
        return json({ detail: "اندازه فایل صوتی نامعتبر است" }, 400);
      }
      const key = `${ownerId}/${id}.mp3`;
      const { error: uploadError } = await supabase.storage
        .from("ava-audio")
        .upload(key, bytes, { contentType: "audio/mpeg", upsert: true, cacheControl: "3600" });
      if (uploadError) throw uploadError;
      const { error: updateError } = await supabase
        .from("ava_generation_jobs")
        .update({ audio_storage_key: key, updated_at: new Date().toISOString() })
        .eq("id", id)
        .eq("owner_id", ownerId);
      if (updateError) throw updateError;
      return json({ ok: true, audio_storage_key: key });
    }

    const body = await req.json();
    if (body?.action === "create") {
      await cleanupExpiredJobs();
      if (!validId(body.id) || !body.request || typeof body.request !== "object") {
        return json({ detail: "درخواست تولید نامعتبر است" }, 400);
      }
      const { data, error } = await supabase
        .from("ava_generation_jobs")
        .insert({
          id: body.id,
          owner_id: ownerId,
          user_id: null,
          status: "queued",
          progress: 0,
          message: "در صف تولید",
          request: body.request,
        })
        .select("id,status,progress,message,created_at,updated_at")
        .single();
      if (error) throw error;
      return json(data, 201);
    }

    if (body?.action === "update") {
      if (!validId(body.id) || !body.fields || typeof body.fields !== "object") {
        return json({ detail: "درخواست به‌روزرسانی نامعتبر است" }, 400);
      }
      const allowed = ["status", "progress", "message", "script", "display_script", "tts_script", "error", "audio_storage_key"];
      const fields: Record<string, unknown> = {};
      for (const key of allowed) {
        if (Object.prototype.hasOwnProperty.call(body.fields, key)) fields[key] = body.fields[key];
      }
      if (typeof fields.progress === "number") fields.progress = Math.max(0, Math.min(100, Math.round(fields.progress)));
      fields.updated_at = new Date().toISOString();
      const { data, error } = await supabase
        .from("ava_generation_jobs")
        .update(fields)
        .eq("id", body.id)
        .eq("owner_id", ownerId)
        .gt("expires_at", new Date().toISOString())
        .select("id,status,progress,message,updated_at")
        .maybeSingle();
      if (error) throw error;
      if (!data) return json({ detail: "جاب پیدا نشد" }, 404);
      return json(data);
    }

    return json({ detail: "عملیات پشتیبانی نمی‌شود" }, 400);
  } catch (error) {
    const message = error instanceof Error ? error.message : String(error);
    if (message === "unauthorized") return json({ detail: "توکن نامعتبر یا منقضی شده است" }, 401);
    console.error("ava-job-store error", message);
    return json({ detail: "ذخیره‌سازی پایدار موقتاً در دسترس نیست" }, 500);
  }
});
