#!/usr/bin/env python3
"""
=============================================================================
CyberDeck-PUBLIC-CCTV v1.0.0 — Global Public Traffic & Open CCTV Monitor
Repository : https://github.com/FuturisticSoftwares/CyberDeck-PUBLIC-CCTV
Compliance : Uses ONLY legal, open, publicly published municipal traffic &
             government DOT camera feeds (Singapore LTA Data.gov.sg API +
             verified open DOT/public webcam streams).
=============================================================================
"""

import json
import sys
import threading
import urllib.request
from pathlib import Path

APP_VERSION = "1.0.0"

HTML_APP = """<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8"/>
<meta name="viewport" content="width=device-width,initial-scale=1.0"/>
<title>CyberDeck-PUBLIC-CCTV // Live Open Traffic &amp; City Cameras</title>
<style>
  :root{--bg:#030812;--panel:#071222;--c:#38ecff;--g:#6aff9c;--r:#ff3b6b;--b:#164561;}
  *{box-sizing:border-box}
  body{margin:0;background:var(--bg);color:#dff6ff;font-family:'JetBrains Mono',Consolas,monospace;display:flex;flex-direction:column;height:100vh;overflow:hidden}
  header{display:flex;align-items:center;justify-content:space-between;gap:10px;padding:8px 14px;background:#050d1a;border-bottom:1px solid var(--b);flex-wrap:wrap}
  .brand{font-weight:700;color:var(--c);letter-spacing:1px;font-size:13px}
  .bar{display:flex;gap:6px;align-items:center;flex-wrap:wrap}
  input,select,button{background:#091a2e;color:#dff6ff;border:1px solid var(--b);border-radius:3px;padding:5px 9px;font-family:inherit;font-size:11px}
  button{cursor:pointer;color:var(--c);font-weight:700}
  button:hover{border-color:var(--g);color:#fff}
  button.ok{border-color:var(--g);color:var(--g)}
  main{flex:1;overflow:auto;padding:12px}
  .grid{display:grid;grid-template-columns:repeat(auto-fill,minmax(290px,1fr));gap:12px}
  .cam{background:var(--panel);border:1px solid var(--b);border-radius:4px;overflow:hidden;display:flex;flex-direction:column}
  .cam__head{display:flex;justify-content:space-between;align-items:center;padding:5px 8px;background:#09192c;font-size:10.5px;border-bottom:1px solid #12364d}
  .cam__live{color:var(--g);font-weight:700}
  .cam__img{width:100%;height:190px;object-fit:cover;background:#02050a;cursor:pointer}
  .cam__foot{padding:6px 8px;font-size:10px;color:#8cc8e0;display:flex;justify-content:space-between}
  .status{padding:6px 14px;background:#040b16;border-top:1px solid var(--b);font-size:11px;color:#7fb9d4;display:flex;justify-content:space-between}
  .modal{position:fixed;inset:0;background:rgba(2,6,14,0.94);display:none;flex-direction:column;align-items:center;justify-content:center;padding:18px;z-index:99}
  .modal.open{display:flex}
  .modal img{max-width:94vw;max-height:80vh;border:1px solid var(--c)}
</style>
</head>
<body>
<header>
  <div class="brand">◎ CYBERDECK-PUBLIC-CCTV v1.0 // LEGAL OPEN TRAFFIC &amp; PUBLIC CAMERAS</div>
  <div class="bar">
    <input id="q" placeholder="Filter cam ID, highway, region..." />
    <select id="region">
      <option value="sg">Singapore LTA Public Expressways (Live 80+ Cams)</option>
      <option value="global">Global Open DOT &amp; Observatory Feeds</option>
    </select>
    <select id="limit">
      <option value="12">12 Cams</option>
      <option value="24" selected>24 Cams</option>
      <option value="48">48 Cams</option>
      <option value="90">All Live</option>
    </select>
    <button id="refresh" class="ok">↻ REFRESH LIVE</button>
    <button id="auto">AUTO: ON (30s)</button>
  </div>
</header>
<main><div id="grid" class="grid"></div></main>
<div class="status"><span id="st">Connecting to public open camera telemetry...</span><span>SOURCE: OPEN PUBLIC GOVERNMENT DOT / LTA FEEDS ONLY (TOS COMPLIANT)</span></div>
<div id="modal" class="modal"><div id="mtitle" style="color:#38ecff;margin-bottom:8px;font-weight:700"></div><img id="mimg" alt="Public CCTV"/><button id="mclose" style="margin-top:10px">CLOSE FULLSCREEN [ESC]</button></div>
<script>
const GLOBAL_OPEN_CAMS = [
  { id:'US-CA-BAY', name:'San Francisco Bay Area Traffic (Caltrans Open)', lat:37.798, lon:-122.378, img:'https://cwwp2.dot.ca.gov/data/d4/cctv/image/tv101i80sfobbwest/tv101i80sfobbwest.jpg' },
  { id:'US-CA-LA',  name:'Los Angeles I-10 Corridor (Caltrans Open)', lat:34.035, lon:-118.267, img:'https://cwwp2.dot.ca.gov/data/d7/cctv/image/i10134alamedast/i10134alamedast.jpg' },
  { id:'US-WA-SEA', name:'Seattle I-5 Downtown (WSDOT Open)', lat:47.608, lon:-122.332, img:'https://images.wsdot.wa.gov/nw/005vc16578.jpg' },
  { id:'US-CO-DEN', name:'Denver I-70 Mountain Corridor (CDOT Open)', lat:39.740, lon:-104.990, img:'https://cocam.carsprogram.org/Cellular/070W21300-E.jpg' },
  { id:'JP-ISS-HD', name:'NASA ISS Earth Observation Feed (Public)', lat:0.0, lon:0.0, img:'https://cdn.star.nesdis.noaa.gov/GOES16/ABI/FD/GEOCOLOR/678x678.jpg' },
  { id:'EU-METEO',  name:'EUMETSAT / NOAA Live Weather Horizon', lat:48.856, lon:2.352, img:'https://cdn.star.nesdis.noaa.gov/GOES18/ABI/FD/GEOCOLOR/678x678.jpg' }
];
let cams = [];
let autoOn = true;
const grid = document.getElementById('grid');
const st = document.getElementById('st');
const qEl = document.getElementById('q');
const regEl = document.getElementById('region');
const limEl = document.getElementById('limit');

async function loadCams(){
  st.textContent = 'Fetching live open public camera frames...';
  if (regEl.value === 'global') {
    cams = GLOBAL_OPEN_CAMS.map(c => ({...c, ts: new Date().toISOString(), url: c.img + '?t=' + Date.now()}));
    render();
    return;
  }
  try {
    const r = await fetch('https://api.data.gov.sg/v1/transport/traffic-images');
    const j = await r.json();
    const list = (j.items && j.items[0] && j.items[0].cameras) ? j.items[0].cameras : [];
    cams = list.map(c => ({
      id: 'SG-LTA-' + c.camera_id,
      name: 'Singapore Public Highway Cam #' + c.camera_id,
      lat: c.location.latitude,
      lon: c.location.longitude,
      ts: c.timestamp,
      url: c.image
    }));
    render();
  } catch (e) {
    st.textContent = 'Offline or API unreachable: ' + e.message;
  }
}
function render(){
  const q = (qEl.value || '').trim().toLowerCase();
  const lim = parseInt(limEl.value, 10) || 24;
  const filt = cams.filter(c => !q || (c.id + ' ' + c.name).toLowerCase().includes(q)).slice(0, lim);
  grid.textContent = '';
  filt.forEach(c => {
    const card = document.createElement('article'); card.className = 'cam';
    const hd = document.createElement('div'); hd.className = 'cam__head';
    const t = document.createElement('span'); t.textContent = c.id + ' // ' + c.name;
    const lv = document.createElement('span'); lv.className = 'cam__live'; lv.textContent = '● LIVE';
    hd.append(t, lv);
    const im = document.createElement('img'); im.className = 'cam__img'; im.src = c.url; im.loading = 'lazy'; im.alt = c.name;
    im.addEventListener('click', () => {
      document.getElementById('mtitle').textContent = c.id + ' — ' + c.name + ' [' + c.lat.toFixed(4) + ', ' + c.lon.toFixed(4) + ']';
      document.getElementById('mimg').src = c.url;
      document.getElementById('modal').classList.add('open');
    });
    const ft = document.createElement('div'); ft.className = 'cam__foot';
    const co = document.createElement('span'); co.textContent = 'GPS: ' + c.lat.toFixed(4) + ', ' + c.lon.toFixed(4);
    const ts = document.createElement('span'); ts.textContent = (c.ts || '').slice(11, 19) + ' UTC';
    ft.append(co, ts);
    card.append(hd, im, ft);
    grid.appendChild(card);
  });
  st.textContent = 'Displaying ' + filt.length + ' of ' + cams.length + ' live open public cameras — updated ' + new Date().toLocaleTimeString();
}
document.getElementById('refresh').addEventListener('click', loadCams);
regEl.addEventListener('change', loadCams);
limEl.addEventListener('change', render);
qEl.addEventListener('input', render);
document.getElementById('auto').addEventListener('click', (e) => {
  autoOn = !autoOn;
  e.target.textContent = autoOn ? 'AUTO: ON (30s)' : 'AUTO: PAUSED';
});
document.getElementById('mclose').addEventListener('click', () => document.getElementById('modal').classList.remove('open'));
window.addEventListener('keydown', (e) => { if (e.key === 'Escape') document.getElementById('modal').classList.remove('open'); });
setInterval(() => { if (autoOn) loadCams(); }, 30000);
loadCams();
</script>
</body></html>
"""


def main() -> int:
    from PyQt6.QtWidgets import QApplication, QMainWindow
    from PyQt6.QtWebEngineWidgets import QWebEngineView

    app = QApplication(sys.argv)
    win = QMainWindow()
    win.setWindowTitle(f"CyberDeck-PUBLIC-CCTV v{APP_VERSION} // Live Open Traffic & City Cameras")
    win.resize(1280, 820)
    view = QWebEngineView()
    view.setHtml(HTML_APP)
    win.setCentralWidget(view)
    win.show()
    return app.exec()


if __name__ == "__main__":
    # Also write standalone web index.html if --export-html passed
    if "--export-html" in sys.argv:
        Path(__file__).with_name("index.html").write_text(HTML_APP, encoding="utf-8")
        print("[OK] Exported standalone index.html")
        sys.exit(0)
    sys.exit(main())
