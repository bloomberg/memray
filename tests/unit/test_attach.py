from unittest.mock import patch

import pytest

from memray.commands import main


@patch("memray.commands.attach.debugger_available")
class TestAttachSubCommand:
    def test_memray_attach_aggregated_without_output_file(
        self, is_debugger_available_mock, capsys
    ):
        # GIVEN
        is_debugger_available_mock.return_value = True

        # WHEN
        with pytest.raises(SystemExit):
            main(["attach", "--aggregate", "1234"])

        captured = capsys.readouterr()
        print("Error", captured.err)
        assert "Can't use aggregated mode without an output file." in captured.err

    @pytest.mark.parametrize(
        "flags, expected_arg",
        [
            ([], None),
            (["--trace-python-allocators"], "trace_python_allocators=True"),
            (["--no-trace-python-allocators"], "trace_python_allocators=False"),
        ],
    )
    @patch("memray.commands.attach.AttachCommand.inject_control_channel")
    @patch("memray.commands.attach.recvall", return_value="")
    def test_memray_attach_trace_python_allocators(
        self,
        recvall_mock,
        inject_mock,
        is_debugger_available_mock,
        flags,
        expected_arg,
    ):
        # GIVEN
        is_debugger_available_mock.return_value = True

        # WHEN
        main(["attach", "-o", "output.bin", *flags, "1234"])

        # THEN
        sent_payload = inject_mock.return_value.sendall.call_args[0][0].decode("utf-8")
        if expected_arg is None:
            assert "trace_python_allocators=" not in sent_payload
        else:
            assert expected_arg in sent_payload
