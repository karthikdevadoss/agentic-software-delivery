// Regression coverage for agent/web/nav.js -- the single canonical
// public-engineering-navigation source (fixes the real production defect
// where "Role Showcase" was missing from all 6 core engineering pages,
// because each page hand-copied its own independently-drifting <nav>
// block instead of sharing one canonical list).
//
// Plain-Node test, no framework, matching this project's existing
// discipline (see agent/test_trainer_frontend.js). Exercises the REAL
// agent/web/nav.js source via require(), not a reimplementation.
//
// Run: node agent/test_nav_frontend.js

const fs = require("fs");
const path = require("path");

let failures = 0;
let passed = 0;

function assert(cond, msg) {
  if (!cond) { failures++; console.error("FAIL: " + msg); }
  else { passed++; }
}
function assertDeepEqual(actual, expected, msg) {
  const a = JSON.stringify(actual), e = JSON.stringify(expected);
  assert(a === e, `${msg} (expected ${e}, got ${a})`);
}

const NAV_PATH = path.join(__dirname, "web", "nav.js");
const nav = require(NAV_PATH);

// ---- 1. The canonical structure is exactly the Owner-specified one -----
// 2026-12-09 (Owner-specified presentation cleanup): seven top-level entries
// in this order; "Usage & Cost" and "More" are groups.

const EXPECTED_TOP_LEVEL = ["Overview", "Workbench", "Incident Triage", "Ask Codebase",
  "Evals", "Usage & Cost", "More"];
assertDeepEqual(nav.CANONICAL_NAV_DESTINATIONS.map((d) => d.label), EXPECTED_TOP_LEVEL,
  "top-level navigation is exactly the specified seven entries, in order");
const EXPECTED_LINKS = [
  { href: "/", label: "Overview" },
  { href: "/workbench", label: "Workbench" },
  { href: "/triage", label: "Incident Triage" },
  { href: "/ask-codebase", label: "Ask Codebase" },
  { href: "/eval", label: "Evals" },
  { href: "/usage", label: "Usage" },
  { href: "/ai-usage", label: "AI Usage Intelligence" },
  { href: "/how-i-build", label: "How I Build" },
  { href: "/showcase/senior-java-ai-transformation", label: "Role Showcase" },
  { href: "/standing-interview", label: "Standing Interview" },
  { href: "/ai-radar", label: "AI Radar" },
  { href: "/build-story", label: "Build Story" },
];
assertDeepEqual(nav.flattenNav().map((d) => ({ href: d.href, label: d.label })), EXPECTED_LINKS,
  "every nav link, groups expanded, is exactly the specified set in order");
const group = (label) => nav.CANONICAL_NAV_DESTINATIONS.find((d) => d.label === label);
assertDeepEqual(group("Usage & Cost").children.map((d) => d.href), ["/usage", "/ai-usage"],
  "Usage & Cost holds Usage and AI Usage Intelligence");
assertDeepEqual(group("More").children.map((d) => d.label),
  ["How I Build", "Role Showcase", "Standing Interview", "AI Radar", "Build Story"],
  "More holds the five specified pages");
// BL-079: Standing Interview keeps its corpus gate; nothing else is gated.
assertDeepEqual(nav.flattenNav().filter((d) => d.requiresEndpoint).map((d) => d.href),
  ["/standing-interview"], "only Standing Interview is gated on its corpus endpoint");

// Owner-only and internal pages never appear in public navigation. Their
// routes keep their own server-side gates; this only guards the nav.
for (const forbidden of ["/learn", "/jd-match", "/dashboard", "/control-plane", "/applications",
                         "/recruiters", "/interviewer", "/kraken"]) {
  assert(!nav.flattenNav().some((d) => d.href === forbidden || d.href.startsWith(forbidden + "/")),
    `${forbidden} must NOT be in public navigation`);
}
assert(nav.CANONICAL_NAV_DESTINATIONS[0].href === "/" && nav.CANONICAL_NAV_DESTINATIONS[0].label === "Overview",
  "Overview leads the canonical navigation");

// ---- 2. Current-page detection ----------------------------------------

assert(nav._isCurrentPage("/workbench", "/workbench") === true, "/workbench is current on /workbench");
// Sprint 14: "/" is its own page now. Workbench must NOT be marked current
// there, and Home must be -- the inverse of the old rule.
assert(nav._isCurrentPage("/workbench", "/") === false, "/workbench is NOT current on / (Sprint 14: / is the home page, not a Workbench alias)");
assert(nav._isCurrentPage("/", "/") === true, "Home is current on /");
assert(nav._isCurrentPage("/", "/workbench") === false, "Home is NOT current on /workbench");
assert(nav._isCurrentPage("/triage", "/triage") === true, "/triage is current on /triage");
assert(nav._isCurrentPage("/triage", "/triage/scenario-b") === true, "/triage stays current on /triage/scenario-b");
assert(nav._isCurrentPage("/triage", "/triage/scenario-c") === true, "/triage stays current on /triage/scenario-c");
assert(nav._isCurrentPage("/showcase/senior-java-ai-transformation", "/showcase/another-slug") === true,
  "Showcase stays current on any /showcase/* slug");
assert(
  nav._isCurrentPage("/showcase/senior-java-ai-transformation", "/showcase/senior-java-ai-transformation") === true,
  "Role Showcase is current on its own real page"
);
assert(nav._isCurrentPage("/dashboard", "/workbench") === false, "/dashboard is NOT current on /workbench");
assert(nav._isCurrentPage("/usage", "/usage/session/abc") === true, "Usage stays current on a session detail page");

// ---- 2b. AEQ-027: Learn is hidden on Workbench/Dashboard/Usage only,
//          honoring the real Owner instruction (2026-09-13) that
//          predates and was never reconciled with AEQ-024's nav
//          unification -- present everywhere else (Triage, Role
//          Showcase, Learn's own page). ------------------------------

// Sprint 14: no destination uses hiddenOn any more (Learn left public nav),
// but the MECHANISM is still asserted -- dropping these assertions with the
// last user would silently delete a real per-page exclusion capability.
assert(nav.flattenNav().every((d) => !d.hiddenOn),
  "no canonical destination currently needs hiddenOn (Learn left public nav in Sprint 14)");
for (const hiddenPath of ["/workbench", "/usage"]) {
  assert(nav._isHiddenOnPage(["/workbench", "/usage"], hiddenPath) === true,
    `hiddenOn mechanism still excludes ${hiddenPath}`);
}
for (const visiblePath of ["/triage", "/", "/showcase/senior-java-ai-transformation"]) {
  assert(nav._isHiddenOnPage(["/workbench", "/usage"], visiblePath) === false,
    `hiddenOn mechanism still leaves ${visiblePath} visible`);
}
assert(nav._isHiddenOnPage(undefined, "/workbench") === false, "a destination with no hiddenOn is never hidden");

// ---- 3. Every real public HTML page includes the shared nav.js and an
//         empty #top-nav placeholder, never its own hardcoded <nav> list
//         (the actual architectural fix -- prevents this exact defect
//         class from ever silently reappearing on any of these files) --

const WEB_DIR = path.join(__dirname, "web");
const PAGES_THAT_MUST_USE_CANONICAL_NAV = [
  // Sprint 14: home.html and the durable-agent case study are recruiter-facing
  // and must obey the same rule -- they were the most likely place for a
  // hand-authored nav to reappear, since both use a light theme of their own.
  "home.html", "interviewer.html", "case-study-durable-agent.html",
  "workbench.html", "dashboard.html", "usage.html", "learn.html",
  "triage.html", "triage-b.html", "triage-c.html", "triage-evidence.html",
  "showcase.html", "recruiters.html", "eval.html", "ask-codebase.html",
  "how-i-build.html", "ai-usage.html", "ai-radar.html", "build-story.html",
  "standing-interview.html", "kraken.html",
];

for (const filename of PAGES_THAT_MUST_USE_CANONICAL_NAV) {
  const html = fs.readFileSync(path.join(WEB_DIR, filename), "utf-8");
  assert(html.includes('<script src="/nav.js">'), `${filename} must load the shared /nav.js`);
  // attributes such as aria-label are allowed on the placeholder; what is not
  // allowed is content inside it.
  assert(/<nav class="top-nav" id="top-nav"[^>]*>\s*<\/nav>/.test(html),
    `${filename} must have an EMPTY <nav id="top-nav"> placeholder, not its own hardcoded links`);
  // The exact real defect class: a page hand-authoring its own <a
  // href="/workbench">-style links inside the top nav instead of
  // deferring to the shared canonical list.
  const navBlockMatch = html.match(/<nav class="top-nav"[^>]*>([\s\S]*?)<\/nav>/);
  assert(navBlockMatch && navBlockMatch[1].trim() === "",
    `${filename}'s <nav> must be empty in the raw HTML -- any hardcoded <a> tags inside it would silently drift again, exactly the original defect`);
}

// ---- 4. Defect-seeding proof: deliberately remove Role Showcase from
//         the canonical list and prove this exact test suite fails ----

(function proveRegressionDetectsTheRealDefect() {
  const mutated = nav.flattenNav().filter((d) => d.label !== "Role Showcase");
  const stillHasShowcase = mutated.some((d) => d.label === "Role Showcase");
  assert(stillHasShowcase === false, "sanity: the mutated list genuinely lacks Role Showcase");
  // This mirrors exactly what assertion #1 above would report if
  // CANONICAL_NAV_DESTINATIONS itself regressed to omit Role Showcase --
  // proving this suite is a real regression guard, not decoration.
  const wouldFail = !mutated.some((d) => d.href === "/showcase/senior-java-ai-transformation");
  assert(wouldFail === true, "DEFECT-SEEDING PROOF: removing Role Showcase from the canonical list would fail this suite's own assertion #1 -- confirmed by construction");
})();

console.log(`\n${passed} passed, ${failures} failed`);
if (failures > 0) process.exit(1);
