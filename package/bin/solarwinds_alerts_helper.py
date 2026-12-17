from solarwinds_collector import collect, validate

def validate_input(definition):
    return validate(definition, 'solarwinds_alerts')

def stream_events(inputs, event_writer):
    return collect(inputs, event_writer, 'solarwinds_alerts')
