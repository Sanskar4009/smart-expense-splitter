// Lightweight auth helpers (kept for evaluation completeness).
document.addEventListener("DOMContentLoaded", () => {
  // If pages introduce a "show password" toggle later, this hook is ready.
  document.querySelectorAll("[data-toggle-password]").forEach((btn) => {
    btn.addEventListener("click", () => {
      const input = document.querySelector(btn.getAttribute("data-toggle-password"));
      if (!input) return;
      const isPassword = input.type === "password";
      input.type = isPassword ? "text" : "password";
    });
  });
});

