"""Regression checks for the published dataset. Run after validacao_loso.py."""
import unittest
import pandas as pd
import numpy as np
from validacao_loso import OUT, decide

class Article(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.p = pd.read_csv(OUT/"previsoes.csv")
        cls.m = pd.read_csv(OUT/"metricas.csv").set_index(["scheme","model"])
        cls.c = pd.read_csv(OUT/"coeficientes.csv")

    def test_boundaries(self):
        np.testing.assert_array_equal(decide(np.array([.4,.401,.5,.599,.6])),[0,-1,-1,-1,1])

    def test_split(self):
        for scheme,ids in [('LOSO',range(200,230)),('LOO',range(200,230)),('TEST',range(300,308))]:
            g = self.p[self.p.scheme == scheme]
            self.assertCountEqual(g.id,ids)
        g = self.p[self.p.scheme == 'LOSO']
        self.assertTrue((g.fold == g.sessao).all())
        self.assertEqual(g.groupby('fold').size().tolist(),[4,5,13,8])
        for r in self.c.itertuples():
            sessions = set(map(int,r.train_sessions.split('|')))
            self.assertNotIn(5,sessions)
            if r.scheme == 'LOSO':
                self.assertEqual(sessions,{1,2,3,4}-{r.fold})

    def test_table(self):
        for name,loo,loso,cv,test in [
            ('R',83.3,83.3,[21,7,2],[5,2,1]),('A',86.1,86.1,[23,4,3],[6,2,0]),
            ('Q',72.2,72.2,[18,6,6],[8,0,0]),('AQ',93.1,90.3,[24,4,2],[8,0,0]),
            ('SEQ',None,None,[24,3,3],[8,0,0])]:
            for scheme,expected in [('LOO',loo),('LOSO',loso)]:
                ba = self.m.loc[(scheme,name),'BA_forced']
                self.assertTrue(pd.isna(ba) if expected is None else round(100*ba,1)==expected)
            for scheme,expected in [('LOSO',cv),('TEST',test)]:
                self.assertEqual(self.m.loc[(scheme,name),['correct','inconclusive','errors']].tolist(),expected)

    def test_sequence(self):
        g = self.p[self.p.scheme == 'LOSO']
        self.assertEqual(sum(g.stage == '90s'),26)
        self.assertEqual(sum(g.outcome == 'FN'),2)
        self.assertEqual(sum((g.y==1)&(g.outcome=='inconclusive')),1)
        self.assertTrue((g.loc[g.outcome.isin(['FN','FP']),'stage']=='90s').all())
        self.assertEqual(self.p.loc[(self.p.scheme=='TEST')&(self.p.stage=='pulse_end'),'id'].tolist(),[304,306])

    def test_model_and_previous_threshold(self):
        r = self.c[(self.c.scheme=='TEST') & (self.c.model=='AQ')].iloc[0]
        np.testing.assert_allclose([r.intercept,r.a_90,r.q_beta],[-8.90888,1.50563,-12.32870],atol=5e-6)
        b = pd.read_csv(OUT/'bloco_A.csv')
        self.assertEqual(b.original_correct.sum(),4)
        self.assertEqual(b.nivel.tolist(),'T10 T25 T5 T100 T100 T5 T25 T10'.split())

if __name__ == '__main__':
    unittest.main()
