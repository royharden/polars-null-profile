# Polars null-profile comparison

Compare per-column null counts between two in-memory Polars DataFrames
with the same names and data types. Output is sorted by column name and
contains counts and deltas only. Column order does not affect the result.
Floating-point NaN values are distinct from nulls. A schema mismatch returns
a fixed error without including row values.

## Reproduce

Use Linux x86-64 or WSL with Python 3.11 and libseccomp. Keep the study checkout
and its virtual environment on the Linux filesystem. The hashed dependency
file selects the Linux x86-64 Polars 2.1.0 wheels used in this experiment.
Cloning the upstream reference and installing dependencies require network
access. The runner checks the exact Polars revision before running offline.

~~~sh
git clone --depth 1 --branch py-2.1.0 https://github.com/pola-rs/polars.git ../polars-reference
export POLARS_SOURCE="$(realpath ../polars-reference)"
python3.11 -m venv .venv
.venv/bin/python -m pip install --require-hashes -r requirements.txt
.venv/bin/python -IB gated_run.py -m pytest -p no:cacheprovider --basetemp=.local/pytest -q test_null_profile.py
.venv/bin/python -IB gated_run.py null_profile.py main
~~~

The demonstration prints:

~~~json
{"columns":[{"name":"a","before":1,"after":2,"delta":1},{"name":"b","before":2,"after":1,"delta":-1}]}
~~~

The test runner places its home and temporary data under the checkout's
ignored .local directory. Its Linux filter checks that connect and bind
are denied for IPv4 and IPv6 and that a child inherits those restrictions.
It verifies the installed Polars wheel records before asserting behavior.

## Source

The Python package release is [Polars 2.1.0](https://pypi.org/project/polars/2.1.0/).
The reference revision is the [py-2.1.0 release commit](https://github.com/pola-rs/polars/commit/7f902bd3ffd27ff82d14278a09a295ff2f7aed92).
The Python distribution and separate native runtime are release wheels.
Verifying wheel hashes and installed files does not reproduce the native build from source.

The comparison is an independent example using Polars's public Python API.
No Polars code or wheel is bundled. The [Polars MIT license](https://github.com/pola-rs/polars/blob/7f902bd3ffd27ff82d14278a09a295ff2f7aed92/LICENSE) applies to the upstream project.
