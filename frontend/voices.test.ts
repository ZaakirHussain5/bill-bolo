import assert from "node:assert/strict";
import test from "node:test";
import { rankVoices, type VoiceLike } from "./src/voices.ts";

const voices: VoiceLike[] = [
  { name: "Alex", lang: "en-US", localService: true },
  { name: "Microsoft Heera", lang: "en-IN", localService: true },
  { name: "Google हिन्दी", lang: "hi-IN", localService: false },
  { name: "Google UK English Female", lang: "en-GB", localService: false },
];

test("Indian English prefers a natural Google voice over a generic local one", () => {
  const ranked = rankVoices(
    [...voices, { name: "Google en-IN Natural", lang: "en-IN", localService: false }],
    "en-IN",
  );
  assert.equal(ranked?.name, "Google en-IN Natural");
});

test("Hindi does not fall back to an English voice", () => {
  const ranked = rankVoices(voices, "hi-IN");
  assert.equal(ranked?.lang, "hi-IN");
});

test("an empty list has no voice", () => {
  assert.equal(rankVoices([], "en-IN"), null);
});
