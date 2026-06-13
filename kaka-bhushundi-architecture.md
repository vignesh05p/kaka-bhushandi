# Kaka-bhushundi — v0.9 Architecture for Development (Draft/Reference)

**Version:** 0.9 (Development Reference - Draft)
**Target:** Linux / Xubuntu (X11), personal use only
**Tracking window:** 08:00 AM → next day 08:00 AM

---

## 1. File Format Policy

This is the canonical rule. No exceptions.

| Data type | Format |
|---|---|
| Raw event stream (append-only) | `.jsonl` — one JSON object per line |
| Structured derived summaries | `.json` |
| Human-readable daily report | `.txt` |

Storing structured JSON inside `.txt` files is avoidable confusion and is prohibited in this project.

---

## 2. Project Directory Layout

```
Kaka-bhushundi/
│
├── app/
│   ├── collectors/
│   │   ├── window_tracker.py       # X11/EWMH active window listener
│   │   ├── idle_tracker.py         # xprintidle / XScreenSaver idle poller
│   │   ├── file_watcher.py         # watchdog inotify observer
│   │   ├── input_counter.py        # pynput keycount + click count (no keylogging)
│   │   ├── process_monitor.py      # psutil process snapshot loop
│   │   └── network_monitor.py      # optional v1; low priority; ss/proc/net snapshot loop
│   │
│   ├── intake/
│   │   └── server.py               # Unix socket server
│   │
│   ├── aggregator/
│   │   ├── aggregator.py           # main aggregation loop
│   │   ├── session_builder.py      # builds app/window sessions from events
│   │   ├── idle_adjuster.py        # subtracts idle from active durations
│   │   └── writer.py               # writes all daily output files using atomic writes
│   │
│   ├── day_manager.py              # manages 8AM→8AM day boundary + folder creation
│   ├── privacy.py                  # exclusion lists, private mode flag
│   ├── main.py                     # single app supervisor starting all components
│   └── config/
│       └── config.yaml             # all user settings
│
├── browser_extension/
│   ├── manifest.json               # WebExtension manifest (Firefox + Chrome)
│   ├── background.js               # tab tracking logic with client-side URL redaction
│   └── native_host/
│       ├── kb_native_host.py       # native messaging host (Python)
│       └── kb_native_host.json     # native messaging manifest
│
├── data/                           # (Git-ignored) daily folders
│   └── 2026-06-12_0800_to_2026-06-13_0800/
│       ├── raw_events.jsonl
│       ├── activity_segments.json
│       ├── browser_activity.json
│       ├── file_activity.json
│       ├── process_history.json
│       ├── input_summary.json
│       ├── network_activity.json
│       └── daily_summary.txt
│
├── logs/                           # (Git-ignored) rotating application logs
│   ├── kaka-bhushundi.log
│   ├── kaka-bhushundi.log.1
│   └── ...
│
├── run/                            # (Git-ignored) temporary runtime files
│   └── intake.sock                 # Unix domain socket file
│
├── config.yaml
├── .gitignore                      # prevents committing sensitive data
└── README.md
```

Day folders are named `YYYY-MM-DD_0800_to_YYYY-MM-DD_0800`. The second date is always D+1.

### Git Ignore Rules (`.gitignore`)
The project stores highly sensitive behavioral data locally. The following paths must be ignored to prevent accidental leaks or commits:
```gitignore
data/
logs/
run/
*.spool.jsonl
*.tmp
__pycache__/
.env
```

---

## 3. Architecture Overview

### Summary Architecture Statement
Kaka-bhushundi is a local-first personal Linux/Xubuntu activity recorder.
Collectors observe desktop, browser, file, input, process, idle, and optional network activity.
Collectors send normalized JSON events to a local Unix-socket intake server.
The intake server validates, privacy-filters, and appends events to the current 8 AM → 8 AM raw_events.jsonl file.
The aggregator replays and consumes raw events to build sessions, subtract idle time, deduplicate noisy events, and generate daily JSON summaries plus a human-readable TXT report.
All data stays inside the project root data/ folder.

```
Collectors (incl. browser extension native host)
    │
    │  raw events (JSON over Unix socket)
    ▼
Intake Server
    │
    │  validated + timestamped events (via in-memory queue)
    ▼
Aggregator
    ├── Validates schema
    ├── Normalizes timestamps (ISO 8601 with TZ offset)
    ├── Deduplicates
    ├── Builds sessions (app, window, browser)
    ├── Calculates durations
    ├── Subtracts idle periods
    └── Writes daily output files
            │
            ▼
    data/YYYY-MM-DD_0800_.../
        raw_events.jsonl          ← written continuously by Intake Server
        activity_segments.json    ← written at day end by Aggregator
        browser_activity.json     ← written at day end by Aggregator
        file_activity.json        ← written at day end by Aggregator
        process_history.json      ← written at day end by Aggregator
        input_summary.json        ← written at day end by Aggregator
        network_activity.json     ← written at day end by Aggregator
        daily_summary.txt         ← written at day end by Aggregator
```

### Write Authority and Roles
* Collectors never write data files directly.
* The intake server is the only writer of `raw_events.jsonl`.
* The aggregator is the only writer of derived daily files.

---

## 4. Event Schema

To maintain strict boundaries, the schema is divided into the format emitted by collectors and the final format persisted in `raw_events.jsonl` by the intake server.

### 4.1 Collector Event Schema (Emitted by Collectors)
Collectors must **never** create or populate the `received_at` field. They generate a unique `collector_instance_id` (a UUID v4 created once at collector process startup) and emit events in the following structure:

```json
{
  "event_id": "550e8400-e29b-41d4-a716-446655440000",
  "collector_instance_id": "9b1deb4d-3b7d-4bad-9bdd-2b0d7b3dcb6d",
  "source_seq": 1024,
  "timestamp": "2026-06-12T09:15:22+05:30",
  "source": "window_tracker",
  "event_type": "active_window_changed",
  "schema_version": 1,
  "payload": {}
}
```

* **`event_id`**: A unique UUID string generated for the specific event.
* **`collector_instance_id`**: A UUID generated at collector startup. Essential for disambiguating restarts where `source_seq` resets.
* **`source_seq`**: A monotonically increasing integer counter per collector instance to detect dropped events.
* **`timestamp`**: ISO 8601 string with local timezone offset (when event happened according to the collector).
* **`source`**: Name of the emitting collector.
* **`event_type`**: Name of the specific event type.
* **`schema_version`**: Integer representation of the schema version (e.g., `1`).
* **`payload`**: Object containing event-specific data.

Collector Identity is uniquely represented by the tuple: `source + collector_instance_id + source_seq`.

### 4.2 Persisted Raw Event Schema (Written by Intake Server)
Upon receipt, the intake server validates the event and appends a server-side `received_at` timestamp before writing to `raw_events.jsonl`:

```json
{
  "event_id": "550e8400-e29b-41d4-a716-446655440000",
  "collector_instance_id": "9b1deb4d-3b7d-4bad-9bdd-2b0d7b3dcb6d",
  "source_seq": 1024,
  "timestamp": "2026-06-12T09:15:22+05:30",
  "received_at": "2026-06-12T09:15:23+05:30",
  "source": "window_tracker",
  "event_type": "active_window_changed",
  "schema_version": 1,
  "payload": {}
}
```

* **`received_at`**: ISO 8601 string with local timezone offset (added by the intake server when the event is received). Used for drift detection and tie-breaking.

**Timestamp rules:** Always ISO 8601 with local timezone offset (e.g., `+05:30`). Never UTC-only, never naive local time.

**Aggregator Ordering Rule:**
To handle events from different collectors arriving slightly out of order, the aggregator sorts events by:
1. `timestamp` (primary sort key)
2. `received_at` (first tie breaker)
3. `source_seq` (second tie breaker)

**Sources:**

| `source` | Emitted by |
|---|---|
| `window_tracker` | X11 EWMH listener |
| `idle_tracker` | xprintidle poller |
| `file_watcher` | watchdog observer |
| `input_counter` | pynput aggregator |
| `process_monitor` | psutil loop |
| `network_monitor` | ss/proc loop |
| `browser_extension` | Firefox/Chrome extension via native host |

### Event type catalogue (v1)

```
common (all collectors):
  collector_heartbeat        payload: {status}

window_tracker:
  active_window_changed      payload: {app, pid, window_title, prev_app, prev_title}
  window_closed              payload: {app, pid}

idle_tracker:
  idle_started               payload: {idle_ms}
  idle_ended                 payload: {idle_ms, duration_seconds}

file_watcher:
  file_created               payload: {path, extension}
  file_modified              payload: {path, extension}
  file_deleted               payload: {path, extension}
  file_moved                 payload: {src_path, dest_path, extension}

input_counter:
  input_tick                 payload: {window_start, window_end, key_count, click_count, scroll_count}

process_monitor:
  process_started            payload: {pid, ppid, name, exe, cmdline, user}
  process_ended              payload: {pid, name}

network_monitor:
  connection_observed        payload: {pid, process_name, remote_ip, remote_port, protocol, state}

browser_extension:
  tab_activated              payload: {browser, url, domain, title, tab_id}
  tab_deactivated            payload: {browser, url, domain, title, tab_id, duration_seconds}
  browser_focused            payload: {browser}
  browser_blurred            payload: {browser}
```

---

## 5. Collector Implementation Guide

### 5.1 Window Tracker — Recommended Approach

**Use:** `python-xlib` + `ewmh` (pyewmh) via `_NET_ACTIVE_WINDOW` property change events.

**How it works:**

Subscribe to `PropertyNotify` events on the X root window. When `_NET_ACTIVE_WINDOW` changes, read the new window's `_NET_WM_NAME` (UTF-8), `WM_CLASS`, and `_NET_WM_PID`. Also subscribe to `PropertyNotify` on the active window itself to catch title changes within the same window (tab switches in browsers, file opens in editors).

```python
from ewmh import EWMH
from Xlib import X, display as xdisplay
from Xlib.protocol import event

ewmh = EWMH()
display = ewmh.display
root = display.screen().root
root.change_attributes(event_mask=X.PropertyChangeMask)
NET_ACTIVE_WINDOW = display.intern_atom('_NET_ACTIVE_WINDOW')

while True:
    ev = display.next_event()
    if ev.type == X.PropertyNotify and ev.atom == NET_ACTIVE_WINDOW:
        window = ewmh.getActiveWindow()
        # read title, class, pid, emit event
```

**Edge cases to handle:**

- `getActiveWindow()` may return `None` when no windows are open — guard with a null check before reading properties.
- The window's process may die between getting the window handle and reading its PID — wrap in try/except.
- Some windows never set `_NET_WM_PID` — fall back to `xdotool getactivewindow getwindowpid` as subprocess fallback.
- Window titles use two different X11 properties: `_NET_WM_NAME` (UTF-8, modern) and `WM_NAME` (legacy, Latin-1). Read `_NET_WM_NAME` first, fall back to `WM_NAME`.

**Xubuntu/XFCE compatibility:** Xfwm4 is fully EWMH-compliant. `_NET_ACTIVE_WINDOW` tracking works without modification.

**Wayland note:** This approach is X11-only. Xubuntu currently runs X11 by default. If Wayland is ever adopted, the window tracker will need to be rewritten using `wlroots` protocols or replaced with a Wayland-native tool. Do not attempt a unified X11+Wayland abstraction in v1.

---

### 5.2 Idle Tracker — Recommended Approach

**Primary:** `xprintidle` (system package: `sudo apt install xprintidle`)

`xprintidle` reads from `XScreenSaverQueryInfo` via the `libXss` extension and returns milliseconds of idle time. It is the most battle-tested X11 idle tool available on Debian/Ubuntu systems.

**Polling loop:**

```python
import subprocess
import time

IDLE_THRESHOLD_SECONDS = 300   # 5 minutes → classify as idle
LONG_BREAK_SECONDS     = 1800  # 30 minutes → classify as long break
POLL_INTERVAL_SECONDS  = 5

def get_idle_ms():
    result = subprocess.run(['xprintidle'], capture_output=True, text=True)
    return int(result.stdout.strip())
```

Poll every 5 seconds. Emit `idle_started` when idle crosses 300 s. Emit `idle_ended` when idle drops back to < 30 s (user returned). Do not emit events on every poll tick — only on state transitions.

**Alternative if xprintidle is unavailable:** `xssstate -i` from the `suckless-tools` package returns the same idle milliseconds value.

**Classification table:**

| Condition | Label |
|---|---|
| idle_ms < 60,000 (< 60 s) | Active |
| 60,000 ≤ idle_ms < 300,000 | Transitioning (do not reclassify yet) |
| idle_ms ≥ 300,000 (≥ 5 min) | Idle |
| idle_ms ≥ 1,800,000 (≥ 30 min) | Long break |

Idle time is subtracted from active window durations by the aggregator, not the collector.

---

### 5.3 File Watcher — Recommended Approach

**Use:** `watchdog` Python library (wraps Linux `inotify` under the hood)

```bash
pip install watchdog
```

`watchdog` uses `inotify` on Linux, which is the kernel-native mechanism. It is better than polling, well-maintained (v6.0.0, 2024), has a large user base, and handles recursive directory watching via its `InotifyFullEmitter`.

**Do not use** `pyinotify` — it is effectively unmaintained. Do not use `fanotify` in v1 — it requires elevated privileges and is more complex than needed.

**Watch list (from config.yaml):**

```yaml
file_watcher:
  watch_paths:
    - ~/Documents
    - ~/Desktop
    - ~/Projects
    - ~/Code
    - ~/Notes
    - ~/Downloads
  exclude_patterns:
    - "*.pyc"
    - "__pycache__"
    - ".git"
    - "node_modules"
    - "venv"
    - ".cache"
    - ".mozilla"
    - "*.tmp"
    - "*.swp"
    - "~*"
```

**Event deduplication:** Editors like VS Code emit bursts of `modified` events per save (3–10 events within 200 ms for the same file). The aggregator should deduplicate these by collapsing events on the same path within a 500 ms window into a single `file_modified` event.

---

### 5.4 Input Counter — Recommended Approach

**Use:** `pynput` for keyboard and mouse event counting

```bash
pip install pynput
```

**Critical distinction:** This is a counter, not a keylogger. The listener callback increments an integer and immediately discards the key value. No characters are stored, no strings are built, no clipboard is touched.

```python
from pynput import keyboard, mouse

key_count = 0
click_count = 0
scroll_count = 0

def on_press(key):
    global key_count
    key_count += 1           # only the count; key is not stored

def on_click(x, y, button, pressed):
    global click_count
    if pressed:
        click_count += 1

def on_scroll(x, y, dx, dy):
    global scroll_count
    scroll_count += 1
```

Emit an `input_tick` event every 60 seconds with the accumulated counts for that window, then reset counters to zero.

**pynput on X11:** pynput uses XInput for mouse and keyboard monitoring on Linux. It does not require root. It requires the `python3-xlib` package to be installed.

**Privacy enforcement:** If private mode is active, stop the pynput listeners immediately. Do not buffer or queue input events during private mode.

---

### 5.5 Process Monitor — Recommended Approach

**Use:** `psutil` polling

```bash
pip install psutil
```

`psutil` provides a clean cross-process view of running processes without root. It reads from `/proc` under the hood.

**Approach:** Maintain a dict of known PIDs. Poll every 10 seconds. Compare against the previous snapshot. New PIDs → emit `process_started`. Disappeared PIDs → emit `process_ended`.

```python
import psutil
import time

known_pids = {}

while True:
    current = {p.pid: p.info for p in psutil.process_iter(
        ['pid', 'ppid', 'name', 'exe', 'cmdline', 'username']
    )}
    for pid, info in current.items():
        if pid not in known_pids:
            emit_event('process_started', info)
    for pid in list(known_pids):
        if pid not in current:
            emit_event('process_ended', {'pid': pid, 'name': known_pids[pid]['name']})
    known_pids = current
    time.sleep(10)
```

**Accuracy note:** 10-second polling means very short-lived processes (shell one-liners, fast scripts) may be missed. This is acceptable for v1. For stronger accuracy in v2, research `auditd` with `execve` rules — it hooks at the kernel level and catches every exec.

**Fields to capture:**

```json
{
  "pid": 4321,
  "ppid": 1234,
  "name": "code",
  "exe": "/usr/share/code/code",
  "cmdline": ["code", "--unity-launch"],
  "user": "vigzz"
}
```

Exclude kernel threads (PID < 10, or `exe` is `None` and `name` starts with `[`).

---

### 5.6 Network Monitor — Recommended Approach

**Use:** Parse `ss -tunp` output via subprocess, polled every 30 seconds

```bash
ss -tunp
```

`ss` is installed by default on all modern Ubuntu systems. It reads from `netlink` and `/proc/net` without requiring root for user-owned connections.

**Parse output for:**

```json
{
  "pid": 4210,
  "process_name": "firefox",
  "remote_ip": "142.250.80.46",
  "remote_port": 443,
  "protocol": "tcp",
  "state": "ESTAB"
}
```

**Important:** Network data is supplementary. It provides process-level connection context. The browser extension is the authoritative source for web activity. Do not try to reconstruct browsing from IP addresses.

**v1 scope:** Only log established connections (`ESTAB` state). Skip `LISTEN`, `TIME_WAIT`, `CLOSE_WAIT`. Emit a `connection_observed` event only for new remote IPs not seen in the last 60 seconds from the same PID.

**Future (v2):** Replace polling with `netlink` socket subscription or an `eBPF` probe for real-time connection tracking without polling overhead.

---

### 5.7 Browser Extension

**Architecture:** WebExtension (compatible Firefox and Chrome) + Python native messaging host

**Why native messaging over localhost HTTP:**
The extension communicates with the native host via `stdin/stdout` (the native messaging protocol), not a local HTTP server. This avoids opening a localhost port (no port conflicts, no accidental exposure). The native host is a simple Python script registered in `~/.mozilla/native-messaging-hosts/` (Firefox) or `~/.config/google-chrome/NativeMessagingHosts/` (Chrome).

**Extension logic (`background.js`):**

```javascript
function cleanUrl(url) {
    try {
        const parsed = new URL(url);
        // Strip query parameters and fragment identifier client-side before native messaging
        return `${parsed.protocol}//${parsed.host}${parsed.pathname}`;
    } catch (e) {
        return url;
    }
}

let activeTab = null;
let tabStartTime = null;
const port = browser.runtime.connectNative('kaka_bhushundi_host');

browser.tabs.onActivated.addListener(async ({ tabId }) => {
    // flush previous tab duration
    if (activeTab && tabStartTime) {
        const duration = (Date.now() - tabStartTime) / 1000;
        if (!activeTab.url.startsWith('moz-extension://') && duration > 2) {
            port.postMessage({
                event_type: 'tab_deactivated',
                url: cleanUrl(activeTab.url),
                title: activeTab.title,
                duration_seconds: Math.round(duration)
            });
        }
    }
    const tab = await browser.tabs.get(tabId);
    activeTab = tab;
    tabStartTime = Date.now();
    port.postMessage({ event_type: 'tab_activated', url: cleanUrl(tab.url), title: tab.title });
});

browser.tabs.onUpdated.addListener((tabId, changeInfo, tab) => {
    // URL changed in same tab (navigation)
    if (changeInfo.url && tab.active) {
        // treat as deactivate + activate
    }
});
```

**Private browsing:** The manifest declares `"incognito": "not_allowed"`. The extension is disabled in private windows by default. No tracking of private tabs.

**URL Redaction:** The background script automatically strips all URL query parameters and hashes/fragments client-side before forwarding the tab URLs to the native host. This prevents secrets, API keys, or tokens from traversing process boundaries. Only the scheme + domain + path are sent.

**Excluded domains** are filtered in the browser extension/native host before writing events.

**Native messaging performance note:** Firefox 140 ESR introduced a 20-25x latency regression in native messaging (bug 2002517). For v1, use message batching: buffer events locally in the extension for up to 2 seconds before flushing to the native host. This mitigates the latency issue. The native host writes to the intake server over a local Unix socket.

---

## 6. Local Event Intake

The intake server is a lightweight Python server listening on a Unix domain socket at `{project_root}/run/intake.sock`.

All collectors post events to this socket as newline-delimited JSON. The intake server processes each event in this exact order:

1. **Receive event** from the Unix socket.
2. **Validate event** (verifies all required schema fields are present and applies the intake-layer privacy filter/redaction rules).
3. **Append to raw_events.jsonl** (appends the raw event as one line to the current day's log, adding a server-side `received_at` timestamp).
4. **Flush safely** (flushes the write buffer to disk to guarantee persistence).
5. **Push to in-memory queue** for active consumption by the aggregator.

**Why a Unix socket over localhost TCP:**
- No port number to manage or conflict with
- Automatically cleaned up on process exit if using `SO_REUSEADDR`
- Slightly lower overhead
- Cannot be accessed from outside the machine by default

**Fallback spool:** If the intake server is not running (e.g., crashed), collectors write to `logs/spool/{source}.spool.jsonl` and replay on reconnect. This prevents data loss during brief outages.

---

## 7. Day Boundary Management

The `day_manager.py` module is responsible for:

1. Computing the current day folder name based on the 08:00 AM boundary
2. Creating the folder at startup if it does not exist
3. Triggering end-of-day processing at 08:00 AM
4. Handing off to the aggregator to generate all `.json` output files from `raw_events.jsonl`
5. Splitting active sessions precisely at the 08:00 AM boundary (in coordination with `session_builder.py`)

**Day computation:**

```python
from datetime import datetime, time, timedelta

def current_day_start(now: datetime) -> datetime:
    boundary = now.replace(hour=8, minute=0, second=0, microsecond=0)
    if now.time() < time(8, 0):
        boundary -= timedelta(days=1)
    return boundary

def day_folder_name(start: datetime) -> str:
    end = start + timedelta(days=1)
    return f"{start.strftime('%Y-%m-%d')}_0800_to_{end.strftime('%Y-%m-%d')}_0800"
```

**Day rollover and session splitting:**
At 08:00 AM, `day_manager` triggers day rollover. If there is an active session ongoing during the rollover (e.g., VS Code active from 07:50 AM to 08:20 AM), the session must be split:
* The session for the previous day is closed with end time `08:00:00`.
* The aggregator processes this closed session and writes the final reports for the previous day.
* A new session for the new day is opened starting at `08:00:00` with the same application/window properties, and continues until the user switches applications, becomes idle, or the next boundary occurs.

---

## 8. Aggregator

The aggregator runs as a background thread consuming events from the in-memory queue.

**Aggregator Replay / Crash Recovery:**
On startup, the aggregator replays the current day’s `raw_events.jsonl` to rebuild live session state. It reconstructs all active sessions up to the point of the crash and resumes live event processing.

It maintains live state during the day and performs the following operations:

### 8.1 Session Building

An **app session** is a continuous span of time where the same `app` was the active window, broken only by idle periods ≥ 5 minutes or a switch to a different app.

A **window session** is the same concept at the window title level — more granular, useful for tracking work within an app.

Algorithm:

```
event: active_window_changed
  → close previous window session (duration = now - session_start)
  → open new window session

event: idle_started (idle ≥ 5 min)
  → pause current session (don't close it; annotate with idle gap)

event: idle_ended
  → resume current session or open new one depending on gap length

day boundary rollover (08:00 AM)
  → close current session with end_time = 08:00:00
  → open new session with start_time = 08:00:00
```

### 8.2 Idle Adjustment

`idle_adjusted_seconds = raw_duration_seconds - idle_seconds_within_span`

The aggregator tracks idle periods precisely. When writing `activity_segments.json`, it subtracts idle time from each session's raw duration.

### 8.3 Output Files Generated at Day End

To prevent file corruption in the event of a crash during report generation, the aggregator **must** write all derived files atomically. 

**Atomic Write Protocol:**
1. Open and write the contents to a temporary file in the same directory (e.g., `filename.json.tmp`).
2. Force persist the file contents to storage using `fsync()` (flush).
3. Atomically rename the temporary file to the final target filename (e.g., `filename.json`) using OS-level renaming (`os.replace()` which is atomic on POSIX filesystems).

This applies to all derived files listed below:
* `activity_segments.json`
* `browser_activity.json`
* `file_activity.json`
* `process_history.json`
* `input_summary.json`
* `network_activity.json`
* `daily_summary.txt`

**`raw_events.jsonl`** — already written continuously (flushed safely per event); no further processing needed.

**`activity_segments.json`**

```json
[
  {
    "app": "VS Code",
    "window_title": "aggregator.py — Kaka-bhushundi",
    "pid": 5231,
    "start_time": "2026-06-12T09:00:00+05:30",
    "end_time": "2026-06-12T11:30:00+05:30",
    "duration_seconds": 9000,
    "idle_adjusted_seconds": 8640
  }
]
```

**`browser_activity.json`**

```json
[
  {
    "browser": "firefox",
    "url": "https://docs.python.org/3/",
    "domain": "docs.python.org",
    "title": "Python Documentation",
    "start_time": "2026-06-12T10:05:00+05:30",
    "end_time": "2026-06-12T10:20:00+05:30",
    "duration_seconds": 900
  }
]
```

**`file_activity.json`**

```json
[
  {
    "timestamp": "2026-06-12T11:30:00+05:30",
    "operation": "modified",
    "path": "/home/vigzz/Projects/Kaka-bhushundi/app/aggregator.py",
    "extension": ".py"
  }
]
```

**`process_history.json`**

```json
[
  {
    "pid": 5231,
    "ppid": 1001,
    "name": "code",
    "exe": "/usr/share/code/code",
    "cmdline": ["code", "."],
    "user": "vigzz",
    "first_seen": "2026-06-12T08:55:00+05:30",
    "last_seen": "2026-06-12T18:10:00+05:30"
  }
]
```

**`input_summary.json`**

```json
[
  {
    "start_time": "2026-06-12T09:00:00+05:30",
    "end_time": "2026-06-12T09:01:00+05:30",
    "key_count": 142,
    "click_count": 11,
    "scroll_count": 6
  }
]
```

**`network_activity.json`**

```json
[
  {
    "timestamp": "2026-06-12T09:15:00+05:30",
    "pid": 4210,
    "process_name": "firefox",
    "remote_ip": "142.250.80.46",
    "remote_port": 443,
    "protocol": "tcp"
  }
]
```

**`daily_summary.txt`** — human-readable, no structured data embedded

```
Kaka-bhushundi Daily Summary
Period: 2026-06-12 08:00 AM to 2026-06-13 08:00 AM

Total active time:    7h 42m
Total idle time:      2h 15m
Total long breaks:    1h 00m

Top applications (idle-adjusted):
  1. VS Code        3h 10m
  2. Firefox        2h 45m
  3. Terminal       1h 05m

Top domains:
  1. docs.python.org    48m
  2. github.com         42m
  3. chatgpt.com        37m

Files modified:
  app/aggregator.py
  app/collectors/window_tracker.py
  README.md

Input activity peak: 09:15–09:30 (142 keys/min avg)
```

---

## 9. Configuration (config.yaml)

```yaml
project_root: /home/vigzz/Projects/Kaka-bhushundi

day_boundary:
  hour: 8
  minute: 0

logging:
  log_file: "{project_root}/logs/kaka-bhushundi.log"
  max_bytes: 10485760  # 10 MB limit before rotation
  backup_count: 5      # Keep 5 rotated logs
  level: INFO

intake:
  socket_path: "{project_root}/run/intake.sock"
  spool_dir: "{project_root}/logs/spool"

data_dir: "{project_root}/data"

file_watcher:
  watch_paths:
    - ~/Documents
    - ~/Desktop
    - ~/Projects
    - ~/Code
    - ~/Notes
    - ~/Downloads
  exclude_patterns:
    - "*.pyc"
    - "__pycache__"
    - ".git"
    - "node_modules"
    - "venv"
    - ".cache"
    - ".mozilla"
    - "*.tmp"
    - "*.swp"

idle:
  idle_threshold_seconds: 300
  long_break_seconds: 1800
  poll_interval_seconds: 5

process_monitor:
  poll_interval_seconds: 10

network_monitor:
  poll_interval_seconds: 30

privacy:
  private_mode: false
  excluded_apps:
    - keepassxc
    - gnome-keyring
  excluded_domains:
    - accounts.google.com
    - login.microsoftonline.com
    - bankofbaroda.in
    - mail.proton.me
  excluded_paths:
    - ~/Private
    - ~/.ssh
```

---

## 10. Privacy Controls

| Control | Behavior |
|---|---|
| Private mode (flag in config / future tray button) | Input counter stops completely; browser extension stops forwarding URLs/activity. File watcher and process monitor continue but filter against excluded paths/apps. Window tracker continues to emit redacted events (`app = "PRIVATE"`, `window_title = null`, `pid = null`) to log the time segment without capturing sensitive information. |
| Excluded apps | Window and process events from these apps are dropped at the intake server, never written to `raw_events.jsonl`. |
| Excluded domains | Browser extension/native host filters first. Intake server filters again. Aggregator redacts again if needed. |
| Excluded paths | File watcher ignores events from these paths. |
| Input counter | Counts only; key values are discarded immediately in the callback. No character reconstruction is possible. |
| No keylogging | `pynput` listener increments a counter and calls `return` immediately. Key object is not stored or logged anywhere. |
| No screenshots | Not implemented in v1 or v2 by default. OCR module is optional v2+ only, with strict allowlist. |
| No cloud | No network egress except local socket communication between processes. |
| Local storage only | All data written to `{project_root}/data/`. Nothing leaves the machine. |

---

## 11. Crash Recovery

To ensure the system is robust against unexpected crashes and restarts:

* **If Intake Server Crashes:**
  * Collectors write to local spool files (`logs/spool/{source}.spool.jsonl`).
  * Collectors periodically attempt to reconnect and replay spool files to the intake socket once it is back online.
* **If Aggregator Crashes:**
  * On startup, the aggregator replays the current day’s `raw_events.jsonl` to rebuild live session state.
  * Rebuilds active sessions and resumes derived state from the last recorded raw event.
* **If System Shuts Down / Reboots:**
  * Next startup checks if the 08:00 AM rollover was missed (i.e., system was off during rollover).
  * If missed, it retroactively finalizes the old day and writes derived files before initializing the new day folder and starting the new tracking window.

---

## 12. Session Boundary Rules

A session closes when any of the following occur:
* **Active App Changes:** The user switches to a different active application window.
* **Active Window Title Changes:** The active window's title changes (e.g., file opened in VS Code, tab changed in browser).
* **Browser Tab Changes:** The user activates or navigates to a different URL/tab.
* **Idle Period Exceeds Threshold:** Idle time reaches or exceeds 5 minutes.
* **Private Mode Starts:** Private mode is toggled on.
* **Day Boundary Occurs:** The clock rolls over 08:00 AM.
* **System Shutdown Occurs:** The system is shut down or the recorder service is terminated.

---

## 13. Redaction Rules

We enforce multi-layered privacy filtering (defense-in-depth) to keep sensitive details out of our raw logs (`raw_events.jsonl` is treated as highly sensitive).

### Layered Privacy Pipeline
1. **Collector level:** Browser extension / native host and local collectors filter out excluded domains, apps, and paths first.
2. **Intake server level:** Filters and validates events again, dropping any events that match excluded rules in case a collector bypassed them.
3. **Aggregator level:** Performs final redaction of data before writing to derived JSON files and report files.

### Redaction Rules
* **Drop event entirely:**
  * Events matching excluded domains (e.g., `accounts.google.com`, `mail.proton.me`, banking domains, password managers).
  * Events matching excluded apps (e.g., `keepassxc`, `gnome-keyring`).
  * Events matching excluded paths (e.g., `~/Private`, `~/.ssh`).
* **Redact event fields:**
  * **Private Mode Window Segments:** When private mode is active, active window events are redacted to `app = "PRIVATE"`, `window_title = null`, and `pid = null` to preserve timeline continuity without capturing sensitive text or window identifiers.
  * **URLs:** Query parameters and hash/fragment identifiers are stripped client-side inside the browser extension before sending. Only `scheme + domain + path` is processed by the native host and stored in logs.
  * **Command lines:** Strip or mask credentials, tokens, and secrets from process monitor cmdline arguments.
  * **File paths:** Obfuscate/redact paths inside sensitive or private system folders.

---

## 14. Collector Health

To ensure collectors are alive and working properly:
* **Heartbeat Mechanism:** Each collector must emit a `collector_heartbeat` event every 60 seconds.
* **Payload Structure:** `{"status": "ok"}`
* **EOD Gap Reporting:** The daily summary reports gaps and missing data if a collector's heartbeats are missing for a duration. E.g.:
  - `Missing data: browser_extension stopped from 14:12 to 15:03`
  - `Missing data: network_monitor failed 3 times`

---

## 15. Test Plan

To maintain architecture stability and avoid regression, the codebase must include unit and integration tests covering:

* **Day Boundary Before 8 AM:** Verifying events are routed to the previous day's folder.
* **Day Boundary After 8 AM:** Verifying events are routed to the new day's folder.
* **Session Split at 8 AM:** Verifying an ongoing session is split into D1 and D2 at exactly 08:00:00.
* **Idle Subtraction:** Verifying idle periods are subtracted from session duration correctly.
* **Duplicate File Event Collapse:** Verifying multiple modifications on the same file path within 500 ms are collapsed into a single event.
* **Excluded Domain Filtering:** Verifying that domains on the exclusions list are dropped.
* **Private Mode Filtering:** Verifying that no window, input, or browser activity is captured or written while private mode is active.
* **Malformed Event Rejection:** Verifying that events missing required fields or having invalid types/payloads are rejected by the intake server.
* **Aggregator Replay:** Verifying that replaying a day's `raw_events.jsonl` correctly reconstructs the final state and matches the original session boundaries.

---

## 16. Technology Stack Summary

| Component | Tool | Rationale |
|---|---|---|
| Window tracking | `python-xlib` + `ewmh` (pyewmh) | Reliable EWMH PropertyNotify events; XFCE-compatible; widely used |
| Idle detection | `xprintidle` (system binary) | Reads XScreenSaver extension; accurate; no polling overhead |
| File watching | `watchdog` (Python) | Wraps kernel inotify; recursive watching; well-maintained (v6, 2024) |
| Input counting | `pynput` | Count-only listener; no root required; X11 XInput backend |
| Process tracking | `psutil` | Clean /proc wrapper; no root required; well-maintained |
| Network tracking | `ss -tunp` subprocess | Pre-installed; no root for user connections; simple to parse |
| Browser tracking | WebExtension + native messaging | Authoritative tab/URL data; private-window-safe |
| Inter-process | Unix domain socket | No port conflicts; lower overhead than TCP localhost |
| Event storage | JSONL (append-only) | Line-delimited; grep-friendly; no locking needed for append |
| Derived storage | JSON | Structured; human-readable; no database required for v1 |
| Report | Plain text `.txt` | Human-readable; no parser needed |
| Logging | Python `logging.handlers.RotatingFileHandler` | Built-in thread-safe rotating file log handler preventing unlimited log file size growth |

---

## 17. Analytics Layer Decision

### v1 recommendation: JSON/JSONL only, no database

For v1, the data volume is low (one person, one machine, ~24h window). DuckDB and SQLite are both unnecessary complexity at this scale. The aggregator reads the full `raw_events.jsonl` at day rollover and generates all summaries in memory. This is fast enough for hundreds of thousands of events.

**Keep v1 simple:** flat files only.

### v2 recommendation: DuckDB as analytics layer

When multi-day trends, session queries, and cross-day aggregations become needed, add DuckDB in v2.

Key advantage for this use case: DuckDB can run SQL queries directly on CSV, Parquet, and JSON files, which means the existing JSONL files can be queried without any import step. This is a strong fit — the raw data stays as files, and DuckDB operates as a query engine on top of them.

SQLite is row-oriented (great for quick inserts and lookups), while DuckDB is column-oriented (optimized for scanning large datasets for aggregations and analytics). For time-series activity analytics (e.g., "show me app usage by week"), DuckDB's columnar model is the better fit.

Do not add SQLite. It would add a second database paradigm with no clear benefit over DuckDB for this read-heavy analytics use case.

---

## 18. Risks and Limitations

| Risk | Severity | Mitigation |
|---|---|---|
| `getActiveWindow()` returns None when desktop is empty | Low | Null check before reading window properties |
| Short-lived processes missed by 10s psutil polling | Medium | Acceptable for v1; use auditd execve rules in v2 |
| Watchdog inotify watch limit hit | Medium | Linux default is 8192 watches; increase with `sysctl fs.inotify.max_user_watches` if needed |
| pynput listener drops events under extreme input rate | Low | Counters, not character streams; occasional dropped increments are fine |
| Firefox native messaging latency regression (v140 ESR) | Medium | Buffer events in extension for 2 seconds before flushing |
| Day boundary missed if system is off at 8:00 AM | Medium | On startup, `day_manager` checks if rollover was missed and runs it retroactively before starting a new day |
| JSONL file grows large under heavy file watcher noise | Low | Exclude high-churn paths (node_modules, .git); add dedup in aggregator |
| Xubuntu Wayland migration breaks window tracker | Future risk | Do not abstract X11 code; rewrite tracker as separate Wayland module when needed |
| Unix socket not cleaned up on crash | Low | Use `SO_REUSEADDR` + cleanup on startup if socket file exists |

---

## 19. Version Scope

### Version 1 — Implement Now

- Daily folder creation from 8 AM to next 8 AM
- Standard event schemas (Collector schema and Intake-persisted schema, including `event_id`, `collector_instance_id`, `source_seq`, `timestamp`, `received_at` (intake-only), `source`, `event_type`, `schema_version`, `payload`)
- Runtime supervisor (`app/main.py` to start the intake server, aggregator, and all local python collectors in a single process/thread tree)
- Window tracker (X11 EWMH `_NET_ACTIVE_WINDOW`)
- Idle tracker (`xprintidle` polling, state transitions only)
- File watcher (`watchdog`, configurable paths and exclusions)
- Input counter (`pynput`, counts only, no key capture)
- Process monitor (`psutil`, 10 s polling)
- Network monitor (`ss -tunp`, 30 s polling; optional/lower priority for v1, should not block core development)
- Browser extension (Firefox + Chrome, native messaging, client-side URL cleaning)
- Local intake server (Unix socket)
- Aggregator (session builder, idle adjuster, output writer, crash recovery replay, atomic output writes)
- Output files: `raw_events.jsonl`, `activity_segments.json`, `browser_activity.json`, `file_activity.json`, `process_history.json`, `input_summary.json`, `network_activity.json`, `daily_summary.txt`
- Privacy controls: excluded apps, excluded domains, excluded paths, private mode flag with multi-layered defense-in-depth filtering
- `config.yaml` for all settings
- Heartbeat tracking for collector health
- Automated integration test suite (covering boundaries, filtering, replay, and session splitting)

Not in v1: goal labeler UI, training episode generation, DuckDB layer, dashboard, OCR, cloud sync, auditd, eBPF.

### Version 2 — After v1 is Stable

- Goal labeler (system tray widget; sets `user_declared_goal` on the current session)
- Training episode generation (`training_episodes.jsonl` from activity segments + goal labels)
- `auditd` execve rules for complete process tracking
- `netlink` or eBPF for real-time network tracking
- DuckDB analytics layer (query directly over JSONL/JSON files)
- Local web dashboard (daily timeline, app usage, site usage)
- Optional OCR module (allowlist only, delete screenshots after OCR, local only)

---

## 20. Development Start Order

Build in this sequence to have a working system as quickly as possible:

1. **Config loader:** `config.yaml` schema + loader
2. **Day manager:** `day_manager.py` — day boundary logic, folder creation, and rollover splitting
3. **Intake server:** `intake/server.py` — Unix socket server + schema validation + layered privacy filter + JSONL append/flush
4. **Supervisor script:** `app/main.py` — manages starting/stopping the intake server, aggregator, and collectors in a unified process tree for easy local run/test operations
5. **Window tracker:** `collectors/window_tracker.py` — first real data flowing end-to-end
6. **Idle tracker:** `collectors/idle_tracker.py` — required for idle adjustment to work
7. **Basic session builder:** `aggregator/session_builder.py` + `idle_adjuster.py` — core session aggregation logic
8. **Browser extension skeleton:** background tab tracking + native messaging host integration (high priority for product value)
9. **File watcher:** `collectors/file_watcher.py`
10. **Input counter:** `collectors/input_counter.py`
11. **Process monitor:** `collectors/process_monitor.py`
12. **Network monitor:** `collectors/network_monitor.py` (lowest priority, do not let it block v1)
13. **Daily summary writer:** `aggregator/writer.py` + `daily_summary.txt` generation with atomic writes

At step 5, you have real window data flowing into a JSONL file. Everything after that is additive.
