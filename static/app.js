const currency = new Intl.NumberFormat("en-IN", { style: "currency", currency: "INR" });
const compactCurrency = new Intl.NumberFormat("en-IN", {
  style: "currency", currency: "INR", notation: "compact", maximumFractionDigits: 1,
});
const palette = ["#7d72e8", "#f0a768", "#54b8a8", "#e9818a", "#78a7db"];
const categoryColors = {
  Food: "#7d72e8",
  Travel: "#f0a768",
  Education: "#54b8a8",
  Shopping: "#e9818a",
  Other: "#78a7db",
};

const monthInput = document.querySelector("#month-picker");
const transactionDialog = document.querySelector("#transaction-dialog");
const budgetDialog = document.querySelector("#budget-dialog");
const goalDialog = document.querySelector("#goal-dialog");
const contributionDialog = document.querySelector("#contribution-dialog");
let dashboard = null;
let transactionFilter = "all";
let toastTimer;

function formatMoney(value) {
  return currency.format(value || 0);
}

function escapeHtml(value) {
  return String(value).replace(/[&<>"']/g, (character) => ({
    "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;",
  })[character]);
}

function localDate(date = new Date()) {
  const offset = date.getTimezoneOffset();
  return new Date(date.getTime() - offset * 60_000).toISOString().slice(0, 10);
}

function showToast(message) {
  const toast = document.querySelector("#toast");
  toast.textContent = message;
  toast.classList.add("visible");
  clearTimeout(toastTimer);
  toastTimer = setTimeout(() => toast.classList.remove("visible"), 2800);
}

async function requestJson(url, options = {}) {
  const response = await fetch(url, {
    ...options,
    headers: { "Content-Type": "application/json", ...options.headers },
  });
  const result = await response.json();
  if (!response.ok) throw new Error(result.error || "Something went wrong. Please try again.");
  return result;
}

function monthName(month, options = { month: "long", year: "numeric" }) {
  return new Intl.DateTimeFormat(undefined, options).format(new Date(`${month}-15T12:00:00`));
}

async function loadDashboard() {
  try {
    dashboard = await requestJson(
      `/api/dashboard?month=${encodeURIComponent(monthInput.value)}&type=${encodeURIComponent(transactionFilter)}`
    );
    renderDashboard();
  } catch (error) {
    showToast(error.message);
  }
}

function renderDashboard() {
  document.querySelector("#month-label").textContent = monthName(dashboard.month);
  document.querySelector("#category-period").textContent = monthName(dashboard.month, { month: "short" }).toUpperCase();
  document.querySelector("#balance-total").textContent = formatMoney(dashboard.balance);
  document.querySelector("#income-total").textContent = formatMoney(dashboard.income);
  document.querySelector("#expense-total").textContent = formatMoney(dashboard.expenses);
  document.querySelectorAll("[data-transaction-filter]").forEach((card) => {
    card.setAttribute("aria-pressed", String(card.dataset.transactionFilter === transactionFilter));
  });
  renderBudget();
  renderTransactions();
  renderGoals();
  renderCharts();
}

function renderBudget() {
  const spent = dashboard.expenses;
  const hasBudget = dashboard.budget !== null;
  const percent = hasBudget ? Math.round((spent / dashboard.budget) * 100) : 0;
  document.querySelector("#budget-action-label").textContent = hasBudget ? "Edit budget" : "Set budget";
  document.querySelector("#budget-spent").textContent = formatMoney(spent);
  document.querySelector("#budget-limit").textContent = hasBudget ? `of ${formatMoney(dashboard.budget)}` : "of no budget";
  document.querySelector("#budget-progress").style.width = `${Math.min(percent, 100)}%`;
  document.querySelector("#budget-progress").classList.toggle("budget-warning", percent >= 80);
  document.querySelector("#budget-status").classList.toggle("budget-warning", hasBudget && percent >= 80);
  document.querySelector("#budget-percent").textContent = hasBudget ? `${percent}%` : "—";
  document.querySelector("#budget-status").textContent = !hasBudget
    ? "Set a monthly budget to track your progress."
    : percent > 100
      ? `${formatMoney(Math.abs(dashboard.budget_remaining))} over budget`
      : percent >= 80
        ? `Approaching limit · ${formatMoney(dashboard.budget_remaining)} left`
        : `${formatMoney(dashboard.budget_remaining)} left to spend`;
}

function renderTransactions() {
  const list = document.querySelector("#transactions-list");
  const empty = document.querySelector("#transaction-empty");
  const transactions = dashboard.recent_transactions;
  empty.classList.toggle("hidden", transactions.length > 0);
  document.querySelector("#transactions-heading").textContent = transactionFilter === "all"
    ? "Recent transactions"
    : `Recent ${transactionFilter === "income" ? "income" : "expenses"}`;
  document.querySelector("#clear-transaction-filter").classList.toggle("hidden", transactionFilter === "all");
  if (!transactions.length && transactionFilter !== "all") {
    document.querySelector("#transactions-empty-title").textContent =
      `No ${transactionFilter === "income" ? "income" : "expenses"} yet`;
    document.querySelector("#transactions-empty-copy").textContent =
      `Add a ${transactionFilter === "income" ? "income" : "expense"} transaction to see it here.`;
  } else {
    document.querySelector("#transactions-empty-title").textContent = "Nothing to see here (yet)";
    document.querySelector("#transactions-empty-copy").textContent =
      "Add your first transaction and your money story starts here.";
  }
  list.innerHTML = transactions.map((item) => {
    const income = item.type === "income";
    const date = new Date(`${item.date}T12:00:00`).toLocaleDateString(undefined, { month: "short", day: "numeric", year: "numeric" });
    const icon = item.category.slice(0, 1).toUpperCase();
    return `<tr>
      <td><span class="transaction-name"><span class="transaction-icon ${escapeHtml(item.category.toLowerCase())}">${escapeHtml(icon)}</span><strong>${escapeHtml(item.description)}</strong></span></td>
      <td><span class="category-pill">${escapeHtml(item.category)}</span></td>
      <td class="transaction-date">${escapeHtml(date)}</td>
      <td class="amount-column"><span class="transaction-amount ${income ? "positive" : ""}">${income ? "+" : "−"}${formatMoney(item.amount)}</span></td>
      <td class="transaction-actions"><button class="row-action" type="button" data-edit-transaction="${item.id}">Edit</button><button class="row-action danger-text" type="button" data-delete-transaction="${item.id}">Delete</button></td>
    </tr>`;
  }).join("");
}

function renderGoals() {
  const list = document.querySelector("#goals-list");
  const empty = document.querySelector("#goal-empty");
  empty.classList.toggle("hidden", dashboard.goals.length > 0);
  list.innerHTML = dashboard.goals.map((goal, index) => {
    const percent = Math.min(Math.round((goal.saved / goal.target) * 100), 100);
    const remaining = `${percent}% · ${formatMoney(goal.remaining)} left`;
    const detail = goal.deadline
      ? `${remaining} · due ${new Date(`${goal.deadline}T12:00:00`).toLocaleDateString(undefined, { month: "short", day: "numeric" })}`
      : remaining;
    return `<div class="goal-item">
      <div class="goal-item-top"><span class="goal-dot goal-dot-${index % 5}"></span><strong>${escapeHtml(goal.title)}</strong><button class="goal-edit row-action" type="button" data-edit-goal="${goal.id}">Edit</button><button class="goal-add" type="button" data-contribute="${goal.id}" aria-label="Add money to ${escapeHtml(goal.title)}">+</button></div>
      <div class="progress-track goal-track"><div class="progress-fill goal-fill goal-fill-${index % 5}" style="width:${percent}%"></div></div>
      <div class="goal-meta"><span>${formatMoney(goal.saved)} <span class="goal-target">of ${formatMoney(goal.target)}</span></span><span>${escapeHtml(detail)}</span></div>
    </div>`;
  }).join("");
  list.querySelectorAll("[data-contribute]").forEach((button) => {
    button.addEventListener("click", () => openContribution(Number(button.dataset.contribute)));
  });
  list.querySelectorAll("[data-edit-goal]").forEach((button) => {
    button.addEventListener("click", () => openGoalForm(Number(button.dataset.editGoal)));
  });
}

function renderCharts() {
  renderTrendChart();
  renderCategoryChart();
}

function renderTrendChart() {
  const canvas = document.querySelector("#trend-chart");
  const context = canvas.getContext("2d");
  const rect = canvas.getBoundingClientRect();
  const scale = window.devicePixelRatio || 1;
  canvas.width = Math.max(1, rect.width * scale);
  canvas.height = Math.max(1, rect.height * scale);
  context.scale(scale, scale);
  const values = dashboard.monthly_spending;
  const hasData = values.some((entry) => entry.amount > 0);
  document.querySelector("#trend-empty").classList.toggle("hidden", hasData);
  if (!hasData || !rect.width) return;

  const width = rect.width;
  const height = rect.height;
  const padding = { top: 16, right: 12, bottom: 28, left: 44 };
  const chartWidth = width - padding.left - padding.right;
  const chartHeight = height - padding.top - padding.bottom;
  const maxValue = Math.max(...values.map((entry) => entry.amount), 1);
  const ceiling = Math.ceil(maxValue / 50) * 50 || 50;
  context.font = "11px Inter, ui-sans-serif, system-ui, sans-serif";
  context.textBaseline = "middle";
  context.textAlign = "right";
  for (let tick = 0; tick <= 3; tick += 1) {
    const value = ceiling * tick / 3;
    const y = padding.top + chartHeight - (chartHeight * tick / 3);
    context.strokeStyle = "#eef0f3";
    context.lineWidth = 1;
    context.beginPath();
    context.moveTo(padding.left, y);
    context.lineTo(width - padding.right, y);
    context.stroke();
    context.fillStyle = "#969ca8";
    context.fillText(compactCurrency.format(value), padding.left - 9, y);
  }
  const slot = chartWidth / values.length;
  const barWidth = Math.min(34, slot * 0.48);
  values.forEach((entry, index) => {
    const barHeight = (entry.amount / ceiling) * chartHeight;
    const x = padding.left + slot * index + (slot - barWidth) / 2;
    const y = padding.top + chartHeight - barHeight;
    context.fillStyle = entry.month === dashboard.month ? "#6559ce" : "#b9b3f1";
    roundedRect(context, x, y, barWidth, Math.max(barHeight, 3), 5);
    context.fillStyle = "#858b98";
    context.textAlign = "center";
    context.textBaseline = "top";
    context.fillText(monthName(entry.month, { month: "short" }), x + barWidth / 2, height - 19);
  });
}

function roundedRect(context, x, y, width, height, radius) {
  const r = Math.min(radius, width / 2, height / 2);
  context.beginPath();
  context.moveTo(x + r, y);
  context.arcTo(x + width, y, x + width, y + height, r);
  context.arcTo(x + width, y + height, x, y + height, r);
  context.arcTo(x, y + height, x, y, r);
  context.arcTo(x, y, x + width, y, r);
  context.closePath();
  context.fill();
}

function renderCategoryChart() {
  const canvas = document.querySelector("#category-chart");
  const context = canvas.getContext("2d");
  const size = canvas.getBoundingClientRect().width;
  const scale = window.devicePixelRatio || 1;
  canvas.width = Math.max(1, size * scale);
  canvas.height = Math.max(1, size * scale);
  context.scale(scale, scale);
  const data = dashboard.category_spending;
  const total = data.reduce((sum, item) => sum + item.amount, 0);
  document.querySelector("#category-total").textContent = formatMoney(total).replace(/\.00$/, "");
  document.querySelector("#category-empty").classList.toggle("hidden", total > 0);
  document.querySelector("#category-legend").innerHTML = data.map((item) =>
    `<div class="legend-row"><span><i style="background:${categoryColors[item.category] || palette[4]}"></i>${escapeHtml(item.category)}</span><strong>${formatMoney(item.amount)}</strong></div>`
  ).join("");
  if (!total || !size) {
    context.beginPath();
    context.arc(size / 2, size / 2, size * 0.37, 0, Math.PI * 2);
    context.strokeStyle = "#eff0f3";
    context.lineWidth = 15;
    context.stroke();
    return;
  }
  let angle = -Math.PI / 2;
  data.forEach((item) => {
    const nextAngle = angle + (item.amount / total) * Math.PI * 2;
    context.beginPath();
    context.arc(size / 2, size / 2, size * 0.37, angle, nextAngle);
    context.strokeStyle = categoryColors[item.category] || palette[4];
    context.lineWidth = 15;
    context.lineCap = "round";
    context.stroke();
    angle = nextAngle;
  });
}

function openDialog(dialog) {
  dialog.showModal();
  const input = dialog.querySelector("input:not([type=hidden])");
  if (input) input.focus();
}

function closeDialog(dialog) {
  dialog.close();
}

function setTransactionType(type) {
  document.querySelectorAll(".type-option").forEach((option) => {
    option.classList.toggle("selected", option.dataset.type === type);
  });
  document.querySelector("#transaction-form [name=type]").value = type;
}

function openTransactionForm() {
  const form = document.querySelector("#transaction-form");
  form.reset();
  form.elements.transactionId.value = "";
  document.querySelector("#transaction-dialog-title").textContent = "Add a transaction";
  form.querySelector(".modal-submit").textContent = "Add transaction";
  form.elements.date.value = localDate();
  setTransactionType(transactionFilter === "income" ? "income" : "expense");
  clearFormError(form);
  openDialog(transactionDialog);
}

function openTransactionEdit(transactionId) {
  const transaction = dashboard.recent_transactions.find((item) => item.id === transactionId);
  if (!transaction) return;
  const form = document.querySelector("#transaction-form");
  form.elements.transactionId.value = transaction.id;
  form.elements.description.value = transaction.description;
  form.elements.amount.value = transaction.amount.toFixed(2);
  form.elements.category.value = transaction.category;
  form.elements.date.value = transaction.date;
  setTransactionType(transaction.type);
  document.querySelector("#transaction-dialog-title").textContent = "Edit transaction";
  form.querySelector(".modal-submit").textContent = "Save changes";
  clearFormError(form);
  openDialog(transactionDialog);
}

function showFormError(form, message) {
  const error = form.querySelector(".form-error");
  error.textContent = message;
  error.classList.remove("hidden");
}

function clearFormError(form) {
  const error = form.querySelector(".form-error");
  error.textContent = "";
  error.classList.add("hidden");
}

document.querySelector("#open-transaction").addEventListener("click", openTransactionForm);
document.querySelector("#empty-add-transaction").addEventListener("click", openTransactionForm);
document.querySelector("#transactions-list").addEventListener("click", async (event) => {
  const editButton = event.target.closest("[data-edit-transaction]");
  if (editButton) {
    openTransactionEdit(Number(editButton.dataset.editTransaction));
    return;
  }
  const deleteButton = event.target.closest("[data-delete-transaction]");
  if (!deleteButton) return;
  const transaction = dashboard.recent_transactions.find((item) => item.id === Number(deleteButton.dataset.deleteTransaction));
  if (!transaction || !window.confirm(`Delete “${transaction.description}”? This cannot be undone.`)) return;
  try {
    await requestJson(`/api/transactions/${transaction.id}`, { method: "DELETE" });
    showToast("Transaction deleted.");
    await loadDashboard();
  } catch (error) {
    showToast(error.message);
  }
});
document.querySelector("#clear-transactions").addEventListener("click", async () => {
  if (!window.confirm("Delete ALL of your transactions? This permanently removes every income and expense record. Budgets and savings goals will not be deleted.")) return;
  try {
    await requestJson("/api/transactions", { method: "DELETE" });
    transactionFilter = "all";
    showToast("All transactions cleared. Budgets and savings goals were kept.");
    await loadDashboard();
  } catch (error) {
    showToast(error.message);
  }
});
document.querySelector("#edit-budget").addEventListener("click", () => {
  const field = document.querySelector("#budget-form [name=amount]");
  field.value = dashboard.budget ?? "";
  openDialog(budgetDialog);
});
document.querySelector("#open-goal").addEventListener("click", () => openGoalForm());
document.querySelector("#first-goal").addEventListener("click", () => openGoalForm());
document.querySelectorAll("[data-close]").forEach((button) => {
  button.addEventListener("click", () => closeDialog(button.closest("dialog")));
});
document.querySelectorAll(".modal").forEach((dialog) => {
  dialog.addEventListener("click", (event) => {
    if (event.target === dialog) closeDialog(dialog);
  });
});
document.querySelectorAll(".type-option").forEach((button) => {
  button.addEventListener("click", () => {
    setTransactionType(button.dataset.type);
  });
});
document.querySelectorAll("[data-transaction-filter]").forEach((card) => {
  const activate = () => {
    const selected = card.dataset.transactionFilter;
    transactionFilter = selected !== "all" && selected === transactionFilter ? "all" : selected;
    loadDashboard().then(() => document.querySelector("#transactions").scrollIntoView({ behavior: "smooth" }));
  };
  card.addEventListener("click", activate);
  card.addEventListener("keydown", (event) => {
    if (event.key === "Enter" || event.key === " ") {
      event.preventDefault();
      activate();
    }
  });
});
document.querySelector("#clear-transaction-filter").addEventListener("click", () => {
  transactionFilter = "all";
  loadDashboard();
});

document.querySelector("#transaction-form").addEventListener("submit", async (event) => {
  event.preventDefault();
  const form = event.currentTarget;
  clearFormError(form);
  const data = Object.fromEntries(new FormData(form));
  const transactionId = data.transactionId;
  delete data.transactionId;
  try {
    await requestJson(
      transactionId ? `/api/transactions/${transactionId}` : "/api/transactions",
      { method: transactionId ? "PUT" : "POST", body: JSON.stringify(data) }
    );
    closeDialog(transactionDialog);
    form.reset();
    form.querySelector("[name=date]").value = localDate();
    clearFormError(form);
    setTransactionType("expense");
    transactionFilter = "all";
    showToast(transactionId ? "Transaction updated." : "Transaction added.");
    await loadDashboard();
  } catch (error) {
    showFormError(form, error.message);
  }
});

document.querySelector("#budget-form").addEventListener("submit", async (event) => {
  event.preventDefault();
  const form = event.currentTarget;
  clearFormError(form);
  try {
    await requestJson("/api/budget", {
      method: "POST",
      body: JSON.stringify({ month: monthInput.value, amount: form.elements.amount.value }),
    });
    closeDialog(budgetDialog);
    showToast("Monthly budget saved.");
    await loadDashboard();
  } catch (error) {
    showFormError(form, error.message);
  }
});

document.querySelector("#goal-form").addEventListener("submit", async (event) => {
  event.preventDefault();
  const form = event.currentTarget;
  clearFormError(form);
  try {
    const goalId = form.elements.goalId.value;
    await requestJson(goalId ? `/api/goals/${goalId}` : "/api/goals", {
      method: goalId ? "PUT" : "POST",
      body: JSON.stringify(Object.fromEntries(new FormData(form))),
    });
    closeDialog(goalDialog);
    form.reset();
    form.elements.goalId.value = "";
    showToast(goalId ? "Savings goal updated." : "Savings goal created.");
    await loadDashboard();
  } catch (error) {
    showFormError(form, error.message);
  }
});

function openGoalForm(goalId = null) {
  const form = document.querySelector("#goal-form");
  form.reset();
  form.elements.goalId.value = "";
  form.elements.saved.value = "0";
  document.querySelector("#goal-dialog h2").textContent = "Create a savings goal";
  form.querySelector(".modal-submit").textContent = "Create goal";
  clearFormError(form);
  if (goalId !== null) {
    const goal = dashboard.goals.find((item) => item.id === goalId);
    if (!goal) return;
    form.elements.goalId.value = goal.id;
    form.elements.title.value = goal.title;
    form.elements.target.value = goal.target.toFixed(2);
    form.elements.saved.value = goal.saved.toFixed(2);
    form.elements.deadline.value = goal.deadline || "";
    document.querySelector("#goal-dialog h2").textContent = "Edit savings goal";
    form.querySelector(".modal-submit").textContent = "Save changes";
  }
  openDialog(goalDialog);
}

function openContribution(goalId) {
  const goal = dashboard.goals.find((item) => item.id === goalId);
  if (!goal) return;
  const form = document.querySelector("#contribution-form");
  form.elements.goalId.value = goalId;
  document.querySelector("#contribution-title").textContent = `Adding money to “${goal.title}”`;
  openDialog(contributionDialog);
}

document.querySelector("#contribution-form").addEventListener("submit", async (event) => {
  event.preventDefault();
  const form = event.currentTarget;
  clearFormError(form);
  try {
    await requestJson(`/api/goals/${form.elements.goalId.value}/contributions`, {
      method: "POST",
      body: JSON.stringify({ amount: form.elements.amount.value }),
    });
    closeDialog(contributionDialog);
    form.reset();
    showToast("Contribution added to your goal.");
    await loadDashboard();
  } catch (error) {
    showFormError(form, error.message);
  }
});

document.querySelector("#export-button").addEventListener("click", () => {
  const rows = [["Date", "Type", "Description", "Category", "Amount"]];
  dashboard.recent_transactions.forEach((item) => {
    rows.push([item.date, item.type, item.description, item.category, item.amount.toFixed(2)]);
  });
  const csv = rows.map((row) => row.map((field) => `"${String(field).replaceAll('"', '""')}"`).join(",")).join("\r\n");
  const blob = new Blob([csv], { type: "text/csv;charset=utf-8" });
  const link = document.createElement("a");
  link.href = URL.createObjectURL(blob);
  link.download = `unifunds-transactions-${dashboard.month}.csv`;
  link.click();
  URL.revokeObjectURL(link.href);
});

monthInput.addEventListener("change", loadDashboard);
window.addEventListener("resize", () => {
  if (dashboard) renderCharts();
});

const today = new Date();
monthInput.value = localDate().slice(0, 7);
document.querySelector("#today-label").textContent = new Intl.DateTimeFormat(undefined, { weekday: "long", month: "long", day: "numeric" }).format(today).toUpperCase();
document.querySelector("#transaction-form [name=date]").value = localDate();
loadDashboard();
