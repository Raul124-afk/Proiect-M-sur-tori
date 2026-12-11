import config

def evaluate(values):
    """Parametrii lipsă nu sunt transformați în zero și nu generează alarme."""
    found = []
    def above(key, limit, title, unit):
        value = values.get(key)
        if value is not None and value > limit:
            found.append((title, f'{value:.3f} {unit} depășește {limit} {unit}'))
    above('temperature',config.TEMP_MAX,'Temperatură ridicată','°C')
    above('humidity',config.HUMIDITY_MAX,'Umiditate ridicată','%')
    above('power',config.MAX_POWER,'Putere depășită','kW')
    if values.get('power') is not None and values['power'] > 0 and values.get('pf') is not None and values['pf'] < config.POWER_FACTOR_MIN:
        found.append(('Factor de putere scăzut',f"{values['pf']:.3f} sub {config.POWER_FACTOR_MIN}"))
    for phase in 'rst':
        voltage = values.get('voltage_'+phase)
        if voltage is not None and not 207 <= voltage <= 253:
            found.append((f'Tensiune anormală faza {phase.upper()}',f'{voltage:.1f} V în afara 207–253 V'))
    return found
