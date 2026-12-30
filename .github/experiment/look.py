import json, re, socket, subprocess, sys, time
APP = "com.pizzatechnologies.boma"
early = sys.argv[1] == "early"
def adb(*w): return subprocess.run(["adb", *w], capture_output=True, timeout=90).stdout.decode(errors="replace")
adb("forward", "tcp:8799", "localabstract:boma-reader")
reader = subprocess.Popen(["adb", "shell", "am", "instrument", "-w", f"{APP}.reader/.Reader"])
def ask(what):
    for _ in range(20):
        if reader.poll() is not None: raise SystemExit("RESULT the reader stopped")
        try:
            with socket.create_connection(("127.0.0.1", 8799), 30) as s:
                s.sendall(what); heard = b"".join(iter(lambda: s.recv(65536), b""))
            if heard: return heard.decode()
        except OSError: pass
        time.sleep(1)
    raise SystemExit("RESULT the reader does not answer")
def look(): return json.loads(ask(b"l"))
def pick(nodes, words, kind=""): return next((n for n in nodes if words in n["text"] and kind in n["class"]), None)
def tap(n):
    a, b, c, d = map(int, re.findall(r"\d+", n["bounds"])); adb("shell", "input", "tap", str((a + c) // 2), str((b + d) // 2))
def begin():
    adb("shell", "input", "keyevent", "KEYCODE_HOME"); time.sleep(1)
    adb("shell", "pm", "clear", APP); adb("shell", "am", "start", "-W", "-n", f"{APP}/.MainActivity"); time.sleep(4)
WHOLE = {"practice house": ("Unlock the front door", "Connect your home"), "first screen": ("have Boma at home yet", "Try the practice house")}
def judge(page, turn):
    if not early: time.sleep(5)
    since = time.time(); nodes = []
    while time.time() < since + 15:
        nodes = look()
        if all(pick(nodes, w) for w in WHOLE[page]) and pick(nodes, "", "EditText"): print(f"RESULT {page} {turn}: complete", flush=True); return nodes
        if pick(nodes, "Wait"): tap(pick(nodes, "Wait"))
        time.sleep(.2)
    print(f"RESULT {page} {turn}: INCOMPLETE, {len(nodes)} parts; {ask(b'b')}", flush=True)
    after = look(); print(f"RESULT     afterwards {len(after)} parts, whole: {all(pick(after, w) for w in WHOLE[page]) and bool(pick(after, '', 'EditText'))}", flush=True)
nodes = None; end = time.time() + 480
for turn in range(1, 41):
    if time.time() > end: break
    if not nodes: begin(); nodes = judge("first screen", f"{turn} (fresh)")
    if not nodes: continue
    tap(pick(nodes, "Try the practice house", "Button")); nodes = judge("practice house", turn)
    if not nodes: continue
    tap(pick(nodes, "Connect your home")); nodes = judge("first screen", turn)
reader.kill()
