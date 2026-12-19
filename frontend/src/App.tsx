/**
 * StudyRAG 主应用组件
 * 布局：左侧文档管理（上传+列表） | 右侧问答面板
 */

import { useEffect, useState, useCallback, useLayoutEffect, type PointerEvent } from "react";
import { checkHealth, listDocuments, getMe, getToken, clearToken, TOKEN_KEY } from "./api/client";
import type { DocumentListItem, HealthStatus } from "./types";
import AuthPage from "./components/AuthPage";
import { flushSync } from "react-dom";
import Workspace from "./components/Workspace";
import ThemeToggle, { type Theme } from "./components/ThemeToggle";
import Icon from "./components/Icon";

const THEME_KEY = "studyarag-theme";
const LIBRARY_CHANGE = "studyrag-library-change";

function getInitialTheme(): Theme {
  if (typeof window === "undefined") return "light";

  const saved = window.localStorage.getItem(THEME_KEY);
  if (saved === "light" || saved === "dark") return saved;

  return window.matchMedia("(prefers-color-scheme: dark)").matches ? "dark" : "light";
}

// Keep light and pressure local to the touched control. No re-render per pointer event.
function illuminate(event: PointerEvent) {
  if (!(event.target instanceof Element)) return;
  const button = event.target.closest<HTMLElement>(".liquid:enabled");
  if (!button || window.matchMedia("(prefers-reduced-motion: reduce)").matches) return;
  const box = button.getBoundingClientRect();
  if (!box.width || !box.height) return;
  const x = Math.max(0, Math.min(1, (event.clientX - box.left) / box.width));
  const y = Math.max(0, Math.min(1, (event.clientY - box.top) / box.height));
  button.style.setProperty("--light-x", x * 100 + "%");
  button.style.setProperty("--light-y", y * 100 + "%");
  button.style.setProperty("--pull-x", (x - .5) * 7 + "px");
  button.style.setProperty("--pull-y", (y - .5) * 5 + "px");
}

function App() {
  const [theme, setTheme] = useState<Theme>(getInitialTheme);
  const [health, setHealth] = useState<HealthStatus | null>(null);
  const [healthError, setHealthError] = useState<string | null>(null);
  const [refreshKey, setRefreshKey] = useState(0);
  const [docs, setDocs] = useState<DocumentListItem[]>([]);
  const [docsLoading, setDocsLoading] = useState(true);
  const [docsError, setDocsError] = useState<string | null>(null);
  // --- 认证状态 ---
  const [isLoggedIn, setIsLoggedIn] = useState<boolean | null>(null); // null=检查中
  const [currentUser, setCurrentUser] = useState<string | null>(null);

  useLayoutEffect(() => {
    document.documentElement.dataset.theme = theme;
    window.localStorage.setItem(THEME_KEY, theme);
  }, [theme]);

  const toggleTheme = () => {
    const change = () => setTheme(current => current === "light" ? "dark" : "light");
    if (!document.startViewTransition || matchMedia("(prefers-reduced-motion: reduce)").matches) {
      change();
      return;
    }
    const rect = document.querySelector(".theme-toggle")!.getBoundingClientRect();
    const x = rect.left + rect.width / 2, y = rect.top + rect.height / 2;
    const radius = Math.hypot(Math.max(x, innerWidth - x), Math.max(y, innerHeight - y));
    const transition = document.startViewTransition(() => flushSync(change));
    transition.ready.then(() => {
      document.documentElement.animate({
        clipPath: [`circle(15px at ${x}px ${y}px)`, `circle(${radius}px at ${x}px ${y}px)`],
      }, { duration: 550, easing: "cubic-bezier(.2,.75,.25,1)", pseudoElement: "::view-transition-new(root)" });
    }).catch(() => { /* A newer transition may supersede this one. */ });
  };

  // 启动时检查 token 有效性
  useEffect(() => {
    const token = getToken();
    if (!token) {
      setIsLoggedIn(false);
      return;
    }
    // 有 token，验证是否有效
    getMe()
      .then((user) => {
        setCurrentUser(user.username);
        setIsLoggedIn(true);
      })
      .catch(() => {
        clearToken();
        setIsLoggedIn(false);
      });
  }, []);

  // 认证成功回调
  const onAuthSuccess = useCallback(() => {
    getMe()
      .then((user) => {
        setCurrentUser(user.username);
        setIsLoggedIn(true);
      })
      .catch(() => {
        clearToken();
        setIsLoggedIn(false);
      });
  }, []);

  // 退出登录
  const handleLogout = () => {
    clearToken();
    setIsLoggedIn(false);
    setCurrentUser(null);
    setDocs([]);
    setDocsLoading(true);
    setHealth(null);
    setHealthError(null);
    setDocsError(null);
  };

  useEffect(() => {
    if (!isLoggedIn) return;
    let active = true;
    const refresh = () => checkHealth()
      .then((status) => {
        if (active) { setHealth(status); setHealthError(null); }
      })
      .catch((err) => {
        if (active) { setHealth(null); setHealthError(err.message); }
      });
    void refresh();
    const timer = window.setInterval(refresh, 30000);
    return () => { active = false; window.clearInterval(timer); };
  }, [isLoggedIn, refreshKey]);

  // 列表和图谱共用资料快照。其他标签页只广播变更时间，数据仍用本页的身份读取。
  useEffect(() => {
    if (!isLoggedIn) return;
    let pending: AbortController | undefined;
    let timer: number | undefined;
    function refresh() {
      window.clearTimeout(timer);
      pending?.abort();
      const controller = new AbortController();
      pending = controller;
      let delay = 15000;
      listDocuments(controller.signal)
        .then(items => {
          if (controller.signal.aborted) return;
          if (items.some(doc => doc.graph_status === "pending")) delay = 2500;
          setDocs(current => current.length === items.length &&
            current.every((doc, i) => doc.id === items[i].id &&
              doc.graph_status === items[i].graph_status) ? current : items);
          setDocsError(null);
        })
        .catch(err => { if (!controller.signal.aborted) setDocsError(err.message); })
        .finally(() => {
          if (controller.signal.aborted) return;
          pending = undefined;
          setDocsLoading(false);
          timer = window.setTimeout(checkVisible, delay);
        });
    }
    function onStorage(event: StorageEvent) {
      if (event.key === TOKEN_KEY || event.key === null) window.location.reload();
      if (event.key === LIBRARY_CHANGE) refresh();
    }
    function checkVisible() {
      if (!document.hidden && !pending) refresh();
    }
    refresh();
    window.addEventListener("storage", onStorage);
    document.addEventListener("visibilitychange", checkVisible);
    return () => {
      pending?.abort();
      window.clearTimeout(timer);
      window.removeEventListener("storage", onStorage);
      document.removeEventListener("visibilitychange", checkVisible);
    };
  }, [isLoggedIn, refreshKey]);

  const refresh = () => setRefreshKey(k => k + 1);
  const refreshLibrary = () => {
    refresh();
    localStorage.setItem(LIBRARY_CHANGE, String(Date.now()));
  };
  const onDeleted = (id: string) => {
    setDocs(items => items.filter(doc => doc.id !== id));
    refreshLibrary();
  };

  return (
    <div onPointerMove={illuminate} onPointerDown={illuminate} className={`app-container ${isLoggedIn ? "workspace-shell" : "auth-shell"}`}>
      <header className="app-header">
        <div className="brand-lockup"><span className="brand-mark" />StudyRAG</div>
        <div className="header-actions">
          {currentUser && <span className="user-info" title={currentUser}>
            <span className="user-avatar" aria-hidden="true">{currentUser.slice(0, 1).toUpperCase()}</span>
            <span className="user-name">{currentUser}</span>
          </span>}
          <ThemeToggle theme={theme} onToggle={toggleTheme} compact={!!isLoggedIn} />
          {isLoggedIn && <button type="button" className="liquid icon-button" onClick={handleLogout}
            aria-label="退出登录" title="退出登录"><Icon name="exit" /></button>}
        </div>
      </header>
      {isLoggedIn === null ? (
        <div className="connecting" role="status"><span className="spinner" />正在连接工作区</div>
      ) : isLoggedIn ? (
        <Workspace docs={docs} loading={docsLoading} error={docsError} health={health} healthError={healthError}
          onUploaded={refreshLibrary} onDeleted={onDeleted} onRetry={refresh} theme={theme} />
      ) : <AuthPage onAuthSuccess={onAuthSuccess} />}
    </div>
  );
}

export default App;
