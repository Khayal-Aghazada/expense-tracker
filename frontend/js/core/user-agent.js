import { t } from "./i18n.js";

const BROWSERS = [
  { pattern: /Claude\//, name: () => t("sessions.claude_app") },
  { pattern: /Edg\//, name: () => "Edge" },
  { pattern: /OPR\//, name: () => "Opera" },
  { pattern: /Firefox\//, name: () => "Firefox" },
  { pattern: /Chrome\//, name: () => "Chrome" },
  { pattern: /Safari\//, name: () => "Safari" },
];
const SYSTEMS = [
  { pattern: /Windows/, name: "Windows" },
  { pattern: /Android/, name: "Android" },
  { pattern: /iPhone|iPad|iPod/, name: "iOS" },
  { pattern: /Mac OS X|Macintosh/, name: "macOS" },
  { pattern: /CrOS/, name: "ChromeOS" },
  { pattern: /Linux/, name: "Linux" },
];

export function deviceLabel(userAgent) {
  const browser = BROWSERS.find(({ pattern }) => pattern.test(userAgent ?? ""))?.name();
  const system = SYSTEMS.find(({ pattern }) => pattern.test(userAgent ?? ""))?.name;
  if (browser && system) {
    return t("sessions.device", { browser, os: system });
  }
  return browser ?? system ?? t("sessions.unknown_device");
}
