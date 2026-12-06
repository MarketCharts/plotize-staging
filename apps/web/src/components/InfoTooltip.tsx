"use client";

import {
  type CSSProperties,
  useCallback,
  useEffect,
  useId,
  useLayoutEffect,
  useRef,
  useState,
} from "react";
import {createPortal} from "react-dom";

const VIEWPORT_GAP = 12;
const TRIGGER_GAP = 8;
const MAX_TOOLTIP_WIDTH = 320;

type TooltipPosition = {
  left: number;
  placement: "above" | "below";
  top: number;
  visible: boolean;
};

export function InfoTooltip({
  content,
  label = "More information",
}: {
  content: string;
  label?: string;
}) {
  const tooltipId = useId();
  const triggerRef = useRef<HTMLButtonElement>(null);
  const tooltipRef = useRef<HTMLSpanElement>(null);
  const [focused, setFocused] = useState(false);
  const [hovered, setHovered] = useState(false);
  const [pinned, setPinned] = useState(false);
  const [position, setPosition] = useState<TooltipPosition>({
    left: VIEWPORT_GAP,
    placement: "below",
    top: VIEWPORT_GAP,
    visible: false,
  });
  const open = focused || hovered || pinned;

  const positionTooltip = useCallback(() => {
    const trigger = triggerRef.current;
    const tooltip = tooltipRef.current;
    if (!trigger || !tooltip) return;

    const viewportWidth = document.documentElement.clientWidth;
    const viewportHeight = document.documentElement.clientHeight;
    const maximumWidth = Math.min(
      MAX_TOOLTIP_WIDTH,
      viewportWidth - VIEWPORT_GAP * 2,
    );
    tooltip.style.maxWidth = `${maximumWidth}px`;
    const triggerBox = trigger.getBoundingClientRect();
    const tooltipBox = tooltip.getBoundingClientRect();
    const centeredLeft =
      triggerBox.left + triggerBox.width / 2 - tooltipBox.width / 2;
    const left = Math.min(
      Math.max(centeredLeft, VIEWPORT_GAP),
      Math.max(VIEWPORT_GAP, viewportWidth - tooltipBox.width - VIEWPORT_GAP),
    );
    const below = triggerBox.bottom + TRIGGER_GAP;
    const above = triggerBox.top - tooltipBox.height - TRIGGER_GAP;
    const useAbove =
      below + tooltipBox.height > viewportHeight - VIEWPORT_GAP &&
      above >= VIEWPORT_GAP;
    const preferredTop = useAbove ? above : below;
    const top = Math.min(
      Math.max(preferredTop, VIEWPORT_GAP),
      Math.max(VIEWPORT_GAP, viewportHeight - tooltipBox.height - VIEWPORT_GAP),
    );

    setPosition({
      left,
      placement: useAbove ? "above" : "below",
      top,
      visible: true,
    });
  }, []);

  useLayoutEffect(() => {
    if (!open) {
      setPosition((current) => ({...current, visible: false}));
      return;
    }
    positionTooltip();
  }, [content, open, positionTooltip]);

  useEffect(() => {
    if (!open) return;
    const reposition = () => positionTooltip();
    window.addEventListener("resize", reposition);
    window.addEventListener("scroll", reposition, true);
    return () => {
      window.removeEventListener("resize", reposition);
      window.removeEventListener("scroll", reposition, true);
    };
  }, [open, positionTooltip]);

  useEffect(() => {
    if (!pinned) return;
    const closeOutside = (event: PointerEvent) => {
      if (!triggerRef.current?.contains(event.target as Node)) setPinned(false);
    };
    document.addEventListener("pointerdown", closeOutside);
    return () => document.removeEventListener("pointerdown", closeOutside);
  }, [pinned]);

  const tooltipStyle: CSSProperties = {
    left: position.left,
    top: position.top,
    visibility: position.visible ? "visible" : "hidden",
  };

  return <span className="info-tooltip">
    <button
      aria-describedby={open ? tooltipId : undefined}
      aria-expanded={open}
      aria-label={label}
      className="info-tooltip-trigger"
      onBlur={() => setFocused(false)}
      onClick={() => setPinned((value) => !value)}
      onFocus={() => setFocused(true)}
      onKeyDown={(event) => {
        if (event.key === "Escape") {
          setFocused(false);
          setHovered(false);
          setPinned(false);
          event.preventDefault();
        }
      }}
      onMouseEnter={() => setHovered(true)}
      onMouseLeave={() => setHovered(false)}
      ref={triggerRef}
      type="button"
    >i</button>
    {open && typeof document !== "undefined" ? createPortal(
      <span
        className="info-tooltip-bubble"
        data-placement={position.placement}
        id={tooltipId}
        ref={tooltipRef}
        role="tooltip"
        style={tooltipStyle}
      >{content}</span>,
      document.body,
    ) : null}
  </span>;
}
