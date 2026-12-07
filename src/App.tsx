import React, { useCallback, useEffect, useLayoutEffect, useRef, useState } from "react";
import { ArrowDown, RotateCcw, BookOpen, X, Terminal as TerminalIcon, Monitor, Smartphone } from "lucide-react";
import { ShellyStore } from "./components/shelly/ShellyStore";
import { ArchInstallerTui } from "./components/installer/ArchInstallerTui";
import { XfceDesktop } from "./components/xfce/XfceDesktop";
import type { UiLayoutMode } from "./components/xfce/DesktopAppsExtra";
import { useViewport } from "./hooks/useViewport";
import { useTerminalInputBridge } from "./hooks/useTerminalInputBridge";
import type { ArchGuiState, GuiEventSender } from "./types/desktop";

interface CellStyle {
  fg: string | null;
  bg: string | null;
  bold: boolean;
  dim: boolean;
  reverse: boolean;
}

interface TermCell {
  ch: string;
  fg: string | null;
  bg: string | null;
  bold: boolean;
  dim: boolean;
  reverse: boolean;
}

const ANSI_COLORS: Record<number, string> = {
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

const ANSI_BG: Record<number, string> = {
  40: "#0f172a",
  41: "#dc2626",
  42: "#16a34a",
  43: "#ca8a04",
  44: "#2563eb",
  45: "#c026d3",
  46: "#0891b2",
  47: "#e2e8f0",
  100: "#334155",
};

class AnsiTerminalEmulator {
  cols: number;
  rows: number;
  scrollback: TermCell[][] = [];
  screen: TermCell[][] = [];
  altScreen: TermCell[][] | null = null;
  savedCursor: { r: number; c: number } | null = null;
  cursorR = 0;
  cursorC = 0;
  cursorVisible = true;
  style: CellStyle = { fg: null, bg: null, bold: false, dim: false, reverse: false };
  private escBuf = "";
  private inEsc = false;

  constructor(cols = 100, rows = 30) {
    this.cols = cols;
    this.rows = rows;
    this.screen = this.makeBlankGrid(rows, cols);
  }

  private makeBlankCell(): TermCell {
    return { ch: " ", fg: null, bg: null, bold: false, dim: false, reverse: false };
  }

  private makeBlankRow(cols: number): TermCell[] {
    return Array.from({ length: cols }, () => this.makeBlankCell());
  }

  private makeBlankGrid(rows: number, cols: number): TermCell[][] {
    return Array.from({ length: rows }, () => this.makeBlankRow(cols));
  }

  private pushScrollback(row: TermCell[]) {
    this.scrollback.push(row);
    if (this.scrollback.length > 2000) {
      this.scrollback.shift();
    }
  }

  resize(cols: number, rows: number) {
    if (cols === this.cols && rows === this.rows) return;
    if (!this.altScreen && rows < this.rows && this.cursorR >= rows) {
      const overflow = this.cursorR - rows + 1;
      for (let i = 0; i < overflow; i++) {
        const shifted = this.screen.shift();
        if (shifted) this.pushScrollback(shifted);
      }
      this.cursorR -= overflow;
    }

    this.cols = cols;
    this.rows = rows;
    const next = this.makeBlankGrid(rows, cols);
    for (let r = 0; r < Math.min(rows, this.screen.length); r++) {
      for (let c = 0; c < Math.min(cols, this.screen[r].length); c++) {
        next[r][c] = this.screen[r][c];
      }
    }
    this.screen = next;
    if (this.altScreen) {
      const nextAlt = this.makeBlankGrid(rows, cols);
      for (let r = 0; r < Math.min(rows, this.altScreen.length); r++) {
        for (let c = 0; c < Math.min(cols, this.altScreen[r].length); c++) {
          nextAlt[r][c] = this.altScreen[r][c];
        }
      }
      this.altScreen = nextAlt;
    }
    this.cursorR = Math.max(0, Math.min(this.cursorR, rows - 1));
    this.cursorC = Math.max(0, Math.min(this.cursorC, cols - 1));
  }

  write(text: string) {
    for (let i = 0; i < text.length; i++) {
      const ch = text[i];
      if (this.inEsc) {
        this.escBuf += ch;
        if (this.escBuf.length === 1 && ch !== "[" && ch !== "]" && ch !== "(") {
          this.inEsc = false;
          this.escBuf = "";
          continue;
        }
        if (this.escBuf.startsWith("[")) {
          const code = ch.charCodeAt(0);
          if ((code >= 64 && code <= 126) && this.escBuf.length > 1) {
            this.handleCsi(this.escBuf.slice(1, -1), ch);
            this.inEsc = false;
            this.escBuf = "";
          }
        } else if (this.escBuf.startsWith("]")) {
          if (ch === "\x07" || this.escBuf.endsWith("\x1b\\")) {
            this.inEsc = false;
            this.escBuf = "";
          }
        } else if (this.escBuf.length >= 2) {
          this.inEsc = false;
          this.escBuf = "";
        }
        continue;
      }

      if (ch === "\x1b") {
        this.inEsc = true;
        this.escBuf = "";
        continue;
      }
      if (ch === "\r") {
        this.cursorC = 0;
        continue;
      }
      if (ch === "\n") {
        this.newline();
        continue;
      }
      if (ch === "\b") {
        if (this.cursorC > 0) this.cursorC--;
        continue;
      }
      if (ch === "\t") {
        const nextStop = Math.min(this.cols - 1, ((Math.floor(this.cursorC / 8) + 1) * 8));
        this.cursorC = nextStop;
        continue;
      }
      if (ch.charCodeAt(0) < 32 || ch === "\x7f") {
        continue;
      }

      if (this.cursorC >= this.cols) {
        this.cursorC = 0;
        this.newline();
      }
      this.screen[this.cursorR][this.cursorC] = {
        ch,
        fg: this.style.fg,
        bg: this.style.bg,
        bold: this.style.bold,
        dim: this.style.dim,
        reverse: this.style.reverse,
      };
      this.cursorC++;
    }
  }

  private newline() {
    if (this.cursorR < this.rows - 1) {
      this.cursorR++;
    } else {
      const removed = this.screen.shift();
      if (removed && !this.altScreen) {
        this.pushScrollback(removed);
      }
      this.screen.push(this.makeBlankRow(this.cols));
    }
  }

  private handleCsi(params: string, cmd: string) {
    if (params.startsWith("?")) {
      const code = params.slice(1);
      if (code === "1049") {
        if (cmd === "h" && !this.altScreen) {
          this.altScreen = this.screen;
          this.savedCursor = { r: this.cursorR, c: this.cursorC };
          this.screen = this.makeBlankGrid(this.rows, this.cols);
          this.cursorR = 0;
          this.cursorC = 0;
        } else if (cmd === "l" && this.altScreen) {
          this.screen = this.altScreen;
          this.altScreen = null;
          if (this.savedCursor) {
            this.cursorR = Math.min(this.rows - 1, this.savedCursor.r);
            this.cursorC = Math.min(this.cols - 1, this.savedCursor.c);
            this.savedCursor = null;
          }
        }
      } else if (code === "25") {
        if (cmd === "h") this.cursorVisible = true;
        else if (cmd === "l") this.cursorVisible = false;
      }
      return;
    }

    const nums = params ? params.split(";").map((x) => (x === "" ? 0 : parseInt(x, 10) || 0)) : [];
    const n1 = nums[0] || 0;

    switch (cmd) {
      case "m": {
        if (nums.length === 0) {
          this.style = { fg: null, bg: null, bold: false, dim: false, reverse: false };
          return;
        }
        for (let i = 0; i < nums.length; i++) {
          const p = nums[i];
          if (p === 0) this.style = { fg: null, bg: null, bold: false, dim: false, reverse: false };
          else if (p === 1) this.style.bold = true;
          else if (p === 2) this.style.dim = true;
          else if (p === 7) this.style.reverse = true;
          else if (p === 22) { this.style.bold = false; this.style.dim = false; }
          else if (p === 27) this.style.reverse = false;
          else if (p === 39) this.style.fg = null;
          else if (p === 49) this.style.bg = null;
          else if (ANSI_COLORS[p]) this.style.fg = ANSI_COLORS[p];
          else if (ANSI_BG[p]) this.style.bg = ANSI_BG[p];
          else if (p === 38 && nums[i + 1] === 2 && nums.length >= i + 5) {
            this.style.fg = `rgb(${nums[i + 2]},${nums[i + 3]},${nums[i + 4]})`;
            i += 4;
          } else if (p === 48 && nums[i + 1] === 2 && nums.length >= i + 5) {
            this.style.bg = `rgb(${nums[i + 2]},${nums[i + 3]},${nums[i + 4]})`;
            i += 4;
          }
        }
        break;
      }
      case "H":
      case "f": {
        const r = Math.max(1, nums[0] || 1) - 1;
        const c = Math.max(1, nums[1] || 1) - 1;
        this.cursorR = Math.min(this.rows - 1, r);
        this.cursorC = Math.min(this.cols - 1, c);
        break;
      }
      case "A":
        this.cursorR = Math.max(0, this.cursorR - (n1 || 1));
        break;
      case "B":
        this.cursorR = Math.min(this.rows - 1, this.cursorR + (n1 || 1));
        break;
      case "C":
        this.cursorC = Math.min(this.cols - 1, this.cursorC + (n1 || 1));
        break;
      case "D":
        this.cursorC = Math.max(0, this.cursorC - (n1 || 1));
        break;
      case "G":
        this.cursorC = Math.max(0, Math.min(this.cols - 1, (n1 || 1) - 1));
        break;
      case "J": {
        if (n1 === 2 || n1 === 3) {
          if (n1 === 2 && !this.altScreen) {
            let lastNonEmpty = -1;
            for (let r = this.screen.length - 1; r >= 0; r--) {
              if (this.screen[r].some((c) => c.ch !== " ")) {
                lastNonEmpty = r;
                break;
              }
            }
            for (let r = 0; r <= lastNonEmpty; r++) {
              this.pushScrollback(this.screen[r]);
            }
          }
          this.screen = this.makeBlankGrid(this.rows, this.cols);
          if (n1 === 3) this.scrollback = [];
        } else if (n1 === 0) {
          for (let c = this.cursorC; c < this.cols; c++) this.screen[this.cursorR][c] = this.makeBlankCell();
          for (let r = this.cursorR + 1; r < this.rows; r++) this.screen[r] = this.makeBlankRow(this.cols);
        }
        break;
      }
      case "K": {
        if (n1 === 2) {
          this.screen[this.cursorR] = this.makeBlankRow(this.cols);
        } else if (n1 === 1) {
          for (let c = 0; c <= this.cursorC; c++) this.screen[this.cursorR][c] = this.makeBlankCell();
        } else {
          for (let c = this.cursorC; c < this.cols; c++) this.screen[this.cursorR][c] = this.makeBlankCell();
        }
        break;
      }
    }
  }
}

const SAMPLE_SNIPPETS = [
  { label: "System overview", cmd: "fastfetch\n" },
  { label: "Install & launch XFCE4", cmd: "sudo pacman -S --noconfirm xfce4 xfce4-goodies xorg-server xorg-xinit && echo \"exec startxfce4\" > ~/.xinitrc && startx\n" },
  { label: "Install & launch Shelly", cmd: "sudo pacman -S --noconfirm shelly && shelly\n" },
  { label: "Search packages", cmd: "pacman -Ss neovim\n" },
  { label: "Install neovim", cmd: "sudo pacman -S --noconfirm neovim\n" },
  { label: "Check services", cmd: "systemctl list-units\n" },
  { label: "Inspect /proc/cpuinfo", cmd: "head -n 8 /proc/cpuinfo\n" },
  { label: "Interactive htop", cmd: "htop\n" },
];

function renderRowSpans(row: TermCell[], cursorCol: number | null) {
  const spans: React.ReactNode[] = [];
  let i = 0;
  while (i < row.length) {
    const cell = row[i];
    const isCursor = cursorCol === i;
    if (isCursor) {
      const fg = cell.bg || "#0b0f17";
      const bg = cell.fg || "#38bdf8";
      spans.push(
        <span key={i} style={{ color: fg, backgroundColor: bg }} className={cell.bold ? "font-bold" : ""}>
          {cell.ch}
        </span>
      );
      i++;
      continue;
    }

    let j = i + 1;
    while (
      j < row.length &&
      j !== cursorCol &&
      row[j].fg === cell.fg &&
      row[j].bg === cell.bg &&
      row[j].bold === cell.bold &&
      row[j].dim === cell.dim &&
      row[j].reverse === cell.reverse
    ) {
      j++;
    }

    const text = row
      .slice(i, j)
      .map((c) => c.ch)
      .join("");
    const fg = cell.reverse ? cell.bg || "#0b0f17" : cell.fg || undefined;
    const bg = cell.reverse ? cell.fg || "#e2e8f0" : cell.bg || undefined;

    spans.push(
      <span
        key={i}
        style={{
          color: fg,
          backgroundColor: bg,
          opacity: cell.dim ? 0.6 : 1,
        }}
        className={cell.bold ? "font-bold" : undefined}
      >
        {text}
      </span>
    );
    i = j;
  }
  return spans;
}

export default function App() {
  const sizeRef = useRef<{ cols: number; rows: number }>({ cols: 104, rows: 30 });
  const emuRef = useRef<AnsiTerminalEmulator>(new AnsiTerminalEmulator(104, 30));
  const [renderTick, setRenderTick] = useState(0);
  const [sessionId, setSessionId] = useState<string | null>(null);
  const [exited, setExited] = useState(false);
  const [showGuide, setShowGuide] = useState(false);
  const [isScrolledUp, setIsScrolledUp] = useState(false);
  const [guiState, setGuiState] = useState<ArchGuiState>({ mode: "none" });

  const viewport = useViewport();
  const [ctrlArmed, setCtrlArmed] = useState(false);
  const [cliModeOverride, setCliModeOverride] = useState<UiLayoutMode | null>(null);
  const [shellyModeOverride, setShellyModeOverride] = useState<UiLayoutMode | null>(null);

  const termBoxRef = useRef<HTMLDivElement>(null);
  const mobileInputRef = useRef<HTMLTextAreaElement>(null);
  const scrollRef = useRef<HTMLDivElement>(null);
  const measureRef = useRef<HTMLSpanElement>(null);
  const eventSourceRef = useRef<EventSource | null>(null);
  const sessionIdRef = useRef<string | null>(null);
  const autoScrollRef = useRef(true);
  const programmaticScrollRef = useRef(false);
  const guiSeqRef = useRef(0);
  const guiQueueRef = useRef<Promise<void>>(Promise.resolve());

  const focusCliTerminal = useCallback(() => {
    mobileInputRef.current?.focus({ preventScroll: true });
  }, []);

  const scrollToBottom = useCallback((behavior: ScrollBehavior = "auto") => {
    const el = scrollRef.current;
    autoScrollRef.current = true;
    setIsScrolledUp(false);
    if (!el) return;
    programmaticScrollRef.current = true;
    if (behavior === "smooth") {
      el.scrollTo({ top: el.scrollHeight, behavior: "smooth" });
      window.setTimeout(() => {
        programmaticScrollRef.current = false;
      }, 250);
    } else {
      el.scrollTop = el.scrollHeight;
      requestAnimationFrame(() => {
        programmaticScrollRef.current = false;
      });
    }
  }, []);

  const sendInput = useCallback(
    async (data: string) => {
      const id = sessionIdRef.current;
      if (!id) return;
      if (!emuRef.current.altScreen) {
        scrollToBottom("auto");
      }
      await fetch("/api/terminal/input", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ sessionId: id, data }),
      }).catch(() => {});
    },
    [scrollToBottom]
  );

  const applyGuiState = useCallback((nextState: ArchGuiState, seq?: number) => {
    if (typeof seq === "number") {
      if (seq <= guiSeqRef.current) return;
      guiSeqRef.current = seq;
    }
    setGuiState(nextState);
    if (nextState.mode === "none" && !viewport.isTouch && !viewport.isMobile) {
      requestAnimationFrame(() => mobileInputRef.current?.focus({ preventScroll: true }));
    }
  }, [viewport.isMobile, viewport.isTouch]);

  const sendGuiEvent = useCallback<GuiEventSender>(
    (type, payload = {}) => {
      const id = sessionIdRef.current;
      if (!id) return;
      guiQueueRef.current = guiQueueRef.current
        .catch(() => {})
        .then(async () => {
          const curId = sessionIdRef.current;
          if (!curId) return;
          const res = await fetch("/api/terminal/gui", {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({ sessionId: curId, event: { type, payload } }),
          });
          if (!res.ok) return;
          const json = await res.json();
          if (json?.state) {
            applyGuiState(
              json.state as ArchGuiState,
              typeof json.seq === "number" ? json.seq : undefined
            );
          }
        })
        .catch(() => {});
    },
    [applyGuiState]
  );

  const measureAndComputeGrid = useCallback(() => {
    const el = scrollRef.current;
    const probe = measureRef.current;
    if (!el || !probe) return sizeRef.current;
    const rect = probe.getBoundingClientRect();
    const charW = rect.width > 0 ? rect.width / 10 : 7.8;
    const lineH = rect.height > 0 ? rect.height : 17.55;
    const innerW = Math.max(200, el.clientWidth - (viewport.isMobile ? 20 : 32));
    const innerH = Math.max(120, el.clientHeight - (viewport.isMobile ? 20 : 32));
    const cols = Math.max(40, Math.min(220, Math.floor(innerW / charW)));
    const rows = Math.max(12, Math.min(80, Math.floor(innerH / lineH)));
    return { cols, rows };
  }, [viewport.isMobile]);

  const startSession = useCallback(async () => {
    if (eventSourceRef.current) {
      eventSourceRef.current.close();
      eventSourceRef.current = null;
    }
    if (sessionIdRef.current) {
      fetch(`/api/terminal/session?id=${encodeURIComponent(sessionIdRef.current)}`, { method: "DELETE" }).catch(() => {});
    }

    const { cols, rows } = measureAndComputeGrid();
    sizeRef.current = { cols, rows };
    emuRef.current = new AnsiTerminalEmulator(cols, rows);
    autoScrollRef.current = true;
    guiSeqRef.current = 0;
    guiQueueRef.current = Promise.resolve();
    setIsScrolledUp(false);
    setExited(false);
    setGuiState({ mode: "none" });
    setRenderTick((t) => t + 1);

    const res = await fetch("/api/terminal/session", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ cols, rows }),
    });
    const json = await res.json();
    const newId = json.sessionId as string;
    sessionIdRef.current = newId;
    setSessionId(newId);

    const es = new EventSource(`/api/terminal/stream?id=${encodeURIComponent(newId)}`);
    eventSourceRef.current = es;
    es.onmessage = (evt) => {
      try {
        const msg = JSON.parse(evt.data);
        if (msg.type === "data") {
          const bin = atob(msg.data);
          const bytes = new Uint8Array(bin.length);
          for (let i = 0; i < bin.length; i++) bytes[i] = bin.charCodeAt(i);
          const decoded = new TextDecoder().decode(bytes);
          emuRef.current.write(decoded);
          setRenderTick((t) => t + 1);
        } else if (msg.type === "gui_state") {
          const nextState = (msg.state || { mode: "none" }) as ArchGuiState;
          applyGuiState(nextState, typeof msg.seq === "number" ? msg.seq : undefined);
        } else if (msg.type === "exit") {
          applyGuiState({ mode: "none" });
          setExited(true);
        }
      } catch {
        // ignore malformed chunk
      }
    };
  }, [applyGuiState, measureAndComputeGrid]);

  useEffect(() => {
    startSession();
    return () => {
      eventSourceRef.current?.close();
    };
  }, [startSession]);

  useEffect(() => {
    const el = scrollRef.current;
    if (!el) return;
    let timer: number | undefined;

    const applyResize = () => {
      const next = measureAndComputeGrid();
      if (next.cols === sizeRef.current.cols && next.rows === sizeRef.current.rows) return;
      sizeRef.current = next;
      emuRef.current.resize(next.cols, next.rows);
      setRenderTick((t) => t + 1);
      const id = sessionIdRef.current;
      if (id) {
        window.clearTimeout(timer);
        timer = window.setTimeout(() => {
          fetch("/api/terminal/resize", {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({ sessionId: id, cols: next.cols, rows: next.rows }),
          }).catch(() => {});
        }, 80);
      }
    };

    const observer = new ResizeObserver(applyResize);
    observer.observe(el);
    let cancelled = false;
    document.fonts?.ready.then(() => {
      if (!cancelled) applyResize();
    });
    return () => {
      cancelled = true;
      observer.disconnect();
      if (timer) window.clearTimeout(timer);
    };
  }, [measureAndComputeGrid]);

  useLayoutEffect(() => {
    const el = scrollRef.current;
    if (!el) return;
    if (emuRef.current.altScreen) {
      programmaticScrollRef.current = true;
      el.scrollTop = 0;
      setIsScrolledUp(false);
      requestAnimationFrame(() => {
        programmaticScrollRef.current = false;
      });
      return;
    }
    if (autoScrollRef.current) {
      programmaticScrollRef.current = true;
      el.scrollTop = el.scrollHeight;
      requestAnimationFrame(() => {
        programmaticScrollRef.current = false;
      });
    }
  }, [renderTick, exited, viewport.visualHeight]);

  const handleScroll = () => {
    if (programmaticScrollRef.current || emuRef.current.altScreen) return;
    const el = scrollRef.current;
    if (!el) return;
    const distFromBottom = el.scrollHeight - el.scrollTop - el.clientHeight;
    if (distFromBottom > 16) {
      autoScrollRef.current = false;
      setIsScrolledUp(true);
    } else if (distFromBottom <= 8) {
      autoScrollRef.current = true;
      setIsScrolledUp(false);
    }
  };

  useTerminalInputBridge(mobileInputRef, {
    enabled: Boolean(sessionId && !exited && guiState.mode === "none"),
    onText: (text) => {
      sendInput(text);
    },
    onPaste: (pasted) => {
      sendInput(pasted.replace(/\r?\n/g, "\r"));
    },
    onEnter: () => {
      sendInput("\r");
    },
    onBackspace: () => {
      sendInput("\x7f");
    },
    onDelete: () => {
      sendInput("\x1b[3~");
    },
    isCtrlArmed: () => ctrlArmed,
    onCtrlArmedChar: (ch) => {
      setCtrlArmed(false);
      const code = ch.toUpperCase().charCodeAt(0);
      if (code >= 65 && code <= 90) {
        sendInput(String.fromCharCode(code - 64));
        return true;
      }
      return false;
    },
    onSpecialKey: (e) => {
      if (e.ctrlKey && !e.altKey && e.key.length === 1) {
        const lower = e.key.toLowerCase();
        if (lower === "v" && !e.shiftKey) return false; // allow native paste
        if (lower === "c") {
          const sel = window.getSelection();
          if (sel && !sel.isCollapsed && sel.toString().length > 0) {
            navigator.clipboard?.writeText(sel.toString()).catch(() => {});
            return true;
          }
        }
        const code = e.key.toUpperCase().charCodeAt(0);
        if (code >= 65 && code <= 90) {
          sendInput(String.fromCharCode(code - 64));
          return true;
        }
      }

      const special: Record<string, string> = {
        Tab: "\t",
        Escape: "\x1b",
        ArrowUp: "\x1b[A",
        ArrowDown: "\x1b[B",
        ArrowRight: "\x1b[C",
        ArrowLeft: "\x1b[D",
        Home: "\x1b[H",
        End: "\x1b[F",
        PageUp: "\x1b[5~",
        PageDown: "\x1b[6~",
      };

      if (special[e.key]) {
        sendInput(special[e.key]);
        return true;
      }
      return false;
    },
  });

  const emu = emuRef.current;
  const rowsToRender = emu.altScreen ? emu.screen : [...emu.scrollback, ...emu.screen];
  const activeCursorRow = emu.altScreen ? emu.cursorR : emu.scrollback.length + emu.cursorR;

  if (guiState.mode === "xfce") {
    return <XfceDesktop state={guiState} sendEvent={sendGuiEvent} sessionId={sessionId} />;
  }

  if (guiState.mode === "shelly") {
    const effectiveShellyMode: UiLayoutMode = shellyModeOverride ?? (viewport.isMobile ? "mobile" : "desktop");
    return (
      <ShellyStore
        state={guiState.shelly}
        standalone
        uiMode={effectiveShellyMode}
        onToggleUiMode={() =>
          setShellyModeOverride((prev) => {
            const cur = prev ?? (viewport.isMobile ? "mobile" : "desktop");
            return cur === "mobile" ? "desktop" : "mobile";
          })
        }
        onAction={(action, payload) => sendGuiEvent("shelly.action", { action, ...(payload || {}) })}
        onCloseStandalone={() => sendGuiEvent("shelly.close")}
      />
    );
  }

  if (guiState.mode === "archinstall") {
    return (
      <ArchInstallerTui
        state={guiState.installer}
        standalone
        uiMode={viewport.isMobile ? "mobile" : "desktop"}
        onAction={(action, payload) => sendGuiEvent("installer.action", { action, ...(payload || {}) })}
        onClose={() => sendGuiEvent("installer.close")}
      />
    );
  }

  const effectiveCliMode: UiLayoutMode = cliModeOverride ?? (viewport.isMobile ? "mobile" : "desktop");
  const isCliMobile = effectiveCliMode === "mobile";
  const showMobileBar = cliModeOverride ? isCliMobile : viewport.isMobile || viewport.isTouch;
  const toggleCliMode = () => {
    setCliModeOverride((prev) => {
      const cur = prev ?? (viewport.isMobile ? "mobile" : "desktop");
      return cur === "mobile" ? "desktop" : "mobile";
    });
  };

  return (
    <div
      className="app-dvh w-full overflow-hidden flex flex-col bg-[#0b0f17] text-slate-200 safe-pt safe-pb"
      style={viewport.keyboardOpen ? { height: `${viewport.visualHeight}px` } : undefined}
    >
      <span
        ref={measureRef}
        aria-hidden="true"
        className="terminal-font text-[11px] sm:text-[12.5px] md:text-[13px] leading-[1.35] fixed -left-[9999px] top-0 invisible whitespace-pre pointer-events-none"
      >
        MMMMMMMMMM
      </span>

      <header className="flex items-center justify-between gap-2 sm:gap-6 px-3 sm:px-6 py-2.5 sm:py-3.5 border-b border-slate-800/90 bg-[#0f1521] shrink-0">
        <a href="/" className="flex items-center gap-2 text-sm sm:text-base font-semibold tracking-tight text-slate-100 whitespace-nowrap shrink-0">
          <TerminalIcon className="w-4 h-4 text-sky-400" />
          <span>ArchOS</span>
        </a>

        <nav className={`${isCliMobile ? "hidden" : "hidden md:flex"} items-center gap-6 text-sm font-medium text-slate-400`}>
          <button
            type="button"
            onClick={() => {
              sendInput("help\n");
              focusCliTerminal();
            }}
            className="hover:text-slate-100 transition-colors whitespace-nowrap shrink-0 cursor-pointer"
          >
            Help
          </button>
          <button
            type="button"
            onClick={() => {
              sendInput("fastfetch\n");
              focusCliTerminal();
            }}
            className="hover:text-slate-100 transition-colors whitespace-nowrap shrink-0 cursor-pointer"
          >
            Fastfetch
          </button>
          <button
            type="button"
            onClick={() => {
              sendInput("pacman -Q\n");
              focusCliTerminal();
            }}
            className="hover:text-slate-100 transition-colors whitespace-nowrap shrink-0 cursor-pointer"
          >
            Packages
          </button>
          <button
            type="button"
            onClick={() => setShowGuide((v) => !v)}
            className="inline-flex items-center gap-1.5 hover:text-slate-100 transition-colors whitespace-nowrap shrink-0 cursor-pointer"
          >
            <BookOpen className="w-3.5 h-3.5" />
            <span>Reference</span>
          </button>
        </nav>

        <div className="flex items-center gap-2 shrink-0">
          <button
            type="button"
            onClick={() => {
              toggleCliMode();
              focusCliTerminal();
            }}
            className="inline-flex items-center gap-1.5 px-2.5 py-1.5 text-xs font-medium text-slate-200 border border-slate-700 rounded-lg hover:bg-slate-800 transition-colors whitespace-nowrap shrink-0 cursor-pointer"
            title={isCliMobile ? "Switch terminal to Desktop layout" : "Switch terminal to Mobile layout"}
            aria-label={isCliMobile ? "Switch terminal to Desktop layout" : "Switch terminal to Mobile layout"}
          >
            {isCliMobile ? (
              <>
                <Monitor className="w-3.5 h-3.5 text-sky-400" />
                <span className="hidden sm:inline">Desktop</span>
              </>
            ) : (
              <>
                <Smartphone className="w-3.5 h-3.5 text-sky-400" />
                <span className="hidden sm:inline">Mobile</span>
              </>
            )}
          </button>
          <button
            type="button"
            onClick={() => setShowGuide((v) => !v)}
            className={`${isCliMobile ? "inline-flex" : "md:hidden inline-flex"} items-center gap-1.5 px-2.5 py-1.5 text-xs font-medium text-slate-200 border border-slate-700 rounded-lg hover:bg-slate-800 transition-colors whitespace-nowrap shrink-0 cursor-pointer`}
          >
            <BookOpen className="w-3.5 h-3.5 text-sky-400" />
            <span>Commands</span>
          </button>
          <button
            type="button"
            onClick={() => {
              startSession();
              focusCliTerminal();
            }}
            className="inline-flex items-center gap-1.5 px-2.5 sm:px-4 py-1.5 sm:py-2 text-xs font-medium text-slate-950 bg-sky-400 rounded-lg hover:bg-sky-300 transition-colors whitespace-nowrap shrink-0 cursor-pointer"
          >
            <RotateCcw className="w-3.5 h-3.5" />
            <span className="hidden sm:inline">Reset Session</span>
            <span className="sm:hidden">Reset</span>
          </button>
        </div>
      </header>

      <main className="relative flex-1 flex min-h-0 max-w-[1440px] w-full mx-auto p-1.5 sm:p-4 md:p-6 gap-4 md:gap-6 overflow-hidden">
        <section className="flex-1 flex flex-col min-w-0 min-h-0 bg-[#080c12] border border-slate-800 rounded-lg sm:rounded-xl overflow-hidden">
          <div className="flex items-center justify-between gap-2 px-3 sm:px-4 py-2 border-b border-slate-800/80 bg-[#0d131d] text-[11px] sm:text-xs text-slate-400 shrink-0">
            <span className="truncate">tty1 · python3 -m archos</span>
            <span className="hidden sm:inline shrink-0">Non-persistent in-memory simulation</span>
          </div>

          <div
            ref={termBoxRef}
            onClick={() => {
              const sel = window.getSelection();
              if (sel && !sel.isCollapsed && sel.toString().length > 0) return;
              focusCliTerminal();
            }}
            className="relative flex-1 min-h-0 outline-none overflow-hidden flex flex-col cursor-text"
          >
            {/* Single authoritative hidden textarea for both physical and virtual keyboards */}
            <textarea
              ref={mobileInputRef}
              rows={1}
              aria-label="Terminal keyboard input"
              autoCapitalize="none"
              autoCorrect="off"
              autoComplete="off"
              spellCheck={false}
              enterKeyHint="send"
              className="fixed bottom-0 left-0 w-px h-px opacity-0 pointer-events-none resize-none overflow-hidden"
            />

            <div
              ref={scrollRef}
              onScroll={handleScroll}
              className={`flex-1 min-h-0 overflow-y-auto overflow-x-auto terminal-scroll terminal-font leading-[1.35] whitespace-pre select-text ${
                isCliMobile ? "p-2.5 text-[11px]" : "p-4 text-[13px]"
              }`}
            >
              {rowsToRender.map((row, rIdx) => (
                <div key={rIdx} className="min-h-[1.35em]">
                  {renderRowSpans(
                    row,
                    !exited && emu.cursorVisible && rIdx === activeCursorRow ? emu.cursorC : null
                  )}
                </div>
              ))}
              {exited && (
                <div className="mt-4 pt-3 border-t border-slate-800 text-amber-400 whitespace-normal">
                  Session terminated. Tap Reset to boot a fresh ArchOS environment.
                </div>
              )}
            </div>

            {isScrolledUp && !emu.altScreen && (
              <button
                type="button"
                onClick={(e) => {
                  e.stopPropagation();
                  scrollToBottom("smooth");
                  focusCliTerminal();
                }}
                className="absolute bottom-3 right-3 sm:bottom-4 sm:right-5 inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg bg-[#0f1521]/95 border border-slate-700 text-xs font-medium text-sky-400 hover:text-sky-300 hover:border-sky-500/50 shadow-lg backdrop-blur-sm transition-colors cursor-pointer"
              >
                <ArrowDown className="w-3.5 h-3.5" />
                <span>Jump to bottom</span>
              </button>
            )}
          </div>

          {showMobileBar && (
            <div className="flex items-center gap-1 px-2 py-1.5 bg-[#0d131d] border-t border-slate-800 overflow-x-auto no-scrollbar shrink-0 select-none">
              <button
                type="button"
                onMouseDown={(e) => e.preventDefault()}
                onClick={() => {
                  setCtrlArmed((v) => !v);
                  focusCliTerminal();
                }}
                className={`px-2.5 min-h-[34px] rounded text-[11px] font-mono font-semibold border shrink-0 cursor-pointer ${
                  ctrlArmed
                    ? "bg-sky-400 text-slate-950 border-sky-400"
                    : "bg-slate-800/90 text-slate-200 border-slate-700"
                }`}
              >
                Ctrl
              </button>
              {[
                { label: "Tab", seq: "\t" },
                { label: "Esc", seq: "\x1b" },
                { label: "^C", seq: "\x03" },
                { label: "^L", seq: "\x0c" },
                { label: "↑", seq: "\x1b[A" },
                { label: "↓", seq: "\x1b[B" },
                { label: "←", seq: "\x1b[D" },
                { label: "→", seq: "\x1b[C" },
                { label: "|", seq: "|" },
                { label: ">", seq: ">" },
                { label: "~", seq: "~" },
                { label: "/", seq: "/" },
              ].map((btn) => (
                <button
                  key={btn.label}
                  type="button"
                  onMouseDown={(e) => e.preventDefault()}
                  onClick={() => {
                    setCtrlArmed(false);
                    sendInput(btn.seq);
                    focusCliTerminal();
                  }}
                  className="px-2.5 min-h-[34px] rounded bg-slate-800/90 border border-slate-700 text-slate-200 active:bg-sky-500/30 text-[11px] font-mono shrink-0 cursor-pointer"
                >
                  {btn.label}
                </button>
              ))}
            </div>
          )}
        </section>

        {showGuide && (
          <>
            <div
              className="lg:hidden fixed inset-0 bg-black/60 z-30"
              onClick={() => setShowGuide(false)}
            />
            <aside className="fixed lg:static right-0 top-0 bottom-0 z-40 w-[min(320px,88vw)] lg:w-80 shrink-0 bg-[#0f1521] border-l lg:border border-slate-800 lg:rounded-xl p-4 sm:p-5 flex flex-col gap-4 overflow-y-auto shadow-2xl lg:shadow-none safe-pt safe-pb">
              <div className="flex items-center justify-between">
                <h2 className="text-sm font-semibold text-slate-100">Quick Commands</h2>
                <button
                  type="button"
                  onClick={() => setShowGuide(false)}
                  aria-label="Close reference"
                  className="p-1.5 rounded text-slate-400 hover:text-slate-100 hover:bg-slate-800 cursor-pointer"
                >
                  <X className="w-4 h-4" />
                </button>
              </div>

              <div className="space-y-2">
                {SAMPLE_SNIPPETS.map((item) => (
                  <button
                    key={item.label}
                    type="button"
                    onClick={() => {
                      sendInput(item.cmd);
                      if (viewport.isCompact) setShowGuide(false);
                      focusCliTerminal();
                    }}
                    className="w-full text-left px-3 py-2.5 rounded-lg border border-slate-800 hover:border-slate-700 hover:bg-slate-800/40 active:bg-slate-800 transition-colors cursor-pointer"
                  >
                    <div className="text-xs font-medium text-slate-200">{item.label}</div>
                    <div className="terminal-font text-[11px] text-sky-400 mt-0.5 truncate">{item.cmd.trim()}</div>
                  </button>
                ))}
              </div>

              <div className="pt-4 border-t border-slate-800 text-xs text-slate-400 space-y-2 leading-relaxed">
                <p>Default login is <span className="terminal-font text-slate-200">user</span> (password <span className="terminal-font text-slate-200">user</span>, sudo via <span className="terminal-font text-slate-200">wheel</span>).</p>
                <p>Run <span className="terminal-font text-slate-200">python3 -m archos</span> locally in any terminal for full native CLI mode.</p>
              </div>
            </aside>
          </>
        )}
      </main>
    </div>
  );
}
