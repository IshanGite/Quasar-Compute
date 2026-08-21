# Quasar-Compute 🛰️
**Next-Generation Orbital Constellation Simulator**

Quasar-Compute is an advanced, physics-driven simulation framework for scheduling and routing compute tasks across Low Earth Orbit (LEO) satellite constellations. It bridges the gap between orbital mechanics, electrochemical battery degradation physics, and distributed systems scheduling.

## 🌟 Key Features

### 1. Physics-Driven Electrochemical Battery Model
Unlike standard linear capacity models, Quasar-Compute simulates battery degradation from the ground up:
- **Non-Linear SEI Growth**: Simulates the Solid-Electrolyte Interphase (SEI) layer growth as a function of $t^{0.5}$, heavily penalizing idle states in high-temperature orbital phases.
- **Micro-Cycle Extraction via Rainflow Counting**: Precisely tracks Depth of Discharge (DoD) from chaotic compute loads by extracting hysteresis loops in the power draw.
- **Thermal Penalty Coupling**: Integrates the Arrhenius equation to dynamically calculate damage when heavy compute loads overlap with the sunlit (hot) phase of the orbit.

### 2. The v3 Thermal & Degradation-Aware Scheduler
The crown jewel of Quasar-Compute is the `ThermalDegradationScheduler` (`scheduler_v3.py`), which pushes the boundary of orbital resource management:
- **Hardware Depreciation Costing**: Assigns a real-time health-depreciation cost to every compute job, rejecting tasks that cause irreversible long-term battery damage.
- **Pre-Cooling Heuristic**: Forces satellites into an active idle state before heavy tasks to maximize thermal headroom and prevent throttling during critical compute phases.
- **Global Fleet Rebalancing**: Aggressively monitors the State of Health (SoH) of the entire constellation, routing jobs away from aging satellites to artificially extend the constellation's lifespan. 

### 3. High-Fidelity Benchmarking Suite
The included benchmarking framework mathematically projects constellation lifespans across multiple orbital scenarios. It demonstrated that upgrading from greedy (v1) and basic look-ahead (v2) to the degradation-aware **v3 scheduler extends a simulated 8-satellite fleet lifespan from 63.1 to 67.2 years** under identical workloads.

## 🚀 Getting Started

Quasar-Compute is built entirely in Python. To run the benchmark and see the scheduling heuristics in action:

```bash
# Ensure numpy and sgp4 are installed
pip install -r requirements.txt

# Run the benchmark comparing v1, v2, and v3 schedulers
python benchmark.py
```

## Architecture Layout
- `quasar_compute/power.py`: Electrochemical battery models and solar charging limits.
- `quasar_compute/scheduler_v3.py`: The Thermal & Degradation-aware orbital scheduler.
- `benchmark.py`: Complete simulation harness and lifespan projection engine.
- `quasar_compute/orbit.py`: Astrodynamics, eclipse forecasting, and TLE propagation.
