import streamlit as st
import json
import os
import glob
from datetime import datetime, date, timedelta
import pandas as pd
import altair as alt

# --- CONFIGURATION ---
DATA_DIR = "topics"  # Folder containing topic subfolders
PROGRESS_FILE = "tracker.json"

st.set_page_config(page_title="Reviewer", layout="wide", page_icon="🧠")

# --- 1. DATA LOADING FUNCTIONS ---
def load_topics():
    """Scans folders and returns a sorted list of topic paths."""
    # In a real scenario, scan directories. 
    # For this demo, let's assume we have a list of paths.
    topic_folders = glob.glob(os.path.join(DATA_DIR, "*"))
    
    topics = []
    for folder in topic_folders:
        try:
            with open(os.path.join(folder, "meta.json"), "r", encoding="utf-8") as f:
                meta = json.load(f)
                topics.append({
                    "path": folder,
                    "id": meta.get("topic_number", 0),
                    "title": meta.get("topic_name", "Unknown Topic")
                })
        except:
            continue
            
    # Sort by topic number to ensure rotation order
    return sorted(topics, key=lambda x: x['id'])


def load_topic_assets(topic):
    """Returns markdown content and flashcards for the given topic entry."""
    try:
        with open(os.path.join(topic["path"], "review.md"), "r", encoding="utf-8") as f:
            md_content = f.read()
        with open(os.path.join(topic["path"], "qna.json"), "r", encoding="utf-8") as f:
            qna_content = json.load(f)
    except FileNotFoundError as exc:
        raise FileNotFoundError(f"Missing study files for {topic['title']}") from exc
    return md_content, qna_content


def render_flashcards_section(qna_items, intro_text=None):
    """Renders a prioritized list of flashcards."""
    if intro_text:
        st.info(intro_text)

    sorted_qnas = sorted(qna_items, key=lambda x: x.get('marked_for_review', False), reverse=True)

    for q in sorted_qnas:
        icon = "🔴" if q.get('marked_for_review') else "🟢"
        question = q.get('question', 'Untitled question')
        answer = q.get('answer_key', 'Answer not provided.')

        with st.expander(f"{icon} {question}"):
            st.markdown(f"**Answer:** {answer}")

            if q.get("additional_notes"):
                st.info(f"💡 **Note:** {q['additional_notes']}")

            if q.get("category"):
                st.caption(f"Category: {q['category']}")


def prepare_history_dataframe(records):
    """Returns a normalized dataframe for history entries."""
    if not records:
        return pd.DataFrame()

    history_df = pd.DataFrame(records)
    if "date" in history_df.columns:
        history_df["date"] = pd.to_datetime(history_df["date"], errors="coerce")
        history_df["date_only"] = history_df["date"].dt.date
    else:
        history_df["date_only"] = pd.NaT

    if "timestamp" in history_df.columns:
        history_df["timestamp"] = pd.to_datetime(history_df["timestamp"], errors="coerce")

    return history_df


def get_daily_completion_counts(history_df, window_days=42):
    """Aggregates completion counts per day for the trailing window."""
    if history_df.empty or "date_only" not in history_df:
        return pd.DataFrame()

    valid_history = history_df.dropna(subset=["date_only"])
    if valid_history.empty:
        return pd.DataFrame()

    today = date.today()
    start_date = today - timedelta(days=window_days - 1)
    all_days = pd.date_range(start_date, today, freq="D")

    grouped = valid_history.groupby("date_only").size()
    reindexed = grouped.reindex(all_days.date, fill_value=0)

    daily_counts = pd.DataFrame({
        "date": all_days.date,
        "topics_completed": reindexed.values,
    })
    return daily_counts


def render_calendar_heatmap(daily_counts):
    """Shows a calendar-style heatmap for daily progress."""
    if daily_counts.empty:
        st.info("Complete at least one topic to unlock the calendar view.")
        return

    calendar_df = daily_counts.copy()
    calendar_df["date_dt"] = pd.to_datetime(calendar_df["date"])
    calendar_df["weekday_index"] = calendar_df["date_dt"].dt.weekday
    calendar_df["weekday_label"] = calendar_df["date_dt"].dt.day_name().str[:3]
    calendar_df["year_week"] = calendar_df["date_dt"].dt.strftime("%Y-W%U")

    weekday_order = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"]

    chart = (
        alt.Chart(calendar_df)
        .mark_rect(stroke="white")
        .encode(
            x=alt.X(
                "year_week:O",
                title="Week",
                sort=list(dict.fromkeys(calendar_df["year_week"].tolist())),
            ),
            y=alt.Y("weekday_label:O", title="", sort=weekday_order),
            color=alt.Color(
                "topics_completed:Q",
                title="Topics",
                scale=alt.Scale(scheme="blues", domain=[0, calendar_df["topics_completed"].max() or 1]),
            ),
            tooltip=[
                alt.Tooltip("date_dt:T", title="Date"),
                alt.Tooltip("topics_completed:Q", title="Topics Completed"),
            ],
        )
        .properties(title="Progress Calendar (last 6 weeks)")
        .configure_axis(grid=False)
    )

    st.altair_chart(chart, use_container_width=True)


def get_progress():
    """Reads the persistent tracker file."""
    if not os.path.exists(PROGRESS_FILE):
        return {"last_index": -1, "history": []}
    try:
        with open(PROGRESS_FILE, "r", encoding="utf-8") as f:
            data = json.load(f)
    except (json.JSONDecodeError, FileNotFoundError):
        return {"last_index": -1, "history": []}

    data.setdefault("last_index", -1)
    data.setdefault("history", [])
    return data


def save_progress(index, history_entry):
    """Updates the persistent tracker file."""
    data = get_progress()
    data["last_index"] = index
    data.setdefault("history", [])
    data["history"].append(history_entry)
    with open(PROGRESS_FILE, "w", encoding="utf-8") as f:
        json.dump(data, f, indent=2)


# --- 2. APP LOGIC ---

topics = load_topics()
progress = get_progress()
history_records = progress.get("history", [])
history_df = prepare_history_dataframe(history_records)
history_records = progress.get("history", [])

# Calculate Today's Topic
if not topics:
    st.error("No topics found. Please check your folder structure.")
    st.stop()

current_index = (progress["last_index"] + 1) % len(topics)
current_topic = topics[current_index]

# Load content for current topic
try:
    md_content, qna_content = load_topic_assets(current_topic)
except FileNotFoundError as exc:
    st.error(str(exc))
    st.stop()

# --- 3. UI LAYOUT ---

# Sidebar Navigation
NAV_OPTIONS = ["Dashboard", "Current Topic", "Topic Explorer"]
with st.sidebar:
    st.title("🧠 Review Navigator")
    selected_view = st.radio("Go to", NAV_OPTIONS, index=1)

    st.divider()
    st.write(f"**Total Topics:** {len(topics)}")
    total_sessions = 0 if history_df.empty else int(len(history_df))
    today_sessions = 0
    if not history_df.empty and "date_only" in history_df:
        today_sessions = int((history_df["date_only"] == date.today()).sum())

    st.metric("Sessions Logged", total_sessions)
    st.metric("Today's Completions", today_sessions)

    if selected_view != "Dashboard" and total_sessions == 0:
        st.caption("Complete a topic to start seeing dashboard insights.")

# --- 3. MAIN CONTENT ROUTING ---
if selected_view == "Dashboard":
    st.title("Dashboard")
    st.metric("Current Topic", current_topic['title'])
    st.metric("Cycle Position", f"{current_index + 1} / {len(topics)}")

    st.subheader("Progress Calendar")
    daily_counts = get_daily_completion_counts(history_df)
    render_calendar_heatmap(daily_counts)

    st.subheader("Recent Sessions")
    if history_df.empty:
        st.info("No sessions logged yet. Finish a topic to populate this list.")
    else:
        recent_df = history_df.copy()
        if "timestamp" in recent_df.columns:
            recent_df = recent_df.sort_values("timestamp", ascending=False)
        elif "date" in recent_df.columns:
            recent_df = recent_df.sort_values("date", ascending=False)
        columns = [col for col in ["date", "topic", "topic_id", "status"] if col in recent_df.columns]
        if columns:
            display_df = recent_df[columns].head(10)
        else:
            display_df = recent_df.head(10)
        if "date" in display_df.columns:
            display_df = display_df.copy()
            if pd.api.types.is_datetime64_any_dtype(display_df["date"]):
                display_df["date"] = display_df["date"].dt.strftime("%Y-%m-%d")
            else:
                display_df["date"] = display_df["date"].astype(str)
        st.dataframe(display_df, hide_index=True, use_container_width=True)

elif selected_view == "Current Topic":
    st.title(f"Today's Focus: {current_topic['title']}")
    st.progress((current_index + 1) / len(topics), text=f"Cycle Progress: Topic {current_index + 1}/{len(topics)}")

    tab1, tab2 = st.tabs(["📖 Study Notes", "❓ Flashcards"])

    with tab1:
        st.markdown(md_content)

    with tab2:
        render_flashcards_section(
            qna_content,
            intro_text="Test your knowledge. 'Marked for Review' questions appear first.",
        )

    st.divider()
    col1, col2 = st.columns([3, 1])
    with col1:
        st.subheader("Wrap up today's review")
        st.caption("Click when you're ready to move on.")

    with col2:
        if st.button("✅ Complete Review & Next Topic", type="primary", use_container_width=True):
            history_entry = {
                "date": date.today().isoformat(),
                "timestamp": datetime.now().isoformat(timespec="seconds"),
                "topic": current_topic['title'],
                "topic_id": current_topic['id'],
                "cycle_position": current_index + 1,
                "status": "completed",
            }
            save_progress(current_index, history_entry)
            st.success("Topic logged! Loading the next one...")
            st.rerun()

elif selected_view == "Topic Explorer":
    st.title("Topic Explorer")
    st.caption("Browse any topic without waiting for its scheduled day." )

    library_rows = [
        {"Topic #": topic.get("id", "-"), "Title": topic["title"]}
        for topic in topics
    ]
    library_df = pd.DataFrame(library_rows)
    st.dataframe(library_df, hide_index=True, use_container_width=True)

    topic_labels = {}
    for topic in topics:
        topic_id = topic.get("id", "-")
        prefix = f"{topic_id:02d}" if isinstance(topic_id, int) else str(topic_id)
        topic_labels[f"{prefix} - {topic['title']}"] = topic

    selector_options = ["-- Select a topic --"] + list(topic_labels.keys())
    selected_label = st.selectbox("Open a topic", selector_options, index=0)

    if selected_label != selector_options[0]:
        selected_topic = topic_labels[selected_label]
        try:
            library_md, library_qnas = load_topic_assets(selected_topic)
        except FileNotFoundError as exc:
            st.error(str(exc))
        else:
            lib_tab_notes, lib_tab_cards = st.tabs([
                "📖 Study Notes",
                "❓ Flashcards",
            ])
            with lib_tab_notes:
                st.markdown(library_md)
            with lib_tab_cards:
                render_flashcards_section(library_qnas)