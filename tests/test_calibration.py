import unittest
from pv_forecast_calibrator.calibration import asymmetric_loss,CalibrationConfig,decide_forecast
from tests.test_weighted_successor import record,forecasts


class LossTests(unittest.TestCase):
	def test_overprediction_costs_twice_the_same_underprediction(self):
		self.assertEqual(asymmetric_loss(10,12,2),4)
		self.assertEqual(asymmetric_loss(10,8,2),2)

	def test_zero_forecast_does_not_divide_by_zero(self):
		d=decide_forecast([record(1,0,0)],forecasts(0),CalibrationConfig())
		self.assertEqual(d.forecast_kwh,0)

	def test_factors_and_weights_remain_finite_and_non_negative(self):
		d=decide_forecast([record(i,1,1000) for i in range(1,12)],forecasts(5),CalibrationConfig())
		self.assertTrue(all(.2 <= v <= 3 for v in d.model_factors.values()))
		self.assertAlmostEqual(sum(d.model_weights.values()),1)
		self.assertTrue(all(0 <= v <= 1 for v in d.model_weights.values()))
