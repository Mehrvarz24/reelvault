import { $, t, esc, num } from "./common.js";

const mb = (bytes) => num(Math.ceil(bytes / 10000) / 100) + " MB";
function choices(v) {
  const options = [...v.renditions].sort((a, b) => b.height - a.height);
  if (v.audio_bytes) options.push({ name: "audio", bytes: v.audio_bytes });
  return options;
}
export function plan(v) {
  const options = choices(v);
  return `<div class="plan">
 <label>${t("Playback mode")}<select id="mode" name="mode">
 <option value="auto">${t("Automatic")}</option>
 ${options.map(({ name, bytes }) => `<option value="${esc(name)}">${name === "audio" ? t("Audio only") : esc(name)}${bytes ? " · " + mb(bytes) : ""}</option>`).join("")}
 </select></label>
 ${
   options.some((o) => o.bytes)
     ? `<label>${t("Data budget (MB)")}<input id="budget" type="number" step="any" min="0.000001" placeholder="50" inputmode="decimal"></label>
 <small id="advice" aria-live="polite"></small>`
     : ""
 }</div>`;
}
export function suggest(v) {
  if (!$("budget")) return;
  const budget = $("budget"),
    mode = $("mode"),
    advice = $("advice");
  const options = choices(v).filter((o) => o.bytes);
  const minimum = Math.min(...options.map((o) => o.bytes));
  function update() {
    const best = options.find((o) => o.bytes <= budget.valueAsNumber * 1e6);
    const over = budget.value && !best;
    mode.value = best?.name || "auto";
    advice.textContent = over
      ? t("No option fits. Minimum") + " " + mb(minimum)
      : t("Best fit for one play, excluding overhead and retries.");
    $("share").querySelector("button").disabled = !!over;
  }
  budget.oninput = update;
  mode.onchange = () => {
    const picked = mode.value;
    budget.value = "";
    update();
    mode.value = picked;
  };
  update();
}
