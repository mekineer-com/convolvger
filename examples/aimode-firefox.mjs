#!/usr/bin/env node
// Optional renderer for Firefox with Agent Browse. Use a new session per export.
import { execFileSync } from "node:child_process";
import { randomUUID } from "node:crypto";
import { readFileSync } from "node:fs";

const url = process.argv[2];
if (!/^https:\/\/(share\.google\/aimode\/[\w-]+\/?|www\.google\.com\/search\?smstk=[\w%-]+&smstidx=\d+&udm=50)$/.test(url)) {
  console.error("Expected a Google AI Mode share URL.");
  process.exit(1);
}
const capture = readFileSync(new URL("../src/convolvger/providers/aimode/capture.js", import.meta.url), "utf8");
const script = `
  try {
    await page.goto(${JSON.stringify(url)}, {timeout: 20000});
    const read = ${capture};
    let previous;
    for (let i = 0; i < 35; i++) {
      const snapshot = await page.evaluate(read);
      if (snapshot?.content && snapshot.content === previous) return previous;
      previous = snapshot?.content;
      await sleep(500);
    }
    throw Error("No complete AI Mode thread. Check the share in Firefox.");
  } finally {
    await page.close();
  }
`;
try {
  execFileSync("browse-firefox", ["exec", "--session", randomUUID(), script], {stdio:"inherit"});
} catch (error) {
  if (error.code === "ENOENT") console.error("Install Agent Browse for Firefox first.");
  process.exit(1);
}
