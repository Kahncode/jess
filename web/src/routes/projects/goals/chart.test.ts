import { expect, it } from "vitest";

import { roundValues } from "./chart";

it.each([
  [
    [4, 10],
    [0, 5, 10],
  ],
  [
    [900, 6000],
    [0, 2000, 4000, 6000],
  ],
  [
    [82, 75],
    [75, 77.5, 80, 82.5],
  ],
  [[0, 0], [0]],
  [
    [-2, 3],
    [-2, 0, 2, 4],
  ],
])("puts round values beside %j", (shown, values) => {
  expect(roundValues(shown)).toEqual(values);
});
