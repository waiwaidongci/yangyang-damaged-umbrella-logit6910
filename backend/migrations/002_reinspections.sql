CREATE TABLE reinspections (
    id uuid PRIMARY KEY,
    dataset_id uuid NOT NULL REFERENCES datasets(id),
    observation_ids jsonb NOT NULL CHECK (jsonb_typeof(observation_ids) = 'array'),
    was_donor integer CHECK (was_donor IN (0,1)),
    note text NOT NULL CHECK (char_length(note) BETWEEN 8 AND 600),
    created_by uuid NOT NULL REFERENCES users(id),
    created_at timestamptz NOT NULL DEFAULT now(),
    confirmed_by uuid REFERENCES users(id),
    confirmed_at timestamptz,
    CHECK ((confirmed_by IS NULL) = (confirmed_at IS NULL))
);
CREATE UNIQUE INDEX reinspections_content
    ON reinspections (dataset_id, observation_ids, (COALESCE(was_donor, -1)), note);
CREATE INDEX reinspections_confirmed
    ON reinspections (dataset_id, confirmed_at, id) WHERE confirmed_at IS NOT NULL;
CREATE TABLE release_halts (
    run_id uuid PRIMARY KEY REFERENCES runs(id),
    reason text NOT NULL CHECK (reason IN ('group_leak','score_below_threshold','recheck_uncomputable')),
    detail jsonb NOT NULL,
    reinspection_id uuid REFERENCES reinspections(id),
    created_at timestamptz NOT NULL DEFAULT now()
);
