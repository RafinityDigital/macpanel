import { useT } from "../../i18n";
import { CommandRow } from "../ui/CommandRow";
import { Fold } from "../ui/Fold";

// The full path: an agent that is not started from Terminal, or comes in over SSH, does not have Homebrew on its PATH.
const PANELCTL = "/opt/homebrew/bin/panelctl";
export const CLAUDE_ADD = `claude mcp add --scope user macpanel -- ${PANELCTL} mcp`;
export const MCP_JSON = JSON.stringify({ mcpServers: { macpanel: { command: PANELCTL, args: ["mcp"] } } });

/** How to connect an AI agent through `panelctl mcp`. The token is never part of an example: panelctl reads it from its own file. */
export function ConnectAgent() {
  const t = useT();
  return (
    <Fold title={t("settings.mcp.title")}>
      <p className="small muted">{t("settings.mcp.intro")}</p>
      <p className="small">
        {t("settings.mcp.file1")}<span className="mono">~/.config/macpanel/token</span>{t("settings.mcp.file2")}
      </p>
      <CommandRow label={t("settings.mcp.claude")} cmd={CLAUDE_ADD} />
      <CommandRow label={t("settings.mcp.json")} cmd={MCP_JSON} />
      <p className="small muted">
        {t("settings.mcp.more")}<a href="#/dokumen/11-api-agen.md">{t("settings.mcp.guide")}</a>.
      </p>
    </Fold>
  );
}
