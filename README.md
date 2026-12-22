# Leasing Portfolio Analytics: SLA Control and Collateral Risk

*[Versión en español más abajo](#versión-en-español)*

End-to-end BI project for a firm that inspects and appraises leased assets (vehicles, machinery, real estate) on behalf of banks. It answers three questions:

1. **Are we delivering on time?** SLA compliance by lessor.
2. **Where is the backlog?** Pending inspections by age, province and exposed value.
3. **Which collateral is losing value?** Assets appraised at less than 50% of their initial value.

> **Data:** 17,000 synthetic assets. Lessor and appraiser names are fictitious. The project reproduces the logic of a real Excel-to-SQL/Power BI migration without exposing client data.

## Results at the cut-off date (31 May 2026)

| Metric | Value |
|---|---|
| Inspections completed | 95.8% (16,278 of 17,000) |
| Completed within the 15-day SLA, by lessor | 92.5% to 93.4% |
| Pending more than 90 days | 298 inspections, USD 54.1 M in assets |
| Severe depreciation alerts | 350 assets |

The data is simulated, so these figures show what the system measures, not real business performance.

## Architecture

```
main.py (Python)  →  SQLite star schema  →  SQL views  →  Excel  →  Power BI
generate + load      1 fact, 4 dimensions   4 views                 2 pages, DAX
                     + data quality checks
```

| View | What it answers | SQL used |
|---|---|---|
| `vw_kpi_cumplimiento` | Completion rate and SLA by lessor | CTE, conditional aggregation |
| `vw_riesgo_envejecimiento` | Backlog by age band and exposed value | CTE, `CASE` bands |
| `vw_productividad_peritos` | Turnaround time and ranking by appraiser | CTE, `RANK() OVER` |
| `vw_alertas_depreciacion` | Assets that lost more than 50% of value | Multi-table joins |

## Run it

```bash
git clone https://github.com/BigBossCarlos/cartera-leasing-analytics.git
cd cartera-leasing-analytics
pip install -r requirements.txt
python main.py
```

It rebuilds the database and the Excel report in `data/` in a few seconds, always with the same results (fixed seed and cut-off date). The report is not exported if any of the six data quality checks fails.

The Power BI dashboard (management and operations pages) is being updated to this version of the data model and will be added back once refreshed.

## Design decisions

- **Completion is not SLA.** An inspection finished 60 days late counts as completed but fails the SLA, so the two are reported separately.
- **Aging is measured at a fixed cut-off date**, not at today's date. Otherwise the whole backlog drifts into the ">90 days" band as time passes.
- **Checks run before the report**, so an inconsistent load never reaches the dashboard.

## Limits

Single batch load with no scheduler, and Power BI is refreshed manually. The 15-day SLA is an assumption of the simulation.

---

## Versión en español

Proyecto de BI de punta a punta para una firma que inspecciona y valora activos en arrendamiento por encargo de bancos. Responde tres preguntas: si se entrega a tiempo (SLA por arrendadora), dónde está el atraso (pendientes por antigüedad, provincia y monto expuesto) y qué garantías pierden valor (activos valorados en menos del 50% de su valor inicial).

Los 17.000 activos son sintéticos y los nombres son ficticios. El proyecto reproduce la lógica de una migración real de Excel a SQL y Power BI sin exponer datos de clientes.

Para ejecutarlo: `pip install -r requirements.txt` y luego `python main.py`.
