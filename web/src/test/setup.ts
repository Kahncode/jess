import "@testing-library/jest-dom/vitest";
import "fake-indexeddb/auto";
import { cleanup } from "@testing-library/react";
import { IDBFactory } from "fake-indexeddb";
import { afterEach, beforeEach } from "vitest";

// IndexedDB, which jsdom lacks: an empty one for each test
beforeEach(() => {
  globalThis.indexedDB = new IDBFactory();
});

// jsdom has no layout: the router's scroll restoration calls it
if (typeof window !== "undefined") window.scrollTo = () => undefined;
// …nor scrolling a row into view, as moving through a list with the keys does
if (typeof Element !== "undefined") Element.prototype.scrollIntoView = () => undefined;

afterEach(() => {
  cleanup();
  // The undo line outlives a reload, not a test
  if (typeof sessionStorage !== "undefined") sessionStorage.clear();
});
