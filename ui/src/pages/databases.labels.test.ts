import { describe, expect, it } from "vitest";
import { engineLabels } from "./Databases";

describe("database engine labels from the server", () => {
  it("uses the name, version, and port of the service; the version is not hard-coded", () => {
    const l = engineLabels([
      { id: "postgresql", label: "PostgreSQL 18", port: 5432 },
      { id: "mariadb", label: "MariaDB 12.3", port: 3306 },
      { id: "mysql", label: "MySQL 9.7", port: 3307 },
    ]);
    expect(l.pgsql).toBe("PostgreSQL 18 (port 5432)");
    expect(l.mariadb).toBe("MariaDB 12.3 (port 3306)");
    expect(l.mysql).toBe("MySQL 9.7 (port 3307)");
  });
  it("fallback without a version while the services are not loaded yet", () => {
    expect(engineLabels(undefined).pgsql).toBe("PostgreSQL (port 5432)");
    expect(engineLabels([]).mysql).toBe("MySQL (port 3307)");
  });
});
