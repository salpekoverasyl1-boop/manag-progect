// Скрываем flash-сообщения через 4 секунды
document.querySelectorAll(".flash").forEach((el) => {
  setTimeout(() => el.remove(), 4000);
});
