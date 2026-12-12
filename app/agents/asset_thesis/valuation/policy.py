"""Versioned valuation policy: the configured inputs the model never chooses."""

from dataclasses import dataclass, field

from app.domain.schemas.asset_thesis import ValuationAssumptionId


@dataclass(frozen=True)
class ValuationPolicy:
    version: str
    discount_rate: float
    terminal_growth_rate: float
    sensitivity_rate_step: float
    sensitivity_growth_step: float
    growth_floor: float
    growth_cap: float
    fallback_tax_rate: float
    history_min_years: int
    scenario_deltas: dict[ValuationAssumptionId, float] = field(default_factory=dict)

    def __post_init__(self) -> None:
        if not self.version.strip():
            raise ValueError("A valuation policy needs a version.")
        if self.growth_floor >= self.growth_cap:
            raise ValueError("The growth floor must be below the growth cap.")
        # Every sensitivity point must keep terminal growth below the rate.
        if (
            self.terminal_growth_rate + self.sensitivity_growth_step
            >= self.discount_rate - self.sensitivity_rate_step
        ):
            raise ValueError("Terminal growth must stay below the discount rate.")
        if self.discount_rate - self.sensitivity_rate_step <= 0:
            raise ValueError("The lowest sensitivity discount rate must be positive.")
        if self.history_min_years < 3:
            raise ValueError("Operating cases need at least three fiscal years.")
        if {"discount_rate", "terminal_growth_rate"} & self.scenario_deltas.keys():
            raise ValueError("Discount rate and terminal growth are policy-owned.")
