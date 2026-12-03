import { fireEvent, render, screen } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";

import { ApiError } from "@/lib/api";

import { BandBadge, ErrorState, StatusBadge, Tabs } from "./ui";

describe("ui", () => {
  it("never claims a disabled integration is connected", () => {
    render(<StatusBadge status="disabled" />);
    expect(screen.getByText("Desativado")).toBeTruthy();
  });

  it("labels bands in pt-BR", () => {
    render(<BandBadge band="critical" />);
    expect(screen.getByText("Crítico")).toBeTruthy();
  });

  it("offers retry on errors and identifies offline state", () => {
    const retry = vi.fn();
    render(<ErrorState error={new ApiError(0, "network_error", "Sem conexão com o servidor.")} onRetry={retry} />);
    expect(screen.getByText("Sem conexão")).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: /tentar novamente/i }));
    expect(retry).toHaveBeenCalledOnce();
  });

  it("tabs expose selection to assistive tech", () => {
    const onChange = vi.fn();
    render(<Tabs label="Filtro" value="a" onChange={onChange} options={[{ value: "a", label: "A" }, { value: "b", label: "B" }]} />);
    expect(screen.getByRole("tab", { name: "A" }).getAttribute("aria-selected")).toBe("true");
    fireEvent.click(screen.getByRole("tab", { name: "B" }));
    expect(onChange).toHaveBeenCalledWith("b");
  });
});
