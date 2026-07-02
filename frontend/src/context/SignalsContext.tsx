import { createContext, useContext, type ReactNode } from "react";
import { useSignals } from "../hooks/useSignals";
import type { Signal } from "../api/signals";

interface SignalsContextValue {
  signals: Signal[];
  connected: boolean;
}

const SignalsContext = createContext<SignalsContextValue | null>(null);

export function SignalsProvider({ children }: { children: ReactNode }) {
  const value = useSignals();
  return (
    <SignalsContext.Provider value={value}>{children}</SignalsContext.Provider>
  );
}

export function useSignalsContext(): SignalsContextValue {
  const ctx = useContext(SignalsContext);
  if (!ctx) {
    throw new Error("useSignalsContext must be used within SignalsProvider");
  }
  return ctx;
}
