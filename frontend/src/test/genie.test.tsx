import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";
import App from "../App";

const mockUser = {
  id: "u1",
  email: "alice@example.com",
  is_eval: false,
  diet: "veg",
  allergens: ["peanut"],
  city: "Bengaluru",
  default_budget: 5000,
  delivery_address: null,
  lat: null,
  lng: null,
};

const emptyCart = {
  id: "c1",
  restaurant_id: null,
  version: 1,
  items: [],
  subtotal: 0,
};

function makeSseStream(chunks: string[]): ReadableStream<Uint8Array> {
  const encoder = new TextEncoder();
  let index = 0;
  return new ReadableStream<Uint8Array>({
    pull(controller) {
      if (index < chunks.length) {
        controller.enqueue(encoder.encode(chunks[index]));
        index += 1;
      } else {
        controller.close();
      }
    },
  });
}

describe("Subphase 6C Genie SSE Chat, Tool Trace & Order Tracking", () => {
  beforeEach(() => {
    sessionStorage.clear();
    sessionStorage.setItem("twiggy_genie_jwt", "secret-jwt-value");
    vi.restoreAllMocks();
  });

  it("parses split SSE chunks, ignores malformed events, displays tool trace without JWT, and syncs cart", async () => {
    let cartGetCount = 0;
    const streamChunks = [
      'data: {"type":"tool_call","tool":"add_to_cart",',
      '"arguments":{"dish_id":"D0001","quantity":1}}\n\n',
      "data: {not valid json}\n\n",
      'data: {"type":"tool_result","tool":"add_to_cart","result":{"subtotal":250,"items":[{"id":"i1","dish_id":"D0001","dish_name":"Jain Dosa","quantity":1,"unit_price":250,"line_total":250}]}}\n\n',
      'data: {"type":"assistant_message","reply":"Added 1x D0001 to your cart. Say preview when ready.","needs_clarification":false}\n\n',
    ];

    vi.spyOn(globalThis, "fetch").mockImplementation(async (input) => {
      const url = String(input);
      if (url === "/api/profile") return new Response(JSON.stringify(mockUser), { status: 200 });
      if (url.startsWith("/api/restaurants")) return new Response(JSON.stringify([]), { status: 200 });
      if (url === "/api/cart") {
        cartGetCount += 1;
        return new Response(JSON.stringify(emptyCart), { status: 200 });
      }
      if (url === "/api/agent/chat/stream") {
        return new Response(makeSseStream(streamChunks), {
          status: 200,
          headers: { "Content-Type": "text/event-stream" },
        });
      }
      return new Response(JSON.stringify({ detail: "Not found" }), { status: 404 });
    });

    render(<App />);
    await waitFor(() => expect(screen.getByLabelText("Message Genie")).toBeInTheDocument());

    fireEvent.change(screen.getByLabelText("Message Genie"), {
      target: { value: "add D0001" },
    });
    fireEvent.click(screen.getByRole("button", { name: /^Send$/i }));

    await waitFor(() => {
      expect(screen.getByText(/Added 1x D0001 to your cart/i)).toBeInTheDocument();
    });

    // Technical MCP trace is not exposed in normal user chat
    expect(screen.queryByRole("button", { name: /Show MCP trace/i })).not.toBeInTheDocument();
    expect(screen.queryByRole("button", { name: /Call: add_to_cart/i })).not.toBeInTheDocument();
    expect(screen.queryByRole("button", { name: /Result: add_to_cart/i })).not.toBeInTheDocument();

    // JWT never exposed anywhere in DOM
    expect(document.body.textContent).not.toContain("secret-jwt-value");

    // Cart refreshed after add_to_cart tool result
    expect(cartGetCount).toBeGreaterThanOrEqual(2);
  });

  it("tracks orders, refreshes status, and cancels PLACED orders via existing APIs", async () => {
    const orderPlaced = {
      id: "ord-123",
      restaurant_id: "R001",
      confirmation_id: "cid-1",
      status: "PLACED",
      total_amount: "250.00",
      eta_minutes: 25,
      items: [
        { id: "oi1", dish_id: "D0001", dish_name: "Jain Dosa", quantity: 1, unit_price: "250.00" },
      ],
      created_at: new Date().toISOString(),
      updated_at: new Date().toISOString(),
    };
    const orderCancelled = { ...orderPlaced, status: "CANCELLED" };

    vi.spyOn(globalThis, "fetch").mockImplementation(async (input, init) => {
      const url = String(input);
      const method = init?.method ?? "GET";
      if (url === "/api/profile") return new Response(JSON.stringify(mockUser), { status: 200 });
      if (url.startsWith("/api/restaurants")) return new Response(JSON.stringify([]), { status: 200 });
      if (url === "/api/cart") return new Response(JSON.stringify(emptyCart), { status: 200 });
      if (url === "/api/orders/ord-123" && method === "GET") {
        return new Response(JSON.stringify(orderPlaced), { status: 200 });
      }
      if (url === "/api/orders/ord-123/cancel" && method === "POST") {
        return new Response(JSON.stringify(orderCancelled), { status: 200 });
      }
      return new Response(JSON.stringify({ detail: "Not found" }), { status: 404 });
    });

    render(<App />);
    await waitFor(() => expect(screen.getByLabelText("Track order ID")).toBeInTheDocument());

    fireEvent.change(screen.getByLabelText("Track order ID"), {
      target: { value: "ord-123" },
    });
    fireEvent.click(screen.getByRole("button", { name: /^Track$/i }));

    await waitFor(() => {
      expect(screen.getAllByText(/Order ID: ord-123/i).length).toBeGreaterThanOrEqual(1);
      expect(screen.getByLabelText("Order lifecycle timeline")).toBeInTheDocument();
    });

    // Cancel PLACED order
    fireEvent.click(screen.getByRole("button", { name: /Cancel Order/i }));
    await waitFor(() => {
      expect(screen.getByText(/This order has been cancelled/i)).toBeInTheDocument();
    });
    expect(screen.queryByRole("button", { name: /Cancel Order/i })).not.toBeInTheDocument();
  });

  it("handles SSE connection errors safely without auto-retrying", async () => {
    let streamCalls = 0;
    vi.spyOn(globalThis, "fetch").mockImplementation(async (input) => {
      const url = String(input);
      if (url === "/api/profile") return new Response(JSON.stringify(mockUser), { status: 200 });
      if (url.startsWith("/api/restaurants")) return new Response(JSON.stringify([]), { status: 200 });
      if (url === "/api/cart") return new Response(JSON.stringify(emptyCart), { status: 200 });
      if (url === "/api/agent/chat/stream") {
        streamCalls += 1;
        throw new TypeError("Network down");
      }
      return new Response(JSON.stringify({ detail: "Not found" }), { status: 404 });
    });

    render(<App />);
    await waitFor(() => expect(screen.getByLabelText("Message Genie")).toBeInTheDocument());

    fireEvent.change(screen.getByLabelText("Message Genie"), { target: { value: "preview" } });
    fireEvent.click(screen.getByRole("button", { name: /^Send$/i }));

    await waitFor(() => {
      expect(screen.getByRole("alert")).toHaveTextContent(/Network error/i);
    });
    expect(streamCalls).toBe(1);
  });

  it("preserves order tracking when place_order completes via chat and never auto-confirms", async () => {
    let chatCalls = 0;
    vi.spyOn(globalThis, "fetch").mockImplementation(async (input) => {
      const url = String(input);
      if (url === "/api/profile") return new Response(JSON.stringify(mockUser), { status: 200 });
      if (url.startsWith("/api/restaurants")) return new Response(JSON.stringify([]), { status: 200 });
      if (url === "/api/cart") return new Response(JSON.stringify(emptyCart), { status: 200 });
      if (url === "/api/agent/chat/stream") {
        chatCalls += 1;
        return new Response(
          makeSseStream([
            'data: {"type":"tool_call","tool":"preview_order","arguments":{}}\n\n',
            'data: {"type":"tool_result","tool":"preview_order","result":{"confirmation_id":"c-1","total_amount":"250.00","requires_extra_confirmation":false}}\n\n',
            'data: {"type":"assistant_message","reply":"Reply yes to confirm and place this order.","needs_clarification":true}\n\n',
          ]),
          { status: 200, headers: { "Content-Type": "text/event-stream" } },
        );
      }
      return new Response(JSON.stringify({ detail: "Not found" }), { status: 404 });
    });

    render(<App />);
    await waitFor(() => expect(screen.getByLabelText("Message Genie")).toBeInTheDocument());

    fireEvent.change(screen.getByLabelText("Message Genie"), { target: { value: "preview" } });
    fireEvent.click(screen.getByRole("button", { name: /^Send$/i }));

    await waitFor(() => {
      expect(screen.getByText("Order Preview")).toBeInTheDocument();
    });
    expect(screen.queryByText(/Reply yes to confirm/i)).not.toBeInTheDocument();
    // Must NOT automatically send "yes"
    expect(chatCalls).toBe(1);
  });

  it("renders only restaurant cards matching GenieAgent recommendations", async () => {
    vi.spyOn(globalThis, "fetch").mockImplementation(async (input) => {
      const url = String(input);
      if (url === "/api/profile") return new Response(JSON.stringify(mockUser), { status: 200 });
      if (url.startsWith("/api/restaurants")) return new Response(JSON.stringify([]), { status: 200 });
      if (url === "/api/cart") return new Response(JSON.stringify(emptyCart), { status: 200 });
      if (url === "/api/agent/chat/stream") {
        return new Response(
          makeSseStream([
            'data: {"type":"tool_call","tool":"search_restaurants","arguments":{"diet":"veg"}}\n\n',
            'data: {"type":"tool_result","tool":"search_restaurants","result":{"restaurants":[{"id":"R1","name":"Coastal Catch","cuisine":"Seafood","rating":4.8,"estimated_eta_minutes":25,"price_band":2},{"id":"R2","name":"Wok Express","cuisine":"Chinese","rating":4.5,"estimated_eta_minutes":25,"price_band":2}]}}\n\n',
            'data: {"type":"tool_call","tool":"get_menu","arguments":{"restaurant_id":"R2"}}\n\n',
            'data: {"type":"tool_result","tool":"get_menu","result":{"restaurant":{"id":"R2","name":"Wok Express"},"dishes":[{"id":"D1","name":"Chilli Paneer","price":220}]}}\n\n',
            'data: {"type":"assistant_message","reply":"Here are matching options: Chilli Paneer at Wok Express (Veg, ₹220).","needs_clarification":true}\n\n',
          ]),
          { status: 200, headers: { "Content-Type": "text/event-stream" } },
        );
      }
      return new Response(JSON.stringify({ detail: "Not found" }), { status: 404 });
    });

    render(<App />);
    await waitFor(() => expect(screen.getByLabelText("Message Genie")).toBeInTheDocument());

    fireEvent.change(screen.getByLabelText("Message Genie"), {
      target: { value: "mujhe paneer chahiye" },
    });
    fireEvent.click(screen.getByRole("button", { name: /^Send$/i }));

    await waitFor(() => {
      expect(screen.getByText(/Chilli Paneer at Wok Express/i)).toBeInTheDocument();
    });
    expect(screen.getByText("Wok Express")).toBeInTheDocument();
    expect(screen.getByTitle("Restaurant rating")).toHaveTextContent(/Restaurant.*4\.5/);
    expect(screen.queryByText("Coastal Catch")).not.toBeInTheDocument();
  });

  it("displays full Order Preview card details and supports Edit Cart without auto-confirming", async () => {
    let chatCalls = 0;
    vi.spyOn(globalThis, "fetch").mockImplementation(async (input) => {
      const url = String(input);
      if (url === "/api/profile") return new Response(JSON.stringify(mockUser), { status: 200 });
      if (url.startsWith("/api/restaurants")) return new Response(JSON.stringify([]), { status: 200 });
      if (url === "/api/cart") return new Response(JSON.stringify(emptyCart), { status: 200 });
      if (url === "/api/agent/chat/stream") {
        chatCalls += 1;
        return new Response(
          makeSseStream([
            'data: {"type":"tool_call","tool":"preview_order","arguments":{}}\n\n',
            'data: {"type":"tool_result","tool":"preview_order","result":{"confirmation_id":"cid-99","restaurant_name":"Masala Point 100","items":[{"dish_id":"D1","dish_name":"Paneer Biryani","quantity":2,"unit_price":"280.00","line_total":"560.00"}],"subtotal":"560.00","total_amount":"560.00","estimated_eta_minutes":25,"requires_extra_confirmation":false}}\n\n',
            'data: {"type":"assistant_message","reply":"Please review your order preview below.","needs_clarification":true}\n\n',
          ]),
          { status: 200, headers: { "Content-Type": "text/event-stream" } },
        );
      }
      return new Response(JSON.stringify({ detail: "Not found" }), { status: 404 });
    });

    render(<App />);
    await waitFor(() => expect(screen.getByLabelText("Message Genie")).toBeInTheDocument());

    fireEvent.change(screen.getByLabelText("Message Genie"), { target: { value: "preview" } });
    fireEvent.click(screen.getByRole("button", { name: /^Send$/i }));

    await waitFor(() => {
      expect(screen.getByText("Masala Point 100")).toBeInTheDocument();
      expect(screen.getByText(/Paneer Biryani × 2/)).toBeInTheDocument();
      expect(screen.getAllByText("₹560.00").length).toBeGreaterThanOrEqual(1);
      expect(screen.getByText(/ETA: ~25 min/)).toBeInTheDocument();
    });
    expect(
      screen.queryByText(/Please review your order preview below/i),
    ).not.toBeInTheDocument();

    expect(screen.getByRole("button", { name: /Confirm & Place Order/i })).toBeInTheDocument();
    expect(chatCalls).toBe(1);

    // Clicking Confirm & Place Order sends "yes" once and disables duplicate clicks on that preview card
    const confirmBtn = screen.getByRole("button", { name: /Confirm & Place Order/i });
    fireEvent.click(confirmBtn);
    await waitFor(() => expect(chatCalls).toBe(2));
    expect(confirmBtn).toBeDisabled();

    // Clicking Edit Cart switches to Cart view
    fireEvent.click(screen.getAllByRole("button", { name: /Edit Cart/i })[0]);
    expect(screen.getByText(/Your cart is empty/i)).toBeInTheDocument();
  });
});
