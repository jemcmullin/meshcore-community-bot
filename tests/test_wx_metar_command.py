import asyncio
import configparser
import re
from types import SimpleNamespace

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


@pytest.mark.parametrize(
    ('pressure', 'expected'),
    [
        ('1051', 'P:VeryHigh'),
        ('1030', 'P:High'),
        ('1015', 'P:Avg'),
        ('1000', 'P:Low'),
        ('980', 'P:VeryLow'),
    ],
)
def test_execute_formats_weather_codes_and_interpreted_pressure(pressure, expected):
    class WeatherProvider:
        def get_noaa_weather(self, lat, lon, return_periods):
            return [], {'properties': {}}

        def get_observation_data(self, points):
            return {
                'temperature': '15',
                'temperature_unit': 'C',
                'pressure': pressure,
                'weather': 'Light rain and snow',
            }

    config = configparser.ConfigParser()
    config['Weather'] = {'temperature_unit': 'celsius'}
    command = object.__new__(WxMetarCommand)
    command.bot = SimpleNamespace(config=config)
    command._wx = WeatherProvider()
    responses = []

    async def capture_response(message, response):
        responses.append(response)

    command.send_response = capture_response
    message = SimpleNamespace(content='wxmetar 47.6,-122.3')

    asyncio.run(command.execute(message))

    assert expected in responses[0]
    assert '-RA/SN' in responses[0]
    assert re.search(r'\bA\d{4}\b', responses[0]) is None
