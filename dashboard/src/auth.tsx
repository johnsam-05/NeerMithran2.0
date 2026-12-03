// Who is logged in, plus the login and first-run setup screens.

import { Eye, EyeOff, LogIn } from "lucide-react";
import { createContext, useCallback, useContext, useEffect, useState, type FormEvent, type ReactNode } from "react";
import { api, UNAUTHORIZED_EVENT, type User } from "./api";
import { Notice } from "./components/ui";

type Phase = "loading" | "setup" | "login" | "ready" | "offline";

interface AuthState {
  user: User;
  isAdmin: boolean;
  logout: () => Promise<void>;
  updateUser: (user: User) => void;
}

const AuthContext = createContext<AuthState | null>(null);

export function useAuth(): AuthState {
  const auth = useContext(AuthContext);
  if (!auth) throw new Error("useAuth must be used inside AuthGate");
  return auth;
}

function PasswordInput({ value, onChange, autoComplete, id }: {
  value: string;
  onChange: (v: string) => void;
  autoComplete: string;
  id: string;
}) {
  const [show, setShow] = useState(false);
  return (
    <div className="password-input">
      <input
        id={id}
        type={show ? "text" : "password"}
        value={value}
        onChange={(e) => onChange(e.target.value)}
        autoComplete={autoComplete}
        required
      />
      <button type="button" className="btn icon" onClick={() => setShow(!show)} aria-label={show ? "Hide password" : "Show password"}>
        {show ? <EyeOff size={16} /> : <Eye size={16} />}
      </button>
    </div>
  );
}

function AuthScreen({ title, subtitle, children }: { title: string; subtitle: string; children: ReactNode }) {
  return (
    <div className="auth-screen">
      <div className="auth-card card">
        <div className="brand auth-brand">
          <img src="/favicon.svg" alt="" />
          <div>
            <strong>NeerMithran</strong>
            <span>Smart irrigation</span>
          </div>
        </div>
        <h1>{title}</h1>
        <p className="muted small">{subtitle}</p>
        {children}
      </div>
    </div>
  );
}

function LoginScreen({ onDone }: { onDone: (user: User) => void }) {
  const [username, setUsername] = useState("");
  const [password, setPassword] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  const submit = async (e: FormEvent) => {
    e.preventDefault();
    setBusy(true);
    setError(null);
    try {
      onDone(await api.login(username, password));
    } catch (err) {
      setError((err as Error).message);
    } finally {
      setBusy(false);
    }
  };

  return (
    <AuthScreen title="Log in" subtitle="Use the account the farm admin gave you.">
      <form className="stack auth-form" onSubmit={submit}>
        <div className="field">
          <label htmlFor="login-user">Username</label>
          <input id="login-user" value={username} onChange={(e) => setUsername(e.target.value)} autoComplete="username" autoFocus required />
        </div>
        <div className="field">
          <label htmlFor="login-pass">Password</label>
          <PasswordInput id="login-pass" value={password} onChange={setPassword} autoComplete="current-password" />
        </div>
        {error && <Notice tone="critical">{error}</Notice>}
        <button className="btn primary big" type="submit" disabled={busy}>
          <LogIn size={18} /> Log in
        </button>
      </form>
    </AuthScreen>
  );
}

function SetupScreen({ onDone }: { onDone: (user: User) => void }) {
  const [name, setName] = useState("");
  const [username, setUsername] = useState("admin");
  const [password, setPassword] = useState("");
  const [confirm, setConfirm] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  const submit = async (e: FormEvent) => {
    e.preventDefault();
    if (password !== confirm) {
      setError("The two passwords are different.");
      return;
    }
    setBusy(true);
    setError(null);
    try {
      onDone(await api.setup({ username, password, display_name: name }));
    } catch (err) {
      setError((err as Error).message);
    } finally {
      setBusy(false);
    }
  };

  return (
    <AuthScreen
      title="Welcome"
      subtitle="Create the admin account for this gateway. You can add accounts for family members and workers later in Settings."
    >
      <form className="stack auth-form" onSubmit={submit}>
        <div className="field">
          <label htmlFor="setup-name">Your name</label>
          <input id="setup-name" value={name} onChange={(e) => setName(e.target.value)} autoComplete="name" autoFocus />
        </div>
        <div className="field">
          <label htmlFor="setup-user">Username</label>
          <input id="setup-user" value={username} onChange={(e) => setUsername(e.target.value)} autoComplete="username" required />
          <span className="hint">Letters, numbers, dot, dash or underscore.</span>
        </div>
        <div className="field">
          <label htmlFor="setup-pass">Password</label>
          <PasswordInput id="setup-pass" value={password} onChange={setPassword} autoComplete="new-password" />
          <span className="hint">At least 6 characters.</span>
        </div>
        <div className="field">
          <label htmlFor="setup-confirm">Password again</label>
          <PasswordInput id="setup-confirm" value={confirm} onChange={setConfirm} autoComplete="new-password" />
        </div>
        {error && <Notice tone="critical">{error}</Notice>}
        <button className="btn primary big" type="submit" disabled={busy}>
          Create account
        </button>
      </form>
    </AuthScreen>
  );
}

/** Shows login/setup until someone is logged in, then renders the app. */
export function AuthGate({ children }: { children: ReactNode }) {
  const [phase, setPhase] = useState<Phase>("loading");
  const [user, setUser] = useState<User | null>(null);

  const check = useCallback(async () => {
    try {
      const status = await api.authStatus();
      setUser(status.user);
      setPhase(status.setup_needed ? "setup" : status.user ? "ready" : "login");
    } catch {
      setPhase("offline");
    }
  }, []);

  useEffect(() => {
    check();
    const onUnauthorized = () => {
      setUser(null);
      setPhase("login");
    };
    window.addEventListener(UNAUTHORIZED_EVENT, onUnauthorized);
    return () => window.removeEventListener(UNAUTHORIZED_EVENT, onUnauthorized);
  }, [check]);

  const signedIn = (u: User) => {
    setUser(u);
    setPhase("ready");
  };

  const logout = useCallback(async () => {
    try {
      await api.logout();
    } finally {
      setUser(null);
      setPhase("login");
    }
  }, []);

  if (phase === "loading") return <div className="loading">Connecting to the gateway…</div>;
  if (phase === "offline")
    return (
      <div className="auth-screen">
        <Notice tone="critical">
          Can't reach the gateway. Is it running? <button className="btn small" onClick={check}>Try again</button>
        </Notice>
      </div>
    );
  if (phase === "setup") return <SetupScreen onDone={signedIn} />;
  if (phase === "login" || !user) return <LoginScreen onDone={signedIn} />;

  return (
    <AuthContext.Provider value={{ user, isAdmin: user.role === "admin", logout, updateUser: setUser }}>
      {children}
    </AuthContext.Provider>
  );
}
