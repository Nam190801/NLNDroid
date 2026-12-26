"""Offline Macro recorder/player and Multi-Sync controller for NLNDroid.

Author: Nguyen Nam
Zero external network access. Communicates only with local Android Emulator
instances over loopback ADB (shell=False, strict argument escaping).
"""
import json
import math
import random
import re
import shlex
import subprocess
import sys
import threading
import time
from pathlib import Path

IS_WINDOWS = sys.platform == 'win32'
NO_WINDOW_FLAGS = subprocess.CREATE_NO_WINDOW if IS_WINDOWS else 0
ALLOWED_ACTIONS = ('tap', 'swipe', 'text', 'key', 'wait')


def _clamp_int(val, lo, hi, default=0):
    try:
        n = int(round(float(val)))
    except (TypeError, ValueError):
        return default
    return max(lo, min(hi, n))


def sanitize_step(step):
    if not isinstance(step, dict):
        return None
    action = str(step.get('action', '')).strip().lower()
    if action not in ALLOWED_ACTIONS:
        return None
    wait_ms = _clamp_int(step.get('wait_ms', 500), 0, 3600_000, 500)
    if action == 'tap':
        return {
            'action': 'tap',
            'x': _clamp_int(step.get('x', 0), 0, 10000, 0),
            'y': _clamp_int(step.get('y', 0), 0, 10000, 0),
            'wait_ms': wait_ms,
        }
    if action == 'swipe':
        return {
            'action': 'swipe',
            'x1': _clamp_int(step.get('x1', 0), 0, 10000, 0),
            'y1': _clamp_int(step.get('y1', 0), 0, 10000, 0),
            'x2': _clamp_int(step.get('x2', 0), 0, 10000, 0),
            'y2': _clamp_int(step.get('y2', 0), 0, 10000, 0),
            'duration_ms': _clamp_int(step.get('duration_ms', 300), 30, 10000, 300),
            'wait_ms': wait_ms,
        }
    if action == 'text':
        raw = str(step.get('text', ''))
        # Strip control characters that could break remote input parsing.
        cleaned = re.sub(r'[\x00-\x1f\x7f]', '', raw)[:200]
        return {
            'action': 'text',
            'text': cleaned,
            'wait_ms': wait_ms,
        }
    if action == 'key':
        return {
            'action': 'key',
            'keycode': _clamp_int(step.get('keycode', 4), 0, 1000, 4),
            'wait_ms': wait_ms,
        }
    return {
        'action': 'wait',
        'wait_ms': max(50, wait_ms),
    }


def sanitize_macro(data):
    if not isinstance(data, dict):
        return None
    name = str(data.get('name', '')).strip()[:60]
    if not name:
        return None
    steps_raw = data.get('steps', [])
    steps = []
    if isinstance(steps_raw, list):
        for item in steps_raw[:500]:
            clean = sanitize_step(item)
            if clean is not None:
                steps.append(clean)
    return {
        'name': name,
        'steps': steps,
    }


class MacroStore:
    def __init__(self, path):
        self.path = Path(path)
        self._lock = threading.RLock()
        self._macros = []
        self.load()

    def load(self):
        with self._lock:
            self._macros = []
            if not self.path.is_file():
                return
            try:
                raw = json.loads(self.path.read_text(encoding='utf-8'))
            except (OSError, ValueError):
                return
            if isinstance(raw, list):
                for item in raw:
                    clean = sanitize_macro(item)
                    if clean is not None:
                        self._macros.append(clean)

    def save(self):
        with self._lock:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            tmp = self.path.with_suffix('.tmp')
            tmp.write_text(json.dumps(self._macros, ensure_ascii=False, indent=2), encoding='utf-8')
            tmp.replace(self.path)

    def list_macros(self):
        with self._lock:
            return json.loads(json.dumps(self._macros))

    def get_macro(self, name):
        target = str(name).strip().casefold()
        with self._lock:
            for item in self._macros:
                if item['name'].casefold() == target:
                    return json.loads(json.dumps(item))
        return None

    def upsert_macro(self, data):
        clean = sanitize_macro(data)
        if clean is None:
            raise ValueError('Tên macro không hợp lệ.')
        with self._lock:
            key = clean['name'].casefold()
            for i, existing in enumerate(self._macros):
                if existing['name'].casefold() == key:
                    self._macros[i] = clean
                    self.save()
                    return json.loads(json.dumps(clean))
            self._macros.append(clean)
            self.save()
            return json.loads(json.dumps(clean))

    def delete_macro(self, name):
        target = str(name).strip().casefold()
        with self._lock:
            before = len(self._macros)
            self._macros = [m for m in self._macros if m['name'].casefold() != target]
            if len(self._macros) != before:
                self.save()
                return True
        return False


def _clean_adb_env(env):
    cleaned = dict(env or {})
    addr = str(cleaned.get('ANDROID_ADB_SERVER_ADDRESS', '')).strip().lower()
    if addr in ('127.0.0.1', 'localhost', '::1'):
        cleaned.pop('ANDROID_ADB_SERVER_ADDRESS', None)
    cleaned.setdefault('ADB_MDNS_AUTO_CONNECT', '0')
    return cleaned


def resolve_adb_serial(machine):
    """Return an online ADB serial for `machine`, auto-connecting 127.0.0.1:<port+1> if needed."""
    if not machine:
        return ''
    env = _clean_adb_env(getattr(machine, 'env', None))
    preferred = str(getattr(machine, 'serial', '') or '').strip()
    port = getattr(machine, 'port', None)
    tcp_serial = f'127.0.0.1:{int(port) + 1}' if port else ''
    try:
        res = subprocess.run(
            [str(machine.adb), 'devices'],
            env=env,
            stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
            encoding='utf-8',
            errors='replace',
            timeout=5,
            creationflags=NO_WINDOW_FLAGS,
        )
        online = set()
        for line in (res.stdout or '').splitlines():
            parts = line.strip().split()
            if len(parts) >= 2 and parts[1] == 'device':
                online.add(parts[0])
        if preferred and preferred in online:
            return preferred
        if tcp_serial and tcp_serial in online:
            return tcp_serial
        if tcp_serial:
            subprocess.run(
                [str(machine.adb), 'connect', tcp_serial],
                env=env,
                stdin=subprocess.DEVNULL,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                timeout=5,
                creationflags=NO_WINDOW_FLAGS,
            )
            return tcp_serial
    except Exception:
        pass
    return preferred or tcp_serial


class AdbShellSession:
    """Persistent `adb -s <serial> shell` pipe for ~10 ms `cmd input` latency."""

    def __init__(self, machine):
        self.machine = machine
        self._lock = threading.Lock()
        self._proc = None

    def _ensure_open(self):
        if self._proc is not None and self._proc.poll() is None:
            return True
        if not self.machine or not self.machine.running:
            return False
        serial = resolve_adb_serial(self.machine)
        if not serial:
            return False
        try:
            self._proc = subprocess.Popen(
                [str(self.machine.adb), '-s', serial, 'shell'],
                env=_clean_adb_env(self.machine.env),
                stdin=subprocess.PIPE,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                creationflags=NO_WINDOW_FLAGS,
            )
            return True
        except OSError:
            self._proc = None
            return False

    def send_cmd(self, command_line):
        with self._lock:
            if not self._ensure_open():
                return False
            try:
                self._proc.stdin.write((command_line + '\n').encode('utf-8'))
                self._proc.stdin.flush()
                return True
            except (OSError, BrokenPipeError, ValueError):
                self._close_unlocked()
                return False

    def _close_unlocked(self):
        proc = self._proc
        self._proc = None
        if proc is not None:
            try:
                if proc.poll() is None:
                    proc.terminate()
                    proc.wait(timeout=0.5)
            except Exception:
                try:
                    proc.kill()
                except Exception:
                    pass

    def close(self):
        with self._lock:
            self._close_unlocked()


def format_cmd_input_text(text):
    cleaned = re.sub(r'[\x00-\x1f\x7f]', '', str(text))[:200]
    if not cleaned:
        return ''
    encoded = cleaned.replace('%', '%25').replace(' ', '%s')
    return shlex.quote(encoded)


def _run_adb_input(adb_path, env, serial, shell_args, timeout=6):
    cmd = [str(adb_path), '-s', str(serial), 'shell', *shell_args]
    result = subprocess.run(
        cmd,
        env=_clean_adb_env(env),
        stdin=subprocess.DEVNULL,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        encoding='utf-8',
        errors='replace',
        timeout=timeout,
        creationflags=NO_WINDOW_FLAGS,
    )
    return result.returncode, (result.stdout or '').strip()


def send_tap(machine, x, y, timeout=6):
    serial = resolve_adb_serial(machine)
    if not serial:
        return False
    code, _ = _run_adb_input(machine.adb, machine.env, serial, ['input', 'tap', str(int(x)), str(int(y))], timeout)
    return code == 0


def send_swipe(machine, x1, y1, x2, y2, duration_ms=300, timeout=8):
    serial = resolve_adb_serial(machine)
    if not serial:
        return False
    dur = _clamp_int(duration_ms, 30, 10000, 300)
    code, _ = _run_adb_input(
        machine.adb, machine.env, serial,
        ['input', 'swipe', str(int(x1)), str(int(y1)), str(int(x2)), str(int(y2)), str(dur)],
        max(timeout, dur / 1000.0 + 4.0),
    )
    return code == 0


def send_key(machine, keycode, timeout=6):
    serial = resolve_adb_serial(machine)
    if not serial:
        return False
    code, _ = _run_adb_input(
        machine.adb, machine.env, serial,
        ['input', 'keyevent', str(_clamp_int(keycode, 0, 1000, 4))],
        timeout,
    )
    return code == 0


def send_text(machine, text, timeout=8):
    serial = resolve_adb_serial(machine)
    if not serial:
        return False
    cleaned = re.sub(r'[\x00-\x1f\x7f]', '', str(text))[:200]
    if not cleaned:
        return True
    # Android `input text` treats %s as space; shell-quote strictly so metacharacters cannot execute.
    encoded = cleaned.replace('%', '%25').replace(' ', '%s')
    quoted = shlex.quote(encoded)
    code, _ = _run_adb_input(
        machine.adb, machine.env, serial,
        ['input', 'text', quoted],
        timeout,
    )
    return code == 0


def get_screen_size(machine, fallback_w=480, fallback_h=854):
    """Query live Android display size via `wm size` (uses Override size if set)."""
    if not machine:
        return int(fallback_w), int(fallback_h)
    serial = resolve_adb_serial(machine)
    if not serial:
        return int(fallback_w), int(fallback_h)
    try:
        code, out = _run_adb_input(machine.adb, machine.env, serial, ['wm', 'size'], timeout=4)
        if code == 0 and out:
            override = re.search(r'Override size:\s*(\d+)x(\d+)', out)
            if override:
                return int(override.group(1)), int(override.group(2))
            physical = re.search(r'Physical size:\s*(\d+)x(\d+)', out)
            if physical:
                return int(physical.group(1)), int(physical.group(2))
    except Exception:
        pass
    return int(fallback_w), int(fallback_h)


def parse_touch_devices(getevent_p_output):
    """Return all touchscreen devices as {path: (max_x, max_y, name, priority)} from `getevent -p`."""
    devices = {}
    cur_dev = None
    cur_name = ''
    cur_axes = {}
    has_touch = False

    def flush():
        nonlocal cur_dev, cur_name, cur_axes, has_touch
        if not cur_dev:
            return
        max_x = cur_axes.get('0035') or cur_axes.get('0000')
        max_y = cur_axes.get('0036') or cur_axes.get('0001')
        if has_touch and max_x and max_y and max_x > 0 and max_y > 0:
            # Prefer primary touchscreen (virtio_input_multi_touch_1 / lowest event number)
            low_name = cur_name.lower()
            is_primary = 1 if (low_name.endswith('_1') or 'touchscreen' in low_name) else 0
            ev_num_m = re.search(r'event(\d+)$', cur_dev)
            ev_num = int(ev_num_m.group(1)) if ev_num_m else 999
            has_mt = 1 if '0035' in cur_axes else 0
            priority = (has_mt, is_primary, -ev_num)
            devices[cur_dev] = (int(max_x), int(max_y), cur_name, priority)
        cur_dev = None
        cur_name = ''
        cur_axes = {}
        has_touch = False

    for raw_line in (getevent_p_output or '').splitlines():
        line = raw_line.strip()
        m_dev = re.match(r'add device\s+\d+:\s*(/dev/input/\S+)', line)
        if m_dev:
            flush()
            cur_dev = m_dev.group(1)
            continue
        if cur_dev is None:
            continue
        m_name = re.match(r'name:\s*"([^"]*)"', line)
        if m_name:
            cur_name = m_name.group(1)
            continue
        if re.search(r'\b(0035|0036|ABS_MT_POSITION_X|ABS_MT_POSITION_Y)\b', line):
            has_touch = True
        if 'BTN_TOUCH' in line or '014a' in line.lower() or 'INPUT_PROP_DIRECT' in line:
            has_touch = True
        m_axis = re.search(r'\b(0035|0036|0000|0001)\s*:.*?\bmax\s+(\d+)', line)
        if m_axis:
            code, max_val = m_axis.group(1), int(m_axis.group(2))
            if max_val > 0:
                cur_axes[code] = max_val

    flush()
    return devices


def parse_touch_device(getevent_p_output):
    """Find the best primary touchscreen device path and (max_x, max_y) from `getevent -p` output."""
    devices = parse_touch_devices(getevent_p_output)
    if not devices:
        return None
    best_path, (max_x, max_y, _name, _prio) = max(devices.items(), key=lambda kv: kv[1][3])
    return best_path, max_x, max_y


class TouchStreamReader:
    """Streams normalized tap/swipe gestures from a running VM using `adb shell getevent -lt`."""

    def __init__(self, machine, on_gesture=None, on_error=None, on_motion=None):
        self.machine = machine
        self.on_gesture = on_gesture
        self.on_error = on_error
        self.on_motion = on_motion
        self._stop = threading.Event()
        self._proc = None
        self._thread = None

    @property
    def running(self):
        return self._thread is not None and self._thread.is_alive() and not self._stop.is_set()

    def start(self):
        if self.running:
            return
        self._stop.clear()
        self._thread = threading.Thread(target=self._run, daemon=True)
        self._thread.start()

    def stop(self):
        self._stop.set()
        proc = self._proc
        self._proc = None
        if proc is not None and proc.poll() is None:
            try:
                proc.terminate()
                proc.wait(timeout=1.5)
            except Exception:
                try:
                    proc.kill()
                except Exception:
                    pass

    def _run(self):
        try:
            serial = resolve_adb_serial(self.machine)
            if not serial:
                raise RuntimeError('Chưa kết nối được ADB tới máy ảo.')
            code, out = _run_adb_input(self.machine.adb, self.machine.env, serial, ['getevent', '-p'], timeout=6)
            if code != 0:
                raise RuntimeError('Không đọc được thiết bị cảm ứng của máy ảo (ADB chưa sẵn sàng).')
            touch_devs = parse_touch_devices(out)
            if not touch_devs:
                raise RuntimeError('Không tìm thấy màn hình cảm ứng ảo trong máy Android này.')

            # Listen on ALL input devices so multi-touch / multi-display emulators
            # (which expose event2..event12) always capture the active touchscreen.
            cmd = [str(self.machine.adb), '-s', serial, 'shell', 'getevent', '-lt']
            self._proc = subprocess.Popen(
                cmd,
                env=_clean_adb_env(self.machine.env),
                stdin=subprocess.DEVNULL,
                stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT,
                encoding='utf-8',
                errors='replace',
                bufsize=1,
                creationflags=NO_WINDOW_FLAGS,
            )
            states = {}
            ev_re = re.compile(r'\[\s*([0-9.]+)\]\s+(/dev/input/\S+?):\s+\S+\s+(\S+)\s+(\S+)')

            for line in iter(self._proc.stdout.readline, ''):
                if self._stop.is_set():
                    break
                m = ev_re.search(line)
                if not m:
                    continue
                dev_path = m.group(2)
                if dev_path not in touch_devs:
                    continue
                max_x, max_y, _name, _prio = touch_devs[dev_path]
                st = states.get(dev_path)
                if st is None:
                    st = {'cur_x': None, 'cur_y': None, 'down': False, 'down_sent': False,
                          'start_x': None, 'start_y': None, 'start_ts': 0.0,
                          'last_x': None, 'last_y': None, 'last_move_ts': 0.0,
                          'last_move_nx': -1.0, 'last_move_ny': -1.0}
                    states[dev_path] = st

                ts = float(m.group(1))
                code_name = m.group(3)
                val_str = m.group(4)

                if code_name in ('ABS_MT_POSITION_X', 'ABS_X'):
                    try:
                        val = int(val_str, 16)
                    except ValueError:
                        continue
                    st['cur_x'] = val
                    st['last_x'] = val
                    if st['down'] and st['start_x'] is None:
                        st['start_x'] = val
                    elif not st['down']:
                        st['start_x'] = val
                elif code_name in ('ABS_MT_POSITION_Y', 'ABS_Y'):
                    try:
                        val = int(val_str, 16)
                    except ValueError:
                        continue
                    st['cur_y'] = val
                    st['last_y'] = val
                    if st['down'] and st['start_y'] is None:
                        st['start_y'] = val
                    elif not st['down']:
                        st['start_y'] = val
                elif code_name == 'ABS_MT_TRACKING_ID':
                    if val_str.lower() in ('ffffffff', '-1'):
                        if st['down']:
                            ex = st['last_x'] if st['last_x'] is not None else st['start_x']
                            ey = st['last_y'] if st['last_y'] is not None else st['start_y']
                            if self.on_motion and st['down_sent'] and ex is not None and ey is not None:
                                self._emit_motion('UP', ex, ey, max_x, max_y)
                            if self.on_gesture and st['start_x'] is not None and st['start_y'] is not None:
                                self._emit(st['start_x'], st['start_y'], ex, ey, max_x, max_y, ts - st['start_ts'])
                        st['down'] = False
                        st['down_sent'] = False
                        st['start_x'] = None
                        st['start_y'] = None
                    else:
                        st['down'] = True
                        st['down_sent'] = False
                        st['start_ts'] = ts
                        st['start_x'] = None
                        st['start_y'] = None
                        st['last_x'] = st['cur_x']
                        st['last_y'] = st['cur_y']
                elif code_name == 'BTN_TOUCH':
                    if val_str.upper() == 'DOWN':
                        if not st['down']:
                            st['down'] = True
                            st['down_sent'] = False
                            st['start_ts'] = ts
                            st['start_x'] = st['cur_x']
                            st['start_y'] = st['cur_y']
                            st['last_x'] = st['cur_x']
                            st['last_y'] = st['cur_y']
                    elif val_str.upper() == 'UP':
                        if st['down']:
                            ex = st['last_x'] if st['last_x'] is not None else st['start_x']
                            ey = st['last_y'] if st['last_y'] is not None else st['start_y']
                            if self.on_motion and st['down_sent'] and ex is not None and ey is not None:
                                self._emit_motion('UP', ex, ey, max_x, max_y)
                            if self.on_gesture and st['start_x'] is not None and st['start_y'] is not None:
                                self._emit(st['start_x'], st['start_y'], ex, ey, max_x, max_y, ts - st['start_ts'])
                        st['down'] = False
                        st['down_sent'] = False
                        st['start_x'] = None
                        st['start_y'] = None
                elif code_name == 'SYN_REPORT' and st['down']:
                    if st['start_x'] is None and st['cur_x'] is not None:
                        st['start_x'] = st['cur_x']
                    if st['start_y'] is None and st['cur_y'] is not None:
                        st['start_y'] = st['cur_y']
                    cx = st['last_x'] if st['last_x'] is not None else st['cur_x']
                    cy = st['last_y'] if st['last_y'] is not None else st['cur_y']
                    if self.on_motion and cx is not None and cy is not None:
                        nx = max(0.0, min(1.0, cx / float(max_x)))
                        ny = max(0.0, min(1.0, cy / float(max_y)))
                        if not st['down_sent']:
                            st['down_sent'] = True
                            st['last_move_ts'] = ts
                            st['last_move_nx'] = nx
                            st['last_move_ny'] = ny
                            self.on_motion({'phase': 'DOWN', 'nx': nx, 'ny': ny})
                        else:
                            # Throttle MOVE events (~60 Hz / meaningful movement) to keep sync crisp.
                            dist = math.hypot(nx - st['last_move_nx'], ny - st['last_move_ny'])
                            if (ts - st['last_move_ts']) >= 0.016 and dist >= 0.006:
                                st['last_move_ts'] = ts
                                st['last_move_nx'] = nx
                                st['last_move_ny'] = ny
                                self.on_motion({'phase': 'MOVE', 'nx': nx, 'ny': ny})
        except Exception as error:
            if not self._stop.is_set() and self.on_error:
                self.on_error(str(error))
        finally:
            self.stop()

    def _emit_motion(self, phase, x, y, max_x, max_y):
        nx = max(0.0, min(1.0, x / float(max_x)))
        ny = max(0.0, min(1.0, y / float(max_y)))
        self.on_motion({'phase': phase, 'nx': nx, 'ny': ny})

    def _emit(self, x1, y1, x2, y2, max_x, max_y, dur_sec):
        nx1 = max(0.0, min(1.0, x1 / float(max_x)))
        ny1 = max(0.0, min(1.0, y1 / float(max_y)))
        nx2 = max(0.0, min(1.0, x2 / float(max_x)))
        ny2 = max(0.0, min(1.0, y2 / float(max_y)))
        dist = math.hypot(nx2 - nx1, ny2 - ny1)
        dur_ms = _clamp_int(max(dur_sec, 0.0) * 1000.0, 50, 8000, 120)
        if dist < 0.025 and dur_ms < 450:
            self.on_gesture({'action': 'tap', 'nx': nx2, 'ny': ny2})
        else:
            self.on_gesture({'action': 'swipe', 'nx1': nx1, 'ny1': ny1, 'nx2': nx2, 'ny2': ny2, 'duration_ms': dur_ms})


class MacroRecorder:
    def __init__(self):
        self._lock = threading.RLock()
        self._reader = None
        self._machine_index = None
        self._resolution = (480, 854)
        self._steps = []
        self._last_ts = None
        self._error = ''

    def start(self, machine, width, height):
        self.stop()
        with self._lock:
            self._machine_index = machine.index
            self._resolution = (int(width), int(height))
            self._steps = []
            self._last_ts = time.monotonic()
            self._error = ''
            self._reader = TouchStreamReader(machine, self._on_gesture, self._on_error)
            self._reader.start()

    def stop(self):
        with self._lock:
            reader = self._reader
            self._reader = None
            steps = list(self._steps)
        if reader is not None:
            reader.stop()
        return steps

    def _on_gesture(self, g):
        now = time.monotonic()
        with self._lock:
            w, h = self._resolution
            wait_ms = 500
            if self._last_ts is not None:
                wait_ms = _clamp_int((now - self._last_ts) * 1000.0, 100, 30000, 500)
            self._last_ts = now
            # Put wait onto the previous step so delays sit between actions.
            if self._steps:
                self._steps[-1]['wait_ms'] = wait_ms
            if g['action'] == 'tap':
                self._steps.append({
                    'action': 'tap',
                    'x': int(round(g['nx'] * w)),
                    'y': int(round(g['ny'] * h)),
                    'wait_ms': 600,
                })
            else:
                self._steps.append({
                    'action': 'swipe',
                    'x1': int(round(g['nx1'] * w)),
                    'y1': int(round(g['ny1'] * h)),
                    'x2': int(round(g['nx2'] * w)),
                    'y2': int(round(g['ny2'] * h)),
                    'duration_ms': g['duration_ms'],
                    'wait_ms': 600,
                })

    def _on_error(self, message):
        with self._lock:
            self._error = message

    def status(self):
        with self._lock:
            active = self._reader is not None and self._reader.running
            return {
                'active': active,
                'machine_index': self._machine_index if active else None,
                'step_count': len(self._steps),
                'steps': list(self._steps),
                'error': self._error,
            }


class MacroRunner:
    def __init__(self):
        self._lock = threading.RLock()
        self._jobs = {}  # machine_index -> dict(stop, thread, state)

    def start(self, machine, macro, loops=0, delay_jitter_ms=0, coord_jitter_px=0):
        self.stop(machine.index)
        steps = list(macro.get('steps') or [])
        if not steps:
            raise ValueError('Macro chưa có bước thao tác nào.')
        stop_ev = threading.Event()
        state = {
            'macro_name': macro['name'],
            'loops_target': _clamp_int(loops, 0, 1_000_000, 0),
            'loop_done': 0,
            'step_idx': 0,
            'total_steps': len(steps),
            'running': True,
            'error': '',
        }

        def worker():
            target = state['loops_target']
            d_jit = _clamp_int(delay_jitter_ms, 0, 10000, 0)
            c_jit = _clamp_int(coord_jitter_px, 0, 50, 0)
            session = AdbShellSession(machine)
            try:
                while not stop_ev.is_set():
                    if not machine.running:
                        state['error'] = 'Máy ảo đã dừng.'
                        break
                    for idx, step in enumerate(steps):
                        if stop_ev.is_set() or not machine.running:
                            break
                        state['step_idx'] = idx + 1
                        act = step['action']
                        if act == 'tap':
                            dx = random.randint(-c_jit, c_jit) if c_jit else 0
                            dy = random.randint(-c_jit, c_jit) if c_jit else 0
                            tx, ty = max(0, int(step['x']) + dx), max(0, int(step['y']) + dy)
                            if not session.send_cmd(f'cmd input tap {tx} {ty}'):
                                send_tap(machine, tx, ty)
                        elif act == 'swipe':
                            dx = random.randint(-c_jit, c_jit) if c_jit else 0
                            dy = random.randint(-c_jit, c_jit) if c_jit else 0
                            sx1, sy1 = max(0, int(step['x1']) + dx), max(0, int(step['y1']) + dy)
                            sx2, sy2 = max(0, int(step['x2']) + dx), max(0, int(step['y2']) + dy)
                            dur = _clamp_int(step.get('duration_ms', 300), 30, 10000, 300)
                            if not session.send_cmd(f'cmd input swipe {sx1} {sy1} {sx2} {sy2} {dur}'):
                                send_swipe(machine, sx1, sy1, sx2, sy2, dur)
                        elif act == 'text':
                            quoted = format_cmd_input_text(step.get('text', ''))
                            if quoted and not session.send_cmd(f'cmd input text {quoted}'):
                                send_text(machine, step.get('text', ''))
                        elif act == 'key':
                            kc = _clamp_int(step.get('keycode', 4), 0, 1000, 4)
                            if not session.send_cmd(f'cmd input keyevent {kc}'):
                                send_key(machine, kc)
                        wait_ms = max(0, int(step.get('wait_ms', 0)))
                        if d_jit:
                            wait_ms = max(20, wait_ms + random.randint(-d_jit, d_jit))
                        if wait_ms > 0 and stop_ev.wait(wait_ms / 1000.0):
                            break
                    if stop_ev.is_set():
                        break
                    state['loop_done'] += 1
                    if target > 0 and state['loop_done'] >= target:
                        break
            except Exception as error:
                state['error'] = str(error)
            finally:
                session.close()
                state['running'] = False

        thread = threading.Thread(target=worker, daemon=True)
        with self._lock:
            self._jobs[machine.index] = {'stop': stop_ev, 'thread': thread, 'state': state}
        thread.start()

    def stop(self, machine_index):
        with self._lock:
            job = self._jobs.pop(int(machine_index), None)
        if job is not None:
            job['stop'].set()

    def stop_all(self):
        with self._lock:
            jobs = list(self._jobs.values())
            self._jobs.clear()
        for job in jobs:
            job['stop'].set()

    def status_map(self):
        with self._lock:
            out = {}
            dead = []
            for idx, job in self._jobs.items():
                st = dict(job['state'])
                out[str(idx)] = st
                if not st['running'] and not job['thread'].is_alive():
                    dead.append(idx)
            for idx in dead:
                # Keep finished jobs visible only briefly by caller or clean if needed.
                pass
            return out


class MultiSyncController:
    def __init__(self):
        self._lock = threading.RLock()
        self._reader = None
        self._master = None
        self._master_session = None
        self._slaves = []  # list of (machine, width, height, session)
        self._delay_jitter_ms = 0
        self._coord_jitter_px = 0
        self._events_synced = 0
        self._last_event = ''
        self._error = ''

    def start(self, master, slaves_with_res, delay_jitter_ms=0, coord_jitter_px=0):
        self.stop()
        if not master or not master.running:
            raise ValueError('Máy chính (Master) chưa chạy.')
        valid = []
        for (m, w, h) in slaves_with_res:
            if m and m.running and m.index != master.index:
                valid.append((m, int(w), int(h), AdbShellSession(m)))
        if not valid:
            raise ValueError('Hãy chọn ít nhất 1 máy phụ đang chạy để đồng bộ.')
        d_jit = _clamp_int(delay_jitter_ms, 0, 5000, 0)
        c_jit = _clamp_int(coord_jitter_px, 0, 40, 0)
        with self._lock:
            self._master = master
            self._master_session = AdbShellSession(master)
            self._slaves = valid
            self._delay_jitter_ms = d_jit
            self._coord_jitter_px = c_jit
            self._events_synced = 0
            mode_lbl = 'trực tiếp ~10ms' if d_jit == 0 else f'trễ ngẫu nhiên 0–{d_jit}ms'
            self._last_event = f'Đang đồng bộ tới {len(valid)} tab ({mode_lbl})'
            self._error = ''
            # When delay_jitter == 0, stream DOWN/MOVE/UP live for instant response!
            if d_jit == 0:
                self._reader = TouchStreamReader(master, on_gesture=None, on_error=self._on_error, on_motion=self._on_motion)
            else:
                self._reader = TouchStreamReader(master, on_gesture=self._on_gesture, on_error=self._on_error, on_motion=None)
            self._reader.start()

    def stop(self):
        with self._lock:
            reader = self._reader
            slaves = self._slaves
            master_sess = self._master_session
            self._reader = None
            self._master = None
            self._master_session = None
            self._slaves = []
        if reader is not None:
            reader.stop()
        if master_sess is not None:
            master_sess.close()
        for _m, _w, _h, sess in slaves:
            sess.close()

    def _on_motion(self, ev):
        with self._lock:
            slaves = list(self._slaves)
            c_jit = self._coord_jitter_px
            if ev['phase'] == 'DOWN':
                self._events_synced += 1
                self._last_event = f"Live ({int(ev['nx']*100)}%, {int(ev['ny']*100)}%)"
        phase = ev['phase']
        nx, ny = ev['nx'], ev['ny']
        for machine, w, h, sess in slaves:
            if not machine.running:
                continue
            dx = random.randint(-c_jit, c_jit) if (c_jit and phase == 'DOWN') else 0
            dy = random.randint(-c_jit, c_jit) if (c_jit and phase == 'DOWN') else 0
            x = max(0, min(w - 1, int(round(nx * w)) + dx))
            y = max(0, min(h - 1, int(round(ny * h)) + dy))
            sess.send_cmd(f'cmd input motionevent {phase} {x} {y}')

    def _on_gesture(self, g):
        with self._lock:
            slaves = list(self._slaves)
            d_jit = self._delay_jitter_ms
            c_jit = self._coord_jitter_px
            self._events_synced += 1
            if g['action'] == 'tap':
                self._last_event = f"Tap ({int(g['nx']*100)}%, {int(g['ny']*100)}%)"
            else:
                self._last_event = f"Swipe ({g['duration_ms']} ms)"

        for machine, w, h, sess in slaves:
            if not machine.running:
                continue

            def dispatch(m=machine, mw=w, mh=h, s=sess, gesture=g):
                if d_jit > 0:
                    time.sleep(random.randint(0, d_jit) / 1000.0)
                dx = random.randint(-c_jit, c_jit) if c_jit else 0
                dy = random.randint(-c_jit, c_jit) if c_jit else 0
                if gesture['action'] == 'tap':
                    x = max(0, int(round(gesture['nx'] * mw)) + dx)
                    y = max(0, int(round(gesture['ny'] * mh)) + dy)
                    if not s.send_cmd(f'cmd input tap {x} {y}'):
                        send_tap(m, x, y)
                else:
                    x1 = max(0, int(round(gesture['nx1'] * mw)) + dx)
                    y1 = max(0, int(round(gesture['ny1'] * mh)) + dy)
                    x2 = max(0, int(round(gesture['nx2'] * mw)) + dx)
                    y2 = max(0, int(round(gesture['ny2'] * mh)) + dy)
                    dur = _clamp_int(gesture['duration_ms'], 30, 10000, 300)
                    if not s.send_cmd(f'cmd input swipe {x1} {y1} {x2} {y2} {dur}'):
                        send_swipe(m, x1, y1, x2, y2, dur)

            threading.Thread(target=dispatch, daemon=True).start()

    def _on_error(self, message):
        with self._lock:
            self._error = message

    def send_key_all(self, keycode):
        kc = _clamp_int(keycode, 0, 1000, 4)
        with self._lock:
            pairs = []
            if self._master and self._master_session:
                pairs.append((self._master, self._master_session))
            pairs.extend((m, sess) for (m, _w, _h, sess) in self._slaves)
        for m, sess in pairs:
            if m and m.running:
                if not sess.send_cmd(f'cmd input keyevent {kc}'):
                    threading.Thread(target=send_key, args=(m, kc), daemon=True).start()

    def send_text_all(self, text):
        quoted = format_cmd_input_text(text)
        if not quoted:
            return
        with self._lock:
            pairs = []
            if self._master and self._master_session:
                pairs.append((self._master, self._master_session))
            pairs.extend((m, sess) for (m, _w, _h, sess) in self._slaves)
        for m, sess in pairs:
            if m and m.running:
                if not sess.send_cmd(f'cmd input text {quoted}'):
                    threading.Thread(target=send_text, args=(m, text), daemon=True).start()

    def status(self):
        with self._lock:
            active = self._reader is not None and self._reader.running
            return {
                'active': active,
                'master_index': self._master.index if (active and self._master) else None,
                'slave_indices': [m.index for (m, _w, _h, _s) in self._slaves] if active else [],
                'events_synced': self._events_synced,
                'last_event': self._last_event,
                'error': self._error,
            }
