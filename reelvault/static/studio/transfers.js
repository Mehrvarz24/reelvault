import { api, t, toast, fail, icon, esc, num } from "./common.js";

const base = "/v1/uploads";
const jobs = new Map();
let active = 0,
  onChange = () => {},
  onComplete = () => {};
export const count = () => jobs.size;
export async function init(change, complete) {
  onChange = change;
  onComplete = complete;
  const res = await api(base);
  for (const row of res.data)
    if (!jobs.has(row.id)) jobs.set(row.id, { ...row, state: "paused" });
  onChange();
}
const states = () => ({
  waiting: t("Waiting"),
  sending: t("Uploading"),
  paused: t("Paused"),
  checking: t("Checking file"),
  retry: t("Reconnecting"),
  error: t("Interrupted"),
  finishing: t("Finishing"),
});
function size(n) {
  return n < 1024 ** 2
    ? num(Math.ceil(n / 1024)) + " KB"
    : num(Math.round((n / 1024 ** 2) * 10) / 10) + " MB";
}
export function render(target) {
  target.innerHTML = Array.from(jobs.values(), (job) => {
    const stopped = ["paused", "error"].includes(job.state);
    const pct = Math.floor((100 * job.offset) / job.size);
    const label = stopped
      ? job.file || job.offset === job.size
        ? t("Resume")
        : t("Select original file")
      : t("Pause");
    return `<div class="job" data-id="${job.id}">
 <div class="tile">${icon("file-video-camera")}</div>
 <div class="stretch"><div class="row"><b dir="auto" class="cut">${esc(job.filename)}</b><strong>${num(pct)}%</strong></div>
 <progress value="${job.offset}" max="${job.size}"></progress>
 <small>${states()[job.state]} · <bdi dir="ltr">${size(job.offset)} / ${size(job.size)}</bdi> ${esc(job.error)}</small></div>
 <button class="outline" aria-label="${label}" ${job.state === "finishing" ? "disabled" : ""}>${icon(stopped ? "play" : "pause")}<span>${label}</span></button>
 <button class="danger" ${job.state === "finishing" ? "disabled" : ""} title="${t("Discard")}">${icon("trash-2")}</button></div>`;
  }).join("");
  for (const row of target.children) {
    const job = jobs.get(row.dataset.id);
    row.querySelector("button").onclick = () => {
      if (!["paused", "error"].includes(job.state)) {
        pause(job);
        return;
      }
      if (job.file || job.offset === job.size) {
        queue(job);
        return;
      }
      const input = document.createElement("input");
      input.type = "file";
      input.onchange = () => {
        const file = input.files[0];
        if (!file) return;
        if (file.size !== job.size) return toast(t("File size differs"));
        job.file = file;
        job.checked = 0;
        queue(job);
      };
      input.click();
    };
    row.querySelector(".danger").onclick = async () => {
      if (!confirm(t("Remove the incomplete upload?"))) return;
      pause(job);
      try {
        await api(base + "/" + job.id, { method: "DELETE" });
        jobs.delete(job.id);
        onChange();
      } catch (e) {
        fail(e);
      }
    };
  }
}
export async function add(files, max) {
  for (const file of files) {
    if (!file.size || file.size > max * 1024 ** 2) {
      toast(t("Empty or too large") + " · " + file.name);
      continue;
    }
    try {
      const row = await api(base, {
        method: "POST",
        json: {
          filename: file.name,
          title: file.name.replace(/\.[^.]+$/, ""),
          size: file.size,
        },
      });
      const job = { ...row, file, checked: 0 };
      jobs.set(job.id, job);
      queue(job);
    } catch (e) {
      fail(e);
    }
  }
}
function pause(job) {
  job.controller?.abort();
  job.state = "paused";
  onChange();
}
function queue(job) {
  job.error = "";
  job.state = "waiting";
  onChange();
  pump();
}
function pump() {
  for (const job of jobs.values()) {
    if (active >= 2) break;
    if (job.state !== "waiting" || job.controller) continue;
    job.controller = new AbortController();
    active++;
    run(job, job.controller.signal)
      .catch((e) => {
        if (!job.controller.signal.aborted) {
          job.state = "error";
          job.error = e.message;
        }
      })
      .finally(() => {
        active--;
        job.controller = null;
        onChange();
        pump();
      });
  }
}
async function verify(job, remote, signal) {
  if (!job.file || job.checked === remote.offset) return;
  job.state = "checking";
  onChange();
  if (!globalThis.crypto?.subtle)
    throw new Error(t("Use HTTPS or localhost to verify the file"));
  for (
    let i = Math.floor(job.checked / remote.chunk_size);
    i < remote.hashes.length;
    i++
  ) {
    signal.throwIfAborted();
    const start = i * remote.chunk_size;
    const bytes = await job.file
      .slice(start, start + remote.chunk_size)
      .arrayBuffer();
    const digest = await crypto.subtle.digest("SHA-256", bytes);
    const hex = Array.from(new Uint8Array(digest), (n) =>
      n.toString(16).padStart(2, "0"),
    ).join("");
    if (hex !== remote.hashes[i]) {
      job.file = null;
      throw new Error(t("File mismatch. Select the original."));
    }
  }
  job.checked = remote.offset;
}
async function run(job, signal) {
  const url = base + "/" + job.id;
  let tries = 0;
  while (true) {
    signal.throwIfAborted();
    try {
      if (job.offset < job.size) {
        const remote = await api(url, { signal });
        await verify(job, remote, signal);
        signal.throwIfAborted();
        job.offset = remote.offset;
        job.state = "sending";
        onChange();
        while (job.offset < job.size) {
          const part = job.file.slice(
            job.offset,
            job.offset + remote.chunk_size,
          );
          const result = await api(url, {
            signal,
            method: "PATCH",
            headers: { "Upload-Offset": job.offset },
            body: part,
          });
          job.offset = job.checked = result.offset;
          tries = 0;
          onChange();
        }
      }
      signal.throwIfAborted();
      job.state = "finishing";
      onChange();
      await api(url + "/complete", { method: "POST", signal });
      jobs.delete(job.id);
      onComplete();
      return;
    } catch (e) {
      if (
        signal.aborted ||
        !(e instanceof TypeError || e.status >= 500 || e.status === 409) ||
        tries >= 3
      )
        throw e;
      job.state = "retry";
      onChange();
      await new Promise((resolve) => setTimeout(resolve, 1000 * 2 ** tries++));
    }
  }
}
window.addEventListener("online", () => {
  for (const job of jobs.values())
    if (job.state === "error" && job.file) queue(job);
});
