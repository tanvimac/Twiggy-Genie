import { useEffect, useMemo, useState } from "react";
import {
  ArrowLeft,
  ArrowRight,
  BadgeCheck,
  ChefHat,
  Clock,
  Flame,
  Heart,
  Info,
  Leaf,
  MapPin,
  Minus,
  Plus,
  Search,
  ShieldAlert,
  ShoppingCart,
  SlidersHorizontal,
  Sparkles,
  Star,
  Trash2,
  Utensils,
} from "lucide-react";
import { apiClient } from "../api/client";
import type { CartResponse, DishItem, RestaurantMenuResponse } from "../types/api";
import { getCuisineImage } from "./HomePage";

interface MenuViewProps {
  token: string;
  profileKey: string;
  restaurantId: string;
  cart?: CartResponse | null;
  mutatingCart: boolean;
  cartError?: string | null;
  onAddToCart: (dish: DishItem) => Promise<void>;
  onUpdateQty?: (itemId: string, quantity: number) => Promise<void>;
  onRemoveItem?: (itemId: string) => Promise<void>;
  onClearCart?: () => Promise<void>;
  onProceedToCheckout?: () => void;
  onBack?: () => void;
}

type DetailTab = "menu" | "reviews" | "about";
type CategoryKey = "all" | "veg" | "jain" | "egg" | "nonveg" | "mild" | "spicy";

const FALLBACK_IMAGE = "/images/fallback-restaurant.svg";

function getDishImage(dishName: string, cuisine: string): string {
  const lower = dishName.toLowerCase();
  if (lower.includes("biryani") || lower.includes("pulao")) return "/images/biryani.svg";
  if (lower.includes("pizza")) return "/images/pizza.jpg";
  if (lower.includes("burger")) return "/images/burgers.jpg";
  if (lower.includes("dosa") || lower.includes("idli") || lower.includes("uttapam")) {
    return "/images/south-indian.svg";
  }
  if (
    lower.includes("paneer") ||
    lower.includes("dal") ||
    lower.includes("roti") ||
    lower.includes("naan") ||
    lower.includes("tikka") ||
    lower.includes("curry")
  ) {
    return "/images/north-indian.svg";
  }
  if (lower.includes("noodle") || lower.includes("manchurian") || lower.includes("fried rice")) {
    return "/images/chinese.svg";
  }
  if (lower.includes("cake") || lower.includes("gulab") || lower.includes("ice cream") || lower.includes("brownie")) {
    return "/images/desserts.jpg";
  }
  if (lower.includes("salad") || lower.includes("bowl")) return "/images/healthy.jpg";
  if (lower.includes("fish") || lower.includes("prawn")) return "/images/seafood.jpg";
  if (lower.includes("chaat") || lower.includes("samosa") || lower.includes("fries")) {
    return "/images/fast-food.jpg";
  }
  return getCuisineImage(cuisine);
}

function getSpiceLabel(level: number): string {
  if (level <= 1) return "Mild";
  if (level <= 3) return "Medium";
  return "Spicy";
}

function VegIndicator({ vegType }: { vegType: string }) {
  const color =
    vegType === "veg"
      ? "border-emerald-600 text-emerald-600"
      : vegType === "egg"
        ? "border-amber-500 text-amber-500"
        : "border-red-600 text-red-600";
  const dot =
    vegType === "veg" ? "bg-emerald-600" : vegType === "egg" ? "bg-amber-500" : "bg-red-600";

  return (
    <span
      title={vegType}
      className={`inline-flex items-center justify-center w-4 h-4 rounded-sm border ${color} shrink-0`}
    >
      <span className={`w-2 h-2 rounded-full ${dot}`} />
    </span>
  );
}

export function MenuView({
  token,
  profileKey,
  restaurantId,
  cart = null,
  mutatingCart,
  cartError = null,
  onAddToCart,
  onUpdateQty,
  onRemoveItem,
  onClearCart,
  onProceedToCheckout,
  onBack,
}: MenuViewProps) {
  const [activeTab, setActiveTab] = useState<DetailTab>("menu");
  const [selectedCategory, setSelectedCategory] = useState<CategoryKey>("all");
  const [searchQuery, setSearchQuery] = useState("");
  const [showFilters, setShowFilters] = useState(false);
  const [maxSpice, setMaxSpice] = useState("");
  const [maxPrice, setMaxPrice] = useState("");
  const [vegOnly, setVegOnly] = useState(false);
  const [jainOnly, setJainOnly] = useState(false);

  const [menu, setMenu] = useState<RestaurantMenuResponse | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [addingDishId, setAddingDishId] = useState<string | null>(null);
  const [favDishIds, setFavDishIds] = useState<Set<string>>(new Set());
  const [isRestaurantFav, setIsRestaurantFav] = useState(false);

  useEffect(() => {
    setActiveTab("menu");
    setSelectedCategory("all");
    setSearchQuery("");
  }, [restaurantId]);

  useEffect(() => {
    let cancelled = false;
    apiClient
      .listFavorites(token)
      .then((items) => {
        if (!cancelled && Array.isArray(items)) {
          setFavDishIds(
            new Set(items.filter((f) => f.item_type === "dish").map((f) => f.item_id)),
          );
          setIsRestaurantFav(
            items.some((f) => f.item_type === "restaurant" && f.item_id === restaurantId),
          );
        }
      })
      .catch(() => {
        // Favorites are optional in environments without the migration applied
      });
    return () => {
      cancelled = true;
    };
  }, [token, restaurantId]);

  const toggleFavoriteRestaurant = async () => {
    try {
      if (isRestaurantFav) {
        await apiClient.removeFavorite(token, "restaurant", restaurantId);
        setIsRestaurantFav(false);
      } else {
        await apiClient.addFavorite(token, "restaurant", restaurantId);
        setIsRestaurantFav(true);
      }
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to update favorite.");
    }
  };

  const toggleFavoriteDish = async (dishId: string) => {
    const isFav = favDishIds.has(dishId);
    try {
      if (isFav) {
        await apiClient.removeFavorite(token, "dish", dishId);
        setFavDishIds((prev) => {
          const next = new Set(prev);
          next.delete(dishId);
          return next;
        });
      } else {
        await apiClient.addFavorite(token, "dish", dishId);
        setFavDishIds((prev) => new Set(prev).add(dishId));
      }
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to update favorite.");
    }
  };

  useEffect(() => {
    let cancelled = false;
    setLoading(true);
    setError(null);

    apiClient
      .getRestaurantMenu(token, restaurantId, {
        max_spice: maxSpice !== "" ? Number(maxSpice) : undefined,
        max_price: maxPrice ? Number(maxPrice) : undefined,
      })
      .then((data) => {
        if (!cancelled) setMenu(data);
      })
      .catch((err) => {
        if (!cancelled) {
          setError(err instanceof Error ? err.message : "Failed to load menu.");
        }
      })
      .finally(() => {
        if (!cancelled) setLoading(false);
      });

    return () => {
      cancelled = true;
    };
  }, [token, profileKey, restaurantId, maxSpice, maxPrice]);

  const handleAdd = async (dish: DishItem) => {
    setAddingDishId(dish.id);
    try {
      await onAddToCart(dish);
    } finally {
      setAddingDishId(null);
    }
  };

  const dishes = menu?.dishes ?? [];

  const categories = useMemo(() => {
    const counts = {
      all: dishes.length,
      veg: dishes.filter((d) => d.veg_type === "veg").length,
      jain: dishes.filter((d) => d.jain_friendly).length,
      egg: dishes.filter((d) => d.veg_type === "egg").length,
      nonveg: dishes.filter((d) => d.veg_type === "nonveg").length,
      mild: dishes.filter((d) => d.spice_level <= 2).length,
      spicy: dishes.filter((d) => d.spice_level >= 3).length,
    };

    return [
      { key: "all" as const, label: "Recommended", count: counts.all, icon: Sparkles },
      { key: "veg" as const, label: "Veg Specials", count: counts.veg, icon: Leaf },
      { key: "jain" as const, label: "Jain Friendly", count: counts.jain, icon: ShieldAlert },
      { key: "egg" as const, label: "Eggetarian", count: counts.egg, icon: Utensils },
      { key: "nonveg" as const, label: "Non-Veg", count: counts.nonveg, icon: Utensils },
      { key: "mild" as const, label: "Mild (0–2)", count: counts.mild, icon: Flame },
      { key: "spicy" as const, label: "Spicy (3–5)", count: counts.spicy, icon: Flame },
    ].filter((c) => c.key === "all" || c.count > 0);
  }, [dishes]);

  const filteredDishes = useMemo(() => {
    const q = searchQuery.trim().toLowerCase();
    return dishes.filter((d) => {
      if (q && !d.name.toLowerCase().includes(q)) return false;
      if (vegOnly && d.veg_type !== "veg") return false;
      if (jainOnly && !d.jain_friendly) return false;
      if (selectedCategory === "veg" && d.veg_type !== "veg") return false;
      if (selectedCategory === "jain" && !d.jain_friendly) return false;
      if (selectedCategory === "egg" && d.veg_type !== "egg") return false;
      if (selectedCategory === "nonveg" && d.veg_type !== "nonveg") return false;
      if (selectedCategory === "mild" && d.spice_level > 2) return false;
      if (selectedCategory === "spicy" && d.spice_level < 3) return false;
      return true;
    });
  }, [dishes, searchQuery, vegOnly, jainOnly, selectedCategory]);

  const cartItems = cart?.items ?? [];
  const totalCartItems = cartItems.reduce((sum, item) => sum + item.quantity, 0);
  const cartByDishId = useMemo(() => {
    const map = new Map<string, (typeof cartItems)[number]>();
    for (const item of cartItems) {
      map.set(item.dish_id, item);
    }
    return map;
  }, [cartItems]);

  const restaurant = menu?.restaurant;
  const bannerImage = restaurant ? getCuisineImage(restaurant.cuisine) : FALLBACK_IMAGE;

  return (
    <div className="space-y-5">
      {/* Restaurant Hero Header */}
      <section className="relative rounded-2xl overflow-hidden bg-gradient-to-r from-[#24130b] via-[#3a1f10] to-[#2b170c] text-white shadow-md">
        {restaurant && (
          <img
            src={bannerImage}
            alt={restaurant.name}
            onError={(e) => {
              e.currentTarget.src = FALLBACK_IMAGE;
            }}
            className="absolute right-0 top-0 h-full w-full sm:w-1/2 object-cover opacity-85"
          />
        )}
        <div className="absolute inset-0 bg-gradient-to-r from-[#1e1008] via-[#2b160b]/85 via-55% to-transparent" />

        <div className="relative z-10 p-5 sm:p-7 flex flex-wrap items-center justify-between gap-4">
          <div className="flex items-center gap-4 min-w-0">
            {onBack && (
              <button
                type="button"
                onClick={onBack}
                aria-label="Back to restaurants"
                className="w-9 h-9 rounded-full bg-white text-slate-900 flex items-center justify-center shadow hover:bg-orange-50 transition shrink-0"
              >
                <ArrowLeft className="w-4 h-4" />
              </button>
            )}

            <div className="hidden sm:flex w-16 h-16 rounded-2xl bg-[#4a1c12] border border-amber-300/30 flex-col items-center justify-center text-center p-1.5 shrink-0 shadow-inner">
              <ChefHat className="w-5 h-5 text-amber-300 shrink-0" />
              <span className="text-[10px] font-bold text-amber-100 leading-tight line-clamp-2 mt-0.5">
                {restaurant?.name ?? "Kitchen"}
              </span>
            </div>

            <div className="min-w-0 space-y-1.5">
              <div className="flex items-center gap-2 flex-wrap">
                <h1 className="text-2xl sm:text-3xl font-extrabold tracking-tight text-white truncate">
                  {restaurant ? restaurant.name : "Loading restaurant..."}
                </h1>
                {restaurant && (
                  <BadgeCheck className="w-5 h-5 text-orange-500 shrink-0" aria-hidden="true" />
                )}
              </div>

              {restaurant && (
                <>
                  <p className="text-xs sm:text-sm text-orange-100/85">
                    {restaurant.cuisine} • {restaurant.city}
                  </p>
                  <div className="flex flex-wrap items-center gap-3 text-xs sm:text-sm text-white/90 pt-0.5">
                    <span className="inline-flex items-center gap-1 font-semibold">
                      <span className="inline-flex items-center justify-center w-5 h-5 rounded-full bg-emerald-600 text-white">
                        <Star className="w-3 h-3 fill-white" />
                      </span>
                      {restaurant.rating.toFixed(1)}
                    </span>
                    <span className="text-white/35">|</span>
                    <span className="inline-flex items-center gap-1">
                      <Clock className="w-3.5 h-3.5 text-orange-300" />
                      {restaurant.estimated_eta_minutes
                        ? `${restaurant.estimated_eta_minutes} min${restaurant.eta_is_approximate ? " (approx)" : ""}`
                        : "ETA n/a"}
                    </span>
                    <span className="text-white/35">|</span>
                    <span className="font-semibold">
                      {"₹".repeat(Math.max(1, restaurant.price_band))}
                    </span>
                    <span
                      className={`px-2.5 py-0.5 rounded-full text-xs font-semibold ${
                        restaurant.is_open
                          ? "bg-emerald-100 text-emerald-800"
                          : "bg-slate-200 text-slate-700"
                      }`}
                    >
                      {restaurant.is_open ? "Open" : "Closed"}
                    </span>
                  </div>
                </>
              )}
            </div>
          </div>

          <button
            type="button"
            onClick={() => void toggleFavoriteRestaurant()}
            aria-label={isRestaurantFav ? "Remove restaurant from favorites" : "Add restaurant to favorites"}
            className={`w-10 h-10 rounded-full flex items-center justify-center shadow-md transition shrink-0 ${
              isRestaurantFav
                ? "bg-rose-500 text-white"
                : "bg-white text-slate-700 hover:text-rose-500"
            }`}
          >
            <Heart className={`w-5 h-5 ${isRestaurantFav ? "fill-white" : ""}`} />
          </button>
        </div>
      </section>

      {/* Navigation Tabs: Menu | Reviews | About */}
      <div className="border-b border-slate-200 flex items-center gap-6 px-1">
        {(
          [
            ["menu", "Menu"],
            ["reviews", `Reviews (${restaurant ? restaurant.rating.toFixed(1) : "—"})`],
            ["about", "About"],
          ] as const
        ).map(([tabKey, label]) => (
          <button
            key={tabKey}
            type="button"
            onClick={() => setActiveTab(tabKey)}
            className={`pb-3 text-sm font-semibold border-b-2 transition ${
              activeTab === tabKey
                ? "border-orange-600 text-orange-600"
                : "border-transparent text-slate-600 hover:text-slate-900"
            }`}
          >
            {label}
          </button>
        ))}
      </div>

      {error && (
        <div role="alert" className="p-3 rounded-xl bg-red-50 border border-red-200 text-sm text-red-700">
          {error}
        </div>
      )}

      {activeTab === "reviews" && restaurant && (
        <section className="bg-white rounded-2xl border border-slate-200 p-6 space-y-3">
          <div className="flex items-center gap-3">
            <div className="px-3.5 py-2 rounded-xl bg-emerald-600 text-white font-bold text-lg inline-flex items-center gap-1.5">
              <Star className="w-5 h-5 fill-white" />
              {restaurant.rating.toFixed(1)}
            </div>
            <div>
              <h2 className="font-bold text-slate-900">Verified Kitchen Rating</h2>
              <p className="text-xs text-slate-500">
                Aggregate rating from the restaurant catalogue.
              </p>
            </div>
          </div>
          <p className="text-sm text-slate-600 bg-slate-50 rounded-xl p-3">
            Detailed customer review comments are not included in the supplied dataset. Ratings shown reflect the verified restaurant dataset score.
          </p>
        </section>
      )}

      {activeTab === "about" && restaurant && (
        <section className="bg-white rounded-2xl border border-slate-200 p-6 space-y-4">
          <div className="flex items-center gap-2 text-slate-900 font-bold text-base">
            <Info className="w-4 h-4 text-orange-600" />
            About {restaurant.name}
          </div>
          <p className="text-sm text-slate-700 bg-slate-50 rounded-xl p-3.5">
            {restaurant.description}
          </p>
          <div className="grid grid-cols-1 sm:grid-cols-3 gap-3 text-xs text-slate-600">
            <div className="p-3 rounded-xl border border-slate-100 bg-slate-50/50">
              <p className="font-semibold text-slate-800 inline-flex items-center gap-1">
                <MapPin className="w-3.5 h-3.5 text-orange-600" /> City & Cuisine
              </p>
              <p className="mt-1">
                {restaurant.city} • {restaurant.cuisine}
              </p>
            </div>
            <div className="p-3 rounded-xl border border-slate-100 bg-slate-50/50">
              <p className="font-semibold text-slate-800 inline-flex items-center gap-1">
                <Clock className="w-3.5 h-3.5 text-orange-600" /> Open Hours
              </p>
              <p className="mt-1">
                {restaurant.open_hours} ({restaurant.is_open ? "Open now" : "Currently closed"})
              </p>
            </div>
            <div className="p-3 rounded-xl border border-slate-100 bg-slate-50/50">
              <p className="font-semibold text-slate-800 inline-flex items-center gap-1">
                <ShieldAlert className="w-3.5 h-3.5 text-orange-600" /> Safety Guardrails
              </p>
              <p className="mt-1">
                Menu items are filtered server-side for your saved diet and allergens.
              </p>
            </div>
          </div>
        </section>
      )}

      {activeTab === "menu" && (
        <div className="grid grid-cols-1 lg:grid-cols-12 gap-5 items-start">
          {/* Left: Menu Categories */}
          <aside className="lg:col-span-3 space-y-2">
            <h2 className="text-sm font-bold text-slate-900 px-1">Menu Categories</h2>
            <div className="flex lg:flex-col gap-1.5 overflow-x-auto pb-1 lg:pb-0">
              {categories.map((cat) => {
                const Icon = cat.icon;
                const active = selectedCategory === cat.key;
                return (
                  <button
                    key={cat.key}
                    type="button"
                    onClick={() => setSelectedCategory(cat.key)}
                    className={`flex items-center justify-between gap-2 px-3 py-2.5 rounded-xl text-xs sm:text-sm font-medium transition shrink-0 ${
                      active
                        ? "bg-orange-50 text-orange-600 font-semibold border border-orange-200"
                        : "text-slate-700 hover:bg-white hover:shadow-sm border border-transparent"
                    }`}
                  >
                    <span className="inline-flex items-center gap-2">
                      <Icon className={`w-4 h-4 ${active ? "text-orange-600" : "text-slate-400"}`} />
                      {cat.label}
                    </span>
                    <span className="text-xs opacity-75">({cat.count})</span>
                  </button>
                );
              })}
            </div>
          </aside>

          {/* Center: Search, Filters & Dish Cards */}
          <div className="lg:col-span-6 space-y-4">
            <div className="flex items-center gap-2">
              <div className="relative flex-1">
                <Search className="w-4 h-4 text-slate-400 absolute left-3.5 top-1/2 -translate-y-1/2" />
                <input
                  type="text"
                  aria-label="Search dishes"
                  value={searchQuery}
                  onChange={(e) => setSearchQuery(e.target.value)}
                  placeholder="Search dishes (e.g., Biryani, Paneer, Dosa...)"
                  className="w-full pl-9 pr-3 py-2.5 text-sm bg-white border border-slate-200 rounded-xl focus:outline-none focus:ring-2 focus:ring-orange-500/30 focus:border-orange-500"
                />
              </div>
              <button
                type="button"
                onClick={() => setShowFilters((s) => !s)}
                className={`inline-flex items-center gap-1.5 px-3.5 py-2.5 rounded-xl text-sm font-medium border transition shrink-0 ${
                  showFilters || maxSpice !== "" || maxPrice !== "" || vegOnly || jainOnly
                    ? "bg-orange-50 border-orange-200 text-orange-700"
                    : "bg-white border-slate-200 text-slate-700 hover:bg-slate-50"
                }`}
              >
                <SlidersHorizontal className="w-4 h-4" />
                Filters
              </button>
            </div>

            {showFilters && (
              <div className="bg-white rounded-xl border border-slate-200 p-3.5 flex flex-wrap items-center gap-3">
                <select
                  aria-label="Max spice level"
                  value={maxSpice}
                  onChange={(e) => setMaxSpice(e.target.value)}
                  className="px-3 py-1.5 text-xs sm:text-sm border border-slate-300 rounded-lg bg-white"
                >
                  <option value="">Any spice (0–5)</option>
                  <option value="0">0 — Mild / None</option>
                  <option value="1">Up to 1</option>
                  <option value="2">Up to 2</option>
                  <option value="3">Up to 3</option>
                  <option value="4">Up to 4</option>
                  <option value="5">Up to 5</option>
                </select>
                <input
                  type="number"
                  aria-label="Max dish price in menu"
                  min={1}
                  value={maxPrice}
                  onChange={(e) => setMaxPrice(e.target.value)}
                  placeholder="Max price (₹)"
                  className="px-3 py-1.5 text-xs sm:text-sm border border-slate-300 rounded-lg w-32"
                />
                <label className="inline-flex items-center gap-1.5 text-xs font-medium text-slate-700 cursor-pointer">
                  <input
                    type="checkbox"
                    checked={vegOnly}
                    onChange={(e) => setVegOnly(e.target.checked)}
                    className="rounded text-orange-600 focus:ring-orange-500"
                  />
                  Veg Only
                </label>
                <label className="inline-flex items-center gap-1.5 text-xs font-medium text-slate-700 cursor-pointer">
                  <input
                    type="checkbox"
                    checked={jainOnly}
                    onChange={(e) => setJainOnly(e.target.checked)}
                    className="rounded text-orange-600 focus:ring-orange-500"
                  />
                  Jain Friendly
                </label>
              </div>
            )}

            <div className="flex items-center gap-2 pt-1">
              <span className="w-1 h-5 rounded-full bg-orange-600" />
              <h3 className="font-bold text-slate-900 text-base">
                {selectedCategory === "all"
                  ? "Recommended for You"
                  : categories.find((c) => c.key === selectedCategory)?.label ?? "Menu"}{" "}
                <span className="text-sm font-medium text-slate-500">
                  ({filteredDishes.length})
                </span>
              </h3>
            </div>

            {loading ? (
              <div className="bg-white rounded-2xl border border-slate-200 p-6 text-sm text-slate-500">
                Loading menu items...
              </div>
            ) : filteredDishes.length === 0 ? (
              <div className="bg-white rounded-2xl border border-slate-200 p-6 text-sm text-slate-500">
                No dishes match your dietary profile, allergens, and filters.
              </div>
            ) : (
              <div className="space-y-3">
                {filteredDishes.map((dish) => {
                  const isClosed = !menu?.restaurant.is_open;
                  const disabled = isClosed || mutatingCart;
                  const inCart = cartByDishId.get(dish.id);
                  const dishImage = getDishImage(dish.name, restaurant?.cuisine ?? "");

                  return (
                    <article
                      key={dish.id}
                      className="bg-white rounded-2xl border border-slate-200 p-3.5 flex gap-3.5 items-center hover:shadow-md transition"
                    >
                      <img
                        src={dishImage}
                        alt={dish.name}
                        onError={(e) => {
                          e.currentTarget.src = FALLBACK_IMAGE;
                        }}
                        className="w-20 h-20 sm:w-24 sm:h-24 rounded-xl object-cover shrink-0 bg-slate-100"
                      />

                      <div className="flex-1 min-w-0 space-y-1">
                        <div className="flex items-start justify-between gap-2">
                          <div className="flex items-center gap-1.5 min-w-0 flex-wrap">
                            <VegIndicator vegType={dish.veg_type} />
                            <h4 className="font-bold text-sm text-slate-900 truncate">
                              {dish.name}
                            </h4>
                            {dish.jain_friendly && (
                              <span className="px-1.5 py-0.5 rounded bg-teal-50 text-teal-700 text-[10px] font-semibold">
                                Jain
                              </span>
                            )}
                          </div>

                          <div className="flex items-center gap-2 shrink-0">
                            <span className="inline-flex items-center gap-1 text-[11px] font-medium text-slate-600">
                              <Flame className="w-3 h-3 text-red-500" />
                              {getSpiceLabel(dish.spice_level)} ({dish.spice_level}/5)
                            </span>
                            <button
                              type="button"
                              aria-label={
                                favDishIds.has(dish.id)
                                  ? `Unfavorite ${dish.name}`
                                  : `Favorite ${dish.name}`
                              }
                              onClick={() => void toggleFavoriteDish(dish.id)}
                              className={`p-1 rounded-full transition ${
                                favDishIds.has(dish.id)
                                  ? "text-rose-500"
                                  : "text-slate-400 hover:text-rose-500"
                              }`}
                            >
                              <Heart
                                className={`w-4 h-4 ${favDishIds.has(dish.id) ? "fill-rose-500" : ""}`}
                              />
                            </button>
                          </div>
                        </div>

                        <p className="text-xs text-slate-500 line-clamp-2">
                          Prep {dish.prep_minutes}m • ETA {dish.estimated_eta_minutes}m
                          {dish.eta_is_approximate ? " (approx)" : ""} •{" "}
                          {dish.allergens.length > 0
                            ? `Allergens: ${dish.allergens.join(", ")}`
                            : "No listed allergens"}
                        </p>

                        <div className="flex items-center justify-between pt-1">
                          <span className="font-bold text-sm text-slate-900">₹{dish.price}</span>

                          {isClosed ? (
                            <button
                              type="button"
                              disabled
                              className="px-3.5 py-1.5 rounded-xl text-xs font-semibold bg-slate-100 text-slate-500 cursor-not-allowed"
                            >
                              Closed
                            </button>
                          ) : inCart && onUpdateQty && onRemoveItem ? (
                            <div className="inline-flex items-center gap-1.5 border border-orange-300 bg-orange-50/50 rounded-xl px-1.5 py-1">
                              <button
                                type="button"
                                aria-label={`Menu decrease ${dish.name}`}
                                disabled={mutatingCart}
                                onClick={() => {
                                  if (inCart.quantity <= 1) {
                                    void onRemoveItem(inCart.id);
                                  } else {
                                    void onUpdateQty(inCart.id, inCart.quantity - 1);
                                  }
                                }}
                                className="p-0.5 text-orange-600 hover:bg-orange-100 rounded disabled:opacity-40"
                              >
                                <Minus className="w-3.5 h-3.5" />
                              </button>
                              <span className="w-5 text-center text-xs font-bold text-orange-700">
                                {inCart.quantity}
                              </span>
                              <button
                                type="button"
                                aria-label={`Menu increase ${dish.name}`}
                                disabled={mutatingCart || inCart.quantity >= 50}
                                onClick={() => void onUpdateQty(inCart.id, inCart.quantity + 1)}
                                className="p-0.5 text-orange-600 hover:bg-orange-100 rounded disabled:opacity-40"
                              >
                                <Plus className="w-3.5 h-3.5" />
                              </button>
                            </div>
                          ) : (
                            <button
                              type="button"
                              aria-label="Add"
                              disabled={disabled}
                              onClick={() => void handleAdd(dish)}
                              className="inline-flex items-center gap-1 px-3.5 py-1.5 rounded-xl text-xs font-semibold border border-orange-300 text-orange-600 bg-white hover:bg-orange-600 hover:text-white transition disabled:opacity-50"
                            >
                              {addingDishId === dish.id ? "Adding..." : "Add"}
                              <Plus className="w-3.5 h-3.5" aria-hidden="true" />
                            </button>
                          )}
                        </div>
                      </div>
                    </article>
                  );
                })}
              </div>
            )}
          </div>

          {/* Right: Live Cart Panel */}
          <aside className="lg:col-span-3 bg-white rounded-2xl border border-slate-200 p-4 space-y-4 lg:sticky lg:top-20 shadow-sm">
            <div className="flex items-center justify-between">
              <div className="flex items-center gap-2">
                <ShoppingCart className="w-5 h-5 text-orange-600" />
                <h2 className="font-bold text-slate-900">Your Cart ({totalCartItems})</h2>
              </div>
              {cartItems.length > 0 && onClearCart && (
                <button
                  type="button"
                  disabled={mutatingCart}
                  onClick={() => void onClearCart()}
                  className="text-xs font-medium text-red-600 hover:underline disabled:opacity-50"
                >
                  Clear
                </button>
              )}
            </div>

            {cartError && (
              <div
                role="alert"
                className="p-3 rounded-xl bg-red-50 border border-red-200 text-xs text-red-700 space-y-2"
              >
                <p>{cartError}</p>
                {cartItems.length > 0 && onClearCart && (
                  <button
                    type="button"
                    disabled={mutatingCart}
                    onClick={() => void onClearCart()}
                    className="px-2.5 py-1 rounded-lg bg-white border border-red-300 text-red-700 font-semibold hover:bg-red-100"
                  >
                    Clear Cart
                  </button>
                )}
              </div>
            )}

            {cartItems.length === 0 ? (
              <div className="py-6 text-center space-y-1.5">
                <p className="text-sm font-medium text-slate-700">Your cart is empty</p>
                <p className="text-xs text-slate-500">
                  Add dishes from this kitchen to start your order.
                </p>
              </div>
            ) : (
              <div className="space-y-3">
                {cart?.restaurant_id && cart.restaurant_id !== restaurantId && (
                  <p className="text-xs text-amber-700 bg-amber-50 border border-amber-200 rounded-lg p-2">
                    Cart currently holds items from restaurant {cart.restaurant_id}. Only one restaurant is allowed per cart.
                  </p>
                )}

                <div className="divide-y divide-slate-100 max-h-72 overflow-y-auto pr-1">
                  {cartItems.map((item) => (
                    <div key={item.id} className="py-2.5 flex items-center justify-between gap-2.5">
                      <img
                        src={getDishImage(item.dish_name, restaurant?.cuisine ?? "")}
                        alt={item.dish_name}
                        onError={(e) => {
                          e.currentTarget.src = FALLBACK_IMAGE;
                        }}
                        className="w-10 h-10 rounded-lg object-cover shrink-0 bg-slate-100"
                      />
                      <div className="min-w-0 flex-1">
                        <p className="text-xs font-semibold text-slate-900 truncate">
                          {item.dish_name}
                        </p>
                        <p className="text-xs text-slate-500">₹{item.unit_price} each</p>
                      </div>
                      <div className="flex items-center gap-1 shrink-0">
                        {onUpdateQty && onRemoveItem && (
                          <>
                            <button
                              type="button"
                              aria-label={`Live cart decrease ${item.dish_name}`}
                              disabled={mutatingCart}
                              onClick={() => {
                                if (item.quantity <= 1) {
                                  void onRemoveItem(item.id);
                                } else {
                                  void onUpdateQty(item.id, item.quantity - 1);
                                }
                              }}
                              className="p-1 rounded-lg border border-slate-200 text-orange-600 hover:bg-orange-50 disabled:opacity-40"
                            >
                              <Minus className="w-3 h-3" />
                            </button>
                            <span className="w-5 text-center text-xs font-bold text-slate-900">
                              {item.quantity}
                            </span>
                            <button
                              type="button"
                              aria-label={`Live cart increase ${item.dish_name}`}
                              disabled={mutatingCart || item.quantity >= 50}
                              onClick={() => void onUpdateQty(item.id, item.quantity + 1)}
                              className="p-1 rounded-lg border border-slate-200 text-orange-600 hover:bg-orange-50 disabled:opacity-40"
                            >
                              <Plus className="w-3 h-3" />
                            </button>
                            <button
                              type="button"
                              aria-label={`Live cart remove ${item.dish_name}`}
                              disabled={mutatingCart}
                              onClick={() => void onRemoveItem(item.id)}
                              className="p-1 rounded-lg text-slate-400 hover:text-red-600 hover:bg-red-50 disabled:opacity-40"
                            >
                              <Trash2 className="w-3.5 h-3.5" />
                            </button>
                          </>
                        )}
                      </div>
                    </div>
                  ))}
                </div>

                <div className="pt-3 border-t border-slate-200 space-y-1.5 text-xs">
                  <div className="flex justify-between text-slate-600">
                    <span>Subtotal</span>
                    <span>₹{Number(cart?.subtotal ?? 0).toFixed(2)}</span>
                  </div>
                  <div className="flex justify-between text-slate-600">
                    <span>Delivery Fee</span>
                    <span className="text-emerald-700 font-medium">₹0.00 (Free)</span>
                  </div>
                  <div className="flex justify-between text-sm font-bold text-slate-900 pt-1.5 border-t border-slate-100">
                    <span>Total</span>
                    <span>₹{Number(cart?.subtotal ?? 0).toFixed(2)}</span>
                  </div>
                </div>

                {onProceedToCheckout && (
                  <button
                    type="button"
                    onClick={onProceedToCheckout}
                    className="w-full py-2.5 px-4 rounded-xl bg-orange-600 text-white text-sm font-semibold hover:bg-orange-700 transition inline-flex items-center justify-center gap-2 shadow-sm"
                  >
                    <ShoppingCart className="w-4 h-4" />
                    Proceed to Checkout
                    <ArrowRight className="w-4 h-4" />
                  </button>
                )}
              </div>
            )}
          </aside>
        </div>
      )}
    </div>
  );
}
