// Settings sections for the logged-in user's account and (admins) everyone's.

import { KeyRound, Trash2, UserPlus, Users } from "lucide-react";
import { useEffect, useState, type FormEvent } from "react";
import { api, type Role, type User } from "../api";
import { useAuth } from "../auth";
import { Notice } from "../components/ui";

type Msg = { tone: "info" | "critical"; text: string } | null;

async function attempt(fn: () => Promise<unknown>, ok: string, setMsg: (m: Msg) => void): Promise<boolean> {
  setMsg(null);
  try {
    await fn();
    setMsg({ tone: "info", text: ok });
    return true;
  } catch (err) {
    setMsg({ tone: "critical", text: (err as Error).message });
    return false;
  }
}

export function MyAccount() {
  const { user } = useAuth();
  const [current, setCurrent] = useState("");
  const [next, setNext] = useState("");
  const [msg, setMsg] = useState<Msg>(null);

  const submit = async (e: FormEvent) => {
    e.preventDefault();
    if (await attempt(() => api.changePassword(current, next), "Password changed. Other devices were logged out.", setMsg)) {
      setCurrent("");
      setNext("");
    }
  };

  return (
    <section className="card stack">
      <div className="title row">
        <KeyRound size={18} />
        <h2>My account</h2>
      </div>
      <p className="small muted" style={{ margin: 0 }}>
        Logged in as <strong>{user.display_name}</strong> ({user.username}, {user.role === "admin" ? "admin" : "user"}).
      </p>
      <form className="stack" onSubmit={submit}>
        <div className="form-grid">
          <label className="field">
            Current password
            <input type="password" value={current} onChange={(e) => setCurrent(e.target.value)} autoComplete="current-password" required />
          </label>
          <label className="field">
            New password
            <input type="password" value={next} onChange={(e) => setNext(e.target.value)} autoComplete="new-password" minLength={6} required />
          </label>
        </div>
        <div className="row">
          <button className="btn" type="submit">
            Change password
          </button>
        </div>
        {msg && <Notice tone={msg.tone}>{msg.text}</Notice>}
      </form>
    </section>
  );
}

function UserRow({ person, me, onChange }: { person: User; me: string; onChange: () => void }) {
  const [msg, setMsg] = useState<Msg>(null);
  const [resetting, setResetting] = useState(false);
  const [password, setPassword] = useState("");
  const self = person.username === me;

  return (
    <div className="user-row">
      <div className="row">
        <div style={{ minWidth: 0 }}>
          <strong>{person.display_name}</strong>
          <div className="tiny muted">{person.username}</div>
        </div>
        <span className="spacer" />
        <select
          value={person.role}
          aria-label={`Role of ${person.username}`}
          disabled={self}
          onChange={(e) => attempt(() => api.setRole(person.username, e.target.value as Role), "Role changed.", setMsg).then(onChange)}
        >
          <option value="user">User</option>
          <option value="admin">Admin</option>
        </select>
        <button className="btn small" onClick={() => setResetting(!resetting)}>
          Reset password
        </button>
        <button
          className="btn icon danger"
          disabled={self}
          aria-label={`Delete ${person.username}`}
          title={self ? "You can't delete your own account" : "Delete account"}
          onClick={() => {
            if (window.confirm(`Delete the account "${person.username}"? They will be logged out.`)) {
              attempt(() => api.deleteUser(person.username), "Deleted.", setMsg).then(onChange);
            }
          }}
        >
          <Trash2 size={15} />
        </button>
      </div>
      {resetting && (
        <form
          className="row"
          style={{ marginTop: 8 }}
          onSubmit={async (e) => {
            e.preventDefault();
            if (await attempt(() => api.resetPassword(person.username, password), "Password reset. Give it to them in person.", setMsg)) {
              setPassword("");
              setResetting(false);
            }
          }}
        >
          <input
            type="text"
            placeholder="New password"
            value={password}
            onChange={(e) => setPassword(e.target.value)}
            minLength={6}
            required
            aria-label={`New password for ${person.username}`}
          />
          <button className="btn small primary" type="submit">
            Save
          </button>
        </form>
      )}
      {msg && <div style={{ marginTop: 8 }}><Notice tone={msg.tone}>{msg.text}</Notice></div>}
    </div>
  );
}

export function AccountSettings() {
  const { user } = useAuth();
  const [people, setPeople] = useState<User[]>([]);
  const [form, setForm] = useState({ display_name: "", username: "", password: "", role: "user" as Role });
  const [msg, setMsg] = useState<Msg>(null);

  const load = () => {
    api.users().then(setPeople).catch(() => setPeople([]));
  };
  useEffect(load, []);

  const create = async (e: FormEvent) => {
    e.preventDefault();
    if (await attempt(() => api.createUser(form), `Account ${form.username} created.`, setMsg)) {
      setForm({ display_name: "", username: "", password: "", role: "user" });
      load();
    }
  };

  return (
    <section className="card stack">
      <div className="title row">
        <Users size={18} />
        <h2>Accounts</h2>
      </div>
      <p className="small muted" style={{ margin: 0 }}>
        <strong>Users</strong> can see everything, run the pumps and switch Auto/Manual. <strong>Admins</strong> can also
        change settings, nodes, zones and accounts. New accounts start in the simple view.
      </p>
      <div className="stack" style={{ gap: 0 }}>
        {people.map((p) => (
          <UserRow key={p.username} person={p} me={user.username} onChange={load} />
        ))}
      </div>
      <form className="stack" onSubmit={create} style={{ borderTop: "1px solid var(--border)", paddingTop: 14 }}>
        <h3 className="row">
          <UserPlus size={16} /> Add an account
        </h3>
        <div className="form-grid">
          <label className="field">
            Name
            <input value={form.display_name} onChange={(e) => setForm({ ...form, display_name: e.target.value })} maxLength={40} placeholder="Amma" />
          </label>
          <label className="field">
            Username
            <input value={form.username} onChange={(e) => setForm({ ...form, username: e.target.value })} required placeholder="amma" />
          </label>
          <label className="field">
            Password
            <input type="text" value={form.password} onChange={(e) => setForm({ ...form, password: e.target.value })} minLength={6} required />
          </label>
          <label className="field">
            Role
            <select value={form.role} onChange={(e) => setForm({ ...form, role: e.target.value as Role })}>
              <option value="user">User</option>
              <option value="admin">Admin</option>
            </select>
          </label>
        </div>
        <div className="row">
          <button className="btn" type="submit">
            Add account
          </button>
        </div>
        {msg && <Notice tone={msg.tone}>{msg.text}</Notice>}
      </form>
    </section>
  );
}
