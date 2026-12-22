import test from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";

const loginPage = readFileSync(new URL("../src/app/login/page.tsx", import.meta.url), "utf8");
const api = readFileSync(new URL("../src/lib/api.ts", import.meta.url), "utf8");

test("Customer login exposes password and email verification-code methods", () => {
  assert.match(loginPage, /Email code/);
  assert.match(loginPage, /Send verification code/);
  assert.match(loginPage, /Verify &amp; sign in/);
  assert.match(loginPage, /customerRequestEmailCode/);
  assert.match(loginPage, /customerVerifyEmailCode/);
  assert.match(api, /\/auth\/customer\/email\/request-code\//);
  assert.match(api, /\/auth\/customer\/email\/verify-code\//);
});
