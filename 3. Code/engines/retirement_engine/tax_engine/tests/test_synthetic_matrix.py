"""Eleven full synthetic client cases explicitly authorized by the user.

Taxes and expectations use supplied policy only. Coverage refusals are distinct
from numerical support; see outputs/scenario_matrix_report.md.
"""
from pathlib import Path
import sys
import unittest
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'tools'))
from run_scenario_matrix import cases, evaluate, Reference, AnnualTaxEngine

class SyntheticMatrixTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.engine=AnnualTaxEngine()
        cls.reference=Reference()
        cls.scenarios=cases()

def test_case(index):
    def check(self):
        result=evaluate(self.scenarios[index],self.engine,self.reference,save=False)
        self.assertTrue(result['passed'],{k:v for k,v in result['checks'].items() if not v})
    return check

for index in range(11):
    setattr(SyntheticMatrixTests,f'test_synthetic_case_{index+1:02}',test_case(index))

if __name__=='__main__':unittest.main()
