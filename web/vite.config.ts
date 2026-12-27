import { readdirSync, readFileSync } from "node:fs";
import { join } from "node:path";
import { fileURLToPath, URL } from "node:url";

import tailwindcss from "@tailwindcss/vite";
import react from "@vitejs/plugin-react";
import type { Plugin, ProxyOptions } from "vite";
import { VitePWA } from "vite-plugin-pwa";
import { defineConfig } from "vitest/config";

import { PICTURE_TYPES } from "./src/lib/pictures.ts";

const design = fileURLToPath(new URL("./design", import.meta.url));
const icons = join(design, "icons");

// The addresses that belong to the API, not the app (docs/guides/frontend.md, Addresses). The dev server forwards them to
// the API (`JESS_API_URL`, the local one by default), and the service worker never answers a navigation to them.
const API_PATHS = ["/api", "/oauth", "/health", "/ready", "/docs", "/redoc", "/openapi.json"];
const target = process.env.JESS_API_URL ?? "http://127.0.0.1:8080";
const forward: ProxyOptions = { target, changeOrigin: false };
const proxy = Object.fromEntries(API_PATHS.map((path) => [path, forward]));

// The manifest's colors are the light paper's: it can't read a CSS variable
interface Tokens {
  color: Record<string, { light: string }>;
}
const tokens = JSON.parse(readFileSync(join(design, "tokens.json"), "utf8")) as Tokens;
const paper = tokens.color.paper?.light ?? "";

const SHORTCUT_ICONS = [{ src: "/icons/icon-192.png", sizes: "192x192", type: "image/png" }];

// Jess's own manifest, built into the app as manifest.webmanifest. The API serves it at /api/manifest.webmanifest, with
// the name and icon of a signed-in session's theme in Jess's place (jess/api/manifest.py), and the page links there
const MANIFEST = {
  name: "Jess",
  short_name: "Jess",
  description: "Your personal assistant.",
  start_url: "/",
  scope: "/",
  display: "standalone",
  background_color: paper,
  theme_color: paper,
  icons: [
    { src: "/icons/icon-192.png", sizes: "192x192", type: "image/png", purpose: "any" },
    { src: "/icons/icon-512.png", sizes: "512x512", type: "image/png", purpose: "any" },
    {
      src: "/icons/icon-maskable-512.png",
      sizes: "512x512",
      type: "image/png",
      purpose: "maskable",
    },
  ],
  // Android (D113). The service worker takes a share and queues it (src/lib/shared-in.ts)
  share_target: {
    action: "/share",
    method: "POST",
    enctype: "multipart/form-data",
    params: {
      title: "title",
      text: "text",
      url: "url",
      files: [{ name: "pictures", accept: PICTURE_TYPES }],
    },
  },
  shortcuts: [
    { name: "Add", url: "/today?add=typing", icons: SHORTCUT_ICONS },
    { name: "Record", url: "/today?add=recording", icons: SHORTCUT_ICONS },
  ],
};

function jessManifest(): Plugin {
  return {
    name: "jess-manifest",
    generateBundle() {
      this.emitFile({
        type: "asset",
        fileName: "manifest.webmanifest",
        source: JSON.stringify(MANIFEST),
      });
    },
  };
}

// The app icons stay where scripts/app_icons.py writes them: served at /icons/ by the dev server, copied into the build
function designIcons(): Plugin {
  return {
    name: "jess-design-icons",
    configureServer(server) {
      server.middlewares.use("/icons", (req, res, next) => {
        const name = req.url?.slice(1).split("?")[0] ?? "";
        if (!readdirSync(icons).includes(name)) {
          next();
          return;
        }
        res.setHeader("Content-Type", "image/png");
        res.end(readFileSync(join(icons, name)));
      });
    },
    generateBundle() {
      for (const name of readdirSync(icons)) {
        this.emitFile({
          type: "asset",
          fileName: `icons/${name}`,
          source: readFileSync(join(icons, name)),
        });
      }
    },
  };
}

// Vitest keeps transformed modules on disk, keyed by their own text: a stylesheet's imports aren't in the key, so a test
// would read the styles as they were before a change to components.css
function freshStyles(): Plugin {
  return {
    name: "jess-fresh-styles",
    configureVitest({ defineCacheKeyGenerator }) {
      defineCacheKeyGenerator(({ id }) => (id.endsWith(".css?inline") ? false : undefined));
    },
  };
}

export default defineConfig({
  plugins: [
    react(),
    tailwindcss(),
    designIcons(),
    jessManifest(),
    freshStyles(),
    VitePWA({
      // src/main.tsx registers it; a new version takes over at once and reloads the page
      injectRegister: null,
      registerType: "autoUpdate",
      // Not the plugin's: the API serves it, so the service worker never answers for it from its precache
      manifest: false,
      // Ours: it also queues what is shared and sends what waits
      strategies: "injectManifest",
      srcDir: "src",
      filename: "sw.ts",
      injectManifest: {
        globPatterns: ["**/*.{html,js,css,woff2,webp}", "icons/icon-32.png"],
      },
    }),
  ],
  // For the service worker, which never answers a navigation to the API's addresses
  define: { __API_PATHS__: JSON.stringify(API_PATHS) },
  resolve: {
    alias: {
      "@": fileURLToPath(new URL("./src", import.meta.url)),
    },
  },
  server: { proxy },
  preview: { proxy },
  test: {
    environment: "jsdom",
    include: ["src/**/*.test.{ts,tsx}", "tests/**/*.test.ts"],
    setupFiles: ["./src/test/setup.ts"],
    // Only to catch a hang, as asyncUtilTimeout in src/test/setup.ts; above it, so a wait fails first and says for what
    testTimeout: 30_000,
    // Vitest empties every stylesheet: a test that needs the real styles imports them with ?inline
    css: { include: [/\.css\?inline$/] },
  },
});
