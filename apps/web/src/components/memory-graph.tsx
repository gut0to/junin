"use client";

import { useQuery } from "@tanstack/react-query";
import { useRouter } from "next/navigation";
import { useMemo } from "react";

import { KIND_LABEL, type Kind } from "@/components/memory-meta";
import { Empty, ErrorState, Loading } from "@/components/ui";
import { api } from "@/lib/api";
import type { MemoryGraph } from "@/lib/types";

const W = 640;
const H = 420;
const KIND_COLOR: Record<Kind, string> = {
  fact: "#2563eb",
  decision: "#7c3aed",
  preference: "#0d9488",
  lesson: "#d97706",
  person: "#db2777",
  commitment: "#16a34a",
};
const EDGE_LABEL: Record<string, string> = { supports: "apoia", contradicts: "contradiz", depends_on: "depende de", related_to: "relacionada", wikilink: "cita" };

type Node = { id: string; title: string; kind: Kind; status: string; x: number; y: number };

/** Deterministic force layout (Fruchterman–Reingold, fixed seed): same graph, same picture. */
function layout(nodes: MemoryGraph["nodes"], edges: MemoryGraph["edges"]): Node[] {
  const n = nodes.length;
  const pos: Node[] = nodes.map((raw, i) => {
    const a = (2 * Math.PI * i) / Math.max(1, n);
    return { id: String(raw.id), title: String(raw.title), kind: raw.kind as Kind, status: String(raw.status), x: W / 2 + Math.cos(a) * W * 0.35, y: H / 2 + Math.sin(a) * H * 0.35 };
  });
  if (n < 2) return pos.map((p) => ({ ...p, x: W / 2, y: H / 2 }));
  const index = new Map(pos.map((p, i) => [p.id, i]));
  const k = Math.sqrt((W * H) / n) * 0.6;
  let temp = W / 8;
  for (let it = 0; it < 150; it += 1) {
    const disp = pos.map(() => ({ x: 0, y: 0 }));
    for (let i = 0; i < n; i += 1) {
      for (let j = i + 1; j < n; j += 1) {
        const a = pos[i]!;
        const b = pos[j]!;
        const dx = a.x - b.x || 0.01;
        const dy = a.y - b.y || 0.01;
        const d = Math.max(0.01, Math.hypot(dx, dy));
        const f = (k * k) / d;
        disp[i]!.x += (dx / d) * f;
        disp[i]!.y += (dy / d) * f;
        disp[j]!.x -= (dx / d) * f;
        disp[j]!.y -= (dy / d) * f;
      }
    }
    for (const e of edges) {
      const i = index.get(String(e.source));
      const j = index.get(String(e.target));
      if (i === undefined || j === undefined) continue;
      const a = pos[i]!;
      const b = pos[j]!;
      const dx = a.x - b.x;
      const dy = a.y - b.y;
      const d = Math.max(0.01, Math.hypot(dx, dy));
      const f = (d * d) / k;
      disp[i]!.x -= (dx / d) * f;
      disp[i]!.y -= (dy / d) * f;
      disp[j]!.x += (dx / d) * f;
      disp[j]!.y += (dy / d) * f;
    }
    pos.forEach((p, i) => {
      const d = Math.max(0.01, Math.hypot(disp[i]!.x, disp[i]!.y));
      p.x = Math.min(W - 40, Math.max(40, p.x + (disp[i]!.x / d) * Math.min(d, temp)));
      p.y = Math.min(H - 30, Math.max(30, p.y + (disp[i]!.y / d) * Math.min(d, temp)));
    });
    temp *= 0.97;
  }
  return pos;
}

export function MemoryGraphView({ center }: { center?: string }) {
  const router = useRouter();
  const q = useQuery({ queryKey: ["memory", "graph", center ?? null], queryFn: () => api.get<MemoryGraph>("/memory/graph", center ? { center, depth: 2 } : undefined) });
  const nodes = useMemo(() => (q.data ? layout(q.data.nodes, q.data.edges) : []), [q.data]);
  if (q.isPending) return <Loading />;
  if (q.isError) return <ErrorState error={q.error} onRetry={() => void q.refetch()} />;
  if (!nodes.length) return <Empty title="Grafo vazio">As memórias aparecem aqui ligadas por relações e [[links]].</Empty>;
  const byId = new Map(nodes.map((p) => [p.id, p]));
  const linked = q.data.edges.length;
  return (
    <figure className="card overflow-hidden p-2">
      <svg viewBox={`0 0 ${W} ${H}`} className="h-auto w-full" role="img" aria-label={`Grafo com ${nodes.length} memórias e ${linked} ligações`}>
        {q.data.edges.map((e, i) => {
          const a = byId.get(String(e.source));
          const b = byId.get(String(e.target));
          if (!a || !b) return null;
          return (
            <line
              key={i}
              x1={a.x}
              y1={a.y}
              x2={b.x}
              y2={b.y}
              stroke={e.type === "contradicts" ? "#dc2626" : "currentColor"}
              strokeOpacity={0.35}
              strokeDasharray={e.type === "wikilink" ? "4 3" : undefined}
              strokeWidth={1.5}
            >
              <title>{EDGE_LABEL[String(e.type)] ?? String(e.type)}</title>
            </line>
          );
        })}
        {nodes.map((p) => (
          <g
            key={p.id}
            role="link"
            tabIndex={0}
            aria-label={`${p.title} (${KIND_LABEL[p.kind]}${p.status === "inferred" ? ", hipótese" : ""})`}
            className="cursor-pointer focus:outline-none"
            onClick={() => router.push(`/memory/${p.id}`)}
            onKeyDown={(ev) => {
              if (ev.key === "Enter" || ev.key === " ") router.push(`/memory/${p.id}`);
            }}
          >
            <circle cx={p.x} cy={p.y} r={p.id === center ? 10 : 7} fill={KIND_COLOR[p.kind]} fillOpacity={p.status === "inferred" ? 0.35 : 0.9} stroke={KIND_COLOR[p.kind]} strokeWidth={2} />
            <text x={p.x} y={p.y + 20} textAnchor="middle" fontSize={11} fill="currentColor">
              {p.title.length > 22 ? `${p.title.slice(0, 21)}…` : p.title}
            </text>
          </g>
        ))}
      </svg>
      <figcaption className="muted mt-1 flex flex-wrap gap-x-3 gap-y-1 px-1 text-xs">
        {Object.entries(KIND_LABEL).map(([k, l]) => (
          <span key={k} className="inline-flex items-center gap-1">
            <span aria-hidden className="inline-block h-2.5 w-2.5 rounded-full" style={{ background: KIND_COLOR[k as Kind] }} />
            {l}
          </span>
        ))}
        <span>Círculo claro = hipótese · tracejado = [[link]] no texto{q.data.truncated ? " · grafo limitado a 100 memórias" : ""}</span>
      </figcaption>
    </figure>
  );
}
