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

const restaurant = {
  id: "R001",
  name: "Biryani Darbar",
  city: "Bengaluru",
  cuisine: "Biryani",
  description: "Authentic dum biryani kitchen.",
  rating: 4.6,
  open_hours: "11:00-23:00",
  is_open: true,
  price_band: 2,
  estimated_eta_minutes: 30,
  eta_is_approximate: false,
};

const vegBiryani = {
  id: "D001",
  restaurant_id: "R001",
  name: "Veg Biryani",
  veg_type: "veg",
  jain_friendly: false,
  spice_level: 2,
  allergens: [],
  price: 240,
  prep_minutes: 15,
  rating: 4.6,
  estimated_eta_minutes: 30,
  eta_is_approximate: false,
};

const jainPaneer = {
  id: "D002",
  restaurant_id: "R001",
  name: "Jain Paneer Biryani",
  veg_type: "veg",
  jain_friendly: true,
  spice_level: 1,
  allergens: ["dairy"],
  price: 280,
  prep_minutes: 18,
  rating: 4.8,
  estimated_eta_minutes: 33,
  eta_is_approximate: false,
};

const emptyCart = {
  id: "c1",
  restaurant_id: null,
  version: 1,
  items: [],
  subtotal: 0,
};

describe("Restaurant Details & Menu Page", () => {
  beforeEach(() => {
    sessionStorage.clear();
    sessionStorage.setItem("twiggy_genie_jwt", "valid-jwt");
    vi.restoreAllMocks();
  });

  it("supports header favorites, tabs, category/search filters, live cart updates, and checkout navigation", async () => {
    let favCalled = false;

    vi.spyOn(globalThis, "fetch").mockImplementation(async (input, init) => {
      const url = String(input);
      const method = init?.method ?? "GET";

      if (url === "/api/profile") {
        return new Response(JSON.stringify(mockUser), { status: 200 });
      }
      if (url.startsWith("/api/restaurants?")) {
        return new Response(JSON.stringify([restaurant]), { status: 200 });
      }
      if (url === "/api/restaurants") {
        return new Response(JSON.stringify([restaurant]), { status: 200 });
      }
      if (url.startsWith("/api/restaurants/R001/menu")) {
        return new Response(
          JSON.stringify({ restaurant, dishes: [vegBiryani, jainPaneer] }),
          { status: 200 },
        );
      }
      if (url === "/api/favorites" && method === "GET") {
        return new Response(JSON.stringify([]), { status: 200 });
      }
      if (url === "/api/favorites" && method === "POST") {
        favCalled = true;
        return new Response(
          JSON.stringify({ id: "f1", item_type: "restaurant", item_id: "R001" }),
          { status: 201 },
        );
      }
      if (url === "/api/cart" && method === "GET") {
        return new Response(JSON.stringify(emptyCart), { status: 200 });
      }
      if (url === "/api/cart/items" && method === "POST") {
        return new Response(
          JSON.stringify({
            id: "c1",
            restaurant_id: "R001",
            version: 2,
            items: [
              {
                id: "ci1",
                dish_id: "D001",
                dish_name: "Veg Biryani",
                quantity: 1,
                unit_price: 240,
                line_total: 240,
              },
            ],
            subtotal: 240,
          }),
          { status: 200 },
        );
      }
      if (url === "/api/cart/items/ci1" && method === "PATCH") {
        return new Response(
          JSON.stringify({
            id: "c1",
            restaurant_id: "R001",
            version: 3,
            items: [
              {
                id: "ci1",
                dish_id: "D001",
                dish_name: "Veg Biryani",
                quantity: 2,
                unit_price: 240,
                line_total: 480,
              },
            ],
            subtotal: 480,
          }),
          { status: 200 },
        );
      }
      if (url === "/api/cart/items/ci1" && method === "DELETE") {
        return new Response(JSON.stringify(emptyCart), { status: 200 });
      }
      return new Response(JSON.stringify({ detail: "Not found" }), { status: 404 });
    });

    render(<App />);
    await waitFor(() => {
      expect(screen.getAllByText("Biryani Darbar").length).toBeGreaterThanOrEqual(1);
    });

    // Open restaurant details & menu page
    fireEvent.click(screen.getAllByText("Biryani Darbar")[0]);
    await waitFor(() => {
      expect(screen.getByText("Veg Biryani")).toBeInTheDocument();
      expect(screen.getByText("Jain Paneer Biryani")).toBeInTheDocument();
    });

    // Favorite restaurant button
    fireEvent.click(screen.getByRole("button", { name: /Add restaurant to favorites/i }));
    await waitFor(() => expect(favCalled).toBe(true));

    // Switch to Reviews & About tabs, then back to Menu
    fireEvent.click(screen.getByRole("button", { name: /Reviews \(4\.6\)/i }));
    expect(screen.getByText("Verified Kitchen Rating")).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: /^About$/i }));
    expect(screen.getAllByText("Authentic dum biryani kitchen.").length).toBeGreaterThanOrEqual(1);
    fireEvent.click(screen.getByRole("button", { name: /^Menu$/i }));

    // Search dishes
    const searchInput = screen.getByLabelText("Search dishes");
    fireEvent.change(searchInput, { target: { value: "Jain" } });
    expect(screen.queryByText("Veg Biryani")).not.toBeInTheDocument();
    expect(screen.getByText("Jain Paneer Biryani")).toBeInTheDocument();
    fireEvent.change(searchInput, { target: { value: "" } });

    // Category filter: Jain Friendly
    fireEvent.click(screen.getByRole("button", { name: /Jain Friendly/i }));
    expect(screen.queryByText("Veg Biryani")).not.toBeInTheDocument();
    expect(screen.getByText("Jain Paneer Biryani")).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: /Recommended/i }));
    expect(screen.getByText("Veg Biryani")).toBeInTheDocument();

    // Add Veg Biryani to cart
    const addButtons = screen.getAllByRole("button", { name: /^Add$/i });
    fireEvent.click(addButtons[0]);

    await waitFor(() => {
      expect(screen.getByText("Your Cart (1)")).toBeInTheDocument();
      expect(screen.getAllByText("₹240.00").length).toBeGreaterThanOrEqual(1);
    });

    // Increase quantity in live cart panel
    fireEvent.click(screen.getByRole("button", { name: /Live cart increase Veg Biryani/i }));
    await waitFor(() => {
      expect(screen.getByText("Your Cart (2)")).toBeInTheDocument();
      expect(screen.getAllByText("₹480.00").length).toBeGreaterThanOrEqual(1);
    });

    // Proceed to Checkout button navigates to CartPanel
    fireEvent.click(screen.getByRole("button", { name: /Proceed to Checkout/i }));
    expect(screen.getByRole("button", { name: /Preview Order/i })).toBeInTheDocument();
  });

  it("displays backend allergen/dietary rejection errors in live cart without adding item", async () => {
    vi.spyOn(globalThis, "fetch").mockImplementation(async (input, init) => {
      const url = String(input);
      const method = init?.method ?? "GET";
      if (url === "/api/profile") return new Response(JSON.stringify(mockUser), { status: 200 });
      if (url.startsWith("/api/restaurants/R001/menu")) {
        return new Response(JSON.stringify({ restaurant, dishes: [vegBiryani] }), { status: 200 });
      }
      if (url.startsWith("/api/restaurants")) {
        return new Response(JSON.stringify([restaurant]), { status: 200 });
      }
      if (url === "/api/cart") return new Response(JSON.stringify(emptyCart), { status: 200 });
      if (url === "/api/cart/items" && method === "POST") {
        return new Response(
          JSON.stringify({ detail: "Dish contains restricted allergen: peanut." }),
          { status: 400 },
        );
      }
      return new Response(JSON.stringify({ detail: "Not found" }), { status: 404 });
    });

    render(<App />);
    await waitFor(() => {
      expect(screen.getAllByText("Biryani Darbar").length).toBeGreaterThanOrEqual(1);
    });
    fireEvent.click(screen.getAllByText("Biryani Darbar")[0]);
    await waitFor(() => expect(screen.getByRole("button", { name: /^Add$/i })).toBeInTheDocument());

    fireEvent.click(screen.getByRole("button", { name: /^Add$/i }));
    await waitFor(() => {
      expect(screen.getAllByRole("alert").some((el) => /restricted allergen/i.test(el.textContent ?? ""))).toBe(true);
    });
    expect(screen.getByText("Your Cart (0)")).toBeInTheDocument();
  });
});
