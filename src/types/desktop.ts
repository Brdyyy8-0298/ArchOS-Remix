export interface ShellyPkgSummary {
  name: string;
  version: string;
  installedVersion: string | null;
  description: string;
  repo: string;
  category: string;
  icon: string;
  installed: boolean;
  hasUpdate: boolean;
  installReason: string | null;
  installedSize: string;
  installedSizeKb: number;
  downloadSize: string;
  downloadSizeKb: number;
  commands: string[];
}

export interface ShellyPkgDetail extends ShellyPkgSummary {
  maintainer: string;
  license: string;
  url: string;
  arch: string;
  depends: string[];
  optdepends: string[];
  conflicts: string[];
  provides: string[];
  groups: string[];
  requiredBy: string[];
  installDate: string | null;
  filesCount: number;
}

export interface ShellyPendingPkg {
  name: string;
  version: string;
  reason: string;
  downloadSize: string;
}

export interface ShellyPendingAction {
  kind: "install" | "remove" | "upgrade_all";
  target: string;
  packages: ShellyPendingPkg[];
  totalDownload: string;
  totalInstalled: string;
  netSize: string;
}

export interface ShellyState {
  view: "home" | "category" | "search" | "installed" | "updates" | "details";
  selectedCategory: string;
  searchQuery: string;
  selectedPackage: string | null;
  detail: ShellyPkgDetail | null;
  categories: { name: string; count: number }[];
  featured: ShellyPkgSummary[];
  popular: ShellyPkgSummary[];
  recentlyUpdated: ShellyPkgSummary[];
  results: ShellyPkgSummary[];
  installedCount: number;
  updatesCount: number;
  totalPackagesCount: number;
  availableDisk: string;
  pendingAction: ShellyPendingAction | null;
  progress: { step: string; pct: number; target: string } | null;
  errorMessage: string | null;
  statusBanner: string | null;
}

export interface XfceWindowState {
  id: string;
  appId: string;
  title: string;
  icon: string;
  x: number;
  y: number;
  width: number;
  height: number;
  workspace: number;
  minimized: boolean;
  maximized: boolean;
  shaded: boolean;
  snap: "none" | "left" | "right" | "top";
  zIndex: number;
  focused: boolean;
  // eslint-disable-next-line @typescript-eslint/no-explicit-any
  data: Record<string, any>;
}

export interface XfceDesktopIcon {
  id: string;
  name: string;
  path: string;
  kind: "home" | "filesystem" | "trash" | "folder" | "file" | "installer";
}

export interface ArchInstallerPackageTask {
  name: string;
  version: string;
  repo: string;
  description: string;
  downloadKb: number;
  downloadSize: string;
  installedKb: number;
  installedSize: string;
  depends: string[];
  reason: string;
  status: string;
  downloadedKb: number;
  downloadPct: number;
  installPct: number;
  downloadDurationSec: number;
  installDurationSec: number;
  retries: number;
  error: string;
  alreadyInDb: boolean;
}

export interface ArchInstallerState {
  phase: "idle" | "partitioning" | "downloading" | "installing" | "configuring" | "hooks" | "completed" | "cancelled" | "failed";
  running: boolean;
  config: {
    hostname: string;
    username: string;
    userPassword: string;
    rootPassword: string;
    userPasswordSet?: boolean;
    rootPasswordSet?: boolean;
    timezone: string;
    locale: string;
    keymap: string;
    arch: string;
    bootMode: "uefi" | "bios";
    bootloader: string;
    kernel: string;
    enableOsProber: boolean;
    kernelParams: string;
    filesystem: string;
    swapMode: string;
    swapSizeGb: number;
    rootSizeGb: number;
    separateHome: boolean;
    homeSizeGb: number;
    diskDevice: string;
    targetRoot: string;
    desktop: string;
    selectedPackages: string[];
    downloadSpeedPreset: string;
    customDownloadKibS: number;
    installSpeedPreset: string;
    customInstallKibS: number;
    simulateFailures: boolean;
  };
  partitions: { device: string; mount: string; fs: string; size: string; flags: string }[];
  effectiveDownloadSpeed: string;
  effectiveInstallSpeed: string;
  plan: {
    packageCount: number;
    explicitCount: number;
    dependencyCount: number;
    additionalDependencies: string[];
    conflicts: string[];
    missing: string[];
    totalDownloadKb: number;
    totalDownloadSize: string;
    totalInstalledKb: number;
    totalInstalledSize: string;
    estDownloadSec: number;
    estInstallSec: number;
    estTotalSec: number;
    estTotalFormatted: string;
    packages: ArchInstallerPackageTask[];
  };
  progress: {
    overallPct: number;
    downloadPct: number;
    installPct: number;
    totalPackages: number;
    downloadedPackages: number;
    completedPackages: number;
    remainingPackages: number;
    totalDownloadKb: number;
    downloadedKb: number;
    totalDownloadSize: string;
    downloadedSize: string;
    totalInstalledKb: number;
    installedKb: number;
    totalInstalledSize: string;
    currentSpeedKibS: number;
    currentSpeedFormatted: string;
    currentPackage: ArchInstallerPackageTask | null;
    currentPackageEta: string;
    etaSec: number;
    etaFormatted: string;
    elapsedSec: number;
    elapsedFormatted: string;
    substepLabel: string;
  };
  tasks: ArchInstallerPackageTask[];
  logs: string[];
  errorMessage: string;
  failedPackage: string;
  generatedFiles: string[];
  installedDbCount: number;
  rebootedProfile: {
    hostname: string;
    username: string;
    desktop: string;
    desktopName: string;
    kernel: string;
    filesystem: string;
    bootloader: string;
    bootMode: string;
    packageCount: number;
    targetRoot: string;
  } | null;
  options: {
    timezones: string[];
    locales: string[];
    keymaps: string[];
    architectures: string[];
    bootloaders: { id: string; name: string; modes: string[]; desc: string }[];
    kernels: { id: string; name: string; desc: string }[];
    filesystems: { id: string; name: string; desc: string; tool: string }[];
    swapModes: { id: string; name: string; desc: string }[];
    desktops: { id: string; name: string; desc: string; dm: string }[];
    downloadSpeedPresets: { id: string; label: string; kib_s: number }[];
    customSpeedSamples: { label: string; kib_s: number }[];
    installSpeedPresets: { id: string; label: string; kib_s: number }[];
    categories: {
      id: string;
      name: string;
      selectedCount: number;
      packages: {
        name: string;
        version: string;
        description: string;
        repo: string;
        downloadKb: number;
        downloadSize: string;
        installedKb: number;
        installedSize: string;
        estDuration: string;
        depends: string[];
        conflicts: string[];
        selected: boolean;
        installed: boolean;
      }[];
    }[];
  };
}

export interface XfceAppEntry {
  id: string;
  name: string;
  genericName: string;
  comment: string;
  exec: string;
  bin: string;
  icon: string;
  category: string;
  terminal: boolean;
}

export interface XfceConfigSnapshot {
  panel: {
    position: "top" | "bottom" | "left" | "right";
    orientation: "horizontal" | "vertical";
    size: number;
    autohide: "never" | "intelligently" | "always";
    enterOpacity: number;
    leaveOpacity: number;
    plugins: string[];
    launchers: string[];
    systrayIconSize?: number;
    systrayShowFrame?: boolean;
  };
  xfwm4: {
    theme: string;
    workspaceCount: number;
    workspaceNames: string[];
    snapToBorder: boolean;
    snapToWindows: boolean;
    clickToFocus: boolean;
    titleAlignment: "center" | "left";
    buttonLayout: string;
  };
  appearance: {
    gtkTheme: string;
    iconTheme: string;
    folderColor?: string;
    fontName: string;
    darkMode: boolean;
  };
  desktop: {
    wallpaper: string;
    wallpaperStyle: "stretched" | "scaled" | "centered" | "tiled";
    showHome: boolean;
    showFilesystem: boolean;
    showTrash: boolean;
    showDesktopFiles: boolean;
    iconSize: number;
    wallpapers: { id: string; name: string; path: string }[];
  };
  session: {
    saveOnExit: boolean;
    promptOnLogout: boolean;
    splashEngine: string;
  };
  power: {
    displayBlankMin: number;
    sleepMin: number;
    lidAction: string;
    profile: string;
    showTrayIcon: boolean;
    batteryPct: number;
    onAc: boolean;
  };
  shortcuts: Record<string, string>;
  thunar: {
    viewMode: string;
    showHidden: boolean;
    showSidebar: boolean;
    shortcutsIconSize?: string;
  };
}

export interface XfceGuiState {
  mode: "xfce";
  user: string;
  hostname: string;
  xfconf: XfceConfigSnapshot;
  wallpaperSvg: string;
  wm: {
    activeWorkspace: number;
    workspaceCount: number;
    focusedId: string | null;
    windows: XfceWindowState[];
  };
  desktopIcons: XfceDesktopIcon[];
  applications: XfceAppEntry[];
  notifications: { id: string; title: string; body: string; time: string }[];
  logoutPrompt: boolean;
  shelly: ShellyState;
  installer: ArchInstallerState;
}

export type ArchGuiState =
  | { mode: "none" }
  | { mode: "shelly"; shelly: ShellyState }
  | { mode: "archinstall"; installer: ArchInstallerState }
  | XfceGuiState;

export type GuiEventSender = (type: string, payload?: Record<string, unknown>) => void;
