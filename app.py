from __future__ import annotations

import base64
import calendar
import io
import json
import uuid
import re
import zipfile
import xml.etree.ElementTree as ET
from html import escape
from datetime import date, datetime, time, timedelta

import pandas as pd
import plotly.express as px
import streamlit as st
from streamlit_autorefresh import st_autorefresh
from supabase import create_client

st.set_page_config(page_title="Annual Activity Calendar | Student Affairs", page_icon="📅", layout="wide", initial_sidebar_state="expanded")

OFFICES = ["SSC", "Placement", "Alumni", "Joint"]
OFFICE_LABEL = {"SSC": "Student Support Center", "Placement": "Placement Office", "Alumni": "Alumni Office", "Joint": "Joint Activities"}
DEFAULT_COLORS = {"SSC": "#2563eb", "Placement": "#059669", "Alumni": "#f97316", "Joint": "#9333ea"}
CATEGORIES = ["Workshop", "Seminar", "Training", "Orientation", "Competition", "Meeting", "Conference", "Community Service", "Career Fair", "Other"]
PRIORITIES = ["Low", "Medium", "High", "Critical"]
STATUSES = ["Planned", "Confirmed", "Completed", "Pending", "Cancelled"]
DEFAULT_SETTINGS = {"universityName": "Air University Islamabad", "directorateName": "Directorate of Student Affairs", "academicYear": f"{date.today().year}-{date.today().year + 1}", "session": "2026–2027", "preparedBy": "Directorate of Student Affairs", "version": "1.0", "footerWebsite": "", "footerEmail": "", "footerPhone": "", "colors": DEFAULT_COLORS.copy()}
FIELDS = ["id", "office", "name", "category", "date", "startTime", "endTime", "venue", "coordinator", "audience", "priority", "status", "description", "notes"]

CSS = """
<style>
@import url('https://fonts.googleapis.com/css2?family=Inter:wght@400;500;600;700;800&display=swap');
html, body, [class*="css"] {font-family: Inter, system-ui, sans-serif;}
.block-container {padding-top: 1.5rem; padding-bottom: 5rem; max-width: 1600px;}
[data-testid="stSidebar"] {background: #fff; border-right: 1px solid #e2e8f0;}
[data-testid="stSidebar"] [data-testid="stMarkdownContainer"] p {font-size: .93rem;}
.portal-header {background:#fff;border:1px solid #e2e8f0;border-radius:16px;padding:22px 24px;margin-bottom:16px;}
.portal-title {color:#1e40af;font-size:clamp(1.45rem,3vw,2.1rem);font-weight:800;text-align:center;margin:4px 0;}
.portal-subtitle {text-align:center;color:#475569;font-weight:600;}
.kpi {border-radius:16px;padding:17px 18px;box-shadow:0 1px 4px #0f172a12;color:white;min-height:92px;}
.kpi-label {font-size:.78rem;opacity:.9;font-weight:500}.kpi-value {font-size:1.9rem;font-weight:800;margin-top:3px;}
.card {background:#fff;border:1px solid #e2e8f0;border-radius:16px;padding:18px;margin-bottom:14px;}
.month-title {background:linear-gradient(90deg,#eff6ff,white);color:#1e40af;padding:12px 15px;font-size:1.05rem;font-weight:700;border:1px solid #e2e8f0;border-radius:12px 12px 0 0;}
.cal-grid {display:grid;grid-template-columns:repeat(7,minmax(0,1fr));border-left:1px solid #e2e8f0;}
.cal-day {min-height:100px;padding:5px;border-right:1px solid #e2e8f0;border-bottom:1px solid #e2e8f0;overflow:hidden;font-size:.75rem;background:white;}
.cal-day.today {background:#eff6ff}.cal-day.blank {background:#f8fafc}.dow {text-align:center;padding:7px 2px;border:1px solid #e2e8f0;background:#f8fafc;color:#64748b;font-size:.7rem;font-weight:700;}
.event {color:white;border-radius:5px;padding:3px 5px;margin:3px 0;font-size:.67rem;line-height:1.2;overflow:hidden;}
.meta {background:#f8fafc;border:1px solid #e2e8f0;border-radius:9px;padding:8px 10px;font-size:.78rem;}
</style>
"""
st.markdown(CSS, unsafe_allow_html=True)

def clean_activity(raw):
    row = {k: raw.get(k, "") for k in FIELDS}
    row["id"] = str(row["id"] or uuid.uuid4())
    row["office"] = row["office"] if row["office"] in OFFICES else "SSC"
    row["category"] = row["category"] if row["category"] in CATEGORIES else "Other"
    row["priority"] = row["priority"] if row["priority"] in PRIORITIES else "Medium"
    row["status"] = row["status"] if row["status"] in STATUSES else "Planned"
    row["date"] = str(row["date"] or date.today().isoformat())[:10]
    return row


@st.cache_resource
def get_supabase_client(url, key):
    return create_client(url, key)


def get_database_client():
    cfg = st.secrets.get("supabase", {})
    url = cfg.get("url", "")
    key = cfg.get("service_role_key", "")
    if not url or not key:
        return None
    try:
        return get_supabase_client(url, key)
    except Exception as exc:
        st.error(f"Could not connect to Supabase: {exc}")
        return None


def load_remote_state(client):
    response = client.table("portal_state").select("id,activities,settings").eq("id", 1).limit(1).execute()
    if response.data:
        record = response.data[0]
        return record.get("activities") or [], record.get("settings") or json.loads(json.dumps(DEFAULT_SETTINGS))
    initial = {"id": 1, "activities": [], "settings": json.loads(json.dumps(DEFAULT_SETTINGS))}
    client.table("portal_state").upsert(initial, on_conflict="id").execute()
    return initial["activities"], initial["settings"]


def save_remote_state():
    client = st.session_state.get("supabase_client")
    if not client:
        return
    try:
        client.table("portal_state").upsert({"id": 1, "activities": st.session_state.activities, "settings": st.session_state.settings}, on_conflict="id").execute()
        st.session_state.db_error = ""
    except Exception as exc:
        st.session_state.db_error = str(exc)
        st.error(f"Could not save to Supabase: {exc}")


supabase_client = get_database_client()
st.session_state.supabase_client = supabase_client
if supabase_client:
    try:
        # Poll shared state while idle. Avoid reruns while an activity editor is open.
        if not st.session_state.get("add_dialog") and not st.session_state.get("editing") and st.session_state.get("view") not in ("Bulk Import", "Downloads"):
            st_autorefresh(interval=8000, key="supabase_live_refresh")
        remote_activities, remote_settings = load_remote_state(supabase_client)
        st.session_state.activities = [clean_activity(row) for row in remote_activities] if "clean_activity" in globals() else remote_activities
        st.session_state.settings = remote_settings
        st.session_state.db_error = ""
    except Exception as exc:
        st.error(f"Supabase is configured but the database could not be read. Check the SQL setup and secrets: {exc}")
        st.session_state.setdefault("activities", [])
        st.session_state.setdefault("settings", json.loads(json.dumps(DEFAULT_SETTINGS)))
else:
    st.session_state.setdefault("activities", [])
    st.session_state.setdefault("settings", json.loads(json.dumps(DEFAULT_SETTINGS)))

if "view" not in st.session_state:
    st.session_state.view = "Dashboard"

settings = st.session_state.settings
activities = st.session_state.activities


def button_style(color):
    return f"background-color:{color};color:white;border-radius:12px;padding:18px;"


def make_csv(rows):
    return pd.DataFrame([{k: a.get(k, "") for k in FIELDS} for a in rows], columns=FIELDS).to_csv(index=False).encode("utf-8-sig")


def make_xlsx(rows):
    buf = io.BytesIO()
    pd.DataFrame([{k: a.get(k, "") for k in FIELDS} for a in rows], columns=FIELDS).to_excel(buf, index=False)
    return buf.getvalue()


def matches(a, f):
    checks = [("office", "office"), ("month", "date"), ("category", "category"), ("priority", "priority"), ("status", "status")]
    for fk, ak in checks:
        if f.get(fk) and not str(a.get(ak, "")).startswith(f[fk]) if fk == "month" else f.get(fk) and a.get(ak) != f[fk]:
            return False
    for key in ("venue", "coordinator"):
        if f.get(key) and f[key].lower() not in str(a.get(key, "")).lower():
            return False
    q = f.get("search", "").lower().strip()
    return not q or q in " ".join(str(a.get(k, "")) for k in ["name", "category", "venue", "coordinator", "description"]).lower()


def edit_activity_dialog(activity=None):
    is_new = activity is None
    a = clean_activity(activity or {"date": date.today().isoformat(), "startTime": "10:00", "endTime": "12:00"})
    with st.form("activity_editor"):
        st.subheader("Activity Details")
        c1, c2 = st.columns(2)
        office = c1.selectbox("Office", OFFICES, index=OFFICES.index(a["office"]))
        category = c2.selectbox("Category", CATEGORIES, index=CATEGORIES.index(a["category"]))
        name = st.text_input("Activity Name", a["name"])
        description = st.text_area("Description", a["description"])
        c1, c2 = st.columns(2)
        try: initial_date = date.fromisoformat(a["date"])
        except ValueError: initial_date = date.today()
        activity_date = c1.date_input("Date", initial_date)
        venue = c2.text_input("Venue", a["venue"])
        c1, c2 = st.columns(2)
        def parse_time(value, fallback):
            try: return time.fromisoformat(str(value))
            except ValueError: return fallback
        start = c1.time_input("Start Time", parse_time(a["startTime"], time(10, 0)))
        end = c2.time_input("End Time", parse_time(a["endTime"], time(12, 0)))
        c1, c2 = st.columns(2)
        coordinator = c1.text_input("Coordinator", a["coordinator"])
        audience = c2.text_input("Target Audience", a["audience"])
        c1, c2 = st.columns(2)
        priority = c1.selectbox("Priority", PRIORITIES, index=PRIORITIES.index(a["priority"]))
        status = c2.selectbox("Status", STATUSES, index=STATUSES.index(a["status"]))
        notes = st.text_area("Notes", a["notes"])
        submitted = st.form_submit_button("Save Activity", type="primary", use_container_width=True)
        if submitted:
            if not name.strip(): st.error("Activity Name is required.")
            else:
                new = clean_activity({"id": a["id"], "office": office, "category": category, "name": name.strip(), "description": description, "date": activity_date.isoformat(), "venue": venue, "startTime": start.strftime("%H:%M"), "endTime": end.strftime("%H:%M"), "coordinator": coordinator, "audience": audience, "priority": priority, "status": status, "notes": notes})
                if is_new: activities.append(new)
                else: activities[:] = [new if x["id"] == a["id"] else x for x in activities]
                save_remote_state()
                if is_new:
                    st.session_state.add_dialog = False
                else:
                    st.session_state.pop("editing", None)
                st.success("Activity saved.")
                st.rerun()


def filters_ui(key="filters"):
    months = sorted({str(a.get("date", ""))[:7] for a in activities if a.get("date")})
    with st.expander("Search & filters", expanded=True):
        c = st.columns([2, 1, 1, 1, 1])
        f = {"search": c[0].text_input("Search activities", key=f"{key}_search"),
             "office": c[1].selectbox("Office", [""] + OFFICES, format_func=lambda x: "All Offices" if x == "" else OFFICE_LABEL[x], key=f"{key}_office"),
             "month": c[2].selectbox("Month", [""] + months, format_func=lambda x: "All Months" if x == "" else x, key=f"{key}_month"),
             "category": c[3].selectbox("Category", [""] + CATEGORIES, format_func=lambda x: "All Categories" if x == "" else x, key=f"{key}_category"),
             "priority": c[4].selectbox("Priority", [""] + PRIORITIES, format_func=lambda x: "Any Priority" if x == "" else x, key=f"{key}_priority")}
        c2 = st.columns([1, 1, 2, 2, 1])
        f["status"] = c2[0].selectbox("Status", [""] + STATUSES, format_func=lambda x: "Any Status" if x == "" else x, key=f"{key}_status")
        f["venue"] = c2[1].text_input("Venue", key=f"{key}_venue")
        f["coordinator"] = c2[2].text_input("Coordinator", key=f"{key}_coord")
        if c2[-1].button("Reset", key=f"{key}_reset"):
            for suffix in ["search", "office", "month", "category", "priority", "status", "venue", "coord"]:
                st.session_state.pop(f"{key}_{suffix}", None)
            st.rerun()
    return f


def event_editor(a):
    col1, col2 = st.columns([5, 1])
    col1.markdown(f"**{a.get('startTime','')}** {a['name']}  ·  {OFFICE_LABEL[a['office']]}")
    if col2.button("Edit", key=f"edit_{a['id']}"):
        st.session_state.editing = a["id"]
        st.rerun()


def render_dashboard():
    st.markdown("## Overview")
    st.caption("Snapshot of the academic year across all offices.")
    today = date.today().isoformat()
    stats = [("Total Activities", len(activities), "#1e40af"), ("Student Support Center", sum(a["office"]=="SSC" for a in activities), "#2563eb"), ("Placement Office", sum(a["office"]=="Placement" for a in activities), "#059669"), ("Alumni Office", sum(a["office"]=="Alumni" for a in activities), "#f97316"), ("Joint Activities", sum(a["office"]=="Joint" for a in activities), "#9333ea"), ("Completed", sum(a["status"]=="Completed" for a in activities), "#1e293b"), ("Upcoming", sum(a["date"]>=today and a["status"]!="Cancelled" for a in activities), "#0284c7"), ("Pending", sum(a["status"]=="Pending" for a in activities), "#f59e0b"), ("Cancelled", sum(a["status"]=="Cancelled" for a in activities), "#e11d48")]
    cols = st.columns(5)
    for i, (label, value, color) in enumerate(stats):
        cols[i % 5].markdown(f'<div class="kpi" style="background:{color}"><div class="kpi-label">{label}</div><div class="kpi-value">{value}</div></div>', unsafe_allow_html=True)
    st.write("")
    left, right = st.columns([1.6, 1])
    upcoming = sorted([a for a in activities if a["date"] >= today and a["status"] != "Cancelled"], key=lambda a:a["date"])[:8]
    with left:
        st.markdown('<div class="card">', unsafe_allow_html=True)
        st.subheader("Upcoming Activities")
        if not upcoming: st.info("No upcoming activities.")
        for a in upcoming:
            st.markdown(f"<div style='border-left:5px solid {settings['colors'][a['office']]};padding:7px 10px;margin:7px 0;background:#f8fafc;border-radius:5px'><b>{escape(str(a['name']))}</b><br><small>{a['date']} · {escape(str(a.get('startTime','')))} · {escape(str(a.get('venue') or 'Venue TBA'))} · {OFFICE_LABEL[a['office']]}</small></div>", unsafe_allow_html=True)
        st.markdown('</div>', unsafe_allow_html=True)
    with right:
        counts = pd.DataFrame({"Office": [OFFICE_LABEL[o] for o in OFFICES], "Activities": [sum(a["office"] == o for a in activities) for o in OFFICES]})
        fig = px.pie(counts, names="Office", values="Activities", hole=.55, color="Office", color_discrete_map={OFFICE_LABEL[o]:settings["colors"][o] for o in OFFICES})
        fig.update_layout(margin=dict(l=8,r=8,t=25,b=8),legend=dict(orientation="h",y=-.18))
        st.markdown('<div class="card">', unsafe_allow_html=True); st.subheader("Distribution by Office"); st.plotly_chart(fig, use_container_width=True); st.markdown('</div>', unsafe_allow_html=True)


def render_calendar(filtered):
    try: start_year = int(settings["academicYear"].split("-")[0])
    except (ValueError, IndexError): start_year = date.today().year
    st.markdown("## Annual Activity Calendar")
    st.caption("Academic-year calendar · Drag-and-drop rescheduling is replaced with quick date editing in Streamlit.")
    legend = "　　".join([f"<span style='color:{settings['colors'][o]}'>●</span> {OFFICE_LABEL[o]}" for o in OFFICES])
    st.markdown(f"<div class='card'><b>Legend:</b>{legend}</div>", unsafe_allow_html=True)
    for i in range(12):
        month = (7 + i) % 12
        year = start_year if i < 5 else start_year + 1
        first_weekday, days_count = calendar.monthrange(year, month + 1)
        # Monday-first calendar
        st.markdown(f"<div class='month-title'>{calendar.month_name[month+1]} {year} <span style='float:right;font-size:.75rem;color:#64748b;font-weight:500'>{sum(1 for a in filtered if a['date'][:7] == f'{year}-{month+1:02d}')} activities</span></div>", unsafe_allow_html=True)
        st.markdown("<div class='cal-grid'>" + "".join(f"<div class='dow'>{d}</div>" for d in ["Mon","Tue","Wed","Thu","Fri","Sat","Sun"]) + "</div>", unsafe_allow_html=True)
        offset = first_weekday
        cells = [None] * offset + list(range(1, days_count + 1))
        cells += [None] * ((7 - len(cells) % 7) % 7)
        html = "<div class='cal-grid'>"
        for day_num in cells:
            if day_num is None: html += "<div class='cal-day blank'></div>"; continue
            daystr = f"{year}-{month+1:02d}-{day_num:02d}"
            day_acts = [a for a in filtered if a["date"] == daystr]
            css = "today" if daystr == date.today().isoformat() else ""
            html += f"<div class='cal-day {css}'><b>{day_num}</b>"
            for a in day_acts[:3]:
                html += f"<div class='event' style='background:{settings['colors'][a['office']]}' title='{escape(str(a['name']), quote=True)}'>{escape(str(a.get('startTime','')))} {escape(str(a['name']))}</div>"
            if len(day_acts)>3: html += f"<small>+{len(day_acts)-3} more</small>"
            html += "</div>"
        st.markdown(html + "</div>", unsafe_allow_html=True)
        # Accessible edit list after month, allows moving dates without hidden interactions.
        month_items = [a for a in filtered if a["date"].startswith(f"{year}-{month+1:02d}")]
        if month_items:
            with st.expander(f"Edit / reschedule {len(month_items)} activities in {calendar.month_name[month+1]}"):
                for a in sorted(month_items, key=lambda x:(x["date"],x.get("startTime",""))): event_editor(a)


def render_activities(filtered):
    st.markdown("## All Activities")
    st.caption(f"Showing {len(filtered)} of {len(activities)} activities.")
    rows = []
    for a in sorted(filtered, key=lambda x:(x["date"],x.get("startTime",""))):
        rows.append({"Date":a["date"],"Office":OFFICE_LABEL[a["office"]],"Activity":a["name"],"Category":a["category"],"Venue":a["venue"],"Priority":a["priority"],"Status":a["status"],"Coordinator":a["coordinator"]})
    st.dataframe(pd.DataFrame(rows), use_container_width=True, hide_index=True)
    for a in sorted(filtered, key=lambda x:x["date"]):
        with st.expander(f"{a['date']} · {a['name']} · {OFFICE_LABEL[a['office']]}"):
            st.write(a.get("description") or "No description")
            c1,c2,c3=st.columns(3)
            if c1.button("Edit",key=f"listedit_{a['id']}"): st.session_state.editing=a["id"]; st.rerun()
            if c2.button("Duplicate",key=f"dup_{a['id']}"):
                clone=dict(a); clone["id"]=str(uuid.uuid4()); clone["name"] += " (Copy)"; activities.append(clone); save_remote_state(); st.success("Activity duplicated."); st.rerun()
            if c3.button("Delete",key=f"del_{a['id']}"):
                activities[:]=[x for x in activities if x["id"]!=a["id"]]; save_remote_state(); st.rerun()


def render_reports():
    st.markdown("## Reports & Analytics")
    if not activities: st.info("Add or import activities to see analytics."); return
    c1,c2=st.columns(2)
    office_df=pd.DataFrame({"Office":[OFFICE_LABEL[o] for o in OFFICES],"Count":[sum(a['office']==o for a in activities) for o in OFFICES]})
    fig=px.pie(office_df,names="Office",values="Count",hole=.55,color="Office",color_discrete_map={OFFICE_LABEL[o]:settings['colors'][o] for o in OFFICES})
    c1.markdown('<div class="card">',unsafe_allow_html=True); c1.subheader("Activities by Office"); c1.plotly_chart(fig,use_container_width=True); c1.markdown('</div>',unsafe_allow_html=True)
    monthly=pd.DataFrame([{"Month":a['date'][:7],"Activities":1} for a in activities]).groupby("Month",as_index=False).sum().sort_values("Month")
    f=px.line(monthly,x="Month",y="Activities",markers=True,color_discrete_sequence=["#1e40af"])
    c2.markdown('<div class="card">',unsafe_allow_html=True); c2.subheader("Activities by Month"); c2.plotly_chart(f,use_container_width=True); c2.markdown('</div>',unsafe_allow_html=True)
    c3,c4=st.columns(2)
    cat=pd.DataFrame([{"Category":a['category']} for a in activities]).value_counts().rename("Count").reset_index().sort_values("Count")
    f=px.bar(cat,x="Count",y="Category",orientation="h",color_discrete_sequence=["#2563eb"])
    c3.markdown('<div class="card">',unsafe_allow_html=True); c3.subheader("Activities by Category"); c3.plotly_chart(f,use_container_width=True); c3.markdown('</div>',unsafe_allow_html=True)
    data=[{"Group":"Status","Type":s,"Count":sum(a['status']==s for a in activities)} for s in STATUSES]+[{"Group":"Priority","Type":p,"Count":sum(a['priority']==p for a in activities)} for p in PRIORITIES]
    f=px.bar(pd.DataFrame(data),x="Type",y="Count",color="Group",barmode="group")
    c4.markdown('<div class="card">',unsafe_allow_html=True); c4.subheader("Status & Priority"); c4.plotly_chart(f,use_container_width=True); c4.markdown('</div>',unsafe_allow_html=True)


def make_annual_pdf(rows, settings):
    """A3 landscape: page 1 = 4x3 month overview, following pages = detailed listing."""
    from pathlib import Path
    from PIL import Image
    from reportlab.lib.colors import HexColor, white
    from reportlab.lib.pagesizes import A3, landscape
    from reportlab.lib.utils import ImageReader, simpleSplit
    from reportlab.pdfbase.pdfmetrics import stringWidth
    from reportlab.pdfgen import canvas

    W, H = landscape(A3)
    M = 28
    R, B = "Helvetica", "Helvetica-Bold"
    NAVY, ACCENT, GREY = HexColor("#1e3a8a"), HexColor("#3b82f6"), HexColor("#64748b")
    LINE, SOFT, INK = HexColor("#e2e8f0"), HexColor("#f8fafc"), HexColor("#1f2937")
    COL = {k: HexColor(v) for k, v in {"SSC": "#2563eb", "Placement": "#16a34a", "Alumni": "#ea580c", "Joint": "#7c3aed"}.items()}
    NAMES = {**OFFICE_LABEL, "Joint": "Joint Activity"}
    NOTE = "Note: This calendar will also include events organized by student societies and clubs."

    year_text = str(settings.get("academicYear") or date.today().year)
    y0 = int(year_text[:4])
    months = [(y0 + (i >= 5), (7 + i) % 12 + 1) for i in range(12)]  # Aug -> Jul
    by_month = {m: [] for m in months}
    for a in rows:
        try:
            d = date.fromisoformat(a["date"])
        except ValueError:
            continue
        if (d.year, d.month) in by_month and a.get("status") != "Cancelled":
            by_month[(d.year, d.month)].append((d, a))
    for items in by_month.values():
        items.sort(key=lambda x: (x[0], x[1].get("startTime", "")))
    shown = [a for items in by_month.values() for _, a in items]

    buf = io.BytesIO()
    c = canvas.Canvas(buf, pagesize=(W, H), invariant=1)
    c.setTitle(f"Annual Activity Calendar {year_text}")

    def text(x, y, s, font=R, size=9, color=INK, align="l"):
        c.setFont(font, size)
        c.setFillColor(color)
        {"l": c.drawString, "c": c.drawCentredString, "r": c.drawRightString}[align](x, y, str(s))

    def fit(s, font, size, width):
        s = " ".join(str(s).split())
        if stringWidth(s, font, size) <= width:
            return s
        while s and stringWidth(s + "...", font, size) > width:
            s = s[:-1]
        return s.rstrip() + "..."

    def box(x, y, w, h, fill, radius=0, stroke=None):
        c.setFillColor(fill)
        if stroke:
            c.setStrokeColor(stroke)
            c.setLineWidth(.7)
        if radius:
            c.roundRect(x, y, w, h, radius, stroke=bool(stroke), fill=1)
        else:
            c.rect(x, y, w, h, stroke=bool(stroke), fill=1)

    def header(suffix=""):
        box(0, H - 82, W, 82, NAVY)
        box(0, H - 89, W, 7, ACCENT)
        for name, x in (("air_university_logo.png", M), ("Logo-DSA.png", W - M - 66)):
            path = Path(__file__).parent / "assets" / name
            if path.exists():
                img = Image.open(path).convert("RGBA")
                if name == "air_university_logo.png":  # drop the white backdrop
                    img.putdata([(r, g, b, 0) if min(r, g, b) > 225 else (r, g, b, al) for r, g, b, al in img.getdata()])
                c.drawImage(ImageReader(img), x, H - 74, 66, 66, mask="auto", preserveAspectRatio=True)
        text(W / 2, H - 30, settings.get("universityName", ""), B, 21, white, "c")
        text(W / 2, H - 52, settings.get("directorateName", ""), B, 14, white, "c")
        text(W / 2, H - 70, f"Annual Activity Calendar  \u2022  {year_text}{suffix}", R, 10.5, white, "c")

    # ---------- Page 1: summary cards, legend, month grid ----------
    header()
    offices = [o for o in OFFICES if o != "Joint" or any(a["office"] == "Joint" for a in shown)]
    cards = []
    for o in offices:
        mine = [a for a in shown if a["office"] == o]
        sessions = sum("session" in a["name"].lower() for a in mine)
        cards.append((NAMES[o], len(mine), f"{len(mine) - sessions} events  \u2022  {sessions} sessions", COL[o]))
    cards.append(("Total Activities", len(shown), "", NAVY))
    gap = 16
    cw = (W - 2 * M - gap * (len(cards) - 1)) / len(cards)
    for i, (label, total, sub, color) in enumerate(cards):
        x, y = M + i * (cw + gap), H - 186
        box(x, y, cw, 84, color, 6)
        box(x + 7, y, cw - 7, 84, white, 4, LINE)
        text(x + 20, y + 52, total, B, 22, color)
        text(x + 20, y + 32, label, R, 11)
        text(x + 20, y + 12, sub, R, 9, GREY)

    box(M, H - 230, W - 2 * M, 34, SOFT, 6, LINE)
    text(M + 14, H - 217, "Legend:", B, 10)
    x = M + 68
    for o in OFFICES:
        c.setFillColor(COL[o])
        c.circle(x, H - 213.5, 6, stroke=0, fill=1)
        text(x + 12, H - 217, NAMES[o], R, 10)
        x += 12 + stringWidth(NAMES[o], R, 10) + 40

    top, bottom = H - 240, 34
    mw, mh = (W - 2 * M - 3 * gap) / 4, (top - bottom - 2 * gap) / 3
    for i, (y, m) in enumerate(months):
        x = M + (i % 4) * (mw + gap)
        yt = top - (i // 4) * (mh + gap)
        box(x, yt - mh, mw, mh, white, 8, LINE)
        box(x, yt - 26, mw, 26, NAVY, 8)
        box(x, yt - 26, mw, 10, NAVY)
        text(x + 10, yt - 17, f"{calendar.month_name[m]} {y}", B, 11.5, white)
        items = by_month[(y, m)]
        if not items:
            continue
        cols = 1 if len(items) <= 14 else 2 if len(items) <= 32 else 3
        per = -(-len(items) // cols)
        body = mh - 34
        rh = body / per
        size = max(4.5, min(7.8, rh * .72 / (2 if cols > 1 else 1)))
        colw = (mw - 10) / cols
        for j, (d, a) in enumerate(items):
            ex = x + 5 + (j // per) * colw
            cy = yt - 30 - (j % per + .5) * rh
            c.setFillColor(COL[a["office"]])
            c.circle(ex + 5, cy, min(3.4, rh * .3), stroke=0, fill=1)
            text(ex + 12, cy - size * .35, f"{d.day:02d}", B, size, COL[a["office"]])
            title_text, fs = " ".join(a["name"].split()), size
            if stringWidth(title_text, R, fs) > colw - 30:
                fs = min(size, rh / 2.25)  # smaller, so that a second line fits
            lines = simpleSplit(title_text, R, fs, colw - 30) or [""]
            limit = max(1, min(2, int(rh // (fs * 1.1))))
            if len(lines) > limit:
                lines = lines[:limit - 1] + [" ".join(lines[limit - 1:])]
            base = cy - fs * .35 + (len(lines) - 1) * fs * .55
            for k, line in enumerate(lines):
                text(ex + 27, base - k * fs * 1.1, fit(line, R, fs, colw - 30), R, fs)
    text(W / 2, 14, NOTE, R, 11, INK, "c")
    c.showPage()

    # ---------- Following pages: detailed listing ----------
    def footer():
        c.setStrokeColor(LINE)
        c.line(M, 40, W - M, 40)
        text(W / 2, 28, NOTE, "Helvetica-Oblique", 8, GREY, "c")
        contact = [settings.get("footerWebsite") or "www.au.edu.pk",
                   settings.get("footerEmail") or "studentaffairs@au.edu.pk",
                   settings.get("footerPhone") or "+92 51 111 247 864"]
        text(M, 14, "  \u2022  ".join(contact), R, 8, GREY)
        text(W - M, 14, f"Prepared by {settings.get('preparedBy', '')}  \u2022  v{settings.get('version', '1.0')}  \u2022  {date.today():%d/%m/%Y}", R, 8, GREY, "r")

    def new_page(suffix):
        header("  \u2022  Detailed Listing" + suffix)
        footer()
        return H - 118

    pos = new_page("")
    ROW = 20
    for (y, m), items in by_month.items():
        if not items:
            continue
        title = f"{calendar.month_name[m]} {y}"
        count = f"({len(items)} {'activity' if len(items) == 1 else 'activities'})"
        if pos - 22 - ROW * min(len(items), 3) < 52:
            c.showPage()
            pos = new_page(" (cont.)")

        def bar(label):
            box(M, pos - 22, W - 2 * M, 22, NAVY, 4)
            text(M + 10, pos - 15, label, B, 11.5, white)
            return pos - 22

        pos = bar(f"{title}  {count}")
        for j, (d, a) in enumerate(items):
            if pos - ROW < 52:
                c.showPage()
                pos = new_page(" (cont.)")
                pos = bar(f"{title}  (cont.)")
            pos -= ROW
            color = COL[a["office"]]
            box(M, pos, W - 2 * M, ROW, SOFT if j % 2 == 0 else white)
            box(M, pos, 7, ROW, color)
            text(M + 13, pos + 7, f"{d:%b %d}", B, 9, color)
            text(M + 94, pos + 7, NAMES[a["office"]], B, 9, color)
            text(M + 282, pos + 7, fit(a["name"], R, 9, W - 2 * M - 380), R, 9)
            text(W - M - 12, pos + 7, a.get("status", ""), R, 9, GREY, "r")
        pos -= 18

    c.showPage()
    c.save()
    return buf.getvalue()


def _bulk_text(value):
    if value is None or pd.isna(value):
        return ""
    return str(value).strip()


def _bulk_key(value):
    return re.sub(r"[^a-z0-9]", "", _bulk_text(value).lower())


BULK_ALIASES = {
    "name": ["name", "activity", "activity name", "event", "event name", "title", "program", "programme", "activity title", "event title", "name of event", "name of activity"],
    "date": ["date", "event date", "activity date", "start date", "scheduled date"],
    "office": ["office", "department", "organizing office", "responsible office", "unit"],
    "category": ["category", "type", "activity type", "event type"],
    "startTime": ["start time", "start", "from time", "time"],
    "endTime": ["end time", "end", "to time"],
    "venue": ["venue", "location", "place"],
    "coordinator": ["coordinator", "organizer", "organiser", "person responsible", "focal person"],
    "audience": ["audience", "target audience", "participants"],
    "priority": ["priority"], "status": ["status"],
    "description": ["description", "details"], "notes": ["notes", "remarks", "comments"],
    "id": ["id"],
}
BULK_HEADER_MAP = {_bulk_key(alias): field for field, aliases in BULK_ALIASES.items() for alias in aliases}


def _bulk_table(rows, label):
    """Find a header containing at least activity name and date; accept leading title rows."""
    for index, raw in enumerate(rows):
        fields = [BULK_HEADER_MAP.get(_bulk_key(v)) for v in raw]
        if "name" in fields and "date" in fields:
            recognized = [f for f in fields if f]
            if len(recognized) != len(set(recognized)):
                raise ValueError(f"{label}: duplicate recognized column headings.")
            records = []
            for number, values in enumerate(rows[index + 1:], index + 2):
                if not any(_bulk_text(v) for v in values):
                    continue
                mapped = {field: values[i] for i, field in enumerate(fields) if field and i < len(values)}
                # Ignore repeated table header rows, e.g. Word tables copied by page.
                if _bulk_key(mapped.get("name")) in {_bulk_key(v) for v in BULK_ALIASES["name"]} and _bulk_key(mapped.get("date")) in {_bulk_key(v) for v in BULK_ALIASES["date"]}:
                    continue
                records.append((f"{label}, row {number}", mapped))
            return records
    return None


def _bulk_docx_rows(raw):
    # DOCX files are ZIP archives containing WordprocessingML; no extra package required.
    ns = {"w": "http://schemas.openxmlformats.org/wordprocessingml/2006/main"}
    with zipfile.ZipFile(io.BytesIO(raw)) as archive:
        member = archive.getinfo("word/document.xml")
        if member.file_size > 20 * 1024 * 1024:
            raise ValueError("The Word document is too large.")
        root = ET.fromstring(archive.read(member))
    tables = []
    for number, table in enumerate(root.findall("./w:body/w:tbl", ns), 1):
        rows = []
        for tr in table.findall("./w:tr", ns):
            cells = []
            for cell in tr.findall("./w:tc", ns):
                parts = ["".join(t.text or "" for t in p.findall(".//w:t", ns)) for p in cell.findall("./w:p", ns)]
                cells.append("\n".join(parts))
            rows.append(cells)
        tables.append((f"Word table {number}", rows))
    return tables


def read_bulk_records(filename, raw):
    ext = filename.rsplit(".", 1)[-1].lower()
    if len(raw) > 15 * 1024 * 1024:
        raise ValueError("Please upload a file smaller than 15 MB.")
    if ext == "json":
        data = json.loads(raw.decode("utf-8-sig"))
        if isinstance(data, dict):
            data = data.get("activities")
        if not isinstance(data, list) or not all(isinstance(r, dict) for r in data):
            raise ValueError("JSON must contain a list of activities or an activities list in a backup.")
        result = [(f"JSON item {i}", {BULK_HEADER_MAP.get(_bulk_key(k), k): v for k, v in row.items() if isinstance(v, (str, int, float, bool)) or v is None}) for i, row in enumerate(data, 1)]
    else:
        if ext == "xlsx":
            with zipfile.ZipFile(io.BytesIO(raw)) as archive:
                if sum(info.file_size for info in archive.infolist()) > 80 * 1024 * 1024:
                    raise ValueError("The uncompressed Excel workbook is too large.")
            frames = pd.read_excel(io.BytesIO(raw), sheet_name=None, header=None, dtype=object, engine="openpyxl")
            tables = [(f"Sheet {name}", frame.values.tolist()) for name, frame in frames.items()]
        elif ext == "csv":
            frame = pd.read_csv(io.BytesIO(raw), header=None, dtype=object, keep_default_na=False, encoding="utf-8-sig")
            tables = [("CSV", frame.values.tolist())]
        elif ext == "docx":
            tables = _bulk_docx_rows(raw)
        else:
            raise ValueError("Use .xlsx, .docx, .csv or .json. Save legacy .xls/.doc as .xlsx/.docx first.")
        result = []
        recognized = 0
        for label, rows in tables:
            records = _bulk_table(rows, label)
            if records is not None:
                recognized += 1
                result.extend(records)
        if not recognized:
            raise ValueError("No table with Activity Name and Date headers was found. For Word, put events into a table.")
    if not result:
        raise ValueError("There are no activity rows in this file.")
    if len(result) > 2000:
        raise ValueError("Import up to 2,000 activities at a time.")
    return result


def _bulk_date(value):
    if isinstance(value, (date, datetime)) and not pd.isna(value):
        return value.strftime("%Y-%m-%d")
    if isinstance(value, (int, float)) and not pd.isna(value) and 1 <= value <= 100000:
        return (datetime(1899, 12, 30) + timedelta(days=float(value))).date().isoformat()
    s = _bulk_text(value)
    for fmt in ("%Y-%m-%d", "%Y/%m/%d", "%Y-%m-%d %H:%M:%S", "%d/%m/%Y", "%d-%m-%Y", "%d.%m.%Y", "%d %B %Y", "%d %b %Y", "%d-%b-%Y", "%B %d, %Y", "%b %d, %Y"):
        try:
            return datetime.strptime(s, fmt).date().isoformat()
        except ValueError:
            pass
    raise ValueError("Date must include day, month and year (e.g. 2027-02-04 or 04/02/2027).")


def _bulk_time(value, fallback):
    if isinstance(value, datetime):
        return value.strftime("%H:%M")
    if isinstance(value, time):
        return value.strftime("%H:%M")
    if isinstance(value, (int, float)) and not pd.isna(value) and 0 <= value < 1:
        minutes = min(round(value * 1440), 1439)
        return f"{minutes // 60:02d}:{minutes % 60:02d}"
    s = _bulk_text(value)
    if not s:
        return fallback
    for fmt in ("%H:%M", "%H:%M:%S", "%I:%M %p", "%I:%M%p", "%I %p", "%I%p"):
        try:
            return datetime.strptime(s.upper(), fmt).strftime("%H:%M")
        except ValueError:
            pass
    raise ValueError(f"Invalid time: {s!r}. Use HH:MM or 10:00 AM.")


def _bulk_choice(value, choices, fallback, field, aliases=None):
    s = _bulk_text(value)
    if not s:
        return fallback
    mapping = {_bulk_key(item): item for item in choices}
    mapping.update({_bulk_key(k): v for k, v in (aliases or {}).items()})
    if _bulk_key(s) not in mapping:
        raise ValueError(f"Invalid {field}: {s!r}. Choose {', '.join(choices)}.")
    return mapping[_bulk_key(s)]


def validate_bulk_records(records, default_office):
    valid, errors = [], []
    for location, raw in records:
        try:
            name = _bulk_text(raw.get("name"))
            if not name:
                raise ValueError("Activity Name is required.")
            row = {k: _bulk_text(raw.get(k)) for k in FIELDS}
            row.update({
                "id": row["id"] or str(uuid.uuid4()),
                "name": name,
                "date": _bulk_date(raw.get("date")),
                "office": _bulk_choice(raw.get("office"), OFFICES, default_office, "office", {v:k for k,v in OFFICE_LABEL.items()}),
                "category": _bulk_choice(raw.get("category"), CATEGORIES, "Other", "category"),
                "priority": _bulk_choice(raw.get("priority"), PRIORITIES, "Medium", "priority"),
                "status": _bulk_choice(raw.get("status"), STATUSES, "Planned", "status"),
                "startTime": _bulk_time(raw.get("startTime"), "10:00"),
                "endTime": _bulk_time(raw.get("endTime"), "12:00"),
            })
            if row["endTime"] < row["startTime"]:
                raise ValueError("End time must not precede start time.")
            valid.append(row)
        except (ValueError, TypeError) as exc:
            errors.append({"Row": location, "Problem": str(exc)})
    return valid, errors


def _bulk_identity(row):
    return tuple(" ".join(_bulk_text(row.get(k)).lower().split()) for k in ("office", "name", "date", "startTime"))


def bulk_new_events(existing, proposed):
    seen = {_bulk_identity(a) for a in existing}
    ids = {_bulk_text(a.get("id")) for a in existing}
    additions = []
    for row in proposed:
        key = _bulk_identity(row)
        if key in seen or row["id"] in ids:
            continue
        additions.append(row)
        seen.add(key)
        ids.add(row["id"])
    return additions


def _bulk_excel_template():
    out = io.BytesIO()
    pd.DataFrame(columns=["Activity Name", "Date", "Office", "Category", "Start Time", "End Time", "Venue", "Coordinator", "Target Audience", "Priority", "Status", "Description", "Notes"]).to_excel(out, index=False)
    return out.getvalue()


def render_bulk_import():
    st.markdown("## Bulk Import Activities")
    st.caption("Upload an Excel workbook or a Word document with a table; CSV and JSON are also supported. Preview and validate before saving.")
    st.download_button("Download Excel import template", _bulk_excel_template(), "activity_import_template.xlsx", "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet", key="bulk_template")
    with st.expander("File format and instructions"):
        st.markdown("Use a header row containing **Activity Name** and **Date**. Other columns are optional: Office, Category, Start Time, End Time, Venue, Coordinator, Target Audience, Priority, Status, Description, Notes. For Word (.docx), insert a table with the same column headings; free-form paragraphs are not imported. All matching sheets/tables are read. Use YYYY-MM-DD or DD/MM/YYYY dates (day first).")
        st.caption("Blank office uses the selected default; blank category = Other, priority = Medium, status = Planned, times = 10:00–12:00. Save old .xls/.doc files as .xlsx/.docx first.")
    if st.session_state.get("bulk_import_result"):
        st.success(st.session_state.pop("bulk_import_result"))
    default_office = st.selectbox("Default office for rows without an office", OFFICES, format_func=lambda v: OFFICE_LABEL[v], key="bulk_office")
    up = st.file_uploader("Upload activities", type=["xlsx", "docx", "csv", "json"], key="bulk_upload")
    if not up:
        return
    try:
        proposed, errors = validate_bulk_records(read_bulk_records(up.name, up.getvalue()), default_office)
    except Exception as exc:
        st.error(f"Could not read this file: {exc}")
        return
    if errors:
        st.error(f"{len(errors)} invalid row(s). Correct them in your source file and upload it again. Nothing has been saved.")
        st.dataframe(pd.DataFrame(errors), hide_index=True, use_container_width=True)
    if not proposed:
        return
    mode = st.radio("Import mode", ["Add new activities (keep existing)", "Replace all existing activities"], key="bulk_mode")
    replacing = mode.startswith("Replace")
    base = [] if replacing else activities
    additions = bulk_new_events(base, proposed)
    duplicate_count = len(proposed) - len(additions)
    st.info(f"{len(additions)} activities ready to import; {duplicate_count} duplicate(s) skipped.")
    if additions:
        preview = pd.DataFrame(additions).drop(columns=["id"])
        preview["office"] = preview["office"].map(OFFICE_LABEL)
        st.dataframe(preview, hide_index=True, use_container_width=True)
    confirmed = True
    if replacing:
        st.warning("Replacing deletes existing activities. This is not needed for ordinary bulk additions.")
        confirmed = st.checkbox("I confirm that I want to replace the entire calendar.", key="bulk_confirm_replace")
    if st.button("Replace calendar" if replacing else "Import activities", type="primary", disabled=bool(errors) or not additions or not confirmed, key="bulk_submit"):
        try:
            client = st.session_state.get("supabase_client")
            # Read the most recent shared activities immediately before saving.
            latest = [clean_activity(a) for a in load_remote_state(client)[0]] if client else list(activities)
            actual = bulk_new_events([] if replacing else latest, proposed)
            if not actual:
                st.info("No new activities to import.")
                return
            combined = ([] if replacing else latest) + actual
            if client:
                response = client.table("portal_state").update({"activities": combined}).eq("id", 1).execute()
                if not response.data:
                    raise RuntimeError("Database did not confirm the update. Please reload and check.")
            activities[:] = combined
            st.session_state["bulk_import_result"] = f"Imported {len(actual)} activities. {len(proposed)-len(actual)} duplicate(s) skipped. Calendar now contains {len(combined)} activities."
            st.rerun()
        except Exception as exc:
            st.error(f"Could not save imported activities: {exc}")


def render_downloads():
    st.markdown("## Downloads & Import")
    st.markdown("### Data Export")
    c1,c2,c3=st.columns(3)
    c1.download_button("Export CSV",make_csv(activities),"activities.csv","text/csv",use_container_width=True)
    c2.download_button("Export JSON",json.dumps(activities,ensure_ascii=False,indent=2),"activities.json","application/json",use_container_width=True)
    c3.download_button("Export Excel",make_xlsx(activities),"activities.xlsx","application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",use_container_width=True)
    st.markdown("### Printable calendar PDF")
    st.caption("A3 landscape: one-page annual overview plus detailed listing, or the weekly planner.")
    try:
        from reportlab.lib import colors
        from reportlab.lib.pagesizes import A3, landscape
        from reportlab.lib.styles import getSampleStyleSheet
        from reportlab.platypus import SimpleDocTemplate, Paragraph, Spacer, Table, TableStyle, PageBreak
        office = st.selectbox("Calendar scope", ["All offices"] + OFFICES, format_func=lambda x: x if x=="All offices" else OFFICE_LABEL[x])
        export_kind = st.radio("PDF format", ["Annual Calendar", "Weekly Detailed Planner"], horizontal=True)
        if export_kind=="Annual Calendar":
            chosen=[a for a in activities if office=="All offices" or a["office"]==office]
            st.download_button("Download calendar PDF",make_annual_pdf(chosen,settings),"annual_activity_calendar.pdf","application/pdf",type="primary")
        elif st.button("Prepare PDF",type="primary"):
            selected=[a for a in activities if office=="All offices" or a["office"]==office]
            buf=io.BytesIO(); doc=SimpleDocTemplate(buf,pagesize=landscape(A3),rightMargin=28,leftMargin=28,topMargin=25,bottomMargin=25)
            styles=getSampleStyleSheet(); story=[Paragraph(settings["universityName"],styles["Title"]),Paragraph(f"{settings['directorateName']} · Annual Activity Calendar · {settings['academicYear']}",styles["Heading2"]),Spacer(1,12)]
            selected.sort(key=lambda a:(a["date"],a.get("startTime","")))
            data=[["Date","Office","Activity","Time","Venue","Coordinator","Status"]]+[[a["date"],OFFICE_LABEL[a["office"]],a["name"],f"{a['startTime']}–{a['endTime']}",a["venue"],a["coordinator"],a["status"]] for a in selected]
            tbl=Table(data,repeatRows=1,colWidths=[75,110,230,90,140,130,75])
            tbl.setStyle(TableStyle([("BACKGROUND",(0,0),(-1,0),colors.HexColor("#1e40af")),("TEXTCOLOR",(0,0),(-1,0),colors.white),("GRID",(0,0),(-1,-1),.4,colors.HexColor("#cbd5e1")),("FONTSIZE",(0,0),(-1,-1),8),("VALIGN",(0,0),(-1,-1),"TOP"),("ROWBACKGROUNDS",(0,1),(-1,-1),[colors.white,colors.HexColor("#f8fafc")])]))
            story.append(tbl)
            doc.build(story)
            st.download_button("Download generated PDF",buf.getvalue(),"annual_activity_calendar.pdf","application/pdf")
    except ImportError: st.warning("PDF support requires reportlab, listed in requirements.txt.")
    render_bulk_import()


def render_settings():
    st.markdown("## Settings")
    with st.form("settings_form"):
        c1,c2=st.columns(2)
        university=c1.text_input("University Name",settings["universityName"]); directorate=c2.text_input("Directorate Name",settings["directorateName"])
        academic=c1.text_input("Academic Year",settings["academicYear"]); session=c2.text_input("Session",settings["session"])
        prepared=c1.text_input("Prepared By",settings["preparedBy"]); version=c2.text_input("Version",settings["version"])
        website=c1.text_input("Website",settings["footerWebsite"]); email=c2.text_input("Email",settings["footerEmail"]); phone=c1.text_input("Phone",settings["footerPhone"])
        st.markdown("#### Office Colors")
        color_cols=st.columns(4); colors={o:color_cols[i].color_picker(OFFICE_LABEL[o],settings["colors"][o],key=f"color_{o}") for i,o in enumerate(OFFICES)}
        if st.form_submit_button("Save Settings",type="primary"):
            settings.update({"universityName":university,"directorateName":directorate,"academicYear":academic,"session":session,"preparedBy":prepared,"version":version,"footerWebsite":website,"footerEmail":email,"footerPhone":phone,"colors":colors}); save_remote_state(); st.success("Settings saved."); st.rerun()
    st.markdown("### Data")
    c1,c2,c3=st.columns(3)
    if c1.button("Reset Settings"): st.session_state.settings=json.loads(json.dumps(DEFAULT_SETTINGS)); save_remote_state(); st.rerun()
    if c2.button("Clear All Activities"): st.session_state.activities=[]; save_remote_state(); st.rerun()
    c3.download_button("Download Backup",json.dumps({"settings":settings,"activities":activities},indent=2),"portal_backup.json","application/json")
    st.caption("With Supabase configured, changes are saved centrally and synchronized between sessions. Clearing all activities deletes them from the shared database.")


def render_help():
    st.markdown("## Help")
    st.markdown("""
    <div class="card">
    <p><b>Add activity:</b> Use the Add Activity button in the sidebar.</p>
    <p><b>Edit activity:</b> Use Edit in the Activities list or in the relevant calendar month.</p>
    <p><b>Reschedule:</b> Edit the activity date. The original portal supported drag-and-drop; Streamlit uses the activity editor instead.</p>
    <p><b>Filter & search:</b> Use the filters above the calendar or activities table.</p>
    <p><b>Print A3 wall calendar:</b> Downloads → Printable calendar PDF → Annual Calendar.</p>
    <p><b>Data:</b> Export CSV, JSON, Excel or a full backup from Downloads. Use Bulk Import to append Excel (.xlsx), Word (.docx), CSV or JSON activities; preview before saving.</p>
    <p><b>Settings:</b> Change institutional text and office colors in Settings.</p>
    </div>""",unsafe_allow_html=True)

# Sidebar portal identity + navigation
with st.sidebar:
    st.markdown("<div style='display:flex;align-items:center;gap:12px;padding:8px 0 18px;border-bottom:1px solid #e2e8f0'><div style='background:#eff6ff;color:#1e40af;padding:12px;border-radius:12px;font-weight:800'>DSA</div><div><b>Student Affairs</b><br><small>Air University Islamabad</small></div></div>",unsafe_allow_html=True)
    nav=["Dashboard","Calendar","Activities","Bulk Import","Reports","Downloads","Settings","Help"]
    selected=st.radio("Portal",nav,index=nav.index(st.session_state.view) if st.session_state.view in nav else 0,label_visibility="collapsed")
    st.session_state.view=selected
    st.markdown("---")
    if st.button("＋ Add Activity",type="primary",use_container_width=True): st.session_state.add_dialog=True
    if st.session_state.get("supabase_client"):
        st.success("Supabase live sync · 8 sec", icon="🟢")
    else:
        st.warning("Database not configured · session-only", icon="⚠️")
    st.markdown("<small>© 2026 DSA • AUI</small>",unsafe_allow_html=True)

logo_b64 = base64.b64encode(open("assets/air_university_logo.png", "rb").read()).decode("ascii")
dsa_logo_b64 = base64.b64encode(open("assets/Logo-DSA.png", "rb").read()).decode("ascii")
st.markdown(f"<div class='portal-header'><div style='display:flex;align-items:center;justify-content:space-between;gap:15px'><div style='width:115px;flex:0 0 115px;text-align:center'><img src='data:image/png;base64,{logo_b64}' alt='Air University logo' style='width:110px;height:auto;object-fit:contain'></div><div style='flex:1'><div style='text-align:center;font-size:.75rem;text-transform:uppercase;letter-spacing:.18em;color:#64748b'>{settings['directorateName']}</div><div class='portal-title'>{settings['universityName']}</div><div class='portal-subtitle'>Annual Activity Calendar · {settings['academicYear']}</div></div><div style='width:115px;flex:0 0 115px;text-align:center'><img src='data:image/png;base64,{dsa_logo_b64}' alt='Student Affairs logo' style='width:88px;height:88px;object-fit:contain'></div></div><div style='display:grid;grid-template-columns:repeat(4,1fr);gap:8px;margin-top:18px'><div class='meta'><small>Session</small><br><b>{settings['session']}</b></div><div class='meta'><small>Prepared By</small><br><b>{settings['preparedBy']}</b></div><div class='meta'><small>Version</small><br><b>{settings['version']}</b></div><div class='meta'><small>Generated</small><br><b>{date.today().strftime('%b %d, %Y')}</b></div></div></div>",unsafe_allow_html=True)

if "editing" in st.session_state:
    existing=next((a for a in activities if a["id"]==st.session_state.editing),None)
    if existing:
        with st.expander("Edit Activity",expanded=True):
            edit_activity_dialog(existing)
            if st.button("Close editor"): del st.session_state.editing; st.rerun()
    else: del st.session_state.editing
if st.session_state.get("add_dialog", False):
    with st.expander("Add Activity", expanded=True):
        edit_activity_dialog()
        if st.button("Cancel adding activity", key="cancel_add_activity"):
            st.session_state.add_dialog = False
            st.rerun()

view=st.session_state.view
if view=="Dashboard": render_dashboard()
elif view=="Calendar":
    f = filters_ui("cal")  # build the filter widgets once
    render_calendar([a for a in activities if matches(a, f)])
elif view=="Activities":
    f = filters_ui("act")  # build the filter widgets once
    render_activities([a for a in activities if matches(a, f)])
elif view=="Bulk Import": render_bulk_import()
elif view=="Reports": render_reports()
elif view=="Downloads": render_downloads()
elif view=="Settings": render_settings()
elif view=="Help": render_help()

st.markdown(f"<div style='border-top:1px solid #e2e8f0;margin-top:25px;padding:15px 3px;color:#64748b;font-size:.75rem;display:flex;justify-content:space-between;flex-wrap:wrap;gap:8px'><span><b>{settings['directorateName']}</b> · {settings['universityName']}</span><span>{settings['footerWebsite']}　{settings['footerEmail']}　{settings['footerPhone']}</span><span>Generated {date.today().strftime('%b %d, %Y')}</span></div>",unsafe_allow_html=True)
