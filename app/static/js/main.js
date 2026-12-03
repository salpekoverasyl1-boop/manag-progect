// Плавно скрываем flash-сообщения через 4 секунды
document.querySelectorAll(".flash").forEach((el) => {
  setTimeout(() => {
    el.classList.add("is-leaving");
    setTimeout(() => el.remove(), 300);
  }, 4000);
});

// Переключатель светлой / тёмной темы (запоминается в браузере)
const root = document.documentElement;
const systemDark = window.matchMedia("(prefers-color-scheme: dark)");

function currentTheme() {
  return root.dataset.theme || (systemDark.matches ? "dark" : "light");
}

document.querySelectorAll("[data-theme-toggle]").forEach((btn) => {
  btn.addEventListener("click", () => {
    const next = currentTheme() === "dark" ? "light" : "dark";
    root.dataset.theme = next;
    try { localStorage.setItem("theme", next); } catch (e) { /* приватный режим */ }
  });
});

// Полоска «доходы / расходы» на главной вырастает при загрузке
const flowIn = document.querySelector(".flow-in");
if (flowIn && !window.matchMedia("(prefers-reduced-motion: reduce)").matches) {
  const target = flowIn.style.getPropertyValue("--w");
  flowIn.style.setProperty("--w", "0%");
  requestAnimationFrame(() => requestAnimationFrame(() => flowIn.style.setProperty("--w", target)));
}

// Кнопки «Скопировать» (страница «Подключение ИИ»)
document.querySelectorAll("[data-copy]").forEach((btn) => {
  btn.addEventListener("click", async () => {
    const source = document.getElementById(btn.dataset.copy);
    if (!source) return;
    try {
      await navigator.clipboard.writeText(source.textContent.trim());
      const label = btn.textContent;
      btn.textContent = "Скопировано";
      setTimeout(() => { btn.textContent = label; }, 1500);
    } catch (e) {
      window.getSelection().selectAllChildren(source);
    }
  });
});
