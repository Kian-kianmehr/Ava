import { useEffect, useState, type FormEvent } from "react";
import { api, ApiError, getAccessToken, setAccessToken, type GenerationJob, type Podcast, type Voice } from "./lib/api";
import AuthPage from "./AuthPage";
import { AudioLines, Sparkles, WandSparkles, Headphones, Clock3, LockKeyhole, Globe2, Play, Download, RefreshCw, LogOut, ArrowUpLeft } from "lucide-react";

type Format = "گفت‌وگو" | "مصاحبه" | "مستند" | "داستان‌گویی" | "آموزشی";
const formats: Format[] = ["گفت‌وگو", "مصاحبه", "مستند", "داستان‌گویی", "آموزشی"];
const defaults: Voice[] = [
  { id: "fa-default", name: "آوا", gender: "زن", description: "گرم و صمیمی", provider: "fallback" },
  { id: "fa-male", name: "آرمان", gender: "مرد", description: "آرام و متین", provider: "fallback" }
];
const suggestions = ["چرا مغز ما خواب می‌بیند؟", "تاریخچه اینترنت و جهان دیجیتال", "آینده هوش مصنوعی و انسان"];

export default function App() {
  const authRoute = new URLSearchParams(location.search).get("auth");
  const authMode = authRoute || (["login", "register", "forgot", "reset", "verify"].includes(location.pathname.slice(1)) ? location.pathname.slice(1) : "");
  if (["login", "register", "forgot", "reset", "verify"].includes(authMode)) return <AuthPage mode={authMode as "login"|"register"|"forgot"|"reset"|"verify"} />;
  return <Studio />;
}

function Studio() {
  const [topic, setTopic] = useState("");
  const [duration, setDuration] = useState(20);
  const [format, setFormat] = useState<Format>("گفت‌وگو");
  const [tone, setTone] = useState("هوشمند، روان و خودمانی");
  const [audience, setAudience] = useState("شنونده کنجکاو");
  const [speakers, setSpeakers] = useState(2);
  const [voice, setVoice] = useState("fa-default");
  const [visibility, setVisibility] = useState<"private"|"public">("private");
  const [sources, setSources] = useState("");
  const [voices, setVoices] = useState<Voice[]>(defaults);
  const [user, setUser] = useState<{email:string}|null>(null);
  const [podcasts, setPodcasts] = useState<Podcast[]>([]);
  const [job, setJob] = useState<GenerationJob|null>(null);
  const [audioUrl, setAudioUrl] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [historyOpen, setHistoryOpen] = useState(false);

  useEffect(() => {
    api.voices().then(r => { if (r.voices.length) { setVoices(r.voices); setVoice(r.voices[0].id); } }).catch(() => {});
    if (getAccessToken()) api.me().then(u => { setUser(u); api.podcasts().then(r => setPodcasts(r.podcasts)).catch(() => {}); }).catch(() => setAccessToken(null));
  }, []);

  useEffect(() => {
    if (!job || !["queued", "processing"].includes(job.status)) return;
    const timer = window.setTimeout(() => api.job(job.id).then(setJob).catch(e => setError(e.message)), 2500);
    return () => window.clearTimeout(timer);
  }, [job]);

  useEffect(() => {
    if (job?.status !== "completed" || !job.audio_url) return;
    let cancelled = false; let url = "";
    api.audio(job.audio_url).then(result => { url = result; if (!cancelled) setAudioUrl(result); else URL.revokeObjectURL(result); }).catch(e => setError(e.message));
    return () => { cancelled = true; if (url) URL.revokeObjectURL(url); };
  }, [job?.status, job?.audio_url]);

  const create = async (e: FormEvent) => {
    e.preventDefault(); if (!topic.trim() || busy) return;
    if (!getAccessToken()) { location.assign("/?auth=login&next=%2F"); return; }
    setBusy(true); setError(""); setJob(null); setAudioUrl("");
    try {
      const input = { topic: topic.trim(), duration_minutes: duration, format, tone, audience, speakers, voice_id: voice, visibility, sources: sources.trim() ? [sources.trim()] : [] };
      const project = await api.createPodcast(input);
      setPodcasts(items => [project, ...items]);
      if (sources.trim()) await api.addSource({ text: sources.trim(), title: "منبع یا یادداشت کاربر", podcast_id: project.id });
      setJob(await api.createJob(input, project.id));
    } catch (e) { setError(e instanceof ApiError ? e.message : "در ثبت درخواست تولید خطایی رخ داد."); }
    finally { setBusy(false); }
  };

  const loadPodcast = async (p: Podcast) => {
    setTopic(p.topic); setDuration(p.duration_minutes); setError("");
    try { const full = await api.podcast(p.id); setJob({ id:p.id, status: full.status as GenerationJob["status"], progress:100, message:"پادکست ذخیره‌شده", script:full.script, audio_url:full.audio_url }); }
    catch (e) { setError(e instanceof ApiError ? e.message : "بارگذاری پادکست ناموفق بود."); }
  };

  return <div className="studio-app" dir="rtl">
    <header className="studio-topbar">
      <a className="studio-logo" href="/" aria-label="AVA"><span className="studio-logo-icon"><AudioLines/></span> ava<span className="studio-dot">.</span></a>
      <div className="studio-top-caption"><span className="studio-live-dot"/> استودیوی هوشمند تولید پادکست</div>
      <div className="studio-account">{user ? <><span>{user.email}</span><button onClick={()=>{setAccessToken(null);setUser(null);setPodcasts([]);}} title="خروج"><LogOut size={16}/></button></> : <a href="/?auth=login">ورود / ثبت‌نام <ArrowUpLeft size={15}/></a>}</div>
    </header>
    <main className="studio-layout">
      <section className="studio-main">
        <div className="studio-heading"><span className="studio-eyebrow"><Sparkles size={14}/> AVA · PERSONAL AUDIO STUDIO</span><h1>ایده‌ات را به<br/><em>پادکست تبدیل کن.</em></h1><p>موضوع را بنویس، سبک روایت را انتخاب کن؛ آوا متن و نسخه صوتی را برایت می‌سازد.</p></div>
        <form className="studio-form" onSubmit={create}>
          <label className="studio-label" htmlFor="topic">موضوع پادکست <span>از یک سؤال ساده شروع کن</span></label>
          <textarea id="topic" className="studio-topic" value={topic} onChange={e=>setTopic(e.target.value)} placeholder="مثلاً: چرا انسان‌ها به موسیقی نیاز دارند؟" required minLength={3} maxLength={2000} rows={3}/>
          <div className="studio-suggestions">{suggestions.map(s=><button type="button" key={s} onClick={()=>setTopic(s)}>{s}<Sparkles size={12}/></button>)}</div>
          <div className="studio-options">
            <label><span>فرمت روایت</span><select value={format} onChange={e=>setFormat(e.target.value as Format)}>{formats.map(f=><option key={f}>{f}</option>)}</select></label>
            <label><span>مدت تقریبی</span><select value={duration} onChange={e=>setDuration(Number(e.target.value))}>{[5,10,15,20,30,45,60].map(n=><option key={n} value={n}>{n} دقیقه</option>)}</select></label>
            <label><span>تعداد راوی</span><select value={speakers} onChange={e=>setSpeakers(Number(e.target.value))}><option value={1}>تک‌راوی</option><option value={2}>دو راوی</option></select></label>
            <label><span>صدای اصلی</span><select value={voice} onChange={e=>setVoice(e.target.value)}>{voices.map(v=><option key={v.id} value={v.id}>{v.name} · {v.description}</option>)}</select></label>
          </div>
          <div className="studio-options studio-options-text">
            <label><span>لحن و حال‌وهوا</span><input value={tone} onChange={e=>setTone(e.target.value)} maxLength={160} placeholder="مثلاً روایت سینمایی و هیجان‌انگیز"/></label>
            <label><span>برای چه مخاطبی؟</span><input value={audience} onChange={e=>setAudience(e.target.value)} maxLength={160} placeholder="مثلاً نوجوانان علاقه‌مند به علم"/></label>
          </div>
          <label className="studio-label" htmlFor="sources">منبع یا نکته‌ی دلخواه <span>اختیاری · متن، لینک یا دستور اضافه</span></label>
          <textarea id="sources" className="studio-source" value={sources} onChange={e=>setSources(e.target.value)} placeholder="اگر نکته، متن یا منبعی داری اینجا وارد کن..." rows={2} maxLength={12000}/>
          <div className="studio-privacy"><span>انتشار پادکست</span><button type="button" className={visibility==="private"?"selected":""} onClick={()=>setVisibility("private")}><LockKeyhole size={15}/> خصوصی</button><button type="button" className={visibility==="public"?"selected":""} onClick={()=>setVisibility("public")}><Globe2 size={15}/> عمومی</button></div>
          <button className="studio-submit" type="submit" disabled={busy||!topic.trim()}>{busy?<><RefreshCw className="spin" size={18}/> در حال ارسال درخواست...</>:<><WandSparkles size={20}/> ساخت پادکست با Ava Agent <ArrowUpLeft size={18}/></>}</button>
          <p className="studio-secure-note"><LockKeyhole size={13}/> تولید از طریق سرور امن انجام می‌شود؛ کلیدهای API در مرورگر قرار نمی‌گیرند.</p>
        </form>
        {error&&<div className="studio-alert" role="alert">{error}</div>}
        {job&&<section className="studio-result" aria-live="polite"><div className="studio-result-head"><span className="studio-result-icon"><Headphones/></span><div><small>AVA · GENERATION STATUS</small><h2>{job.status==="completed"?"پادکست آماده‌ی شنیدن است":job.status==="failed"?"تولید پادکست ناموفق بود":job.status==="queued"?"در صف تولید":"آوا در حال ساخت پادکست توست"}</h2><p>{job.message||"در حال آماده‌سازی متن و صدا..."}</p></div></div>{["queued","processing"].includes(job.status)&&<div className="studio-progress"><i style={{width:Math.max(8,job.progress||8)+"%"}}/></div>}{job.status==="failed"&&<p className="studio-alert">{job.error||job.message}</p>}{job.status==="completed"&&<>{job.script&&<details className="studio-script"><summary>مشاهده متن پادکست</summary><article>{job.script}</article></details>}{audioUrl&&<div className="studio-audio"><audio controls src={audioUrl}/><a href={audioUrl} download="ava-podcast.mp3"><Download size={16}/> دانلود فایل صوتی</a></div>}</>}</section>}
        <section className="studio-history"><button className="studio-history-toggle" onClick={()=>setHistoryOpen(v=>!v)}><span><Clock3 size={17}/> پادکست‌های قبلی من <small>{podcasts.length}</small></span><span>{historyOpen?"−":"+"}</span></button>{historyOpen&&<div className="studio-history-list">{user?podcasts.length?podcasts.map(p=><button key={p.id} onClick={()=>loadPodcast(p)}><span>{p.title||p.topic}</span><small>{p.duration_minutes} دقیقه · {p.status}</small></button>):<p>هنوز پادکستی در کتابخانه‌ات نیست.</p>:<p><a href="/?auth=login">وارد حساب شو</a> تا پادکست‌هایت ذخیره و در اینجا نمایش داده شوند.</p>}</div>}</section>
      </section>
      <aside className="studio-side"><div className="studio-orb"><div className="studio-orb-ring ring-one"/><div className="studio-orb-ring ring-two"/><div className="studio-orb-core"><AudioLines size={46}/><div className="studio-wave">{Array.from({length:25},(_,i)=><i key={i} style={{height:(10+Math.abs(Math.sin(i*.65)*Math.cos(i*.2))*35)+"px"}}/>)}</div><b>ava<span>.</span></b></div></div><div className="studio-side-card"><Sparkles size={18}/><div><b>یک ایده، یک روایت منحصربه‌فرد</b><p>Agent موضوع را ساختار می‌دهد، متن را آماده می‌کند و فرایند تولید صدا را هماهنگ می‌کند.</p></div></div><div className="studio-side-stats"><span><i/> فارسی‌محور</span><span><Headphones size={14}/> متن + صوت</span><span><LockKeyhole size={14}/> فضای شخصی</span></div><div className="studio-side-foot">YOUR IDEAS. YOUR STORIES. YOUR AVA.</div></aside>
    </main>
    <footer className="studio-footer"><span>ava. · استودیوی صوتی شخصی</span><span>ساخته‌شده برای تبدیل کنجکاوی به روایت</span></footer>
  </div>;
}
