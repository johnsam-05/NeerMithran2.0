// Settings sections for the Telegram bot: setup (admins) and linking your own phone (everyone).

import { Bot, MessageCircle, Send, Sparkles, Trash2 } from "lucide-react";
import { useCallback, useEffect, useRef, useState, type FormEvent } from "react";
import { api, type MyTelegram, type TelegramChat, type TelegramSettings as Settings } from "../api";
import { useAuth } from "../auth";
import { Notice } from "../components/ui";

type Msg = { tone: "info" | "critical"; text: string } | null;

function errorText(err: unknown) {
  return (err as Error).message;
}

function ChatRow({ chat, showOwner, onRemove }: { chat: TelegramChat; showOwner?: boolean; onRemove: () => void }) {
  return (
    <div className="user-row row">
      <div style={{ minWidth: 0 }}>
        <strong>{chat.name || `Chat ${chat.chat_id}`}</strong>
        <div className="tiny muted">
          {showOwner && <>account {chat.username} · </>}
          linked {new Date(chat.linked_at * 1000).toLocaleDateString()} · alerts {chat.alerts ? "on" : "off"}
        </div>
      </div>
      <span className="spacer" />
      <button
        className="btn icon danger"
        aria-label={`Disconnect ${chat.name || chat.chat_id}`}
        title="Disconnect this chat"
        onClick={() => {
          if (window.confirm("Disconnect this Telegram chat? It will stop getting alerts and can't control the farm.")) onRemove();
        }}
      >
        <Trash2 size={15} />
      </button>
    </div>
  );
}

/** For every account: link this person's Telegram chat. */
export function MyTelegramCard() {
  const { isAdmin } = useAuth();
  const [info, setInfo] = useState<MyTelegram | null>(null);
  const [code, setCode] = useState<{ code: string; bot: string | null; until: number } | null>(null);
  const [msg, setMsg] = useState<Msg>(null);
  const linkedBefore = useRef(0);

  const load = useCallback(() => {
    api.myTelegram().then(setInfo).catch(() => setInfo(null));
  }, []);
  useEffect(load, [load]);

  // While a code is showing, watch for the chat to appear.
  useEffect(() => {
    if (!code) return;
    const timer = window.setInterval(async () => {
      if (Date.now() > code.until) {
        setCode(null);
        return;
      }
      const next = await api.myTelegram().catch(() => null);
      if (next && next.chats.length > linkedBefore.current) {
        setInfo(next);
        setCode(null);
        setMsg({ tone: "info", text: "Your Telegram is linked. Try sending /status to the bot." });
      }
    }, 3000);
    return () => window.clearInterval(timer);
  }, [code]);

  const makeCode = async () => {
    setMsg(null);
    try {
      const res = await api.telegramLinkCode();
      linkedBefore.current = info?.chats.length ?? 0;
      setCode({ code: res.code, bot: res.bot_username, until: Date.now() + res.expires_in * 1000 });
    } catch (err) {
      setMsg({ tone: "critical", text: errorText(err) });
    }
  };

  const remove = async (chatId: number) => {
    try {
      await api.unlinkTelegram(chatId);
      load();
    } catch (err) {
      setMsg({ tone: "critical", text: errorText(err) });
    }
  };

  return (
    <section className="card stack">
      <div className="title row">
        <MessageCircle size={18} />
        <h2>My Telegram</h2>
      </div>
      <p className="small muted" style={{ margin: 0 }}>
        Get warnings on your phone, check the farm and start or stop the pump by chatting with the farm bot.
      </p>
      {info && !info.enabled ? (
        <Notice tone="info">
          {isAdmin
            ? "Set up and switch on the Telegram bot first (Telegram bot section)."
            : "The admin hasn't switched on the Telegram bot yet."}
        </Notice>
      ) : (
        <>
          {info && info.chats.length > 0 && (
            <div className="stack" style={{ gap: 0 }}>
              {info.chats.map((c) => (
                <ChatRow key={c.chat_id} chat={c} onRemove={() => remove(c.chat_id)} />
              ))}
            </div>
          )}
          {code ? (
            <div className="link-code stack">
              <ol className="small" style={{ margin: 0, paddingLeft: 20 }}>
                <li>
                  Open Telegram and find{" "}
                  {code.bot ? (
                    <a href={`https://t.me/${code.bot}`} target="_blank" rel="noreferrer">
                      @{code.bot}
                    </a>
                  ) : (
                    "the farm bot"
                  )}
                  , then press <strong>Start</strong>.
                </li>
                <li>Send this message:</li>
              </ol>
              <div className="code-box" aria-label="Message to send">
                /link {code.code}
              </div>
              <p className="tiny muted" style={{ margin: 0 }}>
                The code works once and expires in 10 minutes. This page updates when the chat is linked.
              </p>
            </div>
          ) : (
            <div className="row">
              <button className="btn primary" onClick={makeCode}>
                <Send size={15} /> {info?.chats.length ? "Link another chat" : "Link my Telegram"}
              </button>
            </div>
          )}
        </>
      )}
      {msg && <Notice tone={msg.tone}>{msg.text}</Notice>}
    </section>
  );
}

/** Admins: bot token, AI helper and every linked chat. */
export function TelegramSettings() {
  const [s, setS] = useState<Settings | null>(null);
  const [token, setToken] = useState("");
  const [aiKey, setAiKey] = useState("");
  const [msg, setMsg] = useState<Msg>(null);
  const [busy, setBusy] = useState(false);

  const load = useCallback(() => {
    api.telegram().then(setS).catch((err) => setMsg({ tone: "critical", text: errorText(err) }));
  }, []);
  useEffect(load, [load]);

  // Connecting takes a moment after saving: refresh the status a few times.
  useEffect(() => {
    if (!s?.running || s.connected || s.last_error) return;
    const timer = window.setTimeout(load, 2000);
    return () => window.clearTimeout(timer);
  }, [s, load]);

  const save = async (changes: Parameters<typeof api.setTelegram>[0], ok: string) => {
    setBusy(true);
    setMsg(null);
    try {
      setS(await api.setTelegram(changes));
      setMsg({ tone: "info", text: ok });
      return true;
    } catch (err) {
      setMsg({ tone: "critical", text: errorText(err) });
      return false;
    } finally {
      setBusy(false);
    }
  };

  const saveToken = async (e: FormEvent) => {
    e.preventDefault();
    if (await save({ token, enabled: true }, "Token saved. The bot is starting…")) setToken("");
  };

  const saveKey = async (e: FormEvent) => {
    e.preventDefault();
    if (await save({ ai_key: aiKey, ai_enabled: true }, "AI helper switched on.")) setAiKey("");
  };

  if (!s) return msg ? <Notice tone={msg.tone}>{msg.text}</Notice> : null;

  const state = !s.enabled
    ? { dot: "", text: "Off" }
    : s.connected
      ? { dot: "good", text: `Running as @${s.bot_username}` }
      : s.last_error
        ? { dot: "critical", text: s.last_error }
        : { dot: "warning", text: "Connecting… (needs internet)" };

  return (
    <section className="card stack">
      <div className="title row">
        <Bot size={18} />
        <h2>Telegram bot</h2>
        <span className="spacer" />
        <span className="row small muted" style={{ gap: 6 }}>
          {state.dot && <span className={`dot ${state.dot}`} />}
          {state.text}
        </span>
      </div>

      {!s.has_token && (
        <ol className="small" style={{ margin: 0, paddingLeft: 20 }}>
          <li>
            In Telegram, open{" "}
            <a href="https://t.me/BotFather" target="_blank" rel="noreferrer">
              @BotFather
            </a>{" "}
            and send <code>/newbot</code>.
          </li>
          <li>Pick a name, e.g. "Our Farm", and a username ending in "bot".</li>
          <li>BotFather replies with a token. Paste it below.</li>
        </ol>
      )}

      <form className="row" onSubmit={saveToken}>
        <label className="field" style={{ flex: 1, minWidth: 220 }}>
          Bot token
          <input
            type="password"
            value={token}
            onChange={(e) => setToken(e.target.value)}
            placeholder={s.has_token ? `Saved (${s.token_hint}) – paste a new one to replace` : "123456789:AA…"}
            autoComplete="off"
            required
          />
        </label>
        <button className="btn primary" type="submit" disabled={busy} style={{ alignSelf: "flex-end" }}>
          Save
        </button>
      </form>

      {s.has_token && (
        <label className="row small" style={{ cursor: "pointer" }}>
          <input
            type="checkbox"
            checked={s.enabled}
            disabled={busy}
            onChange={(e) => save({ enabled: e.target.checked }, e.target.checked ? "Bot switched on." : "Bot switched off.")}
          />
          Bot switched on (sends warnings and answers linked chats)
        </label>
      )}

      <div className="stack" style={{ borderTop: "1px solid var(--border)", paddingTop: 14 }}>
        <h3 className="row">
          <Sparkles size={16} /> AI helper <span className="tiny muted">(optional)</span>
        </h3>
        <p className="small muted" style={{ margin: 0 }}>
          Answers questions typed in plain words, in Tamil or English, using {s.ai.model}. Each question is sent to
          Anthropic with a short summary of the farm's readings. It can't switch pumps. Usage is billed to your
          Anthropic account; without it the bot still answers its commands.
        </p>
        {!s.ai.sdk_installed && (
          <Notice tone="warning">
            The AI package isn't installed on the gateway. Run <code>pip install "anthropic&gt;=2.17"</code> in the
            gateway folder, then restart it.
          </Notice>
        )}
        <form className="row" onSubmit={saveKey}>
          <label className="field" style={{ flex: 1, minWidth: 220 }}>
            Anthropic API key
            <input
              type="password"
              value={aiKey}
              onChange={(e) => setAiKey(e.target.value)}
              placeholder={
                s.ai.has_key ? `Saved (${s.ai.key_hint}) – paste a new one to replace` : s.ai.uses_env_key ? "Using the key from the gateway's environment" : "sk-ant-…"
              }
              autoComplete="off"
              required
            />
          </label>
          <button className="btn" type="submit" disabled={busy} style={{ alignSelf: "flex-end" }}>
            Save key
          </button>
        </form>
        {(s.ai.has_key || s.ai.uses_env_key) && (
          <label className="row small" style={{ cursor: "pointer" }}>
            <input
              type="checkbox"
              checked={s.ai.enabled}
              disabled={busy}
              onChange={(e) =>
                save({ ai_enabled: e.target.checked }, e.target.checked ? "AI helper switched on." : "AI helper switched off.")
              }
            />
            AI helper switched on
          </label>
        )}
      </div>

      {msg && <Notice tone={msg.tone}>{msg.text}</Notice>}

      {s.chats.length > 0 && (
        <div className="stack" style={{ gap: 0, borderTop: "1px solid var(--border)", paddingTop: 14 }}>
          <h3>Linked chats</h3>
          {s.chats.map((c) => (
            <ChatRow
              key={c.chat_id}
              chat={c}
              showOwner
              onRemove={() =>
                api
                  .unlinkTelegram(c.chat_id)
                  .then(load)
                  .catch((err) => setMsg({ tone: "critical", text: errorText(err) }))
              }
            />
          ))}
        </div>
      )}
    </section>
  );
}
