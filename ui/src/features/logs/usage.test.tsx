// @vitest-environment jsdom
import { readdirSync, readFileSync, statSync } from "node:fs";
import { join } from "node:path";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { setLang } from "../../i18n";

const urls: string[] = [];
const svc = (id: string, label: string) => ({ id, label, group: "Web server", kind: "", version: "1", state: "running", installed: true, ctl: true, optional: false, desc: "", has_log: true });
const REPLY: [RegExp, unknown][] = [
  [/\/logs\?/, { log: "== /var/log/uji.log\nBARIS satu\nBARIS dua" }],
  [/^\/api\/tasks\//, { tasks: [{ name: "kerja", status: "jalan", pid: "9", exit: "-", schedule: "KeepAlive", cmd: "php artisan queue:work" }] }],
  [/^\/api\/services$/, { services: [svc("nginx", "nginx")] }],
  [/^\/api\/php/, { php: [], keys: [], builtin: [], managed: [] }],
];
vi.mock("../../api", () => ({
  get: async (u: string) => { urls.push(u); return REPLY.find(([re]) => re.test(u))?.[1] ?? { projects: [] }; },
  post: async () => ({}),
  errText: (e: unknown) => String(e),
  fmtTime: String,
  getRole: () => "admin",
}));

import Apps from "../../pages/Apps";
import PhpManage from "../../pages/PhpManage";
import Tasks from "../../pages/Tasks";

beforeEach(() => { setLang("id"); urls.length = 0; });
afterEach(cleanup);

/** One viewer everywhere: filter, line count and file name are there, and it asks the right route. */
const check = async (el: HTMLElement, url: string) => {
  const box = await within(el).findByRole("log");
  expect(box.textContent).toBe("BARIS satu\nBARIS dua"); // the "== file" line is not log content
  expect(within(el).getByText("/var/log/uji.log")).toBeTruthy();
  fireEvent.change(within(el).getByLabelText("Saring"), { target: { value: "dua" } });
  expect(within(el).getByRole("log").textContent).toBe("BARIS dua");
  fireEvent.change(within(el).getByLabelText("Jumlah baris"), { target: { value: "500" } });
  await waitFor(() => expect(urls.filter((u) => u.includes("/logs"))).toEqual([`${url}?n=100`, `${url}?n=500`]));
};

describe("LogView is used for every log", () => {
  it.each(["worker", "job"])("task: %s", async (kind) => {
    render(<Tasks sub={kind} />);
    fireEvent.click(await screen.findByRole("button", { name: /^Log/ }));
    await check(screen.getByRole("dialog"), `/api/tasks/${kind}/kerja/logs`);
  });
  it("service", async () => {
    render(<Apps />);
    fireEvent.click(await screen.findByRole("button", { name: /^Log/ }));
    await check(screen.getByRole("dialog"), "/api/services/nginx/logs");
  });
  it("PHP-FPM under Manage PHP", async () => {
    render(<PhpManage version="8.4" onClose={() => {}} />);
    fireEvent.click(screen.getByRole("tab", { name: /FPM/ }));
    await check(screen.getByRole("dialog"), "/api/services/php-8.4/logs");
  });

  it("there is no second log viewer: only pages that use LogView read a /logs route", () => {
    const walk = (d: string): string[] => readdirSync(d).flatMap((f) => (statSync(join(d, f)).isDirectory() ? walk(join(d, f)) : /\.tsx$/.test(f) && !/\.test\./.test(f) ? [join(d, f)] : []));
    const users = walk("src").filter((f) => /\/logs\?/.test(readFileSync(f, "utf8")));
    expect(users.map((f) => f.split("/").pop()).sort()).toEqual(["Apps.tsx", "Docker.tsx", "Logs.tsx", "PhpManage.tsx", "Tasks.tsx"]);
    for (const f of users) expect(readFileSync(f, "utf8"), f).not.toMatch(/className="logbox/);
  });
});
