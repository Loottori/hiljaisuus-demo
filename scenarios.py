"""
scenarios.py - Lisää testiviikolle tarkoitukselliset viat.

Jokainen skenaario on "tapahtumakuvaus": mitä tapahtui ja milloin.
Funktio apply_scenarios() muokkaa simulaattorin tuottamaa dataa niin,
että viat näkyvät siinä samalla tavalla kuin ne näkyisivät oikeassa
järjestelmässä.
"""

import pandas as pd

# Kaikki testiviikon tilanteet. is_fault=False tarkoittaa, että kyseessä on
# normaali tilanne, josta valvojan EI pitäisi hälyttää.
SCENARIOS = [
    {
        "id": "A",
        "name": "Pyhäpäivän hiljaisuus",
        "description": "Loppiainen: liikennettä on vähän, mutta kaikki toimii.",
        "start": "2027-01-06 00:00",
        "end": "2027-01-07 00:00",
        "is_fault": False,
    },
    {
        "id": "B",
        "name": "EDI-integraatio pysähtyy",
        "description": "Sunnuntaiyönä EDI-palvelu kaatuu: sanomat ja heartbeat lakkaavat.",
        "start": "2027-01-10 02:00",
        "end": "2027-01-10 08:00",
        "is_fault": True,
    },
    {
        "id": "C",
        "name": "Täydennysajo ei käynnisty",
        "description": "Torstaiyön eräajo jää ajamatta, eikä onnistumisilmoitusta tule.",
        "start": "2027-01-07 01:00",
        "end": "2027-01-07 08:00",
        "is_fault": True,
    },
    {
        "id": "D",
        "name": "Elossa mutta jumissa",
        "description": "Perjantai-iltana jonon käsittelijä jumittuu: heartbeat kulkee, mutta tilaukset jäävät jonoon.",
        "start": "2027-01-08 21:00",
        "end": "2027-01-09 05:00",
        "is_fault": True,
    },
    {
        "id": "E",
        "name": "Tuotannonohjaus kaatuu yöllä",
        "description": "Tiistaiyönä tuotannonohjausjärjestelmä kaatuu kokonaan: heartbeat "
                       "lakkaa eikä tilauksia käsitellä. Vika pitää korjata ennen aamun kiirettä.",
        "start": "2027-01-05 02:40",
        "end": "2027-01-05 06:30",
        "is_fault": True,
    },
]

# Aamun keräily alkaa kiihtyä tähän aikaan. Skenaariossa E tarkastellaan,
# kuinka paljon aikaa korjaamiseen jää ennen tätä.
MORNING_RUSH_HOUR = 7


def scenario_table():
    """Skenaariot taulukkona, aikaleimat oikeassa muodossa."""
    table = pd.DataFrame(SCENARIOS)
    table["start"] = pd.to_datetime(table["start"])
    table["end"] = pd.to_datetime(table["end"])
    return table


def stuck_processing(df, start, end):
    """Tilausten käsittely pysähtyy aikavälillä start-end.

    Tilauksia saapuu jonoon normaalisti, mutta niitä ei käsitellä. Siksi
    käsiteltyjä tilauksia on 0, jonon vanhin viesti vanhenee minuutti
    minuutilta ja synteettinen testitilaus epäonnistuu. Kun vika korjataan,
    jonoon kertyneet tilaukset käsitellään kerralla.
    """
    window = (df.index >= start) & (df.index < end)
    stuck_orders = df.loc[window, "orders"].sum()
    df.loc[window, "orders"] = 0

    minutes_stuck = (df.index[window] - start).total_seconds() / 60
    df.loc[window, "queue_age_min"] = minutes_stuck.astype(int)

    df.loc[window & df["synthetic_ok"].notna(), "synthetic_ok"] = 0.0
    df.loc[end, "orders"] += stuck_orders
    return window


def apply_scenarios(df, runs):
    """Palauttaa datasta kopiot, joihin viat B, C, D ja E on lisätty."""
    df = df.copy()      # kopio: alkuperäinen data säilyy ennallaan
    runs = runs.copy()
    sc = scenario_table().set_index("id")

    # --- B: EDI pysähtyy --------------------------------------------------
    # Palvelu on kokonaan alhaalla: ei sanomia eikä hengissä-viestejä.
    b = sc.loc["B"]
    window = (df.index >= b["start"]) & (df.index < b["end"])
    df.loc[window, "edi_messages"] = 0
    df.loc[window, "edi_heartbeat"] = 0

    # --- C: Täydennysajo ei käynnisty ------------------------------------
    # Poistetaan kyseisen yön ajo, aivan kuin sitä ei olisi koskaan ajettu.
    c = sc.loc["C"]
    runs = runs[runs["started"] != c["start"]].reset_index(drop=True)

    # --- D: Jono jumissa --------------------------------------------------
    # Käsittely pysähtyy, mutta heartbeat kulkee koko ajan (palvelu on "elossa").
    d = sc.loc["D"]
    stuck_processing(df, d["start"], d["end"])

    # --- E: Tuotannonohjaus kaatuu ----------------------------------------
    # Käsittely pysähtyy JA järjestelmän oma heartbeat lakkaa.
    e = sc.loc["E"]
    window = stuck_processing(df, e["start"], e["end"])
    df.loc[window, "wms_heartbeat"] = 0

    return df, runs


if __name__ == "__main__":
    from simulator import simulate

    normal_df, normal_runs = simulate()
    df, runs = apply_scenarios(normal_df, normal_runs)

    print(scenario_table()[["id", "name", "start", "end", "is_fault"]].to_string(index=False))
    print()

    # Tarkistetaan, että jokainen vika näkyy datassa
    b = df.loc["2027-01-10 02:00":"2027-01-10 07:59"]
    print(f"B: heartbeatteja vian aikana: {b['edi_heartbeat'].sum()} (normaalisti {len(b)})")

    print(f"C: eräajoja ennen {len(normal_runs)}, jälkeen {len(runs)}")
    print(f"   puuttuva ajo: {set(normal_runs['started']) - set(runs['started'])}")

    d = df.loc["2027-01-08 21:00":"2027-01-09 04:59"]
    print(f"D: käsiteltyjä tilauksia vian aikana: {d['orders'].sum()}")
    print(f"   heartbeatteja vian aikana: {d['edi_heartbeat'].sum()} / {len(d)}")
    print(f"   jonon vanhin viesti pahimmillaan: {d['queue_age_min'].max()} min")
    print(f"   epäonnistuneita testitilauksia: {(d['synthetic_ok'] == 0).sum()}")
    print(f"   jonosta purkautui klo 05:00: {df.loc['2027-01-09 05:00', 'orders']} tilausta")

    e = df.loc["2027-01-05 02:40":"2027-01-05 06:29"]
    print(f"E: WMS-heartbeatteja vian aikana: {e['wms_heartbeat'].sum()} / {len(e)}")
    print(f"   jonon vanhin viesti pahimmillaan: {e['queue_age_min'].max()} min")
    print(f"   epäonnistuneita testitilauksia: {(e['synthetic_ok'] == 0).sum()}")