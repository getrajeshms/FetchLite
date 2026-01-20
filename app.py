import streamlit as st
import requests
import pandas as pd
import datetime
import re
from requests.adapters import HTTPAdapter
from urllib3.util import Retry
from PIL import Image

# -------------------------------------------------
# Page configuration
# -------------------------------------------------
st.set_page_config(
    page_title="IPH | Systematic Review Literature Tool",
    layout="wide"
)

# -------------------------------------------------
# IPH Logo (Top Branding)
# -------------------------------------------------
iph_logo = Image.open("20thIPH Logo.png")
col1, col2, col3 = st.columns([1, 2, 1])
with col2:
    st.image(iph_logo, use_container_width=True)

# -------------------------------------------------
# Title & subtitle
# -------------------------------------------------
st.markdown("""
<style>
    .main-title {
        font-size: 32px;
        font-weight: 700;
        color: #0B3C5D;
        text-align: center;
    }
    .sub-title {
        font-size: 18px;
        color: #444;
        text-align: center;
    }
</style>
""", unsafe_allow_html=True)

st.markdown('<div class="main-title">Institute of Public Health (IPH)</div>', unsafe_allow_html=True)
st.markdown('<div class="sub-title">Systematic Review & Evidence Mapping Tool</div>', unsafe_allow_html=True)
st.markdown("---")

# -------------------------------------------------
# Sidebar inputs
# -------------------------------------------------
with st.sidebar:
    st.header("🔍 Search Settings")

    api_key = st.text_input(
        "Semantic Scholar API Key",
        type="password"
    )

    query = st.text_input(
        "Search Query",
        placeholder="e.g. self-harm prevention"
    )

    col1, col2 = st.columns(2)
    with col1:
        start_year = st.number_input("Start Year", value=2010)
    with col2:
        end_year = st.number_input("End Year", value=datetime.datetime.now().year)

    max_results = st.slider(
        "Maximum number of papers",
        min_value=50,
        max_value=1000,
        value=200,
        step=50
    )

    run_search = st.button("🚀 Fetch Literature")

# -------------------------------------------------
# HTTP session with safe retries
# -------------------------------------------------
def create_session():
    session = requests.Session()
    retries = Retry(
        total=3,
        backoff_factor=2,
        status_forcelist=[429, 500, 502, 503, 504],
        raise_on_status=False
    )
    session.mount("https://", HTTPAdapter(max_retries=retries))
    return session

# -------------------------------------------------
# Study design auto-tagging (rule-based)
# -------------------------------------------------
def infer_study_design(title, abstract):
    text = f"{title or ''} {abstract or ''}".lower()

    rules = [
        ("Systematic Review / Meta-analysis",
         r"systematic review|meta-analysis|meta analysis"),
        ("Randomized Controlled Trial (RCT)",
         r"randomized controlled trial|randomised controlled trial|\brct\b"),
        ("Protocol",
         r"study protocol|protocol for"),
        ("Qualitative Study",
         r"qualitative|focus group|in-depth interview|thematic analysis"),
        ("Observational Study",
         r"cohort|case-control|cross-sectional|longitudinal"),
        ("Intervention Study",
         r"intervention|program evaluation|trial of")
    ]

    for label, pattern in rules:
        if re.search(pattern, text):
            return label

    return "Other / Unclear"

# -------------------------------------------------
# Main logic
# -------------------------------------------------
if run_search:
    if not api_key or not query:
        st.error("Please provide both API key and search query.")
        st.stop()

    current_year = datetime.datetime.now().year
    end_year = min(end_year, current_year)
    query = query.strip()

    session = create_session()

    url = "https://api.semanticscholar.org/graph/v1/paper/search"

    fields = (
        "paperId,title,abstract,year,authors,"
        "venue,publicationTypes,fieldsOfStudy,"
        "citationCount,referenceCount,externalIds,url"
    )

    headers = {"x-api-key": api_key}

    batch_size = 50
    offset = 0
    collected = []
    seen_keys = set()

    progress = st.progress(0)
    status = st.empty()

    while offset < max_results:
        status.info(f"Fetching records {offset + 1} – {offset + batch_size}")

        params = {
            "query": query,
            "year": f"{start_year}-{end_year}",
            "limit": batch_size,
            "offset": offset,
            "fields": fields
        }

        response = session.get(url, headers=headers, params=params, timeout=30)

        if response.status_code != 200:
            st.warning("Semantic Scholar API temporarily unavailable. Partial results returned.")
            break

        data = response.json()
        papers = data.get("data", [])

        if not papers:
            break

        for p in papers:
            external_ids = p.get("externalIds") or {}
            doi = external_ids.get("DOI")
            unique_key = doi if doi else p.get("paperId")

            if not unique_key or unique_key in seen_keys:
                continue

            seen_keys.add(unique_key)

            authors_list = p.get("authors")
            authors = (
                ", ".join(a.get("name", "") for a in authors_list)
                if isinstance(authors_list, list)
                else ""
            )

            fos = p.get("fieldsOfStudy")
            fields_of_study = (
                ", ".join(fos) if isinstance(fos, list)
                else fos if isinstance(fos, str)
                else ""
            )

            pub_types = p.get("publicationTypes")
            publication_types = (
                ", ".join(pub_types) if isinstance(pub_types, list)
                else pub_types if isinstance(pub_types, str)
                else ""
            )

            title = p.get("title")
            abstract = p.get("abstract")

            study_design = infer_study_design(title, abstract)

            collected.append({
                "paperId": p.get("paperId"),
                "title": title,
                "year": p.get("year"),
                "authors": authors,
                "journal_or_venue": p.get("venue"),
                "publicationTypes": publication_types,
                "fieldsOfStudy": fields_of_study,
                "studyDesign_auto": study_design,
                "abstract": abstract,
                "citationCount": p.get("citationCount"),
                "referenceCount": p.get("referenceCount"),
                "DOI": doi,
                "PubMedID": external_ids.get("PubMed"),
                "url": p.get("url")
            })

        offset += batch_size
        progress.progress(min(offset / max_results, 1.0))

    progress.empty()
    status.empty()

    if not collected:
        st.warning("No records retrieved.")
        st.stop()

    df = pd.DataFrame(collected)
    df = df.sort_values(by=["year", "citationCount"], ascending=[False, False])

    st.success(f"Retrieved {len(df)} unique papers (deduplicated)")

    st.subheader("📄 Retrieved Literature (Screening View)")
    st.dataframe(df, use_container_width=True)

    csv = df.to_csv(index=False).encode("utf-8")

    st.download_button(
        "⬇️ Download CSV for Systematic Review",
        csv,
        file_name="IPH_SAMASTH_semantic_scholar_review.csv",
        mime="text/csv"
    )

# -------------------------------------------------
# Footer (IPH + SAMASTH)
# -------------------------------------------------
st.markdown(
    """
    <style>
    .iph-footer {
        margin-top: 50px;
        padding-top: 15px;
        border-top: 1px solid #e0e0e0;
        text-align: center;
        font-size: 13px;
        color: #555;
    }
    .iph-footer strong {
        color: #0B3C5D;
    }
    </style>

    <div class="iph-footer">
        © Institute of Public Health, Bengaluru. All rights reserved.<br>
        <strong>SAMASTH Project</strong> – Evidence Synthesis & Public Health Research Support<br>
        <em>For academic and public health research use only</em>
    </div>
    """,
    unsafe_allow_html=True
)
