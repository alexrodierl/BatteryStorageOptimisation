"""
The physical battery: power, energy and efficiency in one value passed to every model.

Replaces the module-level constants that fixed one design (debt item 1), so that the
sensitivity analysis can compare designs (1, 2 and 4 hours; 85 to 95 % efficient) in
one run. DEFAULT_BATTERY is the project's reference design, read from [battery] in
config/assumptions.toml (50 MW / 100 MWh, a 2-hour lithium-ion battery).
"""

from dataclasses import dataclass, fields

import numpy as np

from config import load_section


@dataclass(frozen=True)
class Battery:
    """A battery design. Losses are split equally between charging and discharging."""
    power_mw: float      # max charge and discharge power, MW
    energy_mwh: float    # usable energy capacity, MWh
    eta_rt: float        # round-trip efficiency (energy out / energy in)

    def __post_init__(self) -> None:
        if self.power_mw <= 0 or self.energy_mwh <= 0:
            raise ValueError("power and energy must be positive")
        if not 0 < self.eta_rt <= 1:
            raise ValueError(f"round-trip efficiency must be in (0, 1], got {self.eta_rt}")

    @property
    def eta_c(self) -> float:
        """Charging efficiency: losses split equally, eta_c = eta_d = sqrt(eta_rt)."""
        return float(np.sqrt(self.eta_rt))

    @property
    def eta_d(self) -> float:
        """Discharging efficiency (see eta_c)."""
        return self.eta_c

    @property
    def soc_0(self) -> float:
        """Reference state of charge for a self-contained day: half full, MWh."""
        return 0.5 * self.energy_mwh

    @property
    def duration_h(self) -> float:
        """Hours to empty at full power."""
        return self.energy_mwh / self.power_mw


DEFAULT_BATTERY = Battery(**load_section("battery", (f.name for f in fields(Battery))))
