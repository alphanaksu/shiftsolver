"""Turn hourly demand into the number of staff needed (docs/SPEC.md, section 4)."""

import math

HOURS_PER_WEEK = 7 * 24

CAFE_SETTINGS = ("open_start", "open_end", "customers_per_staff_hour", "min_staff_open")
CALLCENTER_SETTINGS = ("aht_sec", "sl_target", "sl_seconds", "max_occupancy", "shrinkage")


def _round_up(value):
    """Round up to a whole person, ignoring tiny floating-point errors.

    Python computes 21 / 0.7 as 30.000000000000004. A plain ceil would
    turn that into 31, so we clean up the noise first.
    """
    return math.ceil(round(value, 9))


def cafe_need(
    customers,
    hour,
    open_start=0,
    open_end=24,
    customers_per_staff_hour=20,
    min_staff_open=2,
):
    """Return how many staff a cafe needs in one hour of the day (0..23).

    open_end is the closing time: with open_end=19 the last open hour is 18.
    """
    if not 0 <= hour <= 23:
        raise ValueError(f"hour must be between 0 and 23, got {hour}")
    if not 0 <= open_start < open_end <= 24:
        raise ValueError(
            "opening hours must satisfy 0 <= open_start < open_end <= 24, "
            f"got {open_start} and {open_end}"
        )
    if not (math.isfinite(customers) and customers >= 0):
        raise ValueError(f"customers must be 0 or more, got {customers}")
    if not customers_per_staff_hour > 0:
        raise ValueError(
            f"customers_per_staff_hour must be above 0, got {customers_per_staff_hour}"
        )
    if min_staff_open < 0:
        raise ValueError(f"min_staff_open must be 0 or more, got {min_staff_open}")

    is_open = open_start <= hour < open_end
    if not is_open:
        if customers > 0:
            raise ValueError(f"cafe is closed at hour {hour} but has {customers} customers")
        return 0

    staff_for_customers = _round_up(customers / customers_per_staff_hour)
    return max(min_staff_open, staff_for_customers)


def erlang_c(agents, load):
    """Return the probability (0..1) that a caller has to wait.

    load is the average number of calls in progress at once (in Erlangs).
    There must be more agents than load, otherwise the queue grows forever.
    """
    if load < 0 or agents <= load:
        raise ValueError(f"need agents > load >= 0, got {agents} agents and load {load}")

    # The textbook formula uses factorials, which overflow for large teams.
    # This gives the same answer by adding one agent at a time (Erlang B).
    blocked = 1.0
    for n in range(1, agents + 1):
        blocked = load * blocked / (n + load * blocked)
    return agents * blocked / (agents - load * (1 - blocked))


def callcenter_need(
    calls,
    aht_sec=300,
    sl_target=0.80,
    sl_seconds=20,
    max_occupancy=0.85,
    shrinkage=0.30,
):
    """Return how many staff a call center needs for one hour of calls."""
    if not (math.isfinite(calls) and calls >= 0):
        raise ValueError(f"calls must be 0 or more, got {calls}")
    if not aht_sec > 0:
        raise ValueError(f"aht_sec must be above 0, got {aht_sec}")
    if not 0 <= sl_target < 1:
        raise ValueError(f"sl_target must be from 0 up to (not including) 1, got {sl_target}")
    if not sl_seconds >= 0:
        raise ValueError(f"sl_seconds must be 0 or more, got {sl_seconds}")
    if not 0 < max_occupancy <= 1:
        raise ValueError(f"max_occupancy must be above 0 and at most 1, got {max_occupancy}")
    if not 0 <= shrinkage < 1:
        raise ValueError(f"shrinkage must be from 0 up to (not including) 1, got {shrinkage}")

    if calls == 0:
        return 0

    load = calls * aht_sec / 3600

    # Start with the fewest agents that can keep up and are not overloaded,
    # then add one at a time until enough calls are answered quickly.
    agents = max(math.floor(load) + 1, _round_up(load / max_occupancy))
    while _service_level(agents, load, aht_sec, sl_seconds) < sl_target:
        agents += 1

    # Some paid time is not on the phone (breaks, training), so plan extra staff.
    return _round_up(agents / (1 - shrinkage))


def _service_level(agents, load, aht_sec, sl_seconds):
    """Return the share of calls answered within sl_seconds."""
    still_waiting = math.exp(-(agents - load) * sl_seconds / aht_sec)
    return 1 - erlang_c(agents, load) * still_waiting


def staff_requirements(volumes, settings):
    """Return the staff needed in each of the 168 hours of the week.

    volumes: customers or calls per hour, starting Monday 00:00.
    settings: the settings.json values (SPEC section 3.1); missing ones use defaults.
    """
    if len(volumes) != HOURS_PER_WEEK:
        raise ValueError(f"expected {HOURS_PER_WEEK} hourly volumes, got {len(volumes)}")

    mode = settings.get("mode")
    if mode == "cafe":
        options = _pick(settings, CAFE_SETTINGS)
    elif mode == "callcenter":
        options = _pick(settings, CALLCENTER_SETTINGS)
    else:
        raise ValueError(f'mode must be "cafe" or "callcenter", got {mode!r}')

    needs = []
    for slot, volume in enumerate(volumes):
        day, hour = divmod(slot, 24)
        try:
            if mode == "cafe":
                needs.append(cafe_need(volume, hour, **options))
            else:
                needs.append(callcenter_need(volume, **options))
        except ValueError as error:
            raise ValueError(f"day {day}, hour {hour}: {error}") from error
    return needs


def _pick(settings, names):
    """Return only the named settings that are present."""
    return {name: settings[name] for name in names if name in settings}
