import { StrictMode } from "react";
import { createRoot } from "react-dom/client";
import "@fontsource/plus-jakarta-sans/latin-400.css";
import "@fontsource/plus-jakarta-sans/latin-600.css";
import "@fontsource/plus-jakarta-sans/latin-700.css";
import "@fontsource/ibm-plex-mono/latin-400.css";
// Huruf Studio (gaya bawaan) ada di CSS utama supaya langsung diunduh, tanpa menunggu berkas CSS kedua.
import "@fontsource/archivo/latin-400.css";
import "@fontsource/archivo/latin-600.css";
import "./styles.css";
import "./skins.css";
import App from "./App";
import { skinFontsReady } from "./settings";

// Latar gaya sudah tampil (public/theme.js); teks digambar setelah hurufnya siap supaya tidak berganti huruf di depan mata.
void skinFontsReady().then(() =>
  createRoot(document.getElementById("root")!).render(
    <StrictMode>
      <App />
    </StrictMode>,
  ),
);
