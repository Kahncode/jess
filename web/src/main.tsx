import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { RouterProvider } from "@tanstack/react-router";
import { StrictMode } from "react";
import { createRoot } from "react-dom/client";
import { registerSW } from "virtual:pwa-register";

import { createAppRouter } from "@/router";
import "@/styles/index.css";

// The service worker caches the app shell. A new version takes over as soon as it is installed and reloads the page
// (vite.config.ts, registerType "autoUpdate"), so nobody has to clear anything.
void registerSW({ immediate: true });

const root = document.getElementById("root");
if (!root) {
  throw new Error("missing #root element");
}

const queryClient = new QueryClient();

createRoot(root).render(
  <StrictMode>
    <QueryClientProvider client={queryClient}>
      <RouterProvider router={createAppRouter(queryClient)} />
    </QueryClientProvider>
  </StrictMode>,
);
