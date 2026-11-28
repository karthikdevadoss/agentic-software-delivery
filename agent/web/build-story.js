// Build story page (2026-11-28). Renders /build-story.json with textContent only.
const $ = (id) => document.getElementById(id);
const fmt = (n) => Number(n).toLocaleString("en-GB");
const MONTHS = { "2026-09": "Sep", "2026-10": "Oct", "2026-11": "Nov" };

function el(tag, cls, text) {
  const e = document.createElement(tag);
  if (cls) e.className = cls;
  if (text !== undefined && text !== null) e.textContent = String(text);
  return e;
}

function tile(value, label) {
  const d = el("div", "bs-tile");
  d.appendChild(el("b", "", value));
  d.appendChild(el("span", "", label));
  return d;
}

function row(table, cells, head) {
  const tr = el("tr");
  cells.forEach((c) => {
    const td = el(head ? "th" : "td", c.num ? "num" : "");
    if (c.node) td.appendChild(c.node); else td.textContent = c.text;
    tr.appendChild(td);
  });
  table.appendChild(tr);
}

function chart(weeks) {
  const box = $("bs-chart"), tip = $("bs-tip");
  const W = Math.max(box.clientWidth || 600, 260), H = 170, padB = 20, gap = 3;
  const max = Math.max(...weeks.map((w) => w.commits), 1);
  const bw = Math.max((W - 8) / weeks.length - gap, 2);
  const ns = "http://www.w3.org/2000/svg";
  const svg = document.createElementNS(ns, "svg");
  svg.setAttribute("viewBox", `0 0 ${W} ${H}`);
  svg.setAttribute("role", "img");
  svg.setAttribute("aria-label", `Commits per week, ${weeks.length} weeks, maximum ${max}`);
  const axis = document.createElementNS(ns, "line");
  axis.setAttribute("x1", 0); axis.setAttribute("x2", W); axis.setAttribute("y1", H - padB); axis.setAttribute("y2", H - padB);
  axis.setAttribute("class", "axis"); svg.appendChild(axis);
  weeks.forEach((w, i) => {
    const x = 4 + i * (bw + gap), h = ((H - padB - 6) * w.commits) / max;
    const bar = document.createElementNS(ns, "rect");
    bar.setAttribute("x", x); bar.setAttribute("y", H - padB - h); bar.setAttribute("width", bw);
    bar.setAttribute("height", Math.max(h, w.commits ? 1 : 0)); bar.setAttribute("rx", 2); bar.setAttribute("class", "bar");
    const hit = document.createElementNS(ns, "rect");
    hit.setAttribute("x", x); hit.setAttribute("y", 0); hit.setAttribute("width", bw + gap); hit.setAttribute("height", H - padB);
    hit.setAttribute("fill", "transparent");
    hit.addEventListener("mousemove", (e) => {
      tip.textContent = `${w.week}: ${w.commits} commits`; tip.hidden = false;
      tip.style.left = `${Math.min(e.clientX + 12, window.innerWidth - 160)}px`; tip.style.top = `${e.clientY + 12}px`;
    });
    hit.addEventListener("mouseleave", () => { tip.hidden = true; });
    svg.appendChild(bar); svg.appendChild(hit);
  });
  [[0, weeks[0].week, "start"], [W, weeks[weeks.length - 1].week, "end"]].forEach(([x, t, a]) => {
    const tx = document.createElementNS(ns, "text");
    tx.setAttribute("x", x); tx.setAttribute("y", H - 4); tx.setAttribute("text-anchor", a); tx.setAttribute("class", "lbl");
    tx.textContent = t; svg.appendChild(tx);
  });
  box.textContent = ""; box.appendChild(svg);
}

async function main() {
  try {
    const resp = await fetch("/build-story.json");
    const d = await resp.json();
    const g = d.git, s = d.source, pr = s.github_merged_prs, led = s.claude_code_ledger;
    const loc = Object.values(g.lines_by_language).reduce((a, b) => a + b, 0);
    $("bs-tiles").append(
      tile(fmt(g.commits), "Commits"), tile(fmt(g.active_days), "Days with commits"),
      tile(fmt(pr.count), "Merged pull requests"), tile(fmt(g.test_files), "Test files"),
      tile(`${Math.round(loc / 1000)}k`, "Lines (code + docs)"), tile(`${g.first_commit.slice(5)} → ${g.last_commit.slice(5)}`, "2026"));
    chart(g.commits_by_week);
    $("bs-chart-note").textContent = `Computed from git on ${s.as_of}. Lines by language: ` +
      Object.entries(g.lines_by_language).map(([k, v]) => `${k} ${fmt(v)}`).join(" · ") + ".";

    s.roles.forEach((r) => {
      const c = el("article", "bs-role");
      c.appendChild(el("h3", "", r.who)); c.appendChild(el("p", "", r.does));
      $("bs-roles").appendChild(c);
    });

    const t = $("bs-spend");
    row(t, [{ text: "What" }, { text: "Months" }, { text: "Per month", num: true }, { text: "Total", num: true }, { text: "Source" }], true);
    s.spend.subscriptions.forEach((x) => row(t, [
      { text: `${x.provider}: ${x.product}` }, { text: x.months.map((m) => MONTHS[m] || m).join(", ") },
      { text: `$${x.usd_per_month_min}–${x.usd_per_month_max}`, num: true },
      { text: `$${x.usd_per_month_min * x.months.length}–${x.usd_per_month_max * x.months.length}`, num: true },
      { node: el("span", "bs-src", x.source) }]));
    s.spend.api_topups.forEach((x) => row(t, [
      { text: `${x.provider}: ${x.what}` }, { text: MONTHS[x.month] || x.month }, { text: "one-off", num: true },
      { text: `€${x.amount}`, num: true }, { node: el("span", "bs-src", x.source) }]));
    const tot = d.spend_totals, per = d.per_merged_pr_usd;
    $("bs-spend-total").textContent = `Subscriptions in total: $${fmt(tot.subscriptions_usd_min)}–${fmt(tot.subscriptions_usd_max)} ` +
      `over three months, about $${per.min}–${per.max} per merged pull request (${per.basis}).`;
    $("bs-currency").textContent = s.spend.currency_note;

    const L = $("bs-ledger");
    row(L, [{ text: "Measure" }, { text: "Value", num: true }], true);
    [["Sessions recorded", fmt(led.sessions)], ["Period recorded", `${led.recorded_from} to ${led.recorded_to}`],
     ["Output tokens", fmt(led.output_tokens)], ["Cached input read", fmt(led.cache_read_tokens)],
     ["Cache writes", fmt(led.cache_write_tokens)], ["Uncached input", fmt(led.input_tokens_uncached)],
     [`Value at API list price (${led.priced_records} of ${led.usage_records} records priced)`, `at least $${fmt(led.api_list_price_usd_priced_records)}`]]
      .forEach(([k, v]) => row(L, [{ text: k }, { text: v, num: true }]));
    $("bs-ledger-gaps").textContent = `${led.gaps} Subscription usage valued at list price is what it would cost through the API, not money paid. Source: ${led.source}.`;

    s.rework.forEach((r) => {
      const li = el("li");
      const b = el("b"); const a = el("a", "", r.title); a.href = r.link; b.appendChild(a);
      li.appendChild(b); li.appendChild(el("span", "", `${r.date} · ${r.what}`));
      $("bs-rework").appendChild(li);
    });
  } catch (e) {
    $("bs-tiles").textContent = `Could not load the build story: ${e.message}`;
  }
}

main();
