import sys

import pytest

from memray.commands import main


class TestAttachSubCommand:
    def test_memray_attach_aggregated_without_output_file(self, monkeypatch, capsys):
        # GIVEN
        # Invalid arguments should be rejected before importing the live TUI.
        monkeypatch.setitem(sys.modules, "memray.commands.live", None)

        # WHEN
        with pytest.raises(SystemExit):
            main(["attach", "--aggregate", "1234"])

        captured = capsys.readouterr()
        assert "Can't use aggregated mode without an output file." in captured.err
