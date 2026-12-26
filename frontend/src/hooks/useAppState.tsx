import { createContext, useCallback, useContext, useEffect, useRef, useState, type ReactNode } from "react";
import { api, tokenStore } from "../api/client";
import { streamSse } from "../api/sse";
import type { Cart, Order, Profile } from "../api/types";

type OrderListener = (o: Order) => void;

interface AppState {
  token: string | null;
  profile: Profile | null;
  cart: Cart | null;
  orders: Order[];
  live: boolean;
  setToken: (t: string | null) => void;
  setCart: (c: Cart) => void;
  setProfile: (p: Profile) => void;
  refresh: () => Promise<void>;
  upsertOrder: (o: Order) => void;
  onOrderUpdate: (fn: OrderListener) => () => void;
  logout: () => Promise<void>;
}

const Ctx = createContext<AppState | null>(null);

export function AppStateProvider({ children }: { children: ReactNode }) {
  const [token, setTokenState] = useState<string | null>(tokenStore.get());
  const [profile, setProfile] = useState<Profile | null>(null);
  const [cart, setCart] = useState<Cart | null>(null);
  const [orders, setOrders] = useState<Order[]>([]);
  const [live, setLive] = useState(false);
  const listeners = useRef(new Set<OrderListener>());

  const setToken = useCallback((t: string | null) => {
    if (t) tokenStore.set(t);
    else tokenStore.clear();
    setTokenState(t);
  }, []);

  const upsertOrder = useCallback((o: Order) => {
    setOrders((prev) => {
      const rest = prev.filter((p) => p.order_id !== o.order_id);
      return [o, ...rest].sort((a, b) => b.placed_at.localeCompare(a.placed_at));
    });
  }, []);

  const refresh = useCallback(async () => {
    if (!tokenStore.get()) return;
    try {
      const [p, c, o] = await Promise.all([api.me(), api.cart(), api.orders()]);
      setProfile(p);
      setCart(c);
      setOrders(o.orders);
    } catch (e) {
      if ((e as { status?: number }).status === 401) setToken(null);
    }
  }, [setToken]);

  useEffect(() => {
    if (token) void refresh();
    else {
      setProfile(null);
      setCart(null);
      setOrders([]);
    }
  }, [token, refresh]);

  // Live cart + order updates (G3). Reconnects with backoff.
  useEffect(() => {
    if (!token) return;
    const ctrl = new AbortController();
    let stopped = false;
    (async () => {
      let delay = 1000;
      while (!stopped) {
        try {
          await streamSse("/api/events", { signal: ctrl.signal }, (e) => {
            if (e.event === "ready") {
              setLive(true);
              delay = 1000;
            } else if (e.event === "cart") setCart(e.data as Cart);
            else if (e.event === "order") {
              upsertOrder(e.data as Order);
              listeners.current.forEach((fn) => fn(e.data as Order));
            }
          });
        } catch {
          /* network drop */
        }
        setLive(false);
        if (stopped) break;
        await new Promise((r) => setTimeout(r, delay));
        delay = Math.min(delay * 2, 15000);
      }
    })();
    return () => {
      stopped = true;
      ctrl.abort();
    };
  }, [token, upsertOrder]);

  const onOrderUpdate = useCallback((fn: OrderListener) => {
    listeners.current.add(fn);
    return () => listeners.current.delete(fn);
  }, []);

  const logout = useCallback(async () => {
    try {
      await api.logout();
    } catch {
      /* ignore */
    }
    localStorage.removeItem("twiggy.chat");
    setToken(null);
  }, [setToken]);

  return (
    <Ctx.Provider value={{ token, profile, cart, orders, live, setToken, setCart, setProfile, refresh, upsertOrder, onOrderUpdate, logout }}>
      {children}
    </Ctx.Provider>
  );
}

export function useApp(): AppState {
  const v = useContext(Ctx);
  if (!v) throw new Error("useApp outside provider");
  return v;
}
