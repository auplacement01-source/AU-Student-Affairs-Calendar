# Annual Activity Calendar — Streamlit

A Streamlit recreation of the supplied Air University Student Affairs annual activity-calendar portal. It includes dashboard metrics, office-colored annual calendar, activity CRUD and search/filtering, reports, CSV/JSON/Excel import and export, printable A3 PDF exports, editable portal metadata, configurable office colors, and help.

## Run locally

```bash
python -m pip install -r requirements.txt
streamlit run app.py
```

## Deploy to Streamlit Community Cloud

1. Put `app.py`, `requirements.txt`, and `.streamlit/config.toml` in the root of a GitHub repository.
2. In Streamlit Community Cloud, create an app from that repository and set the main file path to `app.py`.
3. Deploy. No secrets or external services are required.

## Data and customization

The portal begins with an empty activity list because the supplied attachment was the UI component only; no store module, default activity dataset, or asset files were included. Add activities in the app or import a JSON/CSV/Excel file. Activity changes and settings are held in the Streamlit session; export a JSON backup regularly. For multi-user or durable shared persistence, connect a database/storage provider.

Institution name, directorate, academic year, session details, footer, and all four office colors can be changed from **Settings**. The original logo files were not part of the supplied files, so the app uses AU/DSA text marks in their places. Replace those small header marks in `app.py` with your logo image markup if you provide the logos.

Streamlit does not provide the original browser drag-and-drop calendar interaction or React-style modal. Editing/rescheduling is available via the editor controls in the activity list/calendar month. The page navigation, palette, core activity management, analytics, and import/export workflows are represented.
