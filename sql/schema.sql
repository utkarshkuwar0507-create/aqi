-- AirScope warehouse. Regenerate with python -m scripts.render_schema.
CREATE SCHEMA IF NOT EXISTS raw;
CREATE SCHEMA IF NOT EXISTS staging;
CREATE SCHEMA IF NOT EXISTS core;
CREATE SCHEMA IF NOT EXISTS analytics;
CREATE TABLE IF NOT EXISTS analytics.daily_aqi (
	city VARCHAR NOT NULL, 
	source VARCHAR NOT NULL, 
	day DATE NOT NULL, 
	aqi INTEGER, 
	updated VARCHAR NOT NULL, 
	payload JSONB NOT NULL, 
	PRIMARY KEY (city, source, day)
);
CREATE TABLE IF NOT EXISTS analytics.forecasts (
	city VARCHAR NOT NULL, 
	source VARCHAR NOT NULL, 
	day DATE NOT NULL, 
	model_id VARCHAR NOT NULL, 
	value INTEGER NOT NULL, 
	issued VARCHAR NOT NULL, 
	PRIMARY KEY (city, source, day, model_id)
);
CREATE TABLE IF NOT EXISTS analytics.models (
	city VARCHAR NOT NULL, 
	source VARCHAR NOT NULL, 
	report JSONB NOT NULL, 
	artifact BYTEA NOT NULL, 
	PRIMARY KEY (city, source)
);
CREATE TABLE IF NOT EXISTS analytics.monitoring (
	city VARCHAR NOT NULL, 
	source VARCHAR NOT NULL, 
	checked VARCHAR NOT NULL, 
	payload JSONB NOT NULL, 
	PRIMARY KEY (city, source, checked)
);
CREATE TABLE IF NOT EXISTS core.hourly (
	city VARCHAR NOT NULL, 
	source VARCHAR NOT NULL, 
	station VARCHAR NOT NULL, 
	variable VARCHAR NOT NULL, 
	stamp VARCHAR NOT NULL, 
	value FLOAT NOT NULL, 
	run_id VARCHAR NOT NULL, 
	PRIMARY KEY (city, source, station, variable, stamp)
);
CREATE TABLE IF NOT EXISTS raw.responses (
	run_id VARCHAR NOT NULL, 
	request_no INTEGER NOT NULL, 
	source VARCHAR NOT NULL, 
	payload JSONB NOT NULL, 
	PRIMARY KEY (run_id, request_no)
);
CREATE TABLE IF NOT EXISTS staging.pipeline_runs (
	id VARCHAR NOT NULL, 
	city VARCHAR NOT NULL, 
	source VARCHAR NOT NULL, 
	started VARCHAR NOT NULL, 
	ended VARCHAR, 
	status VARCHAR NOT NULL, 
	report JSONB NOT NULL, 
	PRIMARY KEY (id)
);
CREATE TABLE IF NOT EXISTS staging.validated (
	run_id VARCHAR NOT NULL, 
	batch INTEGER NOT NULL, 
	payload JSONB NOT NULL, 
	PRIMARY KEY (run_id, batch)
);
