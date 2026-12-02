CREATE TABLE IF NOT EXISTS cases(id text PRIMARY KEY, owner text NOT NULL, title text NOT NULL, description text NOT NULL, jurisdiction text NOT NULL, incident_date date NOT NULL, created_at timestamptz DEFAULT now());
CREATE TABLE IF NOT EXISTS documents(id text PRIMARY KEY, case_id text REFERENCES cases(id), name text NOT NULL, path text NOT NULL, status text DEFAULT 'PENDING', error text);
CREATE TABLE IF NOT EXISTS laws(id text PRIMARY KEY, title text NOT NULL, jurisdiction text NOT NULL, source_url text NOT NULL, effective_from date NOT NULL, effective_to date, body text NOT NULL, digest text NOT NULL, approved boolean DEFAULT false, checked_at timestamptz, change_detected boolean DEFAULT false);
CREATE TABLE IF NOT EXISTS jurors(id text PRIMARY KEY, name text NOT NULL, instructions text NOT NULL, enabled boolean DEFAULT true);
CREATE TABLE IF NOT EXISTS jobs(id text PRIMARY KEY, case_id text REFERENCES cases(id), status text DEFAULT 'PENDING', result jsonb, error text, created_at timestamptz DEFAULT now(), mode text NOT NULL DEFAULT 'STANDARD');
INSERT INTO jurors(id,name,instructions) VALUES ('facts','Neutral facts','Distinguish claims from established facts'),('a','Party A','Assess strongest supported arguments for party A'),('b','Party B','Assess strongest supported arguments for party B'),('evidence','Evidence analyst','Identify contradictions and evidence gaps'),('challenge','Devils advocate','Challenge unsupported assumptions') ON CONFLICT DO NOTHING;

ALTER TABLE laws ADD COLUMN IF NOT EXISTS status text DEFAULT 'DRAFT';
ALTER TABLE laws ADD COLUMN IF NOT EXISTS error text;
ALTER TABLE laws ADD COLUMN IF NOT EXISTS source_digest text;
ALTER TABLE cases ADD COLUMN IF NOT EXISTS category text DEFAULT 'General';
ALTER TABLE jobs ADD COLUMN IF NOT EXISTS progress jsonb;
ALTER TABLE jobs ADD COLUMN IF NOT EXISTS mode text NOT NULL DEFAULT 'STANDARD';
