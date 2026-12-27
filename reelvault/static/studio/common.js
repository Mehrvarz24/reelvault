export const $ = (id) => document.getElementById(id);
import { locale, t } from "./locale.js";
export { t, locale, rtl, language, languages } from "./locale.js";
export const num = (n) => n.toLocaleString(locale);
export const esc = (s) =>
  String(s ?? "").replace(
    /[&<>"']/g,
    (c) =>
      ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" })[
        c
      ],
  );
export const icon = (id) =>
  `<svg aria-hidden="true"><use href="/static/studio/icons.svg#${id}"/></svg>`;
export const btn = (id, i, label, cls = "") =>
  `<button type="button" class="${cls}" id="${id}" title="${esc(label)}" aria-label="${esc(label)}">${icon(i)}</button>`;
let timer;
export function toast(message) {
  clearTimeout(timer);
  $("toast").textContent = message;
  $("toast").hidden = false;
  timer = setTimeout(() => ($("toast").hidden = true), 4200);
}
export function fail(error) {
  if (error.name !== "AbortError") toast(error.message);
}
export async function api(path, options = {}) {
  const { key = sessionStorage.rv_key, json, headers = {}, ...opts } = options;
  const r = await fetch(path, {
    ...opts,
    headers: {
      Authorization: "Bearer " + key,
      ...headers,
      ...(json ? { "Content-Type": "application/json" } : {}),
    },
    ...(json ? { body: JSON.stringify(json) } : {}),
  });
  if (r.status === 401 && sessionStorage.rv_key) {
    sessionStorage.removeItem("rv_key");
    location.reload();
  }
  if (!r.ok) {
    const detail = await r.json().catch(() => ({}));
    throw Object.assign(
      new Error(
        r.status === 401
          ? t("Invalid API key")
          : detail.error || "HTTP " + r.status,
      ),
      { status: r.status },
    );
  }
  if (r.status === 204) return;
  return r.headers.get("content-type")?.includes("image/")
    ? r.blob()
    : r.json();
}
