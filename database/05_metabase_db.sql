-- Separate application database for Metabase's own metadata (keeps the
-- warehouse clean). Runs once, on first container initialization.
CREATE DATABASE metabase_app;
