"""
app.py - Streamlit-näkymä hiljaisuuden valvonnan demolle.

Käynnistys terminaalissa:
    streamlit run app.py
"""

import pandas as pd
import plotly.graph_objects as go
import streamlit as st
from plotly.subplots import make_subplots

from baseline import build_baseline, expected_rate
from monitors import (HEARTBEAT_LIMIT_MIN, QUEUE_AGE_LIMIT_MIN, evaluate,
                      minutes_since_last, run_monitors)
from scenarios import MORNING_RUSH_HOUR, apply_scenarios, scenario_table
from simulator import HOLIDAYS, TEST_END, TEST_START, simulate

# Värit: yksi sarjaväri datalle, harmaa odotusarvolle ja naiiville,
# punainen vain hälytyksille ja vioille.
BLUE = "#257de0"
ORANGE = "#f47230"  # toinen sarjaväri: tuotannonohjauksen heartbeat
GRAY = "#8a8a8a"
RED = "#ec4647"

st.set_page_config(page_title="Hiljaisuuden valvonta – demo", layout="wide")


# --- Data ---------------------------------------------------------------------
@st.cache_data  # lasketaan vain kerran, ei joka klikkauksella
def load_data():
    df, runs = apply_scenarios(*simulate())
    alerts = run_monitors(df, runs)
    df["expected"] = expected_rate(df.index, build_baseline(df), HOLIDAYS)
    df["edi_silence"] = minutes_since_last(df["edi_heartbeat"])
    df["wms_silence"] = minutes_since_last(df["wms_heartbeat"])
    return df, runs, alerts


df, runs, alerts = load_data()
scenarios = scenario_table()


# --- Otsikko ja tuloskortti -----------------------------------------------------
st.title("Hiljaisuuden valvonta")
st.write(
    "Miten logistiikan tuotantojärjestelmien viat havaitaan silloinkin, kun on "
    "normaalistikin hiljaista: öisin, viikonloppuisin ja pyhinä? Demo vertaa "
    "**naiivia valvojaa** (ei tilauksia 30 minuuttiin → hälytys) **älykkääseen "
    "valvojaan**, joka tietää, mikä on normaalia kullekin hetkelle. "
    "Data on simuloitua."
)

score = evaluate(alerts)
col1, col2, col3, col4 = st.columns(4)
col1.metric("Naiivi: havaitut viat", score.loc["naiivi", "havaitut viat"])
col2.metric("Naiivi: väärät hälytykset", score.loc["naiivi", "väärät hälytykset"])
col3.metric("Älykäs: havaitut viat", score.loc["älykäs", "havaitut viat"])
col4.metric("Älykäs: väärät hälytykset", score.loc["älykäs", "väärät hälytykset"])

with st.expander("Tuloskortti: havaitsemisviiveet vioittain"):
    st.dataframe(score, width="stretch")
    st.caption("Viive lasketaan vian alkamisesta ensimmäiseen vikaan liittyvään hälytykseen.")


# --- Valinnat sivupalkissa ----------------------------------------------------
st.sidebar.header("Valitse tarkasteltava tilanne")
options = ["Koko testiviikko"] + [f"{r.id} – {r.name}" for r in scenarios.itertuples()]
choice = st.sidebar.selectbox("Skenaario", options)

if choice == "Koko testiviikko":
    view_start, view_end = pd.Timestamp(TEST_START), pd.Timestamp(TEST_END)
    bin_size = "1h"
    st.sidebar.info("Testiviikko 4.–10.1.2027. Valitse skenaario nähdäksesi sen tarkemmin.")
else:
    sc = scenarios[scenarios["id"] == choice[0]].iloc[0]
    view_start = sc["start"] - pd.Timedelta(hours=3)
    view_end = sc["end"] + pd.Timedelta(hours=3)
    bin_size = "10min"
    label = "Vika" if sc["is_fault"] else "Ei vikaa (kontrolli)"
    st.sidebar.markdown(f"**{label}**  \n{sc['description']}")
    st.sidebar.caption(f"{sc['start']:%a %d.%m. %H:%M} – {sc['end']:%a %d.%m. %H:%M}")

st.sidebar.divider()
st.sidebar.markdown(
    "**Älykkään valvojan säännöt**\n"
    "1. Poikkeuksellinen hiljaisuus (opittu odotusarvo)\n"
    "2. Eräajon määräaika klo 02:00\n"
    f"3. Heartbeat puuttuu yli {HEARTBEAT_LIMIT_MIN} min\n"
    f"4. Jonon vanhin viesti yli {QUEUE_AGE_LIMIT_MIN} min\n"
    "5. Synteettinen testitilaus kerran tunnissa"
)


# --- Kuvaaja ------------------------------------------------------------------
view = df.loc[view_start:view_end - pd.Timedelta(minutes=1)]
binned = pd.DataFrame({
    "orders": view["orders"].resample(bin_size).sum(),
    "expected": view["expected"].resample(bin_size).sum(),
    "queue_age": view["queue_age_min"].resample(bin_size).max(),
    "edi_silence": view["edi_silence"].resample(bin_size).max(),
    "wms_silence": view["wms_silence"].resample(bin_size).max(),
})
view_alerts = alerts[(alerts["time"] >= view_start) & (alerts["time"] < view_end)]

fig = make_subplots(
    rows=3, cols=1, shared_xaxes=True, vertical_spacing=0.08,
    row_heights=[0.56, 0.22, 0.22],
    subplot_titles=[
        f"Käsitellyt tilaukset / {bin_size}: toteutunut ja odotettu",
        "Jonon vanhimman viestin ikä (min)",
        "Minuutteja edellisestä heartbeatista",
    ],
)

# Rivi 1: tilaukset ja odotusarvo
fig.add_trace(go.Bar(x=binned.index, y=binned["orders"], name="Toteutunut",
                     marker_color=BLUE), row=1, col=1)
fig.add_trace(go.Scatter(x=binned.index, y=binned["expected"], name="Odotettu",
                         line=dict(color=GRAY, width=2, dash="dash")), row=1, col=1)

# Hälytykset merkkeinä kuvaajan yläosassa: naiivi alempana, älykäs ylempänä
top = max(binned["orders"].max(), binned["expected"].max(), 1)
for monitor, symbol, color, level in [("naiivi", "x", GRAY, 1.12), ("älykäs", "diamond", RED, 1.25)]:
    a = view_alerts[view_alerts["monitor"] == monitor]
    fig.add_trace(go.Scatter(
        x=a["time"], y=[top * level] * len(a), mode="markers",
        name=f"Hälytys: {monitor}",
        marker=dict(symbol=symbol, size=11, color=color),
        text=a["rule"] + ": " + a["message"],
        hovertemplate="%{x|%a %H:%M}<br>%{text}<extra></extra>",
    ), row=1, col=1)

# Rivit 2 ja 3: tekniset signaalit ja niiden hälytysrajat
fig.add_trace(go.Scatter(x=binned.index, y=binned["queue_age"], name="Jonon ikä",
                         line=dict(color=BLUE, width=2), showlegend=False), row=2, col=1)
fig.add_hline(y=QUEUE_AGE_LIMIT_MIN, line=dict(color=RED, width=1, dash="dot"), row=2, col=1)
fig.add_trace(go.Scatter(x=binned.index, y=binned["edi_silence"], name="Heartbeat: EDI",
                         line=dict(color=BLUE, width=2)), row=3, col=1)
fig.add_trace(go.Scatter(x=binned.index, y=binned["wms_silence"], name="Heartbeat: tuotannonohjaus",
                         line=dict(color=ORANGE, width=2)), row=3, col=1)
fig.add_hline(y=HEARTBEAT_LIMIT_MIN, line=dict(color=RED, width=1, dash="dot"), row=3, col=1)

# Skenaarioiden aikaikkunat varjostettuina
for r in scenarios.itertuples():
    if r.end > view_start and r.start < view_end:
        fig.add_vrect(x0=max(r.start, view_start), x1=min(r.end, view_end),
                      fillcolor=RED if r.is_fault else GRAY, opacity=0.08, line_width=0,
                      annotation_text=r.id, annotation_position="top left")

fig.update_layout(height=720, hovermode="x unified", bargap=0.15,
                  legend=dict(orientation="h", yanchor="bottom", y=1.04, x=0),
                  margin=dict(t=90, b=20))
st.plotly_chart(fig, width="stretch")
st.caption(
    "Varjostus = skenaarion aikaikkuna (punainen = vika, harmaa = normaali tilanne). "
    "Pisteviiva = älykkään valvojan hälytysraja. Vie hiiri kuvaajan päälle nähdäksesi arvot."
)

# Skenaario E: kuinka paljon aikaa korjaamiseen jäi ennen aamun kiirettä
if choice.startswith("E"):
    rush = sc["start"].normalize() + pd.Timedelta(hours=MORNING_RUSH_HOUR)
    for monitor in ["naiivi", "älykäs"]:
        hits = view_alerts[(view_alerts["monitor"] == monitor) & view_alerts["hit"]]
        if hits.empty:
            st.error(f"**{monitor.capitalize()} valvoja:** ei havainnut vikaa. "
                     f"Vika huomattaisiin vasta, kun aamun keräily alkaa klo {rush:%H:%M}.")
        else:
            first = hits["time"].min()
            margin = rush - first
            hours, minutes = divmod(int(margin.total_seconds() // 60), 60)
            st.success(f"**{monitor.capitalize()} valvoja:** hälytti klo {first:%H:%M}. "
                       f"Korjaamiseen jäi {hours} h {minutes} min ennen aamun kiirettä (klo {rush:%H:%M}).")

# Eräajot näytetään, jos valittu ikkuna osuu yön ajoaikaan
view_runs = runs[(runs["started"] >= view_start) & (runs["started"] < view_end)]
if choice.startswith("C"):
    if view_runs.empty:
        st.warning("Tässä ikkunassa täydennysajoa ei ajettu lainkaan.")
    else:
        st.dataframe(view_runs, hide_index=True)


# --- Hälytyslistat rinnakkain ----------------------------------------------------
st.subheader("Hälytykset valitulla aikavälillä")
left, right = st.columns(2)
for column, monitor in [(left, "naiivi"), (right, "älykäs")]:
    a = view_alerts[view_alerts["monitor"] == monitor].copy()
    column.markdown(f"**{monitor.capitalize()} valvoja** ({len(a)} kpl)")
    if a.empty:
        column.write("Ei hälytyksiä.")
        continue
    a["aika"] = a["time"].dt.strftime("%a %d.%m. %H:%M")
    a["tulos"] = a["hit"].map({True: "✅ oikea hälytys", False: "❌ väärä hälytys"})
    column.dataframe(a[["aika", "rule", "message", "tulos"]]
                     .rename(columns={"rule": "sääntö", "message": "viesti"}),
                     hide_index=True, width="stretch")