export type TaskType = "shell" | "url" | "php" | "node" | "python" | "cmd";

/** Task commands are stored with an absolute path (e.g. /opt/homebrew/opt/php@8.3/bin/php artisan ...); gets the type and a short text for the table. */
export function parseTaskCommand(raw: string): { type: TaskType; text: string } {
  const cmd = raw.trim();
  if (cmd.startsWith("[shell]")) return { type: "shell", text: cmd.slice(7).trim() };
  if (cmd.startsWith("[url]")) return { type: "url", text: cmd.slice(5).trim() };
  const m = /^(\S+)(?:\s+([\s\S]*))?$/.exec(cmd);
  if (!m) return { type: "cmd", text: cmd };
  const bin = m[1].split("/").pop() ?? m[1];
  const short = (bin + (m[2] ? ` ${m[2]}` : "")).trim();
  if (/^(php|composer)(\d+(\.\d+)*)?$/.test(bin)) return { type: "php", text: short };
  if (/^(node|npm|npx|pnpm|yarn|bun)$/.test(bin)) return { type: "node", text: short };
  if (/^python[\d.]*$/.test(bin)) return { type: "python", text: short };
  return { type: "cmd", text: cmd };
}
