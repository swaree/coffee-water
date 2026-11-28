// Interface text lives in translation files (src/locales/<lang>.json). Place names are
// never translated: they are shown exactly as the Source writes them.

import en from "./locales/en.json";
import es from "./locales/es.json";

export const LANGUAGES = { en, es } as const;
export type Language = keyof typeof LANGUAGES;
export type MessageKey = keyof typeof en;

let current: Language = "en";

export function setLanguage(lang: Language) {
  current = lang;
  document.documentElement.lang = lang;
}

export function language(): Language {
  return current;
}

export function t(key: MessageKey | string, vars: Record<string, string | number> = {}): string {
  const table = LANGUAGES[current] as Record<string, string>;
  const template = table[key] ?? (en as Record<string, string>)[key] ?? key;
  return template.replace(/\{(\w+)\}/g, (_, name) => (name in vars ? String(vars[name]) : `{${name}}`));
}

export function detectLanguage(): Language {
  const stored = safeGet("cw-lang");
  if (stored === "en" || stored === "es") return stored;
  return navigator.language?.toLowerCase().startsWith("es") ? "es" : "en";
}

export function safeGet(key: string): string | null {
  try {
    return localStorage.getItem(key);
  } catch {
    return null;
  }
}

export function safeSet(key: string, value: string) {
  try {
    localStorage.setItem(key, value);
  } catch {
    /* storage unavailable: the preference just isn't remembered */
  }
}

export function formatNumber(value: number, digits = 0): string {
  return new Intl.NumberFormat(current === "es" ? "es-ES" : "en-GB", {
    maximumFractionDigits: digits,
    minimumFractionDigits: 0,
  }).format(value);
}

export function formatDate(iso: string): string {
  const d = new Date(iso.length === 10 ? `${iso}T00:00:00Z` : iso.endsWith("Z") ? iso : `${iso}Z`);
  return new Intl.DateTimeFormat(current === "es" ? "es-ES" : "en-GB", {
    day: "numeric",
    month: "long",
    year: "numeric",
    timeZone: "UTC",
  }).format(d);
}

export function formatAge(years: number): string {
  if (years >= 1) {
    const n = Math.floor(years);
    return n === 1 ? t("age.year") : t("age.years", { n });
  }
  const months = Math.max(0, Math.floor(years * 12));
  return months === 1 ? t("age.month") : t("age.months", { n: months });
}
