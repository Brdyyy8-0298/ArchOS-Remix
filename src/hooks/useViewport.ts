import { useEffect, useState } from "react";

export interface ViewportInfo {
  width: number;
  height: number;
  visualHeight: number;
  isMobile: boolean; // < 600px
  isTablet: boolean; // 600px - 1023px
  isDesktop: boolean; // >= 1024px
  isCompact: boolean; // < 1024px
  isPortrait: boolean;
  isTouch: boolean;
  keyboardOpen: boolean;
}

function readViewport(): ViewportInfo {
  if (typeof window === "undefined") {
    return {
      width: 1280,
      height: 800,
      visualHeight: 800,
      isMobile: false,
      isTablet: false,
      isDesktop: true,
      isCompact: false,
      isPortrait: false,
      isTouch: false,
      keyboardOpen: false,
    };
  }
  const width = window.innerWidth;
  const height = window.innerHeight;
  const vv = window.visualViewport;
  const visualHeight = vv ? Math.round(vv.height) : height;
  const isMobile = width < 600;
  const isTablet = width >= 600 && width < 1024;
  const isDesktop = width >= 1024;
  const isTouch =
    window.matchMedia?.("(pointer: coarse)").matches ||
    "ontouchstart" in window ||
    navigator.maxTouchPoints > 0;
  const keyboardOpen = vv ? height - vv.height > 120 : false;
  return {
    width,
    height,
    visualHeight,
    isMobile,
    isTablet,
    isDesktop,
    isCompact: !isDesktop,
    isPortrait: height >= width,
    isTouch,
    keyboardOpen,
  };
}

export function useViewport(): ViewportInfo {
  const [info, setInfo] = useState<ViewportInfo>(readViewport);

  useEffect(() => {
    let rafId = 0;
    const schedule = () => {
      if (rafId) cancelAnimationFrame(rafId);
      rafId = requestAnimationFrame(() => {
        rafId = 0;
        setInfo((prev) => {
          const next = readViewport();
          if (
            prev.width === next.width &&
            prev.height === next.height &&
            prev.visualHeight === next.visualHeight &&
            prev.isTouch === next.isTouch &&
            prev.keyboardOpen === next.keyboardOpen
          ) {
            return prev;
          }
          return next;
        });
      });
    };

    window.addEventListener("resize", schedule, { passive: true });
    window.addEventListener("orientationchange", schedule, { passive: true });
    const vv = window.visualViewport;
    vv?.addEventListener("resize", schedule, { passive: true });

    return () => {
      if (rafId) cancelAnimationFrame(rafId);
      window.removeEventListener("resize", schedule);
      window.removeEventListener("orientationchange", schedule);
      vv?.removeEventListener("resize", schedule);
    };
  }, []);

  return info;
}
