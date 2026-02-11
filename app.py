import sqlite3
import pandas as pd
import streamlit as st

DB_PATH = "discovery.sqlite3"

st.set_page_config(page_title="Hiring Discovery", layout="wide")


def safe_contains(series: pd.Series, needle: str) -> pd.Series:
    if not needle:
        return pd.Series([True] * len(series), index=series.index)
    return series.fillna("").str.contains(needle, case=False, regex=False)


@st.cache_data(ttl=20)
def load_company_rollup(open_only=True):
    conn = sqlite3.connect(DB_PATH)
    where = "WHERE status='open'" if open_only else ""
    df = pd.read_sql_query(
        f"""
        SELECT
            board_root,
            ats_type,
            COUNT(*) as roles_count,
            MAX(last_seen_at_utc) as last_updated_utc,
            MIN(first_seen_at_utc) as earliest_seen_utc
        FROM jobs
        {where}
        GROUP BY board_root, ats_type
        ORDER BY roles_count DESC, last_updated_utc DESC
        """,
        conn,
    )
    conn.close()
    return df


@st.cache_data(ttl=20)
def load_jobs_for_company(board_root: str, open_only=True):
    conn = sqlite3.connect(DB_PATH)
    where = "AND status='open'" if open_only else ""
    df = pd.read_sql_query(
        f"""
        SELECT
            title,
            location_raw,
            ats_type,
            status,
            first_seen_at_utc,
            last_seen_at_utc,
            apply_url
        FROM jobs
        WHERE board_root = ?
        {where}
        ORDER BY last_seen_at_utc DESC
        """,
        conn,
        params=(board_root,),
    )
    conn.close()
    return df


st.title("Hiring Discovery")

st.sidebar.header("Controls")
open_only = st.sidebar.checkbox("Open roles only", value=True)
ats = st.sidebar.multiselect(
    "ATS",
    options=["greenhouse", "lever"],
    default=["greenhouse", "lever"],
)
company_contains = st.sidebar.text_input("Company / board contains", value="")

rollup = load_company_rollup(open_only=open_only)

# Apply simple filters
rollup = rollup[
    rollup["ats_type"].isin(ats) &
    safe_contains(rollup["board_root"], company_contains)
].copy()

st.subheader(f"Companies ({len(rollup)} results)")

st.dataframe(
    rollup[["ats_type", "board_root", "roles_count", "last_updated_utc"]],
    use_container_width=True,
    hide_index=True,
)

st.divider()
st.subheader("Company detail")

if len(rollup) == 0:
    st.info("No companies match your filters.")
else:
    selected_board = st.selectbox(
        "Select a company board",
        rollup["board_root"].tolist()
    )

    # Show a small summary
    selected_row = rollup[rollup["board_root"] == selected_board].iloc[0]
    c1, c2, c3 = st.columns(3)
    c1.metric("Open roles", int(selected_row["roles_count"]))
    c2.metric("ATS", str(selected_row["ats_type"]))
    c3.metric("Last updated (UTC)", str(selected_row["last_updated_utc"]))

    # Load jobs for selected company
    jobs_df = load_jobs_for_company(selected_board, open_only=open_only)

    # Company-level filters (simple)
    kw = st.text_input("Filter roles by title keyword", value="")
    loc = st.text_input("Filter roles by location contains", value="")

    jobs_filtered = jobs_df[
        safe_contains(jobs_df["title"], kw) &
        safe_contains(jobs_df["location_raw"], loc)
    ].copy()

    st.caption(f"{len(jobs_filtered)} roles shown")

    # Make the apply link clickable
    jobs_filtered["apply_url"] = jobs_filtered["apply_url"].fillna("").apply(
        lambda u: f"[link]({u})" if u else ""
    )

    st.dataframe(
        jobs_filtered[[
            "title",
            "location_raw",
            "status",
            "first_seen_at_utc",
            "last_seen_at_utc",
            "apply_url",
        ]],
        use_container_width=True,
        hide_index=True,
    )

    st.download_button(
        "Download this company’s roles (CSV)",
        data=jobs_filtered.to_csv(index=False).encode("utf-8"),
        file_name="company_roles.csv",
        mime="text/csv",
    )
