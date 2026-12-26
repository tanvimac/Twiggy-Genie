import React, { useRef, useState } from "react";
import {
  Bot,
  ChefHat,
  Eye,
  EyeOff,
  Loader2,
  Lock,
  Mail,
  Package,
  Sparkles,
  Utensils,
} from "lucide-react";
import { useAuth } from "../context/AuthContext";
import type { DietType } from "../types/api";

type AuthTab = "login" | "register";

const EMAIL_PATTERN = /^[^\s@]+@[^\s@]+\.[^\s@]+$/;

export function AuthModal() {
  const { login, register, error, clearError } = useAuth();
  const [tab, setTab] = useState<AuthTab>("login");
  const [submitting, setSubmitting] = useState(false);
  const submittingRef = useRef(false);
  const [localError, setLocalError] = useState<string | null>(null);
  const [infoMessage, setInfoMessage] = useState<string | null>(null);

  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [showPassword, setShowPassword] = useState(false);
  const [rememberMe, setRememberMe] = useState(false);
  const [city, setCity] = useState("Bengaluru");
  const [diet, setDiet] = useState<DietType>("veg");
  const [allergensText, setAllergensText] = useState("peanut");
  const [budget, setBudget] = useState("300");

  const parseAllergens = () =>
    allergensText
      .split(",")
      .map((s) => s.trim())
      .filter(Boolean);

  const switchTab = (next: AuthTab) => {
    setTab(next);
    setLocalError(null);
    setInfoMessage(null);
    clearError();
  };

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    if (submittingRef.current) return;

    setLocalError(null);
    setInfoMessage(null);
    clearError();

    const trimmedEmail = email.trim();
    if (!trimmedEmail || !password) {
      setLocalError("Email and password are required.");
      return;
    }
    if (!EMAIL_PATTERN.test(trimmedEmail)) {
      setLocalError("Enter a valid email address.");
      return;
    }
    if (tab === "register" && password.length < 8) {
      setLocalError("Password must be at least 8 characters long.");
      return;
    }

    submittingRef.current = true;
    setSubmitting(true);
    try {
      if (tab === "login") {
        await login({ email: trimmedEmail, password }, rememberMe);
      } else {
        await register({
          email: trimmedEmail,
          password,
          city: city.trim(),
          diet,
          allergens: parseAllergens(),
          default_budget: Number(budget) || undefined,
        });
      }
    } catch (err) {
      setLocalError(
        err instanceof Error ? err.message : "Something went wrong. Please try again.",
      );
    } finally {
      submittingRef.current = false;
      setSubmitting(false);
    }
  };

  const displayError = localError || error;

  return (
    <div className="min-h-screen flex flex-col bg-stone-950">
      {/* Top Navbar */}
      <header className="bg-white border-b border-slate-200 px-4 sm:px-8 py-3">
        <div className="max-w-7xl mx-auto flex items-center justify-between gap-4">
          <div className="flex items-center gap-2">
            <ChefHat className="w-7 h-7 text-orange-600" />
            <span className="text-xl font-extrabold tracking-tight text-slate-900">
              Twiggy <span className="text-orange-600">Genie</span>
            </span>
          </div>

          <div className="flex items-center gap-2">
            <button
              type="button"
              onClick={() => switchTab("login")}
              className={`px-4 py-1.5 rounded-full text-xs sm:text-sm font-semibold border transition ${
                tab === "login"
                  ? "border-orange-600 text-orange-600 bg-orange-50"
                  : "border-orange-500 text-orange-600 hover:bg-orange-50"
              }`}
            >
              Login
            </button>
            <button
              type="button"
              onClick={() => switchTab("register")}
              className="px-4 py-1.5 rounded-full text-xs sm:text-sm font-semibold bg-orange-600 hover:bg-orange-700 text-white shadow-sm transition"
            >
              Sign Up
            </button>
          </div>
        </div>
      </header>

      {/* Main Hero Section */}
      <main className="relative flex-1 flex items-center justify-center overflow-hidden px-4 sm:px-8 py-8 sm:py-12">
        {/* Warm dark food-atmosphere backdrop */}
        <div
          aria-hidden="true"
          className="absolute inset-0 bg-[radial-gradient(circle_at_55%_55%,rgba(234,88,12,0.55),rgba(120,53,15,0.45)_38%,rgba(12,10,9,0.98)_78%)]"
        />

        <div className="relative z-10 w-full max-w-6xl mx-auto grid grid-cols-1 lg:grid-cols-12 gap-8 lg:gap-10 items-center">
          {/* Left Hero Copy */}
          <div className="lg:col-span-7 text-white space-y-5">
            <div className="inline-flex items-center gap-1.5 px-3.5 py-1.5 rounded-full bg-orange-100 text-orange-700 text-xs font-semibold shadow-sm">
              <Sparkles className="w-3.5 h-3.5" />
              AI-Powered Food Delivery
            </div>

            <h1 className="text-4xl sm:text-5xl font-extrabold leading-tight tracking-tight">
              Food Delivery
              <br />
              Smarter with
              <br />
              <span className="text-orange-500 underline decoration-orange-500/80 decoration-4 underline-offset-8">
                Twiggy Genie
              </span>
            </h1>

            <p className="text-sm sm:text-base text-orange-50/85 max-w-md pt-2">
              Discover restaurants, get personalized recommendations, and order your favorite food
              with AI.
            </p>

            <ul className="space-y-3 pt-2 text-sm sm:text-base font-medium text-white">
              <li className="flex items-center gap-3">
                <span className="w-9 h-9 rounded-full bg-orange-600 flex items-center justify-center shrink-0">
                  <Utensils className="w-4 h-4 text-white" />
                </span>
                100+ Restaurants
              </li>
              <li className="flex items-center gap-3">
                <span className="w-9 h-9 rounded-full bg-orange-600 flex items-center justify-center shrink-0">
                  <Bot className="w-4 h-4 text-white" />
                </span>
                AI Food Assistant (Genie)
              </li>
              <li className="flex items-center gap-3">
                <span className="w-9 h-9 rounded-full bg-orange-600 flex items-center justify-center shrink-0">
                  <Package className="w-4 h-4 text-white" />
                </span>
                Real-time Order Tracking
              </li>
            </ul>
          </div>

          {/* Right Auth Card */}
          <div className="lg:col-span-5 w-full max-w-md mx-auto bg-white rounded-3xl shadow-2xl p-6 sm:p-8">
            <div className="text-center mb-6">
              <ChefHat className="w-9 h-9 text-orange-600 mx-auto mb-2" />
              <h2 className="text-2xl font-extrabold text-slate-900">
                {tab === "login" ? "Welcome Back 👋" : "Create Account"}
              </h2>
              <p className="text-sm text-slate-500 mt-1">
                {tab === "login"
                  ? "Login to your Twiggy Genie account"
                  : "Sign up to start ordering with Twiggy Genie"}
              </p>
            </div>

            {displayError && (
              <div
                role="alert"
                className="mb-4 p-3 rounded-xl bg-red-50 border border-red-200 text-sm text-red-700"
              >
                {displayError}
              </div>
            )}

            {infoMessage && (
              <div
                role="status"
                className="mb-4 p-3 rounded-xl bg-amber-50 border border-amber-200 text-xs text-amber-800"
              >
                {infoMessage}
              </div>
            )}

            <form onSubmit={handleSubmit} noValidate className="space-y-3.5">
              <div className="border border-slate-200 rounded-xl px-3.5 py-2 flex items-center gap-3 focus-within:border-orange-500 focus-within:ring-2 focus-within:ring-orange-100 transition">
                <Mail className="w-4 h-4 text-slate-500 shrink-0" />
                <div className="flex-1 min-w-0">
                  <label className="block text-[11px] font-medium text-slate-500 leading-tight">
                    Email Address
                  </label>
                  <input
                    type="email"
                    autoComplete="email"
                    required
                    value={email}
                    onChange={(e) => setEmail(e.target.value)}
                    placeholder="you@example.com"
                    className="w-full text-sm text-slate-900 bg-transparent focus:outline-none"
                  />
                </div>
              </div>

              <div className="border border-slate-200 rounded-xl px-3.5 py-2 flex items-center gap-3 focus-within:border-orange-500 focus-within:ring-2 focus-within:ring-orange-100 transition">
                <Lock className="w-4 h-4 text-slate-500 shrink-0" />
                <div className="flex-1 min-w-0">
                  <label className="block text-[11px] font-medium text-slate-500 leading-tight">
                    Password
                  </label>
                  <input
                    type={showPassword ? "text" : "password"}
                    autoComplete={tab === "login" ? "current-password" : "new-password"}
                    required
                    minLength={tab === "register" ? 8 : 1}
                    value={password}
                    onChange={(e) => setPassword(e.target.value)}
                    placeholder="••••••••"
                    className="w-full text-sm text-slate-900 bg-transparent focus:outline-none"
                  />
                </div>
                <button
                  type="button"
                  aria-label={showPassword ? "Hide password" : "Show password"}
                  onClick={() => setShowPassword((prev) => !prev)}
                  className="p-1 text-slate-500 hover:text-slate-800 shrink-0"
                >
                  {showPassword ? <EyeOff className="w-4 h-4" /> : <Eye className="w-4 h-4" />}
                </button>
              </div>

              {tab === "login" && (
                <div className="flex items-center justify-between text-xs pt-0.5">
                  <label className="inline-flex items-center gap-2 text-slate-700 cursor-pointer font-medium">
                    <input
                      type="checkbox"
                      checked={rememberMe}
                      onChange={(e) => setRememberMe(e.target.checked)}
                      className="rounded border-slate-300 text-orange-600 focus:ring-orange-500"
                    />
                    Remember me
                  </label>
                  <button
                    type="button"
                    onClick={() =>
                      setInfoMessage(
                        "Password reset emails are not configured in this local zero-cost build. Please create a new account if needed.",
                      )
                    }
                    className="text-orange-600 font-semibold hover:underline"
                  >
                    Forgot Password?
                  </button>
                </div>
              )}

              {tab === "register" && (
                <div className="space-y-3 pt-1">
                  <div className="grid grid-cols-2 gap-2.5">
                    <div>
                      <label className="block text-[11px] font-medium text-slate-600 mb-1">
                        City
                      </label>
                      <input
                        type="text"
                        required
                        value={city}
                        onChange={(e) => setCity(e.target.value)}
                        className="w-full px-3 py-2 border border-slate-200 rounded-xl text-sm focus:outline-none focus:border-orange-500"
                      />
                    </div>
                    <div>
                      <label className="block text-[11px] font-medium text-slate-600 mb-1">
                        Diet
                      </label>
                      <select
                        value={diet}
                        onChange={(e) => setDiet(e.target.value as DietType)}
                        className="w-full px-3 py-2 border border-slate-200 rounded-xl text-sm bg-white focus:outline-none focus:border-orange-500"
                      >
                        <option value="veg">Veg</option>
                        <option value="jain">Jain</option>
                        <option value="eggetarian">Eggetarian</option>
                        <option value="nonveg">Non-Veg</option>
                      </select>
                    </div>
                  </div>
                  <div className="grid grid-cols-2 gap-2.5">
                    <div>
                      <label className="block text-[11px] font-medium text-slate-600 mb-1">
                        Allergens
                      </label>
                      <input
                        type="text"
                        value={allergensText}
                        onChange={(e) => setAllergensText(e.target.value)}
                        placeholder="peanut, dairy"
                        className="w-full px-3 py-2 border border-slate-200 rounded-xl text-sm focus:outline-none focus:border-orange-500"
                      />
                    </div>
                    <div>
                      <label className="block text-[11px] font-medium text-slate-600 mb-1">
                        Budget (₹)
                      </label>
                      <input
                        type="number"
                        min={1}
                        value={budget}
                        onChange={(e) => setBudget(e.target.value)}
                        className="w-full px-3 py-2 border border-slate-200 rounded-xl text-sm focus:outline-none focus:border-orange-500"
                      />
                    </div>
                  </div>
                </div>
              )}

              <button
                type="submit"
                disabled={submitting}
                className="w-full mt-2 py-3 px-4 bg-orange-600 hover:bg-orange-700 disabled:opacity-50 text-white font-semibold rounded-xl text-sm shadow-md shadow-orange-200 flex items-center justify-center gap-2 transition"
              >
                {submitting ? (
                  <>
                    <Loader2 className="w-4 h-4 animate-spin" />
                    {tab === "login" ? "Logging in..." : "Please wait..."}
                  </>
                ) : tab === "login" ? (
                  "Sign In"
                ) : (
                  "Create Account"
                )}
              </button>
            </form>

            <p className="text-xs text-center text-slate-600 mt-5">
              {tab === "login" ? (
                <>
                  Don&apos;t have an account?{" "}
                  <button
                    type="button"
                    onClick={() => switchTab("register")}
                    className="text-orange-600 font-semibold hover:underline"
                  >
                    Sign Up
                  </button>
                </>
              ) : (
                <>
                  Already have an account?{" "}
                  <button
                    type="button"
                    onClick={() => switchTab("login")}
                    className="text-orange-600 font-semibold hover:underline"
                  >
                    Login
                  </button>
                </>
              )}
            </p>
          </div>
        </div>
      </main>
    </div>
  );
}
