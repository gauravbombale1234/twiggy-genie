import { useState, type FormEvent } from "react";
import { api } from "../api/client";
import { useApp } from "../hooks/useAppState";
import { ProfileFields, type ProfileDraft } from "./ProfilePage";

export function AuthPage() {
  const { setToken } = useApp();
  const [mode, setMode] = useState<"login" | "signup">("login");
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [draft, setDraft] = useState<ProfileDraft>({ name: "", city: "Bengaluru", address_line: "", diet: "veg", allergens: [], default_budget: 500 });
  const [err, setErr] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  const submit = async (e: FormEvent) => {
    e.preventDefault();
    setErr(null);
    setBusy(true);
    try {
      const { token } = mode === "login" ? await api.login(email, password) : await api.signup({ email, password, ...draft });
      setToken(token);
    } catch (e) {
      setErr((e as Error).message);
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="auth-wrap">
      <div className="auth-hero">
        <div className="brand big"><span className="logo">🌿</span> Twiggy <b>Genie</b></div>
        <p>Order food by just saying what you want. Genie respects your diet and allergens, and never orders without your “yes”.</p>
        <ul className="hero-points">
          <li>🥗 Veg, Jain, eggetarian and allergen-safe, enforced in code</li>
          <li>🧾 Cart preview and confirmation before every order</li>
          <li>🔌 Same tools in Claude, ChatGPT or Cursor via MCP</li>
        </ul>
      </div>
      <form className="card auth-card" onSubmit={submit}>
        <div className="tabs">
          <button type="button" className={mode === "login" ? "active" : ""} onClick={() => setMode("login")}>Log in</button>
          <button type="button" className={mode === "signup" ? "active" : ""} onClick={() => setMode("signup")}>Sign up</button>
        </div>
        <label>Email<input type="email" required value={email} onChange={(e) => setEmail(e.target.value)} autoComplete="email" /></label>
        <label>Password<input type="password" required minLength={8} value={password} onChange={(e) => setPassword(e.target.value)} autoComplete={mode === "login" ? "current-password" : "new-password"} /></label>
        {mode === "signup" && <ProfileFields draft={draft} onChange={setDraft} />}
        {err && <div className="warn">{err}</div>}
        <button className="btn primary block" disabled={busy}>{busy ? "Please wait…" : mode === "login" ? "Log in" : "Create account"}</button>
      </form>
    </div>
  );
}
