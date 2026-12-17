import { useEffect, useState } from "react";
import { currentTheme, toggleTheme } from "../lib/theme.js";
import logoUrl from "../assets/logo.png";

export default function Header({ route }) {
  const [theme, setThemeState] = useState(() => currentTheme());
  const [scrolled, setScrolled] = useState(false);
  const [menuOpen, setMenuOpen] = useState(false);
  const isPlugins = route.name === "plugins" || route.name === "plugin";
  const isBundles = route.name === "bundles" || route.name === "bundle";
  const isHome = route.name === "home";
  const isAbout = route.name === "about";
  const isDark = theme === "dark";

  useEffect(() => {
    const sync = () => setThemeState(currentTheme());
    window.addEventListener("app:themechange", sync);
    return () => window.removeEventListener("app:themechange", sync);
  }, []);

  useEffect(() => {
    const onScroll = () => setScrolled(window.scrollY > 8);
    onScroll();
    window.addEventListener("scroll", onScroll, { passive: true });
    return () => window.removeEventListener("scroll", onScroll);
  }, []);

  useEffect(() => {
    setMenuOpen(false);
  }, [route]);

  useEffect(() => {
    if (!menuOpen) return undefined;
    const onKeyDown = (event) => {
      if (event.key === "Escape") setMenuOpen(false);
    };
    window.addEventListener("keydown", onKeyDown);
    return () => window.removeEventListener("keydown", onKeyDown);
  }, [menuOpen]);

  return (
    <header className={`site-header${scrolled ? " is-scrolled" : ""}`}>
      <div className="container header-inner">
        <a className="brand" href="#/" aria-label="OlivOS 插件市场首页">
          <img className="brand-logo" src={logoUrl} alt="OlivOS" width="32" height="32" />
          <span className="brand-text">OlivOS 插件市场</span>
        </a>
        <div className="header-end">
          <button
            type="button"
            className="theme-toggle"
            onClick={toggleTheme}
            aria-label={isDark ? "切换浅色模式" : "切换深色模式"}
            aria-pressed={isDark}
            title={isDark ? "切换浅色模式" : "切换深色模式"}
          >
            <svg
              className="icon-sun"
              width="18"
              height="18"
              viewBox="0 0 24 24"
              fill="none"
              stroke="currentColor"
              strokeWidth="2"
              strokeLinecap="round"
              strokeLinejoin="round"
              aria-hidden="true"
              focusable="false"
            >
              <circle cx="12" cy="12" r="5" />
              <line x1="12" y1="1" x2="12" y2="3" />
              <line x1="12" y1="21" x2="12" y2="23" />
              <line x1="4.22" y1="4.22" x2="5.64" y2="5.64" />
              <line x1="18.36" y1="18.36" x2="19.78" y2="19.78" />
              <line x1="1" y1="12" x2="3" y2="12" />
              <line x1="21" y1="12" x2="23" y2="12" />
              <line x1="4.22" y1="19.78" x2="5.64" y2="18.36" />
              <line x1="18.36" y1="5.64" x2="19.78" y2="4.22" />
            </svg>
            <svg
              className="icon-moon"
              width="18"
              height="18"
              viewBox="0 0 24 24"
              fill="none"
              stroke="currentColor"
              strokeWidth="2"
              strokeLinecap="round"
              strokeLinejoin="round"
              aria-hidden="true"
              focusable="false"
            >
              <path d="M21 12.79A9 9 0 1 1 11.21 3 7 7 0 0 0 21 12.79z" />
            </svg>
          </button>
          <button
            type="button"
            className="menu-toggle"
            onClick={() => setMenuOpen((open) => !open)}
            aria-label={menuOpen ? "关闭导航菜单" : "打开导航菜单"}
            aria-expanded={menuOpen}
            aria-controls="site-nav"
            title={menuOpen ? "关闭导航菜单" : "打开导航菜单"}
          >
            <svg
              width="20"
              height="20"
              viewBox="0 0 24 24"
              fill="none"
              stroke="currentColor"
              strokeWidth="2"
              strokeLinecap="round"
              strokeLinejoin="round"
              aria-hidden="true"
              focusable="false"
            >
              {menuOpen ? (
                <>
                  <line x1="18" y1="6" x2="6" y2="18" />
                  <line x1="6" y1="6" x2="18" y2="18" />
                </>
              ) : (
                <>
                  <line x1="3" y1="6" x2="21" y2="6" />
                  <line x1="3" y1="12" x2="21" y2="12" />
                  <line x1="3" y1="18" x2="21" y2="18" />
                </>
              )}
            </svg>
          </button>
          <nav
            id="site-nav"
            className={`site-nav${menuOpen ? " is-open" : ""}`}
            aria-label="主导航"
            onClick={() => setMenuOpen(false)}
          >
            <a
              href="#/"
              className={isHome ? "is-active" : undefined}
              aria-current={isHome ? "page" : undefined}
            >
              主页
            </a>
            <a
              href="#/plugins"
              className={isPlugins ? "is-active" : undefined}
              aria-current={isPlugins ? "page" : undefined}
            >
              插件
            </a>
            <a
              href="#/bundles"
              className={isBundles ? "is-active" : undefined}
              aria-current={isBundles ? "page" : undefined}
            >
              组合包
            </a>
            <a href="api/v1/feed/" target="_blank" rel="noopener noreferrer">
              API
            </a>
            <a
              href="https://github.com/OlivOS-Team/OlivOSPluginHub"
              target="_blank"
              rel="noopener noreferrer"
            >
              GitHub
            </a>
            <a
              href="#/about"
              className={isAbout ? "is-active" : undefined}
              aria-current={isAbout ? "page" : undefined}
            >
              关于
            </a>
          </nav>
        </div>
      </div>
    </header>
  );
}
