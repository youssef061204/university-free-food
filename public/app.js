// Kingston Free Food: renders data/events.json. No build step and no dependencies.
const TZ = "America/Toronto";
const REPO = document.querySelector('meta[name="repo"]')?.content || "";
const state = { kind: "all", campus: false, q: "", data: null };

const fmt = (opts) => new Intl.DateTimeFormat("en-CA", { timeZone: TZ, ...opts });
const dayKey = (d) => fmt({ year: "numeric", month: "2-digit", day: "2-digit" }).format(d);
const fmtDay = fmt({ weekday: "short", month: "short", day: "numeric" });
const fmtTime = fmt({ hour: "numeric", minute: "2-digit" });
const fmtWeekday = fmt({ weekday: "short" });
const fmtFull = fmt({ weekday: "short", month: "short", day: "numeric", hour: "numeric", minute: "2-digit" });

function bucket(l, now) {
  if (l.recurring) return "Always on: standing deals & resources";
  if (!l.start) return "Just posted (check the post for timing)";
  const s = new Date(l.start);
  const today = dayKey(now);
  const tomorrow = dayKey(new Date(now.getTime() + 864e5));
  const k = dayKey(s);
  if (k === today || (s < now && isNow(l, now))) return "Today";
  if (k === tomorrow) return "Tomorrow";
  const days = (s - now) / 864e5;
  return days < 7 ? "This week" : "Later";
}

function isNow(l, now) {
  if (!l.start || l.all_day) return false;
  const s = new Date(l.start);
  const e = l.end ? new Date(l.end) : new Date(s.getTime() + 2 * 36e5);
  return s - 30 * 6e4 <= now && now <= e;
}

function matches(l) {
  if (state.kind !== "all" && l.kind !== state.kind) return false;
  if (state.campus && !l.on_campus) return false;
  if (state.q) {
    const hay = [l.title, l.summary, l.location, l.organizer, l.source_label, ...(l.foods || [])].join(" ").toLowerCase();
    return state.q.toLowerCase().split(/\s+/).every((w) => hay.includes(w));
  }
  return true;
}

function gcalLink(l) {
  if (!l.start || l.recurring) return "";
  const s = new Date(l.start);
  const e = l.end ? new Date(l.end) : new Date(s.getTime() + (l.all_day ? 864e5 : 2 * 36e5));
  const z = (d) => d.toISOString().replace(/[-:]|\.\d{3}/g, "");
  const p = new URLSearchParams({ action: "TEMPLATE", text: l.title, dates: `${z(s)}/${z(e)}`,
    details: `${l.summary}\n\n${l.url}`, location: l.location || "Kingston, ON" });
  return `https://calendar.google.com/calendar/render?${p}`;
}

function chip(text, cls = "", href = "") {
  const el = document.createElement("span");
  el.className = `chip ${cls}`;
  if (href) {
    const a = Object.assign(document.createElement("a"), { href, target: "_blank", rel: "noopener", textContent: text });
    el.append(a);
  } else el.textContent = text;
  return el;
}

function renderCard(l, now) {
  const node = document.getElementById("card").content.firstElementChild.cloneNode(true);
  const when = node.querySelector(".when");
  if (l.recurring) {
    when.innerHTML = `<span class="d">Recurring</span><span class="t">${l.kind === "deal" ? "💸" : "🥫"}</span>`;
  } else if (l.start) {
    const s = new Date(l.start);
    when.innerHTML = `<span class="d"></span><span class="t"></span>`;
    when.querySelector(".d").textContent = fmtWeekday.format(s) + " " + s.toLocaleDateString("en-CA", { timeZone: TZ, day: "numeric" });
    when.querySelector(".t").textContent = l.all_day ? "All day" : fmtTime.format(s).replace(":00", "");
  } else {
    when.innerHTML = `<span class="d">Posted</span><span class="t">🆕</span>`;
  }
  if (isNow(l, now)) {
    node.classList.add("now");
    when.insertAdjacentHTML("beforeend", `<span class="badge">ON NOW</span>`);
  }
  const a = node.querySelector("h3 a");
  a.textContent = l.title;
  a.href = l.url || "#";
  const meta = [l.recurring, l.location, l.organizer].filter(Boolean);
  if (!l.recurring && l.start && !l.all_day) meta.unshift(fmtFull.format(new Date(l.start)));
  node.querySelector(".meta").textContent = meta.join(" · ");
  node.querySelector(".summary").textContent = l.summary;
  const chips = node.querySelector(".chips");
  chips.append(chip(l.kind === "deal" ? "Deal" : "Free", l.kind === "deal" ? "deal" : "free"));
  (l.foods || []).slice(0, 4).forEach((f) => chips.append(chip(f)));
  if (l.on_campus) chips.append(chip("On campus"));
  chips.append(chip(`via ${l.source_label}`, "src", l.url));
  const cal = gcalLink(l);
  if (cal) chips.append(chip("+ Calendar", "src", cal));
  node.querySelector(".why p").textContent = (l.reasons || []).join(" · ") || "—";
  return node;
}

function render() {
  const { data } = state;
  const list = document.getElementById("list");
  list.replaceChildren();
  if (!data) return;
  const now = new Date();
  const order = ["Today", "Tomorrow", "This week", "Later", "Just posted (check the post for timing)",
                 "Always on: standing deals & resources"];
  const groups = new Map(order.map((k) => [k, []]));
  data.listings.filter(matches).forEach((l) => groups.get(bucket(l, now)).push(l));

  let shown = 0;
  for (const [name, items] of groups) {
    if (!items.length) continue;
    const h = Object.assign(document.createElement("h2"), { className: "day", textContent: name });
    list.append(h, ...items.map((l) => renderCard(l, now)));
    shown += items.length;
  }
  if (!shown) {
    list.innerHTML = `<div class="empty"><strong>Nothing matches right now.</strong>
      Try clearing filters. New posts are collected every 3 hours.</div>`;
  }

  const upcoming = data.listings.filter((l) => !l.recurring && l.kind === "free_food");
  const nowCount = upcoming.filter((l) => isNow(l, now)).length;
  document.getElementById("stat").textContent = upcoming.length
    ? `${upcoming.length} free food ${upcoming.length === 1 ? "spot" : "spots"} coming up` + (nowCount ? `, ${nowCount} happening now 🔥` : "")
    : "No free food found in the latest scan. Standing deals are listed below.";
}

function renderSources(data) {
  const ul = document.getElementById("sources");
  ul.replaceChildren(...data.sources.map((s) => {
    const li = document.createElement("li");
    li.className = s.skipped ? "skip" : s.ok ? "ok" : "fail";
    const note = s.skipped ? `not configured (${s.skipped})` : s.ok ? `${s.fetched} checked, ${s.kept} listed` : "unavailable on the last run";
    li.innerHTML = `<span></span> <small></small>`;
    li.querySelector("span").textContent = s.label;
    li.querySelector("small").textContent = `— ${note}`;
    return li;
  }));
  const gen = new Date(data.generated_at);
  document.getElementById("updated").textContent = `Last updated ${fmtFull.format(gen).replace(/\.$/, "")}.`;
  if (REPO) {
    const tip = document.getElementById("tip");
    tip.href = `${REPO}/issues/new?title=${encodeURIComponent("Free food tip: ")}&labels=tip`;
    tip.hidden = false;
  }
}

document.querySelectorAll(".seg button").forEach((b) => b.addEventListener("click", () => {
  document.querySelectorAll(".seg button").forEach((x) => x.setAttribute("aria-checked", x === b));
  state.kind = b.dataset.kind;
  render();
}));
document.getElementById("campus").addEventListener("change", (e) => { state.campus = e.target.checked; render(); });
document.getElementById("q").addEventListener("input", (e) => { state.q = e.target.value.trim(); render(); });

fetch("data/events.json", { cache: "no-cache" })
  .then((r) => r.json())
  .then((data) => { state.data = data; renderSources(data); render(); })
  .catch(() => {
    document.getElementById("stat").textContent = "Couldn't load listings. Try refreshing.";
  });
setInterval(render, 60_000); // keep "on now" badges current
