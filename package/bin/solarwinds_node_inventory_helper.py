from solarwinds_collector import collect, validate

def validate_input(definition):
    return validate(definition, 'solarwinds_node_inventory')

def stream_events(inputs, event_writer):
    return collect(inputs, event_writer, 'solarwinds_node_inventory')
