# __NAME__

A PyJSX view mounted by a Veloasm WASM viewer. Python runs at build time only;
no Python runtime ships to the browser.

## Setup

`velopyjsx` is one of the Rust tools in the VeloPyJSX repo. Either install it
with `cargo install --path tools/pyjsx-tools` from that repo, or set
`VELOPYJSX_PATH` to the repo root so `run.py` can invoke it directly.

Install the Python bridge for the interpreter you will build with:

```sh
python -m pip install -e /path/to/VeloPyJSX
python -m pip install -e .
```

## Run

```sh
python run.py             # build view.json and serve with trunk
python run.py --no-serve  # build only; output in target/viewer/dist
```

## Edit

Change `app.px` and rerun. Inside JSX you can use normal Python f-strings,
`and` / `or` / `not`, and `a if cond else b`. Events accept bare arithmetic
(`count + 1`) or signal methods (`count.mul(2)`, `tasks.push({...})`).
