import { useEffect, useState } from "react";
import {
  ArrowRight,
  Clock,
  Heart,
  Search,
  SlidersHorizontal,
  Sparkles,
  Star,
  X,
} from "lucide-react";
import { apiClient } from "../api/client";
import type { FavoriteItem, RestaurantSummary } from "../types/api";

interface HomePageProps {
  token: string;
  profileKey: string;
  onSelectRestaurant: (restaurant: RestaurantSummary) => void;
  onViewAllRestaurants: () => void;
}

const FOOD_CATEGORIES = [
  { label: "All", value: "", image: "/images/fallback-restaurant.svg" },
  { label: "North Indian", value: "North Indian", image: "/images/north-indian.svg" },
  { label: "South Indian", value: "South Indian", image: "/images/south-indian.svg" },
  { label: "Biryani", value: "Biryani", image: "/images/biryani.svg" },
  { label: "Chinese", value: "Chinese", image: "/images/chinese.svg" },
  { label: "Pizza", value: "Pizza", image: "/images/pizza.jpg" },
  { label: "Burgers", value: "Burgers", image: "/images/burgers.jpg" },
  { label: "Desserts", value: "Desserts", image: "/images/desserts.jpg" },
  { label: "Fast Food", value: "Fast Food", image: "/images/fast-food.jpg" },
  { label: "Healthy", value: "Healthy", image: "/images/healthy.jpg" },
];

const CUISINE_IMAGES: Record<string, string> = {
  "North Indian": "/images/north-indian.svg",
  "South Indian": "/images/south-indian.svg",
  Biryani: "/images/biryani.svg",
  Chinese: "/images/chinese.svg",
  Pizza: "/images/pizza.jpg",
  Burgers: "/images/burgers.jpg",
  Desserts: "/images/desserts.jpg",
  "Fast Food": "/images/fast-food.jpg",
  Healthy: "/images/healthy.jpg",
  Seafood: "/images/seafood.jpg",
  "Street Food": "/images/street-food.svg",
};

const FALLBACK_IMAGE = "/images/fallback-restaurant.svg";

export function getCuisineImage(cuisine: string): string {
  return CUISINE_IMAGES[cuisine] ?? FALLBACK_IMAGE;
}

export function HomePage({
  token,
  profileKey,
  onSelectRestaurant,
  onViewAllRestaurants,
}: HomePageProps) {
  const [query, setQuery] = useState("");
  const [selectedCategory, setSelectedCategory] = useState("");
  const [showFilters, setShowFilters] = useState(false);
  const [minRating, setMinRating] = useState("");
  const [maxEta, setMaxEta] = useState("");
  const [maxPrice, setMaxPrice] = useState("");
  const [openOnly, setOpenOnly] = useState(false);
  const [sort, setSort] = useState<"" | "rating" | "eta" | "price_band">("");

  const [restaurants, setRestaurants] = useState<RestaurantSummary[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [favIds, setFavIds] = useState<Set<string>>(new Set());

  useEffect(() => {
    let cancelled = false;
    apiClient
      .listFavorites(token)
      .then((rows: FavoriteItem[]) => {
        if (!cancelled && Array.isArray(rows)) {
          setFavIds(
            new Set(rows.filter((f) => f.item_type === "restaurant").map((f) => f.item_id)),
          );
        }
      })
      .catch(() => {
        // Optional if migration not applied yet
      });
    return () => {
      cancelled = true;
    };
  }, [token]);

  useEffect(() => {
    let cancelled = false;
    setLoading(true);
    setError(null);
    apiClient
      .listRestaurants(token, {
        q: query.trim() || undefined,
        cuisine: selectedCategory || undefined,
        min_rating: minRating ? Number(minRating) : undefined,
        max_eta_minutes: maxEta ? Number(maxEta) : undefined,
        max_price: maxPrice ? Number(maxPrice) : undefined,
        open_only: openOnly,
        sort: sort || undefined,
      })
      .then((data) => {
        if (!cancelled) setRestaurants(data);
      })
      .catch((err) => {
        if (!cancelled) {
          setError(err instanceof Error ? err.message : "Failed to load restaurants.");
        }
      })
      .finally(() => {
        if (!cancelled) setLoading(false);
      });
    return () => {
      cancelled = true;
    };
  }, [token, profileKey, query, selectedCategory, minRating, maxEta, maxPrice, openOnly, sort]);

  const toggleFavorite = async (e: React.MouseEvent, restaurantId: string) => {
    e.stopPropagation();
    const isFav = favIds.has(restaurantId);
    try {
      if (isFav) {
        await apiClient.removeFavorite(token, "restaurant", restaurantId);
        setFavIds((prev) => {
          const next = new Set(prev);
          next.delete(restaurantId);
          return next;
        });
      } else {
        await apiClient.addFavorite(token, "restaurant", restaurantId);
        setFavIds((prev) => new Set(prev).add(restaurantId));
      }
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to update favorite.");
    }
  };

  const activeFilterCount = [
    selectedCategory,
    minRating,
    maxEta,
    maxPrice,
    openOnly ? "open" : "",
    sort,
  ].filter(Boolean).length;

  const clearAllFilters = () => {
    setQuery("");
    setSelectedCategory("");
    setMinRating("");
    setMaxEta("");
    setMaxPrice("");
    setOpenOnly(false);
    setSort("");
  };

  return (
    <div className="space-y-6">
      {/* 1. Hero Banner & Search */}
      <section className="relative overflow-hidden rounded-3xl bg-stone-900 text-white px-6 sm:px-10 py-10 sm:py-12 shadow-lg">
        <img
          src="/images/hero-biryani.svg"
          alt="Steaming Hyderabadi biryani banner"
          onError={(e) => {
            e.currentTarget.src = FALLBACK_IMAGE;
          }}
          className="absolute inset-0 w-full h-full object-cover object-right opacity-90 pointer-events-none"
        />
        <div
          aria-hidden="true"
          className="absolute inset-0 bg-gradient-to-r from-stone-950/90 via-stone-900/70 to-transparent pointer-events-none"
        />

        <div className="relative z-10 max-w-2xl space-y-4">
          <span className="inline-flex items-center gap-1.5 px-3 py-1 rounded-full bg-orange-100 text-orange-700 text-xs font-semibold shadow-sm">
            <Sparkles className="w-3.5 h-3.5" />
            AI-Powered Food Delivery
          </span>
          <h1 className="text-3xl sm:text-5xl font-extrabold tracking-tight leading-tight">
            Craving Something <span className="text-orange-400">Delicious?</span>
          </h1>
          <p className="text-sm sm:text-base text-orange-50/90 max-w-lg">
            Discover top restaurants, get personalized recommendations with Genie, and order in
            seconds.
          </p>

          <div className="pt-2 flex items-center bg-white rounded-2xl shadow-lg p-1.5 gap-1.5 max-w-xl">
            <Search className="w-5 h-5 text-slate-400 ml-2.5 shrink-0" />
            <input
              type="search"
              aria-label="Search for restaurants, cuisines, or dishes"
              value={query}
              onChange={(e) => setQuery(e.target.value)}
              placeholder="Search for restaurants, cuisines, or dishes..."
              className="flex-1 min-w-0 py-2 px-1 text-sm text-slate-900 placeholder:text-slate-400 bg-transparent focus:outline-none"
            />
            {query && (
              <button
                type="button"
                aria-label="Clear search"
                onClick={() => setQuery("")}
                className="p-1.5 text-slate-400 hover:text-slate-700"
              >
                <X className="w-4 h-4" />
              </button>
            )}
            <button
              type="button"
              aria-label="Toggle search filters"
              onClick={() => setShowFilters((v) => !v)}
              className={`inline-flex items-center gap-1.5 px-3 py-2 rounded-xl text-xs font-semibold transition ${
                showFilters || activeFilterCount > 0
                  ? "bg-orange-600 text-white"
                  : "bg-slate-100 text-slate-700 hover:bg-slate-200"
              }`}
            >
              <SlidersHorizontal className="w-4 h-4" />
              {activeFilterCount > 0 && <span>{activeFilterCount}</span>}
            </button>
          </div>
        </div>
      </section>

      {/* Collapsible Filter & Sort Bar */}
      {showFilters && (
        <section className="bg-white rounded-2xl border border-slate-200 p-4 space-y-3 shadow-sm">
          <div className="flex items-center justify-between">
            <h2 className="text-sm font-semibold text-slate-900">Filters &amp; Sorting</h2>
            <button
              type="button"
              onClick={clearAllFilters}
              className="text-xs font-medium text-orange-600 hover:underline"
            >
              Clear All
            </button>
          </div>
          <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-5 gap-2.5 text-sm">
            <select
              aria-label="Minimum rating"
              value={minRating}
              onChange={(e) => setMinRating(e.target.value)}
              className="px-3 py-2 border border-slate-200 rounded-xl bg-white"
            >
              <option value="">Any rating</option>
              <option value="3.5">3.5+ ★</option>
              <option value="4.0">4.0+ ★</option>
              <option value="4.5">4.5+ ★</option>
            </select>
            <select
              aria-label="Maximum delivery time"
              value={maxEta}
              onChange={(e) => setMaxEta(e.target.value)}
              className="px-3 py-2 border border-slate-200 rounded-xl bg-white"
            >
              <option value="">Any ETA</option>
              <option value="25">Up to 25 mins</option>
              <option value="35">Up to 35 mins</option>
              <option value="45">Up to 45 mins</option>
            </select>
            <input
              type="number"
              aria-label="Maximum price"
              min={1}
              value={maxPrice}
              onChange={(e) => setMaxPrice(e.target.value)}
              placeholder="Max dish price (₹)"
              className="px-3 py-2 border border-slate-200 rounded-xl"
            />
            <select
              aria-label="Sort restaurants"
              value={sort}
              onChange={(e) => setSort(e.target.value as "" | "rating" | "eta" | "price_band")}
              className="px-3 py-2 border border-slate-200 rounded-xl bg-white"
            >
              <option value="">Sort: Relevance</option>
              <option value="rating">Highest rating</option>
              <option value="eta">Fastest delivery</option>
              <option value="price_band">Lowest price</option>
            </select>
            <label className="inline-flex items-center gap-2 px-3 py-2 border border-slate-200 rounded-xl text-slate-700 cursor-pointer">
              <input
                type="checkbox"
                checked={openOnly}
                onChange={(e) => setOpenOnly(e.target.checked)}
                className="rounded border-slate-300 text-orange-600 focus:ring-orange-500"
              />
              Open only
            </label>
          </div>
        </section>
      )}

      {/* 2. Food Categories */}
      <section aria-label="Food categories" className="overflow-x-auto pb-1">
        <div className="flex gap-3 min-w-max">
          {FOOD_CATEGORIES.map((cat) => {
            const active = selectedCategory === cat.value;
            return (
              <button
                key={cat.label}
                type="button"
                onClick={() => setSelectedCategory(cat.value)}
                className={`flex flex-col items-center justify-center w-24 py-2.5 px-2 rounded-2xl border transition shrink-0 ${
                  active
                    ? "bg-orange-50 border-orange-500 text-orange-600 shadow-sm"
                    : "bg-white border-slate-200 text-slate-700 hover:border-orange-300 hover:bg-orange-50/40"
                }`}
              >
                <img
                  src={cat.image}
                  alt={cat.label}
                  onError={(e) => {
                    e.currentTarget.src = FALLBACK_IMAGE;
                  }}
                  className="w-12 h-12 rounded-xl object-cover mb-1.5"
                />
                <span className="text-xs font-semibold truncate w-full text-center">
                  {cat.label}
                </span>
              </button>
            );
          })}
        </div>
      </section>

      {/* 3. Discovery Cards */}
      <section className="grid grid-cols-1 md:grid-cols-3 gap-4">
        <button
          type="button"
          onClick={() => {
            setSelectedCategory("");
            setSort("rating");
            setOpenOnly(true);
          }}
          className="text-left rounded-2xl bg-gradient-to-r from-orange-100 to-amber-50 border border-orange-200 p-4 flex items-center justify-between gap-3 hover:shadow-md transition"
        >
          <div>
            <p className="text-base font-extrabold text-slate-900">Top Rated Near You</p>
            <p className="text-xs text-slate-600 mt-0.5">Open kitchens with highest ratings</p>
            <span className="inline-flex items-center gap-1 mt-3 px-3 py-1 rounded-full bg-orange-600 text-white text-xs font-semibold">
              Explore <ArrowRight className="w-3.5 h-3.5" />
            </span>
          </div>
          <img
            src="/images/north-indian.svg"
            alt="Top Rated Near You"
            className="w-20 h-20 rounded-xl object-cover shrink-0 shadow-sm"
          />
        </button>

        <button
          type="button"
          onClick={() => {
            setSelectedCategory("");
            setSort("eta");
            setOpenOnly(true);
          }}
          className="text-left rounded-2xl bg-gradient-to-r from-emerald-100 to-teal-50 border border-emerald-200 p-4 flex items-center justify-between gap-3 hover:shadow-md transition"
        >
          <div>
            <p className="text-base font-extrabold text-slate-900">Fastest Delivery</p>
            <p className="text-xs text-slate-600 mt-0.5">Sorted by shortest estimated ETA</p>
            <span className="inline-flex items-center gap-1 mt-3 px-3 py-1 rounded-full bg-emerald-700 text-white text-xs font-semibold">
              Order Now <ArrowRight className="w-3.5 h-3.5" />
            </span>
          </div>
          <img
            src="/images/delivery-scooter.svg"
            alt="Fastest Delivery"
            className="w-20 h-20 rounded-xl object-cover shrink-0 shadow-sm"
          />
        </button>

        <button
          type="button"
          onClick={() => {
            setSelectedCategory("Biryani");
            setSort("rating");
          }}
          className="text-left rounded-2xl bg-gradient-to-r from-purple-100 to-orange-50 border border-purple-200 p-4 flex items-center justify-between gap-3 hover:shadow-md transition"
        >
          <div>
            <p className="text-base font-extrabold text-slate-900">Biryani Specials</p>
            <p className="text-xs text-slate-600 mt-0.5">Browse biryani kitchens matching your diet</p>
            <span className="inline-flex items-center gap-1 mt-3 px-3 py-1 rounded-full bg-purple-700 text-white text-xs font-semibold">
              Explore <ArrowRight className="w-3.5 h-3.5" />
            </span>
          </div>
          <img
            src="/images/biryani.svg"
            alt="Biryani Specials"
            className="w-20 h-20 rounded-xl object-cover shrink-0 shadow-sm"
          />
        </button>
      </section>

      {/* 4. Featured Restaurants Grid */}
      <section className="space-y-4">
        <div className="flex items-end justify-between gap-2">
          <div>
            <h2 className="text-xl font-extrabold text-slate-900">Featured Restaurants</h2>
            <p className="text-xs text-slate-500">Top-rated &amp; popular kitchens matching your profile</p>
          </div>
          <button
            type="button"
            onClick={onViewAllRestaurants}
            className="inline-flex items-center gap-1 text-sm font-semibold text-orange-600 hover:underline shrink-0"
          >
            View All <ArrowRight className="w-4 h-4" />
          </button>
        </div>

        {error && (
          <div role="alert" className="p-3 rounded-xl bg-red-50 border border-red-200 text-sm text-red-700">
            {error}
          </div>
        )}

        {loading ? (
          <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-4">
            {[1, 2, 3, 4].map((n) => (
              <div key={n} className="rounded-2xl border border-slate-200 bg-white overflow-hidden animate-pulse">
                <div className="h-36 bg-slate-200" />
                <div className="p-4 space-y-2">
                  <div className="h-4 bg-slate-200 rounded w-3/4" />
                  <div className="h-3 bg-slate-100 rounded w-1/2" />
                </div>
              </div>
            ))}
          </div>
        ) : restaurants.length === 0 ? (
          <div className="bg-white rounded-2xl border border-slate-200 p-8 text-center space-y-2">
            <p className="text-sm font-medium text-slate-700">
              No restaurants match your current search and filters.
            </p>
            <button
              type="button"
              onClick={clearAllFilters}
              className="text-xs font-semibold text-orange-600 hover:underline"
            >
              Clear All Filters
            </button>
          </div>
        ) : (
          <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-4">
            {restaurants.slice(0, 8).map((rest) => {
              const isFav = favIds.has(rest.id);
              return (
                <div
                  key={rest.id}
                  onClick={() => onSelectRestaurant(rest)}
                  role="button"
                  tabIndex={0}
                  onKeyDown={(e) => {
                    if (e.key === "Enter" || e.key === " ") {
                      e.preventDefault();
                      onSelectRestaurant(rest);
                    }
                  }}
                  className="group bg-white rounded-2xl border border-slate-200 overflow-hidden hover:shadow-lg hover:border-orange-200 transition cursor-pointer flex flex-col"
                >
                  <div className="relative h-36 bg-slate-100 overflow-hidden">
                    <img
                      src={getCuisineImage(rest.cuisine)}
                      alt={rest.name}
                      onError={(e) => {
                        e.currentTarget.src = FALLBACK_IMAGE;
                      }}
                      className="w-full h-full object-cover group-hover:scale-105 transition duration-300"
                    />
                    <div className="absolute inset-0 bg-gradient-to-t from-black/45 via-transparent to-transparent pointer-events-none" />
                    <span
                      className={`absolute top-2.5 left-2.5 px-2.5 py-0.5 rounded-full text-[11px] font-semibold shadow-sm ${
                        rest.is_open
                          ? "bg-emerald-600 text-white"
                          : "bg-slate-900/85 text-white"
                      }`}
                    >
                      {rest.is_open ? "Open" : "Closed"}
                    </span>
                    <button
                      type="button"
                      aria-label={isFav ? `Remove ${rest.name} from favorites` : `Add ${rest.name} to favorites`}
                      onClick={(e) => void toggleFavorite(e, rest.id)}
                      className="absolute top-2.5 right-2.5 w-8 h-8 rounded-full bg-white/95 flex items-center justify-center shadow hover:scale-105 transition"
                    >
                      <Heart
                        className={`w-4 h-4 ${
                          isFav ? "fill-rose-500 text-rose-500" : "text-slate-600"
                        }`}
                      />
                    </button>
                  </div>

                  <div className="p-3.5 space-y-1.5 flex-1 flex flex-col justify-between">
                    <div>
                      <h3 className="font-bold text-slate-900 text-sm truncate group-hover:text-orange-600 transition">
                        {rest.name}
                      </h3>
                      <p className="text-xs text-slate-500 truncate">
                        {rest.cuisine} • {rest.city}
                      </p>
                    </div>
                    <div className="flex items-center justify-between text-xs text-slate-600 pt-1">
                      <span className="inline-flex items-center gap-1 font-semibold text-slate-800">
                        <Star className="w-3.5 h-3.5 fill-amber-400 text-amber-400" />
                        {rest.rating}
                      </span>
                      <span className="inline-flex items-center gap-1">
                        <Clock className="w-3.5 h-3.5 text-orange-600" />
                        {rest.estimated_eta_minutes !== null
                          ? `${rest.estimated_eta_minutes} min${rest.eta_is_approximate ? " (approx)" : ""}`
                          : rest.open_hours}
                      </span>
                      <span className="font-semibold text-slate-700">
                        {"₹".repeat(Math.max(1, rest.price_band))}
                      </span>
                    </div>
                  </div>
                </div>
              );
            })}
          </div>
        )}
      </section>
    </div>
  );
}
