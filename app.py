
import streamlit as st

from contextlib import closing

from database import (
    get_connection,
    get_columns,
    database_exists,
    get_record_count,
    search_records
)

from importer import import_zip


st.set_page_config(
    page_title="CSV Database Explorer",
    page_icon="🗄️",
    layout="wide"
)


# --------------------------------------------------
# HEADER
# --------------------------------------------------

st.title("🗄️ CSV Database Explorer")

st.caption(
    "Import, search and browse large CSV datasets "
    "using a local SQLite database."
)


# --------------------------------------------------
# IMPORT SECTION
# --------------------------------------------------

st.header("1. Import ZIP file")

st.write(
    "Select a local ZIP archive containing CSV files. "
    "The application will read the files directly "
    "without extracting the archive."
)

zip_path = st.text_input(
    "ZIP file path",
    placeholder=r"D:\Data\my_dataset.zip"
)

st.caption(
    "Enter the full path on the computer running this application."
)


if st.button(
    "Start Import",
    type="primary",
    use_container_width=True
):

    if not zip_path.strip():

        st.error("Please enter a ZIP file path.")

    else:

        progress_bar = st.progress(0)
        status = st.empty()
        row_status = st.empty()

        def update_progress(
            current,
            total,
            filename,
            rows,
            file_rows
        ):

            if filename == "Building search index...":
                percentage = 0.99

            else:
                percentage = min(
                    current / max(total, 1),
                    0.95
                )

            progress_bar.progress(percentage)

            status.info(
                f"Processing: {filename}"
            )

            row_status.write(
                f"Files processed: {current}/{total}  |  "
                f"Records imported: {rows:,}"
            )

        try:

            with st.spinner(
                "Import running. Please keep the application open."
            ):

                result = import_zip(
                    zip_path,
                    update_progress
                )

            progress_bar.progress(1.0)

            status.success(
                "Database import completed successfully!"
            )

            st.success(
                f"{result['rows']:,} records imported "
                f"from {result['files']} CSV files."
            )

            st.write(
                f"Number of columns: {result['columns']}"
            )

            st.write(
                f"Uncompressed data size: {result['size_gb']} GB"
            )

            st.session_state.page = 0
            st.rerun()

        except Exception as error:

            status.error("Import failed.")

            st.exception(error)


st.divider()


# --------------------------------------------------
# DATABASE SECTION
# --------------------------------------------------

st.header("2. Search and browse data")


if not database_exists():

    st.info(
        "No database available yet. "
        "Import a ZIP archive to get started."
    )

    st.stop()


with closing(get_connection()) as conn:

    columns = get_columns(conn)

    if not columns:

        st.warning("No imported columns found.")
        st.stop()

    total_records = get_record_count(conn)

    # --------------------------------------------------
    # DASHBOARD
    # --------------------------------------------------

    col1, col2, col3 = st.columns(3)

    col1.metric(
        "Total records",
        f"{total_records:,}"
    )

    col2.metric(
        "Total columns",
        len(columns)
    )

    col3.metric(
        "Rows per page",
        "50"
    )

    st.divider()

    # --------------------------------------------------
    # SEARCH
    # --------------------------------------------------

    search = st.text_input(
        "🔍 Search entire database",
        placeholder="Enter search keywords...",
        help=(
            "Search all columns across all imported records. "
            "Multiple words are combined using AND."
        )
    )

    if st.session_state.get("last_search") != search:

        st.session_state.page = 0
        st.session_state.last_search = search

    if "page" not in st.session_state:
        st.session_state.page = 0

    results_count = get_record_count(
        conn,
        search
    )

    page_size = 50

    total_pages = max(
        1,
        (results_count + page_size - 1) // page_size
    )

    page = min(
        st.session_state.page,
        total_pages - 1
    )

    st.session_state.page = page

    records = search_records(
        conn,
        columns,
        search,
        limit=page_size,
        offset=page * page_size
    )

    st.write(
        f"**Search results: {results_count:,}**"
    )

    if records:

        st.dataframe(
            [dict(record) for record in records],
            use_container_width=True,
            hide_index=True,
            height=600
        )

    else:

        st.info("No matching records found.")

    st.divider()

    # --------------------------------------------------
    # PAGINATION
    # --------------------------------------------------

    previous, page_info, next_page = st.columns(
        [1, 2, 1]
    )

    with previous:

        if st.button(
            "← Previous",
            disabled=(page == 0),
            use_container_width=True
        ):

            st.session_state.page -= 1
            st.rerun()

    with page_info:

        st.markdown(
            f"<div style='text-align:center; padding:8px'>"
            f"Page {page + 1} of {total_pages}"
            f"</div>",
            unsafe_allow_html=True
        )

    with next_page:

        if st.button(
            "Next →",
            disabled=(page >= total_pages - 1),
            use_container_width=True
        ):

            st.session_state.page += 1
            st.rerun()


st.divider()

st.caption(
    "CSV Database Explorer | Python + SQLite + Streamlit"
)
