# Stock Charts Dmac

![alt text](image.png)

- `api/` – FastAPI backend (router → service → repository → model, SQLite via SQLAlchemy)
- `ui/` – React + TypeScript + Vite frontend

## Run the API

```bash
cd api
python -m venv .venv
.venv\Scripts\activate
pip install -r requirements.txt
uvicorn app.main:app --reload --port 8000
```

Docs: http://localhost:8000/docs

## Run the UI

```bash
cd ui
npm install
npm run dev
```

Open http://localhost:5173 — `/api` requests are proxied to the API on port 8000.

## Shoe patterns

Press **Shoe** on a chart to scan it for ADX "shoes", on 1D and 1W charts only: a sharp climb to an ADX above 65, a top that is rounded to its tip, a drop, a smooth level plateau averaging above 45 about
twice as long as that top, then a taper. ADX has to stay up for long and stay a little above −DI, which may be jagged, and +DI stays far below.
Matches are boxed in yellow in the ADX pane. Click a box for its scores and the reasons,
and to accept or reject it. While it is on, newly loaded charts and timeframes are scanned too. It is off until
pressed. Right-click the button, or use the ⚙ in the legend, for the settings.

- `api/app/patterns/engine.py` – the detector, `config.py` – every setting and its default
- `api/app/patterns/reference_pattern.json` – the reference shape compared with by dynamic time warping
- `GET /api/patterns/examples` – accepted and rejected patterns with their ADX, +DI and −DI lines, for training

The **Shoes** page takes the tickers in the `shoe_tickers` table of `api/db/state.db` and looks for shoes in every ratio
of one of them over one to three others, on daily and weekly bars (the weekly ones merged from the daily). Two tickers multiplied together are each raised to 0.5, three to 0.33. The API does the work on all but one CPU
core. Ratios without a shoe are remembered until it restarts, or prices or settings change, and are passed over.
Tick results and press **Save selected** to keep them on the **Saved** tab (the `saved_shoes` table).

Run the tests with `python -m unittest` from `api/`.
