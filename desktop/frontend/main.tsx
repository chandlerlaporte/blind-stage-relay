import "./styles/app.css";

import { StrictMode } from "react";
import { createRoot } from "react-dom/client";

import { AppProvider } from "./hooks/useApp";
import { Overlay } from "./pages/Overlay";
import { RegionSelector } from "./pages/RegionSelector";
import { Settings } from "./pages/Settings";

const route = window.location.hash.replace(/^#\/?/, "") || "overlay";

function Root() {
  if (route === "region") return <RegionSelector />;
  return <AppProvider>{route === "settings" ? <Settings /> : <Overlay />}</AppProvider>;
}

createRoot(document.getElementById("root")!).render(
  <StrictMode>
    <Root />
  </StrictMode>,
);
