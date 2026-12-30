import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

const getMock = vi.fn();
vi.mock("./api", () => ({ get: (...a: unknown[]) => getMock(...a) }));

async function load() {
  vi.resetModules();
  return await import("./jobs");
}

describe("format", () => {
  it("fmtDur: seconds, minutes, hours, never negative", async () => {
    const { fmtDur } = await load();
    expect(fmtDur(0)).toBe("0s");
    expect(fmtDur(59)).toBe("59s");
    expect(fmtDur(75)).toBe("1m 15s");
    expect(fmtDur(65)).toBe("1m 05s");
    expect(fmtDur(3700)).toBe("1h 01m");
    expect(fmtDur(-5)).toBe("0s");
  });
  it("lastLine: the last line that is not empty", async () => {
    const { lastLine } = await load();
    expect(lastLine("a\nb\n\n  \n")).toBe("b");
    expect(lastLine("")).toBe("");
    expect(lastLine("SEBAGIAN BERHASIL. x\nLANJUT: api\n")).toBe("SEBAGIAN BERHASIL. x"); // the folder is for the UI, not for the reader
  });
  it("jobLabel: the translation if there is one, otherwise raw", async () => {
    const { jobLabel } = await load();
    expect(jobLabel("docker_app_install phpmyadmin")).toMatch(/phpmyadmin/);
    expect(jobLabel("docker_app_install phpmyadmin")).not.toMatch(/docker_app_install/);
    expect(jobLabel("waf_auto off")).toBe("Turn off automatic blocking"); // the detail is only what was done
    expect(jobLabel("waf_auto home_off")).toBe("Stop leaving this home's internet connection out of automatic blocking");
    expect(jobLabel("waf_auto limit 50")).toBe("Change the limit for automatic blocking to 50 signs");
    expect(jobLabel("aksi_baru_tak_dikenal x")).toBe("aksi_baru_tak_dikenal x");
    expect(jobLabel("backup_run")).not.toMatch(/\{detail\}/);
  });
  it("jobLabel: what was done and the time limit are words, not codes", async () => {
    const { jobLabel } = await load();
    for (const [action, text] of [
      ["site_maintenance on toko", "Turn on maintenance mode toko"],
      ["site_page reset 404 toko", "Restore the default error page 404 toko"],
      ["waf_ip allow 203.0.113.7", "Always allow IP 203.0.113.7"],
      ["waf_rule remove /admin", "Take /admin off the block list"],
      ["public_on toko ttl=0", "Make site public toko without a time limit"],
      ["public_time toko ttl=90m", "Change the time limit of public access toko for 1h 30m"],
      ["site_add on", "Add site on"], // a site can have such a name
      ["docker_start with", "Start container with"],
    ]) expect(jobLabel(action)).toBe(text);
  });
  it("isActive", async () => {
    const { isActive } = await load();
    expect([isActive("antre"), isActive("berjalan"), isActive("ok"), isActive("terputus")]).toEqual([true, true, false, false]);
  });
});

describe("synchronizing active jobs", () => {
  beforeEach(() => {
    vi.useFakeTimers();
    getMock.mockReset();
  });
  afterEach(() => vi.useRealTimers());

  it("active jobs from the server are tracked again after a reload, without duplicates", async () => {
    const { syncActiveJobs, useTrackedJobs } = await load();
    void useTrackedJobs;
    getMock.mockImplementation(async (path: string) => {
      if (path === "/api/jobs/active") return { jobs: [{ id: 7, at: 100, started: 110, ended: 0, action: "docker_app_install phpmyadmin", status: "berjalan", user: "u", code: 0, size: 0 }], now: 160 };
      return { status: "berjalan", output: "Downloading 5MB", at: 100, started: 110 };
    });
    await syncActiveJobs();
    await syncActiveJobs();
    const mod = await import("./jobs");
    // the same module (without resetModules) shares state
    expect(getMock.mock.calls.filter((c) => c[0] === "/api/jobs/active").length).toBe(2);
    await vi.advanceTimersByTimeAsync(700);
    expect(getMock.mock.calls.filter((c) => c[0] === "/api/jobs/7").length).toBe(1);
    expect(mod.isActive("berjalan")).toBe(true);
  });

  it("the server clock offset is used for the elapsed time", async () => {
    const { syncActiveJobs, elapsedSec } = await load();
    const browserNow = Math.floor(Date.now() / 1000);
    // the server clock is 1000 s ahead of the browser; the job started 30 s ago by the server clock
    getMock.mockResolvedValue({ jobs: [], now: browserNow + 1000 });
    await syncActiveJobs();
    expect(elapsedSec({ at: browserNow + 970, started: browserNow + 970, status: "berjalan" })).toBe(30);
    expect(elapsedSec({ at: browserNow + 2000, started: 0, status: "antre" })).toBe(0);
    expect(elapsedSec({ at: 0, started: 0, status: "berjalan" })).toBe(0);
  });

  it("a network failure does not throw and changes nothing", async () => {
    const { syncActiveJobs } = await load();
    getMock.mockRejectedValue(new Error("putus"));
    await expect(syncActiveJobs()).resolves.toBeUndefined();
  });

  it("queued becomes running, finishing calls onDone", async () => {
    const { trackJob } = await load();
    const seq = [
      { status: "antre", output: "" },
      { status: "berjalan", output: "x" },
      { status: "ok", output: "selesai" },
    ];
    let i = 0;
    getMock.mockImplementation(async (path: string) => (path === "/api/jobs/active" ? { jobs: [], now: 0 } : seq[Math.min(i++, 2)]));
    const done = vi.fn();
    trackJob(9, "Pasang", done);
    await vi.advanceTimersByTimeAsync(600 + 1500 * 3);
    expect(done).toHaveBeenCalledTimes(1);
    expect(done.mock.calls[0][0].status).toBe("ok");
  });

  it("a sync updates the status from queued to running on a job that is already tracked", async () => {
    const { syncActiveJobs, snapshotJobs } = await load();
    const row = (status: string) => ({ jobs: [{ id: 5, at: 100, started: status === "antre" ? 0 : 130, ended: 0, action: "deploy x", status, user: "u", code: 0, size: 0 }], now: 200 });
    getMock.mockImplementation(async (path: string) => (path === "/api/jobs/active" ? row("antre") : { status: "antre", output: "" }));
    await syncActiveJobs();
    expect(snapshotJobs().find((j) => j.id === 5)?.status).toBe("antre");
    getMock.mockImplementation(async (path: string) => (path === "/api/jobs/active" ? row("berjalan") : { status: "antre", output: "" }));
    await syncActiveJobs();
    const j = snapshotJobs().find((x) => x.id === 5);
    expect(j?.status).toBe("berjalan");
    expect(j?.started).toBe(130);
  });

  it("a late response of the active list does not revive a job that has finished (before: 'Running' stayed in the tray)", async () => {
    const { syncActiveJobs, snapshotJobs } = await load();
    const active = { jobs: [{ id: 6, at: 100, started: 130, ended: 0, action: "deploy x", status: "berjalan", user: "u", code: 0, size: 0 }], now: 200 };
    getMock.mockImplementation(async (path: string) => (path === "/api/jobs/active" ? active : { status: "gagal", output: "x" }));
    await syncActiveJobs();
    await vi.advanceTimersByTimeAsync(700); // tracking reads the final result and then stops
    expect(snapshotJobs().find((j) => j.id === 6)?.status).toBe("gagal");
    await syncActiveJobs(); // a list the server put together before the job finished
    expect(snapshotJobs().find((j) => j.id === 6)?.status).toBe("gagal");
  });

  it("still active after 35 minutes: tracked less often, and onDone is called when it finishes", async () => {
    // Changing the database version and moving the Docker data may take up to 3 hours (CutoverLimit on the server).
    const { trackJob } = await load();
    let status = "berjalan";
    getMock.mockImplementation(async (path: string) => (path === "/api/jobs/active" ? { jobs: [], now: 0 } : { status, output: "x" }));
    const calls = () => getMock.mock.calls.filter((c) => c[0] === "/api/jobs/11").length;
    const done = vi.fn();
    trackJob(11, "Lama", done);
    await vi.advanceTimersByTimeAsync(36 * 60 * 1000);
    expect(done).not.toHaveBeenCalled();
    const before = calls();
    await vi.advanceTimersByTimeAsync(60 * 1000);
    expect(calls() - before).toBe(4);
    status = "ok";
    await vi.advanceTimersByTimeAsync(15 * 1000);
    expect(done).toHaveBeenCalledTimes(1);
  });
});
