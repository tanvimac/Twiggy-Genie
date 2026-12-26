import React, { useEffect, useMemo, useRef, useState } from "react";
import {
  AlertCircle,
  CheckCircle2,
  ChefHat,
  ChevronDown,
  ChevronRight,
  Clock,
  Edit3,
  Leaf,
  MapPin,
  MessageSquare,
  Mic,
  MicOff,
  Minus,
  Plus,
  Send,
  ShieldAlert,
  ShoppingCart,
  Sparkles,
  Star,
  User as UserIcon,
  Wallet,
  Wrench,
} from "lucide-react";
import { ApiError, API_BASE_URL, apiClient } from "../api/client";
import { useAuth } from "../context/AuthContext";
import type {
  AgentStreamEvent,
  CartResponse,
  ChatMessage,
  ChatTraceEntry,
  OrderResponse,
  RestaurantSummary,
} from "../types/api";
import { getCuisineImage } from "./HomePage";

interface GenieChatProps {
  token: string;
  active?: boolean;
  cart?: CartResponse | null;
  mutatingCart?: boolean;
  onUpdateQty?: (itemId: string, quantity: number) => Promise<void>;
  onRemoveItem?: (itemId: string) => Promise<void>;
  onOpenCart?: () => void;
  onSelectRestaurant?: (restaurant: RestaurantSummary) => void;
  onCartMutated: () => void;
  onOrderPlaced: (order: OrderResponse) => void;
  onUnauthorized: () => void;
}

interface ChatSessionRecord {
  id: string;
  title: string;
  updatedAt: string;
  messages: ChatMessage[];
}

const QUICK_PROMPTS = [
  "find restaurants under 300",
  "veg food suggest karo",
  "300 ke andar pizza dikhao",
  "cart dikhao",
  "preview",
];

const FALLBACK_IMAGE = "/images/fallback-restaurant.svg";

function createSessionId(): string {
  if (typeof crypto !== "undefined" && typeof crypto.randomUUID === "function") {
    return `chat-${crypto.randomUUID().slice(0, 12)}`;
  }
  return `chat-${Date.now()}`;
}

function formatTimeNow(): string {
  return new Date().toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" });
}

function TraceItem({ entry }: { entry: ChatTraceEntry }) {
  const [open, setOpen] = useState(false);
  const label = entry.kind === "tool_call" ? `Call: ${entry.tool}` : `Result: ${entry.tool}`;

  return (
    <div
      className={`rounded-xl border text-xs ${
        entry.isError
          ? "border-red-200 bg-red-50/70 text-red-800"
          : entry.kind === "tool_call"
            ? "border-slate-200 bg-white text-slate-700"
            : "border-emerald-200 bg-emerald-50/60 text-emerald-900"
      }`}
    >
      <button
        type="button"
        onClick={() => setOpen((v) => !v)}
        className="w-full px-3 py-1.5 flex items-center justify-between gap-2 text-left font-medium"
      >
        <span className="inline-flex items-center gap-1.5">
          {entry.isError ? (
            <AlertCircle className="w-3.5 h-3.5 text-red-600 shrink-0" />
          ) : entry.kind === "tool_result" ? (
            <CheckCircle2 className="w-3.5 h-3.5 text-emerald-600 shrink-0" />
          ) : (
            <Wrench className="w-3.5 h-3.5 text-slate-500 shrink-0" />
          )}
          {label}
        </span>
        {open ? (
          <ChevronDown className="w-3.5 h-3.5 shrink-0" />
        ) : (
          <ChevronRight className="w-3.5 h-3.5 shrink-0" />
        )}
      </button>
      {open && (
        <pre className="px-3 pb-2 pt-1 text-[11px] overflow-x-auto border-t border-black/5 whitespace-pre-wrap break-words">
          {JSON.stringify(entry.payload, null, 2)}
        </pre>
      )}
    </div>
  );
}

function extractRestaurantCards(
  trace?: ChatTraceEntry[],
  replyText?: string,
): RestaurantSummary[] {
  if (!trace) return [];
  let requestedDiet: string | null = null;
  let requestedCuisine: string | null = null;
  let hasMenuInspection = false;
  let searchCandidates: RestaurantSummary[] = [];

  for (const entry of trace) {
    if (entry.kind === "tool_call" && entry.tool === "search_restaurants") {
      requestedDiet = typeof entry.payload?.diet === "string" ? entry.payload.diet : null;
      requestedCuisine = typeof entry.payload?.cuisine === "string" ? entry.payload.cuisine : null;
    }
    if (entry.kind === "tool_result" && entry.tool === "get_menu" && !entry.isError) {
      hasMenuInspection = true;
    }
    if (entry.kind === "tool_result" && entry.tool === "search_restaurants" && !entry.isError) {
      const candidates = Array.isArray(entry.payload)
        ? entry.payload
        : Array.isArray(entry.payload?.restaurants)
          ? entry.payload.restaurants
          : [];
      searchCandidates = candidates.filter(
        (r: unknown): r is RestaurantSummary =>
          Boolean(r) &&
          typeof r === "object" &&
          typeof (r as RestaurantSummary).id === "string" &&
          typeof (r as RestaurantSummary).name === "string" &&
          !(
            (requestedDiet === "veg" || requestedDiet === "jain") &&
            requestedCuisine !== "Seafood" &&
            String((r as RestaurantSummary).cuisine).toLowerCase() === "seafood"
          ),
      );
    }
  }

  if (searchCandidates.length === 0) return [];

  // When GenieAgent inspected menus and recommended specific restaurants in replyText,
  // show only the cards that actually matched those recommendations.
  if (hasMenuInspection && replyText) {
    const lowerReply = replyText.toLowerCase();
    if (lowerReply.includes("couldn't find") || lowerReply.includes("only show vegetarian")) {
      return [];
    }
    const matched = searchCandidates.filter((r) => lowerReply.includes(r.name.toLowerCase()));
    if (matched.length > 0) {
      return matched.slice(0, 3);
    }
  }

  return searchCandidates.slice(0, 3);
}

interface PreviewCardItem {
  dish_id: string;
  dish_name: string;
  quantity: number;
  unit_price: string | number;
  line_total: string | number;
}

function extractPreviewResult(
  trace?: ChatTraceEntry[],
): {
  confirmation_id: string;
  restaurant_name?: string;
  items: PreviewCardItem[];
  subtotal?: string | number;
  total_amount: string | number;
  estimated_eta_minutes?: number;
  requires_extra_confirmation?: boolean;
} | null {
  if (!trace) return null;
  for (const entry of trace) {
    if (
      entry.kind === "tool_result" &&
      entry.tool === "preview_order" &&
      !entry.isError &&
      entry.payload &&
      typeof entry.payload.confirmation_id === "string" &&
      entry.payload.total_amount !== undefined
    ) {
      return {
        confirmation_id: entry.payload.confirmation_id,
        restaurant_name:
          typeof entry.payload.restaurant_name === "string"
            ? entry.payload.restaurant_name
            : undefined,
        items: Array.isArray(entry.payload.items)
          ? (entry.payload.items as PreviewCardItem[])
          : [],
        subtotal: entry.payload.subtotal as string | number | undefined,
        total_amount: entry.payload.total_amount as string | number,
        estimated_eta_minutes:
          typeof entry.payload.estimated_eta_minutes === "number"
            ? entry.payload.estimated_eta_minutes
            : undefined,
        requires_extra_confirmation: Boolean(entry.payload.requires_extra_confirmation),
      };
    }
  }
  return null;
}

export function GenieChat({
  token,
  active = true,
  cart = null,
  mutatingCart = false,
  onUpdateQty,
  onRemoveItem,
  onOpenCart,
  onSelectRestaurant,
  onCartMutated,
  onOrderPlaced,
  onUnauthorized,
}: GenieChatProps) {
  const { user } = useAuth();
  const [sessions, setSessions] = useState<ChatSessionRecord[]>(() => [
    { id: createSessionId(), title: "New Conversation", updatedAt: "Now", messages: [] },
  ]);
  const [activeSessionId, setActiveSessionId] = useState<string>(() => sessions[0].id);

  const [input, setInput] = useState("");
  const [streaming, setStreaming] = useState(false);
  const [chatError, setChatError] = useState<string | null>(null);
  const [reasoningMode, setReasoningMode] = useState<string | null>(null);
  const [activeModel, setActiveModel] = useState<string | null>(null);
  const [listening, setListening] = useState(false);
  const [showTrace, setShowTrace] = useState(false);
  const abortRef = useRef<AbortController | null>(null);
  const orderStreamAbortRef = useRef<AbortController | null>(null);

  useEffect(() => {
    return () => {
      abortRef.current?.abort();
      orderStreamAbortRef.current?.abort();
    };
  }, []);

  const subscribeToOrderStatus = async (orderId: string) => {
    orderStreamAbortRef.current?.abort();
    const controller = new AbortController();
    orderStreamAbortRef.current = controller;

    try {
      const response = await fetch(`${API_BASE_URL}/api/agent/orders/${orderId}/stream`, {
        method: "GET",
        headers: {
          Authorization: `Bearer ${token}`,
          Accept: "text/event-stream",
        },
        signal: controller.signal,
      });
      if (!response.ok || !response.body) {
        return;
      }

      const reader = response.body.getReader();
      const decoder = new TextDecoder();
      let buffer = "";
      let lastSeenStatus = "";

      while (true) {
        const { value, done } = await reader.read();
        if (done) break;
        buffer += decoder.decode(value, { stream: true });
        const parts = buffer.split(/\r?\n\r?\n/);
        buffer = parts.pop() ?? "";
        for (const chunk of parts) {
          for (const line of chunk.split(/\r?\n/)) {
            if (!line.startsWith("data:")) continue;
            const raw = line.slice(5).trim();
            if (!raw) continue;
            try {
              const ev = JSON.parse(raw) as AgentStreamEvent;
              if (ev.type === "order_status" && ev.status && ev.status !== lastSeenStatus) {
                lastSeenStatus = ev.status;
                const etaNote = ev.eta_minutes ? ` (~${ev.eta_minutes} min ETA)` : "";
                updateActiveMessages((prev) => [
                  ...prev,
                  {
                    id: `order-status-${orderId}-${ev.status}`,
                    role: "assistant",
                    content: `Live order update: **${ev.status}**${etaNote}`,
                  },
                ]);
              }
            } catch {
              // ignore malformed SSE chunk
            }
          }
        }
      }
    } catch {
      // stream aborted or closed silently
    }
  };

  const activeSession = useMemo(
    () => sessions.find((s) => s.id === activeSessionId) ?? sessions[0],
    [sessions, activeSessionId],
  );
  const messages = activeSession.messages;

  const updateActiveMessages = (updater: (prev: ChatMessage[]) => ChatMessage[], firstPrompt?: string) => {
    setSessions((prevSessions) =>
      prevSessions.map((s) => {
        if (s.id !== activeSessionId) return s;
        const nextMessages = updater(s.messages);
        return {
          ...s,
          title:
            firstPrompt && s.title === "New Conversation"
              ? firstPrompt.slice(0, 36)
              : s.title,
          updatedAt: formatTimeNow(),
          messages: nextMessages,
        };
      }),
    );
  };

  const toggleVoice = () => {
    const win = window as unknown as Record<string, unknown>;
    const SpeechRec = (win.SpeechRecognition || win.webkitSpeechRecognition) as
      | (new () => {
          lang: string;
          interimResults: boolean;
          onresult: ((e: { results: ArrayLike<ArrayLike<{ transcript: string }>> }) => void) | null;
          onerror: (() => void) | null;
          onend: (() => void) | null;
          start: () => void;
          stop: () => void;
        })
      | undefined;
    if (!SpeechRec) {
      setChatError("Voice input is not supported in this browser. Please type your request.");
      return;
    }
    if (listening) {
      setListening(false);
      return;
    }
    setChatError(null);
    const recognition = new SpeechRec();
    recognition.lang = "en-IN";
    recognition.interimResults = false;
    recognition.onresult = (event) => {
      const transcript = event.results?.[0]?.[0]?.transcript ?? "";
      if (transcript) setInput((prev) => (prev ? `${prev} ${transcript}` : transcript));
    };
    recognition.onerror = () => {
      setListening(false);
      setChatError("Could not capture voice input. Check microphone permissions or type instead.");
    };
    recognition.onend = () => setListening(false);
    setListening(true);
    recognition.start();
  };

  useEffect(() => {
    return () => {
      abortRef.current?.abort();
    };
  }, []);

  const handleNewChat = () => {
    if (streaming) return;
    const newId = createSessionId();
    setSessions((prev) => [
      { id: newId, title: "New Conversation", updatedAt: "Now", messages: [] },
      ...prev,
    ]);
    setActiveSessionId(newId);
    setChatError(null);
  };

  const sendMessage = async (rawText: string) => {
    const text = rawText.trim();
    if (!text || streaming) return;

    setInput("");
    setChatError(null);
    setStreaming(true);

    const userMsgId = `u-${Date.now()}`;
    const assistantMsgId = `a-${Date.now() + 1}`;
    const traceEntries: ChatTraceEntry[] = [];

    updateActiveMessages(
      (prev) => [
        ...prev,
        { id: userMsgId, role: "user", content: text },
        { id: assistantMsgId, role: "assistant", content: "", trace: [] },
      ],
      text,
    );

    const controller = new AbortController();
    abortRef.current = controller;

    let cartDirty = false;
    let receivedReply = false;

    const handleEvent = (event: AgentStreamEvent) => {
      if (event.type === "meta") {
        setReasoningMode(event.reasoning_mode);
        setActiveModel(event.model ?? null);
        return;
      }
      if (event.type === "order_status") {
        return;
      }
      if (event.type === "tool_call") {
        traceEntries.push({
          kind: "tool_call",
          tool: event.tool,
          payload: event.arguments,
        });
        updateActiveMessages((prev) =>
          prev.map((m) =>
            m.id === assistantMsgId ? { ...m, trace: [...traceEntries] } : m,
          ),
        );
      } else if (event.type === "tool_result") {
        const isErr = typeof event.result.error === "string";
        traceEntries.push({
          kind: "tool_result",
          tool: event.tool,
          payload: event.result,
          isError: isErr,
        });
        updateActiveMessages((prev) =>
          prev.map((m) =>
            m.id === assistantMsgId ? { ...m, trace: [...traceEntries] } : m,
          ),
        );

        if (
          !isErr &&
          (event.tool === "add_to_cart" ||
            event.tool === "remove_from_cart" ||
            event.tool === "clear_cart" ||
            event.tool === "view_cart" ||
            event.tool === "preview_order" ||
            event.tool === "place_order")
        ) {
          cartDirty = true;
        }
        if (!isErr && event.tool === "place_order" && typeof event.result.id === "string") {
          const placed = event.result as unknown as OrderResponse;
          onOrderPlaced(placed);
          void subscribeToOrderStatus(placed.id);
        }
      } else if (event.type === "assistant_message") {
        receivedReply = true;
        if (event.reasoning_mode) {
          setReasoningMode(event.reasoning_mode);
          setActiveModel(event.model ?? null);
        }
        updateActiveMessages((prev) =>
          prev.map((m) =>
            m.id === assistantMsgId
              ? {
                  ...m,
                  content: event.reply,
                  needsClarification: event.needs_clarification,
                  trace: [...traceEntries],
                }
              : m,
          ),
        );
      }
    };

    try {
      await apiClient.streamAgentChat(
        token,
        { message: text, session_id: activeSessionId },
        handleEvent,
        controller.signal,
      );
      if (cartDirty) {
        onCartMutated();
      }
      if (!receivedReply && !controller.signal.aborted) {
        updateActiveMessages((prev) =>
          prev.map((m) =>
            m.id === assistantMsgId && !m.content
              ? { ...m, content: "Stream ended without a final reply." }
              : m,
          ),
        );
      }
    } catch (err) {
      if (err instanceof ApiError && err.status === 401) {
        onUnauthorized();
        return;
      }
      const message =
        err instanceof Error ? err.message : "Failed to communicate with Genie.";
      setChatError(message);
      updateActiveMessages((prev) =>
        prev.map((m) =>
          m.id === assistantMsgId
            ? {
                ...m,
                error: message,
                content: m.content || "Unable to complete response.",
              }
            : m,
        ),
      );
    } finally {
      if (abortRef.current === controller) abortRef.current = null;
      setStreaming(false);
    }
  };

  const handleSubmit = (e: React.FormEvent) => {
    e.preventDefault();
    void sendMessage(input);
  };

  const cartItems = cart?.items ?? [];
  const totalCartItems = cartItems.reduce((sum, i) => sum + i.quantity, 0);
  const userInitial = (user?.email?.[0] ?? "U").toUpperCase();

  return (
    <div className="grid grid-cols-1 lg:grid-cols-12 gap-5 items-start">
      {/* Left Sidebar: New Chat & Recent Chats */}
      {active && (
        <aside className="lg:col-span-3 bg-white rounded-2xl border border-slate-200 p-4 space-y-4">
        <button
          type="button"
          disabled={streaming}
          onClick={handleNewChat}
          className="w-full py-2.5 px-4 rounded-xl bg-orange-600 text-white text-sm font-semibold hover:bg-orange-700 transition inline-flex items-center justify-center gap-2 shadow-sm disabled:opacity-50"
        >
          <Plus className="w-4 h-4" />
          New Chat
        </button>

        <div className="space-y-2">
          <h3 className="text-xs font-bold uppercase tracking-wider text-slate-500 px-1">
            Recent Chats
          </h3>
          <div className="space-y-1.5 max-h-64 lg:max-h-96 overflow-y-auto">
            {sessions.map((s) => {
              const isActive = s.id === activeSessionId;
              return (
                <button
                  key={s.id}
                  type="button"
                  disabled={streaming}
                  onClick={() => setActiveSessionId(s.id)}
                  className={`w-full text-left px-3 py-2.5 rounded-xl transition flex items-start gap-2.5 ${
                    isActive
                      ? "bg-orange-50 border border-orange-200 text-slate-900"
                      : "hover:bg-slate-50 text-slate-700 border border-transparent"
                  }`}
                >
                  <MessageSquare
                    className={`w-4 h-4 mt-0.5 shrink-0 ${
                      isActive ? "text-orange-600" : "text-slate-400"
                    }`}
                  />
                  <div className="min-w-0 flex-1">
                    <p className="text-xs font-semibold truncate">{s.title}</p>
                    <p className="text-[11px] text-slate-500">{s.updatedAt}</p>
                  </div>
                </button>
              );
            })}
          </div>
        </div>
      </aside>
      )}

      {/* Center: Genie Conversation, Restaurant Suggestions, Tool Trace & Order Preview */}
      <section className="lg:col-span-6 bg-white rounded-2xl border border-slate-200 flex flex-col min-h-[540px] max-h-[78vh] shadow-sm overflow-hidden">
        <div className="px-4 py-3.5 bg-orange-50/70 border-b border-orange-100 flex items-center justify-between gap-3">
          <div className="flex items-center gap-3">
            <div className="w-9 h-9 rounded-xl bg-white border border-orange-200 flex items-center justify-center shrink-0">
              <Sparkles className="w-5 h-5 text-orange-600" />
            </div>
            <h2 className="font-bold text-slate-900 text-sm">Genie Assistant</h2>
          </div>
          {reasoningMode === "deterministic_fallback" && (
            <span
              className="text-[11px] font-medium px-2 py-0.5 rounded-full bg-amber-100 text-amber-800 border border-amber-200"
              title="No live LLM responded; running deterministic rule-based fallback over MCP."
            >
              Fallback mode
            </span>
          )}
          {reasoningMode && reasoningMode !== "deterministic_fallback" && (
            <span
              className="text-[11px] font-medium px-2 py-0.5 rounded-full bg-emerald-100 text-emerald-800 border border-emerald-200"
              title={`Active LLM: ${reasoningMode}${activeModel ? ` (${activeModel})` : ""}`}
            >
              AI: {activeModel || reasoningMode}
            </span>
          )}
        </div>

        <div className="flex-1 p-4 space-y-4 overflow-y-auto bg-slate-50/40">
          {messages.length === 0 ? (
            <div className="py-4">
              <div className="flex flex-wrap gap-2">
                {QUICK_PROMPTS.map((prompt) => (
                  <button
                    key={prompt}
                    type="button"
                    disabled={streaming}
                    onClick={() => void sendMessage(prompt)}
                    className="px-3 py-1.5 rounded-full text-xs font-medium bg-white text-orange-700 border border-orange-200 hover:bg-orange-50 transition disabled:opacity-50"
                  >
                    {prompt}
                  </button>
                ))}
              </div>
            </div>
          ) : (
            messages.map((msg, msgIndex) => {
              const restaurantCards =
                msg.role === "assistant"
                  ? extractRestaurantCards(msg.trace, msg.content)
                  : [];
              const previewData =
                msg.role === "assistant" ? extractPreviewResult(msg.trace) : null;

              if (msg.role === "user") {
                return (
                  <div key={msg.id} className="flex items-end justify-end gap-2">
                    <div className="max-w-[82%] rounded-2xl rounded-br-sm px-3.5 py-2.5 text-sm bg-orange-50 border border-orange-200 text-slate-900 whitespace-pre-wrap break-words">
                      {msg.content}
                    </div>
                    <div className="w-7 h-7 rounded-full bg-amber-800 text-white text-xs font-bold flex items-center justify-center shrink-0">
                      {userInitial}
                    </div>
                  </div>
                );
              }

              return (
                <div key={msg.id} className="flex items-start gap-2.5">
                  <div className="w-8 h-8 rounded-full bg-orange-600 text-white flex items-center justify-center shrink-0 mt-0.5">
                    <ChefHat className="w-4 h-4" />
                  </div>

                  <div className="flex-1 min-w-0 space-y-2">
                    {!previewData && (
                      <div
                        className={`rounded-2xl rounded-tl-sm px-3.5 py-2.5 text-sm whitespace-pre-wrap break-words border ${
                          msg.needsClarification
                            ? "bg-amber-50 border-amber-200 text-amber-950"
                            : msg.error
                              ? "bg-red-50 border-red-200 text-red-800"
                              : "bg-white border-slate-200 text-slate-900"
                        }`}
                      >
                        {msg.content || (streaming ? "Thinking..." : "")}
                      </div>
                    )}

                    {showTrace && msg.trace && msg.trace.length > 0 && (
                      <div className="space-y-1.5">
                        {msg.trace.map((entry, idx) => (
                          <TraceItem key={`${msg.id}-t-${idx}`} entry={entry} />
                        ))}
                      </div>
                    )}

                    {restaurantCards.length > 0 && (
                      <div className="grid grid-cols-1 sm:grid-cols-3 gap-2.5 pt-1">
                        {restaurantCards.map((rest) => (
                          <button
                            key={rest.id}
                            type="button"
                            onClick={() => onSelectRestaurant?.(rest)}
                            className="text-left bg-white rounded-xl border border-slate-200 overflow-hidden hover:border-orange-300 hover:shadow-sm transition"
                          >
                            <div className="relative h-20 bg-slate-100">
                              <img
                                src={getCuisineImage(rest.cuisine)}
                                alt={rest.name}
                                onError={(e) => {
                                  e.currentTarget.src = FALLBACK_IMAGE;
                                }}
                                className="w-full h-full object-cover"
                              />
                              <span
                                title="Restaurant rating"
                                className="absolute bottom-1.5 left-1.5 px-1.5 py-0.5 rounded bg-emerald-600 text-white text-[10px] font-bold inline-flex items-center gap-0.5"
                              >
                                Restaurant <Star className="w-2.5 h-2.5 fill-white" />
                                {rest.rating?.toFixed?.(1) ?? rest.rating}
                              </span>
                            </div>
                            <div className="p-2 space-y-0.5">
                              <p className="font-bold text-xs text-slate-900 truncate">
                                {rest.name}
                              </p>
                              <p className="text-[11px] text-slate-500 truncate">{rest.cuisine}</p>
                              <div className="flex items-center justify-between text-[11px] text-slate-600 pt-0.5">
                                <span className="inline-flex items-center gap-0.5">
                                  <Clock className="w-3 h-3 text-orange-500" />
                                  {rest.estimated_eta_minutes ? `${rest.estimated_eta_minutes}m` : "ETA n/a"}
                                </span>
                                <span>{"₹".repeat(Math.max(1, rest.price_band || 1))}</span>
                              </div>
                            </div>
                          </button>
                        ))}
                      </div>
                    )}

                    {previewData && (
                      <div className="bg-white rounded-xl border border-emerald-200 overflow-hidden shadow-sm">
                        <div className="px-3.5 py-2 bg-emerald-50 border-b border-emerald-100 flex items-center justify-between gap-2 text-xs">
                          <span className="font-bold text-emerald-900">Order Preview</span>
                          {previewData.estimated_eta_minutes !== undefined && (
                            <span className="text-[11px] font-medium text-emerald-800 inline-flex items-center gap-1">
                              <Clock className="w-3 h-3" />
                              ETA: ~{previewData.estimated_eta_minutes} min
                            </span>
                          )}
                        </div>

                        <div className="p-3.5 space-y-2.5 text-xs">
                          {previewData.restaurant_name && (
                            <p className="font-bold text-slate-900 text-sm">
                              {previewData.restaurant_name}
                            </p>
                          )}

                          {previewData.items.length > 0 && (
                            <div className="divide-y divide-slate-100 border-y border-slate-100">
                              {previewData.items.map((item, idx) => (
                                <div
                                  key={`${item.dish_id}-${idx}`}
                                  className="py-1.5 flex items-center justify-between gap-2"
                                >
                                  <span className="text-slate-800 font-medium truncate">
                                    {item.dish_name} × {item.quantity}
                                  </span>
                                  <span className="text-slate-900 font-semibold shrink-0">
                                    ₹{Number(item.line_total).toFixed(2)}
                                  </span>
                                </div>
                              ))}
                            </div>
                          )}

                          <div className="space-y-1 pt-0.5">
                            <div className="flex justify-between text-slate-600">
                              <span>Subtotal</span>
                              <span>
                                ₹{Number(previewData.subtotal ?? previewData.total_amount).toFixed(2)}
                              </span>
                            </div>
                            <div className="flex justify-between text-slate-600">
                              <span>Delivery Fee</span>
                              <span className="text-emerald-700 font-medium">₹0.00 (Free)</span>
                            </div>
                            <div className="flex justify-between text-sm font-bold text-slate-900 pt-1 border-t border-slate-100">
                              <span>Total</span>
                              <span>₹{Number(previewData.total_amount).toFixed(2)}</span>
                            </div>
                          </div>
                        </div>

                        <div className="px-3.5 pb-3 flex items-center gap-2">
                          {onOpenCart && (
                            <button
                              type="button"
                              onClick={onOpenCart}
                              className="flex-1 py-2 px-3 rounded-lg border border-orange-300 text-orange-700 text-xs font-semibold hover:bg-orange-50 transition"
                            >
                              Edit Cart
                            </button>
                          )}
                          <button
                            type="button"
                            disabled={streaming || msgIndex < messages.length - 1}
                            onClick={() => void sendMessage("yes")}
                            className="flex-1 py-2 px-3 rounded-lg bg-orange-600 text-white text-xs font-semibold hover:bg-orange-700 transition disabled:opacity-50"
                          >
                            Confirm & Place Order
                          </button>
                        </div>
                      </div>
                    )}
                  </div>
                </div>
              );
            })
          )}
        </div>

        {chatError && (
          <div
            role="alert"
            className="mx-4 mb-2 p-2.5 rounded-xl bg-red-50 border border-red-200 text-xs text-red-700 flex items-center gap-1.5"
          >
            <AlertCircle className="w-4 h-4 shrink-0" />
            <span>{chatError}</span>
          </div>
        )}

        <form
          onSubmit={handleSubmit}
          className="p-3 bg-white border-t border-slate-200 flex items-center gap-2"
        >
          <input
            type="text"
            aria-label="Message Genie"
            value={input}
            disabled={streaming}
            onChange={(e) => setInput(e.target.value)}
            placeholder="Ask Genie anything... (e.g., order food, add items, track order)"
            className="flex-1 px-3.5 py-2.5 text-sm border border-slate-200 rounded-xl focus:outline-none focus:ring-2 focus:ring-orange-500/30 focus:border-orange-500 disabled:opacity-50"
          />
          <button
            type="button"
            aria-label={listening ? "Stop voice input" : "Start voice input"}
            disabled={streaming}
            onClick={toggleVoice}
            className={`p-2.5 rounded-xl border text-sm disabled:opacity-50 ${
              listening
                ? "bg-red-50 border-red-300 text-red-600"
                : "border-slate-200 text-slate-600 hover:bg-slate-50"
            }`}
          >
            {listening ? <MicOff className="w-4 h-4" /> : <Mic className="w-4 h-4" />}
          </button>
          <button
            type="submit"
            disabled={streaming || !input.trim()}
            className="inline-flex items-center gap-1.5 px-4 py-2.5 rounded-xl bg-orange-600 hover:bg-orange-700 disabled:opacity-50 text-white text-sm font-semibold transition"
          >
            <Send className="w-4 h-4" />
            {streaming ? "Sending..." : "Send"}
          </button>
        </form>
      </section>

      {/* Right Sidebar: Live Cart & User Preferences */}
      {active && (
        <aside className="lg:col-span-3 space-y-4">
        <div className="bg-white rounded-2xl border border-slate-200 p-4 space-y-3 shadow-sm">
          <div className="flex items-center justify-between">
            <div className="flex items-center gap-2">
              <ShoppingCart className="w-4 h-4 text-orange-600" />
              <h3 className="font-bold text-sm text-slate-900">Your Cart ({totalCartItems})</h3>
            </div>
            {onOpenCart && cartItems.length > 0 && (
              <button
                type="button"
                onClick={onOpenCart}
                className="text-xs font-semibold text-orange-600 hover:underline"
              >
                Checkout
              </button>
            )}
          </div>

          {cartItems.length === 0 ? (
            <p className="text-xs text-slate-500 py-2">
              Your cart is empty. Ask Genie to add dishes!
            </p>
          ) : (
            <div className="space-y-3">
              <div className="divide-y divide-slate-100 max-h-52 overflow-y-auto">
                {cartItems.map((item) => (
                  <div key={item.id} className="py-2 flex items-center justify-between gap-2">
                    <div className="min-w-0 flex-1">
                      <p className="text-xs font-semibold text-slate-900 truncate">
                        {item.dish_name}
                      </p>
                      <p className="text-[11px] text-slate-500">
                        ₹{item.unit_price} × {item.quantity}
                      </p>
                    </div>
                    {onUpdateQty && onRemoveItem && (
                      <div className="flex items-center gap-1 shrink-0">
                        <button
                          type="button"
                          aria-label={`Genie cart decrease ${item.dish_name}`}
                          disabled={mutatingCart}
                          onClick={() => {
                            if (item.quantity <= 1) void onRemoveItem(item.id);
                            else void onUpdateQty(item.id, item.quantity - 1);
                          }}
                          className="p-1 rounded border border-slate-200 text-orange-600 hover:bg-orange-50 disabled:opacity-40"
                        >
                          <Minus className="w-3 h-3" />
                        </button>
                        <span className="w-4 text-center text-xs font-bold">{item.quantity}</span>
                        <button
                          type="button"
                          aria-label={`Genie cart increase ${item.dish_name}`}
                          disabled={mutatingCart || item.quantity >= 50}
                          onClick={() => void onUpdateQty(item.id, item.quantity + 1)}
                          className="p-1 rounded border border-slate-200 text-orange-600 hover:bg-orange-50 disabled:opacity-40"
                        >
                          <Plus className="w-3 h-3" />
                        </button>
                      </div>
                    )}
                  </div>
                ))}
              </div>

              <div className="pt-2 border-t border-slate-200 space-y-1 text-xs">
                <div className="flex justify-between text-slate-600">
                  <span>Subtotal</span>
                  <span>₹{Number(cart?.subtotal ?? 0).toFixed(2)}</span>
                </div>
                <div className="flex justify-between text-slate-600">
                  <span>Delivery Fee</span>
                  <span className="text-emerald-700 font-medium">₹0.00 (Free)</span>
                </div>
                <div className="flex justify-between text-sm font-bold text-slate-900 pt-1 border-t border-slate-100">
                  <span>Total</span>
                  <span>₹{Number(cart?.subtotal ?? 0).toFixed(2)}</span>
                </div>
              </div>
            </div>
          )}
        </div>

        {/* User Preferences Card */}
        <div className="bg-white rounded-2xl border border-slate-200 p-4 space-y-3 shadow-sm">
          <div className="flex items-center justify-between">
            <div className="flex items-center gap-2">
              <UserIcon className="w-4 h-4 text-orange-600" />
              <h3 className="font-bold text-sm text-slate-900">Your Preferences</h3>
            </div>
            <button
              type="button"
              onClick={() => window.scrollTo({ top: 0, behavior: "smooth" })}
              className="inline-flex items-center gap-1 px-2 py-0.5 rounded-lg border border-orange-200 text-orange-600 text-[11px] font-semibold hover:bg-orange-50"
            >
              <Edit3 className="w-3 h-3" />
              Edit
            </button>
          </div>

          <div className="space-y-2 text-xs text-slate-700">
            <div className="flex items-center gap-2">
              <Leaf className="w-3.5 h-3.5 text-emerald-600 shrink-0" />
              <span>
                <strong className="font-semibold">Diet:</strong>{" "}
                <span className="capitalize">{user?.diet ?? "veg"}</span>
              </span>
            </div>
            <div className="flex items-center gap-2">
              <ShieldAlert className="w-3.5 h-3.5 text-rose-500 shrink-0" />
              <span>
                <strong className="font-semibold">Allergens:</strong>{" "}
                {user?.allergens && user.allergens.length > 0
                  ? user.allergens.join(", ")
                  : "None"}
              </span>
            </div>
            <div className="flex items-center gap-2">
              <Wallet className="w-3.5 h-3.5 text-amber-600 shrink-0" />
              <span>
                <strong className="font-semibold">Budget:</strong>{" "}
                {user?.default_budget ? `₹${user.default_budget}` : "No limit"}
              </span>
            </div>
            <div className="flex items-center gap-2">
              <MapPin className="w-3.5 h-3.5 text-orange-600 shrink-0" />
              <span className="truncate">
                <strong className="font-semibold">Location:</strong>{" "}
                {user?.delivery_address || user?.city || "Not set"}
              </span>
            </div>
          </div>
        </div>
      </aside>
      )}
    </div>
  );
}
