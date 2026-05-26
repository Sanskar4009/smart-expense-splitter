/* Global UI helpers for the fintech dashboard */

function $(selector) {
  return document.querySelector(selector);
}

function showLoader() {
  const overlay = $("#loadingOverlay");
  if (overlay) overlay.classList.remove("hidden");
}

function hideLoader() {
  const overlay = $("#loadingOverlay");
  if (overlay) overlay.classList.add("hidden");
}

function toastIcon(type) {
  switch (type) {
    case "success":
      return '<i class="fa-solid fa-check"></i>';
    case "error":
      return '<i class="fa-solid fa-triangle-exclamation"></i>';
    case "info":
    default:
      return '<i class="fa-solid fa-circle-info"></i>';
  }
}

function toastTitle(type) {
  switch (type) {
    case "success":
      return "Success";
    case "error":
      return "Error";
    case "info":
    default:
      return "Info";
  }
}

function showToast(type, message, timeoutMs = 3200) {
  const container = $("#toastContainer");
  if (!container) return;
  const safeType = type || "info";

  const toast = document.createElement("div");
  toast.className = `toast ${safeType}`;
  toast.innerHTML = `
    <div class="toast-row">
      <div class="toast-icon">${toastIcon(safeType)}</div>
      <div>
        <div class="toast-title">${toastTitle(safeType)}</div>
        <div class="toast-msg">${escapeHtml(String(message || ""))}</div>
      </div>
    </div>
  `;

  container.appendChild(toast);
  window.setTimeout(() => {
    toast.style.opacity = "0";
    toast.style.transform = "translateY(10px)";
    toast.style.transition = "opacity 180ms ease, transform 180ms ease";
    window.setTimeout(() => toast.remove(), 200);
  }, timeoutMs);
}

function escapeHtml(str) {
  return str.replace(/[&<>"']/g, (m) => {
    const map = { "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#039;" };
    return map[m] || m;
  });
}

function initialsFromName(name) {
  const parts = String(name || "")
    .trim()
    .split(/\s+/)
    .filter(Boolean);
  const first = parts[0]?.[0] || "?";
  const second = parts.length > 1 ? parts[1][0] : "";
  return (first + second).toUpperCase();
}

function hashString(s) {
  let h = 2166136261;
  for (let i = 0; i < s.length; i++) {
    h ^= s.charCodeAt(i);
    h = Math.imul(h, 16777619);
  }
  return h >>> 0;
}

function avatarBg(name) {
  const h = hashString(name) % 360;
  const h2 = (h + 55) % 360;
  return `linear-gradient(135deg, hsla(${h}, 85%, 52%, 0.95), hsla(${h2}, 85%, 46%, 0.85))`;
}

function renderAvatars() {
  document.querySelectorAll(".avatar, .mini-avatar").forEach((el) => {
    const name = el.getAttribute("data-name") || "";
    const initials = initialsFromName(name);
    el.textContent = initials;
    el.style.background = avatarBg(name);
  });
}

function applyTheme(theme) {
  const body = document.body;
  if (!body) return;
  if (theme === "dark") {
    body.classList.add("theme-dark");
    body.classList.remove("theme-light");
  } else {
    body.classList.add("theme-light");
    body.classList.remove("theme-dark");
  }
}

function toggleTheme() {
  const isDark = document.body.classList.contains("theme-dark");
  const next = isDark ? "light" : "dark";
  applyTheme(next);
  localStorage.setItem("theme_preference", next);

  // Persist preference (best-effort; app can still work without it).
  fetch("/api/theme", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ theme: next }),
  }).catch(() => {});
}

function setupSidebar() {
  const sidebar = $("#sidebar");
  const collapseBtn = $("#sidebarCollapseBtn");
  const mobileBtn = $("#mobileSidebarBtn");
  if (!sidebar) return;

  const saved = localStorage.getItem("sidebar_collapsed");
  if (saved === "1") sidebar.classList.add("collapsed");

  if (collapseBtn) {
    collapseBtn.addEventListener("click", () => {
      sidebar.classList.toggle("collapsed");
      localStorage.setItem("sidebar_collapsed", sidebar.classList.contains("collapsed") ? "1" : "0");
    });
  }

  if (mobileBtn) {
    mobileBtn.addEventListener("click", () => {
      sidebar.classList.toggle("open");
    });
  }

  // Close sidebar on mobile when user taps outside.
  document.addEventListener("click", (e) => {
    const isMobile = window.matchMedia && window.matchMedia("(max-width: 760px)").matches;
    if (!isMobile) return;
    const target = e.target;
    if (!sidebar.classList.contains("open")) return;
    if (sidebar.contains(target)) return;
    if (mobileBtn && mobileBtn.contains(target)) return;
    sidebar.classList.remove("open");
  });
}

function setupLoading() {
  // Forms
  document.querySelectorAll("form[data-loading='true'], form[data-loading='1'], form[data-loading]").forEach((f) => {
    f.addEventListener("submit", () => showLoader());
  });

  // Buttons
  document.querySelectorAll("[data-loading-click]").forEach((b) => {
    b.addEventListener("click", () => showLoader());
  });

  // Links that trigger exports
  document.querySelectorAll("a[data-loading-link='true']").forEach((a) => {
    a.addEventListener("click", () => showLoader());
  });
}

function setupConfirmActions() {
  document.querySelectorAll("form[data-confirm]").forEach((f) => {
    f.addEventListener("submit", (e) => {
      const msg = f.getAttribute("data-confirm") || "Are you sure?";
      const ok = window.confirm(msg);
      if (!ok) {
        e.preventDefault();
      } else {
        showLoader();
      }
    });
  });
}

document.addEventListener("DOMContentLoaded", () => {
  renderAvatars();
  setupSidebar();
  setupLoading();
  setupConfirmActions();

  // Theme toggle button (if present).
  const themeBtn = $("#themeToggleBtn");
  if (themeBtn) {
    themeBtn.addEventListener("click", () => toggleTheme());
  }

  // Apply stored theme if available (public pages default to light).
  const saved = localStorage.getItem("theme_preference");
  if (saved === "dark" || saved === "light") applyTheme(saved);
});

