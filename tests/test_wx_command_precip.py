from datetime import datetime, timedelta
from unittest.mock import Mock

import pytest

from community.commands.wx_command import WxCommand


def _command_with_periods(periods):
    command = object.__new__(WxCommand)
    points_response = Mock(ok=True)
    points_response.json.return_value = {
        'properties': {'forecast': 'https://example.test/forecast'}
    }
    forecast_response = Mock(ok=True)
    forecast_response.json.return_value = {'properties': {'periods': periods}}

    command.noaa_session = Mock()
    command.noaa_session.get.side_effect = [points_response, forecast_response]
    command.url_timeout = 1
    command.get_observation_data = Mock(return_value={})
    return command


@pytest.mark.parametrize(
    ('api_probability', 'expected_probability'),
    [(None, None), (0, None), (35, '35%')],
)
def test_default_forecast_uses_only_noaa_period_probability(
    api_probability, expected_probability
):
    period = {
        'name': 'Today',
        'temperature': 55,
        'temperatureUnit': 'F',
        'shortForecast': 'Slight Chance Rain',
        'detailedForecast': 'A 45% chance of rain.',
        'probabilityOfPrecipitation': (
            {'value': api_probability} if api_probability is not None else None
        ),
    }
    command = _command_with_periods([period])

    weather, _ = command.get_noaa_weather(47.6, -122.3)

    if expected_probability:
        assert expected_probability in weather
        assert '45%' not in weather
    else:
        assert '%' not in weather


@pytest.mark.parametrize(
    ('api_probability', 'expected_probability'),
    [(None, None), (0, None), (35, 'Prob:35%')],
)
def test_additional_period_uses_only_noaa_period_probability(
    api_probability, expected_probability
):
    current_period = {
        'name': 'Today',
        'temperature': 55,
        'temperatureUnit': 'F',
        'shortForecast': 'Sunny',
        'detailedForecast': 'Clear skies.',
    }
    next_period = {
        'name': 'Tonight',
        'temperature': 45,
        'temperatureUnit': 'F',
        'shortForecast': 'Rain',
        'detailedForecast': 'A 45% chance of rain.',
        'probabilityOfPrecipitation': (
            {'value': api_probability} if api_probability is not None else None
        ),
    }
    command = _command_with_periods([current_period, next_period])

    weather, _ = command.get_noaa_weather(47.6, -122.3)

    if expected_probability:
        assert expected_probability in weather
        assert 'Prob:45%' not in weather
    else:
        assert 'Prob:' not in weather
        assert '45%' not in weather


@pytest.mark.parametrize(
    ('api_probability', 'expected_probability'),
    [(None, None), (0, None), (25, '25%')],
)
def test_hourly_forecast_uses_only_noaa_period_probability(
    api_probability, expected_probability
):
    period = {
        'startTime': (datetime.now() + timedelta(days=1)).isoformat(),
        'temperature': 55,
        'shortForecast': 'Chance Rain',
        'isDaytime': True,
        'probabilityOfPrecipitation': (
            {'value': api_probability} if api_probability is not None else None
        ),
    }
    command = object.__new__(WxCommand)

    forecast = command.format_hourly_forecast([period])

    if expected_probability:
        assert expected_probability in forecast
    else:
        assert '%' not in forecast
