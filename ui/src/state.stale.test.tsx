// @vitest-environment jsdom
import { useState } from "react";
import { afterEach, describe, expect, it } from "vitest";
import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { State } from "./ui";

afterEach(cleanup);

function Form() {
  const [v, setV] = useState("");
  return <input aria-label="isian" placeholder="isian" value={v} onChange={(e) => setV(e.target.value)} />;
}

describe("State dengan stale", () => {
  it("muat ulang yang gagal menampilkan galat di atas isi, dan formulir yang sedang diisi tidak hilang", () => {
    const view = (error: string) => <State loading={false} error={error} stale onRetry={() => {}}><Form /></State>;
    const r = render(view(""));
    fireEvent.change(screen.getByLabelText("isian"), { target: { value: "abc" } });
    r.rerender(view("koneksi putus"));
    expect(screen.getByRole("alert").textContent).toMatch(/Gagal memuat ulang.*Koneksi putus.*data terakhir/s);
    expect((screen.getByLabelText("isian") as HTMLInputElement).value).toBe("abc");
    r.rerender(view(""));
    expect(screen.queryByRole("alert")).toBeNull();
    expect((screen.getByLabelText("isian") as HTMLInputElement).value).toBe("abc");
  });

  it("tanpa data sebelumnya galat menggantikan isi seperti semula", () => {
    render(<State loading={false} error="x"><p>isi</p></State>);
    expect(screen.queryByText("isi")).toBeNull();
    expect(screen.getByRole("alert").textContent).toContain("Gagal memuat");
  });
});
