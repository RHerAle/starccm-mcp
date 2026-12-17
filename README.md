# starccm-mcp

<!-- mcp-name: io.github.RHerAle/starccm-mcp -->

An unofficial [MCP](https://modelcontextprotocol.io) server for **Simcenter STAR-CCM+**. It lets an AI assistant
such as Claude Code, Claude Desktop or any other MCP client:

- **read a `.sim` file without STAR-CCM+ and without a licence**: version, mesh size, regions, boundary
  conditions with their values, global parameters, physics models, reports, stopping criteria and the full
  history of every monitor;
- **compare two `.sim` files**: which parameters, conditions, models and settings change between two cases;
- **read solver logs**: the iteration table, AMG divergences, reversed flow, limited cells and stopping
  criteria, with licence keys masked;
- **search the documentation of your own installation**, including the user guide and the Java API reference,
  so macros are written against methods that exist;
- **read the reports and run Java macros on a running simulation**, through a batch client, with guard rails;
- **work without the screen**: open a `.sim` on a server with no window, run long macros in the background and
  get scenes and plots as images, also with the computer locked.

It was written by a student who needed to understand someone else's `.sim` at midnight without a licence
seat free. If you have ever had to guess why a case diverged or what a teammate set on a boundary, this is
for you.

> Not affiliated with, endorsed by or supported by Siemens. Simcenter and STAR-CCM+ are trademarks of
> Siemens Digital Industries Software. This repository contains no Siemens code or documentation: the
> documentation tools read the files of *your* local installation.

**[User guide](https://github.com/RHerAle/starccm-mcp/blob/main/docs/guide.md)**: what to ask your assistant, every tool with its parameters, complete examples and
what to do when something fails.

## Tools

| Tool | What it does | Needs STAR-CCM+ installed |
|---|---|---|
| `starccm_sim_overview` | Version, iteration, mesh size, regions, continua and models, parameters, reports, monitors, stopping criteria and save history | no |
| `starccm_sim_parameters` | Global parameters with definition, value and units | no |
| `starccm_sim_boundaries` | Boundary types, options and active values (for example Mach `${Minlet}` = 0.8) | no¹ |
| `starccm_sim_monitors` | List of monitors, or the stored history of one (residuals, CD, CL…), raw and, for residuals with automatic normalization, normalized as in the Residuals plot | no |
| `starccm_sim_find` / `starccm_sim_object` | Find any object and show all its settings with references resolved | no |
| `starccm_sim_compare` | What changes between two `.sim` files: settings, parameters, and objects that only one of them has. Results, scenes and mesh are counted apart | no¹ |
| `starccm_log_summary` / `starccm_log_tail` | Iteration table, grouped solver events, filtered tail | no |
| `starccm_docs_search` / `starccm_docs_page` | Full-text search of the local user guide | yes |
| `starccm_api_lookup` | Classes, inheritance and exact method signatures from the local Java API reference | yes |
| `starccm_session_list` | Running servers: port, clients and open simulation (Windows) | no |
| `starccm_session_info` | Read-only snapshot of a running simulation | yes |
| `starccm_session_reports` | Values of the reports of a running simulation, without writing a macro | yes |
| `starccm_run_macro` | Run a checked Java macro on a running simulation, waiting for it or in the background | yes |
| `starccm_image` | Render a scene or a plot to PNG | yes |
| `starccm_server_start` / `starccm_server_stop` | Open a `.sim` on a server without a GUI, and close it | yes |
| `starccm_job_list` / `starccm_job_status` / `starccm_job_cancel` | List and follow background macros and servers, and cancel a macro | yes |
| `starccm_job_clean` | Delete the folders of old jobs | no |

¹ Option names, such as `Components` instead of `index 1`, are looked up in the local Java API reference when it is installed. An index the reference gives no value for stays as `index N`.

## Install

You need Python 3.10 or newer. The `.sim` and log tools are plain Python and run anywhere. The session tools
(`starccm_session_*`, `starccm_run_macro`, `starccm_image`, `starccm_server_*` and `starccm_job_*`) are
Windows-only for now. Some of the tools need STAR-CCM+ on the same computer, as the table says.

### With one command

With [uv](https://docs.astral.sh/uv/getting-started/installation/) installed, `uvx` downloads the server from
[PyPI](https://pypi.org/project/starccm-mcp/) and runs it. For **Claude Code**:

```bash
claude mcp add starccm -- uvx starccm-mcp
```

For **Claude Desktop**, in `claude_desktop_config.json`:

```json
{
  "mcpServers": {
    "starccm": { "command": "uvx", "args": ["starccm-mcp"] }
  }
}
```

To update, run `uvx starccm-mcp@latest` once, close it with Ctrl+C and restart your client.

### From a clone

```bash
git clone https://github.com/RHerAle/starccm-mcp
cd starccm-mcp
python -m venv .venv
.venv\Scripts\pip install -e .
claude mcp add starccm -- C:\path\to\starccm-mcp\.venv\Scripts\starccm-mcp.exe
```

In Claude Desktop, the `command` is that same `starccm-mcp.exe`, with no `args`. To update, `git pull` and restart your
client.

### Check that it works

Restart your client and ask: "What is in `C:\cases\wing.sim`?", with the path of one of your files.

The installation is found under `C:\Program Files\Siemens\*\STAR-CCM+*`. If yours is somewhere else, set
`STARCCM_HOME` to the folder that contains `star\` and `doc\`.

## Working without the GUI

`starccm_server_start` takes the place of File > Load. It has three licence modes:

| `licence` | What it starts | What you can do |
|---|---|---|
| `readonly` (default) | `-readonly`: no licence is used, but the licence server has to be reachable | Read the setup of the simulation and the last value of the monitored reports. STAR-CCM+ refuses to run reports, render images or change anything |
| `power` | `-power`: a Power Session | Everything |
| `default` | the normal licence | Everything |

For **Power on Demand**, define the two environment variables that the user guide describes ("Controlling the
Default Behavior of Power on Demand Licensing") and restart your MCP client: `CDLMD_LICENSE_FILE` with the
licence server and `LM_PROJECT` with your key. STAR-CCM+ reads them by itself. No tool takes a key as an
argument, and you should never paste one in a chat.

Macros and servers started this way are *jobs*. Each one is a folder in `~/.starccm-mcp/jobs` (or
`STARCCM_MCP_JOBS`) with its masked log, its result and, for `starccm_image`, the picture. It goes on if the MCP
call is cut or the MCP server ends, unless the MCP client ends every process that it started. A relative
`java.io.File` in a macro starts at that folder, so use absolute paths.

Job folders stay until `starccm_job_clean` is called. It deletes those without activity for 30 days, or the days
you say, and keeps running jobs, the macros of an open server and any folder with a file that a macro wrote there.

With 2502 on Windows, a server started this way listens on every network interface of the computer, not only on
`localhost`. If others can reach your computer, check that your firewall blocks ports 47827 and up.

## Safety

- **The `starccm_sim_*` tools only open `.sim` files for reading.** `starccm_server_start` opens the file in
  STAR-CCM+ itself, and a macro with `saveState` can overwrite it: open a copy if you want to keep the original.
- **Licence data is masked.** STAR-CCM+ puts the Power-on-Demand key and the licence server on the command
  line of every server process, and logs can repeat them. Log text and macro output are masked by
  `masking.py` as a whole, before any filtering or truncation; process command lines are never returned. The
  `log.txt` of a job is masked line by line when it is written, and again as a whole when a tool returns it.
  The masking works by patterns, so treat it as a strong safeguard, not a guarantee.
- **The log tools read any text file you point them at.** They are meant for STAR-CCM+ logs; the path is
  not restricted.
- **Macros are checked before they run, but the check is not a sandbox.** It reads the source with
  patterns to catch an assistant's mistakes before they reach your live session. A macro that runs has your
  full rights and the server's: it can write files, open connections or check out licences. Never run a
  macro you do not trust. The rules come from a real accident: a "read-only" macro that called getters by
  reflection reached unloaded 3D-CAD sketches on a parallel server. The server died with
  `Non-recoverable ... isSerialCritical` and took the open simulation with it.
  - Refused: Java reflection, class loading, `System.exit` and `System.getenv`, `Runtime` and processes,
    network classes and script engines.
  - Refused unless `allow_risky=True`: 3D-CAD access, `saveState`, deleting or clearing objects and data,
    closing the simulation or loading another one, running the solver, meshing and writing files. The assistant should only set
    it after you agree to that specific action.
  - Known limits: the patterns look at names, not types, so they can be evaded (for example by storing the
    simulation or a `Class` object in another variable first), file writes through STAR-CCM+'s own APIs are
    only partly recognised, and Java has more ways to reach the outside than any list can name.
  - `expected_sim` is checked on the server by a first macro, which disconnects if another simulation is open, so
    yours does not run. If that first macro does not compile, yours runs anyway (it does compile with 2502, the
    only version tested). `starccm_run_macro` then returns an error that says so; for a background macro, the `hint` of
    `starccm_job_status` does once it ends.
  - On a timeout, only the batch client is killed. The server and your GUI keep running.
- **Macros do not auto-save.** A batch client that ends normally asks the server to auto-save, which can leave a
  `name@iteration.sim` next to your file, and closes the server if nobody else is connected. Every macro here
  runs with `-noexit` and a last macro that disconnects, which avoids both.
- **Licences.** `starccm_server_start` with `licence` set to `power` or `default` uses a licence, and keeps it until
  `starccm_server_stop`. `starccm_session_info`, `starccm_session_reports`, `starccm_run_macro` and `starccm_image`
  start a batch client that connects to a server already running. In the output of the 45 batch clients checked with 2502, the word
  "licence" or "license" does not appear.
- **Only its own servers are closed.** `starccm_server_stop` never touches the ones you opened. Each job has a small
  process that watches it; if that one dies, the server is still recognised by its process id and start time, and
  can be closed. Unless `discard_changes=True`, the tool refuses in two cases: a window or a macro on the same
  computer is connected, or, on a server that is not read-only, the output of the last macro did not end with a
  save. STAR-CCM+ 2502 marks a simulation as modified as soon as a client connects, so the tool cannot tell about
  changes made after that save without printing anything, or from a window that has already disconnected.
- The MCP server makes no network connections of its own. What a macro does once it runs is up to the macro.

## How the `.sim` reader works

Siemens does not document the format. This is what was observed on files saved by STAR-CCM+ 2502 (20.02):

- The first line is a dict with `'StatePosition': N`.
- From byte N to the end of the file, each line is one object written as a Python-like dict, and object
  `r` sits on line `r + 2`.
- Integers with an `L` suffix are Java longs: references to other objects, and also some counts and offsets
  (`CellCount`, `dataKey`, `ObjectId`), which the reader tells apart by the name of the field. Its list of names was
  checked on 122 files, from 2020.2.1 to 2510. Integers without the suffix (`NumberSamples`, `MaxCycles`, `Selected`)
  are plain values, even when they equal a record number, and the reader never follows them. Checked on files
  from 2021.1.1, 2210, 2502 and 2510.
- The boundary type sits under `StageableConditionType.BoundaryType` in files from 2310, 2502 and 2510, and
  directly on the Boundary record in files from 2020.2.1, 2021.1.1 and 2210. The reader handles both layouts.
- Monitor histories are `MasterArray<Float8>` records. Their `dataKey` is the absolute byte offset of a
  one-line header followed by little-endian doubles.
- In files from 2502 and 2510 a monitor reaches its y history through `MultiYAxisData`, a `YAxisValues` record
  whose keys are labels (`YAxisData` in the files checked). The 2310 files checked also have `MultiYAxisData`, with
  no keys and no stored samples. Files from 2021.1.1 and 2210 have no `MultiYAxisData`: the monitor's own
  `YAxisData` points at the array. The reader handles both layouts and labels the old one `YAxisData` too.
- Monitor values in the file (`CurrentValue` and the histories) are raw. With automatic normalization,
  STAR-CCM+ divides them by the `NormalizationFactor` of the `MonitorNormalizationAutoType` record that
  `NormalizeFactor` points at. That is what the Residuals plot and `PlotableMonitor.getAllYValues()` show.
  Checked against a running 2502 session: 5 residual monitors, 9 samples each, equal to within 3e-16. The
  reader only uses the factor once `MaxProbedSamples` reaches `NormalizationIndex`, because a 2210 file with no
  stored samples had `MaxProbedSamples` 0 and a factor of 1.0. Manual normalization is labelled but not
  applied, because it has not been checked.

Only the object state is parsed, never the mesh or the solution arrays. On the author's machine, a 253 MB
`.sim` with 1.6 MB of object state opens in about 0.6 s, and a 14 MB one with 2.5 MB of state in about 1.4 s.

## Status and limitations

- Tested with STAR-CCM+ **2502 (20.02.008)** on Windows 11. The `.sim` reader has also been run on files saved
  with 2021.1.1, 2210 and 2510. Other versions are untested; reports are welcome.
- `starccm_sim_compare` was checked on pairs of files saved by 2502 whose differences were known. Between files of
  different versions (2210 and 2502, 2502 and 2510) it works, but it also lists what only one of the versions writes.
- `starccm_session_reports` was checked with a licence on one converged simulation: its 42 reports, 19 of them without a
  monitor, equal the ones that a macro had recorded when it was solved. On a read-only server, the last values of 23
  monitored reports were also equal. While the solver was iterating, STAR-CCM+ refused the request because the server was
  busy, and the tool returned that error: ask again when it stops.
- Solution fields stored in the `.sim`, such as density on a boundary, are not exposed yet.
- An expression's stored value is the last one STAR-CCM+ evaluated; the definition is always current.
- The session list reads the open simulation from the GUI window title, and a window with several simulations
  shows only one. Use `starccm_session_info` to be sure.
- Cancelling a macro, or a timeout, does not stop a solver that the macro started.
- Remeshing from a macro after a 3D-CAD parameter change killed a 2502 server opened from the GUI twice (the first
  macro remesh after loading). On servers opened with `starccm_server_start`, the same two files remeshed without
  problems, with 6 processes. The cause of the crash is not known.

## Development

```bash
.venv\Scripts\pip install -e ".[test]"
.venv\Scripts\python -m pytest
```

The tests build a tiny synthetic `.sim` and a synthetic log, so they need neither STAR-CCM+ nor real files. GitHub runs
them on Linux and Windows for every pull request.

`.github/workflows/release.yml` publishes a version on PyPI and in the MCP registry when its tag is pushed.
[`docs/releasing.md`](https://github.com/RHerAle/starccm-mcp/blob/main/docs/releasing.md) has the steps.

## En español

Servidor MCP no oficial para STAR-CCM+. Lee un `.sim` sin abrir STAR-CCM+ ni gastar licencia: contornos con
sus valores, parámetros, modelos, criterios de parada e historial de los monitores. Compara dos `.sim` y dice qué
cambia entre ellos. También lee el log y busca en el manual y el javadoc de tu propia instalación. Con una simulación
abierta, da los valores de los informes, saca imágenes y lanza macros, con comprobaciones para evitar errores que la
tumben (no son un sandbox). Y puede abrir él mismo un `.sim` sin ventana y dejar un cálculo largo en segundo plano.

No hay que aprenderse las herramientas: se le pide al asistente en castellano y él elige. Por ejemplo:

- «¿Qué modelos y condiciones de contorno tiene `C:\casos\ala.sim`?»
- «¿Qué cambia entre `ala_a.sim` y `ala_b.sim`?»
- «Abre `ala.sim` en solo lectura y dime los valores de los informes»
- «¿Por qué ha divergido? El log es `C:\casos\ala.log`»

Para instalarlo en Claude Code, con [uv](https://docs.astral.sh/uv/getting-started/installation/) instalado:

```bash
claude mcp add starccm -- uvx starccm-mcp
```

La [guía de uso](https://github.com/RHerAle/starccm-mcp/blob/main/docs/guide.md), en inglés, explica cada herramienta con sus parámetros y trae ejemplos completos. Licencia
GPL-3.0-only: si lo redistribuyes, modificado o no, tu versión debe seguir siendo GPL, conservar la atribución
a este proyecto en sus avisos legales y, si está modificada, indicarlo (detalles en `NOTICE`).

## Licence

© 2026 RHerAle. Code under GPL-3.0-only ([`LICENSE`](https://github.com/RHerAle/starccm-mcp/blob/main/LICENSE)), with additional terms under section 7 of the
GPL ([`NOTICE`](https://github.com/RHerAle/starccm-mcp/blob/main/NOTICE)): every copy and every modified version must keep the author attribution in its
legal notices, and a modified version must be marked as different from the original and must not be
presented as the original.

## Forks and variants

If you publish a variant, please make it a GitHub fork and add it to [`VARIANTS.md`](https://github.com/RHerAle/starccm-mcp/blob/main/VARIANTS.md) with a pull
request, so other users can find it. This is a request, not a licence condition.

## Contributing

Pull requests are welcome, with no agreement to sign: contributions are licensed under the same terms as
the project, and each commit carries a `Signed-off-by` line (`git commit -s`). See
[`CONTRIBUTING.md`](https://github.com/RHerAle/starccm-mcp/blob/main/CONTRIBUTING.md).
