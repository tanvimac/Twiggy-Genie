import { render, screen, fireEvent, waitFor } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";
import App from "../App";

const mockProfile = {
  id: "u1",
  email: "alice@example.com",
  is_eval: false,
  diet: "veg" as const,
  allergens: ["peanut"],
  city: "Bengaluru",
  default_budget: 300,
  delivery_address: null,
  lat: null,
  lng: null,
};

describe("Subphase 6A Auth & Profile", () => {
  beforeEach(() => {
    sessionStorage.clear();
    localStorage.clear();
    vi.restoreAllMocks();
  });

  it("renders Login tab by default without Demo / Eval tab", () => {
    render(<App />);
    expect(screen.getByPlaceholderText("you@example.com")).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: /Demo \/ Eval/i })).not.toBeInTheDocument();
  });

  it("supports standard login flow", async () => {
    vi.spyOn(globalThis, "fetch").mockImplementation(async (input) => {
      const url = String(input);
      if (url.endsWith("/api/auth/login")) {
        return new Response(
          JSON.stringify({
            access_token: "jwt-login-456",
            token_type: "bearer",
            user: mockProfile,
          }),
          { status: 200 },
        );
      }
      if (url.endsWith("/api/profile")) {
        return new Response(JSON.stringify(mockProfile), { status: 200 });
      }
      if (url.startsWith("/api/restaurants")) {
        return new Response(JSON.stringify([]), { status: 200 });
      }
      if (url === "/api/cart") {
        return new Response(
          JSON.stringify({ id: "c1", restaurant_id: null, version: 1, items: [], subtotal: 0 }),
          { status: 200 },
        );
      }
      return new Response(JSON.stringify({ detail: "Not found" }), { status: 404 });
    });

    render(<App />);
    fireEvent.click(screen.getByRole("button", { name: /^login$/i }));
    fireEvent.change(screen.getByPlaceholderText("you@example.com"), {
      target: { value: "alice@example.com" },
    });
    fireEvent.change(screen.getByPlaceholderText("••••••••"), {
      target: { value: "password123" },
    });
    fireEvent.click(screen.getByRole("button", { name: /Sign In/i }));

    await waitFor(() => {
      expect(screen.getByText(/Discover Restaurants/i)).toBeInTheDocument();
    });
    expect(sessionStorage.getItem("twiggy_genie_jwt")).toBe("jwt-login-456");
  });

  it("supports registration flow", async () => {
    vi.spyOn(globalThis, "fetch").mockImplementation(async (input) => {
      const url = String(input);
      if (url.endsWith("/api/auth/register")) {
        return new Response(
          JSON.stringify({
            access_token: "jwt-reg-789",
            token_type: "bearer",
            user: { ...mockProfile, email: "new@example.com", diet: "jain" },
          }),
          { status: 201 },
        );
      }
      if (url.endsWith("/api/profile")) {
        return new Response(
          JSON.stringify({ ...mockProfile, email: "new@example.com", diet: "jain" }),
          { status: 200 },
        );
      }
      if (url.startsWith("/api/restaurants")) {
        return new Response(JSON.stringify([]), { status: 200 });
      }
      if (url === "/api/cart") {
        return new Response(
          JSON.stringify({ id: "c1", restaurant_id: null, version: 1, items: [], subtotal: 0 }),
          { status: 200 },
        );
      }
      return new Response(JSON.stringify({ detail: "Not found" }), { status: 404 });
    });

    render(<App />);
    fireEvent.click(screen.getAllByRole("button", { name: /^Sign Up$/i })[0]);
    fireEvent.change(screen.getByPlaceholderText("you@example.com"), {
      target: { value: "new@example.com" },
    });
    fireEvent.change(screen.getByPlaceholderText("••••••••"), {
      target: { value: "strongpass123" },
    });
    fireEvent.click(screen.getByRole("button", { name: /Create Account/i }));

    await waitFor(() => {
      expect(screen.getByText(/Discover Restaurants/i)).toBeInTheDocument();
      expect(screen.getByText(/jain/i)).toBeInTheDocument();
    });
    expect(sessionStorage.getItem("twiggy_genie_jwt")).toBe("jwt-reg-789");
  });

  it("loads and updates the authenticated user profile", async () => {
    sessionStorage.setItem("twiggy_genie_jwt", "valid-jwt");
    vi.spyOn(globalThis, "fetch").mockImplementation(async (input, init) => {
      const url = String(input);
      if (url.endsWith("/api/profile") && (!init?.method || init.method === "GET")) {
        return new Response(JSON.stringify(mockProfile), { status: 200 });
      }
      if (url.endsWith("/api/profile") && init?.method === "PATCH") {
        return new Response(
          JSON.stringify({
            ...mockProfile,
            city: "Mumbai",
            default_budget: 500,
            delivery_address: "123 Marine Drive",
          }),
          { status: 200 },
        );
      }
      return new Response(JSON.stringify({ detail: "Not found" }), { status: 404 });
    });

    render(<App />);
    await waitFor(() => {
      expect(screen.getByText(/Bengaluru/i)).toBeInTheDocument();
    });

    fireEvent.click(screen.getByRole("button", { name: /Edit Profile/i }));
    fireEvent.change(screen.getAllByDisplayValue("Bengaluru")[0], { target: { value: "Mumbai" } });
    fireEvent.change(screen.getByDisplayValue("300"), { target: { value: "500" } });
    fireEvent.change(screen.getByPlaceholderText("123 MG Road, Bengaluru"), {
      target: { value: "123 Marine Drive" },
    });
    fireEvent.click(screen.getByRole("button", { name: /^Save$/i }));

    await waitFor(() => {
      expect(screen.getByText(/Mumbai/i)).toBeInTheDocument();
      expect(screen.getByText(/Budget: ₹500/i)).toBeInTheDocument();
    });
  });

  it("clears expired session on 401 from /api/profile", async () => {
    sessionStorage.setItem("twiggy_genie_jwt", "expired-jwt");
    vi.spyOn(globalThis, "fetch").mockResolvedValueOnce(
      new Response(JSON.stringify({ detail: "Invalid or expired authentication token." }), {
        status: 401,
      }),
    );

    render(<App />);
    await waitFor(() => {
      expect(screen.getByRole("alert")).toHaveTextContent(/Session expired/i);
    });
    expect(sessionStorage.getItem("twiggy_genie_jwt")).toBeNull();
  });

  it("surfaces API and network errors on login", async () => {
    vi.spyOn(globalThis, "fetch").mockResolvedValueOnce(
      new Response(JSON.stringify({ detail: "Invalid email or password." }), { status: 401 }),
    );

    render(<App />);
    fireEvent.click(screen.getByRole("button", { name: /^login$/i }));
    fireEvent.change(screen.getByPlaceholderText("you@example.com"), {
      target: { value: "bad@example.com" },
    });
    fireEvent.change(screen.getByPlaceholderText("••••••••"), {
      target: { value: "wrongpass" },
    });
    fireEvent.click(screen.getByRole("button", { name: /Sign In/i }));

    await waitFor(() => {
      expect(screen.getByRole("alert")).toHaveTextContent(/Invalid email or password/i);
    });
    expect(sessionStorage.getItem("twiggy_genie_jwt")).toBeNull();
  });

  it("validates required fields and email format, toggles password visibility, supports Remember Me and Sign Up link", async () => {
    vi.spyOn(globalThis, "fetch").mockImplementation(async (input) => {
      const url = String(input);
      if (url.endsWith("/api/auth/login")) {
        return new Response(
          JSON.stringify({
            access_token: "jwt-remember-999",
            token_type: "bearer",
            user: mockProfile,
          }),
          { status: 200 },
        );
      }
      if (url.endsWith("/api/profile")) {
        return new Response(JSON.stringify(mockProfile), { status: 200 });
      }
      if (url.startsWith("/api/restaurants")) {
        return new Response(JSON.stringify([]), { status: 200 });
      }
      if (url === "/api/cart") {
        return new Response(
          JSON.stringify({ id: "c1", restaurant_id: null, version: 1, items: [], subtotal: 0 }),
          { status: 200 },
        );
      }
      return new Response(JSON.stringify({ detail: "Not found" }), { status: 404 });
    });

    render(<App />);
    fireEvent.click(screen.getByRole("button", { name: /^login$/i }));

    // Empty fields validation
    fireEvent.click(screen.getByRole("button", { name: /Sign In/i }));
    expect(screen.getByRole("alert")).toHaveTextContent(/Email and password are required/i);

    // Invalid email validation
    fireEvent.change(screen.getByPlaceholderText("you@example.com"), {
      target: { value: "not-an-email" },
    });
    fireEvent.change(screen.getByPlaceholderText("••••••••"), {
      target: { value: "password123" },
    });
    fireEvent.click(screen.getByRole("button", { name: /Sign In/i }));
    expect(screen.getByRole("alert")).toHaveTextContent(/Enter a valid email address/i);

    // Show/hide password toggle
    const pwdInput = screen.getByPlaceholderText("••••••••");
    expect(pwdInput).toHaveAttribute("type", "password");
    fireEvent.click(screen.getByRole("button", { name: /Show password/i }));
    expect(pwdInput).toHaveAttribute("type", "text");
    fireEvent.click(screen.getByRole("button", { name: /Hide password/i }));
    expect(pwdInput).toHaveAttribute("type", "password");

    // Forgot Password honest note
    fireEvent.click(screen.getByRole("button", { name: /Forgot Password\?/i }));
    expect(screen.getByRole("status")).toHaveTextContent(/not configured in this local zero-cost build/i);

    // Remember Me stores token in localStorage
    fireEvent.change(screen.getByPlaceholderText("you@example.com"), {
      target: { value: "alice@example.com" },
    });
    fireEvent.click(screen.getByLabelText(/Remember me/i));
    fireEvent.click(screen.getByRole("button", { name: /Sign In/i }));

    await waitFor(() => {
      expect(screen.getByText(/Discover Restaurants/i)).toBeInTheDocument();
    });
    expect(localStorage.getItem("twiggy_genie_jwt")).toBe("jwt-remember-999");

    // Logout clears localStorage
    fireEvent.click(screen.getByRole("button", { name: /Logout/i }));
    expect(localStorage.getItem("twiggy_genie_jwt")).toBeNull();
  });
});
