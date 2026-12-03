"use client";

import { useQuery, useQueryClient } from "@tanstack/react-query";
import { useRouter } from "next/navigation";
import { createContext, type ReactNode, useContext, useEffect } from "react";

import { ApiError, api, setCsrfToken } from "./api";
import { DEFAULT_TZ } from "./time";
import type { Me } from "./types";

export const ME_KEY = ["auth", "me"] as const;

export function useMeQuery() {
  const q = useQuery({
    queryKey: ME_KEY,
    queryFn: () => api.get<Me>("/auth/me"),
    retry: (count, err) => !(err instanceof ApiError && err.status < 500) && count < 2,
    staleTime: 60_000,
  });
  useEffect(() => {
    if (q.data) setCsrfToken(q.data.csrf_token);
  }, [q.data]);
  return q;
}

const MeCtx = createContext<Me | null>(null);

export function MeProvider({ me, children }: { me: Me; children: ReactNode }) {
  return <MeCtx.Provider value={me}>{children}</MeCtx.Provider>;
}

export function useMe(): Me {
  const me = useContext(MeCtx);
  if (!me) throw new Error("useMe fora de uma sessão autenticada");
  return me;
}

export function useTz(): string {
  const me = useContext(MeCtx);
  return me?.timezone ?? DEFAULT_TZ;
}

export function useLogout() {
  const qc = useQueryClient();
  const router = useRouter();
  return async () => {
    try {
      await api.post("/auth/logout");
    } finally {
      setCsrfToken(null);
      qc.clear();
      router.replace("/login");
    }
  };
}
