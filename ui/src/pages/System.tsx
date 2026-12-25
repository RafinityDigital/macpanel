import type { ReactNode } from "react";
import DnsTab from "../features/system/DnsTab";
import InventorySection from "../features/system/InventorySection";
import MemTab from "../features/system/MemTab";
import ProcsTab from "../features/system/ProcsTab";
import SecurityTab from "../features/system/SecurityTab";
import SpaceTab from "../features/system/SpaceTab";
import TailscaleTab from "../features/tailscale/TailscaleTab";
import ProxyTab from "../features/warp/ProxyTab";
import { t as tr, useT } from "../i18n";
import { goTab } from "../route";
import { PageHead, TabPanel, Tabs } from "../ui";

// Labels are read at render time (getter) so that they follow the active language.
const TABS: { id: string; label: string; body: () => ReactNode }[] = [
  { id: "keamanan", get label() { return tr("system.tab.sec"); }, body: () => <SecurityTab /> },
  { id: "proses", get label() { return tr("system.tab.proc"); }, body: () => <ProcsTab /> },
  { id: "disk", get label() { return tr("system.tab.disk"); }, body: () => <SpaceTab /> },
  { id: "memori", get label() { return tr("system.tab.mem"); }, body: () => <MemTab /> },
  { id: "terpasang", get label() { return tr("system.tab.installed"); }, body: () => <InventorySection /> },
  { id: "dns", label: "DNS", body: () => <DnsTab /> },
  { id: "tailscale", label: "Tailscale", body: () => <TailscaleTab /> },
  { id: "proxy", label: "Proxy", body: () => <ProxyTab /> },
];

/** The active tab is always read from the address, so a reload, the Back button, and links to the same tab work. */
export default function System({ sub = "" }: { sub?: string }) {
  const t = useT();
  const tab = TABS.find((x) => x.id === sub) ?? TABS[0];
  return (
    <>
      <PageHead title={t("nav.system")} desc={t("system.desc")} />
      <Tabs tabs={TABS} value={tab.id} onChange={(id) => goTab(`#/sistem/${id}`)} label={t("system.tabs.aria")} />
      <TabPanel id={tab.id}>{tab.body()}</TabPanel>
    </>
  );
}
