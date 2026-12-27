export const languages = {
  en: "English",
  fa: "فارسی",
  ar: "العربية",
  tr: "Türkçe",
  es: "Español",
  fr: "Français",
};
function saved() {
  try {
    return localStorage.getItem("rv_lang");
  } catch {
    return null;
  }
}
const preferred = (saved() || navigator.language).split("-")[0];
export let locale = Object.hasOwn(languages, preferred) ? preferred : "en";
export let rtl;
let messages;
export const t = (key) => (Object.hasOwn(messages, key) ? messages[key] : key);
export async function language(code = locale) {
  if (!Object.hasOwn(languages, code)) return;
  const catalog =
    code === "en" ? {} : (await import("./" + code + ".js")).default;
  locale = code;
  messages = catalog;
  rtl = ["fa", "ar"].includes(code);
  document.documentElement.lang = code;
  document.documentElement.dir = rtl ? "rtl" : "ltr";
}
await language();
