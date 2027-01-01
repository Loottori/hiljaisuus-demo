"""
monitors.py - Kaksi valvojaa ja niiden arviointi.

NAIIVI valvoja: yksi sääntö, "ei tilauksia 30 minuuttiin -> hälytys".
ÄLYKÄS valvoja: neljä sääntöä + synteettinen testitilaus.

Molemmat käyvät läpi saman datan ja palauttavat listan hälytyksiä.
Lopuksi evaluate() vertaa hälytyksiä tiedossa oleviin vikoihin.
"""

import numpy as np
import pandas as pd

from baseline import build_baseline, expected_rate
from scenarios import scenario_table
from simulator import HOLIDAYS, TEST_START, TEST_END

# --- Säätöarvot -------------------------------------------------------------
NAIVE_SILENCE_MIN = 30      # naiivi: hälytä, jos tilauksia ei 30 minuuttiin
SILENCE_P_LIMIT = 0.0001    # älykäs: hälytä, jos hiljaisuus näin epätodennäköistä
BATCH_DEADLINE_HOUR = 2     # täydennysajon on oltava valmis klo 02:00 mennessä
HEARTBEAT_LIMIT_MIN = 5     # heartbeat saa puuttua enintään 5 minuuttia
QUEUE_AGE_LIMIT_MIN = 15    # jonon vanhin viesti saa olla enintään 15 min vanha

# Mitkä säännöt liittyvät mihinkin vikaan. Hälytys lasketaan vian
# havaitsemiseksi vain, jos se osuu vian aikaan JA sen sääntö liittyy vikaan.
# Esim. naiivin "Ei tilauksia" -hälytys eräajon vian aikana on sattumaa.
RELEVANT_RULES = {
    "B": ["Heartbeat puuttuu"],
    "C": ["Eräajo puuttuu"],
    "D": ["Ei tilauksia", "Poikkeuksellinen hiljaisuus",
          "Jono jumissa", "Testitilaus epäonnistui"],
    "E": ["Ei tilauksia", "Poikkeuksellinen hiljaisuus", "Heartbeat puuttuu",
          "Jono jumissa", "Testitilaus epäonnistui"],
}

# Järjestelmät, jotka lähettävät heartbeatia: (sarake datassa, nimi hälytyksessä)
HEARTBEATS = [("edi_heartbeat", "EDI"), ("wms_heartbeat", "Tuotannonohjaus")]


def make_alert(times, monitor, rule, messages):
    """Kokoaa hälytykset yhtenäiseksi taulukoksi."""
    return pd.DataFrame({
        "time": times,
        "monitor": monitor,
        "rule": rule,
        "message": messages,
    })


def minutes_since_last(signal):
    """Jokaiselle minuutille: montako minuuttia edellisestä tapahtumasta."""
    times = pd.Series(signal.index, index=signal.index)
    last_event = times.where(signal > 0).ffill()
    return (times - last_event).dt.total_seconds() / 60


def first_minutes(flag):
    """Palauttaa vain ne minuutit, joilla ehto muuttuu epätodesta todeksi.
    Näin yhdestä ongelmasta tulee yksi hälytys eikä uutta joka minuutti."""
    return flag & ~flag.shift(1, fill_value=False)


# --- Naiivi valvoja ----------------------------------------------------------
def naive_monitor(df):
    silence = minutes_since_last(df["orders"])
    hit = silence == NAIVE_SILENCE_MIN
    times = df.index[hit]
    return make_alert(times, "naiivi", "Ei tilauksia",
                      [f"Ei tilauksia {NAIVE_SILENCE_MIN} minuuttiin"] * len(times))


# --- Älykäs valvoja ----------------------------------------------------------
def silence_rule(df, baseline):
    """Sääntö 1: Poikkeuksellinen hiljaisuus.

    Lasketaan, montako tilausta edellisen tilauksen jälkeen olisi pitänyt
    tulla (odotusarvojen summa). Jos odotettiin paljon mutta tuli 0, on
    hyvin epätodennäköistä, että kyse on sattumasta.
    Poisson-jakauma: P(0 tapahtumaa) = e^(-odotettu määrä).
    """
    expected = expected_rate(df.index, baseline, HOLIDAYS)
    cumulative = expected.cumsum()
    at_last_order = cumulative.where(df["orders"] > 0).ffill().fillna(0)
    expected_since = cumulative - at_last_order
    p_zero = np.exp(-expected_since)

    hit = first_minutes(p_zero < SILENCE_P_LIMIT)
    times = df.index[hit]
    messages = [f"Odotettiin ~{expected_since[t]:.0f} tilausta, saatiin 0" for t in times]
    return make_alert(times, "älykäs", "Poikkeuksellinen hiljaisuus", messages)


def batch_rule(runs, days):
    """Sääntö 2: Dead man's switch täydennysajolle."""
    times, messages = [], []
    for day in days:
        deadline = day + pd.Timedelta(hours=BATCH_DEADLINE_HOUR)
        ok = runs[(runs["finished"] >= day) & (runs["finished"] <= deadline)]
        if ok.empty:
            times.append(deadline)
            messages.append(f"Täydennysajo ei ilmoittanut onnistumisesta "
                            f"klo {BATCH_DEADLINE_HOUR:02d}:00 mennessä")
    return make_alert(times, "älykäs", "Eräajo puuttuu", messages)


def heartbeat_rule(df):
    """Sääntö 3: Heartbeat puuttuu. Tarkistetaan jokainen järjestelmä erikseen."""
    found = []
    for column, system in HEARTBEATS:
        silence = minutes_since_last(df[column])
        times = df.index[silence == HEARTBEAT_LIMIT_MIN]
        found.append(make_alert(times, "älykäs", "Heartbeat puuttuu",
                                [f"{system}-heartbeat puuttunut {HEARTBEAT_LIMIT_MIN} min"] * len(times)))
    return pd.concat(found, ignore_index=True)


def queue_rule(df):
    """Sääntö 4: Jono jumissa."""
    hit = first_minutes(df["queue_age_min"] >= QUEUE_AGE_LIMIT_MIN)
    times = df.index[hit]
    return make_alert(times, "älykäs", "Jono jumissa",
                      [f"Jonon vanhin viesti yli {QUEUE_AGE_LIMIT_MIN} min vanha"] * len(times))


def synthetic_rule(df):
    """Lisätarkistus: synteettinen testitilaus epäonnistui."""
    tests = df["synthetic_ok"].dropna()
    failed = tests == 0
    hit = first_minutes(failed)
    times = tests.index[hit]
    return make_alert(times, "älykäs", "Testitilaus epäonnistui",
                      ["Synteettinen testitilaus ei mennyt perille"] * len(times))


def smart_monitor(df, runs):
    baseline = build_baseline(df, "orders")
    days = pd.date_range(TEST_START, TEST_END, freq="D", inclusive="left")
    return pd.concat([
        silence_rule(df, baseline),
        batch_rule(runs, days),
        heartbeat_rule(df),
        queue_rule(df),
        synthetic_rule(df),
    ], ignore_index=True)


# --- Molemmat valvojat ja arviointi -------------------------------------------
def run_monitors(df, runs):
    """Ajaa molemmat valvojat ja palauttaa testiviikon hälytykset."""
    alerts = pd.concat([naive_monitor(df), smart_monitor(df, runs)], ignore_index=True)
    in_test = (alerts["time"] >= TEST_START) & (alerts["time"] < TEST_END)
    alerts = alerts[in_test].sort_values("time").reset_index(drop=True)

    # Merkitään, osuuko hälytys johonkin skenaarioon ja onko se osuma
    alerts["scenario"] = None
    alerts["hit"] = False
    for _, sc in scenario_table().iterrows():
        inside = (alerts["time"] >= sc["start"]) & (alerts["time"] < sc["end"])
        alerts.loc[inside, "scenario"] = sc["id"]
        relevant = alerts["rule"].isin(RELEVANT_RULES.get(sc["id"], []))
        alerts.loc[inside & relevant, "hit"] = True
    return alerts


def evaluate(alerts):
    """Tuloskortti: montako vikaa huomattiin ja montako väärää hälytystä."""
    scenarios = scenario_table()
    faults = scenarios[scenarios["is_fault"]]
    rows = []
    for monitor in ["naiivi", "älykäs"]:
        own = alerts[alerts["monitor"] == monitor]
        row = {"monitor": monitor}
        detected = 0
        for _, f in faults.iterrows():
            hits = own[(own["scenario"] == f["id"]) & own["hit"]]
            if hits.empty:
                row[f"vika {f['id']}"] = "ei havaittu"
            else:
                detected += 1
                delay = (hits["time"].min() - f["start"]).total_seconds() / 60
                row[f"vika {f['id']}"] = f"{delay:.0f} min"
        row["havaitut viat"] = f"{detected}/{len(faults)}"
        row["väärät hälytykset"] = int((~own["hit"]).sum())
        rows.append(row)
    return pd.DataFrame(rows).set_index("monitor")


if __name__ == "__main__":
    from simulator import simulate
    from scenarios import apply_scenarios

    df, runs = apply_scenarios(*simulate())
    alerts = run_monitors(df, runs)

    print("Älykkään valvojan hälytykset:")
    smart = alerts[alerts["monitor"] == "älykäs"]
    print(smart[["time", "rule", "message", "scenario"]].to_string(index=False))
    print()
    print(f"Naiivin valvojan hälytyksiä yhteensä: {(alerts['monitor'] == 'naiivi').sum()}")
    print()
    print("TULOSKORTTI")
    print(evaluate(alerts).to_string())