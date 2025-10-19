# wasd_hold_constant.py  — 押している間は一定速度ホールド版
import RPi.GPIO as GPIO, sys, termios, tty, time, select

# ==== 配線（BCM番号） ====
IN1_L, IN2_L = 5, 6
IN1_R, IN2_R = 16, 26

# ==== チューニング ====
PWM_FREQ   = 1500     # 500/1000/1500などで試す
TARGET     = 70       # 目標Duty[%]
ACC_UP     = 200.0    # 立ち上がり速度 [%/s] 例: 200なら1秒で+200%
ACC_DOWN   = 400.0    # 立ち下がり速度 [%/s] 速めに
IDLE_STOP  = 0.18     # キー入力が途絶えてから停止するまで[s]
DT         = 0.02     # 制御周期[s]（=50Hzループ）
DIR_L      = 1        # 逆回転なら -1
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

def drive(l, r):
    _side(l*DIR_L, IN1_L, IN2_L, pL1, pL2)
    _side(r*DIR_R, IN1_R, IN2_R, pR1, pR2)

def stop():
    drive(0,0)

# 端末をraw & 非ブロッキング読み取り
fd = sys.stdin.fileno()
old_term = termios.tcgetattr(fd)
tty.setcbreak(fd)  # rawでもOK

print("Hold-to-move: W前 S後 A左 D右 / X停止 / Q終了")
print(f"(TARGET={TARGET}%, FREQ={PWM_FREQ}Hz, ACC_UP={ACC_UP}%/s)")

try:
    # 目標/現在Duty
    tgtL = tgtR = 0.0
    curL = curR = 0.0
    last_key_time = 0.0
    active = False

    t_prev = time.time()
    while True:
        # ---- 入力読み取り（非ブロッキング）----
        r, _, _ = select.select([sys.stdin], [], [], 0)
        if r:
            c = sys.stdin.read(1).lower()
            now = time.time()
            last_key_time = now
            if   c == 'w': tgtL, tgtR, active =  TARGET,  TARGET, True
            elif c == 's': tgtL, tgtR, active = -TARGET, -TARGET, True
            elif c == 'a': tgtL, tgtR, active = -TARGET,  TARGET, True
            elif c == 'd': tgtL, tgtR, active =  TARGET, -TARGET, True
            elif c == 'x': tgtL, tgtR, active = 0.0, 0.0, False
            elif c == 'q': break  # 終了
            # 余計な改行を無視
            elif c in ['\n', '\r']: pass

        # ---- キーが離された（一定時間入力なし）→停止 ----
        now = time.time()
        if active and (now - last_key_time) > IDLE_STOP:
            tgtL = tgtR = 0.0
            active = False

        # ---- ランプ（一次遅れ）：一定速度維持 ----
        dt = now - t_prev
        t_prev = now
        # 加減速の最大変化量
        step_up   = ACC_UP   * dt
        step_down = ACC_DOWN * dt

        def approach(cur, tgt):
            if tgt > cur:
                cur = min(cur + step_up, tgt)
            elif tgt < cur:
                cur = max(cur - step_down, tgt)
            return cur

        curL = approach(curL, tgtL)
        curR = approach(curR, tgtR)

        drive(curL, curR)
        time.sleep(max(0.0, DT - (time.time()-now)))

finally:
    try:
        termios.tcsetattr(fd, termios.TCSADRAIN, old_term)
    except Exception:
        pass
    stop()
    for p in [pL1,pL2,pR1,pR2]:
        try: p.stop()
        except: pass
    GPIO.cleanup([IN1_L, IN2_L, IN1_R, IN2_R])
