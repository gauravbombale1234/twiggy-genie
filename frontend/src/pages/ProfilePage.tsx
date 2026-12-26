import { useEffect, useState } from "react";
import { api } from "../api/client";
import type { Diet } from "../api/types";
import { useApp } from "../hooks/useAppState";

export const CITIES = ["Bengaluru", "Mumbai", "Delhi", "Hyderabad", "Chennai", "Pune"];
export const ALLERGENS = ["dairy", "gluten", "soy", "peanut", "tree_nut", "egg", "shellfish"];
const DIETS: { v: Diet; label: string }[] = [
  { v: "veg", label: "Vegetarian" },
  { v: "jain", label: "Jain" },
  { v: "eggetarian", label: "Eggetarian" },
  { v: "nonveg", label: "Non-veg" },
];

export interface ProfileDraft {
  name: string;
  city: string;
  address_line: string;
  diet: Diet;
  allergens: string[];
  default_budget: number | null;
}

export function ProfileFields({ draft, onChange }: { draft: ProfileDraft; onChange: (d: ProfileDraft) => void }) {
  const set = <K extends keyof ProfileDraft>(k: K, v: ProfileDraft[K]) => onChange({ ...draft, [k]: v });
  return (
    <div className="profile-fields">
      <label>Name<input value={draft.name} onChange={(e) => set("name", e.target.value)} /></label>
      <div className="two">
        <label>City
          <select value={draft.city} onChange={(e) => set("city", e.target.value)}>
            {CITIES.map((c) => <option key={c}>{c}</option>)}
          </select>
        </label>
        <label>Default budget (₹)
          <input type="number" min={0} max={100000} value={draft.default_budget ?? ""} onChange={(e) => set("default_budget", e.target.value ? Number(e.target.value) : null)} />
        </label>
      </div>
      <label>Delivery address<input value={draft.address_line} placeholder="Flat, street, area" onChange={(e) => set("address_line", e.target.value)} /></label>
      <fieldset>
        <legend>Diet</legend>
        <div className="seg">
          {DIETS.map((d) => (
            <button type="button" key={d.v} className={draft.diet === d.v ? "active" : ""} onClick={() => set("diet", d.v)}>{d.label}</button>
          ))}
        </div>
      </fieldset>
      <fieldset>
        <legend>Allergens (never ordered for you)</legend>
        <div className="chips">
          {ALLERGENS.map((a) => {
            const on = draft.allergens.includes(a);
            return (
              <button type="button" key={a} className={`chip ${on ? "on" : ""}`}
                onClick={() => set("allergens", on ? draft.allergens.filter((x) => x !== a) : [...draft.allergens, a])}>
                {on ? "✕ " : "+ "}{a.replace("_", " ")}
              </button>
            );
          })}
        </div>
      </fieldset>
    </div>
  );
}

export function ProfilePage() {
  const { profile, setProfile } = useApp();
  const [draft, setDraft] = useState<ProfileDraft | null>(null);
  const [msg, setMsg] = useState<string | null>(null);

  useEffect(() => {
    if (profile) setDraft({ name: profile.name, city: profile.city, address_line: profile.address_line, diet: profile.diet, allergens: profile.allergens, default_budget: profile.default_budget });
  }, [profile]);

  if (!draft) return <div className="page">Loading…</div>;
  return (
    <div className="page narrow">
      <h2>Your profile</h2>
      <p className="muted">Genie and every connected AI assistant use this. Diet and allergens are enforced by the server, so an AI can't order around them.</p>
      <form className="card" onSubmit={async (e) => {
        e.preventDefault();
        setMsg(null);
        try {
          setProfile(await api.updateMe(draft));
          setMsg("Saved ✓");
        } catch (err) {
          setMsg((err as Error).message);
        }
      }}>
        <ProfileFields draft={draft} onChange={setDraft} />
        <div className="row">
          <button className="btn primary">Save profile</button>
          {msg && <span className="muted">{msg}</span>}
        </div>
      </form>
      {profile && profile.usual_orders.length > 0 && (
        <div className="card">
          <h3>Your usuals</h3>
          <ul className="plain">
            {profile.usual_orders.map((u) => <li key={u.dish_id}>{u.dish_name} · {u.restaurant_name} <span className="muted">×{u.times_ordered}</span></li>)}
          </ul>
        </div>
      )}
    </div>
  );
}
