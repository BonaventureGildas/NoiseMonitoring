"""Rapport Markdown à partir des JSON réels de results/ (aucune valeur inventée).

python scripts/benchmarks/benchmark_report.py  ->  results/benchmark_report.md
"""
import json
import sys
from pathlib import Path


def fmt(v, digits: int = 2) -> str:
    return "-" if v is None else f"{v:.{digits}f}"


def build_report(results_dir: Path) -> str:
    writes = [json.loads(p.read_text(encoding="utf-8")) for p in sorted(results_dir.glob("write_*.json"))]
    reads = [json.loads(p.read_text(encoding="utf-8")) for p in sorted(results_dir.glob("read_*.json"))]
    lines = ["# Rapport de benchmarks NoiseMonitoring", "",
             "Valeurs mesurées lors des exécutions listées ; elles dépendent du réseau, de la base et de la machine.", ""]
    lines += ["## Écritures", ""]
    if writes:
        lines += ["| Date (UTC) | Base | Capteurs | Tours | Workers | Générées | OK | Échecs | Durée (s) | Mesures/s | Lat. moy (ms) | min | max | p95 | Délai moy (ms) |",
                  "|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|"]
        for r in writes:
            c, lat, dl = r["conditions"], r["write_latency_ms"], r["transmission_delay_ms"]
            lines.append(
                f"| {r['run_at'][:19]} | {c['database']} | {c['sensors']} | {c['rounds']} | {c['workers']} | "
                f"{r['measurements_generated']} | {r['writes_succeeded']} | {r['writes_failed']} | {fmt(r['duration_s'])} | "
                f"{fmt(r['throughput_measurements_per_s'], 1)} | {fmt(lat['mean'])} | {fmt(lat['min'])} | {fmt(lat['max'])} | "
                f"{fmt(lat['p95'])} | {fmt(dl['mean'])} |"
            )
        lines += ["", "Une mesure = 2 INSERT (deux tables). Le délai measured_at -> received_at inclut l'attente "
                  "dans la file des workers ; en simulation l'horloge est unique (pas de dérive d'horloge)."]
    else:
        lines.append("Aucun résultat d'écriture. Lancez write_benchmark.py.")
    lines += ["", "## Lectures", ""]
    if reads:
        lines += ["| Date (UTC) | Base | Requête | Itérations | Lignes lues | Req/s | Lignes/s | Lat. moy (ms) | p95 (ms) |",
                  "|---|---|---|---|---|---|---|---|---|"]
        for r in reads:
            for name in ("by_sensor_day", "by_time_bucket", "latest_20"):
                m = r[name]
                lines.append(
                    f"| {r['run_at'][:19]} | {r['conditions']['database']} | {name} | {m['iterations']} | {m['rows_read']} | "
                    f"{fmt(m['queries_per_s'], 1)} | {fmt(m['rows_per_s'], 1)} | {fmt(m['latency_ms']['mean'])} | {fmt(m['latency_ms']['p95'])} |"
                )
    else:
        lines.append("Aucun résultat de lecture. Lancez read_benchmark.py.")
    return "\n".join(lines) + "\n"


def main() -> int:
    results = Path(sys.argv[1] if len(sys.argv) > 1 else "results")
    results.mkdir(exist_ok=True)
    out = results / "benchmark_report.md"
    out.write_text(build_report(results), encoding="utf-8")
    print(f"Rapport écrit : {out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
