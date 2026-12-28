export const ENGINE: Record<string, string> = { pgsql: "PostgreSQL", mysql: "MySQL", mariadb: "MariaDB" };

const DOCKER = "docker:";
/** An entry of `skipped` (what a backup left out): a database engine, or a Docker app as docker:<project>. */
export const skippedName = (e: string) => (e.startsWith(DOCKER) ? `${e.slice(DOCKER.length)} (Docker)` : (ENGINE[e] ?? e));
/** The pages where they are turned on again: engines are services, an app is a Compose project. */
export const startPages = (skipped: readonly string[]) => ({ apps: skipped.some((e) => !e.startsWith(DOCKER)), docker: skipped.some((e) => e.startsWith(DOCKER)) });
