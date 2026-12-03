"use client";

import Link from "next/link";
import { Fragment, type ReactNode } from "react";

const WIKILINK = /\[\[([^[\]|#\n]{1,200})(?:[|#]([^[\]\n]*))?\]\]/g;
const BOLD = /\*\*([^*\n]+)\*\*/g;

/** Resolved [[wikilinks]] by lowercased title → memory id (null = not written yet). */
export type LinkIndex = Map<string, string | null>;

function inline(text: string, links: LinkIndex, keyPrefix: string): ReactNode[] {
  const out: ReactNode[] = [];
  let last = 0;
  let i = 0;
  for (const m of text.matchAll(WIKILINK)) {
    const start = m.index ?? 0;
    if (start > last) out.push(...bold(text.slice(last, start), `${keyPrefix}-t${i}`));
    const title = (m[1] ?? "").trim();
    const label = m[2]?.trim() || title;
    const id = links.get(title.toLowerCase());
    out.push(
      id ? (
        <Link key={`${keyPrefix}-l${i}`} href={`/memory/${id}`} className="font-medium text-[var(--color-brand)] underline decoration-dotted underline-offset-2 dark:text-[var(--color-accent)]">
          {label}
        </Link>
      ) : (
        <span key={`${keyPrefix}-l${i}`} className="muted underline decoration-dashed underline-offset-2" title="Memória ainda não escrita">
          {label}
        </span>
      ),
    );
    last = start + m[0].length;
    i += 1;
  }
  if (last < text.length) out.push(...bold(text.slice(last), `${keyPrefix}-end`));
  return out;
}

function bold(text: string, keyPrefix: string): ReactNode[] {
  const parts: ReactNode[] = [];
  let last = 0;
  let i = 0;
  for (const m of text.matchAll(BOLD)) {
    const start = m.index ?? 0;
    if (start > last) parts.push(<Fragment key={`${keyPrefix}-${i}a`}>{text.slice(last, start)}</Fragment>);
    parts.push(<strong key={`${keyPrefix}-${i}b`}>{m[1]}</strong>);
    last = start + m[0].length;
    i += 1;
  }
  if (last < text.length) parts.push(<Fragment key={`${keyPrefix}-rest`}>{text.slice(last)}</Fragment>);
  return parts;
}

/** Minimal, safe Markdown for memory notes: paragraphs, headings, bullet lists, **bold** and [[wikilinks]]. No HTML. */
export function MemoryMarkdown({ body, links }: { body: string; links: LinkIndex }) {
  const blocks: ReactNode[] = [];
  let list: string[] = [];
  const flush = (k: number) => {
    if (!list.length) return;
    blocks.push(
      <ul key={`ul-${k}`} className="my-2 list-disc space-y-1 pl-5">
        {list.map((item, j) => (
          <li key={j}>{inline(item, links, `li-${k}-${j}`)}</li>
        ))}
      </ul>,
    );
    list = [];
  };
  body.split("\n").forEach((raw, k) => {
    const line = raw.trimEnd();
    const bullet = /^\s*[-*]\s+(.*)$/.exec(line);
    if (bullet) {
      list.push(bullet[1] ?? "");
      return;
    }
    flush(k);
    const heading = /^(#{1,3})\s+(.*)$/.exec(line);
    if (heading) {
      blocks.push(
        <p key={k} className="mt-3 font-semibold">
          {inline(heading[2] ?? "", links, `h-${k}`)}
        </p>,
      );
    } else if (line.trim()) {
      blocks.push(
        <p key={k} className="my-1 break-words">
          {inline(line, links, `p-${k}`)}
        </p>,
      );
    }
  });
  flush(-1);
  return <div className="text-sm leading-relaxed">{blocks}</div>;
}
