from __future__ import annotations

"""Advanced orbit-aware scheduler with degradation-cost balancing.

Improvements over v2 scheduler:
- Battery Degradation Cost: scores jobs inversely to the battery damage they cause
- Thermal Pre-cooling: forces an idle state before heavy compute to maximize thermal headroom
- Fleet Rebalancing: aggressively favors satellites with less cumulative degradation
"""

from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Dict, List, Optional, Tuple

from .scheduler import ComputeJob, JobStatus, ScheduleDecision
from .scheduler_v2 import LookAheadScheduler
from .power import BatteryAgingModel


class ThermalDegradationScheduler(LookAheadScheduler):
    """v3 Scheduler: Balances thermal limits with long-term battery degradation."""

    def __init__(self, eclipse_forecasts: Optional[Dict[str, List[Tuple[datetime, datetime]]]] = None):
        super().__init__(eclipse_forecasts)
        self.sat_health: Dict[str, BatteryAgingModel] = {}
        self.sat_thermal_margin: Dict[str, float] = {}  # 0.0 to 1.0 margin

    def register_satellite(self, sat_name: str, initial_capacity_wh: float = 5000.0):
        if sat_name not in self.sat_health:
            self.sat_health[sat_name] = BatteryAgingModel(initial_capacity_wh=initial_capacity_wh)
            self.sat_thermal_margin[sat_name] = 1.0

    def decide(self, satellite_name: str, timestamp: datetime,
               power_available_w: float, battery_pct: float,
               thermal_can_compute: bool, thermal_throttle: float,
               in_eclipse: bool) -> ScheduleDecision:
        """Enhanced scheduling decision with degradation and thermal heuristics."""
        
        if satellite_name not in self.sat_health:
            self.register_satellite(satellite_name)
            
        current_job = self.running_jobs.get(satellite_name)
        health_model = self.sat_health[satellite_name]

        # 1. Update battery health model continuously
        # (Assuming 1 minute timesteps for simple DoD accumulation mapping)
        if current_job and not in_eclipse:
            # Drawing compute power
            health_model.calendar_age(1.0/60.0, temp_c=30.0 + (1.0-thermal_throttle)*10)
            
        elif in_eclipse:
            # Eclipse means discharging, we cycle it
            dod_increment = (1.0 - battery_pct) * 100.0
            health_model.cycle(dod_pct=dod_increment, temp_c=10.0)

        # 2. Check current job preemptions
        if current_job:
            must_preempt = False
            reason = ""

            if not thermal_can_compute:
                must_preempt = True
                reason = "thermal limit critical"
            elif battery_pct < current_job.min_battery_pct:
                must_preempt = True
                reason = f"battery critically low ({battery_pct:.0%})"
            elif health_model.soh_pct < 85.0 and in_eclipse:
                # v3 Heuristic: Aggressive preempt if health is bad and in eclipse to save cycles
                must_preempt = True
                reason = f"degradation mitigation (SoH: {health_model.soh_pct:.1f}%)"

            if must_preempt:
                if current_job.checkpointable:
                    current_job.status = JobStatus.PREEMPTED
                    self.job_queue.insert(0, current_job)
                else:
                    current_job.status = JobStatus.FAILED
                    current_job.progress_seconds = 0.0

                del self.running_jobs[satellite_name]
                d = ScheduleDecision(satellite_name, timestamp, "pause", current_job, reason)
                self.schedule_log.append(d)
                return d

            return ScheduleDecision(satellite_name, timestamp, "run", current_job, "continuing")

        # No current job - check if we should cool down
        if not thermal_can_compute or thermal_throttle > 0.8:
            d = ScheduleDecision(satellite_name, timestamp, "idle", reason="thermal pre-cooling")
            self.schedule_log.append(d)
            return d

        if in_eclipse and battery_pct < 0.80:
            d = ScheduleDecision(satellite_name, timestamp, "charge", reason=f"eclipse charging ({battery_pct:.0%})")
            self.schedule_log.append(d)
            return d

        # 3. Score candidate jobs
        sunlit_remaining = self._sunlit_remaining(satellite_name, timestamp)
        best_job = None
        best_score = -float('inf')
        best_idx = -1

        for i, job in enumerate(self.job_queue):
            if job.status in (JobStatus.COMPLETED, JobStatus.RUNNING):
                continue
            if job.power_watts > power_available_w:
                continue
            if battery_pct < job.min_battery_pct:
                continue

            score = 0.0

            # Standard priorities
            score += (10 - job.priority) * 10
            score += self._deadline_urgency(job, timestamp) * 50

            # Eclipse handling
            if self._can_finish_before_eclipse(job, satellite_name, timestamp):
                score += 30
            elif in_eclipse:
                # Heavily penalize eclipse compute in v3 to save battery cycles
                score -= 60 

            # Degradation Rebalancing Heuristic:
            # If this satellite is highly degraded, penalize taking heavy jobs
            degradation_penalty = (100.0 - health_model.soh_pct) * 5.0
            if job.power_watts > 500: # Heavy job
                score -= degradation_penalty
                
            # Fleet Rebalancing
            avg_health = sum([m.soh_pct for m in self.sat_health.values()]) / max(len(self.sat_health), 1)
            if health_model.soh_pct > avg_health:
                score += 20  # Prefer healthier satellites

            if score > best_score:
                best_score = score
                best_job = job
                best_idx = i

        if best_job:
            self.job_queue.pop(best_idx)
            best_job.status = JobStatus.RUNNING
            best_job.assigned_satellite = satellite_name
            best_job.started_at = timestamp
            self.running_jobs[satellite_name] = best_job

            d = ScheduleDecision(satellite_name, timestamp, "run", best_job,
                                 f"score={best_score:.0f} (SoH:{health_model.soh_pct:.1f}%)")
            self.schedule_log.append(d)
            return d

        d = ScheduleDecision(satellite_name, timestamp, "idle", reason="no suitable jobs / conserving health")
        self.schedule_log.append(d)
        return d
