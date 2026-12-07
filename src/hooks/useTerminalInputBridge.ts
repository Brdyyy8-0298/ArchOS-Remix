import { useEffect, useRef } from "react";

export interface TerminalInputBridgeHandlers {
  onText: (text: string) => void;
  onPaste: (text: string) => void;
  onEnter: () => void;
  onBackspace: () => void;
  onDelete: () => void;
  /**
   * Handle non-text keys (Ctrl/Alt shortcuts, Tab, Escape, Arrow*, Home, End, PageUp, PageDown).
   * Return true if the key was handled (preventDefault + stopPropagation will be applied).
   */
  onSpecialKey: (e: KeyboardEvent) => boolean;
  /**
   * Optional callback for live IME composition preview text (empty string when not composing).
   */
  onComposingChange?: (text: string) => void;
  /**
   * Optional sticky mobile Ctrl latch check.
   */
  isCtrlArmed?: () => boolean;
  /**
   * Called when sticky Ctrl latch is active and a single character is typed.
   * Return true if consumed.
   */
  onCtrlArmedChar?: (ch: string) => boolean;
  /**
   * Whether the input bridge is currently active. Defaults to true.
   */
  enabled?: boolean;
}

type HandledKeyKind = "Enter" | "Backspace" | "Delete" | "CtrlChar" | null;

/**
 * Pure state-machine factory that enforces a single authoritative input pipeline
 * for both physical desktop keyboards and mobile virtual keyboards (Gboard, Samsung, iOS).
 *
 * Zero arbitrary time-based debouncing: duplicate suppression is strictly derived from
 * the DOM event phase chain (keydown -> beforeinput -> input -> keyup) and IME composition state.
 */
export function createTerminalInputProcessor(getHandlers: () => TerminalInputBridgeHandlers) {
  let composing = false;
  let handledKey: HandledKeyKind = null;
  let handledBeforeInput: HandledKeyKind = null;
  let lastCommittedComp: string | null = null;

  const isEnabled = () => getHandlers().enabled !== false;

  const resetPhase = () => {
    handledKey = null;
    handledBeforeInput = null;
  };

  const clearInputEl = (el: HTMLTextAreaElement | HTMLInputElement | null) => {
    if (el && el.value !== "") {
      el.value = "";
    }
  };

  const emitCommittedText = (raw: string) => {
    if (!raw) return;
    const h = getHandlers();
    if (h.isCtrlArmed?.() && h.onCtrlArmedChar) {
      const last = raw[raw.length - 1];
      if (h.onCtrlArmedChar(last)) {
        return;
      }
    }
    const normalized = raw.replace(/\r\n/g, "\n").replace(/\r/g, "\n");
    if (normalized === "\n") {
      h.onEnter();
      return;
    }
    if (normalized.includes("\n")) {
      h.onPaste(normalized);
      return;
    }
    h.onText(normalized);
  };

  const onKeyDown = (e: KeyboardEvent) => {
    if (!isEnabled()) return;
    // Allow XFCE desktop global shortcuts (Alt+F1/F2/F4/F10, Alt+Tab, Ctrl+Alt+T/Arrows) to reach window
    if (
      e.altKey &&
      (/^F\d+$/.test(e.key) ||
        e.key === "Tab" ||
        (e.ctrlKey && (e.key.toLowerCase() === "t" || e.key === "ArrowLeft" || e.key === "ArrowRight")))
    ) {
      return;
    }
    // Always isolate terminal key events from ancestor handlers
    e.stopPropagation();
    resetPhase();
    lastCommittedComp = null;

    if (e.metaKey) return;

    const isImeKey =
      composing ||
      e.isComposing ||
      e.key === "Process" ||
      e.key === "Unidentified" ||
      e.keyCode === 229;

    if (isImeKey) {
      return;
    }

    const h = getHandlers();

    if (e.key === "Enter") {
      e.preventDefault();
      handledKey = "Enter";
      h.onEnter();
      return;
    }

    if (e.key === "Backspace") {
      e.preventDefault();
      handledKey = "Backspace";
      h.onBackspace();
      return;
    }

    if (e.key === "Delete") {
      e.preventDefault();
      handledKey = "Delete";
      h.onDelete();
      return;
    }

    // Sticky mobile Ctrl latch combined with a real physical/virtual key
    if (h.isCtrlArmed?.() && h.onCtrlArmedChar && e.key.length === 1 && !e.ctrlKey && !e.altKey) {
      e.preventDefault();
      handledKey = "CtrlChar";
      if (!h.onCtrlArmedChar(e.key)) {
        h.onText(e.key);
      }
      return;
    }

    // Special keys & Ctrl/Alt shortcuts (Tab, Esc, Arrows, Home, End, Ctrl+C/L/D/etc.)
    if (h.onSpecialKey(e)) {
      e.preventDefault();
      return;
    }

    // Printable characters intentionally flow through the native input / composition pipeline
    // so desktop shift/dead-keys and mobile IME/autocorrect share ONE single insertion path.
  };

  const onBeforeInput = (e: InputEvent) => {
    if (!isEnabled()) return;
    e.stopPropagation();

    if (composing || e.isComposing) {
      return;
    }

    const h = getHandlers();
    const type = e.inputType;

    if (type === "deleteContentBackward") {
      e.preventDefault();
      if (handledKey === "Backspace") {
        // Already executed in keydown; consume marker so subsequent repeats still work
        handledKey = null;
        handledBeforeInput = "Backspace";
        return;
      }
      handledBeforeInput = "Backspace";
      h.onBackspace();
      return;
    }

    if (type === "deleteContentForward") {
      e.preventDefault();
      if (handledKey === "Delete") {
        handledKey = null;
        handledBeforeInput = "Delete";
        return;
      }
      handledBeforeInput = "Delete";
      h.onDelete();
      return;
    }

    if (type === "insertLineBreak" || type === "insertParagraph") {
      e.preventDefault();
      if (handledKey === "Enter") {
        // Already executed in keydown; mark handledBeforeInput so any synthetic input("\n") is dropped
        handledKey = null;
        handledBeforeInput = "Enter";
        return;
      }
      handledBeforeInput = "Enter";
      h.onEnter();
      return;
    }

    if (type === "insertText" && handledKey === "CtrlChar") {
      e.preventDefault();
      handledKey = null;
      handledBeforeInput = "CtrlChar";
      return;
    }

    // Some Android keyboards emit insertText with data === "\n" for Enter
    if (type === "insertText" && (e.data === "\n" || e.data === "\r")) {
      e.preventDefault();
      if (handledKey === "Enter") {
        handledKey = null;
        handledBeforeInput = "Enter";
        return;
      }
      handledBeforeInput = "Enter";
      h.onEnter();
      return;
    }
  };

  const onCompositionStart = (e: CompositionEvent) => {
    if (!isEnabled()) return;
    e.stopPropagation();
    composing = true;
    lastCommittedComp = null;
    resetPhase();
    getHandlers().onComposingChange?.(e.data || "");
  };

  const onCompositionUpdate = (e: CompositionEvent) => {
    if (!isEnabled()) return;
    e.stopPropagation();
    composing = true;
    const target = e.target as HTMLTextAreaElement | HTMLInputElement | null;
    getHandlers().onComposingChange?.(target?.value ?? e.data ?? "");
  };

  const onCompositionEnd = (e: CompositionEvent) => {
    if (!isEnabled()) return;
    e.stopPropagation();
    composing = false;
    const h = getHandlers();
    h.onComposingChange?.("");
    const target = e.target as HTMLTextAreaElement | HTMLInputElement | null;
    const committed = target?.value || e.data || "";
    clearInputEl(target);
    if (committed) {
      lastCommittedComp = committed;
      emitCommittedText(committed);
    }
  };

  const onInput = (e: Event) => {
    if (!isEnabled()) return;
    e.stopPropagation();
    const ie = e as InputEvent;
    const target = e.target as HTMLTextAreaElement | HTMLInputElement | null;

    if (composing || ie.isComposing) {
      getHandlers().onComposingChange?.(target?.value ?? "");
      return;
    }

    const inputType = ie.inputType || "";
    const val = target?.value ?? "";
    clearInputEl(target);

    if (inputType === "insertFromComposition" && lastCommittedComp !== null && val === lastCommittedComp) {
      lastCommittedComp = null;
      return;
    }
    lastCommittedComp = null;

    if (inputType === "deleteContentBackward") {
      if (handledKey === "Backspace" || handledBeforeInput === "Backspace") {
        handledKey = null;
        handledBeforeInput = null;
        return;
      }
      getHandlers().onBackspace();
      return;
    }

    if (inputType === "deleteContentForward") {
      if (handledKey === "Delete" || handledBeforeInput === "Delete") {
        handledKey = null;
        handledBeforeInput = null;
        return;
      }
      getHandlers().onDelete();
      return;
    }

    if (inputType === "insertLineBreak" || inputType === "insertParagraph" || val === "\n" || val === "\r") {
      if (handledKey === "Enter" || handledBeforeInput === "Enter") {
        handledKey = null;
        handledBeforeInput = null;
        return;
      }
      getHandlers().onEnter();
      return;
    }

    if (handledKey === "CtrlChar" || handledBeforeInput === "CtrlChar") {
      handledKey = null;
      handledBeforeInput = null;
      return;
    }

    if (inputType === "insertFromPaste") {
      // Handled by paste listener; only fallback if paste was not intercepted
      if (val) getHandlers().onPaste(val);
      return;
    }

    if (val) {
      emitCommittedText(val);
    }
  };

  const onKeyUp = (e: KeyboardEvent) => {
    e.stopPropagation();
    resetPhase();
  };

  const onPaste = (e: ClipboardEvent) => {
    if (!isEnabled()) return;
    e.stopPropagation();
    const pasted = e.clipboardData?.getData("text") ?? "";
    if (!pasted) return;
    e.preventDefault();
    const target = e.target as HTMLTextAreaElement | HTMLInputElement | null;
    clearInputEl(target);
    resetPhase();
    getHandlers().onPaste(pasted);
  };

  const onBlur = () => {
    composing = false;
    resetPhase();
    getHandlers().onComposingChange?.("");
  };

  return {
    onKeyDown,
    onBeforeInput,
    onCompositionStart,
    onCompositionUpdate,
    onCompositionEnd,
    onInput,
    onKeyUp,
    onPaste,
    onBlur,
  };
}

/**
 * Attaches the single authoritative native DOM event pipeline to a hidden `<textarea>` element.
 * Ensures proper cleanup across React renders and StrictMode double-mounts.
 */
export function useTerminalInputBridge(
  ref: React.RefObject<HTMLTextAreaElement | null>,
  handlers: TerminalInputBridgeHandlers
) {
  const handlersRef = useRef(handlers);
  handlersRef.current = handlers;

  useEffect(() => {
    const el = ref.current;
    if (!el) return;

    const proc = createTerminalInputProcessor(() => handlersRef.current);

    el.addEventListener("keydown", proc.onKeyDown);
    el.addEventListener("beforeinput", proc.onBeforeInput as EventListener);
    el.addEventListener("compositionstart", proc.onCompositionStart);
    el.addEventListener("compositionupdate", proc.onCompositionUpdate);
    el.addEventListener("compositionend", proc.onCompositionEnd);
    el.addEventListener("input", proc.onInput);
    el.addEventListener("keyup", proc.onKeyUp);
    el.addEventListener("paste", proc.onPaste);
    el.addEventListener("blur", proc.onBlur);

    return () => {
      el.removeEventListener("keydown", proc.onKeyDown);
      el.removeEventListener("beforeinput", proc.onBeforeInput as EventListener);
      el.removeEventListener("compositionstart", proc.onCompositionStart);
      el.removeEventListener("compositionupdate", proc.onCompositionUpdate);
      el.removeEventListener("compositionend", proc.onCompositionEnd);
      el.removeEventListener("input", proc.onInput);
      el.removeEventListener("keyup", proc.onKeyUp);
      el.removeEventListener("paste", proc.onPaste);
      el.removeEventListener("blur", proc.onBlur);
    };
  }, [ref, handlers.enabled]);
}
