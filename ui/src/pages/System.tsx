import type { ReactNode } from "react";
import DnsTab from "../features/system/DnsTab";
import DockerTab from "../features/system/DockerTab";
import InventorySection from "../features/system/InventorySection";
import ProcsTab from "../features/system/ProcsTab";
import SecurityTab from "../features/system/SecurityTab";
import SpaceTab from "../features/system/SpaceTab";
import TailscaleSection from "../features/tailscale/TailscaleSection";
import UninstallGuide from "../features/uninstall/UninstallGuide";
import ProxyTab from "../features/warp/ProxyTab";
import { t as tr, useT } from "../i18n";
import { goTab } from "../route";
import { PageHead, TabPanel, Tabs } from "../ui";

// Label dibaca saat render (getter) supaya mengikuti bahasa aktif.
const TABS: { id: string; label: string; body: () => ReactNode }[] = [
  { id: "keamanan", get label() { return tr("system.tab.sec"); }, body: () => <SecurityTab /> },
  { id: "proses", get label() { return tr("system.tab.proc"); }, body: () => <ProcsTab /> },
  { id: "disk", get label() { return tr("system.tab.disk"); }, body: () => <SpaceTab /> },
  { id: "terpasang", get label() { return tr("system.tab.installed"); }, body: () => <InventorySection /> },
  { id: "dns", label: "DNS", body: () => <DnsTab /> },
  { id: "tailscale", label: "Tailscale", body: () => <TailscaleSection /> },
  { id: "proxy", label: "Proxy", body: () => <ProxyTab /> },
  { id: "docker", label: "Docker", body: () => <DockerTab /> },
  { id: "uninstall", label: "Uninstall", body: () => <UninstallGuide /> },
];

/** Tab yang aktif selalu dibaca dari alamat, jadi muat ulang, tombol Kembali, dan tautan ke tab yang sama bekerja. */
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
