import unittest

from pv_forecast_calibrator.config import AppConfig, ConfigurationError


def valid_options():
	return {
		"forecast_solar_entity":"sensor.energy_production_today",
		"solcast_entity":"sensor.solcast_pv_forecast_prognoza_na_dzisiaj",
		"production_entity":"sensor.deye_deye_10kw_pv_production_today"
	}


class AppConfigTests(unittest.TestCase):
	def test_snow_defaults_use_production_recovery_and_no_rain_or_temperature_sensor(self):
		config=AppConfig.from_options(valid_options())
		self.assertTrue(config.snow.auto_clear)
		self.assertEqual(config.snow.clear_production_percent,50)
		self.assertEqual(config.snow.weather_entity,'weather.forecast_dom')

	def test_invalid_snow_threshold_and_non_sun_entity_are_rejected(self):
		for key,value in (('snow_clear_production_percent',0),('snow_clear_production_percent',101),('sun_entity','sensor.sun')):
			with self.subTest(key=key,value=value):
				options=valid_options()
				options[key]=value
				with self.assertRaises(ConfigurationError):
					AppConfig.from_options(options)

	def test_defaults_match_approved_model(self):
		config=AppConfig.from_options(valid_options())

		self.assertEqual(config.timezone.key,"Europe/Warsaw")
		self.assertEqual(config.snapshot_time.isoformat(timespec="minutes"),"04:20")
		self.assertEqual(config.snapshot_deadline.isoformat(timespec="minutes"),"04:45")
		self.assertEqual(config.settlement_time.isoformat(timespec="minutes"),"23:00")
		self.assertEqual(config.calibration.over_penalty,2)
		self.assertEqual(config.calibration.max_downward_correction_kwh,1)
		self.assertEqual(config.calibration.max_upward_correction_kwh,1)
		self.assertFalse(config.reset_history_on_start)

	def test_legacy_limits_and_gates_do_not_block_new_algorithm(self):
		options=valid_options()
		options.update(max_downward_correction_kwh=None,max_upward_correction_kwh=None,minimum_training_days=None,minimum_validation_days=None,validation_window_days=None,history_limit_days=2)
		config=AppConfig.from_options(options)
		self.assertEqual(config.history_limit_days,2)

	def test_rejects_non_sensor_entity(self):
		options=valid_options()
		options["solcast_entity"]="weather.home"

		with self.assertRaises(ConfigurationError):
			AppConfig.from_options(options)

	def test_rejects_deadline_before_snapshot(self):
		options=valid_options()
		options["snapshot_time"]="05:00"
		options["snapshot_deadline"]="04:45"

		with self.assertRaises(ConfigurationError):
			AppConfig.from_options(options)

	def test_rejects_invalid_numeric_ranges(self):
		for key,value in (
			("overprediction_penalty",0.9),
			("overprediction_penalty","nan"),
			("reset_history_on_start","true"),
			("decay",1.1),
			("history_limit_days",1)
		):
			with self.subTest(key=key):
				options=valid_options()
				options[key]=value
				with self.assertRaises(ConfigurationError):
					AppConfig.from_options(options)


if __name__ == "__main__":
	unittest.main()
