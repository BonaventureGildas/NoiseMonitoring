
-- NOISE MONITORING : SCHEMA CASSANDRA
-- Keyspace existant : noise_monitoring

-- Informations sur les ordinateurs capteurs
CREATE TABLE IF NOT EXISTS noise_monitoring.sensors_by_id (
    sensor_id TEXT PRIMARY KEY,
    hostname TEXT,
    ip_address INET,
    os_name TEXT,
    first_seen TIMESTAMP,
    last_seen TIMESTAMP,
    last_noise_level DOUBLE
);

--  Historique des mesures par capteur et par jour
CREATE TABLE IF NOT EXISTS noise_monitoring.noise_by_sensor_day (
    sensor_id TEXT,
    day DATE,
    measured_at TIMESTAMP,
    reading_id UUID,
    noise_level DOUBLE,
    rms DOUBLE,
    hostname TEXT,
    ip_address INET,
    PRIMARY KEY ((sensor_id, day), measured_at, reading_id)
) WITH CLUSTERING ORDER BY (measured_at DESC, reading_id ASC);

--  Historique global des mesures par tranche de 10 minutes
CREATE TABLE IF NOT EXISTS noise_monitoring.noise_by_time_bucket (
    day DATE,
    bucket_start TIMESTAMP,
    measured_at TIMESTAMP,
    sensor_id TEXT,
    reading_id UUID,
    noise_level DOUBLE,
    rms DOUBLE,
    hostname TEXT,
    ip_address INET,
    PRIMARY KEY ((day, bucket_start), measured_at, sensor_id, reading_id)
) WITH CLUSTERING ORDER BY (
    measured_at DESC,
    sensor_id ASC,
    reading_id ASC
);
