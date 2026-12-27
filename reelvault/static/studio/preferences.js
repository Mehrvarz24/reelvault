import {
  $,
  t,
  languages,
  locale,
  language,
  icon,
  btn,
  fail,
} from "./common.js";

const themes = ["System", "Light", "Dark", "Lagoon", "Sunset", "Midnight"];
const system = matchMedia("(prefers-color-scheme: dark)");
let choice = themes.find((name) => name === localStorage.rv_theme) || "System";
function apply() {
  const active =
    choice === "System" ? (system.matches ? "Dark" : "Light") : choice;
  document.documentElement.dataset.theme = active;
}
apply();
system.addEventListener("change", apply);
export function preferences() {
  return `<div class="preferences">
<label class="locale" title="${t("Language")}">${icon("languages")}
<select id="lang" aria-label="${t("Language")}">${Object.entries(languages)
    .map(
      ([k, name]) =>
        `<option value="${k}" ${k === locale ? "selected" : ""}>${name}</option>`,
    )
    .join("")}</select></label>
${btn("colors", "palette", t("Theme"))}
<div id="themes" hidden>${themes.map((name) => `<button data-choice="${name}" aria-pressed="${choice === name}"><span></span>${t(name)}${icon("check")}</button>`).join("")}</div>
</div>`;
}
export function bindPreferences(refresh) {
  $("lang").onchange = async (e) => {
    const next = e.target.value;
    try {
      await language(next);
      localStorage.rv_lang = next;
      refresh();
    } catch (err) {
      fail(err);
    }
  };
  $("colors").onclick = () => {
    $("themes").hidden = !$("themes").hidden;
  };
  $("themes").onclick = (e) => {
    const b = e.target.closest("button");
    if (!b) return;
    choice = b.dataset.choice;
    localStorage.rv_theme = choice;
    apply();
    for (const item of $("themes").children)
      item.setAttribute("aria-pressed", String(item === b));
    $("themes").hidden = true;
    $("colors").focus();
  };
}
document.addEventListener("click", (e) => {
  if ($("themes") && !e.target.closest(".preferences"))
    $("themes").hidden = true;
});
document.addEventListener("keydown", (e) => {
  if (e.key === "Escape" && $("themes")) $("themes").hidden = true;
});
