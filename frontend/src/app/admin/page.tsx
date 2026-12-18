"use client";

import React, { useEffect, useState, useCallback } from "react";
import Link from "next/link";
import { ProtectedRoute } from "@/components/ProtectedRoute";
import { Pagination } from "@/components/Pagination";
import {
  api,
  RegisteredCustomerItem,
  CustomerPriorityRankingItem,
  CustomerDetailResponse,
  AdminDashboardSummary,
} from "@/lib/api";
import {
  Users,
  Award,
  Search,
  ListFilter,
  RefreshCw,
  Clock,
  Calendar,
  ShieldAlert,
  ChevronDown,
  ChevronUp,
  Phone,
  Mail,
  MapPin,
  Building,
  Home,
  CheckCircle2,
  AlertCircle,
  FileText,
  UserCheck,
  Check,
  CalendarCheck,
  Database,
  Ticket,
  ExternalLink,
  XCircle,
} from "lucide-react";
import { DatasetManagement } from "@/components/DatasetManagement";
import { VerifiedOffersManagement } from "@/components/VerifiedOffersManagement";

export default function AdminDashboard() {
  const [activeTab, setActiveTab] = useState<"registered" | "ranking" | "datasets" | "offers">("registered");

  // =========================================================================
  // Summary Metrics State (Feature 5 - Real DB Counts)
  // =========================================================================
  const [summary, setSummary] = useState<AdminDashboardSummary | null>(null);
  const [summaryLoading, setSummaryLoading] = useState<boolean>(true);
  const [dashboardError, setDashboardError] = useState<string | null>(null);

  // =========================================================================
  // Appointment Tickets State (Feature 4 - Real DB Appointments)
  // =========================================================================
  const [appointments, setAppointments] = useState<any[]>([]);
  const [apptLoading, setApptLoading] = useState<boolean>(false);
  const [apptStatusFilter, setApptStatusFilter] = useState<string>("all");
  const [updatingApptId, setUpdatingApptId] = useState<string | null>(null);

  // =========================================================================
  // Table 1: All Registered Customers State
  // =========================================================================
  const [registeredCustomers, setRegisteredCustomers] = useState<RegisteredCustomerItem[]>([]);
  const [regSearch, setRegSearch] = useState<string>("");
  const [regStatusFilter, setRegStatusFilter] = useState<string>("");
  const [regTotal, setRegTotal] = useState<number>(0);
  const [regLimit] = useState<number>(15);
  const [regOffset, setRegOffset] = useState<number>(0);
  const [regLoading, setRegLoading] = useState<boolean>(false);

  // =========================================================================
  // Table 2: Customer Priority Ranking State
  // =========================================================================
  const [rankingItems, setRankingItems] = useState<CustomerPriorityRankingItem[]>([]);
  const [rankSearch, setRankSearch] = useState<string>("");
  const [rankTimeRange, setRankTimeRange] = useState<string>("all");
  const [rankPriorityFilter, setRankPriorityFilter] = useState<string>("");
  const [rankTotal, setRankTotal] = useState<number>(0);
  const [rankLimit] = useState<number>(15);
  const [rankOffset, setRankOffset] = useState<number>(0);
  const [rankLoading, setRankLoading] = useState<boolean>(false);

  // =========================================================================
  // Inline Expandable Row State (Directly Below Selected Row)
  // =========================================================================
  const [expandedCustomerId, setExpandedCustomerId] = useState<string | null>(null);
  const [detailsCache, setDetailsCache] = useState<Record<string, CustomerDetailResponse>>({});
  const [loadingDetails, setLoadingDetails] = useState<Record<string, boolean>>({});
  const [detailsError, setDetailsError] = useState<Record<string, string>>({});

  // Fetch Table 1: All Registered Customers
  const fetchRegisteredCustomers = useCallback(async () => {
    setRegLoading(true);
    try {
      const res = await api.admin.getRegisteredCustomers({
        search: regSearch.trim() || undefined,
        status_filter: regStatusFilter || undefined,
        limit: regLimit,
        offset: regOffset,
      });
      setRegisteredCustomers(res.items || []);
      setRegTotal(res.total || 0);
      setDashboardError(null);
    } catch (err: any) {
      console.error("Error loading All Registered Customers:", err);
      setDashboardError(err?.message || "Failed to load admin customer data. Please sign in again.");
    } finally {
      setRegLoading(false);
    }
  }, [regSearch, regStatusFilter, regLimit, regOffset]);

  // Fetch Table 2: Customer Priority Ranking
  const fetchPriorityRanking = useCallback(async () => {
    setRankLoading(true);
    try {
      const res = await api.admin.getPriorityRanking({
        search: rankSearch.trim() || undefined,
        time_range: rankTimeRange,
        priority_filter: rankPriorityFilter || undefined,
        limit: rankLimit,
        offset: rankOffset,
      });
      setRankingItems(res.items || []);
      setRankTotal(res.total || 0);
    } catch (err) {
      console.error("Error loading Customer Priority Ranking:", err);
    } finally {
      setRankLoading(false);
    }
  }, [rankSearch, rankTimeRange, rankPriorityFilter, rankLimit, rankOffset]);

  // Fetch Operational Summary Metrics (Feature 5)
  const fetchDashboardSummary = useCallback(async () => {
    setSummaryLoading(true);
    try {
      const data = await api.admin.getDashboardSummary();
      setSummary(data);
      setDashboardError(null);
    } catch (err: any) {
      console.error("Error loading dashboard summary:", err);
      setDashboardError(err?.message || "Failed to load admin dashboard summary. Please sign in again.");
    } finally {
      setSummaryLoading(false);
    }
  }, []);

  // Fetch Appointment Tickets (Feature 4)
  const fetchAppointments = useCallback(async () => {
    setApptLoading(true);
    try {
      const res = await api.appointments.list({
        status: apptStatusFilter !== "all" ? apptStatusFilter : undefined,
        limit: 12,
      });
      setAppointments(res.items || []);
      setDashboardError(null);
    } catch (err: any) {
      console.error("Error loading appointment tickets:", err);
      setDashboardError(err?.message || "Failed to load appointment tickets. Please sign in again.");
    } finally {
      setApptLoading(false);
    }
  }, [apptStatusFilter]);

  const handleUpdateApptStatus = async (appointmentId: string, newStatus: string) => {
    setUpdatingApptId(appointmentId);
    try {
      await api.appointments.updateStatus(appointmentId, newStatus);
      await fetchAppointments();
      await fetchDashboardSummary();
    } catch (err: any) {
      alert(err.message || "Failed to update appointment status");
    } finally {
      setUpdatingApptId(null);
    }
  };

  useEffect(() => {
    fetchDashboardSummary();
    fetchAppointments();
  }, [fetchDashboardSummary, fetchAppointments]);

  useEffect(() => {
    if (activeTab === "registered") {
      fetchRegisteredCustomers();
    } else if (activeTab === "ranking") {
      fetchPriorityRanking();
    }
    // Collapse any expanded row when switching tabs
    setExpandedCustomerId(null);
  }, [activeTab, fetchRegisteredCustomers, fetchPriorityRanking]);

  // Toggle inline expanded customer details
  const handleToggleCustomer = useCallback(
    async (customerId: string) => {
      if (expandedCustomerId === customerId) {
        // Clicking the same name collapses it
        setExpandedCustomerId(null);
        return;
      }

      // Clicking another name expands it and collapses any previous
      setExpandedCustomerId(customerId);

      // Load details if not already cached
      if (!detailsCache[customerId]) {
        setLoadingDetails((prev) => ({ ...prev, [customerId]: true }));
        try {
          const detail = await api.admin.getCustomerDetails(customerId);
          setDetailsCache((prev) => ({ ...prev, [customerId]: detail }));
          setDetailsError((prev) => {
            const next = { ...prev };
            delete next[customerId];
            return next;
          });
        } catch (err: any) {
          console.error("Error loading inline customer details:", err);
          setDetailsError((prev) => ({
            ...prev,
            [customerId]: err.message || "Failed to load customer details",
          }));
        } finally {
          setLoadingDetails((prev) => ({ ...prev, [customerId]: false }));
        }
      }
    },
    [expandedCustomerId, detailsCache]
  );

  const getPriorityBadgeClass = (priority: string) => {
    switch (priority?.toLowerCase()) {
      case "high":
        return "bg-rose-50 text-rose-700 border-rose-200 ring-1 ring-rose-400";
      case "medium":
        return "bg-sky-50 text-sky-700 border-sky-200 ring-1 ring-sky-400";
      case "low":
        return "bg-slate-50 text-slate-700 border-slate-200";
      default:
        return "bg-slate-50 text-slate-600 border-slate-200";
    }
  };

  const getRankBadgeClass = (rank: number) => {
    if (rank === 1) return "bg-amber-100 text-amber-800 border-amber-300 font-extrabold ring-1 ring-amber-400";
    if (rank === 2) return "bg-slate-200 text-slate-800 border-slate-300 font-bold";
    if (rank === 3) return "bg-amber-50 text-amber-700 border-amber-200 font-semibold";
    return "bg-sky-50 text-sky-800 border-sky-200 font-medium";
  };

  return (
    <ProtectedRoute allowedRoles={["admin", "super_owner"]}>
      <div className="max-w-7xl mx-auto px-4 py-8 sm:px-6 lg:px-8">
        {/* Header */}
        <div className="mb-6 flex flex-col sm:flex-row sm:items-center sm:justify-between gap-4">
          <div>
            <h1 className="text-2xl sm:text-3xl font-extrabold text-slate-900 tracking-tight">
              Operational Admin Dashboard
            </h1>
            <p className="mt-1 text-sm text-slate-600">
              Operational triage, customer prioritization, and appointment management.
            </p>
          </div>

          <div className="flex items-center space-x-2 text-xs font-semibold px-3 py-1.5 rounded-lg border border-sky-200 bg-white shadow-xs text-slate-700">
            <ShieldAlert className="w-4 h-4 text-sky-600" />
            <span>Transcripts & Audio Strictly Restricted</span>
          </div>
        </div>

        {/* Error Banner when Admin API fails (e.g. 401/403/500) instead of silently showing 0 */}
        {dashboardError && (
          <div role="alert" className="mb-6 flex items-center justify-between rounded-xl border border-rose-200 bg-rose-50 px-4 py-3 text-sm text-rose-800">
            <span>{dashboardError}</span>
            <Link href="/login" className="ml-4 font-semibold underline hover:text-rose-950">
              Sign in again
            </Link>
          </div>
        )}

        {/* Feature 5: Professional Summary Metric Cards (PostgreSQL DB counts) */}
        <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-4 mb-8">
          {/* Card 1: Total Registered Customers */}
          <div className="bg-white rounded-xl border border-sky-100 p-5 shadow-xs hover:border-sky-300 transition-all">
            <div className="flex items-center justify-between">
              <span className="text-xs font-bold uppercase tracking-wider text-slate-500">
                Total Customers
              </span>
              <div className="p-2 rounded-lg bg-sky-50 text-sky-600">
                <Users className="w-5 h-5" />
              </div>
            </div>
            <div className="mt-3 flex items-baseline">
              <span className="text-2xl sm:text-3xl font-black text-slate-900">
                {summaryLoading ? "..." : dashboardError ? "—" : summary?.total_registered_customers ?? regTotal}
              </span>
              <span className="ml-2 text-xs font-medium text-slate-500">Registered</span>
            </div>
          </div>

          {/* Card 2: Total Site Visit Appointments */}
          <div className="bg-white rounded-xl border border-sky-100 p-5 shadow-xs hover:border-sky-300 transition-all">
            <div className="flex items-center justify-between">
              <span className="text-xs font-bold uppercase tracking-wider text-slate-500">
                Site Visit Appointments
              </span>
              <div className="p-2 rounded-lg bg-emerald-50 text-emerald-600">
                <CalendarCheck className="w-5 h-5" />
              </div>
            </div>
            <div className="mt-3 flex items-baseline">
              <span className="text-2xl sm:text-3xl font-black text-slate-900">
                {summaryLoading ? "..." : dashboardError ? "—" : summary?.total_appointments ?? appointments.length}
              </span>
              <span className="ml-2 text-xs font-medium text-slate-500">Total Booked</span>
            </div>
          </div>

          {/* Card 3: Upcoming Site Visits */}
          <div className="bg-white rounded-xl border border-sky-100 p-5 shadow-xs hover:border-sky-300 transition-all">
            <div className="flex items-center justify-between">
              <span className="text-xs font-bold uppercase tracking-wider text-slate-500">
                Upcoming Visits
              </span>
              <div className="p-2 rounded-lg bg-sky-50 text-sky-600">
                <Clock className="w-5 h-5" />
              </div>
            </div>
            <div className="mt-3 flex items-baseline">
              <span className="text-2xl sm:text-3xl font-black text-sky-700">
                {summaryLoading ? "..." : dashboardError ? "—" : summary?.upcoming_appointments ?? 0}
              </span>
              <span className="ml-2 text-xs font-medium text-slate-500">Upcoming</span>
            </div>
          </div>

          {/* Card 4: Pending Appointments */}
          <div className="bg-white rounded-xl border border-sky-100 p-5 shadow-xs hover:border-sky-300 transition-all">
            <div className="flex items-center justify-between">
              <span className="text-xs font-bold uppercase tracking-wider text-slate-500">
                Pending Confirmation
              </span>
              <div className="p-2 rounded-lg bg-amber-50 text-amber-600">
                <AlertCircle className="w-5 h-5" />
              </div>
            </div>
            <div className="mt-3 flex items-baseline">
              <span className="text-2xl sm:text-3xl font-black text-amber-600">
                {summaryLoading ? "..." : dashboardError ? "—" : summary?.pending_appointments ?? 0}
              </span>
              <span className="ml-2 text-xs font-medium text-slate-500">Action Required</span>
            </div>
          </div>
        </div>

        {/* Feature 4: Confirmed Appointment Tickets Section */}
        <div className="mb-8 bg-white border border-sky-100 rounded-2xl shadow-sm overflow-hidden">
          <div className="p-4 sm:p-6 border-b border-sky-100 flex flex-col sm:flex-row sm:items-center sm:justify-between gap-4">
            <div className="flex items-center space-x-3">
              <div className="p-2 rounded-lg bg-sky-50 text-sky-600">
                <Ticket className="w-5 h-5" />
              </div>
              <div>
                <h2 className="text-lg font-bold text-slate-900">Appointment Tickets</h2>
                <p className="text-xs text-slate-500">
                  Confirmed and pending site visit tickets with customer contact and status controls.
                </p>
              </div>
            </div>

            <div className="flex items-center space-x-3">
              {/* Filter */}
              <div className="flex items-center space-x-1.5">
                <span className="text-xs font-semibold text-slate-500 uppercase tracking-wider">Status:</span>
                <select
                  value={apptStatusFilter}
                  onChange={(e) => setApptStatusFilter(e.target.value)}
                  className="py-1 px-2.5 border border-slate-200 rounded-lg text-xs bg-white focus:outline-none focus:ring-2 focus:ring-sky-500 font-medium"
                >
                  <option value="all">All</option>
                  <option value="confirmed">Confirmed</option>
                  <option value="pending">Pending</option>
                  <option value="completed">Completed</option>
                  <option value="cancelled">Cancelled</option>
                </select>
              </div>

              <Link
                href="/admin/calendar"
                className="inline-flex items-center space-x-1.5 px-3 py-1.5 rounded-lg bg-emerald-50 hover:bg-emerald-100 text-emerald-800 text-xs font-semibold border border-emerald-200 transition-colors"
              >
                <Calendar className="w-3.5 h-3.5 text-emerald-600" />
                <span>Calendar View</span>
                <ExternalLink className="w-3 h-3 text-emerald-500" />
              </Link>
            </div>
          </div>

          {/* Appointment Tickets Grid / List */}
          <div className="p-4 sm:p-6 bg-slate-50/50">
            {apptLoading ? (
              <div className="py-10 text-center">
                <RefreshCw className="w-6 h-6 text-sky-600 animate-spin mx-auto mb-2" />
                <p className="text-xs text-slate-500">Loading appointment tickets...</p>
              </div>
            ) : appointments.length === 0 ? (
              <div className="py-10 text-center bg-white rounded-xl border border-dashed border-slate-200">
                <Ticket className="w-8 h-8 text-slate-300 mx-auto mb-2" />
                <p className="text-sm font-semibold text-slate-700">No appointment tickets found</p>
                <p className="text-xs text-slate-400 mt-1">Book site visits via the Customer Voice Portal to generate tickets.</p>
              </div>
            ) : (
              <div className="grid grid-cols-1 xl:grid-cols-2 gap-5">
                {appointments.map((appt) => {
                  const currentStatus = (appt.booking_status || appt.status || "unknown").toLowerCase();
                  const statusColors: Record<string, string> = {
                    confirmed: "bg-emerald-50 text-emerald-700 border-emerald-200 ring-1 ring-emerald-300",
                    pending: "bg-amber-50 text-amber-700 border-amber-200 ring-1 ring-amber-300",
                    completed: "bg-sky-50 text-sky-700 border-sky-200 ring-1 ring-sky-300",
                    cancelled: "bg-slate-100 text-slate-600 border-slate-200",
                  };
                  const badgeClass = statusColors[currentStatus] || "bg-slate-100 text-slate-600 border-slate-200";

                  const phoneDisplay = appt.contact_number || appt.customer_phone;
                  const propertyDisplay = appt.property_name || appt.property_title || "Site Visit";
                  const locationDisplay = appt.city || appt.property_location;
                  const dateDisplay = appt.visit_date || appt.appointment_date;
                  const timeDisplay = appt.visit_time || appt.time_slot;

                  return (
                    <div
                      key={appt.id}
                      className="bg-white rounded-xl border border-sky-100 p-4 shadow-2xs hover:shadow-sm hover:border-sky-300 transition-all flex flex-col justify-between"
                    >
                      <div>
                        {/* Header: Ticket ID & Status */}
                        <div className="flex items-center justify-between pb-3 border-b border-slate-100 mb-3">
                          <div className="flex items-center space-x-1.5">
                            <span className="text-[10px] uppercase font-bold tracking-wider text-slate-400">ID:</span>
                            <span className="font-mono text-xs sm:text-sm font-extrabold text-sky-900 bg-sky-50 border border-sky-200 px-2.5 py-1.5 rounded-lg break-all">
                              {appt.visiting_id || appt.booking_id || "Not assigned"}
                            </span>
                          </div>
                          <span className={`px-2 py-0.5 rounded-full text-[11px] font-bold border capitalize ${badgeClass}`}>
                            {currentStatus}
                          </span>
                        </div>

                        {/* Customer Information */}
                        <div className="mb-3 space-y-1">
                          <p className="text-sm font-bold text-slate-900 flex items-center">
                            <Users className="w-3.5 h-3.5 text-sky-600 mr-1.5 shrink-0" />
                            <span>{appt.customer_name || "Valued Customer"}</span>
                          </p>
                          {phoneDisplay && (
                            <p className="text-xs text-slate-600 flex items-center">
                              <Phone className="w-3.5 h-3.5 text-slate-400 mr-1.5 shrink-0" />
                              <span>{phoneDisplay}</span>
                            </p>
                          )}
                          {appt.customer_email && (
                            <p className="text-xs text-slate-600 flex items-center truncate">
                              <Mail className="w-3.5 h-3.5 text-slate-400 mr-1.5 shrink-0" />
                              <span className="truncate">{appt.customer_email}</span>
                            </p>
                          )}
                        </div>

                        {/* Property & Appointment Schedule */}
                        <div className="bg-slate-50/80 rounded-lg p-2.5 mb-3 space-y-1.5 border border-slate-100">
                          <div className="flex items-center text-xs font-semibold text-slate-800">
                            <Building className="w-3.5 h-3.5 text-sky-600 mr-1.5 shrink-0" />
                            <span className="truncate">{propertyDisplay}</span>
                          </div>
                          {locationDisplay && (
                            <div className="flex items-center text-[11px] text-slate-500">
                              <MapPin className="w-3 h-3 text-slate-400 mr-1.5 shrink-0" />
                              <span className="truncate">{locationDisplay}</span>
                            </div>
                          )}
                          <div className="flex items-center justify-between text-xs font-medium text-slate-700 pt-1 border-t border-slate-200/60">
                            <span className="flex items-center">
                              <Calendar className="w-3.5 h-3.5 text-emerald-600 mr-1 shrink-0" />
                              {dateDisplay || "Date scheduled"}
                            </span>
                            <span className="flex items-center text-slate-600">
                              <Clock className="w-3 h-3 text-slate-400 mr-1 shrink-0" />
                              {timeDisplay || "Time slot"}
                            </span>
                          </div>
                        </div>
                      </div>

                      {/* Status Action Buttons */}
                      <div className="pt-2 border-t border-slate-100 flex items-center justify-between gap-1 text-[11px]">
                        <span className="text-[10px] text-slate-400 font-semibold uppercase">Action:</span>
                        <div className="flex items-center space-x-1">
                          {currentStatus !== "confirmed" && (
                            <button
                              disabled={updatingApptId === appt.id}
                              onClick={() => handleUpdateApptStatus(appt.id, "confirmed")}
                              className="px-2 py-0.5 rounded bg-emerald-50 hover:bg-emerald-100 text-emerald-700 border border-emerald-200 font-semibold transition-colors disabled:opacity-50"
                              title="Mark Confirmed"
                            >
                              Confirm
                            </button>
                          )}
                          {currentStatus !== "completed" && currentStatus !== "cancelled" && (
                            <button
                              disabled={updatingApptId === appt.id}
                              onClick={() => handleUpdateApptStatus(appt.id, "completed")}
                              className="px-2 py-0.5 rounded bg-sky-50 hover:bg-sky-100 text-sky-700 border border-sky-200 font-semibold transition-colors disabled:opacity-50"
                              title="Mark Completed"
                            >
                              Complete
                            </button>
                          )}
                          {currentStatus !== "cancelled" && (
                            <button
                              disabled={updatingApptId === appt.id}
                              onClick={() => handleUpdateApptStatus(appt.id, "cancelled")}
                              className="px-2 py-0.5 rounded bg-rose-50 hover:bg-rose-100 text-rose-700 border border-rose-200 font-semibold transition-colors disabled:opacity-50"
                              title="Cancel Ticket"
                            >
                              Cancel
                            </button>
                          )}
                          {currentStatus !== "pending" && (
                            <button
                              disabled={updatingApptId === appt.id}
                              onClick={() => handleUpdateApptStatus(appt.id, "pending")}
                              className="px-2 py-0.5 rounded bg-amber-50 hover:bg-amber-100 text-amber-700 border border-amber-200 font-semibold transition-colors disabled:opacity-50"
                              title="Mark Pending"
                            >
                              Pending
                            </button>
                          )}
                        </div>
                      </div>
                    </div>
                  );
                })}
              </div>
            )}
          </div>
        </div>

        {/* Tab Navigation */}
        <div className="bm-admin-tab-surface mb-6 rounded-2xl border border-slate-200 bg-white p-3 shadow-md">
          <nav className="grid grid-cols-1 gap-2 sm:grid-cols-2 xl:grid-cols-5" aria-label="Tabs">
            <button
              onClick={() => {
                setActiveTab("registered");
                setRegOffset(0);
              }}
              className={`min-h-[64px] px-4 py-3 inline-flex items-center justify-center gap-2 rounded-xl border-2 font-medium text-sm transition-colors ${
                activeTab === "registered"
                  ? "border-sky-600 bg-sky-100 text-sky-900 font-bold"
                  : "border-slate-200 bg-slate-50 text-slate-700 hover:bg-sky-50 hover:text-sky-900"
              }`}
            >
              <Users className="w-4 h-4" />
              <span>All Registered Customers</span>
              {regTotal > 0 && (
                <span className="ml-1.5 px-2 py-0.5 rounded-full text-xs bg-sky-100 text-sky-700 font-bold">
                  {regTotal}
                </span>
              )}
            </button>

            <button
              onClick={() => {
                setActiveTab("ranking");
                setRankOffset(0);
              }}
              className={`min-h-[64px] px-4 py-3 inline-flex items-center justify-center gap-2 rounded-xl border-2 font-medium text-sm transition-colors ${
                activeTab === "ranking"
                  ? "border-sky-600 bg-sky-100 text-sky-900 font-bold"
                  : "border-slate-200 bg-slate-50 text-slate-700 hover:bg-sky-50 hover:text-sky-900"
              }`}
            >
              <Award className="w-4 h-4 text-sky-600" />
              <span>Customer Priority Ranking</span>
              {rankTotal > 0 && (
                <span className="ml-1.5 px-2 py-0.5 rounded-full text-xs bg-sky-100 text-sky-700 font-bold">
                  {rankTotal}
                </span>
              )}
            </button>

            <button
              onClick={() => {
                setActiveTab("datasets");
              }}
              className={`min-h-[64px] px-4 py-3 inline-flex items-center justify-center gap-2 rounded-xl border-2 font-medium text-sm transition-colors ${
                activeTab === "datasets"
                  ? "border-sky-600 bg-sky-100 text-sky-900 font-bold"
                  : "border-slate-200 bg-slate-50 text-slate-700 hover:bg-sky-50 hover:text-sky-900"
              }`}
            >
              <Database className="w-4 h-4 text-sky-600" />
              <span>AI Knowledge / Dataset Management</span>
            </button>

            <button
              onClick={() => {
                setActiveTab("offers");
              }}
              className={`min-h-[64px] px-4 py-3 inline-flex items-center justify-center gap-2 rounded-xl border-2 font-medium text-sm transition-colors ${
                activeTab === "offers"
                  ? "border-sky-600 bg-sky-100 text-sky-900 font-bold"
                  : "border-slate-200 bg-slate-50 text-slate-700 hover:bg-sky-50 hover:text-sky-900"
              }`}
            >
              <Ticket className="w-4 h-4 text-amber-600" />
              <span>Verified Promotional Offers</span>
            </button>

            <Link
              href="/admin/calendar"
              className="min-h-[64px] px-4 py-3 inline-flex items-center justify-center gap-2 rounded-xl border-2 border-emerald-200 bg-emerald-50 text-emerald-800 hover:bg-emerald-100 font-semibold text-sm transition-colors"
            >
              <Calendar className="w-4 h-4 text-emerald-600" />
              <span>Appointments Calendar</span>
              <span className="ml-1 px-2 py-0.5 rounded-full text-[10px] bg-emerald-100 text-emerald-800 font-bold">
                Live
              </span>
            </Link>
          </nav>
        </div>

        {/* ==================================================================== */}
        {/* TABLE 1: ALL REGISTERED CUSTOMERS                                   */}
        {/* Main Columns: 1. Customer Name | 2. Verification Status | 3. Total Convs */}
        {/* ==================================================================== */}
        {activeTab === "registered" && (
          <div className="bg-white border border-sky-100 rounded-2xl shadow-sm overflow-hidden">
            {/* Filter and Search Bar */}
            <div className="p-4 sm:p-6 border-b border-sky-100 flex flex-col lg:flex-row lg:items-center lg:justify-between gap-4">
              <div className="flex-1 flex flex-col sm:flex-row items-center gap-3">
                <div className="relative w-full sm:w-80">
                  <div className="absolute inset-y-0 left-0 pl-3 flex items-center pointer-events-none text-slate-400">
                    <Search className="w-4 h-4" />
                  </div>
                  <input
                    type="text"
                    value={regSearch}
                    onChange={(e) => {
                      setRegSearch(e.target.value);
                      setRegOffset(0);
                    }}
                    placeholder="Search name, phone, or email..."
                    className="block w-full pl-9 pr-3 py-2 border border-slate-200 rounded-lg text-sm placeholder-slate-400 focus:outline-none focus:ring-2 focus:ring-sky-500"
                  />
                </div>

                <div className="flex items-center space-x-2 w-full sm:w-auto">
                  <ListFilter className="w-4 h-4 text-sky-600" />
                  <span className="text-xs font-semibold text-slate-700 uppercase tracking-wider">Status:</span>
                  <select
                    value={regStatusFilter}
                    onChange={(e) => {
                      setRegStatusFilter(e.target.value);
                      setRegOffset(0);
                    }}
                    className="py-1.5 px-3 border border-slate-200 rounded-lg text-sm bg-white focus:outline-none focus:ring-2 focus:ring-sky-500"
                  >
                    <option value="">All Statuses</option>
                    <option value="verified">Verified</option>
                    <option value="unverified">Unverified</option>
                  </select>
                </div>
              </div>

              <div className="flex items-center space-x-2">
                <button
                  onClick={fetchRegisteredCustomers}
                  disabled={regLoading}
                  className="inline-flex items-center space-x-1.5 px-3 py-1.5 border border-slate-200 rounded-lg text-xs font-semibold text-slate-700 hover:bg-sky-50/50 transition-colors disabled:opacity-50"
                >
                  <RefreshCw className={`w-3.5 h-3.5 ${regLoading ? "animate-spin" : ""}`} />
                  <span>Refresh</span>
                </button>
              </div>
            </div>

            {/* Table */}
            <div className="overflow-x-auto">
              <table className="min-w-full divide-y divide-sky-100">
                <thead className="bg-sky-50/70">
                  <tr>
                    <th className="px-6 py-3.5 text-left text-xs font-semibold text-slate-700 uppercase tracking-wider">
                      Customer Name
                    </th>
                    <th className="px-6 py-3.5 text-left text-xs font-semibold text-slate-700 uppercase tracking-wider">
                      Verification Status
                    </th>
                    <th className="px-6 py-3.5 text-center text-xs font-semibold text-slate-700 uppercase tracking-wider">
                      Total AI Conversations
                    </th>
                  </tr>
                </thead>
                <tbody className="bg-white divide-y divide-slate-100">
                  {regLoading ? (
                    <tr>
                      <td colSpan={3} className="px-6 py-12 text-center text-sm text-slate-500">
                        <div className="inline-block w-6 h-6 border-2 border-sky-600 border-t-transparent rounded-full animate-spin mb-2"></div>
                        <p>Loading registered customer profiles...</p>
                      </td>
                    </tr>
                  ) : registeredCustomers.length === 0 ? (
                    <tr>
                      <td colSpan={3} className="px-6 py-12 text-center text-sm text-slate-500">
                        No registered customers found matching your criteria.
                      </td>
                    </tr>
                  ) : (
                    registeredCustomers.map((cust) => {
                      const isExpanded = expandedCustomerId === cust.customer_id;
                      const detail = detailsCache[cust.customer_id];
                      const isLoading = loadingDetails[cust.customer_id];
                      const error = detailsError[cust.customer_id];

                      return (
                        <React.Fragment key={cust.customer_id}>
                          <tr
                            className={`transition-colors cursor-pointer ${
                              isExpanded ? "bg-sky-50/50" : "hover:bg-sky-50/25"
                            }`}
                            onClick={() => handleToggleCustomer(cust.customer_id)}
                          >
                            {/* Column 1: Customer Name (Clickable) */}
                            <td className="px-6 py-4 whitespace-nowrap">
                              <button
                                type="button"
                                className="group flex items-center space-x-2 text-left focus:outline-none"
                              >
                                <span className="text-sm font-semibold text-sky-700 group-hover:text-sky-900 group-hover:underline">
                                  {cust.customer_name}
                                </span>
                                {isExpanded ? (
                                  <ChevronUp className="w-4 h-4 text-sky-600 shrink-0" />
                                ) : (
                                  <ChevronDown className="w-4 h-4 text-slate-400 group-hover:text-sky-600 shrink-0" />
                                )}
                              </button>
                            </td>

                            {/* Column 2: Verification Status */}
                            <td className="px-6 py-4 whitespace-nowrap text-sm">
                              <span
                                className={`inline-flex items-center px-2.5 py-0.5 rounded-full text-xs font-semibold border ${
                                  cust.is_verified
                                    ? "bg-emerald-50 text-emerald-700 border-emerald-200"
                                    : "bg-slate-100 text-slate-600 border-slate-200"
                                }`}
                              >
                                {cust.is_verified ? "Verified" : "Unverified"}
                              </span>
                            </td>

                            {/* Column 3: Total AI Conversations */}
                            <td className="px-6 py-4 whitespace-nowrap text-sm text-center">
                              <span
                                className={`inline-flex items-center px-3 py-0.5 rounded-full text-xs font-bold ${
                                  cust.total_conversations > 0
                                    ? "bg-sky-100 text-sky-800"
                                    : "bg-slate-100 text-slate-500"
                                }`}
                              >
                                {cust.total_conversations}
                              </span>
                            </td>
                          </tr>

                          {/* EXPANDABLE DETAILS ROW DIRECTLY BELOW SELECTED CUSTOMER */}
                          {isExpanded && (
                            <tr className="bg-sky-50/30 border-b border-sky-100">
                              <td colSpan={3} className="px-6 py-5">
                                <div className="bg-white border border-sky-200/80 rounded-xl p-5 shadow-xs animate-in fade-in duration-150 space-y-4">
                                  {isLoading ? (
                                    <div className="py-8 text-center">
                                      <div className="inline-block w-6 h-6 border-2 border-sky-600 border-t-transparent rounded-full animate-spin mb-2"></div>
                                      <p className="text-xs text-slate-500 font-medium">Loading full customer details...</p>
                                    </div>
                                  ) : error ? (
                                    <div className="p-3 rounded-lg bg-red-50 border border-red-200 text-red-700 text-xs flex items-center space-x-2">
                                      <AlertCircle className="w-4 h-4 shrink-0" />
                                      <span>{error}</span>
                                    </div>
                                  ) : (
                                    <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-3 gap-4 text-xs">
                                      {/* Customer Identification */}
                                      <div className="p-3.5 rounded-lg bg-sky-50/40 border border-sky-100 space-y-2">
                                        <div className="font-bold text-slate-800 uppercase tracking-wider text-2xs flex items-center space-x-1.5">
                                          <UserCheck className="w-3.5 h-3.5 text-sky-600" />
                                          <span>Customer Identity</span>
                                        </div>
                                        <div>
                                          <span className="text-slate-500">Customer ID:</span>{" "}
                                          <span className="font-mono text-slate-700 select-all">
                                            {cust.customer_id}
                                          </span>
                                        </div>
                                        <div>
                                          <span className="text-slate-500">Full Name:</span>{" "}
                                          <span className="font-semibold text-slate-900">{cust.customer_name}</span>
                                        </div>
                                        <div>
                                          <span className="text-slate-500">Phone Number:</span>{" "}
                                          <span className="font-mono text-slate-800">{cust.phone}</span>
                                        </div>
                                        <div>
                                          <span className="text-slate-500">Email ID:</span>{" "}
                                          <span className="text-slate-700">{cust.email || "Not provided"}</span>
                                        </div>
                                        <div>
                                          <span className="text-slate-500">OTP Verification Status:</span>{" "}
                                          <span className={cust.is_verified ? "text-emerald-700 font-semibold" : "text-slate-600"}>
                                            {cust.is_verified ? "Verified" : "Unverified"}
                                          </span>
                                        </div>
                                        <div>
                                          <span className="text-slate-500">Registration Date:</span>{" "}
                                          <span className="text-slate-700">
                                            {new Date(cust.registration_date).toLocaleString()}
                                          </span>
                                        </div>
                                      </div>

                                      {/* Real Estate Preferences */}
                                      <div className="p-3.5 rounded-lg bg-sky-50/40 border border-sky-100 space-y-2">
                                        <div className="font-bold text-slate-800 uppercase tracking-wider text-2xs flex items-center space-x-1.5">
                                          <Building className="w-3.5 h-3.5 text-sky-600" />
                                          <span>Property Preferences</span>
                                        </div>
                                        <div>
                                          <span className="text-slate-500">Preferred City / Location:</span>{" "}
                                          <span className="font-medium text-slate-800">
                                            {detail?.preferred_location || cust.preferred_location || "Not provided"}
                                          </span>
                                        </div>
                                        <div>
                                          <span className="text-slate-500">Interested Property / Project:</span>{" "}
                                          <span className="font-medium text-slate-800">
                                            {detail?.interested_project || "Not provided"}
                                          </span>
                                        </div>
                                        <div>
                                          <span className="text-slate-500">Preferred BHK:</span>{" "}
                                          <span className="font-medium text-slate-800">
                                            {detail?.preferred_config || cust.preferred_config || "Not provided"}
                                          </span>
                                        </div>
                                        <div>
                                          <span className="text-slate-500">Budget Range:</span>{" "}
                                          <span className="font-semibold text-slate-800">
                                            {detail?.budget_display || cust.budget_display || "Not provided"}
                                          </span>
                                        </div>
                                        <div>
                                          <span className="text-slate-500">Lead Qualification Status:</span>{" "}
                                          <span className="font-medium capitalize text-slate-800">
                                            {detail?.qualification_status || cust.qualification_status || "Not provided"}
                                          </span>
                                        </div>
                                      </div>

                                      {/* Engagement & Follow-up Details */}
                                      <div className="p-3.5 rounded-lg bg-sky-50/40 border border-sky-100 space-y-2">
                                        <div className="font-bold text-slate-800 uppercase tracking-wider text-2xs flex items-center space-x-1.5">
                                          <CalendarCheck className="w-3.5 h-3.5 text-sky-600" />
                                          <span>Conversations & Visits</span>
                                        </div>
                                        <div>
                                          <span className="text-slate-500">Total AI Conversations:</span>{" "}
                                          <span className="font-bold text-slate-800">{cust.total_conversations}</span>
                                        </div>
                                        <div>
                                          <span className="text-slate-500">Last Conversation Date:</span>{" "}
                                          <span className="text-slate-700">
                                            {cust.last_conversation_date
                                              ? new Date(cust.last_conversation_date).toLocaleString()
                                              : "Never"}
                                          </span>
                                        </div>
                                        <div>
                                          <span className="text-slate-500">Site Visit Booking Details:</span>{" "}
                                          <span className="text-slate-800 font-medium">
                                            {detail?.site_visits && detail.site_visits.length > 0
                                              ? `${detail.site_visits.length} visit(s) recorded — Status: ${detail.site_visit_status || detail.site_visits[0].status}`
                                              : "Not provided"}
                                          </span>
                                        </div>
                                        <div>
                                          <span className="text-slate-500">Requirement Notes:</span>{" "}
                                          <p className="mt-1 text-slate-700 italic bg-white p-2 rounded border border-slate-200">
                                            {detail?.notes || "Not provided"}
                                          </p>
                                        </div>
                                      </div>
                                    </div>
                                  )}
                                </div>
                              </td>
                            </tr>
                          )}
                        </React.Fragment>
                      );
                    })
                  )}
                </tbody>
              </table>
            </div>

            {/* Pagination */}
            <Pagination
              total={regTotal}
              limit={regLimit}
              offset={regOffset}
              onPageChange={(newOffset) => setRegOffset(newOffset)}
            />
          </div>
        )}

        {/* ==================================================================== */}
        {/* TABLE 2: CUSTOMER PRIORITY RANKING                                  */}
        {/* Main Columns: 1. Rank | 2. Customer Name | 3. Total Convs | 4. Repeat Convs | 5. Total Duration | 6. Priority */}
        {/* Numerical Priority Score is STRICTLY omitted from UI and response    */}
        {/* ==================================================================== */}
        {activeTab === "ranking" && (
          <div className="bg-white border border-sky-100 rounded-2xl shadow-sm overflow-hidden">
            {/* Filter and Search Bar */}
            <div className="p-4 sm:p-6 border-b border-sky-100 flex flex-col lg:flex-row lg:items-center lg:justify-between gap-4">
              <div className="flex-1 flex flex-col sm:flex-row items-center gap-3">
                <div className="relative w-full sm:w-72">
                  <div className="absolute inset-y-0 left-0 pl-3 flex items-center pointer-events-none text-slate-400">
                    <Search className="w-4 h-4" />
                  </div>
                  <input
                    type="text"
                    value={rankSearch}
                    onChange={(e) => {
                      setRankSearch(e.target.value);
                      setRankOffset(0);
                    }}
                    placeholder="Search name or phone..."
                    className="block w-full pl-9 pr-3 py-2 border border-slate-200 rounded-lg text-sm placeholder-slate-400 focus:outline-none focus:ring-2 focus:ring-sky-500"
                  />
                </div>

                {/* Time Range Filter */}
                <div className="flex items-center space-x-2 w-full sm:w-auto">
                  <Calendar className="w-4 h-4 text-sky-600" />
                  <span className="text-xs font-semibold text-slate-700 uppercase tracking-wider">Range:</span>
                  <select
                    value={rankTimeRange}
                    onChange={(e) => {
                      setRankTimeRange(e.target.value);
                      setRankOffset(0);
                    }}
                    className="py-1.5 px-3 border border-slate-200 rounded-lg text-sm bg-white focus:outline-none focus:ring-2 focus:ring-sky-500"
                  >
                    <option value="all">All time</option>
                    <option value="30d">Last 30 days</option>
                    <option value="7d">Last 7 days</option>
                  </select>
                </div>

                {/* Priority Filter */}
                <div className="flex items-center space-x-2 w-full sm:w-auto">
                  <ListFilter className="w-4 h-4 text-sky-600" />
                  <span className="text-xs font-semibold text-slate-700 uppercase tracking-wider">Priority:</span>
                  <select
                    value={rankPriorityFilter}
                    onChange={(e) => {
                      setRankPriorityFilter(e.target.value);
                      setRankOffset(0);
                    }}
                    className="py-1.5 px-3 border border-slate-200 rounded-lg text-sm bg-white focus:outline-none focus:ring-2 focus:ring-sky-500"
                  >
                    <option value="">All Priorities (Urgent → High → Medium → Low)</option>
                    <option value="high">High Priority</option>
                    <option value="medium">Medium Priority</option>
                    <option value="low">Low Priority</option>
                  </select>
                </div>
              </div>

              <div className="flex items-center space-x-2">
                <button
                  onClick={fetchPriorityRanking}
                  disabled={rankLoading}
                  className="inline-flex items-center space-x-1.5 px-3 py-1.5 border border-slate-200 rounded-lg text-xs font-semibold text-slate-700 hover:bg-sky-50/50 transition-colors disabled:opacity-50"
                >
                  <RefreshCw className={`w-3.5 h-3.5 ${rankLoading ? "animate-spin" : ""}`} />
                  <span>Refresh</span>
                </button>
              </div>
            </div>

            {/* Table */}
            <div className="overflow-x-auto">
              <table className="min-w-full divide-y divide-sky-100">
                <thead className="bg-sky-50/70">
                  <tr>
                    <th className="px-5 py-3.5 text-center text-xs font-semibold text-slate-700 uppercase tracking-wider">
                      Rank
                    </th>
                    <th className="px-5 py-3.5 text-left text-xs font-semibold text-slate-700 uppercase tracking-wider">
                      Customer Name
                    </th>
                    <th className="px-5 py-3.5 text-center text-xs font-semibold text-slate-700 uppercase tracking-wider">
                      Total Conversations
                    </th>
                    <th className="px-5 py-3.5 text-center text-xs font-semibold text-slate-700 uppercase tracking-wider">
                      Repeat Conversations
                    </th>
                    <th className="px-5 py-3.5 text-left text-xs font-semibold text-slate-700 uppercase tracking-wider">
                      Total Conversation Duration
                    </th>
                    <th className="px-5 py-3.5 text-center text-xs font-semibold text-slate-700 uppercase tracking-wider">
                      Priority
                    </th>
                  </tr>
                </thead>
                <tbody className="bg-white divide-y divide-slate-100">
                  {rankLoading ? (
                    <tr>
                      <td colSpan={6} className="px-6 py-12 text-center text-sm text-slate-500">
                        <div className="inline-block w-6 h-6 border-2 border-sky-600 border-t-transparent rounded-full animate-spin mb-2"></div>
                        <p>Computing priority rankings based on conversational duration and repeat engagement...</p>
                      </td>
                    </tr>
                  ) : rankingItems.length === 0 ? (
                    <tr>
                      <td colSpan={6} className="px-6 py-12 text-center text-sm text-slate-500">
                        No customer ranking records found for this time range.
                      </td>
                    </tr>
                  ) : (
                    rankingItems.map((item) => {
                      const isExpanded = expandedCustomerId === item.customer_id;
                      const detail = detailsCache[item.customer_id];
                      const isLoading = loadingDetails[item.customer_id];
                      const error = detailsError[item.customer_id];

                      return (
                        <React.Fragment key={item.customer_id}>
                          <tr
                            className={`transition-colors cursor-pointer ${
                              isExpanded ? "bg-sky-50/50" : "hover:bg-sky-50/25"
                            }`}
                            onClick={() => handleToggleCustomer(item.customer_id)}
                          >
                            {/* Column 1: Rank */}
                            <td className="px-5 py-3.5 whitespace-nowrap text-center">
                              <span className={`inline-flex items-center justify-center w-7 h-7 rounded-full text-xs border ${getRankBadgeClass(item.rank)}`}>
                                #{item.rank}
                              </span>
                            </td>

                            {/* Column 2: Customer Name (Clickable) */}
                            <td className="px-5 py-3.5 whitespace-nowrap">
                              <button
                                type="button"
                                className="group flex items-center space-x-2 text-left focus:outline-none"
                              >
                                <span className="text-sm font-semibold text-sky-700 group-hover:text-sky-900 group-hover:underline">
                                  {item.customer_name}
                                </span>
                                {isExpanded ? (
                                  <ChevronUp className="w-4 h-4 text-sky-600 shrink-0" />
                                ) : (
                                  <ChevronDown className="w-4 h-4 text-slate-400 group-hover:text-sky-600 shrink-0" />
                                )}
                              </button>
                            </td>

                            {/* Column 3: Total Conversations */}
                            <td className="px-5 py-3.5 whitespace-nowrap text-center text-sm font-semibold text-slate-800">
                              {item.total_conversations}
                            </td>

                            {/* Column 4: Repeat Conversations */}
                            <td className="px-5 py-3.5 whitespace-nowrap text-center text-sm text-slate-700 font-medium">
                              <span className={`inline-flex items-center px-2 py-0.5 rounded-full text-xs font-bold ${item.repeat_conversations > 0 ? "bg-amber-100 text-amber-800" : "bg-slate-100 text-slate-500"}`}>
                                {item.repeat_conversations}
                              </span>
                            </td>

                            {/* Column 5: Total Conversation Duration */}
                            <td className="px-5 py-3.5 whitespace-nowrap text-xs font-medium text-slate-700">
                              <div className="flex items-center space-x-1.5">
                                <Clock className="w-3.5 h-3.5 text-sky-600" />
                                <span>{item.total_duration_formatted}</span>
                              </div>
                            </td>

                            {/* Column 6: Priority (High / Medium / Low) */}
                            <td className="px-5 py-3.5 whitespace-nowrap text-center">
                              <span className={`inline-flex items-center px-3 py-1 rounded-full text-xs font-bold border capitalize ${getPriorityBadgeClass(item.priority)}`}>
                                {item.priority}
                              </span>
                            </td>
                          </tr>

                          {/* EXPANDABLE DETAILS ROW DIRECTLY BELOW SELECTED CUSTOMER IN TABLE 2 */}
                          {isExpanded && (
                            <tr className="bg-sky-50/30 border-b border-sky-100">
                              <td colSpan={6} className="px-6 py-5">
                                <div className="bg-white border border-sky-200/80 rounded-xl p-5 shadow-xs animate-in fade-in duration-150 space-y-6">
                                  {isLoading ? (
                                    <div className="py-8 text-center">
                                      <div className="inline-block w-6 h-6 border-2 border-sky-600 border-t-transparent rounded-full animate-spin mb-2"></div>
                                      <p className="text-xs text-slate-500 font-medium">Loading comprehensive customer priority details...</p>
                                    </div>
                                  ) : error ? (
                                    <div className="p-3 rounded-lg bg-red-50 border border-red-200 text-red-700 text-xs flex items-center space-x-2">
                                      <AlertCircle className="w-4 h-4 shrink-0" />
                                      <span>{error}</span>
                                    </div>
                                  ) : (
                                    <>
                                      {/* SECTION A — CUSTOMER CONTACT INFORMATION */}
                                      <div>
                                        <h3 className="text-xs font-bold text-slate-800 uppercase tracking-wider mb-2.5 flex items-center space-x-1.5">
                                          <UserCheck className="w-4 h-4 text-sky-600" />
                                          <span>Section A — Customer Contact Information</span>
                                        </h3>
                                        <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 gap-3 p-3.5 rounded-lg bg-sky-50/40 border border-sky-100 text-xs">
                                          <div>
                                            <span className="text-slate-500">Customer ID:</span>{" "}
                                            <span className="font-mono text-slate-700 select-all">{item.customer_id}</span>
                                          </div>
                                          <div>
                                            <span className="text-slate-500">Full Name:</span>{" "}
                                            <span className="font-semibold text-slate-900">{item.customer_name}</span>
                                          </div>
                                          <div>
                                            <span className="text-slate-500">Phone Number:</span>{" "}
                                            <span className="font-mono text-slate-800">{item.phone}</span>
                                          </div>
                                          <div>
                                            <span className="text-slate-500">Email ID:</span>{" "}
                                            <span className="text-slate-700">{item.email || detail?.email || "Not provided"}</span>
                                          </div>
                                          <div>
                                            <span className="text-slate-500">Verification Status:</span>{" "}
                                            <span className={detail?.is_verified ? "text-emerald-700 font-semibold" : "text-slate-600"}>
                                              {detail?.is_verified ? "Verified" : "Unverified"}
                                            </span>
                                          </div>
                                          <div>
                                            <span className="text-slate-500">Registration Date:</span>{" "}
                                            <span className="text-slate-700">
                                              {detail?.registration_date ? new Date(detail.registration_date).toLocaleString() : "Not provided"}
                                            </span>
                                          </div>
                                        </div>
                                      </div>

                                      {/* SECTION B — CUSTOMER REAL ESTATE REQUIREMENTS */}
                                      <div>
                                        <h3 className="text-xs font-bold text-slate-800 uppercase tracking-wider mb-2.5 flex items-center space-x-1.5">
                                          <Building className="w-4 h-4 text-sky-600" />
                                          <span>Section B — Customer Real Estate Requirements</span>
                                        </h3>
                                        <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 gap-3 p-3.5 rounded-lg bg-sky-50/40 border border-sky-100 text-xs">
                                          <div>
                                            <span className="text-slate-500">Preferred City / Location:</span>{" "}
                                            <span className="font-medium text-slate-800">{detail?.preferred_location || "Not provided"}</span>
                                          </div>
                                          <div>
                                            <span className="text-slate-500">Interested Property / Project:</span>{" "}
                                            <span className="font-medium text-slate-800">{detail?.interested_project || "Not provided"}</span>
                                          </div>
                                          <div>
                                            <span className="text-slate-500">Property Type:</span>{" "}
                                            <span className="font-medium text-slate-800">{detail?.property_type || "Apartment"}</span>
                                          </div>
                                          <div>
                                            <span className="text-slate-500">Preferred BHK:</span>{" "}
                                            <span className="font-medium text-slate-800">{detail?.preferred_config || "Not provided"}</span>
                                          </div>
                                          <div>
                                            <span className="text-slate-500">Budget Range:</span>{" "}
                                            <span className="font-semibold text-slate-800">{detail?.budget_display || "Not provided"}</span>
                                          </div>
                                          <div className="sm:col-span-2 lg:col-span-3">
                                            <span className="text-slate-500">Requirement Notes:</span>{" "}
                                            <span className="italic text-slate-700">{detail?.notes || "Not provided"}</span>
                                          </div>
                                        </div>
                                      </div>

                                      {/* SECTION C — AI CONVERSATION ACTIVITY */}
                                      <div>
                                        <h3 className="text-xs font-bold text-slate-800 uppercase tracking-wider mb-2.5 flex items-center space-x-1.5">
                                          <Clock className="w-4 h-4 text-sky-600" />
                                          <span>Section C — AI Conversation Activity</span>
                                        </h3>
                                        <div className="grid grid-cols-2 sm:grid-cols-3 lg:grid-cols-6 gap-3 p-3.5 rounded-lg bg-sky-50/40 border border-sky-100 text-xs mb-3">
                                          <div>
                                            <span className="text-slate-500 block">Completed Convs:</span>
                                            <span className="font-bold text-slate-900 text-sm">{item.total_conversations}</span>
                                          </div>
                                          <div>
                                            <span className="text-slate-500 block">Repeat Convs:</span>
                                            <span className="font-bold text-slate-900 text-sm">{item.repeat_conversations}</span>
                                          </div>
                                          <div>
                                            <span className="text-slate-500 block">Total Duration:</span>
                                            <span className="font-bold text-slate-900 text-sm">{item.total_duration_formatted}</span>
                                          </div>
                                          <div>
                                            <span className="text-slate-500 block">Average Duration:</span>
                                            <span className="font-bold text-slate-900 text-sm">{item.avg_duration_formatted}</span>
                                          </div>
                                          <div>
                                            <span className="text-slate-500 block">Most Recent Call:</span>
                                            <span className="font-bold text-slate-900 text-sm">{detail?.recent_conversation_duration_formatted || "—"}</span>
                                          </div>
                                          <div>
                                            <span className="text-slate-500 block">Last Conv Date:</span>
                                            <span className="text-slate-700 text-2xs block truncate">
                                              {item.last_conversation_date ? new Date(item.last_conversation_date).toLocaleString() : "—"}
                                            </span>
                                          </div>
                                        </div>

                                        {/* Conversation Date & Duration History */}
                                        {detail?.conversations && detail.conversations.length > 0 ? (
                                          <div className="border border-sky-100 rounded-lg overflow-hidden text-xs">
                                            <table className="min-w-full divide-y divide-sky-100">
                                              <thead className="bg-sky-50/70">
                                                <tr>
                                                  <th className="px-3.5 py-2 text-left font-semibold text-slate-700">Session ID</th>
                                                  <th className="px-3.5 py-2 text-center font-semibold text-slate-700">Duration</th>
                                                  <th className="px-3.5 py-2 text-center font-semibold text-slate-700">Priority</th>
                                                  <th className="px-3.5 py-2 text-left font-semibold text-slate-700">Recorded Date</th>
                                                </tr>
                                              </thead>
                                              <tbody className="bg-white divide-y divide-slate-100">
                                                {detail.conversations.map((conv) => (
                                                  <tr key={conv.id}>
                                                    <td className="px-3.5 py-2 font-mono text-slate-700">{conv.session_id}</td>
                                                    <td className="px-3.5 py-2 text-center font-semibold text-slate-800">{conv.duration_seconds}s</td>
                                                    <td className="px-3.5 py-2 text-center">
                                                      <span className={`inline-flex items-center px-2 py-0.5 rounded-full text-2xs font-bold uppercase ${getPriorityBadgeClass(conv.conversation_priority)}`}>
                                                        {conv.conversation_priority}
                                                      </span>
                                                    </td>
                                                    <td className="px-3.5 py-2 text-slate-500">{new Date(conv.created_at).toLocaleString()}</td>
                                                  </tr>
                                                ))}
                                              </tbody>
                                            </table>
                                          </div>
                                        ) : (
                                          <div className="text-xs text-slate-400 italic">No conversation history recorded.</div>
                                        )}
                                      </div>

                                      {/* SECTION D — CUSTOMER PRIORITY INFORMATION */}
                                      <div>
                                        <h3 className="text-xs font-bold text-slate-800 uppercase tracking-wider mb-2.5 flex items-center space-x-1.5">
                                          <Award className="w-4 h-4 text-sky-600" />
                                          <span>Section D — Customer Priority Information</span>
                                        </h3>
                                        <div className="p-3.5 rounded-lg bg-sky-50/40 border border-sky-100 text-xs space-y-2">
                                          <div className="flex flex-wrap items-center gap-4">
                                            <div>
                                              <span className="text-slate-500">Current Rank:</span>{" "}
                                              <span className={`ml-1 inline-flex items-center px-2.5 py-0.5 rounded-full font-bold text-xs ${getRankBadgeClass(item.rank)}`}>
                                                #{item.rank}
                                              </span>
                                            </div>
                                            <div>
                                              <span className="text-slate-500">Priority Level:</span>{" "}
                                              <span className={`ml-1 inline-flex items-center px-2.5 py-0.5 rounded-full text-xs font-bold border capitalize ${getPriorityBadgeClass(item.priority)}`}>
                                                {item.priority} Priority
                                              </span>
                                            </div>
                                          </div>
                                          <div className="pt-2 border-t border-sky-100/70">
                                            <span className="font-semibold text-slate-700">Engagement Summary: </span>
                                            <span className="text-slate-800 font-medium">
                                              {detail?.engagement_summary ||
                                                `This customer completed ${item.total_conversations} AI conversation${item.total_conversations !== 1 ? "s" : ""}, including ${item.repeat_conversations} repeat conversation${item.repeat_conversations !== 1 ? "s" : ""}, with a total talk time of ${item.total_duration_formatted}.`}
                                            </span>
                                          </div>
                                        </div>
                                      </div>

                                      {/* SECTION E — FOLLOW-UP DETAILS */}
                                      <div>
                                        <h3 className="text-xs font-bold text-slate-800 uppercase tracking-wider mb-2.5 flex items-center space-x-1.5">
                                          <CalendarCheck className="w-4 h-4 text-emerald-600" />
                                          <span>Section E — Follow-Up Details</span>
                                        </h3>
                                        <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-3 p-3.5 rounded-lg bg-sky-50/40 border border-sky-100 text-xs">
                                          <div>
                                            <span className="text-slate-500 block">Existing Lead Qualification:</span>
                                            <span className="font-semibold text-slate-800 capitalize">
                                              {detail?.qualification_status || "Not provided"}
                                            </span>
                                          </div>
                                          <div>
                                            <span className="text-slate-500 block">Site Visit Booking Status:</span>
                                            <span className="font-semibold text-slate-800 capitalize">
                                              {detail?.site_visit_status || "Not provided"}
                                            </span>
                                          </div>
                                          <div>
                                            <span className="text-slate-500 block">Last Site Visit Date:</span>
                                            <span className="text-slate-700">
                                              {detail?.last_site_visit_date ? new Date(detail.last_site_visit_date).toLocaleDateString() : "Not provided"}
                                            </span>
                                          </div>
                                          <div>
                                            <span className="text-slate-500 block">Next Scheduled Visit:</span>
                                            <span className="text-slate-700">
                                              {detail?.next_scheduled_visit ? new Date(detail.next_scheduled_visit).toLocaleString() : "Not provided"}
                                            </span>
                                          </div>
                                          <div className="sm:col-span-2 lg:col-span-4 pt-1">
                                            <span className="text-slate-500">Customer Requirement Notes:</span>{" "}
                                            <span className="italic text-slate-700">{detail?.notes || "Not provided"}</span>
                                          </div>
                                        </div>
                                      </div>
                                    </>
                                  )}
                                </div>
                              </td>
                            </tr>
                          )}
                        </React.Fragment>
                      );
                    })
                  )}
                </tbody>
              </table>
            </div>

            {/* Pagination */}
            <Pagination
              total={rankTotal}
              limit={rankLimit}
              offset={rankOffset}
              onPageChange={(newOffset) => setRankOffset(newOffset)}
            />
          </div>
        )}

        {/* ==================================================================== */}
        {/* TAB 3: AI KNOWLEDGE / UNIVERSAL DATASET MANAGEMENT                  */}
        {/* ==================================================================== */}
        {activeTab === "datasets" && (
          <DatasetManagement />
        )}

        {/* ==================================================================== */}
        {/* TAB 4: VERIFIED PROMOTIONAL OFFERS MANAGEMENT                       */}
        {/* ==================================================================== */}
        {activeTab === "offers" && (
          <VerifiedOffersManagement />
        )}
      </div>
    </ProtectedRoute>
  );
}
