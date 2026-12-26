-- Runs once, when the database volume is first created.
CREATE EXTENSION IF NOT EXISTS vector;

-- One schema per component. A component only touches its own schema;
-- it gets other components' data through their API or events.
CREATE SCHEMA auth;
CREATE SCHEMA ingestion;
CREATE SCHEMA retriever;
CREATE SCHEMA answer;
CREATE SCHEMA notification;
CREATE SCHEMA report;
