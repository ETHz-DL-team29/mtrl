"""Pre-result scalar recipes and conservative literal-fidelity flags."""
import re,decimal,collections
RECIPES={
'MetricX_only':(1.,0.,0.),'chrF_only':(0.,1.,0.),
'original_MetricX50_chrF50':(.5,.5,0.),'MetricX90_chrF10':(.9,.1,0.),'MetricX75_chrF25':(.75,.25,0.),
'COMET_only':(0.,0.,1.),'COMET90_chrF10':(0.,.1,.9),'COMET75_chrF25':(0.,.25,.75),
'COMET50_MetricX50':(.5,0.,.5),'COMET75_MetricX25':(.25,0.,.75),'COMET90_MetricX10':(.1,0.,.9)}
ELIGIBLE=[name for name,v in RECIPES.items() if v[0]+v[2]>0]
TIE_TOLERANCE=1e-6
AGREEMENT_METRICX_MARGIN=.01
AGREEMENT_COMET_MARGIN=.02
GUARD_PENALTY=2.

def score(features,recipe):return sum(x*y for x,y in zip(RECIPES[recipe],[features['metricx_quality'],features['chrf_fraction'],features['comet']]))

def canonical_numbers(text):
    values=[]
    for token in re.findall(r'(?<![\w])\d+(?:[.,]\d+)?(?![\w])',text):
        try:values.append(str(decimal.Decimal(token.replace(',','.')).normalize()))
        except decimal.InvalidOperation:pass
    return collections.Counter(values)

def literal_guard(source,reference,hypothesis):
    reasons=[];src=canonical_numbers(source);ref=canonical_numbers(reference);hyp=canonical_numbers(hypothesis);number_abstained=False
    if src and src==ref and hyp!=src:
        # A word-form number can be a valid translation. Do not infer an error
        # from absent Arabic digits without handling Icelandic number morphology.
        number_words=r'\b(einn|ein|eitt|tveir|tvær|tvö|tvo|tveggja|þrír|þrjár|þrjú|þremur|þriggja|fjórir|fjögur|fimm|sex|sjö|átta|níu|tíu|tuttugu|þrjátíu|fjörutíu|fimmtíu|sextíu|sjötíu|áttatíu|níutíu|hundrað)\b'
        if re.search(number_words,hypothesis,re.I):number_abstained=True
        else:reasons.append('literal_numeric_mismatch')
    token_pattern=r'\b[A-Za-z][A-Za-z0-9]*(?:[-/][A-Za-z0-9]+)*\b'
    src_tokens=re.findall(token_pattern,source);ref_tokens={t.casefold() for t in re.findall(token_pattern,reference)}
    stop={'the','and','not','for','with','this','that','what','well','from','there','these','those','which','before','after','when','were','would','could','should','have','does','into'}
    protected=sorted({t for t in src_tokens if (len(t)>=4 or t.isupper() and len(t)>=3) and t[0].isupper() and t.casefold() in ref_tokens and t.casefold() not in stop})
    missing=[]
    for token in protected:
        if not re.search(r'(?<!\w)'+re.escape(token)+r'(?:s|i|a|ar|um)?(?!\w)',hypothesis,re.I):missing.append(token)
    if missing:reasons.append('literal_identifier_missing')
    return dict(reasons=reasons,flagged=bool(reasons),numeric_guard_abstained_on_word_forms=number_abstained,protected_identifiers=protected,missing_identifiers=missing)

def correctness(delta):return 1. if delta>TIE_TOLERANCE else 0. if delta<-TIE_TOLERANCE else .5

def agree(good,bad):
    a=good['metricx_quality']-bad['metricx_quality'];b=good['comet']-bad['comet']
    return dict(retained=a*b>0 and abs(a)>=AGREEMENT_METRICX_MARGIN and abs(b)>=AGREEMENT_COMET_MARGIN,correct=correctness(b),MetricX_margin=a,COMET_margin=b)
