import copy
import json
from pathlib import Path
import sqlite3
import socket
import struct
import sys
import tempfile
import threading
import time
import unittest
from unittest.mock import patch

from pymodbus.pdu import ExceptionResponse
from pymodbus.pdu.register_message import ReadHoldingRegistersResponse, ReadInputRegistersResponse

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
import app as module
from modbus.collector import Collector
from modbus.reader import decode, read_meter, validate_device, ReadError
from simulator import Server, Handler, Simulation, saved_energy

class Integration(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory()
        self.old_db=module.app.config['DATABASE']
        module.app.config.update(TESTING=True,DATABASE=Path(self.tmp.name)/'test.db')
        module.init_db()
        self.client=module.app.test_client()
        self.client.get('/devices')
        with self.client.session_transaction() as s:self.csrf=s['csrf']
        self.server=Server(('127.0.0.1',0),Handler)
        self.server.sim=Simulation()
        self.thread=threading.Thread(target=self.server.serve_forever,daemon=True)
        self.thread.start()
        self.d=module.profile()
        self.d.update(name='Test contor',kind='simulator',host='127.0.0.1',port=self.server.server_address[1],interval=2,confirmed=True)
        self.collector=Collector(module.db,module.persist_sample,module.now)

    def tearDown(self):
        self.collector.stop()
        self.server.shutdown();self.server.server_close();self.thread.join(timeout=2)
        module.app.config['DATABASE']=self.old_db
        self.tmp.cleanup()

    def row(self):
        with module.db() as conn:
            row=conn.execute('SELECT * FROM devices LIMIT 1').fetchone()
            if row:return row
            conn.execute('INSERT INTO devices(meter,settings) VALUES(?,?)',(self.d['name'],json.dumps(self.d)))
        with module.db() as conn:return conn.execute('SELECT * FROM devices LIMIT 1').fetchone()

    def test_actual_tcp_decode_and_failure(self):
        result=read_meter(validate_device(self.d,module.KEYS))
        self.assertAlmostEqual(result['values']['power'],5,places=2)
        self.assertEqual(result['values']['energy'],1000)
        self.assertNotIn('temperature',result['values'])
        wrong=copy.deepcopy(self.d);wrong['mapping']['power']['address']=999
        with self.assertRaises(ReadError):read_meter(wrong)
        self.server.sim.invalid_after=0
        with self.assertRaises(ReadError):read_meter(self.d)

    def test_worker_waits_stale_recovers_and_preserves_nulls(self):
        row=self.row()
        self.collector.sample(row)  # prime
        self.collector.sample(row)  # unchanged
        with module.db() as conn:
            self.assertEqual(conn.execute('SELECT COUNT(*) FROM readings').fetchone()[0],0)
            self.assertEqual(conn.execute('SELECT state FROM devices').fetchone()[0],'stale')
        self.server.sim.start-=4
        self.collector.sample(row)
        with module.db() as conn:
            saved=conn.execute('SELECT * FROM readings').fetchone()
            self.assertEqual(saved['source'],'simulator')
            self.assertIsNone(saved['temperature'])
            self.assertIsNone(saved['humidity'])
        self.assertEqual(self.client.get('/dashboard?meter=Test+contor&source=simulator').status_code,200)
        self.server.sim.invalid_after=0
        self.collector.sample(row)
        with module.db() as conn:
            self.assertEqual(conn.execute('SELECT COUNT(*) FROM readings').fetchone()[0],1)
            self.assertEqual(conn.execute('SELECT state FROM devices').fetchone()[0],'error')
        self.server.sim.invalid_after=None
        self.server.sim.start-=4
        # distinct acquisition timestamp; wait only for crossing one second
        deadline=time.monotonic()+1.2
        while module.now().isoformat(timespec='seconds')==saved['timestamp'] and time.monotonic()<deadline:time.sleep(.02)
        self.collector.sample(row)
        with module.db() as conn:
            self.assertEqual(conn.execute('SELECT COUNT(*) FROM readings').fetchone()[0],2)
            self.assertEqual(conn.execute('SELECT state FROM devices').fetchone()[0],'online')

    def test_tcp_disconnected_no_fake_samples(self):
        row=self.row()
        with socket.socket() as unused:
            unused.bind(('127.0.0.1',0))
            d=copy.deepcopy(self.d)
            d.update(port=unused.getsockname()[1],timeout=.2)
            with module.db() as conn:
                conn.execute('UPDATE devices SET settings=? WHERE id=?',(json.dumps(d),row['id']))
            self.collector.sample(self.row())
        with module.db() as conn:
            self.assertEqual(conn.execute('SELECT COUNT(*) FROM readings').fetchone()[0],0)
            self.assertEqual(conn.execute('SELECT state FROM devices').fetchone()[0],'error')

    def test_rtu_form_test_and_collection_without_plc_registers(self):
        form = dict(csrf=self.csrf, name='Contor RS485', kind='real', transport='rtu',
                    serial_port='/dev/cu.usbserial-test', unit_id='7', baudrate='19200',
                    parity='N', stopbits='2', interval='5', timeout='1', confirmed='yes')
        for key, address, fc in [('power', '12', '3'), ('voltage_r', '40', '4')]:
            form.update({f'{key}_{field}': value for field, value in dict(
                enabled='on', address=address, fc=fc, type='uint16', scale='.1',
                offset='0', byteorder='big', wordorder='big').items()})
        response = self.client.post('/devices/save', data=form, follow_redirects=True)
        self.assertIn('Configurație salvată'.encode(), response.data)
        self.assertIn(b'/dev/cu.usbserial-test', response.data)
        row = self.row()
        settings = json.loads(row['settings'])
        self.assertEqual(settings['transport'], 'rtu')
        self.assertNotIn('host', settings)
        self.assertNotIn('valid_address', settings)

        with patch('modbus.reader.ModbusSerialClient') as serial_client:
            serial = serial_client.return_value
            serial.connect.return_value = True
            serial.read_holding_registers.return_value = ReadHoldingRegistersResponse(registers=[125])
            serial.read_input_registers.return_value = ReadInputRegistersResponse(registers=[2300])
            response = self.client.post(f'/devices/{row["id"]}/test',
                                        data={'csrf': self.csrf}, follow_redirects=True)
            self.assertIn('Citire Modbus RTU reușită'.encode(), response.data)
            serial_client.assert_called_once_with(port='/dev/cu.usbserial-test', baudrate=19200,
                                                  parity='N', stopbits=2, bytesize=8,
                                                  timeout=1.0, retries=0)
            serial.read_holding_registers.assert_called_once_with(address=12, count=1, device_id=7)
            serial.read_input_registers.assert_called_once_with(address=40, count=1, device_id=7)
            serial.close.assert_called_once()
            with module.db() as conn:
                self.assertEqual(conn.execute('SELECT COUNT(*) FROM readings').fetchone()[0], 0)

            self.collector.sample(row)
            with module.db() as conn:
                reading = conn.execute('SELECT * FROM readings').fetchone()
                self.assertEqual((reading['source'], reading['power'], reading['voltage_r']),
                                 ('real', 12.5, 230))
                self.assertEqual(conn.execute('SELECT state FROM devices').fetchone()[0], 'online')

            serial.read_input_registers.return_value = ExceptionResponse(4, 2)
            self.collector.sample(row)
            with module.db() as conn:
                self.assertEqual(conn.execute('SELECT COUNT(*) FROM readings').fetchone()[0], 1)
                device = conn.execute('SELECT state, detail FROM devices').fetchone()
                self.assertEqual(device['state'], 'error')
                self.assertIn('Modbus FC4, adresă PDU 40', device['detail'])

    def test_scheduled_polling(self):
        row=self.row()
        with module.db() as conn:conn.execute('UPDATE devices SET enabled=1 WHERE id=?',(row['id'],))
        self.collector.start()
        deadline=time.monotonic()+7
        count=0
        while time.monotonic()<deadline:
            with module.db() as conn:count=conn.execute('SELECT COUNT(*) FROM readings').fetchone()[0]
            if count:break
            time.sleep(.1)
        self.assertGreater(count,0)

    def test_simulator_resume_preserves_index_and_keeps_increasing(self):
        self.row()
        with module.db() as conn:
            module.save_reading(conn,self.d['name'],'2026-01-01T10:00:00',dict(energy=2345.678,power=5),'simulator')
        value=saved_energy(module.app.config['DATABASE'],self.d['port'])
        self.server.sim=Simulation(energy_start=value)
        first=read_meter(self.d)['values']['energy']
        self.assertAlmostEqual(first,2345.678,places=3)
        self.server.sim.start-=10
        self.assertGreater(read_meter(self.d)['values']['energy'],first)
        with module.db() as conn:
            self.assertEqual(conn.execute('SELECT COUNT(*) FROM readings').fetchone()[0],1)

    def test_resume_ignores_real_readings_and_other_simulator_ports(self):
        self.row()
        other=copy.deepcopy(self.d);other.update(name='Alt simulator',port=self.d['port']%65535+1)
        with module.db() as conn:
            conn.execute('INSERT INTO devices(meter,settings) VALUES(?,?)',(other['name'],json.dumps(other)))
            module.save_reading(conn,self.d['name'],'2026-01-01T10:00:00',dict(energy=1500,power=5),'simulator')
            module.save_reading(conn,self.d['name'],'2026-01-01T10:00:00',dict(energy=9999,power=5),'real')
            module.save_reading(conn,other['name'],'2026-01-01T10:00:00',dict(energy=8000,power=5),'simulator')
        self.assertEqual(saved_energy(module.app.config['DATABASE'],self.d['port']),1500)
        self.assertEqual(saved_energy(module.app.config['DATABASE'],other['port']),8000)

    def test_resume_does_not_create_a_missing_database(self):
        path=Path(self.tmp.name)/'absent.db'
        self.assertEqual(saved_energy(path,self.d['port']),1000)
        self.assertFalse(path.exists())

    def test_forms_validation_and_no_hardware_required(self):
        for path in ['/dashboard','/devices','/alarms','/measurements','/static/js/devices.js']:
            with self.client.get(path) as response:
                self.assertEqual(response.status_code,200)
        self.assertEqual(self.client.post('/devices/simulator').status_code,400)
        self.assertEqual(self.client.post('/devices/simulator',data={'csrf':self.csrf}).status_code,302)
        page=self.client.get('/devices?edit=1')
        self.assertEqual(page.status_code,200)
        form={k:str(v) for k,v in self.d.items() if k!='mapping'}
        form.update(csrf=self.csrf,name='Real planificat',kind='real',confirmed='')
        for key,spec in self.d['mapping'].items():
            form[key+'_enabled']='on'
            form.update({key+'_'+k:str(v) for k,v in spec.items()})
        response=self.client.post('/devices/save',data=form,follow_redirects=True)
        self.assertIn('Configurație salvată'.encode(),response.data)
        with module.db() as conn:
            row=conn.execute('SELECT * FROM devices WHERE meter=?',('Real planificat',)).fetchone()
            self.assertEqual(row['enabled'],0)
        response=self.client.post(f'/devices/{row["id"]}/toggle',data={'csrf':self.csrf},follow_redirects=True)
        self.assertIn('Confirmă mai întâi'.encode(),response.data)
        bad=copy.deepcopy(self.d);bad['mapping']['energy']['address']=1000
        with self.assertRaises(ValueError):validate_device(bad,module.KEYS)

    def test_reports_separate_sources_resets_and_alarms(self):
        self.row()
        def values(energy,power=5):return dict(energy=energy,power=power,voltage_r=260)
        with module.db() as conn:
            module.save_reading(conn,self.d['name'],'2026-01-01T10:00:00',values(10),'simulator')
            module.save_reading(conn,self.d['name'],'2026-01-01T11:00:00',values(17),'simulator')
            module.save_reading(conn,self.d['name'],'2026-01-01T10:00:00',values(1000),'real')
        query=dict(meter=self.d['name'],source='simulator',start='2026-01-01T00:00:00',end='2026-01-01T12:00:00',price=2)
        response=self.client.get('/dashboard',query_string=query)
        self.assertEqual(response.status_code,200)
        self.assertIn(b'14.00',response.data)
        report=self.client.get('/export',query_string=query).data.decode()
        self.assertEqual(len(report.splitlines()),3)
        self.assertNotIn(',real,',report)
        with module.db() as conn:
            alarm=conn.execute('SELECT id FROM alarms LIMIT 1').fetchone()[0]
        self.client.post(f'/alarms/{alarm}/acknowledge',data={'csrf':self.csrf,'meter':self.d['name']})
        with module.db() as conn:
            self.assertEqual(conn.execute('SELECT acknowledged FROM alarms WHERE id=?',(alarm,)).fetchone()[0],1)
            module.save_reading(conn,self.d['name'],'2026-01-01T11:30:00',values(1),'simulator')
        self.assertIn('Index de energie descrescător'.encode(),self.client.get('/dashboard',query_string=query).data)

    def test_decode_word_orders_and_signed(self):
        base=dict(type='float32',byteorder='big',wordorder='big',scale=1,offset=0)
        raw=struct.pack('>f',23.5)
        regs=list(struct.unpack('>HH',raw))
        self.assertEqual(decode(regs,base),23.5)
        self.assertEqual(decode(regs[::-1],dict(base,wordorder='little')),23.5)
        self.assertEqual(decode([65535],dict(base,type='int16')),-1)
        self.assertEqual(decode([0,0,0,1000],dict(base,type='uint64',scale=.001)),1)

    def test_multiple_simulators_and_separate_history(self):
        for name in ['', '', 'Atelier']:
            response=self.client.post('/devices/simulator',data={
                'csrf':self.csrf,'name':name,'port':self.d['port']})
            self.assertEqual(response.status_code,302)
        with module.db() as conn:
            rows=conn.execute('SELECT * FROM devices ORDER BY id').fetchall()
        self.assertEqual([r['meter'] for r in rows],['Simulator local','Simulator local 2','Atelier'])
        for row in rows:
            self.assertEqual(json.loads(row['settings'])['port'],self.d['port'])
            self.collector.sample(row)
        self.server.sim.start-=4
        for row in rows:self.collector.sample(row)
        with module.db() as conn:
            self.assertEqual(conn.execute('SELECT COUNT(DISTINCT meter) FROM readings').fetchone()[0],3)
        for form in [{'name':'Atelier'}, {'port':'0'}, {'name':'x'*81}]:
            self.client.post('/devices/simulator',data=dict(csrf=self.csrf,**form))
        with module.db() as conn:
            self.assertEqual(conn.execute('SELECT COUNT(*) FROM devices').fetchone()[0],3)
        page=self.client.get('/devices').data.decode()
        self.assertIn('＋ Simulator',page)
        self.assertIn('Simulator local 2',page)

    def test_old_database_migration_preserves_alarms(self):
        path=Path(self.tmp.name)/'old.db'
        with sqlite3.connect(path) as conn:
            conn.execute('CREATE TABLE readings (id INTEGER PRIMARY KEY, meter TEXT NOT NULL,timestamp TEXT NOT NULL,source TEXT NOT NULL,'+','.join(k+' REAL NOT NULL' for k in module.KEYS)+',UNIQUE(meter,timestamp))')
            conn.execute('CREATE TABLE alarms (id INTEGER PRIMARY KEY,reading_id INTEGER NOT NULL REFERENCES readings(id) ON DELETE CASCADE,title TEXT NOT NULL,message TEXT NOT NULL,acknowledged INTEGER NOT NULL DEFAULT 0)')
            cols=['meter','timestamp','source']+module.KEYS
            conn.execute('INSERT INTO readings('+','.join(cols)+') VALUES('+','.join('?' for _ in cols)+')',['Sala de sport','2026-01-01T00:00:00','manual']+[0]*len(module.KEYS))
            conn.execute("INSERT INTO alarms(reading_id,title,message) VALUES(1,'test','test')")
        module.app.config['DATABASE']=path
        module.init_db()
        with module.db() as conn:
            self.assertEqual(conn.execute('SELECT COUNT(*) FROM readings').fetchone()[0],1)
            self.assertEqual(conn.execute('SELECT COUNT(*) FROM alarms').fetchone()[0],1)
            self.assertEqual(conn.execute('PRAGMA foreign_key_check').fetchall(),[])

if __name__=='__main__':unittest.main()
