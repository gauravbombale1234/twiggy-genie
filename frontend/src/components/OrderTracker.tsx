import { useState } from "react";
import { api } from "../api/client";
import type { Order, OrderStatus } from "../api/types";
import { useApp } from "../hooks/useAppState";

const STEPS: { key: OrderStatus; label: string }[] = [
  { key: "PLACED", label: "Placed" },
  { key: "ACCEPTED", label: "Accepted" },
  { key: "PREPARING", label: "Preparing" },
  { key: "OUT_FOR_DELIVERY", label: "On the way" },
  { key: "DELIVERED", label: "Delivered" },
];

export const STATUS_TEXT: Record<OrderStatus, string> = {
  PLACED: "Order placed",
  ACCEPTED: "Restaurant accepted your order",
  PREPARING: "Your food is being prepared",
  OUT_FOR_DELIVERY: "Out for delivery",
  DELIVERED: "Delivered. Enjoy your meal!",
  CANCELLED: "Order cancelled",
};

export function OrderTracker({ order, compact = false }: { order: Order; compact?: boolean }) {
  const { upsertOrder } = useApp();
  const [busy, setBusy] = useState(false);
  const idx = STEPS.findIndex((s) => s.key === order.status);
  const cancelled = order.status === "CANCELLED";

  return (
    <div className={`tracker ${compact ? "compact" : ""} ${cancelled ? "cancelled" : ""}`}>
      <div className="tracker-head">
        <div>
          <div className="tracker-title">{order.restaurant_name}</div>
          <div className="muted small">
            {order.order_id} · ₹{order.total}
            {!compact && ` · ${order.items.map((i) => `${i.name} ×${i.quantity}`).join(", ")}`}
          </div>
        </div>
        <span className={`status-pill s-${order.status.toLowerCase()}`}>{STATUS_TEXT[order.status]}</span>
      </div>
      {!cancelled && (
        <div className="steps">
          {STEPS.map((s, i) => (
            <div key={s.key} className={`step ${i <= idx ? "done" : ""} ${i === idx ? "current" : ""}`}>
              <span className="step-dot" />
              {!compact && <span className="step-label">{s.label}</span>}
            </div>
          ))}
        </div>
      )}
      <div className="tracker-foot">
        {order.minutes_remaining != null && !cancelled && order.status !== "DELIVERED" && (
          <span className="muted small">~{order.minutes_remaining} min left</span>
        )}
        {order.cancellable && (
          <button
            className="btn ghost small"
            disabled={busy}
            onClick={async () => {
              setBusy(true);
              try {
                upsertOrder(await api.cancelOrder(order.order_id));
              } finally {
                setBusy(false);
              }
            }}
          >
            Cancel order
          </button>
        )}
      </div>
    </div>
  );
}
