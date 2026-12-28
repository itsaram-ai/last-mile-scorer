// The public map. It reads four files in data/, all made from open data by src/open_map.py and src/open_basemap.py.

const BANDS = [                      // lowest score in the band, colour, colour of the number on top of it, label
  [75, "#003d2b", "#fff", "75 or more"],
  [60, "#1a7a53", "#fff", "60 to 75"],
  [40, "#5aa881", "#12231c", "40 to 60"],
  [0, "#a3cdb5", "#12231c", "under 40"],
];
const SMALL_SQM = 200, LARGE_SQM = 5000;                       // same size score as src/score_sites.py
const LONDON = { south: 51.28, north: 51.70, west: -0.52, east: 0.34 };
const WHOLE_CITY = [[51.31, -0.48], [51.69, 0.30]];
const NEARBY_KM = 5;                 // how far we look for deals around a place
const PAGE = 25;                     // rows added to the list at a time
const STREETS_FROM_ZOOM = 13;        // closer than this we show OpenStreetMap's street map
const NAMES_FROM_ZOOM = 10;         // further out than this, borough names would hide the dots
const SAVED_KEY = "last-mile-saved";

const element = (id) => document.getElementById(id);
const number = (value) => Math.round(value).toLocaleString("en-GB");
const people = (value) => (value >= 1e6 ? `${(value / 1e6).toFixed(2)} million` : number(Math.round(value / 1000) * 1000));
// Names come from OpenStreetMap, where anyone can edit, so we never put them on the page as HTML without this.
const safe = (text) => String(text).replace(/[&<>"']/g, (c) => `&#${c.charCodeAt(0)};`);

let sites = [], deals = [], squares = [], boroughShapes = {};
let shown = PAGE;                    // how many rows of the list are visible
let view = "find";                   // the open tab
let place = null;                    // the place being checked: a building, a postcode or a point on the map
let saved = new Set(readSaved());

// ---------- Settings chosen on the page ----------

const range = () => Number(document.querySelector("[name=range]:checked").value);
const peopleWeight = () => Number(element("weight").value) / 100;
const reach = (site) => site[`pop_${range()}km`];
const bandOf = (score) => BANDS.find(([lowest]) => score >= lowest);

// ---------- Score ----------

// Gives every building its place in the list, from 0 to 1. Equal values share the average place, like pandas' rank(pct=True).
function addPeopleScore(column) {
  const order = [...sites].sort((a, b) => a[column] - b[column]);
  for (let i = 0; i < order.length;) {
    let end = i;
    while (end < order.length && order[end][column] === order[i][column]) end++;
    for (let j = i; j < end; j++) order[j][`${column}_score`] = (i + end + 1) / 2 / order.length;
    i = end;
  }
}

function sizeScore(sqm) {
  const size = Math.min(Math.max(sqm, SMALL_SQM), LARGE_SQM);
  return Math.log(size / SMALL_SQM) / Math.log(LARGE_SQM / SMALL_SQM);
}

function rankSites() {
  const weight = peopleWeight(), column = `pop_${range()}km_score`;
  for (const site of sites) site.score = 100 * (weight * site[column] + (1 - weight) * site.size_score);
  sites.sort((a, b) => b.score - a.score);
  sites.forEach((site, i) => { site.rank = i + 1; });
}

// ---------- Map ----------

const map = L.map("map", { zoomControl: false, zoomSnap: 0.25, minZoom: 9, maxBounds: [[50.9, -1.4], [52.1, 1.2]] });
L.control.zoom({ position: "topright" }).addTo(map);
map.attributionControl.setPrefix('<a href="https://leafletjs.com">Leaflet</a>')
  .addAttribution('&copy; <a href="https://www.openstreetmap.org/copyright">OpenStreetMap contributors</a>, Overture Maps Foundation');
map.fitBounds(WHOLE_CITY);

map.createPane("base").style.cssText = "z-index:150;pointer-events:none";       // under the street map, which covers it close up
const baseCanvas = L.canvas({ pane: "base", padding: 0.3 });
const dotCanvas = L.canvas({ padding: 0.3, tolerance: 4 });
const streets = L.tileLayer("https://tile.openstreetmap.org/{z}/{x}/{y}.png", { minZoom: STREETS_FROM_ZOOM, maxZoom: 19 }).addTo(map);
const siteLayer = L.featureGroup().addTo(map);
const boroughLayer = L.featureGroup().addTo(map);
const dealLayer = L.featureGroup().addTo(map);
const placeLayer = L.layerGroup().addTo(map);
const nameLayer = L.layerGroup().addTo(map);
const names = [];                    // borough names and where they go
const tip = L.tooltip({ direction: "top", offset: [0, -8] });

// The longest outline of a borough is its main part. The others are small islands or holes.
function largest(rings) {
  return rings.reduce((a, b) => (b.length > a.length ? b : a));
}

function drawBase(base) {
  const quiet = { renderer: baseCanvas, interactive: false };
  boroughShapes = base.boroughs;
  for (const [name, rings] of Object.entries(base.boroughs)) {
    L.polygon(rings.map((ring) => [ring]), { ...quiet, color: "#c3d0c9", weight: 1, fillColor: "#f1f5f2", fillOpacity: 1 }).addTo(map);
    names.push({ name, bounds: L.latLngBounds(rings.flat()), marker: L.marker(L.latLngBounds(largest(rings)).getCenter(), { interactive: false, keyboard: false,
      icon: L.divIcon({ className: "name", iconSize: [0, 0], html: `<span>${safe(name)}</span>` }) }) });
  }
  L.polygon([base.water], { ...quiet, stroke: false, fillColor: "#bcd3dc", fillOpacity: 1, fillRule: "evenodd" }).addTo(map);
  L.polyline(base.primary, { ...quiet, color: "#dbe4df", weight: 1 }).addTo(map);
  L.polyline(base.trunk, { ...quiet, color: "#b3c5bb", weight: 1.75 }).addTo(map);
  L.polyline(base.motorway, { ...quiet, color: "#9bb1a6", weight: 2.75 }).addTo(map);
  map.on("zoomend", placeNames);
  placeNames();
}

// Shows the borough names that fit at this zoom without touching each other, the largest boroughs first.
function placeNames() {
  nameLayer.clearLayers();
  if (map.getZoom() < NAMES_FROM_ZOOM || map.getZoom() >= STREETS_FROM_ZOOM) return;
  const taken = [];
  const area = ({ bounds }) => (bounds.getNorth() - bounds.getSouth()) * (bounds.getEast() - bounds.getWest());
  for (const { name, marker } of [...names].sort((a, b) => area(b) - area(a))) {
    const { x, y } = map.project(marker.getLatLng()), half = name.length * 3.6 + 6;
    if (taken.some((t) => Math.abs(t.x - x) < t.half + half && Math.abs(t.y - y) < 16)) continue;
    taken.push({ x, y, half });
    marker.addTo(nameLayer);
  }
}

function drawSites(chosen) {
  siteLayer.clearLayers();
  for (let i = chosen.length - 1; i >= 0; i--) {             // the best last, so they are on top
    const marker = L.circleMarker([chosen[i].lat, chosen[i].lon], { renderer: dotCanvas, bubblingMouseEvents: false,
      radius: 4, weight: 0.75, color: "#fff", fillColor: bandOf(chosen[i].score)[1], fillOpacity: 1 });
    marker.site = chosen[i];
    marker.addTo(siteLayer);
  }
}

function describeDeal(deal) {
  if (deal.deal_type === "letting") return `Let at £${number(deal.rent_gbp_sqm_pa)} per m² a year`;
  const facts = [];
  if (deal.price_gbp) facts.push(`£${(deal.price_gbp / 1e6).toFixed(1)}m`);
  if (deal.yield_pct) facts.push(`${deal.yield_pct}% yield`);
  return `Sold for ${facts.join(", ")}`;
}

function dealFacts(deal) {
  const size = deal.size_sqm ? `${number(deal.size_sqm)} m²` : "size not given";
  const date = deal.quarter ? deal.quarter.replace("-", " ") : "date not given";
  return `${size}, ${date}, from <a href="${safe(deal.url)}" rel="noopener">${safe(deal.source)}</a>`;
}

function drawDeals() {
  const places = new Map();                                  // several deals can share one road or estate: one marker for all
  for (const deal of deals) {
    const key = `${deal.lat},${deal.lon}`;
    places.set(key, [...(places.get(key) || []), deal]);
  }
  for (const group of places.values()) {
    const items = group.map((d) => `<li>${safe(d.address)}<br>${describeDeal(d)}<br><span>${dealFacts(d)}</span></li>`);
    L.circleMarker([group[0].lat, group[0].lon], { renderer: dotCanvas, bubblingMouseEvents: false,
      radius: 6, weight: 2, color: "#12231c", fillColor: "#ffd000", fillOpacity: 1 })
      .bindPopup(`<strong>${group.length === 1 ? "1 deal" : `${group.length} deals`} at ${safe(group[0].place_name)}</strong><ul>${items.join("")}</ul>`)
      .addTo(dealLayer);
  }
}

function drawKey() {
  const areas = view === "boroughs";
  const rows = BANDS.map(([, colour, , label]) => `<li><i class="${areas ? "area" : ""}" style="background:${colour}"></i>${label}</li>`);
  if (!areas) rows.push('<li><i class="deal"></i>Letting or sale</li>');
  element("key").innerHTML = `<b>${areas ? "Score of a typical building" : "Score out of 100"}</b><ul>${rows.join("")}</ul>`;
}

siteLayer.on("mouseover", ({ layer }) => tip.setLatLng(layer.getLatLng())
  .setContent(`${safe(layer.site.name)}: ${layer.site.score.toFixed(0)}`).addTo(map));
siteLayer.on("mouseout", () => tip.remove());
siteLayer.on("click", ({ layer }) => openSite(layer.site));
map.on("click", ({ latlng }) => {
  if (view !== "boroughs") openPoint(latlng.lat, latlng.lng, "Point on the map");
});

// ---------- Find sites ----------

function chosenSites() {
  const borough = element("borough").value, kind = element("kind").value, road = Number(element("road").value) || Infinity;
  const smallest = Number(element("min-size").value), largest = Number(element("max-size").value) || Infinity;
  return sites.filter((s) => (!borough || s.borough === borough) && (!kind || s.kind === kind)
    && s.footprint_sqm >= smallest && s.footprint_sqm <= largest && s.main_road_km <= road);
}

const keyOf = (site) => `${site.lat},${site.lon}`;

function scoreBadge(score) {
  const [, colour, text] = bandOf(score);
  return `<span class="score" style="background:${colour};color:${text}">${score.toFixed(0)}</span>`;
}

function siteRow(site) {
  const isSaved = saved.has(keyOf(site));
  return `<li data-key="${keyOf(site)}"><button type="button" class="site">${scoreBadge(site.score)}
    <strong>${safe(site.name)}</strong>
    <span class="facts">${safe(site.postcode)}, ${safe(site.borough)}<br>${number(site.footprint_sqm)} m², ${people(reach(site))} people</span></button>
    <button type="button" class="save" aria-pressed="${isSaved}" aria-label="Save ${safe(site.name)}, ${safe(site.postcode)}">${isSaved ? "Saved" : "Save"}</button></li>`;
}

function drawList(chosen) {
  element("count").textContent = chosen.length === 1 ? "1 building" : `${number(chosen.length)} buildings`;
  element("results").innerHTML = chosen.slice(0, shown).map(siteRow).join("")
    || '<li class="empty">No buildings match. Try a wider size, another borough, or any distance from a main road.</li>';
  element("more").hidden = chosen.length <= shown;
  element("download").hidden = !chosen.length;
}

// ---------- Check a place ----------

// Counts the people around any point from squares of about 500 m, so it is close but not exact.
function peopleAround(lat, lon) {
  const totals = { 5: 0, 10: 0, 20: 0 }, middle = L.latLng(lat, lon);
  for (let i = 0; i < squares.length; i += 3) {
    const metres = middle.distanceTo([squares[i] / 1e4, squares[i + 1] / 1e4]);
    for (const km of [5, 10, 20]) if (metres <= km * 1000) totals[km] += squares[i + 2];
  }
  return totals;
}

function openSite(site) {
  place = { ...site, title: site.name, detail: `${site.kind}, nearest postcode ${site.postcode}, ${site.borough}`,
    people: { 5: site.pop_5km, 10: site.pop_10km, 20: site.pop_20km }, site };
  showView("place");
}

function openPoint(lat, lon, title, detail = "") {
  if (lat < LONDON.south || lat > LONDON.north || lon < LONDON.west || lon > LONDON.east) {
    searchNote("That place is outside London. The map only covers London.", true);
    return false;
  }
  searchNote("Or click anywhere on the map.");
  place = { lat, lon, title, detail, people: peopleAround(lat, lon) };
  showView("place");
  return true;
}

function searchNote(text, wrong = false) {
  element("search-note").textContent = text;
  element("search-note").classList.toggle("wrong", wrong);
}

async function searchPostcode(event) {
  event.preventDefault();
  const typed = element("postcode").value.trim().toUpperCase();
  if (!/^[A-Z]{1,2}\d[A-Z\d]? ?\d[A-Z]{2}$/.test(typed)) return searchNote("Type a full postcode, such as E16 2BZ.", true);
  searchNote("Looking it up…");
  try {
    const reply = await fetch(`https://api.postcodes.io/postcodes/${encodeURIComponent(typed)}`);
    if (reply.status === 404) return searchNote("There is no postcode like that. Check the spelling.", true);
    if (!reply.ok) throw new Error(reply.status);
    const { result } = await reply.json();
    if (result.latitude === null) return searchNote("That postcode has no position. Try one next to it.", true);
    if (openPoint(result.latitude, result.longitude, result.postcode, result.admin_district || "")) {
      map.fitBounds(L.latLng(result.latitude, result.longitude).toBounds(range() * 2000));
    }
  } catch {
    searchNote("The postcode service didn't answer. Try again, or click the place on the map.", true);
  }
}

function drawPlace() {
  placeLayer.clearLayers();
  if (view !== "place" || !place) {
    if (!place) element("place").innerHTML = '<p class="empty">You will see how many people live around it, how that compares with other sites, and the deals nearby.</p>';
    return;
  }
  const spot = [place.lat, place.lon], quiet = { renderer: dotCanvas, interactive: false };
  L.circle(spot, { ...quiet, radius: range() * 1000, color: "#004d36", weight: 2.5, fillColor: "#004d36", fillOpacity: 0.06 }).addTo(placeLayer);
  L.circleMarker(spot, { ...quiet, radius: 9, color: "#12231c", weight: 3, fill: false }).addTo(placeLayer);

  const here = place.people[range()];
  const share = Math.round(100 * sites.filter((s) => reach(s) < here).length / sites.length);
  const rows = [5, 10, 20].map((km) => `<div class="${km === range() ? "chosen" : ""}"><dt>Within ${km} km</dt><dd>${people(place.people[km])}</dd></div>`);
  const from = L.latLng(spot);
  const near = (items) => items.map((item) => ({ item, km: from.distanceTo([item.lat, item.lon]) / 1000 })).sort((a, b) => a.km - b.km);
  const nearbyDeals = near(deals).filter(({ km }) => km <= NEARBY_KM);
  const best = near(sites).filter(({ item, km }) => km <= 1 && item !== place.site).map(({ item }) => item)
    .sort((a, b) => b.score - a.score).slice(0, 5);
  const isSaved = place.site && saved.has(keyOf(place.site));

  element("place").innerHTML = `
    <div class="sign"><div><h2>${safe(place.title)}</h2>${place.detail ? `<p>${safe(place.detail)}</p>` : ""}
      <dl aria-label="People living nearby">${rows.join("")}</dl></div></div>
    <p class="verdict">${here ? `More people live within ${range()} km of here than around ${share}% of the ${number(sites.length)} buildings on this map.` : "Nobody lives this close."}</p>
    ${place.site ? `<p class="note">Score ${place.site.score.toFixed(0)}, number ${number(place.site.rank)} of ${number(sites.length)}.
      ${number(place.site.footprint_sqm)} m² on the ground, ${place.site.main_road_km.toFixed(1)} km from a main road.</p>
      <button type="button" class="action" id="save-place" aria-pressed="${isSaved}">${isSaved ? "Remove from saved" : "Save this building"}</button>` : ""}
    <h3>Best buildings within 1 km</h3>
    <ol class="results">${best.map(siteRow).join("") || '<li class="empty">There are none on this map.</li>'}</ol>
    <h3>Deals within ${NEARBY_KM} km</h3>
    ${nearbyDeals.length ? '<p class="note">Most are from 2017. Use them to compare places, not as today\'s rent.</p>' : ""}
    <ol class="deals">${nearbyDeals.map(({ item, km }) => `<li>${safe(item.address)}<br>${describeDeal(item)}<span>${km.toFixed(1)} km away, ${dealFacts(item)}</span></li>`).join("")
      || '<li class="empty">None. The map has only 37 deals, mostly in west and north-west London.</li>'}</ol>`;
}

// ---------- Boroughs ----------

function median(values) {
  const order = [...values].sort((a, b) => a - b), middle = order.length >> 1;
  return order.length % 2 ? order[middle] : (order[middle - 1] + order[middle]) / 2;
}

function drawBoroughs() {
  boroughLayer.clearLayers();
  if (view !== "boroughs") return;
  const rows = Object.keys(boroughShapes).map((name) => {
    const inside = sites.filter((s) => s.borough === name);
    return { name, count: inside.length, people: median(inside.map(reach)), score: median(inside.map((s) => s.score)),
      area: inside.reduce((sum, s) => sum + s.footprint_sqm, 0) / 10_000 };
  });
  const by = element("borough-sort").value, most = Math.max(...rows.map((r) => r[by]));
  const label = { people: (r) => `${people(r.people)} people`, count: (r) => `${number(r.count)} buildings`, area: (r) => `${number(r.area)} hectares` }[by];
  rows.sort((a, b) => b[by] - a[by]);
  element("borough-list").innerHTML = rows.map((r) => `<li><button type="button" data-borough="${safe(r.name)}"><strong>${safe(r.name)}${by === "count" ? "" : `<small>${number(r.count)} buildings</small>`}</strong>
    <span class="value">${label(r)}</span><span class="track"><i style="width:${(100 * r[by] / most).toFixed(1)}%"></i></span></button></li>`).join("");
  for (const row of rows) {
    L.polygon(boroughShapes[row.name].map((ring) => [ring]), { renderer: dotCanvas, bubblingMouseEvents: false,
      color: "#fff", weight: 1.5, fillColor: bandOf(row.score)[1], fillOpacity: 0.88 })
      .on("click", () => openBorough(row.name))
      .on("mousemove", ({ latlng }) => tip.setLatLng(latlng).setContent(`${safe(row.name)}: ${label(row)}`).addTo(map))
      .on("mouseout", () => tip.remove()).addTo(boroughLayer);
  }
}

function openBorough(name) {
  tip.remove();
  element("borough").value = name;
  shown = PAGE;
  showView("find");
  zoomToBorough();
}

function zoomToBorough() {
  const name = element("borough").value;
  if (name) map.fitBounds(L.latLngBounds(boroughShapes[name].flat()), { padding: [20, 20] });
}

// ---------- Saved buildings ----------

function readSaved() {
  try { return JSON.parse(localStorage.getItem(SAVED_KEY)) || []; } catch { return []; }
}

function toggleSaved(key) {
  if (!saved.delete(key)) saved.add(key);
  try { localStorage.setItem(SAVED_KEY, JSON.stringify([...saved])); } catch { /* private window: keep them until the page closes */ }
  update();
}

function savedSites() {
  return sites.filter((s) => saved.has(keyOf(s)));
}

function drawSaved() {
  const list = savedSites();
  element("saved-count").textContent = list.length;
  if (!list.length) {
    element("saved").innerHTML = '<p class="empty">Nothing saved yet. Press Save next to a building, and compare your choices here side by side.</p>';
    return;
  }
  const row = (name, value) => `<tr><th scope="row">${name}</th>${list.map((s) => `<td>${value(s)}</td>`).join("")}</tr>`;
  element("saved").innerHTML = `<div class="compare" tabindex="0" role="region" aria-label="Saved buildings compared"><table>
    <thead><tr><td></td>${list.map((s) => `<th scope="col"><button type="button" data-open="${keyOf(s)}">${safe(s.name)}</button></th>`).join("")}</tr></thead><tbody>
    ${row("Score", (s) => scoreBadge(s.score))}
    ${row("Postcode", (s) => safe(s.postcode))}${row("Borough", (s) => safe(s.borough))}
    ${row("Size", (s) => `${number(s.footprint_sqm)} m²`)}
    ${[5, 10, 20].map((km) => row(`People, ${km} km`, (s) => people(s[`pop_${km}km`]))).join("")}
    ${row("Main road", (s) => `${s.main_road_km.toFixed(1)} km`)}${row("Building", (s) => safe(s.kind))}
    ${row("", (s) => `<button type="button" class="text" data-remove="${keyOf(s)}" aria-label="Remove ${safe(s.name)}">Remove</button>`)}
    </tbody></table></div><button type="button" class="action" id="download-saved">Download as a spreadsheet</button>`;
}

function download(list, name) {
  const columns = ["rank", "score", "name", "kind", "postcode", "borough", "footprint_sqm", "pop_5km", "pop_10km", "pop_20km", "main_road_km", "lat", "lon"];
  const cell = (value) => {
    let text = typeof value === "number" ? String(Math.round(value * 1e5) / 1e5) : value;
    if (typeof value === "string" && /^[=+\-@]/.test(text)) text = `'${text}`;        // stops a spreadsheet reading a name as a formula
    return `"${text.replaceAll('"', '""')}"`;
  };
  const lines = [columns.join(","), ...list.map((s) => columns.map((c) => cell(c === "score" ? Math.round(s.score * 10) / 10 : s[c])).join(",")),
    '"Data: OpenStreetMap contributors and Overture Maps Foundation (ODbL), OS, Royal Mail and National Statistics data (OGL)"'];
  const link = document.createElement("a");
  link.href = URL.createObjectURL(new Blob(["\ufeff" + lines.join("\r\n")], { type: "text/csv" }));
  link.download = name;
  link.click();
  setTimeout(() => URL.revokeObjectURL(link.href), 1000);
}

// ---------- Keep everything in step ----------

function update() {
  if (!sites.length) return;
  const weight = Math.round(peopleWeight() * 100);
  element("weight-text").textContent = `People ${weight}%, size ${100 - weight}%`;
  rankSites();
  const chosen = chosenSites();
  drawList(chosen);
  tip.remove();
  if (view === "boroughs") { siteLayer.clearLayers(); dealLayer.remove(); } else { drawSites(view === "saved" ? savedSites() : chosen); }
  drawBoroughs();
  drawPlace();
  drawSaved();
  if (view !== "boroughs") { dealLayer.addTo(map); dealLayer.bringToFront(); }
  drawKey();
}

function showView(name) {
  view = name;
  for (const tab of document.querySelectorAll("[role=tab]")) {
    const open = tab.id === `tab-${name}`;
    tab.setAttribute("aria-selected", open);
    tab.tabIndex = open ? 0 : -1;
    element(tab.getAttribute("aria-controls")).hidden = !open;
  }
  element("map").classList.toggle("on-dark", name === "boroughs");
  update();
  element(`view-${name}`).scrollTop = 0;
}

// On a phone the panel sits under the map, so a choice far down the list needs the page to move back up.
function backToPanel() {
  const top = element("panel").getBoundingClientRect().top;
  if (top < 0) window.scrollBy(0, top);
}

// The buttons under "What it's good for" set the whole tool up for one job.
const USES = {
  depot: { view: "find", range: 10, weight: 80, "min-size": "1000", "max-size": "", road: "1" },
  bikes: { view: "find", range: 5, weight: 100, "min-size": "200", "max-size": "500", road: "" },
  place: { view: "place", range: 10 },
  boroughs: { view: "boroughs", range: 10, weight: 80 },
};

function startUse(name) {
  const use = USES[name];
  document.querySelector(`[name=range][value="${use.range}"]`).checked = true;
  if (use.view === "find") for (const id of ["borough", "kind"]) element(id).value = "";
  for (const id of ["weight", "min-size", "max-size", "road"]) if (id in use) element(id).value = use[id];
  shown = PAGE;
  showView(use.view);
  document.querySelector(".app").scrollIntoView();
  if (use.view !== "place") map.fitBounds(WHOLE_CITY);
  if (name === "place") element("postcode").focus({ preventScroll: true });
}

function listen() {
  const tabs = [...document.querySelectorAll("[role=tab]")];
  tabs.forEach((tab, i) => {
    tab.addEventListener("click", () => {
      showView(tab.id.replace("tab-", ""));
      if (view === "boroughs") map.fitBounds(WHOLE_CITY);
      if (view === "saved" && savedSites().length) map.fitBounds(savedSites().map(({ lat, lon }) => [lat, lon]), { padding: [60, 60], maxZoom: 13 });
    });
    tab.addEventListener("keydown", ({ key }) => {
      const step = { ArrowRight: 1, ArrowLeft: -1 }[key];
      if (step) { const next = tabs[(i + step + tabs.length) % tabs.length]; next.focus(); next.click(); }
    });
  });
  let waiting = false;                                       // moving the slider fires many events: redraw once per frame
  element("weight").addEventListener("input", () => {
    if (waiting) return;
    waiting = true;
    requestAnimationFrame(() => { waiting = false; update(); });
  });
  element("filters").addEventListener("submit", (event) => event.preventDefault());
  element("filters").addEventListener("change", ({ target }) => {
    if (target.id === "weight") return;
    shown = PAGE;
    update();
    if (target.id === "borough") zoomToBorough();
  });
  document.querySelector(".range").addEventListener("change", update);
  element("borough-sort").addEventListener("change", update);
  element("more").addEventListener("click", () => { shown += PAGE; drawList(chosenSites()); });
  element("download").addEventListener("click", () => download(chosenSites(), "london-sites.csv"));
  element("search").addEventListener("submit", searchPostcode);
  element("borough-list").addEventListener("click", ({ target }) => {
    const button = target.closest("[data-borough]");
    if (button) openBorough(button.dataset.borough);
  });
  element("panel").addEventListener("click", ({ target }) => {
    const row = target.closest("li[data-key]"), button = target.closest("button");
    if (!button) return;
    if (button.id === "save-place") return toggleSaved(keyOf(place.site));
    if (button.id === "download-saved") return download(savedSites(), "saved-sites.csv");
    if (button.dataset.remove) return toggleSaved(button.dataset.remove);
    if (row && button.classList.contains("save")) return toggleSaved(row.dataset.key);
    const key = button.dataset.open || (row && row.dataset.key);
    if (key) {
      const site = sites.find((s) => keyOf(s) === key);
      map.setView([site.lat, site.lon], Math.max(map.getZoom(), 12));
      openSite(site);
      backToPanel();
    }
  });
  document.querySelectorAll("[data-use]").forEach((button) => button.addEventListener("click", () => startUse(button.dataset.use)));
}

// ---------- Start ----------

async function readJson(path) {
  const reply = await fetch(path);
  if (!reply.ok) throw new Error(`${path}: ${reply.status}`);
  return reply.json();
}

async function start() {
  const base = readJson("data/basemap.json").then(drawBase);
  const [table, dealRows, squareList] = await Promise.all([readJson("data/sites.json"), readJson("data/deals.json"), readJson("data/people.json"), base]);
  sites = table.rows.map((row) => Object.fromEntries(table.columns.map((column, i) => [column, row[i]])));
  deals = dealRows;
  squares = squareList;
  for (const km of [5, 10, 20]) addPeopleScore(`pop_${km}km`);
  for (const site of sites) site.size_score = sizeScore(site.footprint_sqm);
  for (const id of ["borough", "kind"]) {
    element(id).append(...[...new Set(sites.map((s) => s[id]))].sort().map((value) => new Option(value, value)));
  }
  drawDeals();
  listen();
  update();
}

start().catch((problem) => {
  console.error(problem);
  element("count").textContent = "The data didn't load. Refresh the page to try again.";
});
