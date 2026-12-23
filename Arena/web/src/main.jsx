import { StrictMode } from "react";
import { createRoot } from "react-dom/client";
import App from "./App.jsx";
import { ArenaProvider } from "./lib/arena.jsx";
import { applyRememberedTheme } from "./site/theme.js";
import "./styles/index.css";

applyRememberedTheme();
createRoot(document.getElementById("root")).render(
  <StrictMode>
    <ArenaProvider><App /></ArenaProvider>
  </StrictMode>,
);
