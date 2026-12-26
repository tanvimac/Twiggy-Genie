import { useEffect, useState } from "react";
import { Clock, Search, Star, Store } from "lucide-react";
import { apiClient } from "../api/client";
import type { RestaurantSummary } from "../types/api";

interface RestaurantListProps {
  token: string;
  profileKey: string;
  selectedId: string | null;
  onSelect: (restaurant: RestaurantSummary) => void;
}

const CATEGORY_CHIPS = ["", "South Indian", "North Indian", "Biryani", "Chinese", "Desserts"];

export function RestaurantList({ token, profileKey, selectedId, onSelect }: RestaurantListProps) {
  const [query, setQuery] = useState("");
  const [cuisine, setCuisine] = useState("");
  const [minRating, setMinRating] = useState("");
  const [maxEta, setMaxEta] = useState("");
  const [maxPrice, setMaxPrice] = useState("");
  const [sort, setSort] = useState<"" | "rating" | "eta" | "price_band">("");
  const [openOnly, setOpenOnly] = useState(false);

  const [restaurants, setRestaurants] = useState<RestaurantSummary[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    let cancelled = false;
    setLoading(true);
    setError(null);

    apiClient
      .listRestaurants(token, {
        q: query.trim() || undefined,
        cuisine: cuisine.trim() || undefined,
        min_rating: minRating ? Number(minRating) : undefined,
        max_eta_minutes: maxEta ? Number(maxEta) : undefined,
        max_price: maxPrice ? Number(maxPrice) : undefined,
        sort: sort || undefined,
        open_only: openOnly,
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
  }, [token, profileKey, query, cuisine, minRating, maxEta, maxPrice, sort, openOnly]);

  return (
    <section className="space-y-4">
      <div className="bg-white rounded-xl border border-slate-200 p-4 space-y-3">
        <div className="flex items-center justify-between gap-2 flex-wrap">
          <div className="flex items-center gap-2">
            <Store className="w-5 h-5 text-orange-600" />
            <h2 className="font-semibold text-slate-900">Discover Restaurants</h2>
          </div>
          <select
            aria-label="Sort restaurants"
            value={sort}
            onChange={(e) => setSort(e.target.value as "" | "rating" | "eta" | "price_band")}
            className="px-2.5 py-1 text-xs border border-slate-300 rounded-lg bg-white"
          >
            <option value="">Sort: Default</option>
            <option value="rating">Top Rated</option>
            <option value="eta">Fastest ETA</option>
            <option value="price_band">Price: Low to High</option>
          </select>
        </div>

        <div className="flex flex-wrap gap-1.5" aria-label="Food categories">
          {CATEGORY_CHIPS.map((chip) => {
            const active = cuisine.toLowerCase() === chip.toLowerCase();
            return (
              <button
                key={chip || "all"}
                type="button"
                onClick={() => setCuisine(chip)}
                className={`px-3 py-1 rounded-full text-xs font-medium border transition ${
                  active
                    ? "bg-orange-600 text-white border-orange-600"
                    : "bg-slate-50 text-slate-700 border-slate-200 hover:bg-orange-50 hover:border-orange-200"
                }`}
              >
                {chip || "All"}
              </button>
            );
          })}
        </div>

        <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 gap-2.5">
          <label className="relative flex items-center">
            <Search className="w-4 h-4 text-slate-400 absolute left-3" />
            <input
              type="search"
              aria-label="Search restaurants"
              value={query}
              onChange={(e) => setQuery(e.target.value)}
              placeholder="Search restaurants or cuisine..."
              className="w-full pl-9 pr-3 py-1.5 text-sm border border-slate-300 rounded-lg"
            />
          </label>
          <input
            type="text"
            aria-label="Filter by cuisine"
            value={cuisine}
            onChange={(e) => setCuisine(e.target.value)}
            placeholder="Cuisine (e.g. South Indian)"
            className="px-3 py-1.5 text-sm border border-slate-300 rounded-lg"
          />
          <select
            aria-label="Minimum rating"
            value={minRating}
            onChange={(e) => setMinRating(e.target.value)}
            className="px-3 py-1.5 text-sm border border-slate-300 rounded-lg bg-white"
          >
            <option value="">Any rating</option>
            <option value="3.5">3.5+ ★</option>
            <option value="4.0">4.0+ ★</option>
            <option value="4.5">4.5+ ★</option>
          </select>
          <select
            aria-label="Maximum ETA"
            value={maxEta}
            onChange={(e) => setMaxEta(e.target.value)}
            className="px-3 py-1.5 text-sm border border-slate-300 rounded-lg bg-white"
          >
            <option value="">Any delivery time</option>
            <option value="25">Up to 25 mins</option>
            <option value="35">Up to 35 mins</option>
            <option value="45">Up to 45 mins</option>
          </select>
          <input
            type="number"
            aria-label="Maximum dish price"
            min={1}
            value={maxPrice}
            onChange={(e) => setMaxPrice(e.target.value)}
            placeholder="Max dish price (₹)"
            className="px-3 py-1.5 text-sm border border-slate-300 rounded-lg"
          />
          <label className="inline-flex items-center gap-2 text-sm text-slate-700 px-2">
            <input
              type="checkbox"
              checked={openOnly}
              onChange={(e) => setOpenOnly(e.target.checked)}
              className="rounded border-slate-300 text-orange-600"
            />
            Open only
          </label>
        </div>
      </div>

      {error && (
        <div role="alert" className="p-3 rounded-lg bg-red-50 border border-red-200 text-sm text-red-700">
          {error}
        </div>
      )}

      {loading ? (
        <div className="bg-white rounded-xl border border-slate-200 p-6 text-sm text-slate-500">
          Loading restaurants...
        </div>
      ) : restaurants.length === 0 ? (
        <div className="bg-white rounded-xl border border-slate-200 p-6 text-sm text-slate-500">
          No restaurants match your current filters and dietary profile.
        </div>
      ) : (
        <div className="grid grid-cols-1 md:grid-cols-2 gap-3">
          {restaurants.map((rest) => {
            const isSelected = selectedId === rest.id;
            return (
              <button
                key={rest.id}
                type="button"
                onClick={() => onSelect(rest)}
                className={`text-left bg-white rounded-xl border p-4 transition hover:border-orange-300 ${
                  isSelected ? "border-orange-500 ring-1 ring-orange-200" : "border-slate-200"
                }`}
              >
                <div className="flex items-start justify-between gap-2">
                  <div>
                    <h3 className="font-semibold text-slate-900">{rest.name}</h3>
                    <p className="text-xs text-slate-500">
                      {rest.cuisine} • {rest.city} • {"₹".repeat(Math.max(1, rest.price_band))}
                    </p>
                  </div>
                  <span
                    className={`shrink-0 px-2 py-0.5 rounded-full text-xs font-medium ${
                      rest.is_open
                        ? "bg-emerald-50 text-emerald-700"
                        : "bg-slate-100 text-slate-600"
                    }`}
                  >
                    {rest.is_open ? "Open" : "Closed"}
                  </span>
                </div>
                <p className="text-xs text-slate-600 mt-2 line-clamp-2">{rest.description}</p>
                <div className="flex flex-wrap items-center gap-3 mt-3 text-xs text-slate-600">
                  <span className="inline-flex items-center gap-1 font-medium text-amber-700">
                    <Star className="w-3.5 h-3.5 fill-amber-400 text-amber-400" />
                    {rest.rating}
                  </span>
                  {rest.estimated_eta_minutes !== null && (
                    <span className="inline-flex items-center gap-1">
                      <Clock className="w-3.5 h-3.5" />
                      {rest.estimated_eta_minutes} mins
                      {rest.eta_is_approximate ? " (approx)" : ""}
                    </span>
                  )}
                  <span className="text-slate-400">{rest.open_hours}</span>
                </div>
              </button>
            );
          })}
        </div>
      )}
    </section>
  );
}
