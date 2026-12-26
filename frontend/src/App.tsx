import { useCallback, useEffect, useState } from "react";
import { ChefHat, Heart, Home, Package, ShoppingCart, Sparkles, Utensils } from "lucide-react";
import { ApiError, apiClient } from "./api/client";
import { AuthModal } from "./components/AuthModal";
import { CartPanel } from "./components/CartPanel";
import { GenieChat } from "./components/GenieChat";
import { HomePage } from "./components/HomePage";
import { MenuView } from "./components/MenuView";
import { OrderTracker } from "./components/OrderTracker";
import { ProfileBar } from "./components/ProfileBar";
import { RestaurantList } from "./components/RestaurantList";
import { AuthProvider, useAuth } from "./context/AuthContext";
import type {
  CartResponse,
  DishItem,
  OrderPreviewResponse,
  OrderResponse,
  RestaurantSummary,
} from "./types/api";

type AppView = "home" | "restaurants" | "genie" | "orders" | "favorites" | "menu" | "cart";

function MainShell() {
  const { token, user, loading, logout } = useAuth();
  const [selectedRestaurant, setSelectedRestaurant] = useState<RestaurantSummary | null>(null);
  const [view, setView] = useState<AppView>("home");

  const [cart, setCart] = useState<CartResponse | null>(null);
  const [cartLoading, setCartLoading] = useState(false);
  const [cartMutating, setCartMutating] = useState(false);
  const [cartError, setCartError] = useState<string | null>(null);

  const [preview, setPreview] = useState<OrderPreviewResponse | null>(null);
  const [previewing, setPreviewing] = useState(false);
  const [previewError, setPreviewError] = useState<string | null>(null);

  const [placing, setPlacing] = useState(false);
  const [placeError, setPlaceError] = useState<string | null>(null);
  const [lastOrder, setLastOrder] = useState<OrderResponse | null>(null);

  const profileKey = user ? `${user.city}|${user.diet}|${user.allergens.join(",")}` : "";

  const refreshCart = useCallback(async () => {
    if (!token) return;
    setCartLoading(true);
    try {
      const data = await apiClient.getCart(token);
      setCart(data);
      setCartError(null);
    } catch (err) {
      if (err instanceof ApiError && err.status === 401) {
        logout();
        return;
      }
      setCartError(err instanceof Error ? err.message : "Failed to load cart.");
    } finally {
      setCartLoading(false);
    }
  }, [token, logout]);

  useEffect(() => {
    if (token && user) {
      refreshCart();
    } else {
      setCart(null);
      setSelectedRestaurant(null);
      setPreview(null);
      setLastOrder(null);
    }
  }, [token, user?.id, refreshCart]);

  const clearStalePreview = () => {
    setPreview(null);
    setPreviewError(null);
    setPlaceError(null);
  };

  const handleAddToCart = async (dish: DishItem) => {
    if (!token || cartMutating) return;
    setCartMutating(true);
    setCartError(null);
    try {
      const updated = await apiClient.addCartItem(token, dish.id, 1);
      setCart(updated);
      clearStalePreview();
    } catch (err) {
      if (err instanceof ApiError && err.status === 401) {
        logout();
        return;
      }
      setCartError(err instanceof Error ? err.message : "Failed to add item to cart.");
    } finally {
      setCartMutating(false);
    }
  };

  const handleUpdateQty = async (itemId: string, quantity: number) => {
    if (!token || cartMutating) return;
    setCartMutating(true);
    setCartError(null);
    try {
      const updated = await apiClient.updateCartItem(token, itemId, quantity);
      setCart(updated);
      clearStalePreview();
    } catch (err) {
      setCartError(err instanceof Error ? err.message : "Failed to update quantity.");
    } finally {
      setCartMutating(false);
    }
  };

  const handleRemoveItem = async (itemId: string) => {
    if (!token || cartMutating) return;
    setCartMutating(true);
    setCartError(null);
    try {
      const updated = await apiClient.removeCartItem(token, itemId);
      setCart(updated);
      clearStalePreview();
    } catch (err) {
      setCartError(err instanceof Error ? err.message : "Failed to remove item.");
    } finally {
      setCartMutating(false);
    }
  };

  const handleClearCart = async () => {
    if (!token || cartMutating) return;
    setCartMutating(true);
    setCartError(null);
    try {
      const updated = await apiClient.clearCart(token);
      setCart(updated);
      clearStalePreview();
    } catch (err) {
      setCartError(err instanceof Error ? err.message : "Failed to clear cart.");
    } finally {
      setCartMutating(false);
    }
  };

  const handlePreviewOrder = async () => {
    if (!token || previewing) return;
    setPreviewing(true);
    setPreviewError(null);
    setPlaceError(null);
    try {
      const data = await apiClient.previewOrder(token);
      setPreview(data);
    } catch (err) {
      setPreview(null);
      setPreviewError(err instanceof Error ? err.message : "Failed to preview order.");
    } finally {
      setPreviewing(false);
    }
  };

  const handlePlaceOrder = async (confirmationId: string, extraConfirmed: boolean) => {
    if (!token || placing) return;
    setPlacing(true);
    setPlaceError(null);
    try {
      const order = await apiClient.placeOrder(token, {
        confirmation_id: confirmationId,
        extra_confirmed: extraConfirmed,
      });
      setLastOrder(order);
      setPreview(null);
      await refreshCart();
    } catch (err) {
      if (err instanceof ApiError && err.status === 0) {
        setPlaceError(
          "Network error while placing order. Status is uncertain—do not retry automatically; refresh your cart or check order status first.",
        );
      } else {
        setPlaceError(err instanceof Error ? err.message : "Failed to place order.");
      }
    } finally {
      setPlacing(false);
    }
  };

  if (loading) {
    return (
      <div className="min-h-screen flex items-center justify-center text-slate-600 text-sm">
        Loading your session...
      </div>
    );
  }

  if (!user || !token) {
    return <AuthModal />;
  }

  const totalItems = (cart?.items ?? []).reduce((sum, i) => sum + i.quantity, 0);

  return (
    <div className="min-h-screen flex flex-col bg-slate-50">
      {/* Top Navigation Bar */}
      <header className="bg-white border-b border-slate-200 sticky top-0 z-30">
        <div className="max-w-7xl mx-auto px-4 py-2.5 flex items-center justify-between gap-3">
          <button
            type="button"
            onClick={() => setView("home")}
            className="flex items-center gap-2 shrink-0"
          >
            <ChefHat className="w-7 h-7 text-orange-600" />
            <span className="text-lg font-extrabold tracking-tight text-slate-900">
              Twiggy <span className="text-orange-600">Genie</span>
            </span>
          </button>

          <nav className="hidden md:flex items-center gap-1 text-sm font-medium">
            {(
              [
                ["home", "Home", Home],
                ["restaurants", "Restaurants", Utensils],
                ["genie", "Genie", Sparkles],
                ["orders", "Orders", Package],
                ["favorites", "Favorites", Heart],
              ] as const
            ).map(([key, label, Icon]) => (
              <button
                key={key}
                type="button"
                onClick={() => setView(key)}
                className={`inline-flex items-center gap-1.5 px-3 py-1.5 rounded-xl transition ${
                  view === key || (key === "restaurants" && view === "menu")
                    ? "bg-orange-50 text-orange-600 font-semibold"
                    : "text-slate-700 hover:bg-slate-100"
                }`}
              >
                <Icon className="w-4 h-4" />
                {label}
              </button>
            ))}
          </nav>

          <button
            type="button"
            onClick={() => setView("cart")}
            className={`inline-flex items-center gap-1.5 px-3 py-1.5 rounded-full text-xs font-semibold border transition shrink-0 ${
              view === "cart"
                ? "bg-orange-600 text-white border-orange-600"
                : "bg-orange-50 text-orange-700 border-orange-200 hover:bg-orange-100"
            }`}
          >
            <ShoppingCart className="w-4 h-4" />
            Cart ({totalItems})
          </button>
        </div>

        {/* Compact mobile nav */}
        <nav className="md:hidden border-t border-slate-100 px-3 py-1.5 flex gap-1.5 text-xs font-medium overflow-x-auto">
          {(
            [
              ["home", "Home"],
              ["restaurants", "Restaurants"],
              ["genie", "Genie"],
              ["orders", "Orders"],
              ["favorites", "Favorites"],
            ] as const
          ).map(([key, label]) => (
            <button
              key={key}
              type="button"
              onClick={() => setView(key)}
              className={`px-3 py-1 rounded-lg shrink-0 ${
                view === key || (key === "restaurants" && view === "menu")
                  ? "bg-orange-600 text-white"
                  : "bg-slate-100 text-slate-700"
              }`}
            >
              {label}
            </button>
          ))}
        </nav>
      </header>

      <ProfileBar />

      {/* Full-width Main Content (NO right sidebar on Home) */}
      <main className="flex-1 max-w-7xl w-full mx-auto p-4 sm:p-6">
        <div className={view === "home" ? "block" : "hidden"}>
          <HomePage
            token={token}
            profileKey={profileKey}
            onSelectRestaurant={(rest) => {
              setSelectedRestaurant(rest);
              setView("menu");
            }}
            onViewAllRestaurants={() => setView("restaurants")}
          />
        </div>

        <div className={view === "restaurants" ? "block" : "hidden"}>
          <RestaurantList
            token={token}
            profileKey={profileKey}
            selectedId={selectedRestaurant?.id ?? null}
            onSelect={(rest) => {
              setSelectedRestaurant(rest);
              setView("menu");
            }}
          />
        </div>

        {selectedRestaurant && (
          <div className={view === "menu" ? "block" : "hidden"}>
            <MenuView
              token={token}
              profileKey={profileKey}
              restaurantId={selectedRestaurant.id}
              cart={cart}
              mutatingCart={cartMutating}
              cartError={cartError}
              onAddToCart={handleAddToCart}
              onUpdateQty={handleUpdateQty}
              onRemoveItem={handleRemoveItem}
              onClearCart={handleClearCart}
              onProceedToCheckout={() => setView("cart")}
              onBack={() => setView("home")}
            />
          </div>
        )}

        <div className={view === "genie" ? "block" : "hidden"}>
          <GenieChat
            token={token}
            active={view === "genie"}
            cart={cart}
            mutatingCart={cartMutating}
            onUpdateQty={handleUpdateQty}
            onRemoveItem={handleRemoveItem}
            onOpenCart={() => setView("cart")}
            onSelectRestaurant={(rest) => {
              setSelectedRestaurant(rest);
              setView("menu");
            }}
            onCartMutated={() => {
              clearStalePreview();
              void refreshCart();
            }}
            onOrderPlaced={(order) => {
              setLastOrder(order);
              clearStalePreview();
            }}
            onUnauthorized={logout}
          />
        </div>

        <div className={view === "cart" ? "block max-w-xl mx-auto" : "hidden"}>
          <CartPanel
            cart={cart}
            loading={cartLoading}
            mutating={cartMutating}
            cartError={cartError}
            preview={preview}
            previewing={previewing}
            previewError={previewError}
            placing={placing}
            placeError={placeError}
            lastOrder={lastOrder}
            onUpdateQty={handleUpdateQty}
            onRemoveItem={handleRemoveItem}
            onClearCart={handleClearCart}
            onPreviewOrder={handlePreviewOrder}
            onPlaceOrder={handlePlaceOrder}
            onDismissPreview={clearStalePreview}
          />
        </div>

        <div className={view === "orders" ? "block max-w-2xl mx-auto" : "hidden"}>
          <OrderTracker
            token={token}
            order={lastOrder}
            onOrderLoaded={(updated) => setLastOrder(updated)}
          />
        </div>

        <div className={view === "favorites" ? "block" : "hidden"}>
          <RestaurantList
            token={token}
            profileKey={profileKey}
            selectedId={selectedRestaurant?.id ?? null}
            onSelect={(rest) => {
              setSelectedRestaurant(rest);
              setView("menu");
            }}
          />
        </div>
      </main>
    </div>
  );
}

export default function App() {
  return (
    <AuthProvider>
      <MainShell />
    </AuthProvider>
  );
}
