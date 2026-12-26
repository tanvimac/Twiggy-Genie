import type {
  AddressCreatePayload,
  AddressItem,
  AgentChatRequest,
  AgentStreamEvent,
  CartResponse,
  EvalTokenPayload,
  FavoriteItem,
  FavoriteItemType,
  LoginPayload,
  OrderPreviewResponse,
  OrderResponse,
  PlaceOrderPayload,
  ProfileUpdatePayload,
  RegisterPayload,
  RestaurantMenuParams,
  RestaurantMenuResponse,
  RestaurantSearchParams,
  RestaurantSummary,
  TokenResponse,
  UserProfile,
} from "../types/api";

export const API_BASE_URL = (
  (import.meta.env.VITE_API_BASE_URL as string | undefined) ?? ""
).replace(/\/+$/, "");

function apiUrl(path: string): string {
  return `${API_BASE_URL}${path}`;
}

export class ApiError extends Error {
  status: number;
  constructor(status: number, message: string) {
    super(message);
    this.status = status;
  }
}

async function request<T>(
  path: string,
  options: RequestInit = {},
  token?: string | null,
): Promise<T> {
  const headers = new Headers(options.headers);
  if (!headers.has("Content-Type") && options.body) {
    headers.set("Content-Type", "application/json");
  }
  if (token) {
    headers.set("Authorization", `Bearer ${token}`);
  }

  let response: Response;
  try {
    response = await fetch(apiUrl(path), { ...options, headers });
  } catch {
    throw new ApiError(0, "Network error: unable to reach the server.");
  }

  if (!response.ok) {
    let detail = `Request failed (${response.status})`;
    try {
      const data = await response.json();
      if (typeof data?.detail === "string") {
        detail = data.detail;
      }
    } catch {
      // ignore non-JSON error body
    }
    throw new ApiError(response.status, detail);
  }

  if (response.status === 204) {
    return undefined as T;
  }

  return (await response.json()) as T;
}

export const apiClient = {
  register: (payload: RegisterPayload) =>
    request<TokenResponse>("/api/auth/register", {
      method: "POST",
      body: JSON.stringify(payload),
    }),

  login: (payload: LoginPayload) =>
    request<TokenResponse>("/api/auth/login", {
      method: "POST",
      body: JSON.stringify(payload),
    }),

  evalToken: (payload: EvalTokenPayload) =>
    request<{ token: string }>("/api/eval/token", {
      method: "POST",
      body: JSON.stringify(payload),
    }),

  getProfile: (token: string) => request<UserProfile>("/api/profile", {}, token),

  updateProfile: (token: string, payload: ProfileUpdatePayload) =>
    request<UserProfile>(
      "/api/profile",
      {
        method: "PATCH",
        body: JSON.stringify(payload),
      },
      token,
    ),

  listRestaurants: (token: string, params: RestaurantSearchParams = {}) => {
    const query = new URLSearchParams();
    if (params.city) query.set("city", params.city);
    if (params.q) query.set("q", params.q);
    if (params.cuisine) query.set("cuisine", params.cuisine);
    if (params.max_price !== undefined) query.set("max_price", String(params.max_price));
    if (params.min_rating !== undefined) query.set("min_rating", String(params.min_rating));
    if (params.max_eta_minutes !== undefined)
      query.set("max_eta_minutes", String(params.max_eta_minutes));
    if (params.open_only) query.set("open_only", "true");
    if (params.sort) query.set("sort", params.sort);
    const qs = query.toString();
    return request<RestaurantSummary[]>(`/api/restaurants${qs ? `?${qs}` : ""}`, {}, token);
  },

  getRestaurantMenu: (
    token: string,
    restaurantId: string,
    params: RestaurantMenuParams = {},
  ) => {
    const query = new URLSearchParams();
    if (params.max_spice !== undefined) query.set("max_spice", String(params.max_spice));
    if (params.max_price !== undefined) query.set("max_price", String(params.max_price));
    const qs = query.toString();
    return request<RestaurantMenuResponse>(
      `/api/restaurants/${encodeURIComponent(restaurantId)}/menu${qs ? `?${qs}` : ""}`,
      {},
      token,
    );
  },

  getCart: (token: string) => request<CartResponse>("/api/cart", {}, token),

  addCartItem: (token: string, dish_id: string, quantity = 1) =>
    request<CartResponse>(
      "/api/cart/items",
      {
        method: "POST",
        body: JSON.stringify({ dish_id, quantity }),
      },
      token,
    ),

  updateCartItem: (token: string, itemId: string, quantity: number) =>
    request<CartResponse>(
      `/api/cart/items/${encodeURIComponent(itemId)}`,
      {
        method: "PATCH",
        body: JSON.stringify({ quantity }),
      },
      token,
    ),

  removeCartItem: (token: string, itemId: string) =>
    request<CartResponse>(
      `/api/cart/items/${encodeURIComponent(itemId)}`,
      {
        method: "DELETE",
      },
      token,
    ),

  clearCart: (token: string) =>
    request<CartResponse>(
      "/api/cart",
      {
        method: "DELETE",
      },
      token,
    ),

  previewOrder: (token: string) =>
    request<OrderPreviewResponse>(
      "/api/orders/preview",
      {
        method: "POST",
      },
      token,
    ),

  placeOrder: (token: string, payload: PlaceOrderPayload) =>
    request<OrderResponse>(
      "/api/orders",
      {
        method: "POST",
        body: JSON.stringify(payload),
      },
      token,
    ),

  listOrders: (token: string) => request<OrderResponse[]>("/api/orders", {}, token),

  getOrder: (token: string, orderId: string) =>
    request<OrderResponse>(`/api/orders/${encodeURIComponent(orderId)}`, {}, token),

  listAddresses: (token: string) => request<AddressItem[]>("/api/addresses", {}, token),

  createAddress: (token: string, payload: AddressCreatePayload) =>
    request<AddressItem>(
      "/api/addresses",
      { method: "POST", body: JSON.stringify(payload) },
      token,
    ),

  setDefaultAddress: (token: string, addressId: string) =>
    request<AddressItem>(
      `/api/addresses/${encodeURIComponent(addressId)}/default`,
      { method: "POST" },
      token,
    ),

  deleteAddress: (token: string, addressId: string) =>
    request<void>(`/api/addresses/${encodeURIComponent(addressId)}`, { method: "DELETE" }, token),

  listFavorites: (token: string) => request<FavoriteItem[]>("/api/favorites", {}, token),

  addFavorite: (token: string, item_type: FavoriteItemType, item_id: string) =>
    request<FavoriteItem>(
      "/api/favorites",
      { method: "POST", body: JSON.stringify({ item_type, item_id }) },
      token,
    ),

  removeFavorite: (token: string, item_type: FavoriteItemType, item_id: string) =>
    request<void>(
      `/api/favorites/${encodeURIComponent(item_type)}/${encodeURIComponent(item_id)}`,
      { method: "DELETE" },
      token,
    ),

  cancelOrder: (token: string, orderId: string) =>
    request<OrderResponse>(
      `/api/orders/${encodeURIComponent(orderId)}/cancel`,
      {
        method: "POST",
      },
      token,
    ),

  streamAgentChat: async (
    token: string,
    payload: AgentChatRequest,
    onEvent: (event: AgentStreamEvent) => void,
    signal?: AbortSignal,
  ): Promise<void> => {
    let response: Response;
    try {
      response = await fetch(apiUrl("/api/agent/chat/stream"), {
        method: "POST",
        headers: {
          "Content-Type": "application/json",
          Authorization: `Bearer ${token}`,
          Accept: "text/event-stream",
        },
        body: JSON.stringify(payload),
        signal,
      });
    } catch (err) {
      if (err instanceof DOMException && err.name === "AbortError") {
        return;
      }
      throw new ApiError(0, "Network error: unable to reach Genie chat stream.");
    }

    if (!response.ok) {
      let detail = `Stream request failed (${response.status})`;
      try {
        const data = await response.json();
        if (typeof data?.detail === "string") detail = data.detail;
      } catch {
        // ignore non-JSON body
      }
      throw new ApiError(response.status, detail);
    }

    if (!response.body) {
      throw new ApiError(500, "Streaming response body is unavailable.");
    }

    const reader = response.body.getReader();
    const decoder = new TextDecoder();
    let buffer = "";

    const processChunkText = (chunkText: string) => {
      buffer += chunkText.replace(/\r\n/g, "\n");
      const blocks = buffer.split("\n\n");
      buffer = blocks.pop() ?? "";

      for (const block of blocks) {
        const dataLines = block
          .split("\n")
          .filter((line) => line.startsWith("data:"))
          .map((line) => line.slice(5).trim());
        if (dataLines.length === 0) continue;

        const rawJson = dataLines.join("\n");
        try {
          const parsed = JSON.parse(rawJson) as Record<string, unknown>;
          if (
            parsed.type === "tool_call" &&
            typeof parsed.tool === "string" &&
            typeof parsed.arguments === "object" &&
            parsed.arguments !== null
          ) {
            onEvent({
              type: "tool_call",
              tool: parsed.tool,
              arguments: parsed.arguments as Record<string, unknown>,
            });
          } else if (
            parsed.type === "tool_result" &&
            typeof parsed.tool === "string" &&
            typeof parsed.result === "object" &&
            parsed.result !== null
          ) {
            onEvent({
              type: "tool_result",
              tool: parsed.tool,
              result: parsed.result as Record<string, unknown>,
            });
          } else if (
            parsed.type === "assistant_message" &&
            typeof parsed.reply === "string" &&
            typeof parsed.needs_clarification === "boolean"
          ) {
            onEvent({
              type: "assistant_message",
              reply: parsed.reply,
              needs_clarification: parsed.needs_clarification,
            });
          }
        } catch {
          // Safely ignore malformed SSE JSON blocks without crashing the stream
        }
      }
    };

    try {
      while (true) {
        const { done, value } = await reader.read();
        if (done) break;
        processChunkText(decoder.decode(value, { stream: true }));
      }
      const trailing = decoder.decode();
      if (trailing) {
        processChunkText(trailing + "\n\n");
      } else if (buffer.trim()) {
        processChunkText("\n\n");
      }
    } catch (err) {
      if (err instanceof DOMException && err.name === "AbortError") {
        return;
      }
      throw new ApiError(0, "Connection interrupted while streaming Genie response.");
    } finally {
      reader.releaseLock();
    }
  },
};
