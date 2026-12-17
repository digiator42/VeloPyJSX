# Velo Café

A small storefront whose entire view is authored in Python/JSX. It is a DX
showcase: every interaction is written with the Python-native sugar of
`velo_pyjsx`, then compiled to a `velo_ast::View` and mounted by a Rust/WASM
client. No Python runtime ships to the browser.

## What it exercises

| Feature in `app.px` | Sugar |
|---|---|
| `f"{item.stock} left"` | f-string → `fmt` |
| `"x" if cond else "y"` | ternary → `cond` |
| `0 < item.stock < 3` | chained comparison → `and_` of `Cmp`s |
| `item.stock == 0 or not only_available` | `or` / `not` → `or_` / `not_` |
| `settings.update({...})` | map patch event op |
| `cart.push(item.id)` | list signal method |
| `shots + 1`, `shots * 2` | bare arithmetic event → `set_value` |
| multi-line `on:click={ ... }` block | statement-style action list |
| `bind:value`, `bind:checked`, `class:`, `ref` | reactive attributes |
| `<For>`, `<Show>`, `Money`/`Product` components | views and composition |
| `remote("place_order", ...)` | server-backed handler declaration |

## Run

From this directory:

```sh
python run.py             # build the view and serve with trunk
python run.py --no-serve  # build only; bundle in target/viewer/dist
```

The script finds the VeloPyJSX checkout automatically when this example lives
inside it; otherwise set `VELOPYJSX_PATH` to the checkout root. The Python
bridge must be importable (`python -m pip install -e <VeloPyJSX>`).

## Inspect the build

```sh
python -m velo_pyjsx build app.px --pretty --check --strict -o view.json
cargo run --manifest-path ../../tools/pyjsx-tools/Cargo.toml --bin pyjsx_check -- view.json --html
```
