"""English-only, offset-preserving sentence segmentation. No target inspection."""
import re,hashlib,pysbd
PROTECTED=re.compile(r'```[\s\S]*?```|`[^`\n]+`|https?://[^\s<>]+')
def segment(text,doc_id):
 protected=[m.span() for m in PROTECTED.finditer(text)];sbd=pysbd.Segmenter(language='en',clean=False,char_span=True);spans=sbd.segment(text);ends=sorted({s.end for s in spans}|{len(text)})
 ends=[b for b in ends if not any(a<b<z for a,z in protected)];out=[];cursor=0
 for end in ends:
  raw=text[cursor:end];leading=len(raw)-len(raw.lstrip());trailing=len(raw)-len(raw.rstrip());start=cursor+leading;stop=end-trailing
  if stop>start:
   source=text[start:stop];out.append(dict(id=hashlib.sha256(doc_id.encode()).hexdigest()[:20]+f':{len(out):04}',doc_id=doc_id,index=len(out),char_start=start,char_end=stop,source=source,separator_before=text[cursor:start],source_words=len(source.split()),unit_type='protected_block' if any(a<stop and z>start for a,z in protected) else 'sentence'));cursor=stop
  # Whitespace after the unit is consumed only as the next separator or tail.
 tail=text[cursor:];assert ''.join(r['separator_before']+r['source'] for r in out)+tail==text
 assert out and all(text[r['char_start']:r['char_end']]==r['source'] for r in out)
 return out,tail
def checks():
 samples=['Dr. Smith gave 3.5 mg. It worked!','See https://example.com/a.b?x=2. Next sentence.','First.  Second?\n\nThird!','Use `a.b()` safely. Done.','Code:\n```python\na.b()\nc.d()\n```\nThen continue.','No punctuation here','  Spaces before.  After. \n']
 for i,s in enumerate(samples):
  rr,tail=segment(s,str(i));assert ''.join(r['separator_before']+r['source'] for r in rr)+tail==s
 rr,_=segment(samples[0],'x');assert '3.5 mg.' in rr[0]['source'] and rr[0]['source'].startswith('Dr. Smith')
 return dict(passed=True,synthetic_boundary_cases=len(samples),decimal_and_abbreviation_protected=True,lossless=True)
