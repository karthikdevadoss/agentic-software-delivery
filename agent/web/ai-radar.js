// AI radar page (2026-11-28). Renders /api/ai-radar with textContent only.
const BLOB = "https://github.com/karthikdevadoss/agentic-software-delivery/blob/master/";
const RING_TITLES = { adopt: "Adopt", trial: "Trial", assess: "Assess", hold: "Hold" };

function el(tag, cls, text) {
  const e = document.createElement(tag);
  if (cls) e.className = cls;
  if (text !== undefined && text !== null) e.textContent = String(text);
  return e;
}

function stat(value, label) {
  const d = el("div", "ar-stat");
  d.appendChild(el("b", "", value));
  d.appendChild(el("span", "", label));
  return d;
}

function card(e) {
  const c = el("article", `ar-card ar-${e.ring}`);
  c.appendChild(el("h3", "", e.name));
  const chips = el("div");
  chips.appendChild(el("span", "ar-chip", e.category));
  if (e.behind) chips.appendChild(el("span", "ar-chip warn", "newer release available"));
  if (e.review_due) chips.appendChild(el("span", "ar-chip warn", "review due"));
  c.appendChild(chips);
  c.appendChild(el("p", "", e.summary));
  if (e.package || e.npm) {
    const latest = e.latest && e.latest.version ? `${e.latest.version} (${e.latest.source})` : "unknown (registry not reachable)";
    const running = e.package ? (e.running || "not installed in production") : "developer tool, not part of the server";
    c.appendChild(el("p", "ar-meta", `Running: ${running} · Latest: ${latest}`));
  }
  c.appendChild(el("p", "ar-meta", `Reviewed ${e.last_reviewed}`));
  if (e.evidence && e.evidence.length) {
    const ev = el("div", "ar-ev");
    e.evidence.forEach((path) => {
      const a = el("a", "", `${path} →`);
      a.href = BLOB + path;
      ev.appendChild(a);
    });
    c.appendChild(ev);
  }
  return c;
}

async function main() {
  const strip = document.getElementById("ar-strip");
  try {
    const resp = await fetch("/api/ai-radar");
    const data = await resp.json();
    if (!resp.ok) throw new Error(data.error || resp.status);
    strip.textContent = "";
    ["adopt", "trial", "assess", "hold"].forEach((r) => strip.appendChild(stat(data.counts[r], `${RING_TITLES[r]}`)));
    strip.appendChild(stat(data.entries.filter((e) => e.behind).length, "Newer releases"));
    strip.appendChild(stat(data.reviews_due, "Reviews due"));
    document.getElementById("ar-checked").textContent =
      `Versions checked ${data.generated_at.replace("T", " ").replace("Z", " UTC")}. Each entry is reviewed at least every ${data.review_every_days} days.`;
    const rings = document.getElementById("ar-rings");
    ["adopt", "trial", "assess", "hold"].forEach((r) => {
      const sec = el("section", "ar-ring");
      sec.setAttribute("aria-label", RING_TITLES[r]);
      sec.appendChild(el("h2", "", RING_TITLES[r]));
      sec.appendChild(el("p", "", data.rings[r]));
      const grid = el("div", "ar-grid");
      data.entries.filter((e) => e.ring === r).forEach((e) => grid.appendChild(card(e)));
      sec.appendChild(grid);
      rings.appendChild(sec);
    });
  } catch (err) {
    strip.textContent = "";
    strip.appendChild(el("p", "ar-meta", `Could not load the radar: ${err.message}`));
  }
}

main();
