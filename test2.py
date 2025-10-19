# wasd_ramp.py  — ランプ(加速スロープ)付きWASD操作
import RPi.GPIO as GPIO, sys, termios, tty, time

# ==== 配線（BCM番号） ====
IN1_L, IN2_L = 5, 6
IN1_R, IN2_R = 16, 26

# ==== チューニング項目 ====
PWM_FREQ   = 1000      # 500/1000/1500Hzなどで試す
TARGET     = 60        # 目標Duty(%)：速くしたい時 45→60→70 と段階UP
RAMP_TIME  = 0.5       # 0→TARGETに上げる時間[s]
HOLD_TIME  = 0.5       # 目標Dutyで保持する時間[s]
COOLDOWN   = 0.01       # 停止パルス(惰性) or 間合い
DIR_L      = 1         # 逆回転する側があれば -1 に
DIR_R      = 1

# ==== 初期化 ====
GPIO.setwarnings(False)
GPIO.setmode(GPIO.BCM)
for p in [IN1_L, IN2_L, IN1_R, IN2_R]:
    GPIO.setup(p, GPIO.OUT, initial=GPIO.LOW)

pL1 = GPIO.PWM(IN1_L, PWM_FREQ); pL2 = GPIO.PWM(IN2_L, PWM_FREQ)
pR1 = GPIO.PWM(IN1_R, PWM_FREQ); pR2 = GPIO.PWM(IN2_R, PWM_FREQ)
for p in [pL1,pL2,pR1,pR2]: p.start(0)

def _side(val, inA, inB, pwmA, pwmB):  # val: -100..100
    if val > 0:
        GPIO.output(inB, GPIO.LOW); pwmB.ChangeDutyCycle(0)
        pwmA.ChangeDutyCycle(min(val,100))
    elif val < 0:
        GPIO.output(inA, GPIO.LOW); pwmA.ChangeDutyCycle(0)
        pwmB.ChangeDutyCycle(min(-val,100))
    else:
        pwmA.ChangeDutyCycle(0); pwmB.ChangeDutyCycle(0)
        GPIO.output(inA, GPIO.LOW); GPIO.output(inB, GPIO.LOW)

def drive(l, r):  # -100..100
    _side(l*DIR_L, IN1_L, IN2_L, pL1, pL2)
    _side(r*DIR_R, IN1_R, IN2_R, pR1, pR2)

def stop():
    drive(0,0)

def ramp_to(l_target, r_target, t_ramp=RAMP_TIME, t_hold=HOLD_TIME):
    # 0 -> 目標Dutyまでスムーズに上げて一定時間キープ、最後に停止
    steps = max(5, int(t_ramp/0.05))
    for k in range(1, steps+1):
        dL = int(l_target*k/steps)
        dR = int(r_target*k/steps)
        drive(dL, dR)
        time.sleep(t_ramp/steps)
    time.sleep(t_hold)
    stop()
    #time.sleep(COOLDOWN)

def getch():
    fd = sys.stdin.fileno()
    old = termios.tcgetattr(fd)
    try:
        tty.setraw(fd); ch = sys.stdin.read(1)
    finally:
        termios.tcsetattr(fd, termios.TCSADRAIN, old)
    return ch

print("W:前進  S:後退  A:左旋回  D:右旋回  X:停止  Q:終了")
print(f"(TARGET={TARGET}%, RAMP={RAMP_TIME}s, HOLD={HOLD_TIME}s, FREQ={PWM_FREQ}Hz)")

try:
    while True:
        c = getch().lower()
        if   c=='w': ramp_to( TARGET,  TARGET)      # 前進
        elif c=='s': ramp_to(-TARGET, -TARGET)      # 後退
        elif c=='a': ramp_to(-TARGET,  TARGET)      # 左旋回
        elif c=='d': ramp_to( TARGET, -TARGET)      # 右旋回
        elif c=='x': stop()
        elif c=='q': break
finally:
    stop()
    for p in [pL1,pL2,pR1,pR2]:
        try: p.stop()
        except: pass
    GPIO.cleanup([IN1_L, IN2_L, IN1_R, IN2_R])
