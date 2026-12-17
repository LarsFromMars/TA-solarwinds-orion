[solarwinds_query://<name>]
global_account = 
index = (Default: default)
interval = Time interval of input in seconds. (Default: 43200)
query = Enter any SolarWinds query you would like Splunk to ingest  (Default: SELECT Caption AS NodeName, IPAddress FROM Orion.Nodes)

[solarwinds_alerts://<name>]
index = (Default: default)
initial_start_time = Initial value of the checkpoint variable (Default: 2026-01-01T00:00:00.000)
interval = Time interval of input in seconds. (Default: 300)
solarwinds_account = Select the account used for authentication

[solarwinds_node_inventory://<name>]
index = (Default: default)
interval = Time interval of input in seconds. (Default: 43200)
solarwinds_account = 
