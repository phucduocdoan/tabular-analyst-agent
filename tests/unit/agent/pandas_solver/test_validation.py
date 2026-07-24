"""Static validation: safe / unsafe code patterns, fix #4 regressions."""
from __future__ import annotations

from agents.tabular_agent.pandas_solver.helpers.validation import validate_generated_code


_ALLOWED = ["data/orders.csv"]


def test_well_formed_script_accepted():
    code = (
        "import pandas as pd\n"
        "df = pd.read_csv('data/orders.csv')\n"
        "result = df['amount'].sum()\n"
        "print(result)\n"
    )
    v = validate_generated_code(code, _ALLOWED)
    assert v.ok is True


def test_path_not_allowed():
    code = (
        "import pandas as pd\n"
        "df = pd.read_csv('data/other.csv')\n"
        "result = 1\n"
    )
    v = validate_generated_code(code, _ALLOWED)
    assert v.ok is False
    assert "path_not_allowed" in v.error


def test_disallowed_import():
    code = "import os\nresult = 1\n"
    v = validate_generated_code(code, _ALLOWED)
    assert v.ok is False
    assert "disallowed_import" in v.error


def test_missing_result_assignment():
    code = (
        "import pandas as pd\n"
        "df = pd.read_csv('data/orders.csv')\n"
        "print(df.shape)\n"
    )
    v = validate_generated_code(code, _ALLOWED)
    assert v.ok is False
    assert "missing_result_assignment" in v.error


def test_df_rename_accepted_regression():
    """Fix #4: df.rename(columns=...) must not be blocked."""
    code = (
        "import pandas as pd\n"
        "df = pd.read_csv('data/orders.csv')\n"
        "df = df.rename(columns={'amount': 'salary'})\n"
        "result = df['salary'].sum()\n"
        "print(result)\n"
    )
    v = validate_generated_code(code, _ALLOWED)
    assert v.ok is True


def test_str_replace_accepted_regression():
    """Fix #4: df['col'].str.replace(...) must not be blocked."""
    code = (
        "import pandas as pd\n"
        "df = pd.read_csv('data/orders.csv')\n"
        "df['amount'] = df['amount'].astype(str).str.replace(',', '')\n"
        "result = df['amount'].iloc[0]\n"
        "print(result)\n"
    )
    v = validate_generated_code(code, _ALLOWED)
    assert v.ok is True


def test_read_csv_with_non_literal_path_rejected():
    code = (
        "import pandas as pd\n"
        "path = input()\n"
        "df = pd.read_csv(path)\n"
        "result = 1\n"
    )
    v = validate_generated_code(code, _ALLOWED)
    assert v.ok is False
