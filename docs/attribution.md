# Data and attribution

| What | Source | Licence / terms | How it is used |
|---|---|---|---|
| Road network | [OpenStreetMap](https://www.openstreetmap.org/copyright) contributors, fetched with [OSMnx](https://github.com/gboeing/osmnx) | [ODbL 1.0](https://opendatacommons.org/licenses/odbl/) | Downloaded once into `data/` (not committed), used for routing and drawn on the map |
| Basemap tiles and glyphs | [OpenFreeMap](https://openfreemap.org), built on the [OpenMapTiles](https://openmaptiles.org) schema from OpenStreetMap data | Free to use with attribution | Loaded by the browser; no API key |
| Fonts | IBM Plex Sans, Sans Condensed and Mono, via [Fontsource](https://fontsource.org) | SIL Open Font License 1.1 | Bundled with the frontend |

The map shows the attribution "OpenFreeMap © OpenMapTiles, data © OpenStreetMap contributors", and the page footer
repeats it.

## What is not real

- **Stores** are SAMPLE locations at approximate coordinates. They are not any company's real stores.
- **Orders** are SAMPLE data from a seeded random generator.
- **Traffic** is SIMULATED: fixed multipliers by hour of day, not measurements.
- No real company's name, logo or data appears anywhere in the project.
