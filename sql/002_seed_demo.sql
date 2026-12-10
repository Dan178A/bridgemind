-- BridgeMind — datos sintéticos de demostración (ficticios y genéricos).
--
-- Dos organizaciones de ejemplo con distribuciones distintas de órdenes de
-- trabajo, para comprobar de un vistazo el aislamiento por organización:
--   Organización Alfa  11111111-1111-4111-8111-111111111111
--   Organización Beta   22222222-2222-4222-8222-222222222222
-- Idempotente: los códigos repetidos se omiten.

INSERT INTO ops.work_order (org_id, code, title, status, priority, created_at, closed_at) VALUES
    -- Organización Alfa: 3 abiertas, 1 en curso, 2 cerradas.
    ('11111111-1111-4111-8111-111111111111', 'OT-1041', 'Revisión del sistema de bombeo',      'open',        'high',   now() - interval '12 days', NULL),
    ('11111111-1111-4111-8111-111111111111', 'OT-1042', 'Sustitución del filtro de aire',       'open',        'normal', now() - interval '9 days',  NULL),
    ('11111111-1111-4111-8111-111111111111', 'OT-1043', 'Inspección de extintores',            'open',        'low',    now() - interval '8 days',  NULL),
    ('11111111-1111-4111-8111-111111111111', 'OT-1038', 'Calibración de instrumento de medida', 'in_progress', 'normal', now() - interval '20 days', NULL),
    ('11111111-1111-4111-8111-111111111111', 'OT-1031', 'Actualización de firmware del controlador', 'closed', 'high', now() - interval '34 days', now() - interval '29 days'),
    ('11111111-1111-4111-8111-111111111111', 'OT-1027', 'Limpieza del intercambiador de calor', 'closed',      'normal', now() - interval '48 days', now() - interval '41 days')
ON CONFLICT (org_id, code) DO NOTHING;

INSERT INTO ops.work_order (org_id, code, title, status, priority, created_at, closed_at) VALUES
    -- Organización Beta: 2 abiertas, 2 en curso, 1 cerrada.
    ('22222222-2222-4222-8222-222222222222', 'OT-0207', 'Mantenimiento del compresor',           'open',        'high',   now() - interval '5 days',  NULL),
    ('22222222-2222-4222-8222-222222222222', 'OT-0211', 'Sustitución de lámparas de emergencia', 'open',        'normal', now() - interval '2 days',  NULL),
    ('22222222-2222-4222-8222-222222222222', 'OT-0199', 'Cambio de rodamientos del ventilador',  'in_progress', 'normal', now() - interval '16 days', NULL),
    ('22222222-2222-4222-8222-222222222222', 'OT-0201', 'Prueba de arranque del generador',     'in_progress', 'high',   now() - interval '11 days', NULL),
    ('22222222-2222-4222-8222-222222222222', 'OT-0190', 'Reparación de la puerta de seguridad', 'closed',      'low',    now() - interval '27 days', now() - interval '22 days')
ON CONFLICT (org_id, code) DO NOTHING;
