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

// Подтверждение перед удалением: <form data-confirm="Текст?">
document.querySelectorAll("form[data-confirm]").forEach((form) => {
  form.addEventListener("submit", (e) => {
    if (!confirm(form.dataset.confirm)) e.preventDefault();
  });
});

// Кнопка, отправляющая другую форму: <button form="x" data-confirm-form="Текст?">
document.querySelectorAll("[data-confirm-form]").forEach((btn) => {
  btn.addEventListener("click", (e) => {
    if (!confirm(btn.dataset.confirmForm)) e.preventDefault();
  });
});

// «Выбрать все» для чекбоксов: <input type="checkbox" data-check-all="ids">
document.querySelectorAll("[data-check-all]").forEach((master) => {
  master.addEventListener("change", () => {
    document
      .querySelectorAll(`input[type=checkbox][name="${master.dataset.checkAll}"]`)
      .forEach((cb) => (cb.checked = master.checked));
  });
});

// В списке категорий показываем только подходящие к типу операции (доход/расход)
document.querySelectorAll("select[data-kind-filter]").forEach((select) => {
  const form = select.closest("form");
  const radios = form.querySelectorAll('input[name="kind"]');
  const apply = () => {
    const checked = form.querySelector('input[name="kind"]:checked');
    if (!checked) return;
    select.querySelectorAll("option[data-kind]").forEach((opt) => {
      const ok = opt.dataset.kind === checked.value;
      opt.hidden = !ok;
      opt.disabled = !ok;
      if (!ok && opt.selected) select.value = "";
    });
  };
  radios.forEach((r) => r.addEventListener("change", apply));
  apply();
});

// На телефоне нижняя панель листается вбок: показываем открытый раздел
const nav = document.querySelector(".nav");
const activeLink = nav && nav.querySelector('a[aria-current="page"]');
if (activeLink && nav.scrollWidth > nav.clientWidth) {
  nav.scrollLeft = activeLink.offsetLeft - (nav.clientWidth - activeLink.offsetWidth) / 2;
}
