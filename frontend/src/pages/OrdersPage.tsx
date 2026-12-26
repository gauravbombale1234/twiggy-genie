import { OrderTracker } from "../components/OrderTracker";
import { useApp } from "../hooks/useAppState";

export function OrdersPage() {
  const { orders, live } = useApp();
  return (
    <div className="page narrow">
      <h2>Your orders <span className={`live-dot ${live ? "on" : ""}`} title={live ? "Live updates on" : "Reconnecting"} /></h2>
      {!orders.length && <p className="muted">No orders yet. Ask Genie for something delicious.</p>}
      {orders.map((o) => <OrderTracker key={o.order_id} order={o} />)}
    </div>
  );
}
