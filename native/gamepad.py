"""Focused Windows XInput capture. No driver installation or global hooks."""
import ctypes
import os
import struct
from dataclasses import dataclass

MASK=0xf3ff

@dataclass(frozen=True)
class Report:
    buttons:int=0
    left_trigger:int=0
    right_trigger:int=0
    lx:int=0
    ly:int=0
    rx:int=0
    ry:int=0

    def encode(self):
        if self.buttons & ~MASK:
            raise ValueError('Unsupported controller buttons')
        return struct.pack('>BBBBHBBhhhh',3,0,0,0,self.buttons,self.left_trigger,
                           self.right_trigger,self.lx,self.ly,self.rx,self.ry)+bytes(24)


class Gamepad(ctypes.Structure):
    _fields_=[('buttons',ctypes.c_uint16),('lt',ctypes.c_uint8),('rt',ctypes.c_uint8),
              ('lx',ctypes.c_int16),('ly',ctypes.c_int16),('rx',ctypes.c_int16),('ry',ctypes.c_int16)]


class State(ctypes.Structure):
    _fields_=[('packet',ctypes.c_uint32),('gamepad',Gamepad)]


class XInput:
    def __init__(self,index=0,reader=None):
        if index not in range(4):
            raise ValueError('Controller index must be 0–3')
        self.index=index
        if reader is None:
            if os.name!='nt':
                raise RuntimeError('XInput capture requires Windows')
            # Explicit System32-only DLL search, no working-directory DLL.
            for dll in ('xinput1_4.dll','xinput9_1_0.dll'):
                try:
                    self.lib=ctypes.WinDLL(dll,winmode=0x800)
                    reader=self.lib.XInputGetState
                    reader.argtypes=[ctypes.c_uint32,ctypes.POINTER(State)]
                    reader.restype=ctypes.c_uint32
                    break
                except OSError:continue
            if reader is None:raise RuntimeError('Windows XInput unavailable')
        self.reader=reader

    def poll(self):
        state=State()
        if self.reader(self.index,ctypes.byref(state))!=0:return None
        g=state.gamepad
        return Report(g.buttons&MASK,g.lt,g.rt,g.lx,g.ly,g.rx,g.ry)


def neutralized(report):
    """Suppress normal center drift for the neutral arming sample only."""
    if report is None:return None
    return (report.buttons==0 and report.left_trigger<=30 and report.right_trigger<=30
            and report.lx*report.lx+report.ly*report.ly<=7849**2
            and report.rx*report.rx+report.ry*report.ry<=8689**2)


class FocusGate:
    """A fresh connection/focus requires an explicit local arm and neutral sample."""
    def __init__(self):
        self.armed=False;self.ready=False
    def arm(self):
        self.armed=True;self.ready=False
    def release(self):
        self.armed=False;self.ready=False
        return Report()
    def sample(self,report):
        if not self.armed:return Report()
        if report is None:
            self.ready=False
            return Report()
        if not self.ready:
            if neutralized(report):self.ready=True
            return Report()
        return report
