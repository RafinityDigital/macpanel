import { StrictMode } from "react";
import { createRoot } from "react-dom/client";
import "@fontsource/plus-jakarta-sans/latin-400.css";
import "@fontsource/plus-jakarta-sans/latin-600.css";
import "@fontsource/plus-jakarta-sans/latin-700.css";
import "@fontsource/ibm-plex-mono/latin-400.css";
// The fonts of Studio (the default style) are in the main CSS so that they download right away, without waiting for a second CSS file.
import "@fontsource/archivo/latin-400.css";
import "@fontsource/archivo/latin-600.css";
import "./styles.css";
import "./skins.css";
import App from "./App";
import { skinFontsReady } from "./settings";

// The background of the style is already visible (public/theme.js); text is drawn once its font is ready, so that it does not change fonts in plain sight.
void skinFontsReady().then(() =>
  createRoot(document.getElementById("root")!).render(
    <StrictMode>
      <App />
    </StrictMode>,
  ),
);
