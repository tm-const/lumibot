import { useEffect, useRef, useState } from "react";
import type { Data, Layout } from "plotly.js";
import Plotly from "plotly.js-strict-dist-min";
export type Trace = Data;
export default function Chart({
  data,
  title,
  height = 300,
  layout = {},
}: {
  data: Trace[];
  title: string;
  height?: number;
  layout?: Partial<Layout>;
}) {
  const ref = useRef<HTMLDivElement>(null);
  const [error, setError] = useState("");
  useEffect(() => {
    const element = ref.current;
    if (!element) return;
    let disposed = false;
    const dark = document.documentElement.dataset.theme !== "light";
    Plotly.react(
      element,
      data,
      {
        paper_bgcolor: "transparent",
        plot_bgcolor: "transparent",
        font: {
          family: "system-ui, sans-serif",
          color: dark ? "#a9b9cd" : "#3c4b60",
          size: 11,
        },
        margin: { t: 24, b: 42, l: 58, r: 22 },
        height,
        showlegend: data.length > 1,
        legend: { orientation: "h", y: 1.13, x: 0 },
        ...layout,
        xaxis: {
          gridcolor: dark ? "#1b2a3c" : "#e5eaf1",
          automargin: true,
          ...layout.xaxis,
        },
        yaxis: {
          gridcolor: dark ? "#1b2a3c" : "#e5eaf1",
          automargin: true,
          ...layout.yaxis,
        },
      },
      {
        responsive: true,
        displaylogo: false,
        modeBarButtonsToRemove: ["toImage", "sendDataToCloud"],
      },
    ).catch((err: unknown) => {
      if (!disposed)
        setError(err instanceof Error ? err.message : "Chart failed");
    });
    const observer = new ResizeObserver(() => Plotly.Plots.resize(element));
    observer.observe(element);
    return () => {
      disposed = true;
      observer.disconnect();
      Plotly.purge(element);
    };
  }, [data, height, layout]);
  return (
    <div className="chart-wrap" role="figure" aria-label={title}>
      {error ? <p role="alert">Chart unavailable: {error}</p> : null}
      <div ref={ref} />
    </div>
  );
}
