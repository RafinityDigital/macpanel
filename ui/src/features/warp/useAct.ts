import { useState } from "react";
import { errText } from "../../api";
import { useNoteExpire } from "../ui/useExpire";

export type Note = { tone: "ok" | "bad"; text: string } | null;

/** Satu aksi pada satu waktu untuk satu kartu: tombol terkunci selama berjalan, lalu data dimuat ulang dan hasilnya tampil. */
export function useAct(reload: () => Promise<unknown>) {
  const [busy, setBusy] = useState("");
  const [note, setNote] = useState<Note>(null);
  useNoteExpire(note, () => setNote(null));
  /** true bila berhasil. okText kosong = tanpa pesan (hasilnya sudah terlihat di kartu); fungsi = kalimatnya bergantung pada hasilnya. */
  const act = async (key: string, run: () => Promise<unknown>, okText: string | (() => string) = ""): Promise<boolean> => {
    setBusy(key);
    setNote(null);
    try {
      await run();
      await reload();
      const text = typeof okText === "function" ? okText() : okText;
      if (text) setNote({ tone: "ok", text });
      return true;
    } catch (e) {
      setNote({ tone: "bad", text: errText(e) });
      void reload().catch(() => undefined); // aksi yang gagal pun bisa mengubah keadaan; kartunya tidak boleh menampilkan yang lama
      return false;
    } finally {
      setBusy("");
    }
  };
  return { busy, note, setNote, act };
}
