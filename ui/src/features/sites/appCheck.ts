import { get } from "../../api";

export type AppKind = "go" | "nextjs" | "node" | "python";
export interface EnvKey { key: string; value: string; secret: boolean; make: boolean }
/** GET /api/sites/app, from `macpanel site app-check`. Everything in it is a guess that the user can change. */
export interface AppCheck {
  ok: boolean;
  why: string;
  text: string;
  kind: AppKind;
  framework: string;
  /** What the project asks for ("24"); `versions` holds the installed ones ("24.22.3"). */
  runtime: string;
  versions: string[];
  build: string;
  run: string;
  /** Go: the main packages, the likely one first, when there is more than one. */
  targets: string[];
  lock: string;
  /** `keys` come from the example file. A .env that exists already is never sent, only the names that it lacks. */
  env: { exists: boolean; example: string; keys: EnvKey[]; missing: string[] };
  db: { suggest: string; keys: string[] };
  warn: string[];
}

export const readApp = (folder: string) => get<AppCheck>(`/api/sites/app?folder=${encodeURIComponent(folder)}`);

/** `buildPh`, `runPh`: examples of a command, shown while the field is empty. */
export const KINDS: { id: AppKind; label: string; tool: string; toolLabel: string; buildPh: string; runPh: string }[] = [
  { id: "go", label: "Go", tool: "go", toolLabel: "Go", buildPh: "go build -o bin/app .", runPh: "bin/app" },
  { id: "nextjs", label: "Next.js", tool: "node", toolLabel: "Node", buildPh: "npm run build", runPh: "npm start" },
  { id: "node", label: "Node", tool: "node", toolLabel: "Node", buildPh: "npm run build", runPh: "npm start" },
  { id: "python", label: "Python", tool: "python", toolLabel: "Python", buildPh: "python manage.py collectstatic --noinput", runPh: "uvicorn main:app --port {port}" },
];
export const kindOf = (id: string) => KINDS.find((k) => k.id === id) ?? KINDS[2];

const FRAMEWORKS: Record<string, string> = { gin: "Gin", express: "Express", nest: "NestJS", nuxt: "Nuxt", fastapi: "FastAPI", flask: "Flask", django: "Django" };
/** "Express (Node)", or just "Go" when no framework was recognised. */
export function appName(c: Pick<AppCheck, "kind" | "framework">): string {
  const f = FRAMEWORKS[c.framework];
  return f ? `${f} (${kindOf(c.kind).label})` : kindOf(c.kind).label;
}

/** The installed version for what the project asks for: that one, else the newest of its series, else the newest there is. */
export function pickRuntime(want: string, have: string[]): string {
  if (have.includes(want)) return want;
  const sorted = [...have].sort((a, b) => a.localeCompare(b, "en", { numeric: true }));
  return sorted.filter((v) => v.startsWith(`${want}.`)).pop() ?? sorted.pop() ?? "";
}

/** The command runs without a shell. Same signs as shellSigns in internal/sites/appsite.go. */
export const hasShellSigns = (cmd: string) => /[|;&<>`$\n]/.test(cmd);

/** Hexadecimal: no sign that has to be quoted in .env. */
export function randomSecret(): string {
  const a = new Uint8Array(32);
  crypto.getRandomValues(a);
  return [...a].map((b) => b.toString(16).padStart(2, "0")).join("");
}

/** `macpanel site clone` ends with this line when what it cloned is an app: the folder that the next step is about. */
export const nextFolder = (output: string): string => /^LANJUT: (.+)$/m.exec(output)?.[1].trim() ?? "";
