<p align="center"><img src="docs/banner.jpg" alt="Tipa: rain forecasts for the next hour, from radar" width="100%"></p>

<p align="center">
  <a href="https://github.com/rotemmalky/tipa-engine/actions/workflows/collect.yml"><img src="https://github.com/rotemmalky/tipa-engine/actions/workflows/collect.yml/badge.svg?branch=main" alt="Collection status"></a>
  <a href="https://github.com/rotemmalky/tipa-engine/actions/workflows/tests.yml"><img src="https://github.com/rotemmalky/tipa-engine/actions/workflows/tests.yml/badge.svg?branch=main" alt="Test status"></a>
  <img src="https://img.shields.io/badge/python-3.12-3776AB?logo=python&logoColor=white" alt="Python 3.12">
  <a href="LICENSE"><img src="https://img.shields.io/badge/license-MIT-2dd4bf" alt="MIT license"></a>
</p>

<p align="center"><b>English</b> · <a href="README.he.md">עברית</a></p>

# Tipa

**Tipa** (Hebrew for "drop") is an Android app designed to warn you before rain starts where you are. This repository is its cloud side: it archives the radar images of the Israel Meteorological Service (IMS) and turns them into a forecast for the next hour.

Everything runs on GitHub Actions, with no server to maintain and no paid data sources.

## Project status

| Component | What it does | Status |
|---|---|---|
| **Radar archive** | Saves every radar image that IMS publishes | Running |
| **Forecast engine** | Chance and intensity of rain for every point, up to 60 minutes ahead | In development, on the [`engine`](../../tree/engine) branch |
| **Android app** | Home screen, map and alerts | In development |

> [!NOTE]
> Forecast accuracy has not been measured on enough rainy days yet. Results will be published here only once they have been checked against the rain that actually fell.

## How it works

```mermaid
flowchart LR
    IMS["Israel Meteorological Service<br/>public image list"] --> C["Collector<br/>every 10 minutes"]
    C --> V{"Image<br/>complete?"}
    V -- yes --> R[("Archive<br/>one release per day")]
    V -- no --> N["Retry<br/>on the next run"]
    IMS -.-> E["Forecast engine<br/>in development"]
    E -.-> A["Android app<br/>in development"]
```

IMS lists only the last two hours of images, so an image that is not saved in time is lost. The collector is built around that limit:

- **Self-healing.** Every run saves everything missing from the list, not just the latest image. A delayed or dropped run is made up by the next one.
- **Integrity checks.** Every file is checked from start to end before it is stored. Truncated or corrupt files never reach the archive.
- **Failure detection.** If a full hour passes without a new image, a single issue is opened, and it closes itself once collection resumes. Possible gaps in the archive are recorded as issues too.

## The archive

The original images are published under [Releases](../../releases), one release per day in Israel time.

| File prefix | Type | Interval | Size in pixels |
|---|---|---|---|
| `IMSRadar4GIS_` | Regular radar | 5 minutes | 940×940 |
| `radarComposite_` | Combined radar | 10 minutes | 1122×1122 |

File names follow this pattern:

```text
IMSRadar4GIS_202612301025_0__1057718.png
             └─ scan time   └─ IMS image id
                Asia/Jerusalem
```

> [!TIP]
> Combined radar files carry a `.gif` extension at the source, but their content is PNG. Detect the type from the content.

To download a full day with the [GitHub CLI](https://cli.github.com):

```bash
gh release download radar-2026-12-30 --repo rotemmalky/tipa-engine --dir radar-2026-12-30
```

## Development

The archive is written in Python 3.12 and uses only the standard library.

```bash
git clone https://github.com/rotemmalky/tipa-engine.git
cd tipa-engine
pip install pytest
pytest
```

| Path | Contents |
|---|---|
| [`archive/ims.py`](archive/ims.py) | Reads the IMS list, downloads images and checks them |
| [`archive/collect.py`](archive/collect.py) | One collection run, from start to finish |
| [`archive/report.py`](archive/report.py) | Continuity report: which scans are missing |
| [`archive/github.py`](archive/github.py) | Stores images in releases and reports problems as issues |
| [`tests/`](tests) | Automated tests, run on every push to `main` and every pull request |

## Data source

Radar data: [Israel Meteorological Service](https://ims.gov.il). The IMS is not responsible for the information shown here and is not a party to its publication.

This is an independent project, not affiliated with the IMS. Do not rely on it for safety or as a substitute for official warnings.

## License

The code is released under the [MIT License](LICENSE). The license does not cover the radar images, which are subject to the [IMS terms of use](https://ims.gov.il/he/termOfuse).

Copyright © 2026 Rotem Malky
