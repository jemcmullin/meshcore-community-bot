import pytest

from community.commands.wx_taf_command import WxTafCommand


@pytest.mark.parametrize(
    ('direction', 'expected'),
    [
        ('SW', 'SW'),
        ('southwest', 'SW'),
        ('225', 'SW'),
        (270, 'W'),
    ],
)
def test_wind_field_uses_unpadded_mph_and_compass_direction(direction, expected):
    command = WxTafCommand.__new__(WxTafCommand)
    assert command._wind_field(direction, '8 mph') == f'{expected}@8'


def test_wind_field_converts_knots_to_mph_and_keeps_gusts():
    command = WxTafCommand.__new__(WxTafCommand)
    assert command._wind_field('SW', '12 to 22 mph') == 'SW@12G22'
    assert command._wind_field('SW', '10 kt') == 'SW@12'


def test_lookahead_period_keeps_calm_wind():
    command = WxTafCommand.__new__(WxTafCommand)
    assert command._encode_period({'name': 'Tonight', 'windSpeed': '2 mph'}) == 'NIGHT Calm'


def test_period_labels_are_used_for_current_and_lookahead_names():
    assert WxTafCommand._period_label('Today') == 'TODAY'
    assert WxTafCommand._period_label('This Evening') == 'EVE'
    assert WxTafCommand._period_label('Tonight') == 'NIGHT'


@pytest.mark.parametrize(
    ('forecast', 'expected'),
    [
        ('Rain and Snow', 'RA/SN'),
        ('Light Rain and Fog', '-RA/FG'),
    ],
)
def test_wx_codes_separate_multiple_codes_with_slashes(forecast, expected):
    command = WxTafCommand.__new__(WxTafCommand)
    assert command._wx_codes(forecast) == expected


@pytest.mark.parametrize(
    ('forecast', 'weather_codes', 'expected'),
    [
        ('Sunny', '', 'SKC'),
        ('Sunny', '-RA', ''),
        ('Mostly Sunny', '', 'FEW'),
        ('Mostly Clear', '', 'FEW'),
        ('Few Clouds', '', 'FEW'),
        ('Partly Sunny', '', 'SCT'),
        ('Partly Cloudy', '', 'SCT'),
        ('Mostly Cloudy', '', 'BKN'),
        ('Cloudy', '', 'OVC'),
    ],
)
def test_cloud_field_uses_qualified_forecast_inference(forecast, weather_codes, expected):
    assert WxTafCommand._cloud_field(forecast, weather_codes) == expected
