import assert from "node:assert/strict";
import test from "node:test";
import { resolveConfig } from "vite";

test("Vite loads the maintained TypeScript configuration for dev and preview", async () => {
  const config = await resolveConfig({}, "serve");
  assert.ok(config.configFile.endsWith("vite.config.ts"));
  assert.equal(config.server.proxy["/api"], "http://127.0.0.1:8000");
  assert.equal(config.preview.proxy["/api"], "http://127.0.0.1:8000");
});
