# User guide

What each tool does, what to ask for and what comes back. To install the server, see the [README](../README.md#install).

You do not call the tools yourself. You ask your assistant in plain words, in any language, and it chooses the
tool. Three things help it:

- **Give full paths**: `C:\cases\wing.sim`, not "my wing case".
- **Say what may change.** "Look, do not change anything" or "you can save it as `wing_v2.sim`". The assistant has
  to ask you before it opens a server with a licence or runs a macro that saves, deletes, iterates or meshes.
- **Name the simulation**, when several are open.

The names and figures of the examples are invented.

- [What to ask](#what-to-ask)
- [Reading `.sim` files](#reading-sim-files): [overview](#starccm_sim_overview) ·
  [parameters](#starccm_sim_parameters) · [boundaries](#starccm_sim_boundaries) · [monitors](#starccm_sim_monitors) ·
  [find](#starccm_sim_find) · [object](#starccm_sim_object) · [compare](#starccm_sim_compare)
- [Reading logs](#reading-logs): [summary](#starccm_log_summary) · [tail](#starccm_log_tail)
- [Searching the documentation](#searching-the-documentation): [search](#starccm_docs_search) ·
  [page](#starccm_docs_page) · [API](#starccm_api_lookup)
- [Working with a running simulation](#working-with-a-running-simulation): [list](#starccm_session_list) ·
  [info](#starccm_session_info) · [reports](#starccm_session_reports) · [macro](#starccm_run_macro) ·
  [image](#starccm_image)
- [Opening and closing servers](#opening-and-closing-servers): [start](#starccm_server_start) ·
  [stop](#starccm_server_stop)
- [Background jobs](#background-jobs): [list](#starccm_job_list) · [status](#starccm_job_status) ·
  [cancel](#starccm_job_cancel) · [clean](#starccm_job_clean)
- [Complete examples](#complete-examples)
- [When something fails](#when-something-fails)

## What to ask

| You say | Tools it uses | Licence |
|---|---|---|
| "What is in `C:\cases\wing.sim`? Which models and boundary conditions?" | `sim_overview`, `sim_boundaries` | no |
| "What changes between `wing_a.sim` and `wing_b.sim`?" | `sim_compare` | no |
| "Has the drag converged in `wing.sim`? Give me its last 200 values" | `sim_monitors` | no |
| "Why did this run diverge? The log is `C:\cases\run.log`" | `log_summary`, `log_tail` | no |
| "How does the manual recommend setting up a pressure outlet with backflow?" | `docs_search`, `docs_page` | no |
| "Which simulations do I have open?" | `session_list`, `session_info` | no |
| "Open `wing.sim` without a window and read me the reports" | `server_start`, `session_reports` | no, with `readonly` |
| "Change the angle to 4 degrees, run 500 iterations and save as `wing_4.sim`" | `server_start`, `run_macro`, `job_status` | yes |
| "Send me a picture of the pressure scene" | `image` | yes |

(The names of the tools start with `starccm_`.)

## Reading `.sim` files

These tools read the file from disk. They need neither STAR-CCM+ nor a licence, never modify the file and work on any
system. In all of them `path` is the absolute path of the `.sim`.

The file holds what was saved. If the simulation is open and has unsaved changes, use the tools for a
[running simulation](#working-with-a-running-simulation).

### `starccm_sim_overview`

The place to start: version that saved the file, current iteration, cells of the volume mesh, regions, physics models,
names of the parameters, reports, monitors, mesh operations and scenes, stopping criteria with their limits, and the last
saves.

| Parameter | Default | |
|---|---|---|
| `path` | | |
| `history` | 5 | Entries of the save history (0 to 50) |

### `starccm_sim_parameters`

Global parameters, each with its expression (`definition`), stored value and units. The value of an expression is the last
one that STAR-CCM+ evaluated, so it can be stale; the expression is always the current one.

| Parameter | Default | |
|---|---|---|
| `path` | | |

### `starccm_sim_boundaries`

Type, options and values of each boundary.

| Parameter | Default | |
|---|---|---|
| `path` | | |
| `region` | all | Only the boundaries of this region |
| `name` | all | Only the boundary with this name |

```json
{"region": "fluid", "name": "inlet", "type": "FreeStreamBoundary", "record": 4,
 "options_selected_index": {"FlowDirectionOption": 1}, "options": {"FlowDirectionOption": "Components"},
 "values": {"MachNumberProfile": {"method": "ConstantScalarProfileMethod", "value": 0.7, "units": "", "definition": "${M}"}}}
```

The file stores options as indices (`options_selected_index`). `options` gives their names when STAR-CCM+ and its Java API
reference are installed on the computer, and `index N` otherwise.

### `starccm_sim_monitors`

Without `name`, the list of monitors. With `name`, its stored history.

| Parameter | Default | |
|---|---|---|
| `path` | | |
| `name` | list all | Monitor, for example `CD Monitor` or `Continuity` |
| `last` | 20 | How many of the last samples (up to 5000) |
| `stride` | 1 | Take one of every N samples; the last one always comes |

- `x` is the iteration or the time, and `y_raw` the value as stored. Raw values are in SI units: in a 2502 file, a report
  shown in degrees was stored in radians.
- For a residual with automatic normalization, `y_normalized` has the values of the Residuals plot. Compare that one with
  the plot, not the raw one.

### `starccm_sim_find`

Looks for objects and returns their record numbers, for `starccm_sim_object`.

| Parameter | Default | |
|---|---|---|
| `path` | | |
| `pattern` | | Regular expression, case-insensitive: `^CD$`, `Report$` |
| `where` | `name` | `name`, `class` or `text` (the whole raw record) |
| `limit`, `offset` | 30, 0 | Page of results |

### `starccm_sim_object`

All the settings of one object: a report, a mesh operation, a solver, a physics model. References are resolved: quantities
come with value, units and expression.

| Parameter | Default | |
|---|---|---|
| `path` | | |
| `record` | | Number from `starccm_sim_find` |
| `name` | | Exact name, instead of `record`. If several objects have it, the answer lists them |
| `depth` | 1 | Levels of referenced objects to expand (0 to 4) |

### `starccm_sim_compare`

What changes between two `.sim` files. Useful to check that two cases of a sweep differ only in what they should, to
find out what a teammate touched, or to know what separates a case that converges from one that does not.

| Parameter | Default | |
|---|---|---|
| `path_a`, `path_b` | | The two files |
| `pattern` | all | Only the rows whose object or setting match, for example `RegionManager` or `Solver` |
| `show_all` | `false` | Also the differences that `not_shown` counts |
| `limit`, `offset` | 60, 0 | Page of each list; `has_more` says if there is another |

```json
{"total": {"changed": 1, "recalculated": 1, "only_in_a": 0, "only_in_b": 1},
 "changed": [{"object": "GlobalParameterManager > Speed", "class": "ScalarPhysicalQuantity", "setting": "value",
              "a": {"value": 50.0, "units": "m/s"}, "b": {"value": 60.0, "units": "m/s"}, "record_a": 4, "record_b": 4}],
 "recalculated": [{"object": "RegionManager > Air > inlet > VelocityProfile", "definition": "${Speed}",
                   "units": "m/s", "a": 50.0, "b": 60.0}],
 "only_in_b": [{"object": "ContinuumManager > Physics 1 > Turbulent", "class": "TurbulentModel", "record": 25,
                "objects_inside": 1}],
 "not_shown": {"results and run state": 108, "scenes, plots and views": 39}}
```

- **`changed`**: somebody set another value. Of a list of names, only those that differ.
- **`recalculated`**: the expression and the units are the same and the value is not, because something it depends on
  changed or because one of the files did not evaluate it again. Here the inlet follows the parameter.
- **`only_in_a`, `only_in_b`**: objects that the other file does not have.
- **`not_shown`**: differences left out, counted by reason: results, scenes, the mesh itself, internal numbering and
  others. With `pattern`, it only counts those that match.
- **`unreadable_records`** only appears if some object of either file could not be read, and its differences are then
  unknown. It did not happen in the 122 files checked.

Most objects hang from another one, up to the simulation. `object` is that chain of names, without the managers in the
middle nor the final `Method` and `Quantity`. The objects whose chain does not reach the simulation have no path: they are
compared inside the object that uses them, two levels deep. In them, run state and numbering are not counted in
`not_shown` and only come with `show_all`. In the 15 files checked, what is deeper is mostly names of CAD faces and stored
results.

Objects are paired by name. If one was renamed, it appears in both `only_in` lists and its settings are not compared.
Files saved by different versions of STAR-CCM+ can be compared, but then the `only_in` lists also have the objects that only
one of the versions creates.

## Reading logs

Licence keys and servers are masked in everything these tools return. `path` is any output log of STAR-CCM+, such as the
one a batch run leaves. Without `path`, they read `messages.log`, the log of the STAR-CCM+ window on Windows.

### `starccm_log_summary`

The iteration table (columns, first row and last ones) and the events of the solver, grouped, with how many times each one
happened and between which iterations: AMG divergence, reversed flow, limited cells, floating point exceptions, errors,
warnings, stopping criteria and saves.

| Parameter | Default | |
|---|---|---|
| `path` | `messages.log` | |
| `last_rows` | 10 | Rows from the end (1 to 500) |

### `starccm_log_tail`

The last lines of the log.

| Parameter | Default | |
|---|---|---|
| `path` | `messages.log` | |
| `lines` | 100 | Up to 2000 |
| `grep` | all | Only the lines that match this regular expression |

## Searching the documentation

They search the user guide and the Java API reference of your own installation, so both have to be installed. Nothing is
downloaded.

### `starccm_docs_search`

Searches the user guide. The first search builds an index, which takes a few seconds.

| Parameter | Default | |
|---|---|---|
| `query` | | Words to look for |
| `limit` | 10 | Up to 50 |
| `regex` | `false` | Treat `query` as one regular expression |

If no page has every word, it returns the pages that have the most, each with the words it lacks in `missing`.

### `starccm_docs_page`

The text of a page found by `starccm_docs_search`.

| Parameter | Default | |
|---|---|---|
| `page_id` | | `id` of the result |
| `start` | beginning | Start where this text first appears |
| `offset`, `max_chars` | 0, 6000 | Part of the page to read; `has_more` says if there is another |

### `starccm_api_lookup`

Checks a class or a method of the Java API: package, inheritance and exact signatures. With a wrong name, it suggests
similar ones. The assistant uses it before it writes a macro, so that it does not invent methods.

| Parameter | Default | |
|---|---|---|
| `name` | | `Region`, `RegionManager.getRegions` or `FlowDirectionOption.Type` |
| `contains` | all | With a class, only the members whose signature has this text |
| `limit` | 40 | Up to 200 |

## Working with a running simulation

For now these tools are only for Windows. They work with any STAR-CCM+ server on your computer, whether you opened it from the
window or the assistant did with `starccm_server_start`. Each server has a `port`, which is how the tools tell them apart.

Each call starts a batch client of STAR-CCM+ that connects, does its work and disconnects. That takes some seconds.

### `starccm_session_list`

The servers that are running: port, when they started, which windows are connected and, if there is one, the name of the
simulation. It has no parameters.

### `starccm_session_info`

Confirms what is open on a port: name and path of the simulation, iteration, regions and boundaries, models, parameters,
names of the reports, monitors, scenes and plots, and whether it is read-only. It changes nothing.

| Parameter | Default | |
|---|---|---|
| `port` | | From `starccm_session_list` |
| `timeout_s` | 180 | |

### `starccm_session_reports`

The values of the reports, in the units of each one.

| Parameter | Default | |
|---|---|---|
| `port` | | |
| `names` | all | Only these reports. On a large mesh, asking for all can take long |
| `timeout_s` | 300 | |

```json
{"simulation": "wing", "iteration": 500, "read_only": false,
 "reports": [{"name": "CL", "value": 0.42, "class": "ForceCoefficientReport", "units": "",
              "monitors": [{"name": "CL Monitor", "samples": 50, "last_iteration": 490, "last_value": 0.41}]}]}
```

- `value` is the report computed at that moment.
- `last_value` is the last sample that the monitor stored, taken at `last_iteration`. A monitor that updates every ten
  iterations can be behind.
- **Without a licence**, on a `readonly` server, STAR-CCM+ refuses to compute reports and `value` is `null`. The monitors
  do answer. A report without a monitor then has no value.

### `starccm_run_macro`

Runs a Java macro. This is how the assistant changes the simulation: parameters, boundary conditions, mesh, iterations.

| Parameter | Default | |
|---|---|---|
| `port` | | |
| `source` or `macro_path` | | The text of the macro, or the path of a `.java` file. One of the two |
| `expected_sim` | not checked | Run only if the open simulation has this name |
| `allow_risky` | `false` | Allow saving, deleting, closing, iterating, meshing and 3D-CAD. The assistant has to ask you first |
| `background` | `false` | Do not wait: return a `job_id` to follow with `starccm_job_status` |
| `timeout_s` | 600 | Not used in the background |
| `max_chars` | 12000 | Output to return, from the end |

The source is checked before it runs. The [Safety](../README.md#safety) section says what is refused and why the check is
not a sandbox. Lines that the macro prints with `sim.println("MCP|...")` come back apart, in `tagged_lines`.

Macros do not save by themselves. To keep the changes, ask for it and say under which name.

### `starccm_image`

A picture of a scene or a plot, without a window and also with the computer locked. The assistant sees it, and the answer
has the path of the PNG.

| Parameter | Default | |
|---|---|---|
| `port` | | |
| `name` | | Exact name of the scene or the plot |
| `width`, `height` | 1600, 900 | Pixels (200 to 4000) |
| `timeout_s` | 300 | |

The view is the one saved in the scene. STAR-CCM+ does not render on a `readonly` server.

## Opening and closing servers

### `starccm_server_start`

Opens a `.sim` without a window and returns its `port`. If you want to see it, connect from STAR-CCM+ with File > Connect
to Server.

| Parameter | Default | |
|---|---|---|
| `path` | | |
| `licence` | `readonly` | `readonly`: look, without using a licence. `power`: Power Session. `default`: the normal licence |
| `processes` | 1 | Parallel processes (1 to 256) |
| `wait_s` | 300 | How long to wait until it is ready |

`state` says `ready`, `loading` (follow it with `starccm_job_status`) or `failed` (see `hint`). The README has the table of
[licence modes](../README.md#working-without-the-gui) and how to set up Power on Demand.

It opens the file that you name, so a macro that saves can overwrite it. To keep the original, ask for a copy.

### `starccm_server_stop`

Closes a server that the assistant opened, and frees its licence. It never closes the ones you opened.

| Parameter | Default | |
|---|---|---|
| `port` | | |
| `discard_changes` | `false` | Close even if there may be unsaved changes or a window is connected |

Without `discard_changes`, it refuses if a window or a macro is connected or, on a server that is not `readonly`, if the
last macro did not end with a save.

## Background jobs

Each macro and each server is a *job* with its own folder in `~/.starccm-mcp/jobs`, which keeps its output. A long run goes
on if the conversation is cut, and you can ask about it later: "how is the run going?".

### `starccm_job_list`

The last jobs, newest first, with their state: `running`, `finished`, `cancelled` or `lost` (it ended without leaving a
result, for example because the computer restarted).

| Parameter | Default | |
|---|---|---|
| `limit` | 20 | Up to 200 |

### `starccm_job_status`

State and output so far of a job.

| Parameter | Default | |
|---|---|---|
| `job_id` | | |
| `wait_s` | 0 | Wait up to this long for it to end |
| `max_chars` | 4000 | Output to return, from the end |

`log` is the file with the whole output. `starccm_log_summary` reads the residuals from it while the solver runs.

### `starccm_job_cancel`

Kills the client of a macro. The server stays open, and a solver that the macro started may go on.

| Parameter | Default | |
|---|---|---|
| `job_id` | | Of a macro. Servers are closed with `starccm_server_stop` |

### `starccm_job_clean`

Deletes for good the folders of old jobs, with their logs and pictures. It keeps the running ones and any folder with a
file that a macro wrote there.

| Parameter | Default | |
|---|---|---|
| `older_than_days` | 30 | Days without activity (never less than one hour) |

## Complete examples

### Find out why a case does not converge

> `C:\cases\wing_b.sim` does not converge and `C:\cases\wing_a.sim` does. Compare them and tell me what could explain it.
> Do not open or change anything.

1. `starccm_sim_compare` gives what is different in the setup.
2. `starccm_sim_monitors` shows the residuals of both.
3. `starccm_docs_search` finds what the manual says about the settings that changed.

### Read the results of a finished case, without a licence

> Open `C:\cases\wing.sim` in read-only mode, tell me the values of the reports and close it.

1. `starccm_server_start` with `licence="readonly"`.
2. `starccm_session_reports`: the last value of each monitor, in its units.
3. `starccm_server_stop`.

If one monitor is enough, `starccm_sim_monitors` reads it from the file in less time, in SI units.

### Run a case from start to end

> With a Power Session and 6 processes, open a copy of `C:\cases\wing.sim`, set the parameter `Alpha` to 4 deg, run 500
> iterations and save it as `C:\cases\wing_4.sim`. Then give me CL and CD and a picture of the scene `Pressure`.

1. `starccm_server_start` with `licence="power"` and `processes=6`, once you have agreed to use the licence.
2. `starccm_session_info` to confirm the simulation and the names.
3. `starccm_api_lookup` for each method that the macro needs.
4. `starccm_run_macro` with `allow_risky=True`, because it iterates and saves, and `background=True`, because it is long.
5. `starccm_job_status` and `starccm_log_summary` while it runs.
6. `starccm_session_reports` and `starccm_image`.
7. `starccm_server_stop`.

## When something fails

| You see | What it means |
|---|---|
| `No STAR-CCM+ installation found` | It is not in `C:\Program Files\Siemens`. Define `STARCCM_HOME` with the folder that has `star\` and `doc\`, and restart the client |
| `The Java API reference is not installed` or `The HTML user guide ... is not installed` | That part of the documentation is missing from your installation. The other tools still work |
| `does not look like a STAR-CCM+ .sim file` | The path is of another kind of file, or the file is damaged |
| `No STAR-CCM+ server on port N` | It was closed. Ask for the list of open simulations |
| `this server is read-only` | It was opened with `readonly`. To render or change something, it has to be opened with a licence |
| `refused: true` with `problems` | The macro has something blocked, or needs your permission (`allow_risky`) |
| `hint` about `LM_PROJECT` | The licence server answered, but there was no Power-on-Demand key. Define the variable yourself and restart the client; do not paste the key in the chat |
| A job is `lost` | Its process ended without leaving a result, for example when the computer restarted. Its log is still there |
| The assistant does not see a new tool | Restart the MCP client after you update the server |
