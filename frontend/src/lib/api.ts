/**
 * Centralized API client for Real Estate Voice AI Backend.
 * Handles JWT token storage, automatic refresh-token rotation, and typed endpoints.
 */

const rawApiUrl = process.env.NEXT_PUBLIC_API_URL || "http://localhost:8001/api/v1";
const API_BASE = rawApiUrl.endsWith("/api/v1") ? rawApiUrl : `${rawApiUrl.replace(/\/+$/, "")}/api/v1`;

export interface UserSession {
  userId: string;
  email: string;
  role: "customer" | "admin" | "super_owner";
  accessToken: string;
  refreshToken?: string;
  fullName?: string;
  phone?: string;
  customerId?: string;
  isVerified?: boolean;
  otpExpiresAt?: string;
  isReturningCustomer?: boolean;
}

export type OtpDeliveryMode = "development_test_inbox" | "email" | "sms";

export interface OtpDeliveryResponse {
  delivery_mode: OtpDeliveryMode;
  message: string;
}

function isOtpDeliveryResponse(value: unknown): value is OtpDeliveryResponse {
  if (typeof value !== "object" || value === null) return false;
  const response = value as Record<string, unknown>;
  return (
    (response.delivery_mode === "development_test_inbox" ||
      response.delivery_mode === "email" ||
      response.delivery_mode === "sms") &&
    typeof response.message === "string"
  );
}

export interface AdminDashboardSummary {
  total_registered_customers: number;
  total_appointments: number;
  upcoming_appointments: number;
  pending_appointments: number;
}

export interface RegisteredCustomerItem {
  customer_id: string;
  customer_name: string;
  phone: string;
  email?: string;
  preferred_location?: string;
  preferred_config?: string;
  budget_display?: string;
  budget_min?: number;
  budget_max?: number;
  registration_date: string;
  total_conversations: number;
  last_conversation_date?: string;
  is_verified: boolean;
  status: string;
  qualification_status?: string;
  lead_priority?: string;
}

export interface RegisteredCustomersResponse {
  items: RegisteredCustomerItem[];
  total: number;
  limit: number;
  offset: number;
}

export interface CustomerPriorityRankingItem {
  rank: number;
  customer_id: string;
  customer_name: string;
  phone: string;
  email?: string;
  total_conversations: number;
  repeat_conversations: number;
  total_duration_seconds: number;
  total_duration_formatted: string;
  avg_duration_seconds: number;
  avg_duration_formatted: string;
  last_conversation_date?: string;
  priority: string;
}

export interface CustomerPriorityRankingResponse {
  items: CustomerPriorityRankingItem[];
  total: number;
  limit: number;
  offset: number;
  time_range: string;
}

export interface SiteVisitSummary {
  id: string;
  project_name?: string;
  scheduled_start: string;
  status: string;
  notes?: string;
}

export interface CustomerDetailResponse {
  customer_id: string;
  customer_name: string;
  phone: string;
  email?: string;
  is_verified: boolean;
  registration_date: string;
  preferred_location?: string;
  interested_project?: string;
  property_type?: string;
  preferred_config?: string;
  budget_display?: string;
  budget_min?: number;
  budget_max?: number;
  lead_priority?: string;
  qualification_status?: string;
  notes?: string;
  total_conversations: number;
  total_duration_formatted: string;
  avg_duration_formatted: string;
  recent_conversation_duration_formatted?: string;
  repeat_conversations: number;
  last_conversation_date?: string;
  priority_level: string;
  current_rank?: number;
  engagement_summary?: string;
  site_visit_status?: string;
  last_site_visit_date?: string;
  next_scheduled_visit?: string;
  conversations: Array<{
    id: string;
    session_id: string;
    customer_id?: string;
    customer_name?: string;
    duration_seconds: number;
    conversation_priority: string;
    created_at: string;
  }>;
  site_visits: SiteVisitSummary[];
}

export interface DatasetColumnMeta {
  column_name: string;
  detected_type: string;
  total_values: number;
  null_count: number;
  unique_values_count: number;
  is_unique: boolean;
  is_candidate_identifier: boolean;
  example_values: string[];
  sample_distinct: string[];
}

export interface DatasetWorksheetMeta {
  sheet_name: string;
  total_rows: number;
  total_columns: number;
  columns: DatasetColumnMeta[];
  candidate_identifiers: string[];
}

export interface DatasetInspectionResponse {
  filename: string;
  file_size_bytes: number;
  primary_sheet: string;
  total_primary_rows: number;
  total_worksheets: number;
  worksheets: Record<string, DatasetWorksheetMeta>;
  relationships: any[];
  candidate_identifiers: string[];
}

export interface DatasetSummaryItem {
  id: string;
  company_id?: string;
  name: string;
  filename: string;
  file_hash: string;
  version: number;
  is_active: boolean;
  status: string;
  primary_sheet: string;
  total_rows: number;
  approved_fields?: string[];
  display_identifier?: string;
  domain_name?: string;
  created_at: string;
  activated_at?: string;
}

export interface DatasetDetailResponse extends DatasetSummaryItem {
  field_labels?: Record<string, string>;
  welcome_greeting?: string;
  metadata_registry: Record<string, any>;
}

export interface DatasetApprovalPayload {
  approved_fields: string[];
  display_identifier: string;
  field_labels?: Record<string, string>;
  domain_name?: string;
  welcome_greeting?: string;
}

export interface DatasetPreviewRecord {
  id: string;
  sheet_name: string;
  display_title: string;
  voice_summary: string;
  attributes: Record<string, any>;
}

export interface DatasetPreviewQueryResponse {
  dataset_id: string;
  dataset_name: string;
  dataset_version: number;
  total_matches: number;
  records: DatasetPreviewRecord[];
  voice_grounding: string;
}

function parseJwtPayload(token: string): any | null {
  try {
    const parts = token.split(".");
    if (parts.length !== 3) return null;
    const base64 = parts[1].replace(/-/g, "+").replace(/_/g, "/");
    const jsonPayload = decodeURIComponent(
      atob(base64)
        .split("")
        .map((c) => "%" + ("00" + c.charCodeAt(0).toString(16)).slice(-2))
        .join("")
    );
    return JSON.parse(jsonPayload);
  } catch {
    return null;
  }
}

const ROLE_STORAGE_KEYS: Record<"customer" | "admin" | "super_owner", string> = {
  customer: "bm_session_customer",
  admin: "bm_session_admin",
  super_owner: "bm_session_super_owner",
};

export function inferSessionRoleFromPath(pathname?: string): "customer" | "admin" | "super_owner" {
  const path = pathname ?? (typeof window !== "undefined" ? window.location.pathname : "/");
  if (path.startsWith("/super-owner")) return "super_owner";
  if (path.startsWith("/admin")) return "admin";
  return "customer";
}

function inferRoleFromApiUrl(url: string): "customer" | "admin" | "super_owner" | null {
  if (url.startsWith("/super-owner") || url.startsWith("/ingestion")) return "super_owner";
  if (url.startsWith("/admin") || url.startsWith("/appointments")) {
    const cur = inferSessionRoleFromPath();
    return cur === "super_owner" ? "super_owner" : "admin";
  }
  if (url.startsWith("/customer") || url.startsWith("/voice")) return "customer";
  return null;
}

function getLoginRouteForRole(role: "customer" | "admin" | "super_owner"): string {
  if (role === "super_owner") return "/super-owner/login";
  if (role === "admin") return "/admin/login";
  return "/";
}

function isTokenUsable(session: UserSession | null): session is UserSession {
  if (!session?.accessToken || !session?.userId) return false;
  const payload = parseJwtPayload(session.accessToken);
  if (!payload || typeof payload !== "object") return false;
  const now = Math.floor(Date.now() / 1000);
  if (payload.exp && now >= payload.exp && !session.refreshToken) return false;
  return true;
}

export function getStoredSession(preferredRole?: "customer" | "admin" | "super_owner"): UserSession | null {
  if (typeof window === "undefined") return null;
  const targetRole = preferredRole || inferSessionRoleFromPath();
  const roleJson = localStorage.getItem(ROLE_STORAGE_KEYS[targetRole]);
  if (roleJson) {
    try {
      const parsed = JSON.parse(roleJson) as UserSession;
      if (isTokenUsable(parsed)) return parsed;
      localStorage.removeItem(ROLE_STORAGE_KEYS[targetRole]);
    } catch {
      localStorage.removeItem(ROLE_STORAGE_KEYS[targetRole]);
    }
  }
  // If on /admin and no admin session, allow super_owner session if present
  if (!preferredRole && targetRole === "admin") {
    const ownerJson = localStorage.getItem(ROLE_STORAGE_KEYS.super_owner);
    if (ownerJson) {
      try {
        const parsed = JSON.parse(ownerJson) as UserSession;
        if (isTokenUsable(parsed)) return parsed;
      } catch {
        // ignore
      }
    }
  }

  // Legacy flat-key fallback for backward compatibility
  const token = localStorage.getItem("accessToken");
  const refreshToken = localStorage.getItem("refreshToken") || "";
  const role = (localStorage.getItem("userRole") as any) || "customer";
  const userId = localStorage.getItem("userId") || localStorage.getItem("customerId");
  const email = localStorage.getItem("userEmail") || "";
  const fullName = localStorage.getItem("fullName") || undefined;
  const phone = localStorage.getItem("userPhone") || undefined;
  const customerId = localStorage.getItem("customerId") || undefined;
  const isVerified = localStorage.getItem("isVerified") === "true";
  const otpExpiresAt = localStorage.getItem("otpExpiresAt") || undefined;
  const isReturningCustomer = localStorage.getItem("isReturningCustomer") === "true";

  if (!token || !userId) return null;
  if (preferredRole && role !== preferredRole) return null;
  if (targetRole === "super_owner" && role !== "super_owner") return null;
  if (targetRole === "admin" && role !== "admin" && role !== "super_owner") return null;

  const legacy: UserSession = { userId, email, role, accessToken: token, refreshToken, fullName, phone, customerId, isVerified, otpExpiresAt, isReturningCustomer };
  if (!isTokenUsable(legacy)) {
    clearStoredSession(role);
    return null;
  }
  return legacy;
}

export function setStoredSession(session: UserSession): void {
  if (typeof window === "undefined") return;
  localStorage.setItem(ROLE_STORAGE_KEYS[session.role], JSON.stringify(session));
  localStorage.setItem("accessToken", session.accessToken);
  if (session.refreshToken) {
    localStorage.setItem("refreshToken", session.refreshToken);
  } else {
    localStorage.removeItem("refreshToken");
  }
  localStorage.setItem("userRole", session.role);
  localStorage.setItem("userId", session.userId);
  localStorage.setItem("userEmail", session.email);
  if (session.fullName) localStorage.setItem("fullName", session.fullName);
  else localStorage.removeItem("fullName");
  if (session.phone) localStorage.setItem("userPhone", session.phone);
  else localStorage.removeItem("userPhone");
  if (session.customerId) localStorage.setItem("customerId", session.customerId);
  else localStorage.removeItem("customerId");
  localStorage.setItem("isVerified", String(session.isVerified ?? false));
  if (session.otpExpiresAt) {
    localStorage.setItem("otpExpiresAt", session.otpExpiresAt);
  } else {
    localStorage.removeItem("otpExpiresAt");
  }
  localStorage.setItem("isReturningCustomer", String(session.isReturningCustomer ?? false));
}

export function clearStoredSession(role?: "customer" | "admin" | "super_owner"): void {
  if (typeof window === "undefined") return;
  if (role) {
    localStorage.removeItem(ROLE_STORAGE_KEYS[role]);
    if (localStorage.getItem("userRole") !== role) return;
  } else {
    localStorage.removeItem(ROLE_STORAGE_KEYS.customer);
    localStorage.removeItem(ROLE_STORAGE_KEYS.admin);
    localStorage.removeItem(ROLE_STORAGE_KEYS.super_owner);
  }
  localStorage.removeItem("accessToken");
  localStorage.removeItem("refreshToken");
  localStorage.removeItem("userRole");
  localStorage.removeItem("userId");
  localStorage.removeItem("userEmail");
  localStorage.removeItem("fullName");
  localStorage.removeItem("userPhone");
  localStorage.removeItem("customerId");
  localStorage.removeItem("isVerified");
  localStorage.removeItem("otpExpiresAt");
  localStorage.removeItem("isReturningCustomer");
}

export async function getValidAccessToken(): Promise<string | null> {
  const session = getStoredSession();
  if (!session?.accessToken) return null;

  const payload = parseJwtPayload(session.accessToken);
  if (!payload || typeof payload !== "object") {
    clearStoredSession();
    return null;
  }

  const now = Math.floor(Date.now() / 1000);

  // If token is expired or expires in < 30s
  if (payload.exp && payload.exp - now < 30) {
    if (session.refreshToken) {
      try {
        const res = await fetch(`${API_BASE}/auth/refresh`, {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ refresh_token: session.refreshToken }),
        });
        if (res.ok) {
          const data = await res.json();
          const updated: UserSession = {
            ...session,
            accessToken: data.access_token,
            refreshToken: data.refresh_token || session.refreshToken,
          };
          setStoredSession(updated);
          return data.access_token;
        } else {
          clearStoredSession();
          return null;
        }
      } catch {
        return null;
      }
    } else {
      // OTP-verified customer session has no refresh token
      // When expired, user must re-authenticate with OTP
      if (now >= payload.exp) {
        clearStoredSession();
        return null;
      }
    }
  }

  return session.accessToken;
}

let isRefreshing = false;
let refreshSubscribers: ((token: string) => void)[] = [];

function onRefreshed(token: string) {
  refreshSubscribers.map((cb) => cb(token));
  refreshSubscribers = [];
}

export async function fetchWithAuth(url: string, options: RequestInit = {}): Promise<Response> {
  const inferredRole = inferRoleFromApiUrl(url);
  const session = getStoredSession(inferredRole || undefined);
  const headers = new Headers(options.headers || {});

  if (session?.accessToken) {
    headers.set("Authorization", `Bearer ${session.accessToken}`);
  }

  const response = await fetch(`${API_BASE}${url}`, {
    ...options,
    headers,
  });

  // Handle Token Expiration and Rotation
  const activeRole = session?.role || inferSessionRoleFromPath();
  if (response.status === 401 && !session?.refreshToken) {
    clearStoredSession(activeRole);
    if (typeof window !== "undefined") {
      window.location.href = getLoginRouteForRole(activeRole);
    }
    return response;
  }
  if (response.status === 401 && session?.refreshToken) {
    if (!isRefreshing) {
      isRefreshing = true;
      try {
        const refreshRes = await fetch(`${API_BASE}/auth/refresh`, {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ refresh_token: session.refreshToken }),
        });

        if (refreshRes.ok) {
          const data = await refreshRes.json();
          setStoredSession({
            ...session,
            accessToken: data.access_token,
            refreshToken: data.refresh_token,
          });
          isRefreshing = false;
          onRefreshed(data.access_token);
        } else {
          isRefreshing = false;
          clearStoredSession(activeRole);
          if (typeof window !== "undefined") {
            window.location.href = getLoginRouteForRole(activeRole);
          }
          return response;
        }
      } catch (err) {
        isRefreshing = false;
        clearStoredSession(activeRole);
        if (typeof window !== "undefined") {
          window.location.href = getLoginRouteForRole(activeRole);
        }
        return response;
      }
    }

    // Retry with new token
    return new Promise((resolve) => {
      refreshSubscribers.push((newToken) => {
        headers.set("Authorization", `Bearer ${newToken}`);
        resolve(fetch(`${API_BASE}${url}`, { ...options, headers }));
      });
    });
  }

  return response;
}

// ----------------------------------------------------------------------------
// Typed API Services
// ----------------------------------------------------------------------------

export const api = {
  auth: {
    async developmentSession(): Promise<any | null> {
      let res: Response;
      try {
        res = await fetch(`${API_BASE}/auth/development-session`, {
          method: "POST",
          headers: { "Content-Type": "application/json" },
        });
      } catch {
        return null;
      }
      if (res.status === 404) return null;
      if (!res.ok) throw new Error("Development test session is unavailable.");
      return res.json();
    },

    async customerOnboard(data: { onboarding_mode?: "new" | "existing"; full_name?: string; phone?: string; email: string; submission_id?: string }) {
      let res: Response;
      try {
        res = await fetch(`${API_BASE}/auth/customer-session`, {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify(data),
        });
      } catch (err: any) {
        throw new Error(
          "Unable to connect to Real Estate Voice AI backend. Please ensure the backend server is running."
        );
      }
      if (!res.ok) {
        const err = await res.json().catch(() => ({ detail: "Customer onboarding failed" }));
        throw new Error(err.detail || "Customer onboarding failed");
      }
      return res.json();
    },

    async requestCustomerOtp(
      phone: string,
      channel: "email" | "sms" = "email",
      token?: string
    ): Promise<OtpDeliveryResponse> {
      const session = getStoredSession();
      const authToken = token || session?.accessToken;
      const headers: Record<string, string> = { "Content-Type": "application/json" };
      if (authToken) {
        headers["Authorization"] = `Bearer ${authToken}`;
      }
      let res: Response;
      try {
        res = await fetch(`${API_BASE}/auth/customer-otp-request`, {
          method: "POST",
          headers,
          body: JSON.stringify({ phone, channel }),
        });
      } catch (err: any) {
        throw new Error(
          "Unable to connect to Real Estate Voice AI backend. Please ensure the backend server is running."
        );
      }
      if (!res.ok) {
        const err = await res.json().catch(() => ({ detail: "Failed to request OTP" }));
        throw new Error(err.detail || "Failed to request OTP");
      }
      const result: unknown = await res.json();
      if (!isOtpDeliveryResponse(result)) {
        throw new Error(
          "OTP delivery status is unavailable. Restart the Development backend before retrying."
        );
      }
      return result;
    },

    async readDevelopmentOtp(token?: string): Promise<{ otp_code: string }> {
      const session = getStoredSession();
      const authToken = token || session?.accessToken;
      const headers: Record<string, string> = { "Content-Type": "application/json" };
      if (authToken) {
        headers["Authorization"] = `Bearer ${authToken}`;
      }
      let res: Response;
      try {
        res = await fetch(`${API_BASE}/auth/customer-otp-development-inbox`, {
          method: "POST",
          headers,
        });
      } catch {
        throw new Error(
          "Unable to connect to Real Estate Voice AI backend. Please ensure the backend server is running."
        );
      }
      if (!res.ok) {
        const err = await res.json().catch(() => ({ detail: "Development OTP inbox unavailable" }));
        throw new Error(err.detail || "Development OTP inbox unavailable");
      }
      return res.json();
    },

    async verifyCustomerOtp(data: { phone: string; otp_code: string; channel?: "email" | "sms" }, token?: string) {
      const session = getStoredSession();
      const authToken = token || session?.accessToken;
      const headers: Record<string, string> = { "Content-Type": "application/json" };
      if (authToken) {
        headers["Authorization"] = `Bearer ${authToken}`;
      }
      let res: Response;
      try {
        res = await fetch(`${API_BASE}/auth/customer-otp-verify`, {
          method: "POST",
          headers,
          body: JSON.stringify({
            phone: data.phone,
            otp_code: data.otp_code,
            channel: data.channel || "email",
          }),
        });
      } catch (err: any) {
        throw new Error(
          "Unable to connect to Real Estate Voice AI backend. Please ensure the backend server is running."
        );
      }
      if (!res.ok) {
        const err = await res.json().catch(() => ({ detail: "Invalid or expired OTP" }));
        throw new Error(err.detail || "Invalid or expired OTP");
      }
      return res.json();
    },

    async registerSendOtp(data: { mode?: "new" | "existing"; full_name?: string; phone?: string; email: string }) {
      let res: Response;
      try {
        res = await fetch(`${API_BASE}/auth/customer-registration/send-otp`, {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify(data),
        });
      } catch {
        throw new Error(
          "Unable to connect to Real Estate Voice AI backend. Please ensure the backend server is running."
        );
      }
      if (!res.ok) {
        const err = await res.json().catch(() => ({ detail: "Failed to send OTP" }));
        throw new Error(err.detail || "Failed to send OTP");
      }
      return res.json();
    },

    async registerResendOtp(token?: string) {
      const session = getStoredSession();
      const authToken = token || session?.accessToken;
      const headers: Record<string, string> = { "Content-Type": "application/json" };
      if (authToken) {
        headers["Authorization"] = `Bearer ${authToken}`;
      }
      let res: Response;
      try {
        res = await fetch(`${API_BASE}/auth/customer-registration/resend-otp`, {
          method: "POST",
          headers,
        });
      } catch {
        throw new Error(
          "Unable to connect to Real Estate Voice AI backend. Please ensure the backend server is running."
        );
      }
      if (!res.ok) {
        const err = await res.json().catch(() => ({ detail: "Failed to resend OTP" }));
        throw new Error(err.detail || "Failed to resend OTP");
      }
      return res.json();
    },

    async registerVerifyOtp(otpCode: string, token?: string) {
      const session = getStoredSession();
      const authToken = token || session?.accessToken;
      const headers: Record<string, string> = { "Content-Type": "application/json" };
      if (authToken) {
        headers["Authorization"] = `Bearer ${authToken}`;
      }
      let res: Response;
      try {
        res = await fetch(`${API_BASE}/auth/customer-registration/verify-otp`, {
          method: "POST",
          headers,
          body: JSON.stringify({ otp_code: otpCode }),
        });
      } catch {
        throw new Error(
          "Unable to connect to Real Estate Voice AI backend. Please ensure the backend server is running."
        );
      }
      if (!res.ok) {
        const err = await res.json().catch(() => ({ detail: "Invalid or expired OTP" }));
        throw new Error(err.detail || "Invalid or expired OTP");
      }
      return res.json();
    },

    async register(data: { email: string; password: string; role?: string; full_name?: string; phone?: string }) {
      const res = await fetch(`${API_BASE}/auth/register`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(data),
      });
      if (!res.ok) {
        const err = await res.json().catch(() => ({ detail: "Registration failed" }));
        throw new Error(err.detail || "Registration failed");
      }
      return res.json();
    },

    async login(data: { email: string; password: string; is_admin_login?: boolean; expected_role?: "admin" | "super_owner" }) {
      let res: Response;
      try {
        res = await fetch(`${API_BASE}/auth/login`, {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify(data),
        });
      } catch {
        throw new Error("Unable to reach the authentication server. Please ensure the backend service is running and try again.");
      }
      if (!res.ok) {
        const err = await res.json().catch(() => ({ detail: "Login failed" }));
        throw new Error(err.detail || "Incorrect email or password");
      }
      return res.json();
    },

    async superOwnerOtpVerify(challengeId: string, otpCode: string) {
      let res: Response;
      try {
        res = await fetch(`${API_BASE}/auth/super-owner-otp-verify`, {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ challenge_id: challengeId, otp_code: otpCode }),
        });
      } catch {
        throw new Error("Unable to reach the authentication server. Please try again.");
      }
      if (!res.ok) {
        const err = await res.json().catch(() => ({ detail: "Verification failed" }));
        throw new Error(err.detail || "Invalid or expired OTP");
      }
      return res.json();
    },

    async superOwnerOtpResend(challengeId: string) {
      let res: Response;
      try {
        res = await fetch(`${API_BASE}/auth/super-owner-otp-resend`, {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ challenge_id: challengeId }),
        });
      } catch {
        throw new Error("Unable to reach the authentication server. Please try again.");
      }
      if (!res.ok) {
        const err = await res.json().catch(() => ({ detail: "Resend failed" }));
        throw new Error(err.detail || "Failed to resend OTP");
      }
      return res.json();
    },

    async forgotPasswordRequest(email: string, expectedRole: "admin" | "super_owner") {
      let res: Response;
      try {
        res = await fetch(`${API_BASE}/auth/forgot-password/request`, {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ email, expected_role: expectedRole }),
        });
      } catch {
        throw new Error("Unable to reach the authentication server. Please try again.");
      }
      if (!res.ok) {
        const err = await res.json().catch(() => ({ detail: "Request failed" }));
        throw new Error(err.detail || "Failed to request password reset");
      }
      return res.json();
    },

    async forgotPasswordVerify(challengeId: string, otpCode: string, expectedRole: "admin" | "super_owner") {
      let res: Response;
      try {
        res = await fetch(`${API_BASE}/auth/forgot-password/verify`, {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ challenge_id: challengeId, otp_code: otpCode, expected_role: expectedRole }),
        });
      } catch {
        throw new Error("Unable to reach the authentication server. Please try again.");
      }
      if (!res.ok) {
        const err = await res.json().catch(() => ({ detail: "Invalid OTP" }));
        throw new Error(err.detail || "Invalid or expired OTP");
      }
      return res.json();
    },

    async forgotPasswordReset(resetToken: string, newPassword: string, confirmPassword: string, expectedRole: "admin" | "super_owner") {
      let res: Response;
      try {
        res = await fetch(`${API_BASE}/auth/forgot-password/reset`, {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ reset_token: resetToken, new_password: newPassword, confirm_password: confirmPassword, expected_role: expectedRole }),
        });
      } catch {
        throw new Error("Unable to reach the authentication server. Please try again.");
      }
      if (!res.ok) {
        const err = await res.json().catch(() => ({ detail: "Reset failed" }));
        throw new Error(err.detail || "Password reset failed");
      }
      return res.json();
    },

    async logout(refreshToken?: string) {
      try {
        await fetchWithAuth("/auth/logout", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ refresh_token: refreshToken }),
        });
      } finally {
        clearStoredSession();
      }
    },

    async getMe() {
      const res = await fetchWithAuth("/auth/me");
      if (!res.ok) throw new Error("Failed to load user profile");
      return res.json();
    },
  },

  admin: {
    async getDashboardSummary(): Promise<AdminDashboardSummary> {
      const res = await fetchWithAuth("/admin/dashboard-summary");
      if (!res.ok) throw new Error("Failed to load Admin Dashboard summary");
      return res.json();
    },

    async getConversations(params?: { priority?: string; date_from?: string; date_to?: string; limit?: number; offset?: number }) {
      const q = new URLSearchParams();
      if (params?.priority) q.set("priority", params.priority);
      if (params?.date_from) q.set("date_from", params.date_from);
      if (params?.date_to) q.set("date_to", params.date_to);
      if (params?.limit) q.set("limit", String(params.limit));
      if (params?.offset) q.set("offset", String(params.offset));

      const res = await fetchWithAuth(`/admin/conversations?${q.toString()}`);
      if (!res.ok) throw new Error("Failed to load Conversation Priority Table");
      return res.json();
    },

    async getCustomers(params?: { search?: string; lead_priority?: string; limit?: number; offset?: number }) {
      const q = new URLSearchParams();
      if (params?.search) q.set("search", params.search);
      if (params?.lead_priority) q.set("lead_priority", params.lead_priority);
      if (params?.limit) q.set("limit", String(params.limit));
      if (params?.offset) q.set("offset", String(params.offset));

      const res = await fetchWithAuth(`/admin/customers?${q.toString()}`);
      if (!res.ok) throw new Error("Failed to load Total Customer Details Table");
      return res.json();
    },

    async getRegisteredCustomers(params?: { search?: string; status_filter?: string; limit?: number; offset?: number }): Promise<RegisteredCustomersResponse> {
      const q = new URLSearchParams();
      if (params?.search) q.set("search", params.search);
      if (params?.status_filter) q.set("status_filter", params.status_filter);
      if (params?.limit) q.set("limit", String(params.limit));
      if (params?.offset) q.set("offset", String(params.offset));

      const res = await fetchWithAuth(`/admin/customers/registered?${q.toString()}`);
      if (!res.ok) throw new Error("Failed to load All Registered Customers Table");
      return res.json();
    },

    async getPriorityRanking(params?: { search?: string; time_range?: string; priority_filter?: string; limit?: number; offset?: number }): Promise<CustomerPriorityRankingResponse> {
      const q = new URLSearchParams();
      if (params?.search) q.set("search", params.search);
      if (params?.time_range) q.set("time_range", params.time_range);
      if (params?.priority_filter) q.set("priority_filter", params.priority_filter);
      if (params?.limit) q.set("limit", String(params.limit));
      if (params?.offset) q.set("offset", String(params.offset));

      const res = await fetchWithAuth(`/admin/customers/priority-ranking?${q.toString()}`);
      if (!res.ok) throw new Error("Failed to load Customer Priority Ranking Table");
      return res.json();
    },

    async getCustomerDetails(customerId: string): Promise<CustomerDetailResponse> {
      const res = await fetchWithAuth(`/admin/customers/${encodeURIComponent(customerId)}/details`);
      if (!res.ok) throw new Error("Failed to load customer details");
      return res.json();
    },

    async getOffers() {
      const res = await fetchWithAuth("/admin/offers");
      if (!res.ok) throw new Error("Failed to load promotional offers");
      return res.json();
    },

    async createOffer(payload: any) {
      const res = await fetchWithAuth("/admin/offers", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(payload),
      });
      if (!res.ok) throw new Error("Failed to create promotional offer");
      return res.json();
    },
  },

  customer: {
    async getPropertyImages(identifier: string) {
      const res = await fetch(`${API_BASE}/customer/properties/${encodeURIComponent(identifier)}/images`);
      if (!res.ok) throw new Error("Failed to load property images");
      return res.json();
    },

    async getPropertyOffers(identifier: string) {
      const res = await fetch(`${API_BASE}/customer/properties/${encodeURIComponent(identifier)}/offers`);
      if (!res.ok) return [];
      return res.json();
    },

    async listProperties(params?: { category?: string; city?: string; property_type?: string; limit?: number }) {
      const qs = new URLSearchParams();
      if (params?.category) qs.set("category", params.category);
      if (params?.city) qs.set("city", params.city);
      if (params?.property_type) qs.set("property_type", params.property_type);
      if (params?.limit) qs.set("limit", String(params.limit));
      const res = await fetch(`${API_BASE}/customer/properties?${qs.toString()}`);
      if (!res.ok) return { total_available_projects: 0, returned_count: 0, properties: [] };
      return res.json();
    },

    async getProfile() {
      const res = await fetchWithAuth("/customer/profile");
      if (!res.ok) throw new Error("Failed to load profile");
      return res.json();
    },

    async getLeads() {
      const res = await fetchWithAuth("/customer/leads");
      if (!res.ok) throw new Error("Failed to load leads");
      return res.json();
    },

    async getRequirements() {
      const res = await fetchWithAuth("/customer/requirements");
      if (!res.ok) throw new Error("Failed to load requirements");
      return res.json();
    },

    async updateRequirements(data: any) {
      const res = await fetchWithAuth("/customer/requirements", {
        method: "PUT",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(data),
      });
      if (!res.ok) throw new Error("Failed to update requirements");
      return res.json();
    },

    async getSiteVisits() {
      const res = await fetchWithAuth("/customer/site-visits");
      if (!res.ok) throw new Error("Failed to load site visits");
      return res.json();
    },

    async getMyAppointments(): Promise<any[]> {
      const res = await fetchWithAuth("/customer/appointments");
      if (!res.ok) throw new Error("Failed to load my property visits");
      return res.json();
    },

    async downloadConversationPdfBlob(payload: {
      entries: any[];
      session_id?: string | null;
      started_at?: string | null;
      customer_name?: string | null;
      customer_phone?: string | null;
      customer_email?: string | null;
    }): Promise<Blob> {
      const res = await fetchWithAuth("/customer/pdf/conversation", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(payload),
      });
      if (!res.ok) {
        const err = await res.json().catch(() => ({ detail: "Failed to generate conversation PDF" }));
        throw new Error(err.detail || "Failed to generate conversation PDF");
      }
      return res.blob();
    },

    async downloadSiteVisitPdfBlob(booking: Record<string, any>): Promise<Blob> {
      const res = await fetchWithAuth("/customer/pdf/site-visit", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(booking),
      });
      if (!res.ok) {
        const err = await res.json().catch(() => ({ detail: "Failed to generate site visit PDF" }));
        throw new Error(err.detail || "Failed to generate site visit PDF");
      }
      return res.blob();
    },

    async downloadAppointmentPdfBlob(appointmentId: string): Promise<Blob> {
      const res = await fetchWithAuth(`/customer/appointments/${encodeURIComponent(appointmentId)}/pdf`);
      if (!res.ok) {
        const err = await res.json().catch(() => ({ detail: "Failed to generate appointment PDF" }));
        throw new Error(err.detail || "Failed to generate appointment PDF");
      }
      return res.blob();
    },
  },

  superOwner: {
    async getOverview(params?: { start_date?: string; end_date?: string }) {
      const q = new URLSearchParams();
      if (params?.start_date) q.set("start_date", params.start_date);
      if (params?.end_date) q.set("end_date", params.end_date);
      const res = await fetchWithAuth(`/super-owner/overview?${q.toString()}`);
      if (!res.ok) throw new Error("Failed to load Super Owner overview");
      return res.json();
    },

    async getCustomers(params?: { search?: string; start_date?: string; end_date?: string; sort_by?: string; sort_dir?: string; limit?: number; offset?: number }) {
      const q = new URLSearchParams();
      if (params?.search) q.set("search", params.search);
      if (params?.start_date) q.set("start_date", params.start_date);
      if (params?.end_date) q.set("end_date", params.end_date);
      if (params?.sort_by) q.set("sort_by", params.sort_by);
      if (params?.sort_dir) q.set("sort_dir", params.sort_dir);
      if (params?.limit) q.set("limit", String(params.limit));
      if (params?.offset !== undefined) q.set("offset", String(params.offset));
      const res = await fetchWithAuth(`/super-owner/customers?${q.toString()}`);
      if (!res.ok) throw new Error("Failed to load customers");
      return res.json();
    },

    async getCustomerDetail(customerId: string) {
      const res = await fetchWithAuth(`/super-owner/customers/${customerId}`);
      if (!res.ok) throw new Error("Failed to load customer details");
      return res.json();
    },

    async getConversations(params?: { customer_id?: string; search?: string; start_date?: string; end_date?: string; limit?: number; offset?: number }) {
      const q = new URLSearchParams();
      if (params?.customer_id) q.set("customer_id", params.customer_id);
      if (params?.search) q.set("search", params.search);
      if (params?.start_date) q.set("start_date", params.start_date);
      if (params?.end_date) q.set("end_date", params.end_date);
      if (params?.limit) q.set("limit", String(params.limit));
      if (params?.offset !== undefined) q.set("offset", String(params.offset));
      const res = await fetchWithAuth(`/super-owner/conversations?${q.toString()}`);
      if (!res.ok) throw new Error("Failed to load conversations");
      return res.json();
    },

    async auditPdfDownload(sessionId: string) {
      const res = await fetchWithAuth(`/super-owner/conversations/${sessionId}/audit-pdf`, { method: "POST" });
      if (!res.ok) throw new Error("Failed to audit PDF export");
      return res.json();
    },

    async getBookings(params?: { search?: string; status_filter?: string; start_date?: string; end_date?: string; limit?: number; offset?: number }) {
      const q = new URLSearchParams();
      if (params?.search) q.set("search", params.search);
      if (params?.status_filter) q.set("status_filter", params.status_filter);
      if (params?.start_date) q.set("start_date", params.start_date);
      if (params?.end_date) q.set("end_date", params.end_date);
      if (params?.limit) q.set("limit", String(params.limit));
      if (params?.offset !== undefined) q.set("offset", String(params.offset));
      const res = await fetchWithAuth(`/super-owner/bookings?${q.toString()}`);
      if (!res.ok) throw new Error("Failed to load bookings");
      return res.json();
    },

    async getPropertiesAdvisors() {
      const res = await fetchWithAuth("/super-owner/properties-advisors");
      if (!res.ok) throw new Error("Failed to load properties and advisors");
      return res.json();
    },

    async getUsers() {
      const res = await fetchWithAuth("/super-owner/users");
      if (!res.ok) throw new Error("Failed to load user accounts");
      return res.json();
    },

    async createUser(data: { email: string; password: string; role: "admin" | "advisor"; reauth_password: string }) {
      const res = await fetchWithAuth("/super-owner/users", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(data),
      });
      if (!res.ok) {
        const err = await res.json().catch(() => ({ detail: "Failed to create user" }));
        throw new Error(err.detail || "Failed to create user");
      }
      return res.json();
    },

    async updateUserStatus(userId: string, isActive: boolean, reauthPassword: string) {
      const res = await fetchWithAuth(`/super-owner/users/${userId}/status`, {
        method: "PATCH",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ is_active: isActive, reauth_password: reauthPassword }),
      });
      if (!res.ok) {
        const err = await res.json().catch(() => ({ detail: "Failed to update user status" }));
        throw new Error(err.detail || "Failed to update user status");
      }
      return res.json();
    },

    async triggerUserRecovery(userId: string, reauthPassword: string) {
      const res = await fetchWithAuth(`/super-owner/users/${userId}/trigger-recovery`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ reauth_password: reauthPassword }),
      });
      if (!res.ok) {
        const err = await res.json().catch(() => ({ detail: "Failed to trigger recovery" }));
        throw new Error(err.detail || "Failed to trigger recovery");
      }
      return res.json();
    },

    async getUsage() {
      const res = await fetchWithAuth("/super-owner/usage");
      if (!res.ok) throw new Error("Failed to load usage metrics");
      return res.json();
    },

    async getTranscript(sessionId: string) {
      const res = await fetchWithAuth(`/super-owner/conversations/${sessionId}/transcript`);
      if (!res.ok) {
        const err = await res.json().catch(() => ({ detail: "Failed to access transcript" }));
        throw new Error(err.detail || "Forbidden or transcript not found");
      }
      return res.json();
    },

    async getAudio(sessionId: string) {
      const res = await fetchWithAuth(`/super-owner/conversations/${sessionId}/audio`);
      if (!res.ok) {
        const err = await res.json().catch(() => ({ detail: "Failed to access audio" }));
        throw new Error(err.detail || "Forbidden or audio not found");
      }
      return res.json();
    },

    async getAuditLogs(params?: { action?: string; user_id?: string; resource_type?: string; limit?: number; offset?: number }) {
      const q = new URLSearchParams();
      if (params?.action) q.set("action", params.action);
      if (params?.user_id) q.set("user_id", params.user_id);
      if (params?.resource_type) q.set("resource_type", params.resource_type);
      if (params?.limit) q.set("limit", String(params.limit));
      if (params?.offset) q.set("offset", String(params.offset));

      const res = await fetchWithAuth(`/super-owner/audit-logs?${q.toString()}`);
      if (!res.ok) throw new Error("Failed to load audit logs");
      return res.json();
    },

    async previewIngestion(file: File) {
      const formData = new FormData();
      formData.append("file", file);

      const res = await fetchWithAuth("/ingestion/preview", {
        method: "POST",
        body: formData,
      });
      if (!res.ok) {
        const err = await res.json().catch(() => ({ detail: "Ingestion preview failed" }));
        throw new Error(err.detail || "Ingestion preview failed");
      }
      return res.json();
    },

    async executeIngestion(file: File, mappings: Record<string, string>, conflictStrategy: string = "new_version") {
      const formData = new FormData();
      formData.append("file", file);
      formData.append("mappings_json", JSON.stringify(mappings));
      formData.append("conflict_strategy", conflictStrategy);

      const res = await fetchWithAuth("/ingestion/execute", {
        method: "POST",
        body: formData,
      });
      if (!res.ok) {
        const err = await res.json().catch(() => ({ detail: "Ingestion execution failed" }));
        throw new Error(err.detail || "Ingestion execution failed");
      }
      return res.json();
    },

    async rollbackIngestion(batchId: string) {
      const res = await fetchWithAuth(`/ingestion/rollback/${batchId}`, {
        method: "POST",
      });
      if (!res.ok) {
        const err = await res.json().catch(() => ({ detail: "Rollback failed" }));
        throw new Error(err.detail || "Rollback failed");
      }
      return res.json();
    },

    async getBatches() {
      const res = await fetchWithAuth("/ingestion/batches");
      if (!res.ok) throw new Error("Failed to load ingestion batches");
      return res.json();
    },
  },

  datasets: {
    async inspect(file: File): Promise<DatasetInspectionResponse> {
      const formData = new FormData();
      formData.append("file", file);
      const res = await fetchWithAuth("/datasets/inspect", {
        method: "POST",
        body: formData,
      });
      if (!res.ok) {
        const err = await res.json().catch(() => ({ detail: "File inspection failed" }));
        throw new Error(err.detail || "File inspection failed");
      }
      return res.json();
    },

    async upload(file: File, datasetName?: string, companyId?: string): Promise<DatasetDetailResponse> {
      const formData = new FormData();
      formData.append("file", file);
      if (datasetName) formData.append("dataset_name", datasetName);
      if (companyId) formData.append("company_id", companyId);

      const res = await fetchWithAuth("/datasets/upload", {
        method: "POST",
        body: formData,
      });
      if (!res.ok) {
        const err = await res.json().catch(() => ({ detail: "Upload failed" }));
        throw new Error(err.detail || "Upload failed");
      }
      return res.json();
    },

    async approve(datasetId: string, payload: DatasetApprovalPayload, companyId?: string): Promise<DatasetDetailResponse> {
      const q = companyId ? `?company_id=${companyId}` : "";
      const res = await fetchWithAuth(`/datasets/${datasetId}/approve${q}`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(payload),
      });
      if (!res.ok) {
        const err = await res.json().catch(() => ({ detail: "Approval failed" }));
        throw new Error(err.detail || "Approval failed");
      }
      return res.json();
    },

    async activate(datasetId: string, companyId?: string): Promise<DatasetSummaryItem> {
      const q = companyId ? `?company_id=${companyId}` : "";
      const res = await fetchWithAuth(`/datasets/${datasetId}/activate${q}`, {
        method: "POST",
      });
      if (!res.ok) {
        const err = await res.json().catch(() => ({ detail: "Activation failed" }));
        throw new Error(err.detail || "Activation failed");
      }
      return res.json();
    },

    async list(companyId?: string): Promise<DatasetSummaryItem[]> {
      const q = companyId ? `?company_id=${companyId}` : "";
      const res = await fetchWithAuth(`/datasets${q}`);
      if (!res.ok) {
        const err = await res.json().catch(() => ({ detail: "Failed to list datasets" }));
        throw new Error(err.detail || "Failed to list datasets");
      }
      return res.json();
    },

    async getActive(companyId?: string): Promise<DatasetDetailResponse | null> {
      const q = companyId ? `?company_id=${companyId}` : "";
      const res = await fetchWithAuth(`/datasets/active${q}`);
      if (!res.ok) {
        if (res.status === 404) return null;
        const err = await res.json().catch(() => ({ detail: "Failed to get active dataset" }));
        throw new Error(err.detail || "Failed to get active dataset");
      }
      return res.json();
    },

    async getById(datasetId: string, companyId?: string): Promise<DatasetDetailResponse> {
      const q = companyId ? `?company_id=${companyId}` : "";
      const res = await fetchWithAuth(`/datasets/${datasetId}${q}`);
      if (!res.ok) {
        const err = await res.json().catch(() => ({ detail: "Failed to get dataset" }));
        throw new Error(err.detail || "Failed to get dataset");
      }
      return res.json();
    },

    async rollback(datasetId: string, companyId?: string): Promise<any> {
      const q = companyId ? `?company_id=${companyId}` : "";
      const res = await fetchWithAuth(`/datasets/${datasetId}/rollback${q}`, {
        method: "POST",
      });
      if (!res.ok) {
        const err = await res.json().catch(() => ({ detail: "Rollback failed" }));
        throw new Error(err.detail || "Rollback failed");
      }
      return res.json();
    },

    async previewQuery(payload: {
      query_text?: string;
      filters?: Record<string, any>;
      dataset_id?: string;
      limit?: number;
    }, companyId?: string): Promise<DatasetPreviewQueryResponse> {
      const q = companyId ? `?company_id=${companyId}` : "";
      const res = await fetchWithAuth(`/datasets/preview-query${q}`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(payload),
      });
      if (!res.ok) {
        const err = await res.json().catch(() => ({ detail: "Preview query failed" }));
        throw new Error(err.detail || "Preview query failed");
      }
      return res.json();
    },

    async listCompanies(): Promise<{ id: string; name: string; slug: string }[]> {
      const res = await fetchWithAuth("/datasets/companies");
      if (!res.ok) {
        return [];
      }
      return res.json();
    },
  },

  appointments: {
    async list(params?: {
      status?: string;
      date_from?: string;
      date_to?: string;
      city?: string;
      search?: string;
      limit?: number;
      offset?: number;
    }): Promise<{
      total: number;
      items: any[];
      active_confirmed_count: number;
      rescheduled_count: number;
      cancelled_count: number;
    }> {
      const q = new URLSearchParams();
      if (params?.status) q.append("status", params.status);
      if (params?.date_from) q.append("date_from", params.date_from);
      if (params?.date_to) q.append("date_to", params.date_to);
      if (params?.city) q.append("city", params.city);
      if (params?.search) q.append("search", params.search);
      if (params?.limit) q.append("limit", params.limit.toString());
      if (params?.offset) q.append("offset", params.offset.toString());
      const res = await fetchWithAuth(`/appointments?${q.toString()}`);
      if (!res.ok) throw new Error("Failed to load appointments");
      return res.json();
    },

    async getSlots(projectIdentifier: string, targetDate: string): Promise<{
      project_id: string;
      property_name: string;
      visit_date: string;
      all_slots: string[];
      available_slots: string[];
      booked_slots: string[];
      total_available: number;
    }> {
      const q = new URLSearchParams({
        project_identifier: projectIdentifier,
        target_date: targetDate,
      });
      const res = await fetchWithAuth(`/appointments/slots?${q.toString()}`);
      if (!res.ok) throw new Error("Failed to load slots");
      return res.json();
    },

    async getReminders(deliveryStatus?: string): Promise<any[]> {
      const q = new URLSearchParams();
      if (deliveryStatus) q.append("delivery_status", deliveryStatus);
      const res = await fetchWithAuth(`/appointments/reminders?${q.toString()}`);
      if (!res.ok) throw new Error("Failed to load reminders");
      return res.json();
    },

    async dispatchReminders(): Promise<any> {
      const res = await fetchWithAuth(`/appointments/reminders/dispatch`, { method: "POST" });
      if (!res.ok) throw new Error("Failed to dispatch reminders");
      return res.json();
    },

    async create(data: {
      customer_name: string;
      contact_number?: string;
      project_id?: string;
      property_name: string;
      city?: string;
      visit_date: string;
      visit_time: string;
      appointment_type?: string;
      customer_notes?: string;
      assigned_agent?: string;
    }): Promise<any> {
      const res = await fetchWithAuth(`/appointments`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(data),
      });
      if (!res.ok) {
        const err = await res.json().catch(() => ({ detail: "Failed to create appointment" }));
        throw new Error(err.detail || "Failed to create appointment");
      }
      return res.json();
    },

    async reschedule(
      id: string,
      data: { new_visit_date: string; new_visit_time: string; reschedule_reason?: string }
    ): Promise<any> {
      const res = await fetchWithAuth(`/appointments/${id}/reschedule`, {
        method: "PUT",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(data),
      });
      if (!res.ok) {
        const err = await res.json().catch(() => ({ detail: "Failed to reschedule" }));
        throw new Error(err.detail || "Failed to reschedule");
      }
      return res.json();
    },

    async cancel(id: string, reason?: string): Promise<any> {
      const q = reason ? `?reason=${encodeURIComponent(reason)}` : "";
      const res = await fetchWithAuth(`/appointments/${id}${q}`, {
        method: "DELETE",
      });
      if (!res.ok) throw new Error("Failed to cancel appointment");
      return res.json();
    },

    async updateStatus(id: string, booking_status: string): Promise<any> {
      const res = await fetchWithAuth(`/appointments/${id}/status`, {
        method: "PATCH",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ booking_status }),
      });
      if (!res.ok) {
        const err = await res.json().catch(() => ({ detail: "Failed to update appointment status" }));
        throw new Error(err.detail || "Failed to update appointment status");
      }
      return res.json();
    },
  },
};

export async function createLocalTestSession(): Promise<{
  session_id: string;
  token: string;
  mode: string;
  dataset_name: string;
  expires_in_seconds: number;
  driver_mode?: "MOCK" | "LIVE";
  driver_message?: string;
  model_id?: string;
  aws_region?: string;
}> {
  const res = await fetch(`${API_BASE}/voice/local-test-session`, {
    method: "POST",
    headers: {
      "Content-Type": "application/json",
    },
  });
  if (!res.ok) {
    const errorData = await res.json().catch(() => ({}));
    throw new Error(errorData.detail || `Server returned HTTP ${res.status}`);
  }
  return res.json();
}
