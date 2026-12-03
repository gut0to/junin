"use client";

import { useQuery } from "@tanstack/react-query";
import {
  Bell,
  Brain,
  Bot,
  CalendarDays,
  CheckSquare,
  FolderKanban,
  Home,
  Inbox,
  LogOut,
  Menu,
  Moon,
  NotebookPen,
  Plus,
  Search,
  Settings,
  Sun,
  Users,
  WifiOff,
} from "lucide-react";
import Link from "next/link";
import { usePathname, useRouter } from "next/navigation";
import { type ReactNode, useEffect, useState } from "react";

import { ApiError, api } from "@/lib/api";
import { MeProvider, useLogout, useMeQuery } from "@/lib/auth";
import type { Dashboard } from "@/lib/types";

import { QuickCapture } from "./quick-capture";
import { Dialog, ErrorState, Loading } from "./ui";

const NAV = [
  { href: "/", label: "Hoje", icon: Home },
  { href: "/inbox", label: "Inbox", icon: Inbox },
  { href: "/tasks", label: "Tarefas", icon: CheckSquare },
  { href: "/calendar", label: "Agenda", icon: CalendarDays },
  { href: "/notes", label: "Notas", icon: NotebookPen },
  { href: "/memory", label: "Memória", icon: Brain },
  { href: "/contacts", label: "Contatos", icon: Users },
  { href: "/projects", label: "Projetos", icon: FolderKanban },
  { href: "/search", label: "Busca", icon: Search },
  { href: "/assistant", label: "Assistente", icon: Bot },
  { href: "/notifications", label: "Notificações", icon: Bell },
  { href: "/settings", label: "Ajustes", icon: Settings },
] as const;

const MOBILE_MAIN = ["/", "/inbox", "/tasks", "/calendar"];

function isActive(pathname: string, href: string) {
  return href === "/" ? pathname === "/" : pathname === href || pathname.startsWith(`${href}/`);
}

function useOnline() {
  const [online, setOnline] = useState(true);
  useEffect(() => {
    const update = () => setOnline(navigator.onLine);
    update();
    window.addEventListener("online", update);
    window.addEventListener("offline", update);
    return () => {
      window.removeEventListener("online", update);
      window.removeEventListener("offline", update);
    };
  }, []);
  return online;
}

export function ThemeToggle() {
  const [dark, setDark] = useState(() => typeof document !== "undefined" && document.documentElement.classList.contains("dark"));
  return (
    <button
      type="button"
      className="flex h-9 w-full items-center gap-3 rounded-lg px-3 text-sm transition-colors hover:bg-[var(--raised)]"
      onClick={() => {
        const next = !dark;
        document.documentElement.classList.toggle("dark", next);
        localStorage.setItem("junin-theme", next ? "dark" : "light");
        setDark(next);
      }}
    >
      {dark ? <Sun aria-hidden className="muted h-[18px] w-[18px]" strokeWidth={1.5} /> : <Moon aria-hidden className="muted h-[18px] w-[18px]" strokeWidth={1.5} />}
      {dark ? "Tema claro" : "Tema escuro"}
    </button>
  );
}

export function AppShell({ children }: { children: ReactNode }) {
  const pathname = usePathname();
  const router = useRouter();
  const me = useMeQuery();
  const logout = useLogout();
  const online = useOnline();
  const [more, setMore] = useState(false);
  const [capture, setCapture] = useState(false);

  const unauthorized = me.error instanceof ApiError && me.error.status === 401;
  useEffect(() => {
    if (unauthorized) router.replace(`/login?next=${encodeURIComponent(pathname)}`);
    else if (me.data && !me.data.onboarded) router.replace("/onboarding");
  }, [unauthorized, me.data, pathname, router]);

  const counts = useQuery({
    queryKey: ["dashboard"],
    queryFn: () => api.get<Dashboard>("/dashboard"),
    enabled: Boolean(me.data?.onboarded),
    refetchInterval: 15_000,
  });

  if (me.isPending || unauthorized || (me.data && !me.data.onboarded)) {
    return (
      <main className="mx-auto max-w-md p-6">
        <Loading label="Abrindo o Junin…" />
      </main>
    );
  }
  if (me.isError) {
    return (
      <main className="mx-auto max-w-md p-6">
        <ErrorState error={me.error} onRetry={() => void me.refetch()} />
      </main>
    );
  }

  const unreadAlerts = counts.data?.unread_alerts ?? 0;
  const unreadNotifications = counts.data?.unread_notifications ?? 0;
  const badge = (href: string) => (href === "/inbox" ? unreadAlerts : href === "/notifications" ? unreadNotifications : 0);

  return (
    <MeProvider me={me.data}>
      <a href="#conteudo" className="sr-only focus:not-sr-only focus:absolute focus:left-2 focus:top-2 focus:z-50 focus:rounded focus:bg-white focus:p-2">
        Pular para o conteúdo
      </a>
      <div className="md:flex">
        <aside className="sticky top-0 hidden h-screen w-60 shrink-0 flex-col border-r border-[var(--border)] bg-[var(--card)] px-3 py-4 md:flex" aria-label="Menu lateral">
          <Link href="/" className="mb-5 flex items-center gap-2 px-3 text-[1.0625rem] font-semibold">
            <img src="/icons/icon.svg" alt="" width={22} height={22} /> Junin
          </Link>
          <button type="button" className="btn btn-primary mb-5 min-h-10 text-sm" onClick={() => setCapture(true)}>
            <Plus aria-hidden className="h-4 w-4" /> Captura rápida
          </button>
          <nav aria-label="Navegação principal" className="flex flex-1 flex-col gap-0.5 overflow-y-auto">
            {NAV.map(({ href, label, icon: Icon }) => (
              <Link
                key={href}
                href={href}
                aria-current={isActive(pathname, href) ? "page" : undefined}
                className={`flex h-9 items-center gap-3 rounded-lg px-3 text-sm transition-colors ${isActive(pathname, href) ? "bg-[var(--raised)] font-medium shadow-[inset_0_1px_0_rgb(255_255_255/0.06)]" : "muted hover:bg-[var(--raised)] hover:text-[var(--fg)]"}`}
              >
                <Icon aria-hidden className={`h-[18px] w-[18px] ${isActive(pathname, href) ? "text-[var(--color-accent)]" : ""}`} strokeWidth={1.5} />
                <span className="flex-1">{label}</span>
                {badge(href) ? <span className="count">{badge(href)}</span> : null}
              </Link>
            ))}
          </nav>
          <div className="mt-3 border-t border-[var(--border)] pt-3">
            <p className="muted mb-1 truncate px-3 text-xs">{me.data.display_name}</p>
            <ThemeToggle />
            <button type="button" className="flex h-9 w-full items-center gap-3 rounded-lg px-3 text-sm transition-colors hover:bg-[var(--raised)]" onClick={() => void logout()}>
              <LogOut aria-hidden className="muted h-[18px] w-[18px]" strokeWidth={1.5} /> Sair
            </button>
          </div>
        </aside>

        <div className="min-w-0 flex-1">
          {!online ? (
            <div role="status" className="flex items-center justify-center gap-2 bg-[var(--color-warn-soft)] px-3 py-2 text-sm font-medium text-[var(--color-warn)]">
              <WifiOff aria-hidden className="h-4 w-4" /> Você está offline. Os dados exibidos podem estar desatualizados e nada é salvo até a conexão voltar.
            </div>
          ) : null}
          <main id="conteudo" className="mx-auto w-full max-w-5xl px-4 pb-28 pt-6 md:px-10 md:pb-12 md:pt-10">
            {children}
          </main>
        </div>
      </div>

      <button
        type="button"
        aria-label="Captura rápida"
        onClick={() => setCapture(true)}
        className="btn btn-primary fixed bottom-20 right-4 z-30 h-14 w-14 rounded-full shadow-lg md:hidden"
        style={{ marginBottom: "env(safe-area-inset-bottom)" }}
      >
        <Plus aria-hidden className="h-6 w-6" />
      </button>

      <nav
        aria-label="Navegação inferior"
        className="fixed inset-x-0 bottom-0 z-30 grid grid-cols-5 border-t border-[var(--border)] bg-[var(--card)] md:hidden"
        style={{ paddingBottom: "env(safe-area-inset-bottom)" }}
      >
        {NAV.filter((n) => MOBILE_MAIN.includes(n.href)).map(({ href, label, icon: Icon }) => (
          <Link
            key={href}
            href={href}
            aria-current={isActive(pathname, href) ? "page" : undefined}
            className={`relative flex min-h-14 flex-col items-center justify-center gap-0.5 text-xs font-medium ${isActive(pathname, href) ? "text-[var(--color-brand)] dark:text-[var(--color-accent)]" : "muted"}`}
          >
            <Icon aria-hidden className="h-5 w-5" />
            {label}
            {badge(href) ? (
              <span className="absolute right-[22%] top-1.5 rounded-full bg-[var(--color-urgent)] px-1.5 text-[11px] font-medium leading-4 text-white dark:text-[#1f0f0e]" aria-label={`${badge(href)} não lidos`}>
                {badge(href)}
              </span>
            ) : null}
          </Link>
        ))}
        <button type="button" onClick={() => setMore(true)} className="muted flex min-h-14 flex-col items-center justify-center gap-0.5 text-xs font-medium" aria-haspopup="dialog">
          <Menu aria-hidden className="h-5 w-5" /> Mais
        </button>
      </nav>

      <Dialog open={more} title="Mais" onClose={() => setMore(false)}>
        <nav aria-label="Mais seções" className="grid grid-cols-1 gap-1">
          {NAV.filter((n) => !MOBILE_MAIN.includes(n.href)).map(({ href, label, icon: Icon }) => (
            <Link key={href} href={href} onClick={() => setMore(false)} className="flex min-h-12 items-center gap-3 rounded-lg px-3 font-medium hover:bg-black/5 dark:hover:bg-white/5">
              <Icon aria-hidden className="h-5 w-5" /> {label}
              {badge(href) ? <span className="count ml-auto">{badge(href)}</span> : null}
            </Link>
          ))}
          <ThemeToggle />
          <button type="button" className="btn btn-ghost w-full justify-start" onClick={() => void logout()}>
            <LogOut aria-hidden className="h-5 w-5" /> Sair
          </button>
        </nav>
      </Dialog>

      <QuickCapture open={capture} onClose={() => setCapture(false)} />
    </MeProvider>
  );
}
