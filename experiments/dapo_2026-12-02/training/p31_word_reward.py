"""Sentence-BLEU reward contrast applied only by its separately frozen worker.

Preparation never changes a policy. Activation requires a new pre-SGD protocol
after the completed C1 review and matched-query diagnosis; R1/C1 remain intact.
"""
import math
from sacrebleu.metrics import BLEU
from mtgrpo.dapo_core import group_advantages,soft_length_penalty

def install(tp,protocol):
 assert protocol['reward_scheme']=='equal_weight_RMS_calibrated_MetricX_sentenceBLEU'
 coefficient=float(protocol['sentenceBLEU_coefficient']);assert math.isfinite(coefficient) and coefficient>0
 assert protocol['component_weights']==[.5,.5] and protocol['preserve_original_MetricX_group_eligibility']
 assert protocol['sentenceBLEU_settings']==dict(tokenize='13a',lowercase=False,smooth_method='exp',effective_order=True)
 original=tp.score_group;metric=BLEU(tokenize='13a',lowercase=False,smooth_method='exp',effective_order=True)
 def score_group(scorer,row,outputs):
  base=original(scorer,row,outputs);base_kept=base['kept'];base_std=base['reward_std'];rr=[]
  for o in outputs:
   lexical=metric.sentence_score(o['hypothesis'],[row['reference']]).score/100
   assert math.isfinite(lexical) and -1e-12<=lexical<=1+1e-12
   lexical=min(1.,max(0.,lexical))
   old=o['reward'];pen=soft_length_penalty(o['completion_tokens'],maximum=512,buffer=64)
   mixed=.5*o['metricx_quality']+.5*coefficient*lexical+pen;assert math.isfinite(mixed)
   o.update(original_MetricX_reward=old,reference_sentenceBLEU_fraction=lexical,reward=mixed,reward_scheme=protocol['reward_scheme'])
   if o['valid']:rr.append(mixed)
  adv,std=group_advantages(rr) if rr else ([],0.);aa=[];i=0
  for active in base['loss_active']:
   aa.append(float(adv[i]) if active else 0.);i+=active
  base.update(advantages=aa,reward_std=std,kept=base_kept and std>1e-6,original_MetricX_group_eligible=base_kept,original_MetricX_reward_std=base_std,reward_scheme=protocol['reward_scheme'],sentenceBLEU_coefficient=coefficient)
  return base
 tp.score_group=score_group
