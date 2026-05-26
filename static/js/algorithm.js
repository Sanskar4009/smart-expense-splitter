function clearSvg(svg) {
  while (svg.firstChild) svg.removeChild(svg.firstChild);
}

function createSvgEl(tag, attrs) {
  const el = document.createElementNS("http://www.w3.org/2000/svg", tag);
  if (attrs) {
    Object.keys(attrs).forEach((k) => el.setAttribute(k, attrs[k]));
  }
  return el;
}

function renderDebtGraph(members, edges) {
  const svg = document.getElementById("debtGraphSvg");
  if (!svg) return;
  clearSvg(svg);

  const width = 900;
  const height = 420;
  const cx = width / 2;
  const cy = height / 2;
  const radius = Math.min(width, height) * 0.33;

  const nodeCount = members.length;
  const angles = members.map((_, i) => (2 * Math.PI * i) / Math.max(1, nodeCount));

  // Arrow marker.
  const defs = createSvgEl("defs");
  const marker = createSvgEl("marker", {
    id: "arrowHead",
    viewBox: "0 0 10 10",
    refX: "9",
    refY: "5",
    markerWidth: "7",
    markerHeight: "7",
    orient: "auto-start-reverse",
  });
  marker.appendChild(createSvgEl("path", { d: "M 0 0 L 10 5 L 0 10 z", fill: "rgba(99,102,241,0.95)" }));
  defs.appendChild(marker);
  svg.appendChild(defs);

  // Nodes
  const nodePos = {};
  members.forEach((m, idx) => {
    const a = angles[idx] - Math.PI / 2;
    const x = cx + radius * Math.cos(a);
    const y = cy + radius * Math.sin(a);
    nodePos[m.id] = { x, y };

    const glow = createSvgEl("circle", {
      cx: x,
      cy: y,
      r: "28",
      fill: "rgba(99,102,241,0.12)",
    });
    glow.classList.add("node-glow");
    svg.appendChild(glow);

    const circle = createSvgEl("circle", {
      cx: x,
      cy: y,
      r: "18",
      fill: "rgba(255,255,255,0.12)",
      stroke: "rgba(99,102,241,0.45)",
      "stroke-width": "2",
    });
    svg.appendChild(circle);

    const text = createSvgEl("text", {
      x: x,
      y: y + 5,
      "text-anchor": "middle",
      "font-size": "11",
      "font-weight": "800",
      fill: "rgba(229,231,235,0.95)",
      "font-family": "Inter, system-ui, sans-serif",
    });
    const name = (m.name || "").trim();
    const initials = name
      .split(/\s+/)
      .filter(Boolean)
      .slice(0, 2)
      .map((p) => p[0].toUpperCase())
      .join("");
    text.textContent = initials || "?";
    svg.appendChild(text);
  });

  // Edges
  const maxAmount = edges.reduce((acc, e) => Math.max(acc, Number(e.amount) || 0), 0);
  edges.forEach((e) => {
    const from = nodePos[e.from];
    const to = nodePos[e.to];
    if (!from || !to) return;

    const dx = to.x - from.x;
    const dy = to.y - from.y;
    const dist = Math.sqrt(dx * dx + dy * dy) || 1;

    // Trim line so it doesn't overlap nodes.
    const pad = 22;
    const sx = from.x + (dx / dist) * pad;
    const sy = from.y + (dy / dist) * pad;
    const tx = to.x - (dx / dist) * pad;
    const ty = to.y - (dy / dist) * pad;

    const amount = Number(e.amount) || 0;
    const widthScale = maxAmount > 0 ? amount / maxAmount : 0;
    const strokeW = 1.5 + widthScale * 3.2;
    const midx = (sx + tx) / 2;
    const midy = (sy + ty) / 2;

    const line = createSvgEl("line", {
      x1: sx,
      y1: sy,
      x2: tx,
      y2: ty,
      stroke: "rgba(99,102,241,0.45)",
      "stroke-width": String(strokeW),
      "marker-end": "url(#arrowHead)",
      "stroke-linecap": "round",
    });
    svg.appendChild(line);

    const label = createSvgEl("text", {
      x: midx,
      y: midy - 6,
      "text-anchor": "middle",
      "font-size": "10",
      "font-weight": "800",
      fill: "rgba(99,102,241,0.95)",
      "font-family": "Inter, system-ui, sans-serif",
    });
    label.textContent = `₹ ${amount.toFixed(2)}`;
    svg.appendChild(label);
  });
}

function renderOptimizedTransfers(transfers) {
  const root = document.getElementById("optimizedTransfers");
  if (!root) return;
  root.innerHTML = "";

  if (!transfers || transfers.length === 0) {
    root.innerHTML = `
      <div class="empty-state" style="margin:0; padding:14px;">
        <div class="empty-icon"><i class="fa-solid fa-arrows-left-right"></i></div>
        <div>No optimized transfers yet. Click <b>Optimize Cash Flow</b>.</div>
      </div>
    `;
    return;
  }

  transfers.forEach((t) => {
    const row = document.createElement("div");
    row.className = "optimized-item";
    row.innerHTML = `
      <div>
        <strong>${escapeHtml(t.debtor_name || "Unknown")}</strong>
        <span class="muted"> pays </span>
        <strong>${escapeHtml(t.creditor_name || "Unknown")}</strong>
      </div>
      <div style="font-weight:900;">₹ ${Number(t.amount).toFixed(2)}</div>
    `;
    root.appendChild(row);
  });
}

function escapeHtml(str) {
  return String(str || "").replace(/[&<>"']/g, (m) => {
    const map = { "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#039;" };
    return map[m] || m;
  });
}

document.addEventListener("DOMContentLoaded", () => {
  const payload = window.__OPTIMIZE_DATA__ || { members: [], edges: [] };
  const members = payload.members || [];
  const edges = payload.edges || [];

  renderDebtGraph(members, edges);
  renderOptimizedTransfers([]);

  const btn = document.getElementById("optimizeBtn");
  if (!btn) return;

  btn.addEventListener("click", async () => {
    try {
      showLoader();
      const r = await fetch("/api/optimize", { method: "POST" });
      const data = await r.json();
      hideLoader();

      if (!data.ok) {
        showToast("error", data.message || "Optimization failed.");
        return;
      }

      showToast("success", data.message || "Optimization completed.");
      renderOptimizedTransfers(data.optimized_transfers || []);
      renderDebtGraph(members, data.remaining_edges || []);
    } catch (e) {
      hideLoader();
      showToast("error", "Could not optimize right now. Please retry.");
    }
  });
});

