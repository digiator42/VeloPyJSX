# velo-pyjsx

Build-time bridge from [PyJSX](https://pypi.org/project/python-jsx/) to the
Veloasm shared AST. Python authors a view; the build emits `velo_ast::View`
JSON; Rust renders it to HTML and mounts the same tree in WASM. No Python
runtime ships to the browser.

This is a standalone repo, separate from [Veloasm](../Veloasm). It depends on
Veloasm's shared `velo_ast` crate for the wire format and on its `veloasm` crate
for the generated WASM viewer. By default those are read from a sibling
`../Veloasm` checkout; set `VELOASM_PATH` to another checkout to override.

```sh
python -m pip install -e .
python -m velo_pyjsx build example/app.px --pretty -o app.view.json
cargo run --manifest-path tools/pyjsx-tools/Cargo.toml --bin pyjsx_check -- app.view.json
```

For a runnable two-view example with a static preview and browser mounting
instructions, run `python example/run.py --open` or read
[`example/README.md`](example/README.md).

For a complete app authored in PyJSX and **delivered as a veloasm WASM bundle**
(`index.html` + `*.wasm` + `view.json`), see [`examples/pyjsx-tasks`](examples/pyjsx-tasks).
Build and serve it with `python examples/pyjsx-tasks/run.py`.

## Rust tools

`tools/pyjsx-tools` holds the bridge's Rust side: `velopyjsx` builds/serves a
`.px` view by generating a Veloasm viewer crate, and `pyjsx_check` validates
and server-renders an emitted `view.json`.

```sh
cargo run --manifest-path tools/pyjsx-tools/Cargo.toml --bin velopyjsx -- \
    build app.px --out target/velopyjsx/app
cargo run --manifest-path tools/pyjsx-tools/Cargo.toml --bin velopyjsx -- dev app.px
```

`velopyjsx new my-app` scaffolds a Python-first project (`app.px`, `pyproject.toml`,
`run.py`, CSS) that builds with `python run.py`.

[`examples/velo-cafe`](examples/velo-cafe) is a full storefront that exercises
the Python-native syntax: f-strings, chained comparisons, `in` / `not in`,
ternaries, statement-style event blocks, and collection signal methods.

`app.px`:

```python
# coding: jsx
from velo_pyjsx import jsx, fmt, signal

count = signal("count", 0)

def App():
    return (
        <button on:click={count + 1}>
            {fmt("clicked ", count, " times")}
        </button>
    )
```

Important: import `jsx` from `velo_pyjsx`, **not** from `pyjsx`. PyJSX resolves
`jsx` from the module globals; the PyJSX version returns HTML strings, this one
returns AST nodes. `build_file` injects the right `jsx` into the entry module,
but imported `.px` modules must import it themselves.

## Event actions

An `on:` handler accepts event ops, or a bare arithmetic expression over a
signal, which assigns the result back to that signal:

```python
<button on:click={count + 1}>Increment</button>
<button on:click={count * 2}>Double</button>
<button on:click={tasks.push({"id": next_id, "label": draft})}>Add task</button>
<button on:click={[tasks.clear(), count.set(0)]}>Reset</button>
```

Several actions can also be written as statements inside the braces:

```python
<button on:click={
    tasks.clear()
    count.set(0)
}>Reset</button>
```

Signals expose `set`, `add`, `sub`, `mul`, `div`, `rem`, `toggle`, `push`
(`append`), `insert`, `remove`, `extend`, `update` (map patch), and `clear`.
The free functions (`add(count)`, `push(tasks, x)`,
`set_value(...)`) still work. Non-arithmetic bare expressions in `on:` are
rejected — use `set_value(target, expr)` when the target is ambiguous.

## CLI

```text
python -m velo_pyjsx build SOURCE
    --entry App
    --name VIEW_NAME
    -o OUT.json
    --payload KEY=JSON
    --pretty
    --check
    --strict
```

`--check` prints signal/handler counts and portability warnings to stderr.
`--strict` turns those warnings into a non-zero exit.

## Mapping

| Python / JSX | AST |
|---|---|
| `<div class="x">` | `Node::Element` + static `Attr` |
| `{expr}` | `Node::Text` |
| `<>...</>` | `Node::Fragment` |
| `on:click={count + 1}` | `EventBinding` with `EventOp::Set` (or `Update` via `count.add()`) |
| `class:active={flag}` | `AttrValue::ClassToggle` |
| `style={{"color": c}}` | `AttrValue::Bound` (`Format`) or static |
| `bind:value={sig}` | `AttrValue::BindValue` |
| `bind:checked={sig}` | `AttrValue::BindChecked` |
| `ref="name"` | `AttrValue::Ref` |
| `disabled={flag}` | `AttrValue::Boolean` |
| `<Show when={...} fallback={...}>` | `Node::Show` |
| `<For each={...} key={...}>` | `Node::Each` |
| `component_ref("Name")` | `Node::Component` |
| `raw("<b>x</b>")` | `Node::Raw` (server-only) |

`className` / `htmlFor` / `onClick` aliases are accepted.

## Reactive expressions

`signal("count", 0)` returns an `Expr`. Python operators build AST expressions:
`+ - * / %`, comparisons, `~` / `.not_()`, `&` / `.and_()`, `|` / `.or_()`,
`.field("x")` / `["x"]`, `.at(i)`, `.coalesce(...)`, `.fmt(...)`.

Because a reactive `Expr` has no build-time truth value, Python `if` and `and`
cannot use one. Use `<Show>`, `cond(test, then, otherwise)`, `and_`, `or_`, or
`not_`.

Event helpers: `add`, `sub`, `toggle`, `set_value`, `push`, `clear`, `call`,
`navigate`, `debounce`, `allow_default`; `target()`, `target_text()` and
`response()` read DOM/server values. `remote(...)` declares a server-backed
handler. `set_payload(key, value)` adds non-reactive data for `payload(key)`.

## Behaviour and limits

- **Whitespace:** PyJSX strips whitespace at line boundaries. `Hello {name}`
  becomes `Hello` + `name` with no space. Use `fmt("Hello ", name)` or a
  literal `{" "}`.
- **Components:** Python components (plain functions called as JSX tags) are
  inlined at build time. `component_ref("Name")` emits a client-registered
  component placeholder instead.
- **Entry point:** `build_file` calls `entry()` if it is callable, so it must
  accept zero arguments and return a node.
- **`raw`:** `Node::Raw` is not portable; `--check` reports it and
  `pyjsx_check` fails on it.
- **Payload seeds:** signals are auto-declared from reads. Give them an explicit
  seed (`signal("rows", [])`) when the first render matters.

## Tests

```sh
python -m pip install -e '.[test]'
python -m pytest
```
