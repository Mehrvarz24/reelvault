import { $, api, t, btn, icon, esc, toast, fail, rtl, num } from "./common.js";
import * as transfers from "./transfers.js";
import { date, duration, share, preview, stats, settings } from "./dialogs.js";

const base = document.body.dataset.library;
const brand =
  '<div class="brand" dir="ltr"><img src="/static/studio/logo.svg" alt="">Reelvault</div>';
const art = '<img class="art" src="/static/studio/stack.svg" alt="">';
import { preferences, bindPreferences } from "./preferences.js";
const limit = 12;
let config,
  filter = "",
  q = "",
  offset = 0,
  timer,
  generation = 0,
  tab = "library",
  list = localStorage.rv_view === "list";

localStorage.removeItem("rv_key");
function login() {
  $("root").innerHTML = `<main class="welcome"><div class="panel">
 <aside>${brand}<div class="orbits">${art}</div><div class="tagline"><h1>${t("Your videos, on your server.")}</h1><p>${t("Upload, stream and share with expiring links.")}</p></div></aside>
 <section>${preferences()}<form id="login"><div class="tile">${icon("lock-keyhole")}</div>
 <h1>${t("Sign in to Studio")}</h1>
 <p>${t("Use your API key to manage your video library.")}</p>
 <label>${t("API key")}<div class="field">${icon("key-round")}<input id="key" dir="ltr" type="password" placeholder="REELVAULT_API_KEY" required autocomplete="current-password"></div></label>
 <button class="primary">${t("Sign in")}${icon(rtl ? "arrow-left" : "arrow-right")}</button>
 <small id="error" role="alert"></small></form><small>${t("Your key stays in this tab until you sign out or close it.")}</small></section>
 </div></main>`;
  bindPreferences(() => {
    const key = $("key").value;

    login();
    $("key").value = key;
  });
  $("login").onsubmit = async (e) => {
    e.preventDefault();
    const key = $("key").value.trim();
    try {
      config = await api("/v1/config", { key });
      sessionStorage.rv_key = key;
      boot();
    } catch (err) {
      $("error").textContent = err.message;
    }
  };
}
function boot() {
  studio();
  transfers
    .init(updateJobs, () => {
      offset = 0;
      load();
      toast(t("Upload complete. Conversion queued."));
    })
    .catch(fail);
}
function studio() {
  $("root").innerHTML = `
 <header><div class="container row">${brand}
 <nav><button id="library">${icon("library-big")}${t("Library")}</button>
 <button id="transfers">${icon("cloud-upload")}${t("Uploads")}<span id="badge"></span></button></nav>
 <div class="row tools">${preferences()}${btn("settings", "settings-2", t("Server details"))}${btn("logout", "log-out", t("Sign out"))}</div></div></header>
 <main class="container">
 <div class="row page-title"><h1 id="title"></h1><div class="row">${btn("refresh", "refresh-cw", t("Refresh"), "outline")}<button class="primary" id="upload">${icon("upload")}${t("Upload video")}</button></div></div>
 <input id="files" type="file" multiple accept="video/*" hidden>
 <button class="banner" id="drop">${art}<div><h2>${t("Drop videos here or")} <u>${t("browse files")}</u></h2>
 <p>${t("Resumable uploads")} · ${t("Up to")} <bdi dir="ltr">${num(config.max_upload_mb)} MB</bdi> ${t("per file")}</p></div></button>
 <div id="jobs"></div>
 <section id="collection">
 <div class="row toolbar">
 <div class="filters" id="filters"></div>
 <div class="row searchtools"><label class="field">${icon("search")}<input id="search" type="search" value="${esc(q)}" placeholder="${t("Search title or ID")}" aria-label="${t("Search")}"></label>
 <div class="switch">${btn("grid", "layout-grid", t("Grid"))}${btn("list", "list", t("List"))}</div></div></div>
 <div id="cards"></div><div id="pages"></div>
 </section>
 <footer class="row"><span><i></i>${t("Connected")} · ${esc(config.storage)}</span><bdi>Reelvault v${esc(config.version)}</bdi></footer>
 </main>`;
  $("logout").onclick = () => {
    sessionStorage.removeItem("rv_key");
    location.reload();
  };
  $("settings").onclick = () => settings(config);
  bindPreferences(() => {
    studio();
  });
  $("refresh").onclick = () => {
    if (tab === "library") load();
    else location.reload();
  };
  $("upload").onclick = $("drop").onclick = () => $("files").click();
  const drop = $("drop");
  drop.ondragover = (e) => {
    e.preventDefault();
    drop.classList.add("over");
  };
  drop.ondragleave = () => drop.classList.remove("over");
  drop.ondrop = (e) => {
    e.preventDefault();
    drop.classList.remove("over");
    transfers.add([...e.dataTransfer.files], config.max_upload_mb);
  };
  $("files").onchange = (e) => {
    transfers.add([...e.target.files], config.max_upload_mb);
    e.target.value = "";
  };
  $("library").onclick = () => {
    tab = "library";
    changeTab();
  };
  $("transfers").onclick = () => {
    tab = "transfers";
    changeTab();
  };
  $("search").oninput = (e) => {
    q = e.target.value;
    offset = 0;
    generation++;
    clearTimeout(timer);
    timer = setTimeout(load, 220);
  };
  $("list").onclick = () => view(true);
  $("grid").onclick = () => view(false);
  view(list);
  changeTab();
}
function view(isList) {
  list = isList;
  localStorage.rv_view = list ? "list" : "grid";
  $("list").setAttribute("aria-pressed", String(list));
  $("grid").setAttribute("aria-pressed", String(!list));
  $("cards").classList.toggle("compact", list);
}
function changeTab() {
  const library = tab === "library";
  $("collection").hidden = !library;
  $("refresh").hidden = !library;
  $("library").setAttribute("aria-pressed", String(library));
  $("transfers").setAttribute("aria-pressed", String(!library));
  $("title").textContent = library ? t("Video library") : t("Uploads");
  updateJobs();
  if (library) load();
  else {
    clearTimeout(timer);
    generation++;
  }
}
function updateJobs() {
  $("badge").textContent = transfers.count() ? num(transfers.count()) : "";
  if (transfers.count()) transfers.render($("jobs"));
  else
    $("jobs").innerHTML =
      tab === "library"
        ? ""
        : empty(
            t("No unfinished uploads"),
            t("Files that need your attention appear here."),
          );
}
const labels = () => ({
  "": t("All"),
  ready: t("Ready"),
  processing: t("Processing"),
  queued: t("Queued"),
  failed: t("Failed"),
});
function empty(title, hint) {
  return `<div class="empty"><div class="tile">${icon("film")}</div><h2>${title}</h2><p>${hint}</p></div>`;
}
const urls = new Map();
const observer = new IntersectionObserver(
  (entries) => {
    for (const { target, isIntersecting } of entries) {
      if (!isIntersecting) continue;
      observer.unobserve(target);
      const id = target.dataset.id;
      api(base + "/" + id + "/thumbnail")
        .then((value) => {
          if (!target.isConnected) return;
          const url = value.url || URL.createObjectURL(value);
          urls.set(id, url);
          target.src = url;
        })
        .catch(() => target.remove());
    }
  },
  { rootMargin: "160px" },
);
function card(v) {
  const ready = v.status === "ready",
    failed = v.status === "failed";
  const action = (act, i, title) =>
    `<button data-action="${act}" aria-label="${title}" title="${title}" class="${act === "delete" ? "danger" : ""}">${icon(i)}${["share", "retry"].includes(act) ? title : ""}</button>`;
  return `<article data-id="${v.id}">
 <button class="thumb" data-action="preview" aria-label="${t("Preview")}" ${ready ? "" : "disabled"}>
 ${ready ? `<img alt="" data-id="${v.id}" ${urls.has(v.id) ? 'src="' + esc(urls.get(v.id)) + '"' : ""}><span class="play">${icon("play")}</span><bdi>${duration(v.duration)}</bdi>` : icon(failed ? "circle-alert" : "loader-circle")}
 <span class="state ${v.status}"><i></i>${labels()[v.status]}</span></button>
 <div class="details"><h3 dir="auto" class="cut" title="${esc(v.title)}">${esc(v.title)}</h3>
 <small>${date(v.created_at)} ${ready ? " · <bdi>" + v.height + "p</bdi> · " + num(v.renditions.length) + " " + t("qualities") : ""}</small>
 ${failed ? `<details><summary>${t("Error details")}</summary><p dir="auto">${esc(v.error)}</p></details>` : ""}</div>
 <div class="actions">${ready ? action("share", "share-2", t("Share")) + action("review", "notebook-pen", t("Review")) + action("stats", "chart-no-axes-column", t("Analytics")) : failed ? action("retry", "rotate-ccw", t("Retry")) : ""}
 ${ready || failed ? action("delete", "trash-2", t("Delete")) : ""}</div></article>`;
}
async function load() {
  const seq = ++generation;
  clearTimeout(timer);
  try {
    const result = await api(
      base + "?" + new URLSearchParams({ q, status: filter, limit, offset }),
    );
    if (seq !== generation) return;
    const { data, counts, total } = result;
    if (!data.length && offset) {
      offset = 0;
      return load();
    }
    $("filters").innerHTML = Object.entries(labels())
      .map(([id, label]) => {
        const n = id
          ? counts[id] || 0
          : Object.values(counts).reduce((a, b) => a + b, 0);
        return id === "queued" && !n && filter !== id
          ? ""
          : `<button data-filter="${id}" aria-pressed="${id === filter}">${label}<span>${num(n)}</span></button>`;
      })
      .join("");
    $("filters").onclick = (e) => {
      const b = e.target.closest("button");
      if (b) {
        filter = b.dataset.filter;
        offset = 0;
        load();
      }
    };
    observer.disconnect();
    for (const [id, url] of urls)
      if (!data.some((v) => v.id === id)) {
        URL.revokeObjectURL(url);
        urls.delete(id);
      }
    $("cards").innerHTML = data.length
      ? data.map(card).join("")
      : q || filter
        ? empty(t("No matching videos"), t("Try a different title or status."))
        : empty(
            t("Your library is empty"),
            t("Upload your first video to create a streaming link."),
          );
    $("cards")
      .querySelectorAll("img:not([src])")
      .forEach((img) => observer.observe(img));
    $("cards").onclick = (e) => {
      const b = e.target.closest("button");
      if (!b) return;
      const v = data.find((row) => row.id === b.closest("article").dataset.id);
      run(b.dataset.action, v).catch(fail);
    };
    $("pages").innerHTML =
      total <= limit
        ? ""
        : btn("prev", rtl ? "chevron-right" : "chevron-left", t("Previous")) +
          num(1 + offset / limit) +
          " / " +
          num(Math.ceil(total / limit)) +
          btn("next", rtl ? "chevron-left" : "chevron-right", t("Next"));
    if (total > limit) {
      $("prev").disabled = !offset;
      $("next").disabled = offset + limit >= total;
      $("prev").onclick = () => {
        offset -= limit;
        load();
      };
      $("next").onclick = () => {
        offset += limit;
        load();
      };
    }
    if (counts.processing || counts.queued) timer = setTimeout(load, 3000);
  } catch (e) {
    if (seq === generation) fail(e);
  }
}
async function run(action, v) {
  if (action === "share") return share(v, config);
  if (action === "stats") return stats(v, config);
  if (action === "preview" || action === "review") return preview(v, config);
  if (
    action === "delete" &&
    confirm(t("Delete this video and all its files?") + "\n" + v.title)
  ) {
    await api(base + "/" + v.id, { method: "DELETE" });
    toast(t("Deleted"));
  }
  if (action === "retry")
    await api(base + "/" + v.id + "/retry", { method: "POST" });
  load();
}
if (sessionStorage.rv_key) {
  try {
    config = await api("/v1/config");
    boot();
  } catch (e) {
    login();
    fail(e);
  }
} else login();
