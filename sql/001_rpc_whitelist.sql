-- BridgeMind — esquema operativo, RLS por organización y lista blanca RPC.
-- PostgreSQL 17. Aplicable de forma idempotente por un rol administrador
-- (el inicializador de la imagen o un despliegue). Requiere que el rol de
-- aplicación bridge_app ya exista; si no, los GRANT fallan de forma explícita.
--
-- Modelo de confianza: el contexto de sesión (app.current_org_id y
-- app.current_user_id) lo fija la API a partir del token de sesión
-- verificado, dentro de una transacción propia por cada llamada. Las
-- funciones rpc_* de assistant nunca aceptan org_id ni SQL como argumento:
-- la organización sale únicamente del contexto de sesión.

CREATE SCHEMA IF NOT EXISTS ops;
CREATE SCHEMA IF NOT EXISTS assistant;

-- ---------------------------------------------------------------------------
-- Tabla operativa sintética: órdenes de trabajo genéricas con dueño (org_id).
-- ---------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS ops.work_order (
    id          uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    org_id      uuid NOT NULL,
    code        text NOT NULL,
    title       text NOT NULL,
    status      text NOT NULL DEFAULT 'open',
    priority    text NOT NULL DEFAULT 'normal',
    created_at  timestamptz NOT NULL DEFAULT now(),
    closed_at   timestamptz,
    CONSTRAINT work_order_status_valid
        CHECK (status IN ('open', 'in_progress', 'closed')),
    CONSTRAINT work_order_priority_valid
        CHECK (priority IN ('low', 'normal', 'high')),
    CONSTRAINT work_order_closed_at_consistent
        CHECK ((status = 'closed') = (closed_at IS NOT NULL))
);

CREATE UNIQUE INDEX IF NOT EXISTS work_order_org_code_uidx
    ON ops.work_order (org_id, code);
CREATE INDEX IF NOT EXISTS work_order_org_status_idx
    ON ops.work_order (org_id, status);
CREATE INDEX IF NOT EXISTS work_order_org_created_idx
    ON ops.work_order (org_id, created_at DESC);

-- ---------------------------------------------------------------------------
-- Row-Level Security forzada: la política se aplica incluso al dueño de la
-- tabla (FORCE); solo superusuarios y roles con BYPASSRLS la omiten, y
-- bridge_app no es ninguno de los dos.
--
-- La organización se lee SOLO del contexto de sesión. Sin contexto (valor no
-- definido o vacío) la comparación da NULL y ninguna fila es visible: el
-- comportamiento por defecto es denegar.
-- ---------------------------------------------------------------------------
ALTER TABLE ops.work_order ENABLE ROW LEVEL SECURITY;
ALTER TABLE ops.work_order FORCE ROW LEVEL SECURITY;

DROP POLICY IF EXISTS work_order_org_isolation ON ops.work_order;
CREATE POLICY work_order_org_isolation ON ops.work_order
    FOR ALL
    USING (
        org_id = NULLIF(current_setting('app.current_org_id', true), '')::uuid
    )
    WITH CHECK (
        org_id = NULLIF(current_setting('app.current_org_id', true), '')::uuid
    );

-- ---------------------------------------------------------------------------
-- Funciones RPC de la lista blanca (seguridad del invocador: RLS se aplica
-- con los privilegios de bridge_app). search_path fijo para que ningún
-- llamador pueda desviar la resolución de nombres.
-- ---------------------------------------------------------------------------

-- Diagnóstico de sesión: qué identidad y qué organización ve la base.
CREATE OR REPLACE FUNCTION assistant.rpc_health_summary()
RETURNS jsonb
LANGUAGE sql
STABLE
SECURITY INVOKER
SET search_path = pg_catalog
AS $$
    SELECT jsonb_build_object(
        'db_role', current_user,
        'session_user_id', NULLIF(current_setting('app.current_user_id', true), ''),
        'session_org_id', NULLIF(current_setting('app.current_org_id', true), ''),
        'server_time', now()
    );
$$;

-- Conteo de órdenes de trabajo por estado, solo de la organización de sesión.
CREATE OR REPLACE FUNCTION assistant.rpc_summary_by_status()
RETURNS jsonb
LANGUAGE sql
STABLE
SECURITY INVOKER
SET search_path = pg_catalog
AS $$
    SELECT COALESCE(
        jsonb_agg(
            jsonb_build_object('status', s.status, 'count', s.n)
            ORDER BY CASE s.status
                WHEN 'open' THEN 1
                WHEN 'in_progress' THEN 2
                WHEN 'closed' THEN 3
                ELSE 4
            END
        ),
        '[]'::jsonb
    )
    FROM (
        SELECT w.status, count(*) AS n
        FROM ops.work_order w
        GROUP BY w.status
    ) s;
$$;

-- Lista las órdenes de trabajo más recientes de la organización de sesión.
-- Argumentos tipados y acotados: nunca se aceptan identificadores, SQL ni org_id.
CREATE OR REPLACE FUNCTION assistant.rpc_list_work_orders(p_limit integer, p_status text)
RETURNS jsonb
LANGUAGE plpgsql
STABLE
SECURITY INVOKER
SET search_path = pg_catalog
AS $$
BEGIN
    IF p_limit IS NULL OR p_limit < 1 OR p_limit > 100 THEN
        RAISE EXCEPTION USING
            ERRCODE = 'invalid_parameter_value',
            MESSAGE = 'p_limit debe ser un entero entre 1 y 100';
    END IF;
    IF p_status IS NOT NULL AND p_status NOT IN ('open', 'in_progress', 'closed') THEN
        RAISE EXCEPTION USING
            ERRCODE = 'invalid_parameter_value',
            MESSAGE = 'p_status debe ser open, in_progress o closed';
    END IF;

    RETURN COALESCE(
        (
            SELECT jsonb_agg(
                jsonb_build_object(
                    'id', w.id,
                    'code', w.code,
                    'title', w.title,
                    'status', w.status,
                    'priority', w.priority,
                    'created_at', w.created_at,
                    'closed_at', w.closed_at
                )
                ORDER BY w.created_at DESC, w.code
            )
            FROM (
                SELECT o.id, o.code, o.title, o.status, o.priority, o.created_at, o.closed_at
                FROM ops.work_order o
                WHERE p_status IS NULL OR o.status = p_status
                ORDER BY o.created_at DESC, o.code
                LIMIT p_limit
            ) w
        ),
        '[]'::jsonb
    );
END;
$$;

COMMENT ON FUNCTION assistant.rpc_summary_by_status() IS
    'BridgeMind RPC: conteo de órdenes de trabajo por estado de la organización de sesión.';
COMMENT ON FUNCTION assistant.rpc_list_work_orders(integer, text) IS
    'BridgeMind RPC: órdenes recientes de la organización de sesión; p_limit 1..100, p_status opcional.';

-- ---------------------------------------------------------------------------
-- Privilegios mínimos para bridge_app: ni CREATE, ni escritura, ni EXECUTE
-- implícito sobre funciones no incluidas en la lista blanca.
-- ---------------------------------------------------------------------------
REVOKE ALL ON SCHEMA ops FROM PUBLIC;
REVOKE ALL ON SCHEMA assistant FROM PUBLIC;
GRANT USAGE ON SCHEMA ops, assistant TO bridge_app;

REVOKE ALL ON TABLE ops.work_order FROM PUBLIC;
GRANT SELECT ON TABLE ops.work_order TO bridge_app;

REVOKE ALL ON ALL FUNCTIONS IN SCHEMA assistant FROM PUBLIC;
REVOKE ALL ON FUNCTION assistant.rpc_health_summary() FROM PUBLIC;
REVOKE ALL ON FUNCTION assistant.rpc_summary_by_status() FROM PUBLIC;
REVOKE ALL ON FUNCTION assistant.rpc_list_work_orders(integer, text) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION assistant.rpc_health_summary() TO bridge_app;
GRANT EXECUTE ON FUNCTION assistant.rpc_summary_by_status() TO bridge_app;
GRANT EXECUTE ON FUNCTION assistant.rpc_list_work_orders(integer, text) TO bridge_app;
