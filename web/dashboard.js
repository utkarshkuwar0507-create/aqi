"use strict";

const el = id => document.getElementById(id);
const pollutants = {pm25: "PM2.5", pm10: "PM10", co: "CO", no2: "NO₂", so2: "SO₂", o3: "O₃"};
const weatherUnits = {temperature: "°C", humidity: "%", wind: "km/h", precipitation: "mm"};
const sources = {
  live: "Open-Meteo / CAMS global grid",
  study: "Archived Bengaluru CAMS study",
  cams: "Open-Meteo / CAMS model estimates",
  openaq: "OpenAQ station observations",
  demo: "Synthetic demonstration data",
};
const city = el("city");
const source = el("source");
const period = el("period");
const pollutant = el("pollutant");
const params = new URLSearchParams(location.search);
const dayMs = 86_400_000;
const dateFormatter = new Intl.DateTimeFormat("en-IN", {
  day: "numeric", month: "short", year: "numeric", timeZone: "Asia/Kolkata",
});
const timeFormatter = new Intl.DateTimeFormat("en-IN", {
  dateStyle: "medium", timeStyle: "short", timeZone: "Asia/Kolkata",
});
const dayLabel = value => dateFormatter.format(new Date(value + "T00:00:00+05:30"));
const timeLabel = value => timeFormatter.format(new Date(value)) + " IST";
const text = (id, value) => { el(id).textContent = value; };

let current = [];
let controller;
let localDate;
let studyRequest;
let csvLink;
let lastLiveCity = "Bengaluru";
let locations;
let backendCities = [];
let activePlace;

for (const [key, label] of Object.entries(pollutants)) pollutant.add(new Option(label, key));

async function request(url, signal) {
  const response = await fetch(url, {signal});
  if (!response.ok) {
    const body = await response.json().catch(() => null);
    const error = new Error(typeof body?.detail === "string" ? body.detail : "Data request failed.");
    error.status = response.status;
    throw error;
  }
  return response;
}

async function api(path, query, signal) {
  const response = await request("/api/" + path + (query ? "?" + query : ""), signal);
  return response.json();
}

function studyData() {
  // The supplied study export has one line per day with no embedded commas.
  studyRequest ??= Promise.all([
    request("/study/bengaluru-run.json").then(response => response.json()),
    request("/study/bengaluru-cams.csv").then(response => response.text()),
  ]).then(([run, csv]) => {
    const [header, ...lines] = csv.trim().split(/\r?\n/);
    const columns = header.split(",");
    const history = lines.map(line => {
      const fields = line.split(",");
      const row = Object.fromEntries(columns.map((key, index) => [key, fields[index]]));
      const values = keys => Object.fromEntries(
        keys.filter(key => row[key] != null && row[key] !== "").map(key => [key, Number(row[key])]),
      );
      return {date: row.date, aqi: row.aqi ? Number(row.aqi) : null, pollutants: values(Object.keys(pollutants)), line};
    });
    if (history.at(-1)?.date !== run.latest.date) throw new Error("Study data has inconsistent dates.");
    return {run, header, history};
  }).catch(error => {
    studyRequest = undefined;
    throw error;
  });
  return studyRequest;
}

function theme(next) {
  document.documentElement.dataset.theme = next;
  text("theme", next === "dark" ? "Light mode" : "Dark mode");
  try { localStorage.setItem("airscope-theme", next); } catch { /* Theme still works in memory. */ }
  renderCharts();
}

function draw(id, getter, unit, color) {
  const canvas = el(id);
  const slider = el(id + "-date");
  const css = getComputedStyle(document.documentElement);
  const ctx = canvas.getContext("2d");
  const {width, height} = canvas.getBoundingClientRect();
  if (!width || !height) return;

  const ratio = window.devicePixelRatio || 1;
  canvas.width = Math.round(width * ratio);
  canvas.height = Math.round(height * ratio);
  ctx.scale(ratio, ratio);
  const values = current.map(getter);
  const available = values.filter(Number.isFinite);
  slider.disabled = !available.length;
  slider.max = Math.max(0, current.length - 1);
  ctx.font = "13px system-ui";
  ctx.fillStyle = css.getPropertyValue("--muted");
  if (!available.length) {
    ctx.textAlign = "center";
    ctx.fillText("No values in this period", width / 2, height / 2);
    slider.removeAttribute("aria-valuetext");
    canvas.onpointermove = null;
    text(id + "-detail", "");
    return;
  }

  const interval = Math.max(1, Math.ceil(Math.max(...available) / 4));
  const top = interval * 4;
  const left = 43;
  const right = width - 13;
  const bottom = height - 27;
  const span = current.length - 1;
  const x = i => left + (span ? i / span : .5) * (right - left);
  const y = value => bottom - (bottom - 12) * value / top;
  ctx.strokeStyle = css.getPropertyValue("--edge");
  ctx.textAlign = "right";
  for (let i = 0; i <= 4; i++) {
    const value = i * interval;
    ctx.beginPath();
    ctx.moveTo(left, y(value));
    ctx.lineTo(right, y(value));
    ctx.stroke();
    ctx.fillText(value, left - 7, y(value) + 4);
  }
  ctx.textAlign = "left";
  ctx.fillText(current[0].date.slice(5), left, height - 5);
  if (span) {
    ctx.textAlign = "right";
    ctx.fillText(current.at(-1).date.slice(5), right, height - 5);
  }

  const accent = css.getPropertyValue(color).trim();
  const area = ctx.createLinearGradient(0, 12, 0, bottom);
  area.addColorStop(0, accent);
  area.addColorStop(1, "transparent");
  ctx.fillStyle = area;
  ctx.strokeStyle = accent;
  ctx.lineWidth = 2;
  for (let start = 0; start < values.length;) {
    if (!Number.isFinite(values[start])) { start++; continue; }
    let end = start + 1;
    ctx.beginPath();
    ctx.moveTo(x(start), y(values[start]));
    while (Number.isFinite(values[end])) {
      ctx.lineTo(x(end), y(values[end]));
      end++;
    }
    if (end - start > 1) {
      ctx.stroke();
      ctx.lineTo(x(end - 1), bottom);
      ctx.lineTo(x(start), bottom);
      ctx.closePath();
      ctx.globalAlpha = .23;
      ctx.fill();
      ctx.globalAlpha = 1;
    } else {
      ctx.save();
      ctx.fillStyle = accent;
      ctx.beginPath();
      ctx.arc(x(start), y(values[start]), 3, 0, Math.PI * 2);
      ctx.fill();
      ctx.restore();
    }
    start = end;
  }

  const index = Number(slider.value);
  const marker = values[index];
  ctx.strokeStyle = css.getPropertyValue("--muted");
  ctx.lineWidth = 1;
  ctx.setLineDash([3, 4]);
  ctx.beginPath();
  ctx.moveTo(x(index), 12);
  ctx.lineTo(x(index), bottom);
  ctx.stroke();
  ctx.setLineDash([]);
  if (Number.isFinite(marker)) {
    ctx.fillStyle = accent;
    ctx.beginPath();
    ctx.arc(x(index), y(marker), 4, 0, Math.PI * 2);
    ctx.fill();
  }
  const detail = dayLabel(current[index].date) + " · " +
    (Number.isFinite(marker) ? marker.toLocaleString("en-IN") + " " + unit : "No data");
  text(id + "-detail", detail);
  slider.setAttribute("aria-valuetext", detail);
  canvas.onpointermove = event => {
    const px = event.clientX - canvas.getBoundingClientRect().left;
    const selected = Math.max(0, Math.min(span, Math.round((px - left) / (right - left) * span)));
    if (Number(slider.value) === selected) return;
    slider.value = selected;
    draw(id, getter, unit, color);
  };
}

function renderCharts() {
  draw("trend", row => row.aqi, "AQI", "--chart-accent");
  draw("pollution", row => row.pollutants?.[pollutant.value], "µg/m³", "--pollutant-accent");
}

function setHistory(history, end) {
  const dates = new Map(history.map(row => [row.date, row]));
  current = end ? Array.from({length: Number(period.value)}, (_, i) => {
    const date = new Date(new Date(end).getTime() - (Number(period.value) - i - 1) * dayMs).toISOString().slice(0, 10);
    return dates.get(date) ?? {date};
  }) : [];
  for (const id of ["trend-date", "pollution-date"]) {
    el(id).max = Math.max(0, current.length - 1);
    el(id).value = el(id).max;
  }
  const counts = AirIndia.levels.map(() => 0);
  const valid = current.filter(row => Number.isFinite(row.aqi));
  for (const {aqi} of valid) counts[AirIndia.levels.findIndex(([max]) => aqi <= max)]++;
  let position = 0;
  const sectors = [];
  const legend = el("ring-legend");
  legend.replaceChildren();
  for (const [index, count] of counts.entries()) {
    if (!count) continue;
    const [, label, color] = AirIndia.levels[index];
    const end = position + count / valid.length * 100;
    sectors.push(color + " " + position + "% " + end + "%");
    position = end;
    const item = document.createElement("span");
    const swatch = document.createElement("i");
    swatch.style.background = color;
    item.append(swatch, label + " · " + count);
    legend.append(item);
  }
  el("aqi-ring").style.background = sectors.length ? "conic-gradient(" + sectors.join(",") + ")" : "";
  text("ring-total", valid.length || "—");
  if (!valid.length) legend.textContent = "No daily values";
  renderCharts();
}

function setNotice(message) {
  text("notice", message);
  el("notice").hidden = !message;
}

function renderSummary({latest, weather, prediction, pipeline}, archive, error = {}) {
  const live = source.value === "live";
  text("latest-title", live ? "Current US AQI" : "Latest daily AQI");
  text("aqi", latest?.aqi ?? "—");
  text("observed", latest ? live ? latest.updated_at.slice(11, 16) + " IST" : dayLabel(latest.date) : "—");
  text("category", latest?.category ?? "Unavailable");
  el("category").style.setProperty("--severity", latest?.color ?? "var(--accent)");
  const dominant = pollutants[latest?.dominant_pollutant];
  text("dominant", dominant ? dominant + " · " + Object.keys(latest.subindices ?? {}).length + "/6 sub-indices" : "");

  text("forecast", prediction?.aqi ?? "—");
  text("forecast-mode", archive ? "Archived" : live ? "CAMS" : "ML forecast");
  text("forecast-category", prediction?.category ?? "");
  el("forecast-category").hidden = !prediction;
  el("forecast-category").style.setProperty("--severity", prediction?.color ?? "var(--accent)");
  text("prediction-meta", prediction ? dayLabel(prediction.date) + " · " + prediction.model : error.prediction ?? "");
  text("forecast-input", prediction?.input_through
    ? "Inputs through " + dayLabel(prediction.input_through)
    : live && prediction ? "Maximum of tomorrow’s hourly US AQI estimates" : "");

  const provider = source.value === "demo" ? "Synthetic" : "Open-Meteo";
  text("weather-date", weather ? dayLabel(weather.date) + " · " + provider : error.weather ?? "");
  for (const [name, unit] of Object.entries(weatherUnits)) {
    const value = weather?.values[name];
    text(name, Number.isFinite(value) ? value.toLocaleString("en-IN", {maximumFractionDigits: 1}) + " " + unit : "—");
  }

  const run = pipeline?.latest_run;
  text("updated", latest?.updated_at ? (archive ? "Study recorded " : live ? "CAMS estimate at " : "Warehouse updated ") + timeLabel(latest.updated_at) : "");
  text("pipeline", run ? "Pipeline " + run.status + " · " + (run.report.valid ?? 0).toLocaleString("en-IN") + " valid rows" : "");
}

async function load() {
  controller?.abort();
  controller = new AbortController();
  const {signal} = controller;
  const archive = source.value === "study";
  const live = source.value === "live";
  if (archive) city.value = "Bengaluru";
  city.disabled = archive;
  const selected = live ? activePlace : locations?.places.find(place => place.name === city.value);
  text("heading", (selected?.name ?? city.value) + " air quality");
  text("trend-caption", live ? "Daily peak of hourly CAMS estimates" : "AirScope daily index");
  text("map-location", selected ? selected.name + " · " + selected.region : city.value);
  if (locations && selected) AirIndia.map("dashboard-map", {
    points: [...locations.places.slice(0, 70).filter(place => place.id !== selected.id), selected],
    selected: selected.id, code: selected.code,
  });
  text("provenance", sources[source.value] + (live ? " · US AQI · IST" : " · US EPA daily AQI · IST"));
  setNotice("Loading data…");
  csvLink = undefined;
  el("download").disabled = true;
  text("download-status", "");
  renderSummary({}, archive);
  setHistory([], null);

  if (live) {
    if (!selected) {
      setNotice("The city catalog is unavailable. Select the Bengaluru study to see the archived data.");
      return;
    }
    try {
      const data = await AirIndia.dashboard(selected, Number(period.value), signal);
      if (signal.aborted) return;
      renderSummary(data, false, {prediction: "Forecast unavailable for this location.", weather: "Weather unavailable."});
      setHistory(data.history, data.end);
      if (data.history.length) {
        const fields = Object.keys(pollutants);
        const rows = data.history.map(row => [row.date, row.aqi ?? "", ...fields.map(field => row.pollutants[field] ?? "")].join(","));
        csvLink = {data: [["date", "cams_peak_us_aqi", ...fields].join(","), ...rows, ""].join("\n"),
          name: "cams-" + selected.id + "-" + period.value + "d.csv"};
        el("download").disabled = false;
      }
      setNotice(data.latest ? "" : "Current AQI is unavailable for this location.");
    } catch {
      if (!signal.aborted) setNotice("Live CAMS data could not be loaded. Change a filter to retry, or select Bengaluru study.");
    }
    return;
  }

  if (archive) {
    try {
      const {run, header, history} = await studyData();
      if (signal.aborted) return;
      const visible = history.slice(-Number(period.value));
      renderSummary(run, true);
      setHistory(visible, run.latest.date);
      csvLink = {data: [header, ...visible.map(row => row.line)].join("\n") + "\n",
        name: "bengaluru-cams-study-" + period.value + "d.csv"};
      el("download").disabled = false;
      setNotice("Archived study · " + dayLabel(history[0].date) + " to " + dayLabel(run.latest.date) +
        ". The forecast is the saved study result.");
    } catch {
      if (!signal.aborted) setNotice("The archived study could not be loaded. Change the period to retry.");
    }
    return;
  }

  const query = new URLSearchParams({city: city.value, source: source.value});
  const range = new URLSearchParams(query);
  range.set("days", period.value);
  const tasks = ["latest", "history", "weather", "prediction", "pipeline"];
  const results = await Promise.allSettled(tasks.map(path => api(path, path === "history" ? range : query, signal)));
  if (signal.aborted) return;
  const data = Object.fromEntries(tasks.map((key, i) => [key, results[i].value]));
  const errors = Object.fromEntries(tasks.map((key, i) => [key, results[i].reason?.message]));
  renderSummary(data, false, errors);
  const end = localDate ? new Date(new Date(localDate).getTime() - dayMs).toISOString().slice(0, 10) : data.history?.at(-1)?.date;
  setHistory(data.history ?? [], end);
  if (data.history?.length) {
    csvLink = {url: "/api/export.csv?" + range};
    el("download").disabled = false;
  }
  const messages = [];
  if (source.value === "demo") messages.push("Synthetic demonstration data.");
  if (!data.latest && errors.latest) messages.push(errors.latest);
  if (data.latest && Date.now() - new Date(data.latest.date + "T23:59:59+05:30") > 2 * dayMs) {
    messages.push("Latest daily AQI is more than two days old.");
  }
  if (results.some(result => result.status === "rejected" && ![404, 409].includes(result.reason?.status))) {
    messages.push("Some requests failed. Change a filter to retry.");
  }
  if (["failed", "partial"].includes(data.pipeline?.latest_run?.status)) {
    messages.push("Latest ingestion ended with status " + data.pipeline.latest_run.status + ".");
  }
  setNotice(messages.join(" "));
}

function downloadCsv() {
  if (!csvLink) return;
  const link = document.createElement("a");
  const blobUrl = csvLink.data ? URL.createObjectURL(new Blob([csvLink.data], {type: "text/csv;charset=utf-8"})) : null;
  link.href = blobUrl ?? csvLink.url;
  link.download = csvLink.name ?? "";
  document.body.append(link);
  link.click();
  link.remove();
  if (blobUrl) setTimeout(() => URL.revokeObjectURL(blobUrl), 1000);
  text("download-status", "CSV download requested");
}

let savedTheme;
try { savedTheme = localStorage.getItem("airscope-theme"); } catch { /* Use the default theme. */ }
theme(savedTheme === "light" ? "light" : "dark");
el("theme").onclick = () => theme(document.documentElement.dataset.theme === "dark" ? "light" : "dark");
el("download").onclick = downloadCsv;
const observer = new ResizeObserver(renderCharts);
for (const id of ["trend", "pollution"]) observer.observe(el(id).parentElement);
function populateCities() {
  if (source.value === "live" && activePlace) {
    const choices = (locations?.places.slice(0, 40) ?? []).filter(place => place.id !== activePlace.id);
    city.replaceChildren(new Option(activePlace.name, activePlace.id),
      ...choices.map(place => new Option(place.name, place.id)), new Option("Browse all cities and towns…", "browse"));
  } else {
    city.replaceChildren(...(backendCities.length ? backendCities : ["Bengaluru"]).map(name => new Option(name)));
    if (source.value !== "study" && backendCities.includes(lastLiveCity)) city.value = lastLiveCity;
  }
}
city.addEventListener("change", () => {
  if (source.value === "live") {
    if (city.value === "browse") {
      city.value = activePlace.id;
      location.hash = "library";
      return;
    }
    activePlace = locations.byId.get(city.value);
  } else lastLiveCity = city.value;
  load();
});
source.addEventListener("change", () => { populateCities(); load(); });
document.addEventListener("airscope-place", event => {
  activePlace = event.detail;
  source.value = "live";
  populateCities();
  load();
});
period.addEventListener("change", () => load());
for (const control of [pollutant, el("trend-date"), el("pollution-date")]) control.addEventListener("input", renderCharts);

city.disabled = true;
source.disabled = true;
period.disabled = true;
setNotice("Loading data…");
Promise.allSettled([api("cities", undefined, AbortSignal.timeout(4000)), AirIndia.catalog]).then(([backend, catalog]) => {
  if (backend.status === "fulfilled") {
    localDate = backend.value.local_date;
    backendCities = backend.value.cities;
    if (backendCities.includes(params.get("city"))) lastLiveCity = params.get("city");
    for (const key of ["cams", "openaq", "demo"]) {
      const option = source.querySelector('[value="' + key + '"]');
      option.disabled = option.hidden = false;
    }
    el("api-docs").hidden = false;
  }
  if (catalog.status === "fulfilled") {
    locations = catalog.value;
    activePlace = locations.places.find(place => place.name === params.get("city") || place.id === params.get("city"))
      ?? locations.places.find(place => place.name === "Bengaluru");
  }
  const option = [...source.options].find(item => item.value === params.get("source") && !item.disabled);
  source.value = option?.value ?? (catalog.status === "fulfilled" ? "live" : "study");
  populateCities();
  source.disabled = false;
}).finally(() => {
  period.disabled = false;
  load();
});
