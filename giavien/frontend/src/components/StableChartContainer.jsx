import { cloneElement, useLayoutEffect, useRef, useState } from "react";

// Recharts 2's ResponsiveContainer `debounce` prop throttles updates. Wait for
// the last resize instead, so charts do not redraw throughout a layout change.
export default function StableChartContainer({
  children,
  height,
  delay = 120,
}) {
  const containerRef = useRef(null);
  const [width, setWidth] = useState(0);

  useLayoutEffect(() => {
    const container = containerRef.current;
    let timer;
    const commit = (nextWidth) => {
      const rounded = Math.floor(nextWidth);
      if (rounded > 0)
        setWidth((current) => (current === rounded ? current : rounded));
    };

    // Measure immediately on mount; debounce subsequent changes only.
    commit(container.getBoundingClientRect().width);
    const observer = new ResizeObserver(([entry]) => {
      clearTimeout(timer);
      timer = setTimeout(() => commit(entry.contentRect.width), delay);
    });
    observer.observe(container);

    return () => {
      observer.disconnect();
      clearTimeout(timer);
    };
  }, [delay]);

  return (
    <div
      ref={containerRef}
      className="stable-chart-container"
      style={{ height }}
    >
      {width > 0 ? cloneElement(children, { width, height }) : null}
    </div>
  );
}
