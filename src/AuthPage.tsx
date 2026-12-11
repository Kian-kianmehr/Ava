import { useEffect, useState, type FormEvent } from "react";
import { api, ApiError } from "./lib/api";
import { ArrowLeft, Eye, EyeOff, Headphones, Sparkles, CheckCircle2, ShieldCheck } from "lucide-react";

type Mode = "login" | "register" | "forgot" | "reset" | "verify";

const passwordScore = (value: string) => [
  value.length >= 8,
  /[A-Z]/.test(value) || /[آ-ی]/.test(value),
  /[a-z]/.test(value),
  /[0-9]/.test(value),
  /[^A-Za-z0-9آ-ی]/.test(value),
].filter(Boolean).length;

export default function AuthPage({ mode }: { mode: Mode }) {
  const [name, setName] = useState("");
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [confirm, setConfirm] = useState("");
  const [visible, setVisible] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [message, setMessage] = useState("");
  const [verified, setVerified] = useState(false);

  useEffect(() => {
    if (mode !== "verify") return;
    const token = new URLSearchParams(window.location.search).get("token") || "";
    if (!token) { setError("لینک تأیید ایمیل ناقص است. از ایمیل تأیید دوباره درخواست کن."); return; }
    setBusy(true);
    api.verifyEmail(token)
      .then(result => { setMessage(result.message || "ایمیل با موفقیت تأیید شد."); setVerified(true); })
      .catch(caught => setError(caught instanceof ApiError ? caught.message : "تأیید ایمیل ناموفق بود."))
      .finally(() => setBusy(false));
  }, [mode]);

  const title = mode === "login" ? "خوش برگشتی"
    : mode === "register" ? "حساب آوات رو بساز"
    : mode === "reset" ? "رمز تازه انتخاب کن"
    : mode === "verify" ? "تأیید ایمیل"
    : "بازیابی حساب";
  const subtitle = mode === "login" ? "وارد شو و به روایت‌های شخصی‌ات ادامه بده."
    : mode === "register" ? "یک حساب بساز و پادکست‌هایت را در کتابخانه شخصی نگه دار."
    : mode === "verify" ? "در حال بررسی پیوند امن تأیید حساب آوا هستیم."
    : "ایمیل حسابت را وارد کن تا ادامه مسیر را امن پیش ببریم.";

  const submit = async (event: FormEvent) => {
    event.preventDefault(); setError(""); setMessage("");
    if ((mode === "register" || mode === "reset") && password !== confirm) { setError("رمز عبور و تکرار آن یکسان نیستند."); return; }
    if ((mode === "register" || mode === "reset") && passwordScore(password) < 3) { setError("رمز عبور را قوی‌تر انتخاب کن؛ حداقل ۸ کاراکتر و ترکیبی از حروف و عدد."); return; }
    setBusy(true);
    try {
      if (mode === "forgot") {
        await api.requestPasswordReset(email);
        setMessage("اگر این ایمیل در آوا ثبت شده باشد، لینک بازیابی برای آن ارسال می‌شود.");
      } else if (mode === "reset") {
        const token = new URLSearchParams(window.location.search).get("token") || "";
        if (!token) throw new Error("لینک بازیابی ناقص است.");
        await api.resetPassword(token, password);
        setMessage("رمز عبور تغییر کرد. حالا وارد حساب شو.");
        window.setTimeout(() => window.location.assign("/login"), 1200);
      } else if (mode === "login") {
        const result = await api.login(email.trim().toLowerCase(), password);
        localStorage.setItem("ava_user", JSON.stringify(result.user));
        window.location.assign("/?page=library");
      } else {
        const result = await api.register(name.trim(), email.trim().toLowerCase(), password);
        setMessage(result.message || "حساب ساخته شد. برای فعال‌سازی، ایمیل خودت را تأیید کن.");
      }
    } catch (caught) {
      setError(caught instanceof ApiError ? caught.message : caught instanceof Error ? caught.message : "انجام درخواست ناموفق بود. دوباره تلاش کن.");
    } finally { setBusy(false); }
  };

  const resend = async () => {
    setBusy(true); setError("");
    try { const result = await api.resendVerification(email.trim().toLowerCase()); setMessage(result.message || "درخواست ارسال مجدد ثبت شد."); }
    catch (caught) { setError(caught instanceof ApiError ? caught.message : "ارسال مجدد ناموفق بود."); }
    finally { setBusy(false); }
  };

  return <main className="auth-page auth-redesign" dir="rtl">
    <div className="auth-glow auth-glow-a" /><div className="auth-glow auth-glow-b" />
    <a className="auth-home" href="/" aria-label="بازگشت به آوا">ava<span>.</span></a>
    <section className="auth-shell auth-shell-new">
      <aside className="auth-visual auth-visual-new">
        <div className="auth-visual-mark"><Headphones/><Sparkles/></div>
        <span className="auth-kicker">AVA · PERSONAL AUDIO STUDIO</span>
        <h1>کنجکاوی‌ات را<br/><em>شنیدنی کن.</em></h1>
        <p>از یک ایده ساده تا روایتی که با سلیقه تو ساخته می‌شود؛ آوا، استودیوی صوتی شخصی توست.</p>
        <div className="auth-visual-wave">{Array.from({length:38},(_,i)=><i key={i} style={{height:`${14+Math.abs(Math.sin(i*.65)*Math.cos(i*.21))*72}px`}}/>)}</div>
        <div className="auth-trust"><ShieldCheck size={16}/> ورود امن · فضای شخصی · پادکست‌های تو</div>
        <small>YOUR IDEAS. YOUR STORIES. YOUR AVA.</small>
      </aside>
      <section className="auth-card auth-card-new">
        <div className="auth-card-brand"><span className="auth-brand-glyph"><Headphones size={18}/></span><b>ava<span>.</span></b><small>فضای شخصی تو</small></div>
        <div className="auth-intro"><span>{mode === "verify" ? "EMAIL VERIFICATION" : mode === "forgot" || mode === "reset" ? "ACCOUNT RECOVERY" : "WELCOME TO AVA"}</span><h2>{title}</h2><p>{subtitle}</p></div>
        {mode === "verify" ? <div className="auth-status-panel">
          {busy ? <div className="auth-loader" aria-label="در حال بررسی"/> : verified ? <CheckCircle2 className="auth-status-icon success-icon" size={40}/> : <ShieldCheck className="auth-status-icon" size={40}/>}
          <h3>{busy ? "در حال تأیید ایمیل…" : verified ? "حساب تو تأیید شد" : "تأیید ایمیل انجام نشد"}</h3>
          <p>{busy ? "چند لحظه صبر کن؛ نتیجه را از سرور دریافت می‌کنیم." : message || error}</p>
          {error && <label>ایمیل حساب<input type="email" value={email} onChange={e=>setEmail(e.target.value)} placeholder="name@example.com" dir="ltr"/></label>}
          {error && email.includes("@") && <button className="auth-primary" type="button" disabled={busy} onClick={resend}>ارسال دوباره ایمیل تأیید <ArrowLeft size={17}/></button>}
          <a className="auth-primary auth-link-button" href="/login">{verified ? "ورود به حساب" : "رفتن به صفحه ورود"} <ArrowLeft size={17}/></a>
        </div> : <form onSubmit={submit} noValidate>
          {mode === "register" && <label>نام کامل<input required minLength={2} autoComplete="name" value={name} onChange={e=>setName(e.target.value)} placeholder="نام و نام خانوادگی"/></label>}
          {(mode === "login" || mode === "register" || mode === "forgot") && <label>ایمیل<input type="email" required autoComplete="email" value={email} onChange={e=>setEmail(e.target.value)} placeholder="name@example.com" dir="ltr"/></label>}
          {mode !== "forgot" && <label>رمز عبور<div className="auth-password"><input type={visible?"text":"password"} required minLength={8} maxLength={128} autoComplete={mode==="login"?"current-password":"new-password"} value={password} onChange={e=>setPassword(e.target.value)} placeholder="حداقل ۸ کاراکتر" dir="ltr"/><button type="button" onClick={()=>setVisible(v=>!v)} aria-label={visible?"پنهان کردن رمز":"نمایش رمز"}>{visible?<EyeOff size={17}/>:<Eye size={17}/>}</button></div>
            {mode==="register" && password && <div className="password-meter" aria-label={`قدرت رمز ${passwordScore(password)} از ۵`}><div>{[1,2,3,4,5].map(n=><i key={n} className={passwordScore(password)>=n?"filled":""}/>)}</div><small>{passwordScore(password)<3?"رمز ضعیف":passwordScore(password)<5?"رمز قابل قبول":"رمز قوی"}</small></div>}
          </label>}
          {(mode === "register" || mode === "reset") && <label>تکرار رمز عبور<input type={visible?"text":"password"} required minLength={8} value={confirm} onChange={e=>setConfirm(e.target.value)} autoComplete="new-password" dir="ltr" placeholder="رمز عبور را دوباره وارد کن"/></label>}
          {mode==="login" && <div className="auth-form-meta"><a href="/forgot-password">رمز عبور را فراموش کردی؟</a><span><ShieldCheck size={13}/> ورود امن</span></div>}
          {error && <p className="auth-feedback error" role="alert">{error}</p>}
          {message && <p className="auth-feedback success" role="status">{message}</p>}
          <button className="auth-primary" disabled={busy}><span>{busy?"در حال انجام…":mode==="login"?"ورود به حساب":mode==="register"?"ساخت حساب کاربری":mode==="reset"?"تغییر رمز عبور":"ارسال لینک بازیابی"}</span><ArrowLeft size={17}/></button>
        </form>}
        {mode==="register" && message && <div className="auth-resend"><p>لینک تأیید به ایمیلت ارسال شد. صندوق ورودی و پوشه Spam را بررسی کن.</p><button type="button" disabled={busy} onClick={resend}>ارسال دوباره ایمیل تأیید</button></div>}
        <div className="auth-switch">{mode==="login" ? <>حساب نداری؟ <a href="/register">ثبت‌نام کن <ArrowLeft size={14}/></a> : mode==="register" ? <>قبلاً حساب ساختی؟ <a href="/login">وارد شو <ArrowLeft size={14}/></a> : <>یادت اومد؟ <a href="/login">بازگشت به ورود <ArrowLeft size={14}/></a></>}</div>
        <a className="auth-back" href="/">بازگشت به صفحه اصلی آوا</a>
      </section>
    </section>
    <footer>© Ava Studio · تجربه صوتی شخصی</footer>
  </main>;
}
