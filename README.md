# Zippto Night Owl – Night Delivery Profitability & Experiment Analytics

A reproducible analytics project for the BuildSetu 2026 Round 2 Data Analyst challenge.

## Stage 01 scope
- Preserve source files under `data/raw/`.
- Clean test rows, duplicate order IDs, city spellings and mixed UTC/IST timestamps.
- Keep delivered orders and refund transactions separate while retaining a combined cleaned transaction file.
- Generate JSON and Markdown data-quality audit reports.

### Windows PowerShell setup

From the project root:

```powershell
py -3.11 -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
python -m pip install -r requirements.txt

## Run data cleaning
From the repository root:
```powershell
python -m src.clean_data
```

Outputs:
- `data/processed/orders_cleaned.csv`
- `data/processed/orders_delivered.csv`
- `data/processed/refunds_cleaned.csv`
- `reports/data_quality_report.json`
- `reports/data_quality_report.md`
- `reports/cleaning_summary.csv`

## Run tests
```powershell
python -m pytest -q
```

## Important data rules
- `app` timestamps are already IST.
- `legacy_pos` timestamps are UTC and must be converted to IST.
- Night means 00:00 inclusive to 04:00 exclusive IST.
- Duplicate order IDs are resolved by preferring the `app` row, since its timestamp is already IST.
- Refunds are separate negative transactions whose IDs use the `-R` suffix; they are not treated as duplicate original orders.
- Cancelled and test orders are excluded from the cleaned analytical transaction set.

## Stage 03: Zippto Night Owl – Night Delivery Intelligence Platform
Launch the executive BI platform locally from the repository root:
```powershell
.\.venv\Scripts\python.exe -m streamlit run dashboard/app.py
```

### Platform architecture & sections
- [dashboard/app.py](dashboard/app.py): 10-section BI platform with luxury navy/violet/white Light & Dark themes
- [dashboard/data_service.py](dashboard/data_service.py): Cached Stage 01/02 data loader, multi-filter engine, and city scorecard calculator
- [dashboard/ui_components.py](dashboard/ui_components.py): Theme CSS, destination-style city cards, KPI cards with tooltips, and Plotly styling

1. **🏠 Home**: Headline `"Understand Your Night Delivery Business."`, Smart Analytics Search, highlighted findings, live dashboard preview, and analytics package cards.
2. **📊 Overview**: Core & toggleable optional KPI cards plus filtered slice summary.
3. **🏙️ City Explorer**: Destination-style city cards, side-by-side multi-city comparison, 6-metric ranking, individual city profiles, and CSV export.
4. **🌙 Night Delivery**: Interactive Night vs Day order trends, city night volumes, and night CM/order.
5. **💰 Unit Economics**: Per-order revenue vs cost breakdown and fixed night store overhead impact.
6. **🧪 Experiments**: Free delivery vs control rates, 95% CI, and Week 1–8 decay visualization.
7. **💡 Business Opportunities**: Structured cards separating calculated findings from recommended business actions (with session favorites).
8. **📋 Business Questions**: Searchable table of all 12 official Stage 02 answers.
9. **📥 Reports**: Report centre for CSV/JSON/MD downloads, chart exports, and session export history.
10. **⚙️ Settings & Help**: Session-only Dark/Light theme, Compact/Comfortable density, default filters, saved presets, saved comparisons, and beginner onboarding guide.

### Expanded filtering
- **Primary filters**: City, Date Window (Since Launch / Full 16 Weeks / Custom), Night vs Day.
- **Advanced filters (collapsed by default)**: Month, ISO Week, Day of Week, Weekday vs Weekend, Delivery Performance (On-Time/Late), and Experiment Group, with individual clear and Reset All Filters controls.

### Global Location Directory (Offline GeoNames)
- Refresh or rebuild the offline directory (`34,183` cities across `244` countries and all `36` Indian states & UTs) without touching Stage 01/02 analytical files:
```powershell
.\.venv\Scripts\python.exe -m src.refresh_location_directory
```
- **Data Coverage Rule:** Only `Bengaluru`, `Mumbai`, `Hyderabad`, and `Gurugram` are marked **Zippto Analytics Available**; all other locations are marked **Location Directory Only** with verified coordinates, population, and time zone—never fabricated order or revenue metrics.
- **Attribution:** Location data sourced from [GeoNames](https://download.geonames.org/export/dump/) under **CC BY 4.0** (see [data/reference/LOCATION_DIRECTORY_LICENSE.md](data/reference/LOCATION_DIRECTORY_LICENSE.md)).

### Screenshots guidance
- Capture screenshots after launching `streamlit run dashboard/app.py` at `1440×900` (or full-width browser) and save them under `reports/screenshots/` if submitting visual artifacts.

## Stage 02 scope (Business Analytics, Unit Economics & Experiment)
- Reconcile Stage 01 UTC (`legacy_pos`) counts and verify IST timestamp integrity.
- Answer all 12 business questions from `data/raw/questions.md` in Python and DuckDB SQL.
- Compute Night vs Day unit economics (`cost_sheet.json` + `cost_rider_by_hour.csv`), including all 896 night-enabled store-nights since launch.
- Analyze the free-delivery experiment (`experiment_assignment.csv`) with assigned-user denominators, Welch's t-test 95% CI, and weekly lift stability.

### Run Stage 02 analytics
```powershell
python -m src.analytics
python -m src.unit_economics
python -m src.experiment_analysis
python -m pytest -q
```

### Stage 02 outputs
- `reports/business_answers.csv` and `reports/business_answers.md`
- `reports/unit_economics.csv` and `reports/unit_economics_night_by_city.csv`
- `reports/experiment_analysis.csv` and `reports/experiment_weekly.csv`
- `reports/analytics_validation.json`
- `sql/01_business_questions.sql`, `sql/02_unit_economics.sql`, `sql/03_experiment_analysis.sql`

### Known limitations
- Refunds are attributed to their parent delivered order's city, night/day flag, and launch date via `parent_order_id` because refund timestamps occur after order placement.
- Free-delivery experiment lift decays from +36.57% in Week 1 to -0.03% in Week 8, indicating a strong novelty/decay effect rather than a permanent steady-state lift.
