"use strict";

(() => {
  const canvas = document.getElementById("world-map");
  const list = document.getElementById("country-list");
  const search = document.getElementById("country-search");
  const count = document.getElementById("country-count");
  const tip = document.getElementById("world-hover");
  const selection = document.getElementById("world-selection");
  const overlay = document.getElementById("world-map-readings");
  const ctx = canvas.getContext("2d");
  const defaultTip = "Select a country";

  let request;
  let countries;
  let shapes;
  let selected;
  let hovered;
  let paths = [];
  let markers = [];
  let worldRequest;
  const readings = new Map();

  function location([name, lat, lon]) {
    return {id: lat.toFixed(2) + "," + lon.toFixed(2), name, lat, lon};
  }

  function record(place) {
    const value = readings.get(place.id);
    return value?.expires > Date.now() ? value : undefined;
  }

  function aqiColor(place) {
    return AirIndia.severity(record(place)?.aqi).color ?? AirIndia.unknownColor;
  }

  function normalize(text) {
    return text.normalize("NFD").replace(/\p{Diacritic}/gu, "").trim().toLocaleLowerCase("en");
  }

  function paint() {
    if (!shapes) return;
    const {width, height} = canvas.getBoundingClientRect();
    if (!width || !height) return;
    const ratio = window.devicePixelRatio || 1;
    canvas.width = Math.round(width * ratio);
    canvas.height = Math.round(height * ratio);
    ctx.scale(ratio, ratio);
    const scale = Math.min((width - 12) / 360, (height - 12) / 149);
    const project = (lon, lat) => [width / 2 + lon * scale, height / 2 + (lat * -1 + 14) * scale];
    const light = document.documentElement.dataset.theme === "light";
    const represented = new Set(shapes.map(([code]) => code));

    paths = shapes.map(([code, rings]) => {
      const path = new Path2D();
      for (const ring of rings) {
        ring.forEach(([lon, lat], i) => {
          const position = project(lon, lat);
          if (i) path.lineTo(...position);
          else path.moveTo(...position);
        });
        path.closePath();
      }
      const active = code === selected || code === hovered;
      const country = countries.get(code);
      const hasAQI = country && Number.isFinite(record(country.main)?.aqi);
      ctx.fillStyle = country ? aqiColor(country.main) : AirIndia.unknownColor;
      ctx.globalAlpha = hasAQI ? (light ? .64 : .69) : .25;
      ctx.fill(path, "evenodd");
      ctx.globalAlpha = 1;
      ctx.strokeStyle = active ? (light ? "#18364a" : "#eaf5ff") : (light ? "#527086" : "#0d2339");
      ctx.lineWidth = active ? 1.65 : .6;
      ctx.stroke(path);
      return {code, path};
    });

    const ordered = [...countries].sort(([a], [b]) => Number(a === selected) - Number(b === selected));
    markers = ordered.flatMap(([code, country]) => country.capitals.map(capital => {
      const position = project(capital.lon, capital.lat);
      const active = code === selected;
      if (!represented.has(code)) {
        ctx.beginPath();
        ctx.arc(...position, active ? 7 : 5, 0, Math.PI * 2);
        ctx.fillStyle = aqiColor(country.main);
        ctx.fill();
      }
      ctx.fillStyle = aqiColor(capital);
      ctx.strokeStyle = light ? "#284457" : "#071226";
      ctx.lineWidth = active ? 1.8 : 1;
      ctx.beginPath();
      ctx.arc(...position, active ? 4.8 : 2.7, 0, Math.PI * 2);
      ctx.fill();
      ctx.stroke();
      return {code, position};
    }));
  }

  function hit(event) {
    const {left, top} = canvas.getBoundingClientRect();
    const x = event.clientX - left;
    const y = event.clientY - top;
    const dot = markers.reduce((nearest, marker) => {
      const [cx, cy] = marker.position;
      const distance = Math.hypot(cx - x, cy - y);
      return distance < (nearest?.distance ?? 4) ? {code: marker.code, distance} : nearest;
    }, null);
    if (dot) return dot.code;
    ctx.save();
    ctx.resetTransform();
    const region = paths.find(({code, path}) => countries.has(code) && ctx.isPointInPath(path, x, y, "evenodd"));
    ctx.restore();
    return region?.code;
  }

  function renderSelection(loading = false) {
    const country = countries.get(selected);
    if (!country) return;
    selection.replaceChildren();
    overlay.replaceChildren();
    overlay.hidden = false;
    const heading = document.createElement("h3");
    heading.textContent = country.name;
    selection.append(heading);
    const overlayTitle = document.createElement("strong");
    overlayTitle.textContent = country.name;
    overlay.append(overlayTitle);
    const cards = document.createElement("div");
    cards.className = "world-reading-list";
    selection.append(cards);
    for (const [label, place] of [["Country AQI", country.main], ...country.capitals.map(capital => ["Capital AQI", capital])]) {
      const reading = record(place);
      const {category, color} = AirIndia.severity(reading?.aqi);
      const value = category ? "US AQI " + reading.aqi : loading ? "Loading AQI…" : "AQI unavailable";
      const row = document.createElement("div");
      row.className = "world-reading";
      row.style.setProperty("--aqi-color", color ?? AirIndia.unknownColor);
      const title = document.createElement("span");
      title.textContent = label + " · " + place.name;
      const score = document.createElement("strong");
      score.textContent = value + (category ? " · " + category : "");
      const time = document.createElement("small");
      time.textContent = reading?.time ? reading.time.replace("T", " ") + " IST" : "";
      row.append(title, score, time);
      cards.append(row);
      const mapValue = document.createElement("span");
      mapValue.style.setProperty("--aqi-color", color ?? AirIndia.unknownColor);
      mapValue.textContent = label + " · " + place.name + " · " + value;
      overlay.append(mapValue);
    }
  }

  async function loadReadings(places) {
    const unique = [...new Map(places.map(place => [place.id, place])).values()];
    const loaded = await AirIndia.latest(unique);
    for (const [id, value] of loaded) readings.set(id, value);
  }

  async function choose(code) {
    if (!code || !countries.has(code)) return;
    selected = code;
    const {capitals, main} = countries.get(code);
    renderSelection(true);
    for (const button of list.querySelectorAll("button")) {
      button.setAttribute("aria-pressed", String(button.dataset.code === code));
    }
    paint();
    await loadReadings([main, ...capitals]);
    if (selected === code) renderSelection();
    paint();
  }

  function renderList() {
    if (!countries) return;
    const query = normalize(search.value);
    const matches = [...countries].filter(([code, country]) => code !== "IN" &&
      normalize(country.name + " " + country.capitals.map(capital => capital.name).join(" ")).includes(query));
    count.textContent = matches.length === 1 ? "1 country" : matches.length + " countries";
    list.replaceChildren();
    for (const [code, country] of matches) {
      const item = document.createElement("li");
      const button = document.createElement("button");
      const nameLabel = document.createElement("strong");
      const capitalLabel = document.createElement("span");
      button.type = "button";
      button.dataset.code = code;
      button.setAttribute("aria-pressed", String(code === selected));
      nameLabel.textContent = country.name;
      capitalLabel.textContent = country.capitals.map(capital => capital.name).join(", ");
      button.append(nameLabel, capitalLabel);
      button.addEventListener("click", () => choose(code));
      item.append(button);
      list.append(item);
    }
  }

  function refreshReadings() {
    if (!countries || document.getElementById("world").hidden || document.hidden) return;
    const places = [...countries.values()].flatMap(country => [country.main, ...country.capitals]);
    const unique = [...new Map(places.map(place => [place.id, place])).values()];
    worldRequest ??= (async () => {
      for (let start = 0; start < unique.length; start += 36) {
        if (document.getElementById("world").hidden || document.hidden) break;
        await loadReadings(unique.slice(start, start + 36));
        if (selected) renderSelection();
        paint();
      }
    })().finally(() => { worldRequest = undefined; });
  }

  function load() {
    request ??= fetch("/static/india/world.json").then(response => {
      if (!response.ok) throw new Error("World directory request failed.");
      return response.json();
    }).then(data => {
      countries = new Map(data.countries.map(([code, name, capitals, main]) =>
        [code, {name, capitals: capitals.map(location), main: location(main)}]));
      shapes = data.shapes;
      renderList();
      paint();
    }).catch(() => {
      count.textContent = "The country directory could not be loaded. Return to this tab to retry.";
      request = undefined;
    });
    request.then(refreshReadings);
  }

  function updateHover(code) {
    if (code === hovered) return;
    hovered = code;
    tip.textContent = countries?.get(code)?.name ?? defaultTip;
    canvas.classList.toggle("map-target", Boolean(code));
    paint();
  }

  search.addEventListener("input", renderList);
  canvas.addEventListener("pointermove", event => updateHover(hit(event)));
  canvas.addEventListener("pointerleave", () => updateHover(undefined));
  canvas.addEventListener("click", event => choose(hit(event)));
  new ResizeObserver(paint).observe(canvas);
  new MutationObserver(paint).observe(document.documentElement, {attributes: true, attributeFilter: ["data-theme"]});
  document.addEventListener("airscope-view", event => { if (event.detail === "world") load(); });
  document.addEventListener("visibilitychange", refreshReadings);
  setInterval(refreshReadings, 5 * 60_000);
  if (location.hash === "#world") load();
})();
