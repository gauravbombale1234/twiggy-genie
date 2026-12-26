import { useCallback, useEffect, useRef, useState } from "react";
import { api } from "../api/client";
import { streamSse } from "../api/sse";
import type { ChatMessage, Order, Preview, ToolTrace as Trace } from "../api/types";
import { CartPanel } from "../components/CartPanel";
import { Markdown } from "../components/Markdown";
import { STATUS_TEXT } from "../components/OrderTracker";
import { ToolTrace } from "../components/ToolTrace";
import { useApp } from "../hooks/useAppState";
import { speak, useSpeechInput } from "../hooks/useSpeech";

const CHAT_KEY = "twiggy.chat";

function suggestions(hour: number, usual?: string): string[] {
  const s: string[] = [];
  if (usual) s.push(`Order my usual ${usual}`);
  if (hour < 11) s.push("A light South Indian breakfast under ₹200");
  else if (hour < 16) s.push("A light Jain lunch under ₹300");
  else if (hour < 19) s.push("Some spicy street food snacks");
  else s.push("Something spicy under ₹300 that arrives in 30 minutes");
  s.push("Chicken biryani for two", "A dessert under ₹150", "Kuch spicy chahiye, veg, 250 ke andar");
  return s.slice(0, 4);
}

export function GeniePage() {
  const { profile, setCart, onOrderUpdate, refresh } = useApp();
  const [sid, setSid] = useState<string | null>(localStorage.getItem(CHAT_KEY));
  const [messages, setMessages] = useState<ChatMessage[]>([]);
  const [input, setInput] = useState("");
  const [busy, setBusy] = useState(false);
  const [voiceOut, setVoiceOut] = useState(false);
  const bottomRef = useRef<HTMLDivElement>(null);
  const myOrders = useRef(new Set<string>());

  // Restore or create the chat session.
  useEffect(() => {
    (async () => {
      if (sid) {
        try {
          const s = await api.getChat(sid);
          setMessages(s.messages.map((m) => ({ role: m.role, text: m.text, tools: (m.tools ?? []) as Trace[] })));
          return;
        } catch {
          localStorage.removeItem(CHAT_KEY);
        }
      }
      const { session_id } = await api.newChat();
      localStorage.setItem(CHAT_KEY, session_id);
      setSid(session_id);
      setMessages([]);
    })();
  }, [sid]);

  useEffect(() => {
    bottomRef.current?.scrollIntoView({ behavior: "smooth", block: "end" });
  }, [messages]);

  // G3: live order status pushed into the chat.
  useEffect(
    () =>
      onOrderUpdate((o: Order) => {
        if (!myOrders.current.has(o.order_id) || o.status === "PLACED") return;
        setMessages((m) => [...m, { role: "system", text: `📦 ${o.order_id}: ${STATUS_TEXT[o.status]}${o.minutes_remaining ? ` · ~${o.minutes_remaining} min left` : ""}` }]);
      }),
    [onOrderUpdate],
  );

  const send = useCallback(
    async (text: string) => {
      const msg = text.trim();
      if (!msg || busy || !sid) return;
      setInput("");
      setBusy(true);
      setMessages((m) => [...m, { role: "user", text: msg }, { role: "assistant", text: "", tools: [], streaming: true }]);
      const patch = (fn: (a: ChatMessage) => ChatMessage) =>
        setMessages((m) => {
          const copy = [...m];
          copy[copy.length - 1] = fn(copy[copy.length - 1]);
          return copy;
        });
      let finalText = "";
      try {
        await streamSse(`/api/chat/sessions/${sid}/messages`, { method: "POST", body: { message: msg } }, (e) => {
          switch (e.event) {
            case "text":
              finalText += e.data.delta;
              patch((a) => ({ ...a, text: a.text + e.data.delta }));
              break;
            case "tool_call":
              patch((a) => ({ ...a, tools: [...(a.tools ?? []), { id: e.data.id, name: e.data.name, args: e.data.args }] }));
              break;
            case "tool_result":
              patch((a) => ({ ...a, tools: (a.tools ?? []).map((t) => (t.id === e.data.id ? { ...t, ...e.data } : t)) }));
              break;
            case "cart":
              setCart(e.data);
              break;
            case "preview":
              patch((a) => ({ ...a, preview: e.data as Preview }));
              break;
            case "order":
              myOrders.current.add(e.data.order_id);
              patch((a) => ({ ...a, order: e.data as Order }));
              break;
            case "done":
              patch((a) => ({ ...a, usage: e.data, streaming: false }));
              break;
            case "error":
              patch((a) => ({ ...a, text: (a.text ? a.text + "\n\n" : "") + `⚠️ ${e.data.message}` }));
              break;
          }
        });
      } catch (err) {
        patch((a) => ({ ...a, text: `⚠️ ${(err as Error).message}` }));
      } finally {
        patch((a) => ({ ...a, streaming: false }));
        setBusy(false);
        if (voiceOut && finalText) speak(finalText);
        void refresh();
      }
    },
    [busy, sid, setCart, voiceOut, refresh],
  );

  const voice = useSpeechInput(send, "en-IN");
  const usual = profile?.usual_orders?.[0];
  const newChat = async () => {
    localStorage.removeItem(CHAT_KEY);
    const { session_id } = await api.newChat();
    localStorage.setItem(CHAT_KEY, session_id);
    setSid(session_id);
    setMessages([]);
  };

  return (
    <div className="genie-layout">
      <section className="chat">
        <div className="chat-head">
          <div>
            <h2>Genie</h2>
            <span className="muted small">
              {profile ? `${profile.diet} · ${profile.allergens.length ? `no ${profile.allergens.join(", ")}` : "no allergens"} · ${profile.city}` : ""}
            </span>
          </div>
          <div className="row">
            <label className="toggle" title="Read Genie's replies aloud">
              <input type="checkbox" checked={voiceOut} onChange={(e) => setVoiceOut(e.target.checked)} /> 🔊 Speak replies
            </label>
            <button className="btn ghost small" onClick={newChat} disabled={busy}>New chat</button>
          </div>
        </div>

        <div className="messages">
          {messages.length === 0 && (
            <div className="welcome">
              <div className="genie-orb">✨</div>
              <h3>Hi{profile?.name ? ` ${profile.name}` : ""}! What are you craving?</h3>
              <p className="muted">I know your diet and allergens and won't order anything unsafe. I'll always show you the cart and wait for your “yes”.</p>
              <div className="chips">
                {suggestions(new Date().getHours(), usual ? `${usual.dish_name} from ${usual.restaurant_name}` : undefined).map((s) => (
                  <button key={s} className="chip" onClick={() => send(s)}>{s}</button>
                ))}
              </div>
            </div>
          )}
          {messages.map((m, i) => (
            <div key={i} className={`msg ${m.role}`}>
              {m.role === "system" ? (
                <div className="sys">{m.text}</div>
              ) : m.role === "user" ? (
                <div className="bubble">{m.text}</div>
              ) : (
                <div className="assistant-block">
                  {m.tools && m.tools.length > 0 && <ToolTrace tools={m.tools} />}
                  {(m.text || m.streaming) && (
                    <div className="bubble">
                      {m.text ? <Markdown text={m.text} /> : <span className="typing"><i /><i /><i /></span>}
                    </div>
                  )}
                  {m.preview && !m.order && i === messages.length - 1 && !busy && (
                    <div className="quick">
                      <button className="btn primary" onClick={() => send(m.preview!.requires_high_value_ack ? `Yes, I confirm ₹${m.preview!.total}` : "Yes")}>
                        ✅ Yes, place order (₹{m.preview.total})
                      </button>
                      <button className="btn ghost" onClick={() => setInput("Change ")}>Change something</button>
                    </div>
                  )}
                  {m.usage && (
                    <div className="usage" title={m.usage.model}>
                      {m.usage.tool_calls} tool call{m.usage.tool_calls === 1 ? "" : "s"} · {(m.usage.latency_ms / 1000).toFixed(1)}s · {m.usage.input_tokens + m.usage.output_tokens} tokens
                    </div>
                  )}
                </div>
              )}
            </div>
          ))}
          <div ref={bottomRef} />
        </div>

        <form className="composer" onSubmit={(e) => { e.preventDefault(); void send(input); }}>
          {voice.supported && (
            <button type="button" className={`mic ${voice.listening ? "on" : ""}`} onClick={voice.listening ? voice.stop : voice.start} title="Speak your order">
              🎙
            </button>
          )}
          <input
            value={voice.listening ? voice.interim || "Listening…" : input}
            onChange={(e) => setInput(e.target.value)}
            placeholder="e.g. something spicy under ₹300 in 30 min, no peanuts"
            disabled={busy || voice.listening}
            maxLength={2000}
          />
          <button className="btn primary" disabled={busy || !input.trim()}>{busy ? "…" : "Send"}</button>
        </form>
      </section>
      <CartPanel onAsk={send} />
    </div>
  );
}
