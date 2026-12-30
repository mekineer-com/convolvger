#!/usr/bin/env node
// Optional renderer for Firefox with Agent Browse. Use a new session per export.
import { execFileSync } from "node:child_process";
import { randomUUID } from "node:crypto";
import { existsSync, readFileSync } from "node:fs";
import { homedir } from "node:os";
import { join } from "node:path";
import { fileURLToPath } from "node:url";

const [, , url, api] = process.argv;
const uuid = "[0-9a-fA-F]{8}(?:-[0-9a-fA-F]{4}){3}-[0-9a-fA-F]{12}";
const elicitShare = new RegExp(String.raw`^https://elicit\.com/agent/(${uuid})/?\?share_ref=(${uuid})$`);
const elicit = api === undefined && elicitShare.test(url);
const valid = api
  ? /^https:\/\/(claude\.ai\/share|www\.perplexity\.ai\/(?:search|session))\/[\w.-]+$/.test(url)
  : elicit || /^https:\/\/(share\.google\/aimode\/[\w-]+\/?|www\.google\.com\/search\?smstk=[\w%-]+&smstidx=\d+&udm=50)$/.test(url);
if (!valid || (api && new URL(url).origin !== new URL(api).origin)) {
  console.error("Expected a supported share URL and a matching source.");
  process.exit(1);
}
const provider = elicit ? "elicit" : "aimode";
const capture = api ? "null" : readFileSync(new URL(`../src/convolvger/providers/${provider}/capture.js`, import.meta.url), "utf8");
const script = `
  async function captureShare() {
    const url = ${JSON.stringify(url)};
    const api = ${JSON.stringify(api)};
    const elicit = ${elicit};
    // Include time spent waiting for the invisible profile and starting Firefox.
    const pollUntil = Math.min(Date.now() + 43000, ${Date.now() + 43000});
    try {
      await page.goto(url, {timeout: elicit ? 40000 : 20000});
    } catch (error) {
      // Perplexity may replace its own initial navigation.
      if (!api || !/navigation_aborted|interrupted/i.test(String(error))) throw error;
    }
    if (api) {
      await page.waitForFunction(origin => location.origin === origin, new URL(url).origin, {timeout: 5000});
      return await page.evaluate(async endpoint => {
        if (new URL(endpoint).origin !== location.origin) throw Error("Share changed sites.");
        const response = await fetch(endpoint, {redirect: "error", signal: AbortSignal.timeout(15000)});
        if (!response.ok) throw Error("Could not read the share: HTTP " + response.status);
        const text = await response.text();
        if (text.trimStart().startsWith("<")) throw Error("Expected a conversation, got a web page instead.");
        return text;
      }, api);
    }
    const read = ${capture};
    const identity = value => ${elicitShare}.exec(value)?.slice(1).join(":").toLowerCase();
    let previous, lastError;
    for (let i = 0; elicit ? Date.now() < pollUntil : i < 35; i++) {
      const snapshot = await page.evaluate(read, pollUntil - 1000);
      if (snapshot?.error) lastError = snapshot.error;
      if (elicit && snapshot?.content) {
        if (identity(snapshot.url) !== identity(url)) throw Error("The page is not the requested Elicit share.");
        // A second capture would reopen every citation panel.
        return snapshot.content;
      }
      if (snapshot?.content && snapshot.content === previous) return previous;
      previous = snapshot?.content;
      await sleep(500);
    }
    throw Error(lastError || "No complete ${elicit ? "Elicit" : "AI Mode"} thread. Check the share in Firefox.");
  }
  // Leave the tab time to close before Agent Browse terminates the script.
  let timer;
  try {
    const deadline = new Promise((_, reject) => {
      timer = setTimeout(() => reject(Error("Share capture timed out.")), 45000);
    });
    return await Promise.race([captureShare(), deadline]);
  } finally {
    clearTimeout(timer);
    if (page.tabId != null) {
      await page.close().catch(error => console.warn("Could not close the share tab:", String(error)));
    }
  }
`;
const profile = join(homedir(), ".local/share/convolvger/firefox");
const args = ["exec", "--session", randomUUID(), "--timeout", "50000", script];
try {
  const options = {stdio: "inherit", timeout: 55000};
  if (process.platform === "linux" && existsSync(profile) && process.env.BROWSE_FIREFOX_NO_LAUNCH !== "1") {
    const launcher = fileURLToPath(new URL("firefox-xvfb.sh", import.meta.url));
    execFileSync("sh", [launcher, profile, ...args], options);
  } else {
    // The page.close() above still has to run if the caller presses Ctrl+C.
    execFileSync("browse-firefox", args, {...options, detached: true});
  }
} catch (error) {
  if (error.code === "ENOENT") console.error("Install Agent Browse for Firefox first.");
  process.exit(1);
}
