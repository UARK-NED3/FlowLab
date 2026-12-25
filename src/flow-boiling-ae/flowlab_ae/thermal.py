"""Heat loss, energy balance, and equilibrium quality."""
from __future__ import annotations

import numpy as np

# Water at 95 C and atmospheric pressure.
CP = 4210.0        # J/(kg K)
RHO = 961.5        # kg/m^3
H_FG = 2.265e6     # J/kg
T_SAT = 99.0       # C, assumed

# No-flow calibration of the straight-milled aluminum heat sink, 5 June 2024, 34 to 153 C.
LOSS_SLOPE = 0.0344    # W/K
LOSS_T0 = 24.695       # C


def fit_heat_loss(t_heater, power) -> tuple[float, float]:
    """Fit Q_loss = a (T_heater - T_0) to no-flow data. Returns a (W/K) and T_0 (C)."""
    a, b = np.polyfit(t_heater, power, 1)
    return a, -b / a


def heat_loss(t_heater, slope=LOSS_SLOPE, t0=LOSS_T0):
    """Heat loss in W. The default coefficients apply only to the straight-milled aluminum sink."""
    return slope * (np.asarray(t_heater, float) - t0)


def mass_flow(flow_ml_min, rho=RHO):
    return np.asarray(flow_ml_min, float) / 6e7 * rho


def temperature_rise(power, q_loss, flow_ml_min, cp=CP, rho=RHO):
    """Single-phase water temperature rise from the energy balance in K."""
    return (np.asarray(power) - q_loss) / (mass_flow(flow_ml_min, rho) * cp)


def equilibrium_quality(power, q_loss, flow_ml_min, t_in, t_sat=T_SAT, cp=CP, rho=RHO, h_fg=H_FG):
    """Thermodynamic equilibrium quality at the outlet as a fraction. Negative values are subcooled."""
    m = mass_flow(flow_ml_min, rho)
    return (np.asarray(power) - q_loss - m * cp * (t_sat - np.asarray(t_in))) / (m * h_fg)
