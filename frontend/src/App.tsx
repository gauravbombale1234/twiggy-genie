import { useEffect, useState } from "react";
import { useApp } from "./hooks/useAppState";
import { AuthPage } from "./pages/AuthPage";
import { BrowsePage } from "./pages/BrowsePage";
import { ConnectPage } from "./pages/ConnectPage";
import { GeniePage } from "./pages/GeniePage";
import { OrdersPage } from "./pages/OrdersPage";
import { ProfilePage } from "./pages/ProfilePage";

type Route = "genie" | "browse" | "orders" | "profile" | "connect";
const ROUTES: { key: Route; label: string }[] = [
  { key: "genie", label: "✨ Genie" },
  { key: "browse", label: "Browse" },
  { key: "orders", label: "Orders" },
  { key: "profile", label: "Profile" },
  { key: "connect", label: "Connect AI" },
];

function useHashRoute(): [Route, (r: Route) => void] {
  const read = () => (window.location.hash.replace("#/", "") as Route) || "genie";
  const [route, setRoute] = useState<Route>(read());
  useEffect(() => {
    const on = () => setRoute(read());
    window.addEventListener("hashchange", on);
    return () => window.removeEventListener("hashchange", on);
  }, []);
  return [route, (r) => (window.location.hash = `#/${r}`)];
}

export default function App() {
  const { token, profile, cart, orders, live, logout } = useApp();
  const [route, go] = useHashRoute();
  if (!token) return <AuthPage />;
  const activeOrders = orders.filter((o) => !["DELIVERED", "CANCELLED"].includes(o.status)).length;

  return (
    <div className="app">
      <header className="topbar">
        <div className="brand" onClick={() => go("genie")}><span className="logo">🌿</span> Twiggy <b>Genie</b></div>
        <nav>
          {ROUTES.map((r) => (
            <button key={r.key} className={route === r.key ? "active" : ""} onClick={() => go(r.key)}>
              {r.label}
              {r.key === "orders" && activeOrders > 0 && <span className="badge">{activeOrders}</span>}
            </button>
          ))}
        </nav>
        <div className="topbar-right">
          <span className={`live-dot ${live ? "on" : ""}`} title={live ? "Live updates connected" : "Connecting…"} />
          {cart && cart.item_count > 0 && <span className="cart-pill">🛒 {cart.item_count} · ₹{cart.total}</span>}
          <span className="muted small">{profile?.name}</span>
          <button className="btn ghost small" onClick={logout}>Log out</button>
        </div>
      </header>
      <main>
        {route === "genie" && <GeniePage />}
        {route === "browse" && <BrowsePage />}
        {route === "orders" && <OrdersPage />}
        {route === "profile" && <ProfilePage />}
        {route === "connect" && <ConnectPage />}
      </main>
    </div>
  );
}
