# webcars.py — HTTPサイトから「押している間だけ一定速度ホールド」
# wasd_hold_constant.py と同等の制御ループ(ACC_UP/ACC_DOWN/IDLE_STOP/DT)をサーバ側に実装
import time, subprocess
import RPi.GPIO as GPIO
from flask import Flask, render_template_string
from flask_socketio import SocketIO

# ==== 配線（BCM番号） ====
IN1_L, IN2_L = 5, 6
IN1_R, IN2_R = 16, 26

# ==== チューニング（wasd_hold_constant と同じ意味）====
PWM_FREQ   = 1200   # 500/1000/1500 で試す
TARGET     = 100    # 目標Duty[%]
ACC_UP     = 200.0  # 立ち上がり [%/s]
ACC_DOWN   = 400.0  # 立ち下がり [%/s]
IDLE_STOP  = 0.18   # 入力が途絶えてから停止まで[s]
DT         = 0.02   # 制御周期[s]（=50Hz）
DIR_L      = 1      # 逆なら -1
DIR_R      = 1

# ==== GPIO初期化 ====
GPIO.setwarnings(False)
GPIO.setmode(GPIO.BCM)
for p in (IN1_L, IN2_L, IN1_R, IN2_R):
    GPIO.setup(p, GPIO.OUT, initial=GPIO.LOW)
pL1 = GPIO.PWM(IN1_L, PWM_FREQ); pL2 = GPIO.PWM(IN2_L, PWM_FREQ)
pR1 = GPIO.PWM(IN1_R, PWM_FREQ); pR2 = GPIO.PWM(IN2_R, PWM_FREQ)
for p in (pL1,pL2,pR1,pR2): p.start(0)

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

# ==== 監視（温度 / 電圧降下） ====
def _vcgencmd(args):
    try:
        out = subprocess.check_output(["/usr/bin/vcgencmd"] + args.split(),
                                      stderr=subprocess.DEVNULL).decode().strip()
        return out
    except Exception:
        return ""

def read_cpu_temp_c():
    s = _vcgencmd("measure_temp")
    if s.startswith("temp=") and s.endswith("'C"):
        try: return float(s.split("=")[1].split("'")[0])
        except: pass
    try:
        with open("/sys/class/thermal/thermal_zone0/temp") as f:
            return int(f.read())/1000.0
    except: pass
    return None

def read_throttled():
    s = _vcgencmd("get_throttled")
    try:
        val = int(s.split("=")[1], 16)
    except Exception:
        val = None
    flags = {
        "undervolt_now": bool(val & (1<<0)) if val is not None else None,
        "freqcap_now":   bool(val & (1<<1)) if val is not None else None,
        "throttle_now":  bool(val & (1<<2)) if val is not None else None,
        "softtemp_now":  bool(val & (1<<3)) if val is not None else None,
        "undervolt_hist":bool(val & (1<<16)) if val is not None else None,
        "freqcap_hist":  bool(val & (1<<17)) if val is not None else None,
        "throttle_hist": bool(val & (1<<18)) if val is not None else None,
        "softtemp_hist": bool(val & (1<<19)) if val is not None else None,
        "raw": f"0x{val:08x}" if val is not None else "N/A"
    }
    return flags

def read_core_volts():
    s = _vcgencmd("measure_volts core")
    try: return float(s.split("=")[1].split("V")[0])
    except Exception: return None

# ==== Flask / Socket.IO ====
app = Flask(__name__)
socketio = SocketIO(app, async_mode='eventlet', cors_allowed_origins="*")

HTML = """
<!doctype html>
<meta name="viewport" content="width=device-width, initial-scale=1" />
<title>RPi RC</title>
<style>
  body{font-family:sans-serif;margin:1rem}
  .row{display:flex;gap:.6rem;justify-content:center;margin:.4rem 0}
  button{font-size:1.2rem;padding:.7rem 1.2rem}
  .wide{width:8rem}
  .card{border:1px solid #ccc;border-radius:8px;padding:.8rem;margin:.6rem auto;max-width:560px}
  .warn{color:#d32f2f;font-weight:bold}
  .ok{color:#2e7d32;font-weight:bold}
  .val{font-family:monospace}
</style>
<h2>RPi RC</h2>

<div class="card">
  <h3>コントロール（押している間だけ一定速度ホールド）</h3>
  <div class="row"><button id="fwd"   class="wide">↑ 前進</button></div>
  <div class="row">
    <button id="left"  class="wide">← 左</button>
    <button id="stop"  class="wide">■ 停止</button>
    <button id="right" class="wide">右 →</button>
  </div>
  <div class="row"><button id="back"  class="wide">↓ 後退</button></div>
  <p>キーボード: WASD / 矢印、X=停止（フォーカス喪失/非表示でも安全停止）</p>
</div>

<div class="card">
  <h3>モニタ</h3>
  <div>CPU温度: <span id="temp" class="val">--</span> °C</div>
  <div>コア電圧(参考): <span id="vcore" class="val">--</span> V</div>
  <div>スロットリング: <span id="throt" class="val">--</span></div>
  <div>電圧降下(現在): <span id="uvnow" class="val">--</span></div>
  <div>電圧降下(履歴): <span id="uvhist" class="val">--</span></div>
  <div>raw: <span id="raw" class="val">--</span></div>
</div>

<script src="https://cdn.socket.io/4.7.2/socket.io.min.js" crossorigin="anonymous"></script>
<script>
  const s = io({transports:["websocket","polling"]});

  // 押している間だけ state:'down' を送り、離したら 'up'
  function bindHold(id, cmd){
    const el = document.getElementById(id);
    const down = e=>{e.preventDefault(); s.emit('cmd',{action:cmd,state:'down'}); };
    const up   = e=>{e.preventDefault(); s.emit('cmd',{action:cmd,state:'up'});   };
    el.addEventListener('pointerdown', down);
    el.addEventListener('pointerup',   up);
    el.addEventListener('pointerleave',up);
    el.addEventListener('pointercancel',up);
    // iOS予防
    el.addEventListener('touchstart', e=>{e.preventDefault(); down(e);}, {passive:false});
    el.addEventListener('touchend',   e=>{e.preventDefault(); up(e);},   {passive:false});
  }
  bindHold('fwd','fwd'); bindHold('back','back'); bindHold('left','left'); bindHold('right','right');
  document.getElementById('stop').onclick = ()=> s.emit('cmd',{action:'stop'});

  // キー操作（auto-repeat抑止 / 押下でdown, 離しでup）
  const pressed = new Set();
  const map = { 'w':'fwd','arrowup':'fwd','s':'back','arrowdown':'back','a':'left','arrowleft':'left','d':'right','arrowright':'right' };
  document.addEventListener('keydown', e=>{
    const k=(e.key||'').toLowerCase(); if(!map[k]){ if(k==='x'){ s.emit('cmd',{action:'stop'});} return; }
    e.preventDefault();
    if(pressed.has(k)) return;
    pressed.add(k);
    s.emit('cmd',{action:map[k], state:'down'});
  });
  document.addEventListener('keyup', e=>{
    const k=(e.key||'').toLowerCase(); if(!map[k]) return;
    e.preventDefault(); pressed.delete(k);
    s.emit('cmd',{action:map[k], state:'up'});
  });
  // フォーカス喪失/非表示で安全停止
  const sendStopAll = ()=>{ pressed.clear(); s.emit('cmd',{action:'stop'}); };
  window.addEventListener('blur', sendStopAll);
  document.addEventListener('visibilitychange', ()=>{ if(document.hidden) sendStopAll(); });

  // テレメトリ
  const el = id=>document.getElementById(id);
  s.on('telemetry', t=>{
    el('temp').textContent  = t.temp_c ?? '--';
    el('vcore').textContent = t.vcore ?? '--';
    el('throt').textContent = t.throttle_text ?? 'N/A';
    el('uvnow').innerHTML   = t.undervolt_now ? '<span class="warn">⚠ YES</span>' : '<span class="ok">OK</span>';
    el('uvhist').innerHTML  = t.undervolt_hist ? '<span class="warn">⚠ YES</span>' : '<span class="ok">OK</span>';
    el('raw').textContent   = t.raw ?? 'N/A';
  });
</script>
"""

@app.route("/")
def index():
    return HTML

# ====== サーバ側制御（wasd_hold_constant と同じ考え方）======
# 目標/現在Duty、押下状態、最後の入力時刻
tgtL = tgtR = 0.0
curL = curR = 0.0
active = False
last_input_ts = 0.0

pressed_actions = set()   # 例: {'fwd'} / {'left'} など（最後に押された方向を優先）

def set_target_for(action):
    global tgtL, tgtR, active, last_input_ts
    if action == "fwd":
        tgtL =  TARGET; tgtR =  TARGET
    elif action == "back":
        tgtL = -TARGET; tgtR = -TARGET
    elif action == "left":
        tgtL = -TARGET; tgtR =  TARGET
    elif action == "right":
        tgtL =  TARGET; tgtR = -TARGET
    active = True
    last_input_ts = time.time()

@socketio.on("cmd")
def on_cmd(msg):
    global active, last_input_ts
    act = msg.get("action")
    state = msg.get("state")  # 'down'/'up'/None
    now = time.time()

    if act == "stop":
        pressed_actions.clear()
        # すぐ止めずに wasd_hold_constant と同様：active=False にして IDLE_STOP 判定へ
        active = False
        last_input_ts = now
        return

    if state == "down":
        pressed_actions.add(act)
        set_target_for(act)  # 押された方向を目標に（同じ方向なら上書き）
    elif state == "up":
        if act in pressed_actions:
            pressed_actions.remove(act)
        # 入力は来たので時刻更新。activeはFalse（IDLE_STOP後に停止）
        active = False
        last_input_ts = now

# 制御ループ（DT周期）
def control_loop():
    global curL, curR, tgtL, tgtR, active, last_input_ts
    t_prev = time.time()
    while True:
        now = time.time()
        dt = now - t_prev
        if dt <= 0: dt = DT
        t_prev = now

        # 入力が一定時間ないと停止目標へ
        if not active and (now - last_input_ts) > IDLE_STOP:
            tgtL = 0.0; tgtR = 0.0

        # ステップ幅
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
        socketio.sleep(max(0.0, DT))

# テレメトリ
def telemetry_loop():
    while True:
        temp = read_cpu_temp_c()
        thr  = read_throttled()
        vcore= read_core_volts()

        if thr is None:
            throttle_text = "N/A"; uv_now = uv_hist = None; raw="N/A"
        else:
            uv_now  = thr["undervolt_now"]; uv_hist = thr["undervolt_hist"]
            flags = []
            if thr["undervolt_now"]: flags.append("Undervolt NOW")
            if thr["freqcap_now"]:   flags.append("FreqCap NOW")
            if thr["throttle_now"]:  flags.append("Throttling NOW")
            if thr["softtemp_now"]:  flags.append("SoftTemp NOW")
            if thr["undervolt_hist"]:flags.append("Undervolt (hist)")
            if thr["freqcap_hist"]:  flags.append("FreqCap (hist)")
            if thr["throttle_hist"]: flags.append("Throttling (hist)")
            if thr["softtemp_hist"]: flags.append("SoftTemp (hist)")
            throttle_text = ", ".join(flags) if flags else "OK"
            raw = thr["raw"]

        socketio.emit("telemetry", {
            "temp_c": round(temp,1) if temp is not None else None,
            "vcore": round(vcore,4) if vcore is not None else None,
            "undervolt_now": uv_now,
            "undervolt_hist": uv_hist,
            "throttle_text": throttle_text,
            "raw": raw,
        })
        socketio.sleep(1.0)

@socketio.on("connect")
def on_connect():
    socketio.start_background_task(control_loop)
    socketio.start_background_task(telemetry_loop)

if __name__ == "__main__":
    try:
        # http://<PiのIP>:5000/
        socketio.run(app, host="0.0.0.0", port=5000)
    finally:
        stop()
        for p in (pL1,pL2,pR1,pR2):
            try: p.stop()
            except: pass
        GPIO.cleanup([IN1_L, IN2_L, IN1_R, IN2_R])
