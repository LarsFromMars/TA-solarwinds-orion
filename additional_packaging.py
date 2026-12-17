"""Keep the UCC output portable and free of generated Python caches."""
from pathlib import Path


def cleanup_output_files(output_path, ta_name):
    app = Path(output_path) / ta_name
    for pattern in ('*.pyc', '*.pyo'):
        for path in app.rglob(pattern):
            path.unlink()
    # Charset-normalizer ships Python equivalents for these optional accelerators.
    charset = app / 'lib' / 'charset_normalizer'
    for pattern in ('*.so', '*.pyd'):
        for path in charset.glob(pattern):
            if not (charset / (path.name.split('.')[0] + '.py')).is_file():
                raise RuntimeError('An accelerator has no Python fallback: ' + path.name)
            path.unlink()
    for path in sorted(app.rglob('__pycache__'), reverse=True):
        if not any(path.iterdir()):
            path.rmdir()


def additional_packaging(addon_name):
    output_dir = Path(__file__).resolve().parent / "output"
    import configparser
    app = Path(output_dir) / addon_name
    for name in ('restmap.conf', 'inputs.conf'):
        path = app / 'default' / name
        parser = configparser.ConfigParser(interpolation=None)
        parser.read(path)
        for section in parser.sections():
            if name == 'inputs.conf' or section.startswith('admin_external:'):
                parser[section]['python.required'] = '3.9, 3.13'
            if name == 'restmap.conf' and section.startswith('admin:'):
                for verb in ('get', 'post', 'put', 'delete'):
                    parser[section]['capability.' + verb] = 'admin_all_objects'
        if name == 'inputs.conf':
            for section, sourcetype, interval in (
                ('solarwinds_query', 'generic', '43200'),
                ('solarwinds_alerts', 'alerts', '300'),
                ('solarwinds_node_inventory', 'nodes', '43200')):
                parser[section]['sourcetype'] = 'solarwinds:' + sourcetype
                parser[section]['interval'] = interval
        with path.open('w') as stream:
            parser.write(stream)
    cleanup_output_files(output_dir, addon_name)
