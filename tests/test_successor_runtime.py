from dataclasses import replace
from datetime import datetime,timedelta
import json
import unittest
from tests import test_runtime as fixtures
from pv_forecast_calibrator.runtime import ForecastRuntime
from pv_forecast_calibrator.storage import AppState
from tests.test_weighted_successor import record


class SuccessorRuntimeTests(unittest.IsolatedAsyncioTestCase):
	def setUp(self):
		fixtures.ForecastRuntimeTests.setUp(self)
		self.now=datetime(2026,10,8,4,20,tzinfo=fixtures.WARSAW)

	async def test_noon_reading_is_not_verified_when_evening_is_unavailable(self):
		await self.runtime.tick(self.now)
		self.ha.states[self.config.production_entity]['state']='5'
		await self.runtime.tick(self.now.replace(hour=12))
		self.ha.states[self.config.production_entity]['state']='unavailable'
		await self.runtime.tick(self.now.replace(hour=23))
		r=self.runtime.state.record_for('2026-10-08')
		self.assertIsNone(r.actual_kwh)
		self.assertFalse(r.actual_verified)
		self.ha.history_values[r.date]=25
		await self.runtime.tick(self.now+timedelta(days=1,minutes=-20))
		self.assertEqual(self.runtime.state.record_for(r.date).actual_kwh,25)

	async def test_unsuccessful_history_read_is_retried_without_restart(self):
		await self.runtime.tick(self.now)
		tomorrow=self.now+timedelta(days=1,minutes=-20)
		await self.runtime.tick(tomorrow)
		self.assertEqual(len(self.ha.history_calls),1)
		self.ha.history_values['2026-10-08']=25
		await self.runtime.tick(tomorrow+timedelta(minutes=16))
		self.assertEqual(len(self.ha.history_calls),2)
		self.assertEqual(self.runtime.state.record_for('2026-10-08').actual_kwh,25)

	async def test_old_learning_is_removed_once_on_upgrade(self):
		old=AppState(records=[record(1,40,1)]).to_dict()
		old['version']=3
		old.pop('learning_revision')
		self.store.path.write_text(json.dumps(old),encoding='utf-8')
		runtime=ForecastRuntime(self.config,self.store,self.ha)
		self.assertEqual(runtime.state.records,[])
		self.assertEqual(self.store.load().learning_revision,2)
		await runtime.tick(self.now)
		self.assertEqual(len(ForecastRuntime(self.config,self.store,self.ha).state.records),1)

	async def test_snow_reduces_frozen_forecast_and_survives_clouds_and_restart(self):
		self.ha.states['weather.forecast_dom']['state']='snowy'
		await self.runtime.tick(self.now)
		payload=self.runtime.state_payload(self.now)
		self.assertEqual(payload['forecast_today_kwh'],1)
		self.assertTrue(self.runtime.state.records[0].snow_affected)
		self.ha.states['weather.forecast_dom']['state']='cloudy'
		runtime=ForecastRuntime(self.config,self.store,self.ha)
		await runtime.tick(self.now+timedelta(minutes=1))
		self.assertTrue(runtime.state.snow.covered)
		runtime.set_snow_cover(False,self.now+timedelta(minutes=2))
		self.assertAlmostEqual(runtime.state_payload(self.now)['forecast_today_kwh'],13.5303)
		await runtime.tick(self.now+timedelta(minutes=3))
		self.assertEqual(runtime.model_status,'starting')
		self.assertEqual(self.ha.state_calls.count(self.config.solcast_entity),1)

	async def test_history_snow_is_recovered_and_auto_cleared_at_half_normal_forecast(self):
		async def history(entity,start,end):
			return [[{'state':'snowy','last_changed':(self.now-timedelta(days=1)).isoformat()}]]
		self.ha.history_states=history
		await self.runtime.tick(self.now)
		self.assertTrue(self.runtime.state.snow.covered)
		self.ha.states[self.config.production_entity]['state']='7'
		await self.runtime.tick(self.now.replace(hour=12))
		self.assertFalse(self.runtime.state.snow.covered)
		payload=self.runtime.state_payload(self.now)
		self.assertEqual(payload['forecast_today_kwh'],13.5303)
		self.assertEqual(payload['details']['morning_forecast_kwh'],1)
		self.assertTrue(self.runtime.state.records[0].snow_affected)

	async def test_malformed_source_timestamp_is_rejected_without_crashing_cycle(self):
		self.ha.states[self.config.production_entity]['last_updated']='bad date'
		self.ha.states[self.config.forecast_solar_entity]['last_updated']='bad date'
		await self.runtime.tick(self.now)
		self.assertEqual(len(self.runtime.state.records),1)
		self.assertIsNone(self.runtime._current_production)

	async def test_active_snow_publishes_exactly_one_even_if_production_is_higher(self):
		self.ha.states['weather.forecast_dom']['state']='snowy'
		await self.runtime.tick(self.now)
		self.ha.states[self.config.production_entity]['state']='10'
		await self.runtime.tick(self.now.replace(hour=12))
		payload=self.runtime.state_payload(self.now)
		self.assertEqual(payload['forecast_today_kwh'],1)
		self.assertAlmostEqual(payload['details']['normal_forecast_kwh'],13.5302775)
		self.assertTrue(self.runtime.state.snow.covered)

	async def test_snow_without_morning_snapshot_still_publishes_one_and_cannot_auto_clear(self):
		self.runtime.set_snow_cover(True,self.now-timedelta(days=1))
		self.ha.states[self.config.production_entity]['state']='20'
		await self.runtime.tick(self.now.replace(hour=12))
		payload=self.runtime.state_payload(self.now)
		self.assertEqual(payload['forecast_today_kwh'],1)
		self.assertEqual(payload['model_status'],'snow')
		self.assertIsNone(payload['details']['normal_forecast_kwh'])
		self.assertTrue(self.runtime.state.snow.covered)

	async def test_capture_rejects_daylight_and_stale_source_dates(self):
		self.ha.states['sun.sun']['state']='above_horizon'
		await self.runtime.tick(self.now)
		self.assertEqual(self.runtime.state.records,[])
		self.ha.states['sun.sun']['state']='below_horizon'
		for key in (self.config.forecast_solar_entity,self.config.solcast_entity):
			self.ha.states[key]['last_updated']='2026-10-07T23:00:00+02:00'
		await self.runtime.tick(self.now)
		self.assertEqual(self.runtime.state.records,[])
