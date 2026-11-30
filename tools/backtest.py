"""Chronological diagnostic replay; never trains on the day being predicted."""
from pathlib import Path
import argparse
import json
import sys


ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))

from pv_forecast_calibrator.calibration import CalibrationConfig,asymmetric_loss,walk_forward
from pv_forecast_calibrator.models import DailyRecord,ForecastSet


def replay(path,warmup=5):
	rows=json.loads(path.read_text(encoding='utf-8'))
	records=[]
	for row in rows:
		forecasts=ForecastSet.from_states(row['fpv'],{'state':str(row['spv']),'attributes':{'estimate':row['spv'],'estimate10':row['spv_l'],'estimate90':row['spv_h']}})
		records.append(DailyRecord(row['date'],row['date']+'T04:20:00+02:00',forecasts,row['spv'],0,'weighted',row['actual'],True))
	samples=walk_forward(records,CalibrationConfig())[warmup:]
	if not samples:
		raise ValueError('No evaluation samples after warmup')
	metrics={}
	for label,field in (('raw_spv','raw_forecast_kwh'),('weighted_successor','corrected_forecast_kwh')):
		metrics[label]={
			'mae_kwh':sum(abs(getattr(s,field)-s.actual_kwh) for s in samples)/len(samples),
			'asymmetric_loss':sum(asymmetric_loss(s.actual_kwh,getattr(s,field),2) for s in samples)/len(samples)
		}
	return {'input':str(path),'warmup_days':warmup,'evaluation_days':len(samples),'metrics':metrics}


if __name__ == '__main__':
	parser=argparse.ArgumentParser(description=__doc__)
	parser.add_argument('input',nargs='?',type=Path,default=ROOT/'tests/fixtures/local_history.json')
	parser.add_argument('--warmup',type=int,default=5)
	args=parser.parse_args()
	if args.warmup < 0:
		parser.error('warmup must not be negative')
	print(json.dumps(replay(args.input,args.warmup),indent=2))
