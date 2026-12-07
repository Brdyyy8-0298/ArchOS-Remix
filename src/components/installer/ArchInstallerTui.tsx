import React, { useEffect, useMemo, useRef, useState } from "react";
import type { ArchInstallerState } from "../../types/desktop";

interface ArchInstallerTuiProps {
  state: ArchInstallerState;
  standalone?: boolean;
  uiMode?: "desktop" | "mobile";
  onAction: (action: string, payload?: Record<string, unknown>) => void;
  onClose?: () => void;
  onOpenFiles?: (path: string) => void;
}

const STEPS = [
  { id: "system", num: "01", label: "System" },
  { id: "boot", num: "02", label: "Bootloader" },
  { id: "filesystem", num: "03", label: "Filesystem" },
  { id: "desktop", num: "04", label: "Desktop" },
  { id: "packages", num: "05", label: "Packages" },
  { id: "speeds", num: "06", label: "Speeds" },
  { id: "summary", num: "07", label: "Summary" },
] as const;

type StepId = (typeof STEPS)[number]["id"];

const PHASES = ["partitioning", "downloading", "installing", "configuring", "hooks"] as const;

function asciiBar(pct: number, width = 26): string {
  const clamped = Math.max(0, Math.min(100, pct));
  const filled = Math.round((clamped / 100) * width);
  return "[" + "#".repeat(filled) + "-".repeat(Math.max(0, width - filled)) + "]";
}

function formatKib(kib: number): string {
  if (kib >= 1024 * 1024) return `${(kib / (1024 * 1024)).toFixed(2)} GiB`;
  if (kib >= 1024) return `${(kib / 1024).toFixed(1)} MiB`;
  return `${Math.max(0, Math.round(kib))} KiB`;
}

export const ArchInstallerTui: React.FC<ArchInstallerTuiProps> = ({
  state,
  standalone = false,
  uiMode = "desktop",
  onAction,
  onClose,
  onOpenFiles,
}) => {
  const [stepIdx, setStepIdx] = useState(0);
  const [activeCat, setActiveCat] = useState<string>("development");
  const [pkgSearch, setPkgSearch] = useState("");
  const [showDepReview, setShowDepReview] = useState(false);
  const [confirmed, setConfirmed] = useState(false);
  const [showFullLogs, setShowFullLogs] = useState(false);
  const [hostnameDraft, setHostnameDraft] = useState(state.config.hostname);
  const [usernameDraft, setUsernameDraft] = useState(state.config.username);
  const [userPassDraft, setUserPassDraft] = useState("");
  const [rootPassDraft, setRootPassDraft] = useState("");
  const [kernelParamsDraft, setKernelParamsDraft] = useState(state.config.kernelParams);
  const [customDlDraft, setCustomDlDraft] = useState(String(Math.round(state.config.customDownloadKibS)));
  const [customInstDraft, setCustomInstDraft] = useState(String(Math.round(state.config.customInstallKibS)));

  const logEndRef = useRef<HTMLDivElement>(null);
  const rootRef = useRef<HTMLDivElement>(null);
  const isMobile = uiMode === "mobile";

  useEffect(() => {
    setHostnameDraft(state.config.hostname);
  }, [state.config.hostname]);

  useEffect(() => {
    setUsernameDraft(state.config.username);
  }, [state.config.username]);

  useEffect(() => {
    setKernelParamsDraft(state.config.kernelParams);
  }, [state.config.kernelParams]);

  useEffect(() => {
    setCustomDlDraft(String(Math.round(state.config.customDownloadKibS)));
  }, [state.config.customDownloadKibS]);

  useEffect(() => {
    setCustomInstDraft(String(Math.round(state.config.customInstallKibS)));
  }, [state.config.customInstallKibS]);

  useEffect(() => {
    logEndRef.current?.scrollIntoView({ behavior: "auto" });
  }, [state.logs.length, state.phase]);

  const updateCfg = (updates: Record<string, unknown>) => {
    onAction("updateConfig", { updates });
  };

  const currentStep: StepId = STEPS[stepIdx]?.id ?? "system";

  const selectedCategory = useMemo(
    () => state.options.categories.find((c) => c.id === activeCat) || state.options.categories[0],
    [state.options.categories, activeCat],
  );

  const filteredPackages = useMemo(() => {
    const q = pkgSearch.trim().toLowerCase();
    if (!q) return selectedCategory?.packages ?? [];
    return state.options.categories
      .flatMap((c) => c.packages)
      .filter((p) => p.name.toLowerCase().includes(q) || p.description.toLowerCase().includes(q));
  }, [pkgSearch, selectedCategory, state.options.categories]);

  const handleKeyDown = (e: React.KeyboardEvent<HTMLDivElement>) => {
    const tag = (e.target as HTMLElement)?.tagName;
    if (tag === "INPUT" || tag === "SELECT" || tag === "TEXTAREA") return;
    if (state.phase === "idle") {
      if (e.key === "ArrowRight" || (e.altKey && e.key === "n")) {
        e.preventDefault();
        setStepIdx((i) => Math.min(STEPS.length - 1, i + 1));
      } else if (e.key === "ArrowLeft" || (e.altKey && e.key === "p")) {
        e.preventDefault();
        setStepIdx((i) => Math.max(0, i - 1));
      }
    } else if (state.running && e.ctrlKey && e.key.toLowerCase() === "c") {
      e.preventDefault();
      onAction("cancel");
    } else if (state.phase === "failed" && e.key.toLowerCase() === "r") {
      e.preventDefault();
      onAction("retry");
    }
  };

  const curDesktop = state.options.desktops.find((d) => d.id === state.config.desktop);
  const hasBlockers = state.plan.conflicts.length > 0 || state.plan.missing.length > 0;

  return (
    <div
      ref={rootRef}
      tabIndex={0}
      onKeyDown={handleKeyDown}
      className={`${standalone ? "h-screen w-screen" : "h-full w-full"} flex flex-col bg-[#0a0f14] text-[#d6e2ec] font-mono text-xs select-none outline-none overflow-hidden`}
    >
      {/* Top ANSI-style Title Banner */}
      <div className="flex items-center justify-between px-3 py-1.5 bg-[#0f2940] border-b border-[#1793d1]/50 shrink-0">
        <div className="flex items-center gap-2 min-w-0">
          <span className="text-[#1793d1] font-bold">::</span>
          <span className="font-bold text-white truncate">ARCHINSTALL 3.0.2</span>
          <span className="hidden sm:inline text-[#7fb8db]">— ArchOS Guided System Installer (Ephemeral VFS)</span>
        </div>
        <div className="flex items-center gap-3 shrink-0 text-[11px]">
          <span className="text-emerald-400">
            {state.plan.packageCount} pkgs · {state.plan.totalDownloadSize}
          </span>
          {standalone && onClose && (
            <button
              type="button"
              onClick={onClose}
              className="px-2 py-0.5 border border-[#1793d1]/60 text-slate-200 hover:bg-[#1793d1] hover:text-black cursor-pointer"
            >
              [Exit]
            </button>
          )}
        </div>
      </div>

      {/* Main Content Area */}
      {state.phase === "idle" ? (
        <div className={`flex-1 flex ${isMobile ? "flex-col" : "flex-row"} min-h-0 overflow-hidden`}>
          {/* Wizard Step Navigation */}
          {isMobile ? (
            <div className="flex overflow-x-auto gap-1 px-2 py-1.5 bg-[#0d151d] border-b border-slate-800 shrink-0">
              {STEPS.map((st, idx) => (
                <button
                  key={st.id}
                  type="button"
                  onClick={() => setStepIdx(idx)}
                  className={`px-2 py-1 shrink-0 border text-[11px] cursor-pointer ${
                    idx === stepIdx
                      ? "bg-[#1793d1] text-[#041019] border-[#38bdf8] font-bold"
                      : idx < stepIdx
                        ? "bg-[#10202e] text-emerald-300 border-emerald-700/50"
                        : "bg-[#0a0f14] text-slate-400 border-slate-800"
                  }`}
                >
                  {st.num} {st.label}
                </button>
              ))}
            </div>
          ) : (
            <aside className="w-52 bg-[#0d151d] border-r border-slate-800 p-2.5 flex flex-col justify-between shrink-0 overflow-y-auto">
              <div>
                <div className="text-[10px] uppercase tracking-wider text-[#5ea7d1] px-2 pb-1.5 border-b border-slate-800 mb-2">
                  Installation Steps
                </div>
                <div className="space-y-1">
                  {STEPS.map((st, idx) => {
                    const active = idx === stepIdx;
                    const visited = idx < stepIdx;
                    return (
                      <button
                        key={st.id}
                        type="button"
                        onClick={() => setStepIdx(idx)}
                        className={`w-full text-left px-2 py-1.5 flex items-center justify-between border cursor-pointer transition-colors ${
                          active
                            ? "bg-[#1793d1] text-[#031018] border-[#5cc4f5] font-bold"
                            : "border-transparent text-slate-300 hover:bg-[#132230] hover:border-slate-700"
                        }`}
                      >
                        <span>
                          {active ? ">" : visited ? "+" : " "} [{st.num}] {st.label}
                        </span>
                        {st.id === "packages" && (
                          <span className={`text-[10px] ${active ? "text-[#031018]" : "text-[#5ea7d1]"}`}>
                            {state.config.selectedPackages.length}
                          </span>
                        )}
                      </button>
                    );
                  })}
                </div>
              </div>

              {/* Compact Live Estimate Box */}
              <div className="mt-4 p-2 border border-slate-800 bg-[#080d12] text-[11px] space-y-1">
                <div className="text-[#1793d1] font-bold">-- PLAN ESTIMATE --</div>
                <div className="flex justify-between">
                  <span className="text-slate-400">Profile:</span>
                  <span className="text-slate-100">{state.config.desktop}</span>
                </div>
                <div className="flex justify-between">
                  <span className="text-slate-400">Packages:</span>
                  <span className="text-emerald-300">{state.plan.packageCount}</span>
                </div>
                <div className="flex justify-between">
                  <span className="text-slate-400">Deps added:</span>
                  <span className="text-amber-300">+{state.plan.dependencyCount}</span>
                </div>
                <div className="flex justify-between">
                  <span className="text-slate-400">Download:</span>
                  <span className="text-sky-300">{state.plan.totalDownloadSize}</span>
                </div>
                <div className="flex justify-between">
                  <span className="text-slate-400">Installed:</span>
                  <span className="text-slate-200">{state.plan.totalInstalledSize}</span>
                </div>
                <div className="flex justify-between">
                  <span className="text-slate-400">DL Speed:</span>
                  <span className="text-cyan-300">{state.effectiveDownloadSpeed}</span>
                </div>
                <div className="flex justify-between border-t border-slate-800 pt-1">
                  <span className="text-slate-400">Est. Time:</span>
                  <span className="text-amber-300 font-bold">{state.plan.estTotalFormatted}</span>
                </div>
                {hasBlockers && (
                  <div className="text-rose-400 font-bold pt-1">
                    ! {state.plan.conflicts.length + state.plan.missing.length} conflict/issue
                  </div>
                )}
              </div>
            </aside>
          )}

          {/* Step Detail Panel */}
          <div className="flex-1 flex flex-col min-w-0 min-h-0">
            <div className="flex-1 overflow-y-auto p-3 sm:p-4 space-y-4 select-text">
              {currentStep === "system" && (
                <div className="space-y-3">
                  <div className="border-b border-[#1793d1]/40 pb-1.5">
                    <span className="text-[#1793d1] font-bold">== [01] SYSTEM CONFIGURATION ==</span>
                    <p className="text-slate-400 text-[11px] mt-0.5">
                      Configure simulated machine identity, user credentials, locale, timezone, and architecture.
                    </p>
                  </div>
                  <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
                    <label className="block space-y-1">
                      <span className="text-[#7fb8db]">Hostname</span>
                      <input
                        value={hostnameDraft}
                        onChange={(e) => setHostnameDraft(e.target.value)}
                        onBlur={() => updateCfg({ hostname: hostnameDraft })}
                        className="w-full px-2 py-1.5 bg-[#060a0e] border border-slate-700 focus:border-[#1793d1] text-white outline-none"
                      />
                    </label>
                    <label className="block space-y-1">
                      <span className="text-[#7fb8db]">Username (wheel sudoer)</span>
                      <input
                        value={usernameDraft}
                        onChange={(e) => setUsernameDraft(e.target.value)}
                        onBlur={() => updateCfg({ username: usernameDraft })}
                        className="w-full px-2 py-1.5 bg-[#060a0e] border border-slate-700 focus:border-[#1793d1] text-white outline-none"
                      />
                    </label>
                    <label className="block space-y-1">
                      <span className="text-[#7fb8db]">User Password (simulated)</span>
                      <input
                        type="password"
                        placeholder={state.config.userPasswordSet ? "•••••••• (set)" : "Enter password"}
                        value={userPassDraft}
                        onChange={(e) => setUserPassDraft(e.target.value)}
                        onBlur={() => userPassDraft && updateCfg({ userPassword: userPassDraft })}
                        className="w-full px-2 py-1.5 bg-[#060a0e] border border-slate-700 focus:border-[#1793d1] text-white outline-none"
                      />
                    </label>
                    <label className="block space-y-1">
                      <span className="text-[#7fb8db]">Root Password (simulated)</span>
                      <input
                        type="password"
                        placeholder={state.config.rootPasswordSet ? "•••••••• (set)" : "Enter root password"}
                        value={rootPassDraft}
                        onChange={(e) => setRootPassDraft(e.target.value)}
                        onBlur={() => rootPassDraft && updateCfg({ rootPassword: rootPassDraft })}
                        className="w-full px-2 py-1.5 bg-[#060a0e] border border-slate-700 focus:border-[#1793d1] text-white outline-none"
                      />
                    </label>
                    <label className="block space-y-1">
                      <span className="text-[#7fb8db]">Timezone</span>
                      <select
                        value={state.config.timezone}
                        onChange={(e) => updateCfg({ timezone: e.target.value })}
                        className="w-full px-2 py-1.5 bg-[#060a0e] border border-slate-700 focus:border-[#1793d1] text-white outline-none"
                      >
                        {state.options.timezones.map((tz) => (
                          <option key={tz} value={tz}>{tz}</option>
                        ))}
                      </select>
                    </label>
                    <label className="block space-y-1">
                      <span className="text-[#7fb8db]">System Locale</span>
                      <select
                        value={state.config.locale}
                        onChange={(e) => updateCfg({ locale: e.target.value })}
                        className="w-full px-2 py-1.5 bg-[#060a0e] border border-slate-700 focus:border-[#1793d1] text-white outline-none"
                      >
                        {state.options.locales.map((loc) => (
                          <option key={loc} value={loc}>{loc}</option>
                        ))}
                      </select>
                    </label>
                    <label className="block space-y-1">
                      <span className="text-[#7fb8db]">Keyboard Layout (vconsole)</span>
                      <select
                        value={state.config.keymap}
                        onChange={(e) => updateCfg({ keymap: e.target.value })}
                        className="w-full px-2 py-1.5 bg-[#060a0e] border border-slate-700 focus:border-[#1793d1] text-white outline-none"
                      >
                        {state.options.keymaps.map((km) => (
                          <option key={km} value={km}>{km}</option>
                        ))}
                      </select>
                    </label>
                    <label className="block space-y-1">
                      <span className="text-[#7fb8db]">CPU Architecture</span>
                      <select
                        value={state.config.arch}
                        onChange={(e) => updateCfg({ arch: e.target.value })}
                        className="w-full px-2 py-1.5 bg-[#060a0e] border border-slate-700 focus:border-[#1793d1] text-white outline-none"
                      >
                        {state.options.architectures.map((a) => (
                          <option key={a} value={a}>{a}</option>
                        ))}
                      </select>
                    </label>
                  </div>
                </div>
              )}

              {currentStep === "boot" && (
                <div className="space-y-4">
                  <div className="border-b border-[#1793d1]/40 pb-1.5">
                    <span className="text-[#1793d1] font-bold">== [02] BOOT & KERNEL CONFIGURATION ==</span>
                    <p className="text-slate-400 text-[11px] mt-0.5">
                      Simulated firmware and bootloader settings. Does not modify your host machine.
                    </p>
                  </div>

                  <div className="space-y-1.5">
                    <div className="text-[#7fb8db]">Firmware Mode</div>
                    <div className="grid grid-cols-2 gap-2">
                      {(["uefi", "bios"] as const).map((mode) => {
                        const sel = state.config.bootMode === mode;
                        return (
                          <button
                            key={mode}
                            type="button"
                            onClick={() => updateCfg({ bootMode: mode })}
                            className={`text-left p-2.5 border cursor-pointer ${
                              sel ? "bg-[#0f2940] border-[#1793d1] text-white" : "bg-[#060a0e] border-slate-800 text-slate-400 hover:border-slate-600"
                            }`}
                          >
                            <div className="font-bold">
                              {sel ? "(*)" : "( )"} {mode === "uefi" ? "UEFI (GPT + ESP)" : "BIOS / Legacy (MBR)"}
                            </div>
                            <div className="text-[10px] text-slate-400 mt-0.5">
                              {mode === "uefi" ? "Recommended modern firmware with /boot FAT32 ESP" : "Legacy PC boot using GRUB bios_grub partition"}
                            </div>
                          </button>
                        );
                      })}
                    </div>
                  </div>

                  <div className="space-y-1.5">
                    <div className="text-[#7fb8db]">Bootloader</div>
                    <div className="space-y-1.5">
                      {state.options.bootloaders.map((bl) => {
                        const supported = bl.modes.includes(state.config.bootMode);
                        const sel = state.config.bootloader === bl.id;
                        return (
                          <button
                            key={bl.id}
                            type="button"
                            disabled={!supported}
                            onClick={() => supported && updateCfg({ bootloader: bl.id })}
                            className={`w-full text-left px-3 py-2 border flex items-center justify-between ${
                              !supported
                                ? "bg-[#070a0d] border-slate-900 text-slate-600 cursor-not-allowed"
                                : sel
                                  ? "bg-[#0f2940] border-[#1793d1] text-white cursor-pointer"
                                  : "bg-[#060a0e] border-slate-800 text-slate-300 hover:border-slate-600 cursor-pointer"
                            }`}
                          >
                            <div>
                              <span className="font-bold">{sel ? "(*)" : "( )"} {bl.name}</span>
                              <span className="text-slate-400 ml-2">— {bl.desc}</span>
                            </div>
                            {!supported && <span className="text-[10px] text-amber-500/70">UEFI only</span>}
                          </button>
                        );
                      })}
                    </div>
                  </div>

                  <div className="space-y-1.5">
                    <div className="text-[#7fb8db]">Linux Kernel</div>
                    <div className="grid grid-cols-1 sm:grid-cols-3 gap-2">
                      {state.options.kernels.map((k) => {
                        const sel = state.config.kernel === k.id;
                        return (
                          <button
                            key={k.id}
                            type="button"
                            onClick={() => updateCfg({ kernel: k.id })}
                            className={`text-left p-2 border cursor-pointer ${
                              sel ? "bg-[#0f2940] border-[#1793d1] text-white" : "bg-[#060a0e] border-slate-800 text-slate-300 hover:border-slate-600"
                            }`}
                          >
                            <div className="font-bold">{sel ? "(*)" : "( )"} {k.name}</div>
                            <div className="text-[10px] text-slate-400 mt-0.5">{k.desc}</div>
                          </button>
                        );
                      })}
                    </div>
                  </div>

                  <div className="grid grid-cols-1 sm:grid-cols-2 gap-3 items-end">
                    <label className="block space-y-1">
                      <span className="text-[#7fb8db]">Kernel Parameters</span>
                      <input
                        value={kernelParamsDraft}
                        onChange={(e) => setKernelParamsDraft(e.target.value)}
                        onBlur={() => updateCfg({ kernelParams: kernelParamsDraft })}
                        className="w-full px-2 py-1.5 bg-[#060a0e] border border-slate-700 focus:border-[#1793d1] text-white outline-none"
                      />
                    </label>
                    {state.config.bootloader === "grub" && (
                      <button
                        type="button"
                        onClick={() => updateCfg({ enableOsProber: !state.config.enableOsProber })}
                        className="px-3 py-1.5 text-left border border-slate-700 bg-[#060a0e] hover:border-[#1793d1] cursor-pointer"
                      >
                        <span className={state.config.enableOsProber ? "text-emerald-400 font-bold" : "text-slate-400"}>
                          {state.config.enableOsProber ? "[x]" : "[ ]"} Enable os-prober (dual-boot scan)
                        </span>
                      </button>
                    )}
                  </div>
                </div>
              )}

              {currentStep === "filesystem" && (
                <div className="space-y-4">
                  <div className="border-b border-[#1793d1]/40 pb-1.5">
                    <span className="text-[#1793d1] font-bold">== [03] FILESYSTEM & PARTITION LAYOUT ==</span>
                    <p className="text-slate-400 text-[11px] mt-0.5">
                      Simulated partitioning only. Target root files are created in the shared ephemeral VFS at <span className="text-cyan-300">{state.config.targetRoot}</span>.
                    </p>
                  </div>

                  <div className="grid grid-cols-1 sm:grid-cols-3 gap-2">
                    {state.options.filesystems.map((fs) => {
                      const sel = state.config.filesystem === fs.id;
                      return (
                        <button
                          key={fs.id}
                          type="button"
                          onClick={() => updateCfg({ filesystem: fs.id })}
                          className={`text-left p-2.5 border cursor-pointer ${
                            sel ? "bg-[#0f2940] border-[#1793d1] text-white" : "bg-[#060a0e] border-slate-800 text-slate-300 hover:border-slate-600"
                          }`}
                        >
                          <div className="font-bold">{sel ? "(*)" : "( )"} {fs.name}</div>
                          <div className="text-[10px] text-slate-400 mt-0.5">{fs.desc}</div>
                        </button>
                      );
                    })}
                  </div>

                  <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
                    <label className="block space-y-1">
                      <span className="text-[#7fb8db]">Swap Configuration</span>
                      <select
                        value={state.config.swapMode}
                        onChange={(e) => updateCfg({ swapMode: e.target.value })}
                        className="w-full px-2 py-1.5 bg-[#060a0e] border border-slate-700 focus:border-[#1793d1] text-white outline-none"
                      >
                        {state.options.swapModes.map((sm) => (
                          <option key={sm.id} value={sm.id}>{sm.name}</option>
                        ))}
                      </select>
                    </label>
                    {state.config.swapMode !== "none" && (
                      <label className="block space-y-1">
                        <span className="text-[#7fb8db]">Swap Size (GiB)</span>
                        <input
                          type="number"
                          min={1}
                          max={64}
                          value={state.config.swapSizeGb}
                          onChange={(e) => updateCfg({ swapSizeGb: Number(e.target.value) })}
                          className="w-full px-2 py-1.5 bg-[#060a0e] border border-slate-700 text-white outline-none"
                        />
                      </label>
                    )}
                    <label className="block space-y-1">
                      <span className="text-[#7fb8db]">Root (/) Size (GiB)</span>
                      <input
                        type="number"
                        min={12}
                        max={1024}
                        value={state.config.rootSizeGb}
                        onChange={(e) => updateCfg({ rootSizeGb: Number(e.target.value) })}
                        className="w-full px-2 py-1.5 bg-[#060a0e] border border-slate-700 text-white outline-none"
                      />
                    </label>
                    <div className="space-y-1">
                      <span className="text-[#7fb8db] block">Home Directory Layout</span>
                      <button
                        type="button"
                        onClick={() => updateCfg({ separateHome: !state.config.separateHome })}
                        className="w-full px-2.5 py-1.5 text-left border border-slate-700 bg-[#060a0e] hover:border-[#1793d1] cursor-pointer"
                      >
                        <span className={state.config.separateHome ? "text-emerald-400 font-bold" : "text-slate-400"}>
                          {state.config.separateHome ? "[x]" : "[ ]"} Separate /home ({state.config.homeSizeGb} GiB)
                        </span>
                      </button>
                    </div>
                  </div>

                  {/* Simulated Partition Table Preview */}
                  <div className="border border-slate-800 bg-[#060a0e] p-2.5">
                    <div className="text-[#1793d1] font-bold mb-1.5">
                      Simulated Partition Table ({state.config.diskDevice} — {state.config.bootMode === "uefi" ? "GPT" : "MBR"})
                    </div>
                    <div className="overflow-x-auto">
                      <table className="w-full text-left border-collapse text-[11px]">
                        <thead>
                          <tr className="text-slate-400 border-b border-slate-800">
                            <th className="py-1 pr-3">Device</th>
                            <th className="py-1 pr-3">Mount</th>
                            <th className="py-1 pr-3">Type</th>
                            <th className="py-1 pr-3">Size</th>
                            <th className="py-1">Flags / Subvolumes</th>
                          </tr>
                        </thead>
                        <tbody>
                          {state.partitions.map((p) => (
                            <tr key={p.device} className="border-b border-slate-900 text-slate-200">
                              <td className="py-1 pr-3 text-cyan-300">{p.device}</td>
                              <td className="py-1 pr-3 text-emerald-300">{p.mount}</td>
                              <td className="py-1 pr-3">{p.fs}</td>
                              <td className="py-1 pr-3 text-amber-300">{p.size}</td>
                              <td className="py-1 text-slate-400">{p.flags}</td>
                            </tr>
                          ))}
                        </tbody>
                      </table>
                    </div>
                  </div>
                </div>
              )}

              {currentStep === "desktop" && (
                <div className="space-y-3">
                  <div className="border-b border-[#1793d1]/40 pb-1.5">
                    <span className="text-[#1793d1] font-bold">== [04] DESKTOP ENVIRONMENT / PROFILE ==</span>
                    <p className="text-slate-400 text-[11px] mt-0.5">
                      Choose a graphical desktop environment, window manager, or minimal CLI base.
                    </p>
                  </div>
                  <div className="grid grid-cols-1 sm:grid-cols-2 gap-2">
                    {state.options.desktops.map((de) => {
                      const sel = state.config.desktop === de.id;
                      return (
                        <button
                          key={de.id}
                          type="button"
                          onClick={() => updateCfg({ desktop: de.id })}
                          className={`text-left p-2.5 border cursor-pointer transition-colors ${
                            sel
                              ? "bg-[#0f2940] border-[#1793d1] text-white"
                              : "bg-[#060a0e] border-slate-800 text-slate-300 hover:border-slate-600"
                          }`}
                        >
                          <div className="flex items-center justify-between">
                            <span className="font-bold">
                              {sel ? "(*)" : "( )"} {de.name}
                            </span>
                            <span className="text-[10px] text-[#7fb8db]">
                              {de.dm ? `dm: ${de.dm}` : "tty only"}
                            </span>
                          </div>
                          <div className="text-[10px] text-slate-400 mt-1">{de.desc}</div>
                        </button>
                      );
                    })}
                  </div>
                </div>
              )}

              {currentStep === "packages" && (
                <div className="space-y-3">
                  <div className="border-b border-[#1793d1]/40 pb-1.5 flex flex-wrap items-center justify-between gap-2">
                    <div>
                      <span className="text-[#1793d1] font-bold">== [05] ADDITIONAL PACKAGES ==</span>
                      <span className="text-slate-400 text-[11px] ml-2">
                        ({state.config.selectedPackages.length} selected · +{state.plan.dependencyCount} auto-resolved deps)
                      </span>
                    </div>
                    <input
                      value={pkgSearch}
                      onChange={(e) => setPkgSearch(e.target.value)}
                      placeholder="Filter packages..."
                      className="px-2 py-1 bg-[#060a0e] border border-slate-700 focus:border-[#1793d1] text-white text-[11px] outline-none w-44"
                    />
                  </div>

                  {state.plan.conflicts.length > 0 && (
                    <div className="p-2 border border-rose-500/70 bg-rose-950/40 text-rose-200 text-[11px]">
                      <strong>Conflict detected:</strong> {state.plan.conflicts.join("; ")}
                    </div>
                  )}

                  {/* Category Tabs */}
                  {!pkgSearch.trim() && (
                    <div className="flex flex-wrap gap-1">
                      {state.options.categories.map((cat) => {
                        const active = cat.id === selectedCategory?.id;
                        return (
                          <button
                            key={cat.id}
                            type="button"
                            onClick={() => setActiveCat(cat.id)}
                            className={`px-2 py-1 border text-[11px] cursor-pointer ${
                              active
                                ? "bg-[#1793d1] text-[#031018] border-[#5cc4f5] font-bold"
                                : "bg-[#060a0e] text-slate-300 border-slate-800 hover:border-slate-600"
                            }`}
                          >
                            {cat.name} ({cat.selectedCount})
                          </button>
                        );
                      })}
                    </div>
                  )}

                  {!pkgSearch.trim() && selectedCategory && (
                    <div className="flex items-center justify-between text-[11px] bg-[#0d151d] px-2.5 py-1.5 border border-slate-800">
                      <span className="text-[#7fb8db] font-bold">{selectedCategory.name}</span>
                      <button
                        type="button"
                        onClick={() => onAction("toggleCategory", { category: selectedCategory.id })}
                        className="text-cyan-300 hover:underline cursor-pointer"
                      >
                        [Toggle Category]
                      </button>
                    </div>
                  )}

                  {/* Package Checkbox List */}
                  <div className="border border-slate-800 bg-[#060a0e] divide-y divide-slate-900">
                    {filteredPackages.map((pkg) => (
                      <button
                        key={pkg.name}
                        type="button"
                        onClick={() => onAction("togglePackage", { package: pkg.name })}
                        className={`w-full text-left px-2.5 py-1.5 flex items-center justify-between gap-2 cursor-pointer ${
                          pkg.selected ? "bg-[#0d2234] text-white" : "hover:bg-[#0c141c] text-slate-300"
                        }`}
                      >
                        <div className="min-w-0 flex-1">
                          <div className="flex items-center gap-2 flex-wrap">
                            <span className={pkg.selected ? "text-emerald-400 font-bold" : "text-slate-500"}>
                              {pkg.selected ? "[x]" : "[ ]"}
                            </span>
                            <span className="font-bold text-slate-100">{pkg.name}</span>
                            <span className="text-[10px] text-slate-500">{pkg.version}</span>
                            <span className="text-[10px] text-[#5ea7d1]">[{pkg.repo}]</span>
                            {pkg.installed && (
                              <span className="text-[10px] text-emerald-400">(in DB)</span>
                            )}
                            {pkg.conflicts.length > 0 && (
                              <span className="text-[10px] text-amber-400">conflicts: {pkg.conflicts.join(",")}</span>
                            )}
                          </div>
                          <div className="text-[10px] text-slate-400 truncate pl-6">{pkg.description}</div>
                        </div>
                        <div className="text-right shrink-0 text-[10px]">
                          <div className="text-sky-300">{pkg.downloadSize}</div>
                          <div className="text-slate-500">~{pkg.estDuration}</div>
                        </div>
                      </button>
                    ))}
                  </div>
                </div>
              )}

              {currentStep === "speeds" && (
                <div className="space-y-4">
                  <div className="border-b border-[#1793d1]/40 pb-1.5">
                    <span className="text-[#1793d1] font-bold">== [06] DOWNLOAD & INSTALLATION PREFERENCES ==</span>
                    <p className="text-slate-400 text-[11px] mt-0.5">
                      Control simulated network throughput and disk extraction speed. Current estimate:{" "}
                      <span className="text-amber-300 font-bold">{state.plan.estTotalFormatted}</span>
                    </p>
                  </div>

                  <div className="space-y-2">
                    <div className="text-[#7fb8db]">Download Connection Speed (active: {state.effectiveDownloadSpeed})</div>
                    <div className="grid grid-cols-2 sm:grid-cols-4 gap-2">
                      {state.options.downloadSpeedPresets.map((p) => {
                        const sel = state.config.downloadSpeedPreset === p.id;
                        return (
                          <button
                            key={p.id}
                            type="button"
                            onClick={() => updateCfg({ downloadSpeedPreset: p.id })}
                            className={`p-2 text-left border cursor-pointer ${
                              sel ? "bg-[#0f2940] border-[#1793d1] text-white font-bold" : "bg-[#060a0e] border-slate-800 text-slate-300"
                            }`}
                          >
                            {sel ? "(*)" : "( )"} {p.label}
                          </button>
                        );
                      })}
                    </div>

                    {state.config.downloadSpeedPreset === "custom" && (
                      <div className="p-2.5 border border-slate-800 bg-[#060a0e] space-y-2">
                        <div className="flex flex-wrap gap-1.5">
                          {state.options.customSpeedSamples.map((s) => (
                            <button
                              key={s.label}
                              type="button"
                              onClick={() => updateCfg({ customDownloadKibS: s.kib_s })}
                              className={`px-2 py-1 border text-[11px] cursor-pointer ${
                                Math.round(state.config.customDownloadKibS) === Math.round(s.kib_s)
                                  ? "bg-[#1793d1] text-black border-[#5cc4f5] font-bold"
                                  : "border-slate-700 text-slate-300 hover:border-[#1793d1]"
                              }`}
                            >
                              {s.label}
                            </button>
                          ))}
                        </div>
                        <div className="flex items-center gap-2">
                          <span className="text-slate-400">Custom (KiB/s):</span>
                          <input
                            type="number"
                            min={64}
                            max={1048576}
                            value={customDlDraft}
                            onChange={(e) => setCustomDlDraft(e.target.value)}
                            onBlur={() => updateCfg({ customDownloadKibS: Number(customDlDraft) || 5120 })}
                            className="w-32 px-2 py-1 bg-[#0a0f14] border border-slate-700 text-white outline-none"
                          />
                        </div>
                      </div>
                    )}
                  </div>

                  <div className="space-y-2">
                    <div className="text-[#7fb8db]">Installation Processing Speed (active: {state.effectiveInstallSpeed})</div>
                    <div className="grid grid-cols-2 sm:grid-cols-4 gap-2">
                      {state.options.installSpeedPresets.map((p) => {
                        const sel = state.config.installSpeedPreset === p.id;
                        return (
                          <button
                            key={p.id}
                            type="button"
                            onClick={() => updateCfg({ installSpeedPreset: p.id })}
                            className={`p-2 text-left border cursor-pointer ${
                              sel ? "bg-[#0f2940] border-[#1793d1] text-white font-bold" : "bg-[#060a0e] border-slate-800 text-slate-300"
                            }`}
                          >
                            {sel ? "(*)" : "( )"} {p.label}
                          </button>
                        );
                      })}
                    </div>
                    {state.config.installSpeedPreset === "custom" && (
                      <div className="flex items-center gap-2 p-2 border border-slate-800 bg-[#060a0e]">
                        <span className="text-slate-400">Custom extraction rate (KiB/s):</span>
                        <input
                          type="number"
                          min={512}
                          max={2097152}
                          value={customInstDraft}
                          onChange={(e) => setCustomInstDraft(e.target.value)}
                          onBlur={() => updateCfg({ customInstallKibS: Number(customInstDraft) || 49152 })}
                          className="w-32 px-2 py-1 bg-[#0a0f14] border border-slate-700 text-white outline-none"
                        />
                      </div>
                    )}
                  </div>

                  <div className="pt-1">
                    <button
                      type="button"
                      onClick={() => updateCfg({ simulateFailures: !state.config.simulateFailures })}
                      className="px-3 py-2 border border-slate-800 bg-[#060a0e] hover:border-amber-500/60 text-left w-full cursor-pointer"
                    >
                      <span className={state.config.simulateFailures ? "text-amber-300 font-bold" : "text-slate-300"}>
                        {state.config.simulateFailures ? "[x]" : "[ ]"} Simulate transient mirror timeout during download (tests Retry flow)
                      </span>
                    </button>
                  </div>
                </div>
              )}

              {currentStep === "summary" && (
                <div className="space-y-3">
                  <div className="border-b border-[#1793d1]/40 pb-1.5">
                    <span className="text-[#1793d1] font-bold">== [07] INSTALLATION SUMMARY & CONFIRMATION ==</span>
                  </div>

                  {hasBlockers && (
                    <div className="p-2.5 border border-rose-500 bg-rose-950/50 text-rose-200 space-y-1">
                      <div className="font-bold">! Cannot proceed until dependency issues are resolved:</div>
                      {state.plan.conflicts.map((c) => (
                        <div key={c}>- Conflict: {c}</div>
                      ))}
                      {state.plan.missing.map((m) => (
                        <div key={m}>- Missing package: {m}</div>
                      ))}
                    </div>
                  )}

                  <div className="grid grid-cols-1 sm:grid-cols-2 gap-2 bg-[#060a0e] border border-slate-800 p-3 text-[11px]">
                    <div><span className="text-slate-400">Hostname:</span> <span className="text-white font-bold">{state.config.hostname}</span></div>
                    <div><span className="text-slate-400">Username:</span> <span className="text-white font-bold">{state.config.username}</span></div>
                    <div><span className="text-slate-400">Timezone:</span> <span className="text-slate-200">{state.config.timezone}</span></div>
                    <div><span className="text-slate-400">Locale / Keymap:</span> <span className="text-slate-200">{state.config.locale} / {state.config.keymap}</span></div>
                    <div><span className="text-slate-400">Architecture:</span> <span className="text-slate-200">{state.config.arch}</span></div>
                    <div><span className="text-slate-400">Boot / Loader:</span> <span className="text-cyan-300">{state.config.bootMode.toUpperCase()} / {state.config.bootloader}</span></div>
                    <div><span className="text-slate-400">Kernel:</span> <span className="text-slate-200">{state.config.kernel}</span></div>
                    <div><span className="text-slate-400">Filesystem:</span> <span className="text-emerald-300">{state.config.filesystem} (swap: {state.config.swapMode})</span></div>
                    <div><span className="text-slate-400">Target Root:</span> <span className="text-cyan-300">{state.config.targetRoot} (ephemeral VFS)</span></div>
                    <div><span className="text-slate-400">Desktop:</span> <span className="text-amber-300 font-bold">{curDesktop?.name ?? state.config.desktop}</span></div>
                    <div><span className="text-slate-400">Download Size:</span> <span className="text-sky-300 font-bold">{state.plan.totalDownloadSize}</span></div>
                    <div><span className="text-slate-400">Installed Size:</span> <span className="text-slate-200">{state.plan.totalInstalledSize}</span></div>
                    <div><span className="text-slate-400">DL / Inst Speed:</span> <span className="text-slate-200">{state.effectiveDownloadSpeed} / {state.effectiveInstallSpeed}</span></div>
                    <div><span className="text-slate-400">Est. Duration:</span> <span className="text-amber-300 font-bold">{state.plan.estTotalFormatted}</span></div>
                  </div>

                  {/* Additional Selected Packages & Dependency Review */}
                  <div className="border border-slate-800 bg-[#060a0e] p-2.5 space-y-2">
                    <div className="flex items-center justify-between">
                      <span className="text-[#7fb8db] font-bold">
                        Resolved Package Queue ({state.plan.packageCount} total · {state.plan.explicitCount} explicit/profile · {state.plan.dependencyCount} dependencies)
                      </span>
                      <button
                        type="button"
                        onClick={() => setShowDepReview((v) => !v)}
                        className="text-cyan-300 hover:underline cursor-pointer text-[11px]"
                      >
                        {showDepReview ? "[Hide Package List]" : "[Review Full List]"}
                      </button>
                    </div>
                    {state.plan.additionalDependencies.length > 0 && (
                      <div className="text-[10px] text-slate-400">
                        Auto-included dependencies: <span className="text-amber-300">{state.plan.additionalDependencies.join(", ")}</span>
                      </div>
                    )}
                    {showDepReview && (
                      <div className="max-h-44 overflow-y-auto border-t border-slate-800 pt-1.5 text-[10px] space-y-0.5">
                        {state.plan.packages.map((p, idx) => (
                          <div key={p.name} className="flex justify-between gap-2 text-slate-300">
                            <span>
                              {String(idx + 1).padStart(2, "0")}. <span className="text-white">{p.name}</span>-{p.version}{" "}
                              <span className="text-slate-500">[{p.reason}]</span>
                            </span>
                            <span className="text-sky-300 shrink-0">
                              DL {p.downloadSize} (~{p.downloadDurationSec}s) · Inst {p.installedSize}
                            </span>
                          </div>
                        ))}
                      </div>
                    )}
                  </div>

                  <button
                    type="button"
                    onClick={() => setConfirmed((v) => !v)}
                    className="w-full text-left p-2.5 border border-[#1793d1]/50 bg-[#0d1c29] cursor-pointer"
                  >
                    <span className={confirmed ? "text-emerald-400 font-bold" : "text-slate-200"}>
                      {confirmed ? "[x]" : "[ ]"} Confirm installation into simulated ephemeral VFS at {state.config.targetRoot} (no host disk changes)
                    </span>
                  </button>
                </div>
              )}
            </div>

            {/* Bottom Navigation Bar */}
            <div className="flex items-center justify-between px-3 py-2 bg-[#0d151d] border-t border-slate-800 shrink-0">
              <button
                type="button"
                disabled={stepIdx === 0}
                onClick={() => setStepIdx((i) => Math.max(0, i - 1))}
                className={`px-3 py-1 border ${
                  stepIdx === 0
                    ? "border-slate-800 text-slate-600 cursor-not-allowed"
                    : "border-slate-600 text-slate-200 hover:bg-slate-800 cursor-pointer"
                }`}
              >
                {"< Back"}
              </button>
              <span className="hidden sm:inline text-[10px] text-slate-500">
                Use Left/Right arrows or click steps · Step {stepIdx + 1}/{STEPS.length}
              </span>
              {currentStep === "summary" ? (
                <button
                  type="button"
                  disabled={!confirmed || hasBlockers}
                  onClick={() => onAction("start")}
                  className={`px-4 py-1 border font-bold ${
                    !confirmed || hasBlockers
                      ? "border-slate-800 bg-slate-900 text-slate-600 cursor-not-allowed"
                      : "border-emerald-400 bg-emerald-600 text-black hover:bg-emerald-500 cursor-pointer"
                  }`}
                >
                  [ Install ArchOS ]
                </button>
              ) : (
                <button
                  type="button"
                  onClick={() => setStepIdx((i) => Math.min(STEPS.length - 1, i + 1))}
                  className="px-3 py-1 border border-[#1793d1] bg-[#1793d1] text-[#031018] font-bold hover:bg-[#38bdf8] cursor-pointer"
                >
                  {"Continue >"}
                </button>
              )}
            </div>
          </div>
        </div>
      ) : state.phase === "completed" ? (
        /* Completion Screen */
        <div className="flex-1 overflow-y-auto p-4 space-y-4 select-text">
          <div className="border border-emerald-500/70 bg-emerald-950/30 p-3">
            <div className="text-emerald-400 font-bold text-sm">
              :: INSTALLATION COMPLETE — ArchOS Linux Installed Successfully
            </div>
            <div className="text-slate-300 text-[11px] mt-1">
              Target root filesystem written to <span className="text-cyan-300">{state.config.targetRoot}</span> inside the shared ephemeral VFS. Resets cleanly on runtime restart.
            </div>
          </div>

          <div className="grid grid-cols-1 sm:grid-cols-2 gap-2.5 bg-[#060a0e] border border-slate-800 p-3 text-[11px]">
            <div><span className="text-slate-400">Hostname:</span> <span className="text-white font-bold">{state.config.hostname}</span></div>
            <div><span className="text-slate-400">Username:</span> <span className="text-white font-bold">{state.config.username}</span></div>
            <div><span className="text-slate-400">Desktop Environment:</span> <span className="text-amber-300 font-bold">{curDesktop?.name ?? state.config.desktop}</span></div>
            <div><span className="text-slate-400">Filesystem / Boot:</span> <span className="text-slate-200">{state.config.filesystem} · {state.config.bootMode.toUpperCase()}/{state.config.bootloader}</span></div>
            <div><span className="text-slate-400">Installed Packages:</span> <span className="text-emerald-300 font-bold">{state.progress.completedPackages} packages</span></div>
            <div><span className="text-slate-400">Added to Pacman DB:</span> <span className="text-emerald-300">+{state.installedDbCount} new entries</span></div>
            <div><span className="text-slate-400">Total Download Size:</span> <span className="text-sky-300 font-bold">{state.progress.totalDownloadSize}</span></div>
            <div><span className="text-slate-400">Total Install Time:</span> <span className="text-amber-300 font-bold">{state.progress.elapsedFormatted}</span></div>
            <div className="sm:col-span-2">
              <span className="text-slate-400">Final Status:</span>{" "}
              <span className="text-emerald-400 font-bold">
                {state.rebootedProfile
                  ? `[BOOTED] Active host '${state.rebootedProfile.hostname}' (${state.rebootedProfile.desktopName})`
                  : "[READY] Ready for simulated reboot or inspection in Thunar / Terminal"}
              </span>
            </div>
          </div>

          <div className="border border-slate-800 bg-[#060a0e] p-2.5">
            <div className="text-[#7fb8db] font-bold mb-1">Generated VFS Configuration Files ({state.generatedFiles.length})</div>
            <div className="grid grid-cols-1 sm:grid-cols-2 gap-x-4 gap-y-0.5 text-[10px] text-slate-300 max-h-28 overflow-y-auto">
              {state.generatedFiles.map((f) => (
                <div key={f} className="truncate text-cyan-200/90">{f}</div>
              ))}
            </div>
          </div>

          <div className="flex flex-wrap gap-2">
            <button
              type="button"
              onClick={() => onAction("reboot")}
              className="px-3.5 py-1.5 bg-[#1793d1] text-[#031018] font-bold border border-[#5cc4f5] hover:bg-[#38bdf8] cursor-pointer"
            >
              [ Reboot into Installed System ]
            </button>
            {onOpenFiles && (
              <button
                type="button"
                onClick={() => onOpenFiles(state.config.targetRoot)}
                className="px-3 py-1.5 bg-[#0d2234] text-cyan-200 border border-[#1793d1]/60 hover:bg-[#14334d] cursor-pointer"
              >
                [ Inspect {state.config.targetRoot} in Thunar ]
              </button>
            )}
            <button
              type="button"
              onClick={() => setShowFullLogs((v) => !v)}
              className="px-3 py-1.5 bg-[#0d151d] text-slate-200 border border-slate-700 hover:border-slate-500 cursor-pointer"
            >
              {showFullLogs ? "[ Hide Logs ]" : "[ View Installation Logs ]"}
            </button>
            {onClose && (
              <button
                type="button"
                onClick={onClose}
                className="px-3 py-1.5 bg-[#0d151d] text-slate-200 border border-slate-700 hover:border-slate-500 cursor-pointer"
              >
                [ Return to ArchOS Session ]
              </button>
            )}
            <button
              type="button"
              onClick={() => {
                setConfirmed(false);
                onAction("reset");
              }}
              className="px-3 py-1.5 bg-[#060a0e] text-slate-400 border border-slate-800 hover:text-slate-200 cursor-pointer"
            >
              [ New Config ]
            </button>
          </div>

          {showFullLogs && (
            <div className="border border-slate-800 bg-[#05080b] p-2.5 max-h-56 overflow-y-auto text-[11px] text-slate-300 space-y-0.5">
              {state.logs.map((ln, i) => (
                <div key={i} className="whitespace-pre-wrap break-all">{ln}</div>
              ))}
            </div>
          )}
        </div>
      ) : (
        /* Live Installation Dashboard (partitioning | downloading | installing | configuring | hooks | failed | cancelled) */
        <div className="flex-1 flex flex-col min-h-0 p-3 space-y-2.5 overflow-hidden">
          {/* Phase Stepper */}
          <div className="flex flex-wrap items-center gap-1.5 text-[10px] shrink-0">
            {PHASES.map((ph) => {
              const active = state.phase === ph;
              const curIdx = PHASES.indexOf(state.phase as (typeof PHASES)[number]);
              const done = curIdx >= 0 && PHASES.indexOf(ph) < curIdx;
              return (
                <span
                  key={ph}
                  className={`px-2 py-0.5 border uppercase ${
                    active
                      ? "bg-[#1793d1] text-[#031018] border-[#5cc4f5] font-bold"
                      : done
                        ? "bg-emerald-950/60 text-emerald-300 border-emerald-700/60"
                        : "bg-[#060a0e] text-slate-500 border-slate-800"
                  }`}
                >
                  {done ? "+" : active ? ">" : " "} {ph}
                </span>
              );
            })}
            {state.phase === "failed" && (
              <span className="px-2 py-0.5 border border-rose-500 bg-rose-950 text-rose-300 font-bold uppercase">! FAILED</span>
            )}
            {state.phase === "cancelled" && (
              <span className="px-2 py-0.5 border border-amber-500 bg-amber-950 text-amber-300 font-bold uppercase">! CANCELLED</span>
            )}
          </div>

          {/* Progress Bars Card */}
          <div className="border border-slate-800 bg-[#060a0e] p-2.5 space-y-1.5 text-[11px] shrink-0">
            <div className="flex items-center justify-between gap-2">
              <span className="text-[#7fb8db] font-bold w-24 shrink-0">OVERALL</span>
              <span className="text-emerald-400 tracking-tight hidden sm:inline">{asciiBar(state.progress.overallPct, 32)}</span>
              <div className="flex-1 h-2 bg-slate-900 border border-slate-800 overflow-hidden sm:hidden">
                <div className="h-full bg-emerald-500" style={{ width: `${state.progress.overallPct}%` }} />
              </div>
              <span className="text-white font-bold w-14 text-right">{state.progress.overallPct.toFixed(1)}%</span>
            </div>
            <div className="flex items-center justify-between gap-2">
              <span className="text-sky-300 w-24 shrink-0">DOWNLOAD</span>
              <span className="text-sky-400 tracking-tight hidden sm:inline">{asciiBar(state.progress.downloadPct, 32)}</span>
              <div className="flex-1 h-2 bg-slate-900 border border-slate-800 overflow-hidden sm:hidden">
                <div className="h-full bg-sky-500" style={{ width: `${state.progress.downloadPct}%` }} />
              </div>
              <span className="text-sky-200 w-14 text-right">{state.progress.downloadPct.toFixed(1)}%</span>
            </div>
            <div className="flex items-center justify-between gap-2">
              <span className="text-amber-300 w-24 shrink-0">INSTALL</span>
              <span className="text-amber-400 tracking-tight hidden sm:inline">{asciiBar(state.progress.installPct, 32)}</span>
              <div className="flex-1 h-2 bg-slate-900 border border-slate-800 overflow-hidden sm:hidden">
                <div className="h-full bg-amber-500" style={{ width: `${state.progress.installPct}%` }} />
              </div>
              <span className="text-amber-200 w-14 text-right">{state.progress.installPct.toFixed(1)}%</span>
            </div>

            <div className="grid grid-cols-2 sm:grid-cols-4 gap-2 pt-1.5 border-t border-slate-800 text-[10px]">
              <div><span className="text-slate-400">Completed:</span> <span className="text-emerald-300 font-bold">{state.progress.completedPackages}/{state.progress.totalPackages}</span></div>
              <div><span className="text-slate-400">Remaining:</span> <span className="text-slate-200">{state.progress.remainingPackages}</span></div>
              <div><span className="text-slate-400">Elapsed:</span> <span className="text-slate-200">{state.progress.elapsedFormatted}</span></div>
              <div><span className="text-slate-400">Total ETA:</span> <span className="text-amber-300 font-bold">{state.progress.etaFormatted}</span></div>
            </div>
          </div>

          {/* Current Package Detail (Download or Install style matching pacman) */}
          {state.phase === "downloading" && state.progress.currentPackage && (
            <div className="border border-[#1793d1]/50 bg-[#0b1926] p-2.5 text-[11px] space-y-1 shrink-0">
              <div className="text-[#38bdf8] font-bold">:: Retrieving packages...</div>
              <div className="text-white font-bold">
                {state.progress.currentPackage.name}-{state.progress.currentPackage.version}-{state.config.arch}.pkg.tar.zst
              </div>
              <div className="flex flex-wrap gap-x-4 gap-y-0.5 text-[11px]">
                <span>Downloaded: <span className="text-sky-300">{formatKib(state.progress.currentPackage.downloadedKb)} / {state.progress.currentPackage.downloadSize}</span></span>
                <span>Speed: <span className="text-emerald-300">{state.progress.currentSpeedFormatted}</span></span>
                <span>ETA: <span className="text-amber-300">{state.progress.currentPackageEta}</span></span>
              </div>
              <div className="text-sky-400 text-[10px]">
                {asciiBar(state.progress.currentPackage.downloadPct, 36)} {state.progress.currentPackage.downloadPct.toFixed(1)}%
              </div>
            </div>
          )}

          {state.phase === "installing" && state.progress.currentPackage && (
            <div className="border border-amber-500/40 bg-[#1a160b] p-2.5 text-[11px] space-y-1 shrink-0">
              <div className="text-amber-300 font-bold">:: Installing packages...</div>
              <div className="text-white font-bold">
                [{state.progress.completedPackages + 1}/{state.progress.totalPackages}] Installing {state.progress.currentPackage.name} ({state.progress.currentPackage.version})
              </div>
              <div className="text-amber-400 text-[10px]">
                {asciiBar(state.progress.currentPackage.installPct, 36)} {state.progress.currentPackage.installPct.toFixed(1)}%
              </div>
            </div>
          )}

          {state.phase === "failed" && (
            <div className="border border-rose-500 bg-rose-950/50 p-2.5 text-[11px] text-rose-200 space-y-1 shrink-0">
              <div className="font-bold text-rose-300">error: {state.errorMessage || "Installation failed."}</div>
              <div className="text-[10px]">Press [Retry Failed Download] to switch mirror and resume, or [Cancel] to abort.</div>
            </div>
          )}

          {/* Live Terminal Output Log */}
          <div className="flex-1 min-h-0 border border-slate-800 bg-[#05080b] p-2 overflow-y-auto text-[11px] space-y-0.5 select-text">
            {state.logs.map((ln, idx) => (
              <div
                key={idx}
                className={`whitespace-pre-wrap break-all ${
                  ln.includes("error:")
                    ? "text-rose-400"
                    : ln.includes("warning:")
                      ? "text-amber-300"
                      : ln.includes("::")
                        ? "text-[#38bdf8] font-bold"
                        : "text-slate-300"
                }`}
              >
                {ln}
              </div>
            ))}
            <div ref={logEndRef} />
          </div>

          {/* Action Controls */}
          <div className="flex flex-wrap items-center justify-between gap-2 pt-1 shrink-0">
            <div className="flex flex-wrap gap-2">
              {state.phase === "downloading" && (
                <button
                  type="button"
                  onClick={() => onAction("injectFailure")}
                  className="px-2.5 py-1 border border-amber-600/70 text-amber-300 hover:bg-amber-950/60 cursor-pointer text-[11px]"
                >
                  [ Simulate Download Error ]
                </button>
              )}
              {state.phase === "failed" && state.failedPackage && (
                <button
                  type="button"
                  onClick={() => onAction("retry")}
                  className="px-3 py-1 border border-emerald-400 bg-emerald-600 text-black font-bold hover:bg-emerald-500 cursor-pointer"
                >
                  [ Retry Failed Download (r) ]
                </button>
              )}
              {(state.phase === "cancelled" || state.phase === "failed") && (
                <button
                  type="button"
                  onClick={() => onAction("reset")}
                  className="px-3 py-1 border border-[#1793d1] text-[#38bdf8] hover:bg-[#0f2940] cursor-pointer"
                >
                  [ Back to Wizard ]
                </button>
              )}
            </div>
            {(state.running || state.phase === "failed") && (
              <button
                type="button"
                onClick={() => onAction("cancel")}
                className="px-3 py-1 border border-rose-500/80 text-rose-300 hover:bg-rose-950 cursor-pointer"
              >
                [ Cancel Installation (Ctrl+C) ]
              </button>
            )}
          </div>
        </div>
      )}
    </div>
  );
};
