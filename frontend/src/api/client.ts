import type { Cart, MenuResult, Order, Preview, Profile, SearchResult } from "./types";

const BASE = (import.meta.env.VITE_API_BASE as string | undefined)?.replace(/\/$/, "") || "";
const TOKEN_KEY = "twiggy.token";

export const tokenStore = {
  get: () => localStorage.getItem(TOKEN_KEY),
  set: (t: string) => localStorage.setItem(TOKEN_KEY, t),
  clear: () => localStorage.removeItem(TOKEN_KEY),
};

export class ApiError extends Error {
  constructor(public status: number, public code: string, message: string) {
    super(message);
  }
}

export function apiUrl(path: string) {
  return `${BASE}${path}`;
}

export function authHeaders(): Record<string, string> {
  const t = tokenStore.get();
  return t ? { Authorization: `Bearer ${t}` } : {};
}

async function request<T>(method: string, path: string, body?: unknown): Promise<T> {
  const res = await fetch(apiUrl(path), {
    method,
    headers: { "Content-Type": "application/json", ...authHeaders() },
    body: body === undefined ? undefined : JSON.stringify(body),
  });
  if (res.status === 204) return undefined as T;
  const data = await res.json().catch(() => ({}));
  if (!res.ok) {
    const err = data?.error ?? {};
    const msg = Array.isArray(data?.detail) ? data.detail.map((d: { msg: string }) => d.msg).join("; ") : err.message;
    throw new ApiError(res.status, err.code ?? "ERROR", msg ?? `Request failed (${res.status})`);
  }
  return data as T;
}

export const api = {
  signup: (body: Record<string, unknown>) => request<{ token: string }>("POST", "/api/auth/signup", body),
  login: (email: string, password: string) => request<{ token: string }>("POST", "/api/auth/login", { email, password }),
  logout: () => request<void>("POST", "/api/auth/logout"),
  me: () => request<Profile>("GET", "/api/me"),
  updateMe: (body: Partial<Profile> & { lat?: number; lng?: number }) => request<Profile>("PUT", "/api/me", body),
  mcpToken: () => request<{ token: string }>("POST", "/api/me/mcp-token"),

  search: (params: Record<string, string | number | boolean | undefined>) => {
    const qs = new URLSearchParams();
    Object.entries(params).forEach(([k, v]) => v !== undefined && v !== "" && v !== false && qs.set(k, String(v)));
    return request<SearchResult>("GET", `/api/restaurants?${qs}`);
  },
  menu: (id: string) => request<MenuResult>("GET", `/api/restaurants/${id}/menu`),

  cart: () => request<Cart>("GET", "/api/cart"),
  addToCart: (dish_id: string, quantity = 1, replace_cart = false) =>
    request<Cart>("POST", "/api/cart/items", { dish_id, quantity, replace_cart }),
  updateItem: (dish_id: string, quantity: number) => request<Cart>("PATCH", `/api/cart/items/${dish_id}`, { quantity }),
  clearCart: () => request<Cart>("DELETE", "/api/cart"),
  preview: () => request<Preview>("POST", "/api/orders/preview"),
  placeOrder: (confirmation_id: string, acknowledge_high_value = false) =>
    request<Order>("POST", "/api/orders", { confirmation_id, acknowledge_high_value }),
  orders: () => request<{ orders: Order[] }>("GET", "/api/orders"),
  cancelOrder: (id: string) => request<Order>("POST", `/api/orders/${id}/cancel`, { reason: "Cancelled from app" }),

  newChat: () => request<{ session_id: string }>("POST", "/api/chat/sessions"),
  getChat: (sid: string) => request<{ session_id: string; messages: { role: "user" | "assistant"; text: string; tools?: unknown[] }[] }>("GET", `/api/chat/sessions/${sid}`),
};
