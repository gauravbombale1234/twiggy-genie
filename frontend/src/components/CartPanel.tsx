import { useState } from "react";
import { api } from "../api/client";
import { useApp } from "../hooks/useAppState";
import { OrderTracker } from "./OrderTracker";
import { VegMark } from "./VegMark";

/** Live cart: updates from Genie's tool calls, manual edits, and external MCP clients (via SSE). */
export function CartPanel({ onAsk }: { onAsk?: (text: string) => void }) {
  const { cart, setCart, orders } = useApp();
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState<string | null>(null);
  const active = orders.filter((o) => !["DELIVERED", "CANCELLED"].includes(o.status)).slice(0, 2);

  const change = async (dish: string, qty: number) => {
    setBusy(true);
    setErr(null);
    try {
      setCart(await api.updateItem(dish, qty));
    } catch (e) {
      setErr((e as Error).message);
    } finally {
      setBusy(false);
    }
  };

  return (
    <aside className="cart-panel">
      <div className="panel-title">
        <span>Your cart</span>
        {cart && cart.version > 0 && <span className="muted small">v{cart.version}</span>}
      </div>
      {!cart || !cart.items.length ? (
        <div className="empty">
          <div className="empty-icon">🛒</div>
          <p>Your cart is empty.</p>
          <p className="muted small">Ask Genie for something tasty, or browse restaurants.</p>
        </div>
      ) : (
        <>
          <div className="cart-rest">{cart.restaurant_name}</div>
          <ul className="cart-lines">
            {cart.items.map((i) => (
              <li key={i.dish_id}>
                <VegMark type={i.veg_type} />
                <div className="cl-name">
                  {i.name}
                  <span className="muted small"> · ₹{i.unit_price}</span>
                </div>
                <div className="qty">
                  <button disabled={busy} onClick={() => change(i.dish_id, i.quantity - 1)} aria-label="Decrease">−</button>
                  <span>{i.quantity}</span>
                  <button disabled={busy} onClick={() => change(i.dish_id, i.quantity + 1)} aria-label="Increase">+</button>
                </div>
                <div className="cl-total">₹{i.line_total}</div>
              </li>
            ))}
          </ul>
          <div className="cart-sum">
            <div><span>Subtotal</span><span>₹{cart.subtotal}</span></div>
            <div><span>Delivery</span><span>{cart.delivery_fee ? `₹${cart.delivery_fee}` : "Free"}</span></div>
            <div className="grand"><span>Total</span><span>₹{cart.total}</span></div>
            {cart.eta_minutes != null && <div className="muted small">Arrives in ~{cart.eta_minutes} min</div>}
          </div>
          {cart.warnings.map((w) => <div key={w} className="warn">{w}</div>)}
          {err && <div className="warn">{err}</div>}
          <div className="cart-actions">
            {onAsk && <button className="btn primary" onClick={() => onAsk("Please preview my cart so I can confirm the order.")}>Checkout with Genie</button>}
            <button className="btn ghost" disabled={busy} onClick={async () => setCart(await api.clearCart())}>Clear</button>
          </div>
        </>
      )}
      {active.length > 0 && (
        <div className="active-orders">
          <div className="panel-title"><span>Live orders</span></div>
          {active.map((o) => <OrderTracker key={o.order_id} order={o} compact />)}
        </div>
      )}
    </aside>
  );
}
