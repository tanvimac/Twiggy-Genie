import { useEffect, useState } from "react";
import { AlertTriangle, CheckCircle2, Minus, Plus, ShoppingCart, Trash2 } from "lucide-react";
import type { CartResponse, OrderPreviewResponse, OrderResponse } from "../types/api";

interface CartPanelProps {
  cart: CartResponse | null;
  loading: boolean;
  mutating: boolean;
  cartError: string | null;
  preview: OrderPreviewResponse | null;
  previewing: boolean;
  previewError: string | null;
  placing: boolean;
  placeError: string | null;
  lastOrder: OrderResponse | null;
  onUpdateQty: (itemId: string, quantity: number) => Promise<void>;
  onRemoveItem: (itemId: string) => Promise<void>;
  onClearCart: () => Promise<void>;
  onPreviewOrder: () => Promise<void>;
  onPlaceOrder: (confirmationId: string, extraConfirmed: boolean) => Promise<void>;
  onDismissPreview: () => void;
}

export function CartPanel({
  cart,
  loading,
  mutating,
  cartError,
  preview,
  previewing,
  previewError,
  placing,
  placeError,
  lastOrder,
  onUpdateQty,
  onRemoveItem,
  onClearCart,
  onPreviewOrder,
  onPlaceOrder,
  onDismissPreview,
}: CartPanelProps) {
  const [normalApproved, setNormalApproved] = useState(false);
  const [nowMs, setNowMs] = useState(() => Date.now());

  useEffect(() => {
    setNormalApproved(false);
    setNowMs(Date.now());
  }, [preview?.confirmation_id]);

  useEffect(() => {
    if (!preview) return;
    const id = window.setInterval(() => setNowMs(Date.now()), 1000);
    return () => window.clearInterval(id);
  }, [preview]);

  const expiresAtMs = preview ? new Date(preview.expires_at).getTime() : 0;
  const isExpired = preview ? nowMs >= expiresAtMs : false;
  const items = cart?.items ?? [];

  return (
    <aside className="bg-white rounded-xl border border-slate-200 p-4 space-y-4 lg:sticky lg:top-4">
      <div className="flex items-center justify-between">
        <div className="flex items-center gap-2">
          <ShoppingCart className="w-5 h-5 text-orange-600" />
          <h2 className="font-semibold text-slate-900">Your Cart</h2>
        </div>
        {items.length > 0 && (
          <button
            type="button"
            disabled={mutating || placing}
            onClick={onClearCart}
            className="text-xs text-red-600 hover:underline disabled:opacity-50"
          >
            Clear Cart
          </button>
        )}
      </div>

      {cartError && (
        <div
          role="alert"
          className="p-3 rounded-lg bg-red-50 border border-red-200 text-xs text-red-700 space-y-2"
        >
          <p>{cartError}</p>
          {items.length > 0 && (
            <button
              type="button"
              disabled={mutating}
              onClick={onClearCart}
              className="px-2.5 py-1 rounded bg-white border border-red-300 text-red-700 font-medium hover:bg-red-100 disabled:opacity-50"
            >
              Clear Cart
            </button>
          )}
        </div>
      )}

      {loading ? (
        <p className="text-sm text-slate-500">Loading cart...</p>
      ) : items.length === 0 ? (
        <p className="text-sm text-slate-500">Your cart is empty. Add dishes from a restaurant menu.</p>
      ) : (
        <div className="space-y-3">
          {cart?.restaurant_id && (
            <p className="text-xs text-slate-500">
              Restaurant: <span className="font-medium text-slate-700">{cart.restaurant_id}</span>
            </p>
          )}

          <div className="divide-y divide-slate-100">
            {items.map((item) => (
              <div key={item.id} className="py-2.5 flex items-center justify-between gap-2">
                <div className="min-w-0">
                  <p className="text-sm font-medium text-slate-900 truncate">{item.dish_name}</p>
                  <p className="text-xs text-slate-500">
                    ₹{item.unit_price} × {item.quantity} = ₹{item.line_total}
                  </p>
                </div>
                <div className="flex items-center gap-1 shrink-0">
                  <button
                    type="button"
                    aria-label={`Decrease quantity of ${item.dish_name}`}
                    disabled={mutating || placing || item.quantity <= 1}
                    onClick={() => onUpdateQty(item.id, item.quantity - 1)}
                    className="p-1 rounded border border-slate-200 hover:bg-slate-50 disabled:opacity-40"
                  >
                    <Minus className="w-3.5 h-3.5" />
                  </button>
                  <span className="w-6 text-center text-xs font-medium">{item.quantity}</span>
                  <button
                    type="button"
                    aria-label={`Increase quantity of ${item.dish_name}`}
                    disabled={mutating || placing || item.quantity >= 50}
                    onClick={() => onUpdateQty(item.id, item.quantity + 1)}
                    className="p-1 rounded border border-slate-200 hover:bg-slate-50 disabled:opacity-40"
                  >
                    <Plus className="w-3.5 h-3.5" />
                  </button>
                  <button
                    type="button"
                    aria-label={`Remove ${item.dish_name}`}
                    disabled={mutating || placing}
                    onClick={() => onRemoveItem(item.id)}
                    className="p-1 rounded text-red-600 hover:bg-red-50 disabled:opacity-40 ml-1"
                  >
                    <Trash2 className="w-3.5 h-3.5" />
                  </button>
                </div>
              </div>
            ))}
          </div>

          <div className="flex items-center justify-between pt-2 border-t border-slate-200 text-sm font-semibold">
            <span>Subtotal</span>
            <span>₹{cart?.subtotal}</span>
          </div>

          {!preview && (
            <button
              type="button"
              disabled={previewing || mutating || placing}
              onClick={onPreviewOrder}
              className="w-full py-2.5 px-4 rounded-lg bg-orange-600 hover:bg-orange-700 disabled:opacity-50 text-white text-sm font-medium"
            >
              {previewing ? "Generating preview..." : "Preview Order"}
            </button>
          )}
        </div>
      )}

      {previewError && (
        <div role="alert" className="p-3 rounded-lg bg-red-50 border border-red-200 text-xs text-red-700">
          {previewError}
        </div>
      )}

      {preview && (
        <div className="rounded-xl border border-orange-200 bg-orange-50/60 p-3 space-y-3">
          <div className="flex items-center justify-between">
            <h3 className="text-sm font-semibold text-slate-900">Order Preview</h3>
            <button
              type="button"
              disabled={placing}
              onClick={onDismissPreview}
              className="text-xs text-slate-500 hover:underline disabled:opacity-50"
            >
              Cancel
            </button>
          </div>
          <p className="text-xs text-slate-700 font-medium">{preview.restaurant_name}</p>
          <ul className="text-xs text-slate-600 space-y-1">
            {preview.items.map((item) => (
              <li key={item.dish_id} className="flex justify-between">
                <span>
                  {item.quantity}× {item.dish_name}
                </span>
                <span>₹{item.line_total}</span>
              </li>
            ))}
          </ul>
          <div className="pt-2 border-t border-orange-200 space-y-1 text-xs">
            <div className="flex justify-between font-semibold text-slate-900">
              <span>Total</span>
              <span>₹{preview.total_amount}</span>
            </div>
            <div className="flex justify-between text-slate-600">
              <span>Estimated ETA</span>
              <span>
                {preview.estimated_eta_minutes} mins
                {preview.eta_is_approximate ? " (approx)" : ""}
              </span>
            </div>
            <div className="flex justify-between text-slate-600">
              <span>Expires at</span>
              <span>{new Date(preview.expires_at).toLocaleTimeString()}</span>
            </div>
          </div>

          {isExpired && (
            <div role="alert" className="p-2 rounded bg-amber-50 border border-amber-200 text-xs text-amber-800 space-y-1">
              <p>This preview has expired. Please generate a fresh preview.</p>
              <button
                type="button"
                disabled={previewing}
                onClick={onPreviewOrder}
                className="underline font-medium"
              >
                Refresh Preview
              </button>
            </div>
          )}

          {placeError && (
            <div role="alert" className="p-2 rounded bg-red-50 border border-red-200 text-xs text-red-700">
              {placeError}
            </div>
          )}

          {!preview.requires_extra_confirmation ? (
            <button
              type="button"
              disabled={isExpired || placing}
              onClick={() => onPlaceOrder(preview.confirmation_id, false)}
              className="w-full py-2 px-3 rounded-lg bg-emerald-600 hover:bg-emerald-700 disabled:opacity-50 text-white text-xs font-medium"
            >
              {placing ? "Placing order..." : "Confirm & Place Order"}
            </button>
          ) : !normalApproved ? (
            <div className="space-y-2">
              <div className="flex items-start gap-1.5 text-xs text-amber-800 bg-amber-50 p-2 rounded border border-amber-200">
                <AlertTriangle className="w-4 h-4 shrink-0 mt-0.5" />
                <span>
                  This order exceeds ₹2,000 and requires two separate explicit confirmations.
                </span>
              </div>
              <button
                type="button"
                disabled={isExpired || placing}
                onClick={() => setNormalApproved(true)}
                className="w-full py-2 px-3 rounded-lg bg-amber-600 hover:bg-amber-700 disabled:opacity-50 text-white text-xs font-medium"
              >
                Approve Order Details (Step 1 of 2)
              </button>
            </div>
          ) : (
            <button
              type="button"
              disabled={isExpired || placing}
              onClick={() => onPlaceOrder(preview.confirmation_id, true)}
              className="w-full py-2 px-3 rounded-lg bg-emerald-600 hover:bg-emerald-700 disabled:opacity-50 text-white text-xs font-medium"
            >
              {placing
                ? "Placing order..."
                : "Confirm High-Value Order (> ₹2,000) (Step 2 of 2)"}
            </button>
          )}
        </div>
      )}

      {lastOrder && (
        <div
          role="status"
          className="rounded-xl border border-emerald-200 bg-emerald-50 p-3 text-xs text-emerald-900 space-y-1"
        >
          <div className="flex items-center gap-1.5 font-semibold">
            <CheckCircle2 className="w-4 h-4 text-emerald-600" />
            Order Placed
          </div>
          <p>Order ID: {lastOrder.id}</p>
          <p>Status: {lastOrder.status}</p>
          <p>Total: ₹{lastOrder.total_amount}</p>
        </div>
      )}
    </aside>
  );
}
