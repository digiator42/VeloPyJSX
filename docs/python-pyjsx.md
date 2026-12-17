# Authoring Views with Python & PyJSX

The shared AST is deliberately language-neutral: anything that can produce the
`View` wire format can author a Veloasm view. This repo, `velo-pyjsx`, is a
build-time bridge for teams that prefer Python. It compiles `.px` (or
`# coding: jsx` Python) into `velo_ast::View` JSON; **no Python runtime is
shipped to the browser**.

```text
app.px (Python + JSX)
        │  PyJSX transpile
        ▼
jsx("button", {...}, [...]) calls
        │  velo_pyjsx.build_file
        ▼
View JSON  ──►  velo_ast::View::from_json
                ├─ html::render  (first paint)
                └─ mount         (reactive WASM client)
```

## Install and run

From the repository root:

```sh
python -m pip install -e .
```

The example directory has a minimal `hello.px` and a fuller `app.px`. Build
both, validate them, and open an SSR preview with one command:

```sh
python example/run.py --open
```

Or build and check one view manually:

```sh
python -m velo_pyjsx build example/app.px \
    --pretty --check -o app.view.json

cargo run --manifest-path tools/pyjsx-tools/Cargo.toml --bin pyjsx_check -- app.view.json
```

`pyjsx_check` deserializes the JSON with `View::from_json`, rejects undeclared
signals/handlers, rejects non-portable nodes, and prints the SSR HTML. See
`example/README.md` for the browser mounting snippet.

## A minimal view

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

```sh
python -m velo_pyjsx build app.px --pretty -o app.view.json
```

**Import `jsx` from `velo_pyjsx`, not `pyjsx`.** PyJSX resolves `jsx` from the
module globals. The upstream `jsx` renders HTML strings; this one returns AST
nodes. `build_file` injects the correct `jsx` into the entry module as a
convenience, but imported `.px` modules should import it explicitly.

`build_file("app.px")` calls `App` when it is callable, so an entry point must
accept zero arguments and return a node.

## Mapping JSX to the AST

| JSX / Python | `velo_ast` |
|---|---|
| `<div class="card">` | `Node::Element` + `AttrValue::Static` |
| `{expr}` | `Node::Text` |
| `<>...</>` | `Node::Fragment` |
| `on:click={count + 1}` | `EventBinding` + `EventOp::Set` (`count.add()` → `Update`) |
| `class:active={flag}` | `AttrValue::ClassToggle` |
| `style={{"color": c}}` | `AttrValue::Bound` (`Expr::Format`) |
| `bind:value={sig}` | `AttrValue::BindValue` |
| `bind:checked={sig}` | `AttrValue::BindChecked` |
| `ref="name"` | `AttrValue::Ref` |
| `disabled={flag}` | `AttrValue::Boolean` |
| `<Show when={...} fallback={...}>` | `Node::Show` |
| `<For each={...} key={...}>` | `Node::Each` |
| `component_ref("Name")` | `Node::Component` |
| `raw("<b>x</b>")` | `Node::Raw` (server-only) |

`className`, `htmlFor`, and camel-cased event names (`onClick`) are accepted.

## Signals and expressions

`signal("count", 0)` declares a signal and returns an `Expr`. Operators build
AST expressions rather than evaluating at build time:

```python
total = signal("total", 0)
rows = signal("rows", [])
visible = signal("visible", True)

# Expr::Arith, Expr::Cmp, Expr::And, ...
total + 1
total > 0
visible & (total > 0)
~visible

# reads
payload("user")["name"]          # Expr::Payload + Member
signal_at("rows", "items", 0)    # Expr::Signal with a path
```

A reactive `Expr` has no build-time truth value. Python `if`, `and`, `or`, and
f-strings cannot use one - they raise a clear `VeloError`. Use:

- `<Show when={expr} fallback={...}>` for nodes
- `cond(test, then, otherwise)` for a value
- `and_(...)`, `or_(...)`, `not_(...)` for boolean expressions
- `fmt(...)` for interpolation

```python
from velo_pyjsx import Show, cond, fmt, signal

count = signal("count", 0)

def App():
    return (
        <Show when={count > 0} fallback={<p>nothing yet</p>}>
            <p>{fmt(count, " item", cond(count == 1, "", "s"))}</p>
        </Show>
    )
```

Signals are auto-declared from reads, but seed them explicitly when the first
paint must show real data: `signal("rows", [...])`.

## Events and server handlers

Event helpers return `EventOp`s. A list is an ordered `EventAction`:

```python
from velo_pyjsx import add, clear, remote, set_value, signal

count = signal("count", 0)
draft = signal("draft", "")
rows = signal("rows", [])

save = remote(
    "save",
    "/api/items",
    method="POST",
    writes="rows",
    body={"name": draft},
)

def App():
    return (
        <div>
            <button on:click={add(count)}>+</button>
            <button on:click={[set_value(count, 0), clear(rows)]}>reset</button>
            <button on:click={save}>save</button>
        </div>
    )
```

Available helpers: `add`, `sub`, `mul`, `div`, `rem`, `update`, `toggle`,
`set_value`, `push`, `clear`, `call`, `navigate`, `debounce`, `allow_default`;
`target()`, `target_text()`, and `response()` read DOM/server values.
`handler("name")` references a client-local handler.

### Pythonic event sugar

A bare arithmetic expression in `on:` assigns the result back to the signal it
reads, so `on:click={count * 2}` is equivalent to
`on:click={set_value(count, count * 2)}`. Signals also carry the actions as
methods: `count.add(1)`, `count.mul(2)`, `count.set(0)`, `count.toggle()`,
`tasks.push({...})` / `tasks.append({...})`, `tasks.insert(0, x)`,
`tasks.remove(x)`, `tasks.extend([...])`, `settings.update({...})` (map patch),
and `tasks.clear()`. Both forms mix in one action list:

```python
<button on:click={[
    tasks.push({"id": next_id, "label": draft}),
    next_id + 1,
    draft.set(""),
]}>
    Add task
</button>
```

A block of expression statements in an `on:` brace is lowered to an ordered
action list, so the two forms below are equivalent:

```python
<button on:click={[tasks.clear(), count.set(0)]}>Reset</button>
<button on:click={
    tasks.clear()
    count.set(0)
}>Reset</button>
```

Assignments and other statements are rejected there; keep build-time Python
outside the JSX view. Only arithmetic expressions (`+ - * / %`, unary `-`) are
coerced automatically. For anything else, or when the target signal is
ambiguous, use an explicit `set_value(target, expr)`. Method names shadow field
access on expressions, so read a literal field named `push` with
`expr.field("push")`.

`EventValue` helpers:

```python
set_value(name, target())       # signal = event.target.value
set_value(name, target("checked"))
push(rows, response())          # append the last server response
```

## Components

A Python function used as a tag is **inlined at build time**:

```python
from velo_pyjsx import fmt, jsx, payload

def Card(title, children):
    return <section class="card"><h3>{title}</h3>{children}</section>

def App():
    return <Card title={fmt("Hello ", payload("user")["name"])}><p>body</p></Card>
```

`children` arrives as a list. If a component must be resolved by the Rust/WASM
client instead, use `component_ref`:

```python
from velo_pyjsx import component_ref

Counter = component_ref("Counter")

def App():
    return <Counter start={signal("count", 0)} />
```

`component_ref` emits `Node::Component`; the client must have registered the
same component name.

## Static payload

`set_payload` adds non-reactive data; `payload(key)` reads it:

```python
from velo_pyjsx import payload, set_payload

set_payload("user", {"name": "Ada", "roles": ["admin"]})

def App():
    return <h1>{payload("user")["name"]}</h1>
```

`--payload user='{"name":"Ada"}'` adds or overrides a key from the CLI.

## Writing normal Python inside JSX

Inside JSX expression braces, f-strings, `and`, `or`, `not`, and
`a if cond else b` are lowered at build time to `fmt`, `and_`, `or_`, `not_`,
and `cond`. Chained comparisons (`0 < count < 10`) become an `and_` of pairwise
comparisons; `in` / `not in` and `is` / `is not` lower to `eq` / `ne` and the
membership comparisons. Python outside a view keeps its normal semantics.
Reactive f-strings support plain `{value}` only — no `!r` or format specs; use
`fmt(...)` when you need those.

## Behaviour and limits

- **Whitespace:** PyJSX strips whitespace at line boundaries, so
  `Hello {name}` renders `Hello` and `name` with no space. Use
  `fmt("Hello ", name)` or a literal `{" "}`.
- **No Python runtime:** conditionals, loops, comprehensions, and `try` run at
  build time only. Reactive control flow is `<Show>` and `<For>`.
- **`raw` is server-only:** `Node::Raw` makes the view non-portable;
  `--check`/`--strict` and `pyjsx_check` report it.
- **Entry functions** must be zero-argument and return a node; use
  `build_view(name, root)` if you already have a root value.
- **`Node::If` is not emitted:** static Python branches are resolved by Python
  itself; reactive branches use `<Show>`.

## Embedding the build

Instead of the CLI:

```python
from velo_pyjsx import build_file, to_json

view = build_file("app.px", entry="App", name="dashboard")
open("view.json", "w").write(to_json(view, pretty=True))
```

Or build a root directly:

```python
from velo_pyjsx import build_view, jsx, to_json

def App():
    return <p>hello</p>

print(to_json(build_view("hello", App())))
```

The Python package is this repository's root; its tests run with
`python -m pytest` from the repository root.
