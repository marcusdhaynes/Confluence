import unittest
from control import snapshot,key_code,InputQueue,impulse
class InputTests(unittest.TestCase):
    def test_snapshot(self):
        p=snapshot([65],1,(65535,0))
        self.assertEqual(len(p),40)
        self.assertEqual(p[:8],b'\x01\x01\x01\x00\xff\xff\x00\x00')
        self.assertEqual(p[8+65//8],2)
    def test_empty_and_mapping(self):
        self.assertEqual(snapshot(),b'\x01'+bytes(39))
        self.assertEqual(key_code('a'),65)
        self.assertEqual(key_code('Left'),37)
        self.assertIsNone(key_code('Super_L'))
    def test_order_and_backpressure(self):
        q=InputQueue()
        pressed=snapshot([65]);released=snapshot()
        self.assertTrue(q.put(pressed,True))
        self.assertTrue(q.put(released,True))
        self.assertEqual(q.get(.1),pressed)
        self.assertEqual(q.get(.1),released)
        for _ in range(16):self.assertTrue(q.put(pressed,True))
        self.assertTrue(q.put(released))
        self.assertFalse(q.put(released,True))
    def test_invalid(self):
        for args in [([0],0,None),([],1,None),([],0,(-1,0))]:
            with self.assertRaises(ValueError):snapshot(*args)
    def test_extended_impulse_encoding(self):
        p=impulse([65],1,(-20,120))
        self.assertEqual(len(p),40)
        self.assertEqual(p[:8],bytes.fromhex('02000101ffec0078'))
        self.assertEqual(p[8+65//8],2)
        self.assertEqual(impulse(delta=(0,-120),mode=2)[:8],bytes.fromhex('020000020000ff88'))
        for delta,mode in [((4097,0),1),((0,-4097),2),((0,0),3)]:
            with self.assertRaises(ValueError):impulse(delta=delta,mode=mode)
    def test_gamepad_wire_and_focus_gate(self):
        from gamepad import Report,FocusGate,XInput,State
        import ctypes
        active=Report(0x1000,255,0,-32768,32767,1,-1)
        self.assertEqual(active.encode()[:16],bytes.fromhex('030000001000ff0080007fff0001ffff'))
        self.assertEqual(len(active.encode()),40)
        gate=FocusGate();gate.arm()
        self.assertEqual(gate.sample(active),Report())
        self.assertEqual(gate.sample(Report(lx=200,ly=-150,left_trigger=4)),Report())
        self.assertEqual(gate.sample(active),active)
        self.assertEqual(gate.sample(None),Report())
        self.assertEqual(gate.sample(active),Report())
        self.assertEqual(gate.release(),Report())
        def reader(index,ptr):
            self.assertEqual(index,2)
            s=ctypes.cast(ptr,ctypes.POINTER(State)).contents
            s.gamepad.buttons=0x1000;s.gamepad.lx=-32768
            return 0
        self.assertEqual(XInput(2,reader).poll(),Report(buttons=0x1000,lx=-32768))
    def test_reconnect_supervisor(self):
        from media import recover_control
        now=[0]
        def clock():return now[0]
        def sleep(n):now[0]+=n
        replies=iter([('retry',True),('retry',False),('closed',True)])
        self.assertEqual(recover_control(lambda:next(replies),clock,sleep),0)
        self.assertEqual(now[0],.75)
        self.assertEqual(recover_control(lambda:('failed',True),clock,sleep),1)
        self.assertEqual(recover_control(lambda:('retry',False),clock,sleep),1)
        self.assertLessEqual(now[0],30.75)
if __name__=='__main__':unittest.main()
