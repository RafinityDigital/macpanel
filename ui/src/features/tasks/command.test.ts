import { describe, expect, it } from "vitest";
import { parseTaskCommand } from "./command";

describe("parseTaskCommand", () => {
  it("the absolute path of php is shortened but the arguments stay intact", () => {
    expect(parseTaskCommand("/opt/homebrew/opt/php@8.3/bin/php artisan schedule:run")).toEqual({ type: "php", text: "php artisan schedule:run" });
    expect(parseTaskCommand("php artisan queue:work --tries=3")).toEqual({ type: "php", text: "php artisan queue:work --tries=3" });
    expect(parseTaskCommand("/opt/homebrew/bin/composer install").type).toBe("php");
  });
  it("node and python are recognized by the name of the binary", () => {
    expect(parseTaskCommand("/path/to/mise/shims/node worker.js")).toEqual({ type: "node", text: "node worker.js" });
    expect(parseTaskCommand("/usr/bin/python3 job.py").type).toBe("python");
    expect(parseTaskCommand("npm run start").type).toBe("node");
  });
  it("shell and url drop the marker; other binaries stay intact", () => {
    expect(parseTaskCommand("[shell] ./backup.sh --full")).toEqual({ type: "shell", text: "./backup.sh --full" });
    expect(parseTaskCommand("[url] https://x.test/cron")).toEqual({ type: "url", text: "https://x.test/cron" });
    expect(parseTaskCommand("/usr/local/bin/mytool --a")).toEqual({ type: "cmd", text: "/usr/local/bin/mytool --a" });
  });
  it("does not mistake similar names: phpunit, nodemon, pythonista", () => {
    for (const c of ["/x/phpunit --filter a", "/x/nodemon app.js", "/x/pythonista run"]) expect(parseTaskCommand(c).type).toBe("cmd");
  });
  it("empty is safe", () => {
    expect(parseTaskCommand("")).toEqual({ type: "cmd", text: "" });
  });
});
