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
// 2026-12-09 (Owner brief "Interview Readiness -- Final Portfolio
// Presentation Cleanup", section 2): the primary navigation is now exactly
//   Overview, Workbench, Incident Triage, Ask Codebase, Evals,
//   Usage & Cost (Usage, AI Usage Intelligence), More (How I Build,
//   Role Showcase, Standing Interview, AI Radar, Build Story).
// This supersedes the earlier nav decisions recorded above (Usage, Showcase
// and Standing Interview out; For Recruiters and Interviewer Brief in). No
// page or route was removed: /recruiters, /interviewer, /kraken and every
// other page stay reachable by direct link exactly as before.
// A destination with `children` renders as a dropdown group; its children are
// ordinary destinations. Standing Interview keeps the existing fail-closed
// gated-entry mechanism (requiresEndpoint/requiresKey): it is revealed only
// once /api/standing-interview/status confirms the instance can answer.
const CANONICAL_NAV_DESTINATIONS = [
  { href: "/", label: "Overview" },
  { href: "/workbench", label: "Workbench" },
  { href: "/triage", label: "Incident Triage" },
  { href: "/ask-codebase", label: "Ask Codebase" },
  { href: "/eval", label: "Evals" },
  { label: "Usage & Cost", children: [
    { href: "/usage", label: "Usage" },
    // Public visitors see fictional demo data only; live data is owner-only
    // (enforced server-side in agent/usage_intel/access.py).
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

// Every leaf destination (top-level links and dropdown children), in order.
function flattenNavDestinations(list = CANONICAL_NAV_DESTINATIONS) {
  const out = [];
  for (const d of list) {
    if (d.children) out.push(...d.children);
    else out.push(d);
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
  // /usage/session/<id> is a view inside Usage.
  if (href === "/usage" && pathname.startsWith("/usage/")) return true;
  return false;
}

function _isHiddenOnPage(hiddenOn, pathname) {
  if (!hiddenOn) return false;
  return hiddenOn.includes(pathname);
}

function _labelInto(el, label, current) {
  if (current) {
    const strong = document.createElement("strong");
    strong.textContent = label;
    el.appendChild(strong);
  } else {
    el.textContent = label;
  }
}

function _renderLink(dest, pathname) {
  const a = document.createElement("a");
  a.href = dest.href;
  const current = _isCurrentPage(dest.href, pathname);
  if (current) a.setAttribute("aria-current", "page");
  // A gated destination renders hidden and is only revealed once the server
  // confirms it can actually serve. Fail-closed: any error leaves it hidden.
  if (dest.requiresEndpoint) {
    a.textContent = dest.label;
    a.hidden = true;
    a.dataset.navGated = "true";
    fetch(dest.requiresEndpoint)
      .then((r) => r.json())
      .then((s) => { if (s && s[dest.requiresKey]) a.hidden = false; })
      .catch(() => { /* stays hidden */ });
    return a;
  }
  _labelInto(a, dest.label, current);
  return a;
}

// Dropdown styling is injected once, here, so every page (light and dark
// themes, each with its own stylesheet) gets the same behaviour without a
// per-page CSS copy. Colours are not hard-coded: the trigger and the panel
// borrow the page's own computed nav-link colour and background at render
// time, so each page keeps its existing look.
const _NAV_GROUP_CSS = `
.top-nav .nav-group { position: relative; }
.top-nav .nav-group > summary { list-style: none; cursor: pointer; font-size: .88rem; font-weight: 600;
  padding-bottom: .15rem; border-bottom: 2px solid transparent; white-space: nowrap; }
.top-nav .nav-group > summary::-webkit-details-marker { display: none; }
.top-nav .nav-group > summary::after { content: " \\25BE"; font-size: .75em; opacity: .75; }
.top-nav .nav-group > summary strong { font-weight: 700; padding-bottom: .15rem; border-bottom: 2px solid currentColor; }
.top-nav .nav-group > summary:focus-visible { outline: 2px solid currentColor; outline-offset: 2px; }
.top-nav .nav-menu { position: absolute; top: calc(100% + .45rem); left: 0; z-index: 50; min-width: 13rem;
  display: flex; flex-direction: column; gap: .15rem; padding: .45rem .3rem; border: 1px solid;
  border-color: color-mix(in srgb, currentColor 22%, transparent); border-radius: 6px;
  box-shadow: 0 8px 24px rgba(0,0,0,.18); }
.top-nav .nav-menu a { display: block; padding: .4rem .65rem; border-bottom: 0 !important; white-space: nowrap; }
.top-nav .nav-menu a[hidden] { display: none; }
.top-nav .nav-menu.nav-menu-flip { left: auto; right: 0; }
.top-nav .nav-group:not([open]) > .nav-menu { display: none; }
`;

function _ensureGroupStyles() {
  if (document.getElementById("nav-group-styles")) return;
  const style = document.createElement("style");
  style.id = "nav-group-styles";
  style.textContent = _NAV_GROUP_CSS;
  document.head.appendChild(style);
}

function _opaqueBackground(el) {
  for (let n = el; n && n.nodeType === 1; n = n.parentElement) {
    const bg = getComputedStyle(n).backgroundColor;
    if (bg && bg !== "transparent" && !/rgba\([^)]*,\s*0\)$/.test(bg)) return bg;
  }
  return "#ffffff";
}

function _renderGroup(group, pathname) {
  const details = document.createElement("details");
  details.className = "nav-group";
  const summary = document.createElement("summary");
  const current = group.children.some((c) => _isCurrentPage(c.href, pathname));
  _labelInto(summary, group.label, current);
  details.appendChild(summary);
  const menu = document.createElement("div");
  menu.className = "nav-menu";
  menu.setAttribute("aria-label", group.label);
  for (const child of group.children) {
    if (_isHiddenOnPage(child.hiddenOn, pathname)) continue;
    menu.appendChild(_renderLink(child, pathname));
  }
  details.appendChild(menu);
  return details;
}

function _closeGroups(container, except) {
  container.querySelectorAll("details.nav-group[open]").forEach((d) => { if (d !== except) d.open = false; });
}

function renderCanonicalNav(containerId = "top-nav") {
  const container = document.getElementById(containerId);
  if (!container) return;
  const pathname = window.location.pathname;
  container.innerHTML = "";
  let hasGroups = false;
  for (const dest of CANONICAL_NAV_DESTINATIONS) {
    if (_isHiddenOnPage(dest.hiddenOn, pathname)) continue;
    if (dest.children) {
      hasGroups = true;
      container.appendChild(_renderGroup(dest, pathname));
    } else {
      container.appendChild(_renderLink(dest, pathname));
    }
  }
  if (!hasGroups) return;
  _ensureGroupStyles();
  // Match the page's own link colour and background.
  const sample = container.querySelector(":scope > a");
  const linkColour = sample ? getComputedStyle(sample).color : "";
  const panelBg = _opaqueBackground(container);
  container.querySelectorAll("details.nav-group").forEach((d) => {
    const summary = d.querySelector("summary");
    if (linkColour) summary.style.color = linkColour;
    const menu = d.querySelector(".nav-menu");
    menu.style.background = panelBg;
    if (linkColour) menu.style.color = linkColour;
    const strong = summary.querySelector("strong");
    const activeSample = container.querySelector(":scope > a strong");
    if (strong) strong.style.color = activeSample ? getComputedStyle(activeSample).color : "var(--accent)";
    // One group open at a time.
    d.addEventListener("toggle", () => {
      if (!d.open) return;
      _closeGroups(container, d);
      // Keep the panel on screen: anchor it to the right edge of its trigger
      // only when opening it left-aligned would overflow the viewport.
      menu.classList.remove("nav-menu-flip");
      if (menu.getBoundingClientRect().right > document.documentElement.clientWidth - 4) {
        menu.classList.add("nav-menu-flip");
      }
    });
  });
  if (!container.dataset.navGroupsWired) {
    container.dataset.navGroupsWired = "true";
    document.addEventListener("click", (e) => { if (!container.contains(e.target)) _closeGroups(container); });
    document.addEventListener("keydown", (e) => {
      if (e.key !== "Escape") return;
      const open = container.querySelector("details.nav-group[open]");
      if (open) { open.open = false; open.querySelector("summary").focus(); }
    });
  }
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
  module.exports = { CANONICAL_NAV_DESTINATIONS, flattenNavDestinations, _isCurrentPage, _isHiddenOnPage, renderCanonicalNav };
}
