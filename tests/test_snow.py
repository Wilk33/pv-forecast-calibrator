from dataclasses import replace
from datetime import datetime,timedelta,timezone
import unittest
from pv_forecast_calibrator.snow import SnowMemory,SnowConfig


class SnowTests(unittest.TestCase):
	def setUp(self):
		self.now=datetime(2026,11,30,12,0,tzinfo=timezone.utc)
		self.config=SnowConfig()
		self.weather={'state':'snowy','last_changed':self.now.isoformat()}

	def covered_yesterday(self):
		s=SnowMemory()
		s.remember_snow(self.now-timedelta(days=1),'history')
		return s

	def test_snow_persists_after_cloudy_and_restart(self):
		s=SnowMemory()
		s.observe(self.weather,self.now,self.config)
		s=SnowMemory.from_dict(s.to_dict())
		s.observe({'state':'cloudy'},self.now+timedelta(hours=1),self.config)
		self.assertTrue(s.covered)

	def test_auto_clear_uses_normal_forecast_not_snow_reduced_output(self):
		s=self.covered_yesterday()
		self.assertFalse(s.check_production(1.45,29,{'state':'cloudy'},self.now,self.config))
		self.assertFalse(s.check_production(14.49,29,{'state':'cloudy'},self.now,self.config))
		self.assertTrue(s.check_production(14.5,29,{'state':'cloudy'},self.now,self.config))
		self.assertFalse(s.covered)

	def test_new_snow_today_blocks_clear_even_if_weather_is_now_cloudy(self):
		s=self.covered_yesterday()
		s.observe(self.weather,self.now,self.config)
		self.assertFalse(s.check_production(25,29,{'state':'cloudy'},self.now,self.config))
		self.assertTrue(s.covered)

	def test_missing_stale_or_snowy_weather_and_invalid_production_do_not_clear(self):
		for actual,forecast,weather in ((None,29,{'state':'cloudy'}),(25,0,{'state':'cloudy'}),(25,29,None),(25,29,{'state':'unknown'}),(25,29,{'state':'unavailable'}),(25,29,{'state':'snowy'}),(25,29,{'state':'cloudy','last_updated':(self.now-timedelta(days=1)).isoformat()})):
			with self.subTest(actual=actual,weather=weather):
				s=self.covered_yesterday()
				self.assertFalse(s.check_production(actual,forecast,weather,self.now,self.config))
				self.assertTrue(s.covered)

	def test_clear_can_be_disabled_or_threshold_changed(self):
		s=self.covered_yesterday()
		self.assertFalse(s.check_production(25,29,{'state':'cloudy'},self.now,replace(self.config,auto_clear=False)))
		self.assertFalse(s.check_production(15,29,{'state':'cloudy'},self.now,replace(self.config,clear_production_percent=60)))

	def test_manual_clear_does_not_replay_old_snow(self):
		s=SnowMemory()
		s.observe(self.weather,self.now,self.config)
		s.set_cover(False,self.now+timedelta(minutes=1),'manual')
		s.observe(self.weather,self.now+timedelta(minutes=2),self.config)
		self.assertFalse(s.covered)
		self.assertFalse(s.remember_snow(self.now,'history'))

	def test_continued_snow_preserves_first_covered_date(self):
		s=self.covered_yesterday()
		first=s.cover_started_at
		s.observe(self.weather,self.now,self.config)
		self.assertEqual(s.cover_started_at,first)
