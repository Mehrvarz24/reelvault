import { $, api, t, btn, icon, esc, fail } from "./common.js";

export function review(v, source, show, clock, shareAt) {
  const endpoint = "/v1/videos/" + v.id + "/markers";
  show(
    v.title,
    `
 <div class="workspace">
 <div><iframe id="cut" title="${t("Player")}" src="${esc(source)}" allow="fullscreen; picture-in-picture" allowfullscreen></iframe>
 <div id="timeline" dir="ltr"></div>
 <div class="row"><button id="loop" aria-pressed="false">${icon("repeat-2")}${t("Loop around this moment")}</button><bdi id="time">0:00</bdi></div></div>
 <div class="notebook"><div class="row"><h3>${t("Review")}</h3><button id="export" disabled>${icon("download")}${t("Export")}</button></div>
 <form id="marker">
 <select aria-label="${t("Review")}" id="kind"><option value="note">${t("Private note")}</option><option value="chapter">${t("Public chapter")}</option></select>
 <textarea id="message" rows="2" dir="auto" maxlength="400" required placeholder="${t("Write at this moment")}"></textarea>
 <button class="primary" disabled>${icon("bookmark")}${t("Add")}</button>
 <small id="issue" role="alert"></small>
 </form>
 <div id="markers"></div>
 </div></div>`,
    true,
  );
  const frame = $("cut"),
    timeline = $("timeline"),
    items = $("markers"),
    issue = $("issue"),
    save = $("marker").querySelector("button");
  const dialog = $("dialog");
  dialog.classList.add("review");
  let media,
    range,
    rows = [],
    seq = 0;
  function loop(next) {
    range = next;
    $("loop").setAttribute("aria-pressed", String(!!range));
    $("loop").innerHTML =
      icon("repeat-2") + t(range ? "Stop loop" : "Loop around this moment");
  }
  function seek(at) {
    if (!media) return;
    loop(null);
    media.pause();
    media.currentTime = at;
  }
  $("loop").onclick = () => {
    if (!media) return;
    if (range) {
      loop(null);
      return;
    }
    const at = media.currentTime;
    loop([Math.max(0, at - 3), Math.min(v.duration, at + 3)]);
    media.currentTime = range[0];
    media.play().catch(fail);
  };
  frame.onload = () => {
    media = frame.contentDocument.querySelector("video");
    if (!media) return;
    const ready = () => {
      save.disabled = false;
    };
    if (media.readyState) ready();
    media.addEventListener("loadedmetadata", ready);
    media.addEventListener("timeupdate", () => {
      if (!frame.isConnected) return;
      $("time").textContent = clock(media.currentTime);
      timeline.style.setProperty(
        "--pos",
        (100 * media.currentTime) / v.duration + "%",
      );
      if (range && media.currentTime >= range[1]) media.currentTime = range[0];
    });
    media.addEventListener("ended", () => {
      if (range && frame.isConnected) {
        media.currentTime = range[0];
        media.play().catch(fail);
      }
    });
  };
  $("message").onfocus = () => media?.pause();
  async function render() {
    const request = ++seq;
    const result = await api(endpoint);
    if (!frame.isConnected || request !== seq) return;
    rows = result.data;
    $("export").disabled = !rows.length;
    timeline.innerHTML = rows
      .map(
        (r) =>
          `<button data-at="${r.at}" title="${esc(r.text)}" style="left:${(r.at * 100) / v.duration}%" class="${r.kind}"></button>`,
      )
      .join("");
    items.innerHTML = rows
      .map(
        (
          r,
        ) => `<div class="marker ${r.done ? "resolved" : ""}" data-id="${r.id}">
 <div class="row"><button class="seek" data-at="${r.at}"><bdi>${clock(r.at)}</bdi> · ${t(r.kind === "note" ? "Private note" : "Public chapter")}</button>
 ${r.kind === "note" ? btn("done-" + r.id, "circle-check-big", t(r.done ? "Reopen" : "Resolve"), "resolve") : ""}
 ${btn("at-" + r.id, "share-2", t("Share from here"), "share-here")}
 ${btn("del-" + r.id, "trash-2", t("Delete"), "danger")}</div>
 <p dir="auto">${esc(r.text)}</p></div>`,
      )
      .join("");
  }
  $("marker").onsubmit = async (e) => {
    e.preventDefault();
    const text = $("message").value.trim();
    if (!media || !text || save.disabled) return;
    const at = Math.min(
      Math.round(media.currentTime * 100) / 100,
      Math.max(0, v.duration - 0.01),
    );
    const kind = $("kind").value;
    issue.textContent = "";
    save.disabled = true;
    try {
      await api(endpoint, { method: "POST", json: { at, text, kind } });
      if (!frame.isConnected) return;
      $("message").value = "";
      $("kind").value = "note";
      await render();
    } catch (err) {
      issue.textContent =
        err.status === 409 ? t("Choose a different time") : err.message;
    } finally {
      save.disabled = false;
    }
  };
  timeline.onclick = (e) => {
    const b = e.target.closest("button");
    if (b) seek(+b.dataset.at);
  };
  items.onclick = async (e) => {
    const b = e.target.closest("button");
    if (!b) return;
    if (b.dataset.at !== undefined) return seek(+b.dataset.at);
    const row = rows.find(
      (r) => r.id === Number(b.closest(".marker").dataset.id),
    );
    if (b.classList.contains("share-here")) return shareAt(row.at);
    const resolve = b.classList.contains("resolve");
    if (!resolve && !confirm(t("Delete this marker?"))) return;
    try {
      await api(
        endpoint + "/" + row.id,
        resolve
          ? { method: "PATCH", json: { done: !row.done } }
          : { method: "DELETE" },
      );
      await render();
    } catch (err) {
      issue.textContent = err.message;
    }
  };
  $("export").onclick = () => {
    const link = document.createElement("a");
    link.href = URL.createObjectURL(
      new Blob([JSON.stringify({ video: v.title, markers: rows }, null, 2)], {
        type: "application/json",
      }),
    );
    link.download = v.id + "-review.json";
    link.click();
    setTimeout(() => URL.revokeObjectURL(link.href), 10000);
  };
  render().catch((err) => (issue.textContent = err.message));
}
