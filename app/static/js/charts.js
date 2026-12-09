// Графики в монохроме: цвета берутся из CSS-переменных текущей темы,
// поэтому в светлой и тёмной теме графики совпадают с остальным интерфейсом.
(function () {
  const css = (name) => getComputedStyle(document.documentElement).getPropertyValue(name).trim();

  window.mono = {
    ink: () => css("--ink"),
    muted: () => css("--muted"),
    surface: () => css("--surface"),
    // n оттенков от основного тона к светлому/тёмному — для круговых диаграмм
    shades(n) {
      const dark = css("color-scheme") === "dark";
      const out = [];
      for (let i = 0; i < n; i++) {
        const t = n === 1 ? 0 : i / (n - 1);
        const l = dark ? 95 - t * 65 : 4 + t * 76; // светлота в %
        out.push(`hsl(0 0% ${l}%)`);
      }
      return out;
    },
  };

  if (window.Chart) {
    Chart.defaults.font.family = '"Manrope", system-ui, sans-serif';
    Chart.defaults.font.size = 12;
    Chart.defaults.color = css("--muted");
    Chart.defaults.borderColor = css("--line");
    Chart.defaults.plugins.legend.labels.boxWidth = 10;
    Chart.defaults.plugins.legend.labels.boxHeight = 10;
    Chart.defaults.plugins.tooltip.backgroundColor = css("--ink");
    Chart.defaults.plugins.tooltip.titleColor = css("--surface");
    Chart.defaults.plugins.tooltip.bodyColor = css("--surface");
    Chart.defaults.plugins.tooltip.cornerRadius = 2;
  }
})();
