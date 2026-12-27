<a href="https://datalayer.ai"><img alt="Datalayer" src="https://assets.datalayer.tech/datalayer-25.svg" height="22"/></a>

[![Become a Sponsor](https://img.shields.io/static/v1?label=Become%20a%20Sponsor&message=%E2%9D%A4&logo=GitHub&style=flat&color=1ABC9C)](https://github.com/sponsors/datalayer)
[![Github Actions Status](https://github.com/datalayer/jupyter-server-nbmodel/workflows/Build/badge.svg)](https://github.com/datalayer/jupyter-server-nbmodel/actions/workflows/build.yaml)

[![PyPI - Version](https://img.shields.io/pypi/v/jupyter-server-nbmodel?style=for-the-badge&logo=pypi&logoColor=white)](https://pypi.org/project/jupyter-server-nbmodel) [![Total PyPI downloads](https://img.shields.io/pepy/dt/jupyter-server-nbmodel?style=for-the-badge&logo=python&logoColor=white)](https://pepy.tech/project/jupyter-server-nbmodel) [![License](https://img.shields.io/badge/License-BSD_3--Clause-blue?style=for-the-badge&logo=open-source-initiative&logoColor=white)](https://opensource.org/licenses/BSD-3-Clause)

# 🪐 📄 Jupyter Server Nbmodel

[![Built and maintained by Datalayer](https://img.shields.io/badge/Built%20and%20maintained%20by-Datalayer%20%C2%B7%20datalayer.ai-1ABC9C?style=for-the-badge&logo=jupyter&logoColor=white&labelColor=0E7C6B)](https://datalayer.ai)

**Stop losing your outputs to session timeouts or network loss.**

Your cells run on the server, so a reload, a closed laptop or a dropped connection no longer
costs you an execution — and the outputs are still there when you come back.

📖 [Documentation](https://jupyter-server-nbmodel.datalayer.tech) &nbsp;·&nbsp; 🔀 [Output reconciliation](https://jupyter-server-nbmodel.datalayer.tech/output-reconciliation) &nbsp;·&nbsp; 💬 [Community](https://jupyter-server-nbmodel.datalayer.tech/community)

- **⚡ Durable execution** — a cell keeps running with no browser connected to it.
- **🖥️ Terminal-faithful outputs** — progress bars overwrite their line, as they should.
- **🤖 Agent ready** — a REST API to run cells and read outputs, so an agent works
  from the same Notebook you do.

[![HOT NEWS](https://img.shields.io/badge/%F0%9F%94%A5%20HOT%20NEWS-Managed%20MCP%20is%20live-E74C3C?style=for-the-badge&labelColor=922B21)](https://datalayer.ai)

**Your agent can now reach these Notebooks without running anything.** The Managed
Jupyter MCP Server, operated by Datalayer, is at **`https://mcp.datalayer.run/mcp`** — durable execution included, so a cell keeps running after the agent disconnects.

→ [**Managed Jupyter MCP Server**](https://datalayer.ai)

[![Claude Code plugin](https://img.shields.io/badge/%F0%9F%A4%96%20Claude%20Code-plugin%20available-8E44AD?style=for-the-badge&labelColor=5B2C6F)](https://github.com/datalayer/jupyter-mcp-server/tree/main/extensions/claude-plugin)
 
Claude Code connects with one command through
the [Datalayer plugin](https://github.com/datalayer/jupyter-mcp-server/tree/main/extensions/claude-plugin).

→ [**Datalayer plugin for Claude Code**](https://github.com/datalayer/jupyter-mcp-server/tree/main/extensions/claude-plugin)

---

**Free and open source, BSD 3-Clause** — install it in your own Jupyter, no account needed.
Built and maintained by [**Datalayer**](https://datalayer.ai), where the same durable execution powers always-on Notebooks that humans and AI agents work in together.

[![Install from PyPI](https://img.shields.io/badge/pip%20install-jupyter__server__nbmodel-306998?style=for-the-badge&logo=python&logoColor=white&labelColor=1E4064)](https://pypi.org/project/jupyter-server-nbmodel) [![Discover Datalayer](https://img.shields.io/badge/%E2%86%92%20Discover%20Datalayer-datalayer.ai-1ABC9C?style=for-the-badge&labelColor=0E7C6B)](https://datalayer.ai)

<p align="center">
  <img src="https://assets.datalayer.tech/jupyter-server-nbmodel/nbmodel.gif" alt="Jupyter Server Nbmodel Demo" width="800"/>
  <br>
  <em>Side-by-side comparison: Without jupyter_server_nbmodel (left), notebook execution stops when reloading the page; with jupyter_server_nbmodel (right), execution continues uninterrupted even after reload.</em>
</p>

A Jupyter Server extension to execute code from the server-side Nbmodel to keep your sessions and outputs active.

This extension is composed of a Python package named `jupyter_server_nbmodel`
for the server extension and a NPM package named `@datalayer/jupyter-server-nbmodel`
for the frontend extension. After installing the extension, run the snippet below in JupyterLab to try it.

```py
import time

for i in range(1, 1000):
    print(i)
    time.sleep(1)
```

Streaming outputs also work with `tqdm`, whose progress bar overwrites its line
instead of printing one line per update.

```py
from tqdm import tqdm  # Standard tqdm, not tqdm.notebook
import time

for i in tqdm(range(100)):
    time.sleep(0.1)  # Simulate long-running process
```

We are working to make it work with ipywidgets as well.

```py
from tqdm.notebook import tqdm
import time

for i in tqdm(range(100)):
    time.sleep(0.5)  # Simulate long-running process
```

## Requirements

- Jupyter Server `>=2.0.1,<3`.
- JupyterLab or Jupyter Notebook 7.
- Nothing else for live output sync: the extension hosts the shared notebooks itself, in
  [Loro](https://loro.dev) rooms. `jupyter-server-fileid` is used when it is installed, so
  that a room follows its notebook when it is renamed.
- With the Yjs backend (see below): `jupyter-collaboration`.

## Install

To install the extension for use in JupyterLab or Notebook 7, execute:

```bash
pip install "jupyter_server_nbmodel[lab]"
```

For API-only use:

```bash
pip install jupyter_server_nbmodel
```

## Collaboration backend: Loro or Yjs

The notebook a cell writes its outputs into is a shared document. Two backends hold it:

| | `loro` (default) | `yjs` |
| --- | --- | --- |
| Rooms hosted by | this extension | `jupyter-collaboration` (`jupyter_server_ydoc`), which must be installed |
| Install | `pip install jupyter_server_nbmodel` | `pip install "jupyter_server_nbmodel[yjs]"` |
| Room of a notebook | `PUT /api/loro/session/{path}` | `PUT /api/collaboration/session/{path}` |
| WebSocket | `/api/loro/ws/notebook/{roomId}` | `/api/collaboration/room/{format}:{type}:{fileId}` |

Loro is the default. To run with Yjs, set the flag, in any of these ways:

```bash
jupyter lab --Extension.collaboration_backend=yjs
JUPYTER_SERVER_NBMODEL_COLLABORATION_BACKEND=yjs jupyter lab
```

```python
# jupyter_server_config.py
c.Extension.collaboration_backend = "yjs"
```

With `yjs` everything behaves as before this flag existed; with `loro` the extension
does not need `jupyter-collaboration` at all.

### The Loro endpoints

- `PUT /api/loro/session/{path}` answers `{"roomId", "fileId"?, "format": "json", "type": "notebook"}`.
  `roomId` is the file id of `jupyter-server-fileid` when that extension runs (it is
  then also returned as `fileId`), else an id derived from the path, which changes when
  the notebook is renamed. `roomId` is the `document_id` of an execution request.
- `GET /api/loro/ws/notebook/{roomId}` is the room's WebSocket, speaking the
  [loro-sync](https://github.com/datalayer/loro-sync) protocol. It is authenticated like
  any Jupyter WebSocket (`?token=` or the login cookie). Who may write `contents`
  updates the room; who may only read them views it (the first frame says which).

### The notebook file

The `.ipynb` stays what every other tool reads. A room is loaded from it, and saved
back to it `loro_save_delay` seconds (1 by default) after the last change. A Loro
snapshot of the room is kept beside, in `loro_snapshot_dir` (by default a directory of
Jupyter's data directory, not the notebooks' folder): a client that reconnects after
the room left memory merges what it holds instead of duplicating it, and reopening a
notebook does not parse it again.

A file changed outside its room (git, an editor, a script) is merged into the room
cell by cell, by cell id: added cells are inserted, removed ones deleted, changed ones
updated in place, and what was typed in the room meanwhile stays. The room is never
replaced by the file. Open notebooks are checked every `loro_file_poll_interval`
seconds (1 by default), and again whenever they are saved.

### In JupyterLab

The server writes its backend to the page (`nbmodelCollaborationBackend`), and the
JupyterLab extension follows it.

With `loro`:

- A notebook opens on its room: `PUT /api/loro/session/{path}`, then the room's
  WebSocket. Its shared model is a `LoroNotebook` of
  [`@datalayer/nbmodel/jupyter`](https://github.com/datalayer/nbmodel/blob/main/docs/docs/jupyter.md),
  on which JupyterLab's notebook and cell models run unchanged. The content does not
  come through the contents API, and saving sends nothing: the server saves the room.
- The editor of a cell is bound to the cell's Loro text: what is typed is sent as text
  splices, and what the others type arrives as editor changes. Their carets and
  selections show in the editor, with their name and color.
- Undo and redo cover your own changes in the whole notebook, never what the others or
  the server wrote.
- A cell is executed by the server, which writes the outputs into the room: a stream
  grows in place for everyone.
- A connection the server lets view only gets a read-only notebook.
- Other files (text, Markdown) keep the contents API.

With `yjs` the extension steps aside: notebooks open as JupyterLab and
`jupyter-collaboration` open them.

The extension disables JupyterLab's `@jupyterlab/codemirror-extension:binding` and
registers the same editor extension (`shared-model-binding`) itself: it binds a Loro
cell with the Loro binding and any other shared model with JupyterLab's Yjs binding.

`jupyter-collaboration` is not needed with `loro`. If it is installed, its notebook
plugins (`@jupyter/docprovider-extension:ynotebook` and
`@jupyter/collaboration-extension:userEditorCursors`) cannot run beside the Loro
backend: the extension takes them out when it starts before them, and names in the
browser console the ones that were already active. Disable those with
`jupyter labextension disable <id>`.

### Settings

| Setting (`c.Extension.…`) | Default | |
| --- | --- | --- |
| `collaboration_backend` | `loro` | `loro` or `yjs` |
| `loro_snapshot_dir` | Jupyter data dir | Where the Loro snapshots are kept |
| `loro_save_delay` | `1.0` | Seconds of quiet before a room is saved to its file |
| `loro_file_poll_interval` | `1.0` | Seconds between checks of an open notebook's file; `0` checks at save only |
| `loro_output_flush_interval` | `0.016` | Least time between two updates carrying a running cell's outputs; `0` sends one per turn of the event loop |
| `loro_room_idle_timeout` | `60.0` | Seconds a room nobody is connected to stays in memory |

## Uninstall

To remove the extension, execute:

```bash
pip uninstall jupyter_server_nbmodel
```

## Troubleshoot

If you are seeing the frontend extension, but it is not working, check
that the server extension is enabled:

```bash
jupyter server extension list
```

If the server extension is installed and enabled, but you are not seeing
the frontend extension, check the frontend extension is installed:

```bash
jupyter labextension list
```

### Existing notebooks stop receiving live outputs

---

![Work in progress](https://img.shields.io/badge/%E2%9A%A0%EF%B8%8F-Work%20in%20progress-E67E22?style=for-the-badge&labelColor=A0522D)

Outputs are saved by the server and never appear in the notebook: the
collaborative history of that document carries updates the browser cannot
integrate.

[**Reconciliation**](https://jupyter-server-nbmodel.datalayer.tech/output-reconciliation) explains what was
found, what writes the outputs in each mode, and the `outputRecovery` setting that works around it.

---

## How does it works

### Generic case

Execution of a Python code snippet: `print("hello")`

```mermaid
sequenceDiagram
    actor Frontend; participant Shared Document; actor Server; participant ExecutionStack; actor Kernel
    Frontend->>Shared Document: [*] busy
    Frontend->>+Server: POST /api/kernels/<id>/execute
    Server->>+ExecutionStack: put() request into queue
    ExecutionStack->>Kernel: Execute request msg
    activate Kernel
    ExecutionStack-->>Server: Task uid
    Server-->>-Frontend: Returns task uid
    loop Running
        Kernel->>Server: stream / display_data / execute_result / error msg
        Server->>Shared Document: Add output
        Shared Document->>Frontend: Document update
    end
    loop While status is 202
        Frontend->>+Server: GET /api/kernels/<id>/requests/<uid>
        Server->>ExecutionStack: get() task result
        ExecutionStack-->>Server: outputs accumulated so far
        Server-->>-Frontend: Request status 202 & outputs snapshot
        Frontend->>Shared Document: Reconcile missing output updates
    end
    Kernel-->>Server: Execution reply
    Server->>Shared Document: [𝒏] idle
    Server-->>ExecutionStack: execution_count, status, outputs
    Shared Document->>Frontend: [𝒏] idle
    deactivate Kernel
    Frontend->>+Server: GET /api/kernels/<id>/requests/<uid>
    Server->>ExecutionStack: get() task result
    ExecutionStack-->>Server: execution_count, status, outputs
    Server-->>-Frontend: Status 200 & { execution_count, status, outputs }
```

### With input case

Execution of a Python code snippet: `input("Age:")`

```mermaid
sequenceDiagram
    actor Frontend; participant Shared Document; actor Server; participant ExecutionStack; actor Kernel
    Frontend->>Shared Document: [*] busy
    Frontend->>+Server: POST /api/kernels/<id>/execute
    Server->>+ExecutionStack: put() request into queue
    ExecutionStack->>Kernel: Execute request msg
    activate Kernel
    ExecutionStack-->>Server: Task uid
    Server-->>-Frontend: Returns task uid
    loop Running
        Kernel->>Server: stream / display_data / execute_result / error msg
        Server->>Shared Document: Add output
        Shared Document->>Frontend: Document update
    end
    loop While status is 202
        Frontend->>+Server: GET /api/kernels/<id>/requests/<uid>
        Server->>ExecutionStack: get() task result
        ExecutionStack-->>Server: null
        Server-->>-Frontend: Request status 202
    end
    Kernel->>ExecutionStack: Set pending input
    Frontend->>+Server: GET /api/kernels/<id>/requests/<uid>
    Server->>ExecutionStack: get() task result
    ExecutionStack-->>Server: Pending input
    Server-->>-Frontend: Status 300 & Pending input
    Frontend->>+Server: POST /api/kernels/<id>/input
    Server->>Kernel: Send input msg
    Server-->>-Frontend: Returns
    loop While status is 202
        Frontend->>+Server: GET /api/kernels/<id>/requests/<uid>
        Server->>ExecutionStack: get() task result
        ExecutionStack-->>Server: null
        Server-->>-Frontend: Request status 202
    end
    Kernel-->>Server: Execution reply
    Server->>Shared Document: [𝒏] idle
    Server-->>ExecutionStack: execution_count, status, outputs
    Shared Document->>Frontend: [𝒏] idle
    deactivate Kernel
    Frontend->>+Server: GET /api/kernels/<id>/requests/<uid>
    Server->>ExecutionStack: get() task result
    ExecutionStack-->>Server: execution_count, status, outputs
    Server-->>-Frontend: Status 200 & { execution_count, status, outputs }
```

---

![Note](https://img.shields.io/badge/%E2%84%B9%EF%B8%8F-Note-3498DB?style=for-the-badge&labelColor=1B5E8A)

The code snippet is always sent in the body of the POST `/api/kernels/<id>/execute`
request to avoid document model discrepancy; the document on the backend is only
eventually identical with the frontends (document updates are not instantaneous).

The `ExecutionStack` maintains an execution queue per kernel to ensure execution
order.

---

## Contributing

### Development install

Note: You will need NodeJS to build the extension package.

The `jlpm` command is JupyterLab's pinned version of
[yarn](https://yarnpkg.com/) that is installed with JupyterLab. You may use
`yarn` or `npm` in lieu of `jlpm` below.

```bash
# Clone the repo to your local environment
# Change directory to the jupyter_server_nbmodel directory
# Install package in development mode
pip install -e ".[test]"
# Link your development version of the extension with JupyterLab
jupyter labextension develop . --overwrite
# Server extension must be manually installed in develop mode
jupyter server extension enable jupyter_server_nbmodel
# Rebuild extension Typescript source after making changes
jlpm build
```

You can watch the source directory and run JupyterLab at the same time in different terminals to watch for changes in the extension's source and automatically rebuild the extension.

```bash
# Watch the source directory in one terminal, automatically rebuilding when needed
jlpm watch
# Run JupyterLab in another terminal
jupyter lab --autoreload
```

With the watch command running, every saved change will immediately be built locally and available in your running JupyterLab. Refresh JupyterLab to load the change in your browser (you may need to wait several seconds for the extension to be rebuilt).

By default, the `jlpm build` command generates the source maps for this extension to make it easier to debug using the browser dev tools. To also generate source maps for the JupyterLab core extensions, you can run the following command:

```bash
jupyter lab build --minimize=False
```

### Development uninstall

```bash
# Server extension must be manually disabled in develop mode
jupyter server extension disable jupyter_server_nbmodel
pip uninstall jupyter_server_nbmodel
```

In development mode, you will also need to remove the symlink created by `jupyter labextension develop`
command. To find its location, you can run `jupyter labextension list` to figure out where the `labextensions`
folder is located. Then you can remove the symlink named `jupyter-server-nbmodel` within that folder.

### Testing the extension

#### Server tests

This extension is using [Pytest](https://docs.pytest.org/) for Python code testing.

Install test dependencies (needed only once):

```sh
pip install -e ".[test]"
# Each time you install the Python package, you need to restore the front-end extension link
jupyter labextension develop . --overwrite
```

To execute them, run:

```sh
pytest
```

#### Frontend tests

This extension is using [Jest](https://jestjs.io/) for JavaScript code testing.

To execute them, execute:

```sh
jlpm
jlpm test
```

#### Integration tests

This extension uses [Playwright](https://playwright.dev/docs/intro) for the integration tests (aka user level tests).
More precisely, the JupyterLab helper [Galata](https://github.com/jupyterlab/jupyterlab/tree/master/galata) is used to handle testing the extension in JupyterLab.

More information are provided within the [ui-tests](./ui-tests/README.md) README.

### Manual testing

```bash
# Terminal 1.
# You can also invoke `make jupyter-server`
jupyter server --port 8888 --autoreload --ServerApp.disable_check_xsrf=True --IdentityProvider.token= --ServerApp.port_retries=0
```

```bash
# Terminal 2.
KERNEL=$(curl -X POST http://localhost:8888/api/kernels)
echo $KERNEL

KERNEL_ID=$(echo $KERNEL | jq --raw-output '.id')
echo $KERNEL_ID

RESPONSE=$(curl --include http://localhost:8888/api/kernels/$KERNEL_ID/execute -d "{ \"code\": \"print('1+1')\" }")
echo $RESPONSE

RESULT_PATH=$(echo $RESPONSE | grep -oP 'Location:\s*\K[^ ]+' | tr -d '\r\n')
echo $RESULT_PATH

URL="http://localhost:8888${RESULT_PATH}"
echo $URL

curl "$URL"
# {"status": "ok", "execution_count": 1, "outputs": "[{\"output_type\": \"stream\", \"name\": \"stdout\", \"text\": \"1+1\\n\"}]"}
```

### Running Tests

Install dependencies:

```bash
pip install -e ".[test]"
```

To run the python tests, use:

```bash
pytest

# To test a specific file
pytest jupyter_server_nbmodel/tests/test_handlers.py

# To run a specific test
pytest jupyter_server_nbmodel/tests/test_handlers.py -k "test_post_execute"
```

### Development uninstall

```bash
pip uninstall jupyter_server_nbmodel
```

### Packaging the extension

See [RELEASE](RELEASE.md)

---

<div align="center">

**If this project is helpful to you, please give us a ⭐️**

Made with ❤️ by [Datalayer](https://datalayer.ai)

<img src="https://assets.datalayer.tech/datalayer-25.svg" alt="Datalayer Logo" width="200"/>

</div>
