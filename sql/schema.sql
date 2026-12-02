-- Пересоздание схемы
DROP SCHEMA IF EXISTS netguard CASCADE;
CREATE SCHEMA netguard;
SET search_path TO netguard;

-- Перечисления
CREATE TYPE vector_kind AS ENUM ('volumetric', 'protocol', 'application', 'reflection', 'botnet', 'low_and_slow');
CREATE TYPE algo_family AS ENUM ('logistic_regression', 'svm', 'gradient_boosting', 'isolation_forest', 'gru', 'cnn1d', 'graph_nn');
CREATE TYPE trial_outcome AS ENUM ('planned', 'training', 'finished', 'aborted');

-- Аналитики
CREATE TABLE analyst (
    analyst_id  serial PRIMARY KEY,
    full_name   varchar(80) NOT NULL CHECK (length(btrim(full_name)) >= 5),
    email       varchar(120) NOT NULL UNIQUE CHECK (email ~* '^[^@\s]+@[^@\s]+\.[a-z]{2,}$'),
    hired_on    date NOT NULL DEFAULT CURRENT_DATE
);

-- Детекторы (модели ИИ)
CREATE TABLE detector (
    detector_id   bigserial PRIMARY KEY,
    code          varchar(32) NOT NULL UNIQUE CHECK (code ~ '^[A-Z][A-Z0-9_-]{2,31}$'),
    title         text NOT NULL,
    family        algo_family NOT NULL,
    params_count  bigint CHECK (params_count > 0),
    is_active     boolean NOT NULL DEFAULT true,
    labels        varchar(30)[] NOT NULL DEFAULT '{}',
    registered_at timestamptz NOT NULL DEFAULT now()
);

-- Захваты сетевого трафика
CREATE TABLE traffic_capture (
    capture_id    serial PRIMARY KEY,
    capture_name  text NOT NULL UNIQUE,
    vectors       vector_kind[] NOT NULL CHECK (cardinality(vectors) > 0),
    packets_mln   numeric(10, 2) NOT NULL CHECK (packets_mln > 0),
    target_ports  integer[] NOT NULL DEFAULT '{}' CHECK (1 <= ALL (target_ports) AND 65535 >= ALL (target_ports)),
    captured_from date NOT NULL,
    captured_to   date NOT NULL,
    CHECK (captured_to >= captured_from)
);

-- Эксперименты
CREATE TABLE experiment (
    experiment_id serial PRIMARY KEY,
    detector_id   bigint NOT NULL REFERENCES detector (detector_id) ON DELETE CASCADE ON UPDATE CASCADE,
    capture_id    integer NOT NULL REFERENCES traffic_capture (capture_id) ON DELETE RESTRICT ON UPDATE CASCADE,
    owner_id      integer REFERENCES analyst (analyst_id) ON DELETE SET NULL,
    name          varchar(120) NOT NULL,
    focus_vector  vector_kind NOT NULL,
    hypothesis    text,
    launched_on   date NOT NULL DEFAULT CURRENT_DATE,
    UNIQUE (detector_id, name)
);

-- Испытания (прогоны)
CREATE TABLE trial (
    trial_id      bigserial PRIMARY KEY,
    experiment_id integer NOT NULL REFERENCES experiment (experiment_id) ON DELETE CASCADE,
    attempt       smallint NOT NULL CHECK (attempt BETWEEN 1 AND 50),
    outcome       trial_outcome NOT NULL DEFAULT 'planned',
    started       timestamptz NOT NULL DEFAULT now(),
    train_time    interval CHECK (train_time >= interval '0'),
    accuracy      numeric(4, 3) CHECK (accuracy BETWEEN 0 AND 1),
    f1            numeric(4, 3) CHECK (f1 BETWEEN 0 AND 1),
    fp_rate       real CHECK (fp_rate BETWEEN 0 AND 1),
    threshold     numeric(3, 2) NOT NULL DEFAULT 0.50 CHECK (threshold > 0 AND threshold < 1),
    used_gpu      boolean NOT NULL DEFAULT false,
    top_features  text[] NOT NULL DEFAULT '{}',
    UNIQUE (experiment_id, attempt),
    CONSTRAINT trial_finished_has_metrics CHECK (outcome <> 'finished' OR (accuracy IS NOT NULL AND f1 IS NOT NULL))
);
