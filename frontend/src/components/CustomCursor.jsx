import React, { useEffect, useRef } from 'react';

/**
 * Optional difference-blend cursor for desktop devices with a fine pointer.
 * Adheres strictly to ui.md Section 7:
 * - Disabled on touch devices and if prefers-reduced-motion is true.
 * - Scales smoothly over interactive elements.
 */
export const CustomCursor = () => {
  const cursorRef = useRef(null);

  useEffect(() => {
    // Check for fine pointer (mouse) and no reduced motion preference
    const hasFinePointer = window.matchMedia('(pointer: fine)').matches;
    const prefersReducedMotion = window.matchMedia('(prefers-reduced-motion: reduce)').matches;

    if (!hasFinePointer || prefersReducedMotion) return;

    const cursor = cursorRef.current;
    if (!cursor) return;
    let frameId;

    const handleMouseMove = (event) => {
      cancelAnimationFrame(frameId);
      frameId = requestAnimationFrame(() => {
        const target = event.target;
        const isInteractive = Boolean(
          target.closest('button, a, [role="button"], input:not([type="text"]), select')
        );
        cursor.style.opacity = '1';
        cursor.style.transform = `translate3d(${event.clientX - 14}px, ${event.clientY - 14}px, 0) scale(${isInteractive ? 2.2 : 1})`;
      });
    };

    const handleMouseLeave = () => {
      cursor.style.opacity = '0';
    };

    window.addEventListener('mousemove', handleMouseMove);
    document.addEventListener('mouseleave', handleMouseLeave);

    return () => {
      cancelAnimationFrame(frameId);
      window.removeEventListener('mousemove', handleMouseMove);
      document.removeEventListener('mouseleave', handleMouseLeave);
    };
  }, []);

  return (
    <div
      ref={cursorRef}
      aria-hidden="true"
      className="fixed left-0 top-0 pointer-events-none z-[100] h-7 w-7 rounded-full bg-white mix-blend-difference opacity-0 transition-[opacity,transform] duration-150 ease-out will-change-transform"
    />
  );
};
