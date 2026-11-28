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


# SDL's standard mapping is used rather than raw Linux device indices/evdev.
# No background event permission or direct device access is requested.
def sdl_report(buttons,axes,local_back=False):
    mapping={'DPAD_UP':1,'DPAD_DOWN':2,'DPAD_LEFT':4,'DPAD_RIGHT':8,'START':16,
             'BACK':32,'LEFTSTICK':64,'RIGHTSTICK':128,'LEFTSHOULDER':256,
             'RIGHTSHOULDER':512,'A':4096,'B':8192,'X':16384,'Y':32768}
    mask=sum(bit for name,bit in mapping.items() if buttons.get(name) and not (local_back and name=='BACK'))
    def stick(name,invert=False):
        x=max(-32768,min(32767,int(axes.get(name,0))))
        if invert:x=max(-32768,min(32767,-x))
        return 0 if abs(x)<5898 else x
    def trigger(name):
        x=max(0,min(32768,int(axes.get(name,0))))
        return 0 if x<3932 else round(x*255/32768)
    return Report(mask,trigger('TRIGGERLEFT'),trigger('TRIGGERRIGHT'),
                  stick('LEFTX'),stick('LEFTY',True),stick('RIGHTX'),stick('RIGHTY',True))

class SDLController:
    BUTTONS=('DPAD_UP','DPAD_DOWN','DPAD_LEFT','DPAD_RIGHT','START','BACK','LEFTSTICK',
             'RIGHTSTICK','LEFTSHOULDER','RIGHTSHOULDER','A','B','X','Y')
    AXES=('LEFTX','LEFTY','RIGHTX','RIGHTY','TRIGGERLEFT','TRIGGERRIGHT')
    def __init__(self,index=0,local_back=False):
        if index not in range(4):raise ValueError('Controller slot must be 0–3')
        import pygame as pg
        from pygame._sdl2 import controller
        controller.init()
        self.pg=pg;self.api=controller;self.index=index;self.local_back=local_back
        self.device=None;self.generation=0;self.last_open=0.;self.buttons={}
    def poll(self):
        import time
        try:
            if self.device is not None and not self.device.attached():self.close()
            if self.device is None:
                now=time.monotonic()
                if now-self.last_open<.5:return None
                self.last_open=now
                slots=[i for i in range(self.api.get_count()) if self.api.is_controller(i)]
                if self.index>=len(slots):return None
                self.device=self.api.Controller(slots[self.index]);self.generation+=1
            self.buttons={b:bool(self.device.get_button(getattr(self.pg,'CONTROLLER_BUTTON_'+b))) for b in self.BUTTONS}
            axes={a:self.device.get_axis(getattr(self.pg,'CONTROLLER_AXIS_'+a)) for a in self.AXES}
            return sdl_report(self.buttons,axes,self.local_back)
        except Exception:
            self.close();return None
    def close(self):
        if self.device is not None:
            try:self.device.quit()
            except Exception:pass
            self.device=None;self.generation+=1
        self.buttons={}
