# Solarwinds Orion Add-on for Splunk

**App ID:** `TA-solarwinds-orion`  
**Version:** `2.0.0`

This independently maintained app updates the now archived [Splunk Add-on for SolarWinds, Splunkbase app 3584](https://splunkbase.splunk.com/app/3584/). It is a UCC rewrite of the supplied `solarwinds-add-on-for-splunk_120.tgz` package, with versioning starting at 2.0.0.

## What is included

The current release provides scheduled data collection and configuration:

- **Inputs:** create, edit, enable, disable, clone and delete collection inputs.
- **Configuration:** manage SolarWinds accounts, the SWIS server/port, TLS verification and optional CA bundle, proxy settings and logging.
- **Encrypted passwords:** UCC stores account and proxy passwords through Splunk's `storage/passwords` repository.
- **Three modular inputs:** custom SWQL queries, node inventory and Orion events.
- **JSON sourcetypes:** one JSON event per result row, with search-time JSON field extraction.

Inputs is the app landing page. Configuration and Search remain available in navigation. The app includes no dashboard, status-colour lookup or custom visualization dependency. Network Diagram Viz is not required for these inputs.

| Input | Collection | Default interval | Sourcetype |
|---|---|---|---|
| SolarWinds Query | Runs the SWQL supplied in the input | 43,200 seconds (12 hours) | `solarwinds:generic` |
| SolarWinds Node Inventory | Collects a paged snapshot from `Orion.Nodes` | 43,200 seconds (12 hours) | `solarwinds:nodes` |
| SolarWinds Alerts | Collects new records from `Orion.Events`, using a checkpoint | 300 seconds (5 minutes) | `solarwinds:alerts` |

Intervals are configurable per input. The Alerts input retains the original add-on's naming: it collects **Orion events**, rather than the `Orion.AlertActive` entity. Inventory excludes the SNMP `Community` and `RWCommunity` fields. Status values are collected as numeric SolarWinds values; this release does not include a status-name or colour lookup.

## Install and configure

1. Install `build/TA-solarwinds-orion-2.0.0.tar.gz` on a full Splunk Enterprise collector/heavy forwarder or an appropriate Splunk Cloud input tier. The installable archive contains the generated UCC interface, handlers and Python dependencies. Universal Forwarders cannot host this Python/UCC app.
2. Open **Apps > Solarwinds Orion Add-on for Splunk > Configuration** and create a SolarWinds account with permission to query the required SWIS entities.
3. Under the add-on settings, enter the SWIS hostname or IP address and port. The default port is **17774**; use the port exposed by your SolarWinds deployment (older deployments may use 17778).
4. Configure TLS trust. Certificate verification is enabled by default. For a private CA, set the optional PEM CA bundle path on the collector. A CA bundle path takes precedence over the verification checkbox. Configure a proxy if needed.
5. Open **Inputs**, create the required input, select its saved account, choose an existing destination index, and set a positive polling interval in seconds. This app does not create the destination index.
6. Review and enable the input. New inputs are initially disabled. For Alerts, choose an appropriate **initial event time in UTC** before enabling a historical backfill.

Only `admin` and `sc_admin` roles have app access by default; configuration/input REST endpoints also require `admin_all_objects`. Use one active collector for each input to avoid duplicate collection.

## Example: import a sample of node status data with SWQL

Create a **SolarWinds Query** input and paste this into its **Query** field:

```sql
SELECT TOP 100
    NodeID,
    Caption AS NodeName,
    IPAddress,
    Status
FROM Orion.Nodes
ORDER BY NodeID
```

This selects up to 100 nodes, ordered by NodeID, and returns the node identifier, name, IP address and numeric status. The entity and fields are documented in the official [Orion.Nodes schema](https://solarwinds.github.io/OrionSDK/schema/Orion.Nodes.html); see SolarWinds' [SWQL syntax guide](https://solarwindscore.my.site.com/SuccessCenter/s/article/Use-SolarWinds-Query-Language-SWQL?language=en_US) for supported query constructs. Confirm the query against your SolarWinds schema and account permissions.

Example input settings:

| Setting | Example |
|---|---|
| Input type | SolarWinds Query |
| Name | `node_status_sample` |
| Global Account | Select the SolarWinds account created in Configuration |
| Index | `solarwinds` (must already exist) |
| Interval | `3600` seconds (once an hour) |
| Query | The SWQL above |

Enable the input after saving. Each successful poll writes one JSON event per returned node, using **`solarwinds:generic`**. This is a repeating snapshot: custom Query inputs have no incremental checkpoint, so the same nodes may be collected again on subsequent polls. `TOP 100` intentionally limits this example; it is not a complete inventory if the source contains more than 100 nodes.

To collect the built-in full inventory instead, create a **SolarWinds Node Inventory** input. It supplies its own paginated query and writes to **`solarwinds:nodes`**; you do not paste SWQL into that input.

## Verify the imported data in Splunk

After the first successful collection, run this **SPL** in Search for the sample Query input:

```spl
index=solarwinds sourcetype=solarwinds:generic source="solarwinds_query://node_status_sample" earliest=-2h
| stats latest(IPAddress) AS IPAddress latest(Status) AS Status BY NodeName
| table NodeName IPAddress Status
```

SWQL goes into the input's Query field and runs against SolarWinds. SPL runs in Splunk to inspect the indexed results.

For a built-in Node Inventory input, search `index=solarwinds sourcetype=solarwinds:nodes`. Set the search time range to cover the collection interval and allow for delays; for example, the hourly sample above uses a two-hour search window. If results are empty, verify that the input is enabled, a polling run has completed, the selected index/sourcetype are correct, and the collector can reach SWIS with the configured credentials and TLS trust. Review the `ta_solarwinds_orion_*` collector logs on the Splunk host for failures.

## Collection behavior

- **Custom Query:** SWQL is sent unchanged once per poll. Arbitrary queries are not automatically paginated. Use bounded or partitioned queries for large result sets; SWIS response limits still apply.
- **Inventory and events:** pages contain up to 1,000 rows, with a budget of 100 pages per invocation. Inventory starts a new snapshot each poll and reports an error if that budget is exceeded. Events resume from the saved cursor on the next invocation.
- **Event checkpoints:** the collector advances the EventTime/EventID cursor only after writing a complete page to the Splunk event stream. A crash can replay part of a page. This is not an acknowledgment that the events have been indexed. Events inserted later with an older event time require an explicit replay.
- **Checkpoint identity:** files are local to the collector and keyed by stanza name, endpoint and account name. Changing those starts a new checkpoint. Initial event time applies only before a checkpoint exists. File checkpoints do not provide HA or search-head-cluster coordination.
- **Transport:** HTTPS requests have bounded connect/read timeouts, no redirects and explicit proxy configuration. Collector errors omit credentials and HTTP response bodies.

Deploy parsing props to the parsing tier and search-time JSON extraction to search heads as appropriate. Indexed data remains available independently of input configuration.

## Migration from the archived app

`TA-solarwinds-orion` has a different app ID and credential realm from `Splunk_TA_SolarWinds` and the earlier development app IDs. It installs separately rather than upgrading their credentials in place.

1. Back up the old local settings and checkpoints. Record enabled inputs, indexes, intervals, SWQL and the latest successfully collected event cursor.
2. Recreate accounts in the new app's Configuration page and re-enter server, TLS and proxy settings. Do not copy encrypted credential values between app realms.
3. Recreate inputs disabled. The original misspelling `solwarwinds_query` is now `solarwinds_query`. The Query account field remains `global_account`; the other inputs use `solarwinds_account`.
4. Select an explicit initial UTC event time. Old Add-on Builder checkpoints are not imported; an overlap can produce duplicate EventIDs.
5. Disable the old collector before enabling its replacement. Compare fields, counts, timestamps and event continuity. For rollback, disable the new input before re-enabling the old collector and account for gaps or overlaps.

## Build and validation

Run the commands below on Linux or inside WSL on Windows, using the repository directory. The installable app archive and checksum are also included in `dist/`; the saved local inspection report is in `validation/appinspect.json`.

```sh
cd TA-solarwinds-orion
python3 -m venv .venv
.venv/bin/pip install -r requirements-dev.txt
.venv/bin/python scripts/build.py
```

Install the archive from `build/`, rather than the source `package/` directory. The build generates the UCC interface and handlers, bundles pinned Python dependencies, runs the collector regression tests, packages the app and runs local AppInspect. It rejects failures, errors and future failures. UCC 6.6.0 uses a pip option removed in newer releases, so `build-constraints.txt` pins pip 25.3.

The app targets Splunk 10.x with Python 3.9/3.13 compatibility. See [VALIDATION.md](VALIDATION.md) for tested runtimes, AppInspect warnings and integration-test limits. Passing local AppInspect does not constitute official Splunk Cloud approval or guarantee compatibility with future platform releases. Live SWIS access and indexed data must be validated in the target environment.

## Source and notices

The supplied archive is retained under `reference/` and excluded from the installable app. [SOURCE.md](SOURCE.md) records its checksum and provenance. The original package supplied no top-level explicit license grant; confirm redistribution rights before publishing that material. Bundled third-party libraries and UCC-generated assets retain their existing license notices. No broad license grant for the original add-on material is asserted here.
