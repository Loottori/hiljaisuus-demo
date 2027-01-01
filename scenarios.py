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
]


def scenario_table():
    """Skenaariot taulukkona, aikaleimat oikeassa muodossa."""
    table = pd.DataFrame(SCENARIOS)
    table["start"] = pd.to_datetime(table["start"])
    table["end"] = pd.to_datetime(table["end"])
    return table


def apply_scenarios(df, runs):
    """Palauttaa datasta kopiot, joihin viat B, C ja D on lisätty."""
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
    # Tilauksia saapuu jonoon normaalisti, mutta niitä ei käsitellä.
    # Siksi käsiteltyjä tilauksia on 0 ja jonon vanhin viesti vanhenee
    # minuutti minuutilta. Heartbeat kulkee koko ajan (palvelu on "elossa").
    d = sc.loc["D"]
    window = (df.index >= d["start"]) & (df.index < d["end"])
    stuck_orders = df.loc[window, "orders"].sum()
    df.loc[window, "orders"] = 0

    minutes_stuck = (df.index[window] - d["start"]).total_seconds() / 60
    df.loc[window, "queue_age_min"] = minutes_stuck.astype(int)

    # Synteettinen testitilaus ei mene perille (0 = epäonnistui)
    df.loc[window & df["synthetic_ok"].notna(), "synthetic_ok"] = 0.0

    # Kun jumi korjataan, jonoon kertyneet tilaukset käsitellään kerralla
    df.loc[d["end"], "orders"] += stuck_orders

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
    