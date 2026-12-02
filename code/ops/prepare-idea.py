"""Prepare local IDEA configuration without starting services or exposing credentials."""
import json
import re
import shutil
import xml.etree.ElementTree as ET
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def configure_idea():
    workspace = ROOT / '.idea/workspace.xml'
    if not workspace.is_file():
        print('IDEA workspace not found; open the code directory in IDEA first.')
        return
    text = workspace.read_text(encoding='utf-8')
    match = re.search(r'<component name="RunManager"[^>]*>.*?</component>', text, re.S)
    if not match:
        raise SystemExit('IDEA RunManager configuration was not found.')
    manager = ET.fromstring(match.group())
    backup = ROOT / '.runtime' / ('idea-config-backup-' + datetime.now().strftime('%Y%m%d-%H%M%S-%f'))
    backup.mkdir()
    shutil.copy2(workspace, backup / 'workspace.xml')
    for item in list(manager.findall('configuration')):
        name = item.get('name', '')
        if name.startswith('FulfillmentApplication') and name != 'FulfillmentApplication':
            manager.remove(item)
    for item in manager.findall('configuration'):
        filename = {'FulfillmentApplication': 'fulfillment-idea.properties',
                    'FoundationsApplication': 'course-idea.properties',
                    'GatewayApplication': 'course-idea.properties',
                    'MarketApplication': 'market-local.properties'}.get(item.get('name'))
        if not filename:
            continue
        values = {'WORKING_DIRECTORY': '$PROJECT_DIR$',
                  'PROGRAM_PARAMETERS': f'--spring.config.additional-location=file:"$PROJECT_DIR$/.runtime/{filename}"'}
        for name, value in values.items():
            option = next((entry for entry in item.findall('option') if entry.get('name') == name), None)
            if option is None:
                option = ET.SubElement(item, 'option', {'name': name})
            if name == 'PROGRAM_PARAMETERS' and option.get('value'):
                previous = option.get('value')
                previous = re.sub(r'--spring\.config\.additional-location=(?:[^\s"\']|"[^"]*"|\'[^\']*\')+', '', previous).strip()
                value = (previous + ' ' + value).strip()
            if name == 'PROGRAM_PARAMETERS' and item.get('name') == 'MarketApplication':
                value = re.sub(r'--spring\.profiles\.active=\S+', '', value).strip()
                value = '--spring.profiles.active=local ' + value
            option.set('value', value)
    ET.indent(manager, space='  ')
    replacement = ET.tostring(manager, encoding='unicode')
    workspace.write_text(text[:match.start()] + replacement + text[match.end():], encoding='utf-8')
    for shared in (ROOT / '.run').glob('*.run.xml'):
        shared_tree = ET.parse(shared)
        if any(item.get('name', '').startswith('FulfillmentApplication-local')
               for item in shared_tree.findall('configuration')):
            shutil.copy2(shared, backup / shared.name)
            shared.unlink()
    print('IDEA: kept FulfillmentApplication and removed duplicate fulfillment configurations.')


def property_value(value):
    text = str(value).lower() if isinstance(value, bool) else str(value)
    # Spring placeholders in credential values would be interpreted recursively.
    if '${' in text:
        raise ValueError('Local configuration contains an unsupported placeholder value')
    return (text.replace('\\', '\\\\').replace('\r', '\\r')
            .replace('\n', '\\n').replace('\t', '\\t').replace(' ', '\\ '))


def main():
    config_path = ROOT / '.runtime/runtime.json'
    if not config_path.is_file():
        raise SystemExit('Missing .runtime/runtime.json; provision local configuration first.')
    config = json.loads(config_path.read_text(encoding='utf-8-sig'))
    application = (ROOT / 'jzo2o-code/jzo2o-fulfillment/src/main/resources/application.yml').read_text(encoding='utf-8')
    placeholders = re.findall(r'\$\{([A-Z][A-Z0-9_]*)(:[^}]*)?\}', application)
    missing = sorted({name for name, default in placeholders
                      if not default and not str(config.get(name, '')).strip()})
    if missing:
        raise SystemExit('Missing local configuration keys: ' + ', '.join(missing))
    keys = sorted({name for name, _ in placeholders if name in config})
    output = ROOT / '.runtime/fulfillment-idea.properties'
    content = '# Generated local configuration. Contains credentials; never commit.\n'
    content += ''.join(f'{name}={property_value(config[name])}\n' for name in keys)
    output.write_text(content, encoding='utf-8')
    key = config.get('COURSE_OPERATION_JWT_KEY')
    if not key:
        raise SystemExit('Missing local configuration key: COURSE_OPERATION_JWT_KEY')
    (ROOT / '.runtime/course-idea.properties').write_text(
        '# Local signing and verification key; never commit.\n'
        + 'COURSE_OPERATION_JWT_KEY=' + property_value(key) + '\n', encoding='utf-8')
    configure_idea()
    print('Prepared:', output)
    print('Required placeholders checked; credential values omitted.')
    print('In IDEA select FulfillmentApplication. No services started.')


if __name__ == '__main__':
    main()
