import { useEffect, useState, type FormEvent } from "react";
import { api, ApiError } from "./lib/api";
import { ArrowLeft, Eye, EyeOff, Headphones, Sparkles } from "lucide-react";

type Mode = "login" | "register" | "forgot" | "reset";

declare global {
  interface Window {
    google?: {
      accounts: {
        id: {
          initialize: (config: { client_id: string; callback: (response: { credential: string }) => void }) => void;
          renderButton: (element: HTMLElement, options: Record<string, unknown>) => void;
        };
      };
    };
  }
}

export default function AuthPage({ mode }: { mode: Mode }) {
  const [name, setName] = useState("");
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [confirm, setConfirm] = useState("");
  const [visible, setVisible] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [message, setMessage] = useState("");

  const title =
    mode === "login" ? "خوش برگشتی" :
    mode === "register" ? "به دنیای آوا خوش اومدی" :
    mode === "reset" ? "تنظیم رمز عبور جدید" : "بازیابی رمز عبور";

  const submit = async (event: FormEvent) => {
    event.preventDefault();
    setError("");
    setMessage("");

    if ((mode === "register" || mode === "reset") && password !== confirm) {
      setError("رمز عبور و تکرار آن یکسان نیستند.");
      return;
    }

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
      } else {
        const result = mode === "login"
          ? await api.login(email, password)
          : await api.register(name, email, password);
        localStorage.setItem("ava_user", JSON.stringify(result.user));
        window.location.assign("/?page=library");
      }
    } catch (caught) {
      setError(caught instanceof ApiError ? caught.message : "انجام درخواست ناموفق بود. دوباره تلاش کنید.");
    } finally {
      setBusy(false);
    }
  };

  const googleLogin = async (credential: string) => {
    setBusy(true);
    setError("");
    try {
      const result = await api.googleLogin(credential);
      localStorage.setItem("ava_user", JSON.stringify(result.user));
      window.location.assign("/?page=library");
    } catch (caught) {
      setError(caught instanceof ApiError ? caught.message : "ورود گوگل ناموفق بود.");
    } finally {
      setBusy(false);
    }
  };

  useEffect(() => {
    const clientId = import.meta.env.VITE_GOOGLE_CLIENT_ID;
    if (!clientId || !window.google || mode === "forgot" || mode === "reset") return;
    window.google.accounts.id.initialize({
      client_id: clientId,
      callback: (response) => void googleLogin(response.credential),
    });
    const holder = document.getElementById("google-button");
    if (holder) {
      window.google.accounts.id.renderButton(holder, {
        theme: "outline",
        size: "large",
        shape: "pill",
        width: 320,
        locale: "fa",
      });
    }
  }, [mode]);

  return (
    <main className="auth-page" dir="rtl">
      <div className="auth-glow auth-glow-a" />
      <div className="auth-glow auth-glow-b" />
      <a className="auth-home" href="/" aria-label="بازگشت به آوا">ava<span>.</span></a>
      <section className="auth-shell">
        <aside className="auth-visual">
          <div className="auth-visual-mark"><Headphones /><Sparkles /></div>
          <span className="auth-kicker">AVA · PERSONAL AUDIO STUDIO</span>
          <h1>کنجکاوی‌ات را<br /><em>شنیدنی کن.</em></h1>
          <p>روایت‌های شخصی تو، از یک سؤال ساده شروع می‌شوند.</p>
          <div className="auth-visual-wave">
            {Array.from({ length: 34 }, (_, index) => (
              <i key={index} style={{ height: `${14 + Math.abs(Math.sin(index * 0.65) * Math.cos(index * 0.21)) * 72}px` }} />
            ))}
          </div>
          <small>YOUR IDEAS. YOUR STORIES. YOUR AVA.</small>
        </aside>

        <section className="auth-card">
          <div className="auth-card-brand">
            <span className="auth-brand-glyph"><Headphones size={18} /></span>
            <b>ava<span>.</span></b>
            <small>فضای شخصی تو</small>
          </div>
          <div className="auth-intro">
            <span>{mode === "forgot" || mode === "reset" ? "ACCOUNT RECOVERY" : "WELCOME TO AVA"}</span>
            <h2>{title}</h2>
            <p>
              {mode === "login" ? "برای ادامه روایت‌هات وارد حساب شو." :
                mode === "register" ? "حساب بساز و پادکست‌هایت را در کتابخانه شخصی نگه دار." :
                  "ایمیل حسابت را وارد کن تا لینک امن بازیابی برایت ارسال شود."}
            </p>
          </div>

          <form onSubmit={submit}>
            {(mode === "login" || mode === "register" || mode === "forgot") && (
              <label>ایمیل
                <input type="email" required autoComplete="email" value={email}
                  onChange={(event) => setEmail(event.target.value)} placeholder="name@example.com" dir="ltr" />
              </label>
            )}
            {mode === "register" && (
              <label>نام کامل
                <input required minLength={2} autoComplete="name" value={name}
                  onChange={(event) => setName(event.target.value)} placeholder="نام و نام خانوادگی" />
              </label>
            )}
            {mode !== "forgot" && (
              <label>رمز عبور
                <div className="auth-password">
                  <input type={visible ? "text" : "password"} required minLength={8} maxLength={128}
                    autoComplete={mode === "login" ? "current-password" : "new-password"}
                    value={password} onChange={(event) => setPassword(event.target.value)}
                    placeholder="حداقل ۸ کاراکتر" dir="ltr" />
                  <button type="button" onClick={() => setVisible((value) => !value)}
                    aria-label={visible ? "پنهان کردن رمز" : "نمایش رمز"}>
                    {visible ? <EyeOff size={17} /> : <Eye size={17} />}
                  </button>
                </div>
              </label>
            )}
            {(mode === "register" || mode === "reset") && (
              <label>تکرار رمز عبور
                <input type={visible ? "text" : "password"} required minLength={8} value={confirm}
                  onChange={(event) => setConfirm(event.target.value)} autoComplete="new-password"
                  dir="ltr" placeholder="رمز عبور را دوباره وارد کن" />
              </label>
            )}
            {mode === "login" && (
              <div className="auth-form-meta">
                <a href="/forgot-password">رمز عبور را فراموش کردی؟</a><span>ورود امن</span>
              </div>
            )}
            {error && <p className="auth-feedback error" role="alert">{error}</p>}
            {message && <p className="auth-feedback success" role="status">{message}</p>}
            <button className="auth-primary" disabled={busy}>
              {busy ? "در حال انجام..." :
                mode === "login" ? "ورود به حساب" :
                  mode === "register" ? "ساخت حساب کاربری" :
                    mode === "reset" ? "تغییر رمز عبور" : "ارسال لینک بازیابی"}
              <ArrowLeft size={17} />
            </button>
          </form>

          {(mode === "login" || mode === "register") && (
            <>
              <div className="auth-divider"><span>یا با حساب گوگل ادامه بده</span></div>
              <div className="google-holder" id="google-button">
                <p className="google-note">ورود امن با Google Identity Services</p>
              </div>
            </>
          )}

          <div className="auth-switch">
            {mode === "login" ? (
              <>حساب نداری؟ <a href="/register">ثبت‌نام کن <ArrowLeft size={14} /></a></>
            ) : mode === "register" ? (
              <>قبلاً حساب ساختی؟ <a href="/login">وارد شو <ArrowLeft size={14} /></a></>
            ) : (
              <>یادت اومد؟ <a href="/login">بازگشت به ورود <ArrowLeft size={14} /></a></>
            )}
          </div>
          <a className="auth-back" href="/">بازگشت به صفحه اصلی آوا</a>
        </section>
      </section>
      <footer>© Ava Studio · تجربه صوتی شخصی</footer>
    </main>
  );
}
