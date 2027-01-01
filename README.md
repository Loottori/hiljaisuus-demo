# Hiljaisuuden valvonta

**Miten logistiikan tuotantojärjestelmien viat havaitaan silloin, kun on normaalistikin hiljaista?**

👉 **[Avaa demo](https://hiljaisuus-demo.streamlit.app)** – ei vaadi asennuksia

![Kuvakaappaus: tuotannonohjaus kaatuu yöllä](docs/kuvakaappaus.png)

## Ongelma

Tavallinen valvonta hälyttää, kun tapahtumia ei tule. Keskusvarastossa yöt, viikonloput
ja pyhät ovat kuitenkin normaalistikin hiljaisia. Silloin valvonta joko hälyttää turhaan
tai se hiljennetään, ja todellinen vika huomataan vasta aamulla, kun keräily ei pääse
alkamaan.

Ydinkysymys on: **onko hiljaisuus odotettua vai merkki viasta?**

## Ratkaisu

Demo vertaa kahta valvojaa samaan simuloituun dataan (4 viikon historia + testiviikko):

| Valvoja | Logiikka |
|---|---|
| **Naiivi** | Ei tilauksia 30 minuuttiin → hälytys |
| **Älykäs** | Viisi toisiaan täydentävää tarkistusta (alla) |

Älykkään valvojan tarkistukset:

1. **Poikkeuksellinen hiljaisuus** – Historiasta opitaan, montako tilausta kullekin
   viikonpäivälle ja tunnille normaalisti tulee (pyhille oma profiili). Jos tilauksia
   ei tule, lasketaan Poisson-jakaumalla, kuinka todennäköinen hiljaisuus on sattumalta.
   Hälytys tulee, kun todennäköisyys on alle 0,01 %.
2. **Eräajon määräaika (dead man's switch)** – Yön täydennysajon on ilmoitettava
   onnistumisesta klo 02:00 mennessä.
3. **Heartbeat** – EDI-integraatio ja tuotannonohjausjärjestelmä lähettävät
   "olen hengissä" -viestin minuutin välein. Yli 5 minuutin tauko → hälytys.
4. **Jonon ikä** – Jos jonon vanhin viesti on yli 15 minuuttia vanha, käsittely on jumissa.
5. **Synteettinen testitilaus** – Kerran tunnissa lähetetään testitilaus, jonka pitää
   mennä perille. Tämä rikkoo hiljaisuuden silloin, kun oikeaa liikennettä ei ole.

## Testiviikon skenaariot

| | Skenaario | Mitä tapahtuu |
|---|---|---|
| A | Pyhäpäivän hiljaisuus | Loppiainen: vähän liikennettä, ei vikaa (kontrolli) |
| B | EDI-integraatio pysähtyy | Sunnuntaiyönä sanomat ja heartbeat lakkaavat |
| C | Täydennysajo ei käynnisty | Yön eräajo jää ajamatta |
| D | Elossa mutta jumissa | Heartbeat kulkee, mutta tilaukset jäävät jonoon |
| E | Tuotannonohjaus kaatuu yöllä | Järjestelmä kaatuu klo 02:40, aamun kiire alkaa klo 07 |

## Tulokset

| Valvoja | B | C | D | E | Havaitut viat | Väärät hälytykset |
|---|---|---|---|---|---|---|
| Naiivi | – | – | 25 min | – | 1/4 | 26 |
| Älykäs | 4 min | 60 min* | 15 min | 4 min | 4/4 | 0 |

Luvut ovat havaitsemisviiveitä vian alkamisesta. \*C: hälytys tulee määräajan
umpeuduttua klo 02:00, viive lasketaan ajon aikataulun mukaisesta alkamisajasta klo 01:00.

Skenaariossa E älykäs valvoja hälyttää klo 02:44, jolloin korjaamiseen jää yli neljä
tuntia ennen aamun kiirettä. Naiivi valvoja ei havaitse vikaa lainkaan.

## Keskeiset havainnot

- **Naiivi valvoja ei erota yöhiljaisuutta kaatumisesta.** Se hälytti jo klo 00:35
  normaalista hiljaisuudesta, eikä järjestelmän kaatuminen klo 02:40 muuttanut sen
  näkökulmasta mitään.
- **Hiljaisuussääntö toimii, kun liikennettä odotetaan.** Illalla se havaitsi jumin
  29 minuutissa. Keskellä yötä odotettu määrä on lähes nolla, joten silloin vian
  havaitsevat heartbeat, jonon ikä ja testitilaus.
- **Heartbeat ei yksin riitä.** Skenaariossa D palvelu lähetti heartbeatia koko ajan,
  vaikka tilauksia ei käsitelty kahdeksaan tuntiin. Siksi tarvitaan myös tarkistuksia,
  jotka mittaavat, liikkuuko data.
- **Usea sääntö samaan vikaan on tarkoituksellista.** Mikään vika ei jää yhden
  tarkistuksen varaan.

## Rakenne

```
simulator.py   Tuottaa minuuttitason datan: tilaukset, EDI, heartbeatit, jono, eräajot
scenarios.py   Lisää testiviikolle viat A–E
baseline.py    Oppii historiasta odotusarvot viikonpäivittäin ja tunneittain
monitors.py    Naiivi ja älykäs valvoja sekä tuloskortin laskenta
app.py         Streamlit-näkymä
```

Data kulkee yhteen suuntaan: simulaattori → viat → valvojat → hälytykset → näkymä.
Valvontalogiikka on erillään käyttöliittymästä, joten sen voi siirtää sellaisenaan
esimerkiksi FastAPI-palveluun.

Baseline opitaan vain testiviikkoa edeltävästä historiasta, joten valvoja ei näe
testiviikon vikoja etukäteen.

## Miten tämä toteutettaisiin tuotannossa

| Demossa | Azure | Prometheus / Grafana |
|---|---|---|
| Opittu odotusarvo | Log Analytics (KQL): `make-series`, `series_decompose_anomalies` | Recording rules, `predict_linear` |
| Heartbeat | Azure Monitor -lokihälytys puuttuvista tapahtumista | `absent()`, `time() - last_seen > 300` |
| Eräajon määräaika | Lokihälytys: onnistumismerkintä puuttuu | `time() - last_success_timestamp > X` |
| Synteettinen testi | Application Insights -saatavuustestit | Blackbox exporter |

## Seuraavat askeleet

- **Sesongit:** joulu, juhannus ja kampanjat muuttavat liikennettä. Baseline tarvitsee
  pidemmän historian ja kausivaihtelun mallinnuksen.
- **Pyhäkalenteri** rajapinnasta kovakoodatun listan sijaan.
- **Hälytysten reititys:** vakavuustasot, päivystäjälle ohjaus ja eskalointi.
- **Heartbeat-rajapinta:** FastAPI-endpoint (`POST /heartbeat/{järjestelmä}`), johon
  oikeat järjestelmät raportoivat.
- **Automaattiset testit** (pytest) säännöille ja skenaarioille.

## Aja omalla koneella (Windows)

```bash
git clone https://github.com/Loottori/hiljaisuus-demo.git
cd hiljaisuus-demo
python -m venv .venv
.venv\Scripts\activate
pip install -r requirements.txt
streamlit run app.py
```

Jokaisen tiedoston voi ajaa myös erikseen (esim. `python monitors.py`), jolloin se
tulostaa omat tarkistuksensa.

## Huomio

Kaikki data on simuloitua, eikä demo perustu minkään yrityksen todellisiin järjestelmiin.
Tarkoitus on havainnollistaa valvontaperiaatteita.