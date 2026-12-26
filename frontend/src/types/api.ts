export type DietType = "veg" | "jain" | "eggetarian" | "nonveg";

export interface UserProfile {
  id: string;
  email: string | null;
  is_eval: boolean;
  diet: DietType;
  allergens: string[];
  city: string;
  default_budget: number | null;
  delivery_address: string | null;
  lat: number | null;
  lng: number | null;
}

export interface TokenResponse {
  access_token: string;
  token_type: string;
  user: UserProfile;
}

export interface RegisterPayload {
  email: string;
  password: string;
  city: string;
  diet: DietType;
  allergens: string[];
  default_budget?: number;
}

export interface LoginPayload {
  email: string;
  password: string;
}

export interface EvalTokenPayload {
  diet: DietType;
  allergens: string[];
  city: string;
  budget: number;
}

export interface ProfileUpdatePayload {
  diet?: DietType;
  allergens?: string[];
  city?: string;
  default_budget?: number;
  delivery_address?: string;
  lat?: number;
  lng?: number;
}

export interface RestaurantSearchParams {
  city?: string;
  q?: string;
  cuisine?: string;
  max_price?: number;
  min_rating?: number;
  max_eta_minutes?: number;
  open_only?: boolean;
  sort?: "rating" | "eta" | "price_band";
}

export interface RestaurantSummary {
  id: string;
  name: string;
  city: string;
  cuisine: string;
  description: string;
  rating: number;
  open_hours: string;
  is_open: boolean;
  price_band: number;
  estimated_eta_minutes: number | null;
  eta_is_approximate: boolean;
}

export interface DishItem {
  id: string;
  restaurant_id: string;
  name: string;
  veg_type: "veg" | "egg" | "nonveg" | string;
  jain_friendly: boolean;
  spice_level: number;
  allergens: string[];
  price: number;
  prep_minutes: number;
  rating: number;
  estimated_eta_minutes: number;
  eta_is_approximate: boolean;
}

export interface RestaurantMenuParams {
  max_spice?: number;
  max_price?: number;
}

export interface RestaurantMenuResponse {
  restaurant: RestaurantSummary;
  dishes: DishItem[];
}

export interface CartItemResponse {
  id: string;
  dish_id: string;
  dish_name: string;
  quantity: number;
  unit_price: number;
  line_total: number;
}

export interface CartResponse {
  id: string;
  restaurant_id: string | null;
  version: number;
  items: CartItemResponse[];
  subtotal: number;
}

export interface OrderPreviewItem {
  dish_id: string;
  dish_name: string;
  quantity: number;
  unit_price: string | number;
  line_total: string | number;
}

export interface OrderPreviewResponse {
  confirmation_id: string;
  restaurant_id: string;
  restaurant_name: string;
  items: OrderPreviewItem[];
  subtotal: string | number;
  total_amount: string | number;
  estimated_eta_minutes: number;
  eta_is_approximate: boolean;
  requires_extra_confirmation: boolean;
  expires_at: string;
}

export interface PlaceOrderPayload {
  confirmation_id: string;
  extra_confirmed: boolean;
}

export interface OrderItemResponse {
  id: string;
  dish_id: string;
  dish_name: string;
  quantity: number;
  unit_price: string | number;
}

export interface OrderResponse {
  id: string;
  restaurant_id: string;
  confirmation_id: string;
  status: string;
  total_amount: string | number;
  eta_minutes: number;
  items: OrderItemResponse[];
  created_at: string;
  updated_at: string;
}

export interface AgentChatRequest {
  message: string;
  session_id: string;
}

export interface AgentToolCallEvent {
  type: "tool_call";
  tool: string;
  arguments: Record<string, unknown>;
}

export interface AgentToolResultEvent {
  type: "tool_result";
  tool: string;
  result: Record<string, unknown>;
}

export interface AgentMetaEvent {
  type: "meta";
  reasoning_mode: string;
  model?: string | null;
}

export interface AgentAssistantMessageEvent {
  type: "assistant_message";
  reply: string;
  needs_clarification: boolean;
  reasoning_mode?: string;
  model?: string | null;
}

export interface AgentOrderStatusEvent {
  type: "order_status";
  order_id: string;
  status: string;
  eta_minutes?: number;
}

export type AgentStreamEvent =
  | AgentMetaEvent
  | AgentToolCallEvent
  | AgentToolResultEvent
  | AgentAssistantMessageEvent
  | AgentOrderStatusEvent;

export interface ChatTraceEntry {
  kind: "tool_call" | "tool_result";
  tool: string;
  payload: Record<string, unknown>;
  isError?: boolean;
}

export interface ChatMessage {
  id: string;
  role: "user" | "assistant";
  content: string;
  needsClarification?: boolean;
  trace?: ChatTraceEntry[];
  error?: string;
}

export interface AddressItem {
  id: string;
  label: string;
  address_line: string;
  city: string;
  lat: number | null;
  lng: number | null;
  is_default: boolean;
  created_at: string;
  updated_at: string;
}

export interface AddressCreatePayload {
  label: string;
  address_line: string;
  city: string;
  is_default?: boolean;
}

export type FavoriteItemType = "restaurant" | "dish";

export interface FavoriteItem {
  id: string;
  item_type: FavoriteItemType;
  item_id: string;
  name: string | null;
  created_at: string;
}
