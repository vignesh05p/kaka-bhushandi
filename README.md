<p align="center">
  <img src="logo.png" alt="Kaka-bhushundi Logo" width="280"/>
</p>

<h1 align="center">Kaka-bhushundi</h1>

<p align="center">
  <strong>The ultimate autonomous agent for everyone on Earth.</strong>
</p>

<p align="center">
  <a href="#"><img src="https://img.shields.io/badge/Python-3.10%2B-blue.svg" alt="Python Version"></a>
  <a href="#"><img src="https://img.shields.io/badge/OS-Linux%20%2F%20Xubuntu%20(X11)-orange.svg" alt="OS Compatibility"></a>
  <a href="#"><img src="https://img.shields.io/badge/Privacy-100%25%20Local--First-red.svg" alt="Privacy First"></a>
  <a href="#"><img src="https://img.shields.io/badge/License-MIT-green.svg" alt="License"></a>
</p>

---

## 🎯 The Grand Vision & Goal

The ultimate goal of this project is to build the **ultimate autonomous agent manager** by training agents on **real human activity data**. 

Most modern agents are trained on static text corpora or API environments, lacking the intuition, workflow efficiency, and execution patterns of real human experts. **Kaka-bhushundi** is the **Phase 1 product** designed to solve this. It serves as a local-first, high-fidelity activity recorder that monitors, validates, and aggregates real-world human workflows directly on local machines. 

By capturing mouse movements, keystrokes, active window context, file modifications, process executions, network connections, and browser activity, Kaka-bhushundi provides the precise telemetry required for **efficient machine understanding** of human workflows. This recorded telemetry forms the training data (episodes) that will empower the next generation of autonomous agents to execute complex computer tasks exactly like humans do.

---

## 🏗️ System Architecture

Kaka-bhushundi is structured as a modular telemetry engine consisting of independent **Collectors**, a centralized Unix socket-based **Intake Server**, and a background processing **Aggregator**.

```mermaid
graph TD
    %% Telemetry Collectors
    subgraph Collectors [High-Fidelity Telemetry Collectors]
        WT[Window Tracker X11]
        IT[Idle Tracker xprintidle]
        FW[File Watcher watchdog]
        IC[Input Counter pynput]
        PM[Process Monitor psutil]
        NM[Network Monitor ss]
        BE[Browser Extension native host]
    end

    %% Intake Server
    subgraph IntakeServer [Intake Server layer]
        IS[Intake Server Unix Socket]
        PV[Privacy Filter & Schema Validator]
    end

    %% Aggregator
    subgraph AggregatorLayer [Aggregator & Processor]
        AG[Aggregator Thread]
        SB[Session Builder]
        IA[Idle Adjuster]
    end

    %% Storage
    subgraph LocalStorage [Local Disk Storage]
        RE[raw_events.jsonl]
        AS[activity_segments.json]
        BA[browser_activity.json]
        FA[file_activity.json]
        PH[process_history.json]
        ISUM[input_summary.json]
        NA[network_activity.json]
        DS[daily_summary.txt]
    end

    %% Flow lines
    WT -->|JSON| IS
    IT -->|JSON| IS
    FW -->|JSON| IS
    IC -->|JSON| IS
    PM -->|JSON| IS
    NM -->|JSON| IS
    BE -->|JSON| IS

    IS --> PV
    PV -->|Append / Flush / fsync| RE
    PV -->|In-Memory Queue| AG
    
    AG --> SB
    AG --> IA
    SB & IA -->|Atomic Write Protocol| AS & BA & FA & PH & ISUM & NA & DS
```

### Telemetry Pipeline
1. **Collectors**: Observe specific subsystem events and send normalized JSON events to a local Unix-socket intake server.
2. **Intake Server**: Validates schema compliance, applies intake-layer privacy filters, appends the event with a server-side `received_at` timestamp, and flushes it securely to `raw_events.jsonl`.
3. **Aggregator**: Consumes events from an in-memory queue, builds window and app sessions, deducts idle times, collapses duplicate noise, and generates structured daily summaries.

---

## 📁 Project Directory Layout

```
Kaka-bhushundi/
│
├── app/
│   ├── collectors/
│   │   ├── window_tracker.py       # X11/EWMH active window listener
│   │   ├── idle_tracker.py         # xprintidle idle poller
│   │   ├── file_watcher.py         # watchdog inotify observer
│   │   ├── input_counter.py        # pynput keycount + click count (no keylogging)
│   │   ├── process_monitor.py      # psutil process snapshot loop
│   │   └── network_monitor.py      # ss/proc/net snapshot loop
│   │
│   ├── intake/
│   │   └── server.py               # Unix socket server
│   │
│   ├── aggregator/
│   │   ├── aggregator.py           # Main aggregation loop
│   │   ├── session_builder.py      # Builds app/window sessions from events
│   │   ├── idle_adjuster.py        # Subtracts idle from active durations
│   │   └── writer.py               # Writes all daily output files using atomic writes
│   │
│   ├── day_manager.py              # Manages 8AM→8AM day boundary + folder creation
│   ├── privacy.py                  # Exclusion lists, private mode flag
│   ├── main.py                     # Single app supervisor starting all components
│   └── config/
│       ├── config.yaml             # All user settings
│       └── loader.py               # Config schema loader & validator
│
├── browser_extension/
│   ├── manifest.json               # WebExtension manifest (Firefox + Chrome)
│   ├── background.js               # Tab tracking with client-side URL redaction
│   └── native_host/
│       ├── kb_native_host.py       # Native messaging host (Python)
│       └── kb_native_host.json     # Native messaging manifest
│
├── data/                           # (Git-ignored) daily folders
│   └── YYYY-MM-DD_0800_to_YYYY-MM-DD_0800/
│       ├── raw_events.jsonl        # Append-only raw event stream
│       ├── activity_segments.json  # Derived active window/app sessions
│       ├── browser_activity.json   # Browser URLs and active duration
│       ├── file_activity.json      # File creations, updates, deletions
│       ├── process_history.json    # Monitored processes lifecycle
│       ├── input_summary.json      # Aggregated keyboard/mouse tick counts
│       ├── network_activity.json   # Monitored network connections
│       └── daily_summary.txt       # Human-readable daily report
│
├── logs/                           # (Git-ignored) rotating application logs
│   └── kaka-bhushundi.log
│
├── run/                            # (Git-ignored) temporary runtime files
│   └── intake.sock                 # Unix domain socket file
│
├── config.yaml                     # Root configurations
├── logo.png                        # Project branding logo
├── .gitignore                      # Prevents committing sensitive logs/data
└── README.md
```

---

## 🔒 Privacy & Defense-in-Depth

Kaka-bhushundi is built strictly for personal use on a local-first paradigm. No data ever leaves the local machine. We implement multi-layered filtering and redaction:

| Control | Description / Behavior |
|:---|:---|
| **Private Mode** | Disables input counter completely; browser extension stops forwarding URLs; window titles are redacted to `app = "PRIVATE"`, `window_title = null`. |
| **No Keylogging** | Keystrokes are counted inside an isolated callback; the actual characters, values, and clipboards are **never** read, stored, or logged. |
| **Client-Side Redaction** | Query parameters and fragments are stripped from URLs in `background.js` before traversal over the Native Messaging bridge. |
| **Exclusion Lists** | Excluded applications (`keepassxc`, `gnome-keyring`), sensitive paths (`~/.ssh`, `~/Private`), and domains (banking, authentication providers) are dropped entirely at both the collector and intake layers. |
| **Local Storage Only** | All data remains in the `{project_root}/data/` directory. No cloud endpoints, no telemetry reporting, and zero third-party dependencies. |

---

## 📊 Event Schema

Telemetry events are structured consistently across all collectors.

### 1. Emitted Event Schema (Collector Layer)
Collectors generate and emit events without the server-side `received_at` timestamp:
```json
{
  "event_id": "550e8400-e29b-41d4-a716-446655440000",
  "collector_instance_id": "9b1deb4d-3b7d-4bad-9bdd-2b0d7b3dcb6d",
  "source_seq": 1024,
  "timestamp": "2026-06-12T09:15:22+05:30",
  "source": "window_tracker",
  "event_type": "active_window_changed",
  "schema_version": 1,
  "payload": {
    "app": "VS Code",
    "pid": 5231,
    "window_title": "aggregator.py — Kaka-bhushundi",
    "prev_app": "Terminal",
    "prev_title": "bash"
  }
}
```

### 2. Persisted Event Schema (Intake Layer)
Once verified and accepted by the Intake Server, it appends a server-side timestamp before writing to `raw_events.jsonl`:
```json
{
  ...
  "received_at": "2026-06-12T09:15:23+05:30",
  ...
}
```

---

## 🛠️ Telemetry Collectors

Kaka-bhushundi leverages Linux kernel and subsystem features to collect metrics:

* **Window Tracker**: Tracks active windows and title changes using `python-xlib` + `ewmh` to hook into X11's `_NET_ACTIVE_WINDOW` property changes.
* **Idle Tracker**: Uses `xprintidle` to query `XScreenSaverQueryInfo`. Evaluates state transitions to classify active, transitioning, idle (≥5m), or long breaks (≥30m).
* **File Watcher**: Observes local file workspaces using the `watchdog` library (wrapping the Linux `inotify` kernel subsystem).
* **Input Counter**: Monitors mouse and keyboard ticks using `pynput`, resetting and emitting aggregated totals every 60 seconds.
* **Process Monitor**: Periodically scans the process table using `psutil` to observe new launches and exits.
* **Network Monitor**: Scans connection sockets using the `ss -tunp` utility to capture remote IP connections.
* **Browser Extension**: An authoritative Firefox/Chrome WebExtension tracking active tab states and focused elements via a Native Messaging python host.

---

## ⚙️ Configuration & Setup

### Prerequisites (Linux/X11)
Install the system package dependencies for idle and X11 interactions:
```bash
sudo apt update
sudo apt install xprintidle python3-xlib suckless-tools
```

### Python Setup
Create a virtual environment and install project packages:
```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
```
*(Dependencies: `ewmh`, `python-xlib`, `watchdog`, `pynput`, `psutil`, `pyyaml`)*

### Configuration (`config.yaml`)
Configure paths, excluded apps, and day boundaries:
```yaml
project_root: /home/vignesh/kaka-bhushandi
day_boundary:
  hour: 8
  minute: 0

logging:
  log_file: "{project_root}/logs/kaka-bhushundi.log"
  max_bytes: 10485760
  backup_count: 5
  level: INFO

intake:
  socket_path: "{project_root}/run/intake.sock"
  spool_dir: "{project_root}/logs/spool"

data_dir: "{project_root}/data"

privacy:
  private_mode: false
  excluded_apps:
    - keepassxc
    - gnome-keyring
  excluded_domains:
    - accounts.google.com
    - login.microsoftonline.com
  excluded_paths:
    - ~/Private
    - ~/.ssh
```

---

## ⚡ Crash Recovery & Rollover Boundaries

* **missed Day Rollover**: If the system is turned off during the 08:00 AM day boundary, `day_manager.py` retroactively completes the previous day, cuts sessions, generates summaries, and starts the new day directory upon next boot.
* **Intake Crash spooling**: If the intake server is unavailable, collectors buffer events to `logs/spool/*.spool.jsonl` and replay them upon socket reconnection.
* **Aggregator Crash replay**: On initialization, the aggregator reads the daily `raw_events.jsonl` to rebuild active session state up to the crash point.
* **Atomic Writes**: All derived daily logs are written atomically using a write-to-temp, sync-to-disk (`fsync`), and swap (`os.replace`) protocol to prevent data corruption.

---

## 🗺️ Roadmap & Phase 2

Now that Phase 1 (high-fidelity data capture, storage, and validation) is established, Phase 2 will focus on training-ready integrations:

* **Goal Labeler**: System tray widget for users to tag active sessions with `user_declared_goal`.
* **Training Episode Generator**: Aggregates raw logs + goal labels to export training-ready `training_episodes.jsonl` files.
* **DuckDB Analytics Layer**: Embeds DuckDB to query multi-day trends directly from raw `.jsonl` files.
* **Local Web Dashboard**: Rich visual analysis showing active time segments, file activities, and workflow logs.
* **Kernel Level Observers**: Swapping process/network polling for `auditd` and `eBPF` hooks.
