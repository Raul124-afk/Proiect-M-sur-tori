"""Server Modbus TCP local pentru verificarea aplicației, fără echipamente.
Implementează doar citirea FC3/FC4. Valorile sunt sintetice, nu măsurători NZM.
"""
import argparse
from contextlib import closing
import json
import math
from pathlib import Path
import socketserver
import sqlite3
import struct
import threading
import time

PROFILE = json.loads((Path(__file__).parent/'profiles'/'easye4_plan.json').read_text())
FORMAT = {'uint16':'H','int16':'h','uint32':'I','int32':'i','uint64':'Q','int64':'q','float32':'f','float64':'d'}

def saved_energy(database, port):
    """Reia indexul simulat al acestui port, fără a modifica baza aplicației."""
    database = Path(database)
    if not database.exists():
        return 1000.0
    energy = 1000.0
    with closing(sqlite3.connect(database.resolve().as_uri()+'?mode=ro', uri=True)) as conn:
        for meter, settings in conn.execute('SELECT meter,settings FROM devices'):
            settings = json.loads(settings)
            if settings.get('kind') != 'simulator' or int(settings.get('port', 502)) != port:
                continue
            value = conn.execute("SELECT MAX(energy) FROM readings WHERE meter=? AND source='simulator'", (meter,)).fetchone()[0]
            if value is not None:
                if not math.isfinite(value) or value < 0:
                    raise ValueError('Index simulat invalid în baza de date.')
                energy = max(energy, value)
    return energy

class Simulation:
    def __init__(self,freeze_after=None,invalid_after=None,energy_start=1000.0):
        if not math.isfinite(energy_start) or energy_start < 0:
            raise ValueError('Indexul inițial trebuie să fie finit și pozitiv sau zero.')
        self.energy_start=energy_start
        self.start=time.monotonic()
        self.lock=threading.Lock()
        self.freeze_after=freeze_after
        self.invalid_after=invalid_after
        self.last_step=-1
        self.registers={}

    def read(self,address,count):
        elapsed=time.monotonic()-self.start
        effective=min(elapsed,self.freeze_after) if self.freeze_after is not None else elapsed
        step=int(effective/2)
        with self.lock:
            if step!=self.last_step:
                power=5+math.sin(step/8)
                values=dict(power=power,energy=self.energy_start+step*5/1800,exported=0,pf=.96,frequency=50,apparent=power*1000/.96,reactive=power*290)
                for i,p in enumerate('rst'):
                    values.update({f'current_{p}':power*1000/(3*230*.96),f'voltage_{p}':230+i*.8,f'line_{p}':398+i})
                regs={}
                for key,spec in PROFILE['mapping'].items():
                    value=(values[key]-spec['offset'])/spec['scale']
                    if not spec['type'].startswith('float'):value=round(value)
                    raw=struct.pack('>'+FORMAT[spec['type']],value)
                    words=[int.from_bytes(raw[i:i+2],'big') for i in range(0,len(raw),2)]
                    regs.update({spec['address']+i:v for i,v in enumerate(words)})
                regs[PROFILE['valid_address']]=1
                regs[PROFILE['heartbeat_address']]=step%65536
                self.registers=regs
                self.last_step=step
            if self.invalid_after is not None and elapsed>=self.invalid_after:
                self.registers[PROFILE['valid_address']]=0
            if any(a not in self.registers for a in range(address,address+count)):
                return None
            return [self.registers[a] for a in range(address,address+count)]

class Handler(socketserver.BaseRequestHandler):
    def exact(self,n):
        chunks=b''
        while len(chunks)<n:
            part=self.request.recv(n-len(chunks))
            if not part:return None
            chunks+=part
        return chunks
    def handle(self):
        self.request.settimeout(10)
        try:
            while True:
                head=self.exact(7)
                if head is None:return
                transaction,protocol,length,unit=struct.unpack('>HHHB',head)
                if protocol!=0 or not 2<=length<=254:return
                body=self.exact(length-1)
                if not body:return
                fc=body[0]
                if unit!=1:
                    response=bytes([fc|128,11])
                elif fc not in (3,4):
                    response=bytes([fc|128,1])
                elif len(body)!=5:
                    response=bytes([fc|128,3])
                else:
                    addr,count=struct.unpack('>HH',body[1:])
                    if not 1<=count<=125:
                        response=bytes([fc|128,3])
                    else:
                        regs=self.server.sim.read(addr,count)
                        response=bytes([fc|128,2]) if regs is None else bytes([fc,2*count])+b''.join(struct.pack('>H',v) for v in regs)
                self.request.sendall(struct.pack('>HHHB',transaction,0,len(response)+1,unit)+response)
        except (OSError,ValueError):
            return

class Server(socketserver.ThreadingTCPServer):
    allow_reuse_address=True
    daemon_threads=True

if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--port',type=int,default=1502)
    parser.add_argument('--resume',action='store_true',help='Continuă indexul simulat salvat pentru acest port în database.db.')
    parser.add_argument('--freeze-after',type=float,help='Îngheață secvența după N secunde, pentru test stale.')
    parser.add_argument('--invalid-after',type=float,help='Setează DATA_VALID=0 după N secunde.')
    args=parser.parse_args()
    if not 1 <= args.port <= 65535:
        parser.error('Portul trebuie să fie între 1 și 65535.')
    energy_start=saved_energy(Path(__file__).parent/'database.db',args.port) if args.resume else 1000.0
    with Server(('127.0.0.1',args.port),Handler) as server:
        server.sim=Simulation(args.freeze_after,args.invalid_after,energy_start=energy_start)
        if args.resume:
            print(f'Index inițial continuat din baza aplicației: {energy_start:.3f} kWh.',flush=True)
        print(f'SIMULATOR, NU CONTOR REAL: 127.0.0.1:{args.port}, Unit ID 1, interval date 2 s.',flush=True)
        try:server.serve_forever()
        except KeyboardInterrupt:pass
