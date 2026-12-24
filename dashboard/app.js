// GreenTech Analytics — Multi-Cloud Climate Dashboard (Vanilla JS, zero build step)

const SAMPLE_BASELINES = {
  jaipur: { city: "Jaipur", country: "IN", temp: 16.1, hum: 50, liveOffset: 1.8, aqi: 3, aqiLabel: "Moderate (demo)" },
  delhi: { city: "Delhi", country: "IN", temp: 15.3, hum: 65, liveOffset: 2.1, aqi: 4, aqiLabel: "Poor (demo)" },
  mumbai: { city: "Mumbai", country: "IN", temp: 25.4, hum: 64, liveOffset: 0.9, aqi: 3, aqiLabel: "Moderate (demo)" },
  bengaluru: { city: "Bengaluru", country: "IN", temp: 20.9, hum: 64, liveOffset: 0.6, aqi: 2, aqiLabel: "Fair (demo)" },
  chennai: { city: "Chennai", country: "IN", temp: 25.2, hum: 79, liveOffset: 1.4, aqi: 2, aqiLabel: "Fair (demo)" },
  london: { city: "London", country: "GB", temp: 5.8, hum: 82, liveOffset: -1.1, aqi: 1, aqiLabel: "Good (demo)" },
  "new york": { city: "New York", country: "US", temp: 3.6, hum: 62, liveOffset: -3.2, aqi: 1, aqiLabel: "Good (demo)" },
  tokyo: { city: "Tokyo", country: "JP", temp: 7.8, hum: 53, liveOffset: 0.5, aqi: 2, aqiLabel: "Fair (demo)" },
};

const els = {
  awsUrl: document.getElementById("awsUrl"),
  azureUrl: document.getElementById("azureUrl"),
  bearerToken: document.getElementById("bearerToken"),
  primaryProvider: document.getElementById("primaryProvider"),
  demoPreviewToggle: document.getElementById("demoPreviewToggle"),
  failoverToggle: document.getElementById("failoverToggle"),
  simulateFailureToggle: document.getElementById("simulateFailureToggle"),
  searchForm: document.getElementById("searchForm"),
  cityInput: document.getElementById("cityInput"),
  compareBtn: document.getElementById("compareBtn"),
  errorBanner: document.getElementById("errorBanner"),
  servedBadge: document.getElementById("servedBadge"),
  modeBadge: document.getElementById("modeBadge"),
  tempVal: document.getElementById("tempVal"),
  anomalyPill: document.getElementById("anomalyPill"),
  conditionVal: document.getElementById("conditionVal"),
  humidityVal: document.getElementById("humidityVal"),
  humidityBaseVal: document.getElementById("humidityBaseVal"),
  aqiVal: document.getElementById("aqiVal"),
  aqiDetailVal: document.getElementById("aqiDetailVal"),
  riskVal: document.getElementById("riskVal"),
  latencyVal: document.getElementById("latencyVal"),
  advisoryText: document.getElementById("advisoryText"),
  metaLine: document.getElementById("metaLine"),
  awsCompareLabel: document.getElementById("awsCompareLabel"),
  azureCompareLabel: document.getElementById("azureCompareLabel"),
  awsBar: document.getElementById("awsBar"),
  azureBar: document.getElementById("azureBar"),
  eventLog: document.getElementById("eventLog"),
  clearLogBtn: document.getElementById("clearLogBtn"),
};

// Persist non-sensitive URLs in sessionStorage only
["awsUrl", "azureUrl", "bearerToken"].forEach((id) => {
  const saved = sessionStorage.getItem("gt_" + id);
  if (saved) els[id].value = saved;
  els[id].addEventListener("input", () => sessionStorage.setItem("gt_" + id, els[id].value));
});

function logEvent(message, level = "info") {
  const ts = new Date().toLocaleTimeString();
  const colors = { info: "text-slate-300", ok: "text-emerald-300", warn: "text-amber-300", err: "text-rose-300" };
  const row = document.createElement("div");
  row.className = colors[level] || colors.info;
  row.textContent = `[${ts}] ${message}`;
  els.eventLog.prepend(row);
}

function showError(msg) {
  if (!msg) {
    els.errorBanner.classList.add("hidden");
    els.errorBanner.textContent = "";
    return;
  }
  els.errorBanner.textContent = msg;
  els.errorBanner.classList.remove("hidden");
}

function buildDemoPayload(provider, city) {
  const key = city.trim().toLowerCase();
  const entry = SAMPLE_BASELINES[key];
  if (!entry) {
    const err = new Error(`City "${city}" not in built-in demo preview sample.`);
    err.status = 404;
    throw err;
  }
  const currentTemp = Number((entry.temp + entry.liveOffset).toFixed(1));
  const delta = Number((currentTemp - entry.temp).toFixed(1));
  const absDelta = Math.abs(delta);
  const risk = absDelta >= 5 ? "high" : absDelta >= 3 ? "elevated" : absDelta >= 1.5 ? "moderate" : "low";
  return {
    provider,
    city: entry.city,
    country: entry.country,
    timestamp_utc: new Date().toISOString(),
    data_mode: "demo_preview",
    degraded: false,
    fallback_used: false,
    weather: {
      city: entry.city,
      country: entry.country,
      temp_c: currentTemp,
      humidity_pct: Math.min(98, Math.max(15, entry.hum + 3)),
      condition: "Demo Preview Sample",
    },
    air_quality: { aqi_index: entry.aqi, aqi_label: entry.aqiLabel },
    baseline: { avg_temp_c: entry.temp, avg_humidity_pct: entry.hum, source_tag: "demo_preview" },
    analysis: {
      temp_anomaly_c: delta,
      humidity_anomaly_pct: 3,
      climate_risk_level: risk,
      advisory: `Simulated response (${delta >= 0 ? "+" : ""}${delta} C vs sample December baseline). Toggle off Demo Preview to query live AWS/Azure URLs.`,
    },
    meta: { processing_ms: provider === "AWS" ? 18 : 24, auth_mode: "demo_preview", baseline_source: "browser_sample", baseline_cache_hit: true },
  };
}

async function callProvider(provider, city) {
  const started = performance.now();
  if (els.simulateFailureToggle.checked && provider === els.primaryProvider.value) {
    await new Promise((r) => setTimeout(r, 90));
    throw new Error(`Simulated primary outage on ${provider}`);
  }
  if (els.demoPreviewToggle.checked) {
    const delay = provider === "AWS" ? 110 + Math.random() * 60 : 145 + Math.random() * 75;
    await new Promise((r) => setTimeout(r, delay));
    return { data: buildDemoPayload(provider, city), elapsedMs: Math.round(performance.now() - started) };
  }

  const baseUrl = (provider === "AWS" ? els.awsUrl.value : els.azureUrl.value).trim();
  if (!baseUrl) throw new Error(`${provider} endpoint URL is not configured.`);

  const url = `${baseUrl}${baseUrl.includes("?") ? "&" : "?"}city=${encodeURIComponent(city)}`;
  const headers = {};
  const token = els.bearerToken.value.trim();
  if (token) headers["Authorization"] = `Bearer ${token}`;

  const resp = await fetch(url, { method: "GET", headers });
  const elapsedMs = Math.round(performance.now() - started);
  const body = await resp.json().catch(() => ({}));
  if (!resp.ok) {
    const err = new Error(body.message || `${provider} returned HTTP ${resp.status}`);
    err.status = resp.status;
    throw err;
  }
  return { data: body, elapsedMs };
}

function renderResult(data, elapsedMs, failedOverFrom = null) {
  const provider = data.provider || "Unknown";
  els.servedBadge.textContent = failedOverFrom ? `Served by ${provider} (failover)` : `Served by ${provider}`;
  els.servedBadge.className = failedOverFrom
    ? "px-3 py-1 rounded-full text-xs font-semibold bg-amber-500/20 text-amber-300 border border-amber-500/40"
    : "px-3 py-1 rounded-full text-xs font-semibold bg-emerald-500/20 text-emerald-300 border border-emerald-500/40";

  els.modeBadge.textContent = data.data_mode || "unknown";
  els.tempVal.textContent = `${data.weather?.temp_c ?? "--"}°C`;

  const delta = data.analysis?.temp_anomaly_c;
  if (delta === null || delta === undefined) {
    els.anomalyPill.textContent = "No delta";
  } else {
    els.anomalyPill.textContent = `${delta >= 0 ? "+" : ""}${delta.toFixed(1)}°C vs base`;
  }
  els.conditionVal.textContent = `${data.city}, ${data.country} · ${data.weather?.condition || "--"}`;

  els.humidityVal.textContent = `${data.weather?.humidity_pct ?? "--"}%`;
  els.humidityBaseVal.textContent = `Monthly baseline: ${data.baseline?.avg_humidity_pct ?? "--"}%`;

  els.aqiVal.textContent = data.air_quality?.aqi_index ? `AQI ${data.air_quality.aqi_index}` : "N/A";
  els.aqiDetailVal.textContent = data.air_quality?.aqi_label || "Unavailable";

  const risk = (data.analysis?.climate_risk_level || "unknown").toUpperCase();
  els.riskVal.textContent = risk;
  els.latencyVal.textContent = `Round-trip: ${elapsedMs} ms (server: ${data.meta?.processing_ms ?? "--"} ms)`;
  els.advisoryText.textContent = data.analysis?.advisory || "No advisory returned.";
  els.metaLine.textContent = `Auth: ${data.meta?.auth_mode ?? "--"} · Source: ${data.meta?.baseline_source ?? "--"} · Cache hit: ${data.meta?.baseline_cache_hit ?? "--"}`;
}

async function fetchWithFailover(city) {
  showError("");
  const primary = els.primaryProvider.value;
  const secondary = primary === "Azure" ? "AWS" : "Azure";

  try {
    const res = await callProvider(primary, city);
    renderResult(res.data, res.elapsedMs);
    logEvent(`${primary} served ${city} in ${res.elapsedMs} ms (${res.data.data_mode}).`, "ok");
  } catch (err) {
    logEvent(`${primary} failed for ${city}: ${err.message}`, "warn");
    if (!els.failoverToggle.checked || err.status === 404) {
      showError(err.message);
      return;
    }
    try {
      const fallbackRes = await callProvider(secondary, city);
      renderResult(fallbackRes.data, fallbackRes.elapsedMs, primary);
      logEvent(`Failover succeeded: ${secondary} served ${city} in ${fallbackRes.elapsedMs} ms.`, "ok");
    } catch (err2) {
      logEvent(`Secondary ${secondary} also failed: ${err2.message}`, "err");
      showError(`Both providers failed. ${primary}: ${err.message} | ${secondary}: ${err2.message}`);
    }
  }
}

async function compareBoth() {
  showError("");
  const city = els.cityInput.value.trim() || "Jaipur";
  const [awsRes, azureRes] = await Promise.allSettled([
    callProvider("AWS", city),
    callProvider("Azure", city),
  ]);

  const awsMs = awsRes.status === "fulfilled" ? awsRes.value.elapsedMs : null;
  const azureMs = azureRes.status === "fulfilled" ? azureRes.value.elapsedMs : null;
  const maxMs = Math.max(awsMs || 1, azureMs || 1, 1);

  if (awsMs !== null) {
    els.awsCompareLabel.textContent = `${awsMs} ms · OK`;
    els.awsBar.style.width = `${Math.max(12, Math.round((awsMs / maxMs) * 100))}%`;
    logEvent(`Compare AWS (${city}): ${awsMs} ms.`, "ok");
  } else {
    els.awsCompareLabel.textContent = `Error: ${awsRes.reason.message}`;
    els.awsBar.style.width = "0%";
    logEvent(`Compare AWS failed: ${awsRes.reason.message}`, "err");
  }

  if (azureMs !== null) {
    els.azureCompareLabel.textContent = `${azureMs} ms · OK`;
    els.azureBar.style.width = `${Math.max(12, Math.round((azureMs / maxMs) * 100))}%`;
    logEvent(`Compare Azure (${city}): ${azureMs} ms.`, "ok");
  } else {
    els.azureCompareLabel.textContent = `Error: ${azureRes.reason.message}`;
    els.azureBar.style.width = "0%";
    logEvent(`Compare Azure failed: ${azureRes.reason.message}`, "err");
  }
}

els.searchForm.addEventListener("submit", (e) => {
  e.preventDefault();
  fetchWithFailover(els.cityInput.value.trim());
});

els.compareBtn.addEventListener("click", compareBoth);
els.clearLogBtn.addEventListener("click", () => (els.eventLog.innerHTML = ""));

document.querySelectorAll(".city-chip").forEach((chip) => {
  chip.addEventListener("click", () => {
    els.cityInput.value = chip.dataset.city;
    fetchWithFailover(chip.dataset.city);
  });
});

// Initial preview load on open
fetchWithFailover("Jaipur");
