// @vitest-environment jsdom
import { render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import { State, sentence } from "./ui";

describe("State: folder outside wwwroot", () => {
  it("not an error: a clear message without a retry button", () => {
    render(<State loading={false} error="folder proyek harus di bawah ~/MacPanel/wwwroot" onRetry={() => {}}>x</State>);
    expect(screen.queryByRole("alert")).toBeNull();
    expect(screen.getByRole("status").textContent).toContain("~/MacPanel/wwwroot");
    expect(screen.queryByText(/coba lagi/i)).toBeNull();
  });
  it("other errors are still shown as errors", () => {
    render(<State loading={false} error="koneksi putus" onRetry={() => {}}>x</State>);
    expect(screen.getByRole("alert").textContent).toContain("Koneksi putus");
  });
  it("error messages are shown as sentences", () => {
    expect(sentence("gagal membaca daftar disk")).toBe("Gagal membaca daftar disk");
    expect(sentence("")).toBe("");
    expect(sentence("macOS menolak akses")).toBe("macOS menolak akses");
  });
});
