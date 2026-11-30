import unittest
from dataclasses import replace
from pv_forecast_calibrator.calibration import CalibrationConfig, START_WEIGHTS, decide_forecast, walk_forward
from pv_forecast_calibrator.models import DailyRecord, ForecastSet


def forecasts(value):
	return ForecastSet(*([value]*7))


def record(day,raw,actual):
	return DailyRecord(f'2026-11-{day:02d}',f'2026-11-{day:02d}T04:20:00+01:00',forecasts(raw),raw,0,'weighted',actual,True)


class WeightedSuccessorTests(unittest.TestCase):
	def test_empty_history_uses_original_start_weights_and_unit_factors(self):
		d=decide_forecast([],ForecastSet(10,20,5,30,12.5,17.5,25),CalibrationConfig())
		self.assertEqual(d.model_weights,{k:v/100 for k,v in START_WEIGHTS.items()})
		self.assertTrue(all(v == 1 for v in d.model_factors.values()))
		self.assertAlmostEqual(d.forecast_kwh,13.225)

	def test_each_model_is_corrected_before_weighting(self):
		d=decide_forecast([record(d,40,20) for d in range(1,13)],forecasts(40),CalibrationConfig())
		self.assertAlmostEqual(d.forecast_kwh,20)
		self.assertTrue(all(v == .5 for v in d.model_factors.values()))
		self.assertNotIn('spv',d.mode)

	def test_factors_can_raise_forecast_without_one_kwh_limit(self):
		d=decide_forecast([record(d,10,20) for d in range(1,9)],forecasts(10),CalibrationConfig())
		self.assertAlmostEqual(d.forecast_kwh,20)

	def test_zero_production_is_valid_and_prediction_stays_non_negative(self):
		d=decide_forecast([record(d,10,0) for d in range(1,9)],forecasts(0),CalibrationConfig())
		self.assertEqual(d.forecast_kwh,0)

	def test_unverified_and_snow_days_do_not_change_clean_model(self):
		bad=replace(record(1,40,1),actual_verified=False)
		snow=replace(record(2,40,1),snow_affected=True)
		self.assertEqual(decide_forecast([bad,snow],forecasts(40),CalibrationConfig()).model_factors,decide_forecast([],forecasts(40),CalibrationConfig()).model_factors)

	def test_missing_model_renormalizes_available_weights(self):
		d=decide_forecast([],replace(forecasts(20),fpv=None),CalibrationConfig())
		self.assertEqual(d.model_weights['fpv'],0)
		self.assertAlmostEqual(sum(d.model_weights.values()),1)
		self.assertAlmostEqual(d.forecast_kwh,20)

	def test_walk_forward_does_not_learn_the_day_being_predicted(self):
		h=[record(d,40,20) for d in range(1,12)]
		self.assertEqual(walk_forward(h[:10],CalibrationConfig()),walk_forward(h,CalibrationConfig())[:10])

	def test_warmup_already_applies_learned_factors(self):
		d=decide_forecast([record(1,40,20)],forecasts(40),CalibrationConfig())
		self.assertAlmostEqual(d.forecast_kwh,20)
		self.assertEqual(d.completed_days,1)
