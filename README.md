# Indonesia Earthquakes

An interactive WebGIS for exploring earthquake locations, magnitudes, and depths across Indonesia and nearby waters.

Created for **#30DayMapChallenge — Day 1: Points**.

## Live WebGIS

**[Explore Indonesia Earthquakes →](https://anddewii.github.io/Indonesia-earthquake/)**

Open the map directly in your browser. No installation is required.

## How to Use

1. Explore the map by panning and zooming. Click an earthquake point to view its event details.
2. Enter a province, regency, or city name and press **Search** or **Enter** to navigate to it. Administrative boundaries appear when available.
3. Set a date range and minimum/maximum magnitude, then click **Apply**. Applying filters returns the map to the Indonesia overview.
4. Click **Reset** to restore the default filters and Indonesia overview.
5. Click **Basemap** in the lower-right corner to switch between Light, Dark, and Streets.

The earthquake count includes all events matching the filters, including events outside the visible map area.

## Features

- Interactive earthquake map with clickable event details.
- Yellow-to-orange-to-red colors representing increasing magnitude.
- Circle sizes representing earthquake depth.
- Filters for date range and magnitude.
- Province, regency, and city search with administrative boundaries where available.
- Switchable Light Gray, Dark Gray, and OpenStreetMap basemaps.

## Data

Earthquake records come from the **USGS Earthquake Catalog**, covering a requested period of **1 January 2000–29 October 2026**, with a minimum magnitude of **4.5**.

The published dataset's retrieval cutoff is **29 October 2026, 07:25:50 UTC**. The number displayed on the map reflects the active filters and spatial screening; it can differ from the number of records in the downloaded file.

Each event includes:

- Event time in UTC and WIB.
- Location description.
- Magnitude and magnitude type.
- Depth in kilometers.
- Link to the USGS event page.

The map displays a downloaded snapshot. Data does not update automatically.

## Spatial Coverage

The analysis covers Indonesian land and a surrounding 200 km buffer, excluding foreign land. An additional spatial filter excludes Malaysian land and Malaysia-associated maritime polygons, including shared polygons listed in the source dataset.

This coverage is an analysis area rather than an official representation of Indonesia's maritime boundaries.

Searching a region changes the map view and displays available administrative boundaries. It does not restrict earthquake records to that region.

## Map Symbols

### Color — Magnitude

| Magnitude | Color |
|---|---|
| 4.5 ≤ M < 5.0 | Yellow |
| 5.0 ≤ M < 6.0 | Light orange |
| 6.0 ≤ M < 7.0 | Orange |
| 7.0 ≤ M < 8.0 | Red |
| M ≥ 8.0 | Dark red |

### Size — Depth

| Depth | Symbol |
|---|---|
| < 70 km | Small circle |
| 70–300 km | Medium circle |
| > 300 km | Large circle |
| Unknown | Smallest circle |

Symbol sizes represent depth classes, not earthquake energy or impact.

## Project Structure

    index.html
    README.md
    data/
        earthquakes.geojson
        metadata.json

The `raw` folder and Python processing scripts are not required to run the published website.

## Run Locally

Open a terminal in the project folder and run:

    python -m http.server 8000 --bind 127.0.0.1

On Windows, you can also use:

    py -m http.server 8000 --bind 127.0.0.1

Open **http://localhost:8000** in your browser.

An internet connection is required for external libraries, basemaps, region search, and country data used during spatial screening.

## Hosting

The WebGIS is published with **GitHub Pages** from the `main` branch and repository root.

- **Website:** https://anddewii.github.io/Indonesia-earthquake/
- **Repository:** https://github.com/anddewii/Indonesia-earthquake

To refresh the earthquake snapshot, regenerate the data, apply the required spatial exclusions, and upload the updated `data/earthquakes.geojson` and `data/metadata.json`. Website publication does not automatically download newer USGS records.

## Technologies

- HTML, CSS, and JavaScript
- Leaflet
- Turf.js
- Python for data preparation
- GitHub Pages for hosting

## Sources and Attribution

- [USGS Earthquake Catalog](https://earthquake.usgs.gov/earthquakes/search/) — earthquake records.
- [Natural Earth](https://www.naturalearthdata.com/) — country polygons.
- [geoBoundaries](https://www.geoboundaries.org/) — Malaysia administrative geometry, sourced from OpenStreetMap/Wambacher under ODbL.
- [Marine Regions](https://www.marineregions.org/) — maritime exclusion polygons.
- [OpenStreetMap](https://www.openstreetmap.org/copyright) and [Nominatim](https://nominatim.org/) — location search and administrative boundaries.
- Esri and its data contributors — gray basemaps.

Third-party datasets and services retain their respective licenses and usage requirements.

## Notes

- Earthquake catalog completeness varies across time and location.
- The latest year may contain only partial-year observations.
- Overlapping symbols can obscure individual earthquakes.
- Event locations, magnitudes, and depths may be revised by the source.
- This project is intended for visualization and exploration, not earthquake prediction or emergency alerts.

## Author

**Ananda Dewi**
