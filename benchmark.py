#!/usr/bin/env python3
"""Benchmark: Compare v1 (greedy), v2 (look-ahead) and v3 (degradation-aware).

Runs identical workloads with each scheduler and compares:
- Job completion rate
- Fleet utilization
- Preemption count
- Time to complete all jobs
"""

import contextlib
import io
import json
import sys
from datetime import datetime, timedelta, timezone
from copy import deepcopy

from quasar_compute.simulator import Simulation, SimulationConfig
from quasar_compute.scheduler import OrbitalScheduler, ComputeJob, JobType
from quasar_compute.scheduler_v2 import LookAheadScheduler
from quasar_compute.orbit import predict_eclipse_windows
from quasar_compute.power import BatteryAgingModel


def discharge_swings(levels, min_swing=0.005):
    """Depths (0-1) of each peak-to-trough drop in a battery level series."""
    swings, peak, trough = [], levels[0], levels[0]
    for level in levels[1:]:
        if level < trough:
            trough = level
        elif level - trough >= min_swing:      # recharging: the drop has ended
            if peak - trough >= min_swing:
                swings.append(peak - trough)
            peak = trough = level
        if level > peak and trough == peak:
            peak = trough = level
    if peak - trough >= min_swing:
        swings.append(peak - trough)
    return swings


def fleet_lifespan_years(sim, hours, battery_wh):
    """Mean projected years to 80% capacity, from the simulated battery levels."""
    years = []
    for node in sim.nodes:
        swings = discharge_swings([h["battery_pct"] for h in node.power_history])
        per_day = len(swings) * 24.0 / hours
        # Average in the model's own damage terms, so deep swings count properly
        depth = (sum(d ** 1.6 for d in swings) / len(swings)) ** (1 / 1.6) if swings else 0.0
        model = BatteryAgingModel(initial_capacity_wh=battery_wh, capacity_wh=battery_wh)
        years.append(model.predict_eol(per_day, depth * 100) / 365.0)
    return sum(years) / len(years)


def run_benchmark(n_sats=8, hours=12, n_jobs=60, solar_watts=800, battery_wh=2000, seed=42, save=True):
    """Run both schedulers on the same workload."""
    print("=" * 70)
    print("  SCHEDULER BENCHMARK: v1 (Greedy), v2 (Look-Ahead), v3 (Degradation)")
    print("=" * 70)
    print(f"  Config: {n_sats} sats, {hours}h, {n_jobs} jobs")
    print(f"  Power: {solar_watts}W solar, {battery_wh}Wh battery")
    print(f"  (Constrained power to stress-test scheduling)\n")

    # Run v1 (greedy)
    print("--- v1: Greedy Scheduler ---")
    config_v1 = SimulationConfig(
        n_satellites=n_sats, sim_duration_hours=hours,
        n_jobs=n_jobs, solar_panel_watts=solar_watts,
        battery_capacity_wh=battery_wh, job_seed=seed,
    )
    sim_v1 = Simulation(config_v1)
    sim_v1.setup()
    results_v1 = sim_v1.run()
    sim_v1.print_report()

    # Run v2 (look-ahead)
    print("\n--- v2: Look-Ahead Scheduler ---")
    config_v2 = SimulationConfig(
        n_satellites=n_sats, sim_duration_hours=hours,
        n_jobs=n_jobs, solar_panel_watts=solar_watts,
        battery_capacity_wh=battery_wh, job_seed=seed,
    )
    sim_v2 = Simulation(config_v2)

    # Replace scheduler with v2 before setup
    v2_scheduler = LookAheadScheduler()
    sim_v2.scheduler = v2_scheduler
    sim_v2.setup()

    # Pre-compute eclipse forecasts for v2
    print("  Pre-computing eclipse forecasts for look-ahead...")
    for node in sim_v2.nodes:
        windows = predict_eclipse_windows(
            node.satellite, config_v2.start_time, config_v2.sim_duration_hours
        )
        v2_scheduler.set_eclipse_forecast(node.name, windows)
    print(f"  Eclipse forecasts ready for {len(sim_v2.nodes)} satellites")

    results_v2 = sim_v2.run()
    sim_v2.print_report()

    # Run v3 (thermal-degradation aware)
    print("\n--- v3: Thermal/Degradation-Aware Scheduler ---")
    from quasar_compute.scheduler_v3 import ThermalDegradationScheduler
    config_v3 = SimulationConfig(
        n_satellites=n_sats, sim_duration_hours=hours,
        n_jobs=n_jobs, solar_panel_watts=solar_watts,
        battery_capacity_wh=battery_wh, job_seed=seed,
    )
    sim_v3 = Simulation(config_v3)

    v3_scheduler = ThermalDegradationScheduler()
    sim_v3.scheduler = v3_scheduler
    sim_v3.setup()

    print("  Pre-computing eclipse forecasts for v3...")
    for node in sim_v3.nodes:
        windows = predict_eclipse_windows(
            node.satellite, config_v3.start_time, config_v3.sim_duration_hours
        )
        v3_scheduler.set_eclipse_forecast(node.name, windows)
        v3_scheduler.register_satellite(node.name, initial_capacity_wh=battery_wh)

    results_v3 = sim_v3.run()
    sim_v3.print_report()
    
    # Same calculation for every scheduler, from its own simulated battery
    life_v1, life_v2, life_v3 = (fleet_lifespan_years(s, hours, battery_wh)
                                 for s in (sim_v1, sim_v2, sim_v3))

    # Compare
    print("\n" + "=" * 70)
    print("  COMPARISON (v1 vs v2 vs v3)")
    print("=" * 70)

    metrics = [
        ("Jobs Completed", results_v1["scheduler"]["completed"], results_v2["scheduler"]["completed"], results_v3["scheduler"]["completed"]),
        ("Fleet Utilization %", results_v1["fleet_utilization_pct"], results_v2["fleet_utilization_pct"], results_v3["fleet_utilization_pct"]),
        ("Compute Hours", results_v1["total_compute_hours"], results_v2["total_compute_hours"], results_v3["total_compute_hours"]),
        ("Preemptions", results_v1["preemption_events"], results_v2["preemption_events"], results_v3["preemption_events"]),
        ("Projected Lifespan (yrs)", life_v1, life_v2, life_v3),
    ]

    print(f"\n  {'Metric':<25} {'v1 (Greedy)':>12} {'v2 (LookAhead)':>14} {'v3 (Degradation)':>16}")
    print(f"  {'-'*75}")
    for name, v1, v2, v3 in metrics:
        if isinstance(v1, float):
            print(f"  {name:<25} {v1:>12.1f} {v2:>14.1f} {v3:>16.1f}")
        else:
            print(f"  {name:<25} {v1:>12} {v2:>14} {v3:>16}")

    # Per-satellite comparison
    print(f"\n  Per-Satellite Compute Utilization:")
    print(f"  {'Satellite':<10} {'v1':>8} {'v2':>8} {'v3':>8}")
    print(f"  {'-'*40}")
    for name in results_v1["satellite_details"]:
        v1_pct = results_v1["satellite_details"][name]["compute_pct"]
        v2_pct = results_v2["satellite_details"].get(name, {}).get("compute_pct", 0)
        v3_pct = results_v3["satellite_details"].get(name, {}).get("compute_pct", 0)
        print(f"  {name:<10} {v1_pct:>7.1f}% {v2_pct:>7.1f}% {v3_pct:>7.1f}%")

    print(f"\n{'=' * 70}")

    # Save results
    comparison = {
        "config": {"n_sats": n_sats, "hours": hours, "n_jobs": n_jobs,
                    "solar_watts": solar_watts, "battery_wh": battery_wh},
        "v1_greedy": results_v1,
        "v2_lookahead": results_v2,
        "v3_degradation": results_v3,
    }
    if save:
        with open("examples/scheduler_benchmark.json", "w") as f:
            json.dump(comparison, f, indent=2)
        print("  Results saved to examples/scheduler_benchmark.json")
    return life_v1, life_v2, life_v3


def compare_workloads(seeds=(42, 1, 2, 3, 4, 5, 6, 7, 8)):
    """Projected lifespans on several random job lists, one line each."""
    rows = []
    print("Projected years to 80% battery capacity")
    print(f"{'seed':>4} {'v1':>6} {'v2':>6} {'v3':>6} {'v3 vs v2':>9}")
    for seed in seeds:
        with contextlib.redirect_stdout(io.StringIO()):
            v1, v2, v3 = run_benchmark(seed=seed, save=False)
        rows.append(v3 / v2 - 1)
        print(f"{seed:>4} {v1:>6.1f} {v2:>6.1f} {v3:>6.1f} {rows[-1]:>+9.1%}")
    print(f"v3 beat v2 on {sum(r > 0 for r in rows)} of {len(rows)}; mean gain {sum(rows) / len(rows):+.1%}")


if __name__ == "__main__":
    if "--workloads" in sys.argv:
        compare_workloads()
    else:
        run_benchmark()
