# Quasar-Compute

A simulator for computing on satellites: orbits, solar power, batteries, heat, job scheduling, radiation, network links and cost.

**This is a modified copy of [orbital-compute](https://github.com/ShipItAndPray/orbital-compute) by ShipItAndPray (MIT licence).** The simulator, its modules, the web pages in `docs/` and almost all of the tests are their work. I renamed the package, changed the battery model, and added a third scheduler.

## What I changed

| File | Change |
|---|---|
| `quasar_compute/power.py` | Battery ageing now combines calendar fade, which grows with the square root of time, and fade from charge cycles. The end-of-life estimate solves both together. |
| `quasar_compute/scheduler_v3.py` | A scheduler that scores each satellite on battery, temperature and battery health, and idles hot satellites. |
| `benchmark.py` | Compares the three schedulers on the same jobs, using the battery levels recorded in each run. |

## Does the new scheduler help?

In simulation, a little. This is the projected number of years until batteries fall to 80% of their capacity, for nine random job lists:

| Job list | v1 | v2 | v3 | v3 against v2 |
|---:|---:|---:|---:|---:|
| 42 | 31.6 | 33.2 | 33.8 | +1.8% |
| 1 | 33.6 | 33.5 | 35.3 | +5.3% |
| 2 | 33.5 | 33.1 | 35.2 | +6.3% |
| 3 | 34.6 | 32.7 | 35.9 | +9.9% |
| 4 | 34.2 | 33.9 | 36.4 | +7.4% |
| 5 | 31.5 | 31.1 | 36.1 | +15.8% |
| 6 | 31.1 | 30.7 | 34.3 | +11.9% |
| 7 | 31.0 | 30.4 | 31.7 | +4.3% |
| 8 | 30.9 | 30.3 | 32.4 | +6.8% |

The average gain over v2 is 7.7%. Run it yourself:

```bash
pip install -e . numpy
python benchmark.py               # one job list, in detail
python benchmark.py --workloads   # the table above
```

Read these numbers with care:

- They come from a simulation of a few hours, extended to decades. No real battery data was used, so the comparison means more than the years do.
- The battery constants are simple assumptions, not a fit to a particular cell.
- The battery-health term is currently the same for every job on a satellite, so it does not change which job is chosen. Temperature and battery level do the work.

## Correction

Earlier versions of this README said the scheduler raised battery life from 63.1 to 67.2 years and that the model used rainflow cycle counting. Neither was right. The benchmark used different wear factors for each scheduler, and no rainflow counting was implemented. Both are fixed, along with a temperature term in v3 that had the wrong sign.

## Run the simulator and tests

```bash
python run_sim.py
python -m unittest discover tests
```

For the full guide to the modules, see the [original project](https://github.com/ShipItAndPray/orbital-compute).

## Licence

MIT, as in the original. See [LICENSE](LICENSE).
