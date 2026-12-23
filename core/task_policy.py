_AREA_EXCLUSIONS = {
    'ordinary': frozenset(),
    'learning': frozenset({'F178'}),
    'drive': frozenset({'F178', 'F184'}),
    'quality': frozenset({'F156'}),
}


def excluded(task, special, area='ordinary'):
    if type(area) is not str or area not in _AREA_EXCLUSIONS:
        raise ValueError(f'Unknown area: {area!r}')
    return bool(task == 'F99' or task in special or task in _AREA_EXCLUSIONS[area])
