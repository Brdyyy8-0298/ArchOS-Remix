import React, { useEffect, useLayoutEffect, useMemo, useRef, useState } from "react";
import {
  Activity,
  ArrowDown,
  ArrowLeft,
  ArrowRight,
  ArrowUp,
  BatteryCharging,
  Calendar,
  Camera,
  Check,
  ChevronLeft,
  ChevronRight,
  ClipboardPaste,
  Copy,
  Edit3,
  Eye,
  EyeOff,
  File,
  FilePlus,
  Folder,
  FolderOpen,
  FolderPlus,
  HardDrive,
  Home,
  Image as ImageIcon,
  LayoutGrid,
  List,
  Lock,
  Monitor,
  Music,
  Pause,
  Play,
  Plus,
  RefreshCw,
  Save,
  Scissors,
  Search,
  Settings,
  SkipBack,
  SkipForward,
  Smartphone,
  Terminal as TerminalIcon,
  Trash2,
  Keyboard,
  Volume2,
  VolumeX,
  WrapText,
  ZoomIn,
  ZoomOut,
} from "lucide-react";
import { useViewport } from "../../hooks/useViewport";
import { useTerminalInputBridge } from "../../hooks/useTerminalInputBridge";
import { ShellyStore } from "../shelly/ShellyStore";
import { ArchInstallerTui } from "../installer/ArchInstallerTui";
import { FirefoxView, GimpView, type UiLayoutMode } from "./DesktopAppsExtra";
import { getIconThemePalette, PAPIRUS_FOLDER_HEX } from "./iconTheme";
import { TerminalEditor, type TerminalEditorState } from "./TerminalEditor";
import type {
  GuiEventSender,
  XfceAppEntry,
  XfceConfigSnapshot,
  XfceGuiState,
  XfceWindowState,
} from "../../types/desktop";

interface XfceAppContentProps {
  win: XfceWindowState;
  state: XfceGuiState;
  sendEvent: GuiEventSender;
  darkMode: boolean;
  uiMode?: UiLayoutMode;
  onToggleUiMode?: () => void;
  sessionId?: string | null;
}

function formatBytes(bytes: number): string {
  if (bytes < 1024) return `${bytes} B`;
  if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(1)} KB`;
  return `${(bytes / (1024 * 1024)).toFixed(1)} MB`;
}

function formatDuration(sec: number): string {
  const m = Math.floor(sec / 60);
  const s = sec % 60;
  return `${m}:${String(s).padStart(2, "0")}`;
}

/* -------------------------------------------------------------------------- */
/* Thunar File Manager                                                        */
/* -------------------------------------------------------------------------- */

const ThunarView: React.FC<XfceAppContentProps> = ({ win, state, sendEvent, darkMode, uiMode }) => {
  const viewport = useViewport();
  const isMobileUi = (uiMode ?? (viewport.isMobile ? "mobile" : "desktop")) === "mobile";
  const iconPalette = getIconThemePalette(state.xfconf.appearance.iconTheme, state.xfconf.appearance.folderColor);
  const d = win.data;
  const entries = (d.entries || []) as {
    name: string;
    path: string;
    isDir: boolean;
    isSymlink: boolean;
    size: number;
    mode: string;
    octal: string;
    owner: string;
  }[];
  const [pathInput, setPathInput] = useState(String(d.path || "/home/user"));
  const [promptMode, setPromptMode] = useState<null | "mkdir" | "touch" | "rename" | "chmod">(null);
  const [promptVal, setPromptVal] = useState("");

  useEffect(() => {
    setPathInput(String(d.path || "/home/user"));
  }, [d.path]);

  const act = (action: string, payload: Record<string, unknown> = {}) =>
    sendEvent("app.action", { winId: win.id, action, ...payload });

  const selectedEntry = entries.find((e) => e.path === d.selected) || null;
  const home = `/home/${state.user === "root" ? "root" : state.user}`;
  const places = [
    { label: state.user, path: home, icon: <Home className="w-3.5 h-3.5" /> },
    { label: "Desktop", path: `${home}/Desktop`, icon: <Monitor className="w-3.5 h-3.5" /> },
    { label: "Pictures", path: `${home}/Pictures`, icon: <ImageIcon className="w-3.5 h-3.5" /> },
    { label: "Music", path: `${home}/Music`, icon: <Music className="w-3.5 h-3.5" /> },
    { label: "Trash", path: `${home}/.local/share/Trash/files`, icon: <Trash2 className="w-3.5 h-3.5" /> },
    { label: "File System", path: "/", icon: <HardDrive className="w-3.5 h-3.5" /> },
  ];

  const bg = darkMode ? "bg-[#23272e] text-slate-100" : "bg-[#f6f6f6] text-slate-900";
  const sideBg = darkMode ? "bg-[#1d2026] border-[#353b45]" : "bg-[#ebebeb] border-[#cccccc]";
  const barBg = darkMode ? "bg-[#2a2f38] border-[#353b45]" : "bg-[#efefef] border-[#cccccc]";
  const inputCls = darkMode
    ? "bg-[#171a1f] border-[#3e4451] text-slate-100"
    : "bg-white border-[#c2c2c2] text-slate-900";

  const submitPrompt = (e: React.FormEvent) => {
    e.preventDefault();
    const val = promptVal.trim();
    if (!val) {
      setPromptMode(null);
      return;
    }
    if (promptMode === "mkdir") act("mkdir", { name: val });
    else if (promptMode === "touch") act("touch", { name: val });
    else if (promptMode === "rename" && selectedEntry) act("rename", { path: selectedEntry.path, newName: val });
    else if (promptMode === "chmod" && selectedEntry) act("chmod", { path: selectedEntry.path, mode: val });
    setPromptMode(null);
    setPromptVal("");
  };

  return (
    <div className={`flex flex-col h-full text-xs select-none ${bg}`}>
      {/* Toolbar */}
      <div className={`flex ${isMobileUi ? "flex-wrap gap-1 px-2" : "flex-nowrap gap-1.5 px-2.5"} items-center py-1.5 border-b ${barBg}`}>
        <button
          type="button"
          onClick={() => act("back")}
          disabled={(d.historyIdx || 0) <= 0}
          className={`${isMobileUi ? "p-1.5" : "p-1"} rounded hover:bg-sky-500/15 disabled:opacity-35 cursor-pointer`}
          title="Back"
        >
          <ArrowLeft className="w-3.5 h-3.5" />
        </button>
        <button
          type="button"
          onClick={() => act("forward")}
          disabled={(d.historyIdx || 0) >= (d.history?.length || 1) - 1}
          className={`${isMobileUi ? "p-1.5" : "p-1"} rounded hover:bg-sky-500/15 disabled:opacity-35 cursor-pointer`}
          title="Forward"
        >
          <ArrowRight className="w-3.5 h-3.5" />
        </button>
        <button
          type="button"
          onClick={() => act("up")}
          className={`${isMobileUi ? "p-1.5" : "p-1"} rounded hover:bg-sky-500/15 cursor-pointer`}
          title="Parent Folder"
        >
          <ArrowUp className="w-3.5 h-3.5" />
        </button>
        <button
          type="button"
          onClick={() => act("refresh")}
          className={`${isMobileUi ? "p-1.5" : "p-1"} rounded hover:bg-sky-500/15 cursor-pointer`}
          title="Reload"
        >
          <RefreshCw className="w-3.5 h-3.5" />
        </button>

        <form
          className={isMobileUi ? "order-last w-full" : "flex-1 mx-1"}
          onSubmit={(e) => {
            e.preventDefault();
            act("navigate", { path: pathInput });
          }}
        >
          <input
            type="text"
            value={pathInput}
            onChange={(e) => setPathInput(e.target.value)}
            className={`w-full px-2.5 py-1 rounded border text-xs font-mono outline-none focus:border-sky-500 ${inputCls}`}
          />
        </form>

        <button
          type="button"
          onClick={() => {
            setPromptMode("mkdir");
            setPromptVal("New Folder");
          }}
          className="p-1 rounded hover:bg-sky-500/15 cursor-pointer"
          title="Create Folder"
        >
          <FolderPlus className="w-3.5 h-3.5" />
        </button>
        <button
          type="button"
          onClick={() => {
            setPromptMode("touch");
            setPromptVal("notes.txt");
          }}
          className="p-1 rounded hover:bg-sky-500/15 cursor-pointer"
          title="Create Document"
        >
          <FilePlus className="w-3.5 h-3.5" />
        </button>
        {d.clipboard && (
          <button
            type="button"
            onClick={() => act("paste")}
            className="inline-flex items-center gap-1 px-2 py-1 rounded bg-sky-500/20 text-sky-400 hover:bg-sky-500/30 cursor-pointer"
            title={`Paste ${d.clipboard.path}`}
          >
            <ClipboardPaste className="w-3.5 h-3.5" />
            <span>Paste</span>
          </button>
        )}
        <button
          type="button"
          onClick={() => act("toggleHidden")}
          className={`p-1 rounded cursor-pointer ${d.showHidden ? "bg-sky-500/20 text-sky-400" : "hover:bg-sky-500/15"}`}
          title="Show Hidden Files"
        >
          {d.showHidden ? <Eye className="w-3.5 h-3.5" /> : <EyeOff className="w-3.5 h-3.5" />}
        </button>
        <button
          type="button"
          onClick={() => act("setViewMode", { mode: d.viewMode === "details" ? "icons" : "details" })}
          className="p-1 rounded hover:bg-sky-500/15 cursor-pointer"
          title="Toggle Icon/Detailed View"
        >
          {d.viewMode === "details" ? <LayoutGrid className="w-3.5 h-3.5" /> : <List className="w-3.5 h-3.5" />}
        </button>
        <button
          type="button"
          onClick={() => act("openTerminalHere")}
          className="p-1 rounded hover:bg-sky-500/15 cursor-pointer"
          title="Open Terminal Here"
        >
          <TerminalIcon className="w-3.5 h-3.5" />
        </button>
      </div>

      {/* Inline Action Prompt */}
      {promptMode && (
        <form onSubmit={submitPrompt} className={`flex items-center gap-2 px-3 py-1.5 border-b ${barBg}`}>
          <span className="font-medium">
            {promptMode === "mkdir" && "New Folder:"}
            {promptMode === "touch" && "New Document:"}
            {promptMode === "rename" && "Rename to:"}
            {promptMode === "chmod" && "Octal Permissions (e.g. 755):"}
          </span>
          <input
            autoFocus
            type="text"
            value={promptVal}
            onChange={(e) => setPromptVal(e.target.value)}
            className={`px-2 py-0.5 rounded border text-xs font-mono outline-none ${inputCls}`}
          />
          <button type="submit" className="px-2 py-0.5 rounded bg-sky-600 text-white cursor-pointer">
            OK
          </button>
          <button type="button" onClick={() => setPromptMode(null)} className="px-2 py-0.5 rounded border border-current/20 cursor-pointer">
            Cancel
          </button>
        </form>
      )}

      {d.error && (
        <div className="px-3 py-1.5 bg-red-500/15 text-red-400 border-b border-red-500/30">{String(d.error)}</div>
      )}

      {/* Mobile Places strip */}
      {isMobileUi && (
        <div className={`flex items-center gap-1 px-2 py-1.5 border-b overflow-x-auto no-scrollbar shrink-0 ${sideBg}`}>
          {places.map((p) => {
            const active = d.path === p.path;
            return (
              <button
                key={p.path}
                type="button"
                onClick={() => act("navigate", { path: p.path })}
                className={`inline-flex items-center gap-1.5 px-2.5 py-1 rounded text-[11px] shrink-0 cursor-pointer ${
                  active ? "bg-[#3584e4] text-white" : "hover:bg-sky-500/10"
                }`}
              >
                {p.icon}
                <span>{p.label}</span>
              </button>
            );
          })}
        </div>
      )}

      {/* Split body */}
      <div className="flex-1 min-h-0 flex">
        {!isMobileUi && (
          <aside className={`w-36 shrink-0 border-r p-2 space-y-0.5 overflow-y-auto ${sideBg}`}>
          <div className="px-2 py-1 text-[10px] font-semibold uppercase tracking-wider opacity-60">Places</div>
          {places.map((p) => {
            const active = d.path === p.path;
            return (
              <button
                key={p.path}
                type="button"
                onClick={() => act("navigate", { path: p.path })}
                className={`w-full flex items-center gap-2 px-2 py-1.5 rounded text-left cursor-pointer ${
                  active ? "bg-[#3584e4] text-white" : "hover:bg-sky-500/10"
                }`}
              >
                {p.icon}
                <span className="truncate">{p.label}</span>
              </button>
            );
          })}
          </aside>
        )}

        <div className="flex-1 min-w-0 flex flex-col">
          <div className={`flex-1 overflow-auto ${isMobileUi ? "p-2" : "p-3"}`} onClick={() => act("select", { path: null })}>
            {entries.length === 0 ? (
              <div className="h-full flex items-center justify-center opacity-50">Folder is empty</div>
            ) : d.viewMode === "details" ? (
              <table className="w-full text-left border-collapse">
                <thead>
                  <tr className="border-b border-current/15 opacity-65">
                    <th className={`${isMobileUi ? "py-1.5" : "py-1"} px-2 font-medium`}>Name</th>
                    <th className={`${isMobileUi ? "py-1.5" : "py-1"} px-2 font-medium`}>Size</th>
                    {!isMobileUi && <th className="py-1 px-2 font-medium">Permissions</th>}
                    {!isMobileUi && <th className="py-1 px-2 font-medium">Owner</th>}
                  </tr>
                </thead>
                <tbody>
                  {entries.map((ent) => {
                    const sel = d.selected === ent.path;
                    return (
                      <tr
                        key={ent.path}
                        onClick={(e) => {
                          e.stopPropagation();
                          if ((viewport.isTouch || isMobileUi) && sel) {
                            act("openEntry", { path: ent.path });
                          } else {
                            act("select", { path: ent.path });
                          }
                        }}
                        onDoubleClick={() => act("openEntry", { path: ent.path })}
                        className={`cursor-pointer ${sel ? "bg-[#3584e4] text-white" : "hover:bg-sky-500/10"}`}
                      >
                        <td className={`${isMobileUi ? "py-2" : "py-1"} px-2 flex items-center gap-2 min-w-0`}>
                          {ent.isDir ? (
                            <Folder
                              className={`${isMobileUi ? "w-4 h-4" : "w-3.5 h-3.5"} shrink-0`}
                              style={{ color: sel ? "#ffffff" : iconPalette.folderColor, fill: sel ? "none" : iconPalette.folderFill }}
                            />
                          ) : (
                            <File className={`${isMobileUi ? "w-4 h-4" : "w-3.5 h-3.5"} opacity-75 shrink-0`} />
                          )}
                          <span className="truncate">{ent.name}</span>
                        </td>
                        <td className={`${isMobileUi ? "py-2" : "py-1"} px-2 font-mono tabular-nums whitespace-nowrap`}>{ent.isDir ? "--" : formatBytes(ent.size)}</td>
                        {!isMobileUi && <td className="py-1 px-2 font-mono">{ent.mode}</td>}
                        {!isMobileUi && <td className="py-1 px-2">{ent.owner}</td>}
                      </tr>
                    );
                  })}
                </tbody>
              </table>
            ) : (
              <div className={`grid gap-2 ${isMobileUi ? "grid-cols-3" : "grid-cols-5"}`}>
                {entries.map((ent) => {
                  const sel = d.selected === ent.path;
                  return (
                    <button
                      key={ent.path}
                      type="button"
                      onClick={(e) => {
                        e.stopPropagation();
                        if (viewport.isTouch && sel) {
                          act("openEntry", { path: ent.path });
                        } else {
                          act("select", { path: ent.path });
                        }
                      }}
                      onDoubleClick={() => act("openEntry", { path: ent.path })}
                      className={`flex flex-col items-center gap-1 p-2 rounded text-center cursor-pointer ${
                        sel ? "bg-[#3584e4] text-white" : "hover:bg-sky-500/10"
                      }`}
                    >
                      {ent.isDir ? (
                        <Folder
                          className="w-8 h-8"
                          style={{ color: sel ? "#ffffff" : iconPalette.folderColor, fill: sel ? "none" : iconPalette.folderFill }}
                        />
                      ) : (
                        <File className="w-8 h-8 opacity-80" />
                      )}
                      <span className="w-full truncate text-[11px]">{ent.name}</span>
                    </button>
                  );
                })}
              </div>
            )}
          </div>

          {/* Selection action footer */}
          <div className={`px-3 py-1.5 border-t flex items-center justify-between gap-2 ${barBg}`}>
            <span className="opacity-75 truncate">
              {selectedEntry
                ? `"${selectedEntry.name}" (${selectedEntry.mode}, ${selectedEntry.owner})`
                : `${entries.length} item${entries.length === 1 ? "" : "s"}`}
            </span>
            {selectedEntry && (
              <div className="flex items-center gap-1 shrink-0">
                <button
                  type="button"
                  onClick={() => act("openEntry", { path: selectedEntry.path })}
                  className="px-2 py-0.5 rounded hover:bg-sky-500/20 cursor-pointer"
                >
                  Open
                </button>
                <button
                  type="button"
                  onClick={() => act("copy", { path: selectedEntry.path })}
                  className="p-1 rounded hover:bg-sky-500/20 cursor-pointer"
                  title="Copy"
                >
                  <Copy className="w-3 h-3" />
                </button>
                <button
                  type="button"
                  onClick={() => act("cut", { path: selectedEntry.path })}
                  className="p-1 rounded hover:bg-sky-500/20 cursor-pointer"
                  title="Cut"
                >
                  <Scissors className="w-3 h-3" />
                </button>
                <button
                  type="button"
                  onClick={() => {
                    setPromptMode("rename");
                    setPromptVal(selectedEntry.name);
                  }}
                  className="p-1 rounded hover:bg-sky-500/20 cursor-pointer"
                  title="Rename"
                >
                  <Edit3 className="w-3 h-3" />
                </button>
                <button
                  type="button"
                  onClick={() => {
                    setPromptMode("chmod");
                    setPromptVal(selectedEntry.octal);
                  }}
                  className="p-1 rounded hover:bg-sky-500/20 cursor-pointer"
                  title="Permissions"
                >
                  <Lock className="w-3 h-3" />
                </button>
                <button
                  type="button"
                  onClick={() => act("delete", { path: selectedEntry.path })}
                  className="p-1 rounded hover:bg-red-500/20 text-red-400 cursor-pointer"
                  title="Move to Trash"
                >
                  <Trash2 className="w-3 h-3" />
                </button>
              </div>
            )}
          </div>
        </div>
      </div>
    </div>
  );
};

/* -------------------------------------------------------------------------- */
/* Mousepad Text Editor                                                       */
/* -------------------------------------------------------------------------- */

const MousepadView: React.FC<XfceAppContentProps> = ({ win, sendEvent, darkMode }) => {
  const d = win.data;
  const [text, setText] = useState(String(d.content || ""));
  const [pathBar, setPathBar] = useState<"open" | "save" | null>(null);
  const [targetPath, setTargetPath] = useState(String(d.path || "~/notes.txt"));
  const syncTimerRef = useRef<number | null>(null);

  useEffect(() => {
    setText(String(d.content || ""));
    setTargetPath(String(d.path || "~/notes.txt"));
  }, [win.id, d.docVersion, d.path, d.savedContent]);

  useEffect(() => {
    return () => {
      if (syncTimerRef.current) window.clearTimeout(syncTimerRef.current);
    };
  }, []);

  const act = (action: string, payload: Record<string, unknown> = {}) =>
    sendEvent("app.action", { winId: win.id, action, ...payload });

  const isDirty = Boolean(d.dirty) || text !== String(d.savedContent || "");
  const bg = darkMode ? "bg-[#1e2228] text-slate-100" : "bg-white text-slate-900";
  const bar = darkMode ? "bg-[#2a2f38] border-[#353b45]" : "bg-[#efefef] border-[#cccccc]";

  return (
    <div className={`flex flex-col h-full text-xs ${bg}`}>
      <div className={`flex items-center gap-1 sm:gap-1.5 px-2.5 py-1.5 border-b overflow-x-auto no-scrollbar shrink-0 ${bar}`}>
        <button
          type="button"
          onClick={() => {
            if (syncTimerRef.current) window.clearTimeout(syncTimerRef.current);
            act("newFile");
          }}
          className="px-2 py-1 rounded hover:bg-sky-500/15 cursor-pointer"
        >
          New
        </button>
        <button
          type="button"
          onClick={() => setPathBar(pathBar === "open" ? null : "open")}
          className="inline-flex items-center gap-1 px-2 py-1 rounded hover:bg-sky-500/15 cursor-pointer"
        >
          <FolderOpen className="w-3.5 h-3.5" />
          <span>Open</span>
        </button>
        <button
          type="button"
          onClick={() => {
            if (syncTimerRef.current) window.clearTimeout(syncTimerRef.current);
            if (!d.path) {
              setPathBar("save");
            } else {
              act("save", { path: d.path, content: text });
            }
          }}
          className="inline-flex items-center gap-1 px-2 py-1 rounded hover:bg-sky-500/15 cursor-pointer"
        >
          <Save className="w-3.5 h-3.5" />
          <span>Save</span>
        </button>
        <button
          type="button"
          onClick={() => setPathBar(pathBar === "save" ? null : "save")}
          className="px-2 py-1 rounded hover:bg-sky-500/15 cursor-pointer"
        >
          Save As
        </button>
        <span className="ml-auto opacity-65 font-mono truncate max-w-[240px]">
          {d.path || "Untitled"}{isDirty ? " *" : ""}
        </span>
      </div>

      {pathBar && (
        <form
          onSubmit={(e) => {
            e.preventDefault();
            if (syncTimerRef.current) window.clearTimeout(syncTimerRef.current);
            if (pathBar === "open") {
              act("openFile", { path: targetPath });
            } else {
              act("saveAs", { path: targetPath, content: text });
            }
            setPathBar(null);
          }}
          className={`flex items-center gap-2 px-3 py-1.5 border-b ${bar}`}
        >
          <span>{pathBar === "open" ? "Open VFS File:" : "Save VFS File:"}</span>
          <input
            autoFocus
            type="text"
            value={targetPath}
            onChange={(e) => setTargetPath(e.target.value)}
            className="flex-1 px-2 py-0.5 rounded border border-current/25 bg-transparent font-mono outline-none"
          />
          <button type="submit" className="px-2.5 py-0.5 rounded bg-sky-600 text-white cursor-pointer">
            {pathBar === "open" ? "Open" : "Save"}
          </button>
        </form>
      )}

      <textarea
        value={text}
        onChange={(e) => {
          const next = e.target.value;
          setText(next);
          if (syncTimerRef.current) window.clearTimeout(syncTimerRef.current);
          syncTimerRef.current = window.setTimeout(() => {
            act("updateContent", { content: next });
          }, 250);
        }}
        onBlur={() => {
          if (syncTimerRef.current) {
            window.clearTimeout(syncTimerRef.current);
            syncTimerRef.current = null;
          }
          if (text !== String(d.content || "")) {
            act("updateContent", { content: text });
          }
        }}
        spellCheck={false}
        className="flex-1 w-full p-3 font-mono text-[13px] leading-relaxed bg-transparent outline-none resize-none"
        placeholder="Type text to edit inside the ArchOS virtual filesystem..."
      />

      <div className={`px-3 py-1 border-t flex items-center justify-between text-[11px] opacity-75 ${bar}`}>
        <span>{String(d.status || "Ready")}</span>
        <span className="font-mono tabular-nums">
          {text.split("\n").length} lines · {text.length} chars
        </span>
      </div>
    </div>
  );
};

/* -------------------------------------------------------------------------- */
/* xfce4-terminal                                                             */
/* -------------------------------------------------------------------------- */

const TERM_FG_COLORS: Record<number, string> = {
  30: "#1e293b",
  31: "#ef4444",
  32: "#22c55e",
  33: "#eab308",
  34: "#3b82f6",
  35: "#d946ef",
  36: "#06b6d4",
  37: "#e2e8f0",
  90: "#64748b",
  91: "#f87171",
  92: "#4ade80",
  93: "#facc15",
  94: "#60a5fa",
  95: "#e879f9",
  96: "#22d3ee",
  97: "#f8fafc",
};

const TERM_BG_COLORS: Record<number, string> = {
  40: "#0f172a",
  41: "#dc2626",
  42: "#16a34a",
  43: "#ca8a04",
  44: "#2563eb",
  45: "#c026d3",
  46: "#0891b2",
  47: "#e2e8f0",
  100: "#334155",
  101: "#ef4444",
  102: "#22c55e",
  103: "#eab308",
  104: "#3b82f6",
  105: "#d946ef",
  106: "#06b6d4",
  107: "#f8fafc",
};

function renderAnsiLine(line: string): React.ReactNode {
  // Fast path if no ESC codes
  if (!line.includes("\x1b")) {
    return line.length === 0 ? "\u00a0" : line;
  }

  interface SgrState {
    fg: string | null;
    bg: string | null;
    bold: boolean;
    dim: boolean;
    italic: boolean;
    underline: boolean;
    reverse: boolean;
  }

  let st: SgrState = {
    fg: null,
    bg: null,
    bold: false,
    dim: false,
    italic: false,
    underline: false,
    reverse: false,
  };

  const spans: React.ReactNode[] = [];
  const regex = /\x1b\[([0-9;]*)m/g;
  let lastIndex = 0;
  let keyIdx = 0;
  let match: RegExpExecArray | null;

  const pushSegment = (text: string) => {
    if (!text) return;
    const fg = st.reverse ? st.bg || "#0b0f17" : st.fg || undefined;
    const bg = st.reverse ? st.fg || "#e2e8f0" : st.bg || undefined;
    spans.push(
      <span
        key={keyIdx++}
        style={{
          color: fg,
          backgroundColor: bg,
          opacity: st.dim ? 0.65 : 1,
        }}
        className={[
          st.bold ? "font-bold" : "",
          st.italic ? "italic" : "",
          st.underline ? "underline" : "",
        ]
          .filter(Boolean)
          .join(" ") || undefined}
      >
        {text}
      </span>
    );
  };

  while ((match = regex.exec(line)) !== null) {
    if (match.index > lastIndex) {
      pushSegment(line.slice(lastIndex, match.index));
    }
    const rawParams = match[1];
    const codes = rawParams ? rawParams.split(";").map((x) => (x === "" ? 0 : parseInt(x, 10) || 0)) : [0];
    for (let i = 0; i < codes.length; i++) {
      const p = codes[i];
      if (p === 0) {
        st = { fg: null, bg: null, bold: false, dim: false, italic: false, underline: false, reverse: false };
      } else if (p === 1) st.bold = true;
      else if (p === 2) st.dim = true;
      else if (p === 3) st.italic = true;
      else if (p === 4) st.underline = true;
      else if (p === 7) st.reverse = true;
      else if (p === 22) {
        st.bold = false;
        st.dim = false;
      } else if (p === 23) st.italic = false;
      else if (p === 24) st.underline = false;
      else if (p === 27) st.reverse = false;
      else if (p === 39) st.fg = null;
      else if (p === 49) st.bg = null;
      else if (TERM_FG_COLORS[p]) st.fg = TERM_FG_COLORS[p];
      else if (TERM_BG_COLORS[p]) st.bg = TERM_BG_COLORS[p];
      else if (p === 38 && codes[i + 1] === 2 && codes.length >= i + 5) {
        st.fg = `rgb(${codes[i + 2]},${codes[i + 3]},${codes[i + 4]})`;
        i += 4;
      } else if (p === 48 && codes[i + 1] === 2 && codes.length >= i + 5) {
        st.bg = `rgb(${codes[i + 2]},${codes[i + 3]},${codes[i + 4]})`;
        i += 4;
      }
    }
    lastIndex = regex.lastIndex;
  }

  if (lastIndex < line.length) {
    pushSegment(line.slice(lastIndex));
  }

  return spans.length > 0 ? spans : "\u00a0";
}

const XfceTerminalView: React.FC<XfceAppContentProps> = ({ win, sendEvent, uiMode, onToggleUiMode }) => {
  const viewport = useViewport();
  const effectiveUiMode: UiLayoutMode = uiMode ?? (viewport.isMobile ? "mobile" : "desktop");
  const isMobileUi = effectiveUiMode === "mobile";
  const d = win.data;
  const lines = (d.lines || []) as string[];
  const history = (d.history || []) as string[];
  const cwd = String(d.cwd || "/home/user");
  const promptUser = String(d.promptUser || "user");
  const hostname = String(d.hostname || "archos");
  const isContinuation = Boolean(d.pendingBuffer);
  const execSeq = Number(d.execSeq || 0);
  const completion = d.completion as { seq: number; input: string; cursorPos: number } | null | undefined;
  const editor = d.editor as TerminalEditorState | null | undefined;

  const isRoot = promptUser === "root";
  const homeDir = isRoot ? "/root" : `/home/${promptUser}`;
  const shortCwd =
    cwd === homeDir ? "~" : cwd.startsWith(`${homeDir}/`) ? `~/${cwd.slice(homeDir.length + 1)}` : cwd;

  const [inputVal, setInputVal] = useState("");
  const [cursorPos, setCursorPos] = useState(0);
  const [composingText, setComposingText] = useState("");
  const [histIdx, setHistIdx] = useState(-1);
  const [draftBeforeHist, setDraftBeforeHist] = useState("");
  const [isTermFocused, setIsTermFocused] = useState(true);
  const [ctrlLatch, setCtrlLatch] = useState(false);
  const [wrapLines, setWrapLines] = useState(() => !viewport.isMobile);

  // Synchronous mirror of line buffer so rapid IME compositionend + Enter never reads stale React state
  const lineRef = useRef({ val: "", cursor: 0 });
  const setLineState = (nextVal: string, nextCursor: number) => {
    const clamped = Math.max(0, Math.min(nextVal.length, nextCursor));
    lineRef.current = { val: nextVal, cursor: clamped };
    setInputVal(nextVal);
    setCursorPos(clamped);
  };

  const termRef = useRef<HTMLDivElement>(null);
  const mobileInputRef = useRef<HTMLTextAreaElement>(null);
  const autoScrollRef = useRef(true);
  const lastCompSeqRef = useRef<number>(completion?.seq ?? 0);
  const wasEditorOpenRef = useRef<boolean>(Boolean(editor));

  const focusTerminal = () => {
    mobileInputRef.current?.focus({ preventScroll: true });
  };

  // Focus terminal when window becomes focused or after closing embedded editor (desktop)
  useEffect(() => {
    const editorOpen = Boolean(editor);
    if (win.focused && !win.minimized && !editorOpen && !viewport.isTouch && !viewport.isMobile) {
      requestAnimationFrame(() => {
        mobileInputRef.current?.focus({ preventScroll: true });
      });
    }
    wasEditorOpenRef.current = editorOpen;
  }, [win.id, win.focused, win.minimized, editor, viewport.isTouch, viewport.isMobile]);

  // Keep active prompt visible when mobile virtual keyboard opens/resizes
  useEffect(() => {
    if (editor) return;
    const el = termRef.current;
    if (el && autoScrollRef.current) {
      requestAnimationFrame(() => {
        el.scrollTop = el.scrollHeight;
      });
    }
  }, [viewport.visualHeight, viewport.keyboardOpen, editor]);

  // Apply backend Tab-completion update exactly once per sequence number
  useEffect(() => {
    if (!completion) return;
    if (completion.seq > lastCompSeqRef.current) {
      lastCompSeqRef.current = completion.seq;
      setLineState(completion.input, completion.cursorPos);
      autoScrollRef.current = true;
    }
  }, [completion]);

  useLayoutEffect(() => {
    if (editor) return;
    const el = termRef.current;
    if (!el || !autoScrollRef.current) return;
    el.scrollTop = el.scrollHeight;
  }, [lines.length, execSeq, inputVal, composingText, cwd, editor]);

  const snapScrollToBottom = () => {
    autoScrollRef.current = true;
    const el = termRef.current;
    if (el) el.scrollTop = el.scrollHeight;
  };

  const runCmd = (c: string) => {
    snapScrollToBottom();
    sendEvent("app.action", { winId: win.id, action: "runCommand", command: c });
  };

  const handleScroll = () => {
    const el = termRef.current;
    if (!el) return;
    const distFromBottom = el.scrollHeight - el.scrollTop - el.clientHeight;
    autoScrollRef.current = distFromBottom <= 18;
  };

  const handleTerminalClick = () => {
    const sel = window.getSelection();
    if (sel && !sel.isCollapsed && sel.toString().length > 0) {
      return;
    }
    focusTerminal();
  };

  const insertAtCursor = (text: string) => {
    const { val, cursor } = lineRef.current;
    const before = val.slice(0, cursor);
    const after = val.slice(cursor);
    setLineState(before + text + after, before.length + text.length);
    snapScrollToBottom();
  };

  const pasteText = (pasted: string) => {
    if (!pasted) return;
    const normalized = pasted.replace(/\r\n/g, "\n").replace(/\r/g, "\n");
    if (!normalized.includes("\n")) {
      insertAtCursor(normalized);
      return;
    }
    const { val, cursor } = lineRef.current;
    const parts = normalized.split("\n");
    const firstCmd = val.slice(0, cursor) + parts[0] + val.slice(cursor);
    runCmd(firstCmd);
    for (let i = 1; i < parts.length - 1; i++) {
      runCmd(parts[i]);
    }
    const trailing = parts[parts.length - 1] || "";
    setLineState(trailing, trailing.length);
    setHistIdx(-1);
    setDraftBeforeHist("");
    snapScrollToBottom();
  };

  const submitCurrentLine = () => {
    const toRun = lineRef.current.val;
    setLineState("", 0);
    setComposingText("");
    setHistIdx(-1);
    setDraftBeforeHist("");
    runCmd(toRun);
  };

  const deleteBackward = () => {
    const { val, cursor } = lineRef.current;
    if (cursor > 0) {
      setLineState(val.slice(0, cursor - 1) + val.slice(cursor), cursor - 1);
    }
    snapScrollToBottom();
  };

  const deleteForward = () => {
    const { val, cursor } = lineRef.current;
    if (cursor < val.length) {
      setLineState(val.slice(0, cursor) + val.slice(cursor + 1), cursor);
    }
    snapScrollToBottom();
  };

  const triggerInterrupt = () => {
    sendEvent("app.action", { winId: win.id, action: "interrupt", input: lineRef.current.val });
    setLineState("", 0);
    setComposingText("");
    setHistIdx(-1);
    setDraftBeforeHist("");
    setCtrlLatch(false);
    snapScrollToBottom();
  };

  const triggerEof = () => {
    const { val, cursor } = lineRef.current;
    if (val.length === 0) {
      sendEvent("app.action", { winId: win.id, action: "eof" });
    } else if (cursor < val.length) {
      setLineState(val.slice(0, cursor) + val.slice(cursor + 1), cursor);
    }
    setCtrlLatch(false);
  };

  const triggerClear = () => {
    sendEvent("app.action", { winId: win.id, action: "clear" });
    setCtrlLatch(false);
    snapScrollToBottom();
  };

  const triggerTabComplete = () => {
    snapScrollToBottom();
    sendEvent("app.action", {
      winId: win.id,
      action: "complete",
      input: lineRef.current.val,
      cursorPos: lineRef.current.cursor,
    });
  };

  const historyPrev = () => {
    if (history.length === 0) return;
    if (histIdx < 0) {
      setDraftBeforeHist(lineRef.current.val);
      const idx = history.length - 1;
      const val = history[idx] || "";
      setHistIdx(idx);
      setLineState(val, val.length);
    } else if (histIdx > 0) {
      const idx = histIdx - 1;
      const val = history[idx] || "";
      setHistIdx(idx);
      setLineState(val, val.length);
    }
    snapScrollToBottom();
  };

  const historyNext = () => {
    if (histIdx >= 0 && histIdx < history.length - 1) {
      const idx = histIdx + 1;
      const val = history[idx] || "";
      setHistIdx(idx);
      setLineState(val, val.length);
    } else if (histIdx >= 0) {
      setHistIdx(-1);
      setLineState(draftBeforeHist, draftBeforeHist.length);
    }
    snapScrollToBottom();
  };

  const applyCtrlChar = (rawChar: string): boolean => {
    const k = rawChar.toLowerCase();
    const { val, cursor } = lineRef.current;
    if (k === "c") {
      triggerInterrupt();
      return true;
    }
    if (k === "d") {
      triggerEof();
      return true;
    }
    if (k === "l") {
      triggerClear();
      return true;
    }
    if (k === "a") {
      setLineState(val, 0);
      return true;
    }
    if (k === "e") {
      setLineState(val, val.length);
      return true;
    }
    if (k === "u") {
      setLineState(val.slice(cursor), 0);
      return true;
    }
    if (k === "k") {
      setLineState(val.slice(0, cursor), cursor);
      return true;
    }
    if (k === "w") {
      const before = val.slice(0, cursor).replace(/\s+$/, "");
      const lastSpace = before.lastIndexOf(" ");
      const cutTo = lastSpace === -1 ? 0 : lastSpace + 1;
      setLineState(val.slice(0, cutTo) + val.slice(cursor), cutTo);
      return true;
    }
    return false;
  };

  useTerminalInputBridge(mobileInputRef, {
    enabled: !editor,
    onText: insertAtCursor,
    onPaste: pasteText,
    onEnter: submitCurrentLine,
    onBackspace: deleteBackward,
    onDelete: deleteForward,
    onComposingChange: setComposingText,
    isCtrlArmed: () => ctrlLatch,
    onCtrlArmedChar: (ch) => {
      setCtrlLatch(false);
      return applyCtrlChar(ch);
    },
    onSpecialKey: (e) => {
      if (e.ctrlKey && !e.altKey) {
        const k = e.key.toLowerCase();
        if (e.shiftKey && k === "c") {
          const sel = window.getSelection();
          if (sel && !sel.isCollapsed && sel.toString().length > 0) {
            navigator.clipboard?.writeText(sel.toString()).catch(() => {});
          }
          return true;
        }
        if (e.shiftKey && k === "v") {
          navigator.clipboard?.readText().then((txt) => pasteText(txt)).catch(() => {});
          return true;
        }
        if (k === "c") {
          const sel = window.getSelection();
          if (sel && !sel.isCollapsed && sel.toString().length > 0) {
            navigator.clipboard?.writeText(sel.toString()).catch(() => {});
            return true;
          }
          triggerInterrupt();
          return true;
        }
        if (k === "v") {
          return false; // Allow native paste event
        }
        return applyCtrlChar(k);
      }

      if (e.key === "ArrowLeft") {
        setLineState(lineRef.current.val, lineRef.current.cursor - 1);
        return true;
      }
      if (e.key === "ArrowRight") {
        setLineState(lineRef.current.val, lineRef.current.cursor + 1);
        return true;
      }
      if (e.key === "Home") {
        setLineState(lineRef.current.val, 0);
        return true;
      }
      if (e.key === "End") {
        setLineState(lineRef.current.val, lineRef.current.val.length);
        return true;
      }
      if (e.key === "ArrowUp") {
        historyPrev();
        return true;
      }
      if (e.key === "ArrowDown") {
        historyNext();
        return true;
      }
      if (e.key === "Tab") {
        triggerTabComplete();
        return true;
      }
      return false;
    },
  });

  const beforeCursor = inputVal.slice(0, cursorPos);
  const atCursor = cursorPos < inputVal.length ? inputVal[cursorPos] : " ";
  const afterCursor = cursorPos < inputVal.length ? inputVal.slice(cursorPos + 1) : "";
  const showMobileBar = !editor && (uiMode ? isMobileUi : viewport.isCompact || viewport.isTouch);

  return (
    <div className="flex flex-col h-full bg-[#0b0f17] text-slate-200 font-mono text-xs overflow-hidden relative">
      {/* Compact XFCE Terminal Header Strip */}
      <div className={`flex items-center gap-2 ${isMobileUi ? "px-2.5" : "px-3"} py-1 bg-[#141923] border-b border-slate-800 text-[11px] text-slate-400 shrink-0 select-none overflow-x-auto no-scrollbar`}>
        <span className={`truncate font-mono ${isMobileUi ? "max-w-[120px] shrink-0" : "shrink"}`}>
          {editor ? `${editor.prog} — ${editor.filepath || "[New File]"}` : isMobileUi ? shortCwd : cwd}
        </span>
        {!editor && (
          <div className="ml-auto flex items-center gap-1 sm:gap-1.5 shrink-0">
            {["ls -la", "pacman -Q", "fastfetch", "clear"].map((quick) => (
              <button
                key={quick}
                type="button"
                onMouseDown={(e) => e.preventDefault()}
                onClick={() => {
                  runCmd(quick);
                  focusTerminal();
                }}
                className="px-2 py-0.5 rounded bg-slate-800 hover:bg-slate-700 text-slate-300 cursor-pointer shrink-0"
              >
                {quick}
              </button>
            ))}
            <button
              type="button"
              onMouseDown={(e) => e.preventDefault()}
              onClick={() => setWrapLines((w) => !w)}
              className={`p-1 rounded cursor-pointer shrink-0 ${
                wrapLines ? "bg-sky-500/20 text-sky-300" : "bg-slate-800 text-slate-400 hover:text-slate-200"
              }`}
              title={wrapLines ? "Line wrap ON (click for horizontal scroll)" : "Horizontal scroll ON (click to wrap)"}
            >
              <WrapText className="w-3.5 h-3.5" />
            </button>
            {onToggleUiMode && (
              <button
                type="button"
                onMouseDown={(e) => e.preventDefault()}
                onClick={() => {
                  onToggleUiMode();
                  focusTerminal();
                }}
                className="p-1 rounded bg-slate-800 text-slate-300 hover:text-sky-300 cursor-pointer shrink-0"
                title={isMobileUi ? "Switch terminal to Desktop layout" : "Switch terminal to Mobile layout"}
              >
                {isMobileUi ? <Monitor className="w-3.5 h-3.5" /> : <Smartphone className="w-3.5 h-3.5" />}
              </button>
            )}
          </div>
        )}
      </div>

      {editor ? (
        <div className="flex-1 min-h-0 overflow-hidden">
          <TerminalEditor
            editor={editor}
            focused={win.focused && !win.minimized}
            uiMode={effectiveUiMode}
            onSave={(targetPath, content, closeAfter = false) => {
              sendEvent("app.action", {
                winId: win.id,
                action: "editorSave",
                path: targetPath,
                content,
                closeAfter,
              });
            }}
            onClose={() => {
              sendEvent("app.action", { winId: win.id, action: "editorClose" });
            }}
          />
        </div>
      ) : (
        <>
          {/* Single authoritative hidden textarea for both physical and mobile virtual keyboards */}
          <textarea
            ref={mobileInputRef}
            rows={1}
            inputMode="text"
            autoCapitalize="none"
            autoComplete="off"
            autoCorrect="off"
            spellCheck={false}
            enterKeyHint="send"
            aria-label="Terminal keyboard input"
            onFocus={() => {
              setIsTermFocused(true);
              snapScrollToBottom();
            }}
            onBlur={() => setIsTermFocused(false)}
            className="sr-only resize-none overflow-hidden"
          />

          {/* Live Interactive Terminal Canvas (scrollback + inline prompt; no duplicate key listeners) */}
          <div
            ref={termRef}
            onScroll={handleScroll}
            onClick={handleTerminalClick}
            className={`flex-1 min-h-0 overflow-y-auto terminal-scroll leading-[1.45] select-text outline-none cursor-text ${
              isMobileUi ? "p-2.5 text-[11.5px]" : "p-3 text-[12.5px]"
            } ${
              wrapLines ? "whitespace-pre-wrap break-words overflow-x-hidden" : "whitespace-pre overflow-x-auto"
            }`}
          >
            {lines.map((ln, idx) => (
              <div key={idx} className="min-h-[1.45em]">
                {renderAnsiLine(ln)}
              </div>
            ))}

            {/* Integrated Inline Shell Prompt */}
            <div className="min-h-[1.45em]">
              {isContinuation ? (
                <span className="text-slate-300">&gt; </span>
              ) : (
                <>
                  <span className="text-slate-300">[</span>
                  <span className={isRoot ? "text-[#f87171] font-bold" : "text-[#4ade80] font-bold"}>
                    {promptUser}
                  </span>
                  <span className="text-slate-400">@</span>
                  <span className="text-[#22d3ee]">{hostname}</span>
                  <span> </span>
                  <span className="text-[#60a5fa] font-bold">{shortCwd}</span>
                  <span className="text-slate-300">]{isRoot ? "#" : "$"} </span>
                </>
              )}
              <span className="text-slate-100">{beforeCursor}</span>
              {composingText && (
                <span className="text-sky-200 underline decoration-sky-400 underline-offset-2">
                  {composingText}
                </span>
              )}
              <span
                className={
                  isTermFocused
                    ? "bg-sky-400 text-[#0b0f17] font-semibold"
                    : "border border-sky-400/70 text-slate-100"
                }
              >
                {atCursor}
              </span>
              <span className="text-slate-100">{afterCursor}</span>
            </div>
          </div>

          {/* Mobile / Touch Terminal Shortcut Toolbar */}
          {showMobileBar && (
            <div className="flex items-center gap-1 px-2 py-1.5 bg-[#121722] border-t border-slate-800 overflow-x-auto no-scrollbar text-[11px] shrink-0 select-none safe-pb">
              <button
                type="button"
                onMouseDown={(e) => e.preventDefault()}
                onClick={() => mobileInputRef.current?.focus({ preventScroll: true })}
                className="px-2 py-1.5 rounded bg-slate-800 text-sky-300 shrink-0 cursor-pointer"
                title="Open Virtual Keyboard"
                aria-label="Open Virtual Keyboard"
              >
                <Keyboard className="w-3.5 h-3.5" />
              </button>
              <button
                type="button"
                onMouseDown={(e) => e.preventDefault()}
                onClick={() => setCtrlLatch((v) => !v)}
                className={`px-2.5 py-1 rounded font-semibold shrink-0 cursor-pointer ${
                  ctrlLatch ? "bg-sky-500 text-slate-950" : "bg-slate-800 text-slate-200"
                }`}
              >
                Ctrl
              </button>
              <button
                type="button"
                onMouseDown={(e) => e.preventDefault()}
                onClick={triggerTabComplete}
                className="px-2.5 py-1 rounded bg-slate-800 active:bg-sky-500 active:text-slate-950 text-slate-200 shrink-0 cursor-pointer"
              >
                Tab
              </button>
              <button
                type="button"
                onMouseDown={(e) => e.preventDefault()}
                onClick={() => setCtrlLatch(false)}
                className="px-2 py-1 rounded bg-slate-800 text-slate-200 shrink-0 cursor-pointer"
              >
                Esc
              </button>
              <button
                type="button"
                onMouseDown={(e) => e.preventDefault()}
                onClick={triggerInterrupt}
                className="px-2 py-1 rounded bg-slate-800 text-rose-300 shrink-0 cursor-pointer"
              >
                ^C
              </button>
              <button
                type="button"
                onMouseDown={(e) => e.preventDefault()}
                onClick={triggerClear}
                className="px-2 py-1 rounded bg-slate-800 text-slate-200 shrink-0 cursor-pointer"
              >
                ^L
              </button>
              <button
                type="button"
                onMouseDown={(e) => e.preventDefault()}
                onClick={triggerEof}
                className="px-2 py-1 rounded bg-slate-800 text-slate-200 shrink-0 cursor-pointer"
              >
                ^D
              </button>
              <button
                type="button"
                onMouseDown={(e) => e.preventDefault()}
                onClick={historyPrev}
                className="px-2.5 py-1 rounded bg-slate-800 active:bg-sky-500 active:text-slate-950 text-slate-200 shrink-0 cursor-pointer"
                aria-label="History up"
              >
                ↑
              </button>
              <button
                type="button"
                onMouseDown={(e) => e.preventDefault()}
                onClick={historyNext}
                className="px-2.5 py-1 rounded bg-slate-800 active:bg-sky-500 active:text-slate-950 text-slate-200 shrink-0 cursor-pointer"
                aria-label="History down"
              >
                ↓
              </button>
              <button
                type="button"
                onMouseDown={(e) => e.preventDefault()}
                onClick={() => setLineState(lineRef.current.val, lineRef.current.cursor - 1)}
                className="px-2.5 py-1 rounded bg-slate-800 text-slate-200 shrink-0 cursor-pointer"
                aria-label="Cursor left"
              >
                ←
              </button>
              <button
                type="button"
                onMouseDown={(e) => e.preventDefault()}
                onClick={() => setLineState(lineRef.current.val, lineRef.current.cursor + 1)}
                className="px-2.5 py-1 rounded bg-slate-800 text-slate-200 shrink-0 cursor-pointer"
                aria-label="Cursor right"
              >
                →
              </button>
              <button
                type="button"
                onMouseDown={(e) => e.preventDefault()}
                onClick={() => setLineState(lineRef.current.val, 0)}
                className="px-2 py-1 rounded bg-slate-800 text-slate-300 shrink-0 cursor-pointer"
              >
                Home
              </button>
              <button
                type="button"
                onMouseDown={(e) => e.preventDefault()}
                onClick={() => setLineState(lineRef.current.val, lineRef.current.val.length)}
                className="px-2 py-1 rounded bg-slate-800 text-slate-300 shrink-0 cursor-pointer"
              >
                End
              </button>
              {["|", ">", "~", "/"].map((sym) => (
                <button
                  key={sym}
                  type="button"
                  onMouseDown={(e) => e.preventDefault()}
                  onClick={() => insertAtCursor(sym)}
                  className="px-2.5 py-1 rounded bg-slate-800 text-sky-300 font-bold shrink-0 cursor-pointer"
                >
                  {sym}
                </button>
              ))}
            </div>
          )}
        </>
      )}
    </div>
  );
};

/* -------------------------------------------------------------------------- */
/* xfce4-settings                                                             */
/* -------------------------------------------------------------------------- */

const XfceSettingsView: React.FC<XfceAppContentProps> = ({ win, state, sendEvent, darkMode, uiMode }) => {
  const isMobileUi = uiMode === "mobile";
  const snap: XfceConfigSnapshot = state.xfconf;
  const tab = String(win.data.tab || "overview");

  const setTab = (t: string) => sendEvent("app.action", { winId: win.id, action: "setTab", tab: t });
  const updateXfconf = (channel: string, prop: string, value: unknown) =>
    sendEvent("app.action", { winId: win.id, action: "updateXfconf", channel, prop, value });

  const bg = darkMode ? "bg-[#23272e] text-slate-100" : "bg-[#f5f5f5] text-slate-900";
  const sideBg = darkMode ? "bg-[#1c2026] border-[#353b45]" : "bg-[#eaeaea] border-[#cfcfcf]";
  const cardBg = darkMode ? "bg-[#2a2f38] border-[#3a404c]" : "bg-white border-[#d4d4d4]";

  const tabs = [
    { id: "overview", label: "All Settings" },
    { id: "appearance", label: "Appearance" },
    { id: "xfwm4", label: "Window Manager" },
    { id: "panel", label: "Panel" },
    { id: "desktop", label: "Desktop" },
    { id: "keyboard", label: "Keyboard" },
    { id: "power", label: "Power Manager" },
    { id: "session", label: "Session & Startup" },
  ];

  const allPlugins = [
    { id: "applicationsmenu", label: "Applications Menu" },
    { id: "launchers", label: "Quick Launchers" },
    { id: "tasklist", label: "Window Buttons" },
    { id: "separator", label: "Expanding Separator" },
    { id: "pager", label: "Workspace Switcher" },
    { id: "systray", label: "Notification Area" },
    { id: "clock", label: "Clock" },
    { id: "showdesktop", label: "Show Desktop" },
  ];

  return (
    <div className={`flex ${isMobileUi ? "flex-col" : "flex-row"} h-full text-xs overflow-hidden ${bg}`}>
      <aside className={`${isMobileUi ? "w-full border-b flex-row gap-1 overflow-x-auto" : "w-44 border-r flex-col gap-0.5 overflow-y-auto"} shrink-0 p-2 flex no-scrollbar ${sideBg}`}>
        {tabs.map((t) => (
          <button
            key={t.id}
            type="button"
            onClick={() => setTab(t.id)}
            className={`${isMobileUi ? "" : "w-full"} text-left px-2.5 py-1.5 rounded shrink-0 cursor-pointer ${
              tab === t.id ? "bg-[#3584e4] text-white font-medium" : "hover:bg-sky-500/10"
            }`}
          >
            {t.label}
          </button>
        ))}
      </aside>

      <div className={`flex-1 min-h-0 overflow-y-auto ${isMobileUi ? "p-3.5" : "p-5"} space-y-5`}>
        {tab === "overview" && (
          <div>
            <h2 className="text-sm font-semibold mb-3">XFCE 4 Settings Manager</h2>
            <div className={`grid ${isMobileUi ? "grid-cols-2" : "grid-cols-3"} gap-3`}>
              {tabs
                .filter((t) => t.id !== "overview")
                .map((t) => (
                  <button
                    key={t.id}
                    type="button"
                    onClick={() => setTab(t.id)}
                    className={`border rounded-md p-3 text-left hover:border-sky-500 transition-colors cursor-pointer ${cardBg}`}
                  >
                    <Settings className="w-5 h-5 text-sky-400 mb-1.5" />
                    <div className="font-medium">{t.label}</div>
                    <div className="text-[11px] opacity-65 mt-0.5">Configure via xfconf XML</div>
                  </button>
                ))}
            </div>
          </div>
        )}

        {tab === "appearance" && (
          <div className="space-y-4">
            <h2 className="text-sm font-semibold">Appearance (xsettings)</h2>
            <div className={`border rounded-md p-4 space-y-3 ${cardBg}`}>
              <div>
                <div className="font-medium mb-1.5">GTK Style</div>
                <div className="grid grid-cols-2 gap-2">
                  {["Greybird", "Greybird-dark", "Adwaita", "Adwaita-dark", "Arc-Dark", "Xfce-4.6"].map((th) => (
                    <button
                      key={th}
                      type="button"
                      onClick={() => updateXfconf("xsettings", "/Net/ThemeName", th)}
                      className={`px-3 py-2 rounded border text-left cursor-pointer ${
                        snap.appearance.gtkTheme === th
                          ? "border-sky-500 bg-sky-500/15 font-medium"
                          : "border-current/15 hover:bg-sky-500/10"
                      }`}
                    >
                      {th}
                    </button>
                  ))}
                </div>
              </div>

              <div>
                <div className="font-medium mb-1.5">Icon Theme</div>
                <select
                  value={snap.appearance.iconTheme}
                  onChange={(e) => updateXfconf("xsettings", "/Net/IconThemeName", e.target.value)}
                  className="px-2.5 py-1.5 rounded border border-current/25 bg-transparent"
                >
                  {["elementary-xfce", "elementary-xfce-dark", "Papirus", "Papirus-Dark", "Papirus-Light", "Adwaita"].map((ic) => (
                    <option key={ic} value={ic} className="text-slate-900">
                      {ic}
                    </option>
                  ))}
                </select>
                {snap.appearance.iconTheme.toLowerCase().startsWith("papirus") && (
                  <div className="mt-3 space-y-2">
                    <div className="flex items-center justify-between">
                      <span className="font-medium">Papirus Folder Color</span>
                      <span className="text-[11px] font-mono opacity-70">{snap.appearance.folderColor || "blue"}</span>
                    </div>
                    <div className="flex flex-wrap gap-1.5">
                      {Object.entries(PAPIRUS_FOLDER_HEX).map(([colorKey, meta]) => {
                        const active = (snap.appearance.folderColor || "blue").toLowerCase() === colorKey;
                        return (
                          <button
                            key={colorKey}
                            type="button"
                            onClick={() => updateXfconf("xsettings", "/Papirus/FolderColor", colorKey)}
                            className={`inline-flex items-center gap-1.5 px-2 py-1 rounded border text-[11px] cursor-pointer ${
                              active ? "border-sky-500 bg-sky-500/15 font-medium" : "border-current/15 hover:bg-sky-500/10"
                            }`}
                            title={`Apply ${meta.label} folders (papirus-folders -C ${colorKey})`}
                          >
                            <span
                              className="w-2.5 h-2.5 rounded-full shrink-0"
                              style={{ backgroundColor: meta.main }}
                            />
                            <span>{meta.label}</span>
                          </button>
                        );
                      })}
                    </div>
                    <div className="text-[11px] opacity-65">
                      Syncs GTK 2/3/4 settings automatically. Pairs well with Arc-Dark or Greybird-dark.
                    </div>
                  </div>
                )}
              </div>

              <div>
                <div className="font-medium mb-1.5">Default Font</div>
                <select
                  value={snap.appearance.fontName}
                  onChange={(e) => updateXfconf("xsettings", "/Gtk/FontName", e.target.value)}
                  className="px-2.5 py-1.5 rounded border border-current/25 bg-transparent"
                >
                  {[
                    "Plus Jakarta Sans 10",
                    "Cantarell 10",
                    "Noto Sans 10",
                    "DejaVu Sans 10",
                    "JetBrains Mono 10",
                  ].map((fn) => (
                    <option key={fn} value={fn} className="text-slate-900">
                      {fn}
                    </option>
                  ))}
                </select>
              </div>

              <label className="flex items-center gap-2 cursor-pointer pt-1">
                <input
                  type="checkbox"
                  checked={snap.appearance.darkMode}
                  onChange={(e) => updateXfconf("xsettings", "/Xfce/DarkMode", e.target.checked)}
                />
                <span>Prefer dark application palette</span>
              </label>
            </div>
          </div>
        )}

        {tab === "xfwm4" && (
          <div className="space-y-4">
            <h2 className="text-sm font-semibold">Window Manager (xfwm4)</h2>
            <div className={`border rounded-md p-4 space-y-3 ${cardBg}`}>
              <div>
                <div className="font-medium mb-1.5">Decoration Theme</div>
                <div className="flex flex-wrap gap-2">
                  {["Greybird", "Greybird-dark", "Adwaita", "Arc-Dark", "Default-hdpi"].map((th) => (
                    <button
                      key={th}
                      type="button"
                      onClick={() => updateXfconf("xfwm4", "/general/theme", th)}
                      className={`px-3 py-1.5 rounded border cursor-pointer ${
                        snap.xfwm4.theme === th ? "border-sky-500 bg-sky-500/15 font-medium" : "border-current/15"
                      }`}
                    >
                      {th}
                    </button>
                  ))}
                </div>
              </div>

              <div className="flex items-center justify-between">
                <span>Number of Workspaces</span>
                <input
                  type="number"
                  min={1}
                  max={8}
                  value={snap.xfwm4.workspaceCount}
                  onChange={(e) => updateXfconf("xfwm4", "/general/workspace_count", Number(e.target.value) || 4)}
                  className="w-16 px-2 py-1 rounded border border-current/25 bg-transparent text-center"
                />
              </div>

              <div className="flex items-center justify-between">
                <span>Title Alignment</span>
                <select
                  value={snap.xfwm4.titleAlignment}
                  onChange={(e) => updateXfconf("xfwm4", "/general/title_alignment", e.target.value)}
                  className="px-2 py-1 rounded border border-current/25 bg-transparent"
                >
                  <option value="center" className="text-slate-900">Center</option>
                  <option value="left" className="text-slate-900">Left</option>
                </select>
              </div>

              <label className="flex items-center gap-2 cursor-pointer">
                <input
                  type="checkbox"
                  checked={snap.xfwm4.snapToBorder}
                  onChange={(e) => updateXfconf("xfwm4", "/general/snap_to_border", e.target.checked)}
                />
                <span>Snap windows to screen borders when dragging</span>
              </label>
              <label className="flex items-center gap-2 cursor-pointer">
                <input
                  type="checkbox"
                  checked={snap.xfwm4.snapToWindows}
                  onChange={(e) => updateXfconf("xfwm4", "/general/snap_to_windows", e.target.checked)}
                />
                <span>Snap windows to other windows</span>
              </label>
              <label className="flex items-center gap-2 cursor-pointer">
                <input
                  type="checkbox"
                  checked={snap.xfwm4.clickToFocus}
                  onChange={(e) => updateXfconf("xfwm4", "/general/click_to_focus", e.target.checked)}
                />
                <span>Click to focus windows</span>
              </label>
            </div>
          </div>
        )}

        {tab === "panel" && (
          <div className="space-y-4">
            <h2 className="text-sm font-semibold">XFCE Panel Preferences</h2>
            <div className={`border rounded-md p-4 space-y-3 ${cardBg}`}>
              <div className="grid grid-cols-2 gap-3">
                <div>
                  <div className="opacity-75 mb-1">Position</div>
                  <select
                    value={snap.panel.position}
                    onChange={(e) => {
                      const pos = e.target.value;
                      updateXfconf("xfce4-panel", "/panels/panel-1/position", pos);
                      updateXfconf(
                        "xfce4-panel",
                        "/panels/panel-1/orientation",
                        pos === "left" || pos === "right" ? "vertical" : "horizontal"
                      );
                    }}
                    className="w-full px-2 py-1 rounded border border-current/25 bg-transparent"
                  >
                    <option value="top" className="text-slate-900">Top</option>
                    <option value="bottom" className="text-slate-900">Bottom</option>
                    <option value="left" className="text-slate-900">Left</option>
                    <option value="right" className="text-slate-900">Right</option>
                  </select>
                </div>

                <div>
                  <div className="opacity-75 mb-1">Autohide</div>
                  <select
                    value={snap.panel.autohide}
                    onChange={(e) => updateXfconf("xfce4-panel", "/panels/panel-1/autohide-behavior", e.target.value)}
                    className="w-full px-2 py-1 rounded border border-current/25 bg-transparent"
                  >
                    <option value="never" className="text-slate-900">Never</option>
                    <option value="intelligently" className="text-slate-900">Intelligently</option>
                    <option value="always" className="text-slate-900">Always</option>
                  </select>
                </div>
              </div>

              <div>
                <div className="flex justify-between mb-1">
                  <span>Row Size</span>
                  <span className="font-mono">{snap.panel.size} px</span>
                </div>
                <input
                  type="range"
                  min={22}
                  max={48}
                  value={snap.panel.size}
                  onChange={(e) => updateXfconf("xfce4-panel", "/panels/panel-1/size", Number(e.target.value))}
                  className="w-full"
                />
              </div>

              <div>
                <div className="flex justify-between mb-1">
                  <span>Opacity (Resting / Hover)</span>
                  <span className="font-mono">
                    {snap.panel.leaveOpacity}% / {snap.panel.enterOpacity}%
                  </span>
                </div>
                <input
                  type="range"
                  min={40}
                  max={100}
                  value={snap.panel.leaveOpacity}
                  onChange={(e) => updateXfconf("xfce4-panel", "/panels/panel-1/leave-opacity", Number(e.target.value))}
                  className="w-full"
                />
              </div>

              <div className="pt-2 border-t border-current/15">
                <div className="font-medium mb-2">Panel Items (Order & Visibility)</div>
                <div className="space-y-1.5">
                  {allPlugins.map((pl) => {
                    const enabled = snap.panel.plugins.includes(pl.id);
                    return (
                      <div key={pl.id} className="flex items-center justify-between px-2 py-1 rounded border border-current/10">
                        <label className="flex items-center gap-2 cursor-pointer">
                          <input
                            type="checkbox"
                            checked={enabled}
                            onChange={() => sendEvent("panel.togglePlugin", { plugin: pl.id })}
                          />
                          <span>{pl.label}</span>
                        </label>
                        {enabled && (
                          <div className="flex items-center gap-1">
                            <button
                              type="button"
                              onClick={() => sendEvent("panel.movePlugin", { plugin: pl.id, delta: -1 })}
                              className="p-0.5 rounded hover:bg-sky-500/20 cursor-pointer"
                            >
                              <ArrowUp className="w-3.5 h-3.5" />
                            </button>
                            <button
                              type="button"
                              onClick={() => sendEvent("panel.movePlugin", { plugin: pl.id, delta: 1 })}
                              className="p-0.5 rounded hover:bg-sky-500/20 cursor-pointer"
                            >
                              <ArrowDown className="w-3.5 h-3.5" />
                            </button>
                          </div>
                        )}
                      </div>
                    );
                  })}
                </div>
              </div>
            </div>
          </div>
        )}

        {tab === "desktop" && (
          <div className="space-y-4">
            <h2 className="text-sm font-semibold">Desktop Settings (xfdesktop)</h2>
            <div className={`border rounded-md p-4 space-y-4 ${cardBg}`}>
              <div>
                <div className="font-medium mb-2">Wallpaper</div>
                <div className="grid grid-cols-2 gap-2.5">
                  {snap.desktop.wallpapers.map((wp) => {
                    const active = snap.desktop.wallpaper === wp.path;
                    return (
                      <button
                        key={wp.id}
                        type="button"
                        onClick={() =>
                          updateXfconf("xfce4-desktop", "/backdrop/screen0/monitor0/workspace0/last-image", wp.path)
                        }
                        className={`p-2.5 rounded border text-left cursor-pointer ${
                          active ? "border-sky-500 bg-sky-500/15 font-medium" : "border-current/15 hover:bg-sky-500/10"
                        }`}
                      >
                        <div className="flex items-center justify-between">
                          <span>{wp.name}</span>
                          {active && <Check className="w-3.5 h-3.5 text-sky-400" />}
                        </div>
                        <div className="text-[11px] font-mono opacity-60 truncate mt-0.5">{wp.path}</div>
                      </button>
                    );
                  })}
                </div>
              </div>

              <div className="flex items-center justify-between">
                <span>Image Style</span>
                <select
                  value={snap.desktop.wallpaperStyle}
                  onChange={(e) =>
                    updateXfconf("xfce4-desktop", "/backdrop/screen0/monitor0/workspace0/image-style", e.target.value)
                  }
                  className="px-2 py-1 rounded border border-current/25 bg-transparent"
                >
                  {["stretched", "scaled", "centered", "tiled"].map((st) => (
                    <option key={st} value={st} className="text-slate-900">
                      {st}
                    </option>
                  ))}
                </select>
              </div>

              <div className="space-y-1.5 pt-2 border-t border-current/15">
                <div className="font-medium">Default Desktop Icons</div>
                {[
                  { prop: "/desktop-icons/file-icons/show-home", label: "Home", val: snap.desktop.showHome },
                  { prop: "/desktop-icons/file-icons/show-filesystem", label: "File System", val: snap.desktop.showFilesystem },
                  { prop: "/desktop-icons/file-icons/show-trash", label: "Trash", val: snap.desktop.showTrash },
                  { prop: "/desktop-icons/file-icons/show-desktop-files", label: "Files in ~/Desktop", val: snap.desktop.showDesktopFiles },
                ].map((item) => (
                  <label key={item.prop} className="flex items-center gap-2 cursor-pointer">
                    <input
                      type="checkbox"
                      checked={item.val}
                      onChange={(e) => updateXfconf("xfce4-desktop", item.prop, e.target.checked)}
                    />
                    <span>{item.label}</span>
                  </label>
                ))}
              </div>
            </div>
          </div>
        )}

        {tab === "keyboard" && (
          <div className="space-y-4">
            <h2 className="text-sm font-semibold">Application Shortcuts</h2>
            <div className={`border rounded-md overflow-hidden ${cardBg}`}>
              <table className="w-full text-left border-collapse">
                <thead>
                  <tr className="border-b border-current/15 opacity-70">
                    <th className="py-2 px-3">Shortcut</th>
                    <th className="py-2 px-3">Command / Action</th>
                  </tr>
                </thead>
                <tbody>
                  {Object.entries(snap.shortcuts).map(([k, v]) => (
                    <tr key={k} className="border-b border-current/10 last:border-b-0">
                      <td className="py-1.5 px-3 font-mono font-semibold text-sky-400">{k}</td>
                      <td className="py-1.5 px-3 font-mono">{v}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </div>
        )}

        {tab === "power" && (
          <div className="space-y-4">
            <h2 className="text-sm font-semibold">Power Manager</h2>
            <div className={`border rounded-md p-4 space-y-3 ${cardBg}`}>
              <div className="flex items-center justify-between">
                <span>Power Profile</span>
                <select
                  value={snap.power.profile}
                  onChange={(e) => updateXfconf("xfce4-power-manager", "/xfce4-power-manager/power-profile", e.target.value)}
                  className="px-2 py-1 rounded border border-current/25 bg-transparent"
                >
                  <option value="performance" className="text-slate-900">Performance</option>
                  <option value="balanced" className="text-slate-900">Balanced</option>
                  <option value="powersaver" className="text-slate-900">Power Saver</option>
                </select>
              </div>
              <div className="flex items-center justify-between">
                <span>Blank Display After (minutes)</span>
                <input
                  type="number"
                  min={1}
                  max={120}
                  value={snap.power.displayBlankMin}
                  onChange={(e) =>
                    updateXfconf("xfce4-power-manager", "/xfce4-power-manager/dpms-on-ac-off", Number(e.target.value) || 15)
                  }
                  className="w-16 px-2 py-1 rounded border border-current/25 bg-transparent text-center"
                />
              </div>
              <div className="flex items-center justify-between">
                <span>Lid Close Action</span>
                <select
                  value={snap.power.lidAction}
                  onChange={(e) =>
                    updateXfconf("xfce4-power-manager", "/xfce4-power-manager/lid-action-on-ac", e.target.value)
                  }
                  className="px-2 py-1 rounded border border-current/25 bg-transparent"
                >
                  <option value="lock" className="text-slate-900">Lock Screen</option>
                  <option value="suspend" className="text-slate-900">Suspend</option>
                  <option value="nothing" className="text-slate-900">Do Nothing</option>
                </select>
              </div>
            </div>
          </div>
        )}

        {tab === "session" && (
          <div className="space-y-4">
            <h2 className="text-sm font-semibold">Session & Startup</h2>
            <div className={`border rounded-md p-4 space-y-3 ${cardBg}`}>
              <label className="flex items-center gap-2 cursor-pointer">
                <input
                  type="checkbox"
                  checked={snap.session.saveOnExit}
                  onChange={(e) => updateXfconf("xfce4-session", "/general/SaveOnExit", e.target.checked)}
                />
                <span>Automatically save session on logout</span>
              </label>
              <label className="flex items-center gap-2 cursor-pointer">
                <input
                  type="checkbox"
                  checked={snap.session.promptOnLogout}
                  onChange={(e) => updateXfconf("xfce4-session", "/general/PromptOnLogout", e.target.checked)}
                />
                <span>Prompt on logout</span>
              </label>
              <div className="flex items-center justify-between">
                <span>Splash Screen Engine</span>
                <select
                  value={snap.session.splashEngine}
                  onChange={(e) => updateXfconf("xfce4-session", "/splash/Engine", e.target.value)}
                  className="px-2 py-1 rounded border border-current/25 bg-transparent"
                >
                  <option value="mice" className="text-slate-900">Mice</option>
                  <option value="balou" className="text-slate-900">Balou</option>
                  <option value="simple" className="text-slate-900">Simple</option>
                </select>
              </div>
            </div>
          </div>
        )}
      </div>
    </div>
  );
};

/* -------------------------------------------------------------------------- */
/* xfce4-appfinder                                                            */
/* -------------------------------------------------------------------------- */

const AppfinderView: React.FC<XfceAppContentProps> = ({ win, state, sendEvent, darkMode, uiMode }) => {
  const isMobileUi = uiMode === "mobile";
  const [query, setQuery] = useState("");
  const [cat, setCat] = useState("All");
  const cats = useMemo(
    () => ["All", ...Array.from(new Set(state.applications.map((a) => a.category))).sort()],
    [state.applications]
  );

  const filtered = useMemo(() => {
    const q = query.trim().toLowerCase();
    return state.applications.filter((a: XfceAppEntry) => {
      if (cat !== "All" && a.category !== cat) return false;
      if (!q) return true;
      return (
        a.name.toLowerCase().includes(q) ||
        a.genericName.toLowerCase().includes(q) ||
        a.bin.toLowerCase().includes(q)
      );
    });
  }, [state.applications, query, cat]);

  const bg = darkMode ? "bg-[#23272e] text-slate-100" : "bg-[#f4f4f4] text-slate-900";
  const side = darkMode ? "bg-[#1c2026] border-[#353b45]" : "bg-[#eaeaea] border-[#d0d0d0]";

  return (
    <div className={`flex flex-col h-full text-xs ${bg}`}>
      <div className="p-2.5 border-b border-current/15 flex items-center gap-2">
        <Search className="w-4 h-4 opacity-60" />
        <input
          autoFocus
          type="text"
          value={query}
          onChange={(e) => setQuery(e.target.value)}
          placeholder="Type application name or command..."
          className="flex-1 bg-transparent outline-none text-sm"
        />
      </div>
      <div className={`flex-1 min-h-0 flex ${isMobileUi ? "flex-col" : "flex-row"} overflow-hidden`}>
        <aside className={`${isMobileUi ? "w-full border-b flex-row gap-1 overflow-x-auto" : "w-36 border-r flex-col gap-0.5 overflow-y-auto"} shrink-0 p-2 flex no-scrollbar ${side}`}>
          {cats.map((c) => (
            <button
              key={c}
              type="button"
              onClick={() => setCat(c)}
              className={`${isMobileUi ? "px-2.5" : "w-full px-2"} text-left py-1 rounded shrink-0 cursor-pointer ${
                cat === c ? "bg-[#3584e4] text-white font-medium" : "hover:bg-sky-500/10"
              }`}
            >
              {c}
            </button>
          ))}
        </aside>
        <div className="flex-1 overflow-y-auto p-2 space-y-1">
          {filtered.map((app) => (
            <button
              key={app.id}
              type="button"
              onClick={() => {
                sendEvent("app.launch", { exec: app.exec });
                sendEvent("wm.close", { winId: win.id });
              }}
              className="w-full flex items-center justify-between gap-3 px-3 py-2 rounded hover:bg-[#3584e4] hover:text-white text-left cursor-pointer group"
            >
              <div className="min-w-0">
                <div className="font-medium truncate">{app.name}</div>
                <div className="text-[11px] opacity-65 group-hover:opacity-90 truncate">
                  {app.comment || app.genericName || app.exec}
                </div>
              </div>
              <span className="font-mono text-[11px] opacity-60 shrink-0">{app.bin}</span>
            </button>
          ))}
        </div>
      </div>
    </div>
  );
};

/* -------------------------------------------------------------------------- */
/* xfce4-taskmanager                                                          */
/* -------------------------------------------------------------------------- */

const TaskManagerView: React.FC<XfceAppContentProps> = ({ win, sendEvent, darkMode }) => {
  const d = win.data;
  const procs = (d.processes || []) as {
    pid: number;
    user: string;
    command: string;
    cmdline: string;
    cpu: number;
    memMb: number;
    state: string;
  }[];
  const act = (action: string, payload: Record<string, unknown> = {}) =>
    sendEvent("app.action", { winId: win.id, action, ...payload });

  const bg = darkMode ? "bg-[#23272e] text-slate-100" : "bg-[#f6f6f6] text-slate-900";
  const bar = darkMode ? "bg-[#2a2f38] border-[#353b45]" : "bg-[#efefef] border-[#cccccc]";

  return (
    <div className={`flex flex-col h-full text-xs ${bg}`}>
      <div className={`px-3 py-2 border-b flex flex-wrap items-center justify-between gap-2 sm:gap-4 ${bar}`}>
        <div className="flex flex-wrap items-center gap-x-4 gap-y-1">
          <span className="inline-flex items-center gap-1.5 font-mono tabular-nums">
            <Activity className="w-3.5 h-3.5 text-sky-400" />
            CPU: {Number(d.cpuPct || 0).toFixed(1)}%
          </span>
          <span className="font-mono tabular-nums">
            Mem: {Number(d.memUsedMb || 0).toFixed(0)} / {Number(d.memTotalMb || 0).toFixed(0)} MiB
          </span>
        </div>
        <button
          type="button"
          onClick={() => act("refresh")}
          className="inline-flex items-center gap-1 px-2.5 py-1 rounded border border-current/20 hover:bg-sky-500/15 cursor-pointer"
        >
          <RefreshCw className="w-3 h-3" />
          <span>Refresh</span>
        </button>
      </div>

      <div className="flex-1 overflow-auto">
        <table className="w-full min-w-[520px] text-left border-collapse">
          <thead>
            <tr className="border-b border-current/15 opacity-70">
              <th className="py-1.5 px-3">PID</th>
              <th className="py-1.5 px-3">Command</th>
              <th className="py-1.5 px-3">User</th>
              <th className="py-1.5 px-3">CPU%</th>
              <th className="py-1.5 px-3">RSS</th>
              <th className="py-1.5 px-3">State</th>
              <th className="py-1.5 px-3 text-right">Action</th>
            </tr>
          </thead>
          <tbody>
            {procs.map((p) => (
              <tr key={p.pid} className="border-b border-current/10 hover:bg-sky-500/10">
                <td className="py-1.5 px-3 font-mono tabular-nums">{p.pid}</td>
                <td className="py-1.5 px-3 font-mono truncate max-w-[200px]">{p.command}</td>
                <td className="py-1.5 px-3">{p.user}</td>
                <td className="py-1.5 px-3 font-mono tabular-nums">{p.cpu.toFixed(1)}</td>
                <td className="py-1.5 px-3 font-mono tabular-nums">{p.memMb.toFixed(1)} MiB</td>
                <td className="py-1.5 px-3">{p.state}</td>
                <td className="py-1.5 px-3 text-right">
                  {p.pid > 1 && (
                    <button
                      type="button"
                      onClick={() => act("killProcess", { pid: p.pid })}
                      className="px-2 py-0.5 rounded bg-red-500/15 text-red-400 hover:bg-red-500/25 cursor-pointer"
                    >
                      Terminate
                    </button>
                  )}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </div>
  );
};

/* -------------------------------------------------------------------------- */
/* xfce4-power-manager                                                        */
/* -------------------------------------------------------------------------- */

const PowerManagerView: React.FC<XfceAppContentProps> = ({ win, state, sendEvent, darkMode }) => {
  const p = state.xfconf.power || win.data.power || {};
  const setPower = (prop: string, value: unknown) =>
    sendEvent("app.action", { winId: win.id, action: "updatePower", prop, value });

  const bg = darkMode ? "bg-[#23272e] text-slate-100" : "bg-[#f6f6f6] text-slate-900";
  const card = darkMode ? "bg-[#2a2f38] border-[#3a404c]" : "bg-white border-[#d4d4d4]";

  return (
    <div className={`h-full overflow-y-auto p-4 space-y-4 text-xs ${bg}`}>
      <div className={`border rounded-md p-3.5 flex items-center justify-between ${card}`}>
        <div className="flex items-center gap-3">
          <BatteryCharging className="w-7 h-7 text-emerald-400" />
          <div>
            <div className="font-semibold text-sm">Battery: {p.batteryPct ?? 94}%</div>
            <div className="opacity-70">{p.onAc ? "Plugged in (AC Power)" : "On Battery"}</div>
          </div>
        </div>
        <span className="font-mono uppercase text-sky-400">{String(p.profile || "balanced")}</span>
      </div>

      <div className={`border rounded-md p-4 space-y-3 ${card}`}>
        <div className="flex items-center justify-between">
          <span>System Power Mode</span>
          <select
            value={String(p.profile || "balanced")}
            onChange={(e) => setPower("/xfce4-power-manager/power-profile", e.target.value)}
            className="px-2.5 py-1 rounded border border-current/25 bg-transparent"
          >
            <option value="performance" className="text-slate-900">Performance</option>
            <option value="balanced" className="text-slate-900">Balanced</option>
            <option value="powersaver" className="text-slate-900">Power Saver</option>
          </select>
        </div>

        <div className="flex items-center justify-between">
          <span>Blank Display After</span>
          <input
            type="number"
            min={1}
            max={120}
            value={Number(p.displayBlankMin || 15)}
            onChange={(e) => setPower("/xfce4-power-manager/dpms-on-ac-off", Number(e.target.value) || 15)}
            className="w-16 px-2 py-1 rounded border border-current/25 bg-transparent text-center"
          />
        </div>

        <div className="flex items-center justify-between">
          <span>System Sleep Timeout (min)</span>
          <input
            type="number"
            min={5}
            max={240}
            value={Number(p.sleepMin || 30)}
            onChange={(e) => setPower("/xfce4-power-manager/inactivity-on-ac", Number(e.target.value) || 30)}
            className="w-16 px-2 py-1 rounded border border-current/25 bg-transparent text-center"
          />
        </div>

        <label className="flex items-center gap-2 cursor-pointer">
          <input
            type="checkbox"
            checked={Boolean(p.showTrayIcon)}
            onChange={(e) => setPower("/xfce4-power-manager/show-tray-icon", e.target.checked)}
          />
          <span>Show power icon in XFCE notification area</span>
        </label>
      </div>
    </div>
  );
};

/* -------------------------------------------------------------------------- */
/* Ristretto Image Viewer                                                     */
/* -------------------------------------------------------------------------- */

const RistrettoView: React.FC<XfceAppContentProps> = ({ win, sendEvent, darkMode }) => {
  const d = win.data;
  const images = (d.images || []) as { name: string; path: string; isSvg: boolean; svg: string; size: number }[];
  const idx = Math.max(0, Math.min(images.length - 1, Number(d.index || 0)));
  const cur = images[idx];
  const zoom = Number(d.zoom || 100);
  const act = (action: string, payload: Record<string, unknown> = {}) =>
    sendEvent("app.action", { winId: win.id, action, ...payload });

  const bg = darkMode ? "bg-[#1a1d22] text-slate-100" : "bg-[#e9e9e9] text-slate-900";
  const bar = darkMode ? "bg-[#2a2f38] border-[#353b45]" : "bg-[#efefef] border-[#cccccc]";

  return (
    <div className={`flex flex-col h-full text-xs ${bg}`}>
      <div className={`flex items-center gap-1.5 px-2.5 py-1.5 border-b overflow-x-auto no-scrollbar shrink-0 ${bar}`}>
        <button type="button" onClick={() => act("prev")} className="p-1.5 sm:p-1 rounded hover:bg-sky-500/15 cursor-pointer shrink-0" title="Previous">
          <ChevronLeft className="w-4 h-4" />
        </button>
        <button type="button" onClick={() => act("next")} className="p-1.5 sm:p-1 rounded hover:bg-sky-500/15 cursor-pointer shrink-0" title="Next">
          <ChevronRight className="w-4 h-4" />
        </button>
        <span className="mx-1 h-4 w-px bg-current/15 shrink-0" />
        <button type="button" onClick={() => act("zoom", { delta: -25 })} className="p-1.5 sm:p-1 rounded hover:bg-sky-500/15 cursor-pointer shrink-0" title="Zoom Out">
          <ZoomOut className="w-3.5 h-3.5" />
        </button>
        <button type="button" onClick={() => act("zoom", { delta: 0 })} className="px-2 py-0.5 rounded hover:bg-sky-500/15 font-mono cursor-pointer shrink-0">
          {zoom}%
        </button>
        <button type="button" onClick={() => act("zoom", { delta: 25 })} className="p-1.5 sm:p-1 rounded hover:bg-sky-500/15 cursor-pointer shrink-0" title="Zoom In">
          <ZoomIn className="w-3.5 h-3.5" />
        </button>

        {cur && (
          <button
            type="button"
            onClick={() => act("setAsWallpaper")}
            className="ml-auto px-2.5 py-1 rounded bg-sky-600 text-white hover:bg-sky-500 cursor-pointer whitespace-nowrap shrink-0"
          >
            Set as Wallpaper
          </button>
        )}
      </div>

      <div className="flex-1 min-h-0 flex items-center justify-center overflow-auto p-3 sm:p-4 bg-black/25">
        {cur ? (
          cur.isSvg && cur.svg ? (
            <img
              src={`data:image/svg+xml;utf8,${encodeURIComponent(cur.svg)}`}
              alt={cur.name}
              style={{ width: `${Math.round((480 * zoom) / 100)}px` }}
              className={`rounded shadow-lg border border-white/10 h-auto ${zoom <= 100 ? "max-w-full" : ""}`}
            />
          ) : (
            <div className="text-center opacity-70">{cur.name}</div>
          )
        ) : (
          <div className="opacity-60">No images found in {String(d.folder || "/usr/share/backgrounds/xfce")}</div>
        )}
      </div>

      {images.length > 0 && (
        <div className={`px-2.5 py-1.5 border-t flex items-center gap-2 overflow-x-auto ${bar}`}>
          {images.map((im, i) => (
            <button
              key={im.path}
              type="button"
              onClick={() => act("selectIndex", { index: i })}
              className={`px-2.5 py-1 rounded border text-[11px] shrink-0 cursor-pointer ${
                i === idx ? "border-sky-500 bg-sky-500/20 font-medium" : "border-current/15 opacity-75"
              }`}
            >
              {im.name}
            </button>
          ))}
        </div>
      )}
    </div>
  );
};

/* -------------------------------------------------------------------------- */
/* Parole Media Player                                                        */
/* -------------------------------------------------------------------------- */

const ParoleView: React.FC<XfceAppContentProps> = ({ win, sendEvent, darkMode }) => {
  const d = win.data;
  const pl = (d.playlist || []) as { title: string; artist: string; duration: number; path: string }[];
  const idx = Math.max(0, Math.min(pl.length - 1, Number(d.index || 0)));
  const track = pl[idx];
  const act = (action: string, payload: Record<string, unknown> = {}) =>
    sendEvent("app.action", { winId: win.id, action, ...payload });

  const bg = darkMode ? "bg-[#1c2026] text-slate-100" : "bg-[#f4f4f4] text-slate-900";
  const bar = darkMode ? "bg-[#262b33] border-[#353b45]" : "bg-[#e8e8e8] border-[#cccccc]";

  return (
    <div className={`flex flex-col h-full text-xs ${bg}`}>
      <div className="flex-1 flex items-center justify-center p-6 bg-gradient-to-br from-[#0e1726] to-[#1a2942] text-slate-100">
        <div className="text-center space-y-2 max-w-sm">
          <div className="w-16 h-16 mx-auto rounded-full bg-sky-500/20 border border-sky-400/30 flex items-center justify-center">
            <Music className="w-8 h-8 text-sky-400" />
          </div>
          <div className="text-base font-semibold">{track ? track.title : "No Media Loaded"}</div>
          <div className="text-xs text-slate-300">{track ? track.artist : ""}</div>
          <div className="text-[11px] font-mono text-slate-400">{track ? track.path : ""}</div>
        </div>
      </div>

      {/* Controls */}
      <div className={`p-3 border-t space-y-2 ${bar}`}>
        <div className="flex items-center gap-2 font-mono text-[11px]">
          <span className="tabular-nums">{formatDuration(Number(d.position || 0))}</span>
          <input
            type="range"
            min={0}
            max={track ? track.duration : 100}
            value={Number(d.position || 0)}
            onChange={(e) => act("seek", { position: Number(e.target.value) })}
            className="flex-1"
          />
          <span className="tabular-nums">{track ? formatDuration(track.duration) : "0:00"}</span>
        </div>

        <div className="flex items-center justify-between">
          <div className="flex items-center gap-1.5">
            <button type="button" onClick={() => act("prev")} className="p-1.5 rounded hover:bg-sky-500/15 cursor-pointer">
              <SkipBack className="w-4 h-4" />
            </button>
            <button
              type="button"
              onClick={() => act("togglePlay")}
              className="p-2 rounded-full bg-sky-500 text-slate-950 hover:bg-sky-400 cursor-pointer"
            >
              {d.playing ? <Pause className="w-4 h-4" /> : <Play className="w-4 h-4" />}
            </button>
            <button type="button" onClick={() => act("next")} className="p-1.5 rounded hover:bg-sky-500/15 cursor-pointer">
              <SkipForward className="w-4 h-4" />
            </button>
          </div>

          <div className="flex items-center gap-2">
            <button type="button" onClick={() => act("toggleMute")} className="p-1 rounded hover:bg-sky-500/15 cursor-pointer">
              {d.muted ? <VolumeX className="w-4 h-4" /> : <Volume2 className="w-4 h-4" />}
            </button>
            <input
              type="range"
              min={0}
              max={100}
              value={d.muted ? 0 : Number(d.volume ?? 75)}
              onChange={(e) => act("volume", { volume: Number(e.target.value) })}
              className="w-24"
            />
          </div>
        </div>
      </div>

      {/* Playlist */}
      <div className={`max-h-28 overflow-y-auto border-t p-1.5 space-y-0.5 ${bar}`}>
        {pl.map((t, i) => (
          <div
            key={`${t.path}-${i}`}
            className={`px-2 py-1 rounded flex items-center justify-between ${
              i === idx ? "bg-sky-500/20 text-sky-400 font-medium" : "opacity-75"
            }`}
          >
            <span className="truncate">{t.title}</span>
            <span className="font-mono tabular-nums">{formatDuration(t.duration)}</span>
          </div>
        ))}
      </div>
    </div>
  );
};

/* -------------------------------------------------------------------------- */
/* Orage Calendar                                                             */
/* -------------------------------------------------------------------------- */

const OrageView: React.FC<XfceAppContentProps> = ({ win, sendEvent, darkMode, uiMode }) => {
  const isMobileUi = uiMode === "mobile";
  const d = win.data;
  const year = Number(d.year || 2026);
  const month = Number(d.month || 12);
  const selectedDate = String(d.selectedDate || `${year}-${String(month).padStart(2, "0")}-01`);
  const events = (d.events || []) as { date: string; title: string; time: string }[];
  const [title, setTitle] = useState("");
  const [evtTime, setEvtTime] = useState("10:00");

  const act = (action: string, payload: Record<string, unknown> = {}) =>
    sendEvent("app.action", { winId: win.id, action, ...payload });

  const firstDay = new Date(year, month - 1, 1).getDay();
  const daysInMonth = new Date(year, month, 0).getDate();
  const monthLabel = new Date(year, month - 1, 1).toLocaleString("en-US", { month: "long", year: "numeric" });

  const cells: (number | null)[] = [];
  for (let i = 0; i < firstDay; i++) cells.push(null);
  for (let day = 1; day <= daysInMonth; day++) cells.push(day);

  const dayEvents = events
    .map((ev, idx) => ({ ...ev, idx }))
    .filter((ev) => ev.date === selectedDate);

  const bg = darkMode ? "bg-[#23272e] text-slate-100" : "bg-[#f6f6f6] text-slate-900";
  const card = darkMode ? "bg-[#2a2f38] border-[#3a404c]" : "bg-white border-[#d4d4d4]";

  return (
    <div className={`flex ${isMobileUi ? "flex-col overflow-y-auto" : "flex-row overflow-hidden"} h-full text-xs ${bg}`}>
      <div className="flex-1 min-h-[260px] p-3 flex flex-col">
        <div className="flex items-center justify-between mb-3">
          <button type="button" onClick={() => act("prevMonth")} className="p-1 rounded hover:bg-sky-500/15 cursor-pointer">
            <ChevronLeft className="w-4 h-4" />
          </button>
          <span className="font-semibold text-sm">{monthLabel}</span>
          <button type="button" onClick={() => act("nextMonth")} className="p-1 rounded hover:bg-sky-500/15 cursor-pointer">
            <ChevronRight className="w-4 h-4" />
          </button>
        </div>

        <div className="grid grid-cols-7 gap-1 text-center opacity-60 mb-1">
          {["Su", "Mo", "Tu", "We", "Th", "Fr", "Sa"].map((wd) => (
            <div key={wd} className="py-1 font-medium">
              {wd}
            </div>
          ))}
        </div>

        <div className="grid grid-cols-7 gap-1 flex-1">
          {cells.map((day, idx) => {
            if (!day) return <div key={`b-${idx}`} />;
            const iso = `${year}-${String(month).padStart(2, "0")}-${String(day).padStart(2, "0")}`;
            const isSel = iso === selectedDate;
            const hasEvent = events.some((ev) => ev.date === iso);
            return (
              <button
                key={iso}
                type="button"
                onClick={() => act("selectDate", { date: iso })}
                className={`rounded border flex flex-col items-center justify-center cursor-pointer ${
                  isSel
                    ? "bg-[#3584e4] text-white border-[#3584e4] font-semibold"
                    : "border-current/10 hover:bg-sky-500/15"
                }`}
              >
                <span>{day}</span>
                {hasEvent && <span className={`w-1.5 h-1.5 rounded-full mt-0.5 ${isSel ? "bg-white" : "bg-sky-400"}`} />}
              </button>
            );
          })}
        </div>
      </div>

      <aside className={`${isMobileUi ? "w-full border-t" : "w-56 border-l"} shrink-0 p-3 flex flex-col gap-3 ${card}`}>
        <div className="flex items-center gap-1.5 font-semibold">
          <Calendar className="w-4 h-4 text-sky-400" />
          <span>{selectedDate}</span>
        </div>

        <div className="flex-1 overflow-y-auto space-y-1.5">
          {dayEvents.length === 0 ? (
            <div className="opacity-60">No events scheduled.</div>
          ) : (
            dayEvents.map((ev) => (
              <div key={ev.idx} className="p-2 rounded border border-current/15 flex items-start justify-between gap-2">
                <div className="min-w-0">
                  <div className="font-mono text-[11px] text-sky-400">{ev.time}</div>
                  <div className="truncate">{ev.title}</div>
                </div>
                <button
                  type="button"
                  onClick={() => act("deleteEvent", { index: ev.idx })}
                  className="text-red-400 hover:underline shrink-0 cursor-pointer"
                >
                  <Trash2 className="w-3 h-3" />
                </button>
              </div>
            ))
          )}
        </div>

        <form
          onSubmit={(e) => {
            e.preventDefault();
            if (!title.trim()) return;
            act("addEvent", { title, date: selectedDate, time: evtTime });
            setTitle("");
          }}
          className="space-y-1.5 pt-2 border-t border-current/15"
        >
          <input
            type="text"
            value={title}
            onChange={(e) => setTitle(e.target.value)}
            placeholder="New appointment..."
            className="w-full px-2 py-1 rounded border border-current/25 bg-transparent outline-none"
          />
          <div className="flex items-center gap-1.5">
            <input
              type="text"
              value={evtTime}
              onChange={(e) => setEvtTime(e.target.value)}
              className="w-16 px-2 py-1 rounded border border-current/25 bg-transparent font-mono outline-none"
            />
            <button
              type="submit"
              className="flex-1 inline-flex items-center justify-center gap-1 px-2 py-1 rounded bg-[#3584e4] text-white cursor-pointer"
            >
              <Plus className="w-3 h-3" />
              <span>Add</span>
            </button>
          </div>
        </form>
      </aside>
    </div>
  );
};

/* -------------------------------------------------------------------------- */
/* xfce4-screenshooter & Generic App                                          */
/* -------------------------------------------------------------------------- */

const ScreenshooterView: React.FC<XfceAppContentProps> = ({ win, sendEvent, darkMode }) => {
  const bg = darkMode ? "bg-[#23272e] text-slate-100" : "bg-[#f6f6f6] text-slate-900";
  return (
    <div className={`h-full p-5 flex flex-col justify-between text-xs ${bg}`}>
      <div className="flex items-start gap-3">
        <Camera className="w-8 h-8 text-sky-400 shrink-0" />
        <div>
          <h3 className="text-sm font-semibold">XFCE4 Screenshooter</h3>
          <p className="opacity-70 mt-1">
            Capture the current XFCE desktop workspace as an SVG file saved in ~/Pictures/.
          </p>
        </div>
      </div>

      {win.data.lastSaved && (
        <div className="p-2.5 rounded border border-emerald-500/40 bg-emerald-500/10 text-emerald-400 flex items-center justify-between gap-2">
          <span className="font-mono truncate">{String(win.data.lastSaved)}</span>
          <button
            type="button"
            onClick={() => sendEvent("app.launch", { exec: "ristretto", args: [String(win.data.lastSaved)] })}
            className="underline shrink-0 cursor-pointer"
          >
            View
          </button>
        </div>
      )}

      <div className="flex justify-end gap-2">
        <button
          type="button"
          onClick={() => sendEvent("app.action", { winId: win.id, action: "capture" })}
          className="px-4 py-1.5 rounded bg-[#3584e4] text-white font-medium hover:bg-sky-500 cursor-pointer"
        >
          Take Screenshot
        </button>
      </div>
    </div>
  );
};

const GenericAppView: React.FC<XfceAppContentProps> = ({ win, sendEvent, darkMode }) => {
  const bg = darkMode ? "bg-[#23272e] text-slate-100" : "bg-[#f6f6f6] text-slate-900";
  return (
    <div className={`h-full p-6 flex flex-col justify-between text-xs ${bg}`}>
      <div className="space-y-2">
        <div className="text-base font-semibold">{String(win.data.name || win.title)}</div>
        <div className="opacity-75">{String(win.data.comment || "")}</div>
        <div className="font-mono text-sky-400">/usr/bin/{String(win.data.bin || win.appId)}</div>
        <div className="pt-3 opacity-70">{String(win.data.status || "Running inside Xorg + XFWM4 session.")}</div>
      </div>

      <div className="flex items-center justify-end gap-2 pt-4 border-t border-current/15">
        <button
          type="button"
          onClick={() => sendEvent("app.launch", { exec: "xfce4-terminal" })}
          className="px-3 py-1.5 rounded border border-current/25 hover:bg-sky-500/10 cursor-pointer"
        >
          Open Terminal
        </button>
        <button
          type="button"
          onClick={() => sendEvent("wm.close", { winId: win.id })}
          className="px-3 py-1.5 rounded bg-[#3584e4] text-white cursor-pointer"
        >
          Close Window
        </button>
      </div>
    </div>
  );
};

/* -------------------------------------------------------------------------- */
/* Dispatcher                                                                 */
/* -------------------------------------------------------------------------- */

export const XfceAppWindowBody: React.FC<XfceAppContentProps> = (props) => {
  const { win, state, sendEvent, darkMode, uiMode = "desktop", onToggleUiMode, sessionId } = props;
  const extraProps = { win, state, sendEvent, darkMode, uiMode, onToggleUiMode, sessionId };
  switch (win.appId) {
    case "thunar":
      return <ThunarView {...props} />;
    case "mousepad":
      return <MousepadView {...props} />;
    case "xfce4-terminal":
      return <XfceTerminalView {...props} />;
    case "xfce4-settings":
      return <XfceSettingsView {...props} />;
    case "xfce4-appfinder":
      return <AppfinderView {...props} />;
    case "xfce4-taskmanager":
      return <TaskManagerView {...props} />;
    case "xfce4-power-manager":
      return <PowerManagerView {...props} />;
    case "ristretto":
      return <RistrettoView {...props} />;
    case "parole":
      return <ParoleView {...props} />;
    case "orage":
      return <OrageView {...props} />;
    case "xfce4-screenshooter":
      return <ScreenshooterView {...props} />;
    case "shelly":
      return (
        <ShellyStore
          state={state.shelly}
          darkMode={darkMode}
          uiMode={uiMode}
          onAction={(action, payload) => sendEvent("shelly.action", { action, ...(payload || {}) })}
          onLaunchApp={(cmd) => sendEvent("app.launch", { exec: cmd })}
        />
      );
    case "archinstall":
      return (
        <ArchInstallerTui
          state={state.installer}
          uiMode={uiMode}
          onAction={(action, payload) => sendEvent("installer.action", { action, ...(payload || {}) })}
          onClose={() => sendEvent("wm.close", { winId: win.id })}
          onOpenFiles={(path) => sendEvent("app.launch", { exec: "thunar", args: [path] })}
        />
      );
    case "firefox":
      return <FirefoxView {...extraProps} />;
    case "gimp":
      return <GimpView {...extraProps} />;
    default: {
      const bin = String(win.data?.bin || "").toLowerCase();
      if (bin === "firefox") return <FirefoxView {...extraProps} />;
      if (bin === "gimp") return <GimpView {...extraProps} />;
      return <GenericAppView {...props} />;
    }
  }
};
