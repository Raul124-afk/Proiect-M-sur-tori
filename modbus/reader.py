"""Citire Modbus TCP și RTU, prin funcțiile FC3 și FC4."""
import ipaddress
import math
import re
import struct
from pymodbus.client import ModbusSerialClient, ModbusTcpClient

TYPES = {'uint16': ('H', 1), 'int16': ('h', 1), 'uint32': ('I', 2), 'int32': ('i', 2),
         'uint64': ('Q', 4), 'int64': ('q', 4), 'float32': ('f', 2), 'float64': ('d', 4)}

SERIAL_DEFAULTS = dict(serial_port='', baudrate=9600, parity='E', stopbits=1)
SERIAL_PORT = re.compile(r'COM[1-9][0-9]*|/dev/(?:cu\.|tty|serial/by-(?:id|path)/)[A-Za-z0-9_:+.-]+')

class ReadError(Exception):
    pass


def validate_mapping(mapping, allowed_keys):
    if not isinstance(mapping, dict) or not mapping:
        raise ValueError('Configurează cel puțin o măsurătoare.')
    used = set()
    clean = {}
    for key, spec in mapping.items():
        if key not in allowed_keys or not isinstance(spec, dict):
            raise ValueError(f'Parametru necunoscut: {key}')
        dtype = spec.get('type', 'uint16')
        if dtype not in TYPES:
            raise ValueError(f'Tip invalid pentru {key}.')
        address, fc = int(spec['address']), int(spec.get('fc', 3))
        if fc not in (3, 4) or not 0 <= address <= 65536-TYPES[dtype][1]:
            raise ValueError(f'Adresă sau funcție invalidă pentru {key}.')
        scale, offset = float(spec.get('scale', 1)), float(spec.get('offset', 0))
        if not math.isfinite(scale) or scale == 0 or not math.isfinite(offset):
            raise ValueError(f'Scalare invalidă pentru {key}.')
        byteorder, wordorder = spec.get('byteorder', 'big'), spec.get('wordorder', 'big')
        if byteorder not in ('big', 'little') or wordorder not in ('big', 'little'):
            raise ValueError('Ordinea trebuie să fie big sau little.')
        for addr in range(address, address+TYPES[dtype][1]):
            if (fc, addr) in used:
                raise ValueError(f'Registre suprapuse la {addr}.')
            used.add((fc, addr))
        clean[key] = dict(address=address, fc=fc, type=dtype, scale=scale, offset=offset,
                          byteorder=byteorder, wordorder=wordorder)
    return clean


def validate_tcp(d):
    try:
        address = ipaddress.ip_address(str(d.get('host', '')).strip())
    except ValueError as exc:
        raise ValueError('Completează o adresă IP validă pentru easyE4.') from exc
    if address.is_multicast or address.is_unspecified:
        raise ValueError('Adresa trebuie să identifice un singur dispozitiv.')
    if d['kind'] == 'simulator' and not address.is_loopback:
        raise ValueError('Simulatorul de test este permis numai pe localhost.')
    d['host'] = str(address)
    d['port'] = int(d.get('port', 502))
    if not 1 <= d['port'] <= 65535:
        raise ValueError('Port TCP permis între 1 și 65535.')
    d['guard_fc'] = int(d.get('guard_fc', 3))
    d['valid_address'] = int(d.get('valid_address', 1100))
    d['heartbeat_address'] = int(d.get('heartbeat_address', 1101))
    if d['guard_fc'] not in (3, 4) or not all(0 <= d[k] <= 65535 for k in ('valid_address','heartbeat_address')):
        raise ValueError('Registrele de stare sunt invalide.')
    if d['valid_address'] == d['heartbeat_address']:
        raise ValueError('Registrele de validitate și secvență trebuie să fie distincte.')
    for spec in d['mapping'].values():
        if spec['fc'] == d['guard_fc'] and any(spec['address'] <= d[k] < spec['address']+TYPES[spec['type']][1] for k in ('valid_address','heartbeat_address')):
            raise ValueError('Registrele de stare se suprapun peste măsurători.')


def validate_rtu(d):
    port = str(d.get('serial_port', '')).strip()
    if port.lower().startswith('com'):
        port = port.upper()
    if not SERIAL_PORT.fullmatch(port) or port.rsplit('/', 1)[-1] in ('.', '..'):
        raise ValueError('Completează un port serial local, de exemplu /dev/cu.usbserial-XXX sau COM3.')
    d['serial_port'] = port
    d['baudrate'] = int(d.get('baudrate', SERIAL_DEFAULTS['baudrate']))
    d['parity'] = str(d.get('parity', SERIAL_DEFAULTS['parity'])).upper()
    d['stopbits'] = int(d.get('stopbits', SERIAL_DEFAULTS['stopbits']))
    if not 300 <= d['baudrate'] <= 1000000:
        raise ValueError('Viteza serială permisă este între 300 și 1000000 baud.')
    if d['parity'] not in ('N', 'E', 'O') or d['stopbits'] not in (1, 2):
        raise ValueError('Setează paritatea N, E sau O și 1 sau 2 biți de stop.')


def validate_device(data, allowed_keys):
    d = dict(data)
    d['name'] = str(d.get('name', '')).strip()
    if not d['name'] or len(d['name']) > 80:
        raise ValueError('Denumirea trebuie să aibă între 1 și 80 de caractere.')
    d['kind'] = d.get('kind', 'real')
    if d['kind'] not in ('real', 'simulator'):
        raise ValueError('Tip dispozitiv invalid.')
    d['transport'] = d.get('transport', 'tcp')
    if d['transport'] not in ('tcp', 'rtu') or (d['kind'] == 'simulator' and d['transport'] != 'tcp'):
        raise ValueError('Alege un transport Modbus valid. Simulatorul folosește TCP.')
    for key, default, low, high in [('unit_id', 1, 1, 247), ('interval', 5, 2, 3600)]:
        d[key] = int(d.get(key, default))
        if not low <= d[key] <= high:
            raise ValueError(f'{key}: interval permis {low}–{high}.')
    d['timeout'] = float(d.get('timeout', 2))
    if not math.isfinite(d['timeout']) or not .2 <= d['timeout'] <= 10:
        raise ValueError('Timeout permis între 0,2 și 10 secunde.')
    d['mapping'] = validate_mapping(d.get('mapping'), allowed_keys)
    if d['transport'] == 'rtu':
        validate_rtu(d)
    else:
        validate_tcp(d)
    d['confirmed'] = bool(d.get('confirmed', False))
    return d


def decode(registers, spec):
    code, count = TYPES[spec['type']]
    if len(registers) != count:
        raise ReadError('Număr de registre incorect.')
    words = [int(r).to_bytes(2, byteorder=spec['byteorder']) for r in registers]
    if spec['wordorder'] == 'little':
        words.reverse()
    value = struct.unpack('>'+code, b''.join(words))[0]
    value = value * spec['scale'] + spec['offset']
    if not math.isfinite(value):
        raise ReadError('Contorul a returnat NaN sau infinit.')
    return value


def read_meter(device):
    """Citește un set complet de valori și verifică secvența pentru conexiunile easyE4/TCP."""
    is_rtu = device.get('transport') == 'rtu'
    client = None
    raw = {}

    def read(address, count, fc):
        method = client.read_holding_registers if fc == 3 else client.read_input_registers
        result = method(address=address, count=count, device_id=device['unit_id'])
        if result.isError():
            raise ReadError(f'Modbus FC{fc}, adresă PDU {address}: {result}')
        if len(result.registers) != count:
            raise ReadError('Răspuns Modbus incomplet.')
        return result.registers

    try:
        if is_rtu:
            client = ModbusSerialClient(
                port=device['serial_port'], baudrate=device['baudrate'],
                parity=device['parity'], stopbits=device['stopbits'], bytesize=8,
                timeout=device['timeout'], retries=0,
            )
        else:
            client = ModbusTcpClient(device['host'], port=device['port'], timeout=device['timeout'], retries=0)
        if not client.connect():
            if is_rtu:
                raise ReadError(f'Nu se poate deschide portul serial {device["serial_port"]}. Verifică adaptorul și dacă portul este disponibil.')
            raise ReadError('Conexiune TCP nereușită. Verifică IP, port, alimentare și rețea.')

        sequence = None
        if not is_rtu:
            fc = device['guard_fc']
            if read(device['valid_address'], 1, fc)[0] != 1:
                raise ReadError('PLC răspunde, dar datele RTU nu sunt marcate valide (DATA_VALID ≠ 1).')
            sequence = read(device['heartbeat_address'], 1, fc)[0]

        values = {}
        for key, spec in device['mapping'].items():
            regs = read(spec['address'], TYPES[spec['type']][1], spec['fc'])
            raw[key] = regs
            values[key] = decode(regs, spec)
        if not is_rtu:
            sequence_after = read(device['heartbeat_address'], 1, fc)[0]
            valid_after = read(device['valid_address'], 1, fc)[0]
            if valid_after != 1 or sequence_after != sequence:
                raise ReadError('Snapshot schimbat în timpul citirii. Se reîncearcă la ciclul următor.')
        return {'values': values, 'sequence': sequence, 'raw': raw}
    except ReadError:
        raise
    except Exception as exc:
        raise ReadError(f'Citire Modbus nereușită: {exc}') from exc
    finally:
        if client is not None:
            client.close()
