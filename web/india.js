"use strict";

const AirIndia = (() => {
  const get = id => document.getElementById(id);
  const levels = [
    [50, "Good", "#42e4ae"], [100, "Moderate", "#f5d572"],
    [150, "Unhealthy for Sensitive Groups", "#fb9a63"], [200, "Unhealthy", "#ff727e"],
    [300, "Very Unhealthy", "#ba8cff"], [Infinity, "Hazardous", "#e467a5"],
  ];
  const unknownColor = "#8194ac";
  const severity = value => {
    if (!Number.isFinite(value)) return {};
    const [, category, color] = levels.find(([max]) => value <= max);
    return {category, color};
  };
  const fields = {pm25: "pm2_5", pm10: "pm10", co: "carbon_monoxide", no2: "nitrogen_dioxide", so2: "sulphur_dioxide", o3: "ozone"};
  const number = new Intl.NumberFormat("en-IN");
  const endpoints = {
    air: "https://air-quality-api.open-meteo.com/v1/air-quality",
    weather: "https://api.open-meteo.com/v1/forecast",
    geocoding: "https://geocoding-api.open-meteo.com/v1/search",
  };

  async function json(url, signal) {
    const response = await fetch(url, {signal});
    if (!response.ok) throw new Error("Data provider returned HTTP " + response.status + ".");
    return response.json();
  }

  const catalog = json("/static/india/catalog.json").then(({regions, cities}) => {
    const byRegion = Object.fromEntries(Object.keys(regions).map(code => [code, []]));
    const names = Object.entries(regions).sort((a, b) => a[1][0].localeCompare(b[1][0], "en-IN"));
    const places = cities.map(([id, name, code, lat, lon, population, alias]) => {
      const region = regions[code][0];
      const search = normalize(name + " " + alias + " " + region);
      const place = {id, name, code, lat, lon, population, region, search};
      byRegion[code].push(place);
      return place;
    });
    return {regions, byRegion, names, places, byId: new Map(places.map(place => [place.id, place]))};
  });
  const outlines = json("/static/india/map.json");

  function normalize(value) {
    return value.normalize("NFD").replace(/\p{Diacritic}/gu, "").trim().toLocaleLowerCase("en-IN");
  }

  function url(endpoint, places, params) {
    const query = new URLSearchParams({
      latitude: places.map(place => place.lat).join(","),
      longitude: places.map(place => place.lon).join(","),
      timezone: "Asia/Kolkata",
      ...params,
    });
    return endpoints[endpoint] + "?" + query;
  }

  const latestCache = new Map();

  async function latest(places, refresh = false) {
    const remaining = places.filter(place => refresh || (latestCache.get(place.id)?.expires ?? 0) < Date.now());
    const batches = Array.from({length: Math.ceil(remaining.length / 12)}, (_, i) => remaining.slice(i * 12, (i + 1) * 12));
    await Promise.allSettled(batches.map(async group => {
      const result = await json(url("air", group, {current: "us_aqi", domains: "cams_global"}), AbortSignal.timeout(12000));
      const rows = Array.isArray(result) ? result : [result];
      if (rows.length !== group.length) throw new Error("Unexpected AQI response.");
      for (const [i, place] of group.entries()) {
        const current = rows[i].current;
        latestCache.set(place.id, {aqi: current?.us_aqi ?? null, time: current?.time, expires: Date.now() + 10 * 60_000});
      }
    }));
    return new Map(places.map(place => [place.id, latestCache.get(place.id)]));
  }

  async function dashboard(place, days, signal) {
    const bounded = AbortSignal.any([signal, AbortSignal.timeout(15000)]);
    const [air, weather] = await Promise.allSettled([
      json(url("air", [place], {
        current: "us_aqi", hourly: ["us_aqi", ...Object.values(fields)].join(","),
        past_days: days, forecast_days: 2, domains: "cams_global",
      }), bounded),
      json(url("weather", [place], {
        hourly: "temperature_2m,relative_humidity_2m,wind_speed_10m,precipitation", past_days: 1, forecast_days: 1,
      }), bounded),
    ]);
    if (air.status !== "fulfilled") throw air.reason;
    const {current, hourly} = air.value;
    if (!current?.time || !hourly?.time) throw new Error("No time series returned for this location.");
    const today = current.time.slice(0, 10);
    const shift = (date, days) => new Date(Date.parse(date) + days * 86_400_000).toISOString().slice(0, 10);
    const tomorrow = shift(today, 1);
    const end = shift(today, -1);
    const groups = new Map();
    for (let index = 0; index < hourly.time.length; index++) {
      const date = hourly.time[index].slice(0, 10);
      if (!groups.has(date)) groups.set(date, []);
      groups.get(date).push(index);
    }
    const samples = (field, indices) => indices.map(i => hourly[field]?.[i]).filter(Number.isFinite);
    const average = values => values.length ? Number((values.reduce((sum, v) => sum + v, 0) / values.length).toFixed(2)) : null;
    const peak = indices => {
      const values = samples("us_aqi", indices);
      return values.length ? Math.max(...values) : null;
    };
    const history = [...groups].filter(([date]) => date < today).map(([date, indices]) => ({
      date, aqi: peak(indices),
      pollutants: Object.fromEntries(Object.entries(fields).map(([name, field]) => [name, average(samples(field, indices))])),
    }));
    const aq = current.us_aqi;
    const forecast = peak(groups.get(tomorrow) ?? []);
    const weatherHours = weather.value?.hourly;
    const previousDay = weatherHours?.time.flatMap((time, i) => time.startsWith(end) ? [i] : []) ?? [];
    const met = (field) => previousDay.map(i => weatherHours[field]?.[i]).filter(Number.isFinite);
    const rain = met("precipitation");
    return {
      history, end,
      latest: Number.isFinite(aq) ? {aqi: aq, date: today, updated_at: current.time + "+05:30", ...severity(aq)} : undefined,
      prediction: Number.isFinite(forecast) ? {aqi: forecast, date: tomorrow, model: "CAMS peak", ...severity(forecast)} : undefined,
      weather: previousDay.length ? {date: end, values: {
        temperature: average(met("temperature_2m")), humidity: average(met("relative_humidity_2m")),
        wind: average(met("wind_speed_10m")), precipitation: rain.length ? rain.reduce((sum, v) => sum + v, 0) : null,
      }} : undefined,
    };
  }

  const mapStates = new Map();
  const hitRegions = new Map();
  const hoveredRegions = new Map();
  const smallRegions = ["01", "05", "07", "14", "22", "52"];
  let mapRegions;
  let regionAnchors = [];
  let representatives = new Map();
  let regionRequest;
  let hasRegionResults = false;

  for (const legend of document.querySelectorAll(".aqi-map-key")) {
    for (const [, label, color] of [...levels, [null, "Unavailable", unknownColor]]) {
      const item = document.createElement("li");
      const swatch = document.createElement("span");
      swatch.style.setProperty("--key-color", color);
      item.append(swatch, label);
      legend.append(item);
    }
  }

  function regionReading(code) {
    const reading = latestCache.get(representatives.get(code)?.id);
    return reading?.expires > Date.now() ? reading : undefined;
  }

  function paintMap(canvas, rings, {points, selected, readings, code}) {
    const {width, height} = canvas.getBoundingClientRect();
    if (!width || !height) return;
    const ratio = window.devicePixelRatio || 1;
    canvas.width = Math.round(width * ratio);
    canvas.height = Math.round(height * ratio);
    const ctx = canvas.getContext("2d");
    ctx.scale(ratio, ratio);
    const lite = document.documentElement.dataset.theme === "light";
    const scale = Math.min((width - 30) / 32, (height - 24) / 30);
    const project = (lon, lat) => [width / 2 + (lon - 83) * scale, height / 2 + (22 - lat) * scale];
    const cx = width / 2, cy = height / 2;
    ctx.strokeStyle = lite ? "#b9d7e366" : "#4388bd26";
    ctx.lineWidth = 1;
    for (let radius = 28; radius < Math.max(width, height) * .59; radius += 31) {
      ctx.beginPath();
      ctx.ellipse(cx, cy, radius * 1.18, radius, 0, 0, Math.PI * 2);
      ctx.stroke();
    }
    const shapes = new Map();
    for (const [state, paths] of Object.entries(rings)) {
      const highlight = state === code || state === hoveredRegions.get(canvas.id);
      const shape = new Path2D();
      for (const ring of paths) {
        for (const [i, [lon, lat]] of ring.entries()) {
          const coordinates = project(lon, lat);
          if (i === 0) shape.moveTo(...coordinates);
          else shape.lineTo(...coordinates);
        }
        shape.closePath();
      }
      const color = severity(regionReading(state)?.aqi).color;
      ctx.globalAlpha = color ? (lite ? .66 : .72) : .28;
      ctx.fillStyle = color ?? unknownColor;
      ctx.fill(shape, "evenodd");
      ctx.globalAlpha = 1;
      ctx.strokeStyle = highlight ? (lite ? "#18364a" : "#eaf5ff") : (lite ? "#527086" : "#0d2339");
      ctx.lineWidth = highlight ? 1.75 : .85;
      ctx.stroke(shape);
      shapes.set(state, shape);
    }
    for (const place of points) {
      const [x, y] = project(place.lon, place.lat);
      const pick = place.id === selected;
      const reading = readings?.get(place.id);
      ctx.beginPath();
      ctx.fillStyle = severity(reading?.aqi).color ?? (pick ? "#56fbe2" : lite ? "#3d82b7" : "#568ecd");
      if (pick) { ctx.shadowBlur = 18; ctx.shadowColor = ctx.fillStyle; }
      ctx.arc(x, y, pick ? 5 : readings ? 3.6 : 2, 0, Math.PI * 2);
      ctx.fill();
      ctx.shadowBlur = 0;
      if (pick) {
        ctx.beginPath();
        ctx.strokeStyle = ctx.fillStyle;
        ctx.arc(x, y, 10, 0, Math.PI * 2);
        ctx.stroke();
      }
    }
    const anchors = regionAnchors.map(place => ({
      code: place.code, position: project(place.lon, place.lat),
    }));
    for (const {code, position: [x, y]} of anchors) {
      const active = code === hoveredRegions.get(canvas.id);
      ctx.beginPath();
      ctx.arc(x, y, active ? 4.5 : 3.2, 0, Math.PI * 2);
      ctx.fillStyle = severity(regionReading(code)?.aqi).color ?? unknownColor;
      ctx.fill();
      ctx.strokeStyle = lite ? "#425e73" : "#bce0f5";
      ctx.lineWidth = 1;
      ctx.stroke();
    }
    hitRegions.set(canvas.id, {shapes, anchors});
  }

  function map(id, options) {
    mapStates.set(id, options);
    outlines.then(rings => paintMap(get(id), rings, mapStates.get(id))).catch(() => {});
  }

  const observer = new ResizeObserver(entries => {
    for (const {target} of entries) if (mapStates.has(target.id)) map(target.id, mapStates.get(target.id));
  });
  function hitRegion(canvas, event) {
    const hit = hitRegions.get(canvas.id);
    if (!hit) return undefined;
    const bounds = canvas.getBoundingClientRect();
    const x = event.clientX - bounds.left;
    const y = event.clientY - bounds.top;
    const anchor = hit.anchors.find(({position: [left, top]}) => Math.hypot(x - left, y - top) <= 7);
    if (anchor) return anchor.code;
    const ctx = canvas.getContext("2d");
    ctx.save();
    ctx.resetTransform();
    const region = [...hit.shapes].find(([, path]) => ctx.isPointInPath(path, x, y, "evenodd"))?.[0];
    ctx.restore();
    return region;
  }

  function updateTooltip(id, code) {
    const tooltip = get(id + "-tip");
    const place = representatives.get(code);
    tooltip.hidden = !place;
    if (!place) return;

    const reading = regionReading(code);
    const {category, color} = severity(reading?.aqi);
    const [region, city, aqi, timestamp] = tooltip.children;
    region.textContent = place.region;
    city.textContent = place.name;
    aqi.textContent = category ? "US AQI " + reading.aqi + " · " + category
      : hasRegionResults ? "US AQI unavailable" : "Loading US AQI…";
    timestamp.textContent = category && reading.time ? reading.time.replace("T", " ") + " IST" : "";
    tooltip.style.setProperty("--aqi-color", color ?? unknownColor);
  }

  function positionTooltip(tooltip, event) {
    const surface = tooltip.parentElement.getBoundingClientRect();
    const x = event.clientX - surface.left;
    const y = event.clientY - surface.top;
    const width = tooltip.offsetWidth;
    const height = tooltip.offsetHeight;
    const gap = 12;
    const left = x + width + gap <= surface.width ? x + gap : x - width - gap;
    const top = y + height + gap <= surface.height ? y + gap : y - height - gap;
    tooltip.style.left = Math.max(0, left) + "px";
    tooltip.style.top = Math.max(0, top) + "px";
  }

  for (const id of ["dashboard-map", "library-map"]) {
    const canvas = get(id);
    const tip = get(id + "-tip");
    observer.observe(canvas);
    const hover = code => {
      if (hoveredRegions.get(id) === code) return;
      hoveredRegions.set(id, code);
      canvas.classList.toggle("map-target", Boolean(code));
      updateTooltip(id, code);
      if (mapStates.has(id)) map(id, mapStates.get(id));
    };
    canvas.addEventListener("pointermove", event => {
      hover(hitRegion(canvas, event));
      if (!tip.hidden) positionTooltip(tip, event);
    });
    canvas.addEventListener("pointerleave", () => hover(undefined));
    canvas.addEventListener("click", event => selectRegion(hitRegion(canvas, event)));
  }
  new MutationObserver(() => { for (const [id, options] of mapStates) map(id, options); })
    .observe(document.documentElement, {attributes: true, attributeFilter: ["data-theme"]});

  let page = 0;
  let taskId = 0;
  let libraryReady;
  let requestedRegion;
  let geocoding;
  const size = 15;
  const filter = get("region-filter");
  const search = get("place-search");
  const regionList = get("region-list");

  function setRoute() {
    const requested = location.hash.slice(1);
    const view = ["dashboard", "library", "world"].includes(requested) ? requested : "dashboard";
    for (const panel of document.querySelectorAll(".view")) panel.hidden = panel.id !== view;
    for (const link of document.querySelectorAll(".top nav a")) {
      if (link.hash === "#" + view) link.setAttribute("aria-current", "page");
      else link.removeAttribute("aria-current");
    }
    if (requested) window.scrollTo(0, 0);
    if (view === "library") {
      libraryReady ??= setupLibrary();
      libraryReady.then(applyRegionSelection);
    }
    refreshVisibleRegions();
    document.dispatchEvent(new CustomEvent("airscope-view", {detail: view}));
  }

  function selectRegion(code) {
    if (!code || !mapRegions?.[code]) return;
    requestedRegion = code;
    if (location.hash !== "#library") location.hash = "library";
    else libraryReady?.then(applyRegionSelection);
  }

  function applyRegionSelection() {
    if (!requestedRegion || get("library").hidden) return;
    filter.value = requestedRegion;
    requestedRegion = undefined;
    search.value = "";
    page = 0;
    showLibrary();
    get("city-list-title").focus({preventScroll: true});
    get("city-list").scrollIntoView({block: "start"});
  }

  const dashboardRegion = get("dashboard-region");
  catalog.then(({regions, names, byRegion}) => {
    mapRegions = regions;
    representatives = new Map(names.map(([code]) => [code, byRegion[code][0]]));
    regionAnchors = smallRegions.map(code => byRegion[code][0]);
    dashboardRegion.append(...names.map(([code, [name, isTerritory]]) =>
      new Option(name + (isTerritory ? " (UT)" : ""), code)));
    for (const [id, options] of mapStates) map(id, options);
    refreshVisibleRegions();
  }).catch(() => { dashboardRegion.disabled = true; });
  dashboardRegion.addEventListener("change", () => {
    selectRegion(dashboardRegion.value);
    dashboardRegion.value = "";
  });

  async function setupLibrary() {
    try {
      const {names, places, byRegion} = await catalog;
      const options = names.map(([code, [name, isTerritory]]) => new Option(name + (isTerritory ? " (UT)" : ""), code));
      filter.append(...options);
      get("region-total").textContent = "28 states · 8 union territories · " + number.format(places.length) + " locations";
      for (const [code, [name]] of names) {
        const row = document.createElement("button");
        row.type = "button";
        row.className = "region-button";
        const label = document.createElement("span");
        const value = document.createElement("span");
        const region = document.createElement("strong");
        region.textContent = name;
        const city = document.createElement("small");
        city.textContent = byRegion[code][0].name;
        label.append(region, city);
        row.append(label, value);
        row.dataset.region = code;
        row.addEventListener("click", () => selectRegion(code));
        regionList.append(row);
      }
      if (!requestedRegion) showLibrary();
      renderRegionRows();
    } catch {
      get("city-results").textContent = "The India location catalog could not be loaded.";
    }
  }

  function renderRegionRows() {
    for (const button of regionList.children) {
      const code = button.dataset.region;
      const place = representatives.get(code);
      const record = regionReading(code);
      const value = button.lastElementChild;
      value.textContent = Number.isFinite(record?.aqi) ? record.aqi : "—";
      const {color} = severity(record?.aqi);
      value.style.color = color ? "color-mix(in srgb, " + color + " 61%, var(--ink))" : "";
      button.title = place.name + (record?.time ? " · " + record.time.replace("T", " ") + " IST" : " · AQI unavailable");
      button.setAttribute("aria-label", place.region + ", " + place.name + ", AQI " + value.textContent);
    }
  }

  function loadRegions(refresh = false) {
    if (!representatives.size) return;
    regionRequest ??= latest([...representatives.values()], refresh).then(() => {
      hasRegionResults = true;
      renderRegionRows();
      for (const [id, options] of mapStates) {
        const code = hoveredRegions.get(id);
        if (code) updateTooltip(id, code);
        map(id, options);
      }
    }).finally(() => { regionRequest = undefined; });
    return regionRequest;
  }

  function refreshVisibleRegions() {
    if (!document.hidden && (!get("dashboard").hidden || !get("library").hidden)) loadRegions();
  }

  async function showLibrary(refresh = false) {
    const token = ++taskId;
    geocoding?.abort();
    const {places, regions, byRegion, byId} = await catalog;
    if (token !== taskId) return;
    const query = normalize(search.value);
    const matches = (filter.value ? byRegion[filter.value] : places).filter(place => !query || place.search.includes(query));
    let external = false;
    let externalUnavailable = false;
    if (!matches.length && query.length >= 3) {
      get("place-rows").replaceChildren();
      get("city-results").textContent = "Searching additional locations…";
      geocoding = new AbortController();
      try {
        const region = regions[filter.value]?.[0];
        const query = new URLSearchParams({
          name: search.value.trim() + (region ? ", " + region : ""),
          countryCode: "IN", count: "30", language: "en",
        });
        const data = await json(endpoints.geocoding + "?" + query, AbortSignal.any([geocoding.signal, AbortSignal.timeout(8000)]));
        if (token !== taskId) return;
        for (const entry of data.results ?? []) {
          if (entry.country_code !== "IN" || !entry.feature_code?.startsWith("PPL")) continue;
          const code = Object.entries(regions).find(([, [name, , id]]) =>
            id === String(entry.admin1_id) || name === entry.admin1)?.[0];
          if (filter.value && code !== filter.value) continue;
          const id = String(entry.id);
          const place = byId.get(id) ?? {id, name: entry.name, code, region: regions[code]?.[0] ?? entry.admin1 ?? "India",
            lat: entry.latitude, lon: entry.longitude};
          byId.set(id, place);
          matches.push(place);
        }
        external = true;
      } catch {
        if (token !== taskId) return;
        externalUnavailable = true;
      }
    }
    const pageCount = Math.max(1, Math.ceil(matches.length / size));
    page = Math.min(page, pageCount - 1);
    const visible = matches.slice(page * size, (page + 1) * size);
    const rows = get("place-rows");
    rows.replaceChildren();
    get("previous-places").disabled = page === 0;
    get("next-places").disabled = page + 1 >= pageCount;
    get("page-counter").textContent = "Page " + number.format(page + 1) + " of " + number.format(pageCount);
    get("library-map-title").textContent = filter.value ? regions[filter.value][0] + " AQI map" : "India AQI map";
    get("city-list-title").textContent = filter.value ? regions[filter.value][0] + " city and town AQI" : "City and town readings";
    get("map-coverage").textContent = visible.length + " on this page";
    get("city-results").textContent = matches.length
      ? number.format(matches.length) + (external ? " geocoding matches" : " matching locations") + " · Current gridded CAMS US AQI"
      : externalUnavailable ? "No catalog matches. Additional location search is unavailable." : "No matching locations.";
    for (const place of visible) {
      const row = rows.insertRow();
      const button = document.createElement("button");
      button.type = "button";
      button.className = "city-link";
      button.textContent = place.name;
      button.onclick = () => {
        location.hash = "dashboard";
        document.dispatchEvent(new CustomEvent("airscope-place", {detail: place}));
      };
      row.insertCell().append(button);
      row.insertCell().textContent = place.region;
      row.insertCell().textContent = "Loading…";
      row.insertCell().textContent = "—";
    }
    map("library-map", {points: visible, code: filter.value});
    if (!visible.length) return;
    const readings = await latest(visible, refresh);
    if (token !== taskId) return;
    for (const [i, place] of visible.entries()) {
      const value = readings.get(place.id);
      const {color, category} = severity(value?.aqi);
      rows.rows[i].cells[2].textContent = category ? value.aqi + " · " + category : "Unavailable";
      rows.rows[i].cells[2].style.color = color ? "color-mix(in srgb, " + color + " 61%, var(--ink))" : "";
      rows.rows[i].cells[3].textContent = value?.time?.replace("T", " ") ?? "—";
    }
    map("library-map", {points: visible, readings, code: filter.value});
  }

  filter.addEventListener("change", () => { page = 0; showLibrary(); });
  let searchTimer;
  search.addEventListener("input", () => {
    clearTimeout(searchTimer);
    searchTimer = setTimeout(() => { page = 0; showLibrary(); }, 250);
  });
  get("previous-places").onclick = () => { page--; showLibrary(); };
  get("next-places").onclick = () => { page++; showLibrary(); };
  get("refresh-places").onclick = () => { showLibrary(true); loadRegions(true); };
  document.addEventListener("visibilitychange", refreshVisibleRegions);
  setInterval(refreshVisibleRegions, 5 * 60_000);
  window.addEventListener("hashchange", setRoute);
  setRoute();
  return {catalog, dashboard, latest, levels, map, severity, unknownColor};
})();
