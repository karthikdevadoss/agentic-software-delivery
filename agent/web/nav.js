// Canonical public engineering navigation (single source of truth).
//
// Root cause this file fixes: every public page previously hand-copied
// its own hardcoded <nav> block (8 independently-maintained copies:
// workbench/dashboard/usage/learn/triage/triage-b/triage-c/showcase.html)
// with no single canonical list -- they silently drifted, and "Role
// Showcase" was missing from all 6 core engineering pages entirely
// (never added to any of them, not merely dropped from one). This is
// the generalized architectural fix, not a one-off "add a missing <a>
// tag": every page now renders the SAME canonical destination set from
// this ONE array, so a future addition/removal/rename happens exactly
// once, here, and cannot drift again.
//
// Each page keeps its own <nav class="top-nav" id="top-nav"></nav>
// placeholder (empty) and includes <script src="/nav.js"></script>
// before </body> -- this script populates it on load, marking the
// current page (by real location.pathname, not a per-page hardcoded
// flag) with <strong>.

// AEQ-027 (2026-09-17): AEQ-024's nav unification silently reintroduced
// Learn into Workbench/Dashboard/Usage's nav, reversing a real, explicit
// Owner instruction (2026-09-13, see e2e/profile.spec.js's "Learn retired
// from top nav" describe block) that predates AEQ-024 and was never
// reconciled with it -- AEQ-024's own regression tests only asserted
// Learn's PRESENCE on the pages it was missing from, never checked
// whether it should still be ABSENT from these three. `hiddenOn` is the
// generalized fix: a destination can name the specific pages it must NOT
// appear on, keeping ONE canonical source (no per-page duplicate lists)
// while still honoring a real, narrower Owner decision.
// Sprint 14 (2026-09-29): the canonical recruiter-facing set. "/" is now a
// real home page rather than an alias for Workbench, so Home leads. Three
// destinations were deliberately removed from PUBLIC navigation:
//   * Learn and JD Match -- Owner decision, they become private/authenticated
//     tools; their public routes now 404 in production (see web_server.py's
//     PRIVATE_SURFACES_ENABLED gate). Implementation, datasets and tests are
//     all preserved.
//   * Dashboard -- de-emphasized, not deleted. It is the densest surface on
//     the site (3,470 words) and a poor second click for a recruiter; it stays
//     reachable as a deep link from Usage.
// `hiddenOn` is retained as a mechanism (no destination currently uses it)
// because removing it would delete the only per-page exclusion capability.
// 2026-12-09 (Owner-specified presentation cleanup): seven top-level entries
// in a fixed order, two of them groups. A group is { label, children } and
// renders as a native <details> menu (keyboard- and screen-reader-operable
// without extra script). Every route that left the top level is still served
// and still linked from the pages that referenced it: For Recruiters and
// Interviewer Brief (CV links), the Durable Agent case study (from Workbench
// and the home page) and the Customer App (from Workbench). Owner-only and
// internal pages (control plane, dashboard, applications, Learn, JD Match)
// are deliberately absent. Standing Interview keeps its BL-079 gate: the
// entry appears only when the server reports a loaded corpus.
const CANONICAL_NAV_DESTINATIONS = [
  { href: "/", label: "Overview" },
  { href: "/workbench", label: "Workbench" },
  { href: "/triage", label: "Incident Triage" },
  { href: "/ask-codebase", label: "Ask Codebase" },
  { href: "/eval", label: "Evals" },
  { label: "Usage & Cost", children: [
    { href: "/usage", label: "Usage" },
    { href: "/ai-usage", label: "AI Usage Intelligence" },
  ] },
  { label: "More", children: [
    { href: "/how-i-build", label: "How I Build" },
    { href: "/showcase/senior-java-ai-transformation", label: "Role Showcase" },
    { href: "/standing-interview", label: "Standing Interview",
      requiresEndpoint: "/api/standing-interview/status", requiresKey: "loaded" },
    { href: "/ai-radar", label: "AI Radar" },
    { href: "/build-story", label: "Build Story" },
  ] },
];

// Every link destination, groups expanded, in rendered order.
function flattenNav(entries = CANONICAL_NAV_DESTINATIONS) {
  const out = [];
  for (const e of entries) {
    if (e.children) out.push(...e.children);
    else out.push(e);
  }
  return out;
}

function _isCurrentPage(href, pathname) {
  if (href === pathname) return true;
  // Sprint 14: "/" is its own page now, so the old "/workbench" === "/"
  // aliasing rule is gone -- keeping it would bold Workbench while the
  // visitor is on Home. Triage's sub-scenarios still bold "Triage" as the
  // current top-level section, and the showcase slug bolds "Showcase".
  if (href === "/triage" && pathname.startsWith("/triage/")) return true;
  if (href.startsWith("/showcase/") && pathname.startsWith("/showcase/")) return true;
  if (href === "/usage" && pathname.startsWith("/usage/")) return true;
  return false;
}

function _isHiddenOnPage(hiddenOn, pathname) {
  if (!hiddenOn) return false;
  return hiddenOn.includes(pathname);
}

const _GROUP_CSS = `
.top-nav details.nav-group { position: relative; }
.top-nav details.nav-group > summary { cursor: pointer; list-style: none; font-size: .88rem; font-weight: 600;
  padding-bottom: .15rem; border-bottom: 2px solid transparent; }
.top-nav details.nav-group > summary::-webkit-details-marker { display: none; }
.top-nav details.nav-group > summary::after { content: " \u25BE"; font-size: .75em; }
.top-nav .nav-menu { position: absolute; top: calc(100% + .55rem); left: 0; z-index: 50; display: flex;
  flex-direction: column; gap: .6rem; min-width: 13rem; padding: .8rem .95rem; border-radius: 6px;
  border: 1px solid rgba(127,127,127,.35); box-shadow: 0 6px 18px rgba(0,0,0,.18); }
.top-nav details.nav-group:not([open]) .nav-menu { display: none; }
`;

function _injectGroupCss() {
  if (document.getElementById("nav-group-css")) return;
  const style = document.createElement("style");
  style.id = "nav-group-css";
  style.textContent = _GROUP_CSS;
  document.head.appendChild(style);
}

function _link(dest, pathname) {
  const a = document.createElement("a");
  a.href = dest.href;
  if (_isCurrentPage(dest.href, pathname)) {
    const strong = document.createElement("strong");
    strong.textContent = dest.label;
    a.appendChild(strong);
  } else {
    a.textContent = dest.label;
  }
  // A gated destination renders hidden and is only revealed once the server
  // confirms it can actually serve. Fail-closed: any error leaves it hidden.
  if (dest.requiresEndpoint) {
    a.hidden = true;
    a.dataset.navGated = "true";
    fetch(dest.requiresEndpoint)
      .then((r) => r.json())
      .then((s) => { if (s && s[dest.requiresKey]) a.hidden = false; })
      .catch(() => { /* stays hidden */ });
  }
  return a;
}

function renderCanonicalNav(containerId = "top-nav") {
  const container = document.getElementById(containerId);
  if (!container) return;
  const pathname = window.location.pathname;
  container.innerHTML = "";
  const groups = [];
  for (const entry of CANONICAL_NAV_DESTINATIONS) {
    if (_isHiddenOnPage(entry.hiddenOn, pathname)) continue;
    if (!entry.children) {
      container.appendChild(_link(entry, pathname));
      continue;
    }
    const group = document.createElement("details");
    group.className = "nav-group";
    const summary = document.createElement("summary");
    const current = entry.children.some((c) => _isCurrentPage(c.href, pathname));
    if (current) {
      const strong = document.createElement("strong");
      strong.textContent = entry.label;
      summary.appendChild(strong);
    } else {
      summary.textContent = entry.label;
    }
    group.appendChild(summary);
    const menu = document.createElement("div");
    menu.className = "nav-menu";
    for (const child of entry.children) menu.appendChild(_link(child, pathname));
    group.appendChild(menu);
    container.appendChild(group);
    groups.push(group);
  }
  if (!groups.length) return;
  _injectGroupCss();
  // Match each page's own nav colours instead of hard-coding one theme.
  const sample = container.querySelector(":scope > a");
  const linkColour = sample ? getComputedStyle(sample).color : "";
  let bg = getComputedStyle(document.body).backgroundColor;
  if (!bg || bg === "rgba(0, 0, 0, 0)" || bg === "transparent") {
    bg = getComputedStyle(document.documentElement).backgroundColor;
  }
  for (const g of groups) {
    if (linkColour) g.querySelector("summary").style.color = linkColour;
    g.querySelector(".nav-menu").style.background = bg || "#fff";
    // One open menu at a time.
    g.addEventListener("toggle", () => {
      if (!g.open) return;
      groups.forEach((o) => { if (o !== g) o.open = false; });
      // Keep the open menu inside the viewport on narrow screens.
      const menu = g.querySelector(".nav-menu");
      menu.style.left = "0px";
      const over = menu.getBoundingClientRect().right - (document.documentElement.clientWidth - 8);
      if (over > 0) menu.style.left = `${-over}px`;
    });
  }
  document.addEventListener("click", (ev) => {
    groups.forEach((g) => { if (g.open && !g.contains(ev.target)) g.open = false; });
  });
  document.addEventListener("keydown", (ev) => {
    if (ev.key === "Escape") groups.forEach((g) => { g.open = false; });
  });
}

if (typeof document !== "undefined") {
  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", () => renderCanonicalNav());
  } else {
    renderCanonicalNav();
  }
}

// Node/test environment (no `window`/`document`) exports for direct
// unit testing of the canonical list and current-page logic.
if (typeof module !== "undefined" && module.exports) {
  module.exports = { CANONICAL_NAV_DESTINATIONS, flattenNav, _isCurrentPage, _isHiddenOnPage, renderCanonicalNav };
}
