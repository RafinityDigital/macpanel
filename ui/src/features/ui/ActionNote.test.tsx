// @vitest-environment jsdom
import { afterEach, describe, expect, it } from "vitest";
import { cleanup, render, screen } from "@testing-library/react";
import { ActionNote } from "./ActionNote";

const ok = (text: string) => ({ tone: "ok" as const, text });
const at = () => document.activeElement?.textContent;

describe("ActionNote", () => {
  afterEach(cleanup);

  it("tanpa `focus`, fokus tetap di tombol yang ditekan", () => {
    const { rerender } = render(<><button>Uji</button><ActionNote note={null} /></>);
    screen.getByText("Uji").focus();
    rerender(<><button>Uji</button><ActionNote note={ok("Selesai.")} /></>);
    expect(screen.getByText("Selesai.")).toBeTruthy();
    expect(at()).toBe("Uji");
  });

  it("dengan `focus`, tiap hasil baru menerima fokus, juga yang kalimatnya sama dan datang saat pesan lama masih tampil", () => {
    const ui = (note: ReturnType<typeof ok> | null) => <><button>Baris berikutnya</button><ActionNote note={note} focus /></>;
    const { rerender } = render(ui(ok("Token dicabut.")));
    expect(at()).toBe("Token dicabut.");
    screen.getByText("Baris berikutnya").focus();
    rerender(ui(ok("Token dicabut.")));
    expect(at()).toBe("Token dicabut.");
  });

  it("dirender ulang dengan hasil yang sama tidak merebut fokus", () => {
    const note = ok("Token dicabut.");
    const ui = () => <><button>Lain</button><ActionNote note={note} focus /></>;
    const { rerender } = render(ui());
    screen.getByText("Lain").focus();
    rerender(ui());
    expect(at()).toBe("Lain");
  });
});
