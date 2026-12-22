---
name: python-facts
description: >-
  How to survey Python modules and find who uses a name with this plugin's collect_python_facts and
  map_python_calls tools: which tool fits which question, the kinds of fact they report and what they
  leave out.
when_to_use: >-
  Use before calling collect_python_facts or map_python_calls, or when a question about a Python
  project is what a module holds or who references a symbol.
user-invocable: false
disable-model-invocation: false
allowed-tools:
  - mcp__plugin_python-agent-tools_python-facts-mcp__collect_python_facts
  - mcp__plugin_python-agent-tools_python-facts-mcp__map_python_calls
---

# Python facts

Two tools of the plugin's `python-facts-mcp` server read a Python project for you. They are named here without their `mcp__plugin_python-agent-tools_python-facts-mcp__` prefix. Prefer them to a script or a text search when they fit the question. Paths are relative to the project root. Both return a summary unless `detail=full` is asked for.

- `map_python_calls` lists who references a symbol or module. Use it instead of a text search when the question is who uses something, and before you change a name's signature. It reads the code without running it, so search the text as well before you conclude that nothing uses a name.

- `collect_python_facts` lists mechanical facts of whole modules by line and kind. Use it for a broad survey of a module. Its kinds are:

  - classes and methods: `abc_base`, `protocol`, `runtime_checkable`, `private_class`, `dataclass`, `classmethod`, `staticmethod`, `handwritten_init`, `post_init`, `classvar`, `operator_overload`;
  - module state: `mutable_module_global`, `global_statement`, `module_level_call`, `sys_path_mutation`, `os_environ`, `lambda_in_collection`;
  - control flow: `else_branch`, `while_true`, `break_in_loop`, `return_in_loop`, `match_statement`, `del_statement`;
  - exceptions and asyncio: `try_block`, `exception_base_handler`, `raise_without_cause`, `asyncio_gather`, `asyncio_to_thread`;
  - annotations and text: `any_annotation`, `inline_annotated`, `typealias_annotation`, `future_annotations`, `comment`, `docstring`.

  Function definitions are opt-in: pass `with_function_shapes=true` for one `function_shape` fact per function, plus `mutable_default` facts. The other kinds need no opt-in. It does not list imports (apart from `future_annotations`), asserts, decorators in general or other definitions, so answer those with an `ast` heredoc.
