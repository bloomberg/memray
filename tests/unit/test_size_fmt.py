import pytest

from memray._memray import size_fmt


@pytest.mark.parametrize(
    "num, expected",
    [
        (0, "0.000B"),
        (999, "999.000B"),
        (1000, "1.000kB"),
        (999_999, "999.999kB"),
        (1_234_567, "1.235MB"),
        (-2048, "-2.048kB"),
    ],
)
def test_size_fmt(num, expected):
    assert size_fmt(num) == expected


@pytest.mark.parametrize(
    "num, expected",
    [
        (999_999_999, "1.000GB"),
        (999_999_999_999, "1.000TB"),
        (-999_999_999, "-1.000GB"),
    ],
)
def test_size_fmt_moves_to_next_unit_when_rounding_reaches_1000(num, expected):
    # Rounding to 3 decimals can turn 999.9999 into 1000.000, which must be
    # shown in the next unit up instead of as "1000.000MB".
    assert size_fmt(num) == expected
