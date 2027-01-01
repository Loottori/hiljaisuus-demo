"""
simulator.py - Tuottaa keksittyä dataa kuvitteellisesta keskusvarastosta.

Data on minuuttitasolla: jokainen rivi kertoo, mitä yhden minuutin aikana
tapahtui. Tässä tiedostossa syntyy vain NORMAALI liikenne. Viat lisätään
myöhemmin erikseen tiedostossa scenarios.py.
"""

import numpy as np
import pandas as pd

# --- Aikajakso ---------------------------------------------------------------
HISTORY_START = "2026-12-07"  # maanantai: 4 viikon historia alkaa
TEST_START = "2027-01-04"     # maanantai: testiviikko alkaa
TEST_END = "2027-01-11"       # testiviikko päättyy (tämä päivä ei ole mukana)

# Pyhäpäivät, jolloin liikennettä on hyvin vähän
HOLIDAYS = pd.to_datetime([
    "2026-12-24",  # jouluaatto
    "2026-12-25",  # joulupäivä
    "2026-12-26",  # tapaninpäivä
    "2027-01-01",  # uudenvuodenpäivä
    "2027-01-06",  # loppiainen (testiviikolla!)
])

# --- Liikenneprofiilit -------------------------------------------------------
# Kauppojen tilauksia tunnissa tavallisena arkipäivänä. Indeksi = tunti 0-23.
ORDERS_PER_HOUR = [2, 1, 1, 0.5, 0.5, 1, 5, 15, 25, 30, 30, 28,
                   25, 25, 28, 32, 38, 45, 50, 45, 30, 15, 8, 4]

# Toimittajien EDI-sanomia tunnissa arkipäivänä (lähinnä virka-aikaan).
EDI_PER_HOUR = [0, 0, 0, 0, 0, 0.5, 3, 10, 15, 15, 12, 10,
                8, 10, 12, 10, 6, 3, 1, 0.5, 0, 0, 0, 0]

# Viikonpäivän kerroin tilauksille. Indeksi 0 = maanantai ... 6 = sunnuntai.
DAY_FACTOR = [1.0, 1.0, 1.0, 1.0, 1.1, 0.6, 0.35]
HOLIDAY_FACTOR = 0.15      # pyhänä tilauksia vain murto-osa normaalista
EDI_WEEKEND_FACTOR = 0.1   # EDI-liikenne lähes loppuu viikonloppuna ja pyhinä


def simulate(seed=42):
    """Palauttaa kaksi taulukkoa: minuuttidatan ja eräajojen ajot."""
    rng = np.random.default_rng(seed)  # sama seed = sama data joka kerta

    # Yksi rivi jokaista minuuttia kohden
    minutes = pd.date_range(HISTORY_START, TEST_END, freq="min", inclusive="left")
    df = pd.DataFrame(index=minutes)
    df.index.name = "time"

    hour = df.index.hour.to_numpy()
    weekday = df.index.weekday.to_numpy()
    is_holiday = df.index.normalize().isin(HOLIDAYS)
    df["is_holiday"] = is_holiday

    # 1) Kauppojen tilaukset: odotettu määrä minuutissa -> satunnainen toteuma
    factor = np.array(DAY_FACTOR)[weekday]
    factor = np.where(is_holiday, HOLIDAY_FACTOR, factor)
    order_rate = np.array(ORDERS_PER_HOUR)[hour] / 60 * factor
    df["orders"] = rng.poisson(order_rate)

    # 2) EDI-sanomat ja heartbeat (1 = "olen hengissä" -viesti tuli tällä minuutilla)
    quiet_day = (weekday >= 5) | is_holiday
    edi_factor = np.where(quiet_day, EDI_WEEKEND_FACTOR, 1.0)
    edi_rate = np.array(EDI_PER_HOUR)[hour] / 60 * edi_factor
    df["edi_messages"] = rng.poisson(edi_rate)
    df["edi_heartbeat"] = 1
    
    # Tuotannonohjausjärjestelmän (WMS) heartbeat: myös se lähettää minuutin välein
    df["wms_heartbeat"] = 1

    # 3) Viestijonon vanhimman viestin ikä minuutteina (normaalisti 0-1)
    df["queue_age_min"] = rng.integers(0, 2, len(df))

    # 4) Synteettinen testitilaus kerran tunnissa (:30). 1 = meni perille.
    #    Muina minuutteina arvo puuttuu (NaN), koska testiä ei ajettu.
    df["synthetic_ok"] = np.where(df.index.minute == 30, 1.0, np.nan)

    # 5) Yön täydennysajo: alkaa klo 01:00 ja kestää 15-40 minuuttia
    days = pd.date_range(HISTORY_START, TEST_END, freq="D", inclusive="left")
    started = days + pd.Timedelta(hours=1)
    duration = pd.to_timedelta(rng.integers(15, 41, len(days)), unit="min")
    runs = pd.DataFrame({
        "job": "replenishment",
        "started": started,
        "finished": started + duration,
    })

    return df, runs


def longest_gap(event_counts):
    """Pisin aika kahden tapahtuman välillä."""
    event_times = event_counts.index[event_counts > 0]
    return event_times.to_series().diff().max()


# Tämä osa ajetaan vain, kun tiedosto käynnistetään suoraan:
#   python simulator.py
if __name__ == "__main__":
    df, runs = simulate()

    print(f"Minuuttirivejä: {len(df):,}")
    print(f"Tilauksia yhteensä: {df['orders'].sum():,}")
    print(f"EDI-sanomia yhteensä: {df['edi_messages'].sum():,}")
    print(f"Eräajoja: {len(runs)}")
    print()

    night = df[df.index.hour < 6]
    quiet_share = (night["orders"] == 0).mean()
    print(f"Yön minuuteista (klo 00-06) ilman tilauksia: {quiet_share:.0%}")
    print(f"Pisin tilaukseton jakso koko datassa: {longest_gap(df['orders'])}")
    print()

    print("Tilaukset tunneittain, tavallinen maanantai 14.12.2026:")
    monday = df.loc["2026-12-14", "orders"].resample("h").sum()
    print(monday.to_string())