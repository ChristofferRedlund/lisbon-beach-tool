"""Generates frontend/index.html with GeoJSON data embedded inline."""

import json
import csv
from collections import defaultdict
from pathlib import Path
from shapely.geometry import shape
from shapely.ops import unary_union

ROOT           = Path(__file__).parent.parent
GEOJSON_PATH   = ROOT / "data" / "postcode_voronoi.geojson"
PREFIX4_PATH   = ROOT / "data" / "postcode_voronoi_prefix4.geojson"
BEACHES_PATH   = ROOT / "data" / "beaches.csv"
OUT_PATH       = ROOT / "frontend" / "index.html"

# Bounding box for the AML core — filters out huge outlying Voronoi cells
# that extend into Santarém/Almeirim/Coruche and other non-AML areas.
BBOX = {"min_lat": 38.25, "max_lat": 39.10, "min_lng": -9.60, "max_lng": -8.65}

TIER_DEFS = [
    ("< 10 min",  "#00441b", None, 10),
    ("10-20 min", "#1a9641", 10,   20),
    ("20-30 min", "#a6d96a", 20,   30),
    ("30-40 min", "#ffffbf", 30,   40),
    ("40-60 min", "#fdae61", 40,   60),
    ("> 60 min",  "#d7191c", 60,   None),
]

def assign_tier(mins):
    if mins is None:
        return None
    try:
        import math
        if math.isnan(mins):
            return None
    except TypeError:
        pass
    for tier, _color, _lo, hi in TIER_DEFS:
        if hi is None or mins < hi:
            return tier
    return TIER_DEFS[-1][0]

def in_bbox(feature):
    c = shape(feature["geometry"]).centroid
    return (BBOX["min_lat"] <= c.y <= BBOX["max_lat"] and
            BBOX["min_lng"] <= c.x <= BBOX["max_lng"])

raw_geojson = json.loads(GEOJSON_PATH.read_text(encoding="utf-8"))
before = len(raw_geojson["features"])
raw_geojson["features"] = [f for f in raw_geojson["features"] if in_bbox(f)]
print(f"Filtered GEOJSON: {before} -> {len(raw_geojson['features'])} features")

geojson_compact = json.dumps(raw_geojson, separators=(",", ":"))

# Build tier layer from the filtered cells only — so shading exactly matches
# the drillable postcodes and no phantom shading appears for filtered-out areas.
print("Dissolving tier polygons from filtered cells...")
tier_groups = defaultdict(list)
for f in raw_geojson["features"]:
    t = assign_tier(f["properties"].get("drive_time_mins"))
    if t is not None:
        tier_groups[t].append(shape(f["geometry"]))

tier_features = []
for tier, color, lo, hi in TIER_DEFS:
    polys = tier_groups.get(tier, [])
    if not polys:
        continue
    merged = unary_union(polys)
    tier_features.append({
        "type": "Feature",
        "geometry": merged.__geo_interface__,
        "properties": {"tier": tier, "color": color, "lo": lo, "hi": hi},
    })
tiers_compact = json.dumps(
    {"type": "FeatureCollection", "features": tier_features},
    separators=(",", ":"),
)
print(f"Tier layer: {len(tier_features)} tiers")

active_prefixes = {f["properties"]["postcode"][:4] for f in raw_geojson["features"]}
raw_prefix4 = json.loads(PREFIX4_PATH.read_text(encoding="utf-8"))
raw_prefix4["features"] = [f for f in raw_prefix4["features"]
                            if f["properties"]["prefix"] in active_prefixes]
print(f"Prefix4 layer: {len(raw_prefix4['features'])} prefixes")
prefix4_compact = json.dumps(raw_prefix4, separators=(",", ":"))

beaches = []
with open(BEACHES_PATH, encoding="utf-8") as f:
    for row in csv.DictReader(f):
        beaches.append({"name": row["name"], "lat": float(row["lat"]), "lng": float(row["lng"])})
beaches_json = json.dumps(beaches, separators=(",", ":"))

LANDMARKS = [
    {"name": "Lisbon Airport",    "lat": 38.7742, "lng": -9.1342, "icon": "✈",  "category": "Airport"},
    {"name": "Oriente Station",   "lat": 38.7675, "lng": -9.0991, "icon": "🚆", "category": "Train station"},
    {"name": "Sintra",            "lat": 38.7977, "lng": -9.3878, "icon": "🏰", "category": "Historic town"},
    {"name": "Cascais",           "lat": 38.6978, "lng": -9.4213, "icon": "⚓", "category": "Coastal town"},
    {"name": "Costa da Caparica", "lat": 38.6395, "lng": -9.2365, "icon": "🏄", "category": "Beach town"},
    {"name": "Sesimbra",          "lat": 38.4432, "lng": -9.1007, "icon": "⚓", "category": "Coastal town"},
    {"name": "Setúbal",           "lat": 38.5236, "lng": -8.8930, "icon": "⚓", "category": "Coastal town"},
    {"name": "Tróia",             "lat": 38.4929, "lng": -8.8987, "icon": "⚓", "category": "Coastal town"},
]
landmarks_json = json.dumps(LANDMARKS, separators=(",", ":"))

# Build legend rows — one per unique (icon, category) pair, in first-seen order
_seen = {}
for lm in LANDMARKS:
    key = (lm["icon"], lm["category"])
    if key not in _seen:
        _seen[key] = True
landmark_legend_rows = "\n".join(
    f'  <div class="legend-row">'
    f'<span style="font-size:18px;line-height:1;width:20px;text-align:center;display:inline-block">'
    f'{icon}</span>{category}</div>'
    for icon, category in _seen
)

HTML = f"""<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="UTF-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1.0" />
  <title>Lisbon Beach Drive Times</title>
  <link rel="stylesheet" href="https://unpkg.com/leaflet@1.9.4/dist/leaflet.css" />
  <style>
    * {{ box-sizing: border-box; margin: 0; padding: 0; }}
    body {{ font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", sans-serif; }}
    #map {{ position: absolute; inset: 0; }}

    #search-panel {{
      position: absolute;
      top: 16px; left: 50%;
      transform: translateX(-50%);
      z-index: 1000;
      background: white;
      border-radius: 8px;
      box-shadow: 0 2px 12px rgba(0,0,0,.2);
      padding: 12px 16px;
      display: flex;
      gap: 8px;
      align-items: center;
      min-width: 320px;
    }}
    #search-panel h1 {{
      font-size: 13px;
      font-weight: 600;
      color: #333;
      white-space: nowrap;
    }}
    #postcode-input {{
      border: 1px solid #ccc;
      border-radius: 5px;
      padding: 6px 10px;
      font-size: 14px;
      width: 120px;
      outline: none;
    }}
    #postcode-input:focus {{ border-color: #4a90d9; }}
    #search-btn {{
      background: #2c7bb6;
      color: white;
      border: none;
      border-radius: 5px;
      padding: 6px 12px;
      font-size: 13px;
      cursor: pointer;
    }}
    #search-btn:hover {{ background: #1a5f8f; }}
    #search-error {{
      font-size: 12px;
      color: #c0392b;
      display: none;
    }}

    #back-btn {{
      position: absolute;
      top: 80px; left: 10px;
      z-index: 1000;
      background: white;
      border-radius: 6px;
      box-shadow: 0 2px 8px rgba(0,0,0,.2);
      padding: 7px 13px;
      font-size: 13px;
      font-weight: 600;
      color: #2c7bb6;
      cursor: pointer;
      display: none;
      user-select: none;
    }}
    #back-btn:hover {{ background: #f0f7ff; }}

    #info-panel {{
      position: absolute;
      bottom: 30px; left: 16px;
      z-index: 1000;
      background: white;
      border-radius: 8px;
      box-shadow: 0 2px 12px rgba(0,0,0,.2);
      padding: 14px 18px;
      min-width: 220px;
      display: none;
    }}
    #info-panel .prefix-label {{
      font-size: 11px;
      text-transform: uppercase;
      letter-spacing: .06em;
      color: #888;
      margin-bottom: 4px;
    }}
    #info-panel .prefix-value {{
      font-size: 28px;
      font-weight: 700;
      color: #222;
      line-height: 1;
      margin-bottom: 10px;
    }}
    #info-panel .detail-row {{
      font-size: 13px;
      color: #444;
      margin-bottom: 4px;
    }}
    #info-panel .detail-row span {{
      font-weight: 600;
      color: #222;
    }}
    #info-panel .time-badge {{
      display: inline-block;
      margin-top: 8px;
      padding: 4px 10px;
      border-radius: 20px;
      font-size: 13px;
      font-weight: 700;
      color: white;
    }}

    #legend {{
      position: absolute;
      bottom: 30px; right: 16px;
      z-index: 1000;
      background: white;
      border-radius: 8px;
      box-shadow: 0 2px 12px rgba(0,0,0,.2);
      padding: 12px 14px;
    }}
    #legend h3 {{
      font-size: 11px;
      text-transform: uppercase;
      letter-spacing: .06em;
      color: #888;
      margin-bottom: 8px;
    }}
    .legend-row {{
      display: flex;
      align-items: center;
      gap: 8px;
      margin-bottom: 5px;
      font-size: 12px;
      color: #444;
    }}
    .legend-swatch {{
      width: 16px; height: 16px;
      border-radius: 3px;
      flex-shrink: 0;
    }}
    .beach-dot {{
      width: 10px; height: 10px;
      border-radius: 50%;
      background: #ff6b35;
      border: 1.5px solid #fff;
      flex-shrink: 0;
    }}
    .landmark-icon {{
      font-size: 22px;
      line-height: 1;
      text-align: center;
      filter: drop-shadow(0 1px 3px rgba(0,0,0,.5));
      cursor: default;
    }}
    .leaflet-tooltip.landmark-tip {{
      background: rgba(30,30,30,.82);
      color: #fff;
      border: none;
      border-radius: 4px;
      font-size: 11px;
      padding: 3px 7px;
      white-space: nowrap;
      box-shadow: none;
    }}
    .leaflet-tooltip.landmark-tip::before {{ display: none; }}
  </style>
</head>
<body>

<div id="map"></div>

<div id="search-panel">
  <h1>&#127958; Nearest beach</h1>
  <input id="postcode-input" type="text" placeholder="e.g. 2779-501" maxlength="8" />
  <button id="search-btn">Go</button>
  <span id="search-error">Not found</span>
</div>

<div id="back-btn">&#8592; All areas</div>

<div id="info-panel">
  <div class="prefix-label">Postcode</div>
  <div class="prefix-value" id="ip-prefix">&#8212;</div>
  <div class="detail-row">Nearest beach: <span id="ip-beach">&#8212;</span></div>
  <div class="detail-row">Concelho: <span id="ip-concelho">&#8212;</span></div>
  <div class="time-badge" id="ip-badge">&#8212; min</div>
</div>

<div id="legend">
  <h3>Drive time to beach</h3>
  <div class="legend-row"><div class="legend-swatch" style="background:#00441b"></div>&lt; 10 min</div>
  <div class="legend-row"><div class="legend-swatch" style="background:#1a9641"></div>10 &#8211; 20 min</div>
  <div class="legend-row"><div class="legend-swatch" style="background:#a6d96a"></div>20 &#8211; 30 min</div>
  <div class="legend-row"><div class="legend-swatch" style="background:#ffffbf"></div>30 &#8211; 40 min</div>
  <div class="legend-row"><div class="legend-swatch" style="background:#fdae61"></div>40 &#8211; 60 min</div>
  <div class="legend-row"><div class="legend-swatch" style="background:#d7191c"></div>&gt; 60 min</div>
  <div class="legend-row"><div class="legend-swatch" style="background:#aaa"></div>No data</div>
  <div class="legend-row" style="margin-top:8px;border-top:1px solid #eee;padding-top:8px;">
    <div class="beach-dot"></div>Beach
  </div>
  <div style="margin-top:6px;border-top:1px solid #eee;padding-top:6px">
{landmark_legend_rows}
  </div>
</div>

<script src="https://unpkg.com/leaflet@1.9.4/dist/leaflet.js"></script>
<script>
const GEOJSON    = {geojson_compact};
const TIERS      = {tiers_compact};
const PREFIX4    = {prefix4_compact};
const BEACHES    = {beaches_json};
const LANDMARKS  = {landmarks_json};

function driveColor(mins) {{
  if (mins == null || isNaN(mins)) return '#aaaaaa';
  if (mins < 10)   return '#00441b';
  if (mins < 20)   return '#1a9641';
  if (mins < 30)   return '#a6d96a';
  if (mins < 40)   return '#ffffbf';
  if (mins < 60)   return '#fdae61';
  return '#d7191c';
}}

const map = L.map('map', {{ zoomControl: true }}).setView([38.72, -9.14], 10);

map.createPane('voronoiPane').style.zIndex = 400;

L.tileLayer('https://{{s}}.basemaps.cartocdn.com/light_all/{{z}}/{{x}}/{{y}}{{r}}.png', {{
  attribution: '&copy; <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a> &copy; <a href="https://carto.com/">CARTO</a>',
  subdomains: 'abcd',
  maxZoom: 19,
}}).addTo(map);

// ── State ────────────────────────────────────────────────────────────────────
let state          = 'overview'; // 'overview' | 'drilled'
let activePrefix   = null;
let activeDrillLayer = null;
let activeCell     = null;
let selectedPin    = null;

// postcode -> GeoJSON feature (always available, for search)
const postcodeFeatures = {{}};
GEOJSON.features.forEach(f => {{ postcodeFeatures[f.properties.postcode] = f; }});

// postcode -> current drill Leaflet layer (populated on each drill)
const postcodeIndex = {{}};

// prefix4 -> prefix4 Leaflet layer (for bounds)
const prefix4Index = {{}};

// prefix4 -> array of GeoJSON features (for building drill layers)
const prefix4Features = {{}};
GEOJSON.features.forEach(f => {{
  const p4 = f.properties.postcode.substring(0, 4);
  if (!prefix4Features[p4]) prefix4Features[p4] = [];
  prefix4Features[p4].push(f);
}});

// ── Info panel ───────────────────────────────────────────────────────────────
function showInfo(props) {{
  document.getElementById('ip-prefix').textContent   = props.postcode;
  document.getElementById('ip-beach').textContent    = props.nearest_beach || '—';
  document.getElementById('ip-concelho').textContent = props.concelho || '—';
  const mins  = props.drive_time_mins;
  const badge = document.getElementById('ip-badge');
  if (mins != null) {{
    badge.textContent      = mins + ' min drive';
    badge.style.background = driveColor(mins);
  }} else {{
    badge.textContent      = 'No data';
    badge.style.background = '#aaa';
  }}
  document.getElementById('info-panel').style.display = 'block';
}}

// ── Cell helpers ─────────────────────────────────────────────────────────────
function resetCellStyle(layer) {{
  if (layer) {{
    layer.setStyle({{
      fillColor:   driveColor(layer.feature.properties.drive_time_mins),
      fillOpacity: 0.75,
      weight:      0.8,
      color:       '#fff',
    }});
  }}
}}

function selectCell(layer) {{
  if (activeCell) resetCellStyle(activeCell);
  if (selectedPin) {{ map.removeLayer(selectedPin); selectedPin = null; }}
  activeCell = layer;
  layer.setStyle({{ fillOpacity: 0.95, weight: 2.5, color: '#333' }});
  layer.bringToFront();
  const centre = layer.getBounds().getCenter();
  selectedPin = L.marker(centre, {{ zIndexOffset: 1000 }}).addTo(map);
  showInfo(layer.feature.properties);
}}

// ── Drill-down ───────────────────────────────────────────────────────────────
function drillInto(prefix, bounds) {{
  if (activeDrillLayer) {{ map.removeLayer(activeDrillLayer); activeDrillLayer = null; }}
  activeCell = null;
  document.getElementById('info-panel').style.display = 'none';

  activePrefix = prefix;
  const features = prefix4Features[prefix] || [];

  activeDrillLayer = L.geoJSON(
    {{ type: 'FeatureCollection', features: features }},
    {{
      pane: 'voronoiPane',
      style: f => ({{
        fillColor:   driveColor(f.properties.drive_time_mins),
        fillOpacity: 0.75,
        weight:      0.8,
        color:       '#fff',
      }}),
      onEachFeature(feature, layer) {{
        const p = feature.properties;
        postcodeIndex[p.postcode] = layer;
        layer.on({{
          mouseover(e) {{
            if (layer !== activeCell)
              e.target.setStyle({{ fillOpacity: 0.9, weight: 1.5, color: '#555' }});
          }},
          mouseout(e) {{
            if (layer !== activeCell) resetCellStyle(layer);
          }},
          click(e) {{
            L.DomEvent.stopPropagation(e);
            selectCell(layer);
          }},
        }});
        layer.bindTooltip(
          '<strong>' + p.postcode + '</strong><br>' +
          (p.nearest_beach || '—') + '<br>' +
          (p.drive_time_mins != null ? p.drive_time_mins + ' min' : 'No data'),
          {{ sticky: true, opacity: 0.9 }}
        );
      }},
    }}
  ).addTo(map);

  if (bounds) {{
    map.fitBounds(bounds, {{ maxZoom: 15, padding: [40, 40] }});
  }}

  state = 'drilled';
  document.getElementById('back-btn').style.display = 'block';
}}

function goBack() {{
  if (activeDrillLayer) {{ map.removeLayer(activeDrillLayer); activeDrillLayer = null; }}
  if (selectedPin) {{ map.removeLayer(selectedPin); selectedPin = null; }}
  activePrefix = null;
  activeCell   = null;
  document.getElementById('info-panel').style.display = 'none';
  document.getElementById('back-btn').style.display   = 'none';
  state = 'overview';
}}

// ── Tier layer (always visible) ───────────────────────────────────────────────
L.geoJSON(TIERS, {{
  pane: 'voronoiPane',
  style: feature => ({{
    fillColor:   feature.properties.color,
    fillOpacity: 0.6,
    weight:      0,
    color:       'transparent',
  }}),
  onEachFeature(feature, layer) {{
    layer.bindTooltip(feature.properties.tier, {{ sticky: true, opacity: 0.85 }});
  }},
}}).addTo(map);

// ── Prefix4 layer (hover highlight in overview, click to drill) ──────────────
L.geoJSON(PREFIX4, {{
  pane: 'voronoiPane',
  style: () => ({{
    fillColor:   'transparent',
    fillOpacity: 0,
    weight:      0,
    color:       'transparent',
  }}),
  onEachFeature(feature, layer) {{
    const p = feature.properties;
    prefix4Index[p.prefix] = layer;
    layer.on({{
      mouseover() {{
        if (state === 'overview')
          layer.setStyle({{ weight: 1.5, color: '#444', fillColor: '#000', fillOpacity: 0.06 }});
      }},
      mouseout() {{
        layer.setStyle({{ weight: 0, color: 'transparent', fillColor: 'transparent', fillOpacity: 0 }});
      }},
      click(e) {{
        if (state === 'overview') {{
          L.DomEvent.stopPropagation(e);
          drillInto(p.prefix, layer.getBounds());
        }}
      }},
    }});
    layer.bindTooltip(p.prefix, {{ sticky: true, opacity: 0.85 }});
  }},
}}).addTo(map);

// ── Beach markers ─────────────────────────────────────────────────────────────
BEACHES.forEach(b => {{
  L.circleMarker([b.lat, b.lng], {{
    radius:      5,
    fillColor:   '#ff6b35',
    color:       '#fff',
    weight:      1.5,
    fillOpacity: 0.9,
    zIndexOffset: 500,
  }})
    .bindTooltip(b.name, {{ direction: 'right', offset: [8, 0] }})
    .addTo(map);
}});

// ── Landmark markers ──────────────────────────────────────────────────────────
const landmarkIcon = name => L.divIcon({{
  html: name,
  className: 'landmark-icon',
  iconSize:      [30, 30],
  iconAnchor:    [15, 15],
  tooltipAnchor: [15, 0],
}});

LANDMARKS.forEach(lm => {{
  L.marker([lm.lat, lm.lng], {{ icon: landmarkIcon(lm.icon), zIndexOffset: 400 }})
    .bindTooltip(lm.name, {{ direction: 'right', offset: [10, 0], className: 'landmark-tip' }})
    .addTo(map);
}});

// ── Back button / map background click ───────────────────────────────────────
document.getElementById('back-btn').addEventListener('click', goBack);

map.on('click', () => {{
  if (state === 'drilled') goBack();
}});

// ── Postcode search ───────────────────────────────────────────────────────────
function normalizePostcode(raw) {{
  const digits = raw.replace(/\\D/g, '');
  if (digits.length === 7) return digits.slice(0, 4) + '-' + digits.slice(4);
  return raw.trim();
}}

function doSearch() {{
  const raw    = document.getElementById('postcode-input').value.trim();
  const key    = normalizePostcode(raw);
  const errEl  = document.getElementById('search-error');

  if (!postcodeFeatures[key]) {{ errEl.style.display = 'inline'; return; }}
  errEl.style.display = 'none';

  const p4 = key.substring(0, 4);
  if (state !== 'drilled' || activePrefix !== p4) {{
    // Drill without auto-zooming to prefix bounds — we'll zoom to the cell instead
    drillInto(p4, null);
  }}

  const layer = postcodeIndex[key];
  if (layer) {{
    map.fitBounds(layer.getBounds(), {{ maxZoom: 15, padding: [60, 60] }});
    selectCell(layer);
  }}
}}

document.getElementById('search-btn').addEventListener('click', doSearch);
document.getElementById('postcode-input').addEventListener('keydown', e => {{
  if (e.key === 'Enter') doSearch();
}});
document.getElementById('postcode-input').addEventListener('input', () => {{
  document.getElementById('search-error').style.display = 'none';
}});
</script>
</body>
</html>"""

OUT_PATH.parent.mkdir(parents=True, exist_ok=True)
OUT_PATH.write_text(HTML, encoding="utf-8")
print(f"Written {len(HTML) / 1024:.0f} KB -> {OUT_PATH}")
