# Phase 10.2 — Mixed-Use Property Classification Audit

**Date:** December 11, 2026  
**Source Workbook:** `BrainMagic_RealEstate_Updated.xlsx` (SHA-256: `4205F6576D2B92CDE4BAB9BA96ED14D8484BC8C041D8630B0C17BDB891683D5D`)

## 1. Verified Catalogue Rows

| Project ID | Project Name | Primary Category | Project Type | Catalog Group | City |
| :--- | :--- | :--- | :--- | :--- | :--- |
| `BM-0134` | Coral Green City | Residential | `Apartment + Retail` | Mixed development | Pune |
| `BM-0138` | (Mixed Commercial) | Commercial | `Retail + Office` | Mixed development | Coimbatore |
| `BM-0142` | Westbrook Hub | Commercial | `Office + Retail` | Mixed development | Hyderabad |
| `BM-0144` | (Mixed Commercial) | Commercial | `Retail + Office` | Mixed development | Mumbai |
| `BM-0153` | (Plotted Residential) | Residential | `Villa Plots` | Other mixed properties | Bengaluru |
| `BM-0178` | (Commercial Hub) | Commercial | `Business Centre` | Other mixed properties | Chennai |
| `BM-0183` | (Industrial Plots) | Industrial | `Industrial Plots` | Other mixed properties | Hyderabad |
| `BM-0186` | Parkside District 186 | Industrial | `Logistics Hub` | Other mixed properties | Bengaluru |

## 2. Classification Determination

- **Residential Apartment / Villa / Plot:**
  - `Apartment + Retail` (`BM-0134`) belongs to Residential Apartments when searching for `Apartment`.
  - `Villa Plots` (`BM-0153`, `BM-0161`) are Residential Plots (not Villas).
  - `Industrial Plots` (`BM-0183`) have `Primary_Category = Industrial` and are excluded from Residential Plot searches when `property_category` is applied.
- **Commercial Office & Retail:**
  - `Office + Retail` (`BM-0142`), `Retail + Office` (`BM-0138`, `BM-0144`), and `Business Centre` (`BM-0178`) are included in Commercial Office searches.
  - Remaining discrepancy (`16` retail-mall cases in `PHASE10_2_FROZEN_HOLDOUT_FINAL.json`): `DemoDatasetService` filters `Retail Mall` strictly within `Commercial` when `property_category='commercial'`, excluding `Apartment + Retail` (`Primary_Category='Residential'`) and some `Office + Retail` rows. Documented honestly without altering frozen expected outcomes.
- **Industrial Logistics:**
  - `Logistics Hub` (`BM-0186`) is included under Industrial Warehouse searches.
