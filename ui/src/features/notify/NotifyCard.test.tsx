// @vitest-environment jsdom
import { afterEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { setLang } from "../../i18n";

const posts: { path: string; body: unknown }[] = [];
let cfg: Record<string, unknown> = {};
vi.mock("../../api", () => ({
  get: async () => ({ ...cfg }),
  post: async (path: string, body: Record<string, unknown>) => {
    posts.push({ path, body });
    cfg = { ...cfg, ...body, topic_set: cfg.topic_set || !!body.topic };
    return cfg;
  },
  errText: String,
}));
import NotifyCard from "./NotifyCard";

const base = { enabled: true, server: "https://ntfy.sh", min: "bad", topic_set: true, last: { at: 0, ok: false }, default_server: "https://ntfy.sh" };
afterEach(() => {
  cleanup();
  posts.length = 0;
  setLang("id");
});
const pick = (label = "Bahasa pesan") => screen.getByLabelText<HTMLSelectElement>(label);
const save = (label = "Simpan") => screen.getByRole<HTMLButtonElement>("button", { name: label });

describe("language of the messages to the phone", () => {
  it("choosing a language saves only the language, and the choice persists", async () => {
    cfg = { ...base, lang: "id" };
    render(<NotifyCard />);
    await waitFor(() => expect(pick().value).toBe("id"));
    expect([...pick().options].map((o) => o.textContent)).toEqual(["Bahasa Indonesia", "English"]);
    expect(save().disabled).toBe(true);
    fireEvent.change(pick(), { target: { value: "en" } });
    fireEvent.click(save());
    await waitFor(() => expect(posts).toEqual([{ path: "/api/notify", body: { lang: "en" } }]));
    await waitFor(() => expect(screen.getByText("Tersimpan.")).toBeTruthy());
    expect(pick().value).toBe("en");
  });

  it("never set before: the panel's language is offered, and is saved together with the topic", async () => {
    setLang("en");
    cfg = { ...base, enabled: false, topic_set: false, lang: "" };
    render(<NotifyCard />);
    await waitFor(() => expect(pick("Message language").value).toBe("en"));
    expect(save("Save").disabled).toBe(true); // an offer is not a change
    fireEvent.change(screen.getByLabelText("Topic (secret)"), { target: { value: "abcdefghijklmnop" } });
    fireEvent.click(save("Save"));
    await waitFor(() => expect(posts).toEqual([{ path: "/api/notify", body: { topic: "abcdefghijklmnop", lang: "en" } }]));
  });

  it("an old installation stays Indonesian even when its panel is in English, and the help no longer says Indonesian only", async () => {
    setLang("en");
    cfg = { ...base, lang: "id" };
    render(<NotifyCard />);
    await waitFor(() => expect(pick("Message language").value).toBe("id"));
    expect(document.body.textContent).not.toMatch(/Indonesian for now/);
  });

  it("an old server without language information: the choice is not shown", async () => {
    cfg = { ...base };
    render(<NotifyCard />);
    await waitFor(() => expect(screen.getByLabelText("Kirim peringatan")).toBeTruthy());
    expect(screen.queryByLabelText("Bahasa pesan")).toBeNull();
  });
});
