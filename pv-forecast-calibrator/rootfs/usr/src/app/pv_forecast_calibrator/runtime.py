from __future__ import annotations

from dataclasses import replace
from datetime import datetime,time,timedelta,timezone
import logging

from .calibration import MODEL_KEYS,START_WEIGHTS,completed_mae,decide_forecast
from .ha import parse_numeric_state
from .models import DailyRecord,ForecastSet,ForecastDataError
from .snow import SNOW_CONDITIONS,SNOW_FORECAST_KWH
from .storage import AppState


LOGGER=logging.getLogger(__name__)


def _stamp(value):
	return datetime.fromisoformat(str(value).replace('Z','+00:00'))


class ForecastRuntime:
	def __init__(self,config,store,ha):
		self.config=config
		self.store=store
		self.ha=ha
		self.state=store.load()
		if self.state.learning_revision != 2:
			LOGGER.warning('Usuwam poprzednie uczenie: %d rekordów. Start od wag Node-RED i współczynników 1',len(self.state.records))
			self.state=AppState(snow=self.state.snow)
			self.store.save(self.state)
		self.model_status='starting'
		self._history_retry={}
		self._warnings=set()
		self._weather_history_loaded=False
		self._weather_retry=None
		self._current_production=None
		self._weather=None
		LOGGER.info('Wczytano historię nowego algorytmu: %d rekordów; startowe wagi=%s',len(self.state.records),START_WEIGHTS)

	def _warn(self,key,message,*args):
		if key not in self._warnings:
			LOGGER.warning(message,*args)
			self._warnings.add(key)

	async def _optional_state(self,entity):
		if not entity:
			return None
		try:
			payload=await self.ha.get_state(entity)
			if not isinstance(payload,dict):
				raise ValueError('Nieprawidłowa odpowiedź stanu')
			self._warnings.discard(entity)
			return payload
		except Exception as error:
			self._warn(entity,'Brak odczytu %s: %s',entity,error)
			return None

	async def _observe_snow(self,now):
		if not self.config.snow.enabled:
			return False
		changed=False
		snow=self.state.snow
		if not self._weather_history_loaded and hasattr(self.ha,'history_states') and (self._weather_retry is None or now >= self._weather_retry):
			self._weather_retry=now+timedelta(minutes=15)
			start=now-timedelta(days=self.config.snow.history_days)
			if snow.last_observed_at:
				start=max(start,_stamp(snow.last_observed_at).astimezone(now.tzinfo))
			try:
				history=await self.ha.history_states(self.config.snow.weather_entity,start,now)
				for series in history:
					for item in series:
						if item.get('state') in SNOW_CONDITIONS:
							stamp=item.get('last_changed') or item.get('last_updated')
							if stamp and start <= _stamp(stamp) <= now:
								changed=snow.remember_snow(_stamp(stamp),'weather_history') or changed
								changed=self._mark_snow_days(snow,now) or changed
				self._weather_history_loaded=True
			except Exception as error:
				self._warn('weather_history','Nie można odzyskać historii śniegu; ponowię za 15 min: %s',error)
		weather=await self._optional_state(self.config.snow.weather_entity)
		self._weather=weather
		changed=snow.observe(weather,now,self.config.snow) or changed
		return self._mark_snow_days(snow,now) or changed

	def _mark_snow_days(self,snow,now):
		changed=False
		if snow.cover_started_at or snow.last_snowfall_at:
			first=_stamp(snow.cover_started_at or snow.last_snowfall_at).astimezone(self.config.timezone).date().isoformat()
			last=now.date().isoformat() if snow.covered else (_stamp(snow.cleared_at).astimezone(self.config.timezone).date().isoformat() if snow.cleared_at else first)
			for record in list(self.state.records):
				if first <= record.date <= last and not record.snow_affected:
					self.state.replace_record(replace(record,snow_affected=True))
					changed=True
		return changed

	def set_snow_cover(self,covered,now):
		self.state.snow.set_cover(covered,now,'manual')
		today=self.state.record_for(now.astimezone(self.config.timezone).date().isoformat())
		if covered and today:
			self.state.replace_record(replace(today,snow_affected=True))
		self.store.save(self.state)

	async def tick(self,now):
		now=now.astimezone(self.config.timezone)
		LOGGER.debug('Cykl %s',now.isoformat())
		changed=await self._observe_snow(now)
		changed=await self._recover_previous_days(now) or changed
		changed=await self._track_production(now) or changed
		day=now.date().isoformat()
		clock=now.time().replace(tzinfo=None)
		record=self.state.record_for(day)
		if record is None and self.config.snapshot_time <= clock <= self.config.snapshot_deadline:
			changed=await self._capture(now) or changed
			record=self.state.record_for(day)
		elif record is None and clock > self.config.snapshot_deadline:
			self.model_status='missing_snapshot'
			self._warn(day,'Brak porannej próbki %s; nie pobieram prognozy śróddziennej',day)
		if record:
			if self.state.snow.check_production(self._current_production,record.normal_forecast_kwh,self._weather,now,self.config.snow):
				changed=True
			self.model_status='snow' if self.config.snow.enabled and self.state.snow.covered else record.mode
			if record.actual_kwh is None and clock >= self.config.settlement_time:
				changed=self._settle(now) or changed
		if changed:
			self.store.save(self.state)
		return changed

	def _fresh_forecast(self,payload,now,entity):
		if payload is None:
			return None
		stamp=payload.get('last_updated') or payload.get('last_reported')
		try:
			valid=bool(stamp) and _stamp(stamp).astimezone(self.config.timezone).date() == now.date() and _stamp(stamp) <= now+timedelta(minutes=1)
		except (ValueError,TypeError):
			valid=False
		if not valid:
			self._warn(entity+'_date','Odrzucam %s: brak potwierdzenia daty dzisiejszej prognozy',entity)
			return None
		attributes=payload.get('attributes',{})
		for key in ('forecast_date','date'):
			if attributes.get(key) and str(attributes[key])[:10] != now.date().isoformat():
				return None
		unit=attributes.get('unit_of_measurement','kWh')
		if unit != 'kWh':
			self._warn(entity+'_unit','Odrzucam %s: oczekiwano kWh, otrzymano %s',entity,unit)
			return None
		return payload

	async def _capture(self,now):
		try:
			sun=await self.ha.get_state(self.config.sun_entity)
			rising=_stamp(sun.get('attributes',{}).get('next_rising')).astimezone(self.config.timezone)
			setting=_stamp(sun.get('attributes',{}).get('next_setting')).astimezone(self.config.timezone)
			if sun.get('state') != 'below_horizon' or rising.date() != now.date() or rising <= now or setting.date() != now.date():
				raise ForecastDataError('Próbka musi powstać przed wschodem słońca dla bieżącego dnia')
			fpv=self._fresh_forecast(await self._optional_state(self.config.forecast_solar_entity),now,self.config.forecast_solar_entity)
			spv=self._fresh_forecast(await self._optional_state(self.config.solcast_entity),now,self.config.solcast_entity)
			forecasts=ForecastSet.from_states(None if fpv is None else fpv.get('state'),spv or {})
			decision=decide_forecast(self.state.records,forecasts,self.config.calibration)
			snow=self.config.snow.enabled and self.state.snow.covered
			result=SNOW_FORECAST_KWH if snow else decision.forecast_kwh
			record=DailyRecord(now.date().isoformat(),now.isoformat(),forecasts,result,result-decision.weighted_forecast_kwh,decision.mode,weighted_forecast_kwh=decision.weighted_forecast_kwh,model_weights=decision.model_weights,model_factors=decision.model_factors,snow_affected=snow,normal_forecast_kwh=decision.forecast_kwh,sunset_at=setting.isoformat())
			added=self.state.add_record(record,self.config.history_limit_days)
			self.model_status=record.mode
			LOGGER.info('Poranna próbka %s: modele=%s, wagi=%s, współczynniki=%s, bez śniegu=%.4f kWh, wynik=%.4f kWh, śnieg=%s',record.date,forecasts.to_dict(),decision.model_weights,decision.model_factors,decision.forecast_kwh,result,snow)
			return added
		except Exception as error:
			self.model_status='source_error'
			self._warn('capture_'+now.date().isoformat(),'Nie można zapisać porannej próbki: %s',error)
			LOGGER.debug('Szczegóły błędu porannej próbki',exc_info=True)
			return False

	async def _track_production(self,now):
		day=now.date().isoformat()
		changed=False
		self._current_production=None
		if self.state.production_date != day:
			self.state.production_date=day
			self.state.production_max_kwh=None
			changed=True
		if now.time().replace(tzinfo=None) < self.config.snapshot_time:
			return changed
		payload=await self._optional_state(self.config.production_entity)
		self._current_production=parse_numeric_state(payload or {})
		if payload:
			stamp=payload.get('last_reported') or payload.get('last_updated')
			try:
				valid=not stamp or (_stamp(stamp).astimezone(now.tzinfo).date() == now.date() and _stamp(stamp) <= now+timedelta(minutes=1))
			except (ValueError,TypeError):
				valid=False
			if not valid:
				self._current_production=None
		LOGGER.debug('Odczyt produkcji %s: wartość=%s, maksimum=%s',day,self._current_production,self.state.production_max_kwh)
		if self._current_production is not None and (self.state.production_max_kwh is None or self._current_production > self.state.production_max_kwh):
			self.state.production_max_kwh=self._current_production
			changed=True
		return changed

	async def _recover_previous_days(self,now):
		changed=False
		for record in list(self.state.records):
			if record.actual_verified or record.date >= now.date().isoformat() or now < self._history_retry.get(record.date,now):
				continue
			self._history_retry[record.date]=now+timedelta(minutes=15)
			start,end=self._history_window(record.date)
			try:
				read=getattr(self.ha,'history_complete_production',None) or self.ha.history_max
				actual=await read(self.config.production_entity,start,end)
				if actual is not None:
					self.state.replace_record(record.with_actual(actual,True))
					LOGGER.info('Potwierdzono produkcję %s z historii: %s -> %.4f kWh',record.date,'brak' if record.actual_kwh is None else f'{record.actual_kwh:.4f}',actual)
					changed=True
				else:
					self._warn('history_'+record.date,'Brak kompletnych danych produkcji %s; ponowię za 15 min',record.date)
			except Exception as error:
				self._warn('history_'+record.date,'Nie można odzyskać produkcji %s; ponowię za 15 min: %s',record.date,error)
		return changed

	def _settle(self,now):
		record=self.state.record_for(now.date().isoformat())
		if record is None or self._current_production is None:
			self._warn('settle_'+now.date().isoformat(),'Brak bieżącego odczytu końcowej produkcji - nie używam starego maksimum jako potwierdzonego wyniku')
			return False
		if record.sunset_at and now < _stamp(record.sunset_at)+timedelta(minutes=30):
			return False
		actual=self.state.production_max_kwh
		if actual is None:
			return False
		changed=self.state.replace_record(record.with_actual(actual,True))
		LOGGER.info('Zamknięcie dnia %s: prognoza=%.4f kWh, produkcja=%.4f kWh, błąd=%+.4f kWh, dzień śnieżny=%s',record.date,record.published_forecast_kwh,actual,record.published_forecast_kwh-actual,record.snow_affected)
		return changed

	def _history_window(self,day):
		day=datetime.fromisoformat(day).date()
		return datetime.combine(day,self.config.snapshot_time,tzinfo=self.config.timezone),datetime.combine(day+timedelta(days=1),time(0),tzinfo=self.config.timezone)

	def state_payload(self,now):
		now=now.astimezone(self.config.timezone)
		current=self.state.record_for(now.date().isoformat())
		completed=sorted((r for r in self.state.records if r.actual_kwh is not None and r.actual_verified),key=lambda r:r.date)
		previous=next((r for r in reversed(completed) if r.date < now.date().isoformat()),None)
		forecast=None
		if current:
			forecast=current.normal_forecast_kwh if current.normal_forecast_kwh is not None else current.published_forecast_kwh
		if self.config.snow.enabled and self.state.snow.covered:
			forecast=SNOW_FORECAST_KWH
		payload={
			'forecast_today_kwh':_round(forecast),
			'weighted_forecast_today_kwh':None if current is None else _round(current.weighted_forecast_kwh),
			'correction_today_kwh':None if current is None else _round(forecast-current.weighted_forecast_kwh),
			'previous_production_kwh':None if previous is None else _round(previous.actual_kwh),
			'previous_error_kwh':None if previous is None else _round(previous.published_forecast_kwh-previous.actual_kwh),
			'mae_7d_kwh':_round(completed_mae(self.state.records,7)),
			'mae_30d_kwh':_round(completed_mae(self.state.records,30)),
			'valid_days':len(completed),
			'model_status':'snow' if self.config.snow.enabled and self.state.snow.covered else self.model_status,
			'last_update':now.isoformat(),
			'snow_cover':'ON' if self.state.snow.covered else 'OFF',
			'details':{'snow':self.state.snow.to_dict(),'snow_forecast_kwh':SNOW_FORECAST_KWH,'morning_forecast_kwh':None if current is None else current.published_forecast_kwh,'normal_forecast_kwh':None if current is None else current.normal_forecast_kwh,'clean_training_days':sum(not r.snow_affected for r in completed)}
		}
		for key in MODEL_KEYS:
			payload['weight_'+key+'_percent']=round((current.model_weights.get(key,0) if current else START_WEIGHTS[key]/100)*100,6)
			payload['factor_'+key]=round(current.model_factors.get(key,1) if current else 1,3)
		return payload


def _round(value):
	return None if value is None else round(value,4)
