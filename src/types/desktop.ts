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
  kind: "home" | "filesystem" | "trash" | "folder" | "file";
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
}

export type ArchGuiState =
  | { mode: "none" }
  | { mode: "shelly"; shelly: ShellyState }
  | XfceGuiState;

export type GuiEventSender = (type: string, payload?: Record<string, unknown>) => void;
