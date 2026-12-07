import streamlit as st
import pandas as pd
from nse_latest_data import eod_scan_market_open
from snapshot_cache import install as install_persistent_snapshot
import vcp_engine

install_persistent_snapshot(vcp_engine.rs_engine)
clear_market_data_cache = vcp_engine.rs_engine.clear_stock_data_cache

if "vcp_result" not in st.session_state:
    st.session_state.vcp_result = None
if "vcp_stats" not in st.session_state:
    st.session_state.vcp_stats = None
if "vcp_full_table" not in st.session_state:
    st.session_state.vcp_full_table = False
if "vcp_columns" not in st.session_state:
    st.session_state.vcp_columns = None

COLUMNS = [
    "Symbol", "Index", "Industry", "LTP", "RS Rating", "52W High", "From 52W High %",
    "52W Low", "From 52W Low %", "50DMA", "Price vs 50DMA %", "44SMA", "Price vs 44SMA %", "Today Low", "Today Low vs 44SMA %",
    "Today Open", "Bullish Candle OK", "Close Above 44&50 SMA OK", "150DMA", "200DMA",
    "TradingView",
    "GoCharting",
]

BOOL_COLUMNS = []


def column_config():
    return {
        "Symbol": st.column_config.TextColumn("SYMBOL"),
        "Index": st.column_config.TextColumn("INDEX"),
        "Industry": st.column_config.TextColumn("INDUSTRY"),
        "LTP": st.column_config.NumberColumn("LTP", format="₹%.2f"),
        "RS Rating": st.column_config.NumberColumn("RS", format="%d"),
        "52W High": st.column_config.NumberColumn("52W HIGH", format="₹%.2f"),
        "From 52W High %": st.column_config.NumberColumn("FROM 52W HIGH", format="%.1f%%"),
        "52W Low": st.column_config.NumberColumn("52W LOW", format="₹%.2f"),
        "From 52W Low %": st.column_config.NumberColumn("FROM 52W LOW", format="%.1f%%"),
        "50DMA": st.column_config.NumberColumn("50 DMA", format="₹%.2f"),
        "Price vs 50DMA %": st.column_config.NumberColumn("VS 50 DMA", format="%.1f%%"),
        "44SMA": st.column_config.NumberColumn("44 SMA", format="₹%.2f"),
        "Price vs 44SMA %": st.column_config.NumberColumn("VS 44 SMA", format="%.1f%%"),
        "Today Low": st.column_config.NumberColumn("TODAY LOW", format="₹%.2f"),
        "Today Low vs 44SMA %": st.column_config.NumberColumn("LOW VS 44 SMA", format="%.2f%%"),
        "Today Open": st.column_config.NumberColumn("TODAY OPEN", format="₹%.2f"),
        "150DMA": st.column_config.NumberColumn("150 DMA", format="₹%.2f"),
        "200DMA": st.column_config.NumberColumn("200 DMA", format="₹%.2f"),
        "TradingView": st.column_config.LinkColumn("TV", display_text="Open ↗", width="small"),
        "GoCharting": st.column_config.LinkColumn("GO", display_text="Open ↗", width="small"),
    }


def prepare_table(data):
    table = data.copy()
    for col in BOOL_COLUMNS:
        if col in table.columns:
            table[col] = table[col].map({True: "YES", False: "NO"}).fillna("—")
    return table


def style_vcp_table(data):
    def color_52w_high(value):
        if pd.isna(value):
            return ""
        if float(value) > 0:
            return "color: #35d07f; font-weight: 600;"
        if float(value) < 0:
            return "color: #ff6673; font-weight: 600;"
        return ""

    if "From 52W High %" not in data.columns:
        return data.style
    return data.style.map(
        color_52w_high,
        subset=["From 52W High %"],
    )


def reset_vcp_result_filters():
    st.session_state.vcp_result_search = ""
    st.session_state.vcp_result_index_filter = []
    st.session_state.vcp_result_industry_filter = []


def apply_vcp_result_filters(data):
    search = st.session_state.get("vcp_result_search", "")
    selected_indexes = st.session_state.get("vcp_result_index_filter", [])
    selected_industries = st.session_state.get("vcp_result_industry_filter", [])

    view = data.copy()
    if search:
        q = search.strip()
        view = view[
            view["Symbol"].str.contains(q, case=False, na=False)
            | view["Index"].str.contains(q, case=False, na=False)
            | view["Industry"].str.contains(q, case=False, na=False)
        ]
    if selected_indexes:
        import re
        index_pattern = "|".join(re.escape(value) for value in selected_indexes)
        view = view[view["Index"].str.contains(index_pattern, case=False, na=False)]
    if selected_industries:
        view = view[view["Industry"].isin(selected_industries)]
    return view


def vcp_result_filter_controls(data):
    filter_search_col, filter_index_col, filter_industry_col, filter_reset_col = st.columns([2.8, 1.45, 1.45, 0.75], gap="small")
    with filter_search_col:
        st.text_input(
            "Search VCP results",
            placeholder="Search symbol, index or industry…",
            label_visibility="collapsed",
            key="vcp_result_search",
        )
    index_options = sorted({value.strip() for value in data["Index"].dropna().astype(str) if value.strip()})
    industry_options = sorted({value.strip() for value in data["Industry"].dropna().astype(str) if value.strip()})
    with filter_index_col:
        st.multiselect(
            "Index",
            index_options,
            placeholder="All indexes",
            label_visibility="collapsed",
            key="vcp_result_index_filter",
        )
    with filter_industry_col:
        st.multiselect(
            "Industry",
            industry_options,
            placeholder="All industries",
            label_visibility="collapsed",
            key="vcp_result_industry_filter",
        )
    with filter_reset_col:
        st.button(
            "Reset",
            use_container_width=True,
            key="vcp_result_filter_reset",
            help="Clear search, Index and Industry filters",
            on_click=reset_vcp_result_filters,
        )
    return apply_vcp_result_filters(data)


def visible_vcp_columns():
    saved = st.session_state.get("vcp_columns")
    if saved and isinstance(saved, (list, tuple)):
        valid = [col for col in saved if isinstance(col, str) and col in COLUMNS]
        if valid:
            if "RS Rating" in COLUMNS and "RS Rating" not in valid:
                if "LTP" in valid:
                    valid.insert(valid.index("LTP") + 1, "RS Rating")
                else:
                    valid.append("RS Rating")
            # Migration: GoCharting was added after older saved column selections.
            if "GoCharting" in COLUMNS and "GoCharting" not in valid:
                if "TradingView" in valid:
                    valid.insert(valid.index("TradingView") + 1, "GoCharting")
                else:
                    valid.append("GoCharting")
            return valid
        return COLUMNS.copy()
    return COLUMNS.copy()


@st.dialog("Reset Market Data")
def reset_market_data_dialog():
    st.warning("Downloaded market data will be cleared and must be downloaded again.")
    st.write("Are you sure you want to reset the VCP market-data cache?")
    c1, c2 = st.columns(2)
    with c1:
        if st.button("Confirm reset", type="primary", use_container_width=True, key="confirm_vcp_reset"):
            clear_market_data_cache()
            st.session_state.vcp_result = None
            st.session_state.vcp_stats = None
            st.session_state.vcp_full_table = False
            st.session_state.vcp_columns = None
            st.rerun()
    with c2:
        if st.button("Cancel", use_container_width=True, key="cancel_vcp_reset"):
            st.rerun()


@st.dialog("VCP Table Columns")
def vcp_column_selector(all_columns, saved_columns):
    st.caption("Select the columns you want to display in the VCP results table.")
    for col in all_columns:
        st.checkbox(col, value=(col in saved_columns), key=f"vcp_col_select_{col}")
    st.divider()
    if st.button("Apply", type="primary", use_container_width=True, key="apply_vcp_columns"):
        st.session_state.vcp_columns = [
            col for col in all_columns if st.session_state.get(f"vcp_col_select_{col}", False)
        ] or ["Symbol"]
        st.rerun()


st.markdown('<div class="page-brand"><span>PIPS</span>GOX</div>', unsafe_allow_html=True)
st.markdown('<div class="page-head"><div class="page-title">VCP Type Scan</div><div class="page-sub">Trend · 52W position · 50DMA position · 44SMA position</div></div>', unsafe_allow_html=True)

if st.session_state.vcp_full_table:
    df = st.session_state.vcp_result
    if df is None or df.empty:
        st.info("Run a VCP scan first to open the full table.")
    else:
        filtered_df = vcp_result_filter_controls(df)
        full = prepare_table(filtered_df[[c for c in visible_vcp_columns() if c in filtered_df.columns]])
        full.insert(0, "S.No", range(1, len(full) + 1))
        st.markdown(f'<div class="section-title">VCP Results · {len(filtered_df):,}</div>', unsafe_allow_html=True)
        _, close = st.columns([20, 1], gap="small")
        with close:
            if st.button("", icon=":material/fullscreen_exit:", type="tertiary", width=30, key="vcp_minimize", help="Return to scanner"):
                st.session_state.vcp_full_table = False
                st.rerun()
        st.dataframe(
            style_vcp_table(full),
            use_container_width=True,
            hide_index=True,
            height=min(900, 95 + max(len(full), 1) * 36),
            column_config=column_config(),
        )
    st.stop()

main, side = st.columns([4.7, 1.35], gap="large")
with side:
    with st.container(border=True):
        st.markdown('<div class="right-title">Scanner status</div>', unsafe_allow_html=True)
        progress_slot = st.empty()
        status_slot = st.empty()

with main:
    with st.container(border=True):
        st.markdown('<div class="section-title" style="margin-top:.05rem">VCP settings</div>', unsafe_allow_html=True)

        # Compact primary VCP controls; optional candle/MA confirmation filters are below.
        trend_col, dma_col, sma44_col, low44_col, high_col, low_col = st.columns(6, gap="small")

        with trend_col:
            trend_filter = st.checkbox("Trend", True, key="vcp_trend")

        with dma_col:
            dma_position_filter = st.checkbox("50DMA", True, key="vcp_dma_position")
            dma_position_pct = st.slider(
                "50DMA ± %",
                0.0,
                30.0,
                15.0,
                step=1.0,
                key="vcp_dma_pct",
            )

        with sma44_col:
            sma44_position_filter = st.checkbox("44SMA", True, key="vcp_sma44_position")
            sma44_position_pct = st.slider(
                "44SMA above ≤ %",
                0.0,
                30.0,
                30.0,
                step=1.0,
                key="vcp_sma44_pct",
            )

        with low44_col:
            low_44sma_filter = st.checkbox(
                "Low near 44SMA",
                True,
                key="vcp_low_44sma",
                help="Today Low must stay within the selected percentage range of the 44 SMA.",
            )
            low_44sma_range = st.slider(
                "44SMA Low range %",
                -2.0,
                2.0,
                (-0.2, 0.2),
                step=0.1,
                key="vcp_low_44sma_range",
            )
            low_44sma_min_pct, low_44sma_max_pct = low_44sma_range

        with high_col:
            use_52w_high = st.checkbox("52W High", True, key="vcp_52w_high_enabled")
            near_high = st.slider(
                "High within %",
                0.0,
                10.0,
                5.0,
                step=0.5,
                key="vcp_near_high",
            )

        with low_col:
            use_52w_low = st.checkbox("52W Low", False, key="vcp_52w_low_enabled")
            prior_low_pct = st.slider(
                "Min advance %",
                30.0,
                300.0,
                70.0,
                step=5.0,
                key="vcp_52w_low_pct",
            )

        use_min_rs = st.checkbox(
            "Minimum RS",
            value=False,
            key="vcp_use_min_rs",
            help="Use the same weighted relative strength rating as Stock RS + Technical.",
        )
        min_rs, max_rs = st.slider(
            "RS range",
            0,
            100,
            (80, 100),
            step=1,
            key="vcp_rs_range",
            disabled=not use_min_rs,
        )

        st.markdown('<div style="height:.15rem"></div>', unsafe_allow_html=True)
        candle_col, close_ma_col = st.columns(2, gap="small")
        with candle_col:
            bullish_candle_filter = st.checkbox(
                "Close > Open", True, key="vcp_bullish_candle",
                help="Require today's close to be strictly greater than today's open."
            )
        with close_ma_col:
            close_above_44_50_sma_filter = st.checkbox(
                "Close > 44 & 50 SMA", True, key="vcp_close_above_44_50_sma",
                help="Require today's close to be strictly above both the 44 SMA and 50 DMA."
            )

        st.markdown('<div style="height:.15rem"></div>', unsafe_allow_html=True)
        i, j, reset = st.columns([1.45, 1.45, 1.55], gap="small")
        with i:
            live = st.button("▶ Live Market Scan", type="primary", use_container_width=True, key="vcp_live")
        with j:
            eod = st.button("▶ After Market Scan", use_container_width=True, key="vcp_eod")
        with reset:
            if st.button("↻ Reset Market Data", use_container_width=True, key="vcp_reset"):
                reset_market_data_dialog()
        status = st.empty()

if live or eod:
    mode = "intraday" if live else "eod"
    if mode == "eod":
        try:
            if eod_scan_market_open():
                status.error("After Market Scan is unavailable while the NSE Capital Market session is running.")
                st.stop()
        except Exception as exc:
            status.error(f"Unable to verify NSE Capital Market session status. ({exc})")
            st.stop()
    progress_slot.progress(0, text="Starting VCP scan…")
    try:
        def update(done, total, label):
            progress_slot.progress(int(done / total * 100) if total else 0, text=f"{label} · {done:,}/{total:,}")

        with st.spinner("Running VCP scan…"):
            result, stats = vcp_engine.run_scan(
                trend_filter=trend_filter,
                use_52w_high=use_52w_high,
                near_high_pct=near_high,
                use_52w_low=use_52w_low,
                prior_low_pct=prior_low_pct,
                dma_position_filter=dma_position_filter,
                dma_position_pct=dma_position_pct,
                sma44_position_filter=sma44_position_filter,
                sma44_position_pct=sma44_position_pct,
                low_44sma_filter=low_44sma_filter,
                low_44sma_min_pct=low_44sma_min_pct,
                low_44sma_max_pct=low_44sma_max_pct,
                bullish_candle_filter=bullish_candle_filter,
                close_above_44_50_sma_filter=close_above_44_50_sma_filter,
                use_min_rs=use_min_rs,
                min_rs=min_rs,
                max_rs=max_rs,
                batch_size=vcp_engine.DEFAULT_BATCH_SIZE,
                snapshot_mode=mode,
                progress_callback=update,
            )
        st.session_state.vcp_result = result
        st.session_state.vcp_stats = stats
        progress_slot.empty()
        status.success(f"VCP scan complete · {len(result):,} matches")
    except Exception as exc:
        progress_slot.empty()
        status.error(f"VCP scan failed: {exc}")

with main:
    df = st.session_state.vcp_result
    stats = st.session_state.vcp_stats
    if stats:
        status_slot.markdown(
            f"<div class='rstat'><div class='rstat-label'>Matches</div><div class='rstat-value'>{stats.get('matches',0):,}</div></div>"
            f"<div class='rstat'><div class='rstat-label'>Universe</div><div class='rstat-value'>{stats.get('universe',0):,}</div></div>"
            f"<div class='rstat'><div class='rstat-label'>Usable</div><div class='rstat-value'>{stats.get('usable',0):,}</div></div>"
            f"<div class='rstat'><div class='rstat-label'>Coverage</div><div class='rstat-value'>{stats.get('coverage',0):.1f}%</div></div>"
            f"<div class='rstat'><div class='rstat-label'>Data</div><div class='rstat-value'>{stats.get('data_date','—')}</div></div>"
            f"<div class='rstat'><div class='rstat-label'>Snapshot</div><div class='rstat-value'>{str(stats.get('snapshot_mode','—')).upper()}</div></div>",
            unsafe_allow_html=True,
        )
    if df is not None:
        st.markdown(f'<div class="section-title">VCP Results · {len(df):,}</div>', unsafe_allow_html=True)
        if df.empty:
            st.info("No stocks matched the current VCP settings.")
        else:
            view_df = vcp_result_filter_controls(df)
            selected_columns = visible_vcp_columns()
            spacer, tool1, tool2, tool3 = st.columns([18, 0.45, 0.45, 0.45], gap="small")
            with tool1:
                if st.button("", icon=":material/view_column:", type="tertiary", width=30, key="vcp_columns_button", help="Select columns"):
                    vcp_column_selector(COLUMNS, selected_columns)
            with tool2:
                csv_data = df[[c for c in selected_columns if c in df.columns]].to_csv(index=False).encode("utf-8")
                st.download_button("", data=csv_data, file_name="vcp_results.csv", mime="text/csv", icon=":material/download:", type="tertiary", width=30, key="vcp_download", help="Download CSV")
            with tool3:
                if st.button("", icon=":material/fullscreen:", type="tertiary", width=30, key="vcp_full", help="Full screen view"):
                    st.session_state.vcp_full_table = True
                    st.rerun()
            view = prepare_table(view_df[[c for c in selected_columns if c in view_df.columns]])
            st.dataframe(
                style_vcp_table(view.head(50)),
                use_container_width=True,
                hide_index=True,
                height=min(650, 95 + min(len(view), 15) * 36),
                column_config=column_config(),
            )
            if len(df) > 50:
                st.caption(f"Showing top 50 of {len(df):,} matches. Use Full screen view for the complete table.")
