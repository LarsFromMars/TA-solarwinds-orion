"""SWIS collectors. Checkpoints advance only after a complete page is written."""
import hashlib
import ipaddress
import json
import os
import re
import tempfile
from datetime import datetime
from pathlib import Path
from urllib.parse import quote, urlsplit

import requests
from solnlib import conf_manager, log
from splunklib import modularinput as smi
from solarwinds_queries import NODE_QUERY, EVENT_FIELDS

APP = 'TA-solarwinds-orion'
ROOT = 'ta_solarwinds_orion'
PAGE_SIZE = 1000
MAX_PAGES = 100


def enabled(value):
    return str(value).lower() in ('true', '1', 'yes')


def timestamp(value):
    value = str(value).strip().replace(' ', 'T', 1).removesuffix('Z')
    # SWIS times are UTC. Reject offsets and query syntax in checkpoint values.
    if not re.fullmatch(r'\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(?:\.\d{1,7})?', value):
        raise ValueError('Use a UTC timestamp such as 2026-01-01T00:00:00.000')
    base, _, fraction = value.partition(".")
    fraction = fraction.ljust(7, "0")
    datetime.fromisoformat(base + "." + fraction[:6])
    return base + "." + fraction


def endpoint(settings):
    server = str(settings.get('server', '')).strip()
    try:
        ipaddress.ip_address(server)
        if ':' in server:
            server = '[' + server + ']'
    except ValueError:
        if not re.fullmatch(r'[A-Za-z0-9](?:[A-Za-z0-9.-]*[A-Za-z0-9])?', server):
            raise ValueError('Enter a hostname or IP address without a URL or path')
    port = int(settings.get('port', 17774))
    if not 1 <= port <= 65535:
        raise ValueError('Invalid SWIS port')
    return f'https://{server}:{port}/SolarWinds/InformationService/v3/Json/Query'


def validate(definition, kind):
    values = definition.parameters
    if int(values.get('interval', 300)) < 1:
        raise ValueError('Polling interval must be positive')
    if not values.get('global_account' if kind == 'solarwinds_query' else 'solarwinds_account'):
        raise ValueError('Select a SolarWinds account')
    if kind == 'solarwinds_alerts':
        timestamp(values.get('initial_start_time', ''))
    if kind == 'solarwinds_query' and not str(values.get('query', '')).strip():
        raise ValueError('Enter a SWQL query')


def swis_tls_verification(settings):
    bundle = (settings.get('ca_bundle') or '').strip()
    if bundle:
        return bundle
    # Missing, blank or unrecognised values must not disable verification.
    return str(settings.get('verify_tls')).strip().lower() not in ('0', 'false', 'no', 'off')


def request_rows(session, url, query, parameters=None, verify=True):
    response = session.post(url, json={'query': query, 'parameters': parameters or {}},
                            verify=verify, timeout=(10, 60), allow_redirects=False)
    try:
        if response.status_code != 200:
            # Response bodies and URLs can contain secrets or sensitive queries.
            raise RuntimeError(f'SWIS returned HTTP {response.status_code}')
        rows = response.json().get('results')
        if not isinstance(rows, list) or any(not isinstance(row, dict) for row in rows):
            raise ValueError('SWIS response must contain a results array of objects')
        return rows
    finally:
        response.close()


class Checkpoint:
    def __init__(self, directory, identity):
        self.path = Path(directory) / (hashlib.sha256(identity.encode()).hexdigest() + '.json')

    def get(self):
        try:
            return json.loads(self.path.read_text())
        except FileNotFoundError:
            return None

    def save(self, state):
        self.path.parent.mkdir(parents=True, exist_ok=True)
        fd, name = tempfile.mkstemp(dir=self.path.parent, prefix='.solarwinds-')
        try:
            with os.fdopen(fd, 'w') as stream:
                json.dump(state, stream)
                stream.flush()
                os.fsync(stream.fileno())
            os.replace(name, self.path)
        finally:
            if os.path.exists(name):
                os.unlink(name)


def emit(writer, rows, item, name, kind):
    sourcetype = {'solarwinds_query':'solarwinds:generic', 'solarwinds_alerts':'solarwinds:alerts',
                  'solarwinds_node_inventory':'solarwinds:nodes'}[kind]
    for row in rows:
        writer.write_event(smi.Event(data=json.dumps(row, ensure_ascii=False),
                           index=item.get('index'), source=item.get('source') or name,
                           host=item.get('host'), sourcetype=item.get('sourcetype') or sourcetype))


def run_input(session, url, verify, item, name, kind, writer, checkpoint):
    if kind == 'solarwinds_query':
        # User-defined SWQL can contain aggregates; do not rewrite it for paging.
        emit(writer, request_rows(session, url, item['query'], verify=verify), item, name, kind)
        return
    state = checkpoint.get() if kind == 'solarwinds_alerts' else None
    state = state or {'time': timestamp(item.get('initial_start_time', '2026-01-01T00:00:00.000')), 'id': -1}
    node_id = -1
    for _ in range(MAX_PAGES):
        if kind == 'solarwinds_alerts':
            previous = (timestamp(state['time']), int(state['id']))
            query = (f'SELECT TOP {PAGE_SIZE} {EVENT_FIELDS} FROM Orion.Events '
                     'WHERE (EventTime > @since OR (EventTime = @since AND EventID > @event_id)) '
                     'ORDER BY EventTime, EventID')
            params = {'since': previous[0], 'event_id': previous[1]}
        else:
            query = NODE_QUERY.replace('SELECT ', f'SELECT TOP {PAGE_SIZE} ', 1)
            query += ' WHERE NodeID > @node_id ORDER BY NodeID'
            params = {'node_id': node_id}
        rows = request_rows(session, url, query, params, verify)
        if not rows:
            return
        if kind == 'solarwinds_alerts':
            keys = [(timestamp(row['EventTime']), int(row['EventID'])) for row in rows]
            # Normalized seven-digit fractions preserve SWIS timestamp precision.
            comparable = keys
            if comparable != sorted(set(comparable)) or comparable[0] <= previous:
                raise ValueError('SWIS event cursor did not advance in order')
            next_state = {'time': keys[-1][0], 'id': keys[-1][1]}
        else:
            ids = [int(row['NodeID']) for row in rows]
            if ids != sorted(set(ids)) or ids[0] <= node_id:
                raise ValueError('SWIS node cursor did not advance in order')
            node_id = ids[-1]
        emit(writer, rows, item, name, kind)
        if kind == 'solarwinds_alerts':
            checkpoint.save(next_state)
            state = next_state
        if len(rows) < PAGE_SIZE:
            return
    if kind == 'solarwinds_node_inventory':
        raise RuntimeError('Node inventory exceeded 100 pages; narrow the inventory query')
    # Event polling resumes at the saved cursor on the next scheduled invocation.


def configure_proxy(session, proxy):
    if not enabled(proxy.get('proxy_enabled')):
        return
    host = str(proxy.get('proxy_url', '')).strip()
    if not re.fullmatch(r'[A-Za-z0-9.-]+', host):
        raise ValueError('Invalid proxy hostname')
    port = int(proxy.get('proxy_port', 8080))
    if not 1 <= port <= 65535:
        raise ValueError('Invalid proxy port')
    scheme = proxy.get('proxy_type', 'http')
    if scheme not in ('http', 'socks4', 'socks5'):
        raise ValueError('Invalid proxy type')
    if enabled(proxy.get('proxy_rdns')):
        scheme = {'socks4':'socks4a', 'socks5':'socks5h'}.get(scheme, scheme)
    user = proxy.get('proxy_username')
    auth = (quote(user, safe='') + ':' + quote(proxy.get('proxy_password') or '', safe='') + '@') if user else ''
    session.proxies = {'https':f'{scheme}://{auth}{host}:{port}'}


def collect(inputs, writer, kind):
    logger = log.Logs().get_logger('ta_solarwinds_orion_' + kind)
    for name, item in inputs.inputs.items():
        try:
            token = inputs.metadata['session_key']
            parts = urlsplit(inputs.metadata.get('server_uri', 'https://localhost:8089'))
            context = {'scheme':parts.scheme, 'host':parts.hostname, 'port':parts.port or 8089}
            accounts = conf_manager.ConfManager(token, APP, realm=f'__REST_CREDENTIAL__#{APP}#configs/conf-{ROOT}_account', **context)
            settings_mgr = conf_manager.ConfManager(token, APP, realm=f'__REST_CREDENTIAL__#{APP}#configs/conf-{ROOT}_settings', **context)
            settings_conf = settings_mgr.get_conf(ROOT + '_settings')
            settings = settings_conf.get('additional_parameters')
            logger.setLevel(settings_conf.get('logging').get('loglevel', 'INFO'))
            account_name = item.get('global_account' if kind == 'solarwinds_query' else 'solarwinds_account')
            account = accounts.get_conf(ROOT + '_account').get(account_name)
            url = endpoint(settings)
            verify = swis_tls_verification(settings)
            if verify is False:
                logger.warning('SWIS certificate verification is disabled. Configure a trusted CA bundle or enable Verify TLS certificate.')
            identity = name + '|' + url + '|' + str(account_name)
            checkpoint = Checkpoint(inputs.metadata['checkpoint_dir'], identity)
            with requests.Session() as session:
                session.trust_env = False
                session.auth = (account['username'], account['password'])
                configure_proxy(session, settings_conf.get('proxy'))
                run_input(session, url, verify, item, name, kind, writer, checkpoint)
        except Exception as exc:
            logger.error('Collection failed for %s (%s). Check configuration, SWIS access and TLS trust.', name, type(exc).__name__)
            raise RuntimeError('SolarWinds collection failed; see ta_solarwinds_orion collector log') from None
