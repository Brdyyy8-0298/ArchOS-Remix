import React, { useCallback, useEffect, useLayoutEffect, useRef, useState } from "react";
import { useViewport } from "../../hooks/useViewport";
import { useTerminalInputBridge } from "../../hooks/useTerminalInputBridge";

export interface TerminalEditorState {
  id: string;
  kind: "nano" | "vim";
  prog: string;
  filepath: string;
  resolvedPath: string;
  cwd: string;
  content: string;
  modified: boolean;
  readOnly: boolean;
  asRoot: boolean;
  statusMsg: string;
  error: string;
  saveSeq: number;
}

interface TerminalEditorProps {
  editor: TerminalEditorState;
  focused: boolean;
  uiMode?: "mobile" | "desktop";
  onSave: (path: string, content: string, closeAfter?: boolean) => void;
  onClose: () => void;
}

function computeLineCol(text: string, pos: number): { line: number; col: number; total: number } {
  const safePos = Math.max(0, Math.min(pos, text.length));
  const before = text.slice(0, safePos);
  const parts = before.split("\n");
  const total = text.split("\n").length;
  return { line: parts.length, col: parts[parts.length - 1].length + 1, total };
}

/* -------------------------------------------------------------------------- */
/* Embedded Nano / Micro Terminal Editor                                      */
/* -------------------------------------------------------------------------- */

const NanoTerminalEditor: React.FC<TerminalEditorProps> = ({ editor, focused, onSave, onClose }) => {
  const [text, setText] = useState(editor.content);
  const [savedText, setSavedText] = useState(editor.content);
  const [filepath, setFilepath] = useState(editor.filepath);
  const [statusMsg, setStatusMsg] = useState(editor.statusMsg);
  const [cutBuffer, setCutBuffer] = useState("");
  const [cursorInfo, setCursorInfo] = useState(() => computeLineCol(editor.content, 0));
  const [prompt, setPrompt] = useState<
    | null
    | { kind: "write"; value: string; closeAfter: boolean }
    | { kind: "confirmExit" }
    | { kind: "search"; value: string }
  >(null);

  const areaRef = useRef<HTMLTextAreaElement>(null);
  const promptInputRef = useRef<HTMLInputElement>(null);
  const lastSaveSeqRef = useRef(editor.saveSeq);
  const lastEditorIdRef = useRef(editor.id);

  // Reset if a brand-new editor session starts
  useEffect(() => {
    if (editor.id !== lastEditorIdRef.current) {
      lastEditorIdRef.current = editor.id;
      lastSaveSeqRef.current = editor.saveSeq;
      setText(editor.content);
      setSavedText(editor.content);
      setFilepath(editor.filepath);
      setStatusMsg(editor.statusMsg);
      setPrompt(null);
      setCursorInfo(computeLineCol(editor.content, 0));
    }
  }, [editor]);

  // Apply backend VFS save feedback
  useEffect(() => {
    if (editor.saveSeq !== lastSaveSeqRef.current) {
      lastSaveSeqRef.current = editor.saveSeq;
      setStatusMsg(editor.statusMsg);
      if (!editor.error) {
        setSavedText(editor.content);
        setFilepath(editor.filepath);
      }
    }
  }, [editor.saveSeq, editor.statusMsg, editor.error, editor.content, editor.filepath]);

  useEffect(() => {
    if (!focused) return;
    requestAnimationFrame(() => {
      if (prompt && prompt.kind !== "confirmExit") {
        promptInputRef.current?.focus({ preventScroll: true });
      } else {
        areaRef.current?.focus({ preventScroll: true });
      }
    });
  }, [focused, prompt]);

  const modified = text !== savedText;

  const refreshCursor = useCallback(() => {
    const el = areaRef.current;
    if (!el) return;
    setCursorInfo(computeLineCol(el.value, el.selectionStart || 0));
  }, []);

  const triggerWriteOut = useCallback(
    (closeAfter = false) => {
      setStatusMsg("");
      setPrompt({ kind: "write", value: filepath, closeAfter });
    },
    [filepath]
  );

  const triggerExit = useCallback(() => {
    if (modified) {
      setStatusMsg("");
      setPrompt({ kind: "confirmExit" });
    } else {
      onClose();
    }
  }, [modified, onClose]);

  const triggerCutLine = useCallback(() => {
    const el = areaRef.current;
    const pos = el ? el.selectionStart || 0 : 0;
    const lineStart = text.lastIndexOf("\n", Math.max(0, pos - 1)) + 1;
    const nextNl = text.indexOf("\n", pos);
    const lineEnd = nextNl === -1 ? text.length : nextNl;
    const cut = text.slice(lineStart, lineEnd);
    setCutBuffer(cut);
    const removeEnd = nextNl === -1 ? lineEnd : nextNl + 1;
    const next = text.slice(0, lineStart) + text.slice(removeEnd);
    setText(next);
    requestAnimationFrame(() => {
      if (areaRef.current) {
        const clamped = Math.min(lineStart, next.length);
        areaRef.current.selectionStart = clamped;
        areaRef.current.selectionEnd = clamped;
        setCursorInfo(computeLineCol(next, clamped));
      }
    });
  }, [text]);

  const triggerUncutLine = useCallback(() => {
    if (!cutBuffer) return;
    const el = areaRef.current;
    const pos = el ? el.selectionStart || 0 : 0;
    const lineStart = text.lastIndexOf("\n", Math.max(0, pos - 1)) + 1;
    const inserted = cutBuffer + "\n";
    const next = text.slice(0, lineStart) + inserted + text.slice(lineStart);
    setText(next);
    requestAnimationFrame(() => {
      if (areaRef.current) {
        const nextPos = lineStart + inserted.length;
        areaRef.current.selectionStart = nextPos;
        areaRef.current.selectionEnd = nextPos;
        setCursorInfo(computeLineCol(next, nextPos));
      }
    });
  }, [cutBuffer, text]);

  const runSearch = useCallback(
    (query: string) => {
      if (!query) {
        setPrompt(null);
        return;
      }
      const el = areaRef.current;
      const start = el ? (el.selectionEnd || 0) : 0;
      let idx = text.indexOf(query, start);
      let wrapped = false;
      if (idx === -1) {
        idx = text.indexOf(query, 0);
        wrapped = idx !== -1;
      }
      setPrompt(null);
      if (idx === -1) {
        setStatusMsg(`[ "${query}" not found ]`);
        return;
      }
      setStatusMsg(wrapped ? "[ Search Wrapped ]" : "");
      requestAnimationFrame(() => {
        if (areaRef.current) {
          areaRef.current.focus({ preventScroll: true });
          areaRef.current.selectionStart = idx;
          areaRef.current.selectionEnd = idx + query.length;
          setCursorInfo(computeLineCol(text, idx));
        }
      });
    },
    [text]
  );

  const handleConfirmExitKey = (e: React.KeyboardEvent) => {
    e.stopPropagation();
    const k = e.key.toLowerCase();
    if (k === "y") {
      e.preventDefault();
      if (filepath.trim()) {
        setPrompt(null);
        onSave(filepath.trim(), text, true);
      } else {
        setPrompt({ kind: "write", value: "", closeAfter: true });
      }
    } else if (k === "n") {
      e.preventDefault();
      setPrompt(null);
      onClose();
    } else if (e.key === "Escape" || (e.ctrlKey && k === "c")) {
      e.preventDefault();
      setPrompt(null);
      setStatusMsg("[ Cancelled ]");
    }
  };

  const handleAreaKeyDown = (e: React.KeyboardEvent<HTMLTextAreaElement>) => {
    if (prompt?.kind === "confirmExit") {
      handleConfirmExitKey(e);
      return;
    }
    if (e.key === "Escape") {
      e.stopPropagation();
      return;
    }
    if (e.ctrlKey && !e.altKey && !e.metaKey) {
      const k = e.key.toLowerCase();
      if (k === "o" || k === "s") {
        e.preventDefault();
        e.stopPropagation();
        triggerWriteOut(false);
        return;
      }
      if (k === "x" || k === "q") {
        e.preventDefault();
        e.stopPropagation();
        triggerExit();
        return;
      }
      if (k === "k") {
        e.preventDefault();
        e.stopPropagation();
        triggerCutLine();
        return;
      }
      if (k === "u") {
        e.preventDefault();
        e.stopPropagation();
        triggerUncutLine();
        return;
      }
      if (k === "w" || k === "f") {
        e.preventDefault();
        e.stopPropagation();
        setPrompt({ kind: "search", value: "" });
        return;
      }
      if (k === "c") {
        const el = areaRef.current;
        if (el && el.selectionStart !== el.selectionEnd) {
          return; // allow copy when text selected
        }
        e.preventDefault();
        e.stopPropagation();
        setStatusMsg(`[ line ${cursorInfo.line}/${cursorInfo.total}, col ${cursorInfo.col} ]`);
        return;
      }
    }
    if (e.key === "Tab") {
      e.preventDefault();
      const el = areaRef.current;
      if (!el) return;
      const start = el.selectionStart || 0;
      const end = el.selectionEnd || 0;
      const next = text.slice(0, start) + "    " + text.slice(end);
      setText(next);
      requestAnimationFrame(() => {
        if (areaRef.current) {
          areaRef.current.selectionStart = start + 4;
          areaRef.current.selectionEnd = start + 4;
          setCursorInfo(computeLineCol(next, start + 4));
        }
      });
    }
  };

  const isMicro = editor.prog === "micro";

  return (
    <div
      className="flex flex-col h-full bg-[#0b0f17] text-slate-100 font-mono text-[11.5px] sm:text-[12.5px] overflow-hidden select-none"
      onKeyDown={prompt?.kind === "confirmExit" ? handleConfirmExitKey : undefined}
    >
      {/* Classic inverted nano header */}
      <div className="flex items-center justify-between gap-2 px-2.5 sm:px-3 py-1 bg-slate-200 text-[#0b0f17] font-semibold text-[11px] sm:text-xs shrink-0">
        <span className="shrink-0">
          <span className="hidden sm:inline">ArchOS </span>
          {editor.prog}
          <span className="hidden sm:inline"> 8.3</span>
        </span>
        <span className="truncate text-center flex-1 min-w-0">
          {filepath ? `File: ${filepath}` : "New Buffer"}
          {editor.readOnly ? " [RO]" : ""}
        </span>
        <span className="shrink-0 text-right">{modified ? "Modified" : ""}</span>
      </div>

      {/* Editable monospace buffer */}
      <textarea
        ref={areaRef}
        value={text}
        readOnly={editor.readOnly}
        onChange={(e) => {
          setText(e.target.value);
          setStatusMsg("");
          setCursorInfo(computeLineCol(e.target.value, e.target.selectionStart || 0));
        }}
        onKeyDown={handleAreaKeyDown}
        onKeyUp={refreshCursor}
        onClick={refreshCursor}
        onSelect={refreshCursor}
        spellCheck={false}
        className="flex-1 min-h-0 w-full p-3 bg-[#0b0f17] text-slate-100 leading-[1.45] outline-none resize-none terminal-scroll select-text caret-sky-400"
      />

      {/* Status / Inline Prompt Row */}
      <div className="px-3 py-1 bg-[#111621] border-t border-slate-800/90 min-h-[26px] flex items-center text-xs shrink-0">
        {prompt?.kind === "write" ? (
          <form
            className="flex items-center gap-2 w-full"
            onSubmit={(e) => {
              e.preventDefault();
              const target = prompt.value.trim();
              if (!target) {
                setStatusMsg("[ No file name ]");
                setPrompt(null);
                return;
              }
              const closeAfter = prompt.closeAfter;
              setPrompt(null);
              onSave(target, text, closeAfter);
            }}
          >
            <span className="bg-slate-200 text-[#0b0f17] px-1.5 font-semibold shrink-0">
              File Name to Write:
            </span>
            <input
              ref={promptInputRef}
              type="text"
              value={prompt.value}
              onChange={(e) => setPrompt({ ...prompt, value: e.target.value })}
              onKeyDown={(e) => {
                e.stopPropagation();
                if (e.key === "Escape" || (e.ctrlKey && e.key.toLowerCase() === "c")) {
                  e.preventDefault();
                  setPrompt(null);
                  setStatusMsg("[ Cancelled ]");
                }
              }}
              className="flex-1 bg-[#0b0f17] text-slate-100 px-2 py-0.5 border border-sky-500/60 outline-none font-mono text-xs"
            />
            <button type="submit" className="px-2 py-0.5 bg-sky-500 text-slate-950 font-semibold rounded cursor-pointer">
              Save
            </button>
          </form>
        ) : prompt?.kind === "search" ? (
          <form
            className="flex items-center gap-2 w-full"
            onSubmit={(e) => {
              e.preventDefault();
              runSearch(prompt.value);
            }}
          >
            <span className="bg-slate-200 text-[#0b0f17] px-1.5 font-semibold shrink-0">Search:</span>
            <input
              ref={promptInputRef}
              type="text"
              value={prompt.value}
              onChange={(e) => setPrompt({ ...prompt, value: e.target.value })}
              onKeyDown={(e) => {
                e.stopPropagation();
                if (e.key === "Escape" || (e.ctrlKey && e.key.toLowerCase() === "c")) {
                  e.preventDefault();
                  setPrompt(null);
                  setStatusMsg("[ Cancelled ]");
                }
              }}
              className="flex-1 bg-[#0b0f17] text-slate-100 px-2 py-0.5 border border-sky-500/60 outline-none font-mono text-xs"
            />
          </form>
        ) : prompt?.kind === "confirmExit" ? (
          <div className="flex items-center gap-2 w-full">
            <span className="bg-slate-200 text-[#0b0f17] px-1.5 font-semibold">
              Save modified buffer?
            </span>
            <button
              type="button"
              onClick={() => {
                if (filepath.trim()) {
                  setPrompt(null);
                  onSave(filepath.trim(), text, true);
                } else {
                  setPrompt({ kind: "write", value: "", closeAfter: true });
                }
              }}
              className="px-2 py-0.5 bg-emerald-500/20 text-emerald-300 border border-emerald-500/40 rounded cursor-pointer"
            >
              Y Yes
            </button>
            <button
              type="button"
              onClick={() => {
                setPrompt(null);
                onClose();
              }}
              className="px-2 py-0.5 bg-red-500/20 text-red-300 border border-red-500/40 rounded cursor-pointer"
            >
              N No
            </button>
            <button
              type="button"
              onClick={() => {
                setPrompt(null);
                setStatusMsg("[ Cancelled ]");
              }}
              className="px-2 py-0.5 bg-slate-800 text-slate-300 rounded cursor-pointer"
            >
              ^C Cancel
            </button>
          </div>
        ) : (
          <div className="flex items-center justify-between w-full">
            <span className={editor.error ? "text-red-400" : "text-sky-300"}>
              {statusMsg || "\u00a0"}
            </span>
            <span className="text-slate-400 tabular-nums">
              Ln {cursorInfo.line}/{cursorInfo.total}, Col {cursorInfo.col}
            </span>
          </div>
        )}
      </div>

      {/* Shortcut bar */}
      <div className="flex items-center gap-x-3 gap-y-1 px-2.5 sm:px-3 py-1.5 bg-[#0f1521] border-t border-slate-800 text-[11px] overflow-x-auto no-scrollbar sm:flex-wrap shrink-0">
        <button type="button" onClick={() => triggerWriteOut(false)} className="inline-flex items-center gap-1 py-0.5 hover:text-white shrink-0 cursor-pointer">
          <span className="bg-slate-200 text-[#0b0f17] px-1 font-bold">{isMicro ? "^S" : "^O"}</span>
          <span className="text-slate-300">{isMicro ? "Save" : "Write Out"}</span>
        </button>
        <button type="button" onClick={triggerExit} className="inline-flex items-center gap-1 py-0.5 hover:text-white shrink-0 cursor-pointer">
          <span className="bg-slate-200 text-[#0b0f17] px-1 font-bold">{isMicro ? "^Q" : "^X"}</span>
          <span className="text-slate-300">{isMicro ? "Quit" : "Exit"}</span>
        </button>
        <button type="button" onClick={triggerCutLine} className="inline-flex items-center gap-1 py-0.5 hover:text-white shrink-0 cursor-pointer">
          <span className="bg-slate-200 text-[#0b0f17] px-1 font-bold">^K</span>
          <span className="text-slate-300">Cut Line</span>
        </button>
        <button type="button" onClick={triggerUncutLine} className="inline-flex items-center gap-1 py-0.5 hover:text-white shrink-0 cursor-pointer">
          <span className="bg-slate-200 text-[#0b0f17] px-1 font-bold">^U</span>
          <span className="text-slate-300">Paste</span>
        </button>
        <button type="button" onClick={() => setPrompt({ kind: "search", value: "" })} className="inline-flex items-center gap-1 py-0.5 hover:text-white shrink-0 cursor-pointer">
          <span className="bg-slate-200 text-[#0b0f17] px-1 font-bold">{isMicro ? "^F" : "^W"}</span>
          <span className="text-slate-300">{isMicro ? "Find" : "Where Is"}</span>
        </button>
      </div>
    </div>
  );
};

/* -------------------------------------------------------------------------- */
/* Embedded Vim / Vi / Nvim Modal Terminal Editor                             */
/* -------------------------------------------------------------------------- */

type VimMode = "NORMAL" | "INSERT" | "COMMAND" | "SEARCH";

const VimTerminalEditor: React.FC<TerminalEditorProps> = ({ editor, focused, uiMode, onSave, onClose }) => {
  const [lines, setLines] = useState<string[]>(() => (editor.content ? editor.content.split("\n") : [""]));
  const [savedContent, setSavedContent] = useState(editor.content);
  const [filepath, setFilepath] = useState(editor.filepath);
  const [row, setRow] = useState(0);
  const [col, setCol] = useState(0);
  const [mode, setMode] = useState<VimMode>("NORMAL");
  const [cmdBuf, setCmdBuf] = useState("");
  const [statusMsg, setStatusMsg] = useState(editor.statusMsg);
  const [isError, setIsError] = useState(false);
  const [yankBuf, setYankBuf] = useState("");
  const [lastSearch, setLastSearch] = useState("");
  const [pendingKey, setPendingKey] = useState<"" | "d" | "g" | "y">("");
  const undoStackRef = useRef<string[][]>([]);

  const viewport = useViewport();
  const rootRef = useRef<HTMLDivElement>(null);
  const mobileInputRef = useRef<HTMLTextAreaElement>(null);
  const activeRowRef = useRef<HTMLDivElement>(null);
  const lastSaveSeqRef = useRef(editor.saveSeq);
  const lastEditorIdRef = useRef(editor.id);

  const focusVim = useCallback(() => {
    mobileInputRef.current?.focus({ preventScroll: true });
  }, []);

  useEffect(() => {
    if (editor.id !== lastEditorIdRef.current) {
      lastEditorIdRef.current = editor.id;
      lastSaveSeqRef.current = editor.saveSeq;
      setLines(editor.content ? editor.content.split("\n") : [""]);
      setSavedContent(editor.content);
      setFilepath(editor.filepath);
      setRow(0);
      setCol(0);
      setMode("NORMAL");
      setCmdBuf("");
      setStatusMsg(editor.statusMsg);
      setIsError(false);
      undoStackRef.current = [];
    }
  }, [editor]);

  useEffect(() => {
    if (editor.saveSeq !== lastSaveSeqRef.current) {
      lastSaveSeqRef.current = editor.saveSeq;
      setStatusMsg(editor.statusMsg);
      setIsError(Boolean(editor.error));
      if (!editor.error) {
        setSavedContent(editor.content);
        setFilepath(editor.filepath);
      }
    }
  }, [editor.saveSeq, editor.statusMsg, editor.error, editor.content, editor.filepath]);

  useEffect(() => {
    if (focused && !viewport.isTouch && !viewport.isMobile) {
      requestAnimationFrame(() => mobileInputRef.current?.focus({ preventScroll: true }));
    }
  }, [focused, viewport.isTouch, viewport.isMobile]);

  useLayoutEffect(() => {
    activeRowRef.current?.scrollIntoView({ block: "nearest" });
  }, [row]);

  const currentContent = lines.join("\n");
  const modified = currentContent !== savedContent;

  const pushUndo = (snapshot: string[]) => {
    undoStackRef.current.push([...snapshot]);
    if (undoStackRef.current.length > 50) undoStackRef.current.shift();
  };

  const findNext = (query: string, startRow: number, startCol: number) => {
    if (!query) return;
    for (let i = 0; i < lines.length; i++) {
      const rIdx = (startRow + i) % lines.length;
      const from = i === 0 ? startCol + 1 : 0;
      const pos = lines[rIdx].indexOf(query, from);
      if (pos !== -1) {
        setRow(rIdx);
        setCol(pos);
        setStatusMsg(rIdx < startRow || (rIdx === startRow && pos <= startCol) ? "search hit BOTTOM, continuing at TOP" : "");
        setIsError(false);
        return;
      }
    }
    setStatusMsg(`E486: Pattern not found: ${query}`);
    setIsError(true);
  };

  const execExCommand = (raw: string) => {
    const cmd = raw.trim();
    if (!cmd) return;
    if (cmd === "q") {
      if (modified) {
        setStatusMsg("E37: No write since last change (add ! to override)");
        setIsError(true);
      } else {
        onClose();
      }
      return;
    }
    if (cmd === "q!") {
      onClose();
      return;
    }
    if (cmd === "w") {
      if (!filepath) {
        setStatusMsg("E32: No file name");
        setIsError(true);
      } else {
        onSave(filepath, currentContent, false);
      }
      return;
    }
    if (cmd.startsWith("w ")) {
      const target = cmd.slice(2).trim();
      if (target) onSave(target, currentContent, false);
      return;
    }
    if (cmd === "wq" || cmd === "x") {
      if (!filepath) {
        setStatusMsg("E32: No file name");
        setIsError(true);
      } else {
        onSave(filepath, currentContent, true);
      }
      return;
    }
    if (cmd.startsWith("wq ") || cmd.startsWith("x ")) {
      const target = cmd.split(/\s+/, 2)[1]?.trim();
      if (target) onSave(target, currentContent, true);
      return;
    }
    if (cmd === "wq!") {
      if (filepath) onSave(filepath, currentContent, true);
      else onClose();
      return;
    }
    if (/^\d+$/.test(cmd)) {
      const targetRow = Math.max(0, Math.min(lines.length - 1, parseInt(cmd, 10) - 1));
      setRow(targetRow);
      setCol(0);
      return;
    }
    setStatusMsg(`E492: Not an editor command: ${cmd}`);
    setIsError(true);
  };

  const handleKeyDown = (e: React.KeyboardEvent<HTMLDivElement>) => {
    if (e.metaKey) return;
    e.stopPropagation();

    const curLine = lines[row] ?? "";

    // COMMAND / SEARCH modes
    if (mode === "COMMAND" || mode === "SEARCH") {
      if (e.key === "Escape" || (e.ctrlKey && e.key.toLowerCase() === "c")) {
        e.preventDefault();
        setMode("NORMAL");
        setCmdBuf("");
        return;
      }
      if (e.key === "Backspace") {
        e.preventDefault();
        if (cmdBuf.length === 0) {
          setMode("NORMAL");
        } else {
          setCmdBuf(cmdBuf.slice(0, -1));
        }
        return;
      }
      if (e.key === "Enter") {
        e.preventDefault();
        const val = cmdBuf;
        const prevMode = mode;
        setCmdBuf("");
        setMode("NORMAL");
        if (prevMode === "SEARCH") {
          setLastSearch(val);
          findNext(val, row, col);
        } else {
          execExCommand(val);
        }
        return;
      }
      if (e.key.length === 1 && !e.ctrlKey && !e.altKey) {
        e.preventDefault();
        setCmdBuf((b) => b + e.key);
      }
      return;
    }

    // INSERT mode
    if (mode === "INSERT") {
      if (e.key === "Escape" || (e.ctrlKey && e.key.toLowerCase() === "c")) {
        e.preventDefault();
        setMode("NORMAL");
        setCol((c) => Math.max(0, Math.min(Math.max(0, curLine.length - 1), c - 1)));
        return;
      }
      if (editor.readOnly) {
        e.preventDefault();
        setStatusMsg("W10: Warning: Changing a readonly file");
        setIsError(true);
        return;
      }
      if (e.key === "Enter") {
        e.preventDefault();
        pushUndo(lines);
        const next = [...lines];
        next[row] = curLine.slice(0, col);
        next.splice(row + 1, 0, curLine.slice(col));
        setLines(next);
        setRow(row + 1);
        setCol(0);
        return;
      }
      if (e.key === "Backspace") {
        e.preventDefault();
        if (col > 0) {
          const next = [...lines];
          next[row] = curLine.slice(0, col - 1) + curLine.slice(col);
          setLines(next);
          setCol(col - 1);
        } else if (row > 0) {
          pushUndo(lines);
          const next = [...lines];
          const prevLen = next[row - 1].length;
          next[row - 1] += next[row];
          next.splice(row, 1);
          setLines(next);
          setRow(row - 1);
          setCol(prevLen);
        }
        return;
      }
      if (e.key === "Delete") {
        e.preventDefault();
        if (col < curLine.length) {
          const next = [...lines];
          next[row] = curLine.slice(0, col) + curLine.slice(col + 1);
          setLines(next);
        } else if (row + 1 < lines.length) {
          pushUndo(lines);
          const next = [...lines];
          next[row] += next[row + 1];
          next.splice(row + 1, 1);
          setLines(next);
        }
        return;
      }
      if (e.key === "Tab") {
        e.preventDefault();
        const next = [...lines];
        next[row] = curLine.slice(0, col) + "    " + curLine.slice(col);
        setLines(next);
        setCol(col + 4);
        return;
      }
      if (e.key === "ArrowLeft") {
        e.preventDefault();
        setCol(Math.max(0, col - 1));
        return;
      }
      if (e.key === "ArrowRight") {
        e.preventDefault();
        setCol(Math.min(curLine.length, col + 1));
        return;
      }
      if (e.key === "ArrowUp") {
        e.preventDefault();
        const nr = Math.max(0, row - 1);
        setRow(nr);
        setCol(Math.min(lines[nr].length, col));
        return;
      }
      if (e.key === "ArrowDown") {
        e.preventDefault();
        const nr = Math.min(lines.length - 1, row + 1);
        setRow(nr);
        setCol(Math.min(lines[nr].length, col));
        return;
      }
      if (e.key === "Home") {
        e.preventDefault();
        setCol(0);
        return;
      }
      if (e.key === "End") {
        e.preventDefault();
        setCol(curLine.length);
        return;
      }
      if (e.ctrlKey && e.key.toLowerCase() === "v") {
        return; // allow paste event
      }
      if (e.key.length === 1 && !e.ctrlKey && !e.altKey) {
        e.preventDefault();
        const next = [...lines];
        next[row] = curLine.slice(0, col) + e.key + curLine.slice(col);
        setLines(next);
        setCol(col + 1);
      }
      return;
    }

    // NORMAL mode
    e.preventDefault();
    setStatusMsg("");
    setIsError(false);

    if (pendingKey === "d") {
      setPendingKey("");
      if (e.key === "d" && !editor.readOnly) {
        pushUndo(lines);
        setYankBuf(curLine);
        if (lines.length > 1) {
          const next = lines.filter((_, i) => i !== row);
          setLines(next);
          setRow(Math.min(row, next.length - 1));
        } else {
          setLines([""]);
        }
        setCol(0);
      }
      return;
    }
    if (pendingKey === "y") {
      setPendingKey("");
      if (e.key === "y") {
        setYankBuf(curLine);
        setStatusMsg("1 line yanked");
      }
      return;
    }
    if (pendingKey === "g") {
      setPendingKey("");
      if (e.key === "g") {
        setRow(0);
        setCol(0);
      }
      return;
    }

    const clampNormalCol = (r: number, c: number) =>
      Math.max(0, Math.min(Math.max(0, (lines[r]?.length ?? 0) - 1), c));

    switch (e.key) {
      case "d":
        setPendingKey("d");
        return;
      case "y":
        setPendingKey("y");
        return;
      case "g":
        setPendingKey("g");
        return;
      case "i":
        pushUndo(lines);
        setMode("INSERT");
        return;
      case "a":
        pushUndo(lines);
        setCol(Math.min(curLine.length, col + (curLine.length > 0 ? 1 : 0)));
        setMode("INSERT");
        return;
      case "I":
        pushUndo(lines);
        setCol(0);
        setMode("INSERT");
        return;
      case "A":
        pushUndo(lines);
        setCol(curLine.length);
        setMode("INSERT");
        return;
      case "o":
        if (!editor.readOnly) {
          pushUndo(lines);
          const next = [...lines];
          next.splice(row + 1, 0, "");
          setLines(next);
          setRow(row + 1);
          setCol(0);
          setMode("INSERT");
        }
        return;
      case "O":
        if (!editor.readOnly) {
          pushUndo(lines);
          const next = [...lines];
          next.splice(row, 0, "");
          setLines(next);
          setCol(0);
          setMode("INSERT");
        }
        return;
      case "x":
        if (!editor.readOnly && curLine.length > 0) {
          pushUndo(lines);
          const next = [...lines];
          next[row] = curLine.slice(0, col) + curLine.slice(col + 1);
          setLines(next);
          setCol(Math.max(0, Math.min(next[row].length - 1, col)));
        }
        return;
      case "p":
        if (!editor.readOnly && yankBuf !== undefined) {
          pushUndo(lines);
          const next = [...lines];
          next.splice(row + 1, 0, yankBuf);
          setLines(next);
          setRow(row + 1);
          setCol(0);
        }
        return;
      case "u": {
        const prev = undoStackRef.current.pop();
        if (prev) {
          setLines(prev);
          setRow((r) => Math.min(r, prev.length - 1));
          setCol(0);
        } else {
          setStatusMsg("Already at oldest change");
        }
        return;
      }
      case "h":
      case "ArrowLeft":
        setCol(Math.max(0, col - 1));
        return;
      case "l":
      case "ArrowRight":
        setCol(clampNormalCol(row, col + 1));
        return;
      case "j":
      case "ArrowDown": {
        const nr = Math.min(lines.length - 1, row + 1);
        setRow(nr);
        setCol(clampNormalCol(nr, col));
        return;
      }
      case "k":
      case "ArrowUp": {
        const nr = Math.max(0, row - 1);
        setRow(nr);
        setCol(clampNormalCol(nr, col));
        return;
      }
      case "0":
      case "Home":
        setCol(0);
        return;
      case "$":
      case "End":
        setCol(Math.max(0, curLine.length - 1));
        return;
      case "G":
        setRow(lines.length - 1);
        setCol(0);
        return;
      case "w": {
        const rest = curLine.slice(col);
        const m = rest.match(/^\S*\s+/);
        if (m) {
          setCol(Math.min(curLine.length - 1, col + m[0].length));
        } else if (row + 1 < lines.length) {
          setRow(row + 1);
          setCol(0);
        }
        return;
      }
      case "b": {
        const left = curLine.slice(0, col).replace(/\s+$/, "");
        const idx = left.lastIndexOf(" ");
        setCol(idx === -1 ? 0 : idx + 1);
        return;
      }
      case "PageUp":
        setRow(Math.max(0, row - 12));
        setCol(0);
        return;
      case "PageDown":
        setRow(Math.min(lines.length - 1, row + 12));
        setCol(0);
        return;
      case ":":
        setMode("COMMAND");
        setCmdBuf("");
        return;
      case "/":
        setMode("SEARCH");
        setCmdBuf("");
        return;
      case "n":
        if (lastSearch) findNext(lastSearch, row, col);
        return;
      default:
        return;
    }
  };

  const handlePaste = (e: React.ClipboardEvent<HTMLDivElement>) => {
    if (mode !== "INSERT" || editor.readOnly) return;
    const pasted = e.clipboardData.getData("text");
    if (!pasted) return;
    e.preventDefault();
    pushUndo(lines);
    const norm = pasted.replace(/\r\n/g, "\n").replace(/\r/g, "\n").split("\n");
    const curLine = lines[row] ?? "";
    const before = curLine.slice(0, col);
    const after = curLine.slice(col);
    const next = [...lines];
    if (norm.length === 1) {
      next[row] = before + norm[0] + after;
      setLines(next);
      setCol(before.length + norm[0].length);
    } else {
      const inserted = [before + norm[0], ...norm.slice(1, -1), norm[norm.length - 1] + after];
      next.splice(row, 1, ...inserted);
      setLines(next);
      setRow(row + norm.length - 1);
      setCol(norm[norm.length - 1].length);
    }
  };

  const fillerCount = Math.max(0, 14 - lines.length);

  const dispatchSyntheticVimKey = (key: string, ctrlKey = false) => {
    const fakeEvent = {
      key,
      ctrlKey,
      altKey: false,
      metaKey: false,
      preventDefault: () => {},
      stopPropagation: () => {},
    } as unknown as React.KeyboardEvent<HTMLDivElement>;
    handleKeyDown(fakeEvent);
  };

  useTerminalInputBridge(mobileInputRef, {
    enabled: true,
    onText: (val) => {
      if (mode === "COMMAND" || mode === "SEARCH") {
        setCmdBuf((b) => b + val);
        return;
      }
      if (mode === "INSERT") {
        if (editor.readOnly) {
          setStatusMsg("W10: Warning: Changing a readonly file");
          setIsError(true);
          return;
        }
        const curLine = lines[row] ?? "";
        const next = [...lines];
        next[row] = curLine.slice(0, col) + val + curLine.slice(col);
        setLines(next);
        setCol(col + val.length);
        return;
      }
      for (const ch of val) {
        dispatchSyntheticVimKey(ch);
      }
    },
    onPaste: (pasted) => {
      if (mode !== "INSERT" || editor.readOnly) return;
      pushUndo(lines);
      const norm = pasted.replace(/\r\n/g, "\n").replace(/\r/g, "\n").split("\n");
      const curLine = lines[row] ?? "";
      const before = curLine.slice(0, col);
      const after = curLine.slice(col);
      const next = [...lines];
      if (norm.length === 1) {
        next[row] = before + norm[0] + after;
        setLines(next);
        setCol(before.length + norm[0].length);
      } else {
        const inserted = [before + norm[0], ...norm.slice(1, -1), norm[norm.length - 1] + after];
        next.splice(row, 1, ...inserted);
        setLines(next);
        setRow(row + norm.length - 1);
        setCol(norm[norm.length - 1].length);
      }
    },
    onEnter: () => dispatchSyntheticVimKey("Enter"),
    onBackspace: () => dispatchSyntheticVimKey("Backspace"),
    onDelete: () => dispatchSyntheticVimKey("Delete"),
    onSpecialKey: (e) => {
      if (e.ctrlKey && e.key.toLowerCase() === "v" && !e.shiftKey) {
        return false; // allow native paste
      }
      if (
        e.key === "Escape" ||
        e.key === "Tab" ||
        e.key.startsWith("Arrow") ||
        e.key === "Home" ||
        e.key === "End" ||
        e.key === "PageUp" ||
        e.key === "PageDown" ||
        (e.ctrlKey && e.key.toLowerCase() === "c")
      ) {
        dispatchSyntheticVimKey(e.key, e.ctrlKey);
        return true;
      }
      return false;
    },
  });

  return (
    <div
      ref={rootRef}
      onClick={focusVim}
      className="flex flex-col h-full bg-[#0b0f17] text-slate-100 font-mono text-[11.5px] sm:text-[12.5px] leading-[1.45] overflow-hidden outline-none cursor-text relative"
    >
      {/* Single authoritative hidden textarea for desktop and mobile keyboards */}
      <textarea
        ref={mobileInputRef}
        rows={1}
        autoCapitalize="none"
        autoComplete="off"
        autoCorrect="off"
        spellCheck={false}
        aria-label="Vim keyboard input"
        className="sr-only resize-none overflow-hidden"
      />

      {/* Buffer viewport */}
      <div className="flex-1 min-h-0 overflow-auto terminal-scroll py-2 px-1 whitespace-pre">
        {lines.map((ln, rIdx) => {
          const isCur = rIdx === row;
          const before = isCur ? ln.slice(0, col) : ln;
          const at = isCur ? (col < ln.length ? ln[col] : " ") : "";
          const after = isCur && col < ln.length ? ln.slice(col + 1) : "";
          return (
            <div
              key={rIdx}
              ref={isCur ? activeRowRef : undefined}
              onClick={() => {
                setRow(rIdx);
                setCol(Math.min(ln.length, col));
              }}
              className="flex min-h-[1.45em]"
            >
              <span className="w-10 pr-2 text-right text-slate-600 select-none shrink-0 tabular-nums">
                {rIdx + 1}
              </span>
              <span className="flex-1">
                {isCur ? (
                  <>
                    <span>{before}</span>
                    <span
                      className={
                        mode === "INSERT"
                          ? "border-l-2 border-emerald-400 text-slate-100"
                          : "bg-sky-400 text-[#0b0f17] font-semibold"
                      }
                    >
                      {at}
                    </span>
                    <span>{after}</span>
                  </>
                ) : (
                  ln || "\u00a0"
                )}
              </span>
            </div>
          );
        })}
        {Array.from({ length: fillerCount }).map((_, idx) => (
          <div key={`tilde-${idx}`} className="flex min-h-[1.45em] select-none">
            <span className="w-10 pr-2 text-right text-sky-500/70 shrink-0">~</span>
          </div>
        ))}
      </div>

      {/* Inverted vim statusline */}
      <div className="flex items-center justify-between gap-2 px-2.5 sm:px-3 py-0.5 bg-slate-200 text-[#0b0f17] text-[11px] sm:text-xs font-semibold shrink-0 select-none">
        <div className="flex items-center gap-2 sm:gap-3 truncate min-w-0">
          <span className="uppercase shrink-0">
            {mode === "INSERT" ? "-- INSERT --" : mode === "COMMAND" ? "COMMAND" : mode === "SEARCH" ? "SEARCH" : editor.prog}
          </span>
          <span className="truncate">
            {filepath || "[No Name]"}
            {modified ? " [+]" : ""}
            {editor.readOnly ? " [RO]" : ""}
          </span>
        </div>
        <div className="flex items-center gap-3 shrink-0 tabular-nums">
          <span className="hidden md:inline text-[10px] font-normal opacity-75">i insert · Esc normal · :wq save&amp;quit · :q! quit</span>
          <span>
            {row + 1},{col + 1}
          </span>
        </div>
      </div>

      {/* Ex command / message line */}
      <div className="px-2.5 sm:px-3 py-1 bg-[#0b0f17] min-h-[24px] text-xs flex items-center shrink-0">
        {mode === "COMMAND" ? (
          <span>
            :{cmdBuf}
            <span className="bg-sky-400 text-[#0b0f17]"> </span>
          </span>
        ) : mode === "SEARCH" ? (
          <span>
            /{cmdBuf}
            <span className="bg-sky-400 text-[#0b0f17]"> </span>
          </span>
        ) : (
          <span className={isError ? "text-red-400" : "text-slate-300"}>
            {statusMsg || (pendingKey ? pendingKey : "\u00a0")}
          </span>
        )}
      </div>

      {/* Touch quick-key bar */}
      {(uiMode ? uiMode === "mobile" : viewport.isCompact || viewport.isTouch) && (
        <div className="flex items-center gap-1 px-2 py-1.5 bg-[#0f1521] border-t border-slate-800 overflow-x-auto no-scrollbar text-[11px] shrink-0 select-none">
          {[
            { label: "Esc", fn: () => { setMode("NORMAL"); setCmdBuf(""); } },
            { label: "i", fn: () => { pushUndo(lines); setMode("INSERT"); focusVim(); } },
            { label: ":w", fn: () => execExCommand("w") },
            { label: ":wq", fn: () => execExCommand("wq") },
            { label: ":q!", fn: () => execExCommand("q!") },
            { label: "/", fn: () => { setMode("SEARCH"); setCmdBuf(""); focusVim(); } },
            { label: "u", fn: () => { const prev = undoStackRef.current.pop(); if (prev) { setLines(prev); setRow((r) => Math.min(r, prev.length - 1)); setCol(0); } } },
            { label: "←", fn: () => setCol((c) => Math.max(0, c - 1)) },
            { label: "↓", fn: () => setRow((r) => Math.min(lines.length - 1, r + 1)) },
            { label: "↑", fn: () => setRow((r) => Math.max(0, r - 1)) },
            { label: "→", fn: () => setCol((c) => Math.min((lines[row]?.length ?? 0), c + 1)) },
          ].map((btn) => (
            <button
              key={btn.label}
              type="button"
              onMouseDown={(e) => e.preventDefault()}
              onClick={(e) => {
                e.stopPropagation();
                btn.fn();
              }}
              className="px-2.5 py-1 rounded bg-slate-800 active:bg-sky-500 active:text-slate-950 text-slate-200 font-semibold shrink-0 cursor-pointer"
            >
              {btn.label}
            </button>
          ))}
        </div>
      )}
    </div>
  );
};

export const TerminalEditor: React.FC<TerminalEditorProps> = (props) => {
  if (props.editor.kind === "vim") {
    return <VimTerminalEditor {...props} />;
  }
  return <NanoTerminalEditor {...props} />;
};
