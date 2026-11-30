import serial, time, sys
s = serial.Serial("COM35", 115200, dsrdtr=False)
s.dtr = False
s.rts = True
time.sleep(0.2)
s.rts = False
time.sleep(0.5)
s.timeout = 0.2
t0 = time.time()
out = b""
while time.time() - t0 < 12:
    d = s.read(4096)
    if d:
        out += d
s.close()
sys.stdout.buffer.write(out)
sys.stdout.flush()
