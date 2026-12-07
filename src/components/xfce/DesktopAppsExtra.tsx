import React, { useCallback, useEffect, useRef, useState } from "react";
import {
  AlertTriangle,
  ArrowLeft,
  ArrowRight,
  Bookmark,
  Brush,
  CheckCircle2,
  Clock,
  Download,
  Eraser,
  ExternalLink,
  Eye,
  EyeOff,
  FolderOpen,
  Globe,
  Home,
  Layers,
  Loader2,
  Lock,
  Menu,
  Minus,
  Monitor,
  PaintBucket,
  Plus,
  RefreshCw,
  RotateCcw,
  Search,
  ShieldAlert,
  Smartphone,
  Square,
  Star,
  Trash2,
  Unlock,
  X,
} from "lucide-react";
import type { GuiEventSender, XfceGuiState, XfceWindowState } from "../../types/desktop";

export type UiLayoutMode = "mobile" | "desktop";

interface ExtraAppProps {
  win: XfceWindowState;
  state: XfceGuiState;
  sendEvent: GuiEventSender;
  darkMode: boolean;
  uiMode: UiLayoutMode;
  onToggleUiMode?: () => void;
  sessionId?: string | null;
}

/* -------------------------------------------------------------------------- */
/* Firefox Real Web Browser (Sandboxed iframe + Server HTTP Header Probe)     */
/* -------------------------------------------------------------------------- */

interface SearchEngineOption {
  id: string;
  label: string;
  template: string;
}

const SEARCH_ENGINES: SearchEngineOption[] = [
  { id: "ddg", label: "DuckDuckGo", template: "https://duckduckgo.com/?q=%s" },
  { id: "wiki", label: "Wikipedia", template: "https://en.wikipedia.org/w/index.php?search=%s" },
  { id: "google", label: "Google", template: "https://www.google.com/search?q=%s" },
  { id: "bing", label: "Bing", template: "https://www.bing.com/search?q=%s" },
  { id: "brave", label: "Brave", template: "https://search.brave.com/search?q=%s" },
];

interface BookmarkItem {
  label: string;
  url: string;
}

const DEFAULT_BOOKMARKS: BookmarkItem[] = [
  { label: "Example", url: "https://example.com" },
  { label: "Wikipedia", url: "https://en.m.wikipedia.org/wiki/Arch_Linux" },
  { label: "CERN Web", url: "https://info.cern.ch/hypertext/WWW/TheProject.html" },
  { label: "HTTPBin", url: "https://httpbin.org/" },
  { label: "ArchWiki", url: "https://wiki.archlinux.org/" },
  { label: "Arch Linux", url: "https://archlinux.org/" },
];

type TabStatus = "home" | "probing" | "loading" | "ready" | "blocked" | "error";

interface BrowserTab {
  id: string;
  title: string;
  url: string;
  iframeUrl: string | null;
  iframeKey: number;
  status: TabStatus;
  httpStatus: number | null;
  contentType: string;
  blockReason: string | null;
  errorMsg: string | null;
  history: string[];
  historyIdx: number;
}

interface HistoryEntry {
  id: string;
  url: string;
  title: string;
  time: string;
}

interface DownloadEntry {
  id: string;
  url: string;
  filename: string;
  vfsPath: string | null;
  size: number | null;
  contentType: string;
  status: "downloading" | "done" | "error";
  error?: string;
  time: string;
}

function isSafeHttpUrl(raw: string): boolean {
  try {
    const u = new URL(raw);
    return u.protocol === "http:" || u.protocol === "https:";
  } catch {
    return false;
  }
}

function formatFileSize(bytes: number): string {
  if (bytes < 1024) return `${bytes} B`;
  if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(1)} KB`;
  return `${(bytes / (1024 * 1024)).toFixed(2)} MB`;
}

function defaultTitleForUrl(url: string): string {
  if (!url || url === "about:home" || url === "about:newtab") return "New Tab";
  try {
    const u = new URL(url);
    return u.hostname.replace(/^www\./, "") || url;
  } catch {
    return url.slice(0, 32);
  }
}

function normalizeUserInput(raw: string, engine: SearchEngineOption): string {
  const trimmed = raw.trim();
  if (!trimmed || trimmed.toLowerCase() === "about:home" || trimmed.toLowerCase() === "about:newtab") {
    return "about:home";
  }
  if (/^https?:\/\//i.test(trimmed)) {
    return trimmed;
  }
  // Reject non-http(s) explicit schemes like javascript:, data:, file:
  if (/^[a-z][a-z0-9+.-]*:/i.test(trimmed) && !/^[a-z0-9.-]+:\d+(\/|$)/i.test(trimmed)) {
    return trimmed; // will be rejected by validator with clear error message
  }
  if (!trimmed.includes(" ") && (/^[a-z0-9-]+(\.[a-z0-9-]+)+([:/?#].*)?$/i.test(trimmed) || /^localhost(:\d+)?/i.test(trimmed))) {
    return `https://${trimmed}`;
  }
  return engine.template.replace("%s", encodeURIComponent(trimmed));
}

function makeInitialTab(id = "tab-1"): BrowserTab {
  return {
    id,
    title: "New Tab",
    url: "about:home",
    iframeUrl: null,
    iframeKey: 0,
    status: "home",
    httpStatus: null,
    contentType: "",
    blockReason: null,
    errorMsg: null,
    history: ["about:home"],
    historyIdx: 0,
  };
}

export const FirefoxView: React.FC<ExtraAppProps> = ({
  win,
  state,
  sendEvent,
  darkMode,
  uiMode,
  onToggleUiMode,
  sessionId,
}) => {
  const isMobileUi = uiMode === "mobile";

  const [tabs, setTabs] = useState<BrowserTab[]>(() => [makeInitialTab("tab-1")]);
  const [activeId, setActiveId] = useState("tab-1");
  const [address, setAddress] = useState("about:home");
  const [searchBox, setSearchBox] = useState("");
  const [engineId, setEngineId] = useState("ddg");
  const [bookmarks, setBookmarks] = useState<BookmarkItem[]>(DEFAULT_BOOKMARKS);
  const [historyLog, setHistoryLog] = useState<HistoryEntry[]>([]);
  const [downloads, setDownloads] = useState<DownloadEntry[]>([]);
  const [customDlUrl, setCustomDlUrl] = useState("");
  const [drawer, setDrawer] = useState<null | "tabs" | "history" | "downloads" | "bookmarks" | "menu">(null);

  const abortMapRef = useRef<Map<string, AbortController>>(new Map());
  const engine = SEARCH_ENGINES.find((e) => e.id === engineId) || SEARCH_ENGINES[0];
  const activeTab = tabs.find((t) => t.id === activeId) || tabs[0];

  useEffect(() => {
    setAddress(activeTab.url);
  }, [activeTab.id, activeTab.url]);

  useEffect(() => {
    const map = abortMapRef.current;
    return () => {
      for (const ctrl of map.values()) ctrl.abort();
      map.clear();
    };
  }, []);

  const updateTab = useCallback((tabId: string, patch: Partial<BrowserTab> | ((t: BrowserTab) => BrowserTab)) => {
    setTabs((prev) =>
      prev.map((t) => {
        if (t.id !== tabId) return t;
        return typeof patch === "function" ? patch(t) : { ...t, ...patch };
      })
    );
  }, []);

  const stopLoading = useCallback(
    (tabId: string) => {
      const prev = abortMapRef.current.get(tabId);
      if (prev) {
        prev.abort();
        abortMapRef.current.delete(tabId);
      }
      updateTab(tabId, (t) => {
        if (t.status === "probing" || t.status === "loading") {
          return { ...t, status: t.iframeUrl ? "ready" : t.url === "about:home" ? "home" : "error", errorMsg: t.iframeUrl ? null : "Loading stopped." };
        }
        return t;
      });
    },
    [updateTab]
  );

  const loadUrlInTab = useCallback(
    async (tabId: string, rawInput: string, opts: { pushHistory?: boolean; forceReload?: boolean } = {}) => {
      const pushHistory = opts.pushHistory !== false;
      const normalized = normalizeUserInput(rawInput, engine);

      const existingAbort = abortMapRef.current.get(tabId);
      if (existingAbort) {
        existingAbort.abort();
        abortMapRef.current.delete(tabId);
      }

      if (normalized === "about:home") {
        updateTab(tabId, (t) => {
          const nextHist = pushHistory ? [...t.history.slice(0, t.historyIdx + 1), "about:home"] : t.history;
          return {
            ...t,
            url: "about:home",
            title: "New Tab",
            iframeUrl: null,
            status: "home",
            httpStatus: null,
            contentType: "",
            blockReason: null,
            errorMsg: null,
            history: nextHist,
            historyIdx: pushHistory ? nextHist.length - 1 : t.historyIdx,
          };
        });
        if (tabId === activeId) setAddress("about:home");
        return;
      }

      if (!isSafeHttpUrl(normalized)) {
        updateTab(tabId, (t) => ({
          ...t,
          url: normalized,
          title: "Invalid URL",
          iframeUrl: null,
          status: "error",
          httpStatus: null,
          blockReason: null,
          errorMsg: "Only http:// and https:// URLs are supported.",
        }));
        if (tabId === activeId) setAddress(normalized);
        return;
      }

      const initialTitle = defaultTitleForUrl(normalized);
      updateTab(tabId, (t) => {
        const nextHist = pushHistory ? [...t.history.slice(0, t.historyIdx + 1), normalized] : t.history;
        return {
          ...t,
          url: normalized,
          title: initialTitle,
          status: "probing",
          httpStatus: null,
          blockReason: null,
          errorMsg: null,
          iframeKey: opts.forceReload ? t.iframeKey + 1 : t.iframeKey,
          history: nextHist,
          historyIdx: pushHistory ? nextHist.length - 1 : t.historyIdx,
        };
      });
      if (tabId === activeId) setAddress(normalized);

      const controller = new AbortController();
      abortMapRef.current.set(tabId, controller);

      try {
        const resp = await fetch(`/api/browser/probe?url=${encodeURIComponent(normalized)}`, {
          signal: controller.signal,
        });
        const data = (await resp.json()) as {
          ok: boolean;
          status?: number;
          statusText?: string;
          finalUrl?: string;
          contentType?: string;
          title?: string;
          embeddable?: boolean;
          blockReason?: string | null;
          error?: string;
        };
        if (controller.signal.aborted) return;
        abortMapRef.current.delete(tabId);

        if (!data.ok) {
          updateTab(tabId, {
            iframeUrl: null,
            status: "error",
            errorMsg: data.error || "Failed to reach website.",
          });
          return;
        }

        const resolvedUrl = data.finalUrl && isSafeHttpUrl(data.finalUrl) ? data.finalUrl : normalized;
        const resolvedTitle = (data.title || "").trim() || defaultTitleForUrl(resolvedUrl);

        setHistoryLog((prev) => [
          {
            id: `${Date.now()}-${Math.random().toString(36).slice(2, 6)}`,
            url: resolvedUrl,
            title: resolvedTitle,
            time: new Date().toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" }),
          },
          ...prev.slice(0, 99),
        ]);

        if (!data.embeddable) {
          updateTab(tabId, (t) => ({
            ...t,
            url: resolvedUrl,
            title: resolvedTitle,
            iframeUrl: null,
            status: "blocked",
            httpStatus: data.status ?? null,
            contentType: data.contentType || "",
            blockReason: data.blockReason || "Website forbids embedded framing.",
            errorMsg: null,
          }));
          return;
        }

        updateTab(tabId, (t) => ({
          ...t,
          url: resolvedUrl,
          title: resolvedTitle,
          iframeUrl: resolvedUrl,
          iframeKey: t.iframeKey + 1,
          status: "loading",
          httpStatus: data.status ?? null,
          contentType: data.contentType || "",
          blockReason: null,
          errorMsg: null,
        }));
      } catch (err) {
        if (controller.signal.aborted) return;
        abortMapRef.current.delete(tabId);
        updateTab(tabId, {
          iframeUrl: null,
          status: "error",
          errorMsg: err instanceof Error ? err.message : "Network error while probing URL.",
        });
      }
    },
    [activeId, engine, updateTab]
  );

  const navigate = (raw: string) => {
    setDrawer(null);
    void loadUrlInTab(activeTab.id, raw, { pushHistory: true });
  };

  const goBack = () => {
    if (activeTab.historyIdx <= 0) return;
    const targetIdx = activeTab.historyIdx - 1;
    const targetUrl = activeTab.history[targetIdx];
    updateTab(activeTab.id, { historyIdx: targetIdx });
    void loadUrlInTab(activeTab.id, targetUrl, { pushHistory: false });
  };

  const goForward = () => {
    if (activeTab.historyIdx >= activeTab.history.length - 1) return;
    const targetIdx = activeTab.historyIdx + 1;
    const targetUrl = activeTab.history[targetIdx];
    updateTab(activeTab.id, { historyIdx: targetIdx });
    void loadUrlInTab(activeTab.id, targetUrl, { pushHistory: false });
  };

  const reloadOrStop = () => {
    if (activeTab.status === "probing" || activeTab.status === "loading") {
      stopLoading(activeTab.id);
    } else if (activeTab.url !== "about:home") {
      void loadUrlInTab(activeTab.id, activeTab.url, { pushHistory: false, forceReload: true });
    }
  };

  const addTab = (url = "about:home") => {
    const id = `tab-${Date.now()}-${Math.random().toString(36).slice(2, 6)}`;
    const next = makeInitialTab(id);
    setTabs((prev) => [...prev, next]);
    setActiveId(id);
    setDrawer(null);
    if (url !== "about:home") {
      setTimeout(() => void loadUrlInTab(id, url, { pushHistory: false }), 0);
    }
  };

  const closeTab = (id: string) => {
    const ctrl = abortMapRef.current.get(id);
    if (ctrl) {
      ctrl.abort();
      abortMapRef.current.delete(id);
    }
    if (tabs.length === 1) {
      void loadUrlInTab(id, "about:home", { pushHistory: true });
      return;
    }
    const idx = tabs.findIndex((t) => t.id === id);
    const nextTabs = tabs.filter((t) => t.id !== id);
    setTabs(nextTabs);
    if (activeId === id) {
      setActiveId(nextTabs[Math.max(0, idx - 1)].id);
    }
  };

  const isBookmarked =
    activeTab.url !== "about:home" && bookmarks.some((b) => b.url.replace(/\/$/, "") === activeTab.url.replace(/\/$/, ""));

  const toggleBookmark = () => {
    if (activeTab.url === "about:home" || !isSafeHttpUrl(activeTab.url)) return;
    const norm = activeTab.url.replace(/\/$/, "");
    if (isBookmarked) {
      setBookmarks((prev) => prev.filter((b) => b.url.replace(/\/$/, "") !== norm));
    } else {
      setBookmarks((prev) => [...prev, { label: activeTab.title.slice(0, 24) || defaultTitleForUrl(activeTab.url), url: activeTab.url }]);
    }
  };

  const startDownloadToVfs = async (rawUrl: string) => {
    const trimmed = rawUrl.trim();
    if (!isSafeHttpUrl(trimmed)) {
      setDownloads((prev) => [
        {
          id: `dl-${Date.now()}`,
          url: trimmed || "(empty)",
          filename: "invalid",
          vfsPath: null,
          size: null,
          contentType: "",
          status: "error",
          error: "Only http:// and https:// URLs can be downloaded.",
          time: new Date().toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" }),
        },
        ...prev,
      ]);
      setDrawer("downloads");
      return;
    }
    if (!sessionId) {
      setDownloads((prev) => [
        {
          id: `dl-${Date.now()}`,
          url: trimmed,
          filename: defaultTitleForUrl(trimmed),
          vfsPath: null,
          size: null,
          contentType: "",
          status: "error",
          error: "No active ArchOS session ID available for VFS write.",
          time: new Date().toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" }),
        },
        ...prev,
      ]);
      setDrawer("downloads");
      return;
    }
    const id = `dl-${Date.now()}-${Math.random().toString(36).slice(2, 5)}`;
    const now = new Date().toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" });
    setDownloads((prev) => [
      {
        id,
        url: trimmed,
        filename: trimmed.split("/").filter(Boolean).pop() || "downloading...",
        vfsPath: null,
        size: null,
        contentType: "",
        status: "downloading",
        time: now,
      },
      ...prev,
    ]);
    setDrawer("downloads");

    try {
      const resp = await fetch("/api/browser/download", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ url: trimmed, sessionId, winId: win.id }),
      });
      const json = (await resp.json()) as {
        ok: boolean;
        filename?: string;
        vfsPath?: string;
        size?: number;
        contentType?: string;
        error?: string;
      };
      if (!json.ok) {
        setDownloads((prev) =>
          prev.map((d) => (d.id === id ? { ...d, status: "error", error: json.error || "Download failed." } : d))
        );
        return;
      }
      setDownloads((prev) =>
        prev.map((d) =>
          d.id === id
            ? {
                ...d,
                status: "done",
                filename: json.filename || d.filename,
                vfsPath: json.vfsPath || `~/Downloads/${json.filename}`,
                size: typeof json.size === "number" ? json.size : null,
                contentType: json.contentType || "",
              }
            : d
        )
      );
    } catch (err) {
      setDownloads((prev) =>
        prev.map((d) =>
          d.id === id
            ? { ...d, status: "error", error: err instanceof Error ? err.message : "Network download error." }
            : d
        )
      );
    }
  };

  const isBusy = activeTab.status === "probing" || activeTab.status === "loading";
  const isHttps = activeTab.url.startsWith("https://");

  const chromeBg = darkMode ? "bg-[#1c1b22] text-slate-100 border-[#383742]" : "bg-[#f0f0f4] text-slate-900 border-[#cfcfd8]";
  const tabBarBg = darkMode ? "bg-[#141319] border-[#2e2d38]" : "bg-[#e3e3e8] border-[#c8c8d2]";
  const tabActive = darkMode ? "bg-[#2b2a33] text-white" : "bg-white text-slate-900 shadow-xs";
  const pageBg = darkMode ? "bg-[#23222b] text-slate-100" : "bg-white text-slate-900";
  const cardBg = darkMode ? "bg-[#2b2a35] border-[#3d3b49]" : "bg-slate-50 border-slate-200";
  const inputBg = darkMode ? "bg-[#14131a] border-[#3e3d4c] text-slate-100" : "bg-white border-slate-300 text-slate-900";

  return (
    <div className={`flex flex-col h-full text-xs overflow-hidden relative ${pageBg}`}>
      {/* DESKTOP TAB STRIP (hidden in Mobile layout, replaced by bottom tab switcher sheet) */}
      {!isMobileUi && (
        <div className={`flex items-center gap-1 px-1.5 pt-1.5 pb-1 border-b overflow-x-auto no-scrollbar shrink-0 ${tabBarBg}`}>
          {tabs.map((t) => {
            const isAct = t.id === activeTab.id;
            const tabBusy = t.status === "probing" || t.status === "loading";
            return (
              <div
                key={t.id}
                onClick={() => setActiveId(t.id)}
                className={`flex items-center gap-1.5 px-2.5 py-1.5 rounded-t-md max-w-[190px] min-w-[104px] shrink-0 cursor-pointer transition-colors ${
                  isAct ? tabActive : "opacity-75 hover:opacity-100"
                }`}
                title={`${t.title} — ${t.url}`}
              >
                {tabBusy ? (
                  <Loader2 className="w-3 h-3 text-sky-400 animate-spin shrink-0" />
                ) : (
                  <Globe className="w-3 h-3 text-sky-400 shrink-0" />
                )}
                <span className="truncate flex-1 text-[11px] font-medium">{t.title}</span>
                <button
                  type="button"
                  onClick={(e) => {
                    e.stopPropagation();
                    closeTab(t.id);
                  }}
                  className="p-0.5 rounded hover:bg-current/15 shrink-0 cursor-pointer"
                  aria-label="Close tab"
                >
                  <X className="w-3 h-3" />
                </button>
              </div>
            );
          })}
          <button
            type="button"
            onClick={() => addTab()}
            className="p-1.5 rounded hover:bg-current/10 shrink-0 cursor-pointer"
            title="New Tab"
            aria-label="New Tab"
          >
            <Plus className="w-3.5 h-3.5" />
          </button>
        </div>
      )}

      {/* TOP NAVIGATION & ADDRESS BAR */}
      <div className={`flex items-center gap-1 px-2 ${isMobileUi ? "py-2" : "py-1.5"} border-b shrink-0 relative ${chromeBg}`}>
        {!isMobileUi && (
          <>
            <button
              type="button"
              onClick={goBack}
              disabled={activeTab.historyIdx <= 0}
              className="p-1.5 rounded hover:bg-current/10 disabled:opacity-35 cursor-pointer shrink-0"
              title="Back"
            >
              <ArrowLeft className="w-3.5 h-3.5" />
            </button>
            <button
              type="button"
              onClick={goForward}
              disabled={activeTab.historyIdx >= activeTab.history.length - 1}
              className="p-1.5 rounded hover:bg-current/10 disabled:opacity-35 cursor-pointer shrink-0"
              title="Forward"
            >
              <ArrowRight className="w-3.5 h-3.5" />
            </button>
            <button
              type="button"
              onClick={reloadOrStop}
              className="p-1.5 rounded hover:bg-current/10 cursor-pointer shrink-0"
              title={isBusy ? "Stop loading" : "Reload"}
            >
              {isBusy ? <X className="w-3.5 h-3.5 text-rose-400" /> : <RefreshCw className="w-3.5 h-3.5" />}
            </button>
            <button
              type="button"
              onClick={() => navigate("about:home")}
              className="p-1.5 rounded hover:bg-current/10 cursor-pointer shrink-0"
              title="Home"
            >
              <Home className="w-3.5 h-3.5" />
            </button>
          </>
        )}

        <form
          onSubmit={(e) => {
            e.preventDefault();
            navigate(address);
          }}
          className="flex-1 min-w-0 relative flex items-center"
        >
          <span className="absolute left-2.5 top-1/2 -translate-y-1/2 pointer-events-none opacity-65">
            {isBusy ? (
              <Loader2 className="w-3.5 h-3.5 text-sky-400 animate-spin" />
            ) : isHttps ? (
              <Lock className="w-3 h-3 text-emerald-400" />
            ) : activeTab.url.startsWith("http://") ? (
              <Unlock className="w-3 h-3 text-amber-400" />
            ) : (
              <Search className="w-3 h-3" />
            )}
          </span>
          <input
            type="text"
            value={address}
            onChange={(e) => setAddress(e.target.value)}
            onFocus={(e) => e.currentTarget.select()}
            placeholder={`Search with ${engine.label} or enter URL`}
            className={`w-full pl-8 pr-8 ${isMobileUi ? "py-2 text-xs" : "py-1.5 text-xs"} rounded-full border outline-none focus:border-sky-500 ${inputBg}`}
          />
          {activeTab.url !== "about:home" && isSafeHttpUrl(activeTab.url) && (
            <button
              type="button"
              onClick={toggleBookmark}
              className="absolute right-2.5 top-1/2 -translate-y-1/2 p-0.5 rounded hover:bg-current/10 cursor-pointer"
              title={isBookmarked ? "Remove bookmark" : "Bookmark this page"}
            >
              <Star className={`w-3.5 h-3.5 ${isBookmarked ? "text-amber-400 fill-amber-400" : "opacity-50"}`} />
            </button>
          )}
        </form>

        {isMobileUi ? (
          <button
            type="button"
            onClick={reloadOrStop}
            className="p-2 rounded-full hover:bg-current/10 active:bg-current/20 cursor-pointer shrink-0"
            title={isBusy ? "Stop" : "Reload"}
          >
            {isBusy ? <X className="w-4 h-4 text-rose-400" /> : <RefreshCw className="w-4 h-4" />}
          </button>
        ) : (
          <>
            <select
              value={engineId}
              onChange={(e) => setEngineId(e.target.value)}
              title="Default Search Engine"
              className={`px-1.5 py-1 rounded border text-[11px] outline-none cursor-pointer shrink-0 ${inputBg}`}
            >
              {SEARCH_ENGINES.map((se) => (
                <option key={se.id} value={se.id}>
                  {se.label}
                </option>
              ))}
            </select>
            <button
              type="button"
              onClick={() => setDrawer((d) => (d === "history" ? null : "history"))}
              className={`p-1.5 rounded cursor-pointer shrink-0 ${drawer === "history" ? "bg-sky-500/20 text-sky-400" : "hover:bg-current/10"}`}
              title="History"
            >
              <Clock className="w-3.5 h-3.5" />
            </button>
            <button
              type="button"
              onClick={() => setDrawer((d) => (d === "downloads" ? null : "downloads"))}
              className={`relative p-1.5 rounded cursor-pointer shrink-0 ${drawer === "downloads" ? "bg-sky-500/20 text-sky-400" : "hover:bg-current/10"}`}
              title="Downloads (saved to ~/Downloads)"
            >
              <Download className="w-3.5 h-3.5" />
              {downloads.some((dl) => dl.status === "downloading") && (
                <span className="absolute top-1 right-1 w-1.5 h-1.5 rounded-full bg-sky-400 animate-pulse" />
              )}
            </button>
            {activeTab.url !== "about:home" && isSafeHttpUrl(activeTab.url) && (
              <a
                href={activeTab.url}
                target="_blank"
                rel="noopener noreferrer"
                className="p-1.5 rounded hover:bg-current/10 cursor-pointer shrink-0"
                title="Open current URL externally in system browser"
              >
                <ExternalLink className="w-3.5 h-3.5" />
              </a>
            )}
          </>
        )}

        {onToggleUiMode && (
          <button
            type="button"
            onClick={onToggleUiMode}
            className={`${isMobileUi ? "p-2" : "px-2 py-1"} inline-flex items-center gap-1 rounded hover:bg-current/10 cursor-pointer shrink-0 text-[11px]`}
            title={isMobileUi ? "Switch Browser to Desktop layout" : "Switch Browser to Mobile layout"}
          >
            {isMobileUi ? <Monitor className="w-4 h-4 text-sky-400" /> : <Smartphone className="w-3.5 h-3.5 text-sky-400" />}
            {!isMobileUi && <span className="hidden lg:inline">Mobile</span>}
          </button>
        )}

        {/* Thin loading progress indicator */}
        {isBusy && (
          <div className="absolute left-0 right-0 bottom-0 h-[2px] bg-sky-500/20 overflow-hidden">
            <div className="h-full w-1/2 bg-sky-400 animate-pulse" />
          </div>
        )}
      </div>

      {/* DESKTOP BOOKMARKS BAR */}
      {!isMobileUi && (
        <div className={`flex items-center gap-1 px-2 py-1 border-b overflow-x-auto no-scrollbar text-[11px] shrink-0 ${chromeBg}`}>
          {bookmarks.map((bm) => (
            <button
              key={bm.url}
              type="button"
              onClick={() => navigate(bm.url)}
              className="inline-flex items-center gap-1 px-2 py-0.5 rounded hover:bg-current/10 shrink-0 cursor-pointer"
              title={bm.url}
            >
              <Bookmark className="w-2.5 h-2.5 text-sky-400" />
              <span className="max-w-[130px] truncate">{bm.label}</span>
            </button>
          ))}
        </div>
      )}

      {/* MAIN CONTENT VIEWPORT — all tab iframes stay mounted via CSS hidden so tab/mode switching preserves state */}
      <div className="flex-1 min-h-0 relative overflow-hidden">
        {tabs.map((tab) => {
          const isAct = tab.id === activeTab.id;
          return (
            <div key={tab.id} className={isAct ? "w-full h-full flex flex-col" : "hidden"}>
              {tab.status === "home" ? (
                <div className="flex-1 overflow-y-auto p-4 sm:p-6">
                  <div className="max-w-2xl mx-auto py-4 sm:py-8 space-y-6">
                    <div className="text-center space-y-2">
                      <div className="w-12 h-12 mx-auto rounded-2xl bg-gradient-to-br from-orange-500 via-rose-500 to-purple-600 flex items-center justify-center text-white shadow-lg">
                        <Globe className="w-6 h-6" />
                      </div>
                      <h1 className="text-xl font-bold tracking-tight">Firefox</h1>
                      <p className="text-xs opacity-70">
                        Real web browsing in ArchOS ({state.user}@{state.hostname}) · {isMobileUi ? "Mobile" : "Desktop"} layout
                      </p>
                    </div>

                    <form
                      onSubmit={(e) => {
                        e.preventDefault();
                        if (searchBox.trim()) {
                          navigate(searchBox);
                          setSearchBox("");
                        }
                      }}
                      className="space-y-2"
                    >
                      <div className="relative">
                        <Search className="w-4 h-4 opacity-50 absolute left-3.5 top-1/2 -translate-y-1/2" />
                        <input
                          type="text"
                          value={searchBox}
                          onChange={(e) => setSearchBox(e.target.value)}
                          placeholder={`Search with ${engine.label} or enter https:// URL...`}
                          className={`w-full pl-10 pr-4 py-2.5 rounded-xl border text-sm outline-none focus:border-sky-500 ${inputBg}`}
                        />
                      </div>
                      <div className="flex items-center justify-center gap-1.5 flex-wrap text-[11px]">
                        <span className="opacity-60">Search engine:</span>
                        {SEARCH_ENGINES.map((se) => (
                          <button
                            key={se.id}
                            type="button"
                            onClick={() => setEngineId(se.id)}
                            className={`px-2 py-0.5 rounded border cursor-pointer ${
                              engineId === se.id
                                ? "border-sky-500 bg-sky-500/20 text-sky-300 font-medium"
                                : "border-current/15 opacity-75 hover:opacity-100"
                            }`}
                          >
                            {se.label}
                          </button>
                        ))}
                      </div>
                    </form>

                    <div>
                      <div className="text-[11px] font-semibold uppercase tracking-wider opacity-60 mb-2">
                        Bookmarks
                      </div>
                      <div className={`grid ${isMobileUi ? "grid-cols-2" : "grid-cols-3"} gap-2.5`}>
                        {bookmarks.map((bm) => (
                          <button
                            key={bm.url}
                            type="button"
                            onClick={() => navigate(bm.url)}
                            className={`p-3 rounded-xl border text-left hover:border-sky-500 transition-colors cursor-pointer ${cardBg}`}
                          >
                            <Globe className="w-4 h-4 text-sky-400 mb-1.5" />
                            <div className="font-semibold truncate">{bm.label}</div>
                            <div className="text-[10px] opacity-60 truncate mt-0.5">
                              {bm.url.replace(/^https?:\/\//, "")}
                            </div>
                          </button>
                        ))}
                      </div>
                    </div>

                    <div className={`p-3 rounded-lg border text-[11px] opacity-80 leading-relaxed ${cardBg}`}>
                      Websites render inside a sandboxed browser frame after checking live HTTP response headers. Sites
                      that send <span className="font-mono">X-Frame-Options</span> or{" "}
                      <span className="font-mono">CSP frame-ancestors</span> restrictions cannot be embedded inside a web
                      app and will show an option to open externally in your system browser.
                    </div>
                  </div>
                </div>
              ) : tab.status === "probing" ? (
                <div className="flex-1 flex flex-col items-center justify-center gap-3 p-6 text-center">
                  <Loader2 className="w-7 h-7 text-sky-400 animate-spin" />
                  <div className="font-medium">Connecting to {defaultTitleForUrl(tab.url)}...</div>
                  <div className="font-mono text-[11px] opacity-60 break-all max-w-md">{tab.url}</div>
                  <button
                    type="button"
                    onClick={() => stopLoading(tab.id)}
                    className="px-3 py-1 rounded border border-current/25 hover:bg-current/10 cursor-pointer"
                  >
                    Stop
                  </button>
                </div>
              ) : tab.status === "blocked" ? (
                <div className="flex-1 overflow-y-auto flex items-center justify-center p-5">
                  <div className={`max-w-lg w-full border rounded-xl p-5 space-y-4 ${cardBg}`}>
                    <div className="flex items-start gap-3">
                      <ShieldAlert className="w-7 h-7 text-amber-400 shrink-0 mt-0.5" />
                      <div className="min-w-0">
                        <h2 className="text-sm font-semibold">This website blocks embedded viewing</h2>
                        <p className="text-xs opacity-80 mt-1 leading-relaxed">
                          <span className="font-semibold">{tab.title}</span> returned a real security policy header that
                          prevents it from rendering inside an embedded frame in this web runtime.
                        </p>
                      </div>
                    </div>

                    <div className="p-2.5 rounded bg-black/25 border border-current/10 font-mono text-[11px] space-y-1 break-all">
                      <div>
                        <span className="opacity-60">URL: </span>
                        <span className="text-sky-300">{tab.url}</span>
                      </div>
                      {tab.httpStatus !== null && (
                        <div>
                          <span className="opacity-60">HTTP: </span>
                          <span>{tab.httpStatus}</span>
                        </div>
                      )}
                      {tab.blockReason && (
                        <div>
                          <span className="opacity-60">Policy: </span>
                          <span className="text-amber-300">{tab.blockReason}</span>
                        </div>
                      )}
                    </div>

                    <div className="flex flex-wrap items-center gap-2">
                      {isSafeHttpUrl(tab.url) && (
                        <a
                          href={tab.url}
                          target="_blank"
                          rel="noopener noreferrer"
                          className="inline-flex items-center gap-1.5 px-3.5 py-2 rounded-lg bg-[#3584e4] text-white font-medium hover:bg-sky-500 cursor-pointer"
                        >
                          <ExternalLink className="w-3.5 h-3.5" />
                          <span>Open in System Browser</span>
                        </a>
                      )}
                      {isSafeHttpUrl(tab.url) && (
                        <button
                          type="button"
                          onClick={() => void startDownloadToVfs(tab.url)}
                          className="inline-flex items-center gap-1.5 px-3 py-2 rounded-lg border border-current/20 hover:bg-current/10 cursor-pointer"
                        >
                          <Download className="w-3.5 h-3.5" />
                          <span>Save to ~/Downloads</span>
                        </button>
                      )}
                      <button
                        type="button"
                        onClick={() => navigate("about:home")}
                        className="px-3 py-2 rounded-lg border border-current/15 opacity-80 hover:opacity-100 cursor-pointer"
                      >
                        Home
                      </button>
                    </div>
                  </div>
                </div>
              ) : tab.status === "error" ? (
                <div className="flex-1 overflow-y-auto flex items-center justify-center p-5">
                  <div className={`max-w-lg w-full border rounded-xl p-5 space-y-4 ${cardBg}`}>
                    <div className="flex items-start gap-3">
                      <AlertTriangle className="w-7 h-7 text-rose-400 shrink-0 mt-0.5" />
                      <div className="min-w-0">
                        <h2 className="text-sm font-semibold">Unable to load page</h2>
                        <p className="text-xs opacity-80 mt-1 break-words">{tab.errorMsg || "Network error."}</p>
                        <div className="font-mono text-[11px] opacity-60 mt-2 break-all">{tab.url}</div>
                      </div>
                    </div>
                    <div className="flex flex-wrap items-center gap-2">
                      <button
                        type="button"
                        onClick={() => void loadUrlInTab(tab.id, tab.url, { pushHistory: false, forceReload: true })}
                        className="px-3.5 py-1.5 rounded-lg bg-[#3584e4] text-white font-medium cursor-pointer"
                      >
                        Try Again
                      </button>
                      {isSafeHttpUrl(tab.url) && (
                        <a
                          href={tab.url}
                          target="_blank"
                          rel="noopener noreferrer"
                          className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg border border-current/20 hover:bg-current/10 cursor-pointer"
                        >
                          <ExternalLink className="w-3.5 h-3.5" />
                          <span>Open Externally</span>
                        </a>
                      )}
                    </div>
                  </div>
                </div>
              ) : (
                tab.iframeUrl &&
                isSafeHttpUrl(tab.iframeUrl) && (
                  <div className="flex-1 min-h-0 relative bg-white">
                    <iframe
                      key={`${tab.id}-${tab.iframeKey}`}
                      src={tab.iframeUrl}
                      title={tab.title}
                      sandbox="allow-scripts allow-forms allow-same-origin allow-popups"
                      referrerPolicy="no-referrer"
                      onLoad={() => updateTab(tab.id, { status: "ready" })}
                      onError={() =>
                        updateTab(tab.id, {
                          status: "error",
                          errorMsg: "The embedded frame failed to load this page.",
                        })
                      }
                      className="w-full h-full border-0 bg-white"
                    />
                  </div>
                )
              )}
            </div>
          );
        })}

        {/* OVERLAY DRAWERS (Tabs / History / Downloads / Bookmarks / Mobile Menu) */}
        {drawer && (
          <div
            className="absolute inset-0 z-20 bg-black/45 flex justify-end"
            onClick={() => setDrawer(null)}
          >
            <div
              onClick={(e) => e.stopPropagation()}
              className={`${
                isMobileUi ? "w-full mt-auto max-h-[82%] rounded-t-2xl border-t" : "w-80 h-full border-l"
              } flex flex-col shadow-2xl overflow-hidden ${chromeBg}`}
            >
              <div className="flex items-center justify-between px-3.5 py-2.5 border-b border-current/15 font-semibold">
                <span className="capitalize">
                  {drawer === "tabs"
                    ? `Open Tabs (${tabs.length})`
                    : drawer === "downloads"
                    ? "Downloads (~/Downloads)"
                    : drawer === "history"
                    ? "Browsing History"
                    : drawer === "bookmarks"
                    ? "Bookmarks"
                    : "Browser Menu"}
                </span>
                <button
                  type="button"
                  onClick={() => setDrawer(null)}
                  className="p-1 rounded hover:bg-current/10 cursor-pointer"
                >
                  <X className="w-4 h-4" />
                </button>
              </div>

              <div className="flex-1 overflow-y-auto p-3 space-y-2">
                {drawer === "tabs" && (
                  <>
                    <button
                      type="button"
                      onClick={() => addTab()}
                      className="w-full flex items-center justify-center gap-1.5 py-2 rounded-lg bg-[#3584e4] text-white font-medium cursor-pointer"
                    >
                      <Plus className="w-4 h-4" />
                      <span>New Tab</span>
                    </button>
                    {tabs.map((t) => (
                      <div
                        key={t.id}
                        onClick={() => {
                          setActiveId(t.id);
                          setDrawer(null);
                        }}
                        className={`flex items-center gap-2 p-2.5 rounded-lg border cursor-pointer ${
                          t.id === activeTab.id ? "border-sky-500 bg-sky-500/15" : "border-current/15 hover:bg-current/5"
                        }`}
                      >
                        <Globe className="w-4 h-4 text-sky-400 shrink-0" />
                        <div className="min-w-0 flex-1">
                          <div className="font-medium truncate">{t.title}</div>
                          <div className="text-[10px] opacity-60 truncate font-mono">{t.url}</div>
                        </div>
                        <button
                          type="button"
                          onClick={(e) => {
                            e.stopPropagation();
                            closeTab(t.id);
                          }}
                          className="p-1.5 rounded hover:bg-red-500/20 text-red-400 shrink-0 cursor-pointer"
                        >
                          <X className="w-3.5 h-3.5" />
                        </button>
                      </div>
                    ))}
                  </>
                )}

                {drawer === "menu" && (
                  <div className="space-y-1.5">
                    <button
                      type="button"
                      onClick={() => setDrawer("bookmarks")}
                      className="w-full flex items-center gap-2.5 px-3 py-2.5 rounded-lg hover:bg-current/10 cursor-pointer"
                    >
                      <Bookmark className="w-4 h-4 text-sky-400" />
                      <span>Bookmarks ({bookmarks.length})</span>
                    </button>
                    <button
                      type="button"
                      onClick={() => setDrawer("history")}
                      className="w-full flex items-center gap-2.5 px-3 py-2.5 rounded-lg hover:bg-current/10 cursor-pointer"
                    >
                      <Clock className="w-4 h-4 text-sky-400" />
                      <span>History ({historyLog.length})</span>
                    </button>
                    <button
                      type="button"
                      onClick={() => setDrawer("downloads")}
                      className="w-full flex items-center gap-2.5 px-3 py-2.5 rounded-lg hover:bg-current/10 cursor-pointer"
                    >
                      <Download className="w-4 h-4 text-sky-400" />
                      <span>Downloads ({downloads.length})</span>
                    </button>
                    {activeTab.url !== "about:home" && isSafeHttpUrl(activeTab.url) && (
                      <>
                        <button
                          type="button"
                          onClick={() => void startDownloadToVfs(activeTab.url)}
                          className="w-full flex items-center gap-2.5 px-3 py-2.5 rounded-lg hover:bg-current/10 cursor-pointer"
                        >
                          <Download className="w-4 h-4 text-emerald-400" />
                          <span>Save Current Page to ~/Downloads</span>
                        </button>
                        <a
                          href={activeTab.url}
                          target="_blank"
                          rel="noopener noreferrer"
                          className="w-full flex items-center gap-2.5 px-3 py-2.5 rounded-lg hover:bg-current/10 cursor-pointer"
                        >
                          <ExternalLink className="w-4 h-4 text-amber-400" />
                          <span>Open in System Browser</span>
                        </a>
                      </>
                    )}
                    {onToggleUiMode && (
                      <button
                        type="button"
                        onClick={() => {
                          onToggleUiMode();
                          setDrawer(null);
                        }}
                        className="w-full flex items-center gap-2.5 px-3 py-2.5 rounded-lg hover:bg-current/10 cursor-pointer"
                      >
                        <Monitor className="w-4 h-4 text-sky-400" />
                        <span>Switch to Desktop Browser Layout</span>
                      </button>
                    )}
                    <div className="pt-2 border-t border-current/15">
                      <label className="block text-[11px] opacity-70 mb-1 px-1">Search Engine</label>
                      <select
                        value={engineId}
                        onChange={(e) => setEngineId(e.target.value)}
                        className={`w-full px-2.5 py-2 rounded-lg border text-xs ${inputBg}`}
                      >
                        {SEARCH_ENGINES.map((se) => (
                          <option key={se.id} value={se.id}>
                            {se.label}
                          </option>
                        ))}
                      </select>
                    </div>
                  </div>
                )}

                {drawer === "bookmarks" && (
                  <>
                    {bookmarks.map((bm) => (
                      <div key={bm.url} className="flex items-center gap-2 p-2 rounded-lg border border-current/15">
                        <button
                          type="button"
                          onClick={() => navigate(bm.url)}
                          className="flex-1 min-w-0 text-left cursor-pointer"
                        >
                          <div className="font-medium truncate">{bm.label}</div>
                          <div className="text-[10px] font-mono opacity-60 truncate">{bm.url}</div>
                        </button>
                        <button
                          type="button"
                          onClick={() => setBookmarks((prev) => prev.filter((x) => x.url !== bm.url))}
                          className="p-1 text-rose-400 hover:bg-rose-500/15 rounded cursor-pointer shrink-0"
                        >
                          <Trash2 className="w-3.5 h-3.5" />
                        </button>
                      </div>
                    ))}
                  </>
                )}

                {drawer === "history" && (
                  <>
                    {historyLog.length > 0 && (
                      <button
                        type="button"
                        onClick={() => setHistoryLog([])}
                        className="text-[11px] text-rose-400 hover:underline cursor-pointer"
                      >
                        Clear session history
                      </button>
                    )}
                    {historyLog.length === 0 ? (
                      <div className="opacity-60 py-6 text-center">No pages visited yet in this session.</div>
                    ) : (
                      historyLog.map((h) => (
                        <button
                          key={h.id}
                          type="button"
                          onClick={() => navigate(h.url)}
                          className="w-full text-left p-2 rounded-lg border border-current/15 hover:border-sky-500 cursor-pointer"
                        >
                          <div className="flex items-center justify-between gap-2">
                            <span className="font-medium truncate">{h.title}</span>
                            <span className="text-[10px] font-mono opacity-55 shrink-0">{h.time}</span>
                          </div>
                          <div className="text-[10px] font-mono opacity-60 truncate">{h.url}</div>
                        </button>
                      ))
                    )}
                  </>
                )}

                {drawer === "downloads" && (
                  <>
                    <form
                      onSubmit={(e) => {
                        e.preventDefault();
                        const target = customDlUrl.trim() || (activeTab.url !== "about:home" ? activeTab.url : "");
                        if (target) {
                          void startDownloadToVfs(target);
                          setCustomDlUrl("");
                        }
                      }}
                      className="space-y-1.5 pb-2 border-b border-current/15"
                    >
                      <input
                        type="text"
                        value={customDlUrl}
                        onChange={(e) => setCustomDlUrl(e.target.value)}
                        placeholder={
                          activeTab.url !== "about:home"
                            ? "Direct file URL (blank = current page)"
                            : "https://example.com/file.txt"
                        }
                        className={`w-full px-2.5 py-1.5 rounded border text-xs font-mono outline-none ${inputBg}`}
                      />
                      <div className="flex items-center gap-1.5">
                        <button
                          type="submit"
                          className="flex-1 inline-flex items-center justify-center gap-1 px-2.5 py-1.5 rounded bg-[#3584e4] text-white font-medium cursor-pointer"
                        >
                          <Download className="w-3.5 h-3.5" />
                          <span>Save to ~/Downloads</span>
                        </button>
                        <button
                          type="button"
                          onClick={() => {
                            sendEvent("app.launch", { exec: "thunar", args: ["~/Downloads"] });
                            setDrawer(null);
                          }}
                          className="inline-flex items-center gap-1 px-2.5 py-1.5 rounded border border-current/20 hover:bg-current/10 cursor-pointer"
                          title="Open ~/Downloads in Thunar"
                        >
                          <FolderOpen className="w-3.5 h-3.5" />
                        </button>
                      </div>
                      <div className="text-[10px] opacity-60">
                        Max 512 KB per file in the ephemeral in-memory VFS.
                      </div>
                    </form>

                    {downloads.length === 0 ? (
                      <div className="opacity-60 py-4 text-center">No downloads yet.</div>
                    ) : (
                      downloads.map((dl) => (
                        <div key={dl.id} className="p-2.5 rounded-lg border border-current/15 space-y-1">
                          <div className="flex items-center justify-between gap-2">
                            <span className="font-mono font-medium truncate">{dl.filename}</span>
                            {dl.status === "downloading" ? (
                              <Loader2 className="w-3.5 h-3.5 text-sky-400 animate-spin shrink-0" />
                            ) : dl.status === "done" ? (
                              <CheckCircle2 className="w-3.5 h-3.5 text-emerald-400 shrink-0" />
                            ) : (
                              <AlertTriangle className="w-3.5 h-3.5 text-rose-400 shrink-0" />
                            )}
                          </div>
                          {dl.status === "done" ? (
                            <div className="text-[10px] text-emerald-400 font-mono truncate">
                              {dl.vfsPath} {dl.size !== null ? `· ${formatFileSize(dl.size)}` : ""}
                            </div>
                          ) : dl.status === "error" ? (
                            <div className="text-[10px] text-rose-400 break-words">{dl.error}</div>
                          ) : (
                            <div className="text-[10px] opacity-60">Downloading into VFS...</div>
                          )}
                        </div>
                      ))
                    )}
                  </>
                )}
              </div>
            </div>
          </div>
        )}
      </div>

      {/* MOBILE BOTTOM NAVIGATION BAR */}
      {isMobileUi && (
        <div className={`flex items-center justify-around px-2 py-1.5 border-t shrink-0 safe-pb ${chromeBg}`}>
          <button
            type="button"
            onClick={goBack}
            disabled={activeTab.historyIdx <= 0}
            className="p-2.5 rounded-lg disabled:opacity-35 active:bg-current/15 cursor-pointer"
            aria-label="Back"
          >
            <ArrowLeft className="w-4 h-4" />
          </button>
          <button
            type="button"
            onClick={goForward}
            disabled={activeTab.historyIdx >= activeTab.history.length - 1}
            className="p-2.5 rounded-lg disabled:opacity-35 active:bg-current/15 cursor-pointer"
            aria-label="Forward"
          >
            <ArrowRight className="w-4 h-4" />
          </button>
          <button
            type="button"
            onClick={() => navigate("about:home")}
            className="p-2.5 rounded-lg active:bg-current/15 cursor-pointer"
            aria-label="Home"
          >
            <Home className="w-4 h-4" />
          </button>
          <button
            type="button"
            onClick={() => setDrawer((d) => (d === "tabs" ? null : "tabs"))}
            className="px-2.5 py-1.5 rounded-lg border border-current/30 text-[11px] font-mono font-bold active:bg-current/15 cursor-pointer"
            aria-label="Tabs"
          >
            {tabs.length}
          </button>
          <button
            type="button"
            onClick={() => setDrawer((d) => (d === "menu" ? null : "menu"))}
            className="p-2.5 rounded-lg active:bg-current/15 cursor-pointer"
            aria-label="Browser Menu"
          >
            <Menu className="w-4 h-4" />
          </button>
        </div>
      )}
    </div>
  );
};

/* -------------------------------------------------------------------------- */
/* GIMP Responsive Canvas Image Editor                                        */
/* -------------------------------------------------------------------------- */

type GimpTool = "brush" | "eraser" | "line" | "rect" | "fill";

interface GimpLayer {
  id: string;
  name: string;
  visible: boolean;
  canvas: HTMLCanvasElement;
}

const CANVAS_W = 640;
const CANVAS_H = 420;
const SWATCHES = ["#38bdf8", "#22c55e", "#facc15", "#f97316", "#ef4444", "#a855f7", "#ffffff", "#0f172a"];

function makeLayerCanvas(fillColor?: string): HTMLCanvasElement {
  const c = document.createElement("canvas");
  c.width = CANVAS_W;
  c.height = CANVAS_H;
  if (fillColor) {
    const ctx = c.getContext("2d");
    if (ctx) {
      ctx.fillStyle = fillColor;
      ctx.fillRect(0, 0, CANVAS_W, CANVAS_H);
    }
  }
  return c;
}

export const GimpView: React.FC<ExtraAppProps> = ({ darkMode, uiMode }) => {
  const isMobileUi = uiMode === "mobile";
  const [tool, setTool] = useState<GimpTool>("brush");
  const [color, setColor] = useState("#38bdf8");
  const [brushSize, setBrushSize] = useState(6);
  const [showLayers, setShowLayers] = useState(false);
  const [status, setStatus] = useState("Ready — 640×420 RGB");
  const [layers, setLayers] = useState<GimpLayer[]>(() => [
    { id: "layer-bg", name: "Background", visible: true, canvas: makeLayerCanvas("#1e293b") },
    { id: "layer-1", name: "Layer 1", visible: true, canvas: makeLayerCanvas() },
  ]);
  const [activeLayerId, setActiveLayerId] = useState("layer-1");

  const displayRef = useRef<HTMLCanvasElement>(null);
  const drawingRef = useRef(false);
  const startPtRef = useRef<{ x: number; y: number } | null>(null);
  const lastPtRef = useRef<{ x: number; y: number } | null>(null);
  const snapshotRef = useRef<ImageData | null>(null);
  const undoRef = useRef<{ layerId: string; data: ImageData }[]>([]);

  const composite = useCallback(() => {
    const disp = displayRef.current;
    if (!disp) return;
    const ctx = disp.getContext("2d");
    if (!ctx) return;
    ctx.clearRect(0, 0, CANVAS_W, CANVAS_H);
    const sz = 12;
    for (let y = 0; y < CANVAS_H; y += sz) {
      for (let x = 0; x < CANVAS_W; x += sz) {
        ctx.fillStyle = ((x / sz + y / sz) & 1) === 0 ? "#334155" : "#1e293b";
        ctx.fillRect(x, y, sz, sz);
      }
    }
    for (const layer of layers) {
      if (layer.visible) {
        ctx.drawImage(layer.canvas, 0, 0);
      }
    }
  }, [layers]);

  useEffect(() => {
    composite();
  }, [composite]);

  const getActiveLayer = () => layers.find((l) => l.id === activeLayerId) || layers[layers.length - 1];

  const canvasCoords = (e: React.PointerEvent<HTMLCanvasElement>) => {
    const el = displayRef.current!;
    const rect = el.getBoundingClientRect();
    return {
      x: ((e.clientX - rect.left) / rect.width) * CANVAS_W,
      y: ((e.clientY - rect.top) / rect.height) * CANVAS_H,
    };
  };

  const pushUndo = (layer: GimpLayer) => {
    const ctx = layer.canvas.getContext("2d");
    if (!ctx) return;
    undoRef.current.push({ layerId: layer.id, data: ctx.getImageData(0, 0, CANVAS_W, CANVAS_H) });
    if (undoRef.current.length > 20) undoRef.current.shift();
  };

  const handleUndo = () => {
    const item = undoRef.current.pop();
    if (!item) {
      setStatus("Nothing to undo");
      return;
    }
    const target = layers.find((l) => l.id === item.layerId);
    if (target) {
      target.canvas.getContext("2d")?.putImageData(item.data, 0, 0);
      composite();
      setStatus("Undid last stroke");
    }
  };

  const handlePointerDown = (e: React.PointerEvent<HTMLCanvasElement>) => {
    const layer = getActiveLayer();
    if (!layer || !layer.visible) {
      setStatus("Active layer is hidden");
      return;
    }
    const ctx = layer.canvas.getContext("2d");
    if (!ctx) return;
    e.currentTarget.setPointerCapture(e.pointerId);
    const pt = canvasCoords(e);
    pushUndo(layer);

    if (tool === "fill") {
      ctx.fillStyle = color;
      ctx.fillRect(0, 0, CANVAS_W, CANVAS_H);
      composite();
      setStatus(`Filled ${layer.name}`);
      return;
    }

    drawingRef.current = true;
    startPtRef.current = pt;
    lastPtRef.current = pt;

    if (tool === "line" || tool === "rect") {
      snapshotRef.current = ctx.getImageData(0, 0, CANVAS_W, CANVAS_H);
    } else {
      ctx.save();
      ctx.globalCompositeOperation = tool === "eraser" ? "destination-out" : "source-over";
      ctx.fillStyle = color;
      ctx.beginPath();
      ctx.arc(pt.x, pt.y, brushSize / 2, 0, Math.PI * 2);
      ctx.fill();
      ctx.restore();
      composite();
    }
  };

  const handlePointerMove = (e: React.PointerEvent<HTMLCanvasElement>) => {
    if (!drawingRef.current) return;
    const layer = getActiveLayer();
    const ctx = layer?.canvas.getContext("2d");
    if (!layer || !ctx) return;
    const pt = canvasCoords(e);

    if (tool === "brush" || tool === "eraser") {
      const prev = lastPtRef.current || pt;
      ctx.save();
      ctx.globalCompositeOperation = tool === "eraser" ? "destination-out" : "source-over";
      ctx.strokeStyle = color;
      ctx.lineWidth = brushSize;
      ctx.lineCap = "round";
      ctx.lineJoin = "round";
      ctx.beginPath();
      ctx.moveTo(prev.x, prev.y);
      ctx.lineTo(pt.x, pt.y);
      ctx.stroke();
      ctx.restore();
      lastPtRef.current = pt;
      composite();
    } else if ((tool === "line" || tool === "rect") && snapshotRef.current && startPtRef.current) {
      ctx.putImageData(snapshotRef.current, 0, 0);
      ctx.save();
      ctx.strokeStyle = color;
      ctx.lineWidth = brushSize;
      ctx.lineCap = "round";
      ctx.beginPath();
      if (tool === "line") {
        ctx.moveTo(startPtRef.current.x, startPtRef.current.y);
        ctx.lineTo(pt.x, pt.y);
      } else {
        ctx.strokeRect(
          startPtRef.current.x,
          startPtRef.current.y,
          pt.x - startPtRef.current.x,
          pt.y - startPtRef.current.y
        );
      }
      ctx.stroke();
      ctx.restore();
      composite();
    }
  };

  const handlePointerUp = () => {
    drawingRef.current = false;
    snapshotRef.current = null;
    startPtRef.current = null;
    lastPtRef.current = null;
  };

  const addLayer = () => {
    const id = `layer-${Date.now()}`;
    const next: GimpLayer = {
      id,
      name: `Layer ${layers.length}`,
      visible: true,
      canvas: makeLayerCanvas(),
    };
    setLayers((prev) => [...prev, next]);
    setActiveLayerId(id);
    setStatus(`Added ${next.name}`);
  };

  const removeLayer = (id: string) => {
    if (layers.length <= 1) return;
    const next = layers.filter((l) => l.id !== id);
    setLayers(next);
    if (activeLayerId === id) setActiveLayerId(next[next.length - 1].id);
  };

  const exportPng = () => {
    const disp = displayRef.current;
    if (!disp) return;
    const link = document.createElement("a");
    link.download = "archos-gimp-export.png";
    link.href = disp.toDataURL("image/png");
    link.click();
    setStatus("Exported PNG download");
  };

  const chrome = darkMode ? "bg-[#2b2d30] text-slate-100 border-[#3f4247]" : "bg-[#e5e5e5] text-slate-900 border-[#c5c5c5]";
  const tools: { id: GimpTool; label: string; icon: React.ReactNode }[] = [
    { id: "brush", label: "Brush", icon: <Brush className="w-3.5 h-3.5" /> },
    { id: "eraser", label: "Eraser", icon: <Eraser className="w-3.5 h-3.5" /> },
    { id: "line", label: "Line", icon: <Minus className="w-3.5 h-3.5" /> },
    { id: "rect", label: "Rect", icon: <Square className="w-3.5 h-3.5" /> },
    { id: "fill", label: "Fill", icon: <PaintBucket className="w-3.5 h-3.5" /> },
  ];

  return (
    <div className={`flex flex-col h-full text-xs overflow-hidden select-none ${chrome}`}>
      {/* Top toolbar */}
      <div className={`flex items-center gap-1.5 px-2 py-1.5 border-b overflow-x-auto no-scrollbar shrink-0 ${chrome}`}>
        {tools.map((t) => (
          <button
            key={t.id}
            type="button"
            onClick={() => setTool(t.id)}
            className={`inline-flex items-center gap-1 ${isMobileUi ? "p-2" : "px-2 py-1"} rounded shrink-0 cursor-pointer ${
              tool === t.id ? "bg-[#3584e4] text-white" : "hover:bg-current/10"
            }`}
            title={t.label}
          >
            {t.icon}
            {!isMobileUi && <span>{t.label}</span>}
          </button>
        ))}

        <span className="h-4 w-px bg-current/20 shrink-0" />

        <input
          type="color"
          value={color}
          onChange={(e) => setColor(e.target.value)}
          className="w-6 h-6 rounded border border-current/25 bg-transparent cursor-pointer shrink-0"
          title="Foreground Color"
        />
        {!isMobileUi && (
          <div className="flex items-center gap-1 shrink-0">
            {SWATCHES.map((sw) => (
              <button
                key={sw}
                type="button"
                onClick={() => setColor(sw)}
                style={{ backgroundColor: sw }}
                className={`w-4 h-4 rounded-sm border cursor-pointer ${color === sw ? "border-white scale-110" : "border-black/40"}`}
                aria-label={`Color ${sw}`}
              />
            ))}
          </div>
        )}

        <label className="inline-flex items-center gap-1.5 shrink-0 ml-1">
          <span className="opacity-70 font-mono text-[10px]">{brushSize}px</span>
          <input
            type="range"
            min={1}
            max={40}
            value={brushSize}
            onChange={(e) => setBrushSize(Number(e.target.value))}
            className="w-16"
          />
        </label>

        <div className="ml-auto flex items-center gap-1 shrink-0">
          <button
            type="button"
            onClick={handleUndo}
            className="p-1.5 rounded hover:bg-current/10 cursor-pointer"
            title="Undo"
          >
            <RotateCcw className="w-3.5 h-3.5" />
          </button>
          {isMobileUi && (
            <button
              type="button"
              onClick={() => setShowLayers((v) => !v)}
              className={`inline-flex items-center gap-1 px-2 py-1.5 rounded cursor-pointer ${
                showLayers ? "bg-[#3584e4] text-white" : "hover:bg-current/10"
              }`}
              title="Layers"
            >
              <Layers className="w-3.5 h-3.5" />
            </button>
          )}
          <button
            type="button"
            onClick={exportPng}
            className="inline-flex items-center gap-1 px-2 py-1 rounded bg-sky-600 text-white hover:bg-sky-500 cursor-pointer"
            title="Export PNG"
          >
            <Download className="w-3.5 h-3.5" />
            {!isMobileUi && <span>Export</span>}
          </button>
        </div>
      </div>

      {/* Workspace + Layers */}
      <div className="flex-1 min-h-0 flex relative overflow-hidden">
        <div className="flex-1 min-w-0 bg-[#18191b] flex items-center justify-center p-2 sm:p-4 overflow-auto">
          <canvas
            ref={displayRef}
            width={CANVAS_W}
            height={CANVAS_H}
            onPointerDown={handlePointerDown}
            onPointerMove={handlePointerMove}
            onPointerUp={handlePointerUp}
            onPointerCancel={handlePointerUp}
            className="max-w-full max-h-full w-auto h-auto rounded shadow-2xl border border-white/10 touch-none cursor-crosshair"
          />
        </div>

        {/* Layers panel (docked in desktop mode, slide-over drawer in mobile mode) */}
        <aside
          className={`${
            isMobileUi
              ? showLayers
                ? "flex absolute right-0 top-0 bottom-0 z-20 shadow-2xl"
                : "hidden"
              : "flex"
          } w-44 shrink-0 border-l flex-col ${chrome}`}
        >
          <div className="px-2.5 py-2 border-b border-current/15 flex items-center justify-between font-semibold">
            <span className="inline-flex items-center gap-1.5">
              <Layers className="w-3.5 h-3.5 text-sky-400" />
              Layers
            </span>
            <button
              type="button"
              onClick={addLayer}
              className="p-1 rounded hover:bg-current/10 cursor-pointer"
              title="New Layer"
            >
              <Plus className="w-3.5 h-3.5" />
            </button>
          </div>
          <div className="flex-1 overflow-y-auto p-1.5 space-y-1">
            {[...layers].reverse().map((layer) => {
              const active = layer.id === activeLayerId;
              return (
                <div
                  key={layer.id}
                  onClick={() => setActiveLayerId(layer.id)}
                  className={`flex items-center gap-1.5 px-2 py-1.5 rounded cursor-pointer ${
                    active ? "bg-[#3584e4] text-white" : "hover:bg-current/10"
                  }`}
                >
                  <button
                    type="button"
                    onClick={(e) => {
                      e.stopPropagation();
                      setLayers((prev) =>
                        prev.map((l) => (l.id === layer.id ? { ...l, visible: !l.visible } : l))
                      );
                    }}
                    className="p-0.5 cursor-pointer shrink-0"
                    title="Toggle visibility"
                  >
                    {layer.visible ? <Eye className="w-3 h-3" /> : <EyeOff className="w-3 h-3 opacity-50" />}
                  </button>
                  <span className="truncate flex-1 text-[11px]">{layer.name}</span>
                  {layers.length > 1 && (
                    <button
                      type="button"
                      onClick={(e) => {
                        e.stopPropagation();
                        removeLayer(layer.id);
                      }}
                      className="p-0.5 opacity-70 hover:opacity-100 cursor-pointer shrink-0"
                      title="Delete layer"
                    >
                      <Trash2 className="w-3 h-3" />
                    </button>
                  )}
                </div>
              );
            })}
          </div>
        </aside>
      </div>

      {/* Status bar */}
      <div className={`px-3 py-1 border-t flex items-center justify-between text-[11px] opacity-75 shrink-0 ${chrome}`}>
        <span className="truncate">{status}</span>
        <span className="font-mono shrink-0">{tool} · {brushSize}px</span>
      </div>
    </div>
  );
};
