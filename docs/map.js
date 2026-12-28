// The public map. It reads two files, data/sites.json and data/deals.json, both made from open data by src/open_map.py.

const BANDS = [                      // lowest score in the band, colour, label: the same colours as app.py
  [75, "#0e3d7e", "75 or more"],
  [60, "#1b64be", "60 to 75"],
  [40, "#338ced", "40 to 60"],
  [0, "#84b9f3", "under 40"],
];
const DEAL_COLOUR = "#eb6834";
const NEARBY_KM = 5;                 // how far we look for deals around a building
const element = (id) => document.getElementById(id);
const number = (value) => Math.round(value).toLocaleString("en-GB");

// Names come from OpenStreetMap, where anyone can edit, so we never put them on the page as HTML without this.
const safe = (text) => String(text).replace(/[&<>"']/g, (c) => `&#${c.charCodeAt(0)};`);

const map = L.map("map", { preferCanvas: true }).setView([51.505, -0.1], 10);
L.tileLayer("https://tile.openstreetmap.org/{z}/{x}/{y}.png", {
  maxZoom: 19,
  attribution: '&copy; <a href="https://www.openstreetmap.org/copyright">OpenStreetMap contributors</a>, Overture Maps Foundation',
}).addTo(map);
const siteLayer = L.layerGroup().addTo(map);
const dealLayer = L.layerGroup().addTo(map);
const ring = L.circleMarker([0, 0], { radius: 11, color: "#16202c", weight: 2.5, fill: false, interactive: false });

let sites = [];
let deals = [];

function colourOf(score) {
  return BANDS.find(([lowest]) => score >= lowest)[1];
}

function describeDeal(deal) {
  if (deal.deal_type === "letting") return `Let at £${number(deal.rent_gbp_sqm_pa)} per m² a year`;
  const facts = [];
  if (deal.price_gbp) facts.push(`£${(deal.price_gbp / 1e6).toFixed(1)}m`);
  if (deal.yield_pct) facts.push(`${deal.yield_pct}% yield`);
  return `Sold: ${facts.join(", ")}`;
}

function sizeOf(deal) {
  return deal.size_sqm ? `${number(deal.size_sqm)} m²` : "size not given";
}

function dateOf(deal) {
  return deal.quarter ? deal.quarter.replace("-", " ") : "Not given";
}

function sourceLink(deal) {
  return `<a href="${safe(deal.url)}" rel="noopener">${safe(deal.source)}</a>`;
}

// ---------- Filters ----------

function chosenSites() {
  const borough = element("borough").value, kind = element("kind").value;
  const size = Number(element("size").value), score = Number(element("score").value);
  return sites.filter((s) => (!borough || s.borough === borough) && (!kind || s.kind === kind)
    && s.footprint_sqm >= size && s.score >= score);
}

function update(moveMap) {
  const chosen = chosenSites();                              // already in order, best first
  element("count").textContent = `${number(chosen.length)} buildings`;
  siteLayer.clearLayers();
  for (const site of [...chosen].reverse()) {                // draw the best last, so they are on top
    L.circleMarker([site.lat, site.lon], { radius: 4, weight: 0.5, color: "#fff", fillColor: colourOf(site.score), fillOpacity: 0.9 })
      .on("click", () => select(site)).addTo(siteLayer);
  }
  if (element("show-deals").checked) drawDeals(); else dealLayer.clearLayers();
  drawTable(chosen.slice(0, 20));
  if (moveMap && chosen.length) map.fitBounds(L.latLngBounds(chosen.map((s) => [s.lat, s.lon])), { padding: [20, 20], maxZoom: 14 });
}

function drawTable(best) {
  const body = element("top");
  body.innerHTML = best.map((s) => `<tr><td class="num">${s.rank}</td><td class="num">${s.score.toFixed(1)}</td>
    <td><button type="button">${safe(s.name)}</button></td><td>${safe(s.postcode)}</td><td>${safe(s.borough)}</td>
    <td class="num">${number(s.footprint_sqm)}</td><td class="num">${number(s.pop_10km)}</td></tr>`).join("")
    || '<tr><td colspan="7">No buildings match. Try a smaller size or score.</td></tr>';
  body.querySelectorAll("button").forEach((button, i) => button.addEventListener("click", () => {
    map.setView([best[i].lat, best[i].lon], 14);
    select(best[i]);
    element("map").scrollIntoView({ block: "center" });
  }));
}

// ---------- Deals ----------

function drawDeals() {
  dealLayer.clearLayers();
  const places = new Map();                                  // several deals can share one road or estate: one dot for all
  for (const deal of deals) {
    const key = `${deal.lat},${deal.lon}`;
    places.set(key, [...(places.get(key) || []), deal]);
  }
  for (const group of places.values()) {
    const items = group.map((d) => `<li>${safe(d.address)}: ${describeDeal(d)}, ${sizeOf(d)}, ${dateOf(d)} (${sourceLink(d)})</li>`);
    L.circleMarker([group[0].lat, group[0].lon], { radius: 7, weight: 1.5, color: "#fff", fillColor: DEAL_COLOUR, fillOpacity: 1 })
      .bindPopup(`<strong>${group.length === 1 ? "1 deal" : `${group.length} deals`} at ${safe(group[0].place_name)}</strong><ul>${items.join("")}</ul>`)
      .addTo(dealLayer);
  }
}

function select(site) {
  ring.setLatLng([site.lat, site.lon]).addTo(map);
  L.popup({ offset: [0, -6] }).setLatLng([site.lat, site.lon]).setContent(
    `<strong>${safe(site.name)}</strong><br>${safe(site.kind)}, nearest postcode ${safe(site.postcode)}, ${safe(site.borough)}<br>
     Score ${site.score.toFixed(1)}, rank ${number(site.rank)} of ${number(sites.length)}<br>
     ${number(site.footprint_sqm)} m² on the ground, ${number(site.pop_10km)} people within 10 km`).openOn(map);

  const nearby = deals.map((d) => ({ ...d, km: map.distance([site.lat, site.lon], [d.lat, d.lon]) / 1000 }))
    .filter((d) => d.km <= NEARBY_KM).sort((a, b) => a.km - b.km);
  element("nearby-title").textContent = `Deals within ${NEARBY_KM} km of ${site.name}, ${site.postcode}`;
  element("nearby-note").textContent = nearby.length
    ? "Most are old, so use them to compare places, not as today's rent."
    : "None. There are only 37 deals, mostly in west and north-west London.";
  element("nearby").hidden = !nearby.length;
  element("nearby").tBodies[0].innerHTML = nearby.map((d) => `<tr><td class="num">${d.km.toFixed(1)} km</td><td>${safe(d.address)}</td>
    <td>${describeDeal(d)}</td><td class="num">${d.size_sqm ? number(d.size_sqm) : "–"}</td><td>${dateOf(d)}</td><td>${sourceLink(d)}</td></tr>`).join("");
}

// ---------- Start ----------

function fillOptions(id, column) {
  const values = [...new Set(sites.map((s) => s[column]))].sort();
  element(id).append(...values.map((value) => new Option(value, value)));
}

async function readJson(path) {
  const reply = await fetch(path);
  if (!reply.ok) throw new Error(`${path}: ${reply.status}`);
  return reply.json();
}

async function start() {
  const [table, dealRows] = await Promise.all([readJson("data/sites.json"), readJson("data/deals.json")]);
  sites = table.rows.map((row) => Object.fromEntries(table.columns.map((column, i) => [column, row[i]])));
  deals = dealRows;
  fillOptions("borough", "borough");
  fillOptions("kind", "kind");
  element("legend").innerHTML = BANDS.map(([, colour, label]) => `<li><i style="background:${colour}"></i>Score ${label}</li>`).join("")
    + `<li><i style="background:${DEAL_COLOUR}"></i>Deals</li>`;
  element("filters").addEventListener("change", (event) => update(event.target.id === "borough"));
  update(false);
}

start().catch(() => { element("count").textContent = "The data didn't load. Please refresh the page."; });
