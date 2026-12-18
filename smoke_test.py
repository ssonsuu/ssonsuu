import question_generator_v18 as q
import expansion_generator as e
import sympy as sp

settings = dict(q.DEFAULT_SETTINGS, count='21', seed='42', random_mode='偽隨機')
items = q.generate_batch(settings)
assert len(items) == 21 and items == q.generate_batch(settings)
assert all(s.startswith('$$') and s.endswith('$$') for s in items)
assert q.latex_document('\n'.join(items)).count(r'\newpage') == 1
settings = dict(e.DEFAULT_SETTINGS, count='20', seed='42', random_mode='偽隨機')
assert len(e.generate(settings)) == 20 and e.generate(settings) == e.generate(settings)
x, y = sp.symbols('x y')
node = q.Parser('(x+y)(x-y)', [1], symbol_domains={'x':('algebra',['x']), 'y':('algebra',['y'])}).parse()
assert sp.expand(e.to_sympy(node)) == x*x-y*y
print('Smoke tests passed.')

# Fixed numeric placeholders: one draw per symbol per question.
import random, json
from fractions import Fraction
rows = {'*': ['number', '非零整數 [-5,5]'], 'c': ['fixed_number', '1/2,2/3,3'], 'd': ['fixed_number', '4,5'], 'x': ['algebra', 'x']}
mapping = q.compile_table(rows)
rng = random.Random(42)
seen = set()
for _ in range(100):
    parser = q.Parser('c+c+c+d+d', [1,2,3], rng=rng, symbol_domains=mapping, balanced_targets={'c','d'})
    node = parser.parse()
    def nums(n):
        if n is None: return []
        if n.kind == 'num': return [n.value]
        return nums(n.left) + nums(n.right)
    a,b,c,d,f = nums(node)
    assert a == b == c and d == f
    assert a in mapping['c'][1] and d in mapping['d'][1]
    seen.add(a)
assert len(seen) == 3
settings = dict(e.DEFAULT_SETTINGS, count='100', seed='42', symbol_table=json.dumps(rows), template='(x+c)(x-c)')
results = e.generate(settings)
assert all(' x' not in expanded.replace('x^{2}', '') for _,expanded in results)
assert results == e.generate(settings)
settings = dict(q.DEFAULT_SETTINGS, count='20', seed='42', symbol_table=json.dumps(rows), template='c+c')
assert q.generate_batch(settings) == q.generate_batch(settings)
assert len(q.generate_batch(settings)) == 20
try:
    q.compile_table({'*':['fixed_number','1,2']})
except ValueError:
    pass
else:
    raise AssertionError('Wildcard cannot be fixed')
print('Fixed placeholder tests passed.')
from tempfile import TemporaryDirectory
from pathlib import Path
with TemporaryDirectory() as tmp:
    path = Path(tmp) / 'presets.json'
    q.save_presets({'fixed': settings}, path)
    assert q.load_presets(path)['fixed'] == settings
    q.save_presets({'fixed': [settings]}, path)
    assert q.regenerate_recipe(q.load_question_presets(path)['fixed'])[0] == q.generate_batch(settings)
    q.save_settings(settings, path)
    assert q.load_settings(path) == settings
for original, expanded in results:
    assert 'xy' not in expanded and ' x' not in expanded
print('Fixed preset/settings round-trip passed.')

# Unified mode, mixed recipes and backwards compatibility.
main = dict(q.DEFAULT_SETTINGS, count='8', seed='42', template='c+c', symbol_table=json.dumps(rows))
expanded = dict(main, generator_mode='expansion', template='(x+c)(x-c)', expansion_output='原式＝展開式')
assert q.generate_batch(expanded) == q.generate_batch(expanded)
assert all('=' in line for line in q.generate_batch(expanded))
for mode in ('原式','展開式','原式＝展開式'):
    s = dict(expanded, expansion_output=mode)
    pairs = q.generate_expansion(s)
    expected = ['$$'+(a if mode=='原式' else b if mode=='展開式' else a+'='+b)+'$$' for a,b in pairs]
    assert q.generate_batch(s) == expected
old = {k:v for k,v in main.items() if k not in ('generator_mode','expansion_output')}
with TemporaryDirectory() as tmp:
    path = Path(tmp)/'recipes.json'
    q.save_presets({'mixed':[old, expanded]},path)
    recipe = q.load_question_presets(path)['mixed']
    questions,sources = q.regenerate_recipe(recipe)
    assert questions == q.generate_batch(main)+q.generate_batch(expanded)
    assert len(questions)==16 and len(sources)==16
    assert q.regenerate_recipe(q.question_recipe(sources))[0]==questions
    q.save_presets({'legacy':old,'expanded':expanded},path)
    assert q.load_presets(path)['legacy']['generator_mode']=='main mode'
    assert q.load_presets(path)['expanded']==expanded
    q.save_settings(expanded,path)
    assert q.load_settings(path)==expanded
assert q.latex_document('\n'.join(questions)).count(r'\newpage')==0
assert q.latex_document('\n'.join(questions+questions[:1])).count(r'\newpage')==1
print('Unified mode and mixed recipe tests passed.')

# Domain expressions, independent distributions, weighted sampling and snapshots.
from number_domain import parse_domain, probabilities, weighted_bag
from collections import Counter
assert parse_domain('[-3,3] - {0}') == (-3,-2,-1,1,2,3)
assert parse_domain('(-3,3]') == (-2,-1,0,1,2,3)
assert parse_domain('[1,4)') == (1,2,3)
assert parse_domain('(1,4)') == (2,3)
assert parse_domain('([1,20] - [5,15]) | {10}') == (1,2,3,4,10,16,17,18,19,20)
assert parse_domain('{1} | {2,3} & {3}') == (1,3)
assert parse_domain('{3,3,-2} ∪ {4}') == (-2,3,4)
assert parse_domain('{1} & {2}') == ()
for bad in ('[3,1]', '[1,2', '{1/2}', '[0,1000000]', '{1} junk'):
    try: parse_domain(bad)
    except ValueError: pass
    else: raise AssertionError(bad)
assert probabilities([2,4,6], {'type':'divisor'}) == (2/9,3/9,4/9) or all(abs(a-b)<1e-12 for a,b in zip(probabilities([2,4,6], {'type':'divisor'}),(2/9,3/9,4/9)))
for kind,expected in [('prime_factor',(2,3,3)),('distinct_prime',(2,2,3)),('power',(3,5,7)),('uniform',(1,1,1))]:
    ps=probabilities([2,4,6],dict(type=kind,p=1)); assert all(abs(a-b/sum(expected))<1e-12 for a,b in zip(ps,expected))
assert probabilities([0,2],dict(type='divisor',zero_weight=0)) == (0.,1.)
try: probabilities([Fraction(1,2)],dict(type='prime_factor'))
except ValueError: pass
else: raise AssertionError('fraction must be rejected by number theoretic weight')
weighted = dict(q.DEFAULT_SETTINGS, count='7', seed='42', random_mode='偽隨機', template='c+c+a',symbol_table=json.dumps({'*':['number','{2,4,6}','divisor'],'c':['fixed_number','small','custom_weight']}),domain_library=json.dumps({'small':'[2,6] & {2,4,6}'}),distribution_library=json.dumps({'custom_weight':{'type':'divisor','p':1}}))
mp=q.compile_table(q.table_rows(weighted),weighted)
assert mp['c'][1] == (2,4,6)
assert mp['*'][1].probabilities == mp['c'][1].probabilities
sampler=q.BalancedSampler(random.Random(42),{'a'})
assert Counter(sampler.choice('a',mp['c'][1]) for _ in range(9)) == {2:2,4:3,6:4}
sampler=q.BalancedSampler(random.Random(42))
counts=Counter(sampler.choice('a',mp['c'][1]) for _ in range(18000))
assert all(abs(counts[v]/18000-p)<.015 for v,p in zip(mp['c'][1],mp['c'][1].probabilities))
for mode in ('main mode','expansion'):
    config=dict(weighted,generator_mode=mode)
    assert q.generate_batch(config)==q.generate_batch(config)
    assert len(q.generate_batch(config))==7
with TemporaryDirectory() as tmp:
    path=Path(tmp)/'test.json'
    q.save_presets({'weighted':weighted},path)
    assert q.load_presets(path)['weighted']==weighted
    q.save_presets({'weighted':[weighted]},path)
    assert q.regenerate_recipe(q.load_question_presets(path)['weighted'])[0]==q.generate_batch(weighted)
    legacy={k:v for k,v in main.items() if k not in ('domain_library','distribution_library')}
    q.save_presets({'old':[legacy]},path)
    assert q.regenerate_recipe(q.load_question_presets(path)['old'])[0]==q.generate_batch(main)
print('Domain, weights, weighted sampling and legacy recipe tests passed.')

# Equation input: same parser and fixed draw across every side.
rows_eq = {'*':['number','{2,3}'],'c':['fixed_number','{2,3,4}'],'x':['algebra','x']}
config = dict(q.DEFAULT_SETTINGS, count='32', seed='42', probability='1', symbol_table=json.dumps(rows_eq), template='(x+c)^2=c^2+2cx+x^2')
mp = q.compile_table(rows_eq)
for _ in range(100):
    node = q.Parser(config['template'], [2,3], rng=rng, symbol_domains=mp).parse()
    assert node.kind == 'eq'
    assert sp.expand(q.to_sympy(node.left)-q.to_sympy(node.right)) == 0
assert all(line.count('=')==1 for line in q.generate_batch(config))
for output in ('原式','展開式','原式＝展開式'):
    cfg = dict(config,generator_mode='expansion',expansion_output=output)
    pairs = q.generate_expansion(cfg)
    assert all(b.split('=')[0]==b.split('=')[1] for a,b in pairs)
    assert q.generate_batch(cfg)==q.generate_batch(cfg)
    assert all(line.count('=')==(2 if output=='原式＝展開式' else 1) for line in q.generate_batch(cfg))
assert q.normalize_expression(q.Parser('1=2=3',[1]).parse(),1)=='1=2=3'
for bad in ('=1','1=','1==2','(1=2)','1+=2'):
    try: q.Parser(bad,[1]).parse()
    except ValueError: pass
    else: raise AssertionError(bad)
print('Equation input tests passed.')

# Unique displayed questions, including across batches and modes.
unique = dict(q.DEFAULT_SETTINGS, count='3', random_mode='偽隨機', seed='42',
              probability='1', template='a', symbol_table=json.dumps({'*':['number','[1,6]']}))
a = q.generate_batch(unique)
b = q.generate_batch(unique, existing=a)
assert len({q.question_key(x) for x in a+b}) == 6
assert a == q.generate_batch(unique)
assert q.regenerate_recipe([unique, unique])[0] == a+b
for cfg, existing in [(unique,a+b), (dict(unique,count='7'),[])]:
    try: q.generate_batch(cfg, existing=existing)
    except ValueError as exc: assert '不同題目' in str(exc)
    else: raise AssertionError('expected bounded failure')
for output in ('原式','展開式','原式＝展開式'):
    cfg = dict(unique,generator_mode='expansion',expansion_output=output,template='(x+a)^2')
    first = q.generate_batch(cfg)
    second = q.generate_batch(cfg,existing=first)
    assert len({q.question_key(x) for x in first+second}) == 6
cross = q.generate_batch(dict(unique,generator_mode='expansion'),existing=a)
assert len({q.question_key(x) for x in a+cross})==6
# Distinct inputs can collapse to the same expanded result.
try: q.generate_batch(dict(unique,generator_mode='expansion',template='0*a',count='2'))
except ValueError as exc: assert '不同題目' in str(exc)
else: raise AssertionError('expanded duplicate accepted')
assert len(q.generate_batch(dict(unique,random_mode='真隨機',template='1',count='20'))) == 20
print('Unique questions, cross-batch/mode, exhaustion and unchanged independent mode passed.')

# Worksheet context: text header, layout, escaping, and backwards compatibility.
with TemporaryDirectory() as tmp:
    path = Path(tmp) / 'settings.json'
    old = {k:v for k,v in q.DEFAULT_SETTINGS.items() if k!='context'}
    path.write_text(json.dumps(old), encoding='utf-8')
    assert q.load_settings(path)['context']==''
    ctx = '一、化簡下列各式。'
    q.save_settings(dict(old, context=ctx),path)
    assert q.load_settings(path)['context']==ctx
    q.save_presets({'old':old,'new':dict(old,context=ctx)},path)
    assert q.load_presets(path)['old']['context']==''
    assert q.load_presets(path)['new']['context']==ctx
    q.save_presets({'legacy':[old]},path)
    assert q.load_question_presets(path)['legacy']==[old]
    text='\n'.join(f'$$x+{n}$$' for n in range(1,33))
    blank=q.latex_document(text)
    assert blank==q.latex_document(text,context='  ')
    assert r'\worksheetcontext' not in blank
    english=q.latex_document(text,context=r'Calculate: & 100% #1 $5 {x} \input{bad}')
    assert r'\fontsize{12}{14.4}\selectfont' in english
    assert r'\textbackslash{}input\{bad\}' in english
    assert r'\& 100\% \#1 \$5 \{x\}' in english
    assert english.count(r'\usebox{\worksheetcontext}')==1
    assert english.count(r'\newpage')==1
    chinese=q.latex_document(text,context=ctx)
    assert ctx in chinese and r'\usepackage{fontspec}' in chinese
    assert q.context_needs_unicode(ctx) and not q.context_needs_unicode('Calculate')
    from unittest.mock import patch
    with patch.object(q.shutil,'which',return_value=None) as which:
        try: q.export_pdf(text,path,context=ctx)
        except RuntimeError as exc: assert 'xelatex' in str(exc)
        else: raise AssertionError('expected missing engine')
        which.assert_called_once_with('xelatex')
print('Context memory, preset compatibility, LaTeX safety, layout and engine selection passed.')
