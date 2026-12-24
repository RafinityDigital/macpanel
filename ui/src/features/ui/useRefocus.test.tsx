// @vitest-environment jsdom
import { afterEach, describe, expect, it } from "vitest";
import { act, cleanup, render, screen } from "@testing-library/react";
import { useRefocus } from "./useRefocus";

function Page({ busy, cleared = false }: { busy: boolean; cleared?: boolean }) {
  useRefocus();
  return (
    <>
      <form>
        <input aria-label="sandi" placeholder="sandi" disabled={busy} />
        <button disabled={busy || cleared}>Kirim</button>
      </form>
      <button>Lain</button>
    </>
  );
}

const btn = () => screen.getByRole("button", { name: "Kirim" });
/** jsdom tidak melepas fokus dari kontrol yang dimatikan; browser sungguhan melepasnya ke <body>. */
const drop = () => (document.activeElement as HTMLElement).blur();
const settle = () => act(async () => { await Promise.resolve(); });

describe("fokus sesudah kontrol dimatikan selama memproses", () => {
  afterEach(cleanup);

  it("kembali ke tombol yang ditekan", async () => {
    const { rerender } = render(<Page busy={false} />);
    btn().focus();
    rerender(<Page busy />);
    await settle();
    drop();
    expect(document.activeElement).toBe(document.body);
    rerender(<Page busy={false} />);
    await settle();
    expect(document.activeElement).toBe(btn());
  });

  it("ke kolom formulirnya bila tombolnya tetap mati karena kolomnya dikosongkan", async () => {
    const { rerender } = render(<Page busy={false} />);
    btn().focus();
    rerender(<Page busy />);
    await settle();
    drop();
    rerender(<Page busy={false} cleared />);
    await settle();
    expect(document.activeElement).toBe(screen.getByLabelText("sandi"));
  });

  it("tidak merebut fokus dari pengguna yang sudah pindah", async () => {
    const { rerender } = render(<Page busy={false} />);
    btn().focus();
    rerender(<Page busy />);
    await settle();
    screen.getByRole("button", { name: "Lain" }).focus();
    rerender(<Page busy={false} />);
    await settle();
    expect(document.activeElement).toBe(screen.getByRole("button", { name: "Lain" }));
  });
});
