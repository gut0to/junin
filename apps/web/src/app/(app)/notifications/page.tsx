"use client";

import { useInfiniteQuery, useMutation, useQueryClient } from "@tanstack/react-query";
import Link from "next/link";
import { useState } from "react";

import { useToast } from "@/components/toast";
import { Empty, ErrorState, LoadMore, Loading, PageHeader, StatusBadge, Tabs } from "@/components/ui";
import { api, errorMessage } from "@/lib/api";
import { useTz } from "@/lib/auth";
import { formatDateTime } from "@/lib/time";
import type { NotificationPage } from "@/lib/types";

const CHANNEL: Record<string, string> = { in_app: "App", web_push: "Push", grok: "Grok" };
const DELIVERY: Record<string, string> = { accepted: "Aceita pelo serviço", pending: "Pendente", failed: "Falhou", dead: "Desistiu", skipped: "Não enviada" };

export default function NotificationsPage() {
  const tz = useTz();
  const toast = useToast();
  const qc = useQueryClient();
  const [unreadOnly, setUnreadOnly] = useState<"all" | "unread">("all");
  const q = useInfiniteQuery({
    queryKey: ["notifications", unreadOnly],
    queryFn: ({ pageParam }) => api.get<NotificationPage>("/notifications", { unread_only: unreadOnly === "unread", cursor: pageParam, limit: 30 }),
    refetchInterval: 15_000,
    initialPageParam: undefined as string | undefined,
    getNextPageParam: (last) => last.next_cursor ?? undefined,
  });
  const invalidate = () => {
    void qc.invalidateQueries({ queryKey: ["notifications"] });
    void qc.invalidateQueries({ queryKey: ["dashboard"] });
  };
  const read = useMutation({ mutationFn: (id: string) => api.post(`/notifications/${id}/read`), onSuccess: invalidate, onError: (err) => toast(errorMessage(err), "error") });
  const readAll = useMutation({ mutationFn: () => api.post("/notifications/read-all"), onSuccess: invalidate, onError: (err) => toast(errorMessage(err), "error") });

  const items = q.data?.pages.flatMap((p) => p.items) ?? [];
  const unread = q.data?.pages[0]?.unread ?? 0;
  return (
    <>
      <PageHeader
        title="Notificações"
        subtitle="Lembretes, resumos e alertas enviados. “Aceita” significa que o serviço recebeu, não que você viu."
        actions={
          <button type="button" className="btn btn-secondary" disabled={!unread || readAll.isPending} onClick={() => readAll.mutate()}>
            Marcar todas como lidas
          </button>
        }
      />
      <Tabs
        label="Filtro"
        value={unreadOnly}
        onChange={setUnreadOnly}
        options={[
          { value: "all", label: "Todas" },
          { value: "unread", label: "Não lidas", count: unread },
        ]}
      />
      {q.isPending ? (
        <Loading />
      ) : q.isError ? (
        <ErrorState error={q.error} onRetry={() => void q.refetch()} />
      ) : items.length ? (
        <>
          <ul className="space-y-2">
            {items.map((n) => (
              <li key={n.id} className="card p-4">
                <div className="flex items-start gap-3">
                  {n.read_at ? null : <span aria-label="Não lida" className="dot mt-2 text-[var(--color-accent)]" />}
                  <p className={`min-w-0 flex-1 ${n.read_at ? "font-medium" : "font-semibold"}`}>
                    {n.link ? (
                      <Link href={n.link} className="hover:underline" onClick={() => !n.read_at && read.mutate(n.id)}>
                        {n.title}
                      </Link>
                    ) : (
                      n.title
                    )}
                  </p>
                  <span className="due muted shrink-0 pt-0.5">{formatDateTime(n.created_at, tz)}</span>
                </div>
                <div className={n.read_at ? "" : "pl-5"}>
                  {n.body ? <p className="muted mt-1 line-clamp-3 text-sm">{n.body}</p> : null}
                  <div className="mt-2 flex flex-wrap items-center gap-x-3 gap-y-1">
                    {n.deliveries.map((d, i) => {
                      const ch = String(d.channel ?? "");
                      const st = String(d.status ?? "");
                      return (
                        <span key={i} className="muted">
                          <StatusBadge status={st} label={`${CHANNEL[ch] ?? ch} · ${(DELIVERY[st] ?? st).toLowerCase()}`} />
                        </span>
                      );
                    })}
                    <span className="ml-auto flex gap-1">
                      {n.link ? (
                        <Link href={n.link} className="btn btn-ghost px-3 text-sm" onClick={() => !n.read_at && read.mutate(n.id)}>
                          Abrir
                        </Link>
                      ) : null}
                      {!n.read_at ? (
                        <button type="button" className="btn btn-ghost px-3 text-sm" onClick={() => read.mutate(n.id)}>
                          Marcar lida
                        </button>
                      ) : null}
                    </span>
                  </div>
                </div>
              </li>
            ))}
          </ul>
          <LoadMore hasMore={Boolean(q.hasNextPage)} loading={q.isFetchingNextPage} onClick={() => void q.fetchNextPage()} />
        </>
      ) : (
        <Empty title="Nenhuma notificação" />
      )}
    </>
  );
}
