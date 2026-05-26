/* Chart helpers for the fintech dashboard */

function baseChartOptions() {
  return {
    responsive: true,
    plugins: {
      legend: { labels: { color: "#9aa7b2" } },
      tooltip: {
        callbacks: {
          label: (ctx) => {
            const v = Number(ctx.raw) || 0;
            return `₹ ${v.toFixed(2)}`;
          },
        },
      },
    },
  };
}

function renderPieChart(canvasId, labels, values) {
  const canvas = document.getElementById(canvasId);
  if (!canvas || !window.Chart) return null;
  const ctx = canvas.getContext("2d");
  return new Chart(ctx, {
    type: "doughnut",
    data: {
      labels,
      datasets: [
        {
          data: values,
          backgroundColor: [
            "rgba(99, 102, 241, 0.55)",
            "rgba(34, 197, 94, 0.55)",
            "rgba(59, 130, 246, 0.55)",
            "rgba(236, 72, 153, 0.55)",
            "rgba(245, 158, 11, 0.55)",
            "rgba(148, 163, 184, 0.55)",
          ],
          borderColor: "rgba(255,255,255,0.4)",
          borderWidth: 1,
        },
      ],
    },
    options: baseChartOptions(),
  });
}

function renderLineChart(canvasId, labels, values) {
  const canvas = document.getElementById(canvasId);
  if (!canvas || !window.Chart) return null;
  const ctx = canvas.getContext("2d");
  return new Chart(ctx, {
    type: "line",
    data: {
      labels,
      datasets: [
        {
          label: "Expenses",
          data: values,
          borderColor: "rgba(99, 102, 241, 0.9)",
          backgroundColor: "rgba(99, 102, 241, 0.2)",
          tension: 0.35,
          fill: true,
          pointRadius: 4,
        },
      ],
    },
    options: {
      ...baseChartOptions(),
      scales: {
        x: { ticks: { color: "#9aa7b2" }, grid: { display: false } },
        y: {
          ticks: { color: "#9aa7b2", callback: (v) => `₹ ${v}` },
          grid: { color: "rgba(255,255,255,0.06)" },
        },
      },
    },
  });
}

