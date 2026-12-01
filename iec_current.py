#!/usr/bin/env python3
"""
The declared-current check of every transmitting tool in this repository (2026-11-30).

iec_limit_ma / check_current are the two functions of screen-bloodflow-core-main/phone_body_sweep.py (the 'oneplus'
repository), copied here WORD FOR WORD so that the tools of this repository run from a checkout of this repository
alone: until now they imported phone_body_sweep from the folder next to this one, and on a laptop without that
second checkout 'msp_trx_ber.py levels' stopped with "No module named 'phone_body_sweep'" before the check ran.
Nothing about the check changes: the same limit, the same refusal, the same message. If the rule is ever changed,
change it in both files.

It can only refuse. Passing it is not evidence of electrical safety: msp_trx_ber.py is for the bench (agar).

   python iec_current.py            compare with phone_body_sweep.py, if that checkout is next to this one
"""
from __future__ import annotations


def iec_limit_ma(f_hz: float) -> float:
    """IEC 60601-1 patient (auxiliary) current limit, type BF, normal condition: 0.1 mA up to 1 kHz, x f/1 kHz above,
    at most 10 mA (reached at 100 kHz)"""
    return min(10.0, 0.1 * max(1.0, f_hz / 1e3))


def check_current(carriers_hz, current_ma):
    """refuse a person-connected run if any carrier's limit is below the declared (nominal) current"""
    bad = [f for f in carriers_hz if current_ma > iec_limit_ma(f) + 1e-12]
    if bad:
        f_ok = current_ma / 0.1 * 1e3
        raise SystemExit(
            f"--current-ma {current_ma:g} exceeds the IEC 60601-1 patient-current limit (type BF) at "
            f"{len(bad)} carrier(s), {min(bad):.2f}-{max(bad):.2f} Hz (limit {iec_limit_ma(min(bad)):.4g} mA at "
            f"{min(bad):.2f} Hz). Either start the sweep above {f_ok:.0f} Hz (AD9833 frequencies land slightly off) "
            f"with this setting, or lower the current network to <= {min(iec_limit_ma(f) for f in carriers_hz):.2g} mA "
            "for the full range. Nothing was transmitted.")


def _same_as_phone_body_sweep():
    """the two copies must give the same answer for every case: limits on a frequency grid, and pass / refusal with
    the same message for carrier sets around the limit"""
    import os
    import sys
    here = os.path.dirname(os.path.abspath(__file__))
    other = os.path.join(here, "..", "screen-bloodflow-core-main")
    if not os.path.exists(os.path.join(other, "phone_body_sweep.py")):
        print("phone_body_sweep.py is not next to this repository - nothing to compare with")
        return
    sys.path.append(other)
    import phone_body_sweep as PS

    def outcome(fn, carriers, ma):
        try:
            fn(carriers, ma)
            return "pass"
        except SystemExit as e:
            return str(e)
    freqs = [10.0 * 1.07 ** k for k in range(170)]                  # 10 Hz .. 1 MHz
    n = 0
    for f in freqs:
        assert iec_limit_ma(f) == PS.iec_limit_ma(f), f
        for ma in (0.05, 0.1, 0.5, 1.0, 2.5, 3.3, 5.0, 10.0, 12.0):
            for carriers in ([f], [f, 159585.0], [f, 168000.0, 37400.0]):
                assert outcome(check_current, carriers, ma) == outcome(PS.check_current, carriers, ma), (carriers, ma)
                n += 1
    print(f"identical to phone_body_sweep.py: {len(freqs)} limits, {n} pass / refuse cases with the same message")


if __name__ == "__main__":
    _same_as_phone_body_sweep()
