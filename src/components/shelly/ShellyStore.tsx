import React from "react";
import {
  AlertTriangle,
  ArrowLeft,
  CheckCircle2,
  Code2,
  Download,
  FileText,
  Film,
  Folder,
  Gamepad2,
  Globe,
  GraduationCap,
  HardDrive,
  Home,
  Monitor,
  Package,
  Palette,
  RefreshCw,
  Search,
  Settings,
  ShoppingBag,
  Smartphone,
  Sparkles,
  Terminal,
  Trash2,
  X,
} from "lucide-react";
import type { ShellyPkgSummary, ShellyState } from "../../types/desktop";

interface ShellyStoreProps {
  state: ShellyState;
  darkMode?: boolean;
  standalone?: boolean;
  uiMode?: "mobile" | "desktop";
  onToggleUiMode?: () => void;
  onAction: (action: string, payload?: Record<string, unknown>) => void;
  onCloseStandalone?: () => void;
  onLaunchApp?: (cmd: string) => void;
}

function PkgIcon({ icon, className = "w-5 h-5" }: { icon: string; className?: string }) {
  switch (icon) {
    case "code":
      return <Code2 className={className} />;
    case "gamepad":
      return <Gamepad2 className={className} />;
    case "globe":
      return <Globe className={className} />;
    case "film":
      return <Film className={className} />;
    case "palette":
      return <Palette className={className} />;
    case "file-text":
      return <FileText className={className} />;
    case "graduation-cap":
      return <GraduationCap className={className} />;
    case "settings":
      return <Settings className={className} />;
    case "terminal":
      return <Terminal className={className} />;
    case "sparkles":
      return <Sparkles className={className} />;
    case "folder":
      return <Folder className={className} />;
    case "shopping-bag":
      return <ShoppingBag className={className} />;
    default:
      return <Package className={className} />;
  }
}

export const ShellyStore: React.FC<ShellyStoreProps> = ({
  state,
  darkMode = true,
  standalone = false,
  uiMode,
  onToggleUiMode,
  onAction,
  onCloseStandalone,
  onLaunchApp,
}) => {
  const isMobileUi = uiMode === "mobile";
  const isDesktopUi = uiMode === "desktop";
  const surface = darkMode ? "bg-[#111722] text-slate-100" : "bg-[#f8fafc] text-slate-900";
  const sidebar = darkMode ? "bg-[#0d121b] border-slate-800" : "bg-[#f1f5f9] border-slate-200";
  const card = darkMode
    ? "bg-[#161e2c] border-slate-800 hover:border-slate-700"
    : "bg-white border-slate-200 hover:border-slate-300";
  const muted = darkMode ? "text-slate-400" : "text-slate-500";
  const divider = darkMode ? "border-slate-800" : "border-slate-200";
  const inputBg = darkMode
    ? "bg-[#0b1018] border-slate-700 text-slate-100 placeholder:text-slate-500"
    : "bg-white border-slate-300 text-slate-900 placeholder:text-slate-400";

  const renderPkgCard = (pkg: ShellyPkgSummary) => (
    <div
      key={pkg.name}
      className={`border rounded-lg p-3.5 flex items-start gap-3 transition-colors ${card}`}
    >
      <button
        type="button"
        onClick={() => onAction("openDetails", { package: pkg.name })}
        className="w-10 h-10 rounded-lg bg-sky-500/15 text-sky-400 flex items-center justify-center shrink-0 cursor-pointer"
      >
        <PkgIcon icon={pkg.icon} className="w-5 h-5" />
      </button>

      <div className="min-w-0 flex-1">
        <div className="flex items-center justify-between gap-2">
          <button
            type="button"
            onClick={() => onAction("openDetails", { package: pkg.name })}
            className="text-sm font-semibold truncate hover:underline text-left cursor-pointer"
          >
            {pkg.name}
          </button>
          <span className={`text-[11px] font-mono tabular-nums shrink-0 ${muted}`}>
            {pkg.version}
          </span>
        </div>

        <p className={`text-xs mt-1 line-clamp-2 ${muted}`}>{pkg.description}</p>

        <div className="flex items-center justify-between gap-2 mt-2.5">
          <span className={`text-[11px] truncate ${muted}`}>
            {pkg.repo} · {pkg.installedSize}
          </span>
          <div className="flex items-center gap-1.5 shrink-0">
            {pkg.hasUpdate ? (
              <button
                type="button"
                onClick={() => onAction("prepareInstall", { package: pkg.name })}
                className="px-2.5 py-1 text-xs font-medium rounded-md bg-amber-500 text-slate-950 hover:bg-amber-400 transition-colors cursor-pointer whitespace-nowrap"
              >
                Update
              </button>
            ) : pkg.installed ? (
              <button
                type="button"
                onClick={() => onAction("prepareRemove", { package: pkg.name })}
                className={`px-2.5 py-1 text-xs font-medium rounded-md border transition-colors cursor-pointer whitespace-nowrap ${
                  darkMode
                    ? "border-slate-700 text-slate-300 hover:border-red-500/50 hover:text-red-400"
                    : "border-slate-300 text-slate-700 hover:border-red-400 hover:text-red-600"
                }`}
              >
                Remove
              </button>
            ) : (
              <button
                type="button"
                onClick={() => onAction("prepareInstall", { package: pkg.name })}
                className="px-2.5 py-1 text-xs font-medium rounded-md bg-sky-500 text-slate-950 hover:bg-sky-400 transition-colors cursor-pointer whitespace-nowrap"
              >
                Install
              </button>
            )}
          </div>
        </div>
      </div>
    </div>
  );

  const inner = (
    <div className={`flex flex-col h-full w-full overflow-hidden select-none ${surface}`}>
      {/* Header bar */}
      <div
        className={`flex ${
          isMobileUi ? "flex-wrap gap-2 px-3" : isDesktopUi ? "flex-nowrap gap-4 px-4" : "flex-wrap sm:flex-nowrap gap-2 sm:gap-4 px-3 sm:px-4"
        } items-center justify-between py-2.5 border-b ${divider} shrink-0`}
      >
        <div className="flex items-center gap-2 shrink-0">
          {state.view === "details" && (
            <button
              type="button"
              onClick={() => onAction("navigate", { view: "home" })}
              className={`p-1.5 rounded-md border ${divider} hover:bg-sky-500/10 cursor-pointer`}
              title="Back"
            >
              <ArrowLeft className="w-4 h-4" />
            </button>
          )}
          <div className="w-7 h-7 rounded-md bg-sky-500 text-slate-950 flex items-center justify-center">
            <ShoppingBag className="w-4 h-4" />
          </div>
          <span className="text-sm font-semibold tracking-tight">Shelly</span>
        </div>

        <div
          className={`relative ${
            isMobileUi
              ? "order-3 w-full"
              : isDesktopUi
              ? "order-2 flex-1 max-w-md"
              : "order-3 sm:order-2 w-full sm:w-auto sm:flex-1 sm:max-w-md"
          }`}
        >
          <Search className={`w-3.5 h-3.5 absolute left-3 top-1/2 -translate-y-1/2 ${muted}`} />
          <input
            type="text"
            value={state.searchQuery}
            onChange={(e) => onAction("search", { query: e.target.value })}
            placeholder={`Search ${state.totalPackagesCount} ArchOS packages...`}
            className={`w-full pl-8 pr-7 py-1.5 text-xs rounded-md border outline-none focus:border-sky-500 ${inputBg}`}
          />
          {state.searchQuery && (
            <button
              type="button"
              onClick={() => onAction("search", { query: "" })}
              className={`absolute right-2 top-1/2 -translate-y-1/2 ${muted} hover:text-slate-200 cursor-pointer`}
            >
              <X className="w-3.5 h-3.5" />
            </button>
          )}
        </div>

        <div className={`flex items-center gap-1.5 sm:gap-2 shrink-0 ${isMobileUi ? "order-2" : isDesktopUi ? "order-3" : "order-2 sm:order-3"}`}>
          <span className={`${isMobileUi ? "hidden" : isDesktopUi ? "inline-flex" : "hidden lg:inline-flex"} items-center gap-1 text-xs tabular-nums ${muted}`}>
            <HardDrive className="w-3.5 h-3.5" />
            {state.availableDisk} free
          </span>
          {onToggleUiMode && (
            <button
              type="button"
              onClick={onToggleUiMode}
              className={`inline-flex items-center gap-1.5 px-2.5 py-1.5 text-xs font-medium rounded-md border ${divider} hover:bg-sky-500/10 cursor-pointer whitespace-nowrap`}
              title={isMobileUi ? "Switch Shelly to Desktop layout" : "Switch Shelly to Mobile layout"}
            >
              {isMobileUi ? <Monitor className="w-3.5 h-3.5" /> : <Smartphone className="w-3.5 h-3.5" />}
              <span>{isMobileUi ? "Desktop" : "Mobile"}</span>
            </button>
          )}
          <button
            type="button"
            onClick={() => onAction("syncRepos")}
            className={`inline-flex items-center gap-1.5 px-2.5 py-1.5 text-xs font-medium rounded-md border ${divider} hover:bg-sky-500/10 cursor-pointer whitespace-nowrap`}
            title="pacman -Sy"
          >
            <RefreshCw className="w-3.5 h-3.5" />
            <span>Sync</span>
          </button>
          {standalone && onCloseStandalone && (
            <button
              type="button"
              onClick={onCloseStandalone}
              className={`inline-flex items-center gap-1 px-2.5 py-1.5 text-xs font-medium rounded-md border ${divider} hover:bg-red-500/15 hover:text-red-400 cursor-pointer whitespace-nowrap`}
            >
              <X className="w-3.5 h-3.5" />
              <span>Close</span>
            </button>
          )}
        </div>
      </div>

      {/* Mobile horizontal navigation & category strip */}
      <div className={`${isMobileUi ? "flex" : isDesktopUi ? "hidden" : "md:hidden flex"} items-center gap-1.5 px-3 py-2 border-b overflow-x-auto no-scrollbar shrink-0 ${sidebar}`}>
        <button
          type="button"
          onClick={() => onAction("navigate", { view: "home" })}
          className={`inline-flex items-center gap-1.5 px-2.5 py-1.5 text-xs font-medium rounded-md shrink-0 cursor-pointer ${
            state.view === "home" ? "bg-sky-500 text-slate-950" : "hover:bg-sky-500/10"
          }`}
        >
          <Home className="w-3.5 h-3.5" />
          <span>Explore</span>
        </button>
        <button
          type="button"
          onClick={() => onAction("navigate", { view: "installed" })}
          className={`inline-flex items-center gap-1.5 px-2.5 py-1.5 text-xs font-medium rounded-md shrink-0 cursor-pointer ${
            state.view === "installed" ? "bg-sky-500 text-slate-950" : "hover:bg-sky-500/10"
          }`}
        >
          <CheckCircle2 className="w-3.5 h-3.5" />
          <span>Installed ({state.installedCount})</span>
        </button>
        <button
          type="button"
          onClick={() => onAction("navigate", { view: "updates" })}
          className={`inline-flex items-center gap-1.5 px-2.5 py-1.5 text-xs font-medium rounded-md shrink-0 cursor-pointer ${
            state.view === "updates" ? "bg-sky-500 text-slate-950" : "hover:bg-sky-500/10"
          }`}
        >
          <Download className="w-3.5 h-3.5" />
          <span>Updates ({state.updatesCount})</span>
        </button>
        <span className="h-4 w-px bg-current/15 shrink-0 mx-0.5" />
        {state.categories.map((cat) => {
          const active = state.view === "category" && state.selectedCategory === cat.name;
          return (
            <button
              key={cat.name}
              type="button"
              onClick={() => onAction("navigate", { view: "category", category: cat.name })}
              className={`px-2.5 py-1.5 text-xs rounded-md shrink-0 cursor-pointer ${
                active ? "bg-sky-500/20 text-sky-400 font-medium" : "hover:bg-sky-500/10 opacity-80"
              }`}
            >
              {cat.name}
            </button>
          );
        })}
      </div>

      {/* Body */}
      <div className="flex-1 min-h-0 flex">
        {/* Left Navigation Rail (desktop / larger tablets) */}
        <aside className={`${isMobileUi ? "hidden" : isDesktopUi ? "flex" : "hidden md:flex"} w-52 shrink-0 border-r p-3 overflow-y-auto flex-col gap-4 ${sidebar}`}>
          <div className="space-y-1">
            <button
              type="button"
              onClick={() => onAction("navigate", { view: "home" })}
              className={`w-full flex items-center justify-between px-2.5 py-1.5 text-xs font-medium rounded-md cursor-pointer ${
                state.view === "home" ? "bg-sky-500 text-slate-950" : "hover:bg-sky-500/10"
              }`}
            >
              <span className="inline-flex items-center gap-2">
                <Home className="w-3.5 h-3.5" />
                <span>Explore</span>
              </span>
            </button>

            <button
              type="button"
              onClick={() => onAction("navigate", { view: "installed" })}
              className={`w-full flex items-center justify-between px-2.5 py-1.5 text-xs font-medium rounded-md cursor-pointer ${
                state.view === "installed" ? "bg-sky-500 text-slate-950" : "hover:bg-sky-500/10"
              }`}
            >
              <span className="inline-flex items-center gap-2">
                <CheckCircle2 className="w-3.5 h-3.5" />
                <span>Installed</span>
              </span>
              <span className="text-[11px] tabular-nums opacity-80">{state.installedCount}</span>
            </button>

            <button
              type="button"
              onClick={() => onAction("navigate", { view: "updates" })}
              className={`w-full flex items-center justify-between px-2.5 py-1.5 text-xs font-medium rounded-md cursor-pointer ${
                state.view === "updates" ? "bg-sky-500 text-slate-950" : "hover:bg-sky-500/10"
              }`}
            >
              <span className="inline-flex items-center gap-2">
                <Download className="w-3.5 h-3.5" />
                <span>Updates</span>
              </span>
              <span className="text-[11px] tabular-nums opacity-80">{state.updatesCount}</span>
            </button>
          </div>

          <div className={`pt-3 border-t ${divider}`}>
            <div className={`px-2 mb-1.5 text-[11px] font-semibold ${muted}`}>Categories</div>
            <div className="space-y-0.5">
              {state.categories.map((cat) => {
                const active = state.view === "category" && state.selectedCategory === cat.name;
                return (
                  <button
                    key={cat.name}
                    type="button"
                    onClick={() => onAction("navigate", { view: "category", category: cat.name })}
                    className={`w-full flex items-center justify-between px-2.5 py-1.5 text-xs rounded-md cursor-pointer ${
                      active ? "bg-sky-500/20 text-sky-400 font-medium" : "hover:bg-sky-500/10"
                    }`}
                  >
                    <span className="truncate">{cat.name}</span>
                    <span className={`text-[11px] tabular-nums ${muted}`}>{cat.count}</span>
                  </button>
                );
              })}
            </div>
          </div>
        </aside>

        {/* Main Content */}
        <main className="flex-1 min-w-0 overflow-y-auto p-3 sm:p-5 space-y-5 sm:space-y-6 relative">
          {state.statusBanner && (
            <div className="flex items-center justify-between px-3.5 py-2.5 rounded-lg border border-emerald-500/40 bg-emerald-500/10 text-emerald-400 text-xs">
              <span>{state.statusBanner}</span>
            </div>
          )}

          {state.errorMessage && (
            <div className="flex items-center justify-between gap-3 px-3.5 py-2.5 rounded-lg border border-red-500/40 bg-red-500/10 text-red-400 text-xs">
              <span className="inline-flex items-center gap-2">
                <AlertTriangle className="w-4 h-4 shrink-0" />
                <span>{state.errorMessage}</span>
              </span>
              <button
                type="button"
                onClick={() => onAction("dismissError")}
                className="hover:underline shrink-0 cursor-pointer"
              >
                Dismiss
              </button>
            </div>
          )}

          {/* HOME */}
          {state.view === "home" && (
            <>
              <section className={`rounded-xl border p-5 ${card}`}>
                <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-4">
                  <div>
                    <h2 className="text-lg font-semibold tracking-tight">ArchOS Software Center</h2>
                    <p className={`text-xs mt-1 max-w-xl ${muted}`}>
                      Browse, install, update, and remove applications directly through the ArchOS Pacman engine across {state.totalPackagesCount} repository packages.
                    </p>
                  </div>
                  {state.updatesCount > 0 && (
                    <button
                      type="button"
                      onClick={() => onAction("navigate", { view: "updates" })}
                      className="px-3.5 py-2 text-xs font-medium rounded-lg bg-amber-500 text-slate-950 hover:bg-amber-400 cursor-pointer whitespace-nowrap shrink-0"
                    >
                      {state.updatesCount} Update{state.updatesCount === 1 ? "" : "s"} Available
                    </button>
                  )}
                </div>
              </section>

              <section className="space-y-3">
                <h3 className="text-sm font-semibold">Featured Applications</h3>
                <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-3 gap-3">
                  {state.featured.map(renderPkgCard)}
                </div>
              </section>

              <section className="space-y-3">
                <h3 className="text-sm font-semibold">Popular Packages</h3>
                <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-3 gap-3">
                  {state.popular.slice(0, 6).map(renderPkgCard)}
                </div>
              </section>

              <section className="space-y-3">
                <h3 className="text-sm font-semibold">Recently Updated</h3>
                <div className="grid grid-cols-1 md:grid-cols-2 gap-3">
                  {state.recentlyUpdated.slice(0, 4).map(renderPkgCard)}
                </div>
              </section>
            </>
          )}

          {/* CATEGORY / SEARCH / INSTALLED / UPDATES */}
          {(state.view === "category" ||
            state.view === "search" ||
            state.view === "installed" ||
            state.view === "updates") && (
            <section className="space-y-4">
              <div className="flex items-center justify-between gap-4">
                <div>
                  <h2 className="text-base font-semibold">
                    {state.view === "category" && state.selectedCategory}
                    {state.view === "search" && `Search results for "${state.searchQuery}"`}
                    {state.view === "installed" && `Installed Applications (${state.installedCount})`}
                    {state.view === "updates" && `Available Updates (${state.updatesCount})`}
                  </h2>
                  <p className={`text-xs mt-0.5 ${muted}`}>
                    {state.results.length} package{state.results.length === 1 ? "" : "s"} shown
                  </p>
                </div>

                {state.view === "updates" && state.updatesCount > 0 && (
                  <button
                    type="button"
                    onClick={() => onAction("prepareUpgradeAll")}
                    className="px-3.5 py-2 text-xs font-medium rounded-lg bg-sky-500 text-slate-950 hover:bg-sky-400 cursor-pointer whitespace-nowrap"
                  >
                    Update All (pacman -Syu)
                  </button>
                )}
              </div>

              {state.results.length === 0 ? (
                <div className={`border rounded-lg p-8 text-center text-xs ${card} ${muted}`}>
                  {state.view === "updates"
                    ? "All installed packages are up to date."
                    : "No matching packages found in repository."}
                </div>
              ) : (
                <div className="grid grid-cols-1 md:grid-cols-2 gap-3">
                  {state.results.map(renderPkgCard)}
                </div>
              )}
            </section>
          )}

          {/* DETAILS */}
          {state.view === "details" && state.detail && (
            <section className="space-y-5 max-w-3xl">
              <div className={`border rounded-xl p-5 flex flex-col sm:flex-row sm:items-center justify-between gap-4 ${card}`}>
                <div className="flex items-start gap-4 min-w-0">
                  <div className="w-14 h-14 rounded-xl bg-sky-500/15 text-sky-400 flex items-center justify-center shrink-0">
                    <PkgIcon icon={state.detail.icon} className="w-7 h-7" />
                  </div>
                  <div className="min-w-0">
                    <h2 className="text-lg font-semibold truncate">{state.detail.name}</h2>
                    <p className={`text-xs mt-0.5 ${muted}`}>{state.detail.description}</p>
                    <div className={`text-xs mt-2 flex flex-wrap items-center gap-x-2 gap-y-1 ${muted}`}>
                      <span className="font-mono">{state.detail.version}</span>
                      <span>·</span>
                      <span>{state.detail.repo}</span>
                      <span>·</span>
                      <span>{state.detail.category}</span>
                      <span>·</span>
                      <span>{state.detail.installed ? "Installed" : "Available"}</span>
                    </div>
                  </div>
                </div>

                <div className="flex items-center gap-2 shrink-0">
                  {state.detail.installed && onLaunchApp && state.detail.commands.length > 0 && (
                    <button
                      type="button"
                      onClick={() => onLaunchApp(state.detail!.commands[0])}
                      className={`px-3.5 py-2 text-xs font-medium rounded-lg border ${divider} hover:bg-sky-500/10 cursor-pointer whitespace-nowrap`}
                    >
                      Launch
                    </button>
                  )}
                  {state.detail.hasUpdate ? (
                    <button
                      type="button"
                      onClick={() => onAction("prepareInstall", { package: state.detail!.name })}
                      className="px-4 py-2 text-xs font-medium rounded-lg bg-amber-500 text-slate-950 hover:bg-amber-400 cursor-pointer whitespace-nowrap"
                    >
                      Update ({state.detail.installedVersion} → {state.detail.version})
                    </button>
                  ) : state.detail.installed ? (
                    <button
                      type="button"
                      onClick={() => onAction("prepareRemove", { package: state.detail!.name })}
                      className="inline-flex items-center gap-1.5 px-4 py-2 text-xs font-medium rounded-lg bg-red-500/15 text-red-400 border border-red-500/30 hover:bg-red-500/25 cursor-pointer whitespace-nowrap"
                    >
                      <Trash2 className="w-3.5 h-3.5" />
                      <span>Uninstall</span>
                    </button>
                  ) : (
                    <button
                      type="button"
                      onClick={() => onAction("prepareInstall", { package: state.detail!.name })}
                      className="inline-flex items-center gap-1.5 px-4 py-2 text-xs font-medium rounded-lg bg-sky-500 text-slate-950 hover:bg-sky-400 cursor-pointer whitespace-nowrap"
                    >
                      <Download className="w-3.5 h-3.5" />
                      <span>Install</span>
                    </button>
                  )}
                </div>
              </div>

              {/* Metadata grid */}
              <div className={`border rounded-xl p-4 grid grid-cols-2 sm:grid-cols-3 gap-4 text-xs ${card}`}>
                <div>
                  <div className={muted}>Version</div>
                  <div className="font-mono mt-0.5 tabular-nums">{state.detail.version}</div>
                </div>
                <div>
                  <div className={muted}>Repository</div>
                  <div className="mt-0.5">{state.detail.repo}</div>
                </div>
                <div>
                  <div className={muted}>License</div>
                  <div className="mt-0.5">{state.detail.license}</div>
                </div>
                <div>
                  <div className={muted}>Installed Size</div>
                  <div className="font-mono mt-0.5 tabular-nums">{state.detail.installedSize}</div>
                </div>
                <div>
                  <div className={muted}>Download Size</div>
                  <div className="font-mono mt-0.5 tabular-nums">{state.detail.downloadSize}</div>
                </div>
                <div>
                  <div className={muted}>Architecture</div>
                  <div className="font-mono mt-0.5">{state.detail.arch}</div>
                </div>
                <div className="col-span-2 sm:col-span-3">
                  <div className={muted}>Developer / Maintainer</div>
                  <div className="mt-0.5">{state.detail.maintainer}</div>
                </div>
              </div>

              {/* Dependencies & Binaries */}
              <div className={`border rounded-xl p-4 space-y-3 text-xs ${card}`}>
                <div>
                  <div className={`font-medium mb-1.5 ${muted}`}>Dependencies ({state.detail.depends.length})</div>
                  {state.detail.depends.length === 0 ? (
                    <span className={muted}>None</span>
                  ) : (
                    <div className="flex flex-wrap gap-2">
                      {state.detail.depends.map((dep) => (
                        <button
                          key={dep}
                          type="button"
                          onClick={() => onAction("openDetails", { package: dep })}
                          className="font-mono text-sky-400 hover:underline cursor-pointer"
                        >
                          {dep}
                        </button>
                      ))}
                    </div>
                  )}
                </div>

                {state.detail.commands.length > 0 && (
                  <div className={`pt-3 border-t ${divider}`}>
                    <div className={`font-medium mb-1 ${muted}`}>Provided Commands</div>
                    <div className="font-mono">{state.detail.commands.join(", ")}</div>
                  </div>
                )}

                {state.detail.requiredBy.length > 0 && (
                  <div className={`pt-3 border-t ${divider}`}>
                    <div className={`font-medium mb-1 ${muted}`}>Required By</div>
                    <div className="font-mono">{state.detail.requiredBy.join(", ")}</div>
                  </div>
                )}
              </div>
            </section>
          )}
        </main>
      </div>

      {/* Confirmation Dialog */}
      {state.pendingAction && (
        <div className="fixed inset-0 z-50 bg-black/60 flex items-center justify-center p-4">
          <div className={`w-full max-w-md border rounded-xl p-5 space-y-4 shadow-2xl ${darkMode ? "bg-[#141b26] border-slate-700 text-slate-100" : "bg-white border-slate-300 text-slate-900"}`}>
            <div>
              <h3 className="text-sm font-semibold">
                {state.pendingAction.kind === "remove"
                  ? `Confirm Removal: ${state.pendingAction.target}`
                  : `Confirm Pacman Transaction: ${state.pendingAction.target}`}
              </h3>
              <p className={`text-xs mt-1 ${muted}`}>
                {state.pendingAction.packages.length} package(s) will be processed via pacman.
              </p>
            </div>

            <div className={`max-h-48 overflow-y-auto border rounded-lg p-2.5 space-y-1.5 text-xs ${divider}`}>
              {state.pendingAction.packages.map((p) => (
                <div key={p.name} className="flex items-center justify-between gap-2">
                  <span className="font-mono truncate">{p.name}</span>
                  <span className={`font-mono tabular-nums ${muted}`}>{p.version} · {p.downloadSize}</span>
                </div>
              ))}
            </div>

            <div className={`text-xs flex items-center justify-between ${muted}`}>
              <span>Download: {state.pendingAction.totalDownload}</span>
              <span>Net Size: {state.pendingAction.netSize}</span>
            </div>

            <div className="flex items-center justify-end gap-2 pt-2">
              <button
                type="button"
                onClick={() => onAction("cancelTransaction")}
                className={`px-3.5 py-1.5 text-xs font-medium rounded-md border ${divider} hover:bg-slate-500/10 cursor-pointer`}
              >
                Cancel
              </button>
              <button
                type="button"
                onClick={() => onAction("confirmTransaction")}
                className={`px-4 py-1.5 text-xs font-medium rounded-md cursor-pointer ${
                  state.pendingAction.kind === "remove"
                    ? "bg-red-500 text-white hover:bg-red-400"
                    : "bg-sky-500 text-slate-950 hover:bg-sky-400"
                }`}
              >
                {state.pendingAction.kind === "remove" ? "Remove" : "Proceed"}
              </button>
            </div>
          </div>
        </div>
      )}
    </div>
  );

  if (!standalone) {
    return inner;
  }

  return (
    <div className="app-dvh w-screen bg-[#0a0e15] p-0 sm:p-3 md:p-6 flex items-center justify-center overflow-hidden">
      <div className="w-full h-full max-w-[1220px] sm:border border-slate-800 sm:rounded-xl overflow-hidden shadow-2xl">
        {inner}
      </div>
    </div>
  );
};
