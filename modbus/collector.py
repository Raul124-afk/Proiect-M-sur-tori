"""Un singur colector per proces. Pornește prin python app.py, fără reloader."""
import json
import logging
import threading
import time
from .reader import read_meter

class Collector:
    def __init__(self, connect_db, persist, clock):
        self.db, self.persist, self.clock = connect_db, persist, clock
        self.lock = threading.RLock()
        self.stop_event = threading.Event()
        self.thread = None
        self.sequences = {}
        self.due = {}

    def status(self, device_id, state, detail, success=False):
        stamp = self.clock().isoformat(timespec='seconds')
        with self.db() as conn:
            old = conn.execute('SELECT state,detail FROM devices WHERE id=?',(device_id,)).fetchone()
            conn.execute('UPDATE devices SET state=?,detail=?,last_attempt=? WHERE id=?',(state,detail,stamp,device_id))
            if success:
                conn.execute('UPDATE devices SET last_success=? WHERE id=?',(stamp,device_id))
            if old and (old['state'] != state or old['detail'] != detail):
                conn.execute('INSERT INTO connection_events(device_id,timestamp,state,detail) VALUES(?,?,?,?)',(device_id,stamp,state,detail))

    def sample(self, row):
        """Rulează sub lock. Pentru TCP, prima secvență stabilește baza de comparație."""
        device_id = row['id']
        d = json.loads(row['settings'])
        try:
            if not d.get('confirmed'):
                raise ValueError('Harta nu a fost confirmată.')
            result = read_meter(d)
            sequence = result['sequence']
            if sequence is not None:
                previous = self.sequences.get(device_id)
                if previous is None:
                    self.sequences[device_id] = sequence
                    self.status(device_id,'waiting','Prima citire reușită. Aștept o secvență RTU nouă înainte de salvare.')
                    return
                if previous == sequence:
                    self.status(device_id,'stale','Secvența RTU nu a avansat. Nu se salvează din nou valorile vechi.')
                    return
            self.persist(row['meter'], result['values'], d['kind'])
            if sequence is None:
                detail = 'Citire Modbus RTU salvată direct de la contor.'
            else:
                self.sequences[device_id] = sequence
                detail = 'Citire salvată cu DATA_VALID=1 și secvență RTU avansată.'
            self.status(device_id, 'online', detail, success=True)
        except Exception as exc:
            self.status(device_id,'error',str(exc)[:700])

    def run(self):
        while not self.stop_event.is_set():
            try:
                with self.lock:
                    with self.db() as conn:
                        rows = conn.execute('SELECT * FROM devices WHERE enabled=1 ORDER BY id').fetchall()
                    for row in rows:
                        if self.stop_event.is_set():
                            break
                        d = json.loads(row['settings'])
                        if time.monotonic() >= self.due.get(row['id'], 0):
                            self.sample(row)
                            self.due[row['id']] = time.monotonic() + d['interval']
            except Exception:
                logging.exception('Eroare în colector; se reîncearcă.')
            self.stop_event.wait(.5)

    def start(self):
        if not self.thread or not self.thread.is_alive():
            self.stop_event.clear()
            self.thread = threading.Thread(target=self.run,daemon=True,name='modbus-collector')
            self.thread.start()

    def stop(self):
        self.stop_event.set()
        if self.thread:
            self.thread.join(timeout=12)
