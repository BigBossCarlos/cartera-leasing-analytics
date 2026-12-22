"""Leasing appraisal analytics: synthetic data -> SQLite star schema -> SQL views -> Excel.

Run:  python main.py
Every record is synthetic. Lessor names are fictitious.
"""
import random
import sqlite3
from datetime import date, timedelta
from pathlib import Path

import pandas as pd
from faker import Faker

BASE = Path(__file__).resolve().parent
DB = BASE / "data" / "leasing_operaciones.db"
XLSX = BASE / "data" / "reporte_vistas_leasing.xlsx"

SEED = 42
N_ACTIVOS = 17_000
INICIO = date(2025, 1, 1)
FECHA_CORTE = date(2026, 5, 31)
SLA_DIAS = 15          # assumption of the simulation: agreed days per inspection
P_ATRASO = 0.05        # late inspections (31-120 days)
P_BLOQUEADA = 0.02     # never executed (no access to the asset)
P_DETERIORO = 0.02     # abrupt loss of value

ESQUEMA = """
CREATE TABLE parametros (fecha_corte DATE NOT NULL, sla_dias INTEGER NOT NULL);
CREATE TABLE dim_arrendadora (arrendadora_id INTEGER PRIMARY KEY, nombre TEXT NOT NULL);
CREATE TABLE dim_zona (zona_id INTEGER PRIMARY KEY, provincia TEXT NOT NULL,
    region TEXT NOT NULL CHECK (region IN ('GAM', 'Rural')));
CREATE TABLE dim_perito (perito_id INTEGER PRIMARY KEY, nombre TEXT NOT NULL,
    especialidad TEXT NOT NULL);
CREATE TABLE dim_activo (activo_id INTEGER PRIMARY KEY,
    arrendadora_id INTEGER NOT NULL REFERENCES dim_arrendadora,
    zona_id INTEGER NOT NULL REFERENCES dim_zona,
    tipo_activo TEXT NOT NULL, valor_inicial REAL NOT NULL CHECK (valor_inicial > 0));
CREATE TABLE fact_inspeccion (inspeccion_id INTEGER PRIMARY KEY,
    activo_id INTEGER NOT NULL REFERENCES dim_activo,
    perito_id INTEGER NOT NULL REFERENCES dim_perito,
    zona_id INTEGER NOT NULL REFERENCES dim_zona,
    fecha_programada DATE NOT NULL, fecha_ejecutada DATE,
    estado TEXT NOT NULL CHECK (estado IN ('pendiente', 'completada')),
    valor_estimado REAL, hallazgos TEXT);
"""


def generar():
    """Build every table in memory."""
    random.seed(SEED)
    Faker.seed(SEED)
    fake = Faker("es_ES")

    arrendadoras = pd.DataFrame(
        [(i, f"Arrendadora {c}") for i, c in enumerate("ABCDE", 1)],
        columns=["arrendadora_id", "nombre"])
    zonas = pd.DataFrame(
        [(1, "San José", "GAM"), (2, "Heredia", "GAM"), (3, "Alajuela", "GAM"),
         (4, "Cartago", "GAM"), (5, "Guanacaste", "Rural"),
         (6, "Puntarenas", "Rural"), (7, "Limón", "Rural")],
        columns=["zona_id", "provincia", "region"])
    especialidades = ["Inmuebles", "Vehículos", "Maquinaria Industrial"]
    peritos = pd.DataFrame(
        [(i, fake.name(), random.choice(especialidades)) for i in range(1, 13)],
        columns=["perito_id", "nombre", "especialidad"])

    tipos = {"Vehículo Liviano": (15_000, 65_000), "Maquinaria Pesada": (80_000, 350_000),
             "Inmueble Comercial": (150_000, 1_200_000)}
    ventana = (FECHA_CORTE - INICIO).days
    activos, inspecciones = [], []
    for i in range(1, N_ACTIVOS + 1):
        tipo = random.choices(list(tipos), weights=[60, 25, 15])[0]
        zona = random.choices(range(1, 8), weights=[20, 20, 15, 15, 10, 10, 10])[0]
        valor = round(random.uniform(*tipos[tipo]), 2)
        activos.append((i, random.randint(1, 5), zona, tipo, valor))

        programada = INICIO + timedelta(days=random.randint(0, ventana))
        dias = random.randint(31, 120) if random.random() < P_ATRASO else random.randint(1, SLA_DIAS)
        ejecutada = programada + timedelta(days=dias)
        # Pending = blocked, or its execution date falls after the cut-off.
        if random.random() < P_BLOQUEADA or ejecutada > FECHA_CORTE:
            fila = (None, "pendiente", None, "En espera")
        else:
            severo = random.random() < P_DETERIORO
            factor = random.uniform(0.30, 0.49) if severo else random.uniform(0.90, 1.02)
            nota = "ALERTA: deterioro severo" if severo else "Revisado"
            fila = (ejecutada.isoformat(), "completada", round(valor * factor, 2), nota)
        inspecciones.append((i, i, random.randint(1, 12), zona, programada.isoformat(), *fila))

    return {
        "parametros": pd.DataFrame([(FECHA_CORTE.isoformat(), SLA_DIAS)],
                                   columns=["fecha_corte", "sla_dias"]),
        "dim_arrendadora": arrendadoras, "dim_zona": zonas, "dim_perito": peritos,
        "dim_activo": pd.DataFrame(activos, columns=[
            "activo_id", "arrendadora_id", "zona_id", "tipo_activo", "valor_inicial"]),
        "fact_inspeccion": pd.DataFrame(inspecciones, columns=[
            "inspeccion_id", "activo_id", "perito_id", "zona_id", "fecha_programada",
            "fecha_ejecutada", "estado", "valor_estimado", "hallazgos"]),
    }


def validar(conn):
    """Data quality checks. Each query must return 0."""
    controles = {
        "Activos con más de una inspección":
            "SELECT COUNT(*) FROM (SELECT 1 FROM fact_inspeccion GROUP BY activo_id HAVING COUNT(*) > 1)",
        "Completadas sin fecha o sin valor":
            "SELECT COUNT(*) FROM fact_inspeccion WHERE estado = 'completada' "
            "AND (fecha_ejecutada IS NULL OR valor_estimado IS NULL)",
        "Ejecutadas antes de lo programado":
            "SELECT COUNT(*) FROM fact_inspeccion WHERE fecha_ejecutada < fecha_programada",
        "Ejecutadas después del corte":
            "SELECT COUNT(*) FROM fact_inspeccion, parametros WHERE fecha_ejecutada > fecha_corte",
        "Zona distinta entre activo e inspección":
            "SELECT COUNT(*) FROM fact_inspeccion f JOIN dim_activo a USING (activo_id) "
            "WHERE a.zona_id <> f.zona_id",
        "Llaves foráneas rotas": "SELECT COUNT(*) FROM pragma_foreign_key_check",
    }
    fallas = 0
    for nombre, sql in controles.items():
        n = conn.execute(sql).fetchone()[0]
        fallas += n > 0
        print(f"  {'OK   ' if n == 0 else 'FALLA'} {nombre}: {n}")
    if fallas:
        raise SystemExit(f"{fallas} controles de calidad fallaron; no se exporta el reporte.")


def main():
    DB.parent.mkdir(exist_ok=True)
    DB.unlink(missing_ok=True)
    conn = sqlite3.connect(DB)
    try:
        conn.execute("PRAGMA foreign_keys = ON")
        conn.executescript(ESQUEMA)
        for tabla, df in generar().items():
            df.to_sql(tabla, conn, if_exists="append", index=False)
            print(f"{tabla}: {len(df):,} filas")
        print("Controles de calidad:")
        validar(conn)
        conn.executescript((BASE / "sql" / "views.sql").read_text(encoding="utf-8"))
        conn.commit()
        vistas = [r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type = 'view'")]
        with pd.ExcelWriter(XLSX) as writer:
            for vista in vistas:
                pd.read_sql_query(f"SELECT * FROM {vista}", conn).to_excel(
                    writer, sheet_name=vista, index=False)
        print(pd.read_sql_query("SELECT * FROM vw_kpi_cumplimiento", conn).to_string(index=False))
        print(f"Reporte: {XLSX}")
    finally:
        conn.close()


if __name__ == "__main__":
    main()
