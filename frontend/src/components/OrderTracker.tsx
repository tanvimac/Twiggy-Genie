import React, { useEffect, useState } from "react";
import { CheckCircle2, Clock, PackageCheck, RefreshCw, Search, XCircle } from "lucide-react";
import { apiClient } from "../api/client";
import type { OrderResponse } from "../types/api";

interface OrderTrackerProps {
  token: string;
  order: OrderResponse | null;
  onOrderLoaded: (order: OrderResponse) => void;
}

const LIFECYCLE_STEPS = [
  "PLACED",
  "ACCEPTED",
  "PREPARING",
  "OUT_FOR_DELIVERY",
  "DELIVERED",
] as const;

const STEP_LABELS: Record<string, string> = {
  PLACED: "Placed",
  ACCEPTED: "Accepted",
  PREPARING: "Preparing",
  OUT_FOR_DELIVERY: "Out for delivery",
  DELIVERED: "Delivered",
  CANCELLED: "Cancelled",
};

export function OrderTracker({ token, order, onOrderLoaded }: OrderTrackerProps) {
  const [lookupId, setLookupId] = useState("");
  const [history, setHistory] = useState<OrderResponse[]>([]);
  const [loading, setLoading] = useState(false);
  const [cancelling, setCancelling] = useState(false);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    let cancelled = false;
    apiClient
      .listOrders(token)
      .then((rows) => {
        if (!cancelled && Array.isArray(rows)) setHistory(rows);
      })
      .catch(() => {
        // Order history is optional; keep lookup working even if list returns error in older mocks
      });
    return () => {
      cancelled = true;
    };
  }, [token, order?.id, order?.status]);

  const fetchOrderById = async (orderId: string) => {
    const trimmed = orderId.trim();
    if (!trimmed || loading) return;
    setLoading(true);
    setError(null);
    try {
      const data = await apiClient.getOrder(token, trimmed);
      onOrderLoaded(data);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to load order.");
    } finally {
      setLoading(false);
    }
  };

  const handleLookup = (e: React.FormEvent) => {
    e.preventDefault();
    void fetchOrderById(lookupId);
  };

  const handleCancel = async () => {
    if (!order || cancelling) return;
    setCancelling(true);
    setError(null);
    try {
      const updated = await apiClient.cancelOrder(token, order.id);
      onOrderLoaded(updated);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to cancel order.");
    } finally {
      setCancelling(false);
    }
  };

  const currentIdx = order ? LIFECYCLE_STEPS.indexOf(order.status as (typeof LIFECYCLE_STEPS)[number]) : -1;
  const isCancelled = order?.status === "CANCELLED";
  const canCancel = order?.status === "PLACED" || order?.status === "ACCEPTED";

  return (
    <section className="bg-white rounded-xl border border-slate-200 p-4 space-y-4">
      <div className="flex items-center justify-between gap-2">
        <div className="flex items-center gap-2">
          <PackageCheck className="w-5 h-5 text-orange-600" />
          <h2 className="font-semibold text-slate-900">Order Tracking</h2>
        </div>
        {order && (
          <button
            type="button"
            disabled={loading}
            onClick={() => void fetchOrderById(order.id)}
            className="inline-flex items-center gap-1 px-2.5 py-1 text-xs rounded-lg border border-slate-200 hover:bg-slate-50 disabled:opacity-50"
          >
            <RefreshCw className={`w-3.5 h-3.5 ${loading ? "animate-spin" : ""}`} />
            Refresh Status
          </button>
        )}
      </div>

      <form onSubmit={handleLookup} className="flex gap-2">
        <label className="relative flex-1 flex items-center">
          <Search className="w-3.5 h-3.5 text-slate-400 absolute left-2.5" />
          <input
            type="text"
            aria-label="Track order ID"
            value={lookupId}
            onChange={(e) => setLookupId(e.target.value)}
            placeholder="Paste order ID to track..."
            className="w-full pl-8 pr-2.5 py-1.5 text-xs border border-slate-300 rounded-lg"
          />
        </label>
        <button
          type="submit"
          disabled={loading || !lookupId.trim()}
          className="px-3 py-1.5 text-xs font-medium rounded-lg border border-slate-300 hover:bg-slate-50 disabled:opacity-50"
        >
          Track
        </button>
      </form>

      {error && (
        <div role="alert" className="p-2.5 rounded-lg bg-red-50 border border-red-200 text-xs text-red-700">
          {error}
        </div>
      )}

      {!order ? (
        <div className="space-y-2">
          <p className="text-xs text-slate-500">
            No active order selected. Place an order or enter an Order ID above to track it.
          </p>
          {history.length > 0 && (
            <div className="space-y-1 pt-2 border-t border-slate-100">
              <p className="text-[11px] font-medium text-slate-500">Recent Orders</p>
              {history.slice(0, 5).map((item) => (
                <button
                  key={item.id}
                  type="button"
                  onClick={() => onOrderLoaded(item)}
                  className="w-full text-left px-2.5 py-1.5 rounded-lg border border-slate-200 hover:bg-slate-50 text-xs flex items-center justify-between"
                >
                  <span className="truncate font-medium text-slate-800">
                    {item.restaurant_id} • ₹{item.total_amount}
                  </span>
                  <span className="text-[11px] text-slate-500 ml-2">{item.status}</span>
                </button>
              ))}
            </div>
          )}
        </div>
      ) : (
        <div className="space-y-3">
          <div className="text-xs space-y-1 bg-slate-50 rounded-lg p-3">
            <div className="flex items-center justify-between gap-2">
              <span className="font-semibold text-slate-900">
                {STEP_LABELS[order.status] ?? order.status}
              </span>
              <span className="inline-flex items-center gap-1 text-slate-600">
                <Clock className="w-3 h-3" /> ETA {order.eta_minutes} mins
              </span>
            </div>
            <p className="text-slate-600 break-all">Order ID: {order.id}</p>
            <p className="text-slate-600">
              Restaurant: {order.restaurant_id} • Total: ₹{order.total_amount}
            </p>
          </div>

          {isCancelled ? (
            <div className="flex items-center gap-2 p-2.5 rounded-lg bg-red-50 border border-red-200 text-xs text-red-800">
              <XCircle className="w-4 h-4 shrink-0" />
              <span>This order has been cancelled.</span>
            </div>
          ) : (
            <ol className="space-y-2" aria-label="Order lifecycle timeline">
              {LIFECYCLE_STEPS.map((step, idx) => {
                const done = currentIdx >= idx;
                return (
                  <li key={step} className="flex items-center gap-2 text-xs">
                    <CheckCircle2
                      className={`w-4 h-4 shrink-0 ${
                        done ? "text-emerald-600" : "text-slate-300"
                      }`}
                    />
                    <span className={done ? "font-medium text-slate-900" : "text-slate-400"}>
                      {STEP_LABELS[step]}
                    </span>
                  </li>
                );
              })}
            </ol>
          )}

          <div className="border-t border-slate-100 pt-2">
            <p className="text-[11px] font-medium text-slate-500 mb-1">Items</p>
            <ul className="text-xs text-slate-700 space-y-1">
              {order.items.map((item) => (
                <li key={item.id} className="flex justify-between">
                  <span>
                    {item.quantity}× {item.dish_name}
                  </span>
                  <span>₹{item.unit_price}</span>
                </li>
              ))}
            </ul>
          </div>

          {canCancel && (
            <button
              type="button"
              disabled={cancelling}
              onClick={() => void handleCancel()}
              className="w-full py-2 px-3 rounded-lg border border-red-200 text-red-600 hover:bg-red-50 text-xs font-medium disabled:opacity-50"
            >
              {cancelling ? "Cancelling..." : "Cancel Order"}
            </button>
          )}
        </div>
      )}
    </section>
  );
}
