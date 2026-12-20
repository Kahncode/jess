import js from "@eslint/js";
import prettier from "eslint-config-prettier";
import react from "eslint-plugin-react";
import reactHooks from "eslint-plugin-react-hooks";
import reactRefresh from "eslint-plugin-react-refresh";
import { defineConfig, globalIgnores } from "eslint/config";
import globals from "globals";
import tseslint from "typescript-eslint";

export default defineConfig([
  // design/ is the design system's own (scripts/design_system.py); public/ is copied as it is
  globalIgnores(["dist", "design", "public"]),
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
