from __future__ import annotations

from dataclasses import dataclass,asdict,fields
from datetime import datetime,timezone
import logging


LOGGER=logging.getLogger(__name__)
SNOW_CONDITIONS={'snowy','snowy-rainy'}
SNOW_FORECAST_KWH=1.0


@dataclass(frozen=True)
class SnowConfig:
	enabled: bool=True
	weather_entity: str='weather.forecast_dom'
	auto_clear: bool=True
	clear_production_percent: float=50
	history_days: int=7



@dataclass
class SnowMemory:
	covered: bool=False
	cover_started_at: str | None=None
	last_snowfall_at: str | None=None
	cleared_at: str | None=None
	last_observed_at: str | None=None
	last_weather_event: str | None=None
	reason: str='no_snow_observed'

	def to_dict(self):
		return asdict(self)

	@classmethod
	def from_dict(cls,data):
		return cls(**{f.name:data[f.name] for f in fields(cls) if f.name in data})

	def remember_snow(self,when,source):
		when=when.astimezone(timezone.utc)
		if self.cleared_at and when <= datetime.fromisoformat(self.cleared_at):
			return False
		if self.last_snowfall_at and when <= datetime.fromisoformat(self.last_snowfall_at):
			return False
		self.set_cover(True,when,source)
		return True

	def set_cover(self,covered,now,reason):
		was_covered=self.covered
		self.covered=covered
		self.reason=reason
		stamp=now.astimezone(timezone.utc).isoformat()
		if covered:
			if not was_covered or self.cover_started_at is None:
				self.cover_started_at=stamp
			self.last_snowfall_at=stamp
		else:
			self.cleared_at=stamp
		LOGGER.warning('Pamięć śniegu: zaleganie=%s, powód=%s, czas=%s',covered,reason,stamp)

	def observe(self,weather,now,config):
		before=self.to_dict()
		if not config.enabled:
			return False
		now=now.astimezone(timezone.utc)
		condition=weather.get('state') if isinstance(weather,dict) else None
		event=str(weather.get('last_changed',condition)) if isinstance(weather,dict) else None
		if condition in SNOW_CONDITIONS and event != self.last_weather_event:
			self.last_weather_event=event
			self.remember_snow(now,'weather_snowfall')
		elif condition is not None and condition not in SNOW_CONDITIONS:
			self.last_weather_event=event
		self.last_observed_at=now.isoformat()
		return self.to_dict() != before

	def check_production(self,actual,normal_forecast,weather,now,config):
		if not config.enabled or not config.auto_clear or not self.covered:
			return False
		if actual is None or normal_forecast is None or normal_forecast <= 0:
			return False
		condition=weather.get('state') if isinstance(weather,dict) else None
		if condition in SNOW_CONDITIONS or condition in (None,'unknown','unavailable'):
			return False
		stamp=weather.get('last_reported') or weather.get('last_updated')
		if stamp:
			try:
				age=(now-datetime.fromisoformat(stamp.replace('Z','+00:00'))).total_seconds()
				if age < -60 or age > 6*3600:
					return False
			except (ValueError,TypeError):
				return False
		if self.last_snowfall_at and datetime.fromisoformat(self.last_snowfall_at).astimezone(now.tzinfo).date() >= now.date():
			return False
		if actual < normal_forecast*config.clear_production_percent/100:
			return False
		self.set_cover(False,now,'production_recovered')
		LOGGER.info('Kasuję pamięć śniegu: produkcja=%.4f kWh >= %.1f%% zwykłej prognozy %.4f kWh; brak świeżych opadów',actual,config.clear_production_percent,normal_forecast)
		return True
