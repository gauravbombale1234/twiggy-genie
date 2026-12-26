export type Diet = "veg" | "jain" | "eggetarian" | "nonveg";

export interface Profile {
  user_id: number;
  name: string;
  email: string;
  city: string;
  address_line: string;
  diet: Diet;
  allergens: string[];
  default_budget: number | null;
  usual_orders: { restaurant_id: string; restaurant_name: string; dish_id: string; dish_name: string; times_ordered: number }[];
}

export interface Dish {
  id: string;
  restaurant_id: string;
  name: string;
  veg_type: "veg" | "egg" | "nonveg";
  jain_friendly: boolean;
  spice_level: number;
  allergens: string[];
  price: number;
  prep_minutes: number;
  rating: number;
  eta_minutes: number | null;
  safe_for_you: boolean;
  unsafe_reasons: string[];
}

export interface Restaurant {
  id: string;
  name: string;
  city: string;
  cuisine: string;
  description: string;
  description_redacted: boolean;
  rating: number;
  price_band: number;
  open_hours: string;
  is_open: boolean;
  distance_km: number;
  eta_minutes: number;
  min_price: number | null;
  matching_dishes: Dish[];
}

export interface SearchResult {
  city: string;
  count: number;
  restaurants: Restaurant[];
  note: string | null;
  user_constraints: { diet: Diet; avoid_allergens: string[] };
}

export interface MenuResult {
  restaurant: Restaurant;
  dishes: Dish[];
  hidden_unsafe_count: number;
}

export interface CartLine {
  dish_id: string;
  name: string;
  unit_price: number;
  quantity: number;
  line_total: number;
  veg_type: string;
  spice_level: number;
  allergens: string[];
}

export interface Cart {
  restaurant_id: string | null;
  restaurant_name: string | null;
  items: CartLine[];
  item_count: number;
  subtotal: number;
  delivery_fee: number;
  total: number;
  eta_minutes: number | null;
  version: number;
  warnings: string[];
}

export interface Preview {
  confirmation_id: string;
  expires_at: string;
  restaurant_name: string;
  items: CartLine[];
  total: number;
  eta_minutes: number;
  delivery_address: string;
  requires_high_value_ack: boolean;
  over_default_budget: boolean;
  warnings: string[];
}

export type OrderStatus = "PLACED" | "ACCEPTED" | "PREPARING" | "OUT_FOR_DELIVERY" | "DELIVERED" | "CANCELLED";

export interface Order {
  order_id: string;
  status: OrderStatus;
  restaurant_id: string;
  restaurant_name: string;
  items: CartLine[];
  subtotal: number;
  delivery_fee: number;
  total: number;
  eta_minutes: number;
  minutes_remaining: number | null;
  delivery_address: string;
  placed_at: string;
  status_history: { status: OrderStatus; at: string }[];
  cancellable: boolean;
  cancel_reason: string | null;
}

export interface ToolTrace {
  id: string;
  name: string;
  args: Record<string, unknown>;
  ok?: boolean;
  blocked?: boolean;
  result?: unknown;
  error?: string;
}

export interface ChatMessage {
  role: "user" | "assistant" | "system";
  text: string;
  tools?: ToolTrace[];
  preview?: Preview;
  order?: Order;
  usage?: TurnUsage;
  streaming?: boolean;
}

export interface TurnUsage {
  tool_calls: number;
  steps: number;
  input_tokens: number;
  output_tokens: number;
  latency_ms: number;
  cost_usd: number;
  model: string;
}
