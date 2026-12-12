import "@testing-library/jest-dom/vitest";

import { cleanup } from "@testing-library/react";
import { afterEach } from "vitest";

afterEach(() => cleanup());

// jsdom has no layout; give SVGs a size so pointer maths in charts works.
Object.defineProperty(SVGElement.prototype, "getBoundingClientRect", {
  configurable: true,
  value: () => ({ left: 0, top: 0, width: 400, height: 132, right: 400, bottom: 132, x: 0, y: 0, toJSON: () => ({}) }),
});
