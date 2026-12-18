"use client";

import React, { createContext, useCallback, useContext, useEffect, useState } from "react";
import { usePathname, useRouter } from "next/navigation";
import {
  api,
  clearStoredSession,
  getStoredSession,
  inferSessionRoleFromPath,
  OtpDeliveryResponse,
  setStoredSession,
  UserSession,
} from "./api";

export interface LoginResult {
  session?: UserSession;
  otpRequired?: boolean;
  challengeId?: string;
  otpExpiresIn?: number;
}

interface AuthContextType {
  session: UserSession | null;
  isLoading: boolean;
  developmentAutoLogin: () => Promise<boolean>;
  login: (email: string, pass: string, isAdminLogin?: boolean, expectedRole?: "admin" | "super_owner") => Promise<UserSession & { otpRequired?: boolean; challengeId?: string; otpExpiresIn?: number }>;
  verifySuperOwnerOtp: (email: string, challengeId: string, otpCode: string) => Promise<UserSession>;
  customerOnboard: (fullName: string, phone: string, email: string, mode?: "new" | "existing", submissionId?: string) => Promise<UserSession>;
  registerSendOtp: (fullName: string, phone: string, email: string, mode?: "new" | "existing") => Promise<UserSession>;
  registerResendOtp: () => Promise<{ otp_expires_at: string; ttl_seconds: number; message: string }>;
  registerVerifyOtp: (otpCode: string) => Promise<UserSession>;
  requestOtp: (phone?: string, channel?: "email" | "sms", token?: string) => Promise<OtpDeliveryResponse>;
  readDevelopmentOtp: (token?: string) => Promise<string>;
  verifyOtp: (otpCode: string, phone?: string, channel?: "email" | "sms", token?: string) => Promise<UserSession>;
  register: (email: string, pass: string, role?: string, full_name?: string, phone?: string) => Promise<any>;
  logout: (targetRole?: "customer" | "admin" | "super_owner") => Promise<void>;
}

const AuthContext = createContext<AuthContextType | undefined>(undefined);

export function AuthProvider({ children }: { children: React.ReactNode }) {
  const [session, setSession] = useState<UserSession | null>(null);
  const [isLoading, setIsLoading] = useState(true);
  const router = useRouter();
  const pathname = usePathname();

  useEffect(() => {
    const inferredRole = inferSessionRoleFromPath(pathname || "/");
    const saved = getStoredSession(inferredRole);
    setSession(saved);
    setIsLoading(false);
  }, [pathname]);

  const developmentAutoLogin = useCallback(async (): Promise<boolean> => {
    const data = await api.auth.developmentSession();
    if (!data) return false;
    const developmentSession: UserSession = {
      userId: data.user_id,
      customerId: data.customer_id,
      email: data.email,
      fullName: data.full_name,
      role: "customer",
      accessToken: data.access_token,
      isVerified: data.is_verified === true,
    };
    setStoredSession(developmentSession);
    setSession(developmentSession);
    return true;
  }, []);

  const login = async (
    email: string,
    pass: string,
    isAdminLogin = false,
    expectedRole?: "admin" | "super_owner"
  ): Promise<UserSession & { otpRequired?: boolean; challengeId?: string; otpExpiresIn?: number }> => {
    const data = await api.auth.login({
      email,
      password: pass,
      is_admin_login: isAdminLogin,
      expected_role: expectedRole,
    });
    if (data.otp_required && data.challenge_id) {
      return {
        userId: data.user_id,
        email,
        role: data.role,
        accessToken: "",
        otpRequired: true,
        challengeId: data.challenge_id,
        otpExpiresIn: data.otp_expires_in || 300,
      };
    }
    const userSession: UserSession = {
      userId: data.user_id,
      email,
      role: data.role,
      accessToken: data.access_token,
      refreshToken: data.refresh_token,
    };
    setStoredSession(userSession);
    setSession(userSession);

    // Redirect to respective portal
    if (userSession.role === "customer") {
      router.push("/customer");
    } else if (userSession.role === "admin") {
      router.push("/admin");
    } else if (userSession.role === "super_owner") {
      router.push("/super-owner");
    }
    return userSession;
  };

  const verifySuperOwnerOtp = async (email: string, challengeId: string, otpCode: string): Promise<UserSession> => {
    const data = await api.auth.superOwnerOtpVerify(challengeId, otpCode);
    const userSession: UserSession = {
      userId: data.user_id,
      email,
      role: "super_owner",
      accessToken: data.access_token,
      refreshToken: data.refresh_token,
    };
    setStoredSession(userSession);
    setSession(userSession);
    router.push("/super-owner");
    return userSession;
  };

  const customerOnboard = async (fullName: string, phone: string, email: string, mode: "new" | "existing" = "new", submissionId?: string): Promise<UserSession> => {
    const data = await api.auth.customerOnboard({
      onboarding_mode: mode,
      full_name: mode === "new" ? fullName : undefined,
      phone: mode === "new" ? phone : undefined,
      email,
      submission_id: submissionId,
    });
    const userSession: UserSession = {
      userId: data.customer_id,
      customerId: data.customer_id,
      email: data.email || email,
      fullName: data.full_name,
      phone: data.phone,
      role: "customer",
      accessToken: data.access_token,
      isVerified: false,
    };
    setStoredSession(userSession);
    setSession(userSession);
    // Instruction 5: Do not redirect customers to the protected dashboard before successful verification
    return userSession;
  };

  const registerSendOtp = async (
    fullName: string,
    phone: string,
    email: string,
    mode: "new" | "existing" = "new"
  ): Promise<UserSession> => {
    const payload =
      mode === "existing"
        ? { mode: "existing" as const, email }
        : { mode: "new" as const, full_name: fullName, phone, email };
    const data = await api.auth.registerSendOtp(payload);
    const userSession: UserSession = {
      userId: data.customer_id,
      customerId: data.customer_id,
      email: data.email || email,
      fullName: mode === "new" ? fullName : undefined,
      phone: mode === "new" ? phone : undefined,
      role: "customer",
      accessToken: data.access_token,
      isVerified: false,
      otpExpiresAt: data.otp_expires_at,
      isReturningCustomer: Boolean(data.is_returning_customer),
    };
    setStoredSession(userSession);
    setSession(userSession);
    return userSession;
  };

  const registerResendOtp = async () => {
    const data = await api.auth.registerResendOtp(session?.accessToken);
    if (session) {
      const updated: UserSession = { ...session, otpExpiresAt: data.otp_expires_at };
      setStoredSession(updated);
      setSession(updated);
    }
    return data;
  };

  const registerVerifyOtp = async (otpCode: string): Promise<UserSession> => {
    const data = await api.auth.registerVerifyOtp(otpCode, session?.accessToken);
    const verifiedSession: UserSession = {
      userId: data.customer_id,
      customerId: data.customer_id,
      email: data.email || session?.email || "",
      fullName: data.full_name || session?.fullName || "",
      phone: data.phone || session?.phone || "",
      role: "customer",
      accessToken: data.access_token,
      isVerified: true,
      isReturningCustomer: Boolean(data.is_returning_customer),
    };
    setStoredSession(verifiedSession);
    setSession(verifiedSession);
    if (typeof window !== "undefined") {
      try {
        window.sessionStorage.setItem("bm_spotlight_pending", "1");
      } catch {
        // ignore storage errors
      }
    }
    return verifiedSession;
  };

  const requestOtp = async (
    phone?: string,
    channel: "email" | "sms" = "email",
    token?: string
  ): Promise<OtpDeliveryResponse> => {
    const targetPhone = phone || session?.phone || "";
    const activeToken = token || session?.accessToken || "";
    if (!targetPhone) {
      throw new Error("Phone number is required to request OTP.");
    }
    return await api.auth.requestCustomerOtp(targetPhone, channel, activeToken);
  };

  const readDevelopmentOtp = async (token?: string): Promise<string> => {
    const activeToken = token || session?.accessToken || "";
    const data = await api.auth.readDevelopmentOtp(activeToken);
    return data.otp_code;
  };

  const verifyOtp = async (
    otpCode: string,
    phone?: string,
    channel: "email" | "sms" = "email",
    token?: string
  ): Promise<UserSession> => {
    const targetPhone = phone || session?.phone || "";
    const activeToken = token || session?.accessToken || "";
    if (!targetPhone) {
      throw new Error("Phone number is required to verify OTP.");
    }
    const data = await api.auth.verifyCustomerOtp(
      { phone: targetPhone, otp_code: otpCode, channel },
      activeToken
    );

    // Instruction 4: Store the verified customer token correctly after successful OTP verification
    const verifiedSession: UserSession = {
      userId: data.customer_id,
      customerId: data.customer_id,
      email: data.email || session?.email || "",
      fullName: data.full_name || session?.fullName || "",
      phone: data.phone || targetPhone,
      role: "customer",
      accessToken: data.access_token,
      isVerified: true,
      refreshToken: session?.refreshToken,
    };
    setStoredSession(verifiedSession);
    setSession(verifiedSession);
    router.push("/customer");
    return verifiedSession;
  };

  const register = async (email: string, pass: string, role = "customer", full_name?: string, phone?: string) => {
    const res = await api.auth.register({ email, password: pass, role, full_name, phone });
    return res;
  };

  const logout = async (targetRole?: "customer" | "admin" | "super_owner") => {
    const roleToClear = targetRole || session?.role || inferSessionRoleFromPath(pathname || "/");
    const roleSession = getStoredSession(roleToClear);
    if (roleSession?.refreshToken) {
      await api.auth.logout(roleSession.refreshToken).catch(() => {});
    }
    clearStoredSession(roleToClear);
    setSession(null);
    const targetUrl =
      roleToClear === "super_owner"
        ? "/super-owner/login"
        : roleToClear === "admin"
        ? "/admin/login"
        : "/";
    window.location.replace(targetUrl);
  };

  return (
    <AuthContext.Provider
      value={{
        session,
        isLoading,
        developmentAutoLogin,
        login,
        verifySuperOwnerOtp,
        customerOnboard,
        registerSendOtp,
        registerResendOtp,
        registerVerifyOtp,
        requestOtp,
        readDevelopmentOtp,
        verifyOtp,
        register,
        logout,
      }}
    >
      {children}
    </AuthContext.Provider>
  );
}

export function useAuth() {
  const context = useContext(AuthContext);
  if (!context) {
    throw new Error("useAuth must be used within an AuthProvider");
  }
  return context;
}
