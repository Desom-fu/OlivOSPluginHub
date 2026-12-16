const STORAGE_KEY = "olivos-market-theme";
const DARK_CLASS = "dark";
const THEME_COLORS = { light: "#00A0EA", dark: "#242933" };

const media =
  typeof window !== "undefined" && typeof window.matchMedia === "function"
    ? window.matchMedia("(prefers-color-scheme: dark)")
    : null;

export function storedTheme() {
  try {
    const value = window.localStorage.getItem(STORAGE_KEY);
    return value === "dark" || value === "light" ? value : null;
  } catch (_error) {
    return null;
  }
}

export function resolveTheme() {
  const stored = storedTheme();
  if (stored) return stored;
  return media && media.matches ? "dark" : "light";
}

export function currentTheme() {
  return document.documentElement.classList.contains(DARK_CLASS) ? "dark" : "light";
}

export function applyTheme(theme) {
  const isDark = theme === "dark";
  document.documentElement.classList.toggle(DARK_CLASS, isDark);
  document.documentElement.style.colorScheme = isDark ? "dark" : "light";
  const meta = document.getElementById("themeColorMeta");
  if (meta) {
    meta.setAttribute("content", isDark ? THEME_COLORS.dark : THEME_COLORS.light);
  }
}

export function setTheme(theme) {
  try {
    window.localStorage.setItem(STORAGE_KEY, theme === "dark" ? "dark" : "light");
  } catch (_error) {
    // 隐私模式等场景下 localStorage 不可用时仍允许当前会话切换
  }
  applyTheme(theme);
  window.dispatchEvent(new Event("app:themechange"));
}

export function toggleTheme() {
  const next = currentTheme() === "dark" ? "light" : "dark";
  setTheme(next);
  return next;
}

export function initTheme() {
  applyTheme(resolveTheme());
  if (!media) return;
  const handleChange = () => {
    if (!storedTheme()) {
      applyTheme(resolveTheme());
      window.dispatchEvent(new Event("app:themechange"));
    }
  };
  if (typeof media.addEventListener === "function") {
    media.addEventListener("change", handleChange);
  } else if (typeof media.addListener === "function") {
    media.addListener(handleChange);
  }
}
