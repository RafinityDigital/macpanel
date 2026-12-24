import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

const getMock = vi.fn();
vi.mock("./api", () => ({ get: (...a: unknown[]) => getMock(...a) }));

async function load() {
  vi.resetModules();
  return await import("./jobs");
}

describe("format", () => {
  it("fmtDur: detik, menit, jam, tidak negatif", async () => {
    const { fmtDur } = await load();
    expect(fmtDur(0)).toBe("0s");
    expect(fmtDur(59)).toBe("59s");
    expect(fmtDur(75)).toBe("1m 15s");
    expect(fmtDur(65)).toBe("1m 05s");
    expect(fmtDur(3700)).toBe("1h 01m");
    expect(fmtDur(-5)).toBe("0s");
  });
  it("lastLine: baris terakhir yang berisi", async () => {
    const { lastLine } = await load();
    expect(lastLine("a\nb\n\n  \n")).toBe("b");
    expect(lastLine("")).toBe("");
  });
  it("jobLabel: terjemahan bila ada, mentah bila tidak", async () => {
    const { jobLabel } = await load();
    expect(jobLabel("docker_app_install phpmyadmin")).toMatch(/phpmyadmin/);
    expect(jobLabel("docker_app_install phpmyadmin")).not.toMatch(/docker_app_install/);
    expect(jobLabel("aksi_baru_tak_dikenal x")).toBe("aksi_baru_tak_dikenal x");
    expect(jobLabel("backup_run")).not.toMatch(/\{detail\}/);
  });
  it("isActive", async () => {
    const { isActive } = await load();
    expect([isActive("antre"), isActive("berjalan"), isActive("ok"), isActive("terputus")]).toEqual([true, true, false, false]);
  });
});

describe("sinkronisasi job aktif", () => {
  beforeEach(() => {
    vi.useFakeTimers();
    getMock.mockReset();
  });
  afterEach(() => vi.useRealTimers());

  it("job aktif dari server dipantau lagi setelah reload, tanpa duplikat", async () => {
    const { syncActiveJobs, useTrackedJobs } = await load();
    void useTrackedJobs;
    getMock.mockImplementation(async (path: string) => {
      if (path === "/api/jobs/active") return { jobs: [{ id: 7, at: 100, started: 110, ended: 0, action: "docker_app_install phpmyadmin", status: "berjalan", user: "u", code: 0, size: 0 }], now: 160 };
      return { status: "berjalan", output: "Downloading 5MB", at: 100, started: 110 };
    });
    await syncActiveJobs();
    await syncActiveJobs();
    const mod = await import("./jobs");
    // modul yang sama (tanpa resetModules) berbagi state
    expect(getMock.mock.calls.filter((c) => c[0] === "/api/jobs/active").length).toBe(2);
    await vi.advanceTimersByTimeAsync(700);
    expect(getMock.mock.calls.filter((c) => c[0] === "/api/jobs/7").length).toBe(1);
    expect(mod.isActive("berjalan")).toBe(true);
  });

  it("offset jam server dipakai untuk lama berjalan", async () => {
    const { syncActiveJobs, elapsedSec } = await load();
    const browserNow = Math.floor(Date.now() / 1000);
    // jam server 1000 dtk lebih maju dari browser; job mulai 30 dtk lalu menurut jam server
    getMock.mockResolvedValue({ jobs: [], now: browserNow + 1000 });
    await syncActiveJobs();
    expect(elapsedSec({ at: browserNow + 970, started: browserNow + 970, status: "berjalan" })).toBe(30);
    expect(elapsedSec({ at: browserNow + 2000, started: 0, status: "antre" })).toBe(0);
    expect(elapsedSec({ at: 0, started: 0, status: "berjalan" })).toBe(0);
  });

  it("gagal jaringan tidak melempar dan tidak mengubah apa pun", async () => {
    const { syncActiveJobs } = await load();
    getMock.mockRejectedValue(new Error("putus"));
    await expect(syncActiveJobs()).resolves.toBeUndefined();
  });

  it("antre berubah menjadi berjalan, selesai memanggil onDone", async () => {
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

  it("sinkronisasi memperbarui status antre menjadi berjalan pada job yang sudah dipantau", async () => {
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

  it("jawaban daftar aktif yang terlambat tidak menghidupkan lagi pekerjaan yang sudah selesai (dulu 'Berjalan' menetap di baki)", async () => {
    const { syncActiveJobs, snapshotJobs } = await load();
    const active = { jobs: [{ id: 6, at: 100, started: 130, ended: 0, action: "deploy x", status: "berjalan", user: "u", code: 0, size: 0 }], now: 200 };
    getMock.mockImplementation(async (path: string) => (path === "/api/jobs/active" ? active : { status: "gagal", output: "x" }));
    await syncActiveJobs();
    await vi.advanceTimersByTimeAsync(700); // pemantauan membaca hasil akhirnya lalu berhenti
    expect(snapshotJobs().find((j) => j.id === 6)?.status).toBe("gagal");
    await syncActiveJobs(); // daftar yang disusun server sebelum pekerjaannya selesai
    expect(snapshotJobs().find((j) => j.id === 6)?.status).toBe("gagal");
  });

  it("setelah 35 menit masih aktif: tetap dipantau lebih jarang, dan onDone dipanggil saat selesai", async () => {
    // Ganti versi database dan pindah data Docker boleh berjalan sampai 3 jam (CutoverLimit di server).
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
