import { useEffect, useState, type FormEvent } from "react";
import { api, ApiError, type GenerationJob } from "./lib/api";
import { AudioLines, Sparkles, WandSparkles, Headphones, Download, RefreshCw } from "lucide-react";

const examples = ["چرا خواب می‌بینیم؟", "داستان پیدایش هوش مصنوعی", "رازهای اعماق اقیانوس"];

function isMeaningfulTopic(value: string) {
  const text = value.trim();
  if (text.length < 8 || text.split(/\s+/).length < 2) return false;
  if (/^(.)\1{5,}$/u.test(text.replace(/\s/g, ""))) return false;
  const letters = (text.match(/[\p{L}\p{N}]/gu) || []).length;
  const words = text.split(/\s+/).filter(w => w.length > 1);
  return letters / Math.max(1, text.length) > 0.45 && words.length >= 2;
}

export default function App() {
  const [topic, setTopic] = useState("");
  const [job, setJob] = useState<GenerationJob | null>(null);
  const [audioUrl, setAudioUrl] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [duration, setDuration] = useState(10);
  const [format, setFormat] = useState("مستند");
  const [speakers, setSpeakers] = useState(1);
  const [voice, setVoice] = useState("fa-default");
  const [tone, setTone] = useState("هوشمند، روان، جذاب و خودمانی");

  useEffect(() => {
    if (!job || !["queued", "processing"].includes(job.status)) return;
    // Keep polling after a transient fetch failure. A one-shot timeout stopped
    // tracking permanently when a single request failed while the job was active.
    let active = true;
    const poll = async () => {
      try {
        const latest = await api.job(job.id);
        if (active) setJob(latest);
      } catch (e) {
        if (active) setError(e instanceof Error ? "ارتباط موقت با وضعیت تولید قطع شد؛ پیگیری ادامه دارد. " + e.message : "ارتباط موقت با وضعیت تولید قطع شد؛ پیگیری ادامه دارد.");
      }
    };
    const timer = window.setInterval(poll, 2500);
    void poll();
    return () => { active = false; window.clearInterval(timer); };
  }, [job?.id, job?.status]);

  useEffect(() => {
    if (job?.status !== "completed" || !job.audio_url) return;
    let cancelled = false; let url = "";
    api.audio(job.audio_url).then(result => { url = result; if (!cancelled) setAudioUrl(result); else URL.revokeObjectURL(result); }).catch(e => setError(e.message));
    return () => { cancelled = true; if (url) URL.revokeObjectURL(url); };
  }, [job?.status, job?.audio_url]);

  const create = async (e: FormEvent) => {
    e.preventDefault();
    const cleanTopic = topic.trim();
    if (busy) return;
    if (!isMeaningfulTopic(cleanTopic)) {
      setError("موضوع خیلی کوتاه یا نامفهوم است. لطفاً یک سؤال یا ایده‌ی روشن و قابل روایت بنویس.");
      return;
    }
    setBusy(true); setError(""); setJob(null); setAudioUrl("");
    try {
      const input = {
        topic: cleanTopic,
        duration_minutes: duration,
        format,
        tone,
        audience: "شنونده کنجکاو",
        speakers,
        voice_id: voice,
        visibility: "private" as const,
        sources: []
      };
      // Create a short-lived, private guest identity automatically so the user can generate without signup.
      await api.guestSession();
      const project = await api.createPodcast(input);
      setJob(await api.createJob(input, project.id));
    } catch (e) {
      setError(e instanceof ApiError ? e.message : "در شروع تولید پادکست خطایی رخ داد.");
    } finally { setBusy(false); }
  };

  return <div className="studio-app ava-single" dir="rtl">
    <header className="studio-topbar">
      <a className="studio-logo" href="/" aria-label="AVA"><span className="studio-logo-icon"><AudioLines/></span> ava<span className="studio-dot">.</span></a>
      <div className="studio-top-caption"><span className="studio-live-dot"/> استودیوی هوشمند تولید پادکست</div>
      <div className="studio-account" aria-hidden="true"/>
    </header>
    <main className="studio-layout ava-single-layout">
      <section className="studio-main">
        <div className="studio-heading"><span className="studio-eyebrow"><Sparkles size={14}/> AVA · AI PODCAST AGENT</span><h1>فقط ایده‌ات را بنویس؛<br/><em>آوا روایتش می‌کند.</em></h1><p>یک پرامپت روشن وارد کن. آوا آن را به متن پادکست و نسخه صوتی تبدیل می‌کند.</p></div>
        <form className="studio-form" onSubmit={create}>
          <label className="studio-label" htmlFor="topic">ایده یا پرامپت تو <span>موضوع، سؤال یا داستانی که می‌خواهی بشنوی</span></label>
          <textarea id="topic" className="studio-topic" value={topic} onChange={e=>setTopic(e.target.value)} placeholder="مثلاً: یک روایت علمی جذاب درباره اینکه سیاه‌چاله‌ها چطور شکل می‌گیرند و چه چیزی درون آن‌هاست..." required minLength={8} maxLength={4000} rows={5}/>
          <div className="studio-suggestions">{examples.map(s=><button type="button" key={s} onClick={()=>setTopic(s)}>{s}<Sparkles size={12}/></button>)}</div>
          <details className="studio-script studio-settings"><summary>تنظیمات حرفه‌ای پادکست</summary><div className="studio-settings-grid">
            <label>مدت زمان <select value={duration} onChange={e=>setDuration(Number(e.target.value))}>{[5,10,15,20,30,40,50,60].map(n=><option key={n} value={n}>{n} دقیقه</option>)}</select></label>
            <label>نوع روایت <select value={format} onChange={e=>setFormat(e.target.value)}><option value="مستند">مستند و روایی</option><option value="گفتگو">گفت‌وگوی دو نفره</option><option value="آموزشی">آموزشی و تحلیلی</option><option value="داستانی">داستانی</option></select></label>
            <label>تعداد گوینده <select value={speakers} onChange={e=>setSpeakers(Number(e.target.value))}><option value={1}>یک گوینده</option><option value={2}>دو گوینده / گفتگو</option></select></label>
            <label>پروفایل صدا <select value={voice} onChange={e=>setVoice(e.target.value)}><option value="fa-default">صدای فارسی پیش‌فرض</option><option value="fa-female">صدای زن فارسی</option><option value="fa-male">صدای مرد فارسی</option><option value="fa-mixed">دو صدای متفاوت زن و مرد (برای گفت‌وگو)</option></select></label>
            <label className="studio-settings-wide">لحن <select value={tone} onChange={e=>setTone(e.target.value)}><option>هوشمند، روان، جذاب و خودمانی</option><option>تحلیلی و عمیق</option><option>داستانی و سینمایی</option><option>رسمی و مستند</option><option>صمیمی و پرانرژی</option></select></label>
          </div><p>گزینه‌های صدا وابسته به پشتیبانی سرویس تولید صوت متصل هستند.</p></details>
          <button className="studio-submit" type="submit" disabled={busy||!topic.trim()}>{busy?<><RefreshCw className="spin" size={18}/> در حال ارسال درخواست...</>:<><WandSparkles size={20}/> ساخت پادکست با Ava Agent <span>↖</span></>}</button>
          <p className="studio-secure-note"><Sparkles size={13}/> فقط موضوع معنادار پذیرفته می‌شود؛ موضوعات مجاز متنوع‌اند، اما محتوای جنسی صریح تولید نمی‌شود.</p>
        </form>
        {error&&<div className="studio-alert" role="alert">{error}</div>}
        {job&&<section className="studio-result" aria-live="polite"><div className="studio-result-head"><span className="studio-result-icon"><Headphones/></span><div><small>AVA · AGENT</small><h2>{job.status==="completed"?"پادکست آماده‌ی شنیدن است":job.status==="failed"?"تولید پادکست ناموفق بود":job.status==="queued"?"در صف تولید":"آوا در حال ساخت پادکست توست"}</h2><p>{job.message||"در حال آماده‌سازی متن و صدا..."}</p></div></div>{["queued","processing"].includes(job.status)&&<div className="studio-progress"><i style={{width:Math.max(8,job.progress||8)+"%"}}/><span className="studio-progress-label">{Math.max(0, Math.min(100, job.progress || 0))}٪ — {job.message || "در حال پردازش"}</span></div>}{job.status==="failed"&&<p className="studio-alert">{job.error||job.message}</p>}{job.status==="completed"&&<>{job.script&&<details className="studio-script" open><summary>متن پادکست</summary><article>{job.script}</article></details>}{audioUrl&&<div className="studio-audio"><audio controls src={audioUrl}/><a href={audioUrl} download="ava-podcast.mp3"><Download size={16}/> دانلود فایل صوتی</a></div>}</>}</section>}
      </section>
      <aside className="studio-side"><div className="studio-orb"><div className="studio-orb-ring ring-one"/><div className="studio-orb-ring ring-two"/><div className="studio-orb-core"><AudioLines size={46}/><div className="studio-wave">{Array.from({length:25},(_,i)=><i key={i} style={{height:(10+Math.abs(Math.sin(i*.65)*Math.cos(i*.2))*35)+"px"}}/>)}</div><b>ava<span>.</span></b></div></div><div className="studio-side-card"><Sparkles size={18}/><div><b>یک پرامپت، یک پادکست</b><p>آوا موضوع را می‌فهمد، روایت می‌سازد و برای تولید متن و صوت به Agent متصل می‌شود.</p></div></div><div className="studio-side-stats"><span><i/> فارسی‌محور</span><span><Headphones size={14}/> متن + صوت</span><span><Sparkles size={14}/> AI Agent</span></div><div className="studio-side-foot">YOUR IDEAS. YOUR STORIES. YOUR AVA.</div></aside>
    </main>
    <footer className="studio-footer"><span>ava. · استودیوی صوتی هوشمند</span><span>یک پرامپت؛ یک روایت</span></footer>
  </div>;
}
