// Скрываем flash-сообщения через 4 секунды
document.querySelectorAll(".flash").forEach((el) => {
  setTimeout(() => el.remove(), 4000);
});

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
