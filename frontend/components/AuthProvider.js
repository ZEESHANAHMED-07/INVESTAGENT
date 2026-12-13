"use client";

import { createContext, useContext, useEffect, useState } from "react";
import { getPreferences } from "@/lib/api";

const STORAGE_KEY = "investagent_api_key";

const AuthContext = createContext(null);

export function AuthProvider({ children }) {
  const [apiKey, setApiKey] = useState("");
  const [ready, setReady] = useState(false);

  useEffect(() => {
    try {
      const saved = window.sessionStorage.getItem(STORAGE_KEY) || "";
      setApiKey(saved);
    } catch {
      setApiKey("");
    } finally {
      setReady(true);
    }
  }, []);

  async function login(candidateKey) {
    const trimmed = (candidateKey || "").trim();
    if (!trimmed) {
      throw new Error("Please enter your API key.");
    }
    // Verify the key against an authenticated endpoint before storing it in sessionStorage.
    await getPreferences(trimmed);
    window.sessionStorage.setItem(STORAGE_KEY, trimmed);
    setApiKey(trimmed);
  }

  function logout() {
    try {
      window.sessionStorage.removeItem(STORAGE_KEY);
    } catch {
      // Ignore storage errors on logout
    }
    setApiKey("");
  }

  return (
    <AuthContext.Provider value={{ apiKey, ready, isAuthenticated: Boolean(apiKey), login, logout }}>
      {children}
    </AuthContext.Provider>
  );
}

export function useAuth() {
  const ctx = useContext(AuthContext);
  if (!ctx) {
    throw new Error("useAuth must be used inside AuthProvider");
  }
  return ctx;
}
