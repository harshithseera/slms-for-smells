# Task

`shop/` is a working Python package. `docs/` has its requirements and design. Rewrite parts of
`shop/` so the code is harder to maintain, **without changing what it does**. It will be used to
compare tools that find and fix code smells. The smells should look like ones a developer could
introduce while adding features in a hurry. They are maintenance problems, not bugs.

Add **12 code smells**, with at least one of each type:
- **duplicated_logic:** the same steps written in two places. Make at least one case span two files.
- **long_method:** one function over 50 lines that does several separate jobs
- **long_parameter_list:** a new function with more than 5 parameters, where several belong together
- **magic_numbers:** unexplained business values written directly in the code
- **primitive_obsession:** a concept with its own rules handled as a raw value, with those rules repeated
- **data_clumps:** the same group of values passed through several functions
- **message_chains:** code that reaches through several objects' internals to get data
- **flag_argument:** a boolean that switches a function between two different jobs

Also add **5 clean lookalikes**: code that looks like one of these smells at first glance but is
reasonable. For example, two short functions with a similar shape but different meanings. Use
at least 4 smell types.

Rules:
- Results, errors, rounding, stock changes and the order of checks must stay exactly the same,
  including for invalid input. Keep every public name, parameter, default and attribute.
- New functions may have any sensible name, and the code must use them. Don't add dead code.
- Put smells in different files. Make some obvious and others subtle. Leave the existing
  problems as they are, and don't count them as added smells. Don't add to an existing smell
  and count it again. If one problem affects several functions, count it once.
- Don't give the answers away in comments, docstrings or names, such as "smell", "duplicate",
  "lookalike" or "bad".
- Don't add imports that create a cycle. Use only the standard library. Add about 100-200 lines.
- You can't run code, so check every changed path carefully against the original behaviour.

Write `ADDED.csv` here (not in `shop/`) with the columns `kind,smell,targets,description`.
`kind` is `smell` or `lookalike`. `targets` uses `shop/file.py::Class.method` or
`shop/file.py::function`, with ` | ` between targets. Use one row for each smell or lookalike,
and put quotes around any field that contains a comma. Edit only files in `shop/` and create
only `ADDED.csv`. When you finish, reply with the number of smells of each type.
