# P15 Smart Pedestrian Crossing · Concept B

A self-contained, local telemetry dashboard for the **1:20 Arduino Uno R3 + dual HC-SR04 tabletop crossing** used by XXX497 Team 14 at the Ballica Cd. Main Entrance. Python/FastAPI reads newline-delimited USB Serial telemetry, validates and normalizes frames, pushes status over WebSocket, and records normalized events in SQLite plus CSV. React/Vite builds the responsive monitoring dashboard.

> The Arduino's physical pedestrian detection, lamps, and buzzer run independently of this dashboard. The dashboard only reads telemetry; disconnecting USB or closing the web app must not stop the physical warning logic.

## Requirements

- Python 3.10+ (Windows: Python Launcher `py`); Python 3.11 is used in the current workspace.
- Node.js 20+ and npm.
- No Arduino or USB cable is needed for the simulator, fixture playback, or tests.

## Start locally

On Windows PowerShell:

```powershell
Copy-Item .env.example .env
.\start.ps1
```

On Linux or macOS:

```sh
cp .env.example .env
sh ./start.sh
```

The first startup creates a virtual environment, installs Python and frontend dependencies, builds the frontend, and starts the local server at **http://127.0.0.1:8000**. Keep that terminal open; press Ctrl+C to stop. The dashboard and API bind to loopback only.

The backend serves the built frontend from `frontend/dist`. For frontend development with hot reload, start `py -m uvicorn backend.main:app --reload` in one terminal and `npm run dev` inside `frontend` in another; Vite proxies `/api` and `/ws` to the backend.

## Configure the Arduino connection

Edit `.env` or use the dashboard's port and baud selectors:

```dotenv
P15_SERIAL_PORT=
P15_BAUD_RATE=9600
P15_HEARTBEAT_MS=3000
P15_DATA_DIR=data
P15_FIELD_ALIASES={}
```

Leave the port empty for automatic discovery, or set `COM5`, `/dev/ttyUSB0`, or `/dev/ttyACM0`. Set the baud rate to match `Serial.begin(...)` in CE's sketch: **9600** by default or **115200**. The heartbeat interval marks a silent or unplugged controller disconnected; the server retries discovery/opening automatically. Serial access may require membership in the `dialout` group on Linux or the appropriate device permission on macOS.

Aliases can be added without changing the parser:

```dotenv
P15_FIELD_ALIASES={"pedestrian_status":["presence_flag"],"warning_light_status":["beacon_active"],"fsm_state":["controller_phase"]}
```

The built-in aliases and accepted frame values live in `backend/protocol.py`; `.env` values override defaults. The UI exposes serial port, baud rate, live/simulation mode, packet/invalid counts, and connection status.

## Run a repeatable verification

In the dashboard, click **Run check** for the deterministic state/timeout/recovery/invalid-frame sequence or **Replay sample fixture** to play `data/test_payloads.jsonl`. Both work without physical hardware. The fixture includes idle, pedestrian detection, active warning, clear, disconnect/reconnect markers, a deliberately malformed numeric sample, and recovery. Its special `__DISCONNECT__` / `__RECONNECT__` lines are simulator directives, not Arduino protocol frames.

Run automated parser, alias/configuration, heartbeat, simulator, API, SQLite, and CSV tests:

```powershell
py -m unittest discover -s tests -v
```

```sh
python3 -m unittest discover -s tests -v
```

The API integration tests run the verification scenario and full fixture, then check API events and the exported CSV. To exercise the actual local server manually, start it and use:

```sh
curl -X POST http://127.0.0.1:8000/api/simulate/fixture
curl 'http://127.0.0.1:8000/api/events?limit=20'
```

## Data and events

- `data/crosswalk_events.db` — SQLite table `crosswalk_events`, including an autoincrement `event_id`, UTC ISO-8601 timestamp, the required normalized statuses, event type, and alert text.
- `data/crosswalk_events.csv` — same columns/committed rows as SQLite, rewritten to a temporary file and atomically replaced after each database commit. On startup it is regenerated from SQLite, repairing an interrupted CSV refresh.
- `data/test_payloads.jsonl` — replay fixture.

`PEDESTRIAN_CHANGE`, `WARNING_CHANGE`, and `CONN_ALERT` are recorded when normalized states change; bad frames produce `INVALID_FRAME`. Use **Export CSV** to download a copy. **Rotate log** clears the current SQLite and CSV session after confirmation.

## Align with Computer Engineering

Read [`docs/ce_serial_protocol.md`](docs/ce_serial_protocol.md) and share it with CE. Canonical telemetry is one compact JSON object per newline. Both the required `pedestrian_status` and `warning_light_status` values must use the documented enumerations; optional measurements are range-checked. `backend/protocol.py` also accepts common key aliases and a key-value compatibility format. Update `.env` aliases or the centralized `DEFAULT_ALIASES` mapping when CE shares its final `.ino` format.

The CE snippet in the protocol guide emits on a timed interval without `delay()`. Keep the local Arduino FSM in charge of both signal posts and buzzer before/independent of telemetry emission. Dashboard events and statuses are read-only; no command is sent to the crossing.

## Live demo checklist

1. Start the dashboard and confirm the link shows **DISCONNECTED** if the Arduino is absent; SQLite/CSV and simulator features should still be ready.
2. Connect the Uno by USB and select the discovered port; select the sketch's baud rate.
3. Confirm **LINK ACTIVE**, valid packet count, changing sensor readings, FSM, lamps/buzzer telemetry, and event rows.
4. Unplug/replug USB to show heartbeat timeout and automatic reconnect without interrupting the physical crossing logic.
5. Use the fixture or **Run check** for the offline Week 8 verification scenario; export CSV if a trial record is needed.

## Main files

```text
backend/config.py             .env/environment configuration
backend/protocol.py           frame parsing, aliases, validation
backend/monitor.py            serial discovery, reconnect, simulation, heartbeat
backend/storage.py            SQLite + atomic CSV event persistence
backend/main.py               FastAPI, REST, WebSocket, static frontend
frontend/src/App.tsx          Concept B live dashboard
frontend/src/styles.css       responsive dark industrial visual system
data/test_payloads.jsonl      replayable scenario fixture
docs/ce_serial_protocol.md    CE protocol and Arduino emission snippet
tests/                        parser, state, storage, configuration, and API tests
```
