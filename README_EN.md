# eNSP-MCP

English | [简体中文](README.md)

Let an AI operate Huawei eNSP virtual network devices through the Model Context Protocol (MCP), with a local browser console for topology and terminal visibility.

![Python 3.11](https://img.shields.io/badge/Python-3.11-3776AB?logo=python&logoColor=white)
![MCP 2026-07-28](https://img.shields.io/badge/MCP-2026--07--28-2563EB)
![Platform Windows](https://img.shields.io/badge/platform-Windows-0078D4)
![License MIT](https://img.shields.io/badge/license-MIT-16A34A)

![eNSP-MCP demo: upload a topology file and inspect devices](docs/demo.gif)

*30-second demo: open the local console, upload a `.topo` file, devices auto-sync to the MCP registry, inspect a device, switch themes.*

## At a glance

| You want to… | Use… |
|---|---|
| Ask "show the routing table on R1" in plain language | `execute_cli` / `mcp_execute` over MCP |
| Push configuration to one or many devices | `push_config` / `multi_device_push_config` |
| See the lab without switching to eNSP | Topo Viewer at `http://127.0.0.1:18080/index.html` |
| Keep the AI grounded in the real topology | `get_topology_context` / `ensp://topology/current` + built-in prompts |

The server exposes **20 tools**, **2 resources**, and **2 prompts**. Uploaded topology data is the single source of truth for device names and console ports.

## Architecture

![eNSP-MCP architecture](docs/architecture.svg)

Your AI client talks MCP over stdio to the local server. The server drives eNSP devices over Telnet, serves the browser console and SSE stream on port `18080`, and keeps topology plus registry snapshots in local JSON files.

## Evaluation results

| Check | Scope | Result | Source |
|---|---|---:|---|
| Regression suite | Tool and parameter contracts, validation, topology parsing, console prompts, safety limits, stdio compatibility | **80 / 80 passed** | local suite (not published) · 2026-12-01 |
| Live MCP end-to-end | Handshake, catalogs, resources, prompts, topology discovery, per-device CLI, error paths | **43 / 43 passed** | stdio lab run · 2026-10-06 |
| Real device coverage | 4 eNSP devices × health, VRP version, IP interfaces, running config, invalid-command errors | **20 / 20 passed** | same lab run |
| Device inventory | 4 routers/switches discovered and registered on ports 2000–2003 | **4 / 4 online** | same lab run |
| MCP surface | Tools / resources / prompts exposed by the server | **20 / 2 / 2** | `ensp_mcp_server/server.py` |
| Protocol | MCP `2026-07-28` and legacy handshake | `2026-07-28` and `2025-11-25` verified over stdio | compatibility tests |
| Dependencies | Installed package compatibility in the test environment | **72 packages compatible** | `uv pip check` · 2026-12-01 |

> Device-dependent checks use stubs or a local simulator unless marked as a lab run. The 2026-10-06 lab run performed display queries, diagnostics, and invalid-command checks only — no persistent configuration or `save` was executed against hardware. The regression and lab scripts are kept locally and are not part of this repository.

## Features

- **MCP Server** — natural-language control of eNSP devices: CLI execution, configuration push, config save, running-config inspection, diagnostics, health checks, and topology sync.
- **Topo Viewer** — browser console for uploading `.topo` / `.xml` / `.json` files, generating `topology.json`, and syncing devices into the MCP registry.
- **Current topology context** — the AI reads the uploaded topology through `get_topology_context` or `ensp://topology/current` instead of guessing from local files.
- **Prompt layer** — built-in `ensp_ops_playbook` and `ensp_senior_network_engineer` prompts. Clients without MCP Prompt support can use the root [`prompts.md`](prompts.md) instead.

## Requirements

- Windows 10 or later (eNSP is Windows-only)
- [Huawei eNSP](https://support.huawei.com/enterprise/zh/tool/ensp-TL1000000015) installed and running
- Python 3.11–3.13 (the local test environment is pinned to 3.11.6)
- An MCP-capable AI client (Claude Desktop, Claude Code, Cursor, Trae, …)

## Installation

The test environment uses Python 3.11.6, FastMCP 4.0.11, MCP SDK 2.3.0, and uv 0.12.23. The service supports MCP `2026-07-28` and older handshake versions over stdio, with the names and parameters of its 20 tools, 2 resources, and 2 prompts kept compatible.

Dependencies are declared in `pyproject.toml` and pinned in `uv.lock`; `requirements.txt` lists the same direct runtime dependencies. The virtual environment is not included in the repository.

### Create the environment

On a clean checkout with uv installed:

```powershell
uv sync --locked
uv run --locked python -m ensp_mcp_server.server
```

`uv sync --locked` creates or updates `.venv` from `.python-version`, `pyproject.toml`, and `uv.lock`. Point your MCP client at `.venv\Scripts\python.exe`. To install uv, see the [official guide](https://docs.astral.sh/uv/getting-started/installation/).

### Verify the installation

```powershell
uv pip check --python .venv/Scripts/python.exe
```

This checks installed package compatibility only and does not touch eNSP devices. The local regression suite is maintained outside this repository and is not published.

## Connect an MCP client

### Claude Code

```bash
claude mcp add ensp-ai -- E:\PATH\.venv\Scripts\python.exe -m ensp_mcp_server.server
```

Or add the server manually to `~/.claude.json` under `mcpServers`:

```json
{
  "ensp-ai": {
    "command": "E:\\PATH\\.venv\\Scripts\\python.exe",
    "args": ["-m", "ensp_mcp_server.server"],
    "cwd": "E:\\PATH"
  }
}
```

### Claude Desktop

Edit `%APPDATA%\Claude\claude_desktop_config.json`:

```json
{
  "mcpServers": {
    "ensp-ai": {
      "command": "E:\\PATH\\.venv\\Scripts\\python.exe",
      "args": ["-m", "ensp_mcp_server.server"],
      "cwd": "E:\\PATH"
    }
  }
}
```

### Cursor and Trae

Add the same stdio server in the client's MCP settings. Use the client's own schema for the working directory; the JSON above is the shape accepted by Claude Desktop. Replace `E:\PATH` with your actual repository path. Using the project `.venv` interpreter is recommended over a system Python.

## Usage

### 1. Start eNSP and its devices

Open your topology in eNSP, start every device, and wait for initialization to finish.

### 2. Register devices

**Auto-discovery (classic):** ask the AI to run `auto_discover`. It scans eNSP process ports and registers all CLI devices.

**Manual registration:** right-click a device in eNSP → Settings → view the console port, then ask the AI to run:

```text
register_device(name="R1", port=2000)
```

**Topology upload (recommended):** upload a `.topo` file in the web UI. The page generates `topology.json` and syncs every topology device into the MCP registry automatically.

### 3. Start working

Connect your MCP client (Trae, Cursor, Lingma, or any MCP-capable IDE) and talk to the AI in natural language:

```text
"Show me the routing table on R1"
"Configure OSPF on R1 and R2"
"Run a health check on every device"
"Check whether each device's configuration matches the uploaded topology"
```

If your client supports MCP Prompts, enable `ensp_ops_playbook` and `ensp_senior_network_engineer`. Otherwise, paste the contents of [`prompts.md`](prompts.md) into the client's custom instructions.

## Topo Viewer

A browser console that turns an eNSP topology file into a live device inventory and terminal view, and keeps the AI in sync with the current topology.

### Start

```powershell
cd E:\PATH
uv run --locked python -m ensp_mcp_server.server
```

Then open:

```text
http://127.0.0.1:18080/index.html
```

The AI reads the generated `topology.json` through `get_topology_context` or `ensp://topology/current` instead of searching local `.topo` files first.

### Capabilities

- Upload `.topo` / `.xml` / `.json` topology files
- Generate and persist `topology.json`
- Auto-sync topology devices into the MCP registry
- Device inventory with model, console port, and live status
- Terminal panel showing connections, commands, and device echo
- MCP transaction log with high-level tool calls and errors
- Topology re-sync and one-click clear
- Dark / light themes: follows the system setting by default and remembers a manual choice
- Adjustable terminal font size
- Draggable log pane height and layout tuning for medium-width or zoomed desktops

### Data flow

```text
Upload .topo --> browser parse/submit --> POST /api/topology --> topology.json on disk
                                                                    |
                                        AI reads via get_topology_context / ensp://topology/current
```

> The only front-end entry point is `http://127.0.0.1:18080/index.html`, served from `index.html` in the repository root.

## MCP tools

### Device management

| Tool | Description |
|---|---|
| `register_device` | Register an eNSP device (name + port) |
| `unregister_device` | Remove a registered device |
| `list_devices` | List all registered devices |
| `auto_discover` | Discover and register eNSP devices automatically |
| `sync_topology_devices` | Sync devices from the current `topology.json` into the registry |

### CLI and configuration

| Tool | Description |
|---|---|
| `execute_cli` | Execute a single query/display command |
| `mcp_execute` | Execute a command by topology-synced device name |
| `push_config` | Enter system view and push commands one by one; stops on error and reports unexecuted commands |
| `mcp_push_config` | Push configuration by topology-synced device name |
| `multi_device_push_config` | Validate every batch first, then push in order; stops later devices on error |
| `save_config` | Handle Y/N and default filenames; succeeds only after the save confirmation and final prompt |
| `get_running_config` | Read the running configuration (section filtering requires VRP support; omit `section` for the full config) |

Configuration batches validate every device and command before execution. Single- and multi-device batches stop on rejection, timeout, or connection error and report confirmed, failed/unconfirmed, and unexecuted parts; applied configuration is never rolled back automatically. Device names and commands must be non-empty single-line strings, and command lists must not be empty.

Device names are matched with `casefold` for registration, resolution, and removal. Re-registering the same name updates the existing entry and keeps its credentials; topology sync and auto-discovery avoid creating names that differ only by case.

Manual registration accepts console ports 1–65535. Non-zero console ports in a topology must be unique; multiple PCs/Clients/Servers may use port 0 to indicate no CLI. Invalid uploads or syncs are rejected before the registry is modified; an explicit `devices: []` is a valid empty topology. Snapshot, registry, and sync-manifest writes use atomic file replacement and restore the prior state on failure.

### Diagnostics

| Tool | Description |
|---|---|
| `ping_from_device` | Run Ping from a device |
| `traceroute_from_device` | Run Traceroute from a device |
| `health_check` | Single-device health check (TCP + CLI) |
| `mcp_health_check` | Health check by topology-synced device name |
| `multi_health_check` | Batch health check |

### Topology discovery

| Tool | Description |
|---|---|
| `discover_topology` | Parse an eNSP `.topo` file or read the uploaded `topology.json` |
| `find_topo_files` | Search local `.topo` files; the current webpage topology is reported first |
| `get_topology_context` | Return a summary of the currently uploaded topology |

## MCP resources

| Resource URI | Description |
|---|---|
| `ensp://topology/current` | Context of the current uploaded topology |
| `ensp://devices/registered` | Current device registry |

## MCP prompts

| Prompt | Description |
|---|---|
| `ensp_ops_playbook` | Topology-first operating rules: read the uploaded topology before acting |
| `ensp_senior_network_engineer` | Senior network engineer role: planning, configuration, verification, troubleshooting |

Clients without MCP Prompt support can copy the prompts from [`prompts.md`](prompts.md) into custom instructions.

## Project structure

```text
eNSP-MCP/
├── .python-version            # Default Python 3.11.6
├── requirements.txt           # Direct runtime dependencies
├── pyproject.toml             # Python and dependency declarations
├── uv.lock                    # uv lockfile
├── README.md                  # Chinese documentation
├── README_EN.md               # English documentation
├── index.html                 # Single front-end entry point
├── topo-viewer.css            # Web UI styles
├── topo-viewer.js             # Web UI logic
├── prompts.md                 # Ready-to-paste role prompts
├── docs/
│   ├── architecture.svg       # Architecture diagram
│   └── demo.gif               # UI demo
└── ensp_mcp_server/           # MCP server package
    ├── __init__.py
    ├── server.py              # MCP entrypoint and tool registration
    ├── web_ui.py              # Local web UI server
    ├── runtime.py             # Runtime events / SSE
    ├── topology_context.py    # Current topology context and resources
    ├── prompts.py             # eNSP operation prompt templates
    ├── config.py              # Configuration and device registry
    ├── console.py             # Telnet console connection
    ├── exceptions.py          # Custom exceptions
    ├── validation.py          # Tool argument and topology validation
    └── tools/
        ├── cli.py             # CLI execution and configuration tools
        └── topology.py        # Topology discovery and file handling
```

## Environment variables (optional)

| Variable | Description | Default |
|---|---|---|
| `ENSP_LOG_LEVEL` | Log level | `WARNING` |

The server does not read `ENSP_USERNAME` / `ENSP_PASSWORD`. The `username` and `password` parameters on registration and sync tools are stored as device metadata only; automatic console login with those credentials is not implemented.

Runtime files (`devices.json`, `topology.json`, `topology_registry.json`) are written to the repository root and are listed in `.gitignore`. Credentials, if provided, are stored as plaintext in local JSON — do not commit these files.

## License

MIT
