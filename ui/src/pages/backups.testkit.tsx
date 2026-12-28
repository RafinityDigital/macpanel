import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { useEffect, useState } from "react";
import Backups from "./Backups";

/** The Backups page the way App shows it: the tab follows the address. */
export function Routed() {
  const [hash, setHash] = useState(location.hash);
  useEffect(() => {
    const on = () => setHash(location.hash);
    addEventListener("hashchange", on);
    return () => removeEventListener("hashchange", on);
  }, []);
  return <Backups sub={hash.split("/")[2] ?? ""} />;
}

export function renderBackups(sub = "") {
  history.replaceState(null, "", `#/backup${sub && `/${sub}`}`);
  return render(<Routed />);
}

const NAMES = { status: /^Status$/, isi: /^(Isi dan jadwal|Contents and schedule)$/, bersihkan: /^(Bersihkan|Clean up)$/, repo: /^(Repo git|Git repositories)$/ };

export async function openTab(id: keyof typeof NAMES) {
  const tab = () => screen.getByRole("tab", { name: NAMES[id] });
  fireEvent.click(tab());
  await waitFor(() => { if (tab().getAttribute("aria-selected") !== "true") throw new Error(`tab ${id} is not open`); });
}
