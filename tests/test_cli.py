# SPDX-License-Identifier: Apache-2.0
import sys

from click.testing import CliRunner

from bsharp_transcribe.cli import main


def test_version_prints_package_version():
    result = CliRunner().invoke(main, ["--version"])
    assert result.exit_code == 0
    assert result.output.strip() == "0.1.0"


def test_importing_cli_does_not_load_torch():
    assert "torch" not in sys.modules
