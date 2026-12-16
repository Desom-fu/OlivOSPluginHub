import { useEffect, useMemo, useRef, useState } from "react";

const PARTICLE_TINTS = ["blue", "cyan", "violet"];

function prefersReducedMotion() {
  return typeof window !== "undefined" &&
    typeof window.matchMedia === "function" &&
    window.matchMedia("(prefers-reduced-motion: reduce)").matches;
}

export function AmbientBackground() {
  const particles = useMemo(
    () =>
      Array.from({ length: 18 }, (_, index) => {
        const seed = (index + 1) * 12.9898;
        const rand = (offset) => {
          const value = Math.sin(seed + offset) * 43758.5453;
          return value - Math.floor(value);
        };
        return {
          id: index,
          left: 4 + rand(1.1) * 92,
          size: 3 + rand(2.3) * 5,
          duration: 16 + rand(3.7) * 18,
          delay: rand(4.9) * 24,
          tint: PARTICLE_TINTS[index % PARTICLE_TINTS.length],
          opacity: 0.35 + rand(5.3) * 0.45,
        };
      }),
    []
  );

  return (
    <>
      <div className="ambient-aurora" aria-hidden="true" />
      <div className="ambient-particles" aria-hidden="true">
        {particles.map((particle) => (
          <span
            key={particle.id}
            className={`ambient-particle tint-${particle.tint}`}
            style={{
              left: `${particle.left}%`,
              width: `${particle.size}px`,
              height: `${particle.size}px`,
              opacity: particle.opacity,
              animationDuration: `${particle.duration}s`,
              animationDelay: `-${particle.delay}s`,
            }}
          />
        ))}
      </div>
    </>
  );
}

export function ScrollProgress() {
  const [progress, setProgress] = useState(0);

  useEffect(() => {
    let frame = 0;
    const update = () => {
      frame = 0;
      const doc = document.documentElement;
      const max = doc.scrollHeight - window.innerHeight;
      setProgress(max > 0 ? Math.min(1, Math.max(0, window.scrollY / max)) : 0);
    };
    const schedule = () => {
      if (!frame) frame = window.requestAnimationFrame(update);
    };
    update();
    window.addEventListener("scroll", schedule, { passive: true });
    window.addEventListener("resize", schedule);
    return () => {
      if (frame) window.cancelAnimationFrame(frame);
      window.removeEventListener("scroll", schedule);
      window.removeEventListener("resize", schedule);
    };
  }, []);

  return (
    <div
      className="progress-bar"
      style={{ width: `${(progress * 100).toFixed(2)}%` }}
      aria-hidden="true"
    />
  );
}

export function PageScrollbar() {
  const trackRef = useRef(null);
  const thumbRef = useRef(null);

  useEffect(() => {
    const root = document.documentElement;
    const track = trackRef.current;
    const thumb = thumbRef.current;
    if (!track || !thumb) return undefined;

    let frame = 0;
    let hideTimer = 0;
    let near = false;
    let thumbHeight = 0;

    const update = () => {
      frame = 0;
      const scrollHeight = root.scrollHeight;
      const clientHeight = window.innerHeight;
      if (scrollHeight <= clientHeight + 1) {
        root.classList.remove("is-scrolling", "is-near", "is-dragging");
        return;
      }
      const trackHeight = track.clientHeight || clientHeight;
      thumbHeight = Math.max(36, Math.round((clientHeight / scrollHeight) * trackHeight));
      const maxTop = Math.max(0, trackHeight - thumbHeight);
      const maxScroll = Math.max(1, scrollHeight - clientHeight);
      const top = Math.min(1, Math.max(0, window.scrollY / maxScroll)) * maxTop;
      thumb.style.height = `${thumbHeight}px`;
      thumb.style.transform = `translate3d(0, ${top}px, 0)`;
    };

    const schedule = () => {
      if (!frame) frame = window.requestAnimationFrame(update);
    };

    const showScrolling = () => {
      root.classList.add("is-scrolling");
      window.clearTimeout(hideTimer);
      hideTimer = window.setTimeout(() => {
        root.classList.remove("is-scrolling");
      }, 900);
    };

    const onScroll = () => {
      schedule();
      showScrolling();
    };
    const onResize = () => schedule();

    const onPointerMove = (event) => {
      const isNear = window.innerWidth - event.clientX <= 96;
      if (isNear !== near) {
        near = isNear;
        root.classList.toggle("is-near", near);
        schedule();
      }
    };
    const onPointerLeave = () => {
      near = false;
      root.classList.remove("is-near");
    };

    const onTrackPointerDown = (event) => {
      if (event.pointerType === "mouse" && event.button !== 0) return;
      const scrollHeight = root.scrollHeight;
      const clientHeight = window.innerHeight;
      const maxScroll = Math.max(1, scrollHeight - clientHeight);
      if (maxScroll <= 1) return;
      const trackHeight = track.clientHeight || clientHeight;
      const thumbHeightNow = thumb.getBoundingClientRect().height || thumbHeight || 36;
      const maxTop = Math.max(1, trackHeight - thumbHeightNow);
      const rect = track.getBoundingClientRect();
      const pointerY = event.clientY - rect.top;
      const currentTop = (window.scrollY / maxScroll) * maxTop;
      let dragOffset = pointerY - currentTop;
      const clickingThumb = dragOffset >= 0 && dragOffset <= thumbHeightNow;
      // 页面全局启用了 scroll-behavior: smooth，拖动期间必须临时关闭，否则滚动会延迟追赶，看起来像拖不动
      const previousScrollBehavior = root.style.scrollBehavior;
      root.style.scrollBehavior = "auto";
      if (!clickingThumb) {
        // 点击轨道空白处：直接跳到对应位置，并把拖动热点设在滑块中心
        dragOffset = thumbHeightNow / 2;
        const ratio = Math.max(0, Math.min(1, (pointerY - dragOffset) / maxTop));
        window.scrollTo(0, ratio * maxScroll);
      }
      root.classList.add("is-dragging");
      event.preventDefault();
      try {
        track.setPointerCapture(event.pointerId);
      } catch (_error) {
        // 旧浏览器不支持 pointer capture 时仍可通过 document 事件拖动
      }

      const onMove = (moveEvent) => {
        const y = moveEvent.clientY - rect.top;
        const ratio = Math.max(0, Math.min(1, (y - dragOffset) / maxTop));
        window.scrollTo(0, ratio * maxScroll);
      };
      const onUp = (upEvent) => {
        root.style.scrollBehavior = previousScrollBehavior;
        root.classList.remove("is-dragging");
        try {
          track.releasePointerCapture(upEvent.pointerId);
        } catch (_error) {
          // ignore
        }
        document.removeEventListener("pointermove", onMove);
        document.removeEventListener("pointerup", onUp);
        document.removeEventListener("pointercancel", onUp);
        schedule();
      };
      document.addEventListener("pointermove", onMove);
      document.addEventListener("pointerup", onUp);
      document.addEventListener("pointercancel", onUp);
    };

    let resizeObserver = null;
    if (typeof ResizeObserver === "function") {
      resizeObserver = new ResizeObserver(() => schedule());
      resizeObserver.observe(document.body);
    }

    window.addEventListener("scroll", onScroll, { passive: true });
    window.addEventListener("resize", onResize);
    document.addEventListener("pointermove", onPointerMove, { passive: true });
    document.documentElement.addEventListener("pointerleave", onPointerLeave);
    track.addEventListener("pointerdown", onTrackPointerDown);
    update();

    return () => {
      if (frame) window.cancelAnimationFrame(frame);
      window.clearTimeout(hideTimer);
      window.removeEventListener("scroll", onScroll);
      window.removeEventListener("resize", onResize);
      document.removeEventListener("pointermove", onPointerMove);
      document.documentElement.removeEventListener("pointerleave", onPointerLeave);
      track.removeEventListener("pointerdown", onTrackPointerDown);
      if (resizeObserver) resizeObserver.disconnect();
      root.classList.remove("is-scrolling", "is-near", "is-dragging");
    };
  }, []);

  return (
    <div ref={trackRef} className="page-scrollbar-track" aria-hidden="true">
      <div ref={thumbRef} className="page-scrollbar-thumb" />
    </div>
  );
}

export function CursorGlow() {
  const glowRef = useRef(null);
  const dotRef = useRef(null);

  useEffect(() => {
    if (prefersReducedMotion()) return undefined;
    if (!window.matchMedia || !window.matchMedia("(pointer: fine)").matches) return undefined;
    const glow = glowRef.current;
    const dot = dotRef.current;
    if (!glow || !dot) return undefined;

    let targetX = window.innerWidth / 2;
    let targetY = window.innerHeight / 2;
    let glowX = targetX;
    let glowY = targetY;
    let dotX = targetX;
    let dotY = targetY;
    let visible = false;
    let frame = 0;

    const onMove = (event) => {
      targetX = event.clientX;
      targetY = event.clientY;
      if (!visible) {
        visible = true;
        glow.style.opacity = "1";
        dot.style.opacity = "1";
      }
    };
    const onLeave = () => {
      visible = false;
      glow.style.opacity = "0";
      dot.style.opacity = "0";
    };
    const tick = () => {
      glowX += (targetX - glowX) * 0.12;
      glowY += (targetY - glowY) * 0.12;
      dotX += (targetX - dotX) * 0.4;
      dotY += (targetY - dotY) * 0.4;
      glow.style.transform = `translate3d(${glowX}px, ${glowY}px, 0)`;
      dot.style.transform = `translate3d(${dotX}px, ${dotY}px, 0)`;
      frame = window.requestAnimationFrame(tick);
    };
    document.addEventListener("pointermove", onMove, { passive: true });
    document.addEventListener("pointerleave", onLeave);
    frame = window.requestAnimationFrame(tick);
    return () => {
      window.cancelAnimationFrame(frame);
      document.removeEventListener("pointermove", onMove);
      document.removeEventListener("pointerleave", onLeave);
    };
  }, []);

  return (
    <>
      <div ref={glowRef} className="cursor-glow" aria-hidden="true" />
      <div ref={dotRef} className="cursor-dot" aria-hidden="true" />
    </>
  );
}

function createRipple(target, event) {
  const rect = target.getBoundingClientRect();
  const size = Math.max(rect.width, rect.height) * 1.2;
  const ripple = document.createElement("span");
  ripple.className = "ripple";
  ripple.style.width = `${size}px`;
  ripple.style.height = `${size}px`;
  ripple.style.left = `${event.clientX - rect.left - size / 2}px`;
  ripple.style.top = `${event.clientY - rect.top - size / 2}px`;
  target.appendChild(ripple);
  window.setTimeout(() => ripple.remove(), 650);
}

function createBurst(event) {
  const colors = ["#9bddFa", "#22d3ff", "#ffffff"];
  for (let index = 0; index < 8; index += 1) {
    const particle = document.createElement("span");
    particle.className = "burst-particle";
    const angle = (Math.PI * 2 * index) / 8 + (Math.random() - 0.5) * 0.5;
    const distance = 26 + Math.random() * 30;
    particle.style.left = `${event.clientX}px`;
    particle.style.top = `${event.clientY}px`;
    particle.style.background = colors[index % colors.length];
    particle.style.setProperty("--dx", `${Math.cos(angle) * distance}px`);
    particle.style.setProperty("--dy", `${Math.sin(angle) * distance}px`);
    document.body.appendChild(particle);
    window.setTimeout(() => particle.remove(), 800);
  }
}

export function useInteractionEffects() {
  useEffect(() => {
    const reduce = prefersReducedMotion();

    const onClick = (event) => {
      if (!(event.target instanceof Element)) return;
      const target = event.target.closest(".btn, .category-chip, .filter-chip");
      if (!target) return;
      if (reduce) return;
      createRipple(target, event);
      if (target.matches(".btn-primary, .category-chip")) createBurst(event);
    };

    const onPointerMove = (event) => {
      if (!(event.target instanceof Element)) return;
      const target = event.target.closest("[data-spotlight]");
      if (!target) return;
      const rect = target.getBoundingClientRect();
      if (!rect.width || !rect.height) return;
      target.style.setProperty("--mx", `${((event.clientX - rect.left) / rect.width) * 100}%`);
      target.style.setProperty("--my", `${((event.clientY - rect.top) / rect.height) * 100}%`);
    };

    document.addEventListener("click", onClick);
    document.addEventListener("pointermove", onPointerMove, { passive: true });
    return () => {
      document.removeEventListener("click", onClick);
      document.removeEventListener("pointermove", onPointerMove);
    };
  }, []);
}
