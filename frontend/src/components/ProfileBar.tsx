import React, { useState } from "react";
import { LogOut, MapPin, Pencil, Plus, ShieldAlert, Trash2, Utensils } from "lucide-react";
import { apiClient } from "../api/client";
import { useAuth } from "../context/AuthContext";
import type { AddressItem, DietType } from "../types/api";

export function ProfileBar() {
  const { token, user, updateProfile, logout } = useAuth();
  const [editing, setEditing] = useState(false);
  const [saving, setSaving] = useState(false);
  const [err, setErr] = useState<string | null>(null);
  const [addresses, setAddresses] = useState<AddressItem[]>([]);
  const [newLabel, setNewLabel] = useState("Home");
  const [newAddrLine, setNewAddrLine] = useState("");
  const [newAddrCity, setNewAddrCity] = useState(user?.city ?? "Bengaluru");

  const [diet, setDiet] = useState<DietType>(user?.diet ?? "veg");
  const [city, setCity] = useState(user?.city ?? "Bengaluru");
  const [allergensText, setAllergensText] = useState((user?.allergens ?? []).join(", "));
  const [budget, setBudget] = useState(user?.default_budget ? String(user.default_budget) : "");
  const [address, setAddress] = useState(user?.delivery_address ?? "");

  if (!user) return null;

  const openEdit = () => {
    setDiet(user.diet);
    setCity(user.city);
    setAllergensText(user.allergens.join(", "));
    setBudget(user.default_budget ? String(user.default_budget) : "");
    setAddress(user.delivery_address ?? "");
    setNewAddrCity(user.city);
    setErr(null);
    setEditing(true);
    if (token) {
      apiClient
        .listAddresses(token)
        .then((rows) => {
          if (Array.isArray(rows)) setAddresses(rows);
        })
        .catch(() => {
          // Optional if migration not applied yet
        });
    }
  };

  const handleAddAddress = async () => {
    if (!token || !newAddrLine.trim() || !newAddrCity.trim()) return;
    setErr(null);
    try {
      const created = await apiClient.createAddress(token, {
        label: newLabel.trim() || "Home",
        address_line: newAddrLine.trim(),
        city: newAddrCity.trim(),
      });
      setAddresses((prev) => [created, ...prev]);
      setNewAddrLine("");
    } catch (e) {
      setErr(e instanceof Error ? e.message : "Failed to save address.");
    }
  };

  const handleSetDefault = async (addressId: string) => {
    if (!token) return;
    try {
      await apiClient.setDefaultAddress(token, addressId);
      setAddresses((prev) => prev.map((a) => ({ ...a, is_default: a.id === addressId })));
    } catch (e) {
      setErr(e instanceof Error ? e.message : "Failed to update default address.");
    }
  };

  const handleDeleteAddress = async (addressId: string) => {
    if (!token) return;
    try {
      await apiClient.deleteAddress(token, addressId);
      setAddresses((prev) => prev.filter((a) => a.id !== addressId));
    } catch (e) {
      setErr(e instanceof Error ? e.message : "Failed to delete address.");
    }
  };

  const handleSave = async (e: React.FormEvent) => {
    e.preventDefault();
    setSaving(true);
    setErr(null);
    try {
      await updateProfile({
        diet,
        city,
        allergens: allergensText
          .split(",")
          .map((s) => s.trim())
          .filter(Boolean),
        default_budget: budget ? Number(budget) : undefined,
        delivery_address: address || undefined,
      });
      setEditing(false);
    } catch (e) {
      setErr(e instanceof Error ? e.message : "Failed to update profile.");
    } finally {
      setSaving(false);
    }
  };

  return (
    <header className="bg-white border-b border-slate-200 px-4 py-3">
      <div className="max-w-7xl mx-auto flex flex-wrap items-center justify-between gap-3">
        <div className="flex flex-wrap items-center gap-3 text-sm">
          <span className="font-bold text-orange-600 text-base">Twiggy Genie</span>
          <span className="inline-flex items-center gap-1 px-2.5 py-0.5 rounded-full bg-slate-100 text-slate-700">
            <MapPin className="w-3.5 h-3.5" /> {user.city}
          </span>
          <span className="inline-flex items-center gap-1 px-2.5 py-0.5 rounded-full bg-emerald-50 text-emerald-700 capitalize">
            <Utensils className="w-3.5 h-3.5" /> {user.diet}
          </span>
          {user.allergens.length > 0 && (
            <span className="inline-flex items-center gap-1 px-2.5 py-0.5 rounded-full bg-amber-50 text-amber-800">
              <ShieldAlert className="w-3.5 h-3.5" /> No {user.allergens.join(", ")}
            </span>
          )}
          {user.default_budget && (
            <span className="text-slate-600">Budget: ₹{user.default_budget}</span>
          )}
        </div>

        <div className="flex items-center gap-2">
          <button
            type="button"
            onClick={openEdit}
            className="inline-flex items-center gap-1 px-3 py-1.5 text-xs font-medium rounded-lg border border-slate-300 hover:bg-slate-50"
          >
            <Pencil className="w-3.5 h-3.5" /> Edit Profile
          </button>
          <button
            type="button"
            onClick={logout}
            className="inline-flex items-center gap-1 px-3 py-1.5 text-xs font-medium rounded-lg text-red-600 border border-red-200 hover:bg-red-50"
          >
            <LogOut className="w-3.5 h-3.5" /> Logout
          </button>
        </div>
      </div>

      {editing && (
        <div className="fixed inset-0 bg-black/40 flex items-center justify-center p-4 z-50">
          <form
            onSubmit={handleSave}
            className="w-full max-w-md bg-white rounded-xl p-5 shadow-xl space-y-3"
          >
            <h2 className="font-semibold text-slate-900">Edit Profile</h2>
            {err && <p className="text-xs text-red-600">{err}</p>}
            <div className="grid grid-cols-2 gap-3">
              <div>
                <label className="block text-xs font-medium text-slate-700 mb-1">City</label>
                <input
                  value={city}
                  onChange={(e) => setCity(e.target.value)}
                  className="w-full px-3 py-1.5 border rounded-lg text-sm"
                  required
                />
              </div>
              <div>
                <label className="block text-xs font-medium text-slate-700 mb-1">Diet</label>
                <select
                  value={diet}
                  onChange={(e) => setDiet(e.target.value as DietType)}
                  className="w-full px-3 py-1.5 border rounded-lg text-sm bg-white"
                >
                  <option value="veg">Veg</option>
                  <option value="jain">Jain</option>
                  <option value="eggetarian">Eggetarian</option>
                  <option value="nonveg">Non-Veg</option>
                </select>
              </div>
            </div>
            <div>
              <label className="block text-xs font-medium text-slate-700 mb-1">Allergens</label>
              <input
                value={allergensText}
                onChange={(e) => setAllergensText(e.target.value)}
                className="w-full px-3 py-1.5 border rounded-lg text-sm"
                placeholder="peanut, dairy"
              />
            </div>
            <div>
              <label className="block text-xs font-medium text-slate-700 mb-1">Default Budget (₹)</label>
              <input
                type="number"
                min={1}
                value={budget}
                onChange={(e) => setBudget(e.target.value)}
                className="w-full px-3 py-1.5 border rounded-lg text-sm"
              />
            </div>
            <div>
              <label className="block text-xs font-medium text-slate-700 mb-1">Delivery Address</label>
              <input
                value={address}
                onChange={(e) => setAddress(e.target.value)}
                className="w-full px-3 py-1.5 border rounded-lg text-sm"
                placeholder="123 MG Road, Bengaluru"
              />
            </div>

            <div className="pt-2 border-t border-slate-100 space-y-2">
              <p className="text-xs font-medium text-slate-700">Saved Addresses</p>
              {addresses.length > 0 && (
                <ul className="space-y-1.5 max-h-28 overflow-y-auto">
                  {addresses.map((a) => (
                    <li
                      key={a.id}
                      className="flex items-center justify-between gap-2 text-xs bg-slate-50 rounded-lg px-2.5 py-1.5"
                    >
                      <span className="truncate">
                        <strong className="text-slate-800">{a.label}:</strong> {a.address_line}, {a.city}
                      </span>
                      <div className="flex items-center gap-1.5 shrink-0">
                        {a.is_default ? (
                          <span className="px-1.5 py-0.5 rounded bg-emerald-50 text-emerald-700 text-[10px] font-medium">
                            Default
                          </span>
                        ) : (
                          <button
                            type="button"
                            onClick={() => void handleSetDefault(a.id)}
                            className="text-orange-600 hover:underline text-[10px]"
                          >
                            Set Default
                          </button>
                        )}
                        <button
                          type="button"
                          aria-label={`Delete ${a.label}`}
                          onClick={() => void handleDeleteAddress(a.id)}
                          className="text-red-500 hover:text-red-700"
                        >
                          <Trash2 className="w-3.5 h-3.5" />
                        </button>
                      </div>
                    </li>
                  ))}
                </ul>
              )}
              <div className="grid grid-cols-3 gap-1.5">
                <input
                  value={newLabel}
                  onChange={(e) => setNewLabel(e.target.value)}
                  placeholder="Label"
                  className="px-2 py-1 border rounded text-xs"
                />
                <input
                  value={newAddrLine}
                  onChange={(e) => setNewAddrLine(e.target.value)}
                  placeholder="New address line"
                  className="col-span-2 px-2 py-1 border rounded text-xs"
                />
              </div>
              <div className="flex gap-1.5">
                <input
                  value={newAddrCity}
                  onChange={(e) => setNewAddrCity(e.target.value)}
                  placeholder="City"
                  className="flex-1 px-2 py-1 border rounded text-xs"
                />
                <button
                  type="button"
                  onClick={() => void handleAddAddress()}
                  className="inline-flex items-center gap-1 px-2.5 py-1 rounded border border-orange-300 text-orange-700 bg-orange-50 text-xs font-medium hover:bg-orange-100"
                >
                  <Plus className="w-3 h-3" /> Add Address
                </button>
              </div>
            </div>
            <div className="flex justify-end gap-2 pt-2">
              <button
                type="button"
                onClick={() => setEditing(false)}
                className="px-3 py-1.5 text-sm rounded-lg border"
              >
                Cancel
              </button>
              <button
                type="submit"
                disabled={saving}
                className="px-4 py-1.5 text-sm rounded-lg bg-orange-600 text-white font-medium"
              >
                {saving ? "Saving..." : "Save"}
              </button>
            </div>
          </form>
        </div>
      )}
    </header>
  );
}
