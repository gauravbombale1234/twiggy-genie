import { apiUrl, authHeaders } from "./client";

export interface SseEvent {
  event: string;
  data: any; // eslint-disable-line @typescript-eslint/no-explicit-any
}

/** Reads a text/event-stream response with fetch (so we can send the Authorization header and POST bodies). */
export async function streamSse(
  path: string,
  init: { method?: string; body?: unknown; signal?: AbortSignal },
  onEvent: (e: SseEvent) => void,
): Promise<void> {
  const res = await fetch(apiUrl(path), {
    method: init.method ?? "GET",
    headers: { "Content-Type": "application/json", Accept: "text/event-stream", ...authHeaders() },
    body: init.body === undefined ? undefined : JSON.stringify(init.body),
    signal: init.signal,
  });
  if (!res.ok || !res.body) {
    const data = await res.json().catch(() => ({}));
    throw new Error(data?.error?.message ?? `Stream failed (${res.status})`);
  }
  const reader = res.body.getReader();
  const decoder = new TextDecoder();
  let buffer = "";
  for (;;) {
    const { value, done } = await reader.read();
    if (done) break;
    buffer += decoder.decode(value, { stream: true });
    let idx: number;
    while ((idx = buffer.indexOf("\n\n")) >= 0) {
      const raw = buffer.slice(0, idx);
      buffer = buffer.slice(idx + 2);
      let event = "message";
      const data: string[] = [];
      for (const line of raw.split("\n")) {
        if (line.startsWith("event:")) event = line.slice(6).trim();
        else if (line.startsWith("data:")) data.push(line.slice(5).trim());
      }
      if (!data.length) continue;
      try {
        onEvent({ event, data: JSON.parse(data.join("\n")) });
      } catch {
        /* ignore malformed frame */
      }
    }
  }
}
