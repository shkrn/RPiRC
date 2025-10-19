# wasd_drive_fixed.py
import RPi.GPIO as GPIO, sys, termios, tty, time

# === BCMピン ===
IN1_L, IN2_L = 5, 6
IN1_R, IN2_R = 16, 26
PWM_FREQ = 1000
DUTY = 30
PULSE = 0.25

# ★ここで極性補正（逆なら -1 に変更）
DIR_L = 1   # 左が逆に回るなら -1
DIR_R = 1   # 右が逆に回るなら -1

GPIO.setwarnings(False)
GPIO.setmode(GPIO.BCM)
for p in [IN1_L, IN2_L, IN1_R, IN2_R]:
    GPIO.setup(p, GPIO.OUT, initial=GPIO.LOW)

pwmL1 = GPIO.PWM(IN1_L, PWM_FREQ); pwmL2 = GPIO.PWM(IN2_L, PWM_FREQ)
pwmR1 = GPIO.PWM(IN1_R, PWM_FREQ); pwmR2 = GPIO.PWM(IN2_R, PWM_FREQ)
for p in [pwmL1, pwmL2, pwmR1, pwmR2]: p.start(0)

def stop():
    for p in [pwmL1, pwmL2, pwmR1, pwmR2]: p.ChangeDutyCycle(0)
    for p in [IN1_L, IN2_L, IN1_R, IN2_R]: GPIO.output(p, GPIO.LOW)

def side(val, inA, inB, pwmA, pwmB):
    if val>0:
        GPIO.output(inB, GPIO.LOW); pwmB.ChangeDutyCycle(0)
        pwmA.ChangeDutyCycle(min(val,100))
    elif val<0:
        GPIO.output(inA, GPIO.LOW); pwmA.ChangeDutyCycle(0)
        pwmB.ChangeDutyCycle(min(-val,100))
    else:
        pwmA.ChangeDutyCycle(0); pwmB.ChangeDutyCycle(0)
        GPIO.output(inA, GPIO.LOW); GPIO.output(inB, GPIO.LOW)

def drive(left, right, t=PULSE):
    side(left*DIR_L,  IN1_L, IN2_L, pwmL1, pwmL2)
    side(right*DIR_R, IN1_R, IN2_R, pwmR1, pwmR2)
    time.sleep(t)
    stop()

def getch():
    fd = sys.stdin.fileno()
    old = termios.tcgetattr(fd)
    try:
        tty.setraw(fd); ch = sys.stdin.read(1)
    finally:
        termios.tcsetattr(fd, termios.TCSADRAIN, old)
    return ch

print("W:前進  S:後退  A:左旋回  D:右旋回  X:停止  Q:終了")
try:
    while True:
        c = getch().lower()
        if c=='w': drive(DUTY, DUTY)          # 前進
        elif c=='s': drive(-DUTY, -DUTY)      # 後退
        elif c=='a': drive(-DUTY, DUTY)       # 左旋回（左後・右前）
        elif c=='d': drive(DUTY, -DUTY)       # 右旋回（左前・右後）
        elif c=='x': stop()
        elif c=='q': break
finally:
    stop()
    for p in [pwmL1,pwmL2,pwmR1,pwmR2]: p.stop()
    GPIO.cleanup([IN1_L, IN2_L, IN1_R, IN2_R])
