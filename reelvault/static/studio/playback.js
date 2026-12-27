import { t, rtl, locale } from "./locale.js";
export function labels() {
  return {
    play: t("Play"),
    pause: t("Pause"),
    mute: t("Mute"),
    unmute: t("Unmute"),
    volume: t("Volume"),
    settings: t("Settings"),
    quality: t("Quality"),
    speed: t("Speed"),
    normal: t("Normal"),
    pip: t("Picture in picture"),
    enterFullscreen: t("Fullscreen"),
    exitFullscreen: t("Exit fullscreen"),
    fastForward: t("Forward") + " 10",
    rewind: t("Back") + " 10",
    seek: t("Position"),
    currentTime: t("Position"),
    menuBack: t("Back"),
    qualityLabel: { 0: t("Automatic") },
  };
}
export function navigation(config, player, video) {
  const host = player.elements.container;
  const box = document.createElement("div");
  box.className = "navigator";
  box.dir = rtl ? "rtl" : "ltr";
  if (config.mode === "audio") {
    host.classList.add("listen");
    host.style.setProperty("--art", 'url("' + config.poster + '")');
    const label = document.createElement("div");
    label.textContent = "◖◗  " + t("Audio only");
    box.append(label);
  }
  if (config.chapters.length) {
    const select = document.createElement("select");
    select.setAttribute("aria-label", t("Chapters"));
    select.add(new Option(t("Chapters"), ""));
    for (const chapter of config.chapters) {
      const seconds = Math.floor(chapter.at);
      const stamp =
        Math.floor(seconds / 60) + ":" + String(seconds % 60).padStart(2, "0");
      select.add(new Option(stamp + " · " + chapter.text, chapter.at));
    }
    select.onchange = () => {
      if (select.value !== "") video.currentTime = Number(select.value);
      select.selectedIndex = 0;
      select.blur();
    };
    select.onkeydown = (e) => e.stopPropagation();
    box.append(select);
  }
  if (box.children.length) host.append(box);
  const stored = (() => {
    try {
      return localStorage.rv_theme;
    } catch {
      return null;
    }
  })();
  if (stored === "Midnight" || stored === "Lagoon" || stored === "Sunset") {
    host.style.setProperty(
      "--plyr-color-main",
      { Midnight: "#007892", Lagoon: "#007665", Sunset: "#b84320" }[stored],
    );
  }
  document.documentElement.lang = locale;
}
