# CyberDeck-PUBLIC-CCTV v2.1.0

**Global Public IP & Multi-Grid 1×1–13×13 Live International CCTV HUD** — built natively for **CyberDeckOS PROFESSIONAL v2.2.0**.

## Highlights (v2.1.0)
- **Pure CyberDeckOS Branding:** Removed external `SpoofingBrowser` header link & subtitle branding.
- **Zero External YouTube / Browser Popups:** Strict PyQt6 `CCTVPage` navigation & popup guard keeps every camera monitor strictly inside the app & Circuit HUD (`fs-square-frame.png`), while preserving multi-monitor `↗ Detach Monitor`.
- **Real Public IPv4 Address per Camera:** Live parallel DNS resolution (`/api/resolve-hosts` via `socket.getaddrinfo` with DoH fallback) displays every camera server's verified public IPv4 address directly on each tile and inside the Focus Modal — and supports searching by IP address.
- **500+ Simultaneous Global Public IP & Space Cameras:** Aggregates Hong Kong TD XML, Singapore LTA, California Caltrans (9 districts), Seattle/WSDOT, London UK JamCams, Austin TX, Calgary CA, Finland Digitraffic, Estonia, Iceland, Hawaii USGS Volcanoes, NASA SOHO/SDO/STEREO, JMA Himawari-9 & NOAA GOES-16/18/19 with zero-freeze double-buffered motion (`1.2s`).

## Launch
```bash
cyberdeck-cctv
# Or headless local HTTP UI server:
python3 cyberdeck_cctv.py --serve-only 8792
```
