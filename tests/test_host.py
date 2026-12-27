"""Exercise the desk on archived and synthetic traffic without opening a device."""
import sys, tempfile, tkinter as tk, unittest, csv, io, contextlib
from pathlib import Path
from unittest.mock import patch
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'host'))
import desk, metrics

class Receiver:
    port='LOCAL_TEST'
    def __init__(self):
        self.data=bytearray()
        self.closed=False
    def read(self,n):
        chunk=self.data[:n]
        del self.data[:n]
        return bytes(chunk)
    def close(self):
        self.closed=True

class TestModel(unittest.TestCase):
    def test_stats(self):
        p=[metrics.status(t,s) for t,s in metrics.read_log(desk.OFFLINE)]
        d=metrics.static(p)
        self.assertEqual(len(p),600)
        self.assertAlmostEqual(d['sd_drop'],70.2,delta=.05)
        self.assertEqual(round(d['delta'],3),-1.105)
    def test_timer(self):
        self.assertEqual(metrics.timing('PERF,500,9900,10100,5000000,40,220'),(500,9900,10100,5000000,40,220))
        for s in ('PERF,0,1,1,1,1,1','PERF,500,11000,10000,5000000,1,1'):
            self.assertRaises(ValueError,metrics.timing,s)
    def test_interrupted(self):
        m=desk.Window()
        for i in range(30): m.add(.5*i,'S,70,EF4017,READY,2,12,23')
        self.assertEqual(m.snapshot()['roll']['mean'],.23)
        m.add(18.,'S,70,EF4017,READY,2,12,23')
        self.assertRaises(ValueError,m.snapshot)
        m.add(19,'FAULT,I2C');m.add(19.2,'ERR,IMU_READ')
        self.assertEqual((m.reason,m.errors,len(m.ready)),('I2C',1,0))
    def test_motion(self):
        m=desk.Window()
        for i in range(30): m.add(.5*i,f'S,70,EF4017,READY,2,12,{i*5}')
        self.assertRaises(ValueError,m.snapshot)

class TestDesk(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.root=tk.Tk();cls.root.withdraw()
        cls.d=desk.Desk(cls.root)
        cls.root.update()
    @classmethod
    def tearDownClass(cls):
        cls.d.close()
    def test_use(self):
        d=self.d
        self.assertTrue(d.offline)
        self.assertEqual(len(d.model.chart),600)
        with tempfile.TemporaryDirectory() as td,patch.object(desk,'REC',Path(td)),patch.object(desk.monitor,'detect',return_value='LOCAL_TEST'),patch('serial.Serial',return_value=Receiver()),contextlib.ExitStack() as stack:
            stack.callback(d.disconnect)
            d.toggle()
            port=d.port
            self.assertEqual(port.port,'LOCAL_TEST')
            port.data.extend(b'S,70,EF4017,REA')
            d.poll()
            self.assertIsNone(d.model.last)
            port.data.extend(b'DY,2,120,105\r\n')
            d.poll()
            self.assertEqual(d.model.last.roll,1.05)
            d.model.clear()
            for i in range(30): d.line(.5*i,'S,70,EF4017,READY,2,119,104')
            d.update()
            d.entry.insert(0,'1,0')
            d.save();d.save()
            files=list(Path(td).glob('*_reference.csv'))
            self.assertEqual(len(files),1)
            rows=list(csv.DictReader(io.StringIO(files[0].read_text(encoding='utf-8-sig'))))
            self.assertEqual(len(rows),30)
            self.assertEqual(float(rows[0]['roll_minus_user_ref_deg']),.04)
            d.line(16,'PERF,500,9900,10100,5000000,40,220')
            self.assertIn('10000.0',d.model.perf)
            d.line(17,'FAULT,YZ_ZERO');d.line(17.1,'ERR,IMU_READ')
            original=ROOT/'data/20261226_230936_038432_cold_uart.txt'
            log=original.read_text(encoding='ascii').splitlines()
            start=log.index('TILT,-80')
            for n,s in enumerate(log[start:start+303]):d.line(18+.03*n,s)
            flashed=list(Path(td).glob('*_FLASH.csv'))
            self.assertEqual(len(flashed),1)
            self.assertEqual(flashed[0].read_bytes(),(ROOT/'data/20261226_231007_944222_FLASH.csv').read_bytes())
            self.assertEqual(d.model.errors,1)
            d.toggle()
            self.assertTrue(port.closed)
            self.assertFalse(d.port)
            d.show_history()
            self.assertEqual(len(d.model.chart),600)
if __name__=='__main__':unittest.main(verbosity=2)
