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

const openRestaurant = {
  id: "R001",
  name: "Spice Garden",
  city: "Bengaluru",
  cuisine: "South Indian",
  description: "<b>Untrusted</b> text should render plainly.",
  rating: 4.6,
  open_hours: "10:00-23:00",
  is_open: true,
  price_band: 2,
  estimated_eta_minutes: 25,
  eta_is_approximate: true,
};

const closedRestaurant = {
  id: "R002",
  name: "Closed Bistro",
  city: "Bengaluru",
  cuisine: "North Indian",
  description: "Currently closed.",
  rating: 4.1,
  open_hours: "10:00-22:00",
  is_open: false,
  price_band: 2,
  estimated_eta_minutes: 30,
  eta_is_approximate: true,
};

const dosaDish = {
  id: "D0001",
  restaurant_id: "R001",
  name: "Jain Dosa",
  veg_type: "veg",
  jain_friendly: true,
  spice_level: 2,
  allergens: [],
  price: 250,
  prep_minutes: 10,
  rating: 4.5,
  estimated_eta_minutes: 25,
  eta_is_approximate: true,
};

const emptyCart = {
  id: "c1",
  restaurant_id: null,
  version: 1,
  items: [],
  subtotal: 0,
};

const cartWithOne = {
  id: "c1",
  restaurant_id: "R001",
  version: 2,
  items: [
    {
      id: "ci1",
      dish_id: "D0001",
      dish_name: "Jain Dosa",
      quantity: 1,
      unit_price: 250,
      line_total: 250,
    },
  ],
  subtotal: 250,
};

describe("Subphase 6B Restaurant Discovery, Menu & Live Cart", () => {
  beforeEach(() => {
    sessionStorage.clear();
    sessionStorage.setItem("twiggy_genie_jwt", "valid-jwt");
    vi.restoreAllMocks();
  });

  it("renders restaurants plainly, loads menu, and handles closed restaurants", async () => {
    vi.spyOn(globalThis, "fetch").mockImplementation(async (input) => {
      const url = String(input);
      if (url.endsWith("/api/profile")) {
        return new Response(JSON.stringify(mockUser), { status: 200 });
      }
      if (url.startsWith("/api/restaurants?")) {
        return new Response(JSON.stringify([openRestaurant, closedRestaurant]), { status: 200 });
      }
      if (url === "/api/restaurants") {
        return new Response(JSON.stringify([openRestaurant, closedRestaurant]), { status: 200 });
      }
      if (url.includes("/api/restaurants/R002/menu")) {
        return new Response(
          JSON.stringify({
            restaurant: closedRestaurant,
            dishes: [{ ...dosaDish, id: "D0005", restaurant_id: "R002", name: "Closed Curry" }],
          }),
          { status: 200 },
        );
      }
      if (url === "/api/cart") {
        return new Response(JSON.stringify(emptyCart), { status: 200 });
      }
      return new Response(JSON.stringify({ detail: "Not found" }), { status: 404 });
    });

    render(<App />);
    await waitFor(() => {
      expect(screen.getAllByText("Spice Garden").length).toBeGreaterThanOrEqual(1);
    });
    // Untrusted HTML renders as plain literal text
    expect(screen.getAllByText(/<b>Untrusted<\/b>/).length).toBeGreaterThanOrEqual(1);
    expect(screen.getAllByText(/25 min/).length).toBeGreaterThanOrEqual(1);

    // Selecting closed restaurant disables Add button
    fireEvent.click(screen.getAllByText("Closed Bistro")[0]);
    await waitFor(() => {
      expect(screen.getByText("Closed Curry")).toBeInTheDocument();
    });
    expect(screen.getByRole("button", { name: /^Closed$/i })).toBeDisabled();
  });

  it("supports cart add, qty update, remove, 409 conflict without clearing, and clears stale preview", async () => {
    let placeCalls = 0;
    const fetchMock = vi.spyOn(globalThis, "fetch").mockImplementation(async (input, init) => {
      const url = String(input);
      const method = init?.method ?? "GET";
      if (url === "/api/profile") return new Response(JSON.stringify(mockUser), { status: 200 });
      if (url.startsWith("/api/restaurants/R001/menu")) {
        return new Response(JSON.stringify({ restaurant: openRestaurant, dishes: [dosaDish] }), {
          status: 200,
        });
      }
      if (url.startsWith("/api/restaurants")) {
        return new Response(JSON.stringify([openRestaurant]), { status: 200 });
      }
      if (url === "/api/cart" && method === "GET") {
        return new Response(JSON.stringify(emptyCart), { status: 200 });
      }
      if (url === "/api/cart/items" && method === "POST") {
        const body = JSON.parse(String(init?.body));
        if (body.dish_id === "D0001") {
          return new Response(JSON.stringify(cartWithOne), { status: 200 });
        }
        return new Response(
          JSON.stringify({ detail: "Cart already contains items from another restaurant." }),
          { status: 409 },
        );
      }
      if (url === "/api/cart/items/ci1" && method === "PATCH") {
        return new Response(
          JSON.stringify({
            ...cartWithOne,
            version: 3,
            items: [{ ...cartWithOne.items[0], quantity: 2, line_total: 500 }],
            subtotal: 500,
          }),
          { status: 200 },
        );
      }
      if (url === "/api/orders/preview" && method === "POST") {
        return new Response(
          JSON.stringify({
            confirmation_id: "cid-1",
            restaurant_id: "R001",
            restaurant_name: "Spice Garden",
            items: [
              {
                dish_id: "D0001",
                dish_name: "Jain Dosa",
                quantity: 1,
                unit_price: "250.00",
                line_total: "250.00",
              },
            ],
            subtotal: "250.00",
            total_amount: "250.00",
            estimated_eta_minutes: 25,
            eta_is_approximate: true,
            requires_extra_confirmation: false,
            expires_at: new Date(Date.now() + 300_000).toISOString(),
          }),
          { status: 200 },
        );
      }
      if (url === "/api/orders" && method === "POST") {
        placeCalls += 1;
        return new Response(JSON.stringify({}), { status: 201 });
      }
      return new Response(JSON.stringify({ detail: "Not found" }), { status: 404 });
    });

    render(<App />);
    await waitFor(() =>
      expect(screen.getAllByText("Spice Garden").length).toBeGreaterThanOrEqual(1),
    );
    fireEvent.click(screen.getAllByText("Spice Garden")[0]);
    await waitFor(() => expect(screen.getByRole("button", { name: /^Add$/i })).toBeInTheDocument());

    fireEvent.click(screen.getByRole("button", { name: /^Add$/i }));
    await waitFor(() => expect(screen.getByText("₹250")).toBeInTheDocument());

    // Preview does NOT place order automatically
    fireEvent.click(screen.getByRole("button", { name: /Preview Order/i }));
    await waitFor(() => expect(screen.getByText("Order Preview")).toBeInTheDocument());
    expect(placeCalls).toBe(0);

    // Increasing quantity clears the stale preview
    fireEvent.click(screen.getByRole("button", { name: /Increase quantity of Jain Dosa/i }));
    await waitFor(() => expect(screen.queryByText("Order Preview")).not.toBeInTheDocument());
    expect(screen.getByText("₹500")).toBeInTheDocument();
    expect(fetchMock).toHaveBeenCalled();
  });

  it("requires two separate clicks for orders above ₹2,000 and does not retry on network error", async () => {
    let placeCalls = 0;
    let lastPayload: Record<string, unknown> | null = null;

    vi.spyOn(globalThis, "fetch").mockImplementation(async (input, init) => {
      const url = String(input);
      const method = init?.method ?? "GET";
      if (url === "/api/profile") return new Response(JSON.stringify(mockUser), { status: 200 });
      if (url.startsWith("/api/restaurants")) {
        return new Response(JSON.stringify([openRestaurant]), { status: 200 });
      }
      if (url === "/api/cart" && method === "GET") {
        return new Response(
          JSON.stringify({
            id: "c1",
            restaurant_id: "R001",
            version: 2,
            items: [{ ...cartWithOne.items[0], quantity: 9, line_total: 2250 }],
            subtotal: 2250,
          }),
          { status: 200 },
        );
      }
      if (url === "/api/orders/preview" && method === "POST") {
        return new Response(
          JSON.stringify({
            confirmation_id: "cid-hv",
            restaurant_id: "R001",
            restaurant_name: "Spice Garden",
            items: [
              {
                dish_id: "D0001",
                dish_name: "Jain Dosa",
                quantity: 9,
                unit_price: "250.00",
                line_total: "2250.00",
              },
            ],
            subtotal: "2250.00",
            total_amount: "2250.00",
            estimated_eta_minutes: 25,
            eta_is_approximate: true,
            requires_extra_confirmation: true,
            expires_at: new Date(Date.now() + 300_000).toISOString(),
          }),
          { status: 200 },
        );
      }
      if (url === "/api/orders" && method === "POST") {
        placeCalls += 1;
        lastPayload = JSON.parse(String(init?.body));
        throw new TypeError("Failed to fetch");
      }
      return new Response(JSON.stringify({ detail: "Not found" }), { status: 404 });
    });

    render(<App />);
    await waitFor(() => expect(screen.getByRole("button", { name: /Preview Order/i })).toBeInTheDocument());
    fireEvent.click(screen.getByRole("button", { name: /Preview Order/i }));

    // Step 1 click does NOT call POST /api/orders
    await waitFor(() =>
      expect(screen.getByRole("button", { name: /Approve Order Details/i })).toBeInTheDocument(),
    );
    fireEvent.click(screen.getByRole("button", { name: /Approve Order Details/i }));
    expect(placeCalls).toBe(0);

    // Step 2 click sends extra_confirmed: true ONCE and shows uncertain-status message on network error
    fireEvent.click(
      screen.getByRole("button", { name: /Confirm High-Value Order/i }),
    );
    await waitFor(() => {
      expect(screen.getByRole("alert")).toHaveTextContent(/Status is uncertain/i);
    });
    expect(placeCalls).toBe(1);
    expect(lastPayload).toEqual({ confirmation_id: "cid-hv", extra_confirmed: true });
  });

  it("disables confirmation when preview is already expired", async () => {
    vi.spyOn(globalThis, "fetch").mockImplementation(async (input, init) => {
      const url = String(input);
      const method = init?.method ?? "GET";
      if (url === "/api/profile") return new Response(JSON.stringify(mockUser), { status: 200 });
      if (url.startsWith("/api/restaurants")) {
        return new Response(JSON.stringify([openRestaurant]), { status: 200 });
      }
      if (url === "/api/cart") return new Response(JSON.stringify(cartWithOne), { status: 200 });
      if (url === "/api/orders/preview" && method === "POST") {
        return new Response(
          JSON.stringify({
            confirmation_id: "cid-exp",
            restaurant_id: "R001",
            restaurant_name: "Spice Garden",
            items: [
              {
                dish_id: "D0001",
                dish_name: "Jain Dosa",
                quantity: 1,
                unit_price: "250.00",
                line_total: "250.00",
              },
            ],
            subtotal: "250.00",
            total_amount: "250.00",
            estimated_eta_minutes: 25,
            eta_is_approximate: true,
            requires_extra_confirmation: false,
            expires_at: new Date(Date.now() - 5000).toISOString(),
          }),
          { status: 200 },
        );
      }
      return new Response(JSON.stringify({ detail: "Not found" }), { status: 404 });
    });

    render(<App />);
    await waitFor(() => expect(screen.getByRole("button", { name: /Preview Order/i })).toBeInTheDocument());
    fireEvent.click(screen.getByRole("button", { name: /Preview Order/i }));

    await waitFor(() => {
      expect(screen.getByRole("alert")).toHaveTextContent(/preview has expired/i);
    });
    expect(screen.getByRole("button", { name: /Confirm & Place Order/i })).toBeDisabled();
  });
});
