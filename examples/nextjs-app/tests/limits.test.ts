import assert from "node:assert/strict";
import { test } from "node:test";

import { GET } from "../app/api/limits/route.ts";

const check = (query: string) => GET(new Request(`http://localhost/api/limits${query}`));

for (const [amount, allowed] of [["1", true], ["100000", true], ["100001", false], ["0", false]]) {
  test(`${amount} cents -> allowed: ${allowed}`, async () => {
    assert.deepEqual(await check(`?amountCents=${amount}`).json(), { allowed });
  });
}

for (const query of ["", "?amountCents=abc", "?amountCents=-1", "?amountCents=1.5"]) {
  test(`"${query}" is rejected`, () => {
    assert.equal(check(query).status, 400);
  });
}
