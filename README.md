# NoiseMonitoring

Projet universitaire Big Data : chaque ordinateur est un **capteur sonore** (micro → RMS → niveau relatif en dBFS) qui écrit ses mesures dans **Apache Cassandra** (DataStax Astra DB Serverless). Des capteurs virtuels permettent de générer un fort volume d'écritures et de mesurer les performances.

## Architecture (Clean Architecture simplifiée)

```
src/domain/          entités (NoiseMeasurement, SensorInfo), contrat NoiseRepository, calcul des buckets   (aucune dépendance externe)
src/application/     services (collecte, simulation, lecture) + cas d'usage
src/capture/         microphone.py (sounddevice), audio_processor.py (NumPy : RMS, dBFS)
src/infrastructure/  Cassandra (connexion existante, repository, schema.cql, schema_manager), identité capteur, simulateur
src/presentation/    menu console
src/bootstrap.py     SEUL point de branchement sur cassandra_connection.py
```

## Prérequis et installation (PowerShell)

```powershell
python --version                      # 3.11.x
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
```

## Configuration développeur

- `.env` : token Astra DB uniquement pour les composants serveur/outils locaux qui accèdent directement à Astra DB. Ne jamais le distribuer.
- `config/secure-connect-noise-monitoring.zip` : Secure Connect Bundle, serveur uniquement, jamais commité ni distribué.
- Pour lancer l'API localement, définir `NOISE_API_KEY` côté serveur et `NOISE_API_URL=http://127.0.0.1:8000` + la clé de test côté client.
- En production, l'API est déployée sur Render : `https://noise-monitoring-api-vdan.onrender.com`.
- Sur Render, `NOISE_API_KEYS` contient les clés individuelles autorisées, séparées par des virgules. Une clé retirée de cette variable est immédiatement révoquée après redémarrage/rechargement du service. `NOISE_API_KEY` reste accepté pour compatibilité avec la configuration historique.
- Ne jamais mettre une clé API, le token Astra DB ou le Secure Connect Bundle dans Git, dans le code de l'exécutable ou dans un fichier distribué.
- Vérifier : `git check-ignore -v .env config/secure-connect-noise-monitoring.zip`.

## Exécutable Windows (étudiants)

Le dépôt contient un workflow GitHub Actions : `.github/workflows/build-windows.yml`.

1. Ouvrir l'onglet **Actions** du dépôt et lancer **Build Windows executable** avec **Run workflow** sur la branche `presentation-api`.
2. Une fois le workflow terminé, télécharger l'artefact **NoiseMonitoring-Windows** contenant `NoiseMonitoring.exe`.
3. L'étudiant lance `NoiseMonitoring.exe` dans PowerShell ou par double-clic. Le programme utilise par défaut l'API Render et demande une clé individuelle (saisie masquée).
4. Communiquer à chaque étudiant sa propre clé d'accès. L'administrateur ajoute les clés autorisées dans `NOISE_API_KEYS` sur Render. Ne pas distribuer une clé partagée entre toute la classe.
5. Pour publier une Release téléchargeable : créer et pousser un tag versionné, par exemple `git tag v1.0.0` puis `git push origin v1.0.0`. Le workflow construit l'EXE et l'attache automatiquement à la GitHub Release.

L'exécutable est compilé sur Windows avec Python 3.11 et PyInstaller ; Python et les dépendances ne sont donc pas à installer sur les postes étudiants. Le microphone doit être accessible dans les paramètres de confidentialité Windows. Le premier démarrage peut être ralenti par le démarrage à froid de Render.

**Sécurité :** une clé saisie par l'utilisateur n'est pas intégrée en clair dans le binaire, mais reste une information que son détenteur peut récupérer et partager. Les clés individuelles et révocables limitent l'impact d'une fuite ; ce mécanisme n'est pas un système d'identité forte. Pour un déploiement à grande échelle, prévoir un enrôlement des appareils avec jetons courts renouvelables.

## Utilisation développeur

```powershell
python scripts/setup_schema.py                 # dry-run : affiche CREATE/ALTER nécessaires, ne modifie rien
python scripts/setup_schema.py --apply         # exécute (jamais de DROP)
python main.py                                 # menu interactif local avec Cassandra
python scripts/run_collection.py --list-devices
python scripts/run_collection.py --duration 60 # micro réel via API HTTP
python scripts/run_simulation.py --sensors 20 --rounds 30 --workers 8
```

## Tests

```powershell
python -m pytest                    # unitaires : sans Internet ni token (fausse session Cassandra)
python -m pytest -m integration     # intégration Astra DB réelle (écrit 1 mesure "sim-integration-test")
```

## Benchmarks

```powershell
python scripts/benchmarks/write_benchmark.py --database astra --sensors 20 --rounds 50 --workers 16
python scripts/benchmarks/read_benchmark.py  --database astra --iterations 30
python scripts/benchmarks/benchmark_report.py     # -> results/benchmark_report.md
```
`--database` est une étiquette que vous indiquez (astra ou local) : le script ne peut pas le deviner. Les rapports ne contiennent que des valeurs mesurées. Une mesure = 2 INSERT (une par table historique). Le « délai » `received_at - measured_at` est exact en simulation sur une seule machine ; avec plusieurs ordinateurs il dépend de la synchronisation des horloges.

## Vérifier les données dans Cassandra (CQL Console d'Astra)

```sql
SELECT sensor_id, hostname, last_seen, last_noise_level FROM sensors_by_id;
SELECT * FROM noise_by_sensor_day WHERE sensor_id='sim-sensor-000' AND day='2026-11-23' LIMIT 10;
SELECT * FROM noise_by_time_bucket WHERE day='2026-11-23' AND bucket_start='2026-11-23 12:40:00+0000' LIMIT 10;
```
(Remplacez date et heure par celles du jour de la démo.)

## Visualisation

Grafana n'a **pas** de connecteur Cassandra officiel natif : il faut un plugin tiers ou un intermédiaire, non testé ici. Solution intermédiaire fournie : `python scripts/export_csv.py --hours 6` → `results/measurements.csv` (Excel, ou source CSV/Infinity dans Grafana). Le `docker-compose.yml` existant n'est pas modifié.

## Modélisation et compromis

- `sensors_by_id` : registre des capteurs.
- `noise_by_sensor_day` (partition capteur+jour) : historique d'un capteur ; ≤ 86 400 lignes/jour à 1 mesure/s.
- `noise_by_time_bucket` (partition jour+tranche de 10 min) : vue globale ; ~600 lignes par capteur et par tranche à 1 mesure/s.
- Les mesures sont dupliquées (dénormalisation) : écriture plus coûteuse, lectures par clé de partition, sans `ALLOW FILTERING`.
- **Les deux écritures ne sont pas atomiques.** Chaque INSERT échoué est retenté une fois ; sinon `PartialWriteError` indique la table en défaut et contient la mesure. L'INSERT est idempotent : rappeler `save_measurement` avec cette mesure répare l'incohérence.

## Niveau sonore : à expliquer

`noise_level` = `20·log10(RMS)` en **dBFS** (0 = pleine échelle numérique, silence ≈ -100). C'est un niveau **relatif**, dépendant du micro et des réglages Windows. Ce n'est pas du dB SPL (il faudrait un étalonnage avec un sonomètre).

## Limites

Pas d'étalonnage acoustique ; données simulées dans la même base que les réelles (identifiables par le préfixe `sim-` et l'IP 198.18.x.x) ; horloges non synchronisées entre PC ; lecture « dernières mesures » limitée à une fenêtre de temps (6 h) pour éviter tout filtrage ; Grafana non intégré.
