from __future__ import annotations

import json
from pathlib import Path

import pytest

from velo_pyjsx import VeloError, build_file, to_json, validate_view


def _build(tmp_path, source: str, *, name: str = "page"):
    path = tmp_path / "app.px"
    path.write_text(source, encoding="utf-8")
    return build_file(path, entry="App", name=name)


def test_event_attributes_and_signal_declaration(tmp_path):
    view = _build(
        tmp_path,
        """
from velo_pyjsx import add, signal

count = signal("count", 0)

def App():
    return (
        <button class:active={count > 0} disabled={count == 0} on:click={add(count)}>
            {count}
        </button>
    )
""",
    )

    root = view["root"]
    assert root["n"] == "Element"
    assert root["v"]["tag"] == "button"

    attrs = {attr["name"]: attr["value"] for attr in root["v"]["attrs"]}
    assert attrs["class:active"]["k"] == "ClassToggle"
    assert attrs["class:active"]["v"]["class"] == "active"
    assert attrs["disabled"]["k"] == "Boolean"

    event = root["v"]["events"][0]
    assert event["event"] == "click"
    assert event["action"][0]["op"] == "Update"
    assert event["action"][0]["v"]["target"] == "count"
    assert event["action"][0]["v"]["by"] == {"k": "Expr", "d": {"e": "Num", "v": 1.0}}

    assert view["signals"] == [
        {
            "id": "count",
            "initial": {"t": "Num", "v": 0.0},
            "kind": "scalar",
            "cap": None,
        }
    ]
    assert validate_view(view) == []


def test_show_for_key_and_nested_loop_depth(tmp_path):
    view = _build(
        tmp_path,
        """
from velo_pyjsx import For, Show, signal

rows = signal("rows", [{"id": 1, "name": "alpha", "tags": ["x"]}])
visible = signal("visible", True)

def App():
    return (
        <Show when={visible} fallback={<p>empty</p>}>
            <ul>
                <For each={rows} key={lambda row: row.id}>
                    {lambda row: (
                        <li>
                            {row.name}
                            <For each={row.tags}>
                                {lambda tag: <em>{tag}</em>}
                            </For>
                        </li>
                    )}
                </For>
            </ul>
        </Show>
    )
""",
    )

    root = view["root"]
    assert root["n"] == "Show"
    assert root["v"]["fallback"]["v"]["tag"] == "p"

    loop = root["v"]["children"]["v"]["children"][0]
    assert loop["n"] == "Each"
    assert loop["v"]["key"] == {
        "e": "Member",
        "v": {"base": {"e": "LoopItem", "v": 0}, "key": "id"},
    }

    inner = loop["v"]["body"]["v"]["children"][1]
    assert inner["n"] == "Each"
    assert inner["v"]["items"] == {
        "e": "Member",
        "v": {"base": {"e": "LoopItem", "v": 0}, "key": "tags"},
    }
    assert inner["v"]["body"]["v"]["children"][0]["v"] == {
        "e": "LoopItem",
        "v": 0,
    }

    assert validate_view(view) == []


def test_component_ref_bindings_and_aliases(tmp_path):
    view = _build(
        tmp_path,
        """
from velo_pyjsx import component_ref, fmt, signal

Counter = component_ref("Counter")
value = signal("value", 3)

def App():
    return (
        <section>
            <Counter start={value} label={fmt("value=", value)} />
            <input className="field" bind:value={value} />
            <label htmlFor="field">field</label>
        </section>
    )
""",
    )

    section = view["root"]["v"]
    component = section["children"][0]
    assert component["n"] == "Component"
    assert component["v"]["name"] == "Counter"
    assert component["v"]["attrs"][0]["value"]["k"] == "Bound"

    input_ = section["children"][1]["v"]
    attrs = {attr["name"]: attr["value"] for attr in input_["attrs"]}
    assert attrs["class"]["k"] == "Static"
    assert attrs["bind:value"]["k"] == "BindValue"

    label = section["children"][2]["v"]
    assert label["attrs"][0]["name"] == "for"
    assert validate_view(view) == []


def test_payload_remote_raw_and_json_round_trip(tmp_path):
    view = _build(
        tmp_path,
        """
from velo_pyjsx import raw, remote, set_payload, signal

set_payload("user", {"name": "Ada"})
query = signal("query", "")
rows = signal("rows", [])
refresh = remote(
    "refresh",
    "/api/search",
    method="GET",
    writes="rows",
    query=[("q", query)],
)

def App():
    return (
        <div>
            <button on:click={refresh}>refresh</button>
            {raw("<b>trusted</b>")}
        </div>
    )
""",
    )

    assert view["payload"]["user"] == {
        "t": "Map",
        "v": {"name": {"t": "Str", "v": "Ada"}},
    }
    handler = view["handlers"][0]
    assert handler["id"] == "refresh"
    assert handler["server"]["method"] == "GET"
    assert handler["server"]["query"] == [
        ["q", {"e": "Signal", "v": {"id": "query", "path": []}}]
    ]
    assert handler["writes"] == "rows"

    assert any("Node::Raw" in problem for problem in validate_view(view))

    reloaded = json.loads(to_json(view))
    assert reloaded == view


def test_imported_px_component(tmp_path):
    (tmp_path / "card.px").write_text(
        """
from velo_pyjsx import jsx

def Card(title, children):
    return <section class="card"><h2>{title}</h2>{children}</section>
""",
        encoding="utf-8",
    )
    path = tmp_path / "app.px"
    path.write_text(
        """
from card import Card

def App():
    return <Card title="Hello"><p>body</p></Card>
""",
        encoding="utf-8",
    )

    view = build_file(path, entry="App")
    root = view["root"]["v"]
    assert root["tag"] == "section"
    assert root["children"][0]["v"]["tag"] == "h2"
    assert root["children"][1]["v"]["tag"] == "p"


def test_python_source_with_coding_cookie(tmp_path):
    path = tmp_path / "page.py"
    path.write_text(
        """# coding: jsx
from velo_pyjsx import signal

def App():
    return <p>{signal("name", "Ada")}</p>
""",
        encoding="utf-8",
    )
    view = build_file(path, entry="App")
    assert view["name"] == "page"
    assert view["root"]["v"]["tag"] == "p"


def test_strict_reports_undeclared_signal(tmp_path):
    view = _build(
        tmp_path,
        """
from velo_pyjsx import signal

def App():
    return <p>{signal("name", "Ada")}</p>
""",
    )
    assert validate_view(view) == []

    broken = json.loads(to_json(view))
    broken["signals"] = []
    assert "undeclared signal: name" in validate_view(broken)


def test_entry_must_exist(tmp_path):
    path = tmp_path / "app.px"
    path.write_text("def Something():\n    return 1\n", encoding="utf-8")
    with pytest.raises(AttributeError):
        build_file(path, entry="App")


def test_example_views_build():
    examples = Path(__file__).resolve().parents[1] / "example"

    hello = build_file(examples / "hello.px", entry="App")
    assert validate_view(hello) == []
    assert [item["id"] for item in hello["signals"]] == ["count"]

    app = build_file(examples / "app.px", entry="App")
    assert validate_view(app) == []
    assert [item["id"] for item in app["signals"]] == [
        "books",
        "title",
        "author",
        "status",
    ]
    assert [item["id"] for item in app["handlers"]] == ["save"]
    assert "library" in app["payload"]


def test_delivered_veloasm_example_builds():
    example = Path(__file__).resolve().parents[1] / "examples" / "pyjsx-tasks"

    view = build_file(example / "app.px", entry="App", name="pyjsx-tasks")

    assert validate_view(view) == []
    assert [item["id"] for item in view["signals"]] == [
        "tasks",
        "next_id",
        "draft",
        "clicks",
    ]
    assert view["payload"]["app"]["v"]["title"]["v"] == "PyJSX Tasks"
    assert view["root"]["n"] == "Element"
    assert view["root"]["v"]["tag"] == "main"


def test_signal_methods_and_bare_event_expression(tmp_path):
    view = _build(
        tmp_path,
        """
from velo_pyjsx import signal

count = signal("count", 2)
tasks = signal("tasks", [])

def App():
    return (
        <div>
            <button on:click={count * 2}>Double</button>
            <button on:click={tasks.push({"id": 1})}>Add</button>
            <button on:click={count.mul(3)}>Triple</button>
            <button on:click={count.set(0)}>Reset</button>
            <button on:click={tasks.clear()}>Clear</button>
        </div>
    )
""",
    )

    buttons = view["root"]["v"]["children"]
    double = buttons[0]["v"]["events"][0]["action"]
    assert double == [
        {
            "op": "Set",
            "v": {
                "target": "count",
                "value": {
                    "k": "Expr",
                    "d": {
                        "e": "Arith",
                        "v": {
                            "op": "mul",
                            "l": {"e": "Signal", "v": {"id": "count", "path": []}},
                            "r": {"e": "Num", "v": 2.0},
                        },
                    },
                },
            },
        }
    ]

    pushed = buttons[1]["v"]["events"][0]["action"]
    assert pushed[0]["op"] == "Push"
    assert pushed[0]["v"]["target"] == "tasks"
    assert '"id"' in json.dumps(pushed[0]["v"]["value"])

    tripled = buttons[2]["v"]["events"][0]["action"]
    assert tripled[0] == {
        "op": "Update",
        "v": {
            "target": "count",
            "op": "mul",
            "by": {"k": "Expr", "d": {"e": "Num", "v": 3.0}},
        },
    }

    assert buttons[3]["v"]["events"][0]["action"][0]["op"] == "Set"
    assert buttons[4]["v"]["events"][0]["action"][0]["op"] == "Clear"
    assert validate_view(view) == []


def test_bare_non_arithmetic_event_expression_is_rejected(tmp_path):
    with pytest.raises(VeloError, match="must be arithmetic"):
        _build(
            tmp_path,
            """
from velo_pyjsx import signal

count = signal("count", 0)

def App():
    return <button on:click={count > 0}>Bad</button>
""",
        )


def test_python_sugar_inside_jsx(tmp_path):
    view = _build(
        tmp_path,
        """
from velo_pyjsx import signal

count = signal("count", 1)
label = signal("label", "a")
ok = signal("ok", True)

def App():
    return (
        <main>
            <p>{f"Clicked {count} times"}</p>
            <span class:hot={count > 0 and ok}>{label}</span>
            <em>{count if ok else label}</em>
            <b>{not ok}</b>
        </main>
    )
""",
    )

    children = view["root"]["v"]["children"]
    fmt = children[0]["v"]["children"][0]["v"]
    assert fmt["e"] == "Format"
    assert [part["e"] for part in fmt["v"]["parts"]] == ["Str", "Signal", "Str"]
    assert fmt["v"]["parts"][0]["v"] == "Clicked "

    class_toggle = children[1]["v"]["attrs"][0]["value"]["v"]["when"]
    assert class_toggle["e"] == "And"
    assert [item["e"] for item in class_toggle["v"]] == ["Cmp", "Signal"]

    assert children[2]["v"]["children"][0]["v"]["e"] == "Cond"
    assert children[3]["v"]["children"][0]["v"]["e"] == "Not"
    assert validate_view(view) == []


def test_build_time_python_is_untouched(tmp_path):
    view = _build(
        tmp_path,
        """
name = "Ada"
flag = True
other = False
title = f"Hi {name}" if flag and not other else "none"

def App():
    return <p>{title}</p>
""",
    )

    assert view["root"]["v"]["children"][0]["v"] == {
        "e": "Str",
        "v": "Hi Ada",
    }


def test_statement_style_event_block(tmp_path):
    view = _build(
        tmp_path,
        """
from velo_pyjsx import signal

count = signal("count", 0)
tasks = signal("tasks", [])

def App():
    return (
        <main>
            <button on:click={
                tasks.push({"id": 1})
                count.set(0)
            }>Reset</button>
        </main>
    )
""",
    )

    ops = view["root"]["v"]["children"][0]["v"]["events"][0]["action"]
    assert [op["op"] for op in ops] == ["Push", "Set"]
    assert ops[1]["v"]["target"] == "count"
    assert validate_view(view) == []


def test_camel_case_event_block(tmp_path):
    view = _build(
        tmp_path,
        """
from velo_pyjsx import signal

count = signal("count", 0)

def App():
    return <button onClick={
        count.add(1)
        count.add(2)
    }>Go</button>
""",
    )

    event = view["root"]["v"]["events"][0]
    assert event["event"] == "click"
    assert len(event["action"]) == 2


def test_single_multiline_event_expression_is_untouched(tmp_path):
    view = _build(
        tmp_path,
        """
from velo_pyjsx import signal

tasks = signal("tasks", [])

def App():
    return (
        <button on:click={
            tasks.push({
                "id": 1,
            })
        }>Add</button>
    )
""",
    )

    ops = view["root"]["v"]["events"][0]["action"]
    assert len(ops) == 1
    assert ops[0]["op"] == "Push"


def test_statement_block_rejects_assignments(tmp_path):
    with pytest.raises(VeloError, match="may only contain expressions"):
        _build(
            tmp_path,
            """
from velo_pyjsx import signal

count = signal("count", 0)

def App():
    return <button on:click={
        x = 1
        count.set(x)
    }>Bad</button>
""",
        )


def test_chained_and_membership_comparisons(tmp_path):
    view = _build(
        tmp_path,
        """
from velo_pyjsx import signal

count = signal("count", 5)
items = signal("items", [1, 2, 3])
name = signal("name", "Ada")

def App():
    return (
        <main>
            <span class:mid={0 < count < 10}>{count}</span>
            <span class:has={2 in items}>x</span>
            <span class:none={7 not in items}>y</span>
            <span class:isnone={name is None}>z</span>
            <span class:notnone={name is not None}>w</span>
        </main>
    )
""",
    )

    when = [
        child["v"]["attrs"][0]["value"]["v"]["when"]
        for child in view["root"]["v"]["children"]
    ]
    assert when[0]["e"] == "And"
    assert [item["v"]["op"] for item in when[0]["v"]] == ["lt", "lt"]
    assert when[1]["v"]["op"] == "in"
    assert when[2]["v"]["op"] == "not_in"
    assert when[3]["v"]["op"] == "eq"
    assert when[4]["v"]["op"] == "ne"
    assert validate_view(view) == []


def test_list_and_map_signal_methods(tmp_path):
    view = _build(
        tmp_path,
        """
from velo_pyjsx import signal

tasks = signal("tasks", ["a"])
settings = signal("settings", {"theme": "dark"})

def App():
    return (
        <div>
            <button on:click={tasks.insert(1, "b")}>Insert</button>
            <button on:click={tasks.remove("a")}>Remove</button>
            <button on:click={tasks.extend(["c", "d"])}>Extend</button>
            <button on:click={settings.update({"lang": "en"})}>Update</button>
        </div>
    )
""",
    )

    ops = [
        child["v"]["events"][0]["action"][0] for child in view["root"]["v"]["children"]
    ]
    assert [op["op"] for op in ops] == ["Insert", "Remove", "Extend", "Patch"]
    assert ops[0]["v"]["target"] == "tasks"
    assert ops[0]["v"]["index"] == 1
    assert ops[2]["v"]["values"][0]["d"] == {"e": "Str", "v": "c"}
    assert ops[3]["v"]["values"]["lang"]["d"] == {"e": "Str", "v": "en"}
    assert validate_view(view) == []


def test_collection_free_functions_match_methods():
    from velo_pyjsx import extend, insert, patch, remove, reset_context, signal

    reset_context()
    tasks = signal("tasks", [])
    settings = signal("settings", {})
    assert insert(tasks, 0, 1).to_json() == tasks.insert(0, 1).to_json()
    assert remove(tasks, 1).to_json() == tasks.remove(1).to_json()
    assert extend(tasks, [1, 2]).to_json() == tasks.extend([1, 2]).to_json()
    assert patch(settings, {"a": 1}).to_json() == settings.update({"a": 1}).to_json()


def test_reactive_fstring_rejects_format_spec(tmp_path):
    with pytest.raises(VeloError, match="format specs"):
        _build(
            tmp_path,
            """
from velo_pyjsx import signal

count = signal("count", 1)

def App():
    return <p>{f"{count:.2f}"}</p>
""",
        )
