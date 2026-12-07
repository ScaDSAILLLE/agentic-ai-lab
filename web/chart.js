const NS = "http://www.w3.org/2000/svg";
const COLORS = {green: "#2f7d62", gold: "#b8862d", orange: "#c96b37"};

function el(name, attrs = {}, text) {
  const node = document.createElementNS(NS, name);
  for (const [key, value] of Object.entries(attrs)) node.setAttribute(key, value);
  if (text !== undefined) node.textContent = text;
  return node;
}

function line(points) {
  return points.map(([x, y], index) => `${index ? "L" : "M"}${x.toFixed(1)},${y.toFixed(1)}`).join(" ");
}

function interpolate(data, value) {
  const tokens = data?.tokens ?? [];
  const entries = data?.kv_entries ?? [];
  if (!tokens.length || tokens.length !== entries.length) return null;
  if (value <= tokens[0]) return entries[0];
  for (let index = 1; index < tokens.length; index += 1) {
    if (value <= tokens[index]) {
      const span = tokens[index] - tokens[index - 1];
      if (span <= 0) return entries[index];
      const weight = (value - tokens[index - 1]) / span;
      return entries[index - 1] + weight * (entries[index] - entries[index - 1]);
    }
  }
  return entries[entries.length - 1];
}

export function renderKvChart(container, {variants, series, unit = "Einträge", xLabel = "Generierte Tokens"}) {
  container.replaceChildren();
  const rows = variants
    .map((variant) => ({variant, data: series?.[variant.id] ?? {}}))
    .filter(({data}) => Array.isArray(data.tokens) && Array.isArray(data.kv_entries) && data.tokens.length > 1);
  if (!rows.length) {
    const empty = document.createElement("p");
    empty.className = "empty-state";
    empty.textContent = "Das Backend hat für diesen Lauf keine Cache-Zeitreihe geliefert.";
    container.append(empty);
    return;
  }

  const width = 820;
  const height = 360;
  const margin = {left: 58, right: 20, top: 24, bottom: 48};
  const plotWidth = width - margin.left - margin.right;
  const plotHeight = height - margin.top - margin.bottom;
  const maxX = Math.max(1, ...rows.flatMap(({data}) => data.tokens));
  const budgets = rows.map(({variant}) => variant.budget_tokens).filter((value) => Number.isFinite(value));
  const maxY = Math.max(
    1,
    ...rows.flatMap(({data}) => data.kv_entries),
    ...budgets,
  ) * 1.08;
  const x = (value) => margin.left + (value / maxX) * plotWidth;
  const y = (value) => margin.top + plotHeight - (value / maxY) * plotHeight;

  const svg = el("svg", {
    viewBox: `0 0 ${width} ${height}`,
    class: "kv-chart",
    role: "img",
    "aria-label": `KV-Belegung über generierte Tokens in ${unit}; ${rows.map(({variant}) => variant.label).join(", ")}`,
  });
  svg.append(el("title", {}, "KV-Belegung über die Generierung"));
  svg.append(el("desc", {}, `X-Achse: generierte Tokens. Y-Achse: belegte KV-${unit}. Budgets gestrichelt, Eviction-Punkte markiert.`));

  for (let step = 0; step <= 4; step += 1) {
    const value = (maxY / 4) * step;
    const yy = y(value);
    svg.append(el("line", {x1: margin.left, x2: width - margin.right, y1: yy, y2: yy, class: "chart-grid"}));
    svg.append(el("text", {x: margin.left - 10, y: yy + 4, class: "chart-tick", "text-anchor": "end"}, Math.round(value).toLocaleString("de-DE")));
  }
  for (let step = 0; step <= 5; step += 1) {
    const value = (maxX / 5) * step;
    const xx = x(value);
    svg.append(el("line", {x1: xx, x2: xx, y1: margin.top, y2: height - margin.bottom, class: "chart-grid vertical"}));
    svg.append(el("text", {x: xx, y: height - margin.bottom + 22, class: "chart-tick", "text-anchor": "middle"}, Math.round(value).toLocaleString("de-DE")));
  }

  svg.append(el("text", {x: margin.left + plotWidth / 2, y: height - 8, class: "chart-axis", "text-anchor": "middle"}, xLabel));
  const yLabel = el("text", {
    x: 16, y: margin.top + plotHeight / 2, class: "chart-axis", "text-anchor": "middle",
    transform: `rotate(-90 16 ${margin.top + plotHeight / 2})`,
  }, `Belegte KV-${unit}`);

  const budgeted = new Set();
  for (const {variant, data} of rows) {
    if (Number.isFinite(variant.budget_tokens) && !budgeted.has(variant.budget_tokens)) {
      budgeted.add(variant.budget_tokens);
      const yy = y(variant.budget_tokens);
      svg.append(el("line", {
        x1: margin.left, x2: width - margin.right, y1: yy, y2: yy,
        class: "chart-budget", "stroke-dasharray": "6 5",
      }));
      svg.append(el("text", {
        x: width - margin.right - 4, y: yy - 6, class: "chart-budget-label", "text-anchor": "end",
      }, `Budget ${variant.budget_tokens.toLocaleString("de-DE")}`));
    }
  }
  svg.append(yLabel);

  const fullRow = rows.find(({variant}) => variant.method === "fullkv" || variant.id === "full");
  const optimizedRow = rows.find(({variant}) => variant.method === "triattention");
  if (fullRow && optimizedRow) {
    const xs = optimizedRow.data.tokens.filter((value, index, values) => index === 0 || value !== values[index - 1]);
    const top = xs.map((value) => [x(value), y(interpolate(fullRow.data, value))]);
    const bottom = xs.slice().reverse().map((value) => [x(value), y(interpolate(optimizedRow.data, value))]);
    if (top.length > 1 && top.every(([, yy]) => Number.isFinite(yy))) {
      svg.append(el("path", {
        d: `${line(top)} L${bottom.map(([xx, yy]) => `${xx.toFixed(1)},${yy.toFixed(1)}`).join(" L")} Z`,
        class: "chart-saved",
      }));
      const labelX = x(xs[Math.max(0, Math.floor(xs.length * 0.62))]);
      const labelY = (y(interpolate(fullRow.data, xs[Math.max(0, Math.floor(xs.length * 0.62))])) + y(interpolate(optimizedRow.data, xs[Math.max(0, Math.floor(xs.length * 0.62))]))) / 2;
      svg.append(el("text", {x: labelX, y: labelY, class: "chart-saved-label", "text-anchor": "middle"}, "gespart"));
    }
  }

  for (const {variant, data} of rows) {
    const points = data.tokens.map((token, index) => [x(token), y(data.kv_entries[index])]);
    svg.append(el("path", {
      d: line(points),
      fill: "none",
      stroke: COLORS[variant.color] ?? "#2f7d62",
      "stroke-width": "2.5",
      "stroke-linecap": "round",
      "stroke-linejoin": "round",
    }));
    const markers = (data.evictions ?? []).slice(0, 12);
    for (const token of markers) {
      const index = data.tokens.reduce((best, value, i) => Math.abs(value - token) < Math.abs(data.tokens[best] - token) ? i : best, 0);
      const point = [x(data.tokens[index]), y(data.kv_entries[index])];
      svg.append(el("circle", {
        cx: point[0], cy: point[1], r: 4, fill: COLORS[variant.color] ?? "#2f7d62",
        stroke: "#fffdf7", "stroke-width": "1.5",
      }));
    }
  }

  const figure = document.createElement("figure");
  figure.className = "chart-figure";
  figure.append(svg);
  const legend = document.createElement("div");
  legend.className = "chart-legend";
  for (const {variant} of rows) {
    const item = document.createElement("span");
    const swatch = document.createElement("i");
    swatch.style.background = COLORS[variant.color] ?? "#2f7d62";
    item.append(swatch, document.createTextNode(variant.label));
    legend.append(item);
  }
  if (fullRow && optimizedRow) {
    const saved = document.createElement("span");
    saved.className = "chart-saved-key";
    const swatch = document.createElement("i");
    swatch.className = "saved";
    saved.append(swatch, document.createTextNode("von TriAttention gespart"));
    legend.append(saved);
  }
  legend.append(document.createTextNode("● Eviction"));
  figure.append(legend);
  container.append(figure);
}
