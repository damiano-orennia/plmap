# Data sources

| Input | Source and access | Credentials | Licence / attribution |
|---|---|---|---|
| Lidar point clouds | USGS 3DEP, Entwine Point Tiles in the public AWS bucket `s3://usgs-lidar-public` (us-west-2). Read over HTTPS: `https://s3-us-west-2.amazonaws.com/usgs-lidar-public/<dataset>/ept.json` | None | Public domain (USGS). Cite "USGS 3D Elevation Program". |
| Survey index | `resources.geojson` from github.com/hobuinc/usgs-lidar: one footprint polygon per survey | None | Open |
| Roads | US Census TIGER/Line 2024 roads, per county: `www2.census.gov/geo/tiger/TIGER2024/ROADS/` | None | Public domain |
| County boundaries | Census TIGERweb REST service (`State_County/MapServer/1`) | None | Public domain |
| Buildings | Microsoft Global ML Building Footprints (US, release 2023-04-25), Delta table on Microsoft Planetary Computer, read with `adlfs` using the anonymous SAS that the STAC API issues | None | ODbL. Cite Microsoft. |
| OSM power lines and poles | Overture Maps `theme=base/type=infrastructure`, `subtype = power`, from the public bucket `overturemaps-us-west-2` (listed and read over HTTPS with DuckDB) | None | ODbL. Cite "© OpenStreetMap contributors, Overture Maps Foundation". |
| Utility-pole detections | Mapillary Graph API `map_features`, `object--support--utility-pole` | **Token** (free developer account) in env `MAPILLARY_TOKEN` | CC BY-SA. Cite Mapillary. Check the API terms for commercial use. |
| Imagery (QA only) | USDA NAIP via Microsoft Planetary Computer STAC (`naip` collection) | None | Public domain |
| Lidar only on the TNM site (e.g. `PA_17County_D24`, 2024-25) | LAZ tiles listed by the TNM products API (`tnmaccess.nationalmap.gov/api/v1/products`, dataset "Lidar Point Cloud (LPC)"), files on `rockyweb.usgs.gov`; `tools/tnm_laz.py`. Download to a local folder, then `lidar.local_laz` | None | Public domain (USGS) |
| Utility service territories | HIFLD "Electric Retail Service Territories" (EIA-861 based, validated 2018). HIFLD Open closed on 26 Aug 2025; PNNL serves the layer at `eedgis.pnnl.gov/arcgis/rest/services/Hosted/Electric_Service_Territories/FeatureServer/0`; archived copy on DataLumos (project 239091) | None | Public domain (US Government); cite HIFLD / EIA |
| County land area | Census TIGERweb `State_County/MapServer/1`, field `AREALAND` (county checks) | None | Public domain |

## Notes
- **Proxies.** Behind a corporate proxy, set `HTTPS_PROXY` and `SSL_CERT_FILE` (or `REQUESTS_CA_BUNDLE`). Python `requests` uses them automatically, and `inputs.py` passes them to DuckDB. Reading `s3://` URLs through a proxy that injects credentials fails, which is why every bucket is read over HTTPS.
- **Survey age.** Surveys run from about 2015 to 2024. Lines built after a survey are missed. Each county's `plan_summary.json` and the `lidar_surveys` CSV column record which surveys were used.
- **Telecom.** Overhead telecom on its own poles looks like power in lidar. Most rural telecom shares power poles, so the effect is small.
- **No customer or personal data** is used. Building footprints are anonymous polygons.
