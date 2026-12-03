import { render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";

import { MemoryMarkdown } from "./memory-markdown";

describe("MemoryMarkdown", () => {
  it("links resolved [[wikilinks]] and marks unresolved ones", () => {
    const links = new Map<string, string | null>([["prazo final", "m-1"]]);
    render(<MemoryMarkdown body={"Ver [[Prazo final|o prazo]] e [[Ideia nova]].\n- item **forte**"} links={links} />);
    expect(screen.getByRole("link", { name: "o prazo" }).getAttribute("href")).toBe("/memory/m-1");
    expect(screen.getByTitle("Memória ainda não escrita").textContent).toBe("Ideia nova");
    expect(screen.getByText("forte").tagName).toBe("STRONG");
    expect(screen.getByRole("listitem")).toBeTruthy();
  });

  it("never renders HTML from the note body", () => {
    const { container } = render(<MemoryMarkdown body={'<img src=x onerror="alert(1)"> texto'} links={new Map()} />);
    expect(container.querySelector("img")).toBeNull();
    expect(container.textContent).toContain("<img");
  });
});
