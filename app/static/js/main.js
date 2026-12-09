const root = document.documentElement;

// Анимация появления проигрывается один раз за сеанс (см. .is-revisit в style.css)
try { sessionStorage.setItem("seen:" + location.pathname, "1"); } catch (e) { /* приватный режим */ }

// Уведомления: исчезают через 4 секунды. Таймер стоит, пока вкладка скрыта
// или курсор над уведомлением — иначе можно не успеть прочитать.
document.querySelectorAll(".flash").forEach((el) => {
  let left = 4000;
  let started = Date.now();
  let timer = null;

  const remove = () => {
    el.classList.add("is-leaving");
    el.addEventListener("transitionend", () => el.remove(), { once: true });
    setTimeout(() => el.remove(), 400); // на случай, если переходы выключены
  };
  const pause = () => { clearTimeout(timer); timer = null; left -= Date.now() - started; };
  const resume = () => { if (timer) return; started = Date.now(); timer = setTimeout(remove, Math.max(left, 800)); };

  el.addEventListener("pointerenter", pause);
  el.addEventListener("pointerleave", resume);
  document.addEventListener("visibilitychange", () => (document.hidden ? pause() : resume()));
  if (!document.hidden) resume();
});

// Переключатель светлой / тёмной темы (запоминается в браузере)
const systemDark = window.matchMedia("(prefers-color-scheme: dark)");
const themeColor = { light: "#e9eeea", dark: "#0d1916" };

function currentTheme() {
  return root.dataset.theme || (systemDark.matches ? "dark" : "light");
}

function syncThemeColor() {
  // Цвет строки состояния на телефоне следует за выбранной темой, а не только за системной
  document.querySelectorAll('meta[name="theme-color"]').forEach((m) => {
    m.setAttribute("content", themeColor[currentTheme()]);
  });
}

document.querySelectorAll("[data-theme-toggle]").forEach((btn) => {
  btn.addEventListener("click", () => {
    const next = currentTheme() === "dark" ? "light" : "dark";
    // Тема меняется мгновенно и целиком: переходы на кадр выключаем
    root.classList.add("theme-switching");
    root.dataset.theme = next;
    try { localStorage.setItem("theme", next); } catch (e) { /* приватный режим */ }
    syncThemeColor();
    requestAnimationFrame(() => requestAnimationFrame(() => root.classList.remove("theme-switching")));
  });
});

if (root.dataset.theme) syncThemeColor();
