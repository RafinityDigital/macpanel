import { defineConfig, type Plugin } from "vitest/config";
import react from "@vitejs/plugin-react";

/** Only for scripts/package.sh: the folder of every npm package that is in the finished interface, fonts included, one per line. scripts/third-party.py collects
 *  their licenses. (build.license of Vite leaves out the fonts of a style that is loaded later.) */
const packageList: Plugin = {
  name: "package-list",
  generateBundle() {
    const folders = [...this.getModuleIds()].map((id) => /^.*\/node_modules\/(?:@[^/]+\/)?[^/]+/.exec(id)?.[0]).filter((d) => d !== undefined);
    this.emitFile({ type: "asset", fileName: "packages.txt", source: [...new Set(folders)].sort().join("\n") });
  },
};

export default defineConfig({
  plugins: [react(), process.env.MACPANEL_PACKAGES === "1" && packageList],
  build: { outDir: "dist", emptyOutDir: true, sourcemap: false, target: "es2022" },
  test: { setupFiles: ["./src/test.setup.ts"] },
  server: { proxy: { "/api": "http://127.0.0.1:9100" } },
});
