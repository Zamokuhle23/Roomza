"use client";

import {
  AlertTriangle,
  Bot,
  CheckCircle2,
  Clock,
  FileText,
  Loader2,
  MessageSquare,
  RefreshCw,
  Send,
  ShieldAlert,
  ShieldCheck,
  UserCheck,
  UserRound,
  XCircle,
} from "lucide-react";
import { useCallback, useEffect, useRef, useState } from "react";
import { ApiError, roomzaApi } from "@/lib/api";
import { formatDateTime } from "@/lib/format";
import type {
  IdentityRegistrationAdmin,
  IdentityStatus,
  SupportEscalationAdmin,
  WhatsAppConversationAdmin,
  WhatsAppMessageAdmin,
  WhatsAppStats,
} from "@/types/roomza";

type Props = { token: string };

const IDENTITY_STATUS_STYLE: Record<IdentityStatus, string> = {
  NOT_STARTED: "bg-alabaster-100 text-navy-700",
  PENDING: "bg-sky-100 text-sky-800",
  VERIFIED: "bg-emerald-100 text-emerald-800",
  FAILED: "bg-rose-100 text-rose-800",
  MANUAL_REVIEW: "bg-amber-100 text-amber-800",
};

const IDENTITY_STATUS_LABEL: Record<IdentityStatus, string> = {
  NOT_STARTED: "Not started",
  PENDING: "Pending",
  VERIFIED: "Verified",
  FAILED: "Failed",
  MANUAL_REVIEW: "Manual review",
};

function errMessage(err: unknown, fallback: string): string {
  return err instanceof ApiError || err instanceof Error ? err.message : fallback;
}

function StatusPill({ status }: { status: IdentityStatus }) {
  return (
    <span className={`rounded-full px-2.5 py-0.5 text-[10px] font-semibold uppercase tracking-wider ${IDENTITY_STATUS_STYLE[status]}`}>
      {IDENTITY_STATUS_LABEL[status]}
    </span>
  );
}

export function WhatsAppAdminPanel({ token }: Props) {
  const [section, setSection] = useState<"conversations" | "identity">("conversations");
  const [notice, setNotice] = useState<{ text: string; isError: boolean } | null>(null);

  const showNotice = useCallback((text: string, isError = false) => {
    setNotice({ text, isError });
    window.setTimeout(() => setNotice(null), 6000);
  }, []);

  // Conversation state
  const [stats, setStats] = useState<WhatsAppStats | null>(null);
  const [conversations, setConversations] = useState<WhatsAppConversationAdmin[]>([]);
  const [escalations, setEscalations] = useState<SupportEscalationAdmin[]>([]);
  const [loadingConversations, setLoadingConversations] = useState(false);
  const [search, setSearch] = useState("");
  const [takeoverFilter, setTakeoverFilter] = useState("");
  const [escalationStatusFilter, setEscalationStatusFilter] = useState("ALL");
  const [escalationSearch, setEscalationSearch] = useState("");

  const [selected, setSelected] = useState<WhatsAppConversationAdmin | null>(null);
  const [messages, setMessages] = useState<WhatsAppMessageAdmin[]>([]);
  const [loadingMessages, setLoadingMessages] = useState(false);
  const [replyText, setReplyText] = useState("");
  const [sendingReply, setSendingReply] = useState(false);
  const [busyConversation, setBusyConversation] = useState(false);
  const [escalationBusyId, setEscalationBusyId] = useState<number | null>(null);
  const [escalationNotes, setEscalationNotes] = useState<Record<number, string>>({});
  const messagesEndRef = useRef<HTMLDivElement | null>(null);

  // Identity state
  const [identityRows, setIdentityRows] = useState<IdentityRegistrationAdmin[]>([]);
  const [identityLoading, setIdentityLoading] = useState(false);
  const [identityStatusFilter, setIdentityStatusFilter] = useState("ALL");
  const [identitySearch, setIdentitySearch] = useState("");
  const [identityNotes, setIdentityNotes] = useState<Record<number, string>>({});
  const [identityBusyId, setIdentityBusyId] = useState<number | null>(null);

  const loadConversations = useCallback(async () => {
    setLoadingConversations(true);
    try {
      const params: { search?: string; human_takeover?: "true" | "false" } = {};
      if (search.trim()) params.search = search.trim();
      if (takeoverFilter === "human") params.human_takeover = "true";
      if (takeoverFilter === "ai") params.human_takeover = "false";
      const [statsData, convs] = await Promise.all([
        roomzaApi.getWhatsAppStats(token),
        roomzaApi.getWhatsAppConversations(token, params),
      ]);
      setStats(statsData);
      setConversations(convs);
      setSelected((prev) => (prev ? convs.find((c) => c.id === prev.id) || prev : prev));
    } catch (err) {
      if (err instanceof ApiError && err.status === 401) {
        showNotice("Your admin session has expired. Please sign in again.", true);
      } else {
        showNotice(errMessage(err, "Could not load WhatsApp conversations."), true);
      }
    } finally {
      setLoadingConversations(false);
    }
  }, [token, search, takeoverFilter, showNotice]);

  const loadEscalations = useCallback(async () => {
    try {
      const params: { status?: string; search?: string } = { status: escalationStatusFilter };
      if (escalationSearch.trim()) params.search = escalationSearch.trim();
      const rows = await roomzaApi.getWhatsAppEscalations(token, params);
      setEscalations(rows);
    } catch (err) {
      showNotice(errMessage(err, "Could not load support escalations."), true);
    }
  }, [token, escalationStatusFilter, escalationSearch, showNotice]);

  useEffect(() => {
    if (section !== "conversations") return;
    loadConversations();
  }, [section, loadConversations]);

  useEffect(() => {
    if (section !== "conversations") return;
    loadEscalations();
  }, [section, loadEscalations]);

  const loadIdentity = useCallback(async () => {
    setIdentityLoading(true);
    try {
      const params: { status?: string; search?: string } = { status: identityStatusFilter };
      if (identitySearch.trim()) params.search = identitySearch.trim();
      const rows = await roomzaApi.getIdentityRegistrations(token, params);
      setIdentityRows(rows);
    } catch (err) {
      showNotice(errMessage(err, "Could not load identity registrations."), true);
    } finally {
      setIdentityLoading(false);
    }
  }, [token, identityStatusFilter, identitySearch, showNotice]);

  useEffect(() => {
    if (section !== "identity") return;
    loadIdentity();
  }, [section, loadIdentity]);

  useEffect(() => {
    if (section === "conversations") {
      messagesEndRef.current?.scrollIntoView({ block: "end" });
    }
  }, [messages, section]);

  async function loadMessages(conversationId: number) {
    setLoadingMessages(true);
    try {
      const rows = await roomzaApi.getWhatsAppMessages(token, conversationId);
      setMessages(rows);
    } catch (err) {
      showNotice(errMessage(err, "Could not load conversation messages."), true);
    } finally {
      setLoadingMessages(false);
    }
  }

  async function selectConversation(conversation: WhatsAppConversationAdmin) {
    setSelected(conversation);
    setReplyText("");
    setMessages([]);
    await loadMessages(conversation.id);
  }

  async function handleTakeover() {
    if (!selected) return;
    setBusyConversation(true);
    try {
      const updated = await roomzaApi.takeoverWhatsAppConversation(token, selected.id);
      setSelected(updated);
      setConversations((prev) => prev.map((c) => (c.id === updated.id ? updated : c)));
      showNotice(`You are now handling ${updated.phone_number}. AI replies are paused for this chat.`);
      await loadConversations();
    } catch (err) {
      showNotice(errMessage(err, "Could not take over this conversation."), true);
    } finally {
      setBusyConversation(false);
    }
  }

  async function handleRelease() {
    if (!selected) return;
    setBusyConversation(true);
    try {
      const updated = await roomzaApi.releaseWhatsAppConversation(token, selected.id);
      setSelected(updated);
      setConversations((prev) => prev.map((c) => (c.id === updated.id ? updated : c)));
      showNotice(`AI assistant resumed for ${updated.phone_number}.`);
      await loadConversations();
    } catch (err) {
      showNotice(errMessage(err, "Could not return this conversation to the AI assistant."), true);
    } finally {
      setBusyConversation(false);
    }
  }

  async function handleSendReply(e: React.FormEvent) {
    e.preventDefault();
    if (!selected) return;
    const body = replyText.trim();
    if (!body) {
      showNotice("Type a reply before sending.", true);
      return;
    }
    setSendingReply(true);
    try {
      const sent = await roomzaApi.replyWhatsAppConversation(token, selected.id, body);
      setMessages((prev) => [...prev, sent]);
      setReplyText("");
      if (!selected.human_takeover) {
        setSelected({ ...selected, human_takeover: true, assigned_admin_username: selected.assigned_admin_username });
      }
      showNotice("Reply sent to the customer on WhatsApp.");
      await loadConversations();
      await loadMessages(selected.id);
    } catch (err) {
      showNotice(errMessage(err, "Could not send the WhatsApp reply."), true);
    } finally {
      setSendingReply(false);
    }
  }

  async function openConversationFromEscalation(esc: SupportEscalationAdmin) {
    try {
      setSection("conversations");
      setTakeoverFilter("");
      setSearch("");
      const conc = await roomzaApi.getWhatsAppConversations(token, { search: esc.conversation_phone });
      const conv = conc.find((c) => c.id === esc.conversation) || conc[0];
      if (conv) {
        setConversations((prev) => (prev.some((c) => c.id === conv.id) ? prev : [conv, ...prev]));
        await selectConversation(conv);
      } else {
        showNotice("Conversation not found. Try searching for the phone number.", true);
      }
    } catch (err) {
      showNotice(errMessage(err, "Could not open that conversation."), true);
    }
  }

  async function handleAssignEscalation(esc: SupportEscalationAdmin) {
    setEscalationBusyId(esc.id);
    try {
      const updated = await roomzaApi.assignWhatsAppEscalation(token, esc.id);
      setEscalations((prev) => prev.map((e) => (e.id === updated.id ? updated : e)));
      showNotice(`Escalation #${updated.id} assigned to you.`);
    } catch (err) {
      showNotice(errMessage(err, "Could not assign escalation."), true);
    } finally {
      setEscalationBusyId(null);
    }
  }

  async function handleResolveEscalation(esc: SupportEscalationAdmin) {
    const note = (escalationNotes[esc.id] || "").trim();
    if (!note) {
      showNotice("Enter a resolution note before resolving the escalation.", true);
      return;
    }
    setEscalationBusyId(esc.id);
    try {
      const updated = await roomzaApi.resolveWhatsAppEscalation(token, esc.id, note);
      setEscalations((prev) => prev.map((e) => (e.id === updated.id ? updated : e)));
      setEscalationNotes((prev) => ({ ...prev, [esc.id]: "" }));
      showNotice(`Escalation #${updated.id} marked resolved.`);
      await loadConversations();
    } catch (err) {
      showNotice(errMessage(err, "Could not resolve escalation."), true);
    } finally {
      setEscalationBusyId(null);
    }
  }

  async function handleOpenDocument(row: IdentityRegistrationAdmin, kind: "id_document" | "selfie") {
    setIdentityBusyId(row.id);
    try {
      const blob = await roomzaApi.getIdentityDocumentBlob(token, row.id, kind);
      const url = URL.createObjectURL(blob);
      const a = document.createElement("a");
      a.href = url;
      a.target = "_blank";
      a.rel = "noopener noreferrer";
      a.download = `${kind}-${row.id}`;
      document.body.appendChild(a);
      a.click();
      a.remove();
      window.setTimeout(() => URL.revokeObjectURL(url), 60_000);
    } catch (err) {
      showNotice(errMessage(err, "Could not open the private document."), true);
    } finally {
      setIdentityBusyId(null);
    }
  }

  async function handleReviewIdentity(row: IdentityRegistrationAdmin, decision: "VERIFIED" | "FAILED") {
    const note = (identityNotes[row.id] || "").trim();
    if (!note) {
      showNotice("Enter a review note before recording a verification decision.", true);
      return;
    }
    if (decision === "FAILED" && !window.confirm(`Mark ${row.full_name || row.whatsapp_number}'s identity verification as FAILED?`)) {
      return;
    }
    if (decision === "VERIFIED" && !window.confirm(`Approve identity verification for ${row.full_name || row.whatsapp_number}?`)) {
      return;
    }
    setIdentityBusyId(row.id);
    try {
      const updated = await roomzaApi.reviewIdentityRegistration(token, row.id, decision, note);
      setIdentityRows((prev) => prev.map((item) => (item.id === updated.id ? updated : item)));
      setIdentityNotes((prev) => ({ ...prev, [row.id]: "" }));
      showNotice(
        decision === "VERIFIED"
          ? `${updated.full_name || updated.whatsapp_number} is now VERIFIED.`
          : `${updated.full_name || updated.whatsapp_number} was marked FAILED.`
      );
      await loadIdentity();
    } catch (err) {
      showNotice(errMessage(err, "Could not record the identity review decision."), true);
    } finally {
      setIdentityBusyId(null);
    }
  }

  return (
    <div className="space-y-6">
      {notice && (
        <div
          className={`rounded-2xl border px-5 py-3 text-sm font-medium ${
            notice.isError
              ? "border-rose-300 bg-rose-50 text-rose-900"
              : "border-emerald-300 bg-emerald-50 text-emerald-900"
          }`}
        >
          {notice.text}
        </div>
      )}

      <div className="flex flex-wrap items-center justify-between gap-3">
        <div className="inline-flex rounded-full border border-navy-900/10 bg-white p-1">
          <button
            type="button"
            onClick={() => setSection("conversations")}
            className={`inline-flex items-center gap-2 rounded-full px-4 py-2 text-xs font-semibold ${
              section === "conversations" ? "bg-navy-900 text-gold-300" : "text-navy-700 hover:bg-alabaster-100"
            }`}
          >
            <MessageSquare className="h-3.5 w-3.5" />
            Conversations & Escalations
          </button>
          <button
            type="button"
            onClick={() => setSection("identity")}
            className={`inline-flex items-center gap-2 rounded-full px-4 py-2 text-xs font-semibold ${
              section === "identity" ? "bg-navy-900 text-gold-300" : "text-navy-700 hover:bg-alabaster-100"
            }`}
          >
            <ShieldCheck className="h-3.5 w-3.5" />
            Identity Verification
          </button>
        </div>
        <p className="text-[11px] text-navy-500">
          WhatsApp media is stored privately and never exposed on public URLs.
        </p>
      </div>

      {section === "conversations" && (
        <>
          {stats && (
            <div className="space-y-3">
              {!stats.whatsapp_configured && (
                <div className="flex items-start gap-2 rounded-2xl border border-amber-300 bg-amber-50 px-4 py-3 text-xs text-amber-900">
                  <AlertTriangle className="mt-0.5 h-4 w-4 shrink-0" />
                  WhatsApp Cloud API credentials are incomplete. Set WHATSAPP_ACCESS_TOKEN, WHATSAPP_PHONE_NUMBER_ID,
                  WHATSAPP_VERIFY_TOKEN and META_APP_SECRET on the backend to send/receive live messages.
                </div>
              )}
              <div className="grid gap-3 sm:grid-cols-2 xl:grid-cols-5">
                <div className="rounded-2xl border border-navy-900/10 bg-white p-4">
                  <p className="text-[11px] uppercase tracking-wider text-navy-500">Open escalations</p>
                  <p className="mt-1 font-serif text-2xl font-bold text-navy-900">{stats.open_escalations}</p>
                </div>
                <div className="rounded-2xl border border-navy-900/10 bg-white p-4">
                  <p className="text-[11px] uppercase tracking-wider text-navy-500">In progress</p>
                  <p className="mt-1 font-serif text-2xl font-bold text-navy-900">{stats.in_progress_escalations}</p>
                </div>
                <div className="rounded-2xl border border-navy-900/10 bg-white p-4">
                  <p className="text-[11px] uppercase tracking-wider text-navy-500">Human takeover</p>
                  <p className="mt-1 font-serif text-2xl font-bold text-navy-900">{stats.human_takeover_conversations}</p>
                </div>
                <div className="rounded-2xl border border-navy-900/10 bg-white p-4">
                  <p className="text-[11px] uppercase tracking-wider text-navy-500">Conversations today</p>
                  <p className="mt-1 font-serif text-2xl font-bold text-navy-900">{stats.conversations_today}</p>
                </div>
                <div className="rounded-2xl border border-navy-900/10 bg-white p-4">
                  <p className="text-[11px] uppercase tracking-wider text-navy-500">Failed outbound (24h)</p>
                  <p className="mt-1 font-serif text-2xl font-bold text-navy-900">{stats.failed_outbound_last_24h}</p>
                </div>
              </div>
            </div>
          )}

          <div className="grid gap-6 xl:grid-cols-12">
            <div className="xl:col-span-5 space-y-4">
              <div className="rounded-3xl border border-navy-900/10 bg-white p-5 space-y-3">
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <h2 className="font-serif text-xl font-semibold text-navy-900">Conversations</h2>
                  <button
                    type="button"
                    onClick={() => loadConversations()}
                    className="inline-flex items-center gap-1.5 rounded-xl border border-navy-900/15 px-3 py-1.5 text-xs font-semibold text-navy-800 hover:border-gold-400"
                  >
                    <RefreshCw className={`h-3.5 w-3.5 ${loadingConversations ? "animate-spin" : ""}`} />
                    Refresh
                  </button>
                </div>
                <div className="flex flex-wrap gap-2">
                  <input
                    value={search}
                    onChange={(e) => setSearch(e.target.value)}
                    placeholder="Search name, phone, email..."
                    className="min-w-[180px] flex-1 rounded-xl border border-navy-900/15 bg-alabaster-50 px-3 py-2 text-xs"
                  />
                  <select
                    value={takeoverFilter}
                    onChange={(e) => setTakeoverFilter(e.target.value)}
                    className="rounded-xl border border-navy-900/15 bg-alabaster-50 px-3 py-2 text-xs"
                  >
                    <option value="">All chats</option>
                    <option value="ai">AI handling</option>
                    <option value="human">Human takeover</option>
                  </select>
                </div>

                <div className="max-h-[540px] space-y-2 overflow-y-auto pr-1">
                  {loadingConversations && conversations.length === 0 && (
                    <div className="flex items-center justify-center gap-2 py-10 text-xs text-navy-500">
                      <Loader2 className="h-4 w-4 animate-spin" />
                      Loading conversations...
                    </div>
                  )}
                  {!loadingConversations && conversations.length === 0 && (
                    <p className="rounded-2xl border border-dashed border-navy-900/15 p-6 text-center text-xs text-navy-500">
                      No WhatsApp conversations match these filters yet.
                    </p>
                  )}
                  {conversations.map((c) => {
                    const active = selected?.id === c.id;
                    return (
                      <button
                        key={c.id}
                        type="button"
                        onClick={() => selectConversation(c)}
                        className={`w-full rounded-2xl border p-4 text-left transition ${
                          active
                            ? "border-gold-400 bg-alabaster-50 shadow-sm"
                            : "border-navy-900/10 bg-white hover:border-gold-300"
                        }`}
                      >
                        <div className="flex items-start justify-between gap-2">
                          <div className="min-w-0">
                            <p className="truncate text-sm font-semibold text-navy-900">
                              {c.profile_name || c.customer_name || "WhatsApp guest"}
                            </p>
                            <p className="font-mono text-[11px] text-navy-500">{c.phone_number}</p>
                          </div>
                          <div className="flex shrink-0 flex-col items-end gap-1">
                            {c.human_takeover ? (
                              <span className="inline-flex items-center gap-1 rounded-full bg-amber-100 px-2 py-0.5 text-[10px] font-semibold text-amber-800">
                                <UserRound className="h-3 w-3" />
                                Human
                              </span>
                            ) : (
                              <span className="inline-flex items-center gap-1 rounded-full bg-sky-100 px-2 py-0.5 text-[10px] font-semibold text-sky-800">
                                <Bot className="h-3 w-3" />
                                AI
                              </span>
                            )}
                            {c.open_escalations_count > 0 && (
                              <span className="inline-flex items-center gap-1 rounded-full bg-rose-100 px-2 py-0.5 text-[10px] font-semibold text-rose-800">
                                <ShieldAlert className="h-3 w-3" />
                                {c.open_escalations_count} open
                              </span>
                            )}
                          </div>
                        </div>
                        <p className="mt-2 line-clamp-2 text-xs text-navy-600">
                          {c.last_message_direction === "OUTBOUND" ? "ROOMZA: " : ""}
                          {c.last_message_body || "No messages yet"}
                        </p>
                        <p className="mt-1.5 text-[10px] text-navy-400">{formatDateTime(c.last_message_at)}</p>
                      </button>
                    );
                  })}
                </div>
              </div>
            </div>

            <div className="xl:col-span-7">
              <div className="rounded-3xl border border-navy-900/10 bg-white overflow-hidden">
                {!selected ? (
                  <div className="p-10 text-center">
                    <MessageSquare className="mx-auto h-8 w-8 text-navy-300" />
                    <p className="mt-3 font-serif text-xl font-semibold text-navy-900">Select a conversation</p>
                    <p className="mt-1 text-xs text-navy-500">
                      Read the chat, take over from the AI assistant, or send a manual WhatsApp reply.
                    </p>
                  </div>
                ) : (
                  <>
                    <div className="flex flex-wrap items-center justify-between gap-3 border-b border-navy-900/10 bg-alabaster-50 px-5 py-4">
                      <div>
                        <div className="flex flex-wrap items-center gap-2">
                          <h3 className="font-serif text-xl font-semibold text-navy-900">
                            {selected.profile_name || selected.customer_name || "WhatsApp guest"}
                          </h3>
                          {selected.human_takeover ? (
                            <span className="inline-flex items-center gap-1 rounded-full bg-amber-100 px-2.5 py-0.5 text-[10px] font-semibold text-amber-800">
                              <UserRound className="h-3 w-3" />
                              Human takeover — AI paused
                            </span>
                          ) : (
                            <span className="inline-flex items-center gap-1 rounded-full bg-sky-100 px-2.5 py-0.5 text-[10px] font-semibold text-sky-800">
                              <Bot className="h-3 w-3" />
                              AI assistant active
                            </span>
                          )}
                        </div>
                        <p className="mt-1 text-xs text-navy-600">
                          <span className="font-mono">{selected.phone_number}</span>
                          {selected.customer_name ? ` · ${selected.customer_name}` : " · Not linked to a customer yet"}
                          {selected.assigned_admin_username ? ` · Assigned to @${selected.assigned_admin_username}` : ""}
                        </p>
                      </div>
                      <div className="flex flex-wrap gap-2">
                        <button
                          type="button"
                          onClick={() => loadMessages(selected.id)}
                          className="inline-flex items-center gap-1.5 rounded-xl border border-navy-900/15 bg-white px-3 py-2 text-xs font-semibold text-navy-800 hover:border-gold-400"
                        >
                          <RefreshCw className={`h-3.5 w-3.5 ${loadingMessages ? "animate-spin" : ""}`} />
                          Messages
                        </button>
                        {selected.human_takeover ? (
                          <button
                            type="button"
                            disabled={busyConversation}
                            onClick={handleRelease}
                            className="inline-flex items-center gap-1.5 rounded-xl bg-navy-900 px-3 py-2 text-xs font-semibold text-gold-300 disabled:opacity-50"
                          >
                            <Bot className="h-3.5 w-3.5" />
                            Return to AI
                          </button>
                        ) : (
                          <button
                            type="button"
                            disabled={busyConversation}
                            onClick={handleTakeover}
                            className="inline-flex items-center gap-1.5 rounded-xl bg-navy-900 px-3 py-2 text-xs font-semibold text-gold-300 disabled:opacity-50"
                          >
                            <UserRound className="h-3.5 w-3.5" />
                            Take over
                          </button>
                        )}
                      </div>
                    </div>

                    <div className="h-[420px] space-y-3 overflow-y-auto bg-alabaster-50/60 p-5">
                      {loadingMessages && messages.length === 0 && (
                        <div className="flex items-center justify-center gap-2 py-14 text-xs text-navy-500">
                          <Loader2 className="h-4 w-4 animate-spin" />
                          Loading messages...
                        </div>
                      )}
                      {!loadingMessages && messages.length === 0 && (
                        <p className="py-12 text-center text-xs text-navy-500">No messages in this conversation yet.</p>
                      )}
                      {messages.map((m) => {
                        const outbound = m.direction === "OUTBOUND";
                        return (
                          <div key={m.id} className={`flex ${outbound ? "justify-end" : "justify-start"}`}>
                            <div
                              className={`max-w-[85%] rounded-2xl px-4 py-3 text-sm shadow-sm ${
                                outbound
                                  ? "bg-navy-900 text-white"
                                  : "border border-navy-900/10 bg-white text-navy-900"
                              }`}
                            >
                              <p className="whitespace-pre-wrap break-words">{m.body || "(no text content)"}</p>
                              {(m.media_available || m.message_type !== "text") && (
                                <p className={`mt-2 inline-flex items-center gap-1 text-[10px] ${outbound ? "text-gold-200" : "text-navy-500"}`}>
                                  <FileText className="h-3 w-3" />
                                  {m.message_type} media stored privately
                                </p>
                              )}
                              <div className={`mt-2 flex items-center gap-2 text-[10px] ${outbound ? "text-white/55" : "text-navy-400"}`}>
                                <span>{formatDateTime(m.created_at)}</span>
                                {outbound && <span>· {m.status}</span>}
                                {m.error && <span className="text-rose-300">· {m.error}</span>}
                              </div>
                            </div>
                          </div>
                        );
                      })}
                      <div ref={messagesEndRef} />
                    </div>

                    <form onSubmit={handleSendReply} className="border-t border-navy-900/10 bg-white p-4 space-y-2">
                      <textarea
                        rows={3}
                        value={replyText}
                        onChange={(e) => setReplyText(e.target.value)}
                        placeholder="Type a WhatsApp reply as the ROOMZA team..."
                        className="w-full rounded-2xl border border-navy-900/15 bg-alabaster-50 px-4 py-3 text-sm focus:border-gold-400 focus:outline-none"
                      />
                      <div className="flex flex-wrap items-center justify-between gap-2">
                        <p className="text-[11px] text-navy-500">
                          Sending a reply pauses the AI assistant and assigns this chat to you.
                        </p>
                        <button
                          type="submit"
                          disabled={sendingReply || !replyText.trim()}
                          className="inline-flex items-center gap-2 rounded-xl bg-gradient-to-r from-gold-400 to-gold-500 px-5 py-2.5 text-xs font-bold uppercase tracking-wider text-navy-950 hover:brightness-110 disabled:opacity-50"
                        >
                          {sendingReply ? <Loader2 className="h-3.5 w-3.5 animate-spin" /> : <Send className="h-3.5 w-3.5" />}
                          Send reply
                        </button>
                      </div>
                    </form>
                  </>
                )}
              </div>
            </div>
          </div>

          <div className="rounded-3xl border border-navy-900/10 bg-white p-5 space-y-4">
            <div className="flex flex-wrap items-center justify-between gap-3">
              <div>
                <h2 className="font-serif text-xl font-semibold text-navy-900">Human support escalations</h2>
                <p className="text-xs text-navy-500">
                  Requests that need a person: refunds, complaints, verification problems, booking conflicts and access issues.
                </p>
              </div>
              <div className="flex flex-wrap gap-2">
                <input
                  value={escalationSearch}
                  onChange={(e) => setEscalationSearch(e.target.value)}
                  placeholder="Search escalations..."
                  className="rounded-xl border border-navy-900/15 bg-alabaster-50 px-3 py-2 text-xs"
                />
                <select
                  value={escalationStatusFilter}
                  onChange={(e) => setEscalationStatusFilter(e.target.value)}
                  className="rounded-xl border border-navy-900/15 bg-alabaster-50 px-3 py-2 text-xs"
                >
                  <option value="ALL">All</option>
                  <option value="OPEN">Open</option>
                  <option value="IN_PROGRESS">In progress</option>
                  <option value="RESOLVED">Resolved</option>
                </select>
                <button
                  type="button"
                  onClick={() => loadEscalations()}
                  className="inline-flex items-center gap-1.5 rounded-xl border border-navy-900/15 px-3 py-2 text-xs font-semibold text-navy-800 hover:border-gold-400"
                >
                  <RefreshCw className="h-3.5 w-3.5" />
                  Refresh
                </button>
              </div>
            </div>

            {escalations.length === 0 && (
              <p className="rounded-2xl border border-dashed border-navy-900/15 p-8 text-center text-xs text-navy-500">
                No support escalations match these filters.
              </p>
            )}

            <div className="space-y-3">
              {escalations.map((esc) => {
                const resolved = esc.status === "RESOLVED";
                return (
                  <div key={esc.id} className={`rounded-2xl border p-5 space-y-3 ${resolved ? "border-navy-900/10 bg-alabaster-50/60" : "border-amber-200 bg-amber-50/40"}`}>
                    <div className="flex flex-wrap items-start justify-between gap-3">
                      <div>
                        <div className="flex flex-wrap items-center gap-2">
                          <span className="font-mono text-xs font-bold text-navy-900">#{esc.id}</span>
                          <span
                            className={`rounded-full px-2.5 py-0.5 text-[10px] font-semibold uppercase tracking-wider ${
                              esc.status === "OPEN"
                                ? "bg-rose-100 text-rose-800"
                                : esc.status === "IN_PROGRESS"
                                  ? "bg-amber-100 text-amber-800"
                                  : "bg-emerald-100 text-emerald-800"
                            }`}
                          >
                            {esc.status.replace("_", " ")}
                          </span>
                          {esc.assigned_admin_username && (
                            <span className="text-[11px] text-navy-600">Assigned to @{esc.assigned_admin_username}</span>
                          )}
                        </div>
                        <p className="mt-2 font-semibold text-navy-900">{esc.reason}</p>
                        {esc.details && <p className="mt-1 whitespace-pre-wrap text-xs text-navy-700">{esc.details}</p>}
                        <p className="mt-2 text-[11px] text-navy-600">
                          {esc.conversation_profile_name || "WhatsApp guest"} ·{" "}
                          <span className="font-mono">{esc.conversation_phone}</span>
                          {esc.customer_name ? ` · ${esc.customer_name}` : ""}
                          {esc.booking_reference ? ` · Booking ${esc.booking_reference}` : ""} · {formatDateTime(esc.created_at)}
                        </p>
                      </div>
                      <button
                        type="button"
                        onClick={() => openConversationFromEscalation(esc)}
                        className="inline-flex items-center gap-1.5 rounded-xl border border-navy-900/15 bg-white px-3 py-2 text-xs font-semibold text-navy-800 hover:border-gold-400"
                      >
                        <MessageSquare className="h-3.5 w-3.5" />
                        Open chat
                      </button>
                    </div>

                    {resolved ? (
                      <div className="rounded-xl border border-emerald-200 bg-emerald-50 px-4 py-3 text-xs text-emerald-900">
                        <CheckCircle2 className="mr-1.5 inline h-3.5 w-3.5" />
                        Resolved {formatDateTime(esc.resolved_at)}: {esc.resolution_note}
                      </div>
                    ) : (
                      <div className="grid gap-2 sm:grid-cols-[1fr_auto_auto]">
                        <input
                          value={escalationNotes[esc.id] || ""}
                          onChange={(e) => setEscalationNotes((prev) => ({ ...prev, [esc.id]: e.target.value }))}
                          placeholder="Resolution note (required to resolve)"
                          className="rounded-xl border border-navy-900/15 bg-white px-3 py-2 text-xs"
                        />
                        {esc.status === "OPEN" && (
                          <button
                            type="button"
                            disabled={escalationBusyId === esc.id}
                            onClick={() => handleAssignEscalation(esc)}
                            className="inline-flex items-center justify-center gap-1.5 rounded-xl border border-navy-900/15 bg-white px-4 py-2 text-xs font-semibold text-navy-800 hover:border-gold-400 disabled:opacity-50"
                          >
                            <UserCheck className="h-3.5 w-3.5" />
                            Assign to me
                          </button>
                        )}
                        <button
                          type="button"
                          disabled={escalationBusyId === esc.id}
                          onClick={() => handleResolveEscalation(esc)}
                          className="inline-flex items-center justify-center gap-1.5 rounded-xl bg-navy-900 px-4 py-2 text-xs font-semibold text-gold-300 disabled:opacity-50"
                        >
                          {escalationBusyId === esc.id ? (
                            <Loader2 className="h-3.5 w-3.5 animate-spin" />
                          ) : (
                            <CheckCircle2 className="h-3.5 w-3.5" />
                          )}
                          Resolve
                        </button>
                      </div>
                    )}
                  </div>
                );
              })}
            </div>
          </div>
        </>
      )}

      {section === "identity" && (
        <div className="space-y-4">
          <div className="rounded-3xl border border-navy-900/10 bg-white p-5 space-y-4">
            <div className="flex flex-wrap items-center justify-between gap-3">
              <div>
                <h2 className="font-serif text-xl font-semibold text-navy-900">Identity verification queue</h2>
                <p className="text-xs text-navy-500">
                  Review submitted registrations and documents. Automated provider checks are clearly identified; manual
                  approval requires a reviewer note. Documents are private and auto-purged after the retention period.
                </p>
              </div>
              <button
                type="button"
                onClick={() => loadIdentity()}
                className="inline-flex items-center gap-1.5 rounded-xl border border-navy-900/15 px-3 py-2 text-xs font-semibold text-navy-800 hover:border-gold-400"
              >
                <RefreshCw className={`h-3.5 w-3.5 ${identityLoading ? "animate-spin" : ""}`} />
                Refresh
              </button>
            </div>
            <div className="flex flex-wrap gap-2">
              <input
                value={identitySearch}
                onChange={(e) => setIdentitySearch(e.target.value)}
                placeholder="Search name, phone, email..."
                className="min-w-[200px] flex-1 rounded-xl border border-navy-900/15 bg-alabaster-50 px-3 py-2 text-xs"
              />
              <select
                value={identityStatusFilter}
                onChange={(e) => setIdentityStatusFilter(e.target.value)}
                className="rounded-xl border border-navy-900/15 bg-alabaster-50 px-3 py-2 text-xs"
              >
                <option value="ALL">All statuses</option>
                <option value="MANUAL_REVIEW">Manual review</option>
                <option value="PENDING">Pending</option>
                <option value="VERIFIED">Verified</option>
                <option value="FAILED">Failed</option>
                <option value="NOT_STARTED">Not started</option>
              </select>
            </div>
          </div>

          {identityLoading && identityRows.length === 0 && (
            <div className="flex items-center justify-center gap-2 rounded-3xl border border-navy-900/10 bg-white py-14 text-xs text-navy-500">
              <Loader2 className="h-4 w-4 animate-spin" />
              Loading identity registrations...
            </div>
          )}

          {!identityLoading && identityRows.length === 0 && (
            <p className="rounded-3xl border border-dashed border-navy-900/15 bg-white p-10 text-center text-xs text-navy-500">
              No identity registrations match these filters.
            </p>
          )}

          <div className="space-y-4">
            {identityRows.map((row) => {
              const summary = row.result_summary || {};
              const reviewable = ["MANUAL_REVIEW", "PENDING", "FAILED"].includes(row.status);
              const busy = identityBusyId === row.id;
              return (
                <div key={row.id} className="rounded-3xl border border-navy-900/10 bg-white p-5 space-y-4">
                  <div className="flex flex-wrap items-start justify-between gap-3">
                    <div>
                      <div className="flex flex-wrap items-center gap-2">
                        <h3 className="font-serif text-xl font-semibold text-navy-900">
                          {row.full_name || "Unnamed applicant"}
                        </h3>
                        <StatusPill status={row.status} />
                        <span className="rounded-full bg-alabaster-100 px-2.5 py-0.5 text-[10px] font-semibold uppercase tracking-wider text-navy-600">
                          provider: {row.provider}
                        </span>
                      </div>
                      <p className="mt-1 text-xs text-navy-600">
                        <span className="font-mono">{row.whatsapp_number}</span>
                        {row.email ? ` · ${row.email}` : ""}
                        {row.customer_name ? ` · Customer: ${row.customer_name}` : ""}
                      </p>
                      <p className="mt-1 text-[11px] text-navy-500">
                        Created {formatDateTime(row.created_at)} · Submitted {formatDateTime(row.submitted_at)} · Expires{" "}
                        {formatDateTime(row.expires_at)}
                        {row.verified_at ? ` · Verified ${formatDateTime(row.verified_at)}` : ""}
                      </p>
                    </div>
                    <div className="text-right text-[11px] text-navy-500">
                      <p>
                        ID document:{" "}
                        <span className="font-semibold text-navy-800">{row.has_id_document ? "on file" : "not available"}</span>
                      </p>
                      <p>
                        Selfie: <span className="font-semibold text-navy-800">{row.has_selfie ? "on file" : "not available"}</span>
                      </p>
                      {row.documents_purged_at && (
                        <p className="text-amber-700">Purged {formatDateTime(row.documents_purged_at)}</p>
                      )}
                    </div>
                  </div>

                  {row.residential_address && (
                    <details className="rounded-2xl border border-navy-900/10 bg-alabaster-50 px-4 py-3 text-xs text-navy-700">
                      <summary className="cursor-pointer font-semibold text-navy-800">Submitted details (sensitive)</summary>
                      <p className="mt-2 whitespace-pre-wrap">{row.residential_address}</p>
                    </details>
                  )}

                  {(typeof summary.message === "string" && summary.message) ||
                  (typeof summary.fallback_reason === "string" && summary.fallback_reason) ||
                  (typeof summary.reason === "string" && summary.reason) ? (
                    <div className="rounded-2xl border border-navy-900/10 bg-alabaster-50 px-4 py-3 text-xs text-navy-700 space-y-1">
                      {typeof summary.message === "string" && summary.message && <p>{summary.message}</p>}
                      {typeof summary.fallback_reason === "string" && summary.fallback_reason && (
                        <p className="text-amber-800">Provider fallback: {summary.fallback_reason}</p>
                      )}
                      {typeof summary.reason === "string" && summary.reason && <p>Reason: {summary.reason}</p>}
                      {summary.simulated === true && (
                        <p className="font-semibold text-amber-800">Simulated sandbox result — not a real identity check.</p>
                      )}
                    </div>
                  ) : null}

                  <div className="flex flex-wrap gap-2">
                    <button
                      type="button"
                      disabled={!row.has_id_document || busy}
                      onClick={() => handleOpenDocument(row, "id_document")}
                      className="inline-flex items-center gap-1.5 rounded-xl border border-navy-900/15 bg-white px-3 py-2 text-xs font-semibold text-navy-800 hover:border-gold-400 disabled:opacity-40"
                    >
                      <FileText className="h-3.5 w-3.5" />
                      Open ID document
                    </button>
                    <button
                      type="button"
                      disabled={!row.has_selfie || busy}
                      onClick={() => handleOpenDocument(row, "selfie")}
                      className="inline-flex items-center gap-1.5 rounded-xl border border-navy-900/15 bg-white px-3 py-2 text-xs font-semibold text-navy-800 hover:border-gold-400 disabled:opacity-40"
                    >
                      <FileText className="h-3.5 w-3.5" />
                      Open selfie
                    </button>
                    {row.status === "VERIFIED" && (
                      <span className="inline-flex items-center gap-1.5 rounded-xl bg-emerald-50 px-3 py-2 text-xs font-semibold text-emerald-800">
                        <CheckCircle2 className="h-3.5 w-3.5" />
                        Verified for bookings
                      </span>
                    )}
                    {row.status === "FAILED" && (
                      <span className="inline-flex items-center gap-1.5 rounded-xl bg-rose-50 px-3 py-2 text-xs font-semibold text-rose-800">
                        <XCircle className="h-3.5 w-3.5" />
                        Verification failed
                      </span>
                    )}
                    {row.status === "MANUAL_REVIEW" && (
                      <span className="inline-flex items-center gap-1.5 rounded-xl bg-amber-50 px-3 py-2 text-xs font-semibold text-amber-800">
                        <Clock className="h-3.5 w-3.5" />
                        Awaiting manual compliance review
                      </span>
                    )}
                  </div>

                  {reviewable && (
                    <div className="rounded-2xl border border-navy-900/10 bg-alabaster-50 p-4 space-y-3">
                      <p className="text-xs font-semibold text-navy-800">
                        Record a manual review decision for this registration
                      </p>
                      {row.status === "PENDING" && (
                        <p className="text-[11px] text-amber-800">
                          This registration is still PENDING with the configured provider. Only override manually after
                          confirming the provider cannot complete it.
                        </p>
                      )}
                      <textarea
                        rows={2}
                        value={identityNotes[row.id] || ""}
                        onChange={(e) => setIdentityNotes((prev) => ({ ...prev, [row.id]: e.target.value }))}
                        placeholder="Review note (required): what did you check?"
                        className="w-full rounded-xl border border-navy-900/15 bg-white px-3 py-2 text-xs"
                      />
                      <div className="flex flex-wrap gap-2">
                        <button
                          type="button"
                          disabled={busy || !(identityNotes[row.id] || "").trim()}
                          onClick={() => handleReviewIdentity(row, "VERIFIED")}
                          className="inline-flex items-center gap-1.5 rounded-xl bg-emerald-700 px-4 py-2 text-xs font-semibold text-white hover:bg-emerald-800 disabled:opacity-50"
                        >
                          {busy ? <Loader2 className="h-3.5 w-3.5 animate-spin" /> : <ShieldCheck className="h-3.5 w-3.5" />}
                          Approve verification (VERIFIED)
                        </button>
                        <button
                          type="button"
                          disabled={busy || !(identityNotes[row.id] || "").trim()}
                          onClick={() => handleReviewIdentity(row, "FAILED")}
                          className="inline-flex items-center gap-1.5 rounded-xl border border-rose-300 bg-white px-4 py-2 text-xs font-semibold text-rose-700 hover:bg-rose-50 disabled:opacity-50"
                        >
                          <XCircle className="h-3.5 w-3.5" />
                          Reject (FAILED)
                        </button>
                      </div>
                    </div>
                  )}

                  {row.audit_logs && row.audit_logs.length > 0 && (
                    <details className="text-[11px] text-navy-600">
                      <summary className="cursor-pointer font-semibold text-navy-700">Audit trail ({row.audit_logs.length})</summary>
                      <ul className="mt-2 space-y-1.5">
                        {row.audit_logs.slice(0, 8).map((log) => (
                          <li key={log.id} className="rounded-lg bg-alabaster-50 px-3 py-1.5">
                            <span className="font-semibold">{log.action}</span> · {formatDateTime(log.created_at)}
                            {log.message ? ` — ${log.message}` : ""}
                          </li>
                        ))}
                      </ul>
                    </details>
                  )}
                </div>
              );
            })}
          </div>
        </div>
      )}
    </div>
  );
}
