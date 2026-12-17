import { useCallback, useEffect, useRef, useState } from "react";
import { fetchIndex } from "./lib/feed.js";
import { currentHash, parseRouteFromHash } from "./lib/router.js";
import Header from "./components/Header.jsx";
import Footer from "./components/Footer.jsx";
import { LoadingBox, StateBox } from "./components/Common.jsx";
import {
  AmbientBackground,
  CursorGlow,
  PageScrollbar,
  ScrollProgress,
  useInteractionEffects,
} from "./components/Effects.jsx";
import HomePage from "./pages/HomePage.jsx";
import BrowsePage from "./pages/BrowsePage.jsx";
import DetailPage from "./pages/DetailPage.jsx";
import BundlesPage from "./pages/BundlesPage.jsx";
import BundleDetailPage from "./pages/BundleDetailPage.jsx";
import AboutPage from "./pages/AboutPage.jsx";

export default function App() {
  const [catalog, setCatalog] = useState({ status: "loading", index: null, error: "" });
  const [route, setRoute] = useState(() => parseRouteFromHash(currentHash()));
  const lastPluginsHashRef = useRef("#/plugins");
  useInteractionEffects();

  const loadCatalog = useCallback(() => {
    let cancelled = false;
    setCatalog({ status: "loading", index: null, error: "" });
    fetchIndex()
      .then((index) => {
        if (!cancelled) setCatalog({ status: "ready", index, error: "" });
      })
      .catch((error) => {
        if (!cancelled) {
          setCatalog({
            status: "error",
            index: null,
            error: error && error.message ? error.message : "网络请求失败",
          });
        }
      });
    return () => {
      cancelled = true;
    };
  }, []);

  useEffect(() => {
    if (!window.location.hash) {
      window.history.replaceState(null, "", "#/");
    }
    const updateRoute = () => setRoute(parseRouteFromHash(currentHash()));
    window.addEventListener("hashchange", updateRoute);
    window.addEventListener("app:hashchange", updateRoute);
    return () => {
      window.removeEventListener("hashchange", updateRoute);
      window.removeEventListener("app:hashchange", updateRoute);
    };
  }, []);

  useEffect(() => {
    const cleanup = loadCatalog();
    return cleanup;
  }, [loadCatalog]);

  useEffect(() => {
    if (route.name === "plugins") {
      lastPluginsHashRef.current = currentHash();
    }
  }, [route]);

  const index = catalog.index;

  useEffect(() => {
    let title = "OlivOS 插件市场";
    if (catalog.status === "loading") title = "加载中 · OlivOS 插件市场";
    else if (catalog.status === "error") title = "加载失败 · OlivOS 插件市场";
    else if (route.name === "plugins") title = "插件列表 · OlivOS 插件市场";
    else if (route.name === "plugin") {
      const plugin = index && index.plugins.find((item) => item.namespace === route.ns);
      title = `${plugin ? plugin.name : route.ns} · OlivOS 插件市场`;
    } else if (route.name === "bundles") {
      title = "组合包 · OlivOS 插件市场";
    } else if (route.name === "bundle") {
      const bundle = index && index.bundles.find((item) => item.bundle_id === route.bundleId);
      title = `${bundle ? bundle.name : route.bundleId} · OlivOS 插件市场`;
    } else if (route.name === "about") {
      title = "关于 · OlivOS 插件市场";
    } else if (route.name === "notfound") title = "页面未找到 · OlivOS 插件市场";
    document.title = title;
  }, [route, catalog.status, index]);

  let content;
  if (catalog.status === "loading") {
    content = <LoadingBox />;
  } else if (catalog.status === "error") {
    content = (
      <StateBox
        title="插件市场数据加载失败"
        message={`无法读取插件市场接口：${catalog.error || "未知错误"}`}
        role="alert"
        action={
          <>
            <p className="small">请检查网络连接后重试。</p>
            <button type="button" className="btn btn-primary" onClick={loadCatalog}>
              重试
            </button>
          </>
        }
      />
    );
  } else if (!index) {
    content = <LoadingBox />;
  } else if (route.name === "home") {
    content = <HomePage index={index} />;
  } else if (route.name === "plugins") {
    content = <BrowsePage index={index} route={route} />;
  } else if (route.name === "plugin") {
    content = (
      <DetailPage index={index} namespace={route.ns} backHash={lastPluginsHashRef.current} />
    );
  } else if (route.name === "bundles") {
    content = <BundlesPage index={index} route={route} />;
  } else if (route.name === "bundle") {
    content = <BundleDetailPage index={index} bundleId={route.bundleId} />;
  } else if (route.name === "about") {
    content = <AboutPage index={index} />;
  } else {
    content = (
      <StateBox
        title="页面未找到"
        message="请求的页面不存在。"
        action={
          <a href="#/" className="btn">
            返回主页
          </a>
        }
      />
    );
  }

  return (
    <>
      <AmbientBackground />
      <ScrollProgress />
      <PageScrollbar />
      <CursorGlow />
      <a className="skip-link" href="#main">
        跳到主要内容
      </a>
      <Header route={route} />
      <main id="main" className="container" tabIndex={-1}>
        {content}
      </main>
      <Footer index={index} loadStatus={catalog.status} />
    </>
  );
}
