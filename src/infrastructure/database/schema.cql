-- Schéma NoiseMonitoring (keyspace existant : noise_monitoring).
-- Source de vérité unique : schema_manager.py lit ce fichier pour créer les tables
-- manquantes et ajouter (ALTER TABLE ... ADD) les colonnes manquantes. Rien n'est supprimé.
--
-- Choix de modélisation (orientée requêtes) :
--  * noise_by_sensor_day  : "historique d'un capteur un jour donné". Partition = (capteur, jour)
--    -> au plus 86 400 lignes/jour à 1 mesure/s : partition bornée.
--  * noise_by_time_bucket : "tous les capteurs sur une tranche de 10 min". Partition = (jour, tranche)
--    -> taille = nb_capteurs x 600 lignes à 1 mesure/s : bornée tant que le parc reste raisonnable.
--  * Les mesures sont dupliquées dans les deux tables (dénormalisation Cassandra) : on paie
--    en écriture/stockage pour des lectures par clé de partition, sans ALLOW FILTERING.
--  * Les deux écritures ne sont PAS atomiques ; voir PartialWriteError et le README.

CREATE TABLE IF NOT EXISTS sensors_by_id (
    sensor_id TEXT,
    hostname TEXT,
    ip_address INET,
    os_name TEXT,
    first_seen TIMESTAMP,
    last_seen TIMESTAMP,
    last_noise_level DOUBLE,
    PRIMARY KEY (sensor_id)
);

CREATE TABLE IF NOT EXISTS noise_by_sensor_day (
    sensor_id TEXT,
    day DATE,
    measured_at TIMESTAMP,
    reading_id UUID,
    noise_level DOUBLE,
    rms DOUBLE,
    hostname TEXT,
    ip_address INET,
    received_at TIMESTAMP,
    sample_rate_hz INT,
    window_duration_ms INT,
    PRIMARY KEY ((sensor_id, day), measured_at, reading_id)
) WITH CLUSTERING ORDER BY (measured_at DESC, reading_id ASC);

CREATE TABLE IF NOT EXISTS noise_by_time_bucket (
    day DATE,
    bucket_start TIMESTAMP,
    measured_at TIMESTAMP,
    sensor_id TEXT,
    reading_id UUID,
    noise_level DOUBLE,
    rms DOUBLE,
    hostname TEXT,
    ip_address INET,
    received_at TIMESTAMP,
    sample_rate_hz INT,
    window_duration_ms INT,
    PRIMARY KEY ((day, bucket_start), measured_at, sensor_id, reading_id)
) WITH CLUSTERING ORDER BY (measured_at DESC, sensor_id ASC, reading_id ASC);

-- Notes vocales : TEXTE transcrit localement (jamais l'audio), conservé 30 jours (vie privée).
--  * Requête servie : "notes d'un capteur un jour donné, les plus récentes d'abord".
--  * Partition = (capteur, jour) : bornée (max 10 notes/minute côté client, 500 caractères chacune).
--  * default_time_to_live : Cassandra supprime seule les notes au bout de 2 592 000 s (30 jours).
CREATE TABLE IF NOT EXISTS voice_notes_by_sensor_day (
    sensor_id TEXT,
    day DATE,
    measured_at TIMESTAMP,
    note_id UUID,
    hostname TEXT,
    transcript TEXT,
    duration_ms INT,
    language TEXT,
    confidence DOUBLE,
    received_at TIMESTAMP,
    PRIMARY KEY ((sensor_id, day), measured_at, note_id)
) WITH CLUSTERING ORDER BY (measured_at DESC, note_id ASC)
  AND default_time_to_live = 2592000;

-- Extraits audio des notes vocales (option --voice-audio) : un fichier WAV court (<= ~14 s, <= 450 Ko).
--  * Requête servie : "l'audio d'une note" -> clé de partition = note_id : UNE ligne par partition, jamais
--    de partition qui grossit (limite Astra : 10 Mo par valeur, avertissement à 100 Mo par partition).
--  * Rétention plus courte que le texte (7 jours = 604 800 s) : la voix est plus sensible que sa transcription.
CREATE TABLE IF NOT EXISTS voice_audio_by_note (
    note_id UUID,
    sensor_id TEXT,
    measured_at TIMESTAMP,
    duration_ms INT,
    audio_format TEXT,
    audio BLOB,
    PRIMARY KEY (note_id)
) WITH default_time_to_live = 604800;
