import js from "@eslint/js";
import prettier from "eslint-config-prettier";
import react from "eslint-plugin-react";
import reactHooks from "eslint-plugin-react-hooks";
import reactRefresh from "eslint-plugin-react-refresh";
import { defineConfig, globalIgnores } from "eslint/config";
import globals from "globals";
import tseslint from "typescript-eslint";

// D49: dates, times and amounts are written by one formatter, src/lib/format.ts, and nowhere else
const FORMATTER =
  "Dates, times and amounts are written by the formatter only: use src/lib/format.ts";

export default defineConfig([
  // design/ is the design system's own (scripts/design_system.py); public/ is copied as it is; the API's types are
  // generated (scripts/api_client.py)
  globalIgnores([
    "dist",
    "design",
    "playwright-report",
    "test-results",
    "public",
    "src/api/schema.ts",
  ]),
  {
    files: ["**/*.{ts,tsx}"],
    extends: [
      js.configs.recommended,
      tseslint.configs.strictTypeChecked,
      tseslint.configs.stylisticTypeChecked,
      reactHooks.configs.flat.recommended,
      reactRefresh.configs.vite,
      prettier,
    ],
    languageOptions: {
      globals: globals.browser,
      parserOptions: {
        projectService: true,
        tsconfigRootDir: import.meta.dirname,
      },
    },
    rules: {
      "no-restricted-syntax": [
        "error",
        { selector: "MemberExpression[object.name='Intl']", message: FORMATTER },
        {
          selector: "CallExpression[callee.property.name=/^toLocale(Date|Time)?String$/]",
          message: FORMATTER,
        },
      ],
    },
  },
  {
    // The last shows nothing: it compares the clocks of time zones
    files: ["src/lib/format.ts", "src/lib/say-date.ts", "src/lib/time-zones.ts"],
    rules: { "no-restricted-syntax": "off" },
  },
  {
    // A component defined inside another is a new type at each render: React remounts it, losing its state. Define
    // components at module level.
    files: ["**/*.tsx"],
    plugins: { react },
    // "detect" calls an API ESLint 10 removed: the React version package.json pins
    settings: { react: { version: "19.3" } },
    rules: { "react/no-unstable-nested-components": "error" },
  },
  {
    // `vi.waitFor` and `vi.waitUntil` give up after 1 s, which no setting raises (docs/guides/frontend.md, Tests)
    files: ["src/**/*.{ts,tsx}"],
    rules: {
      "no-restricted-properties": [
        "error",
        ...["waitFor", "waitUntil"].map((property) => ({
          object: "vi",
          property,
          message: "Use Testing Library's waitFor: src/test/setup.ts sets its limit",
        })),
      ],
    },
  },
  {
    // The pencil builds SVG paths and CSS values from numbers: a number in a template is what it means there
    files: ["src/pencil/**/*.ts"],
    rules: { "@typescript-eslint/restrict-template-expressions": ["error", { allowNumber: true }] },
  },
  {
    files: ["eslint.config.js"],
    extends: [js.configs.recommended, prettier],
    languageOptions: { globals: globals.node },
  },
]);
