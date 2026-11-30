import pytest

from community.commands.wx_metar_command import WxMetarCommand


@pytest.mark.parametrize(
    ('direction', 'expected'),
    [
        ('SW', 'SW'),
        ('southwest', 'SW'),
        ('NORTH NORTHWEST', 'NNW'),
        ('225', 'SW'),
        (270, 'W'),
        ('variable', None),
    ],
)
def test_wind_direction_abbreviation(direction, expected):
    assert WxMetarCommand._wind_direction_abbreviation(direction) == expected


@pytest.mark.parametrize(
    ('direction', 'expected'),
    [
        ('SW', 'SW@8'),
        ('variable', 'VRB@8'),
        (225, 'SW@8'),
    ],
)
def test_wind_field_omits_mph_and_leading_zero(direction, expected):
    assert WxMetarCommand._format_wind_field(direction, 8, 0) == expected


def test_wind_field_formats_gust_without_mph_or_leading_zero():
    assert WxMetarCommand._format_wind_field('SW', 8, 22) == 'SW@8G22'


@pytest.mark.parametrize(
    ('short_forecast', 'weather_codes', 'expected'),
    [
        ('Sunny', '', 'SKC'),
        ('Sunny', '-RA', ''),
        ('Clear', '+SN', ''),
        ('Mostly Sunny', '', 'FEW'),
        ('Mostly Clear', '', 'FEW'),
        ('Few Clouds', '', 'FEW'),
        ('Partly Sunny', '', 'SCT'),
        ('Partly Cloudy', '-RA', 'SCT'),
        ('Mostly Cloudy', '', 'BKN'),
        ('Cloudy', '', 'OVC'),
        ('Overcast', 'RA', 'OVC'),
    ],
)
def test_cloud_layer_maps_forecast_categories_and_suppresses_skc_for_precipitation(
    short_forecast, weather_codes, expected
):
    assert WxMetarCommand._infer_cloud_layer(short_forecast, weather_codes) == expected
