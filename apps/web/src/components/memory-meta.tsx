"use client";

import { StatusBadge } from "@/components/ui";
import type { Memory } from "@/lib/types";

export type Kind = Memory["kind"];

export const KIND_LABEL: Record<Kind, string> = {
  fact: "Fato",
  decision: "Decisão",
  preference: "Preferência",
  lesson: "Lição",
  person: "Pessoa",
  commitment: "Compromisso",
};

export const ORIGIN_LABEL: Record<string, string> = { user: "você", assistant: "assistente", mcp: "Grok Bot (MCP)", rules: "regras", llm: "IA" };

export function MemoryStatus({ m }: { m: Pick<Memory, "status"> }) {
  const map = {
    confirmed: ["ok", "Confirmada"],
    inferred: ["pending", "Hipótese"],
    rejected: ["error", "Rejeitada"],
    superseded: ["disabled", "Substituída"],
  } as const;
  const [status, label] = map[m.status];
  return <StatusBadge status={status} label={label} />;
}
