import { useEffect, useRef, useState, type FormEvent, type KeyboardEvent } from "react";
import type { PageProps } from "../App";
import { api, askAI, type ChatMessage } from "../api";
import { Markdown } from "../components/Markdown";
import { copyText, ErrorText, Spinner, toast } from "../components/ui";
import { aiPlace, shortDate } from "../format";
import { go, useAsync } from "../hooks";

const SUGGESTIONS = [
  "Which applications should I follow up on this week?",
  "Where am I getting the most traction, and what should I apply to more?",
  "What's the weakest part of my profile for the roles I'm applying to?",
  "Help me write a thank-you note after an interview.",
];

// The open chat, kept while you visit other pages.
let lastChatId: number | null = null;

export function Chat({ ai, changed }: PageProps) {
  const [listVersion, setListVersion] = useState(0);
  const list = useAsync(api.chats, [listVersion]);
  const [chatId, setChatId] = useState<number | null>(null);
  const [messages, setMessages] = useState<ChatMessage[]>([]);
  const [loading, setLoading] = useState(false);
  const [draft, setDraft] = useState("");
  const [pending, setPending] = useState<{ question: string; answer: string } | null>(null);
  const [error, setError] = useState<string | null>(null);
  const abort = useRef<AbortController | null>(null);
  const thread = useRef<HTMLDivElement>(null);
  const input = useRef<HTMLTextAreaElement>(null);

  const open = async (id: number | null) => {
    abort.current?.abort();
    setError(null);
    setPending(null);
    setChatId(id);
    lastChatId = id;
    if (id === null) {
      setMessages([]);
      input.current?.focus();
      return;
    }
    setLoading(true);
    try {
      setMessages((await api.chat(id)).messages);
    } catch (err) {
      setError((err as Error).message);
      setMessages([]);
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    if (lastChatId !== null) open(lastChatId);
    return () => abort.current?.abort();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  // Keep the newest words in view while the answer streams in.
  useEffect(() => {
    const el = thread.current;
    if (el) el.scrollTop = el.scrollHeight;
  }, [messages, pending]);

  const send = async (text: string) => {
    const question = text.trim();
    if (!question || pending) return;
    setError(null);
    setDraft("");
    setPending({ question, answer: "" });
    const controller = new AbortController();
    abort.current = controller;
    try {
      let id = chatId;
      if (id === null) {
        id = (await api.newChat()).id;
        setChatId(id);
        lastChatId = id;
      }
      await askAI(id, question, (piece) => setPending((p) => (p ? { ...p, answer: p.answer + piece } : p)),
        controller.signal);
      setMessages((await api.chat(id)).messages);
      setPending(null);
      setListVersion((v) => v + 1);
      changed();
    } catch (err) {
      setPending(null);
      setDraft(question);   // nothing was saved, so it's ready to send again
      setError((err as Error).name === "AbortError" ? "Stopped. Nothing was saved." : (err as Error).message);
    } finally {
      abort.current = null;
    }
  };

  const submit = (e: FormEvent) => {
    e.preventDefault();
    send(draft);
  };
  const onKey = (e: KeyboardEvent<HTMLTextAreaElement>) => {
    if (e.key === "Enter" && !e.shiftKey && !e.nativeEvent.isComposing) {
      e.preventDefault();
      send(draft);
    }
  };
  const remove = async (id: number, title: string) => {
    if (!window.confirm(`Delete the chat “${title}”? This can't be undone.`)) return;
    await api.deleteChat(id);
    if (id === chatId) open(null);
    setListVersion((v) => v + 1);
  };

  const chats = (list.data ?? []).filter((c) => c.messages > 0);
  const where = ai?.on
    ? ai.fallback ? `this computer, since ${aiPlace(ai.configured_url)} isn't answering` : aiPlace(ai.url)
    : "";
  const empty = !messages.length && !pending;

  return (
    <div className="stack">
      <div className="page-head">
        <div>
          <h1>Ask AI</h1>
          <p>
            Talk with your local AI{ai?.on ? <> ({ai.model?.replace(/:latest$/, "")} on {where})</> : null}. It sees your
            applications, resume, the people you know and the Ghosted advice, as of today. Nothing leaves your computers.
          </p>
        </div>
      </div>

      {ai && !ai.on && (
        <div className="banner warn spread">
          <span>The AI is off right now{ai.reason ? `: ${ai.reason}` : ""}.</span>
          <button className="btn small" onClick={() => go("settings")}>Open Settings</button>
        </div>
      )}

      <div className="chat-layout">
        <aside className="chat-list card flush" aria-label="Your chats">
          <div className="chat-list-head">
            <button className="btn primary small" onClick={() => open(null)} disabled={!!pending}>New chat</button>
            {chats.length > 0 && (
              <select className="field chat-picker" aria-label="Open a chat" value={chatId ?? ""} disabled={!!pending}
                onChange={(e) => open(e.target.value ? Number(e.target.value) : null)}>
                <option value="">New chat</option>
                {chats.map((c) => <option key={c.id} value={c.id}>{c.title}</option>)}
              </select>
            )}
          </div>
          {chats.length === 0 ? (
            <p className="hint chat-list-empty">Your chats will be listed here.</p>
          ) : (
            <ul>
              {chats.map((c) => (
                <li key={c.id} className={c.id === chatId ? "on" : undefined}>
                  <button className="chat-open" onClick={() => open(c.id)} disabled={!!pending} title={c.title}>
                    <span className="t">{c.title}</span>
                    <span className="d">{shortDate(c.updated_at)}</span>
                  </button>
                  <button className="btn ghost small chat-del" aria-label={`Delete ${c.title}`}
                    onClick={() => remove(c.id, c.title)} disabled={!!pending}>✕</button>
                </li>
              ))}
            </ul>
          )}
        </aside>

        <section className="chat-main card flush">
          <div className="chat-thread" ref={thread} aria-live="polite">
            {loading && <Spinner label="Loading the chat" />}
            {empty && !loading && (
              <div className="chat-intro">
                <h2>What do you want to know?</h2>
                <p className="muted">Ask about your applications, what to do next, or get help writing a message.</p>
                <div className="chat-suggestions">
                  {SUGGESTIONS.map((s) => (
                    <button key={s} className="chip chip-btn" onClick={() => send(s)} disabled={ai?.on === false}>{s}</button>
                  ))}
                </div>
              </div>
            )}
            {messages.map((m) => <Bubble key={m.id} message={m} />)}
            {pending && (
              <>
                <div className="bubble user"><p>{pending.question}</p></div>
                <div className="bubble ai">
                  {pending.answer ? <Markdown text={pending.answer} /> : <Spinner label="Thinking" />}
                </div>
              </>
            )}
          </div>
          <form className="chat-compose" onSubmit={submit}>
            <ErrorText error={error} />
            <div className="row" style={{ alignItems: "flex-end", flexWrap: "nowrap" }}>
              <textarea ref={input} className="field" rows={2} value={draft} onChange={(e) => setDraft(e.target.value)}
                onKeyDown={onKey} placeholder="Ask anything. Enter sends, Shift+Enter adds a line." aria-label="Your message"
                maxLength={8000} />
              {pending ? (
                <button type="button" className="btn" onClick={() => abort.current?.abort()}>Stop</button>
              ) : (
                <button className="btn primary" disabled={!draft.trim() || ai?.on === false}>Send</button>
              )}
            </div>
          </form>
        </section>
      </div>
    </div>
  );
}

function Bubble({ message: m }: { message: ChatMessage }) {
  if (m.role === "user") {
    return <div className="bubble user"><p>{m.content}</p></div>;
  }
  return (
    <div className="bubble ai">
      <Markdown text={m.content} />
      {m.unverified.length > 0 && (
        <p className="chat-check">
          <span aria-hidden>⚠</span> Not in your data, so double-check: {m.unverified.join(", ")}
        </p>
      )}
      <div className="bubble-foot">
        <span>{m.model.replace(/:latest$/, "")}</span>
        <button className="btn ghost small" onClick={async () => toast(await copyText(m.content) ? "Copied" : "Couldn't copy")}>
          Copy
        </button>
      </div>
    </div>
  );
}
