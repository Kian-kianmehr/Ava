import { useEffect, useMemo, useRef, useState, type FormEvent } from "react";
import { api, ApiError, getAccessToken, type GenerationJob } from "./lib/api";
import {
  AudioLines, Sparkles, WandSparkles, Headphones, Download, RefreshCw,
  Play, Pause, RotateCcw
} from "lucide-react";

const examples = ["چرا خواب می‌بینیم؟", "داستان پیدایش هوش مصنوعی", "رازهای اعماق اقیانوس"];

function isMeaningfulTopic(value: string) {
  const text = value.trim();
  if (text.length < 8 || text.split(/\s+/).length < 2) return false;
  if (/^(.)\1{5,}$/u.test(text.replace(/\s/g, ""))) return false;
  const letters = (text.match(/[\p{L}\p{N}]/gu) || []).length;
  const words = text.split(/\s+/).filter(w => w.length > 1);
  return letters / Math.max(1, text.length) > 0.45 && words.length >= 2;
}

function stageFromMessage(message: string, status: string, progress: number): string {
  if (status === "queued") return "در صف تولید";
  if (status === "failed") return "خطا در تولید";
  if (status === "completed") return "آماده پخش";
  const m = (message || "").toLowerCase();
  if (m.includes("قالب") || m.includes("محلی")) return "آماده‌سازی ساختار اپیزود";
  if (m.includes("نوشتن") || m.includes("بخش")) return "نوشتن متن پادکست";
  if (m.includes("تلفظ") || m.includes("فارسی")) return "آماده‌سازی تلفظ فارسی";
  if (m.includes("صوت") || m.includes("تولید صوت")) return "تولید صدای گوینده‌ها";
  if (m.includes("آماده‌سازی صف")) return "آماده‌سازی صف تولید";
  if (progress < 15) return "درک موضوع و ساختار";
  if (progress < 50) return "نوشتن متن پادکست";
  if (progress < 95) return "تولید صوت و مونتاژ";
  return "اعتبارسنجی نهایی";
}

function formatTime(sec: number) {
  if (!Number.isFinite(sec) || sec < 0) return "۰:۰۰";
  const m = Math.floor(sec / 60);
  const s = Math.floor(sec % 60);
  return `${m}:${s.toString().padStart(2, "0")}`;
}

const formatLabel: Record<string, string> = {
  "مستند": "مستند و روایی",
  "گفتگو": "گفت‌وگوی دو نفره",
  "آموزشی": "آموزشی و تحلیلی",
  "داستانی": "داستانی"
};

const voiceLabel: Record<string, string> = {
  "fa-default": "صدای فارسی پیش‌فرض",
  "fa-female": "صدای زن فارسی",
  "fa-male": "صدای مرد فارسی",
  "fa-mixed": "دو صدای زن و مرد"
};

export default function App() {
  const [topic, setTopic] = useState("");
  const [job, setJob] = useState<GenerationJob | null>(null);
  const [podcastId, setPodcastId] = useState<string | null>(null);
  const [audioUrl, setAudioUrl] = useState("");
  const [busy, setBusy] = useState(false);
  const [sessionReady, setSessionReady] = useState(false);
  const [error, setError] = useState("");
  const [duration, setDuration] = useState(20);
  const [format, setFormat] = useState("مستند");
  const [speakers, setSpeakers] = useState(1);
  const [voice, setVoice] = useState("fa-default");
  const [tone, setTone] = useState("هوشمند، روان، جذاب و خودمانی");

  const audioRef = useRef<HTMLAudioElement | null>(null);
  const [playing, setPlaying] = useState(false);
  const [currentTime, setCurrentTime] = useState(0);
  const [audioDuration, setAudioDuration] = useState(0);
  const [speed, setSpeed] = useState(1);

  useEffect(() => {
    let cancelled = false;
    (async () => {
      try {
        if (!getAccessToken()) {
          await api.guestSession();
        } else {
          try {
            await api.me();
          } catch {
            await api.guestSession();
          }
        }
      } catch (e) {
        if (!cancelled) {
          setError(e instanceof Error ? e.message : "برقراری نشست امن ناموفق بود.");
        }
      } finally {
        if (!cancelled) setSessionReady(true);
      }
    })();
    return () => { cancelled = true; };
  }, []);

  const onFormatChange = (value: string) => {
    setFormat(value);
    if (value === "گفتگو") {
      setSpeakers(2);
      if (voice === "fa-default" || voice === "fa-female" || voice === "fa-male") {
        setVoice("fa-mixed");
      }
    }
  };

  const onSpeakersChange = (value: number) => {
    setSpeakers(value);
    if (value === 2) {
      if (format === "مستند") setFormat("گفتگو");
      if (voice !== "fa-mixed") setVoice("fa-mixed");
    } else if (voice === "fa-mixed") {
      setVoice("fa-default");
    }
  };

  const onVoiceChange = (value: string) => {
    setVoice(value);
    if (value === "fa-mixed") {
      setSpeakers(2);
      if (format !== "گفتگو") setFormat("گفتگو");
    }
  };

  useEffect(() => {
    if (!job || !["queued", "processing"].includes(job.status)) return;
    let active = true;
    const poll = async () => {
      try {
        const latest = await api.job(job.id);
        if (active) {
          setJob(latest);
          setError("");
        }
      } catch (e) {
        if (active) setError(e instanceof Error ? "ارتباط موقت با وضعیت تولید قطع شد؛ پیگیری ادامه دارد. " + e.message : "ارتباط موقت با وضعیت تولید قطع شد؛ پیگیری ادامه دارد.");
      }
    };
    const timer = window.setInterval(poll, 2500);
    void poll();
    return () => { active = false; window.clearInterval(timer); };
  }, [job?.id, job?.status]);

  useEffect(() => {
    if (!podcastId || !job || !["completed", "failed"].includes(job.status)) return;
    const patch = job.status === "completed"
      ? { status: "completed", script: job.script || "", tts_script: job.tts_script || "", audio_url: job.audio_url || ("/generation/jobs/" + job.id + "/audio") }
      : { status: "failed" };
    void api.updatePodcast(podcastId, patch).catch(error => {
      console.error("[ava] podcast result persistence failed", error);
      setError("پادکست تولید شد، اما ذخیره نتیجه در کتابخانه ناموفق بود. لطفاً وضعیت را بررسی کنید.");
    });
  }, [podcastId, job?.id, job?.status, job?.script, job?.tts_script, job?.audio_url]);
  useEffect(() => {
    if (job?.status !== "completed") return;
    const audioPath = job.audio_url || `/generation/jobs/${job.id}/audio`;
    let cancelled = false;
    let url = "";
    setAudioUrl("");
    api.audio(audioPath).then(result => {
      url = result;
      if (!cancelled) {
        setAudioUrl(result);
        setError("");
      } else URL.revokeObjectURL(result);
    }).catch(e => {
      if (!cancelled) setError(e instanceof Error ? e.message : "دریافت فایل صوتی ناموفق بود");
    });
    return () => {
      cancelled = true;
      if (url) URL.revokeObjectURL(url);
    };
  }, [job?.status, job?.id, job?.audio_url]);

  useEffect(() => {
    const el = audioRef.current;
    if (!el) return;
    el.playbackRate = speed;
  }, [speed, audioUrl]);

  const stageLabel = useMemo(() => {
    if (!job) return "";
    return stageFromMessage(job.message || "", job.status, job.progress || 0);
  }, [job]);

  const create = async (e: FormEvent) => {
    e.preventDefault();
    const cleanTopic = topic.trim();
    if (busy) return;
    if (!isMeaningfulTopic(cleanTopic)) {
      setError("موضوع خیلی کوتاه یا نامفهوم است. لطفاً یک سؤال یا ایده‌ی روشن و قابل روایت بنویس.");
      return;
    }
    setBusy(true);
    setError("");
    setJob(null);
    setPodcastId(null);
    setAudioUrl("");
    setPlaying(false);
    setCurrentTime(0);
    setAudioDuration(0);
    try {
      if (!getAccessToken()) {
        await api.guestSession();
      }
      const effectiveSpeakers = format === "گفتگو" || voice === "fa-mixed" ? 2 : speakers;
      const input = {
        topic: cleanTopic,
        duration_minutes: duration,
        format,
        tone,
        audience: "شنونده کنجکاو",
        speakers: effectiveSpeakers,
        voice_id: voice,
        visibility: "private" as const,
        sources: [] as string[]
      };
      const project = await api.createPodcast(input);
      if (!project?.id) {
        throw new ApiError("پروژه پادکست در کتابخانه ذخیره نشد؛ تولید متوقف شد.", 502, true);
      }
      setPodcastId(project.id);
      try {
        setJob(await api.createJob(input, project.id));
      } catch (jobError) {
        try {
          await api.updatePodcast(project.id, { status: "failed" });
        } catch (persistenceError) {
          console.error("[ava] failed to mark podcast project after job submission error", persistenceError);
        }
        throw jobError;
      }
    } catch (e) {
      setError(e instanceof ApiError ? e.message : "در شروع تولید پادکست خطایی رخ داد.");
    } finally {
      setBusy(false);
    }
  };

  const togglePlay = async () => {
    const el = audioRef.current;
    if (!el) return;
    if (playing) {
      el.pause();
      setPlaying(false);
    } else {
      try {
        await el.play();
        setPlaying(true);
      } catch {
        setError("پخش صوت ممکن نشد. دوباره تلاش کنید.");
      }
    }
  };

  const onSeek = (value: number) => {
    const el = audioRef.current;
    if (!el || !Number.isFinite(value)) return;
    el.currentTime = value;
    setCurrentTime(value);
  };

  const resetPlayer = () => {
    const el = audioRef.current;
    if (el) {
      el.pause();
      el.currentTime = 0;
    }
    setPlaying(false);
    setCurrentTime(0);
  };

  const createAnother = () => {
    resetPlayer();
    setJob(null);
    setAudioUrl("");
    setError("");
    window.scrollTo({ top: 0, behavior: "smooth" });
  };

  return (
    <div className="studio-app" dir="rtl">
      <header className="studio-topbar">
        <a className="studio-logo" href="/" aria-label="AVA">
          <span className="studio-logo-icon"><AudioLines /></span> ava<span className="studio-dot">.</span>
        </a>
        <div className="studio-top-caption">
          <span className="studio-live-dot" /> استودیوی هوشمند تولید پادکست
        </div>
        <div className="studio-account" aria-hidden="true" />
      </header>

      <main className="studio-layout">
        <section className="studio-main">
          <div className="studio-heading">
            <span className="studio-eyebrow"><Sparkles size={14} /> AVA · AI PODCAST AGENT</span>
            <h1>فقط ایده‌ات را بنویس؛<br /><em>آوا روایتش می‌کند.</em></h1>
            <p>یک پرامپت روشن وارد کن. آوا آن را به متن پادکست و نسخه صوتی تبدیل می‌کند.</p>
          </div>

          <form className="studio-form" onSubmit={create}>
            <label className="studio-label" htmlFor="topic">
              ایده یا پرامپت تو <span>موضوع، سؤال یا داستانی که می‌خواهی بشنوی</span>
            </label>
            <textarea
              id="topic"
              className="studio-topic"
              value={topic}
              onChange={e => setTopic(e.target.value)}
              placeholder="مثلاً: یک روایت علمی جذاب درباره اینکه سیاه‌چاله‌ها چطور شکل می‌گیرند و چه چیزی درون آن‌هاست..."
              required
              minLength={8}
              maxLength={4000}
              rows={5}
            />
            <div className="studio-suggestions">
              {examples.map(s => (
                <button type="button" key={s} onClick={() => setTopic(s)}>{s}<Sparkles size={12} /></button>
              ))}
            </div>

            <details className="studio-script studio-settings" open>
              <summary>تنظیمات حرفه‌ای پادکست</summary>
              <div className="studio-settings-grid">
                <label>مدت زمان
                  <select value={duration} onChange={e => setDuration(Number(e.target.value))}>
                    {[20, 30, 40, 50, 60].map(n => <option key={n} value={n}>{n} دقیقه</option>)}
                  </select>
                </label>
                <label>نوع روایت
                  <select value={format} onChange={e => onFormatChange(e.target.value)}>
                    <option value="مستند">مستند و روایی</option>
                    <option value="گفتگو">گفت‌وگوی دو نفره</option>
                    <option value="آموزشی">آموزشی و تحلیلی</option>
                    <option value="داستانی">داستانی</option>
                  </select>
                </label>
                <label>تعداد گوینده
                  <select value={speakers} onChange={e => onSpeakersChange(Number(e.target.value))}>
                    <option value={1}>یک گوینده</option>
                    <option value={2}>دو گوینده / گفتگو</option>
                  </select>
                </label>
                <label>پروفایل صدا
                  <select value={voice} onChange={e => onVoiceChange(e.target.value)}>
                    <option value="fa-default">صدای فارسی پیش‌فرض</option>
                    <option value="fa-female">صدای زن فارسی</option>
                    <option value="fa-male">صدای مرد فارسی</option>
                    <option value="fa-mixed">دو صدای متفاوت زن و مرد (برای گفت‌وگو)</option>
                  </select>
                </label>
                <label className="studio-settings-wide">لحن
                  <select value={tone} onChange={e => setTone(e.target.value)}>
                    <option>هوشمند، روان، جذاب و خودمانی</option>
                    <option>تحلیلی و عمیق</option>
                    <option>داستانی و سینمایی</option>
                    <option>رسمی و مستند</option>
                    <option>صمیمی و پرانرژی</option>
                  </select>
                </label>
              </div>
              <p className="studio-settings-hint">
                این تنظیمات مستقیماً روی متن و صدا اثر می‌گذارند:
                {" "}{formatLabel[format] || format} · {speakers === 2 || format === "گفتگو" || voice === "fa-mixed" ? "دو گوینده" : "یک گوینده"} · {voiceLabel[voice] || voice} · {duration} دقیقه
                {" "}(حداقل ۲۰، حداکثر ۶۰ دقیقه)
              </p>
            </details>

            <button className="studio-submit" type="submit" disabled={busy || !sessionReady || !topic.trim()}>
              {busy
                ? <><RefreshCw className="spin" size={18} /> در حال ارسال درخواست...</>
                : <><WandSparkles size={20} /> ساخت پادکست با Ava Agent <span>↖</span></>}
            </button>
            <p className="studio-secure-note">
              <Sparkles size={13} /> فقط موضوع معنادار پذیرفته می‌شود؛ موضوعات مجاز متنوع‌اند، اما محتوای جنسی صریح تولید نمی‌شود.
            </p>
          </form>

          {error && <div className="studio-alert" role="alert">{error}</div>}

          {job && (
            <section className="studio-result" aria-live="polite">
              <div className="studio-result-head">
                <span className="studio-result-icon"><Headphones /></span>
                <div>
                  <small>AVA · AGENT</small>
                  <h2>
                    {job.status === "completed"
                      ? "پادکست آماده‌ی شنیدن است"
                      : job.status === "failed"
                        ? "تولید پادکست ناموفق بود"
                        : job.status === "queued"
                          ? "در صف تولید"
                          : "آوا در حال ساخت پادکست توست"}
                  </h2>
                  <p>{job.message || "در حال آماده‌سازی متن و صدا..."}</p>
                </div>
              </div>

              {["queued", "processing"].includes(job.status) && (
                <div className="studio-progress-wrap">
                  <div className="studio-progress">
                    <i style={{ width: Math.max(8, job.progress || 8) + "%" }} />
                  </div>
                  <div className="studio-progress-meta">
                    <span className="studio-progress-label">
                      {Math.max(0, Math.min(100, job.progress || 0))}٪ — {stageLabel}
                    </span>
                    <span className="studio-progress-stage">{job.message}</span>
                  </div>
                  <ul className="studio-stages">
                    <li className={(job.progress || 0) >= 5 ? "done" : ""}>درک موضوع</li>
                    <li className={(job.progress || 0) >= 20 ? "done" : ""}>ساختار اپیزود</li>
                    <li className={(job.progress || 0) >= 45 ? "done" : ""}>نوشتن متن</li>
                    <li className={(job.progress || 0) >= 55 ? "done" : ""}>تلفظ فارسی</li>
                    <li className={(job.progress || 0) >= 90 ? "done" : ""}>تولید صوت</li>
                    <li className={job.status === "completed" ? "done" : ""}>آماده پخش</li>
                  </ul>
                </div>
              )}

              {job.status === "failed" && (
                <p className="studio-alert">{job.error || job.message}</p>
              )}

              {job.status === "completed" && (
                <div className="podcast-player">
                  <div className="podcast-player-cover">
                    <div className="podcast-player-orb">
                      <AudioLines size={36} />
                      <div className="studio-wave">
                        {Array.from({ length: 18 }, (_, i) => (
                          <i key={i} style={{ height: (8 + Math.abs(Math.sin(i * 0.7) * Math.cos(i * 0.3)) * 28) + "px" }} />
                        ))}
                      </div>
                    </div>
                    <div className="podcast-player-meta">
                      <small>AVA PODCAST</small>
                      <h3>{topic.trim() || "پادکست آوا"}</h3>
                      <p>
                        {formatLabel[format] || format}
                        {" · "}
                        {speakers === 2 || format === "گفتگو" || voice === "fa-mixed" ? "دو گوینده" : "یک گوینده"}
                        {" · "}
                        {voiceLabel[voice] || voice}
                        {" · حدود "}{duration}{" دقیقه"}
                      </p>
                    </div>
                  </div>

                  {audioUrl ? (
                    <>
                      <audio
                        ref={audioRef}
                        src={audioUrl}
                        preload="metadata"
                        onTimeUpdate={e => setCurrentTime(e.currentTarget.currentTime)}
                        onLoadedMetadata={e => setAudioDuration(e.currentTarget.duration || 0)}
                        onEnded={() => setPlaying(false)}
                        onPlay={() => setPlaying(true)}
                        onPause={() => setPlaying(false)}
                      />
                      <div className="podcast-player-controls">
                        <button type="button" className="player-main-btn" onClick={togglePlay} aria-label={playing ? "توقف" : "پخش"}>
                          {playing ? <Pause size={22} /> : <Play size={22} />}
                        </button>
                        <div className="player-timeline">
                          <input
                            type="range"
                            min={0}
                            max={audioDuration || 0}
                            step={0.1}
                            value={currentTime}
                            onChange={e => onSeek(Number(e.target.value))}
                          />
                          <div className="player-time">
                            <span>{formatTime(currentTime)}</span>
                            <span>{formatTime(audioDuration)}</span>
                          </div>
                        </div>
                        <select className="player-speed" value={speed} onChange={e => setSpeed(Number(e.target.value))}>
                          {[0.75, 1, 1.25, 1.5, 1.75, 2].map(s => (
                            <option key={s} value={s}>{s}x</option>
                          ))}
                        </select>
                        <button type="button" className="player-icon-btn" onClick={resetPlayer} aria-label="از اول">
                          <RotateCcw size={18} />
                        </button>
                        <a className="player-icon-btn" href={audioUrl} download="ava-podcast.mp3" aria-label="دانلود">
                          <Download size={18} />
                        </a>
                      </div>
                    </>
                  ) : (
                    <p className="studio-secure-note">
                      {error ? "دریافت صوت ناموفق بود — دوباره «ساخت پادکست» را بزن یا چند لحظه صبر کن." : "در حال دریافت فایل صوتی برای پخش..."}
                    </p>
                  )}

                  {(job as any).script && (
                    <details className="studio-script podcast-script" open>
                      <summary>متن پادکست</summary>
                      <article>{(job as any).script}</article>
                    </details>
                  )}

                  <div className="podcast-player-actions">
                    <button type="button" className="studio-submit secondary" onClick={createAnother}>
                      <WandSparkles size={18} /> ساخت پادکست جدید
                    </button>
                  </div>
                </div>
              )}
            </section>
          )}
        </section>

        <aside className="studio-side">
          <div className="studio-orb">
            <div className="studio-orb-ring ring-one" />
            <div className="studio-orb-ring ring-two" />
            <div className="studio-orb-core">
              <AudioLines size={46} />
              <div className="studio-wave">
                {Array.from({ length: 25 }, (_, i) => (
                  <i key={i} style={{ height: (10 + Math.abs(Math.sin(i * 0.65) * Math.cos(i * 0.2)) * 35) + "px" }} />
                ))}
              </div>
              <b>ava<span>.</span></b>
            </div>
          </div>
          <div className="studio-side-card">
            <Sparkles size={18} />
            <div>
              <b>یک پرامپت، یک پادکست</b>
              <p>آوا موضوع را می‌فهمد، روایت می‌سازد و برای تولید متن و صوت به Agent متصل می‌شود.</p>
            </div>
          </div>
          <div className="studio-side-stats">
            <span><i /> فارسی‌محور</span>
            <span><Headphones size={14} /> متن + صوت</span>
            <span><Sparkles size={14} /> AI Agent</span>
          </div>
          <div className="studio-side-foot">YOUR IDEAS. YOUR STORIES. YOUR AVA.</div>
        </aside>
      </main>

      <footer className="studio-footer">
        <span>AVA · AI Podcast Studio</span>
        <span>یک پرامپت؛ یک روایت</span>
      </footer>
    </div>
  );
}
