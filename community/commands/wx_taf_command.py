#!/usr/bin/env python3
"""
Terminal Area Forecast (TAF)-style weather command.

Produces a compact multi-period forecast string resembling an aviation TAF using
NOAA forecast periods obtained via geo lookup.  Each period is encoded as:

  LOCATION PERIOD WIND WX CLOUD TEMP [PROB]

Example output:
  DENVER TODAY SW@12mph -RA SCT 72F
  NIGHT NE@08mph -RA BKN 55F
  TMRW SKC 80F

Because mesh radio messages are length-constrained the output is deliberately
terse: one current period plus up to three look-ahead periods, each on its own line.
"""

import math
import re
from typing import Optional

from modules.commands.base_command import BaseCommand
from modules.models import MeshMessage

try:
    from modules.commands.wx_command import WxCommand
except Exception:
    WxCommand = None


class WxTafCommand(BaseCommand):
    """TAF-style multi-period forecast command.

    Usage: taf <zipcode|lat,lon|city>
    Keywords: taf, wxtaf, wx-taf, wxt
    """

    name = "taf"
    keywords = ["taf", "wxtaf", "wx-taf", "wxt"]
    description = "Produce a TAF-style compact multi-period weather forecast"
    category = "weather"

    short_description = "Get a TAF-style forecast for a location"
    usage = "taf <zipcode|lat,lon|city>"
    examples = ["taf 80202", "taf 39.7,-104.9", "taf Denver"]

    # Use bot config temperature unit (Fahrenheit/Celsius) for TAF output
    USE_BOT_CONFIG_TEMP_UNIT = True

    def __init__(self, bot):
        super().__init__(bot)
        self.enabled = self.get_config_value('WxTaf_Command', 'enabled', fallback=True, value_type='bool')
        self._wx = WxCommand(bot) if WxCommand is not None else None

    def can_execute(self, message: MeshMessage, skip_channel_check: bool = False) -> bool:
        if not self.enabled:
            return False
        return super().can_execute(message)

    # ------------------------------------------------------------------
    # Parsing helpers
    # ------------------------------------------------------------------

    def _parse_coordinates(self, text: str) -> Optional[tuple]:
        m = re.match(r'^\s*(-?\d+\.?\d*)\s*,\s*(-?\d+\.?\d*)\s*$', text)
        if not m:
            return None
        try:
            lat, lon = float(m.group(1)), float(m.group(2))
            if -90 <= lat <= 90 and -180 <= lon <= 180:
                return (lat, lon)
        except Exception:
            return None
        return None

    def _parse_speed_to_mph(self, value, use_high: bool = False) -> int:
        """Parse a speed value to miles per hour.

        NOAA windSpeed fields often come as range strings like "12 to 18 mph".
        When *use_high* is True the upper bound is used (useful for gusts); otherwise
        the lower bound (sustained) is used.
        """
        if value is None:
            return 0
        try:
            if isinstance(value, (int, float)):
                return int(round(float(value)))
            s = str(value).strip().lower()
            # Determine unit factor
            if 'kt' in s or 'knot' in s:
                factor = 1.15078
            elif 'km/h' in s or 'kph' in s:
                factor = 0.621371
            elif 'm/s' in s or 'mps' in s:
                factor = 2.23694
            else:
                factor = 1.0  # assume mph
            # Find all numeric values (handles "12 to 18 mph")
            nums = re.findall(r'\d+(?:\.\d+)?', s)
            if not nums:
                return 0
            v = float(nums[-1] if use_high else nums[0])
            return int(round(v * factor))
        except Exception:
            return 0

    @staticmethod
    def _round_wind_dir_degrees(degrees: float) -> int:
        normalized = 360.0 if float(degrees) == 360.0 else float(degrees) % 360.0
        rounded = int(math.floor((normalized + 2.5) / 5.0) * 5)
        if rounded == 0 and normalized >= 357.5:
            return 360
        return min(rounded, 360)

    def _parse_wind_dir_deg(self, value) -> Optional[int]:
        if value is None:
            return None
        try:
            return self._round_wind_dir_degrees(float(value))
        except Exception:
            pass
        s = str(value).strip().upper()
        dirs = {
            'N': 360.0, 'NNE': 22.5, 'NE': 45.0, 'ENE': 67.5,
            'E': 90.0, 'ESE': 112.5, 'SE': 135.0, 'SSE': 157.5,
            'S': 180.0, 'SSW': 202.5, 'SW': 225.0, 'WSW': 247.5,
            'W': 270.0, 'WNW': 292.5, 'NW': 315.0, 'NNW': 337.5,
        }
        for token in s.replace('-', ' ').split():
            if token in dirs:
                return self._round_wind_dir_degrees(dirs[token])
        return None

    def _wind_direction_abbreviation(self, value) -> Optional[str]:
        if value is None:
            return None
        direction = str(value).strip().upper()
        if not direction:
            return None

        compass_directions = (
            'N', 'NNE', 'NE', 'ENE', 'E', 'ESE', 'SE', 'SSE',
            'S', 'SSW', 'SW', 'WSW', 'W', 'WNW', 'NW', 'NNW',
        )
        if direction in compass_directions:
            return direction

        full_directions = {
            'NORTH-NORTHWEST': 'NNW', 'NORTH NORTHWEST': 'NNW',
            'NORTH-NORTHEAST': 'NNE', 'NORTH NORTHEAST': 'NNE',
            'SOUTH-SOUTHWEST': 'SSW', 'SOUTH SOUTHWEST': 'SSW',
            'SOUTH-SOUTHEAST': 'SSE', 'SOUTH SOUTHEAST': 'SSE',
            'EAST-NORTHEAST': 'ENE', 'EAST NORTHEAST': 'ENE',
            'EAST-SOUTHEAST': 'ESE', 'EAST SOUTHEAST': 'ESE',
            'WEST-NORTHWEST': 'WNW', 'WEST NORTHWEST': 'WNW',
            'WEST-SOUTHWEST': 'WSW', 'WEST SOUTHWEST': 'WSW',
            'NORTHWEST': 'NW', 'NORTHEAST': 'NE',
            'SOUTHWEST': 'SW', 'SOUTHEAST': 'SE',
            'NORTH': 'N', 'SOUTH': 'S', 'EAST': 'E', 'WEST': 'W',
        }
        for full_direction in sorted(full_directions, key=len, reverse=True):
            if full_direction in direction:
                return full_directions[full_direction]

        degrees = self._parse_wind_dir_deg(value)
        if degrees is None:
            return None
        index = int(((degrees % 360) + 11.25) // 22.5) % len(compass_directions)
        return compass_directions[index]

    def _wind_field(self, direction, speed_raw, gust_raw=None) -> str:
        # Use lower bound of range strings for sustained speed, upper for gusts
        mph = self._parse_speed_to_mph(speed_raw, use_high=False)
        if mph < 3:
            return 'CALM'
        direction_label = self._wind_direction_abbreviation(direction)
        is_vrb = direction is None or 'variable' in str(direction).lower() or 'vrb' in str(direction).lower()
        dir_part = 'VRB' if is_vrb or direction_label is None else direction_label
        # If no explicit gust value, try using high end of speed range as gust
        gust_mph = self._parse_speed_to_mph(gust_raw)
        if gust_mph == 0 and speed_raw is not None:
            high_mph = self._parse_speed_to_mph(speed_raw, use_high=True)
            if high_mph > mph:
                gust_mph = high_mph
        if gust_mph > mph + 6 and gust_mph > 17:
            return f"{dir_part}@{mph:02d}G{gust_mph:02d}mph"
        return f"{dir_part}@{mph:02d}mph"

    @staticmethod
    def _cloud_field(short_forecast: str, weather_codes: str = '') -> str:
        s = (short_forecast or '').lower()
        precipitation_codes = ('DZ', 'RA', 'SN', 'SG', 'IC', 'PL', 'GR', 'GS', 'UP')
        has_precipitation = any(code in weather_codes for code in precipitation_codes)

        if 'mostly' in s and ('clear' in s or 'sunny' in s):
            return 'FEW'
        if 'few' in s:
            return 'FEW'
        if 'partly' in s:
            return 'SCT'
        if 'mostly' in s or 'intermittent clouds' in s:
            return 'BKN'
        if 'overcast' in s or 'cloudy' in s:
            return 'OVC'
        if 'clear' in s or 'sunny' in s:
            return '' if has_precipitation else 'SKC'
        return ''

    @staticmethod
    def _period_label(period: str) -> str:
        if not period:
            return ''
        name = period.upper()
        label_map = {
            'TODAY': 'TODAY',
            'THIS AFTERNOON': 'AFTN',
            'THIS MORNING': 'MORN',
            'THIS EVENING': 'EVE',
            'TONIGHT': 'NIGHT',
            'OVERNIGHT': 'OVNT',
            'TOMORROW': 'TMRW',
            'TOMORROW NIGHT': 'TMRW NGT',
            'MONDAY': 'MON', 'MONDAY NIGHT': 'MON NGT',
            'TUESDAY': 'TUE', 'TUESDAY NIGHT': 'TUE NGT',
            'WEDNESDAY': 'WED', 'WEDNESDAY NIGHT': 'WED NGT',
            'THURSDAY': 'THU', 'THURSDAY NIGHT': 'THU NGT',
            'FRIDAY': 'FRI', 'FRIDAY NIGHT': 'FRI NGT',
            'SATURDAY': 'SAT', 'SATURDAY NIGHT': 'SAT NGT',
            'SUNDAY': 'SUN', 'SUNDAY NIGHT': 'SUN NGT',
        }
        return label_map.get(name, name[:6])

    @staticmethod
    def _precip_prob_greater_than_X(period: Optional[dict], threshold: float = 40.0) -> bool:
        if period is None:
            return True
        try:
            pop = period.get('probabilityOfPrecipitation', {}).get('value')
        except Exception:
            return True
        if pop is None:
            return True
        try:
            return float(pop) >= threshold
        except Exception:
            return True

    def _wx_codes(self, s: str, period: Optional[dict] = None) -> str:
        if not s:
            return ''
        sl = s.lower()
        intensity = '+' if ('+' in sl or 'heavy' in sl) else ('-' if ('-' in sl or 'light' in sl) else '')
        codes = []
        precip_threshold = self._precip_prob_greater_than_X(period)
        if 'thunder' in sl and precip_threshold:
            codes.append('TS')
        if 'rain' in sl and precip_threshold:
            codes.append('RA')
        if 'drizzle' in sl and precip_threshold:
            codes.append('DZ')
        if 'snow' in sl and precip_threshold:
            codes.append('SN')
        if 'fog' in sl:
            codes.append('FG')
        if 'mist' in sl or ' br ' in sl:
            codes.append('BR')
        if 'haze' in sl:
            codes.append('HZ')
        if 'smoke' in sl:
            codes.append('FU')
        if 'dust' in sl or 'sand' in sl:
            codes.append('DU')
        return (intensity + ''.join(codes)) if codes else ''

    def _prob_field(self, period: dict, wx_codes: str) -> str:
        if not wx_codes or not any(c in wx_codes for c in ['TS', 'RA', 'SN', 'DZ']):
            return ''
        try:
            pop = period.get('probabilityOfPrecipitation', {}).get('value')
        except Exception:
            return ''
        if pop is None:
            return ''
        try:
            pop_int_raw = int(float(pop))
        except Exception:
            return ''
        if pop_int_raw < 40:
            return ''
        pop_int = int(round(pop_int_raw / 10.0) * 10)
        return f"PROB{pop_int}" if pop_int > 0 else ''

    @staticmethod
    def _normalize_temp_unit(unit: Optional[str], fallback: str = 'F') -> str:
        """Normalize temperature unit string to F, C, or K."""
        if not unit:
            return fallback
        u = str(unit).strip().upper()
        if u.startswith('F'):
            return 'F'
        if u.startswith('C'):
            return 'C'
        if u.startswith('K'):
            return 'K'
        return fallback

    @staticmethod
    def _convert_temp_value(value: Optional[int], from_unit: str, to_unit: str) -> Optional[int]:
        """Convert temperature between units."""
        if value is None:
            return None
        fu = (from_unit or '').upper()
        tu = (to_unit or '').upper()
        if fu == tu:
            return value
        try:
            v = float(value)
            if fu == 'F' and tu == 'C':
                return int(round((v - 32.0) * 5.0 / 9.0))
            if fu == 'C' and tu == 'F':
                return int(round((v * 9.0 / 5.0) + 32.0))
            if fu == 'K' and tu == 'C':
                return int(round(v - 273.15))
            if fu == 'C' and tu == 'K':
                return int(round(v + 273.15))
            if fu == 'F' and tu == 'K':
                c = (v - 32.0) * 5.0 / 9.0
                return int(round(c + 273.15))
            if fu == 'K' and tu == 'F':
                c = v - 273.15
                return int(round((c * 9.0 / 5.0) + 32.0))
        except Exception:
            return value
        return value

    def _temp_c(self, value, unit: str) -> Optional[int]:
        """Parse temperature value, converting to configured unit."""
        try:
            v = float(value)
            u = self._normalize_temp_unit(unit, fallback='F')
            
            # Convert to configured output unit
            if self.USE_BOT_CONFIG_TEMP_UNIT:
                cfg_temp_unit = self.bot.config.get('Weather', 'temperature_unit', fallback='fahrenheit').lower()
                target_unit = 'C' if cfg_temp_unit.startswith('c') else 'F'
            else:
                target_unit = 'C'
            
            return self._convert_temp_value(int(round(v)), u, target_unit)
        except Exception:
            return None

    def _station_name(self, points: dict, lat: float, lon: float, raw_text: str) -> str:
        try:
            props = points.get('properties', {}).get('relativeLocation', {}).get('properties', {})
            city = props.get('city') or props.get('name') or ''
            if isinstance(city, dict):
                city = city.get('name', '')
            if city:
                clean = re.sub(r'[^A-Za-z0-9]', '', city.split(',')[0])
                if clean:
                    return clean[:10]
        except Exception:
            pass
        m = re.search(r'\b(\d{5})\b', raw_text)
        if m:
            return m.group(1)
        return f"MESH{int(abs(lat * 100) % 1000):03d}"

    # ------------------------------------------------------------------
    # Period encoding
    # ------------------------------------------------------------------

    def _encode_period(self, period: dict, include_wind: bool = True) -> str:
        """Encode one NOAA forecast period into a compact TAF-like token string."""
        tokens = []

        # Period label (e.g. THIS AFTERNOON → AFTN, TONIGHT → NIGHT).
        label = self._period_label(period.get('name') or '')
        if label:
            tokens.append(label)

        if include_wind:
            wf = self._wind_field(
                period.get('windDirection'),
                period.get('windSpeed'),
                gust_raw=period.get('windGust'),
            )
            if wf and wf != 'CALM':
                tokens.append(wf)

        short = period.get('shortForecast', '')
        wx = self._wx_codes(short, period)
        cloud = self._cloud_field(short, wx)
        if wx:
            tokens.append(wx)
        if cloud:
            tokens.append(cloud)

        t_val = self._temp_c(period.get('temperature'), period.get('temperatureUnit', 'F'))
        if t_val is not None:
            prefix = 'M' if t_val < 0 else ''
            # Determine output unit based on config
            if self.USE_BOT_CONFIG_TEMP_UNIT:
                cfg_temp_unit = self.bot.config.get('Weather', 'temperature_unit', fallback='fahrenheit').lower()
                unit_suffix = 'C' if cfg_temp_unit.startswith('c') else 'F'
            else:
                unit_suffix = 'C'
            tokens.append(f"{prefix}{abs(t_val):02d}{unit_suffix}")

        prob = self._prob_field(period, wx)
        if prob:
            tokens.append(prob)

        return ' '.join(tokens)

    # ------------------------------------------------------------------
    # Main execute
    # ------------------------------------------------------------------

    async def execute(self, message: MeshMessage) -> bool:
        content = message.content.strip()
        parts = content.split()

        lat = lon = None

        if len(parts) < 2:
            # Try companion location first
            if self._wx:
                loc = self._wx._get_companion_location(message)
                if loc:
                    lat, lon = loc
            # Fall back to default_city config
            if lat is None and self._wx:
                default_city = self.bot.config.get('Weather', 'default_city', fallback='').strip()
                if default_city:
                    try:
                        result = self._wx.city_to_lat_lon(default_city)
                        lat, lon = result[0], result[1]
                    except Exception:
                        pass
            # Fall back to bot location
            if lat is None and self._wx:
                bot_loc = self._wx._get_bot_location()
                if bot_loc:
                    lat, lon = bot_loc
            if lat is None:
                await self.send_response(message, 'No location provided')
                return False
        else:
            location_arg = ' '.join(parts[1:]).strip()
            coords = self._parse_coordinates(location_arg)
            if coords:
                lat, lon = coords
            elif re.match(r'^\d{5}$', location_arg):
                if not self._wx:
                    await self.send_response(message, 'Zipcode lookup unavailable')
                    return False
                try:
                    lat, lon = self._wx.zipcode_to_lat_lon(location_arg)
                    if lat is None or lon is None:
                        await self.send_response(message, f"Could not resolve zipcode {location_arg}")
                        return False
                except Exception as e:
                    self.logger.debug(f"Zipcode lookup failed: {e}")
                    await self.send_response(message, f"Could not resolve zipcode {location_arg}")
                    return False
            else:
                if not self._wx:
                    await self.send_response(message, 'City lookup unavailable')
                    return False
                try:
                    # city_to_lat_lon returns (lat, lon, address_info)
                    result = self._wx.city_to_lat_lon(location_arg)
                    lat, lon = result[0], result[1]
                    if lat is None or lon is None:
                        await self.send_response(message, f"Could not resolve location {location_arg}")
                        return False
                except Exception as e:
                    self.logger.debug(f"City lookup failed: {e}")
                    await self.send_response(message, f"Could not resolve location {location_arg}")
                    return False

        if not self._wx:
            await self.send_response(message, 'Weather provider unavailable')
            return False

        try:
            periods, points = self._wx.get_noaa_weather(lat, lon, return_periods=True)
        except Exception as e:
            self.logger.debug(f"get_noaa_weather failed: {e}")
            try:
                human = await self._wx.get_weather_for_location(f"{lat},{lon}", 'coordinates', message=message)
                await self.send_response(message, human)
                return True
            except Exception:
                await self.send_response(message, 'Error fetching weather data')
                return False

        if not periods:
            await self.send_response(message, 'No forecast data available')
            return False

        assert lat is not None and lon is not None
        station = self._station_name(points or {}, lat, lon, content)

        # Fetch observation data for the current period (real wind gusts, etc.)
        obs = {}
        try:
            obs = self._wx.get_observation_data(points) if points else {}
        except Exception:
            obs = {}

        # Current period
        current = periods[0]
        current_tokens = []
        current_label = self._period_label(current.get('name') or '')
        if current_label:
            current_tokens.append(current_label)

        # Wind: prefer observation gust over period windGust
        obs_gust_raw = obs.get('wind_gusts')  # mph string from observation
        wf = self._wind_field(
            current.get('windDirection'),
            current.get('windSpeed'),
            gust_raw=obs_gust_raw or current.get('windGust'),
        )
        short = current.get('shortForecast', '')
        wx = self._wx_codes(short, current)
        cloud = self._cloud_field(short, wx)
        t_val = self._temp_c(current.get('temperature'), current.get('temperatureUnit', 'F'))

        if wf:
            current_tokens.append(wf)
        if wx:
            current_tokens.append(wx)
        if cloud:
            current_tokens.append(cloud)
        if t_val is not None:
            prefix = 'M' if t_val < 0 else ''
            # Determine output unit based on config
            if self.USE_BOT_CONFIG_TEMP_UNIT:
                cfg_temp_unit = self.bot.config.get('Weather', 'temperature_unit', fallback='fahrenheit').lower()
                unit_suffix = 'C' if cfg_temp_unit.startswith('c') else 'F'
            else:
                unit_suffix = 'C'
            current_tokens.append(f"{prefix}{abs(t_val):02d}{unit_suffix}")

        prob = self._prob_field(current, wx)
        if prob:
            current_tokens.append(prob)

        taf_parts = [station]
        if current_tokens:
            taf_parts.append(' '.join(current_tokens))

        # Up to 3 look-ahead periods
        for period in periods[1:4]:
            encoded = self._encode_period(period, include_wind=True)
            if encoded:
                taf_parts.append(encoded)

        result = '\n'.join(taf_parts)

        await self.send_response(message, result)
        return True
