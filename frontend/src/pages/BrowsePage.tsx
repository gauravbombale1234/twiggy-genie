import { useEffect, useState } from "react";
import { ApiError, api } from "../api/client";
import type { MenuResult, SearchResult } from "../api/types";
import { CartPanel } from "../components/CartPanel";
import { Spice, VegMark } from "../components/VegMark";
import { useApp } from "../hooks/useAppState";

const CUISINES = ["", "South Indian", "North Indian", "Chinese", "Biryani", "Street Food", "Healthy", "Seafood", "Desserts"];

export function BrowsePage() {
  const { setCart } = useApp();
  const [f, setF] = useState({ q: "", cuisine: "", max_price: "", max_eta_minutes: "", min_rating: "", sort_by: "relevance" });
  const [res, setRes] = useState<SearchResult | null>(null);
  const [menu, setMenu] = useState<MenuResult | null>(null);
  const [toast, setToast] = useState<string | null>(null);

  const search = async () => {
    setRes(await api.search({ ...f, limit: 20 }));
  };
  useEffect(() => {
    void search();
  }, []); // eslint-disable-line react-hooks/exhaustive-deps

  const add = async (dishId: string, replace = false) => {
    try {
      setCart(await api.addToCart(dishId, 1, replace));
      setToast("Added to cart");
    } catch (e) {
      if (e instanceof ApiError && e.code === "CART_HAS_OTHER_RESTAURANT") {
        if (confirm(`${e.message}\n\nStart a new cart?`)) return add(dishId, true);
        return;
      }
      setToast((e as Error).message);
    }
    setTimeout(() => setToast(null), 2500);
  };

  return (
    <div className="genie-layout">
      <section className="browse">
        <form className="filters card" onSubmit={(e) => { e.preventDefault(); void search(); }}>
          <input placeholder="Search dish, cuisine or restaurant" value={f.q} onChange={(e) => setF({ ...f, q: e.target.value })} />
          <select value={f.cuisine} onChange={(e) => setF({ ...f, cuisine: e.target.value })}>
            {CUISINES.map((c) => <option key={c} value={c}>{c || "All cuisines"}</option>)}
          </select>
          <input type="number" placeholder="Max ₹/dish" value={f.max_price} onChange={(e) => setF({ ...f, max_price: e.target.value })} />
          <input type="number" placeholder="Max ETA (min)" value={f.max_eta_minutes} onChange={(e) => setF({ ...f, max_eta_minutes: e.target.value })} />
          <select value={f.min_rating} onChange={(e) => setF({ ...f, min_rating: e.target.value })}>
            <option value="">Any rating</option><option value="4">4.0+</option><option value="4.5">4.5+</option>
          </select>
          <select value={f.sort_by} onChange={(e) => setF({ ...f, sort_by: e.target.value })}>
            <option value="relevance">Relevance</option><option value="rating">Rating</option><option value="eta">Fastest</option><option value="price">Cheapest</option>
          </select>
          <button className="btn primary">Search</button>
        </form>
        {res && (
          <div className="muted small">
            {res.count} restaurants in {res.city} · filtered for {res.user_constraints.diet}
            {res.user_constraints.avoid_allergens.length ? `, no ${res.user_constraints.avoid_allergens.join(", ")}` : ""}
            {res.note && <> · {res.note}</>}
          </div>
        )}
        <div className="grid">
          {res?.restaurants.map((r) => (
            <button key={r.id} className="rest-card" onClick={async () => setMenu(await api.menu(r.id))}>
              <div className="rest-top">
                <span className="rest-name">{r.name}</span>
                <span className="rating">★ {r.rating}</span>
              </div>
              <div className="muted small">{r.cuisine} · {r.distance_km} km · ~{r.eta_minutes} min · {"₹".repeat(r.price_band)}</div>
              <div className="small desc">{r.description}{r.description_redacted && <span className="flag" title="Instruction-like text was removed from this description"> 🛡 filtered</span>}</div>
              <div className="dish-preview">{r.matching_dishes.slice(0, 3).map((d) => <span key={d.id}>{d.name} ₹{d.price}</span>)}</div>
            </button>
          ))}
        </div>
      </section>

      {menu && (
        <div className="modal-back" onClick={() => setMenu(null)}>
          <div className="modal" onClick={(e) => e.stopPropagation()}>
            <div className="modal-head">
              <div>
                <h3>{menu.restaurant.name}</h3>
                <div className="muted small">{menu.restaurant.cuisine} · ★ {menu.restaurant.rating} · {menu.restaurant.open_hours} · {menu.restaurant.is_open ? "Open" : "Closed"}</div>
              </div>
              <button className="btn ghost small" onClick={() => setMenu(null)}>Close</button>
            </div>
            <ul className="menu-list">
              {menu.dishes.map((d) => (
                <li key={d.id} className={d.safe_for_you ? "" : "unsafe"}>
                  <VegMark type={d.veg_type} />
                  <div className="menu-info">
                    <div>{d.name} {d.jain_friendly && <span className="tag">Jain</span>}</div>
                    <div className="muted small">
                      ₹{d.price} · <Spice level={d.spice_level} /> · ~{d.eta_minutes} min · ★ {d.rating}
                      {d.allergens.length > 0 && <> · contains {d.allergens.join(", ")}</>}
                    </div>
                    {!d.safe_for_you && <div className="unsafe-why">Not for you: {d.unsafe_reasons.join("; ")}</div>}
                  </div>
                  <button className="btn small" disabled={!d.safe_for_you || !menu.restaurant.is_open} onClick={() => add(d.id)}>Add</button>
                </li>
              ))}
            </ul>
          </div>
        </div>
      )}
      {toast && <div className="toast">{toast}</div>}
      <CartPanel />
    </div>
  );
}
