"use client";

import React, { useCallback, useEffect, useRef, useState } from "react";
import { ProtectedRoute } from "@/components/ProtectedRoute";
import { useAuth } from "@/lib/auth-context";
import { api } from "@/lib/api";
import { jsPDF } from "jspdf";
import {
  Activity,
  AlertOctagon,
  BarChart3,
  Building2,
  CalendarCheck,
  Database,
  Download,
  FileSpreadsheet,
  FileText,
  History,
  LayoutDashboard,
  Lock,
  LogOut,
  Menu,
  Mic,
  RefreshCw,
  RotateCcw,
  Search,
  Settings,
  ShieldAlert,
  UserCheck,
  UserCog,
  Users,
  Volume2,
  X,
} from "lucide-react";
const CANONICAL_TARGET_FIELDS = [
  "project_name", "city", "location", "property_type", "configuration",
  "price_display", "min_budget", "max_budget", "carpet_area", "status", "amenities",
];

function PaginationControls({
  offset,
  limit,
  total,
  onPageChange,
}: {
  offset: number;
  limit: number;
  total: number;
  onPageChange: (nextOffset: number) => void;
}) {
  const canPrev = offset > 0;
  const canNext = offset + limit < total;
  return (
    <div className="flex items-center justify-between text-xs text-slate-600">
      <span>
        Showing {total === 0 ? 0 : offset + 1}–{Math.min(offset + limit, total)} of {total}
      </span>
      <div className="flex gap-2">
        <button
          type="button"
          disabled={!canPrev}
          onClick={() => onPageChange(Math.max(0, offset - limit))}
          className="px-2.5 py-1 border border-slate-200 rounded-lg disabled:opacity-40"
        >
          Prev
        </button>
        <button
          type="button"
          disabled={!canNext}
          onClick={() => onPageChange(offset + limit)}
          className="px-2.5 py-1 border border-slate-200 rounded-lg disabled:opacity-40"
        >
          Next
        </button>
      </div>
    </div>
  );
}

type SuperOwnerMenu =
  | "overview"
  | "customers"
  | "conversations"
  | "recordings"
  | "bookings"
  | "properties"
  | "advisors"
  | "users"
  | "ingestion"
  | "audit"
  | "usage"
  | "settings";

type CustomerDetailTab = "profile" | "requirements" | "conversations" | "recordings" | "bookings" | "passes";

function sanitizeForExport(text: string): string {
  return String(text || "").replace(/\b(otp|verification\s*code)\s*[:\-]?\s*\d{4,8}\b/gi, "[REDACTED]");
}

function formatDuration(seconds: number): string {
  const s = Math.max(0, Math.round(seconds || 0));
  const mins = Math.floor(s / 60);
  const rem = s % 60;
  return mins > 0 ? `${mins}m ${rem}s` : `${rem}s`;
}

function parseTranscriptMessages(raw: string): Array<{ speaker: string; text: string }> {
  const lines = String(raw || "")
    .split(/\r?\n/)
    .map((l) => l.trim())
    .filter(Boolean);
  return lines.map((line) => {
    if (/^\[?(customer|user)\]?\s*:/i.test(line)) {
      return { speaker: "CUSTOMER", text: line.replace(/^\[?(customer|user)\]?\s*:\s*/i, "") };
    }
    if (/^\[?(assistant|ai assistant|advisor)\]?\s*:/i.test(line)) {
      return { speaker: "AI ASSISTANT", text: line.replace(/^\[?(assistant|ai assistant|advisor)\]?\s*:\s*/i, "") };
    }
    return { speaker: "TRANSCRIPT", text: line };
  });
}

export default function SuperOwnerDashboard() {
  const { session, logout } = useAuth();
  const [activeMenu, setActiveMenu] = useState<SuperOwnerMenu>("overview");
  const [mobileNavOpen, setMobileNavOpen] = useState(false);

  // 1. Overview State
  const [overview, setOverview] = useState<any | null>(null);
  const [overviewLoading, setOverviewLoading] = useState(false);
  const [overviewStart, setOverviewStart] = useState("");
  const [overviewEnd, setOverviewEnd] = useState("");

  // 2. Customers State
  const [customers, setCustomers] = useState<any[]>([]);
  const [customersTotal, setCustomersTotal] = useState(0);
  const [customersSearch, setCustomersSearch] = useState("");
  const [customersOffset, setCustomersOffset] = useState(0);
  const [customersSortBy, setCustomersSortBy] = useState("created_at");
  const [customersSortDir, setCustomersSortDir] = useState("desc");
  const [customersLoading, setCustomersLoading] = useState(false);
  const [selectedCustomer, setSelectedCustomer] = useState<any | null>(null);
  const [customerTab, setCustomerTab] = useState<CustomerDetailTab>("profile");

  // 3 & 4. Conversations & Recordings State
  const [conversations, setConversations] = useState<any[]>([]);
  const [conversationsTotal, setConversationsTotal] = useState(0);
  const [conversationsSearch, setConversationsSearch] = useState("");
  const [conversationsOffset, setConversationsOffset] = useState(0);
  const [conversationsLoading, setConversationsLoading] = useState(false);
  const [confirmAuditModal, setConfirmAuditModal] = useState<{ type: "transcript" | "audio"; sessionId: string } | null>(null);
  const [privTranscript, setPrivTranscript] = useState<any | null>(null);
  const [privAudio, setPrivAudio] = useState<any | null>(null);
  const [privLoading, setPrivLoading] = useState(false);
  const [privError, setPrivError] = useState<string | null>(null);
  const audioRef = useRef<HTMLAudioElement | null>(null);

  // 5. Bookings State
  const [bookings, setBookings] = useState<any[]>([]);
  const [bookingsTotal, setBookingsTotal] = useState(0);
  const [bookingsSearch, setBookingsSearch] = useState("");
  const [bookingsStatus, setBookingsStatus] = useState("");
  const [bookingsLoading, setBookingsLoading] = useState(false);
  const [selectedBooking, setSelectedBooking] = useState<any | null>(null);

  // 6 & 7. Properties & Advisors State
  const [propList, setPropList] = useState<any[]>([]);
  const [advisorList, setAdvisorList] = useState<any[]>([]);
  const [propAdvLoading, setPropAdvLoading] = useState(false);

  // 8. User Management State
  const [users, setUsers] = useState<any[]>([]);
  const [usersLoading, setUsersLoading] = useState(false);
  const [newUserEmail, setNewUserEmail] = useState("");
  const [newUserPass, setNewUserPass] = useState("");
  const [newUserRole, setNewUserRole] = useState<"admin" | "advisor">("admin");
  const [reauthPassword, setReauthPassword] = useState("");
  const [userMgmtMsg, setUserMgmtMsg] = useState<string | null>(null);
  const [userMgmtErr, setUserMgmtErr] = useState<string | null>(null);

  // 9. Dataset Ingestion State
  const [batches, setBatches] = useState<any[]>([]);
  const [batchesLoading, setBatchesLoading] = useState(false);
  const [selectedFile, setSelectedFile] = useState<File | null>(null);
  const [previewData, setPreviewData] = useState<any | null>(null);
  const [mappings, setMappings] = useState<Record<string, string>>({});
  const [conflictStrategy, setConflictStrategy] = useState("new_version");
  const [ingestionLoading, setIngestionLoading] = useState(false);
  const [ingestionMessage, setIngestionMessage] = useState<string | null>(null);
  const [ingestionError, setIngestionError] = useState<string | null>(null);
  const [rollbackLoading, setRollbackLoading] = useState<string | null>(null);
  const fileInputRef = useRef<HTMLInputElement | null>(null);

  // 10. Audit Logs State
  const [auditLogs, setAuditLogs] = useState<any[]>([]);
  const [auditActionFilter, setAuditActionFilter] = useState("");
  const [auditResourceFilter, setAuditResourceFilter] = useState("");
  const [auditLimit] = useState(20);
  const [auditOffset, setAuditOffset] = useState(0);
  const [auditLoading, setAuditLoading] = useState(false);

  // 11. Usage Monitoring State
  const [usageData, setUsageData] = useState<any | null>(null);
  const [usageLoading, setUsageLoading] = useState(false);

  const fetchOverview = useCallback(async () => {
    setOverviewLoading(true);
    try {
      const data = await api.superOwner.getOverview({
        start_date: overviewStart || undefined,
        end_date: overviewEnd || undefined,
      });
      setOverview(data);
    } catch {
      // handled silently
    } finally {
      setOverviewLoading(false);
    }
  }, [overviewStart, overviewEnd]);

  const fetchCustomers = useCallback(async () => {
    setCustomersLoading(true);
    try {
      const data = await api.superOwner.getCustomers({
        search: customersSearch || undefined,
        sort_by: customersSortBy,
        sort_dir: customersSortDir,
        limit: 15,
        offset: customersOffset,
      });
      setCustomers(data.items || []);
      setCustomersTotal(data.total || 0);
    } finally {
      setCustomersLoading(false);
    }
  }, [customersSearch, customersSortBy, customersSortDir, customersOffset]);

  const fetchConversations = useCallback(async () => {
    setConversationsLoading(true);
    try {
      const data = await api.superOwner.getConversations({
        search: conversationsSearch || undefined,
        limit: 20,
        offset: conversationsOffset,
      });
      setConversations(data.items || []);
      setConversationsTotal(data.total || 0);
    } finally {
      setConversationsLoading(false);
    }
  }, [conversationsSearch, conversationsOffset]);

  const fetchBookings = useCallback(async () => {
    setBookingsLoading(true);
    try {
      const data = await api.superOwner.getBookings({
        search: bookingsSearch || undefined,
        status_filter: bookingsStatus || undefined,
        limit: 30,
      });
      setBookings(data.items || []);
      setBookingsTotal(data.total || 0);
    } finally {
      setBookingsLoading(false);
    }
  }, [bookingsSearch, bookingsStatus]);

  const fetchPropertiesAdvisors = useCallback(async () => {
    setPropAdvLoading(true);
    try {
      const data = await api.superOwner.getPropertiesAdvisors();
      setPropList(data.properties || []);
      setAdvisorList(data.advisors || []);
    } finally {
      setPropAdvLoading(false);
    }
  }, []);

  const fetchUsers = useCallback(async () => {
    setUsersLoading(true);
    try {
      const data = await api.superOwner.getUsers();
      setUsers(Array.isArray(data) ? data : []);
    } finally {
      setUsersLoading(false);
    }
  }, []);

  const fetchBatches = useCallback(async () => {
    setBatchesLoading(true);
    try {
      const data = await api.superOwner.getBatches();
      setBatches(data);
    } finally {
      setBatchesLoading(false);
    }
  }, []);

  const fetchAuditLogs = useCallback(async () => {
    setAuditLoading(true);
    try {
      const data = await api.superOwner.getAuditLogs({
        action: auditActionFilter || undefined,
        resource_type: auditResourceFilter || undefined,
        limit: auditLimit,
        offset: auditOffset,
      });
      setAuditLogs(data);
    } finally {
      setAuditLoading(false);
    }
  }, [auditActionFilter, auditResourceFilter, auditLimit, auditOffset]);

  const fetchUsage = useCallback(async () => {
    setUsageLoading(true);
    try {
      const data = await api.superOwner.getUsage();
      setUsageData(data);
    } finally {
      setUsageLoading(false);
    }
  }, []);

  useEffect(() => {
    if (!session || session.role !== "super_owner") return;
    if (activeMenu === "overview") fetchOverview();
    else if (activeMenu === "customers") fetchCustomers();
    else if (activeMenu === "conversations" || activeMenu === "recordings") fetchConversations();
    else if (activeMenu === "bookings") fetchBookings();
    else if (activeMenu === "properties" || activeMenu === "advisors") fetchPropertiesAdvisors();
    else if (activeMenu === "users") fetchUsers();
    else if (activeMenu === "ingestion") fetchBatches();
    else if (activeMenu === "audit") fetchAuditLogs();
    else if (activeMenu === "usage") fetchUsage();
  }, [
    session,
    activeMenu,
    fetchOverview,
    fetchCustomers,
    fetchConversations,
    fetchBookings,
    fetchPropertiesAdvisors,
    fetchUsers,
    fetchBatches,
    fetchAuditLogs,
    fetchUsage,
  ]);

  const handleOpenCustomerDetail = async (customerId: string) => {
    const detail = await api.superOwner.getCustomerDetail(customerId);
    setSelectedCustomer(detail);
    setCustomerTab("profile");
  };

  const handleInspectTranscript = async (sessionId: string) => {
    setPrivLoading(true);
    setPrivError(null);
    try {
      const res = await api.superOwner.getTranscript(sessionId);
      setPrivTranscript(res);
      setConfirmAuditModal(null);
    } catch (err: any) {
      setPrivError(err.message || "Failed to decrypt transcript.");
    } finally {
      setPrivLoading(false);
    }
  };

  const handleInspectAudio = async (sessionId: string) => {
    setPrivLoading(true);
    setPrivError(null);
    try {
      const res = await api.superOwner.getAudio(sessionId);
      setPrivAudio(res);
      setConfirmAuditModal(null);
    } catch (err: any) {
      setPrivError(err.message || "Failed to inspect recording.");
    } finally {
      setPrivLoading(false);
    }
  };

  const handleDownloadConversationPdf = async (sessionId: string) => {
    try {
      const res = await api.superOwner.getTranscript(sessionId);
      await api.superOwner.auditPdfDownload(sessionId);
      const doc = new jsPDF({ unit: "pt", format: "a4" });
      doc.setFontSize(14);
      doc.text("Brainmagic Real Estate Voice AI — Conversation Transcript", 40, 48);
      doc.setFontSize(10);
      doc.text(`Session ID: ${res.session_id}   |   Duration: ${formatDuration(res.duration_seconds)}`, 40, 68);
      const cleanLines = doc.splitTextToSize(sanitizeForExport(res.decrypted_transcript || "No transcript recorded."), 515);
      let y = 94;
      for (const line of cleanLines) {
        if (y > 780) {
          doc.addPage();
          y = 48;
        }
        doc.text(line, 40, y);
        y += 14;
      }
      doc.save(`Conversation_${res.session_id}.pdf`);
    } catch (err: any) {
      setPrivError(err.message || "Failed to export conversation PDF.");
    }
  };

  const handleDownloadSiteVisitPdf = (booking: any) => {
    const doc = new jsPDF({ unit: "pt", format: "a4" });
    doc.setFontSize(15);
    doc.text("Brainmagic Real Estate — Site Visit Confirmation", 40, 50);
    doc.setFontSize(11);
    const rows = [
      `Visiting ID: ${booking.visiting_id || "N/A"}`,
      `Customer Name: ${booking.customer_name || "N/A"}`,
      `Phone: ${booking.phone || "N/A"}`,
      `Email: ${booking.email || "N/A"}`,
      `Property: ${booking.property_name || "N/A"} (${booking.city || ""})`,
      `Visit Date: ${booking.visit_date || "N/A"}`,
      `Time Slot: ${booking.visit_time || "N/A"}`,
      `Assigned Advisor: ${booking.assigned_agent || "Unassigned"}`,
      `Booking Status: ${booking.booking_status || "confirmed"}`,
    ];
    rows.forEach((line, idx) => doc.text(line, 40, 86 + idx * 20));
    doc.save(`Visitor_Pass_${booking.visiting_id || "booking"}.pdf`);
  };

  const handleCreateUser = async (e: React.FormEvent) => {
    e.preventDefault();
    setUserMgmtErr(null);
    setUserMgmtMsg(null);
    try {
      await api.superOwner.createUser({
        email: newUserEmail,
        password: newUserPass,
        role: newUserRole,
        reauth_password: reauthPassword,
      });
      setNewUserEmail("");
      setNewUserPass("");
      setReauthPassword("");
      setUserMgmtMsg("Operational user account created.");
      fetchUsers();
    } catch (err: any) {
      setUserMgmtErr(err.message || "Failed to create user.");
    }
  };

  const handleToggleUserStatus = async (userId: string, nextActive: boolean) => {
    setUserMgmtErr(null);
    setUserMgmtMsg(null);
    if (!reauthPassword) {
      setUserMgmtErr("Enter your Super Owner password in the Reauthentication field first.");
      return;
    }
    try {
      await api.superOwner.updateUserStatus(userId, nextActive, reauthPassword);
      setUserMgmtMsg(`User account ${nextActive ? "activated" : "deactivated"}.`);
      fetchUsers();
    } catch (err: any) {
      setUserMgmtErr(err.message || "Failed to update user status.");
    }
  };

  const handleFileChange = async (e: React.ChangeEvent<HTMLInputElement>) => {
    const file = e.target.files?.[0];
    if (!file) return;
    setSelectedFile(file);
    setIngestionError(null);
    setIngestionMessage(null);
    setIngestionLoading(true);
    try {
      const preview = await api.superOwner.previewIngestion(file);
      setPreviewData(preview);
      const initialMap: Record<string, string> = {};
      if (preview.suggested_mapping) {
        Object.entries(preview.suggested_mapping).forEach(([k, v]) => {
          if (v) initialMap[k] = String(v);
        });
      }
      setMappings(initialMap);
    } catch (err: any) {
      setIngestionError(err.message || "Failed to preview file");
    } finally {
      setIngestionLoading(false);
    }
  };

  const handleExecuteIngestion = async () => {
    if (!selectedFile) return;
    setIngestionLoading(true);
    setIngestionError(null);
    setIngestionMessage(null);
    try {
      const res = await api.superOwner.executeIngestion(selectedFile, mappings, conflictStrategy);
      setIngestionMessage(
        `Ingestion ${res.status}: Imported ${res.imported_rows} rows (Skipped: ${res.skipped_rows}, Failed: ${res.failed_rows}).`
      );
      setSelectedFile(null);
      setPreviewData(null);
      if (fileInputRef.current) fileInputRef.current.value = "";
      fetchBatches();
    } catch (err: any) {
      setIngestionError(err.message || "Failed to execute ingestion");
    } finally {
      setIngestionLoading(false);
    }
  };

  const handleRollback = async (batchId: string) => {
    if (!confirm("Are you sure you want to roll back this ingestion batch?")) return;
    setRollbackLoading(batchId);
    try {
      const res = await api.superOwner.rollbackIngestion(batchId);
      setIngestionMessage(`Rollback ${res.status}: Removed ${res.rows_deleted} rows.`);
      fetchBatches();
    } catch (err: any) {
      setIngestionError(err.message || "Rollback failed");
    } finally {
      setRollbackLoading(null);
    }
  };

  const menuItems: Array<{ id: SuperOwnerMenu; label: string; icon: React.ReactNode }> = [
    { id: "overview", label: "Dashboard Overview", icon: <LayoutDashboard className="w-4 h-4" /> },
    { id: "customers", label: "Customer Management", icon: <Users className="w-4 h-4" /> },
    { id: "conversations", label: "Conversation History", icon: <History className="w-4 h-4" /> },
    { id: "recordings", label: "Voice Recordings", icon: <Mic className="w-4 h-4" /> },
    { id: "bookings", label: "Booking Management", icon: <CalendarCheck className="w-4 h-4" /> },
    { id: "properties", label: "Property Management", icon: <Building2 className="w-4 h-4" /> },
    { id: "advisors", label: "Advisor Management", icon: <UserCheck className="w-4 h-4" /> },
    { id: "users", label: "User Management", icon: <UserCog className="w-4 h-4" /> },
    { id: "ingestion", label: "Dataset Ingestion", icon: <Database className="w-4 h-4" /> },
    { id: "audit", label: "Audit Trail", icon: <ShieldAlert className="w-4 h-4" /> },
    { id: "usage", label: "Usage Monitoring", icon: <BarChart3 className="w-4 h-4" /> },
    { id: "settings", label: "Account Settings", icon: <Settings className="w-4 h-4" /> },
  ];

  return (
    <ProtectedRoute allowedRoles={["super_owner"]}>
      <div className="min-h-screen bg-slate-50 text-slate-900 flex flex-col lg:flex-row">
        {/* Mobile Header Bar */}
        <div className="lg:hidden flex items-center justify-between px-4 py-3 bg-white border-b border-sky-100 sticky top-0 z-30">
          <div className="flex items-center gap-2">
            <ShieldAlert className="w-5 h-5 text-sky-600" />
            <span className="font-bold text-sm text-slate-900">Super Owner Console</span>
          </div>
          <button
            type="button"
            onClick={() => setMobileNavOpen((v) => !v)}
            className="p-2 rounded-lg border border-slate-200 text-slate-700"
            aria-label="Toggle navigation"
          >
            {mobileNavOpen ? <X className="w-4 h-4" /> : <Menu className="w-4 h-4" />}
          </button>
        </div>

        {/* Sidebar Navigation (13 Menus) */}
        <aside
          className={`${
            mobileNavOpen ? "block" : "hidden"
          } lg:block w-full lg:w-64 shrink-0 bg-white border-r border-sky-100 p-4 space-y-1.5`}
        >
          <div className="hidden lg:flex items-center gap-2 px-2 pb-3 mb-2 border-b border-slate-100">
            <ShieldAlert className="w-5 h-5 text-sky-600" />
            <div>
              <div className="text-sm font-bold text-slate-900">Super Owner</div>
              <div className="text-[11px] text-slate-500">Privileged Master Tier</div>
            </div>
          </div>

          {menuItems.map((item) => (
            <button
              key={item.id}
              type="button"
              onClick={() => {
                setActiveMenu(item.id);
                setMobileNavOpen(false);
              }}
              className={`w-full flex items-center gap-2.5 px-3 py-2 rounded-xl text-xs font-medium transition-colors ${
                activeMenu === item.id
                  ? "bg-sky-50 text-sky-800 font-semibold border border-sky-200"
                  : "text-slate-600 hover:bg-slate-50 hover:text-slate-900"
              }`}
            >
              {item.icon}
              <span>{item.label}</span>
            </button>
          ))}

          <button
            type="button"
            onClick={() => logout("super_owner")}
            className="w-full flex items-center gap-2.5 px-3 py-2 rounded-xl text-xs font-semibold text-rose-700 hover:bg-rose-50 mt-4 border-t border-slate-100 pt-3"
          >
            <LogOut className="w-4 h-4" />
            <span>Logout</span>
          </button>
        </aside>

        {/* Main Content Area */}
        <main className="flex-1 p-4 sm:p-6 lg:p-8 max-w-7xl w-full space-y-6">
          {/* 1. DASHBOARD OVERVIEW */}
          {activeMenu === "overview" && (
            <div className="space-y-6">
              <div className="flex flex-col sm:flex-row sm:items-center sm:justify-between gap-3">
                <h1 className="text-xl font-bold text-slate-900">Dashboard Overview</h1>
                <div className="flex flex-wrap items-center gap-2 text-xs">
                  <input
                    type="date"
                    value={overviewStart}
                    onChange={(e) => setOverviewStart(e.target.value)}
                    className="px-2.5 py-1.5 bg-white border border-slate-200 rounded-lg"
                    aria-label="Start date"
                  />
                  <span className="text-slate-400">to</span>
                  <input
                    type="date"
                    value={overviewEnd}
                    onChange={(e) => setOverviewEnd(e.target.value)}
                    className="px-2.5 py-1.5 bg-white border border-slate-200 rounded-lg"
                    aria-label="End date"
                  />
                  <button
                    type="button"
                    onClick={fetchOverview}
                    className="px-3 py-1.5 bg-sky-700 text-white rounded-lg font-semibold"
                  >
                    Apply
                  </button>
                </div>
              </div>

              <div className="grid grid-cols-2 sm:grid-cols-3 lg:grid-cols-4 gap-3 sm:gap-4">
                {[
                  { label: "Total Registered Customers", val: overview?.total_customers },
                  { label: "Today's New Customers", val: overview?.today_new_customers },
                  { label: "Total Conversations", val: overview?.total_conversations },
                  { label: "Today's Conversations", val: overview?.today_conversations },
                  { label: "Total Conversation Duration", val: formatDuration(overview?.total_duration_seconds || 0) },
                  { label: "Total Site Visit Bookings", val: overview?.total_bookings },
                  { label: "Confirmed Appointments", val: overview?.confirmed_appointments },
                  { label: "Pending Appointments", val: overview?.pending_appointments },
                  { label: "Cancelled Appointments", val: overview?.cancelled_appointments },
                  { label: "Upcoming Appointments", val: overview?.upcoming_appointments },
                  { label: "Total Properties", val: overview?.total_properties },
                  { label: "Available Properties", val: overview?.available_properties },
                  { label: "Total Advisors", val: overview?.total_advisors },
                ].map((card) => (
                  <div key={card.label} className="p-4 rounded-2xl bg-white border border-sky-100 shadow-xs">
                    <div className="text-[11px] font-semibold uppercase tracking-wider text-slate-500">{card.label}</div>
                    <div className="mt-2 text-2xl font-extrabold text-slate-900">
                      {overviewLoading ? "..." : card.val ?? 0}
                    </div>
                  </div>
                ))}
              </div>

              <div className="p-5 rounded-2xl bg-white border border-sky-100 shadow-xs">
                <h2 className="text-sm font-bold text-slate-900 mb-3 flex items-center gap-2">
                  <Activity className="w-4 h-4 text-sky-600" />
                  Recent Customer Activity
                </h2>
                <div className="space-y-2 text-xs">
                  {(overview?.recent_activity || []).map((act: any) => (
                    <div key={act.session_id} className="flex flex-wrap items-center justify-between gap-2 p-2.5 rounded-xl bg-slate-50 border border-slate-100">
                      <span className="font-semibold text-slate-800">{act.customer_name}</span>
                      <span className="font-mono text-slate-500">{act.session_id}</span>
                      <span className="text-slate-600">{formatDuration(act.duration_seconds)}</span>
                    </div>
                  ))}
                  {!overviewLoading && !(overview?.recent_activity || []).length && (
                    <p className="text-slate-400">No recent conversations recorded.</p>
                  )}
                </div>
              </div>
            </div>
          )}

          {/* 2. CUSTOMER MANAGEMENT */}
          {activeMenu === "customers" && (
            <div className="space-y-5">
              <div className="flex flex-col sm:flex-row sm:items-center sm:justify-between gap-3">
                <h1 className="text-xl font-bold text-slate-900">Customer Management</h1>
                <div className="flex flex-wrap items-center gap-2">
                  <div className="relative">
                    <Search className="w-3.5 h-3.5 text-slate-400 absolute left-3 top-1/2 -translate-y-1/2" />
                    <input
                      type="text"
                      placeholder="Search name, email, phone..."
                      value={customersSearch}
                      onChange={(e) => {
                        setCustomersSearch(e.target.value);
                        setCustomersOffset(0);
                      }}
                      className="pl-8 pr-3 py-1.5 text-xs bg-white border border-slate-200 rounded-lg"
                    />
                  </div>
                  <select
                    value={customersSortBy}
                    onChange={(e) => setCustomersSortBy(e.target.value)}
                    className="px-2.5 py-1.5 text-xs bg-white border border-slate-200 rounded-lg"
                  >
                    <option value="created_at">Sort: Registration Date</option>
                    <option value="full_name">Sort: Customer Name</option>
                    <option value="total_conversations">Sort: Conversations</option>
                    <option value="total_bookings">Sort: Bookings</option>
                  </select>
                  <button
                    type="button"
                    onClick={() => setCustomersSortDir((d) => (d === "desc" ? "asc" : "desc"))}
                    className="px-2.5 py-1.5 text-xs bg-white border border-slate-200 rounded-lg"
                  >
                    {customersSortDir.toUpperCase()}
                  </button>
                </div>
              </div>

              <div className="p-4 rounded-2xl bg-white border border-sky-100 shadow-xs overflow-x-auto">
                <table className="w-full text-left text-xs border-collapse">
                  <thead>
                    <tr className="border-b border-sky-100 bg-sky-50/70 text-slate-700 font-semibold">
                      <th className="py-2.5 px-3">#</th>
                      <th className="py-2.5 px-3">Customer Name</th>
                      <th className="py-2.5 px-3">Phone</th>
                      <th className="py-2.5 px-3">Email</th>
                      <th className="py-2.5 px-3">Verified</th>
                      <th className="py-2.5 px-3">Registered</th>
                      <th className="py-2.5 px-3">Last Activity</th>
                      <th className="py-2.5 px-3">Conv.</th>
                      <th className="py-2.5 px-3">Bookings</th>
                      <th className="py-2.5 px-3">Action</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-slate-100">
                    {customersLoading ? (
                      <tr><td colSpan={10} className="py-6 text-center text-slate-500">Loading customers...</td></tr>
                    ) : customers.length === 0 ? (
                      <tr><td colSpan={10} className="py-6 text-center text-slate-500">No customers found.</td></tr>
                    ) : (
                      customers.map((c, idx) => (
                        <tr key={c.customer_id} className="hover:bg-sky-50/30">
                          <td className="py-2 px-3">{customersOffset + idx + 1}</td>
                          <td className="py-2 px-3 font-semibold text-slate-900">{c.full_name}</td>
                          <td className="py-2 px-3">{c.phone}</td>
                          <td className="py-2 px-3">{c.email}</td>
                          <td className="py-2 px-3">{c.is_verified ? "Verified" : "Pending"}</td>
                          <td className="py-2 px-3">{c.registration_date ? new Date(c.registration_date).toLocaleDateString() : "—"}</td>
                          <td className="py-2 px-3">{c.last_activity ? new Date(c.last_activity).toLocaleDateString() : "—"}</td>
                          <td className="py-2 px-3">{c.total_conversations}</td>
                          <td className="py-2 px-3">{c.total_bookings}</td>
                          <td className="py-2 px-3">
                            <button
                              type="button"
                              onClick={() => handleOpenCustomerDetail(c.customer_id)}
                              className="px-2.5 py-1 bg-sky-700 text-white rounded-lg font-semibold"
                            >
                              View Details
                            </button>
                          </td>
                        </tr>
                      ))
                    )}
                  </tbody>
                </table>
                <div className="mt-3">
                  <PaginationControls offset={customersOffset} limit={15} total={customersTotal} onPageChange={setCustomersOffset} />
                </div>
              </div>

              {selectedCustomer && (
                <div className="p-5 rounded-2xl bg-white border border-sky-200 shadow-sm space-y-4">
                  <div className="flex items-center justify-between border-b border-slate-100 pb-3">
                    <div>
                      <h2 className="text-base font-bold text-slate-900">{selectedCustomer.profile.full_name}</h2>
                      <p className="text-xs text-slate-500">{selectedCustomer.profile.email} • {selectedCustomer.profile.phone}</p>
                    </div>
                    <button type="button" onClick={() => setSelectedCustomer(null)} className="text-xs text-slate-500 hover:text-slate-800">Close</button>
                  </div>

                  <div className="flex flex-wrap gap-2 text-xs">
                    {(["profile", "requirements", "conversations", "recordings", "bookings", "passes"] as CustomerDetailTab[]).map((t) => (
                      <button
                        key={t}
                        type="button"
                        onClick={() => setCustomerTab(t)}
                        className={`px-3 py-1.5 rounded-lg font-semibold capitalize ${
                          customerTab === t ? "bg-sky-700 text-white" : "bg-slate-100 text-slate-700"
                        }`}
                      >
                        {t === "passes" ? "Visitor Passes" : t === "requirements" ? "Property Requirements" : t}
                      </button>
                    ))}
                  </div>

                  {customerTab === "profile" && (
                    <div className="grid grid-cols-1 sm:grid-cols-2 gap-3 text-xs">
                      <div><span className="font-semibold">Customer ID:</span> {selectedCustomer.profile.customer_id}</div>
                      <div><span className="font-semibold">Verification:</span> {selectedCustomer.profile.is_verified ? "Verified" : "Unverified"}</div>
                      <div><span className="font-semibold">Registered:</span> {selectedCustomer.profile.registration_date}</div>
                      <div><span className="font-semibold">Last Activity:</span> {selectedCustomer.profile.last_activity || "—"}</div>
                    </div>
                  )}

                  {customerTab === "requirements" && (
                    <div className="grid grid-cols-1 sm:grid-cols-2 gap-3 text-xs">
                      <div><span className="font-semibold">Preferred Location:</span> {selectedCustomer.requirements.preferred_location || "Not specified"}</div>
                      <div><span className="font-semibold">Property Type:</span> {selectedCustomer.requirements.property_type || "Not specified"}</div>
                      <div><span className="font-semibold">Budget:</span> {selectedCustomer.requirements.budget_max ? `Up to ${selectedCustomer.requirements.budget_max}` : "Not specified"}</div>
                      <div><span className="font-semibold">BHK:</span> {selectedCustomer.requirements.bhk || "Not specified"}</div>
                      <div><span className="font-semibold">Intent:</span> {selectedCustomer.requirements.intent_type || "Not specified"}</div>
                      <div><span className="font-semibold">Amenities:</span> {(selectedCustomer.requirements.amenities || []).join(", ") || "None recorded"}</div>
                    </div>
                  )}

                  {customerTab === "conversations" && (
                    <div className="space-y-2 text-xs">
                      {(selectedCustomer.conversations || []).map((conv: any) => (
                        <div key={conv.session_id} className="flex flex-wrap items-center justify-between gap-2 p-2.5 rounded-xl bg-slate-50 border border-slate-200">
                          <span className="font-mono">{conv.session_id}</span>
                          <span>{conv.date} • {formatDuration(conv.duration_seconds)}</span>
                          <div className="flex gap-2">
                            <button
                              type="button"
                              onClick={() => setConfirmAuditModal({ type: "transcript", sessionId: conv.session_id })}
                              className="px-2.5 py-1 bg-sky-700 text-white rounded-lg font-semibold"
                            >
                              View Conversation
                            </button>
                            <button
                              type="button"
                              onClick={() => handleDownloadConversationPdf(conv.session_id)}
                              className="px-2.5 py-1 bg-white border border-slate-300 rounded-lg font-semibold"
                            >
                              PDF
                            </button>
                          </div>
                        </div>
                      ))}
                    </div>
                  )}

                  {customerTab === "recordings" && (
                    <div className="space-y-2 text-xs">
                      {(selectedCustomer.recordings || []).map((rec: any) => (
                        <div key={rec.session_id} className="p-2.5 rounded-xl bg-slate-50 border border-slate-200 flex items-center justify-between">
                          <span className="font-mono">{rec.session_id}</span>
                          <span>{rec.audio_available ? "Available" : "Audio recording is not available for this conversation."}</span>
                        </div>
                      ))}
                    </div>
                  )}

                  {(customerTab === "bookings" || customerTab === "passes") && (
                    <div className="space-y-2 text-xs">
                      {(customerTab === "passes" ? selectedCustomer.visitor_passes : selectedCustomer.bookings || []).map((b: any) => (
                        <div key={b.id} className="p-2.5 rounded-xl bg-slate-50 border border-slate-200 flex flex-wrap items-center justify-between gap-2">
                          <span className="font-mono font-bold text-sky-800">{b.visiting_id}</span>
                          <span>{b.property_name} • {b.visit_date} ({b.visit_time}) • {b.booking_status}</span>
                          <button
                            type="button"
                            onClick={() => handleDownloadSiteVisitPdf(b)}
                            className="px-2.5 py-1 bg-sky-700 text-white rounded-lg font-semibold"
                          >
                            Download Site Visit PDF
                          </button>
                        </div>
                      ))}
                    </div>
                  )}
                </div>
              )}
            </div>
          )}

          {/* 3 & 4. CONVERSATION HISTORY & VOICE RECORDINGS */}
          {(activeMenu === "conversations" || activeMenu === "recordings") && (
            <div className="space-y-5">
              <div className="p-4 rounded-2xl bg-amber-50 border border-amber-200 flex items-start gap-3">
                <AlertOctagon className="w-5 h-5 text-amber-600 shrink-0 mt-0.5" />
                <div className="text-xs text-amber-900">
                  <div className="font-bold">Mandatory Audited Security Perimeter</div>
                  <p className="mt-0.5">Every transcript decryption, recording access, and PDF export logs an immutable audit entry.</p>
                </div>
              </div>
              <div className="flex flex-col sm:flex-row sm:items-center sm:justify-between gap-3">
                <h1 className="text-xl font-bold text-slate-900">
                  {activeMenu === "recordings" ? "Voice Recordings" : "Conversation History"}
                </h1>
                <div className="relative">
                  <Search className="w-3.5 h-3.5 text-slate-400 absolute left-3 top-1/2 -translate-y-1/2" />
                  <input
                    type="text"
                    placeholder="Filter by customer or session ID..."
                    value={conversationsSearch}
                    onChange={(e) => {
                      setConversationsSearch(e.target.value);
                      setConversationsOffset(0);
                    }}
                    className="pl-8 pr-3 py-1.5 text-xs bg-white border border-slate-200 rounded-lg"
                  />
                </div>
              </div>

              {privError && <div className="p-3 rounded-xl bg-red-50 border border-red-200 text-xs text-red-700">{privError}</div>}

              <div className="p-4 rounded-2xl bg-white border border-sky-100 shadow-xs overflow-x-auto">
                <table className="w-full text-left text-xs border-collapse">
                  <thead>
                    <tr className="border-b border-sky-100 bg-sky-50/70 text-slate-700 font-semibold">
                      <th className="py-2.5 px-3">Customer</th>
                      <th className="py-2.5 px-3">Date</th>
                      <th className="py-2.5 px-3">Duration</th>
                      <th className="py-2.5 px-3">Session ID</th>
                      <th className="py-2.5 px-3">Audio</th>
                      <th className="py-2.5 px-3">Actions</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-slate-100">
                    {conversationsLoading ? (
                      <tr><td colSpan={6} className="py-6 text-center text-slate-500">Loading sessions...</td></tr>
                    ) : conversations.length === 0 ? (
                      <tr><td colSpan={6} className="py-6 text-center text-slate-500">No conversation sessions found.</td></tr>
                    ) : (
                      conversations.map((c) => (
                        <tr key={c.session_id} className="hover:bg-sky-50/30">
                          <td className="py-2 px-3 font-semibold text-slate-900">{c.customer_name}</td>
                          <td className="py-2 px-3">{c.date || "—"}</td>
                          <td className="py-2 px-3">{formatDuration(c.duration_seconds)}</td>
                          <td className="py-2 px-3 font-mono">{c.session_id}</td>
                          <td className="py-2 px-3">
                            {c.audio_available ? (
                              <span className="text-emerald-700 font-semibold">Available</span>
                            ) : (
                              <span className="text-slate-500">Audio recording is not available for this conversation.</span>
                            )}
                          </td>
                          <td className="py-2 px-3 flex flex-wrap gap-1.5">
                            <button
                              type="button"
                              onClick={() => setConfirmAuditModal({ type: "transcript", sessionId: c.session_id })}
                              className="px-2.5 py-1 bg-sky-700 text-white rounded-lg font-semibold"
                            >
                              View Conversation
                            </button>
                            <button
                              type="button"
                              onClick={() => handleDownloadConversationPdf(c.session_id)}
                              className="px-2.5 py-1 bg-white border border-slate-300 rounded-lg font-semibold inline-flex items-center gap-1"
                            >
                              <Download className="w-3 h-3" /> PDF
                            </button>
                            {c.audio_available && (
                              <button
                                type="button"
                                onClick={() => setConfirmAuditModal({ type: "audio", sessionId: c.session_id })}
                                className="px-2.5 py-1 bg-emerald-50 text-emerald-800 border border-emerald-200 rounded-lg font-semibold"
                              >
                                Play Audio
                              </button>
                            )}
                          </td>
                        </tr>
                      ))
                    )}
                  </tbody>
                </table>
                <div className="mt-3">
                  <PaginationControls offset={conversationsOffset} limit={20} total={conversationsTotal} onPageChange={setConversationsOffset} />
                </div>
              </div>

              {privTranscript && (
                <div className="p-5 rounded-2xl bg-white border border-sky-200 shadow-xs space-y-3">
                  <div className="flex items-center justify-between border-b border-slate-100 pb-2">
                    <h3 className="text-sm font-bold text-slate-900">
                      Decrypted Transcript ({privTranscript.session_id})
                    </h3>
                    <span className="px-2 py-0.5 text-[10px] font-semibold bg-emerald-50 text-emerald-700 border border-emerald-200 rounded-full">
                      Audit Event Logged
                    </span>
                  </div>
                  <div className="space-y-2.5 max-h-96 overflow-y-auto text-xs">
                    {parseTranscriptMessages(privTranscript.decrypted_transcript).map((m, idx) => (
                      <div key={idx} className="p-3 rounded-xl bg-slate-50 border border-slate-200">
                        <div className="font-bold text-sky-800 mb-1">{m.speaker}:</div>
                        <div className="text-slate-800 whitespace-pre-wrap">{m.text}</div>
                      </div>
                    ))}
                  </div>
                </div>
              )}

              {privAudio && (
                <div className="p-5 rounded-2xl bg-white border border-sky-200 shadow-xs space-y-3">
                  <div className="text-sm font-bold text-slate-900">Recording Status ({privAudio.session_id})</div>
                  {privAudio.audio_available && privAudio.audio_stream_url ? (
                    <audio ref={audioRef} controls src={privAudio.audio_stream_url} className="w-full" />
                  ) : (
                    <p className="text-xs text-slate-600">{privAudio.message || "Audio recording is not available for this conversation."}</p>
                  )}
                </div>
              )}
            </div>
          )}

          {/* 5. BOOKING MANAGEMENT */}
          {activeMenu === "bookings" && (
            <div className="space-y-5">
              <div className="flex flex-col sm:flex-row sm:items-center sm:justify-between gap-3">
                <h1 className="text-xl font-bold text-slate-900">Booking Management ({bookingsTotal})</h1>
                <div className="flex flex-wrap gap-2">
                  <input
                    type="text"
                    placeholder="Search Visiting ID, name, phone, email..."
                    value={bookingsSearch}
                    onChange={(e) => setBookingsSearch(e.target.value)}
                    className="px-3 py-1.5 text-xs bg-white border border-slate-200 rounded-lg"
                  />
                  <select
                    value={bookingsStatus}
                    onChange={(e) => setBookingsStatus(e.target.value)}
                    className="px-2.5 py-1.5 text-xs bg-white border border-slate-200 rounded-lg"
                  >
                    <option value="">All Statuses</option>
                    <option value="confirmed">Confirmed</option>
                    <option value="rescheduled">Rescheduled</option>
                    <option value="cancelled">Cancelled</option>
                    <option value="completed">Completed</option>
                  </select>
                </div>
              </div>

              <div className="p-4 rounded-2xl bg-white border border-sky-100 shadow-xs overflow-x-auto">
                <table className="w-full text-left text-xs border-collapse">
                  <thead>
                    <tr className="border-b border-sky-100 bg-sky-50/70 text-slate-700 font-semibold">
                      <th className="py-2.5 px-3">Visiting ID</th>
                      <th className="py-2.5 px-3">Customer</th>
                      <th className="py-2.5 px-3">Property</th>
                      <th className="py-2.5 px-3">Date &amp; Time</th>
                      <th className="py-2.5 px-3">Advisor</th>
                      <th className="py-2.5 px-3">Status</th>
                      <th className="py-2.5 px-3">Actions</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-slate-100">
                    {bookingsLoading ? (
                      <tr><td colSpan={7} className="py-6 text-center text-slate-500">Loading bookings...</td></tr>
                    ) : bookings.length === 0 ? (
                      <tr><td colSpan={7} className="py-6 text-center text-slate-500">No appointments found.</td></tr>
                    ) : (
                      bookings.map((b) => (
                        <tr key={b.id} className="hover:bg-sky-50/30">
                          <td className="py-2 px-3 font-mono font-bold text-sky-800">{b.visiting_id}</td>
                          <td className="py-2 px-3">
                            <div className="font-semibold text-slate-900">{b.customer_name}</div>
                            <div className="text-[11px] text-slate-500">{b.phone} {b.email ? `• ${b.email}` : ""}</div>
                          </td>
                          <td className="py-2 px-3">{b.property_name} ({b.city})</td>
                          <td className="py-2 px-3">{b.visit_date} • {b.visit_time}</td>
                          <td className="py-2 px-3">{b.assigned_agent || "Unassigned"}</td>
                          <td className="py-2 px-3 capitalize">{b.booking_status}</td>
                          <td className="py-2 px-3 flex flex-wrap gap-1.5">
                            <button type="button" onClick={() => setSelectedBooking(b)} className="px-2 py-1 bg-slate-100 rounded-lg font-semibold">Details</button>
                            <button type="button" onClick={() => handleDownloadSiteVisitPdf(b)} className="px-2 py-1 bg-sky-700 text-white rounded-lg font-semibold">PDF</button>
                          </td>
                        </tr>
                      ))
                    )}
                  </tbody>
                </table>
              </div>

              {selectedBooking && (
                <div className="p-4 rounded-2xl bg-white border border-sky-200 text-xs space-y-2">
                  <div className="flex justify-between">
                    <span className="font-bold text-sm">Booking Details — {selectedBooking.visiting_id}</span>
                    <button type="button" onClick={() => setSelectedBooking(null)} className="text-slate-500">Close</button>
                  </div>
                  <div>Property: {selectedBooking.property_name} ({selectedBooking.property_address || selectedBooking.city})</div>
                  <div>Created At: {selectedBooking.created_at}</div>
                </div>
              )}
            </div>
          )}

          {/* 6 & 7. PROPERTY & ADVISOR MANAGEMENT */}
          {(activeMenu === "properties" || activeMenu === "advisors") && (
            <div className="space-y-5">
              <h1 className="text-xl font-bold text-slate-900">
                {activeMenu === "properties" ? "Property Management" : "Advisor Management"}
              </h1>
              {propAdvLoading ? (
                <p className="text-xs text-slate-500">Loading inventory...</p>
              ) : activeMenu === "properties" ? (
                <div className="p-4 rounded-2xl bg-white border border-sky-100 overflow-x-auto">
                  <table className="w-full text-left text-xs border-collapse">
                    <thead>
                      <tr className="border-b border-sky-100 bg-sky-50/70 text-slate-700 font-semibold">
                        <th className="py-2 px-3">Code</th>
                        <th className="py-2 px-3">Property Name</th>
                        <th className="py-2 px-3">City</th>
                        <th className="py-2 px-3">Type</th>
                        <th className="py-2 px-3">Price</th>
                        <th className="py-2 px-3">Status</th>
                      </tr>
                    </thead>
                    <tbody className="divide-y divide-slate-100">
                      {propList.length === 0 ? (
                        <tr><td colSpan={6} className="py-6 text-center text-slate-500">No project records in DB table. Use Dataset Ingestion to manage catalog data.</td></tr>
                      ) : propList.map((p) => (
                        <tr key={p.id}>
                          <td className="py-2 px-3 font-mono">{p.project_code}</td>
                          <td className="py-2 px-3 font-semibold">{p.name}</td>
                          <td className="py-2 px-3">{p.city || "—"}</td>
                          <td className="py-2 px-3">{p.property_type || "—"}</td>
                          <td className="py-2 px-3">{p.price_range || "—"}</td>
                          <td className="py-2 px-3">{p.status}</td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              ) : (
                <div className="p-4 rounded-2xl bg-white border border-sky-100 overflow-x-auto">
                  <table className="w-full text-left text-xs border-collapse">
                    <thead>
                      <tr className="border-b border-sky-100 bg-sky-50/70 text-slate-700 font-semibold">
                        <th className="py-2 px-3">Advisor</th>
                        <th className="py-2 px-3">Total Assigned</th>
                        <th className="py-2 px-3">Upcoming Visits</th>
                        <th className="py-2 px-3">Completed Visits</th>
                        <th className="py-2 px-3">Cancelled</th>
                      </tr>
                    </thead>
                    <tbody className="divide-y divide-slate-100">
                      {advisorList.length === 0 ? (
                        <tr><td colSpan={5} className="py-6 text-center text-slate-500">No advisor assignments found.</td></tr>
                      ) : advisorList.map((a) => (
                        <tr key={a.advisor_name}>
                          <td className="py-2 px-3 font-semibold">{a.advisor_name}</td>
                          <td className="py-2 px-3">{a.total_assigned}</td>
                          <td className="py-2 px-3">{a.upcoming_visits}</td>
                          <td className="py-2 px-3">{a.completed_visits}</td>
                          <td className="py-2 px-3">{a.cancelled_visits}</td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              )}
            </div>
          )}

          {/* 8. USER MANAGEMENT */}
          {activeMenu === "users" && (
            <div className="space-y-5">
              <h1 className="text-xl font-bold text-slate-900">User Management</h1>
              {userMgmtMsg && <div className="p-3 rounded-xl bg-emerald-50 border border-emerald-200 text-xs text-emerald-800">{userMgmtMsg}</div>}
              {userMgmtErr && <div className="p-3 rounded-xl bg-red-50 border border-red-200 text-xs text-red-700">{userMgmtErr}</div>}

              <form onSubmit={handleCreateUser} className="p-5 rounded-2xl bg-white border border-sky-100 grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-5 gap-3 text-xs">
                <input type="email" required placeholder="Operational Email" value={newUserEmail} onChange={(e) => setNewUserEmail(e.target.value)} className="px-3 py-2 border border-slate-200 rounded-lg" />
                <input type="password" required placeholder="Initial Password" value={newUserPass} onChange={(e) => setNewUserPass(e.target.value)} className="px-3 py-2 border border-slate-200 rounded-lg" />
                <select value={newUserRole} onChange={(e) => setNewUserRole(e.target.value as any)} className="px-3 py-2 border border-slate-200 rounded-lg">
                  <option value="admin">Admin</option>
                  <option value="advisor">Advisor</option>
                </select>
                <input type="password" required placeholder="Confirm Super Owner Password" value={reauthPassword} onChange={(e) => setReauthPassword(e.target.value)} className="px-3 py-2 border border-amber-200 rounded-lg" />
                <button type="submit" className="px-4 py-2 bg-sky-700 text-white font-semibold rounded-lg">Create Account</button>
              </form>

              <div className="p-4 rounded-2xl bg-white border border-sky-100 overflow-x-auto">
                <table className="w-full text-left text-xs border-collapse">
                  <thead>
                    <tr className="border-b border-sky-100 bg-sky-50/70 text-slate-700 font-semibold">
                      <th className="py-2 px-3">Email</th>
                      <th className="py-2 px-3">Role</th>
                      <th className="py-2 px-3">Status</th>
                      <th className="py-2 px-3">Actions</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-slate-100">
                    {usersLoading ? (
                      <tr><td colSpan={4} className="py-6 text-center text-slate-500">Loading users...</td></tr>
                    ) : users.map((u) => (
                      <tr key={u.id}>
                        <td className="py-2 px-3 font-semibold">{u.email}</td>
                        <td className="py-2 px-3 uppercase">{u.role}</td>
                        <td className="py-2 px-3">{u.is_active ? "Active" : "Inactive"}</td>
                        <td className="py-2 px-3 flex gap-2">
                          <button
                            type="button"
                            onClick={() => handleToggleUserStatus(u.id, !u.is_active)}
                            className="px-2.5 py-1 bg-slate-100 hover:bg-slate-200 rounded-lg font-semibold"
                          >
                            {u.is_active ? "Deactivate" : "Activate"}
                          </button>
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </div>
          )}

          {/* 9. DATASET INGESTION */}
          {activeMenu === "ingestion" && (
            <div className="space-y-6">
              <div className="p-6 rounded-2xl bg-white border border-sky-100 shadow-xs">
                <div className="flex flex-col md:flex-row md:items-center md:justify-between gap-4">
                  <div>
                    <h2 className="text-base font-bold text-slate-900 flex items-center gap-2">
                      <FileSpreadsheet className="w-5 h-5 text-sky-600" />
                      Dynamic Dataset Ingestion
                    </h2>
                    <p className="text-xs text-slate-500 mt-1">
                      Upload catalog files in Excel (.xlsx, .xls), CSV (.csv), JSON (.json), or PDF (.pdf) format.
                    </p>
                  </div>
                  <div>
                    <input ref={fileInputRef} type="file" accept=".xlsx,.xls,.csv,.json,.pdf" onChange={handleFileChange} className="hidden" id="ingestion-upload" />
                    <label htmlFor="ingestion-upload" className="cursor-pointer px-4 py-2 bg-sky-700 hover:bg-sky-800 text-white text-xs font-semibold rounded-xl inline-flex items-center gap-2">
                      <FileSpreadsheet className="w-4 h-4" />
                      {ingestionLoading ? "Analyzing..." : "Select File to Ingest"}
                    </label>
                  </div>
                </div>
                {ingestionError && <div className="mt-4 p-3 rounded-xl bg-red-50 border border-red-200 text-xs text-red-700">{ingestionError}</div>}
                {ingestionMessage && <div className="mt-4 p-3 rounded-xl bg-emerald-50 border border-emerald-200 text-xs text-emerald-700">{ingestionMessage}</div>}
                {previewData && (
                  <div className="mt-4 pt-4 border-t border-slate-100 space-y-3 text-xs">
                    <div className="flex flex-wrap items-center justify-between gap-2">
                      <span className="font-semibold">Detected {previewData.total_rows} rows</span>
                      <select
                        value={conflictStrategy}
                        onChange={(e) => setConflictStrategy(e.target.value)}
                        className="px-2.5 py-1 border border-slate-200 rounded-lg"
                      >
                        <option value="new_version">New Version</option>
                        <option value="skip">Skip Duplicates</option>
                        <option value="overwrite">Overwrite</option>
                      </select>
                      <button type="button" onClick={handleExecuteIngestion} disabled={ingestionLoading} className="px-4 py-2 bg-emerald-600 text-white text-xs font-semibold rounded-xl">
                        Confirm &amp; Execute
                      </button>
                    </div>
                    {Array.isArray(previewData.columns) && (
                      <div className="grid grid-cols-1 sm:grid-cols-2 gap-2">
                        {previewData.columns.map((col: string) => (
                          <div key={col} className="flex items-center justify-between gap-2 p-2 rounded-lg bg-slate-50 border border-slate-200">
                            <span className="font-mono">{col}</span>
                            <select
                              value={mappings[col] || ""}
                              onChange={(e) => setMappings((m) => ({ ...m, [col]: e.target.value }))}
                              className="px-2 py-1 border border-slate-200 rounded bg-white"
                            >
                              <option value="">Skip</option>
                              {CANONICAL_TARGET_FIELDS.map((f) => (
                                <option key={f} value={f}>{f}</option>
                              ))}
                            </select>
                          </div>
                        ))}
                      </div>
                    )}
                  </div>
                )}
              </div>

              <div className="p-5 rounded-2xl bg-white border border-sky-100 overflow-x-auto">
                <table className="w-full text-left text-xs border-collapse">
                  <thead>
                    <tr className="border-b border-sky-100 bg-sky-50/70 text-slate-700 font-semibold">
                      <th className="py-2 px-3">Batch ID</th>
                      <th className="py-2 px-3">Status</th>
                      <th className="py-2 px-3">Total / Imported</th>
                      <th className="py-2 px-3">Actions</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-slate-100">
                    {batchesLoading ? (
                      <tr><td colSpan={4} className="py-6 text-center text-slate-500">Loading batches...</td></tr>
                    ) : batches.map((b) => (
                      <tr key={b.batch_id}>
                        <td className="py-2 px-3 font-mono">{b.batch_id}</td>
                        <td className="py-2 px-3">{b.status}</td>
                        <td className="py-2 px-3">{b.total_rows} / {b.imported_rows}</td>
                        <td className="py-2 px-3">
                          {b.can_rollback && b.status !== "rolled_back" && (
                            <button type="button" onClick={() => handleRollback(b.batch_id)} disabled={rollbackLoading === b.batch_id} className="px-2.5 py-1 bg-red-50 text-red-700 border border-red-200 rounded-lg font-semibold inline-flex items-center gap-1">
                              <RotateCcw className="w-3 h-3" /> Rollback
                            </button>
                          )}
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </div>
          )}

          {/* 10. AUDIT TRAIL */}
          {activeMenu === "audit" && (
            <div className="p-5 rounded-2xl bg-white border border-sky-100 space-y-4">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <h1 className="text-xl font-bold text-slate-900">Audit Trail</h1>
                <div className="flex gap-2 text-xs">
                  <select value={auditActionFilter} onChange={(e) => { setAuditActionFilter(e.target.value); setAuditOffset(0); }} className="px-2.5 py-1.5 border border-slate-200 rounded-lg">
                    <option value="">All Actions</option>
                    <option value="ACCESS_PRIVATE_TRANSCRIPT">ACCESS_PRIVATE_TRANSCRIPT</option>
                    <option value="STREAM_PRIVATE_AUDIO">STREAM_PRIVATE_AUDIO</option>
                    <option value="SUPER_OWNER_LOGIN_OTP_VERIFIED">SUPER_OWNER_LOGIN_OTP_VERIFIED</option>
                    <option value="PASSWORD_RESET_COMPLETED">PASSWORD_RESET_COMPLETED</option>
                  </select>
                  <button type="button" onClick={fetchAuditLogs} className="p-2 border border-slate-200 rounded-lg"><RefreshCw className="w-3.5 h-3.5" /></button>
                </div>
              </div>
              <div className="overflow-x-auto">
                <table className="w-full text-left text-xs border-collapse">
                  <thead>
                    <tr className="border-b border-sky-100 bg-sky-50/70 text-slate-700 font-semibold">
                      <th className="py-2 px-3">Timestamp</th>
                      <th className="py-2 px-3">Action</th>
                      <th className="py-2 px-3">Role</th>
                      <th className="py-2 px-3">Resource</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-slate-100">
                    {auditLoading ? (
                      <tr><td colSpan={4} className="py-6 text-center text-slate-500">Loading audit logs...</td></tr>
                    ) : auditLogs.map((log) => (
                      <tr key={log.id}>
                        <td className="py-2 px-3 font-mono">{new Date(log.timestamp).toLocaleString()}</td>
                        <td className="py-2 px-3 font-semibold">{log.action}</td>
                        <td className="py-2 px-3">{log.user_role}</td>
                        <td className="py-2 px-3 font-mono">{log.resource_type}: {log.resource_id}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
              <PaginationControls offset={auditOffset} limit={auditLimit} total={auditLogs.length === auditLimit ? auditOffset + auditLimit + 1 : auditOffset + auditLogs.length} onPageChange={setAuditOffset} />
            </div>
          )}

          {/* 11. USAGE MONITORING */}
          {activeMenu === "usage" && (
            <div className="space-y-5">
              <h1 className="text-xl font-bold text-slate-900">Usage Monitoring</h1>
              <div className="grid grid-cols-2 sm:grid-cols-4 gap-4">
                <div className="p-4 rounded-2xl bg-white border border-sky-100">
                  <div className="text-xs text-slate-500">Total Sessions</div>
                  <div className="text-2xl font-bold mt-1">{usageLoading ? "..." : usageData?.total_sessions ?? 0}</div>
                </div>
                <div className="p-4 rounded-2xl bg-white border border-sky-100">
                  <div className="text-xs text-slate-500">Total Duration</div>
                  <div className="text-2xl font-bold mt-1">{usageLoading ? "..." : formatDuration(usageData?.total_duration_seconds || 0)}</div>
                </div>
                <div className="p-4 rounded-2xl bg-white border border-sky-100">
                  <div className="text-xs text-slate-500">Average Duration</div>
                  <div className="text-2xl font-bold mt-1">{usageLoading ? "..." : formatDuration(usageData?.average_duration_seconds || 0)}</div>
                </div>
                <div className="p-4 rounded-2xl bg-white border border-sky-100">
                  <div className="text-xs text-slate-500">Recovery Events</div>
                  <div className="text-2xl font-bold mt-1">{usageLoading ? "..." : usageData?.connection_recovery_events ?? 0}</div>
                </div>
              </div>
              <div className="p-4 rounded-2xl bg-amber-50 border border-amber-200 text-xs text-amber-900">
                <strong>AWS Billing Metrics:</strong> {usageData?.aws_billing_note || "Pending AWS IAM billing permissions approval."}
              </div>
            </div>
          )}

          {/* 12. ACCOUNT SETTINGS */}
          {activeMenu === "settings" && (
            <div className="p-6 rounded-2xl bg-white border border-sky-100 space-y-3 text-xs">
              <h1 className="text-xl font-bold text-slate-900">Account Settings</h1>
              <div><span className="font-semibold">Authenticated Email:</span> {session?.email}</div>
              <div><span className="font-semibold">Role:</span> {session?.role}</div>
              <div className="pt-2">
                <a href="/super-owner/login" className="px-4 py-2 bg-sky-700 text-white font-semibold rounded-xl inline-block">
                  Open Super Owner Recovery / Login
                </a>
              </div>
            </div>
          )}
        </main>
      </div>

      {/* Mandatory Audited Action Confirmation Modal */}
      {confirmAuditModal && (
        <div className="fixed inset-0 z-50 flex items-center justify-center p-4 bg-slate-900/40 backdrop-blur-xs">
          <div className="max-w-md w-full bg-white border border-sky-100 rounded-2xl p-6 shadow-2xl space-y-4">
            <div className="flex items-center gap-3">
              <div className="w-10 h-10 rounded-full bg-amber-50 text-amber-600 border border-amber-200 flex items-center justify-center">
                <Lock className="w-5 h-5" />
              </div>
              <div>
                <h3 className="text-sm font-bold text-slate-900">Confirm Privileged Audited Access</h3>
                <p className="text-xs text-slate-500">Session: {confirmAuditModal.sessionId}</p>
              </div>
            </div>
            <div className="p-3 rounded-xl bg-amber-50 border border-amber-200 text-xs text-amber-900">
              A permanent entry will be recorded in the immutable security Audit Trail.
            </div>
            <div className="flex justify-end gap-2">
              <button type="button" onClick={() => setConfirmAuditModal(null)} className="px-4 py-2 text-xs text-slate-600">Cancel</button>
              <button
                type="button"
                disabled={privLoading}
                onClick={() =>
                  confirmAuditModal.type === "transcript"
                    ? handleInspectTranscript(confirmAuditModal.sessionId)
                    : handleInspectAudio(confirmAuditModal.sessionId)
                }
                className="px-4 py-2 bg-sky-700 text-white text-xs font-semibold rounded-xl"
              >
                {privLoading ? "Authorizing..." : "Confirm & Audit Access"}
              </button>
            </div>
          </div>
        </div>
      )}
    </ProtectedRoute>
  );
}
