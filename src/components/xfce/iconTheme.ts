export const PAPIRUS_FOLDER_HEX: Record<string, { main: string; fill: string; label: string }> = {
  blue: { main: "#5294e2", fill: "#5294e233", label: "Blue" },
  teal: { main: "#16a085", fill: "#16a08533", label: "Teal" },
  nordic: { main: "#81a1c1", fill: "#81a1c133", label: "Nordic" },
  carmine: { main: "#a30002", fill: "#a3000233", label: "Carmine" },
  yaru: { main: "#973552", fill: "#97355233", label: "Yaru" },
  orange: { main: "#ee923a", fill: "#ee923a33", label: "Orange" },
  green: { main: "#87b158", fill: "#87b15833", label: "Green" },
  violet: { main: "#7e57c2", fill: "#7e57c233", label: "Violet" },
  cyan: { main: "#00bcd4", fill: "#00bcd433", label: "Cyan" },
  red: { main: "#e25252", fill: "#e2525233", label: "Red" },
  grey: { main: "#8e8e8e", fill: "#8e8e8e33", label: "Grey" },
  adwaita: { main: "#93c0ea", fill: "#93c0ea33", label: "Adwaita" },
};

export interface IconThemePalette {
  isPapirus: boolean;
  variant: "Papirus" | "Papirus-Dark" | "Papirus-Light" | "other";
  folderColor: string;
  folderFill: string;
  terminalColor: string;
  editorColor: string;
  storeColor: string;
  trayColor: string;
  trayAccent: string;
}

export function getIconThemePalette(iconTheme: string, folderColorName = "blue"): IconThemePalette {
  const lower = (iconTheme || "").toLowerCase();
  const isPapirus = lower.startsWith("papirus");
  if (!isPapirus) {
    return {
      isPapirus: false,
      variant: "other",
      folderColor: "#fbbf24",
      folderFill: "none",
      terminalColor: "#38bdf8",
      editorColor: "#34d399",
      storeColor: "#22d3ee",
      trayColor: "currentColor",
      trayAccent: "#34d399",
    };
  }

  const key = (folderColorName || "blue").toLowerCase();
  const fc = PAPIRUS_FOLDER_HEX[key] ?? PAPIRUS_FOLDER_HEX.blue;
  if (lower === "papirus-dark") {
    return {
      isPapirus: true,
      variant: "Papirus-Dark",
      folderColor: fc.main,
      folderFill: fc.fill,
      terminalColor: "#63b3ed",
      editorColor: "#4fd1c5",
      storeColor: "#48bb78",
      trayColor: "#dfdfdf",
      trayAccent: "#5294e2",
    };
  }
  if (lower === "papirus-light") {
    return {
      isPapirus: true,
      variant: "Papirus-Light",
      folderColor: fc.main,
      folderFill: fc.fill,
      terminalColor: "#2b6cb0",
      editorColor: "#2f855a",
      storeColor: "#0077b6",
      trayColor: "#444444",
      trayAccent: "#2b6cb0",
    };
  }
  return {
    isPapirus: true,
    variant: "Papirus",
    folderColor: fc.main,
    folderFill: fc.fill,
    terminalColor: "#4f9cf9",
    editorColor: "#43c59e",
    storeColor: "#38b2ac",
    trayColor: "#e2e8f0",
    trayAccent: "#43c59e",
  };
}
