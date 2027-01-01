"""
baseline.py - Oppii historiasta, mikä on normaalia.

Baseline (odotusarvo) kertoo, montako tapahtumaa minuutissa tulee
keskimäärin kullakin viikonpäivällä ja tunnilla. Pyhäpäiville opitaan
oma profiili, koska ne poikkeavat tavallisista päivistä.

Tärkeää: baseline opitaan VAIN historiasta (ennen testiviikkoa).
Valvoja ei siis "tiedä" testiviikon vioista mitään etukäteen.
"""

import numpy as np
import pandas as pd

from simulator import TEST_START


def build_baseline(df, column="orders"):
    """Laskee odotetun tapahtumamäärän minuutissa historiadatasta."""
    history = df[df.index < TEST_START]

    normal_days = history[~history["is_holiday"]]
    holidays = history[history["is_holiday"]]

    # Tavalliset päivät: keskiarvo jokaiselle (viikonpäivä, tunti) -parille.
    # Tuloksena taulukko, jossa rivit = viikonpäivä 0-6 ja sarakkeet = tunti 0-23.
    normal = (
        normal_days[column]
        .groupby([normal_days.index.weekday, normal_days.index.hour])
        .mean()
        .unstack()
    )

    # Pyhäpäivät: keskiarvo pelkän tunnin mukaan (pyhiä on liian vähän
    # viikonpäiväkohtaiseen jakoon).
    holiday = holidays[column].groupby(holidays.index.hour).mean()

    return {"normal": normal, "holiday": holiday}


def expected_rate(index, baseline, holidays):
    """Odotettu tapahtumamäärä minuutissa jokaiselle annetulle aikaleimalle."""
    weekday = index.weekday.to_numpy()
    hour = index.hour.to_numpy()
    is_holiday = index.normalize().isin(holidays)

    normal_rate = baseline["normal"].to_numpy()[weekday, hour]
    holiday_rate = baseline["holiday"].to_numpy()[hour]

    rate = np.where(is_holiday, holiday_rate, normal_rate)
    return pd.Series(rate, index=index, name="expected")


if __name__ == "__main__":
    from simulator import simulate, ORDERS_PER_HOUR, DAY_FACTOR

    df, runs = simulate()
    baseline = build_baseline(df, "orders")

    # Näytetään tunnissa (x 60), koska minuuttiluvut ovat hankalia lukea.
    per_hour = pd.DataFrame({
        "ma opittu": baseline["normal"].loc[0] * 60,
        "ma oikea": np.array(ORDERS_PER_HOUR) * DAY_FACTOR[0],
        "su opittu": baseline["normal"].loc[6] * 60,
        "pyhä opittu": baseline["holiday"] * 60,
    })
    per_hour.index.name = "tunti"
    print("Odotetut tilaukset tunnissa:")
    print(per_hour.round(1).to_string())