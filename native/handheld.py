"""Fullscreen Linux handheld launcher. No persistent tokens or automatic input permission."""
import os
import pathlib
import time
from gamepad import SDLController

LABELS=('Host IPv4:port','Host public DER path','Pairing token','Viewer public DER (optional)',
        'Viewer private key (optional)','Mode','Audio','Timestamped A/V','Connect','Exit')
MODES=('View only','Request keyboard / mouse','Request controller')

def settings(values,Options,native):
    mode=values[5]
    if mode not in MODES:raise ValueError('Invalid mode')
    if values[7] and (not values[6] or mode=='View only'):raise ValueError('Timestamped A/V requires audio and control viewer')
    return Options(native=str(native),address=values[0],cert=values[1],token=values[2],
        viewer_cert=values[3],viewer_key=values[4],control=mode!='View only',
        gamepad='0' if mode==MODES[2] else 'Off',fullscreen=True,
        renderer='auto',recover=True,audio=values[6],av_sync=values[7],profile='Gaming')

def draw(pg,screen,values,selection,editing,message,confirm):
    w,h=screen.get_size();scale=min(w/1280,h/800)
    # Logical 1280x800, scaled uniformly for 720p and other handheld screens.
    canvas=pg.Surface((1280,800));canvas.fill((15,23,36))
    title=pg.font.Font(None,54);font=pg.font.Font(None,31);small=pg.font.Font(None,25)
    def text(s,x,y,f=font,c=(234,240,250)):
        canvas.blit(f.render(str(s),True,c),(x,y))
    text('CONFLUENCE',42,28,title);text('HANDHELD  /  PRIVATE REMOTE PLAY',44,84,small,(133,174,220))
    for i,label in enumerate(LABELS):
        y=124+i*55
        pg.draw.rect(canvas,(36,60,84) if selection==i else (24,35,52),(40,y,1200,48),border_radius=9)
        if selection==i:pg.draw.rect(canvas,(100,186,255),(40,y,1200,48),2,border_radius=9)
        value=values[i] if i<8 else ''
        if i==2:value='•'*min(len(value),64)
        if isinstance(value,bool):value='On' if value else 'Off'
        text(label,58,y+12);text(str(value)[-60:] if value else ('Enter / edit' if i<5 else ''),500,y+12)
        if editing and selection==i:text('EDIT',1125,y+12,small,(124,220,175))
    if confirm:text('Verify host SHA-256 independently:',44,690,small,(124,220,175));text(confirm,44,716,small)
    else:text(message[:115],44,690,small,(124,220,175))
    text('D-pad / arrows: navigate   A / Enter: select   B / Esc: cancel   Steam+X: keyboard',44,759,small,(160,176,197))
    size=(max(1,int(1280*scale)),max(1,int(800*scale)))
    screen.fill((0,0,0));screen.blit(pg.transform.smoothscale(canvas,size),((w-size[0])//2,(h-size[1])//2));pg.display.flip()

def run(native,build,Options,Session,certificate):
    import pygame as pg
    values=['192.168.1.2:45455','','','','',MODES[0],False,False]
    selection=0;editing=False;confirm=None;approved=None;message='Select connection details. Use the Steam keyboard to type.'
    session=Session();screen=None;pad=None;prior={};pad_ready=False
    def open_ui():
        nonlocal screen,pad,prior,pad_ready
        pg.display.init();pg.font.init();screen=pg.display.set_mode((0,0),pg.FULLSCREEN)
        pg.display.set_caption('Confluence Handheld');pad=SDLController(0);prior={};pad_ready=False
    def close_ui():
        nonlocal screen,pad
        if pad:pad.close();pad=None
        pg.key.stop_text_input();pg.display.quit();screen=None
    def activate():
        nonlocal selection,editing,confirm,approved,message
        if selection<5:
            editing=not editing
            if editing:pg.key.start_text_input()
            else:pg.key.stop_text_input()
        elif selection==5:values[5]=MODES[(MODES.index(values[5])+1)%len(MODES)];values[7]=False
        elif selection==6:values[6]=not values[6];values[7]=values[7] and values[6]
        elif selection==7:
            if values[5]==MODES[0]:message='Choose an authorized control viewer for timestamped mode.'
            else:values[7]=not values[7];values[6]=values[6] or values[7]
        elif selection==8:
            try:
                opts=settings(values,Options,native);args,env=build(opts,'viewer',system='Linux')
                pin=certificate(opts.cert)
                if confirm!=pin or approved!=tuple(values):
                    confirm=pin;approved=tuple(values);message='Press Connect again only after fingerprint verification.';return True
                if opts.gamepad!='Off':args+=['--handheld-controls']
                session.start(args,env);values[2]='';confirm=None;approved=None;close_ui()
                # Stream process owns the display and controller until it exits.
                while session.active():
                    result=session.poll()
                    if result is not None:message='Session ended' if result==(0,False) else 'Session interrupted; check host and network'
                    time.sleep(.05)
                open_ui()
            except Exception:
                values[2]='';confirm=None;approved=None;message='Connection setup failed. Check files, endpoint, token and media dependencies.'
                if screen is None:open_ui()
        else:return False
        return True
    def cancel():
        nonlocal editing,confirm,approved
        if editing:editing=False;pg.key.stop_text_input();return True
        if confirm:confirm=None;approved=None;return True
        return False
    try:
        open_ui();clock=pg.time.Clock();running=True
        while running:
            for event in pg.event.get():
                if event.type==pg.QUIT:running=False;break
                if event.type==pg.WINDOWFOCUSLOST:pad_ready=False;prior={}
                if event.type==pg.TEXTINPUT and editing and selection<5:
                    limit=64 if selection==2 else 4096
                    if all(c.isprintable() for c in event.text):values[selection]=(values[selection]+event.text)[:limit]
                    confirm=None;approved=None
                if event.type==pg.KEYDOWN:
                    if event.key==pg.K_ESCAPE:running=cancel()
                    elif event.key==pg.K_RETURN:running=activate()
                    elif editing and event.key==pg.K_BACKSPACE:values[selection]=values[selection][:-1];confirm=None;approved=None
                    elif not editing and event.key in (pg.K_UP,pg.K_DOWN):
                        selection=(selection+(-1 if event.key==pg.K_UP else 1))%len(LABELS);confirm=None;approved=None
                if event.type==pg.MOUSEBUTTONDOWN and event.button==1 and not editing:
                    w,h=screen.get_size();sc=min(w/1280,h/800)
                    x=(event.pos[0]-(w-1280*sc)/2)/sc;y=(event.pos[1]-(h-800*sc)/2)/sc
                    if 40<=x<=1240 and 124<=y<674:
                        row=int((y-124)//55)
                        if row==selection:running=activate()
                        else:selection=row;confirm=None;approved=None
            if not running:break
            report=pad.poll() if pg.key.get_focused() else None
            if report is None:pad_ready=False;prior={}
            else:
                buttons=pad.buttons.copy()
                if not any(buttons.values()):pad_ready=True
                if pad_ready:
                    pressed=lambda b:buttons.get(b,False) and not prior.get(b,False)
                    if not editing and (pressed('DPAD_UP') or pressed('DPAD_DOWN')):
                        selection=(selection+(-1 if pressed('DPAD_UP') else 1))%len(LABELS);confirm=None;approved=None
                    if pressed('A'):running=activate()
                    elif pressed('B'):running=cancel()
                prior=buttons
            if running:draw(pg,screen,values,selection,editing,message,confirm)
            clock.tick(30)
    finally:
        values[2]='';approved=None
        if session.active():
            session.request_stop()
            deadline=time.monotonic()+24
            while session.active() and time.monotonic()<deadline:session.poll();time.sleep(.05)
        close_ui()

def self_test():
    os.environ['SDL_VIDEODRIVER']='dummy';os.environ['SDL_AUDIODRIVER']='dummy'
    import pygame as pg
    from desktop import Options
    pg.display.init();pg.font.init()
    try:
        screen=pg.display.set_mode((1280,800))
        values=['192.168.1.2:45455','host.der','a'*64,'','',MODES[2],True,True]
        o=settings(values,Options,'native')
        assert o.fullscreen and o.control and o.gamepad=='0' and o.av_sync
        draw(pg,screen,values,8,False,'Ready','b'*64)
        assert screen.get_at((50,130))[:3]!=(0,0,0)
        controller=SDLController();controller.poll();controller.close()
    finally:pg.display.quit()
    print('PASS: handheld SDL launcher render, options and controller initialization')
