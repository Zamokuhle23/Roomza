"use client";

import { useCallback, useEffect, useState } from "react";
import { ApiError, roomzaApi } from "@/lib/api";
import type { CustomerAuthResponse } from "@/types/roomza";

const STORAGE_KEY = "roomza_customer_auth";
const AUTH_EVENT = "roomza-customer-auth-changed";

export type StoredCustomerAuth = CustomerAuthResponse;

export function getStoredCustomerAuth(): StoredCustomerAuth | null {
  if (typeof window === "undefined") return null;
  try {
    const raw = window.localStorage.getItem(STORAGE_KEY);
    if (!raw) return null;
    const parsed = JSON.parse(raw) as Partial<StoredCustomerAuth>;
    if (!parsed?.access || !parsed?.refresh || !parsed?.customer) return null;
    return parsed as StoredCustomerAuth;
  } catch {
    return null;
  }
}

export function getCustomerAccessToken(): string {
  return getStoredCustomerAuth()?.access || "";
}

function writeAuth(auth: StoredCustomerAuth | null): void {
  if (typeof window === "undefined") return;
  if (auth) {
    window.localStorage.setItem(STORAGE_KEY, JSON.stringify(auth));
  } else {
    window.localStorage.removeItem(STORAGE_KEY);
  }
  window.dispatchEvent(new Event(AUTH_EVENT));
}

export function saveCustomerAuth(auth: StoredCustomerAuth): void {
  writeAuth(auth);
}

export function clearCustomerAuth(): void {
  writeAuth(null);
}

export function sanitizeNextPath(raw: string | null | undefined, fallback = "/"): string {
  const value = String(raw || "").trim();
  if (!value || !value.startsWith("/") || value.startsWith("//")) return fallback;
  return value;
}

async function validateStoredAuth(): Promise<StoredCustomerAuth | null> {
  const stored = getStoredCustomerAuth();
  if (!stored) return null;
  try {
    const customer = await roomzaApi.customerMe(stored.access);
    const updated = { ...stored, customer };
    writeAuth(updated);
    return updated;
  } catch (err) {
    if (!(err instanceof ApiError) || err.status !== 401) {
      return stored;
    }
    try {
      const refreshed = await roomzaApi.refreshToken(stored.refresh);
      const customer = await roomzaApi.customerMe(refreshed.access);
      const updated = {
        ...stored,
        access: refreshed.access,
        customer,
      };
      writeAuth(updated);
      return updated;
    } catch (refreshErr) {
      if (refreshErr instanceof ApiError && (refreshErr.status === 400 || refreshErr.status === 401)) {
        writeAuth(null);
        return null;
      }
      return stored;
    }
  }
}

export function useCustomerAuth() {
  const [auth, setAuth] = useState<StoredCustomerAuth | null>(null);
  const [loading, setLoading] = useState(true);

  useEffect(() => {
    let active = true;
    const sync = () => {
      if (active) setAuth(getStoredCustomerAuth());
    };
    const onStorage = (event: StorageEvent) => {
      if (event.key === STORAGE_KEY) sync();
    };
    window.addEventListener(AUTH_EVENT, sync);
    window.addEventListener("storage", onStorage);

    const stored = getStoredCustomerAuth();
    if (!stored) {
      setAuth(null);
      setLoading(false);
    } else {
      setAuth(stored);
      setLoading(true);
      validateStoredAuth().then((result) => {
        if (!active) return;
        setAuth(result);
        setLoading(false);
      });
    }

    return () => {
      active = false;
      window.removeEventListener(AUTH_EVENT, sync);
      window.removeEventListener("storage", onStorage);
    };
  }, []);

  const refreshProfile = useCallback(async () => {
    const result = await validateStoredAuth();
    setAuth(result);
    return result;
  }, []);

  const logout = useCallback(() => {
    clearCustomerAuth();
    setAuth(null);
  }, []);

  return {
    auth,
    customer: auth?.customer ?? null,
    accessToken: auth?.access || "",
    loading,
    refreshProfile,
    logout,
  };
}
