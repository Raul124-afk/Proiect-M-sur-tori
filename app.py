import json
import atexit
import os
import csv
import io
import math
import secrets
import sqlite3
import shutil
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo
from flask import Flask, render_template, request, redirect, url_for, flash, session, abort, Response
import config
from modbus.alarms import evaluate
from modbus.reader import SERIAL_DEFAULTS, TYPES, read_meter, validate_device
from modbus.collector import Collector

app = Flask(__name__)
app.config.from_object(config)
FIELDS = [
    ('power', 'Putere activă', 'kW', -100000, 100000),
    ('energy', 'Energie importată (index cumulativ)', 'kWh', 0, 1e12),
    ('exported', 'Energie exportată (index cumulativ)', 'kWh', 0, 1e12),
    ('pf', 'Factor de putere', '', -1, 1),
    ('temperature', 'Temperatură', '°C', -50, 150),
    ('humidity', 'Umiditate', '%', 0, 100),
    ('frequency', 'Frecvență', 'Hz', 0, 100),
    *[(f'current_{p}', f'Curent faza {p.upper()}', 'A', 0, 100000) for p in 'rst'],
    *[(f'voltage_{p}', f'Tensiune faza {p.upper()}', 'V', 0, 100000) for p in 'rst'],
    *[(f'line_{p}', f'Tensiune linie {p.upper()}', 'V', 0, 100000) for p in 'rst'],
    ('apparent', 'Putere aparentă trifazată', 'VA', 0, 1e9),
    ('reactive', 'Putere reactivă trifazată', 'var', -1e9, 1e9),
]
KEYS = [f[0] for f in FIELDS]

def now():
    return datetime.now(ZoneInfo('Europe/Bucharest')).replace(tzinfo=None, microsecond=0)

def db():
    conn = sqlite3.connect(app.config['DATABASE'], timeout=15)
    conn.row_factory = sqlite3.Row
    conn.execute('PRAGMA foreign_keys=ON')
    return conn

def init_db():
    with db() as conn:
        columns = ', '.join(k + ' REAL' for k in KEYS)
        schema = '(id INTEGER PRIMARY KEY, meter TEXT NOT NULL, timestamp TEXT NOT NULL, source TEXT NOT NULL, ' + columns + ', UNIQUE(meter,timestamp,source))'
        existing = conn.execute('PRAGMA table_info(readings)').fetchall()
        if existing and any(r['name'] == 'power' and r['notnull'] for r in existing):
            # Migration de la versiunea manuală; păstrează citirile și alarmele.
            conn.commit()
            conn.execute('PRAGMA foreign_keys=OFF')
            conn.execute('BEGIN')
            conn.execute('CREATE TABLE readings_new ' + schema)
            conn.execute('INSERT INTO readings_new SELECT * FROM readings')
            conn.execute('DROP TABLE readings')
            conn.execute('ALTER TABLE readings_new RENAME TO readings')
            conn.commit()
            conn.execute('PRAGMA foreign_keys=ON')
        conn.execute('CREATE TABLE IF NOT EXISTS readings ' + schema)
        conn.execute('CREATE TABLE IF NOT EXISTS alarms (id INTEGER PRIMARY KEY, reading_id INTEGER NOT NULL REFERENCES readings(id) ON DELETE CASCADE, title TEXT NOT NULL, message TEXT NOT NULL, acknowledged INTEGER NOT NULL DEFAULT 0)')
        conn.execute('CREATE INDEX IF NOT EXISTS idx_readings_meter_time ON readings(meter,timestamp)')
        conn.execute("CREATE TABLE IF NOT EXISTS devices (id INTEGER PRIMARY KEY, meter TEXT NOT NULL UNIQUE, settings TEXT NOT NULL, enabled INTEGER NOT NULL DEFAULT 0, state TEXT NOT NULL DEFAULT 'disabled', detail TEXT NOT NULL DEFAULT 'Colectare oprită.', last_attempt TEXT, last_success TEXT)")
        conn.execute('CREATE TABLE IF NOT EXISTS connection_events (id INTEGER PRIMARY KEY, device_id INTEGER NOT NULL REFERENCES devices(id), timestamp TEXT NOT NULL, state TEXT NOT NULL, detail TEXT NOT NULL)')


def save_reading(conn, meter, stamp, values, source):
    # Serii distincte: demo, manual, real, simulator. La reset real, păstrează
    # citirea și semnalează discontinuitatea; raportul nu calculează consum fals.
    for key in ('energy', 'exported'):
        if values.get(key) is None:
            continue
        before = conn.execute(f'SELECT {key} FROM readings WHERE meter=? AND source=? AND timestamp<? AND {key} IS NOT NULL ORDER BY timestamp DESC LIMIT 1',(meter,source,stamp)).fetchone()
        after = conn.execute(f'SELECT {key} FROM readings WHERE meter=? AND source=? AND timestamp>? AND {key} IS NOT NULL ORDER BY timestamp LIMIT 1',(meter,source,stamp)).fetchone()
        if source == 'manual' and ((before and values[key] < before[key]) or (after and values[key] > after[key])):
            raise ValueError('Indexul de energie trebuie să fie crescător în timp.')
    cols = ['meter', 'timestamp', 'source'] + KEYS
    cur = conn.execute(f"INSERT INTO readings ({','.join(cols)}) VALUES ({','.join('?' for _ in cols)})", [meter, stamp, source] + [values.get(k) for k in KEYS])
    for title, message in evaluate(values):
        conn.execute('INSERT INTO alarms(reading_id,title,message) VALUES (?,?,?)', (cur.lastrowid, title, message))

def seed_demo():
    with db() as conn:
        if conn.execute('SELECT COUNT(*) FROM readings').fetchone()[0]:
            raise ValueError('Datele demo pot fi încărcate doar într-o bază de date goală.')
        end = now().replace(minute=0, second=0)
        for m, meter in enumerate(config.METERS):
            energy = 100 + m * 24
            for i in range(25):
                power = round(3 + m * .3 + 2 * math.sin(i / 4) ** 2, 3)
                if i:
                    energy += power
                values = dict(power=power, energy=round(energy, 3), exported=0, pf=.96,
                    temperature=round(24.3 + math.sin(i / 5), 1), humidity=64.4,
                    frequency=50, apparent=round(power * 1000 / .96, 2), reactive=round(power * 290, 2))
                for j, p in enumerate('rst'):
                    values.update({f'current_{p}':round(power * 1000 / (3 * 240 * .96), 2), f'voltage_{p}':242.3-j*1.7, f'line_{p}':417.8-j*1.2})
                save_reading(conn, meter, (end - timedelta(hours=24-i)).isoformat(timespec='seconds'), values, 'demo')

def meter_names():
    with db() as conn:
        extra = [r['meter'] for r in conn.execute('SELECT meter FROM devices ORDER BY id')]
    return list(dict.fromkeys(config.METERS + extra))


def selected_source():
    source = request.values.get('source', 'real')
    if source not in ('real','manual','demo','simulator'):
        abort(400, 'Sursă invalidă.')
    return source


def selected_meter():
    meter = request.values.get('meter', 'Sala de sport')
    if meter not in meter_names():
        abort(400, 'Contor necunoscut.')
    return meter

def period():
    start = request.args.get('start') or now().replace(hour=0, minute=0, second=0).isoformat(timespec='minutes')
    end = request.args.get('end') or now().isoformat(timespec='seconds')
    try:
        a, b = datetime.fromisoformat(start), datetime.fromisoformat(end)
        price = float(request.args.get('price', '1.30'))
        if a.tzinfo or b.tzinfo or a > b or not math.isfinite(price) or not 0 <= price <= 10000:
            raise ValueError()
    except (ValueError, TypeError):
        abort(400, 'Perioadă sau tarif invalid. Revino și verifică datele.')
    return a.isoformat(timespec='seconds'), b.isoformat(timespec='seconds'), price

@app.before_request
def csrf_protection():
    if 'csrf' not in session:
        session['csrf'] = secrets.token_hex(24)
    if request.method == 'POST' and not secrets.compare_digest(request.form.get('csrf', ''), session['csrf']):
        abort(400, 'Formular expirat. Reîncarcă pagina.')

@app.context_processor
def common():
    return dict(meters=meter_names(), source=request.args.get('source','real'), location=config.LOCATION, fields=FIELDS, csrf=session.get('csrf'), max_power=config.MAX_POWER)

@app.route('/')
def index():
    return redirect(url_for('dashboard'))

@app.route('/dashboard')
def dashboard():
    meter = selected_meter()
    source = selected_source()
    start, end, price = period()
    with db() as conn:
        latest = conn.execute('SELECT * FROM readings WHERE meter=? AND source=? ORDER BY timestamp DESC LIMIT 1', (meter, source)).fetchone()
        rows = conn.execute('SELECT * FROM readings WHERE meter=? AND source=? AND timestamp BETWEEN ? AND ? ORDER BY timestamp', (meter, source, start, end)).fetchall()
        alarm_count = conn.execute('SELECT COUNT(*) FROM alarms a JOIN readings r ON a.reading_id=r.id WHERE r.meter=? AND a.acknowledged=0', (meter,)).fetchone()[0]
        device = conn.execute('SELECT * FROM devices WHERE meter=?',(meter,)).fetchone()
    energy_rows = [r for r in rows if r['energy'] is not None]
    reset = any(b['energy'] < a['energy'] for a,b in zip(energy_rows,energy_rows[1:]))
    consumption = energy_rows[-1]['energy']-energy_rows[0]['energy'] if len(energy_rows)>=2 and not reset else None
    age = (now()-datetime.fromisoformat(latest['timestamp'])).total_seconds() if latest else None
    stale_after = max(15, json.loads(device['settings'])['interval']*3) if device else 60
    stale = age is not None and age > stale_after
    return render_template('dashboard.html', meter=meter, source=source, latest=latest, rows=rows, start=start, end=end, price=price, device=device, stale=stale, reset=reset, energy_rows=energy_rows,
        consumption=consumption, alarm_count=alarm_count, chart=[dict(time=r['timestamp'], power=r['power']) for r in rows if r['power'] is not None],
        gauge=max(0,min(100, latest['power']/config.MAX_POWER*100)) if latest and latest['power'] is not None else 0)

@app.route('/measurements', methods=['GET', 'POST'])
def measurements():
    meter = selected_meter()
    if request.method == 'POST':
        try:
            stamp = datetime.fromisoformat(request.form['timestamp'])
            if stamp.tzinfo or stamp > now():
                raise ValueError('Data trebuie să fie locală și să nu fie în viitor.')
            values = {}
            for key, label, unit, low, high in FIELDS:
                value = float(request.form.get(key, '').replace(',', '.'))
                if not math.isfinite(value) or not low <= value <= high:
                    raise ValueError(f'{label}: valoarea trebuie să fie între {low} și {high}.')
                values[key] = value
            with db() as conn:
                save_reading(conn, meter, stamp.isoformat(timespec='seconds'), values, 'manual')
            flash('Măsurătoarea a fost salvată. Dashboardul și alarmele au fost actualizate.', 'success')
            return redirect(url_for('dashboard', meter=meter, source='manual'))
        except (ValueError, KeyError) as exc:
            flash(str(exc) or 'Completează corect toate câmpurile numerice.', 'error')
        except sqlite3.IntegrityError:
            flash('Există deja o măsurătoare pentru acest contor la această dată și oră.', 'error')
    with db() as conn:
        latest = conn.execute("SELECT * FROM readings WHERE meter=? AND source='manual' ORDER BY timestamp DESC LIMIT 1", (meter,)).fetchone()
    defaults = dict(latest) if latest else {k:0 for k in KEYS}
    if not latest:
        defaults.update(pf=1, frequency=50, temperature=24, humidity=50)
        for p in 'rst':
            defaults[f'voltage_{p}'] = 230
            defaults[f'line_{p}'] = 400
    return render_template('index.html', meter=meter, defaults=defaults, timestamp=now().isoformat(timespec='seconds'))

@app.route('/alarms')
def alarms():
    meter = selected_meter()
    with db() as conn:
        rows = conn.execute('SELECT a.*, r.timestamp, r.source FROM alarms a JOIN readings r ON r.id=a.reading_id WHERE r.meter=? ORDER BY a.acknowledged, r.timestamp DESC', (meter,)).fetchall()
    return render_template('alarms.html', meter=meter, rows=rows)

@app.post('/alarms/<int:alarm_id>/acknowledge')
def acknowledge(alarm_id):
    meter = selected_meter()
    with db() as conn:
        cur = conn.execute('UPDATE alarms SET acknowledged=1 WHERE id=? AND reading_id IN (SELECT id FROM readings WHERE meter=?)', (alarm_id, meter))
        if not cur.rowcount:
            abort(404)
    flash('Alarma a fost confirmată; rămâne disponibilă în istoric.', 'success')
    return redirect(url_for('alarms', meter=meter))

@app.post('/demo')
def demo():
    try:
        seed_demo()
        flash('Au fost încărcate date demonstrative pentru toate contoarele.', 'success')
    except ValueError as exc:
        flash(str(exc), 'error')
    return redirect(url_for('dashboard', source='demo'))

@app.route('/export')
def export():
    meter = selected_meter()
    source = selected_source()
    start, end, _ = period()
    with db() as conn:
        rows = conn.execute('SELECT * FROM readings WHERE meter=? AND source=? AND timestamp BETWEEN ? AND ? ORDER BY timestamp', (meter, source, start, end)).fetchall()
    out = io.StringIO()
    writer = csv.writer(out)
    writer.writerow(['Contor', 'Data', 'Sursa'] + [f'{label} ({unit})' for _,label,unit,_,_ in FIELDS])
    for r in rows:
        writer.writerow([r['meter'], r['timestamp'], r['source']] + [r[k] for k in KEYS])
    return Response('\ufeff'+out.getvalue(), mimetype='text/csv', headers={'Content-Disposition':'attachment; filename=masuratori.csv'})



@app.template_filter('fromjson')
def fromjson(value):
    return json.loads(value)


@app.template_filter('num')
def number(value, digits=3):
    return '—' if value is None else f'{value:.{digits}f}'


def persist_sample(meter, values, kind):
    # Unele contoare nu furnizează temperatură/umiditate: rămân NULL.
    for key,label,unit,low,high in FIELDS:
        value = values.get(key)
        if value is not None and (not math.isfinite(value) or not low <= value <= high):
            raise ValueError(f'{label}: valoare în afara limitelor; verifică tipul și scalarea registrelor.')
    with db() as conn:
        save_reading(conn,meter,now().isoformat(timespec='seconds'),values,kind)


def install_initial_database(destination):
    """Instalează baza livrată doar la prima pornire. Păstrează bazele existente."""
    initial = config.BASE_DIR / 'profiles' / 'initial.db'
    if destination.exists() or not initial.is_file():
        return
    with initial.open('rb') as source:
        try:
            target = destination.open('xb')
        except FileExistsError:
            return
        try:
            with target:
                shutil.copyfileobj(source, target)
        except BaseException:
            destination.unlink(missing_ok=True)
            raise


install_initial_database(app.config['DATABASE'])
init_db()
collector = Collector(db,persist_sample,now)


def profile():
    return json.loads((config.BASE_DIR/'profiles'/'easye4_plan.json').read_text())


def get_device(device_id):
    with db() as conn:
        row = conn.execute('SELECT * FROM devices WHERE id=?',(device_id,)).fetchone()
    if row is None:
        abort(404)
    return row


@app.route('/devices')
def devices():
    with db() as conn:
        rows = conn.execute('SELECT * FROM devices ORDER BY id').fetchall()
        events = conn.execute('SELECT e.*,d.meter FROM connection_events e JOIN devices d ON d.id=e.device_id ORDER BY e.id DESC LIMIT 30').fetchall()
    device_id = request.args.get('edit',type=int)
    row = get_device(device_id) if device_id else None
    d = dict(SERIAL_DEFAULTS, transport='tcp')
    d.update(json.loads(row['settings']) if row else profile())
    if not row:
        d.update(name='',host='',mapping={},confirmed=False)
    return render_template('devices.html',meter='Sala de sport',devices=rows,events=events,editing=row,d=d,
        types=TYPES,proposal=profile(),worker_running=bool(collector.thread and collector.thread.is_alive()))


@app.post('/devices/save')
def save_device():
    device_id = request.form.get('id',type=int)
    try:
        mapping = {}
        for key in KEYS:
            if request.form.get(key+'_enabled'):
                mapping[key] = {name:request.form.get(key+'_'+name) for name in ('address','type','fc','scale','offset','byteorder','wordorder')}
        settings = ('name', 'kind', 'transport', 'host', 'port', 'unit_id', 'interval',
                    'timeout', 'guard_fc', 'valid_address', 'heartbeat_address', *SERIAL_DEFAULTS)
        d = {key: request.form[key] for key in settings if key in request.form}
        d.update(mapping=mapping,confirmed=request.form.get('confirmed')=='yes')
        d = validate_device(d,KEYS)
        with collector.lock:
            with db() as conn:
                if device_id:
                    old = get_device(device_id)
                    old_d = json.loads(old['settings'])
                    if d['name'] != old['meter'] or d['kind'] != old_d['kind']:
                        raise ValueError('Numele și tipul unei conexiuni existente nu se schimbă. Creează una nouă.')
                    conn.execute("UPDATE devices SET settings=?,enabled=0,state='disabled',detail='Configurație salvată. Colectare oprită; repornește după verificare.' WHERE id=?",(json.dumps(d),device_id))
                else:
                    cur=conn.execute('INSERT INTO devices(meter,settings) VALUES(?,?)',(d['name'],json.dumps(d)))
                    device_id=cur.lastrowid
            collector.sequences.pop(device_id,None)
            collector.due.pop(device_id,None)
        flash('Configurație salvată. Folosește Testează citirea, apoi Pornește colectarea.','success')
    except (ValueError,TypeError,KeyError) as exc:
        flash('Configurație invalidă: '+str(exc),'error')
    except sqlite3.IntegrityError:
        flash('Există deja o conexiune cu această denumire. Folosește Editează.','error')
    return redirect(url_for('devices',edit=device_id) if device_id else url_for('devices'))


@app.post('/devices/<int:device_id>/test')
def test_device(device_id):
    with collector.lock:
        row = get_device(device_id)
        try:
            result = read_meter(json.loads(row['settings']))
            readings = ', '.join(f'{key}={value:g} (raw {result["raw"][key]})'
                                 for key, value in result['values'].items())
            sequence = result['sequence']
            if sequence is None:
                detail = f'Citire Modbus RTU reușită. Valori citite fără salvare ({readings}).'
            else:
                detail = (f'Citire Modbus TCP reușită. Valori citite fără salvare ({readings}). '
                          f'Secvență={sequence}. Pentru prospețime sunt necesare două citiri succesive.')
            flash(detail, 'success')
        except Exception as exc:
            flash(str(exc),'error')
    return redirect(url_for('devices',edit=device_id))


@app.post('/devices/<int:device_id>/toggle')
def toggle_device(device_id):
    with collector.lock:
        row=get_device(device_id)
        d=json.loads(row['settings'])
        enabled=not row['enabled']
        if enabled and not d.get('confirmed'):
            flash('Confirmă mai întâi harta de registre și setările de citire.','error')
        elif enabled and not (collector.thread and collector.thread.is_alive()):
            flash('Colectorul nu rulează. Pornește aplicația cu python app.py.','error')
        else:
            with db() as conn:
                conn.execute('UPDATE devices SET enabled=? WHERE id=?',(int(enabled),device_id))
            collector.sequences.pop(device_id,None)
            collector.due.pop(device_id,None)
            collector.status(device_id,'waiting' if enabled else 'disabled','Colectare pornită; aștept date noi.' if enabled else 'Colectare oprită de utilizator.')
    return redirect(url_for('devices'))


@app.post('/devices/simulator')
def add_simulator():
    try:
        d=profile()
        requested_name=request.form.get('name', '').strip()
        d.update(kind='simulator',host='127.0.0.1',
                 port=request.form.get('port', '1502'),confirmed=True)
        with collector.lock:
            with db() as conn:
                names={row['meter'] for row in conn.execute('SELECT meter FROM devices')}
                name=requested_name or 'Simulator local'
                if not requested_name:
                    number=2
                    while name in names:
                        name=f'Simulator local {number}'
                        number+=1
                d['name']=name
                d=validate_device(d,KEYS)
                conn.execute('INSERT INTO devices(meter,settings) VALUES(?,?)',(d['name'],json.dumps(d)))
        flash(f'Conexiunea „{name}” a fost creată. Simulatorul trebuie să ruleze pe portul {d["port"]}; apoi pornește colectarea.','success')
    except (ValueError,TypeError) as exc:
        flash('Configurație invalidă: '+str(exc),'error')
    except sqlite3.IntegrityError:
        flash('Există deja o conexiune cu această denumire. Alege alt nume.','error')
    return redirect(url_for('devices'))


if __name__ == '__main__':
    collector.start()
    atexit.register(collector.stop)
    app.run(host='127.0.0.1',port=int(os.environ.get('PORT','5000')),debug=False,use_reloader=False)
