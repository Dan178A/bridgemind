-- BridgeMind RPC Whitelist (PostgreSQL 17)
CREATE SCHEMA IF NOT EXISTS assistant;

-- Ejemplo de función RPC segura que nunca acepta SQL crudo ni org_id externo
CREATE OR REPLACE FUNCTION assistant.rpc_health_summary()
RETURNS JSONB
LANGUAGE sql
STABLE
AS $$
  SELECT jsonb_build_object(
    'current_user', NULLIF(current_setting('app.current_user_id', true), ''),
    'server_time', now()
  );
$$;
