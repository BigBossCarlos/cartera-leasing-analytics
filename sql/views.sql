-- Business views for the leasing appraisal portfolio (SQLite).
-- The SLA days and the cut-off date live in the one-row table "parametros".

-- 1. SLA compliance and completion by lessor.
--    pct_cumplimiento = completed / scheduled (completion rate)
--    pct_sla          = completed on time / inspections already due (true SLA)
DROP VIEW IF EXISTS vw_kpi_cumplimiento;
CREATE VIEW vw_kpi_cumplimiento AS
WITH base AS (
    SELECT a.nombre AS arrendadora,
           f.estado,
           julianday(f.fecha_ejecutada) - julianday(f.fecha_programada) AS dias,
           julianday(p.fecha_corte)     - julianday(f.fecha_programada) AS edad,
           p.sla_dias
    FROM fact_inspeccion f
    JOIN dim_activo act      ON act.activo_id = f.activo_id
    JOIN dim_arrendadora a   ON a.arrendadora_id = act.arrendadora_id
    CROSS JOIN parametros p
)
SELECT arrendadora,
       COUNT(*)                                              AS total_programadas,
       SUM(estado = 'completada')                            AS completadas,
       SUM(estado = 'pendiente')                             AS pendientes,
       ROUND(100.0 * SUM(estado = 'completada') / COUNT(*), 2) AS pct_cumplimiento,
       ROUND(100.0 * SUM(estado = 'completada' AND dias <= sla_dias)
             / NULLIF(SUM(estado = 'completada' OR edad > sla_dias), 0), 2) AS pct_sla
FROM base
GROUP BY arrendadora;

-- 2. Aging of pending inspections, measured at the cut-off date (not today's
--    date, so results stay reproducible).
DROP VIEW IF EXISTS vw_riesgo_envejecimiento;
CREATE VIEW vw_riesgo_envejecimiento AS
WITH atraso AS (
    SELECT a.nombre AS arrendadora, z.provincia, act.valor_inicial,
           CAST(julianday(p.fecha_corte) - julianday(f.fecha_programada) AS INTEGER) AS dias
    FROM fact_inspeccion f
    JOIN dim_activo act      ON act.activo_id = f.activo_id
    JOIN dim_arrendadora a   ON a.arrendadora_id = act.arrendadora_id
    JOIN dim_zona z          ON z.zona_id = f.zona_id
    CROSS JOIN parametros p
    WHERE f.estado = 'pendiente'
)
SELECT arrendadora, provincia,
       CASE WHEN dias > 90 THEN '3. Crítico (>90d)'
            WHEN dias > 30 THEN '2. Alerta (31-90d)'
            ELSE '1. Normal (<=30d)' END AS tramo_mora,
       COUNT(*)                     AS cantidad_pendientes,
       ROUND(SUM(valor_inicial), 2) AS monto_cartera_expuesta
FROM atraso
GROUP BY arrendadora, provincia, tramo_mora;

-- 3. Turnaround time (TAT) by appraiser, ranked with a window function.
DROP VIEW IF EXISTS vw_productividad_peritos;
CREATE VIEW vw_productividad_peritos AS
WITH t AS (
    SELECT pe.nombre AS perito, pe.especialidad,
           julianday(f.fecha_ejecutada) - julianday(f.fecha_programada) AS dias,
           p.sla_dias
    FROM fact_inspeccion f
    JOIN dim_perito pe ON pe.perito_id = f.perito_id
    CROSS JOIN parametros p
    WHERE f.estado = 'completada'
)
SELECT perito, especialidad,
       COUNT(*)                                        AS inspecciones_completadas,
       ROUND(AVG(dias), 1)                             AS tat_promedio_dias,
       CAST(MAX(dias) AS INTEGER)                      AS max_dias_atraso,
       ROUND(100.0 * AVG(dias <= sla_dias), 2)         AS pct_sla,
       RANK() OVER (ORDER BY AVG(dias))                AS ranking_tat
FROM t
GROUP BY perito, especialidad;

-- 4. Alerts: completed appraisals that lost more than 50% of initial value.
DROP VIEW IF EXISTS vw_alertas_depreciacion;
CREATE VIEW vw_alertas_depreciacion AS
SELECT f.inspeccion_id, a.nombre AS arrendadora, act.tipo_activo, z.provincia,
       act.valor_inicial, f.valor_estimado,
       ROUND(100.0 * (f.valor_estimado - act.valor_inicial) / act.valor_inicial, 2) AS pct_variacion,
       f.hallazgos
FROM fact_inspeccion f
JOIN dim_activo act      ON act.activo_id = f.activo_id
JOIN dim_arrendadora a   ON a.arrendadora_id = act.arrendadora_id
JOIN dim_zona z          ON z.zona_id = f.zona_id
WHERE f.estado = 'completada'
  AND f.valor_estimado < act.valor_inicial * 0.5;
