import { review } from "./review.js";
import { plan, suggest } from "./budget.js";
import {
  $,
  api,
  t,
  locale,
  btn,
  icon,
  esc,
  toast,
  fail,
  num,
} from "./common.js";

const dialog = $("dialog");
dialog.onclick = (e) => {
  if (e.target === dialog) dialog.close();
};
dialog.onclose = () => dialog.replaceChildren();
function show(title, contents, wide = false) {
  dialog.className = wide ? "wide" : "";
  dialog.innerHTML = `<section><div class="row heading"><h2 dir="auto" id="modal-title">${esc(title)}</h2>${btn("close", "x", t("Close"))}</div>${contents}</section>`;
  $("close").onclick = () => dialog.close();
  dialog.showModal();
}
export const duration = (n) =>
  [
    Math.floor(n / 3600) || null,
    Math.floor((n % 3600) / 60),
    Math.floor(n % 60),
  ]
    .filter((x) => x !== null)
    .map((x, i) => (i ? String(x).padStart(2, "0") : x))
    .join(":");
export const date = (n) =>
  new Date(n * 1000).toLocaleDateString(locale, {
    month: "short",
    day: "numeric",
    year: "numeric",
  });
export function settings(c) {
  const rows = [
    ["Reelvault", "v" + c.version],
    [t("Storage"), c.storage],
    [t("Quality ladder"), c.ladder.join(" · ")],
    [t("Device limit"), c.max_sessions || "∞"],
    [t("Watermark"), c.watermark ? t("On") : t("Off")],
    [t("Plugins"), c.plugins.join(", ") || t("None")],
  ];
  show(
    t("Server details"),
    rows
      .map(
        ([k, v]) => `<div class="row setting">${k}<bdi>${esc(v)}</bdi></div>`,
      )
      .join("") +
      `<a href="/docs" target="_blank" rel="noopener">${t("API docs")} ↗</a>`,
  );
}
export async function preview(v, c) {
  const p = await api(
    "/v1/videos/" + v.id + "/playback?ttl=1800&watermark=preview",
    { method: "POST" },
  );
  review(v, new URL(p.embed_url).pathname, show, duration, (at) =>
    share(v, c, at),
  );
}
export function share(v, c, at = "") {
  show(
    t("Share video"),
    `<p dir="auto">${esc(v.title)}</p>
 <form id="share">
 <label>${t("Viewer ID (optional)")}<input name="viewer" maxlength="64" dir="auto"></label>
 ${c.watermark ? `<label>${t("Watermark (optional)")}<input name="watermark" maxlength="80" dir="auto"></label>` : ""}
 ${plan(v)}
 <div class="pair"><label>${t("Start at (seconds)")}<input type="number" step="any" min="0" max="${Math.max(0, v.duration - 0.01)}" id="start" placeholder="0" value="${at}"></label>
 <label>${t("Lifetime in seconds")}<input name="ttl" type="number" min="30" required max="${c.max_ttl}" value="${Math.max(30, Math.min(c.default_ttl, c.max_ttl))}"></label></div>
 <button class="primary">${icon("share-2")}${t("Create link")}</button></form><div id="output"></div>`,
  );
  suggest(v);
  $("share").oninput = () => $("output").replaceChildren();
  $("share").onsubmit = async (e) => {
    e.preventDefault();
    const out = $("output");
    out.replaceChildren();
    try {
      const query = new URLSearchParams(new FormData(e.target));
      const start = $("start").value;
      const p = await api("/v1/videos/" + v.id + "/playback?" + query, {
        method: "POST",
      });
      if (start) p.embed_url += "#t=" + Number(start);
      const links = [
        [t("Player"), p.embed_url],
        ["HLS", p.hls_url],
        [
          t("Embed code"),
          `<iframe src="${p.embed_url}" style="width:100%;aspect-ratio:16/9;border:0" allowfullscreen></iframe>`,
        ],
      ];
      out.innerHTML =
        links
          .map(
            ([k, val]) =>
              `<label>${k}<div class="row"><input readonly dir="ltr" value="${esc(val)}"><button type="button" aria-label="${t("Copy")}">${icon("copy")}</button></div></label>`,
          )
          .join("") +
        `<small>${t("Expires")} · ${new Date(p.expires_at * 1000).toLocaleString(locale)}</small>`;
      out.querySelectorAll("button").forEach(
        (b) =>
          (b.onclick = async () => {
            const input = b.previousElementSibling;
            input.select();
            try {
              await navigator.clipboard.writeText(input.value);
              toast(t("Copied"));
            } catch {
              toast(t("Copy the selected text"));
            }
          }),
      );
    } catch (err) {
      out.textContent = err.message;
    }
  };
}
export async function stats(v, c) {
  const url = "/v1/videos/" + v.id;
  const s = await api(url + "/stats");
  const kpis = [
    [t("Plays"), num(s.plays)],
    [t("Viewers"), num(s.unique_viewers)],
    [t("Watch time"), duration(s.watch_seconds)],
    [t("Live"), num(s.live_now)],
    [t("Blocked"), num(s.blocked_sessions)],
  ];
  const headings = [
    t("Viewer"),
    t("Watched"),
    t("Position"),
    t("IPs"),
    t("Last seen"),
  ];
  show(
    t("Analytics") + " · " + v.title,
    `<div class="kpis">${kpis.map(([k, val]) => `<div><strong>${val}</strong>${k}</div>`).join("")}</div>
 ${s.viewers.length ? `<div class="scroll"><table><thead><tr>${headings.map((h) => `<th>${h}</th>`).join("")}</tr></thead><tbody>${s.viewers.map((r) => `<tr><td>${esc(r.viewer)}</td><td>${duration(r.watched)}</td><td>${duration(r.furthest)}</td><td>${num(r.ips)}</td><td>${date(r.last_seen)}</td></tr>`).join("")}</tbody></table></div>` : t("No identified viewers")}
 <div id="reports">${c.reports.map((r) => `<button class="outline" data-id="${r.id}">${icon("download")}${esc(locale === "fa" ? r.fa : r.title)} · JSON</button>`).join("")}</div>`,
    true,
  );
  $("reports").onclick = async (e) => {
    const id = e.target.closest("button")?.dataset.id;
    if (!id) return;
    try {
      const result = await api(url + "/reports/" + id);
      const a = document.createElement("a");
      a.download = v.id + "-" + id + ".json";
      a.href = URL.createObjectURL(
        new Blob([JSON.stringify(result, null, 2)], {
          type: "application/json",
        }),
      );
      a.click();
      setTimeout(() => URL.revokeObjectURL(a.href), 10000);
    } catch (err) {
      fail(err);
    }
  };
}
