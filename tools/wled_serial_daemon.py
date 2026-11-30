# Holds the WLED serial port open, forwards lines appended to wled_cmd.txt,
# logs replies, reconnects after USB dropouts and re-sends the last state command.
import serial,time,sys,os
S=sys.argv[1]; CMD=S+'/wled_cmd.txt'; LOG=S+'/wled_serial.log'; PORT='/dev/cu.usbserial-0001'
open(CMD,'w').close()
log=open(LOG,'a',buffering=1)
def L(m): log.write(time.strftime('%T')+' '+m+'\n')
pos=0; last_state=None
while True:
    try:
        s=serial.Serial(); s.port=PORT; s.baudrate=115200; s.timeout=0.2; s.dtr=False; s.rts=False
        s.open(); L('opened')
        if last_state:
            time.sleep(4); s.read(65536); s.write(last_state.encode()+b'\n'); L('RESEND '+last_state)
        while True:
            d=s.read(8192)
            if d: L('RX '+d.decode(errors='replace')[:600].replace('\n',' '))
            with open(CMD) as f:
                f.seek(pos); new=f.read(); pos=f.tell()
            for line in new.splitlines():
                line=line.strip()
                if not line: continue
                s.write(line.encode()+b'\n'); L('TX '+line)
                if line.startswith('{') and '"v"' not in line: last_state=line
    except Exception as e:
        L('LOST '+repr(e)[:120])
        try: s.close()
        except Exception: pass
        while not os.path.exists(PORT): time.sleep(0.5)
        time.sleep(1)
