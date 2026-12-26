import { expect, it } from "vitest";

import { keptCaptures } from "@/lib/captures-kept";
import { queueShare } from "@/lib/shared-in";
import { serve } from "@/test/fakes";

const file = (name: string, type: string) =>
  Object.assign(new File(["x"], name, { type }), {
    arrayBuffer: () => Promise.resolve(new ArrayBuffer(1)),
  });

it("only queues what is shared, as outside material: its words once, and the pictures it can read", async () => {
  const fetch = serve({});
  const form = new FormData();
  form.set("title", "Museum trip");
  form.set("text", "Pay by Friday https://school.example/trip");
  form.set("url", "https://school.example/trip");
  form.append("pictures", file("trip.jpg", "image/jpeg"));
  form.append("pictures", file("form.pdf", "application/pdf"));

  await queueShare(form);

  const kept = await keptCaptures();
  expect(kept).toMatchObject([
    {
      kind: "text",
      source: "shared",
      text: "Museum trip\nPay by Friday https://school.example/trip",
    },
    { kind: "picture", source: "shared", mediaType: "image/jpeg" },
  ]);
  expect(fetch).not.toHaveBeenCalled();
});
