import { useState } from "react";
import type { ToolTrace as Trace } from "../api/types";

const LABELS: Record<string, string> = {
  search_restaurants: "Searched restaurants",
  get_menu: "Opened menu",
  add_to_cart: "Added to cart",
  update_cart_item: "Updated cart",
  view_cart: "Checked cart",
  clear_cart: "Cleared cart",
  preview_order: "Prepared order preview",
  place_order: "Placed order",
  track_order: "Tracked order",
  cancel_order: "Cancelled order",
  list_my_orders: "Looked up orders",
};

function summarize(t: Trace): string {
  const r = t.result as Record<string, any> | undefined; // eslint-disable-line @typescript-eslint/no-explicit-any
  if (!t.ok) return t.error ?? "";
  if (!r) return "";
  switch (t.name) {
    case "search_restaurants":
      return `${r.count} match${r.count === 1 ? "" : "es"} in ${r.city}`;
    case "get_menu":
      return `${r.restaurant?.name}: ${r.dishes?.length} dishes${r.hidden_unsafe_count ? `, ${r.hidden_unsafe_count} hidden (unsafe for you)` : ""}`;
    case "add_to_cart":
    case "update_cart_item":
    case "view_cart":
    case "clear_cart":
      return `${r.item_count} item(s) · ₹${r.total}`;
    case "preview_order":
      return `₹${r.total} · ETA ${r.eta_minutes} min`;
    case "place_order":
    case "track_order":
    case "cancel_order":
      return `${r.order_id} · ${r.status}`;
    default:
      return "";
  }
}

function argText(args: Record<string, unknown>) {
  const parts = Object.entries(args)
    .filter(([, v]) => v !== null && v !== undefined && !(Array.isArray(v) && !v.length))
    .map(([k, v]) => `${k}=${Array.isArray(v) ? `[${v.join(",")}]` : String(v)}`);
  return parts.join(" ");
}

export function ToolTrace({ tools }: { tools: Trace[] }) {
  const [open, setOpen] = useState<string | null>(null);
  if (!tools.length) return null;
  return (
    <div className="trace">
      {tools.map((t) => {
        const state = t.ok === undefined ? "running" : t.blocked ? "blocked" : t.ok ? "ok" : "error";
        return (
          <div key={t.id} className={`trace-row ${state}`}>
            <button className="trace-head" onClick={() => setOpen(open === t.id ? null : t.id)} title="Show tool call details">
              <span className="trace-dot" />
              <span className="trace-name">{LABELS[t.name] ?? t.name}</span>
              <code className="trace-fn">{t.name}</code>
              <span className="trace-sum">{state === "running" ? "…" : summarize(t)}</span>
            </button>
            {open === t.id && (
              <div className="trace-body">
                <div><b>args</b> <code>{argText(t.args) || "(none)"}</code></div>
                <pre>{JSON.stringify(t.ok ? t.result : { error: t.error }, null, 2)?.slice(0, 4000)}</pre>
              </div>
            )}
          </div>
        );
      })}
    </div>
  );
}
