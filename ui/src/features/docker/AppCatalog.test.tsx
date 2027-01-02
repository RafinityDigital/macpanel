// @vitest-environment jsdom
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";

const posts: [string, unknown][] = [];
let app: Record<string, unknown> = {};
vi.mock("../../api", () => ({
  get: async (u: string) => (u.endsWith("/versions") ? { refs: [{ ref: "v1.2", kind: "release" }] } : u.endsWith("/inspect") ? { id: "buku", name: "Buku", source: "komunitas", services: [], env_names: [], policy_errors: [] } : { apps: [app], docker_running: true }),
  post: async (u: string, b: unknown) => { posts.push([u, b]); return { job: 1 }; },
  errText: (e: unknown) => (e instanceof Error ? e.message : String(e)),
  fmtTime: String,
}));
vi.mock("../../jobs", () => ({ trackJob: () => {}, useJobActive: () => () => false, useTrackedJobs: () => [], isActive: () => false }));

import { setLang, t } from "../../i18n";
import { AppCatalog } from "./AppCatalog";

beforeEach(() => { setLang("id"); posts.length = 0; });
afterEach(cleanup);
const base = { id: "buku", name: "Buku", desc: "", kind: "compose", site: "", ram_mb: 100, tags: [], categories: [] };
const why = (b: HTMLElement) => document.getElementById(b.getAttribute("aria-describedby")!)!.textContent;
const last = (re: RegExp) => screen.getAllByRole("button", { name: re }).at(-1) as HTMLButtonElement;
const open = async (name: RegExp) => { render(<AppCatalog dockerRunning />); fireEvent.click(await screen.findByRole("button", { name })); };

it("an app from an unverified source is only installed after it was approved", async () => {
  app = { ...base, state: "not_installed", verified: false, source: "komunitas" };
  await open(/^Pasang/);
  const box = await screen.findByLabelText(t("dev.docker.app.accept"));
  const go = last(/v1\.2/);
  expect([go.disabled, why(go)]).toEqual([true, "Belum lengkap: persetujuan Anda."]);
  fireEvent.click(box);
  expect(go.disabled).toBe(false);
  fireEvent.click(go);
  await waitFor(() => expect(posts).toEqual([["/api/docker/apps/buku/install", { ref: "v1.2", accept_unverified: true }]]));
});

it("deleting the data needs the id, exactly the same; keeping it needs no typing", async () => {
  app = { ...base, state: "stopped", verified: true, source: "builtin" };
  await open(/^Hapus/);
  const go = () => document.querySelector<HTMLButtonElement>(".modal .btn-danger")!;
  expect(go().disabled).toBe(false);
  fireEvent.click(screen.getByLabelText(t("dev.docker.app.wipe")));
  const box = screen.getByPlaceholderText("buku");
  for (const wrong of ["", "buk", "Buku"]) {
    fireEvent.change(box, { target: { value: wrong } });
    expect([wrong, go().disabled]).toEqual([wrong, true]);
  }
  fireEvent.change(box, { target: { value: "buku" } });
  fireEvent.click(go());
  await waitFor(() => expect(posts).toEqual([["/api/docker/apps/buku/remove", { delete_data: true, confirm: "buku" }]]));
});
