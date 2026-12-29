# Annual Activity Calendar — Streamlit

Streamlit recreation of the supplied Air University Student Affairs calendar portal, now with shared Supabase persistence. It includes dashboard metrics, office-colored annual calendar, activity creation/edit/duplicate/delete, search and filters, analytics, CSV/JSON/Excel import and export, PDF calendar downloads, editable portal metadata and office colors, and help.

## Configure Supabase (required for cross-session live persistence)

1. Create a Supabase project.
2. In the Supabase Dashboard, open **SQL Editor** and run the contents of [`supabase_setup.sql`](supabase_setup.sql). This creates a single JSONB row for the portal's activities and settings and enables row-level security.
3. In Supabase **Project Settings → API**, copy the Project URL and the **service_role** key.
4. For local development, copy `.streamlit/secrets.toml.example` to `.streamlit/secrets.toml`, then replace both example values. Do not commit `secrets.toml` to GitHub.
5. On Streamlit Community Cloud, open the deployed app's **Settings → Secrets** and add:

   ```toml
   [supabase]
   url = "https://YOUR_PROJECT_REF.supabase.co"
   service_role_key = "YOUR_SERVICE_ROLE_KEY"
   ```

The service-role key stays server-side in Streamlit secrets; never place it in client/browser code or publish it. This app currently has no user login, so anyone with access to its URL can manage portal data. Restrict app access to authorized staff before using it with real operational data.

## Run locally

```bash
python -m pip install -r requirements.txt
streamlit run app.py
```

## Deploy to Streamlit Community Cloud

Push `app.py`, `requirements.txt`, `.streamlit/config.toml`, `.streamlit/secrets.toml.example`, `assets/`, and `supabase_setup.sql` to the repository. Create an app from the repository with `app.py` as the main file, then add the real Supabase credentials through the Cloud app's private Secrets settings as shown above. Never push the real `.streamlit/secrets.toml` file.

## Live syncing and deletion

With working Supabase credentials and the SQL setup complete, activity and settings changes are written to Supabase immediately. Each open app refreshes from the shared database every 8 seconds, so changes made by another session appear without reloading manually. **Settings → Clear All Activities** removes the activity list from the shared saved portal state; individual activity deletion also persists. Settings reset/save and imported replacement lists persist too. The database retains these changes across Streamlit restarts and future sessions.

Without credentials, the app displays a session-only warning and uses in-memory state; it cannot promise persistence in that mode.

## Assets and customization

The supplied Air University and Student Affairs logos are in `assets/`. Institutional text and office colors are editable from **Settings**. The original default activity dataset and store module were not included with the supplied source, so the initial database row starts with an empty activity list.

Streamlit does not provide the original browser drag-and-drop calendar interaction or React-style modal. Activities can be edited/rescheduled via the editor controls in the activity list and calendar months.
