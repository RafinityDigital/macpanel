import { useSyncExternalStore } from "react";
import { Bot, Cat, Coffee, Dog, Fish, Gamepad2, Ghost, Music, Rabbit, Rocket, Smile, Star, User, type LucideIcon } from "lucide-react";

// Built-in avatars: icons on a background in the accent color. A picture of your own is stored as a small PNG (data URL) on the server, per account.
export const AVATARS: { id: string; Icon: LucideIcon }[] = [
  { id: "user", Icon: User }, { id: "smile", Icon: Smile }, { id: "cat", Icon: Cat }, { id: "dog", Icon: Dog },
  { id: "rabbit", Icon: Rabbit }, { id: "fish", Icon: Fish }, { id: "bot", Icon: Bot }, { id: "ghost", Icon: Ghost },
  { id: "rocket", Icon: Rocket }, { id: "gamepad", Icon: Gamepad2 }, { id: "music", Icon: Music }, { id: "coffee", Icon: Coffee }, { id: "star", Icon: Star },
];

/** What a display name must not contain; the same rule as ValidProfile in internal/auth. */
export const FULL_BAD = /[<>\p{Cc}]/u;

export const initials = (display: string, name: string) => {
  const w = (display || name).trim().split(/[\s._-]+/).filter(Boolean);
  return ((w[0]?.[0] ?? "?") + (w.length > 1 ? w[w.length - 1][0] : "")).toUpperCase();
};

/** Only small PNG data and known icon ids are rendered; anything else gives the initials of the name. */
export const isPngAvatar = (v: string) => v.length <= 60000 && /^data:image\/png;base64,[A-Za-z0-9+/]+={0,2}$/.test(v);

export function Avatar({ name, display = "", avatar = "", size = 36 }: { name: string; display?: string; avatar?: string; size?: number }) {
  const style = { width: size, height: size, fontSize: Math.round(size * 0.4) };
  if (isPngAvatar(avatar)) return <img className="avatar" src={avatar} width={size} height={size} alt="" />;
  const ic = avatar.startsWith("icon:") ? AVATARS.find((a) => a.id === avatar.slice(5)) : undefined;
  if (ic) return <span className="avatar avatar-ic" style={style} aria-hidden="true"><ic.Icon size={Math.round(size * 0.55)} /></span>;
  return <span className="avatar avatar-ic" style={style} aria-hidden="true">{initials(display, name)}</span>;
}

export interface Me { user: string; display_name: string; avatar: string }
let me: Me = { user: "", display_name: "", avatar: "" };
const subs = new Set<() => void>();
export const setMe = (m: Partial<Me>) => { me = { ...me, ...m }; subs.forEach((f) => f()); };
/** The current value, for tests and code outside React. */
export const peekMe = (): Me => me;
export const useMe = () => useSyncExternalStore((f) => (subs.add(f), () => void subs.delete(f)), () => me);
