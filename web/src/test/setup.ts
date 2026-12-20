import "@testing-library/jest-dom/vitest";
import { cleanup } from "@testing-library/react";
import { afterEach } from "vitest";

// jsdom has no layout: the router's scroll restoration calls it
if (typeof window !== "undefined") window.scrollTo = () => undefined;
// …nor scrolling a row into view, as moving through a list with the keys does
if (typeof Element !== "undefined") Element.prototype.scrollIntoView = () => undefined;

afterEach(() => {
  cleanup();
});
