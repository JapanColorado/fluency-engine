import React from "react";
import { createRoot } from "react-dom/client";
import { Echo } from "./screens/Echo";
import { Home } from "./screens/Home";
import { Placement } from "./screens/Placement";
import { Progress } from "./screens/Progress";
import { Reader } from "./screens/Reader";
import { Settings } from "./screens/Settings";
import { go, useRoute } from "./router";
import "./styles.css";

function App() {
  const route = useRoute();
  let screen: JSX.Element;
  const ep = route.match(/^\/episode\/(\d+)/);
  if (ep) screen = <Reader id={parseInt(ep[1], 10)} />;
  else if (route.startsWith("/placement")) screen = <Placement />;
  else if (route.startsWith("/echo")) screen = <Echo />;
  else if (route.startsWith("/progress")) screen = <Progress />;
  else if (route.startsWith("/settings")) screen = <Settings />;
  else screen = <Home />;
  const tab = (path: string, label: string) => (
    <button className={`tab ${route === path || (path !== "/" && route.startsWith(path)) ? "on" : ""}`} onClick={() => go(path)}>
      {label}
    </button>
  );
  return (
    <>
      <main>{screen}</main>
      <nav className="tabs">
        {tab("/", "Today")}
        {tab("/echo", "Echo")}
        {tab("/progress", "Progress")}
        {tab("/settings", "Settings")}
      </nav>
    </>
  );
}

createRoot(document.getElementById("root")!).render(
  <React.StrictMode>
    <App />
  </React.StrictMode>
);

if ("serviceWorker" in navigator && location.hostname !== "localhost") {
  navigator.serviceWorker.register("/sw.js").catch(() => undefined);
}
