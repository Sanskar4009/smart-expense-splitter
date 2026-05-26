function roundMoney(x) {
  return Math.round((Number(x) + 1e-12) * 100) / 100;
}

function computeEqualShares(total, memberIds) {
  const n = memberIds.length;
  if (n <= 0) return {};
  const base = roundMoney(total / n);
  const shares = {};
  memberIds.forEach((id) => (shares[id] = base));
  const assigned = base * n;
  const remainder = roundMoney(total - assigned);
  if (Math.abs(remainder) >= 0.01) {
    // Deterministic: give remainder to the first member.
    shares[memberIds[0]] = roundMoney(shares[memberIds[0]] + remainder);
  }
  return shares;
}

function getSplitType() {
  const selected = document.querySelector('input[name="split_type"]:checked');
  return selected ? selected.value : "equal";
}

function getMemberIdsFromInputs() {
  return Array.from(document.querySelectorAll(".shareAmountInput")).map((inp) => {
    const name = inp.getAttribute("name") || "";
    const parts = name.split("_");
    return Number(parts[1]);
  });
}

function updateHints(payerId) {
  document.querySelectorAll(".shareAmountInput").forEach((inp) => {
    const name = inp.getAttribute("name") || "";
    const parts = name.split("_");
    const mid = Number(parts[1]);
    const hintEl = document.getElementById(`shareHint_${mid}`);
    if (!hintEl) return;

    const value = Number(inp.value || 0);
    if (mid === payerId) {
      hintEl.textContent = "Payer (no debt edge)";
      hintEl.style.color = "rgba(34,197,94,0.95)";
    } else {
      hintEl.textContent = value > 0 ? `Owes ₹ ${value.toFixed(2)}` : "Owes ₹ 0.00";
      hintEl.style.color = "";
    }
  });
}

function setShareEnabled(isEnabled) {
  document.querySelectorAll(".shareAmountInput").forEach((inp) => {
    inp.disabled = !isEnabled;
    inp.setAttribute("aria-disabled", (!isEnabled).toString());
  });
}

function recalcIfEqual() {
  const splitType = getSplitType();
  const totalEl = document.getElementById("totalAmount");
  if (!totalEl) return;

  const total = Number(totalEl.value);
  if (!Number.isFinite(total) || total <= 0) return;

  const memberIds = getMemberIdsFromInputs();
  if (memberIds.length === 0) return;

  if (splitType !== "equal") return;

  const shares = computeEqualShares(total, memberIds);
  document.querySelectorAll(".shareAmountInput").forEach((inp) => {
    const name = inp.getAttribute("name") || "";
    const parts = name.split("_");
    const mid = Number(parts[1]);
    if (shares[mid] == null) return;
    inp.value = shares[mid];
  });

  const payerId = Number(document.getElementById("payerSelect")?.value);
  updateHints(payerId);
}

function syncSplitUI() {
  const splitType = getSplitType();
  const isCustom = splitType === "custom";
  setShareEnabled(isCustom);

  // Always keep values visible and consistent with the current mode.
  recalcIfEqual();

  const payerId = Number(document.getElementById("payerSelect")?.value);
  updateHints(payerId);
}

document.addEventListener("DOMContentLoaded", () => {
  const totalEl = document.getElementById("totalAmount");
  const payerEl = document.getElementById("payerSelect");

  if (totalEl) totalEl.addEventListener("input", () => recalcIfEqual());
  if (payerEl) payerEl.addEventListener("change", () => syncSplitUI());

  document.querySelectorAll('input[name="split_type"]').forEach((r) => {
    r.addEventListener("change", () => syncSplitUI());
  });

  // If custom is selected, enable inputs; if equal is selected, compute and disable.
  syncSplitUI();

  // Custom: update hints as the user edits.
  document.querySelectorAll(".shareAmountInput").forEach((inp) => {
    inp.addEventListener("input", () => {
      const payerId = Number(document.getElementById("payerSelect")?.value);
      updateHints(payerId);
    });
  });
});

