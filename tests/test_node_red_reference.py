import json
from pathlib import Path
import shutil
import subprocess
import unittest
from pv_forecast_calibrator.calibration import CalibrationConfig,decide_forecast,MODEL_KEYS
from tests.test_weighted_successor import record,forecasts


REFERENCE=Path(__file__).resolve().parents[1]/'reference/node-red/update-errors-and-weights.js'
LEGACY_KEYS=('forecastToday','pvEstimate','pvEstimate10','pvEstimate90','pvEstimateTo10','pvEstimate10To90','pvEstimateTo90')


@unittest.skipUnless(shutil.which('node'),'Node.js required for original Node-RED reference')
class OriginalReferenceTests(unittest.TestCase):
	def test_start_weights_and_first_factors_match_original_executable_function(self):
		msg={'m12_daily_errors':{key:.5 for key in LEGACY_KEYS}}
		js="const fs=require('fs');const src=fs.readFileSync(process.argv[1],'utf8');const msg=JSON.parse(process.argv[2]);const out=new Function('msg','node',src)(msg,{status(){}});process.stdout.write(JSON.stringify(out[1]));"
		result=subprocess.run(['node','-e',js,str(REFERENCE),json.dumps(msg)],capture_output=True,text=True,check=True)
		original=json.loads(result.stdout)
		current=decide_forecast([record(1,40,20)],forecasts(40),CalibrationConfig())
		for old,key in zip(LEGACY_KEYS,MODEL_KEYS):
			self.assertEqual(current.model_factors[key],original['factors'][old])
			self.assertAlmostEqual(current.model_weights[key]*100,original['weights'][old])
